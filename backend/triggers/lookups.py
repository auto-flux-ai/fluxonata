"""Dynamic lists of public forms (a select whose options come from a web service).

The web process only queues a `FormLookup` and reads its outcome; a thread of `run_worker` does the call, through the
workspace's connection (credentials stay on the server) and `core.netsec` (no private address, no redirect, bounded
size and time). The visitor never chooses the address: only the values of the placeholders of the path set by the
designer, URL-encoded, so the host cannot change. Upstream errors are not relayed to anonymous visitors."""

import hashlib
import json
import logging
import threading
from datetime import timedelta
from urllib.parse import quote, urlsplit

from django.db import close_old_connections, transaction
from django.utils import timezone

from runs import http_node
from vault import auth

from . import shaping
from .models import FormLookup

log = logging.getLogger("fluxonata.forms.lookups")
CACHE_FOR = timedelta(seconds=60)
KEEP_FOR = timedelta(minutes=10)
OFFER_FOR = timedelta(hours=1)  # une liste réussie reste vérifiable aussi longtemps (audit Z3-04)
STALE_AFTER = timedelta(minutes=2)
MAX_QUEUED_PER_FORM = 20
MAX_PARAMS, MAX_PARAM_LEN, MAX_OPTIONS = 5, 200, 200
LOOKUP_MAX_BYTES = 1024 * 1024  # a reply may be big (a policy file, a directory); beyond this it is refused whole
GENERIC_ERROR = "La liste n'a pas pu être chargée. Réessayez plus tard."


def clean_params(raw, allowed: list[str]) -> dict[str, str]:
    """Only the placeholders the designer declared, as short texts."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k in allowed[:MAX_PARAMS]:
        v = raw.get(k)
        if isinstance(v, (str, int, float)) and not isinstance(v, bool):
            out[k] = str(v)[:MAX_PARAM_LEN]
    return out


KINDS = ("options", "prefill")


def find_source(form, field_key: str, kind: str = "options", slot: str = "") -> dict | None:
    """The data source of a field of a public form (its published definition)."""
    return source_in(form.published_definition, field_key, kind, slot)


def field_in(definition, field_key: str) -> dict | None:
    for section in (definition or {}).get("sections", []):
        for f in section.get("fields", []):
            if f.get("key") == field_key:
                return f
    return None


def detail_keys(field: dict | None) -> list[str]:
    """The fields (by key) that the options of a custom control field open: the shared sub-fields of the control, calculated ones apart."""
    spec = ((field or {}).get("control") or {}).get("spec") or {}
    return [
        p["key"]
        for p in spec.get("parts", [])
        if p.get("type") not in ("heading", "paragraph", "divider", "group") and not p.get("compute")
    ][:50]


def source_in(definition, field_key: str, kind: str = "options", slot: str = "") -> dict | None:
    """Where a field of a form gets its data: a dynamic list has a `source`; a custom control field may have a `source` (its options,
    if the control accepts them), `sources` (one reading per slot of the control, each its own connection) and a `prefill` (its whole
    value). The reading is the form field's: the control carries none."""
    f = field_in(definition, field_key)
    if f is None:
        return None
    if slot:
        found = (f.get("sources") or {}).get(slot) if kind == "options" and f.get("type") == "custom" else None
        return found if isinstance(found, dict) and "field" not in found else None  # « field » : no service to call
    found = (
        f.get("source") if kind == "options" else (f.get("prefill") if f.get("type") in ("custom", "chart") else None)
    )
    return found if isinstance(found, dict) else None


def _digest(*parts) -> str:
    return hashlib.sha256(json.dumps(list(parts), sort_keys=True).encode()).hexdigest()


def enqueue(form, field_key: str, params: dict, kind: str = "options", slot: str = "") -> FormLookup | None:
    """The lookup to follow: a recent identical one when there is one, else a new queued one. None when the queue of
    this form is full (the caller answers 429)."""
    digest = _digest(field_key, params, kind, slot) if slot else _digest(field_key, params, kind)
    now = timezone.now()
    recent = (
        form.lookups.filter(params_hash=digest, created_at__gte=now - CACHE_FOR)
        .exclude(status=FormLookup.Status.FAILED)
        .order_by("-created_at")
        .first()
    )
    if recent is not None:
        return recent
    if form.lookups.filter(status=FormLookup.Status.QUEUED).count() >= MAX_QUEUED_PER_FORM:
        return None
    return FormLookup.objects.create(
        form=form, field_key=field_key, params=params, params_hash=digest, kind=kind, slot=slot
    )


