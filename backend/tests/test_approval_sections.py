"""Le corps d'une approbation peut être composé de sections (titre, texte, bloc de code, compteur, avertissement), sans vocabulaire de métier."""

from tests.wf_helpers import node, schema
from workflows import approval_sections as sec
from workflows.validation import validate_graph


def test_sections_become_markdown_with_warnings_first_a_summary_table_and_code_blocks():
    md = sec.compose(
        [
            {"title": "Création", "code": ["a", "b", "c"], "text": "Ajouts"},
            {"title": "Suppression", "code": "x\ny", "count": 2},
            {"title": "Note", "warning": "Aucune sauvegarde faite"},
        ]
    )
    assert md.startswith("> **Attention** — Aucune sauvegarde faite")
    assert "| Création | 3 |" in md and "| Suppression | 2 |" in md and "| Note |" not in md
    assert "### Création (3)\n\nAjouts\n\n```\na\nb\nc\n```" in md
    assert "### Note" in md and "```\nx\ny\n```" in md


def test_a_single_counted_section_has_no_table_and_nothing_gives_an_empty_body():
    assert "| Partie |" not in sec.compose([{"title": "Seule", "code": ["a"]}])
    assert sec.compose([]) == ""


def test_the_shape_is_checked():
    assert sec.problems(None) == [] and sec.problems([{"title": "ok", "code": ["a"]}]) == []
    assert sec.problems("x") and sec.problems([{"code": "a"}]) and sec.problems([{"title": "t", "oups": 1}])
    assert sec.problems([{"title": "t"}] * (sec.MAX_SECTIONS + 1))


def test_the_validator_reports_a_bad_section_and_reads_the_expressions_of_the_sections(world):
    ws = world["ws_a"]

    def check(**fields):
        g = {"inputs": schema(), "nodes": [node("a", "approval", title="t", **fields)], "edges": [], "outputs": {}}
        return validate_graph(g, ws)

    assert not [
        i
        for i in check(sections=[{"title": "ok", "code": "{{ inputs.absent }}"}])
        if i["level"] == "error" and i["code"] == "bad_approval"
    ]
    assert any(i["code"] == "bad_reference" for i in check(sections=[{"title": "ok", "code": "{{ foo.bar }}"}]))
    assert any(i["code"] == "bad_approval" for i in check(sections=[{"title": "ok", "nope": 1}]))
    assert not any(i["code"] == "unknown_field" for i in check(sections=[{"title": "ok"}]))
