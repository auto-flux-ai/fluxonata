"""E-mails de la plateforme : notification des approbateurs quand une approbation est demandée.

Le serveur SMTP est unique pour toute l'installation (`tenancy.MailSettings`, réglé par un administrateur de la plateforme). Rien
n'est envoyé par le processus web : une demande d'approbation ne fait qu'ajouter des lignes à la file (`MailOutbox`), que la boucle
de fond envoie avec reprises. Une panne SMTP n'arrête jamais un workflow. Un message par personne : aucun destinataire ne voit
l'adresse des autres. Le serveur est vérifié comme toute sortie réseau (`core.netsec`), TLS obligatoire."""

import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from tenancy import approval_groups
from vault.crypto import VaultError
from workflows import model_md

from . import model_docs, smtp_node
from .models import Approval, MailOutbox, MailSettings

MAX_ATTEMPTS = 5
MAX_MAILS_PER_APPROVAL = 100
TOKENS = ("titre", "objet", "workflow", "demandeur", "groupe", "environnement", "message")
_TOKEN = re.compile(r"\{(" + "|".join(TOKENS) + r")\}")


def render(template: str, values: dict, markdown: bool = False) -> str:
    """Remplace les `{jeton}` connus du modèle, en UNE passe : un jeton écrit dans une valeur (le corps de la demande) reste du texte.
    Dans un message en Markdown, les valeurs d'une ligne (titre, objet, nom…) sont du texte (leurs caractères spéciaux sont neutralisés) ;
    `{message}` est le texte de la demande, déjà écrit en Markdown par l'auteur du workflow : il est mis en forme (le HTML brut y reste du texte)."""

    def value(m):
        v = values.get(m.group(1), "")
        return str(v) if not markdown or m.group(1) == "message" else model_md.escape_value(v)

    return _TOKEN.sub(value, template)


SAMPLE = {
    "titre": "Déployer la version 2.4.1 en production",
    "objet": "Mise en production du portail clients",
    "workflow": "Déploiement du portail",
    "demandeur": "alice",
    "groupe": "approbateurs",
    "environnement": "Production",
    "message": "## Détail\n\n- **Version** : 2.4.1\n- **Fenêtre** : ce soir, 22 h\n\n| Service | Statut |\n|---|---|\n| portail | prêt |\n| api | prêt |\n\nVérifiez la recette avant d'approuver.",
}


def compose(subject_template: str, body_template: str, values: dict) -> dict:
    """Le message tel qu'il part : objet sur une ligne, texte brut et HTML rendus par le même moteur que les modèles de document."""
    source = render(body_template, values, markdown=True)[: smtp_node.MAX_BODY]
    parts = model_docs.mail_parts(source, {})
    return {"subject": _clean_subject(render(subject_template, values)), "text": parts["text"], "html": parts["html"]}


def _values(ap: Approval) -> dict:
    run = ap.step_run.run
    return {
        "titre": ap.title,
        "objet": ap.subject,
        "workflow": run.workflow_version.workflow.name,
        "demandeur": ap.requested_by.username if ap.requested_by else "Un utilisateur",
        "groupe": ap.group_name,
        "environnement": run.environment.name,
        "message": ap.body or ap.instructions,
    }


def _clean_subject(text: str) -> str:
    return " ".join(text.split())[: smtp_node.MAX_SUBJECT] or "Approbation demandée"


def recipients(ap: Approval) -> list[str]:
    """Les personnes à prévenir : membres du groupe d'approbation pouvant approuver, avec une adresse valable, sauf le demandeur
    quand il ne peut pas décider sa propre demande."""
    if ap.group is None:
        return []
    out = []
    for username in approval_groups.eligible_usernames(ap.group):
        user = ap.group.members.filter(username=username).first()
        email = (user.email if user else "").strip()
        if not email or not smtp_node.ADDRESS.match(email) or any(c in email for c in "\r\n"):
            continue
        if user is not None and user.pk == ap.requested_by_id and not ap.allow_self_approval:
            continue
        out.append(email)
    return sorted(set(out))[:MAX_MAILS_PER_APPROVAL]


