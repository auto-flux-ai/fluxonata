"""Validation d'une étape script : liaisons, sorties, noms réservés, analyse statique du code Python."""

import ast
import keyword
import re

from .issues import issue
from .validation_data import IDENT, JS_RESERVED, MAX_SCRIPT, RESERVED, SCRIPT_LANGUAGES, VAR_TYPES

CONTEXT_ROOTS = {"steps"}  # a script gets `inputs` and `vars`, but never the outputs of other steps


def _script_reads_context(nid, used, issues):
    """A script sees `inputs`, `vars` and its bindings, not `steps`: reading it directly fails at run time."""
    for root in sorted(used):
        issues.append(
            issue(
                nid,
                "script_reads_context",
                f"Le script lit « {root} » directement, mais un script ne voit pas les sorties des autres étapes : "
                "il ne reçoit que inputs, vars et ses liaisons. Ajoutez une liaison (ex. resultats = {{ steps.etape.output.champ }}) et utilisez cette variable.",
            )
        )


def _python_names(tree) -> tuple[set, set]:
    """(names the code may read, names it assigns) — deliberately generous (any scope) so a hit is a real mistake."""
    import builtins

    stored, defined = set(), set(dir(builtins))
    for x in ast.walk(tree):
        if isinstance(x, ast.Name) and isinstance(x.ctx, (ast.Store, ast.Del)):
            stored.add(x.id)
        elif isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(x.name)
        elif isinstance(x, ast.arg):
            defined.add(x.arg)
        elif isinstance(x, (ast.Import, ast.ImportFrom)):
            defined.update((a.asname or a.name).split(".")[0] for a in x.names)
        elif isinstance(x, ast.ExceptHandler) and x.name:
            defined.add(x.name)
        elif isinstance(x, ast.MatchAs) and x.name:
            defined.add(x.name)
        elif isinstance(x, ast.MatchStar) and x.name:
            defined.add(x.name)
    return defined | stored, stored


def _script_static_checks(nid, lang, code, tree, bound, outputs, issues):
    """Mistakes a model (or a hurried person) makes in scripts, found without running anything: names that exist
    nowhere, declared outputs the code never sets."""
    if tree is not None:
        known, stored = _python_names(tree)
        known |= bound | {"System", "inputs", "vars"} | CONTEXT_ROOTS  # `steps` has its own, clearer message
        loaded = {x.id for x in ast.walk(tree) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)}
        for name in sorted(loaded - known):
            issues.append(
                issue(
                    nid,
                    "script_undefined_name",
                    f"Le script utilise « {name} » qui n'est défini nulle part : déclarez-le dans les liaisons "
                    "(entrées) ou affectez-le avant de l'utiliser.",
                )
            )
        assigned = stored
    elif lang == "javascript":
        assigned = {
            o
            for o in outputs
            if re.search(rf"(?<![\w.$])(?:(?:let|const|var)\s+)?{re.escape(o)}\s*(?:[-+*/]?=)(?!=)", code)
            or re.search(rf"\b(?:let|const|var)\s+{re.escape(o)}\b", code)
        }
    else:
        return
    for o in outputs:
        if o not in assigned:
            issues.append(
                issue(
                    nid,
                    "script_output_not_set",
                    f"La sortie « {o} » est déclarée mais le script ne l'affecte jamais : écrivez {o} = … dans le code.",
                )
            )


