"""Notification des approbateurs par e-mail : un seul serveur SMTP pour la plateforme, file d'envoi, jamais d'envoi dans le processus web."""

from datetime import timedelta
from email import message_from_string, policy

import pytest
from django.utils import timezone

from audit.models import AuditEvent
from runs import mail_out
from runs.models import Approval, MailOutbox, MailSettings
from tenancy.models import Role, UserGroup
from tests.conftest import client_for, make_user
from tests.test_smtp_node import PASSWORD, USER
from tests.test_smtp_node import server as server  # noqa: F401 - fixture (ssl et starttls)
from tests.wf_helpers import drain, launch, node, publish

URL = "/api/v1/platform/mail/"


@pytest.fixture
def boss(db):
    u = make_user("root")
    u.is_superuser = True
    u.save()
    return u


def configure(server, **over):
    s = MailSettings.get()
    s.enabled, s.host, s.port, s.tls = True, "localhost", server.port, server.mode
    s.username, s.from_address, s.from_name = USER, USER, "Fluxonata"
    s.set_secret(PASSWORD)
    for k, v in over.items():
        setattr(s, k, v)
    s.save()
    return s


def request_approval(ws, world, group_members, group="finance", **fields):
    g = UserGroup.objects.create(workspace=ws, name=group)
    g.members.add(*group_members)
    user = world["designer"]
    v = publish(
        ws,
        "w",
        [
            node(
                "ap",
                "approval",
                **{
                    "title": "Valider l'achat",
                    "subject": "Achat 42",
                    "body": "Détail {titre} du devis",
                    "group": group,
                    **fields,
                },
            )
        ],
        [],
        user=user,
    )
    drain(launch(ws, v, user), until=lambda r: Approval.objects.exists())
    return Approval.objects.get()


def test_only_a_platform_administrator_reads_or_changes_the_mail_settings(ws, world, boss):
    assert client_for(world["designer"]).get(URL).status_code == 403
    assert client_for(world["designer"]).put(URL, {"enabled": False}, format="json").status_code == 403
    assert client_for(boss).get(URL).status_code == 200


def test_the_password_is_stored_encrypted_and_never_returned_and_the_change_is_audited(ws, boss):
    c = client_for(boss)
    body = {
        "host": "smtp.exemple.test",
        "username": "robot",
        "secret": "mdp-tres-secret",
        "from_address": "noreply@exemple.test",
        "enabled": True,
    }
    res = c.put(URL, body, format="json")
    assert res.status_code == 200 and res.json()["has_secret"] is True and res.json()["configured"] is True
    assert "mdp-tres-secret" not in res.content.decode() and "mdp-tres-secret" not in c.get(URL).content.decode()
    s = MailSettings.get()
    assert "mdp-tres-secret" not in s.secret_ciphertext and s.reveal_secret() == "mdp-tres-secret"
    ev = AuditEvent.objects.get(action="platform.mail_settings")
    assert "mdp-tres-secret" not in str(ev.data) and ev.data["secret_changed"] is True
    c.put(URL, {"host": "autre.exemple.test"}, format="json")  # sans mot de passe : l'ancien est gardé
    assert MailSettings.get().reveal_secret() == "mdp-tres-secret"


@pytest.mark.parametrize(
    "bad",
    [
        {"enabled": True},  # pas configuré
        {"host": "http://x.test"},
        {"port": 0},
        {"tls": "clair"},
        {"from_address": "pas une adresse"},
        {"subject_template": "deux\nlignes"},
        {"body_template": "   "},
    ],
)
def test_the_settings_refuse_what_cannot_work(ws, boss, bad):
    assert client_for(boss).put(URL, bad, format="json").status_code == 400


