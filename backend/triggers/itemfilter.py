"""Filtre d'éléments (flux RSS/Atom, flux continus) : des règles lisibles, combinables, notées, et ÉVOLUTIVES.

Un filtre est un objet versionné :

    {"version": 1,
     "rule": <règle>,                                 # obligatoire pour qu'un élément passe (absente : tout passe)
     "scoring": [{"rule": <règle>, "points": 3}],     # facultatif : des règles qui rapportent (ou retirent) des points
     "min_score": 5}                                  # facultatif : score minimal (0 par défaut)

Une règle est soit une COMBINAISON — `{"all": [règle, …]}`, `{"any": [règle, …]}`, `{"not": règle}` — soit une CONDITION :

    {"field": "title", "op": "contains_any", "value": ["panne", "incident"], "case": false, "accents": false}

`field` : un champ de l'élément (`title`, `summary`, `content`, `text` = titre + résumé + contenu, `link`, `author`, `categories`, `published`…) ou un chemin
pointé (`feed.title`, `enclosures.0.type`). Les textes sont comparés sans tenir compte de la casse ni des accents, sauf `case: true` / `accents: true`.

Ajouter un opérateur = écrire une fonction et l'enregistrer avec `@operator("nom", kind=…)` : la validation, le message d'erreur qui liste les opérateurs et l'explication
« pourquoi cet élément passe » en héritent. Une version inconnue du filtre est refusée, jamais interprétée au hasard.

Sûreté : profondeur et nombre de règles bornés, valeurs bornées, expressions régulières refusées si elles risquent un temps exponentiel (retours arrière imbriqués),
texte comparé tronqué ; le filtre ne lit que l'élément (jamais de secret, de fichier ni de réseau)."""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

VERSION = 1
MAX_DEPTH = 6
MAX_RULES = 60
MAX_VALUE = 200  # caractères d'une valeur de comparaison
MAX_LIST = 50
MAX_TEXT = 20_000  # caractères d'un champ comparés (le reste est ignoré)
MAX_REGEX = 200

OPERATORS: dict[str, dict] = {}


def operator(name: str, kind: str = "text", arity: str = "one"):
    """Enregistre un opérateur. `kind` : text, number, date, any (type du champ attendu) ; `arity` : one (une valeur), list (une liste), none (aucune)."""

    def register(fn):
        OPERATORS[name] = {"fn": fn, "kind": kind, "arity": arity}
        return fn

    return register


# --- lecture d'un champ ----------------------------------------------------------------------------------------------------------
def text_of(item: dict) -> str:
    """Le « texte » d'un élément : titre, résumé, contenu (flux RSS) et données du message (flux continu)."""
    return "\n".join(str(item.get(k) or "") for k in ("title", "summary", "content", "data") if item.get(k))


def read(item: dict, path: str):
    if path == "text":
        return text_of(item)
    cur = item
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def _fold(text: str, case: bool, accents: bool) -> str:
    text = text[:MAX_TEXT]
    if not accents:
        text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return text if case else text.lower()


def _texts(value) -> list[str]:
    """Un champ texte, une liste de textes (catégories) ou un nombre, à comparer comme des textes."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if v is not None]
    return [str(value)]


def _to_number(value):
    try:
        return float(value) if not isinstance(value, bool) else None
    except (TypeError, ValueError):
        return None


def to_datetime(value):
    """Une date ISO 8601 ou RFC 822, en UTC ; None si elle n'est pas lisible."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


# --- opérateurs texte ------------------------------------------------------------------------------------------------------------
class Ctx:
    """Ce qu'un opérateur reçoit : la valeur lue, la valeur de la règle, et les réglages de comparaison."""

    def __init__(self, value, expected, case=False, accents=False, now=None):
        self.value, self.expected, self.case, self.accents = value, expected, case, accents
        self.now = now or datetime.now(UTC)

    def hay(self) -> list[str]:
        return [_fold(t, self.case, self.accents) for t in _texts(self.value)]

    def needles(self) -> list[str]:
        return [
            _fold(str(v), self.case, self.accents)
            for v in (self.expected if isinstance(self.expected, list) else [self.expected])
        ]