def enqueue_for_version(
    version, environment, user, field_key: str, params: dict, kind: str = "options", slot: str = ""
) -> FormLookup | None:
    """Same for a signed-in person launching a workflow: a recent identical lookup (same version, same environment)
    is reused whoever asked, since the options come from the designer's path and not from the person."""
    digest = (
        _digest(field_key, params, environment.pk, kind, slot)
        if slot
        else _digest(field_key, params, environment.pk, kind)
    )
    rows = FormLookup.objects.filter(workflow_version=version)
    recent = (
        rows.filter(params_hash=digest, created_at__gte=timezone.now() - CACHE_FOR)
        .exclude(status=FormLookup.Status.FAILED)
        .order_by("-created_at")
        .first()
    )
    if recent is not None:
        return recent
    if rows.filter(status=FormLookup.Status.QUEUED).count() >= MAX_QUEUED_PER_FORM:
        return None
    return FormLookup.objects.create(
        workflow_version=version,
        environment=environment,
        requested_by=user,
        field_key=field_key,
        params=params,
        params_hash=digest,
        kind=kind,
        slot=slot,
    )


def _context(lookup: FormLookup) -> tuple[dict | None, int, int | None]:
    """(definition, workspace id, environment id) the lookup runs in; nothing for a form switched off meanwhile."""
    form = lookup.form if lookup.form_id else None
    if form is not None:
        return (form.published_definition if form.enabled else None), form.workspace_id, form.environment_id
    version = lookup.workflow_version
    if version is None:
        raise ValueError("La recherche n'est rattachée ni à un formulaire ni à une version de workflow.")
    return (version.graph or {}).get("input_form"), version.workflow.workspace_id, lookup.environment_id


def build_url(conn, source: dict, params: dict) -> str:
    base = str((conn.config or {}).get("base_url", "")).rstrip("/")
    path = str(source.get("path", ""))
    if not base or not path.startswith("/") or any(c in path for c in "\\\r\n \t"):
        raise ValueError("path")
    for k in source.get("params", []):
        path = path.replace("{" + k + "}", quote(params.get(k, ""), safe=""))
    if "{" in path and "}" in path:
        raise ValueError("placeholder")
    url = base + path
    if urlsplit(url).hostname != urlsplit(base).hostname:
        raise ValueError("host")
    return url


MAX_DATA_TEXT = 500


def _data(item, keys) -> dict:
    """What an option carries for the fields it opens (flat, by field key): scalars only, they pre-fill the details when it is chosen."""
    if not isinstance(item, dict):
        return {}
    out: dict[str, bool | int | float | str] = {}
    for key in keys:
        v = item.get(key)
        if isinstance(v, bool) or (isinstance(v, (int, float)) and abs(v) < 1e15):
            out[key] = v
        elif isinstance(v, str) and len(v) <= MAX_DATA_TEXT:
            out[key] = v
    return out


def to_options(body, source: dict, limit: int = MAX_OPTIONS, keys=(), params: dict | None = None) -> list[dict]:
    """The options a reply gives with a reading (see `shaping`): items, filter, value, label, group, disabled, sort, at most `limit`."""
    rows = shaping.items(body, source, params)
    where, label_expr = shaping.compiled(source)
    entries = source.get("items_as") == "entries"
    value_path = source.get("value_path") or ("key" if entries else "")
    out, seen = [], set()
    for item in rows:
        if not shaping.keeps(where, item):
            continue
        value = http_node._dig(item, value_path) if value_path else item
        label = shaping.label_of(
            label_expr, item, http_node._dig(item, source["label_path"]) if source.get("label_path") else value
        )
        if isinstance(value, bool) or not isinstance(value, (str, int, float)) or value == "":
            continue
        value = str(value)[:200]
        if value in seen:
            continue
        seen.add(value)
        option: dict[str, object] = {"value": value, "label": str(label if label is not None else value)[:200]}
        group = http_node._dig(item, source["group_path"]) if source.get("group_path") else None
        if isinstance(group, (str, int, float)) and not isinstance(group, bool) and str(group):
            option["group"] = str(group)[:120]
        if source.get("disabled_path") and http_node._dig(item, source["disabled_path"]) is True:
            option["disabled"] = True
        data = _data(item, keys)
        if data:
            option["data"] = data
        out.append(option)
        if len(out) >= limit and not source.get("sort"):
            break  # without a sort the first ones are the ones kept; with a sort every item is read first
    return shaping.ordered(out, source.get("sort", ""))[:limit]


