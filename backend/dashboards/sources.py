"""Reading a widget's source and shaping what it gives for its kind of widget. Pure functions + the calls a worker makes.

A reading never relays what the source said: a failure is a code (`SourceError`) that the snapshot turns into a fixed neutral message."""

import json
import re
from types import SimpleNamespace

from runs import http_node, sql_node
from triggers import formengine, lookups

MAX_SNAPSHOT_BYTES = 100_000
NUMBER_RE = re.compile(r"^\s*-?\d+([.,]\d+)?(e-?\d+)?\s*$", re.IGNORECASE)
MESSAGES = {
    "connection": "La connexion de ce widget est introuvable.",
    "workflow": "Aucun résultat de workflow à afficher pour l'instant.",
    "shape": "La réponse de la source n'a pas la forme attendue.",
    "size": "La réponse de la source est trop volumineuse.",
    "source": "La source n'a pas répondu.",
}


class SourceError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def message(code: str) -> str:
    return MESSAGES.get(code, MESSAGES["source"])


def _number(v):
    """A finite number from a number or a numeric text (a database hands decimals back as text), else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v if v == v and abs(v) != float("inf") else None
    if isinstance(v, str) and NUMBER_RE.match(v):
        n = float(v.replace(",", "."))
        return int(n) if n.is_integer() and abs(n) < 1e15 else n
    return None


def tone_of(value, thresholds: list[dict]):
    """The tone of the first threshold that holds, in the order given (the designer puts the strictest first)."""
    n = _number(value)
    if n is None:
        return None
    for t in thresholds or []:
        ok = {"gte": n >= t["value"], "gt": n > t["value"], "lte": n <= t["value"], "lt": n < t["value"]}[t["when"]]
        if ok:
            return t["tone"]
    return None


def _scalar(raw):
    if isinstance(raw, bool):
        return int(raw)
    if _number(raw) is not None:
        return _number(raw)
    if isinstance(raw, str):
        return raw[:200]
    raise SourceError("shape")


def _rows(raw) -> list[dict]:
    if not isinstance(raw, list):
        raise SourceError("shape")
    rows = formengine.clean_chart_rows(raw)
    if raw and not rows:
        raise SourceError("shape")
    return _numeric_columns(rows)


def _numeric_columns(rows: list[dict]) -> list[dict]:
    """A column whose every filled cell is a numeric text becomes numbers (a database sends decimals as text): the charts need numbers."""
    cols = {k for r in rows for k in r}
    for k in cols:
        cells = [r[k] for r in rows if r.get(k) is not None]
        if cells and all(isinstance(c, str) and NUMBER_RE.match(c) for c in cells):
            for r in rows:
                if r.get(k) is not None:
                    r[k] = _number(r[k])
    return rows


def pick(source: dict, body):
    """The part of a source's raw result that the widget shows (`value_path` in a reply, the first cell of a query for an indicator)."""
    path = source.get("value_path", "")
    if source["type"] == "sql":
        rows = body.get("rows", []) if isinstance(body, dict) else body
        return rows if not path else [http_node._dig(r, path) for r in rows]
    return http_node._dig(body, path) if path else body


PATH_FIELDS = ("title", "subtitle", "value", "badge", "progress", "x", "label", "status", "detail")


def path_columns(display: dict) -> list[str]:
    """The columns a widget names with a path through a nested reply (`cve.metrics.score`): what is shown from an object inside each row."""
    names = [display.get(k) for k in PATH_FIELDS]
    names += list(display.get("columns") or []) + list(display.get("y") or [])
    return list(dict.fromkeys(n for n in names if isinstance(n, str) and "." in n))


def with_paths(display: dict, value):
    """Rows where each named path is lifted to a column of its own (the nested part is otherwise dropped, rows being flat in a snapshot).
    A key that already holds the dotted name (`a.b` as is) wins over the path. Only simple values are lifted."""
    wanted = path_columns(display)
    if not wanted or not isinstance(value, list):
        return value
    out = []
    for row in value:
        if not isinstance(row, dict):
            out.append(row)
            continue
        lifted = {}
        for name in wanted:
            cell = row[name] if name in row else http_node._dig(row, name)
            lifted[name] = cell if isinstance(cell, (str, int, float, bool)) or cell is None else None
        out.append({**lifted, **{k: v for k, v in row.items() if k not in lifted}})
    return out


def shape(kind: str, display: dict, source: dict, body) -> dict:
    """The snapshot data for a widget kind from the raw result of its source. Raises SourceError('shape')."""
    value = pick(source, body)
    if kind in ("text", "clock"):
        return {}
    if kind in ("kpi", "gauge"):
        if source["type"] == "sql" and isinstance(
            value, list
        ):  # first row, first column (or the column named by value_path)
            first = value[0] if value else None
            if source.get("value_path"):
                value = first
            elif isinstance(first, dict) and first:
                value = next(iter(first.values()))
            else:
                value = None
        if value is None and source["type"] in (
            "metric",
            "sql",
        ):  # no data yet (no finished run, a NULL cell): shown as « — », not an error
            return {"value": None, "tone": None}
        scalar = _scalar(value)
        return {"value": scalar, "tone": tone_of(scalar, display.get("thresholds", []))}
    return _shape_rows(kind, display, _rows(with_paths(display, value)))


