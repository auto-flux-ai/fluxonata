"""Le nettoyage de ce que le modèle écrit (étapes, scripts, schémas de sortie) : seuls les champs que la plateforme connaît sont
gardés, bornés et typés ; l'existence d'une connexion et les paramètres obligatoires restent l'affaire du validateur."""

import ast
import json
import re

from workflows.validation import IDENT, MAX_CASES, MAX_FOREACH, RESERVED, RESERVED_LABELS

from .plan import slug_id
from .step_keys import STEP_KEYS

MAX_DRAFT_SCRIPT = 20_000


def _spans(source: str, edits: list) -> str:
    """Apply (lineno, col, end_lineno, end_col, text) replacements (ast positions: 1-based lines, UTF-8 byte columns)."""
    lines = [ln.encode() for ln in source.split("\n")]
    for l1, c1, l2, c2, text in sorted(edits, reverse=True):
        head, tail = lines[l1 - 1][:c1], lines[l2 - 1][c2:]
        lines[l1 - 1 : l2] = [head + text.encode() + tail]
    return b"\n".join(lines).decode()


def _list_of(d: dict, key: str) -> list:
    """`d[key]` si c'est une liste, sinon une liste vide (sortie de modèle : rien n'est garanti)."""
    value = d.get(key)
    return value if isinstance(value, list) else []


def _dict_of(d: dict, key: str) -> dict:
    """`d[key]` si c'est un objet, sinon un objet vide."""
    value = d.get(key)
    return value if isinstance(value, dict) else {}


def _python_fixes(tree, declared: set, var_for) -> list[tuple[int, int, int, int, str]]:
    """Source spans of a Python script to rewrite (see `_autofix_script`)."""
    edits: list[tuple[int, int, int, int, str]] = []
    for x in ast.walk(tree):
        if not isinstance(x, ast.Attribute) or x.end_lineno is None or x.end_col_offset is None:
            continue
        mid = x.value
        if (
            isinstance(mid, ast.Attribute)
            and mid.attr == "output"
            and isinstance(mid.value, ast.Attribute)
            and isinstance(mid.value.value, ast.Name)
            and mid.value.value.id == "steps"
        ):
            edits.append((x.lineno, x.col_offset, x.end_lineno, x.end_col_offset, var_for(mid.value.attr, x.attr)))
        elif isinstance(mid, ast.Name) and mid.id in ("inputs", "vars") and isinstance(x.ctx, ast.Load):
            edits.append((x.lineno, x.col_offset, x.end_lineno, x.end_col_offset, f"{mid.id}['{x.attr}']"))
    for x in ast.walk(tree):  # outputs['total'] = v  (the output IS the variable `total`)
        if not isinstance(x, ast.Subscript):
            continue
        key = x.slice
        if (
            isinstance(x.ctx, ast.Store)
            and isinstance(x.value, ast.Name)
            and x.value.id == "outputs"
            and isinstance(key, ast.Constant)
            and key.value in declared
            and x.end_lineno is not None
            and x.end_col_offset is not None
        ):
            edits.append((x.lineno, x.col_offset, x.end_lineno, x.end_col_offset, str(key.value)))
    return edits


def _autofix_script(d: dict) -> dict:
    """Mechanical mistakes models keep making in scripts, repaired by rule rather than by asking again:
    - `steps.<id>.output.<champ>` is not visible to a script: it becomes a bound variable (the binding is added);
    - in Python `inputs`/`vars` are dictionaries: `inputs.nom` becomes `inputs['nom']`.
    Only unambiguous patterns are touched; anything else is left for the validator to report."""
    code, binds = d["script"], dict(d["bindings"])
    taken = set(binds) | {o["name"] for o in d["outputs"]}

    def var_for(step: str, field: str) -> str:
        expr = "{{ steps." + step + ".output." + field + " }}"
        for k, v in binds.items():
            if v == expr:
                return k
        base = re.sub(r"\W", "_", f"{step}_{field}")
        name, i = base, 2
        while name in taken or name in code:
            name, i = f"{base}_{i}", i + 1
        taken.add(name)
        binds[name] = expr
        return name

    if d["language"] == "python":
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return d
        edits = _python_fixes(tree, {o["name"] for o in d["outputs"]}, var_for)
        if edits:
            code = _spans(code, edits)
    else:
        code = re.sub(
            r"\bsteps\.([A-Za-z_]\w*)\.output\.([A-Za-z_]\w*)", lambda m: var_for(m.group(1), m.group(2)), code
        )
    return {**d, "script": code, "bindings": binds}


