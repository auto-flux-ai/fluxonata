"""Aides communes des outils MCP de conception : une FEUILLE (elle n'importe aucun outil, tous peuvent l'importer).

Réponses d'outil (`_ok`, `_err`), bornes et filtres de liste, description d'un outil (`_spec`), et ce que partagent les outils d'ÉCRITURE : la marque
« assistant-externe », l'audit de ce qui est touché, le droit de modifier et le conflit de révision."""

import json

from rest_framework.exceptions import PermissionDenied

from audit.models import record
from core.tags import clean_tags
from tenancy.permissions import EDIT, has_perm

DEFAULT_LIMIT, MAX_LIMIT = 25, 50
SLUG = {"type": "string", "description": "Identifiant (slug) de la ressource."}


def _ok(data) -> dict:
    return {
        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, separators=(",", ":"))}],
        "structuredContent": data,
        "isError": False,
    }


def _err(message: str) -> dict:
    return {"isError": True, "content": [{"type": "text", "text": message}]}


def _limit(args) -> int:
    try:
        return max(1, min(MAX_LIMIT, int(args.get("limit", DEFAULT_LIMIT))))
    except (TypeError, ValueError):
        return DEFAULT_LIMIT


def _text(args, key="query") -> str:
    v = args.get(key, "") or (args.get("q", "") if key == "query" else "")  # `q` : le nom court de `query`
    return v.strip().lower()[:100] if isinstance(v, str) else ""


def _match(q: str, *parts) -> bool:
    return not q or q in " ".join(str(p or "") for p in parts).lower()


def _project(data: dict, fields, keep: tuple = ()) -> dict:
    """Ne garde que les chemins demandés (`fields: ["outputs.statut", "steps.0.status"]`) : un chemin pointé suit les clés d'un objet et les
    indices d'une liste ; un chemin absent est signalé sans erreur. `keep` : clés d'identification toujours rendues."""
    paths = [f for f in fields if isinstance(f, str) and f][:30] if isinstance(fields, list) else []
    if not paths:
        return data
    found: dict = {}
    missing: list = []
    for path in paths:
        cur = data
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
                cur = cur[int(part)]
            else:
                missing.append(path)
                break
        else:
            found[path] = cur
    return {
        **{k: data[k] for k in keep if k in data},
        "fields": found,
        **({"missing_fields": missing} if missing else {}),
    }


FIELDS = {
    "type": "array",
    "items": {"type": "string"},
    "maxItems": 30,
    "description": "Ne rendre que ces chemins de la réponse (ex. `outputs.statut`, `steps.0.status`) : réponse courte, moins de contexte à relire.",
}


def _clip(text: str, limit: int) -> tuple[str, bool]:
    return (text, False) if len(text) <= limit else (text[:limit], True)


def _spec(name, title, description, props=None, required=None):
    return {
        "name": name,
        "title": title,
        "description": description,
        "inputSchema": {"type": "object", "properties": props or {}, **({"required": required} if required else {})},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    }


QUERY = {
    "q": {"type": "string", "description": "Texte recherché (nom, identifiant, description, étiquettes)."},
    "query": {"type": "string", "description": "Synonyme de `q`."},
}
LIMIT = {
    "limit": {
        "type": "integer",
        "minimum": 1,
        "maximum": MAX_LIMIT,
        "description": f"Nombre maximum de résultats (défaut {DEFAULT_LIMIT}).",
    }
}


# Paramètres communs des listes : filtres (`folder`, `tag`), page suivante (`cursor`), une ligne par élément (`compact`), choix des clés (`fields`), descriptions entières.
PAGING = {
    "folder": {"type": "string", "description": "Seulement ce dossier et ses sous-dossiers."},
    "tag": {"type": "string", "description": "Seulement les éléments portant cette étiquette."},
    "cursor": {"type": "string", "description": "`next_cursor` d'une réponse précédente : la page suivante."},
    "compact": {"type": "boolean", "description": "true : une ligne de texte par élément."},
    "fields": {
        "type": "array",
        "items": {"type": "string"},
        "maxItems": 20,
        "description": "Ne garder que ces clés de chaque élément.",
    },
    "description": {
        "type": "string",
        "enum": ["short", "full"],
        "description": "full : descriptions entières (120 caractères sinon).",
    },
}
LISTING = QUERY | LIMIT | PAGING
DESC_MAX = 120
KEEP_ALWAYS = ("slug", "name", "version")
OMITTABLE = {
    "cache",
    "mcp_exposed",
    "in_catalog",
    "is_template",
    "tags",
    "description",
    "folder",
}  # absents = défaut (null, false, vide)