@operator("contains")
def _contains(c: Ctx):
    n = c.needles()[0]
    return any(n in h for h in c.hay())


@operator("not_contains")
def _not_contains(c: Ctx):
    return not _contains(c)


@operator("contains_any", arity="list")
def _contains_any(c: Ctx):
    hay = c.hay()
    return any(n in h for n in c.needles() for h in hay)


@operator("contains_all", arity="list")
def _contains_all(c: Ctx):
    hay = c.hay()
    return all(any(n in h for h in hay) for n in c.needles())


@operator("contains_none", arity="list")
def _contains_none(c: Ctx):
    return not _contains_any(c)


@operator("word")
def _word(c: Ctx):
    """Le mot entier (« panne » ne correspond pas à « dépanneur »)."""
    pattern = re.compile(r"(?<!\w)" + re.escape(c.needles()[0]) + r"(?!\w)")
    return any(pattern.search(h) for h in c.hay())


@operator("equals")
def _equals(c: Ctx):
    n = c.needles()[0]
    return any(h == n for h in c.hay())


@operator("not_equals")
def _not_equals(c: Ctx):
    return not _equals(c)


@operator("starts_with")
def _starts(c: Ctx):
    n = c.needles()[0]
    return any(h.startswith(n) for h in c.hay())


@operator("ends_with")
def _ends(c: Ctx):
    n = c.needles()[0]
    return any(h.endswith(n) for h in c.hay())


@operator("in", arity="list")
def _in(c: Ctx):
    needles = set(c.needles())
    return any(h in needles for h in c.hay())


_NESTED = re.compile(
    r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)\s*[+*{]"
)  # un groupe répété qui se répète lui-même : (a+)+, (.*)*, (a|b*)+
_BACKREF = re.compile(r"\\[1-9]|\(\?P=|\(\?\(")


def regex_problem(pattern: str) -> str | None:
    if not isinstance(pattern, str) or not pattern:
        return "une expression non vide est exigée"
    if len(pattern) > MAX_REGEX:
        return f"{MAX_REGEX} caractères au plus"
    if _NESTED.search(pattern) or _BACKREF.search(pattern):
        return "répétitions imbriquées ou références arrière refusées (risque de temps exponentiel)"
    try:
        re.compile(pattern)
    except re.error as exc:
        return f"expression invalide ({exc})"
    return None


@operator("matches")
def _matches(c: Ctx):
    flags = 0 if c.case else re.IGNORECASE
    pattern = re.compile(str(c.expected), flags)
    return any(pattern.search(t[:MAX_TEXT]) for t in _texts(c.value))


@operator("exists", kind="any", arity="none")
def _exists(c: Ctx):
    return c.value not in (None, "", [], {})


@operator("empty", kind="any", arity="none")
def _empty(c: Ctx):
    return c.value in (None, "", [], {})


@operator("longer_than", kind="number")
def _longer(c: Ctx):
    """Texte d'au moins N caractères."""
    n = _to_number(c.expected)
    return n is not None and any(len(t) >= n for t in _texts(c.value))


# --- nombres et dates ------------------------------------------------------------------------------------------------------------
def _num_cmp(c: Ctx, test):
    n, v = _to_number(c.expected), _to_number(c.value)
    return n is not None and v is not None and test(v, n)


@operator("gt", kind="number")
def _gt(c: Ctx):
    return _num_cmp(c, lambda v, n: v > n)


@operator("gte", kind="number")
def _gte(c: Ctx):
    return _num_cmp(c, lambda v, n: v >= n)


@operator("lt", kind="number")
def _lt(c: Ctx):
    return _num_cmp(c, lambda v, n: v < n)


@operator("lte", kind="number")
def _lte(c: Ctx):
    return _num_cmp(c, lambda v, n: v <= n)


def _age_seconds(c: Ctx):
    when = to_datetime(c.value)
    return None if when is None else (c.now - when).total_seconds()


@operator("newer_than", kind="date")
def _newer(c: Ctx):
    """Publié il y a moins de N secondes (une date absente ou illisible ne passe pas)."""
    age, n = _age_seconds(c), _to_number(c.expected)
    return age is not None and n is not None and age <= n


