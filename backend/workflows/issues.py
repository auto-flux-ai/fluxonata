"""Le format d'un problème trouvé par la validation d'un workflow."""


def issue(node, code, message, level="error", **extra):
    return {"node": node, "level": level, "code": code, "message": message, **extra}