def test_nothing_is_queued_while_sending_is_off_and_one_mail_per_approver_when_it_is_on(ws, world, server):
    claire = make_user("claire", ws, Role.APPROVER)
    claire.email = "claire@exemple.test"
    claire.save()
    paul = make_user("paul", ws, Role.APPROVER)  # sans adresse
    bob = make_user("bob", ws, Role.VIEWER)  # dans le groupe mais ne peut pas approuver
    bob.email = "bob@exemple.test"
    bob.save()
    ap = request_approval(ws, world, [claire, paul, bob])
    assert MailOutbox.objects.count() == 0  # l'envoi n'est pas activé
    configure(server)
    assert mail_out.enqueue_approval(ap) == 1
    row = MailOutbox.objects.get()
    assert row.to_address == "claire@exemple.test" and row.status == "pending"
    assert "Valider l'achat" in row.subject
    assert (
        "Achat 42" in row.body and "finance" in row.body and "Détail {titre} du devis" in row.body
    )  # un jeton dans la valeur reste du texte


def test_the_requester_is_not_notified_of_a_request_they_cannot_decide(ws, world, server):
    configure(server)
    designer = world["designer"]
    designer.email = "dana@exemple.test"
    designer.save()
    claire = make_user("claire", ws, Role.APPROVER)
    claire.email = "claire@exemple.test"
    claire.save()
    admin = make_user("ada", ws, Role.ADMIN)
    admin.email = "ada@exemple.test"
    admin.save()
    ap = request_approval(ws, world, [claire, admin])
    assert sorted(MailOutbox.objects.values_list("to_address", flat=True)) == [
        "ada@exemple.test",
        "claire@exemple.test",
    ]
    assert ap.requested_by == designer


def test_the_web_process_never_sends_and_the_background_loop_delivers_with_tls_and_login(ws, world, server):
    configure(server)
    claire = make_user("claire", ws, Role.APPROVER)
    claire.email = "claire@exemple.test"
    claire.save()
    request_approval(ws, world, [claire])
    assert (
        server.messages == [] and MailOutbox.objects.get().status == "pending"
    )  # demander une approbation n'envoie rien
    assert mail_out.deliver_due() == 1
    row = MailOutbox.objects.get()
    assert row.status == "sent" and row.sent_at is not None and row.attempts == 1
    msg = server.messages[0]
    assert msg["to"] == ["claire@exemple.test"] and msg["from"] == USER and server.logins == [(USER, PASSWORD)]
    mail = message_from_string(msg["data"], policy=policy.default)
    assert mail["Subject"].startswith("Approbation demandée")
    assert "Achat 42" in mail.get_body(("plain",)).get_content()
    html = mail.get_body(("html",)).get_content()
    assert "<h2>" in html and "Valider l&#x27;achat" in html or "Valider l'achat" in html


def test_a_bad_password_is_final_and_an_unreachable_server_is_retried_then_given_up(ws, world, server):
    claire = make_user("claire", ws, Role.APPROVER)
    claire.email = "claire@exemple.test"
    claire.save()
    configure(server)
    request_approval(ws, world, [claire])
    s = MailSettings.get()
    s.set_secret("mauvais")
    s.save()
    mail_out.deliver_due()
    row = MailOutbox.objects.get()
    assert (
        row.status == "failed"
        and "SMTP_AUTH" in row.last_error
        and row.attempts == 1
        and "mauvais" not in row.last_error
    )
    # serveur injoignable : erreur passagère, reprise plus tard, abandon après MAX_ATTEMPTS
    row.status, row.attempts = "pending", 0
    row.save()
    s.set_secret(PASSWORD)
    s.port = 1
    s.save()
    mail_out.deliver_due()
    row.refresh_from_db()
    assert row.status == "pending" and row.attempts == 1 and row.next_attempt_at > timezone.now()
    for _ in range(mail_out.MAX_ATTEMPTS):
        MailOutbox.objects.filter(pk=row.pk).update(next_attempt_at=timezone.now() - timedelta(seconds=1))
        mail_out.deliver_due()
    assert MailOutbox.objects.get().status == "failed"


