"""Storage of the run cookie jars (ADR 0046): one encrypted row per (run, connection).

- Concurrency: parallel branches of a run share the jar. A write locks the row (`select_for_update`) only for the
  read-merge-write, never during the network call, and MERGES (a second login does not erase the cookies of another name).
- Encryption: `vault.crypto`, the purpose binds the run and the connection (a ciphertext cannot be moved to another jar).
- Lifetime: deleted at the end of the run (`release`), plus a safety net (`purge`) for a worker killed before that, and a
  jar older than `MAX_AGE` is ignored even in a run still open (a persisted session is bounded).
- Nothing here logs: a cookie value never reaches a log line."""

import json
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from vault import crypto

from . import cookie_jar
from .models import RunCookieJar, WorkflowRun

MAX_AGE = timedelta(hours=24)
_ACTIVE = (WorkflowRun.Status.RUNNING, WorkflowRun.Status.COMPENSATING)


def _purpose(run_id, connection: str, name: str = "") -> str:
    return f"{RunCookieJar.PURPOSE}:{run_id}:{connection}:{name}"


def _open(row: RunCookieJar) -> list:
    """The cookies of a row; an unreadable one (key lost, corrupted) is an empty jar, never an error carrying data."""
    if not row.ciphertext:
        return []
    try:
        data = json.loads(crypto.decrypt(row.ciphertext, _purpose(row.run_id, row.connection, row.name)))
    except (crypto.VaultError, ValueError):
        return []
    return data if isinstance(data, list) else []


def load(run, connection: str, name: str = "") -> list:
    """The cookies to send for this run and connection (empty when there is none or the jar is too old)."""
    row = RunCookieJar.objects.filter(run=run, connection=connection, name=name).first()
    if row is None or timezone.now() - row.updated_at > MAX_AGE:
        return []
    return _open(row)


def absorb(run, connection: str, received: list, name: str = "") -> list:
    """Adds the received cookies to the jar (merge under a row lock). Returns the jar as it is afterwards."""
    if not received:
        return load(run, connection, name)
    with transaction.atomic():
        if not WorkflowRun.objects.filter(pk=run.pk, status__in=_ACTIVE).exists():
            return []  # the run has ended meanwhile (a late answer): no jar is recreated after its destruction
        RunCookieJar.objects.get_or_create(run=run, connection=connection, name=name)
        row = RunCookieJar.objects.select_for_update().get(run=run, connection=connection, name=name)
        stale = timezone.now() - row.updated_at > MAX_AGE
        jar = cookie_jar.merge([] if stale else _open(row), received)
        row.key_id, row.ciphertext = crypto.encrypt(json.dumps(jar), _purpose(run.pk, connection, name))
        row.save(update_fields=["key_id", "ciphertext", "updated_at"])
    return jar


def release(run) -> int:
    """Destroys the jars of a run (called whenever a run reaches an end state)."""
    return RunCookieJar.objects.filter(run=run).delete()[0]


def purge(now=None) -> int:
    """Safety net: jars of runs that have ended, and jars not used for `MAX_AGE`."""
    now = now or timezone.now()
    ended = RunCookieJar.objects.exclude(run__status__in=(*_ACTIVE, WorkflowRun.Status.QUEUED))
    old = RunCookieJar.objects.filter(updated_at__lt=now - MAX_AGE)
    return ended.delete()[0] + old.delete()[0]
