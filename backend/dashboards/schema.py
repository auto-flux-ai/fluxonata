"""What a dashboard may contain, checked at every boundary (API, MCP): keys, sizes, kinds of source, display of each kind of widget."""

import re

from runs import sql_node
from tenancy.models import Environment
from triggers import formengine

from . import displays

MAX_WIDGETS = 24
MAX_DASHBOARDS = 50
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
WIDGET_KEYS = {"key", "kind", "title", "source", "display", "refresh_seconds", "environment", "layout"}
MIN_REFRESH, MAX_REFRESH = 60, 86400
SPANS, MAX_HEIGHT = (3, 4, 6, 8, 12), 3  # ancienne forme {span, height} : encore acceptée (assistants), convertie
GRID_COLS, GRID_MAX_ROWS, MAX_H = 12, 100, 12  # grille de 12 colonnes (rangées de 64 px)
LEGACY_ROW_UNITS = 3  # une hauteur de l'ancienne forme = 3 rangées
METRICS = ("runs_total", "runs_failed", "runs_running", "success_rate", "runs_per_day", "runs_by_workflow")
SCALAR_METRICS = ("runs_total", "runs_failed", "runs_running", "success_rate")
SOURCE_KEYS = {
    "http": {"type", "connection", "path", "value_path"},
    "sql": {"type", "connection", "statement", "max_rows", "timeout_seconds"},
    "workflow": {"type", "workflow", "value_path"},
    "metric": {"type", "name", "days"},
    "static": {"type"},  # texte et horloge : rien à lire
}
KINDS = ("kpi", "chart", "table", "gauge", "list", "text", "clock", "status")
TONES, WHENS = ("ok", "warn", "bad"), ("gte", "gt", "lte", "lt")
MAX_COLUMNS, MAX_TABLE_ROWS = 8, 100


def _text(v, limit: int) -> bool:
    return isinstance(v, str) and len(v) <= limit


