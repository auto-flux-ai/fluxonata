"""Façons de LIRE un graphe sans le recevoir en entier (`get_workflow`) : plan, étapes choisies, champs choisis, plage de lignes, scripts en lignes.

Pures (sans accès base) : elles reçoivent un graphe déjà masqué (jamais de texte SSH sensible) et n'en connaissent que la forme."""

import re

PIN_TYPES = ("subworkflow", "foreach", "while")
LINE_FIELDS = ("script", "playbook")  # les textes longs d'une étape : lisibles ligne par ligne
NAME_MAX = 40
MAX_BOUND = 6


def _pin(node: dict):
    return (
        f"{node.get('workflow')}@{node.get('version') or 'latest'}"
        if node.get("type") in PIN_TYPES and node.get("workflow")
        else None
    )


def outline(graph: dict) -> dict:
    """Le plan d'un workflow, une ligne par étape : « id type nom [→workflow@version] [L<lignes de script>] [in:<entrées liées>] » ; les arêtes en
    « de>vers[:label] ». Aucun corps de script, aucune commande, aucun essai : de quoi se repérer dans un grand workflow en peu de caractères."""
    rows = []
    for n in (graph or {}).get("nodes", []):
        if not isinstance(n, dict):
            continue
        name = str(n.get("name") or "").replace("\n", " ")[:NAME_MAX]
        parts = [str(n.get("id")), str(n.get("type")), name]
        if pin := _pin(n):
            parts.append(f"→{pin}")
        for key in LINE_FIELDS:
            if isinstance(n.get(key), str):
                parts.append(f"L{n[key].count(chr(10)) + 1}")
                break
        bound = list(n["inputs"]) if isinstance(n.get("inputs"), dict) else []
        if bound:
            parts.append("in:" + ",".join(str(k) for k in bound[:MAX_BOUND]) + ("…" if len(bound) > MAX_BOUND else ""))
        rows.append(" ".join(p for p in parts if p))
    edges = [
        f"{e.get('from')}>{e.get('to')}" + (f":{e['label']}" if e.get("label") else "")
        for e in (graph or {}).get("edges", [])
        if isinstance(e, dict)
    ]
    return {
        "format": "id type nom [→workflow@version] [L<lignes du script>] [in:<entrées liées>]",
        "nodes": rows,
        "edges": edges,
        "nodes_count": len(rows),
    }


_RANGE = re.compile(r"^\s*(\d+)\s*-\s*(\d+)\s*$")


def line_range(text: str, spec) -> dict | None:
    """Les lignes `a-b` (numérotées à partir de 1, bornes comprises) d'un texte ; None si `spec` n'est pas une plage valable."""
    m = _RANGE.match(spec) if isinstance(spec, str) else None
    if not m or not isinstance(text, str):
        return None
    start, end = int(m.group(1)), int(m.group(2))
    lines = text.split("\n")
    if start < 1 or end < start:
        return None
    return {"lines": f"{start}-{min(end, len(lines))}", "of": len(lines), "text": "\n".join(lines[start - 1 : end])}


def _field(node: dict, path: str):
    cur = node
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None, False
    return cur, True


def slice_nodes(graph, ids: list, fields: list | None, lines=None) -> dict:
    """Les étapes demandées, et pour chacune seulement les champs demandés (plus `id`, `type`, `name`) ; `lines` ("40-80") ne rend que cette plage d'un champ texte.
    Les arêtes qui touchent ces étapes accompagnent le résultat."""
    if not isinstance(graph, dict):
        return graph
    keep = set(ids)
    wanted = [f for f in (fields or []) if isinstance(f, str) and f][:20]
    nodes, missing = [], []
    for n in graph.get("nodes", []):
        if not (isinstance(n, dict) and n.get("id") in keep):
            continue
        if not wanted:
            nodes.append(n)
            continue
        row = {k: n.get(k) for k in ("id", "type", "name") if k in n}
        for path in wanted:
            value, found = _field(n, path)
            if not found:
                missing.append(f"{n['id']}.{path}")
            elif (cut := line_range(value, lines)) is not None:
                row[path] = cut
            else:
                row[path] = value
        nodes.append(row)
    found_ids = {n["id"] for n in nodes}
    edges = [
        e
        for e in graph.get("edges", [])
        if isinstance(e, dict) and (e.get("from") in found_ids or e.get("to") in found_ids)
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        **({"unknown_nodes": sorted(keep - found_ids)} if keep - found_ids else {}),
        **({"missing_fields": missing} if missing else {}),
    }


def scripts_as_lines(graph):
    """Les scripts (et playbooks) en tableaux de lignes : une modification se repère ligne par ligne, sans `\\n` à lire dans un texte d'un seul tenant."""
    if not isinstance(graph, dict):
        return graph
    nodes = []
    for n in graph.get("nodes", []):
        if isinstance(n, dict) and any(isinstance(n.get(k), str) and "\n" in n[k] for k in LINE_FIELDS):
            n = {**n, **{k: n[k].split("\n") for k in LINE_FIELDS if isinstance(n.get(k), str) and "\n" in n[k]}}
        nodes.append(n)
    return {**graph, "nodes": nodes}
