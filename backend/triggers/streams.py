"""Déclencheurs de FLUX CONTINU (SSE, WebSocket) : un thread du worker garde la connexion ouverte et lance un workflow par message retenu.

Jamais dans le processus web. Un flux est tenu par UN worker à la fois (bail en base, renouvelé toutes les 20 s, valable 60 s) : si le worker meurt, un autre reprend le flux
au bout de la minute. Pour chaque flux : connexion vérifiée (`core.netsec`), reconnexion seule avec attente croissante (1 s à 60 s, avec aléa) et reprise par `Last-Event-ID`,
silence prolongé = coupure, doublons écartés (identifiant du message), filtre (`itemfilter`), plafond horaire d'exécutions et plafond de débit (le surplus est ÉCARTÉ et compté :
un flux est du temps réel, rien n'est mis en file). Les compteurs sont écrits par lots toutes les 5 s."""

import hashlib
import json
import logging
import random
import threading
import time
from datetime import timedelta

from django.db import close_old_connections, transaction
from django.db.models import F
from django.utils import timezone

from . import itemfilter, poller, streamproto
from .models import StreamTrigger

log = logging.getLogger("fluxonata.stream")
LEASE = timedelta(seconds=60)
RENEW_EVERY = 20.0
FLUSH_EVERY = 5.0
TICK = 10.0  # délai de lecture : à chaque tick, bail, arrêt, silence
SILENCE_LIMIT = 90.0  # SSE : aucun octet (même un commentaire de maintien) depuis 90 s = coupure
WS_PING_AFTER = 30.0  # WebSocket : un ping après 30 s de silence ; la coupure est décidée à SILENCE_LIMIT
BACKOFF = (1, 2, 5, 10, 30, 60)
MAX_PER_WORKER = 20
MAX_SEEN = 5000
INGEST_PER_SECOND = 100  # messages traités par seconde et par flux : au-delà, écartés et comptés
PREVIEW_EVENTS, PREVIEW_SECONDS = 10, 20.0


def _dig(value, path: str):
    return poller._dig(value, path)  # noqa: SLF001 - même lecture de chemin que les interrogations


# --- un message devient un élément ------------------------------------------------------------------------------------------------------
def build_item(event: dict | None, text: str) -> dict:
    """L'élément d'un message : `data` (le texte), `json` (le texte lu comme JSON, sinon null), `event` et `id` (SSE), `received_at`. Le filtre lit aussi `json.<champ>`."""
    parsed = None
    if text[:1] in ("{", "["):
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = None
    item = {"data": text[:20000], "json": parsed, "received_at": timezone.now().isoformat(timespec="seconds")}
    if event is not None:
        item |= {"event": event.get("event") or "message", "id": event.get("id") or ""}
    return item


def item_id(t: StreamTrigger, item: dict) -> str:
    """L'identifiant d'un message : le chemin choisi (`id_path`), sinon l'`id` SSE, sinon l'empreinte du texte."""
    found = _dig(item, t.id_path) if t.id_path else (item.get("id") or None)
    return str(found)[:200] if found not in (None, "") else hashlib.sha256(item["data"].encode()).hexdigest()[:32]


class Counters:
    """Compteurs d'un flux, écrits en base par lots (un message ne coûte pas une écriture)."""

    def __init__(self):
        self.received = self.fired = self.filtered = self.dropped = 0
        self.last_event_at = None

    def dirty(self) -> bool:
        return bool(self.received or self.fired or self.filtered or self.dropped)


class Bucket:
    """Débit accepté : `rate` messages par seconde (jetons)."""

    def __init__(self, rate: int):
        self.rate, self.tokens, self.at = rate, float(rate), time.monotonic()

    def take(self) -> bool:
        now = time.monotonic()
        self.tokens = min(float(self.rate), self.tokens + (now - self.at) * self.rate)
        self.at = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


