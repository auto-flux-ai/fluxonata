"""The refresh of widgets, a thread of `run_worker` (role aux): each widget is read once per interval, whatever the number of viewers.

Claim with `SKIP LOCKED` (several workers share the work), a heartbeat so a dead worker's claim is taken back, an exponential back-off after
failures, and no refresh for a dashboard nobody has opened for `IDLE_AFTER` (it resumes as soon as someone does)."""

import logging
import threading
from datetime import timedelta

from django.db import close_old_connections, transaction
from django.utils import timezone

from audit.models import record

from .models import WidgetSnapshot
from .sources import SourceError, message, snapshot_data

log = logging.getLogger("fluxonata.dashboards")
IDLE_AFTER = timedelta(days=3)
STALE_CLAIM = timedelta(minutes=5)
MAX_BACKOFF = 3600


def claim_next(worker_id: str) -> WidgetSnapshot | None:
    now = timezone.now()
    with transaction.atomic():
        row = (
            WidgetSnapshot.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("widget__dashboard__workspace", "widget__dashboard__updated_by")
            .filter(next_at__lte=now, widget__dashboard__last_viewed_at__gte=now - IDLE_AFTER)
            .exclude(status=WidgetSnapshot.Status.RUNNING, heartbeat_at__gte=now - STALE_CLAIM)
            .exclude(widget__source__type="static")  # un texte, une horloge : rien à lire
            .order_by("next_at")
            .first()
        )
        if row is None:
            return None
        row.status, row.claimed_by, row.heartbeat_at = WidgetSnapshot.Status.RUNNING, worker_id, now
        row.save(update_fields=["status", "claimed_by", "heartbeat_at"])
        return row


def _delay(refresh: int, failures: int) -> int:
    """Seconds before the next reading: the interval, or after failures a growing pause (a minute, doubling) not above the interval."""
    if not failures:
        return refresh
    return max(60, min(refresh, MAX_BACKOFF, 60 * 2 ** min(failures, 6)))


HISTORY = 24


def with_history(data: dict, before: dict | None) -> dict:
    """A figure keeps its last readings (24): the sparkline and the trend of an indicator or a gauge come from them, whatever the source."""
    value = data.get("value")
    if "value" not in data or isinstance(value, bool) or not isinstance(value, (int, float)):
        return data
    past = [v for v in (before or {}).get("history", []) if isinstance(v, (int, float))]
    return {**data, "history": [*past, value][-HISTORY:]}


def process_one(worker_id: str) -> bool:
    row = claim_next(worker_id)
    if row is None:
        return False
    widget, had_data, was_failing = row.widget, row.data is not None, row.failures > 0
    try:
        row.data, row.error, row.status, row.failures = (
            with_history(snapshot_data(widget), row.data if had_data else None),
            "",
            WidgetSnapshot.Status.OK,
            0,
        )
        row.fetched_at = timezone.now()
    except SourceError as exc:
        row.status, row.error, row.failures = WidgetSnapshot.Status.ERROR, message(exc.code), min(row.failures + 1, 50)
        log.warning("widget %s: %s", widget.pk, exc.code)
    except Exception as exc:  # noqa: BLE001 - whatever happens the viewers get the same neutral message
        row.status, row.error, row.failures = WidgetSnapshot.Status.ERROR, message("source"), min(row.failures + 1, 50)
        log.warning("widget %s failed: %s", widget.pk, type(exc).__name__)
    row.next_at = timezone.now() + timedelta(seconds=_delay(widget.refresh_seconds, row.failures))
    row.save(update_fields=["data", "error", "status", "failures", "fetched_at", "next_at"])
    failing = row.status == WidgetSnapshot.Status.ERROR
    if failing != was_failing and (failing or had_data):  # only the changes of state are audited, not every read
        record(
            "dashboard.widget_failing" if failing else "dashboard.widget_recovered",
            workspace=widget.dashboard.workspace,
            target=widget,
            dashboard=widget.dashboard.slug,
            widget=widget.key,
        )
    return True


def sweep() -> None:
    """Gives back the claims of a worker that died."""
    now = timezone.now()
    WidgetSnapshot.objects.filter(status=WidgetSnapshot.Status.RUNNING, heartbeat_at__lt=now - STALE_CLAIM).update(
        status=WidgetSnapshot.Status.PENDING, next_at=now
    )


def run_loop(worker_id: str, stop=None, poll_seconds: float = 2.0) -> None:
    stop = stop or threading.Event()
    ticks = 0
    while not stop.is_set():
        close_old_connections()
        try:
            if process_one(worker_id):
                continue
            ticks += 1
            if ticks % 30 == 0:
                sweep()
        except Exception:  # noqa: BLE001
            log.exception("dashboard refresh loop iteration failed")
        stop.wait(poll_seconds)
