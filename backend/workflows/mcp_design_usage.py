"""Mesure de ce que les outils de conception renvoient : taille de chaque réponse (`_meta`, sans coût de contexte) et compteurs par outil et par jour (`usage_report`)."""

import logging
from datetime import timedelta

from django.db import IntegrityError
from django.db.models import F, Max, Sum
from django.db.models.functions import Greatest
from django.utils import timezone

from .mcp_design_common import _ok, _spec
from .models import McpToolUsage

CHARS_PER_TOKEN = 3.5  # estimation : du texte français et du JSON


def size_of(result: dict) -> int:
    """La taille, en caractères, de ce que le client verra (le texte de la réponse)."""
    try:
        return sum(len(part.get("text", "")) for part in result.get("content", []) if isinstance(part, dict))
    except (AttributeError, TypeError):
        return 0


def tally(ws, tool: str, chars: int) -> None:
    """Un appel de plus et ses caractères, pour aujourd'hui (jamais le contenu de la réponse)."""
    day = timezone.now().date()
    rows = McpToolUsage.objects.filter(workspace=ws, tool=tool[:64], day=day)
    update = {"calls": F("calls") + 1, "chars": F("chars") + chars, "biggest": Greatest(F("biggest"), chars)}
    if rows.update(**update):
        return
    try:
        McpToolUsage.objects.create(workspace=ws, tool=tool[:64], day=day, calls=1, chars=chars, biggest=chars)
    except IntegrityError:  # un autre appel vient de créer la ligne du jour
        rows.update(**update)


def finish(ws, tool: str, result: dict) -> dict:
    """Ajoute `_meta` (taille en caractères, estimation de tokens) à la réponse et compte l'appel. Une mesure qui échoue ne casse jamais un appel."""
    try:
        n = size_of(result)
        result["_meta"] = {
            **(result.get("_meta") or {}),
            "size_chars": n,
            "tokens_estimate": round(n / CHARS_PER_TOKEN),
        }
        tally(ws, tool, n)
    except Exception:  # noqa: BLE001 - une mesure qui échoue ne casse jamais un appel
        logging.getLogger("fluxonata.mcp").warning("mesure d'un appel MCP non enregistrée", exc_info=True)
    return result


def usage_report(request, ws, args):
    """Par outil : nombre d'appels, taille cumulée, moyenne et plus grosse réponse, sur les `days` derniers jours (7 par défaut), les plus lourds d'abord."""
    days = args.get("days")
    days = max(1, min(90, days)) if isinstance(days, int) and not isinstance(days, bool) else 7
    since = timezone.now().date() - timedelta(days=days - 1)
    rows = (
        McpToolUsage.objects.filter(workspace=ws, day__gte=since)
        .values("tool")
        .annotate(calls=Sum("calls"), chars=Sum("chars"), peak=Max("biggest"))
        .order_by("-chars")
    )
    tools = []
    for r in rows[:30]:
        tools.append(
            {
                "tool": r["tool"],
                "calls": r["calls"],
                "chars": r["chars"],
                "avg_chars": round(r["chars"] / max(1, r["calls"])),
                "max_chars": r["peak"] or 0,
                "tokens_estimate": round(r["chars"] / CHARS_PER_TOKEN),
            }
        )
    total = sum(t["chars"] for t in tools)
    return _ok({"days": days, "total_calls": sum(t["calls"] for t in tools), "total_chars": total, "tools": tools})


def read_tools() -> dict:
    return {
        "usage_report": (
            _spec(
                "usage_report",
                "Mesurer ce que les outils renvoient",
                "Par outil de conception, sur les derniers jours (7 par défaut, 90 au plus) : nombre d'appels, taille cumulée des réponses en caractères, moyenne, plus grosse réponse "
                "et estimation de tokens, les plus lourds d'abord. Pour tout l'espace (pas par personne) ; jamais le contenu d'une réponse. Chaque réponse porte aussi sa taille dans `_meta.size_chars`.",
                {
                    "days": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 90,
                        "description": "Nombre de jours (défaut 7).",
                    }
                },
            ),
            usage_report,
        )
    }