def _python_script_issues(nid, code, issues):
    """Syntax and context-use findings of a Python script; returns its syntax tree (None when unreadable)."""
    try:
        tree = ast.parse(code)  # syntax only: never executed here
    except SyntaxError as exc:
        tree = None
        issues.append(issue(nid, "script_syntax", f"Erreur de syntaxe ligne {exc.lineno} : {exc.msg}."))
    else:
        used = {x.id for x in ast.walk(tree) if isinstance(x, ast.Name) and x.id in CONTEXT_ROOTS}
        _script_reads_context(nid, used, issues)
        dotted = {
            x.value.id
            for x in ast.walk(tree)
            if isinstance(x, ast.Attribute)
            and isinstance(x.ctx, ast.Load)
            and isinstance(x.value, ast.Name)
            and x.value.id in ("inputs", "vars")
        }
        writes = {
            x.value.id
            for x in ast.walk(tree)
            if isinstance(x, (ast.Attribute, ast.Subscript))
            and isinstance(x.ctx, (ast.Store, ast.Del))
            and isinstance(x.value, ast.Name)
            and x.value.id in ("inputs", "vars")
        }
        for root in sorted(writes):
            issues.append(
                issue(
                    nid,
                    "script_writes_context",
                    f"Le script écrit dans « {root} » : sans effet (lecture seule). Pour transmettre une valeur, "
                    "déclarez-la dans les sorties du script et affectez-la.",
                )
            )
        for root in sorted(dotted):  # in Python they are dictionaries: inputs.x raises AttributeError
            issues.append(
                issue(
                    nid,
                    "script_dict_access",
                    f"En Python, « {root} » est un dictionnaire : écrivez {root}['nom'] (ou {root}.get('nom')), "
                    f"pas {root}.nom.",
                )
            )
    return tree


def _script_binding_names(nid, n, lang, issues) -> set:
    names = set()
    for k in n.get("bindings") or {}:
        if (
            not IDENT.match(k)
            or k in RESERVED
            or (lang == "python" and keyword.iskeyword(k))
            or (lang == "javascript" and k in JS_RESERVED)
        ):
            issues.append(issue(nid, "bad_binding", f"Nom de variable d'entrée invalide ou réservé : {k}."))
        names.add(k)
    return names


def _script_outputs(nid, n, names, issues) -> dict:
    outs = {}
    for o in n.get("outputs") or []:
        name, t = (
            (o.get("name") if isinstance(o, dict) else None),
            (o.get("type", "string") if isinstance(o, dict) else None),
        )
        if not isinstance(name, str) or not IDENT.match(name) or name in RESERVED or name in names or name in outs:
            issues.append(issue(nid, "bad_output", f"Nom de sortie invalide, réservé ou en double : {name!r}."))
        elif t not in VAR_TYPES:
            issues.append(issue(nid, "bad_output", f"Type de sortie inconnu pour {name} : {t}."))
        else:
            outs[name] = {"type": t}
    return outs


def _validate_script(n, issues):
    """A script task: language, code, bound variables and typed outputs. Returns {output: schema} for downstream checks."""
    nid = n["id"]
    if n.get("ai_review"):
        issues.append(
            issue(
                nid,
                "ai_review_required",
                "Script écrit par l'IA : relisez le code, testez-le, puis confirmez « J'ai relu ce code » dans l'éditeur de script.",
            )
        )
    lang, code = n.get("language"), n.get("script", "")
    tree = None
    if lang not in SCRIPT_LANGUAGES:
        issues.append(issue(nid, "bad_language", "Langage de script inconnu (python ou javascript)."))
    if not isinstance(code, str) or not code.strip():
        issues.append(issue(nid, "empty_script", "Le script est vide."))
    elif len(code) > MAX_SCRIPT:
        issues.append(issue(nid, "script_too_large", "Le script dépasse 100 Ko."))
    elif lang == "python":
        tree = _python_script_issues(nid, code, issues)
    elif lang == "javascript":
        _script_reads_context(nid, set(re.findall(r"\bsteps\s*[.\[]", code)), issues)
    names = _script_binding_names(nid, n, lang, issues)
    outs = _script_outputs(nid, n, names, issues)
    if (
        isinstance(code, str)
        and code.strip()
        and len(code) <= MAX_SCRIPT
        and (tree is not None or lang == "javascript")
    ):
        _script_static_checks(nid, lang, code, tree, names, list(outs), issues)
    t = n.get("timeout_seconds", 60)
    if not isinstance(t, int) or not 1 <= t <= 600:
        issues.append(issue(nid, "bad_timeout", "Délai du script : 1 à 600 secondes."))
    return outs
