"""Le corps d'une approbation construit à partir de sections : un contenu structuré que la personne relit sans effort.

Aucun vocabulaire de métier : chaque section a un titre, un texte, un bloc de code (ou une liste de lignes) et un compteur ; les
avertissements passent en tête. Le moteur et le validateur partagent ces règles."""

MAX_SECTIONS = 50
MAX_LINES = 2000
SECTION_KEYS = {"title", "text", "code", "count", "warning"}


def problems(sections) -> list[str]:
    """Les défauts de forme d'une liste de sections (vide : correcte). Les valeurs peuvent être des expressions, jamais évaluées ici."""
    if sections is None:
        return []
    if not isinstance(sections, list) or len(sections) > MAX_SECTIONS:
        return [f"`sections` : une liste de {MAX_SECTIONS} sections au plus."]
    found = []
    for i, s in enumerate(sections, 1):
        if not isinstance(s, dict) or not str(s.get("title", "")).strip():
            found.append(f"Section {i} : un objet avec un `title`.")
            continue
        for key in sorted(set(s) - SECTION_KEYS):
            found.append(f"Section {i} : le champ « {key} » n'existe pas (champs : {', '.join(sorted(SECTION_KEYS))}).")
    return found


def _lines(value) -> list[str]:
    if value in (None, "", []):
        return []
    if isinstance(value, list):
        return [str(v) for v in value[:MAX_LINES]]
    return str(value).splitlines()[:MAX_LINES]


def compose(sections) -> str:
    """Markdown : avertissements en tête, tableau récapitulatif (sections qui ont un compteur), puis chaque section."""
    rows = [s for s in sections if isinstance(s, dict) and str(s.get("title", "")).strip()]
    parts: list[str] = []
    for s in rows:
        for line in _lines(s.get("warning")):
            parts.append(f"> **Attention** — {line}")
    counted = []
    for s in rows:
        code = _lines(s.get("code"))
        count = s.get("count")
        if count is None and isinstance(s.get("code"), list):
            count = len(code)
        if count is not None:
            counted.append((str(s["title"]), count))
    if len(counted) > 1:
        parts.append("| Partie | Nombre |\n|---|---|\n" + "\n".join(f"| {t} | {c} |" for t, c in counted))
    for s in rows:
        code = _lines(s.get("code"))
        count = dict(counted).get(str(s["title"]))
        head = f"### {s['title']}" + (f" ({count})" if count is not None else "")
        block = [head]
        if str(s.get("text") or "").strip():
            block.append(str(s["text"]).strip())
        if code:
            block.append("```\n" + "\n".join(code) + "\n```")
        parts.append("\n\n".join(block))
    return "\n\n".join(parts)