def _int(v, lo: int, hi: int) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def _check_texts(src: dict, path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in ("connection", "path", "value_path", "workflow"):
        if name in src and not (_text(src[name], 300) and (src[name] or name == "value_path")):
            out[f"{path}.{name}"] = "Texte de 300 caractères au plus."
    return out


def _check_http(src: dict, path: str) -> dict[str, str]:
    p = src.get("path", "")
    if not (isinstance(p, str) and p.startswith("/")) or any(c in p for c in "\\\r\n \t{}"):
        return {f"{path}.path": "Un chemin qui commence par « / », sans espace ni {champ} (aucun paramètre ici)."}
    return {}


def _check_sql(src: dict, path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        sql_node.clean_query(src.get("statement"))
    except sql_node.SqlStepError as exc:
        out[f"{path}.statement"] = exc.message
    for name, lo, hi in (("max_rows", 1, 200), ("timeout_seconds", 1, 60)):
        if name in src and not _int(src[name], lo, hi):
            out[f"{path}.{name}"] = f"Un entier de {lo} à {hi}."
    return out


def _check_metric(src: dict, path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if src.get("name") not in METRICS:
        out[f"{path}.name"] = f"Indicateur : {', '.join(METRICS)}."
    if "days" in src and not _int(src["days"], 1, 90):
        out[f"{path}.days"] = "De 1 à 90 jours."
    return out


def _check_source(src, path: str) -> dict[str, str]:
    if not isinstance(src, dict) or src.get("type") not in SOURCE_KEYS:
        return {path: "Source : http, sql, workflow, metric (ou static pour un texte ou une horloge)."}
    kind = src["type"]
    if set(src) - SOURCE_KEYS[kind]:
        return {path: "Source invalide : clé inconnue."}
    out = _check_texts(src, path)
    if kind in ("http", "sql") and not src.get("connection"):
        out[f"{path}.connection"] = "Choisissez une connexion de l'espace."
    if kind == "workflow" and not src.get("workflow"):
        out[f"{path}.workflow"] = "Indiquez le workflow dont on lit le dernier résultat."
    check = {"http": _check_http, "sql": _check_sql, "metric": _check_metric}.get(kind)
    return {**out, **(check(src, path) if check else {})}


def _check_trend(d: dict, path: str) -> dict[str, str]:
    out = {f"{path}.{f}": "true ou false." for f in ("trend", "sparkline") if f in d and not isinstance(d[f], bool)}
    if d.get("good", "up") not in ("up", "down"):
        out[f"{path}.good"] = "Le sens qui est une bonne nouvelle : up ou down."
    return out


def _check_kpi(d: dict, path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if set(d) - {"label", "unit", "decimals", "thresholds", "trend", "sparkline", "good"}:
        return {path: "Affichage d'un indicateur : label, unit, decimals, thresholds, trend, sparkline, good."}
    out.update(_check_trend(d, path))
    if "label" in d and not _text(d["label"], 120):
        out[f"{path}.label"] = "120 caractères au plus."
    if "unit" in d and not _text(d["unit"], 12):
        out[f"{path}.unit"] = "12 caractères au plus."
    if "decimals" in d and not _int(d["decimals"], 0, 4):
        out[f"{path}.decimals"] = "De 0 à 4."
    th = d.get("thresholds", [])
    if not isinstance(th, list) or len(th) > 3:
        out[f"{path}.thresholds"] = "Trois seuils au plus."
    else:
        for i, t in enumerate(th):
            ok = isinstance(t, dict) and set(t) == {"when", "value", "tone"}
            if not ok or t["when"] not in WHENS or t["tone"] not in TONES:
                out[f"{path}.thresholds.{i}"] = "Seuil : {when: gte|gt|lte|lt, value: nombre, tone: ok|warn|bad}."
            elif isinstance(t["value"], bool) or not isinstance(t["value"], (int, float)) or t["value"] != t["value"]:
                out[f"{path}.thresholds.{i}.value"] = "Un nombre est attendu."
    return out


def _check_table(d: dict, path: str) -> dict[str, str]:
    if set(d) - {"columns", "max_rows"}:
        return {path: "Affichage d'un tableau : columns, max_rows."}
    out: dict[str, str] = {}
    cols = d.get("columns", [])
    if not isinstance(cols, list) or len(cols) > MAX_COLUMNS or not all(_text(c, 64) and c for c in cols):
        out[f"{path}.columns"] = f"{MAX_COLUMNS} colonnes au plus."
    if "max_rows" in d and not _int(d["max_rows"], 1, MAX_TABLE_ROWS):
        out[f"{path}.max_rows"] = f"De 1 à {MAX_TABLE_ROWS}."
    return out


def _check_display(kind: str, d, path: str) -> dict[str, str]:
    if not isinstance(d, dict):
        return {path: "Un objet est attendu."}
    if kind == "kpi":
        return _check_kpi(d, path)
    if kind == "gauge":
        return displays.check_gauge(d, path, _check_kpi)
    if kind == "list":
        return displays.check_list(d, path)
    if kind == "status":
        return displays.check_status(d, path)
    if kind == "text":
        return displays.check_text(d, path)
    if kind == "clock":
        return displays.check_clock(d, path)
    if kind == "table":
        return _check_table(d, path)
    if "rows" in d:
        return {f"{path}.rows": "Les lignes viennent de la source, pas de l'affichage."}
    return formengine.check_chart(d, path)


def _check_layout(lay, path: str) -> dict:
    """Placement : {x, y, w, h} sur une grille de 12 colonnes (x et y ensemble, ou absents : placement automatique) ; ancienne forme {span, height} acceptée."""
    if lay is None:
        return {}
    msg = {
        path: f"Placement : x (0 à {GRID_COLS - 1}) et y (0 à {GRID_MAX_ROWS - 1}) ensemble ou absents, largeur w de 1 à {GRID_COLS} sans dépasser la grille, hauteur h de 1 à {MAX_H}."
    }
    if not isinstance(lay, dict):
        return msg
    if set(lay) <= {"span", "height"}:
        ok = lay.get("span", 6) in SPANS and _int(lay.get("height", 1), 1, MAX_HEIGHT)
        return {} if ok else msg
    ok = (
        set(lay) <= {"x", "y", "w", "h"}
        and _int(lay.get("w", 6), 1, GRID_COLS)
        and _int(lay.get("h", 4), 1, MAX_H)
        and ("x" in lay) == ("y" in lay)
        and (("x" not in lay) or (_int(lay["x"], 0, GRID_COLS - 1) and _int(lay["y"], 0, GRID_MAX_ROWS - 1)))
        and lay.get("x", 0) + lay.get("w", 6) <= GRID_COLS
    )
    return {} if ok else msg


def _size(lay: dict | None) -> tuple[int, int]:
    lay = lay or {}
    if "span" in lay or "height" in lay:
        return lay.get("span", 6), lay.get("height", 1) * LEGACY_ROW_UNITS
    return lay.get("w", 6), lay.get("h", 4)


def arrange(layouts: list) -> tuple[list[dict], list[int]]:
    """Normalised {x, y, w, h} for each widget, and the indexes of those that overlap an earlier one.
    A widget with an explicit position keeps it; the others (legacy or without x/y) take the first free spot, row by row."""
    taken: set[tuple[int, int]] = set()
    out: list[dict | None] = [None] * len(layouts)
    clashes: list[int] = []
    for i, lay in enumerate(layouts):
        if isinstance(lay, dict) and "x" in lay and "y" in lay and "span" not in lay:
            w, h = _size(lay)
            cells = {(lay["x"] + dx, lay["y"] + dy) for dx in range(w) for dy in range(h)}
            if cells & taken:
                clashes.append(i)
            taken |= cells
            out[i] = {"x": lay["x"], "y": lay["y"], "w": w, "h": h}
    for i, lay in enumerate(layouts):
        if out[i] is not None:
            continue
        w, h = _size(lay if isinstance(lay, dict) else None)
        y = 0
        while out[i] is None:
            for x in range(GRID_COLS - w + 1):
                cells = {(x + dx, y + dy) for dx in range(w) for dy in range(h)}
                if not cells & taken:
                    taken |= cells
                    out[i] = {"x": x, "y": y, "w": w, "h": h}
                    break
            y += 1
    return [o for o in out if o is not None], clashes


def _place(clean: list[dict], problems: dict) -> dict:
    """Writes the normalised placement into each widget; overlaps are problems (nothing is placed while a layout is malformed)."""
    if any(k.endswith(".layout") for k in problems):
        return {}
    placed, clashes = arrange([w.get("layout") for w in clean])
    for w, lay in zip(clean, placed, strict=True):
        w["layout"] = lay
    return {f"widgets.{i}.layout": "Ce widget en recouvre un autre." for i in clashes}


def _check_kind_source(kind, src, path: str) -> dict[str, str]:
    """A figure (kpi, gauge) reads one value, a chart/table/list reads rows, a text or a clock reads nothing."""
    if not isinstance(src, dict):
        return {}
    kind_of_source = src.get("type")
    if (kind in displays.STATIC_KINDS) != (kind_of_source == "static"):
        return {path: "Un texte ou une horloge n'a pas de source (static) ; les autres genres lisent une source."}
    scalar = kind in ("kpi", "gauge")
    if kind_of_source == "metric" and (src.get("name") in SCALAR_METRICS) != scalar:
        if scalar:
            return {f"{path}.name": "Une valeur chiffrée lit : runs_total, runs_failed, runs_running ou success_rate."}
        return {f"{path}.name": "Ce genre de widget lit des lignes : runs_per_day ou runs_by_workflow."}
    return {}


def check_widget(w, path: str) -> dict[str, str]:
    """The problems of one widget (shape only: connections and workflows are checked against the workspace by `check_references`)."""
    if not isinstance(w, dict) or set(w) - WIDGET_KEYS - {"snapshot"}:
        return {path: "Widget invalide."}
    out: dict[str, str] = {}
    if not (isinstance(w.get("key"), str) and KEY_RE.match(w["key"])):
        out[f"{path}.key"] = "Identifiant : minuscules, chiffres, - et _ (64 au plus)."
    if w.get("kind") not in KINDS:
        out[f"{path}.kind"] = f"Genre : {', '.join(KINDS)}."
        return out
    if not (_text(w.get("title"), 120) and w["title"].strip()):
        out[f"{path}.title"] = "Un titre de 120 caractères au plus."
    out.update(_check_source(w.get("source"), f"{path}.source"))
    out.update(_check_display(w["kind"], w.get("display", {}), f"{path}.display"))
    if not _int(w.get("refresh_seconds", 300), MIN_REFRESH, MAX_REFRESH):
        out[f"{path}.refresh_seconds"] = f"De {MIN_REFRESH} à {MAX_REFRESH} secondes."
    if w.get("environment", "prod") not in Environment.Kind.values:
        out[f"{path}.environment"] = "Environnement : dev, test ou prod."
    out.update(_check_layout(w.get("layout"), f"{path}.layout"))
    out.update(_check_kind_source(w.get("kind"), w.get("source"), f"{path}.source"))
    return out


def check_references(workspace, user, widgets: list[dict]) -> dict[str, str]:
    """Connections and workflows named by the sources exist in this workspace (and the person may read the workflow they publish)."""
    from runs import http_node
    from workflows import access

    out: dict[str, str] = {}
    envs = {e.kind: e.pk for e in Environment.objects.filter(workspace=workspace)}
    for i, w in enumerate(widgets):
        src, env = w["source"], envs.get(w.get("environment", "prod"))
        at = f"widgets.{i}.source"
        if env is None:
            out[f"widgets.{i}.environment"] = "Cet environnement n'existe pas dans l'espace."
        elif src["type"] == "http" and http_node.find_connection(workspace.pk, env, src["connection"]) is None:
            out[f"{at}.connection"] = "Connexion HTTP introuvable pour cet environnement."
        elif src["type"] == "sql" and sql_node.find_connection(workspace.pk, env, src["connection"]) is None:
            out[f"{at}.connection"] = "Connexion de base de données introuvable pour cet environnement."
        elif src["type"] == "workflow":
            try:
                access.workflow_or_404(user, workspace, src["workflow"])
            except Exception:  # noqa: BLE001 - unknown, or private to a folder the person cannot read: nothing says which
                out[f"{at}.workflow"] = "Workflow introuvable."
    return out


def _check_flags(raw: dict) -> tuple[tuple, dict]:
    """((is_home, published, for_catalog), problems): three booleans; a draft is neither the home page nor read by the catalogue."""
    home, published, for_catalog = raw.get("is_home", False), raw.get("published", True), raw.get("for_catalog", False)
    problems: dict = {}
    for field, value in (("is_home", home), ("published", published), ("for_catalog", for_catalog)):
        if not isinstance(value, bool):
            problems[field] = "Vrai ou faux."
    if home is True and published is False:
        problems["is_home"] = "Un brouillon ne peut pas être l'accueil : publiez-le d'abord."
    return (home, published, for_catalog), problems


def check_dashboard(raw) -> tuple[dict, dict]:
    """(cleaned definition {name, description, is_home, widgets}, problems keyed like the API answers them)."""
    if not isinstance(raw, dict):
        return {}, {"non_field_errors": "Un objet est attendu."}
    problems: dict = {}
    name, desc = raw.get("name"), raw.get("description", "")
    if not (_text(name, 120) and name.strip()):
        problems["name"] = "Un nom de 120 caractères au plus."
    if not _text(desc, 500):
        problems["description"] = "500 caractères au plus."
    flags, flag_problems = _check_flags(raw)
    problems.update(flag_problems)
    home, published, for_catalog = flags
    widgets = raw.get("widgets", [])
    if not isinstance(widgets, list) or len(widgets) > MAX_WIDGETS:
        return {}, {**problems, "widgets": f"{MAX_WIDGETS} widgets au plus."}
    keys: set = set()
    for i, w in enumerate(widgets):
        problems.update(check_widget(w, f"widgets.{i}"))
        key = w.get("key") if isinstance(w, dict) else None
        if key in keys:
            problems[f"widgets.{i}.key"] = "Identifiant déjà utilisé dans ce tableau."
        keys.add(key)
    clean = [{k: v for k, v in w.items() if k != "snapshot"} for w in widgets if isinstance(w, dict)]
    problems.update(_place(clean, problems))
    return {
        "name": name,
        "description": desc,
        "is_home": home,
        "published": published,
        "for_catalog": for_catalog is True,
        "widgets": clean,
    }, problems
