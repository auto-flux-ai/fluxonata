"""`patch_workflow` : modifier quelques champs d'un brouillon sans renvoyer le graphe entier.

Les opérations s'appliquent au graphe LU DANS LA BASE (jamais à une copie masquée), puis le résultat passe par le même chemin que
`update_workflow` : révision exigée, garde SSH/Ansible, validation. Cette partie est pure (sans accès base) : elle ne connaît que la forme
d'un graphe, aucun type d'étape ni métier."""

import copy

MAX_OPERATIONS = 100
GRAPH_FIELDS = {"inputs", "outputs", "variables", "form", "input_form", "pins", "note"}
OPS = {
    "set_field",
    "unset_field",
    "replace_in_field",
    "append_item",
    "insert_item",
    "remove_item",
    "add_node",
    "remove_node",
    "add_edge",
    "remove_edge",
    "set_graph",
}


class PatchError(ValueError):
    pass


def _walk(container, tokens: list[str], create: bool):
    """Le conteneur qui porte le dernier élément du chemin (un objet ou une liste), en suivant `a.b.0.c`."""
    for token in tokens[:-1]:
        if isinstance(container, list):
            if not token.isdigit() or int(token) >= len(container):
                raise PatchError(f"« {token} » : indice absent de la liste.")
            container = container[int(token)]
        elif isinstance(container, dict):
            if token not in container:
                if not create:
                    raise PatchError(f"« {token} » : champ absent.")
                container[token] = {}
            container = container[token]
        else:
            raise PatchError(f"« {token} » : ce n'est ni un objet ni une liste.")
    return container


def _set(container, path: str, value) -> None:
    tokens = [t for t in str(path).split(".") if t]
    if not tokens:
        raise PatchError("`field` : un chemin est exigé (par exemple « inputs.limite » ou « commands.0.run »).")
    holder = _walk(container, tokens, create=True)
    last = tokens[-1]
    if isinstance(holder, list):
        if not last.isdigit() or int(last) >= len(holder):
            raise PatchError(f"« {last} » : indice absent de la liste.")
        holder[int(last)] = value
    elif isinstance(holder, dict):
        holder[last] = value
    else:
        raise PatchError(f"« {path} » : ce n'est ni un objet ni une liste.")


def _unset(container, path: str) -> None:
    tokens = [t for t in str(path).split(".") if t]
    if not tokens:
        raise PatchError("`field` : un chemin est exigé.")
    holder = _walk(container, tokens, create=False)
    last = tokens[-1]
    if isinstance(holder, list) and last.isdigit() and int(last) < len(holder):
        del holder[int(last)]
    elif isinstance(holder, dict) and last in holder:
        del holder[last]
    else:
        raise PatchError(f"« {path} » : champ absent.")


def _node(graph: dict, nid) -> dict:
    for n in graph.get("nodes") or []:
        if isinstance(n, dict) and n.get("id") == nid:
            return n
    raise PatchError(f"étape « {nid} » introuvable.")


def _edge_key(e: dict):
    return (e.get("from"), e.get("to"), e.get("label") or None)


def _op_field(graph: dict, op: dict) -> str:
    node = _node(graph, op.get("node"))
    if str(op.get("field", "")).split(".")[0] == "id":
        raise PatchError("l'identifiant d'une étape ne se modifie pas : ajoutez une étape et retirez l'ancienne.")
    if op["op"] == "unset_field":
        _unset(node, str(op.get("field", "")))
        return f"{op['node']} : {op['field']} retiré"
    if "value" not in op:
        raise PatchError("`value` est exigé (null pour une valeur nulle).")
    _set(node, str(op.get("field", "")), op["value"])
    return f"{op['node']} : {op['field']} modifié"


def _field_holder(node: dict, op: dict):
    """(conteneur, dernier élément du chemin) du champ visé par l'opération."""
    path = str(op.get("field", ""))
    tokens = [t for t in path.split(".") if t]
    if not tokens:
        raise PatchError("`field` : un chemin est exigé (par exemple « script » ou « commands »).")
    if tokens[0] == "id":
        raise PatchError("l'identifiant d'une étape ne se modifie pas.")
    return _walk(node, tokens, create=True), tokens[-1], path


def _get(holder, last: str, path: str):
    if isinstance(holder, list):
        if not last.isdigit() or int(last) >= len(holder):
            raise PatchError(f"« {last} » : indice absent de la liste.")
        return holder[int(last)]
    if isinstance(holder, dict) and last in holder:
        return holder[last]
    raise PatchError(f"« {path} » : champ absent.")


def _op_replace_in_field(graph: dict, op: dict) -> str:
    """Remplace un texte EXACT dans un champ texte (une ligne d'un script de 200 lignes) sans renvoyer le champ : `old` doit y figurer exactement `count` fois."""
    node = _node(graph, op.get("node"))
    holder, last, path = _field_holder(node, op)
    old, new = op.get("old"), op.get("new")
    if not isinstance(old, str) or not old or not isinstance(new, str):
        raise PatchError("`old` (texte non vide) et `new` (texte) sont exigés.")
    count = op.get("count", 1)
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise PatchError("`count` : un entier d'au moins 1.")
    current = _get(holder, last, path)
    if not isinstance(current, str):
        raise PatchError(f"« {path} » n'est pas un texte.")
    found = current.count(old)
    if found != count:
        raise PatchError(
            f"« {old[:40]} » figure {found} fois dans {path} (attendu {count}) : précisez `old` ou `count`, rien n'est appliqué."
        )
    _set(node, path, current.replace(old, new))
    return f"{op['node']} : {path} : {count} remplacement(s)"