def _draft_script(n: dict) -> dict:
    """A script written by a model is untrusted code: only known fields survive, and it is flagged `ai_review` so the
    workflow cannot be published until a person has read it (validation rule `ai_review_required`)."""
    outs = [
        {"name": str(o["name"])[:60], "type": o.get("type") if isinstance(o.get("type"), str) else "string"}
        for o in _list_of(n, "outputs")[:10]
        if isinstance(o, dict) and isinstance(o.get("name"), str)
    ]
    binds = _dict_of(n, "bindings")
    timeout = n.get("timeout_seconds")
    return _autofix_script(
        {
            "language": n.get("language") if n.get("language") in ("python", "javascript") else "python",
            "script": str(n.get("script", ""))[:MAX_DRAFT_SCRIPT],
            "bindings": {  # a binding named like a reserved root (steps, inputs, vars, System) is invalid by construction
                str(k)[:60]: v if isinstance(v, str) else json.dumps(v)
                for k, v in list(binds.items())[:20]
                if str(k) not in RESERVED and IDENT.match(str(k))
            },
            "outputs": outs,
            "timeout_seconds": timeout if isinstance(timeout, int) and 1 <= timeout <= 600 else 60,
            "ai_review": True,
        }
    )


def _bare_expr(expr: str) -> str:
    """Models wrap condition expressions in {{ }} (the template syntax): conditions take the bare expression."""
    return re.sub(r"\{\{\s*(.*?)\s*\}\}", r"\1", expr.strip())


def _output_schema(raw) -> dict:
    """The format an AI step must answer in. Models write it as {"resume": "string"} or {"resume": {"type": "string"}}
    instead of a JSON schema: accept those shorthands (every field required), keep a real schema as it is."""
    if not isinstance(raw, dict) or len(json.dumps(raw)) > 8000:
        return {}
    if isinstance(raw.get("properties"), dict):
        return {"type": "object", **raw}
    kinds = {"string", "integer", "number", "boolean", "array", "object"}
    props = {}
    for k, v in raw.items():
        if not isinstance(k, str) or k in ("type", "required"):
            return raw if raw.get("type") == "object" else {}
        if isinstance(v, str) and v.lower() in kinds:
            props[k] = {"type": v.lower()}
        elif isinstance(v, dict) and isinstance(v.get("type"), str):
            props[k] = v
        else:
            return {}
    return {"type": "object", "properties": props, "required": list(props)} if props else {}


DEFAULT_NAMES = {
    "action": "Action",
    "condition": "Décision",
    "switch": "Choix multiple",
    "join": "Jonction",
    "script": "Tâche script",
    "wait": "Attente",
    "approval": "Approbation",
    "throw": "Exception",
    "subworkflow": "Workflow",
    "foreach": "Pour chaque",
    "ai": "Étape IA",
    "http": "Requête HTTP",
    "transform": "Transformation",
}


def _clean_retry(raw) -> dict | None:
    """Automatic retries the platform supports on actions, scripts and AI steps: 2 to 5 attempts, a delay between them."""
    if not isinstance(raw, dict):
        return None
    attempts = _int_between(raw.get("max_attempts"), 1, 5)
    if not attempts or attempts < 2:
        return None
    delay = _int_between(raw.get("backoff_seconds"), 1, 3600) or 5
    return {"max_attempts": attempts, "backoff_seconds": delay, "jitter": 1}


def _clean_node(n: dict) -> dict:
    name = str(n.get("name") or "").strip()[:100] or DEFAULT_NAMES[n["type"]]
    clean = {"id": n.get("id"), "type": n["type"], "name": name}
    if n["type"] == "action":
        clean.update(action=n.get("action"), inputs=n.get("inputs") if isinstance(n.get("inputs"), dict) else {})
    elif n["type"] == "script":
        clean.update(_draft_script(n))
    elif n["type"] == "condition":
        clean["expr"] = _bare_expr(str(n.get("expr", "")))[:300]
    elif n["type"] == "switch":
        clean["cases"] = _clean_cases(n.get("cases"))
    elif n["type"] in STEP_KEYS:
        clean.update(_clean_step(n))
    if n["type"] == "http":
        clean["mode"] = "test"  # what the assistant writes never sends anything until a person switches it to « réel »
    if n["type"] in ("action", "script", "ai", "http") and (retry := _clean_retry(n.get("retry"))):
        clean["retry"] = retry
    return clean