@operator("older_than", kind="date")
def _older(c: Ctx):
    age, n = _age_seconds(c), _to_number(c.expected)
    return age is not None and n is not None and age >= n


# --- validation --------------------------------------------------------------------------------------------------------------------
def _is_condition(rule: dict) -> bool:
    return "field" in rule or "op" in rule


def _check_combo(rule: dict, key: str, path: str, depth: int, count: list, problems: list) -> None:
    children = rule[key] if key != "not" else [rule[key]]
    if not isinstance(children, list) or (key != "not" and not children):
        problems.append((f"{path}.{key}", "une liste non vide de règles est exigée"))
        return
    if len(children) > MAX_LIST:
        problems.append((f"{path}.{key}", f"{MAX_LIST} règles au plus par combinaison"))
        return
    for i, child in enumerate(children):
        _check_rule(child, f"{path}.{key}" if key == "not" else f"{path}.{key}.{i}", depth + 1, count, problems)


def _check_rule(rule, path: str, depth: int, count: list, problems: list) -> None:
    count[0] += 1
    if count[0] > MAX_RULES:
        if count[0] == MAX_RULES + 1:
            problems.append((path, f"{MAX_RULES} règles au plus"))
        return
    if not isinstance(rule, dict):
        problems.append((path, "une règle est un objet"))
        return
    if depth > MAX_DEPTH:
        problems.append((path, f"{MAX_DEPTH} niveaux au plus"))
        return
    combos = [k for k in ("all", "any", "not") if k in rule]
    if combos and (_is_condition(rule) or len(combos) > 1):
        problems.append((path, "une règle est soit une combinaison (all, any, not), soit une condition (field, op)"))
    elif combos:
        _check_combo(rule, combos[0], path, depth, count, problems)
    else:
        _check_condition(rule, path, problems)


def _value_problem(op: str, spec: dict, value, path: str, problems: list) -> None:
    if spec["arity"] == "list":
        listed = isinstance(value, list) and 0 < len(value) <= MAX_LIST
        if not listed or any(not isinstance(v, (str, int, float)) or isinstance(v, bool) for v in value):
            problems.append((f"{path}.value", f"une liste de 1 à {MAX_LIST} valeurs (textes ou nombres)"))
        elif any(len(str(v)) > MAX_VALUE for v in value):
            problems.append((f"{path}.value", f"{MAX_VALUE} caractères au plus par valeur"))
    elif op == "matches":
        if (why := regex_problem(value)) is not None:
            problems.append((f"{path}.value", why))
    elif spec["kind"] in ("number", "date"):
        if _to_number(value) is None:
            problems.append(
                (f"{path}.value", "un nombre est exigé" + (" (secondes)" if spec["kind"] == "date" else ""))
            )
    elif not isinstance(value, (str, int, float)) or isinstance(value, bool) or len(str(value)) > MAX_VALUE:
        problems.append((f"{path}.value", f"un texte de {MAX_VALUE} caractères au plus"))


def _check_condition(rule: dict, path: str, problems: list) -> None:
    op, fld = str(rule.get("op")), rule.get("field")
    spec = OPERATORS.get(op)
    if spec is None:
        problems.append((f"{path}.op", f"opérateur « {op} » inconnu (opérateurs : {', '.join(sorted(OPERATORS))})"))
        return
    if not isinstance(fld, str) or not fld.strip() or len(fld) > 80:
        problems.append((f"{path}.field", "le champ est un nom (ex. title) ou un chemin (ex. feed.title)"))
    if extra := set(rule) - {"field", "op", "value", "case", "accents"}:
        problems.append((path, f"clé(s) inconnue(s) : {', '.join(sorted(extra))}"))
    if spec["arity"] != "none":
        _value_problem(op, spec, rule.get("value"), path, problems)