def _op_item(graph: dict, op: dict) -> str:
    """append_item / insert_item / remove_item : une liste (commandes, essais, sorties, étapes) modifiée élément par élément, sans la renvoyer entière."""
    kind, node = op["op"], _node(graph, op.get("node"))
    holder, last, path = _field_holder(node, op)
    if isinstance(holder, dict) and last not in holder and kind == "append_item":
        holder[last] = []
    items = _get(holder, last, path)
    if not isinstance(items, list):
        raise PatchError(f"« {path} » n'est pas une liste.")
    if kind != "remove_item" and "value" not in op:
        raise PatchError("`value` est exigé.")
    if kind == "append_item":
        items.append(op["value"])
        return f"{op['node']} : {path} : élément ajouté (n° {len(items) - 1})"
    index = op.get("index")
    if not isinstance(index, int) or isinstance(index, bool):
        raise PatchError("`index` (entier) est exigé.")
    if kind == "insert_item":
        if not 0 <= index <= len(items):
            raise PatchError(f"`index` : 0 à {len(items)}.")
        items.insert(index, op["value"])
        return f"{op['node']} : {path} : élément inséré en {index}"
    if not 0 <= index < len(items):
        raise PatchError(f"`index` : 0 à {len(items) - 1}." if items else "la liste est vide.")
    del items[index]
    return f"{op['node']} : {path} : élément {index} retiré"


def _op_add_node(graph: dict, op: dict) -> str:
    new = op.get("value")
    if not isinstance(new, dict) or not new.get("id") or not new.get("type"):
        raise PatchError("`value` : l'étape complète ({id, type, name, …}).")
    if any(isinstance(n, dict) and n.get("id") == new["id"] for n in graph.setdefault("nodes", [])):
        raise PatchError(f"l'étape « {new['id']} » existe déjà.")
    graph["nodes"].append(new)
    return f"{new['id']} : étape ajoutée"


def _op_remove_node(graph: dict, op: dict) -> str:
    nid = op.get("node")
    _node(graph, nid)
    graph["nodes"] = [n for n in graph["nodes"] if not (isinstance(n, dict) and n.get("id") == nid)]
    before = len(graph.get("edges") or [])
    graph["edges"] = [e for e in graph.get("edges") or [] if nid not in (e.get("from"), e.get("to"))]
    return f"{nid} : étape retirée avec {before - len(graph['edges'])} arête(s)"


def _op_add_edge(graph: dict, op: dict) -> str:
    edge = {k: op[k] for k in ("from", "to", "label") if op.get(k) not in (None, "")}
    if "from" not in edge or "to" not in edge:
        raise PatchError("`from` et `to` sont exigés.")
    _node(graph, edge["from"]), _node(graph, edge["to"])
    if _edge_key(edge) in {_edge_key(e) for e in graph.setdefault("edges", [])}:
        raise PatchError(f"l'arête {edge['from']} → {edge['to']} existe déjà.")
    graph["edges"].append(edge)
    return f"arête {edge['from']} → {edge['to']} ajoutée"


def _op_remove_edge(graph: dict, op: dict) -> str:
    key = (op.get("from"), op.get("to"), op.get("label") or None)
    kept = [e for e in graph.get("edges") or [] if _edge_key(e) != key]
    if len(kept) == len(graph.get("edges") or []):
        raise PatchError(f"arête {key[0]} → {key[1]} introuvable.")
    graph["edges"] = kept
    return f"arête {key[0]} → {key[1]} retirée"


def _op_set_graph(graph: dict, op: dict) -> str:
    field = op.get("field")
    if field not in GRAPH_FIELDS or "value" not in op:
        raise PatchError(f"`field` ∈ {sorted(GRAPH_FIELDS)} et `value` sont exigés.")
    graph[field] = op["value"]
    return f"graphe : {field} remplacé"


_HANDLERS = {
    "set_field": _op_field,
    "unset_field": _op_field,
    "replace_in_field": _op_replace_in_field,
    "append_item": _op_item,
    "insert_item": _op_item,
    "remove_item": _op_item,
    "add_node": _op_add_node,
    "remove_node": _op_remove_node,
    "add_edge": _op_add_edge,
    "remove_edge": _op_remove_edge,
    "set_graph": _op_set_graph,
}


def _one(graph: dict, op: dict) -> str:
    handler = _HANDLERS.get(str(op.get("op")))
    if handler is None:
        raise PatchError(f"opération « {op.get('op')} » inconnue (opérations : {', '.join(sorted(OPS))}).")
    return handler(graph, op)


def apply_operations(graph: dict, operations) -> tuple[dict, list[str]]:
    """Le graphe modifié (une copie) et la liste lisible de ce qui a été fait. Tout ou rien : une opération refusée n'écrit rien."""
    if not isinstance(operations, list) or not operations or len(operations) > MAX_OPERATIONS:
        raise PatchError(f"`operations` : une liste de 1 à {MAX_OPERATIONS} opérations.")
    out, done = copy.deepcopy(graph), []
    for i, op in enumerate(operations, 1):
        if not isinstance(op, dict):
            raise PatchError(f"opération {i} : un objet {{op, …}} est exigé.")
        try:
            done.append(_one(out, op))
        except PatchError as exc:
            raise PatchError(f"opération {i} ({op.get('op')}) : {exc}") from None
    return out, done


def changed_nodes(before: dict, after: dict) -> list[str]:
    """Les identifiants des étapes ajoutées, retirées ou modifiées (de quoi vérifier un patch sans relire le workflow)."""
    old = {n.get("id"): n for n in (before or {}).get("nodes", []) if isinstance(n, dict)}
    new = {n.get("id"): n for n in (after or {}).get("nodes", []) if isinstance(n, dict)}
    return sorted(str(i) for i in set(old) | set(new) if old.get(i) != new.get(i))
