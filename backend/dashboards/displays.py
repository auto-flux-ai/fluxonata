"""Affichage des genres de widget ajoutés au lot 2 : jauge, liste, texte, horloge (+ évolution d'un indicateur). Chaque contrôle renvoie {chemin: message}."""

from zoneinfo import ZoneInfo, available_timezones

TONES = ("ok", "warn", "bad")
GAUGE_STYLES, CLOCK_FORMATS = ("ring", "bar"), ("time", "date", "datetime")
MAX_LIST_ROWS, MAX_BADGE_TONES, MAX_TEXT = 20, 10, 1000
LIST_COLUMNS = ("title", "subtitle", "value", "badge", "progress")
STATIC_KINDS = ("text", "clock")
STATUS_COLUMNS = ("label", "status", "detail")
MAX_STATUS_TILES = 60


def _text(v, limit: int) -> bool:
    return isinstance(v, str) and len(v) <= limit


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e15


def check_gauge(d: dict, path: str, kpi_check) -> dict[str, str]:
    """Same fields as an indicator (label, unit, decimals, thresholds) + style (ring|bar) and max (the value that fills the gauge)."""
    rest = {k: v for k, v in d.items() if k not in ("style", "max")}
    out = kpi_check(rest, path)
    if d.get("style", "ring") not in GAUGE_STYLES:
        out[f"{path}.style"] = "Style : ring (anneau) ou bar (barre)."
    if "max" in d and not (_num(d["max"]) and d["max"] > 0):
        out[f"{path}.max"] = "Un nombre strictement positif."
    return out


def check_list(d: dict, path: str) -> dict[str, str]:
    if set(d) - {*LIST_COLUMNS, "max_rows", "badge_tones"}:
        return {
            path: "Affichage d'une liste : title, subtitle, value, badge, progress (noms de colonnes), max_rows, badge_tones."
        }
    out: dict[str, str] = {}
    if not (_text(d.get("title"), 64) and d.get("title")):
        out[f"{path}.title"] = "Indiquez la colonne qui donne le titre de chaque ligne."
    for name in LIST_COLUMNS[1:]:
        if name in d and not (_text(d[name], 64) and d[name]):
            out[f"{path}.{name}"] = "Un nom de colonne de 64 caractères au plus."
    mr = d.get("max_rows", 8)
    if not (isinstance(mr, int) and not isinstance(mr, bool) and 1 <= mr <= MAX_LIST_ROWS):
        out[f"{path}.max_rows"] = f"De 1 à {MAX_LIST_ROWS}."
    bt = d.get("badge_tones", {})
    if not (
        isinstance(bt, dict) and len(bt) <= MAX_BADGE_TONES and all(_text(k, 40) and v in TONES for k, v in bt.items())
    ):
        out[f"{path}.badge_tones"] = f"{MAX_BADGE_TONES} correspondances au plus : {{texte: ok|warn|bad}}."
    return out


def check_status(d: dict, path: str) -> dict[str, str]:
    """A mosaic of tiles, one per row: the name (label column), the state (status column, shown as text and coloured by `tones`),
    and an optional detail column (shown on hover)."""
    if set(d) - {*STATUS_COLUMNS, "max_rows", "tones"}:
        return {path: "Affichage d'une mosaïque : label, status, detail (noms de colonnes), max_rows, tones."}
    out: dict[str, str] = {}
    for name in STATUS_COLUMNS[:2]:
        if not (_text(d.get(name), 64) and d.get(name)):
            out[f"{path}.{name}"] = (
                "Indiquez la colonne qui donne le nom de chaque case."
                if name == "label"
                else "Indiquez la colonne qui donne l'état de chaque case."
            )
    if "detail" in d and not (_text(d["detail"], 64) and d["detail"]):
        out[f"{path}.detail"] = "Un nom de colonne de 64 caractères au plus."
    mr = d.get("max_rows", 40)
    if not (isinstance(mr, int) and not isinstance(mr, bool) and 1 <= mr <= MAX_STATUS_TILES):
        out[f"{path}.max_rows"] = f"De 1 à {MAX_STATUS_TILES}."
    tones = d.get("tones", {})
    if not (
        isinstance(tones, dict)
        and len(tones) <= MAX_BADGE_TONES
        and all(_text(k, 40) and v in TONES for k, v in tones.items())
    ):
        out[f"{path}.tones"] = f"{MAX_BADGE_TONES} correspondances au plus : {{état: ok|warn|bad}}."
    return out


def check_text(d: dict, path: str) -> dict[str, str]:
    if set(d) - {"text", "tone"}:
        return {path: "Affichage d'un texte : text, tone."}
    out: dict[str, str] = {}
    if not (_text(d.get("text"), MAX_TEXT) and str(d.get("text", "")).strip()):
        out[f"{path}.text"] = f"Un texte de {MAX_TEXT} caractères au plus."
    if "tone" in d and d["tone"] not in TONES:
        out[f"{path}.tone"] = "Ton : ok, warn ou bad."
    return out


def check_clock(d: dict, path: str) -> dict[str, str]:
    if set(d) - {"timezone", "format", "label"}:
        return {path: "Affichage d'une horloge : timezone, format, label."}
    out: dict[str, str] = {}
    tz = d.get("timezone", "Europe/Paris")
    if not (isinstance(tz, str) and tz in available_timezones()):
        out[f"{path}.timezone"] = "Un fuseau horaire IANA (Europe/Paris, UTC, America/New_York…)."
    else:
        ZoneInfo(tz)
    if d.get("format", "datetime") not in CLOCK_FORMATS:
        out[f"{path}.format"] = "Format : time, date ou datetime."
    if "label" in d and not _text(d["label"], 120):
        out[f"{path}.label"] = "120 caractères au plus."
    return out