def _check_scoring(flt: dict, count: list, problems: list) -> None:
    scoring = flt.get("scoring", [])
    if not isinstance(scoring, list) or len(scoring) > MAX_LIST:
        problems.append(("scoring", f"une liste de {MAX_LIST} règles notées au plus"))
        return
    for i, entry in enumerate(scoring):
        if not isinstance(entry, dict) or set(entry) - {"rule", "points"} or "rule" not in entry:
            problems.append((f"scoring.{i}", "{rule, points} est exigé"))
            continue
        points = entry.get("points")
        if not isinstance(points, int) or isinstance(points, bool) or not -100 <= points <= 100:
            problems.append((f"scoring.{i}.points", "un entier de -100 à 100"))
        _check_rule(entry["rule"], f"scoring.{i}.rule", 1, count, problems)


def validate(flt) -> list[dict]:
    """Les problèmes d'un filtre, chacun avec son chemin (`rule.all.1.value`) : liste vide = filtre valable. Un filtre vide (`{}` ou None) est valable : tout passe."""
    if flt in (None, {}):
        return []
    if not isinstance(flt, dict):
        return [{"path": "", "message": "un filtre est un objet"}]
    problems: list = []
    if flt.get("version") != VERSION:
        problems.append(("version", f"version {flt.get('version')!r} non prise en charge (version {VERSION})"))
    if extra := set(flt) - {"version", "rule", "scoring", "min_score"}:
        problems.append(("", f"clé(s) inconnue(s) : {', '.join(sorted(extra))}"))
    count = [0]
    if "rule" in flt:
        _check_rule(flt["rule"], "rule", 1, count, problems)
    _check_scoring(flt, count, problems)
    if "min_score" in flt and (not isinstance(flt["min_score"], int) or isinstance(flt["min_score"], bool)):
        problems.append(("min_score", "un entier"))
    return [{"path": p, "message": m} for p, m in problems]


# --- évaluation ------------------------------------------------------------------------------------------------------------------
@dataclass
class Verdict:
    passed: bool
    score: int = 0
    why: list[str] = field(default_factory=list)


def _label(rule: dict) -> str:
    if _is_condition(rule):
        value = rule.get("value")
        shown = "" if OPERATORS[rule["op"]]["arity"] == "none" else f" {value!r}"
        return f"{rule['field']} {rule['op']}{shown}"
    return "règle"


def _eval(rule: dict, item: dict, now, trace: list[str]) -> bool:
    if "all" in rule:
        return all(
            [_eval(r, item, now, trace) for r in rule["all"]]
        )  # liste complète : la trace dit tout ce qui a joué
    if "any" in rule:
        return any([_eval(r, item, now, trace) for r in rule["any"]])
    if "not" in rule:
        return not _eval(rule["not"], item, now, [])
    spec = OPERATORS[rule["op"]]
    ctx = Ctx(read(item, rule["field"]), rule.get("value"), bool(rule.get("case")), bool(rule.get("accents")), now)
    try:
        ok = bool(spec["fn"](ctx))
    except (re.error, ValueError, TypeError):
        ok = False
    trace.append(("✔ " if ok else "✖ ") + _label(rule))
    return ok


def evaluate(flt, item: dict, now=None) -> Verdict:
    """Le verdict d'un filtre VALIDE sur un élément : passe ou non, score, et les conditions qui ont joué (« ✔ title contains 'panne' »)."""
    if not flt:
        return Verdict(True, 0, [])
    now = now or datetime.now(UTC)
    trace: list[str] = []
    passed = _eval(flt["rule"], item, now, trace) if flt.get("rule") else True
    score = 0
    for entry in flt.get("scoring", []):
        sub: list[str] = []
        if _eval(entry["rule"], item, now, sub):
            score += entry["points"]
            trace.append(f"{entry['points']:+d} {sub[0][2:] if sub else 'règle'}")
    minimum = flt.get("min_score", 0) if flt.get("scoring") or "min_score" in flt else None
    if minimum is not None and score < minimum:
        passed = False
        trace.append(f"✖ score {score} < {minimum}")
    return Verdict(passed, score, trace)


def describe_operators() -> list[dict]:
    """Les opérateurs, pour l'éditeur : nom, type de champ, forme de la valeur."""
    return [{"op": name, "kind": spec["kind"], "arity": spec["arity"]} for name, spec in sorted(OPERATORS.items())]
