"""Protocoles des flux continus : Server-Sent Events (SSE) et WebSocket, sur une connexion vérifiée par `core.netsec`.

Sans dépendance : le client WebSocket est écrit ici (RFC 6455, côté client : poignée de main, trames masquées, fragments, ping / pong, fermeture) et testé contre
un vrai serveur. Sûreté : l'adresse est validée et la connexion épinglée sur les adresses vérifiées (aucune adresse interne, sauf autorisation explicite), le certificat TLS
est toujours vérifié, la taille d'un message est bornée, un silence prolongé est une coupure, et un serveur qui ne respecte pas le protocole est refusé (jamais interprété)."""

import base64
import contextlib
import hashlib
import os
import socket
import ssl
import struct
from collections.abc import Iterator
from urllib.parse import urlsplit, urlunsplit

from core import netsec

MAX_MESSAGE = 256 * 1024  # octets d'un message (SSE : un événement ; WebSocket : un message complet)
MAX_HEADER = 16 * 1024
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OP_CONT, OP_TEXT, OP_BIN, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA


class StreamError(Exception):
    """Une coupure ou un refus (message en français, dit ce qui s'est passé). `retry` : réessayer a un sens (faux : adresse refusée, protocole non respecté)."""

    def __init__(self, message: str, retry: bool = True):
        super().__init__(message)
        self.retry = retry


class StreamIdle(StreamError):
    """Le délai de lecture est dépassé sans qu'un octet soit arrivé (ce n'est pas une coupure : l'appelant décide d'attendre encore ou d'abandonner)."""


# --- connexion -------------------------------------------------------------------------------------------------------------------------
def _http_url(url: str) -> str:
    parts = urlsplit(url)
    scheme = {"ws": "http", "wss": "https"}.get(parts.scheme, parts.scheme)
    return urlunsplit((scheme, parts.netloc, parts.path or "/", parts.query, ""))


def open_stream(url: str, timeout: float = 15.0, tls_context: ssl.SSLContext | None = None):
    """Une connexion TCP (et TLS pour https / wss) vers une adresse VÉRIFIÉE : (socket, hôte, chemin avec requête). L'hôte est épinglé : aucune seconde résolution de nom."""
    try:
        target = netsec.validate_url(_http_url(url))
    except netsec.UnsafeURL as exc:
        raise StreamError(f"Adresse refusée : {exc}", retry=False) from None
    try:
        raw = netsec.open_connection(target, timeout)
        if target.scheme == "https":
            context = tls_context or ssl.create_default_context()
            raw = context.wrap_socket(raw, server_hostname=target.host)
    except ssl.SSLError as exc:
        raise StreamError(f"Connexion sécurisée refusée ({exc.reason or type(exc).__name__}).") from None
    except OSError as exc:
        raise StreamError(f"Connexion impossible ({type(exc).__name__}).") from None
    raw.settimeout(timeout)
    return raw, netsec._host_header(target), target.path


def _clean_headers(headers: dict | None) -> dict:
    out = {}
    for k, v in (headers or {}).items():
        k, v = str(k), str(v)
        if (
            any(c in k + v for c in "\r\n\0")
            or not k
            or k.lower() in ("host", "upgrade", "connection", "content-length", "sec-websocket-key")
        ):
            raise StreamError(f"En-tête refusé : {k[:30]}", retry=False)
        out[k] = v
    return out


def _read_head(sock) -> tuple[int, dict, bytes]:
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            raise StreamError("Le serveur a fermé la connexion avant de répondre.")
        data += chunk
        if len(data) > MAX_HEADER:
            raise StreamError("Réponse du serveur trop longue.", retry=False)
    head, _, rest = data.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    try:
        status = int(lines[0].split()[1])
    except (IndexError, ValueError):
        raise StreamError("Réponse HTTP illisible.", retry=False) from None
    headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:]) if k}
    return status, headers, rest


def _request(sock, host: str, path: str, lines: list[str]) -> None:
    sock.sendall(
        (
            "\r\n".join([f"GET {path} HTTP/1.1", f"Host: {host}", "User-Agent: fluxonata/0.1", *lines]) + "\r\n\r\n"
        ).encode("latin-1")
    )


# --- SSE -------------------------------------------------------------------------------------------------------------------------------
def sse_connect(
    url: str, headers: dict | None = None, last_event_id: str = "", timeout: float = 15.0, tls_context=None
):
    """Ouvre le flux SSE : (socket, octets déjà lus après l'en-tête). Refuse une réponse qui n'est pas `200 text/event-stream`."""
    sock, host, path = open_stream(url, timeout, tls_context)
    try:
        extra = [f"{k}: {v}" for k, v in _clean_headers(headers).items()]
        if last_event_id and not any(c in last_event_id for c in "\r\n\0"):
            extra.append(f"Last-Event-ID: {last_event_id}")
        _request(sock, host, path, ["Accept: text/event-stream", "Cache-Control: no-cache", *extra])
        status, head, rest = _read_head(sock)
        if status != 200:
            raise StreamError(f"Le serveur a répondu {status}.", retry=status >= 500 or status == 429)
        if "text/event-stream" not in head.get("content-type", ""):
            raise StreamError("Le serveur ne renvoie pas un flux d'événements (text/event-stream).", retry=False)
        return sock, rest
    except BaseException:
        sock.close()
        raise


