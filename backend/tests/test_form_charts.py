"""Bloc « graphique » d'un formulaire : définition vérifiée, aucune valeur soumise, données du workflow assainies avant d'être stockées."""

import pytest

from runs import ask
from tests.test_ask_node import ask_node, definition, drain, launch, make_form, publish
from tests.wf_helpers import ACTIONS, make_action
from triggers import formengine


@pytest.fixture
def ws(world):
    for slug in ACTIONS:
        make_action(world["ws_a"], slug)
    return world["ws_a"]


ROWS = [{"mois": "Jan", "ventes": 3, "couts": 2}, {"mois": "Fév", "ventes": 5, "couts": 4}]


def chart(**kw):
    return {
        "key": "ventes_graph",
        "type": "chart",
        "label": "Ventes",
        "chart": {"kind": "bar", "x": "mois", "y": ["ventes", "couts"], **kw},
    }


def problems(*fields):
    return formengine.check_definition(definition(*fields))


@pytest.mark.parametrize("kind", formengine.CHART_KINDS)
def test_every_kind_of_chart_is_accepted_with_rows_written_in_the_form(kind):
    y = ["ventes"] if kind in ("scatter", "pie") else ["ventes", "couts"]
    assert problems(chart(kind=kind, y=y, rows=ROWS)) == {}


def test_a_chart_needs_no_title_but_a_form_with_only_charts_has_no_data_field():
    field = {**chart(), "label": ""}
    assert problems(field) == {}
    assert list(formengine.data_fields(definition(field))) == []


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "3d"},
        {"kind": "bar", "x": ""},
        {"kind": "bar", "y": ["a"] * 9},
        {"kind": "pie", "y": ["a", "b"]},
        {"kind": "scatter", "y": ["a", "b"]},
        {"kind": "bar", "donut": True},
        {"kind": "pie", "stacked": True},
        {"kind": "bar", "unit": "x" * 13},
        {"kind": "bar", "rows": "pas une liste"},
        {"kind": "bar", "rows": [{"a": 1}] * 201},
        {"kind": "bar", "rows": [{"a": [1, 2]}]},
        {"kind": "bar", "rows": [{"a": {"b": 1}}]},
        {"kind": "bar", "rows": [{"a": float("inf")}]},
        {"kind": "bar", "rows": [{f"c{i}": 1 for i in range(21)}]},
        {"kind": "bar", "script": "alert(1)"},
    ],
)
def test_a_badly_formed_chart_is_refused(bad):
    out = problems({"key": "g", "type": "chart", "label": "G", "chart": bad})
    assert out, bad


def test_only_a_chart_may_carry_a_chart_configuration_and_a_chart_needs_one():
    assert problems({"key": "t", "type": "paragraph", "label": "x", "chart": {"kind": "bar"}})
    assert problems({"key": "g", "type": "chart", "label": "G"})
    assert problems({"key": "g", "type": "chart", "label": "G", "chart": {"kind": "bar"}, "required": True})


def test_a_chart_has_no_value_so_nothing_sent_for_it_gets_through():
    d = definition({"key": "n", "type": "number", "label": "N"}, chart(rows=ROWS))
    values, errors = formengine.validate_submission(d, {"n": 1, "ventes_graph": [{"x": 1}]})
    assert errors == {} and values == {"n": 1}


def test_what_the_workflow_computes_for_a_chart_is_reduced_to_bounded_flat_rows():
    dirty = (
        [{"a": 1, "b": "x" * 500, "c": {"deep": 1}, "d": [1], "e": float("nan")}]
        + ["pas une ligne"]
        + [{"a": i} for i in range(400)]
    )
    clean = formengine.clean_chart_rows(dirty)
    assert len(clean) == 199 and clean[0] == {"a": 1, "b": "x" * 200} and clean[1] == {"a": 0}
    assert formengine.clean_chart_rows({"a": 1}) == [] and formengine.clean_chart_rows("x") == []


def test_the_rows_computed_for_a_question_reach_its_chart_cleaned(ws, world):
    make_form(ws, world["designer"], "q-graphe", {"key": "note", "type": "text", "label": "Note"}, chart())
    hostile = [{"mois": "Jan", "ventes": 3, "x": {"deep": 1}}] * 300
    nodes = [ask_node("g", "q-graphe", prefill={"ventes_graph": hostile, "note": "ok"})]
    v = publish(ws, "graphe", nodes, [], user=world["designer"])
    run = drain(launch(ws, v, world["designer"]), until=lambda r: bool(ask.pending(r)), max_rounds=200)
    run.refresh_from_db()
    it = ask.pending(run)
    assert it.prefill["note"] == "ok"
    assert len(it.prefill["ventes_graph"]) == 200 and it.prefill["ventes_graph"][0] == {"mois": "Jan", "ventes": 3}
    assert any(
        f["type"] == "chart" for f in it.definition["sections"][0]["fields"]
    )  # le bloc est dans la définition figée