def handle(t: StreamTrigger, item: dict, seen: set, counters: Counters, bucket: Bucket, now=None) -> str:
    """Un message reçu : `duplicate`, `dropped` (débit ou plafond horaire), `filtered`, ou `fired`. Les doublons et les écartés par le filtre sont mémorisés (jamais réévalués)."""
    now = now or timezone.now()
    counters.received += 1
    counters.last_event_at = now
    if not bucket.take():
        counters.dropped += 1
        return "dropped"
    ident = item_id(t, item)
    if ident in seen:
        return "duplicate"
    verdict = itemfilter.evaluate(t.item_filter, item, now)
    if not verdict.passed:
        seen.add(ident)
        counters.filtered += 1
        return "filtered"
    if poller._capacity(t, now, "stream") <= 0:  # noqa: SLF001
        counters.dropped += 1
        return "dropped"
    seen.add(ident)
    payload = {**item, "match": {"score": verdict.score, "rules": verdict.why[:10]}} if t.item_filter else item
    poller._start(
        t, {"item": payload}, hashlib.sha256(ident.encode()).hexdigest()[:24], prefix="stream", trigger="stream"
    )  # noqa: SLF001
    counters.fired += 1
    return "fired"


# --- connexion ---------------------------------------------------------------------------------------------------------------------------
def request_headers(t: StreamTrigger) -> dict:
    """En-têtes de la connexion : ceux de la requête (non secrets) et, si une connexion est nommée, ses identifiants (jeton, clé d'API en en-tête, Basic)."""
    from vault import auth
    from vault.models import Connection

    req = t.request or {}
    headers = {str(k): str(v) for k, v in (req.get("headers") or {}).items()}
    if name := req.get("connection"):
        conn = Connection.objects.select_related("secret").filter(workspace=t.workspace, name=name).first()
        if conn is None:
            raise streamproto.StreamError("Connexion introuvable.", retry=False)
        try:
            creds = auth.credentials(conn)
        except auth.AuthError as exc:
            raise streamproto.StreamError(f"Connexion inutilisable ({exc}).", retry=False) from None
        if creds.query:
            raise streamproto.StreamError(
                "Une clé d'API passée dans l'adresse n'est pas permise pour un flux : utilisez un en-tête.", retry=False
            )
        headers |= creds.headers
    return headers


def open_messages(t: StreamTrigger, on_idle):
    """Ouvre la connexion du flux et rend ses messages : des couples (événement SSE ou None, texte). Générateur : `close()` ferme la connexion."""
    url = str((t.request or {}).get("url") or "")
    headers = request_headers(t)
    if t.protocol == StreamTrigger.Protocol.WEBSOCKET:
        sock, rest = streamproto.ws_connect(url, headers, timeout=TICK)
        try:
            if sub := (t.request or {}).get("subscribe"):
                streamproto.ws_send_text(sock, str(sub))

            def idle() -> bool:
                streamproto.ws_ping(
                    sock
                )  # un ping après un silence : un serveur vivant répond par un pong, donc par des octets
                return on_idle("ping")

            for text in streamproto.ws_messages(sock, rest, on_idle=idle):
                yield None, text
        finally:
            streamproto.close(sock)
    else:
        sock, rest = streamproto.sse_connect(url, headers, t.last_event_id, timeout=TICK)
        try:
            for event in streamproto.sse_events(sock, rest, on_idle=lambda: on_idle("")):
                yield event, event["data"]
        finally:
            streamproto.close(sock)