def _shape_rows(kind: str, display: dict, rows: list[dict]) -> dict:
    if kind == "table":
        columns = list(display.get("columns") or [])
        if not columns:
            for r in rows:
                columns += [k for k in r if k not in columns]
            columns = columns[: formengine.MAX_CHART_COLUMNS][:8]
        limit = int(display.get("max_rows") or 100)
        return {"columns": columns, "rows": [{c: r.get(c) for c in columns} for r in rows[:limit]]}
    if kind == "status":
        columns = [display[k] for k in ("label", "status", "detail") if display.get(k)]
        limit = int(display.get("max_rows") or 40)
        return {"rows": [{c: r.get(c) for c in dict.fromkeys(columns)} for r in rows[:limit]]}
    if kind == "list":
        columns = [display[k] for k in ("title", "subtitle", "value", "badge", "progress") if display.get(k)]
        limit = int(display.get("max_rows") or 8)
        return {"rows": [{c: r.get(c) for c in dict.fromkeys(columns)} for r in rows[:limit]]}
    return {"rows": rows}


def check_size(data: dict) -> dict:
    if len(json.dumps(data, default=str)) > MAX_SNAPSHOT_BYTES:
        raise SourceError("size")
    return data


def _fetch_sql(widget, workspace):
    src = widget.source
    env = _env_id(widget, workspace)
    try:
        spec = sql_node.prepare(
            {k: src[k] for k in ("connection", "statement", "max_rows", "timeout_seconds") if k in src},
            lambda v, _ctx: v,
            {},
            workspace.pk,
            env,
        )
    except sql_node.SqlStepError as exc:
        raise SourceError("connection" if exc.code == "CONNECTION_MISSING" else "shape") from None
    run = SimpleNamespace(workspace=workspace, workspace_id=workspace.pk, environment_id=env)
    # what `sql_node.execute` reads of a step run; `audit=False`: a refresh every few minutes would fill the audit trail
    out, error = sql_node.execute(SimpleNamespace(http_job={"spec": spec}, run=run, audit=False))
    if error is not None or out is None:
        raise SourceError("source")
    return out


def _env_id(widget, workspace):
    from tenancy.models import Environment

    env = Environment.objects.filter(workspace=workspace, kind=widget.environment).first()
    if env is None:
        raise SourceError("connection")
    return env.pk


def _fetch_http(widget, workspace):
    src = {"connection": widget.source["connection"], "path": widget.source["path"], "params": []}
    try:
        return lookups.fetch_body(workspace.pk, _env_id(widget, workspace), src, {})
    except ValueError as exc:
        raise SourceError("connection" if str(exc) == "connection" else "source") from None


def _fetch_workflow(widget, workspace):
    from runs.models import WorkflowRun

    run = (
        WorkflowRun.objects.filter(
            workspace=workspace,
            workflow_version__workflow__slug=widget.source["workflow"],
            environment__kind=widget.environment,
            status="succeeded",
            parent_step__isnull=True,
        )
        .order_by("-finished_at", "-id")
        .first()
    )
    if run is None or run.outputs is None:
        raise SourceError("workflow")
    return run.outputs


def metric(workspace, widget, user=None):
    from runs import stats

    name, days = widget.source["name"], int(widget.source.get("days") or 7)
    data = stats.dashboard(workspace, days=days, environment=widget.environment, user=user)
    totals = data["totals"]
    if name == "runs_total":
        return totals["runs"]
    if name == "runs_failed":
        return totals["failed"]
    if name == "runs_running":
        return totals["running"]
    if name == "success_rate":
        rate = totals["failure_rate"]
        return None if rate is None else round(100 - rate, 1)
    if name == "runs_per_day":
        return data["per_day"]
    return [
        {"workflow": w["name"] or w["workflow"], "runs": w["runs"], "failed": w["failed"]} for w in data["by_workflow"]
    ]


def fetch(widget) -> object:
    """The raw result of the widget's source (a worker's job). Raises SourceError."""
    workspace = widget.dashboard.workspace
    kind = widget.source["type"]
    if kind == "metric":
        return metric(workspace, widget, widget.dashboard.updated_by)
    return {"http": _fetch_http, "sql": _fetch_sql, "workflow": _fetch_workflow}[kind](widget, workspace)


def snapshot_data(widget) -> dict:
    """Fetch and shape: the data a snapshot keeps for this widget."""
    return check_size(shape(widget.kind, widget.display, widget.source, fetch(widget)))
