"""Message lisible d'une erreur de contrat JSON Schema, partagé par la conception (workflows), l'exécution (runs) et l'IA."""


def explain_validation_error(exc) -> str:
    """Human message for a jsonschema error that never echoes the offending value (it may be large or sensitive)."""
    where = ".".join(str(p) for p in exc.absolute_path)
    prefix = f"champ « {where} » : " if where else ""
    v, arg = exc.validator, exc.validator_value
    templates = {
        "maxLength": lambda: f"trop long (maximum {arg} caractères)",
        "minLength": lambda: f"trop court (minimum {arg} caractères)",
        "maximum": lambda: f"trop grand (maximum {arg})",
        "minimum": lambda: f"trop petit (minimum {arg})",
        "maxItems": lambda: f"trop d'éléments (maximum {arg})",
        "minItems": lambda: f"pas assez d'éléments (minimum {arg})",
        "type": lambda: f"type attendu : {arg if isinstance(arg, str) else ' ou '.join(arg)}",
        "enum": lambda: "valeur non autorisée",
        "required": lambda: "champ obligatoire manquant",
        "pattern": lambda: "format invalide",
        "additionalProperties": lambda: "champ non prévu",
    }
    text = templates.get(v, lambda: "valeur non conforme au contrat")()
    return prefix + text