class _SseParser:
    """L'état d'un événement SSE en cours de lecture : champs `event`, `data`, `id`, `retry` (WHATWG) ; une ligne vide l'achève."""

    def __init__(self):
        self.event, self.data, self.size, self.last_id = "", [], 0, ""

    def feed(self, line: str) -> dict | None:
        if line == "":
            out = (
                {"event": self.event or "message", "data": "\n".join(self.data), "id": self.last_id, "retry": None}
                if self.data
                else None
            )
            self.event, self.data, self.size = "", [], 0
            return out
        if line.startswith(":"):
            return None
        name, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        self.size += len(line)
        if self.size > MAX_MESSAGE:
            raise StreamError("Un événement dépasse la taille permise.", retry=False)
        if name == "data":
            self.data.append(value)
        elif name == "event":
            self.event = value[:80]
        elif name == "id" and "\0" not in value:
            self.last_id = value[:200]
        elif name == "retry" and value.isdigit():
            return {"event": "retry", "data": "", "id": self.last_id, "retry": min(int(value), 600_000)}
        return None


def _recv(sock) -> bytes:
    try:
        chunk = sock.recv(8192)
    except TimeoutError:
        raise StreamIdle("Aucune donnée reçue depuis trop longtemps : connexion considérée coupée.") from None
    except OSError as exc:
        raise StreamError(f"Connexion perdue ({type(exc).__name__}).") from None
    if not chunk:
        raise StreamError("Le serveur a fermé le flux.")
    return chunk


def sse_events(sock, first: bytes = b"", on_idle=None) -> Iterator[dict]:
    """Les événements d'un flux SSE : `{"event", "data", "id", "retry"}`. Lignes terminées par \\n, \\r\\n ou \\r ; commentaires (`:`) ignorés ; un événement sans `data` n'est pas livré.
    Un champ `retry` est livré à part (événement `retry`) : l'appelant s'en sert pour le délai de reconnexion."""
    parser, buf = _SseParser(), first
    while True:
        while (found := _next_line(buf)) is not None:
            line, buf = found
            if (event := parser.feed(line)) is not None:
                yield event
        try:
            buf += _recv(sock)
        except StreamIdle:
            if (
                on_idle is not None and on_idle()
            ):  # délai de lecture dépassé : l'appelant décide de continuer ou d'abandonner
                continue
            raise
        if len(buf) > MAX_MESSAGE * 2:
            raise StreamError("Ligne trop longue.", retry=False)


def _next_line(buf: bytes):
    for i, b in enumerate(buf):
        if b in (10, 13):
            end = i + 1
            if b == 13 and buf[end : end + 1] == b"\n":
                end += 1
            elif b == 13 and end == len(buf):
                return None  # \r en fin de tampon : peut-être un \r\n coupé en deux
            return buf[:i].decode("utf-8", "replace"), buf[end:]
    return None


# --- WebSocket ---------------------------------------------------------------------------------------------------------------------------
def ws_connect(url: str, headers: dict | None = None, timeout: float = 15.0, tls_context=None):
    """Poignée de main WebSocket : (socket, octets déjà lus). Le serveur doit répondre 101 avec la bonne preuve (`Sec-WebSocket-Accept`)."""
    sock, host, path = open_stream(url, timeout, tls_context)
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        extra = [f"{k}: {v}" for k, v in _clean_headers(headers).items()]
        _request(
            sock,
            host,
            path,
            [
                "Upgrade: websocket",
                "Connection: Upgrade",
                f"Sec-WebSocket-Key: {key}",
                "Sec-WebSocket-Version: 13",
                *extra,
            ],
        )
        status, head, rest = _read_head(sock)
        if status != 101:
            raise StreamError(
                f"Le serveur a refusé la connexion WebSocket ({status}).", retry=status >= 500 or status == 429
            )
        digest = hashlib.sha1(
            (key + GUID).encode(), usedforsecurity=False
        ).digest()  # SHA-1 imposé par le RFC 6455, sans usage de sécurité
        expected = base64.b64encode(digest).decode()
        if head.get("sec-websocket-accept") != expected:
            raise StreamError("Réponse WebSocket invalide (preuve incorrecte).", retry=False)
        return sock, rest
    except BaseException:
        sock.close()
        raise