class Runner(threading.Thread):
    """Tient UN flux : se connecte, lit, traite, se reconnecte ; s'arrête si le bail est perdu, si le flux est désactivé ou supprimé, ou si le worker s'arrête."""

    def __init__(self, trigger_id: int, worker_id: str, stop: threading.Event):
        super().__init__(name=f"stream-{trigger_id}", daemon=True)
        self.pk, self.worker_id, self.stop_all = trigger_id, worker_id, stop
        self.done = threading.Event()
        self.counters = Counters()
        self.seen: set[str] = set()
        self.last_flush = self.last_renew = time.monotonic()
        self.silent_since = time.monotonic()

    # --- bail et état ---
    def _alive(self) -> bool:
        """Renouvelle le bail et vérifie que le flux doit rester ouvert : actif, jamais perdu au profit d'un autre worker."""
        n = StreamTrigger.objects.filter(pk=self.pk, claimed_by=self.worker_id, enabled=True).update(
            lease_until=timezone.now() + LEASE
        )
        self.last_renew = time.monotonic()
        return bool(n) and not self.stop_all.is_set()

    def _flush(self, **state) -> None:
        c = self.counters
        StreamTrigger.objects.filter(pk=self.pk, claimed_by=self.worker_id).update(
            received_total=F("received_total") + c.received,
            fired_total=F("fired_total") + c.fired,
            filtered_total=F("filtered_total") + c.filtered,
            dropped_total=F("dropped_total") + c.dropped,
            **({"last_event_at": c.last_event_at} if c.last_event_at else {}),
            **state,
        )
        self.counters = Counters()
        self.last_flush = time.monotonic()

    def _idle(self, kind: str) -> bool:
        """Délai de lecture dépassé : bail, arrêt, et coupure si le silence dure trop longtemps."""
        if not self._alive():
            return False
        return time.monotonic() - self.silent_since < SILENCE_LIMIT

    # --- boucle ---
    def run(self) -> None:
        try:
            self._loop()
        except Exception:  # noqa: BLE001
            log.exception("flux %s : arrêt sur erreur interne", self.pk)
            StreamTrigger.objects.filter(pk=self.pk).update(
                last_ok=False, last_note="Erreur interne : le flux sera repris par un worker."
            )
        finally:
            StreamTrigger.objects.filter(pk=self.pk, claimed_by=self.worker_id).update(
                connected=False, claimed_by="", lease_until=None
            )
            self.done.set()
            if (
                threading.current_thread() is not threading.main_thread()
            ):  # un fil du worker rend sa connexion ; l'appelant d'un `run()` direct garde la sienne
                close_old_connections()

    def _loop(self) -> None:
        attempt = 0
        while self._alive():
            t = (
                StreamTrigger.objects.select_related("workspace", "workflow", "environment", "created_by")
                .filter(pk=self.pk)
                .first()
            )
            if t is None:
                return
            if not self.seen:
                self.seen = set(t.seen_ids)
            try:
                got = self._session(t)
                attempt = 0 if got else attempt
            except streamproto.StreamError as exc:
                self._flush(connected=False, last_ok=False, last_note=str(exc)[:300])
                if not exc.retry:
                    self._remember()
                    self._pause_after_fatal(str(exc))
                    return
            except (PermissionError, ValueError) as exc:
                self._flush(connected=False, last_ok=False, last_note=str(exc)[:300])
                self._remember()
                return
            self._remember()
            delay = BACKOFF[min(attempt, len(BACKOFF) - 1)] * random.uniform(0.8, 1.2)  # noqa: S311 - un aléa de réessai, pas de sécurité
            attempt += 1
            StreamTrigger.objects.filter(pk=self.pk).update(reconnects=F("reconnects") + 1)
            if self.stop_all.wait(delay) or not self._alive():
                return

    def _pause_after_fatal(self, message: str) -> None:
        """Une erreur qui ne se règle pas en réessayant (adresse refusée, jeton invalide, protocole non respecté) : le flux est désactivé, avec la raison."""
        StreamTrigger.objects.filter(pk=self.pk).update(
            enabled=False, last_ok=False, last_note=f"Arrêté : {message}"[:300]
        )

    def _remember(self) -> None:
        StreamTrigger.objects.filter(pk=self.pk, claimed_by=self.worker_id).update(seen_ids=list(self.seen)[-MAX_SEEN:])

    def _session(self, t: StreamTrigger) -> bool:
        """Une connexion : vrai si au moins un message est arrivé. Se termine par une `StreamError` (coupure) ou à l'arrêt."""
        got = False
        bucket = Bucket(INGEST_PER_SECOND)
        self.silent_since = time.monotonic()
        stream = open_messages(t, self._idle)
        try:
            for event, text in stream:
                if not got:
                    self._flush(connected=True, connected_at=timezone.now(), last_ok=True, last_note="Connecté.")
                got = True
                self.silent_since = time.monotonic()
                handle(t, build_item(event, text), self.seen, self.counters, bucket)
                if event and event.get("id"):
                    t.last_event_id = event["id"]
                if time.monotonic() - self.last_flush >= FLUSH_EVERY:
                    self._flush(last_event_id=t.last_event_id)
                if time.monotonic() - self.last_renew >= RENEW_EVERY and not self._alive():
                    break
        finally:
            stream.close()
            self._flush(connected=False, last_event_id=t.last_event_id)
        if not self._alive():
            return got
        raise streamproto.StreamError("Le flux s'est terminé : reconnexion.")