def test_disabling_the_sending_stops_queued_mails_without_losing_the_workflow(ws, world, server):
    claire = make_user("claire", ws, Role.APPROVER)
    claire.email = "claire@exemple.test"
    claire.save()
    configure(server)
    ap = request_approval(ws, world, [claire])
    MailSettings.objects.update(enabled=False)
    mail_out.deliver_due()
    assert MailOutbox.objects.get().status == "failed" and server.messages == []
    assert Approval.objects.get(pk=ap.pk).status == "pending"  # la demande, elle, attend toujours une décision


def test_the_test_message_goes_through_the_queue(ws, boss, server):
    c = client_for(boss)
    assert c.post(f"{URL}test/", {"to": "moi@exemple.test"}, format="json").status_code == 400  # pas configuré
    configure(server)
    assert c.post(f"{URL}test/", {"to": "pas-une-adresse"}, format="json").status_code == 400
    res = c.post(f"{URL}test/", {"to": "moi@exemple.test"}, format="json")
    assert res.status_code == 202 and server.messages == []
    mail_out.deliver_due()
    assert server.messages[0]["to"] == ["moi@exemple.test"]
    assert c.get(URL).json()["last_test"]["status"] == "sent"


def test_a_server_name_that_points_inside_the_network_is_refused_like_any_outgoing_call(
    ws, world, settings, monkeypatch
):
    settings.ORCH_EGRESS_ALLOWLIST = ""
    s = MailSettings.get()
    s.enabled, s.host, s.port, s.tls, s.username, s.from_address = True, "127.0.0.1", 25, "starttls", "u", USER
    s.set_secret("x")
    s.save()
    row = MailOutbox.objects.create(kind="test", to_address="a@exemple.test", subject="s", body="b")
    mail_out.deliver_due()
    row.refresh_from_db()
    assert row.status == "failed" and "SMTP_BLOCKED" in row.last_error


def test_the_message_is_markdown_rendered_to_html_and_text_and_nothing_written_there_is_trusted(ws, world, server):
    configure(server, body_template="Bonjour **{demandeur}**\n\n## {titre}\n\n{message}")
    claire = make_user("claire", ws, Role.APPROVER)
    claire.email = "claire@exemple.test"
    claire.save()
    ap = request_approval(
        ws, world, [claire], body="| a | b |\n|---|---|\n| 1 | 2 |\n\n<script>alert(1)</script> et **gras**"
    )
    Approval.objects.filter(pk=ap.pk).update(title="*pas en italique* <b>x</b>")
    ap.refresh_from_db()
    MailOutbox.objects.all().delete()
    mail_out.enqueue_approval(ap)
    row = MailOutbox.objects.get()
    assert "<table>" in row.html and "<strong>gras</strong>" in row.html  # le message de l'auteur est mis en forme
    assert "<script>" not in row.html and "&lt;script&gt;" in row.html  # le HTML brut reste du texte
    assert (
        "<em>" not in row.html and "&lt;b&gt;" in row.html
    )  # un titre est du texte : ses caractères spéciaux sont neutralisés
    assert "*pas en italique*" in row.body and "Bonjour dana" in row.body  # le texte brut garde le titre tel quel
    mail_out.deliver_due()
    sent = message_from_string(server.messages[0]["data"], policy=policy.default)
    assert sent.get_body(("html",)) is not None and sent.get_body(("plain",)) is not None


def test_the_preview_renders_a_sample_request_with_the_same_engine_and_sends_nothing(ws, boss, server):
    c = client_for(boss)
    configure(server)
    body = {"subject_template": "Valider : {titre}", "body_template": "## {titre}\n\n{message}"}
    res = c.post(f"{URL}preview/", body, format="json")
    assert res.status_code == 200
    out = res.json()
    assert (
        out["subject"].startswith("Valider : Déployer la version")
        and "<table>" in out["html"]
        and "<h2>" in out["html"]
    )
    assert server.messages == [] and MailOutbox.objects.count() == 0
    assert c.post(f"{URL}preview/", {"subject_template": "", "body_template": "x"}, format="json").status_code == 400
    assert client_for(make_user("lea", ws, Role.ADMIN)).post(f"{URL}preview/", body, format="json").status_code == 403