def _clean_cases(raw) -> list:
    """The cases of a multi-way choice: an id (what labels its exit) and a condition, in order; ids made valid and unique."""
    out: list[dict] = []
    seen: set[str] = set()
    for c in (raw if isinstance(raw, list) else [])[:MAX_CASES]:
        if not isinstance(c, dict):
            continue
        cid = slug_id(c.get("id") or c.get("name") or c.get("label"), f"cas_{len(out) + 1}")
        if cid in RESERVED_LABELS or cid in seen:
            cid = slug_id(f"cas_{cid}", f"cas_{len(out) + 1}")
        seen.add(cid)
        out.append({"id": cid, "expr": _bare_expr(str(c.get("expr", "")))[:300]})
    return out


def _text(v, limit: int) -> str:
    return v.strip()[:limit] if isinstance(v, str) else ""


def _int_between(v, low: int, high: int):
    return min(max(v, low), high) if isinstance(v, int) and not isinstance(v, bool) else None


def _approval_fields(n: dict) -> dict:
    """What the assistant may write on an approval step: the title, optional instructions, object and Markdown body (bounded)."""
    out = {"title": _text(n.get("title"), 200)}
    for key, limit in (("instructions", 1000), ("subject", 200), ("body", 4000)):
        if _text(n.get(key), limit):
            out[key] = _text(n.get(key), limit)
    return out


def _wait_fields(n: dict) -> dict:
    out = {"seconds": _int_between(n.get("seconds"), 1, 30 * 86400) or 60}
    if isinstance(n.get("until"), str) and n["until"].strip():  # reprise à une date : la durée n'est plus qu'un repli
        out |= {"until": _text(n["until"], 100), "timezone": _text(n.get("timezone"), 40) or "Europe/Paris"}
        out["on_past"] = "now" if n.get("on_past") == "now" else "fail"
    return out


def _clean_step(n: dict) -> dict:
    """Wait, approval, exception, sub-workflow, loop and AI steps: only known fields, bounded. Whether the referenced
    workflow, skill or provider exists is left to the validator every human goes through."""
    t = n["type"]
    out: dict = {}
    inputs = _dict_of(n, "inputs")
    if t == "wait":
        out.update(_wait_fields(n))
    elif t == "approval":
        out.update(_approval_fields(n))
    elif t == "throw":
        out["message"] = _text(n.get("message"), 300)
        if re.fullmatch(r"[A-Z0-9_]{1,40}", str(n.get("code") or "")):
            out["code"] = n["code"]
    elif t in ("subworkflow", "foreach"):
        out.update(workflow=_text(n.get("workflow"), 100), inputs=inputs)
        if t == "foreach":
            out["items"] = _bare_expr(_text(n.get("items"), 300))
            if isinstance(n.get("item_input"), str) and IDENT.match(n["item_input"]):
                out["item_input"] = n["item_input"]
            if (mx := _int_between(n.get("max_iterations"), 1, MAX_FOREACH)) is not None:
                out["max_iterations"] = mx
            out["concurrency"] = _int_between(n.get("concurrency"), 1, 10) or 1
    elif t == "http":
        out.update(_clean_http(n))
    elif t == "transform":
        out.update(_clean_transform(n))
    elif t == "ai":
        out.update(provider=_text(n.get("provider"), 60), inputs=inputs)
        if _text(n.get("skill"), 100):
            out["skill"] = _text(n.get("skill"), 100)
        else:
            out["prompt"] = _text(n.get("prompt"), 4000)
            out["output_schema"] = _output_schema(n.get("output_schema"))
    return out


def _connections_context(workspace) -> list:
    from vault.models import Connection

    kinds = ("http_bearer", "api_key", "basic", "oauth2_client", "oauth2_code", "aws_sigv4")
    return [
        {"name": c.name, "kind": c.kind, "base_url": (c.config or {}).get("base_url", "")[:80]}
        for c in Connection.objects.filter(workspace=workspace, kind__in=kinds).order_by("name")[:30]
    ]