# --- essai : se connecter, lire quelques messages, dire ce qui partirait ---------------------------------------------------------------
def preview(t: StreamTrigger) -> list[dict]:
    """Se connecte, lit jusqu'à 10 messages (20 s au plus) et rend, pour chacun, le verdict du filtre. N'envoie rien, ne mémorise rien, ne lance rien."""
    rows: list[dict] = []
    deadline = time.monotonic() + PREVIEW_SECONDS
    stream = open_messages(t, lambda kind: time.monotonic() < deadline)
    try:
        for event, text in stream:
            item = build_item(event, text)
            verdict = itemfilter.evaluate(t.item_filter, item)
            rows.append(
                {
                    "title": (text or "")[:140],
                    "link": "",
                    "published": item["received_at"],
                    "passed": verdict.passed,
                    "score": verdict.score,
                    "why": verdict.why[:8],
                }
            )
            if len(rows) >= PREVIEW_EVENTS or time.monotonic() > deadline:
                break
    except streamproto.StreamError as exc:
        if not rows:
            raise
        rows.append(
            {
                "title": f"(fin de l'essai : {exc})",
                "link": "",
                "published": None,
                "passed": False,
                "score": 0,
                "why": [],
            }
        )
    finally:
        stream.close()
    return rows


def run_preview(trigger_id: int, worker_id: str) -> None:
    t = (
        StreamTrigger.objects.select_related("workspace", "workflow", "environment", "created_by")
        .filter(pk=trigger_id)
        .first()
    )
    if t is None:
        return
    try:
        rows = preview(t)
        note = f"Essai : {sum(1 for r in rows if r['passed'])} message(s) sur {len(rows)} passeraient le filtre."
        StreamTrigger.objects.filter(pk=trigger_id).update(last_preview=rows, last_note=note[:300], last_ok=True)
    except (streamproto.StreamError, PermissionError, ValueError) as exc:
        StreamTrigger.objects.filter(pk=trigger_id).update(
            last_preview=[], last_note=f"Essai impossible : {exc}"[:300], last_ok=False
        )
    finally:
        StreamTrigger.objects.filter(pk=trigger_id, claimed_by=worker_id).update(
            preview_requested=False, claimed_by="", lease_until=None
        )


# --- gestionnaire ----------------------------------------------------------------------------------------------------------------------------
def claim(worker_id: str, room: int) -> list[tuple[int, bool]]:
    """Prend jusqu'à `room` flux libres (jamais tenus, ou bail expiré) : [(identifiant, essai ?)]. Un essai est demandé même sur un flux désactivé."""
    now = timezone.now()
    taken: list[tuple[int, bool]] = []
    with transaction.atomic():
        free = list(
            StreamTrigger.objects.select_for_update(skip_locked=True)
            .filter(lease_until__isnull=True)
            .filter(enabled=True)
            .order_by("id")[:room]
        )
        rows = free + list(
            StreamTrigger.objects.select_for_update(skip_locked=True)
            .filter(lease_until__lt=now, enabled=True)
            .order_by("id")[: max(0, room - len(free))]
        )
        previews = list(
            StreamTrigger.objects.select_for_update(skip_locked=True)
            .filter(preview_requested=True)
            .filter(lease_until__isnull=True)
            .order_by("id")[:room]
        )
        for t in previews:
            t.claimed_by, t.lease_until = worker_id, now + LEASE
            t.save(update_fields=["claimed_by", "lease_until"])
            taken.append((t.pk, True))
        for t in rows:
            if t.pk in {p for p, _ in taken}:
                continue
            t.claimed_by, t.lease_until = worker_id, now + LEASE
            t.save(update_fields=["claimed_by", "lease_until"])
            taken.append((t.pk, False))
    return taken


def run_loop(worker_id: str, stop=None, poll_seconds: float = 5.0) -> None:
    stop = stop or threading.Event()
    runners: dict[int, Runner] = {}
    while not stop.is_set():
        close_old_connections()
        try:
            for pk in [pk for pk, r in runners.items() if r.done.is_set()]:
                del runners[pk]
            for pk, is_preview in claim(worker_id, MAX_PER_WORKER - len(runners)):
                if is_preview:
                    threading.Thread(
                        target=run_preview, args=(pk, worker_id), name=f"stream-preview-{pk}", daemon=True
                    ).start()
                else:
                    runners[pk] = Runner(pk, worker_id, stop)
                    runners[pk].start()
        except Exception:  # noqa: BLE001
            log.exception("gestionnaire de flux : tour en erreur")
        stop.wait(poll_seconds)
    for r in runners.values():  # arrêt du worker : les flux se ferment et rendent leur bail
        r.join(timeout=5)