def enqueue_approval(ap: Approval) -> int:
    """Met en file un message par approbateur (rien si l'envoi n'est pas activé). Ne lève jamais : un workflow ne doit pas échouer
    parce qu'une notification n'a pu être préparée."""
    try:
        cfg = MailSettings.get()
        if not (cfg.enabled and cfg.configured):
            return 0
        mail = compose(cfg.subject_template, cfg.body_template, _values(ap))
        rows = [
            MailOutbox(
                kind="approval",
                approval=ap,
                to_address=to,
                subject=mail["subject"],
                body=mail["text"],
                html=mail["html"],
            )
            for to in recipients(ap)
        ]
        MailOutbox.objects.bulk_create(rows)
        return len(rows)
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger("fluxonata.mail").exception("notification d'approbation non préparée")
        return 0


def enqueue_test(to: str, user) -> MailOutbox:
    to = smtp_node.clean_address(to, "destinataire")
    return MailOutbox.objects.create(
        kind="test",
        to_address=to,
        subject="Essai d'envoi Fluxonata",
        body="Ce message confirme que la plateforme sait envoyer des e-mails avec ce serveur SMTP.",
    )


def _spec(row: MailOutbox) -> dict:
    return {
        "to": [row.to_address],
        "cc": [],
        "subject": row.subject,
        "body": row.body,
        "timeout": 20,
        **({"html": row.html, "images": []} if row.html else {}),
    }


def _cfg(s: MailSettings) -> dict:
    return {
        "host": s.host,
        "port": s.port,
        "tls": s.tls,
        "from_address": s.from_address,
        "from_name": s.from_name,
    }


def deliver_due(now=None) -> int:
    """Envoie la file : 50 messages au plus par passage, chacun verrouillé (plusieurs processus sans doublon), repris avec attente
    croissante, abandonné après `MAX_ATTEMPTS` essais ou dès qu'une erreur est définitive (réglage, adresse refusée)."""
    now, done = now or timezone.now(), 0
    cfg = MailSettings.get()
    ids = list(MailOutbox.objects.filter(status="pending", next_attempt_at__lte=now).values_list("id", flat=True)[:50])
    for pk in ids:
        with transaction.atomic():
            row = MailOutbox.objects.select_for_update(skip_locked=True).filter(pk=pk, status="pending").first()
            if row is None:
                continue
            row.attempts += 1
            ok, error, permanent = _send(cfg, row)
            if ok:
                row.status, row.sent_at, row.last_error = "sent", timezone.now(), ""
                done += 1
            else:
                row.last_error = error[:300]
                if permanent or row.attempts >= MAX_ATTEMPTS:
                    row.status = "failed"
                else:
                    row.next_attempt_at = timezone.now() + timedelta(seconds=min(1800, 30 * 2 ** (row.attempts - 1)))
            row.save()
    return done


_PERMANENT = {
    "SMTP_CONFIG",
    "SMTP_BLOCKED",
    "SMTP_AUTH",
    "SMTP_RECIPIENTS",
    "SMTP_SENDER",
    "SMTP_TLS",
    "CONNECTION_MISSING",
}


def _send(cfg: MailSettings, row: MailOutbox) -> tuple[bool, str, bool]:
    if not (cfg.enabled and cfg.configured):
        return False, "L'envoi d'e-mails n'est pas configuré ou est désactivé.", True
    try:
        secret = cfg.reveal_secret()
    except VaultError:
        return False, "Le mot de passe SMTP est illisible : saisissez-le de nouveau dans les réglages.", True
    out, err = smtp_node.deliver(
        _cfg(cfg), _spec(row), lambda: (cfg.username, secret), audit_target=row, workspace=None
    )
    if err is None:
        return True, "", False
    return False, f"{err['code']} : {err['message']}", err["code"] in _PERMANENT