def _cursor(args) -> int:
    raw = args.get("cursor")
    if raw in (None, ""):
        return 0
    if isinstance(raw, str) and raw.isdigit():
        return int(raw)
    from rest_framework import serializers

    raise serializers.ValidationError({"cursor": "Utilisez le `next_cursor` d'une réponse précédente."})


def _slim(row: dict, args) -> dict:
    """Une ligne de liste sans ce qui ne dit rien : valeurs par défaut (null, false, vide) omises, description coupée à 120 caractères (`description: full` pour tout)."""
    out = {k: v for k, v in row.items() if k not in OMITTABLE or v not in (None, False, "", [], {})}
    desc = out.get("description")
    if isinstance(desc, str) and len(desc) > DESC_MAX and args.get("description") != "full":
        out["description"] = desc[:DESC_MAX].rstrip() + "…"
    wanted = [f for f in args.get("fields", []) if isinstance(f, str)] if isinstance(args.get("fields"), list) else []
    return {k: out[k] for k in [*KEEP_ALWAYS[:1], *wanted] if k in out} if wanted else out


def _in_folder(row_folder, wanted: str) -> bool:
    return isinstance(row_folder, str) and (row_folder == wanted or row_folder.startswith(wanted + "/"))


def _line(r: dict) -> str:
    """Une ligne par élément : « slug@version dossier » (ou nom, type… selon ce que porte l'élément)."""
    ident = r.get("slug") or r.get("name") or r.get("id") or r.get("workflow") or "?"
    parts = [
        f"{ident}@{r.get('version') or '-'}" if "version" in r else str(ident),
        r.get("kind") or r.get("type"),
        r.get("folder"),
    ]
    return " ".join(str(x) for x in parts if x)


def listing(rows: list, args, line=None) -> dict:
    """Une liste PAGINÉE : `total` (tout ce qui correspond), `count` (rendus), `next_cursor` (null à la dernière page). Filtres `folder` et `tag`, `compact` (une ligne
    par élément), `fields`, descriptions courtes ; les clés absentes d'une ligne valent leur défaut (null, false, vide)."""
    folder = args.get("folder").strip().strip("/") if isinstance(args.get("folder"), str) else ""
    if folder:
        rows = [r for r in rows if _in_folder(r.get("folder"), folder)]
    tag = args.get("tag").strip().lower() if isinstance(args.get("tag"), str) else ""
    if tag:
        rows = [r for r in rows if tag in [str(t).lower() for t in (r.get("tags") or [])]]
    start, limit = _cursor(args), _limit(args)
    page = rows[start : start + limit]
    more = start + limit < len(rows)
    if args.get("compact") is True:
        make = line or _line
        results = [make(r) for r in page]
    else:
        results = [_slim(r, args) for r in page]
    return {
        "total": len(rows),
        "count": len(page),
        "next_cursor": str(start + limit) if more else None,
        "results": results,
    }


ASSISTANT_TAG = "assistant-externe"


def _marked(tags) -> list[str]:
    """Les étiquettes normalisées + la marque « produit par un assistant externe » (filtrable dans l'interface)."""
    out = clean_tags(tags or [])
    return out if ASSISTANT_TAG in out else [*out, ASSISTANT_TAG][:20]


def _touched(request, ws, tool: str, target, **data):
    record(
        "mcp.design.write", actor=request.user, workspace=ws, target=target, tool=tool, external_assistant=True, **data
    )


def _need_edit(request, ws) -> None:
    if not has_perm(request.user, ws, EDIT):
        raise PermissionDenied("Droit de modifier requis (portée « edit » du jeton).")


def _conflict(current: int):
    from .views import Conflict

    return Conflict(
        {
            "message": "Le brouillon a été modifié ailleurs. Relisez-le (get_*) puis recommencez.",
            "current_revision": current,
        }
    )