def _integrations_context() -> list:
    """Compact view of the integrations catalogue for the model: operations with their parameter names (required first)."""
    from catalog import integrations

    return [
        {
            "slug": i["slug"],
            "name": i["name"],
            "operations": [
                {
                    "id": o["id"],
                    "does": o["name"],
                    "params": [f"{p['name']}{'*' if p.get('required') else ''}" for p in o["params"]],
                }
                for o in i["operations"]
            ],
        }
        for i in integrations.INTEGRATIONS
    ]


def _json_small(v, depth=0):
    """A JSON value kept as is when small and simple (numbers, text, booleans, short lists and objects); else dropped."""
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v[:2000] if isinstance(v, str) else v
    if depth < 4 and isinstance(v, list):
        return [_json_small(x, depth + 1) for x in v[:50]]
    if depth < 4 and isinstance(v, dict):
        return {str(k)[:60]: _json_small(x, depth + 1) for k, x in list(v.items())[:50]}
    return None


def _clean_http(n: dict) -> dict:
    """An HTTP step written by the model: an integration operation (its parameters limited to the ones the catalogue
    declares) or a hand-written request. Only the fields the platform knows; the connection's existence and the required
    parameters are left to the validator."""
    from catalog import integrations

    out: dict = {"connection": _text(n.get("connection"), 60)}
    integ, op = integrations.find(_text(n.get("integration"), 40), _text(n.get("operation"), 40))
    if op is not None:
        declared = {p["name"] for p in op["params"]}
        given = _dict_of(n, "params")
        out.update(
            integration=integ["slug"],
            operation=op["id"],
            params={k: _json_small(v) for k, v in given.items() if k in declared},
        )
    else:
        method = str(n.get("method") or "GET").upper()
        out["method"] = method if method in ("GET", "POST", "PUT", "PATCH", "DELETE") else "GET"
        out["path"] = _text(n.get("path"), 500) or "/"
        for key in ("query", "headers"):
            if isinstance(n.get(key), dict):
                out[key] = _json_small(n[key])
        if n.get("body") not in (None, ""):
            out["body"] = _json_small(n["body"])
    pg = n.get("pagination")
    if isinstance(pg, dict) and pg.get("type") in ("page", "offset", "cursor", "link"):
        out["pagination"] = {
            k: v
            for k, v in _json_small(pg).items()
            if k
            in (
                "type",
                "items_path",
                "max_pages",
                "page_size",
                "next_path",
                "cursor_param",
                "page_param",
                "offset_param",
                "size_param",
            )
        }
    if n.get("fail_on_status") is False:
        out["fail_on_status"] = False
    return out


def _clean_transform(n: dict) -> dict:
    from workflows import transforms

    op = n.get("op")
    out: dict = {"op": op if op in transforms.OPS else "filter"}
    for key in ("items", "where", "by", "right", "left_by", "right_by", "text"):
        if _text(n.get(key), 300):
            out[key] = _bare_expr(_text(n[key], 300))
    if n.get("order") in ("asc", "desc"):
        out["order"] = n["order"]
    if n.get("merge_mode") in ("inner", "left", "append"):
        out["merge_mode"] = n["merge_mode"]
    for key in ("count", "skip", "size"):
        if (v := _int_between(n.get(key), 0, 5000)) is not None:
            out[key] = v
    if isinstance(n.get("separator"), str) and 0 < len(n["separator"]) <= 10:
        out["separator"] = n["separator"]
    if isinstance(n.get("fields"), dict):
        out["fields"] = {
            str(k)[:60]: _text(v, 300) if isinstance(v, str) else _json_small(v)
            for k, v in list(n["fields"].items())[:30]
        }
    aggs = [
        {"name": _text(a.get("name"), 60), "fn": a.get("fn"), "expr": _bare_expr(_text(a.get("expr"), 200)) or "item"}
        for a in _list_of(n, "aggregates")[:10]
        if isinstance(a, dict) and a.get("fn") in transforms.AGGREGATES and _text(a.get("name"), 60)
    ]
    if aggs:
        out["aggregates"] = aggs
    return out
