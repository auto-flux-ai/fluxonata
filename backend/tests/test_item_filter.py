"""Le filtre d'éléments : opérateurs, combinaisons, notes, validation stricte, expressions régulières bornées, évolutivité."""

from datetime import UTC, datetime, timedelta

import pytest

from triggers import itemfilter as f

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
ITEM = {
    "id": "a1",
    "title": "Panne majeure sur le réseau Paris",
    "summary": "Un incident touche le cœur de réseau depuis 10 h.",
    "content": "",
    "link": "https://exemple.test/a1",
    "author": "Équipe exploitation",
    "categories": ["Réseau", "Incident"],
    "published": (NOW - timedelta(hours=2)).isoformat(),
    "feed": {"title": "Statut"},
}


def passes(rule, item=ITEM):
    return f.evaluate({"version": 1, "rule": rule}, item, NOW).passed


def cond(op, value=None, field="title", **kw):
    return {"field": field, "op": op, **({} if value is None else {"value": value}), **kw}


@pytest.mark.parametrize(
    "rule, expected",
    [
        (cond("contains", "panne"), True),  # sans tenir compte de la casse
        (cond("contains", "PANNE", case=True), False),
        (cond("contains", "reseau"), True),  # ni des accents
        (cond("contains", "reseau", accents=True), False),
        (cond("not_contains", "sécurité"), True),
        (cond("contains_any", ["orage", "panne"]), True),
        (cond("contains_all", ["panne", "paris"]), True),
        (cond("contains_all", ["panne", "lyon"]), False),
        (cond("contains_none", ["lyon", "orage"]), True),
        (cond("word", "panne"), True),
        (cond("word", "pann"), False),  # le mot entier
        (cond("equals", "panne majeure sur le réseau paris"), True),
        (cond("starts_with", "panne"), True),
        (cond("ends_with", "paris"), True),
        (cond("in", ["réseau", "sécurité"], field="categories"), True),  # une liste de textes
        (cond("contains", "incident", field="categories"), True),
        (cond("contains", "incident", field="text"), True),  # titre + résumé + contenu
        (cond("contains", "statut", field="feed.title"), True),  # chemin pointé
        (cond("contains", "x", field="categories.0"), False),
        (cond("matches", r"panne\s+(majeure|mineure)"), True),
        (cond("matches", r"^incident"), False),
        (cond("exists", field="link"), True),
        (cond("exists", field="absent"), False),
        (cond("empty", field="content"), True),
        (cond("newer_than", 3 * 3600, field="published"), True),
        (cond("newer_than", 3600, field="published"), False),
        (cond("older_than", 3600, field="published"), True),
        (cond("newer_than", 3600, field="absent"), False),  # une date absente ne passe pas
        (cond("longer_than", 20), True),
        (cond("gt", 5, field="feed.nb"), False),  # nombre absent
    ],
)
def test_each_operator(rule, expected):
    assert passes(rule) is expected


def test_combinations_nest_and_the_trace_says_what_played():
    rule = {
        "all": [
            {"any": [cond("contains", "panne"), cond("contains", "orage")]},
            {"not": cond("contains", "test", field="text")},
            cond("newer_than", 86400, field="published"),
        ]
    }
    v = f.evaluate({"version": 1, "rule": rule}, ITEM, NOW)
    assert v.passed and "✔ title contains 'panne'" in v.why
    assert not f.evaluate(
        {"version": 1, "rule": {"all": [cond("contains", "panne"), cond("contains", "lyon")]}}, ITEM, NOW
    ).passed
    assert f.evaluate({"version": 1, "rule": {"not": cond("contains", "lyon")}}, ITEM, NOW).passed


def test_scoring_adds_points_and_a_minimum_score_decides():
    flt = {
        "version": 1,
        "rule": cond("contains", "réseau", field="text"),
        "scoring": [
            {"rule": cond("contains", "panne"), "points": 3},
            {"rule": cond("contains", "majeure"), "points": 2},
            {"rule": cond("contains", "test"), "points": -5},
        ],
        "min_score": 5,
    }
    v = f.evaluate(flt, ITEM, NOW)
    assert v.passed and v.score == 5 and any(line.startswith("+3 ") for line in v.why)
    low = f.evaluate({**flt, "min_score": 6}, ITEM, NOW)
    assert not low.passed and "✖ score 5 < 6" in low.why
    assert (
        f.evaluate(
            {"version": 1, "scoring": [{"rule": cond("contains", "x"), "points": 1}], "min_score": 1}, ITEM, NOW
        ).passed
        is False
    )