def ws_frame(opcode: int, payload: bytes = b"", mask: bool = True) -> bytes:
    """Une trame WebSocket (côté client : masquée)."""
    head = bytearray([0x80 | opcode])
    n = len(payload)
    flag = 0x80 if mask else 0
    if n < 126:
        head.append(flag | n)
    elif n < 65536:
        head += bytes([flag | 126]) + struct.pack("!H", n)
    else:
        head += bytes([flag | 127]) + struct.pack("!Q", n)
    if mask:
        key = os.urandom(4)
        return bytes(head) + key + bytes(b ^ key[i % 4] for i, b in enumerate(payload))
    return bytes(head) + payload


class _Reader:
    def __init__(self, sock, first: bytes = b""):
        self.sock, self.buf = sock, first

    def take(self, n: int) -> bytes:
        while len(self.buf) < n:
            try:
                chunk = self.sock.recv(8192)
            except TimeoutError:
                raise StreamIdle("Aucune donnée reçue depuis trop longtemps : connexion considérée coupée.") from None
            except OSError as exc:
                raise StreamError(f"Connexion perdue ({type(exc).__name__}).") from None
            if not chunk:
                raise StreamError("Le serveur a fermé la connexion.")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out


def _read_frame(rd: "_Reader") -> tuple[bool, int, bytes]:
    """Une trame reçue du serveur : (fin, opcode, charge). Une trame masquée, avec des bits réservés ou trop grande coupe la connexion."""
    b1, b2 = rd.take(2)
    fin, opcode, masked, n = bool(b1 & 0x80), b1 & 0x0F, bool(b2 & 0x80), b2 & 0x7F
    if b1 & 0x70 or masked:
        raise StreamError("Trame WebSocket non conforme.", retry=False)
    if n == 126:
        n = struct.unpack("!H", rd.take(2))[0]
    elif n == 127:
        n = struct.unpack("!Q", rd.take(8))[0]
    if n > MAX_MESSAGE:
        raise StreamError("Un message WebSocket dépasse la taille permise.", retry=False)
    return fin, opcode, rd.take(n)


def _control(sock, opcode: int, fin: bool, payload: bytes) -> None:
    """Ping : on répond pong ; fermeture : on répond et on termine. Une trame de contrôle est courte et jamais fragmentée."""
    if len(payload) > 125 or not fin:
        raise StreamError("Trame de contrôle non conforme.", retry=False)
    if opcode == OP_PING:
        sock.sendall(ws_frame(OP_PONG, payload))
    elif opcode == OP_CLOSE:
        with contextlib.suppress(OSError):
            sock.sendall(ws_frame(OP_CLOSE, payload[:2]))
        raise StreamError("Le serveur a fermé la connexion.")


class _Assembler:
    """Recompose les messages fragmentés (un message = une trame de début, des continuations, une trame finale)."""

    def __init__(self):
        self.kind, self.buf = None, bytearray()

    def add(self, fin: bool, opcode: int, payload: bytes) -> str | None:
        if opcode in (OP_TEXT, OP_BIN):
            if self.kind is not None:
                raise StreamError("Message WebSocket mal fragmenté.", retry=False)
            self.kind, self.buf = opcode, bytearray(payload)
        elif opcode == OP_CONT and self.kind is not None:
            self.buf += payload
        else:
            raise StreamError(
                "Fragment WebSocket sans début." if opcode == OP_CONT else "Type de trame WebSocket inconnu.",
                retry=False,
            )
        if len(self.buf) > MAX_MESSAGE:
            raise StreamError("Un message WebSocket dépasse la taille permise.", retry=False)
        if not fin:
            return None
        kind, data, self.kind, self.buf = self.kind, bytes(self.buf), None, bytearray()
        if kind != OP_TEXT:
            return None  # un message binaire n'est pas livré
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            raise StreamError("Message WebSocket qui n'est pas du texte UTF-8.", retry=False) from None


def ws_messages(sock, first: bytes = b"", on_idle=None) -> Iterator[str]:
    """Les messages TEXTE d'une connexion WebSocket (les messages binaires sont ignorés). `on_idle` est appelé quand la lecture dépasse son délai : l'appelant y envoie un
    ping (`ws_ping`) et rend vrai pour continuer, faux pour abandonner."""
    rd, assembler = _Reader(sock, first), _Assembler()
    while True:
        try:
            fin, opcode, payload = _read_frame(rd)
        except StreamIdle:
            if on_idle is not None and on_idle():
                continue
            raise
        if opcode in (OP_PING, OP_PONG, OP_CLOSE):
            _control(sock, opcode, fin, payload)
        elif (text := assembler.add(fin, opcode, payload)) is not None:
            yield text


def ws_send_text(sock, text: str) -> None:
    sock.sendall(ws_frame(OP_TEXT, text.encode("utf-8")))


def ws_ping(sock) -> None:
    try:
        sock.sendall(ws_frame(OP_PING, b"fx"))
    except OSError as exc:
        raise StreamError(f"Connexion perdue ({type(exc).__name__}).") from None


def close(sock) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass
