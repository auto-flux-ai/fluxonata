"""L'étape « Formulaire » : une question posée à la personne qui a lancé, entre des étapes techniques ; retour en arrière et reprise."""

import pytest

from audit.models import AuditEvent
from formbuilder import service as formservice
from formbuilder.models import Form
from runs import ask
from runs.models import WorkflowRun
from tenancy.models import Role
from tests.conftest import client_for, make_user
from tests.wf_helpers import ACTIONS, drain, edge, launch, make_action, node, publish, schema
from workflows.validation import validate

BASE = "/api/v1/workspaces/team-a"


def definition(*fields):
    return {"version": 1, "sections": [{"id": "s1", "title": "Questions", "fields": list(fields)}]}


NOMBRE = {"key": "n", "type": "number", "label": "Nombre", "required": True}
TEXTE = {"key": "note", "type": "text", "label": "Note"}


def make_form(ws, user, slug, *fields):
    form = Form.objects.create(workspace=ws, slug=slug, name=slug, owner=user, draft_definition=definition(*fields))
    formservice.publish(form, user)
    return form


@pytest.fixture
def ws(world):
    ws = world["ws_a"]
    for slug in ACTIONS:
        make_action(ws, slug)
    make_form(ws, world["designer"], "q-un", NOMBRE)
    make_form(ws, world["designer"], "q-deux", TEXTE)
    return ws


def ask_node(nid, form, **kw):
    return node(nid, "ask", name=f"Question {nid}", title=f"Question {nid}", form={"ref": {"form": form}}, **kw)


def flow(ws, world, **ask_kw):
    """q1 (un nombre) → somme (étape technique : n + 1) → q2 (préremplie avec la somme) ; sortie : la somme."""
    nodes = [
        ask_node("q1", "q-un", **ask_kw),
        node("somme", action="add", inputs={"a": "{{ steps.q1.output.answers.n }}", "b": 1}),
        ask_node("q2", "q-deux", prefill={"note": "somme {{ steps.somme.output.sum }}"}, **ask_kw),
    ]
    edges = [edge("q1", "somme"), edge("somme", "q2")]
    v = publish(ws, "diagnostic", nodes, edges, outputs={"sum": "{{ steps.somme.output.sum }}"}, user=world["designer"])
    return drain(launch(ws, v, world["designer"]), until=lambda r: bool(ask.pending(r)), max_rounds=200)


def pending_of(run):
    run.refresh_from_db()
    return ask.pending(run)


def reply(run, user, values, turn=None):
    it = pending_of(run)
    ask.answer(run.pk, user, turn or it.turn, values)
    return drain(run, until=lambda r: bool(ask.pending(r)) or r.status in ("succeeded", "failed"), max_rounds=200)


def test_the_run_waits_for_the_person_and_the_question_carries_the_frozen_form(ws, world):
    run = flow(ws, world)
    it = pending_of(run)
    assert run.status == "running" and it.node_id == "q1" and it.turn == 1 and it.title == "Question q1"
    assert (
        it.definition["sections"][0]["fields"][0]["key"] == "n" and "ref" in it.definition
    )  # copie figée, version connue
    run = drain(run, max_rounds=10)  # revenir plus tard ne change rien : la question reste posée
    assert run.status == "running" and pending_of(run).turn == 1


def test_an_answer_goes_on_with_a_technical_step_whose_result_prefills_the_next_question(ws, world):
    run = flow(ws, world)
    run = reply(run, world["designer"], {"n": 4})
    it = pending_of(run)
    assert it.node_id == "q2" and it.turn == 2 and it.prefill == {"note": "somme 5"}
    assert (
        run.steps.get(node_id="q1").output["answers"] == {"n": 4}
        and run.steps.get(node_id="q1").output["answered_by"] == "dana"
    )
    run = reply(run, world["designer"], {"note": "ok"})
    assert run.status == "succeeded" and run.outputs == {"sum": 5}
    assert run.steps.get(node_id="q2").output["answers"] == {"note": "ok"}
    assert AuditEvent.objects.filter(action="ask.answered").count() == 2


def test_only_the_person_who_launched_can_see_or_answer(ws, world):
    run = flow(ws, world)
    other = make_user("olga", ws, Role.DESIGNER)
    c = client_for(other)
    assert c.get(f"{BASE}/workflow-runs/{run.pk}/ask/").status_code == 404
    assert (
        c.post(f"{BASE}/workflow-runs/{run.pk}/ask/", {"turn": 1, "answers": {"n": 1}}, format="json").status_code
        == 404
    )
    assert c.post(f"{BASE}/workflow-runs/{run.pk}/ask/back/").status_code == 404
    with pytest.raises(ask.AskError) as err:
        ask.answer(run.pk, other, 1, {"n": 1})
    assert err.value.status == 404
    assert pending_of(run).answers is None


def test_the_answer_is_validated_on_the_server_against_the_form(ws, world):
    run = flow(ws, world)
    c = client_for(world["designer"])
    url = f"{BASE}/workflow-runs/{run.pk}/ask/"
    r = c.post(url, {"turn": 1, "answers": {}}, format="json")  # champ obligatoire absent
    assert r.status_code == 422 and r.json()["code"] == "ASK_INVALID"
    assert c.post(url, {"turn": 1, "answers": {"n": "pas un nombre"}}, format="json").status_code == 422
    assert c.post(url, {"turn": 9, "answers": {"n": 1}}, format="json").status_code == 409  # question périmée
    assert c.post(url, {"answers": {"n": 1}}, format="json").status_code == 400
    assert pending_of(run).status == "pending"
    r = c.post(url, {"turn": 1, "answers": {"n": 2, "inconnu": "x"}}, format="json")
    assert r.status_code == 201
    assert run.interactions.get(turn=1).answers == {"n": 2}  # un champ inconnu du formulaire n'est jamais transmis


def test_the_page_reads_the_pending_question_the_history_and_whether_back_is_possible(ws, world):
    run = flow(ws, world)
    c = client_for(world["designer"])
    first = c.get(f"{BASE}/workflow-runs/{run.pk}/ask/").json()
    assert first["pending"]["node"] == "q1" and first["can_back"] is False and first["history"] == []
    run = reply(run, world["designer"], {"n": 4})
    second = c.get(f"{BASE}/workflow-runs/{run.pk}/ask/").json()
    assert second["pending"]["node"] == "q2" and second["can_back"] is True
    assert second["history"] == [{"turn": 1, "node": "q1", "title": "Question q1", "answers": {"n": 4}}]


def test_going_back_asks_the_previous_question_again_with_the_last_answers_and_recomputes_what_follows(ws, world):
    run = flow(ws, world)
    run = reply(run, world["designer"], {"n": 4})
    assert pending_of(run).node_id == "q2"
    c = client_for(world["designer"])
    r = c.post(f"{BASE}/workflow-runs/{run.pk}/ask/back/")
    assert r.status_code == 200
    run = drain(run, until=lambda r: bool(ask.pending(r)), max_rounds=200)
    it = pending_of(run)
    assert (
        it.node_id == "q1" and it.turn == 3 and it.prefill == {"n": 4}
    )  # les dernières réponses reviennent dans le formulaire
    assert not run.steps.filter(node_id__in=["somme", "q2"]).exists()
    statuses = {i.turn: i.status for i in run.interactions.all()}
    assert statuses == {1: "superseded", 2: "superseded", 3: "pending"}  # l'historique reste lisible
    run = reply(run, world["designer"], {"n": 10})
    assert pending_of(run).node_id == "q2" and pending_of(run).prefill == {"note": "somme 11"}  # recalculé
    run = reply(run, world["designer"], {"note": "fin"})
    assert run.status == "succeeded" and run.outputs == {"sum": 11}
    assert AuditEvent.objects.filter(action="ask.back").count() == 1


def test_there_is_no_way_back_from_the_first_question_or_where_the_step_forbids_it(ws, world):
    run = flow(ws, world)
    with pytest.raises(ask.AskError) as err:
        ask.back(run.pk, world["designer"])
    assert err.value.code == "ASK_NO_BACK"
    locked = flow(ws, world, allow_back=False)
    locked = reply(locked, world["designer"], {"n": 1})
    with pytest.raises(ask.AskError) as err:
        ask.back(locked.pk, world["designer"])
    assert err.value.code == "ASK_NO_BACK" and "pas permis" in err.value.message


def test_a_finished_or_cancelled_run_asks_nothing_more(ws, world):
    run = flow(ws, world)
    WorkflowRun.objects.filter(pk=run.pk).update(status="cancelled")
    with pytest.raises(ask.AskError) as err:
        ask.answer(run.pk, world["designer"], 1, {"n": 1})
    assert err.value.code == "ASK_CLOSED"


def test_publishing_freezes_the_form_and_validation_checks_it(ws, world):
    nodes = [ask_node("q1", "q-un")]
    v = publish(ws, "figé", nodes, [], user=world["designer"])
    frozen = next(n for n in v.graph["nodes"] if n["id"] == "q1")["form"]
    assert frozen["ref"] == {"form": "q-un", "version": "1.0.0"} and frozen["sections"]

    def codes(**n):
        graph = {"inputs": schema(), "nodes": [node("q", "ask", **n)], "edges": [], "outputs": {}}
        return {i["code"] for i in validate(graph, ws, "w")}

    assert "missing_form" in codes(title="T")
    assert "unknown_form" in codes(title="T", form={"ref": {"form": "n-existe-pas"}})
    assert "bad_form" in codes(
        title="T",
        form={"version": 1, "sections": [{"id": "s", "title": "S", "fields": [{"key": "x", "type": "inconnu"}]}]},
    )
    assert "bad_ask" in codes(title="T", form={"ref": {"form": "q-un"}}, allow_back="oui")
    ok = codes(title="T", form={"ref": {"form": "q-un"}}, prefill={"n": 1})
    assert not ({"missing_form", "unknown_form", "bad_form", "bad_ask", "unknown_field"} & ok)


def test_a_form_that_is_not_published_cannot_be_attached(ws, world):
    Form.objects.create(
        workspace=ws, slug="brouillon", name="Brouillon", owner=world["designer"], draft_definition=definition(NOMBRE)
    )
    graph = {"inputs": schema(), "nodes": [ask_node("q", "brouillon")], "edges": [], "outputs": {}}
    assert "unknown_form" in {i["code"] for i in validate(graph, ws, "w")}


def test_a_catalog_user_answers_the_questions_of_the_run_they_launched(ws, world):
    cathy = make_user("cathy", ws, Role.CATALOG)
    nodes = [ask_node("q1", "q-un")]
    v = publish(ws, "guide", nodes, [], user=world["designer"])
    run = drain(launch(ws, v, cathy), until=lambda r: bool(ask.pending(r)), max_rounds=100)
    c = client_for(cathy)
    row = c.get(f"{BASE}/catalog-runs/{run.pk}/").json()
    assert row["awaiting_form"] is True
    assert c.get(f"{BASE}/workflow-runs/{run.pk}/ask/").json()["pending"]["node"] == "q1"
    assert (
        c.post(f"{BASE}/workflow-runs/{run.pk}/ask/", {"turn": 1, "answers": {"n": 3}}, format="json").status_code
        == 201
    )
    run = drain(run, max_rounds=100)
    assert run.status == "succeeded" and c.get(f"{BASE}/catalog-runs/{run.pk}/").json()["awaiting_form"] is False


# ---------------------------------------------------------------------------------- le workflow de démonstration
def test_the_demo_command_builds_a_guided_workflow_that_runs_end_to_end(world):
    from django.core.management import call_command

    from tenancy.models import Environment, Membership
    from workflows.models import Workflow

    ws = world["ws_a"]
    ws.slug = "demo"
    ws.save()
    alice = make_user("alice", ws, Role.DESIGNER)
    for slug in ("test", "dev"):
        Environment.objects.get_or_create(workspace=ws, kind=slug, defaults={"name": slug})
    assert Membership.objects.filter(user=alice, workspace=ws).exists()
    call_command("seed_guided_demo")
    call_command("seed_guided_demo")  # idempotent
    wf = Workflow.objects.get(workspace=ws, slug="aide-resolution-reseau")
    assert (
        wf.in_catalog
        and wf.versions.count() == 1
        and Form.objects.filter(workspace=ws, slug__startswith="diag-").count() == 3
    )
    run = drain(launch(ws, wf.versions.get(), alice), until=lambda r: bool(ask.pending(r)), max_rounds=200)
    assert pending_of(run).node_id == "q1"
    run = reply(run, alice, {"symptome": "lenteur", "hote": "srv-app-01", "site": "Lyon"})
    it = pending_of(run)  # une lenteur : le formulaire de lenteur, préremplie avec la mesure
    assert it.node_id == "q2a" and "latence" in it.intro and it.prefill["note"].startswith("Mesure : srv-app-01 (Lyon)")
    run = reply(run, alice, {"moment": "pointe"})
    assert (
        run.status == "succeeded"
        and run.outputs["recommandation"].startswith(
            "La liaison est correcte"
        )  # la mesure simulée de cette machine est bonne
        and "latence" in run.outputs["diagnostic"]
    )
    # une coupure : l'autre formulaire ; retour possible, et la branche suivante change
    other = drain(launch(ws, wf.versions.get(), alice), until=lambda r: bool(ask.pending(r)), max_rounds=200)
    other = reply(other, alice, {"symptome": "coupure", "hote": "srv-app-01", "site": "Paris"})
    assert pending_of(other).node_id == "q2b"
    ask.back(other.pk, alice)
    other = drain(other, until=lambda r: bool(ask.pending(r)), max_rounds=200)
    assert pending_of(other).node_id == "q1" and pending_of(other).prefill["symptome"] == "coupure"
    other = reply(other, alice, {"symptome": "lenteur", "hote": "srv-app-01", "site": "Paris"})
    assert pending_of(other).node_id == "q2a"  # un autre symptôme : une autre branche


def test_the_catalog_says_whether_a_workflow_is_a_guided_path_and_what_step_is_being_worked_on(ws, world):
    cathy = make_user("cathy2", ws, Role.CATALOG)
    run = flow(ws, world)  # q1 → somme → q2 : un parcours guidé
    from workflows.models import Workflow

    wf = Workflow.objects.get(workspace=ws, slug="diagnostic")
    Workflow.objects.filter(pk=wf.pk).update(in_catalog=True)
    plain = publish(
        ws, "simple", [node("e", action="echo", inputs={"value": "x"})], [], user=world["designer"]
    ).workflow
    Workflow.objects.filter(pk=plain.pk).update(in_catalog=True)
    c = client_for(world["designer"])
    assert c.get(f"{BASE}/catalog/diagnostic/").json()["guided"] is True
    assert c.get(f"{BASE}/catalog/simple/").json()["guided"] is False
    assert cathy  # le rôle Catalogue lit la même fiche (droits d'accès au catalogue par groupes : voir test_catalog)
    row = c.get(f"{BASE}/catalog-runs/{run.pk}/").json()
    assert (
        row["awaiting_form"] is True and row["current_step"] == ""
    )  # une question seule est posée : rien n'est « en traitement »
