"""Résumé en français de ce qu'une modification de workflow a changé (étapes, liaisons, notes, variables, interface)."""

from .step_keys import SCRIPT_KEYS, STEP_KEYS

_KIND_WORDS = {
    "action": "action",
    "condition": "décision",
    "switch": "choix multiple",
    "join": "jonction",
    "script": "script",
    "wait": "attente",
    "approval": "approbation",
    "throw": "exception",
    "subworkflow": "workflow",
    "foreach": "pour chaque",
    "ai": "étape IA",
    "http": "requête HTTP",
    "transform": "transformation",
}


def _changes_of_step(o: dict, n: dict) -> list[str]:
    """What changed on a step that exists before and after, in a fixed order."""
    kind = n["type"]
    parts = []
    if o.get("name") != n.get("name"):
        parts.append("renommée")
    if kind == "action" and (o.get("action") != n.get("action") or o.get("inputs") != n.get("inputs")):
        parts.append("action ou paramètres modifiés")
    if kind == "condition" and o.get("expr") != n.get("expr"):
        parts.append("condition modifiée")
    if kind == "switch" and o.get("cases") != n.get("cases"):
        parts.append("cas modifiés")
    if kind == "script" and any(o.get(k) != n.get(k) for k in SCRIPT_KEYS):
        parts.append("script modifié")
    if kind in STEP_KEYS and any(o.get(k) != n.get(k) for k in STEP_KEYS[kind]):
        parts.append("paramètres modifiés")
    return parts


def _describe_steps(old: dict, new: dict) -> list[str]:
    before = {n["id"]: n for n in old.get("nodes", [])}
    after = {n["id"]: n for n in new.get("nodes", [])}
    out = [
        f"Étape ajoutée : « {n.get('name') or i} » ({_KIND_WORDS.get(n['type'], n['type'])})"
        for i, n in after.items()
        if i not in before
    ]
    out += [f"Étape supprimée : « {n.get('name') or i} »" for i, n in before.items() if i not in after]
    for i, n in after.items():
        parts = _changes_of_step(before[i], n) if i in before else []
        if parts:
            out.append(f"Étape « {n.get('name') or i} » : {', '.join(parts)}")
    return out


def _describe_links(old: dict, new: dict) -> list[str]:
    added = {(e["from"], e["to"], e.get("label")) for e in new.get("edges", [])}
    removed = {(e["from"], e["to"], e.get("label")) for e in old.get("edges", [])}
    out = []
    if added - removed:
        out.append(f"{len(added - removed)} liaison(s) ajoutée(s) ou modifiée(s)")
    if removed - added:
        out.append(f"{len(removed - added)} liaison(s) retirée(s) ou modifiée(s)")
    return out


def _describe_notes(old: dict, new: dict) -> list[str]:
    old_notes = {n.get("id"): n for n in old.get("notes") or []}
    out = []
    for n in new.get("notes") or []:
        if n.get("id") not in old_notes:
            out.append(f"Note ajoutée : « {n['text'][:60]} »")
        elif old_notes[n["id"]].get("text") != n.get("text"):
            out.append(f"Note {n['id']} : texte modifié")
    kept = {n.get("id") for n in new.get("notes") or []}
    out += [f"Note supprimée : « {str(n.get('text'))[:60]} »" for i, n in old_notes.items() if i not in kept]
    return out


def _describe_variables(old: dict, new: dict) -> list[str]:
    old_vars = {v.get("name"): v for v in old.get("variables") or []}
    out = []
    for v in new.get("variables") or []:
        if v["name"] not in old_vars:
            out.append(f"Variable ajoutée : {v['name']}")
        elif old_vars[v["name"]].get("value") != v.get("value"):
            out.append(f"Variable {v['name']} : valeur modifiée")
    kept = {v.get("name") for v in new.get("variables") or []}
    out += [f"Variable supprimée : {name}" for name in old_vars if name not in kept]
    return out


def _describe_interface(old: dict, new: dict) -> list[str]:
    now, before = (new.get("inputs") or {}).get("properties", {}), (old.get("inputs") or {}).get("properties", {})
    out = []
    if set(now) - set(before):
        out.append("Entrée(s) du workflow ajoutée(s) : " + ", ".join(sorted(set(now) - set(before))))
    if (new.get("outputs") or {}) != (old.get("outputs") or {}):
        out.append("Sorties du workflow modifiées")
    return out


def describe_changes(old: dict, new: dict) -> list[str]:
    """A summary in French of what a change did, section by section in a fixed order: steps, connections, notes, variables, interface."""
    return [
        *_describe_steps(old, new),
        *_describe_links(old, new),
        *_describe_notes(old, new),
        *_describe_variables(old, new),
        *_describe_interface(old, new),
    ]