def test_an_empty_filter_lets_everything_pass_and_a_filter_without_rule_only_scores():
    assert f.evaluate({}, ITEM).passed and f.evaluate(None, ITEM).passed
    assert f.validate({}) == [] and f.validate(None) == []


@pytest.mark.parametrize(
    "flt, fragment",
    [
        ({"version": 2, "rule": cond("contains", "x")}, "version 2"),
        ({"version": 1, "rule": cond("regarde", "x")}, "inconnu"),
        ({"version": 1, "rule": {"field": "title", "op": "contains"}}, "texte"),
        ({"version": 1, "rule": cond("contains_any", "pas une liste")}, "liste"),
        ({"version": 1, "rule": cond("contains_any", [])}, "liste"),
        ({"version": 1, "rule": cond("gt", "abc")}, "nombre"),
        ({"version": 1, "rule": cond("matches", "(a+)+b")}, "exponentiel"),
        ({"version": 1, "rule": cond("matches", r"(a)\1")}, "exponentiel"),
        ({"version": 1, "rule": cond("matches", "x" * 300)}, "caractères"),
        ({"version": 1, "rule": cond("matches", "[")}, "invalide"),
        ({"version": 1, "rule": {"all": []}}, "non vide"),
        ({"version": 1, "rule": {"all": [cond("contains", "x")], "field": "title"}}, "soit"),
        ({"version": 1, "rule": {"all": [cond("contains", "x")], "any": [cond("contains", "y")]}}, "soit"),
        ({"version": 1, "rule": {**cond("contains", "x"), "bizarre": 1}}, "inconnue"),
        ({"version": 1, "rule": cond("contains", "x"), "extra": 1}, "inconnue"),
        ({"version": 1, "rule": cond("contains", "x" * 500)}, "caractères"),
        ({"version": 1, "rule": cond("contains", "x", field="")}, "champ"),
        ({"version": 1, "scoring": [{"rule": cond("contains", "x"), "points": 500}]}, "-100"),
        ({"version": 1, "scoring": [{"points": 1}]}, "exigé"),
        ({"version": 1, "min_score": "deux"}, "entier"),
        ("pas un objet", "objet"),
        ({"version": 1, "rule": [cond("contains", "x")]}, "objet"),
    ],
)
def test_validation_refuses_what_cannot_work_and_names_where(flt, fragment):
    problems = f.validate(flt)
    assert problems and any(fragment in p["message"] for p in problems), problems


def test_depth_and_size_are_bounded():
    rule = cond("contains", "x")
    for _ in range(f.MAX_DEPTH + 1):
        rule = {"not": rule}
    assert any("niveaux" in p["message"] for p in f.validate({"version": 1, "rule": rule}))
    wide = {"all": [cond("contains", str(i)) for i in range(f.MAX_LIST)]}
    many = {"version": 1, "rule": {"all": [wide, wide]}}
    assert any("règles au plus" in p["message"] for p in f.validate(many))


def test_the_paths_of_problems_point_at_the_faulty_rule():
    flt = {"version": 1, "rule": {"all": [cond("contains", "ok"), {"any": [cond("contains", "ok"), cond("gt", "x")]}]}}
    assert f.validate(flt)[0]["path"] == "rule.all.1.any.1.value"


def test_a_regex_that_could_take_forever_is_never_run_and_long_texts_are_cut():
    bad = {"version": 1, "rule": cond("matches", "(a+)+$")}
    assert f.validate(bad)
    long_item = {"title": "a" * 100_000 + "!"}
    assert (
        f.evaluate({"version": 1, "rule": cond("matches", "a+!")}, long_item, NOW).passed is False
    )  # le texte est tronqué avant la comparaison


def test_a_new_operator_is_one_registered_function_and_validation_follows():
    @f.operator("starts_with_digit")
    def _digit(c):
        return any(t[:1].isdigit() for t in c.hay())

    try:
        flt = {"version": 1, "rule": {"field": "title", "op": "starts_with_digit", "value": "x"}}
        assert f.validate(flt) == [] and not f.evaluate(flt, ITEM, NOW).passed
        assert f.evaluate(flt, {"title": "2026 en bref"}, NOW).passed
        assert "starts_with_digit" in {o["op"] for o in f.describe_operators()}
    finally:
        del f.OPERATORS["starts_with_digit"]


def test_dates_accept_iso_and_rfc822():
    assert f.to_datetime("Mon, 01 Dec 2026 10:00:00 GMT") == datetime(2026, 12, 1, 10, tzinfo=UTC)
    assert f.to_datetime("2026-12-01T10:00:00Z") == datetime(2026, 12, 1, 10, tzinfo=UTC)
    assert f.to_datetime("hier") is None and f.to_datetime("") is None and f.to_datetime(None) is None
