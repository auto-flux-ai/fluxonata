"""Marque « à relire » des étapes Ansible écrites par un assistant ou un jeton (ADR 0025). Module sans dépendance : importable partout."""

ANSIBLE_REVIEWED_KEYS = (
    "playbook",
    "roles",
    "required_tags",
    "connections",
    "auth",
    "inputs",
    "timeout_seconds",
    "idempotent",
)


def guard_ansible(current: dict | None, incoming: dict) -> dict:
    """Un playbook écrit par un assistant est du code qui agira sur des machines : toute étape `ansible` créée ou modifiée par lui est marquée `ai_review`
    (la publication reste bloquée tant qu'une personne ne l'a pas relue et confirmée dans l'éditeur de playbook). Une étape renvoyée telle qu'elle était
    garde son état (relue ou non) : l'assistant ne peut ni lever la marque ni la reposer sur ce qu'une personne a relu."""
    before = {
        n["id"]: n
        for n in (current or {}).get("nodes", [])
        if isinstance(n, dict) and n.get("type") == "ansible" and isinstance(n.get("id"), str)
    }
    nodes = []
    for n in incoming.get("nodes", []):
        if not (isinstance(n, dict) and n.get("type") == "ansible"):
            nodes.append(n)
            continue
        old = before.get(n.get("id"))
        same = old is not None and all(old.get(k) == n.get(k) for k in ANSIBLE_REVIEWED_KEYS)
        nodes.append({**n, "ai_review": bool(old.get("ai_review")) if same and old is not None else True})
    return {**incoming, "nodes": nodes}