MAX_PREFILL = 100_000


def to_rows(body, cfg: dict) -> list[dict]:
    """The rows a service hands to a chart: a list of flat objects, bounded and cleaned like the rows a workflow computes. A reply that is
    not a list of objects is refused whole (no chart drawn from half a reply)."""
    from . import formengine

    value = http_node._dig(body, cfg["value_path"]) if cfg.get("value_path") else body
    if not isinstance(value, list) or len(json.dumps(value, default=str)) > MAX_PREFILL:
        raise ValueError("value")
    rows = formengine.clean_chart_rows(value)
    if value and not rows:
        raise ValueError("shape")
    return rows


def to_value(body, cfg: dict, field: dict):
    """The value a service hands to a custom control, as the control keeps it. A reply that does not respect the control's
    description is refused whole: nothing partial is pre-filled. For a chart: its rows (see `to_rows`)."""
    from . import formcontrols

    if field.get("type") == "chart":
        return to_rows(body, cfg)
    value = http_node._dig(body, cfg["value_path"]) if cfg.get("value_path") else body
    if value is None or len(json.dumps(value, default=str)) > MAX_PREFILL:
        raise ValueError("value")
    kept, problem = formcontrols.process({**field, "required": False}, value)
    if problem:
        raise ValueError("shape")
    return kept


_MISS = object()


def _reply_key(connection_id, url: str) -> str:
    return "lookup-reply:" + hashlib.sha256(f"{connection_id}|{url}".encode()).hexdigest()


def _cached_reply(connection_id, url: str):
    """The reply of this very request made a moment ago (the same connection, the same address, no credentials in the key): the
    two lists of a cascade often read the same big file, which is fetched once."""
    from django.core.cache import cache

    return cache.get(_reply_key(connection_id, url), _MISS)


def _keep_reply(connection_id, url: str, body) -> None:
    from django.core.cache import cache

    if isinstance(body, (dict, list)):
        cache.set(_reply_key(connection_id, url), body, int(CACHE_FOR.total_seconds()))


def fetch_body(workspace_id, environment_id, source: dict, params: dict):
    """The JSON reply of a web service read through a connection of the workspace (credentials stay on the server, `core.netsec` guards the
    call, reply bounded, short cache). Raises ValueError (never relays what the service said). Shared by the dynamic lists and the dashboards."""
    name = shaping.connection_for(source, params)
    conn = http_node.find_connection(workspace_id, environment_id, name) if name else None
    if (
        conn is None
    ):  # also when the visitor's value is not one of the connections the designer allowed: nothing is called
        raise ValueError("connection")
    url = build_url(conn, source, params)
    url_sent = url
    creds = auth.credentials(conn)
    body = _cached_reply(conn.pk, url)
    if body is _MISS:
        if creds.query:
            url_sent = http_node._with_query(url, creds.query)
        spec = {"method": "GET", "body": None, "timeout": 10, "max_bytes": LOOKUP_MAX_BYTES}
        result, error, _ = http_node._send(
            spec, url_sent, {"Accept": "application/json", **creds.headers}, creds.secrets, creds.signer
        )
        if error is not None or result is None or not result["ok"] or result.get("truncated"):
            raise ValueError("upstream")
        body = result["body"]
        _keep_reply(conn.pk, url, body)
    return body


