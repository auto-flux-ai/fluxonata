"""Un champ que l'exécution ne lit pas est signalé (avertissement `unknown_field`), jamais bloquant."""

from tests.wf_helpers import node
from workflows.validation import unknown_field_issues


def names(n):
    return [i["message"].split("«")[1].split("»")[0].strip() for i in unknown_field_issues(n)]


def test_foreach_flags_a_parallelism_field_that_is_not_read():
    n = node(
        "b", "foreach", workflow="x", items="inputs.h", max_iterations=5, concurrency=4, parallel=4, max_parallel=3
    )
    assert names(n) == ["max_parallel", "parallel"]
    assert all(i["level"] == "warning" and i["code"] == "unknown_field" for i in unknown_field_issues(n))


def test_a_clean_step_is_not_flagged():
    ok = node("b", "foreach", workflow="x", items="inputs.h", item_input="h", max_iterations=5, concurrency=4)
    assert unknown_field_issues(ok) == []
    assert unknown_field_issues(node("w", "wait", seconds=1)) == []


def test_approval_reads_title_subject_body_but_not_markdown():
    ok = node("a", "approval", title="t", subject="s", body="b", instructions="i")
    assert unknown_field_issues(ok) == []
    assert names(node("a", "approval", title="t", markdown="x", zzz_champ_bidon=1)) == ["markdown", "zzz_champ_bidon"]


def test_a_typo_on_another_kind_is_flagged_too():
    assert names(node("h", "http", connection="c", path="/", metod="GET")) == ["metod"]