def run_lookup(lookup: FormLookup) -> None:
    definition, workspace_id, environment_id = _context(lookup)
    source = source_in(definition, lookup.field_key, lookup.kind, lookup.slot)
    if source is None:
        raise ValueError("gone")
    body = fetch_body(workspace_id, environment_id, source, lookup.params)
    if lookup.kind == "prefill":
        lookup.options = to_value(body, source, field_in(definition, lookup.field_key) or {})
    else:
        keys = [] if lookup.slot else detail_keys(field_in(definition, lookup.field_key))  # a slot offers plain choices
        lookup.options = to_options(body, source, keys=keys, params=lookup.params)


def claim_next(worker_id: str) -> FormLookup | None:
    with transaction.atomic():
        row = (
            FormLookup.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("form", "form__workspace", "workflow_version__workflow")
            .filter(status=FormLookup.Status.QUEUED)
            .order_by("created_at")
            .first()
        )
        if row is None:
            return None
        row.status, row.claimed_by, row.heartbeat_at = FormLookup.Status.RUNNING, worker_id, timezone.now()
        row.save(update_fields=["status", "claimed_by", "heartbeat_at"])
        return row


def process_one(worker_id: str) -> bool:
    lookup = claim_next(worker_id)
    if lookup is None:
        return False
    try:
        run_lookup(lookup)
        lookup.status = FormLookup.Status.DONE
    except Exception as exc:  # noqa: BLE001 - whatever happens, the visitor gets the same neutral message
        log.warning("form lookup %s failed: %s", lookup.pk, type(exc).__name__)
        lookup.status, lookup.error, lookup.options = FormLookup.Status.FAILED, GENERIC_ERROR, None
    lookup.save(update_fields=["status", "options", "error"])
    return True


def sweep() -> None:
    now = timezone.now()
    FormLookup.objects.filter(
        status__in=[FormLookup.Status.QUEUED, FormLookup.Status.RUNNING], heartbeat_at__lt=now - STALE_AFTER
    ).update(status=FormLookup.Status.FAILED, error=GENERIC_ERROR)
    FormLookup.objects.filter(status=FormLookup.Status.QUEUED, created_at__lt=now - STALE_AFTER).update(
        status=FormLookup.Status.FAILED, error=GENERIC_ERROR
    )
    FormLookup.objects.exclude(status=FormLookup.Status.DONE).filter(created_at__lt=now - KEEP_FOR).delete()
    FormLookup.objects.filter(created_at__lt=now - OFFER_FOR).delete()


def offered_labels(form) -> dict[str, dict[str, str]]:
    """Pour chaque liste dynamique, {valeur: libellé} d'après les mêmes réponses enregistrées du service : le libellé d'un choix vient du
    service, jamais du navigateur (`{champ.label}` dans les règles)."""
    out: dict[str, dict[str, str]] = {}
    rows = form.lookups.filter(
        status=FormLookup.Status.DONE, kind="options", slot="", created_at__gte=timezone.now() - OFFER_FOR
    ).only("field_key", "options")
    for row in rows:
        for opt in row.options or []:
            if isinstance(opt, dict) and "value" in opt:
                out.setdefault(row.field_key, {})[str(opt["value"])] = str(opt.get("label", opt["value"]))[:200]
    return out


def offered_values(form) -> dict[str, set[str]]:
    """Pour chaque liste dynamique du formulaire, les valeurs que le service a réellement proposées (recherches réussies récentes) :
    le serveur n'accepte d'un visiteur que l'une d'elles (audit Z3-04)."""
    out: dict[str, set[str]] = {}
    rows = form.lookups.filter(
        status=FormLookup.Status.DONE, kind="options", created_at__gte=timezone.now() - OFFER_FOR
    ).only("field_key", "slot", "options")
    for row in rows:
        name = f"{row.field_key}:{row.slot}" if row.slot else row.field_key
        for opt in row.options or []:
            if isinstance(opt, dict) and "value" in opt:
                out.setdefault(name, set()).add(str(opt["value"]))
    return out


def run_loop(worker_id: str, stop=None, poll_seconds: float = 0.5) -> None:
    stop = stop or threading.Event()
    ticks = 0
    while not stop.is_set():
        close_old_connections()
        try:
            if process_one(worker_id):
                continue
            ticks += 1
            if ticks % 20 == 0:
                sweep()
        except Exception:  # noqa: BLE001
            log.exception("form lookup loop iteration failed")
        stop.wait(poll_seconds)
