"""Protocoles des flux continus : SSE et WebSocket, contre de vrais serveurs locaux ; refus d'un serveur qui ne respecte pas le protocole."""

import base64
import hashlib
import socket
import threading
import time

import pytest

from triggers import streamproto as sp


class FakeSock:
    """Un socket qui rend des morceaux d'octets prédéfinis, puis simule la fermeture."""

    def __init__(self, *chunks):
        self.chunks, self.sent = list(chunks), []

    def recv(self, n):
        return self.chunks.pop(0) if self.chunks else b""

    def sendall(self, data):
        self.sent.append(data)


def events(*chunks, first=b""):
    out = []
    try:
        for e in sp.sse_events(FakeSock(*chunks), first):
            out.append(e)
    except sp.StreamError as exc:
        out.append(str(exc))
    return out


# --- SSE : analyse ----------------------------------------------------------------------------------------------------------------------
def test_sse_events_are_parsed_with_names_ids_multiline_data_and_every_line_ending():
    got = events(
        b"id: 7\nevent: alerte\ndata: ligne 1\ndata: ligne 2\n\n",
        b": commentaire\r\ndata: seul\r\n\r\n",
        b"data: cr\r\rdata: z\n\n",
    )
    assert got[0] == {"event": "alerte", "data": "ligne 1\nligne 2", "id": "7", "retry": None}
    assert (
        got[1]["data"] == "seul" and got[1]["event"] == "message" and got[1]["id"] == "7"
    )  # l'identifiant reste celui du dernier `id:`
    assert got[2]["data"] == "cr" and got[3]["data"] == "z" and got[4] == "Le serveur a fermé le flux."


def test_sse_a_line_split_in_two_chunks_and_a_crlf_split_in_two_are_reassembled():
    got = events(b"data: bon", b"jour\r", b"\n\r", b"\n")
    assert got[0]["data"] == "bonjour"


def test_sse_an_event_without_data_is_not_delivered_and_retry_is_reported():
    got = events(b"event: vide\n\nretry: 5000\ndata: x\n\n")
    assert got[0] == {"event": "retry", "data": "", "id": "", "retry": 5000} and got[1]["data"] == "x" and len(got) == 3


def test_sse_an_oversized_event_is_refused():
    big = b"data: " + b"x" * (sp.MAX_MESSAGE + 10) + b"\n"
    assert "taille permise" in events(big)[0] or "trop longue" in events(big)[0]


# --- SSE : serveur réel -------------------------------------------------------------------------------------------------------------------
def serve_once(handler):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    seen = {}

    def run():
        try:
            while True:
                conn, _ = srv.accept()
                threading.Thread(target=handler, args=(conn, seen), daemon=True).start()
        except OSError:
            return

    threading.Thread(target=run, daemon=True).start()
    return srv, seen, srv.getsockname()[1]


def read_request(conn) -> bytes:
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = conn.recv(4096)
        if not chunk:
            break
        data += chunk
    return data


@pytest.fixture(autouse=True)
def _allow_local(settings):
    settings.ORCH_EGRESS_ALLOWLIST = "127.0.0.1"


def test_sse_connects_sends_the_resume_id_and_reads_events(settings):
    def handler(conn, seen):
        seen["request"] = read_request(conn).decode()
        conn.sendall(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\nid: 9\ndata: un\n\n: ping\n\ndata: deux\n\n"
        )
        conn.close()

    srv, seen, port = serve_once(handler)
    try:
        sock, rest = sp.sse_connect(
            f"http://127.0.0.1:{port}/flux?x=1", {"X-Test": "oui"}, last_event_id="8", timeout=3
        )
        got = []
        with pytest.raises(sp.StreamError, match="fermé"):
            for e in sp.sse_events(sock, rest):
                got.append(e["data"])
        assert got == ["un", "deux"]
        assert (
            "GET /flux?x=1 HTTP/1.1" in seen["request"]
            and "Last-Event-ID: 8" in seen["request"]
            and "X-Test: oui" in seen["request"]
        )
        assert "Accept: text/event-stream" in seen["request"]
    finally:
        srv.close()


@pytest.mark.parametrize(
    "response, retry, fragment",
    [
        (b"HTTP/1.1 401 Unauthorized\r\n\r\n", False, "401"),
        (b"HTTP/1.1 503 Service Unavailable\r\n\r\n", True, "503"),
        (b"HTTP/1.1 429 Too Many\r\n\r\n", True, "429"),
        (b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n<html>", False, "text/event-stream"),
        (b"n'importe quoi\r\n\r\n", False, "illisible"),
    ],
)
def test_sse_refuses_what_is_not_an_event_stream_and_says_whether_to_retry(response, retry, fragment):
    def handler(conn, seen):
        read_request(conn)
        conn.sendall(response)
        conn.close()

    srv, _, port = serve_once(handler)
    try:
        with pytest.raises(sp.StreamError, match=fragment) as err:
            sp.sse_connect(f"http://127.0.0.1:{port}/", timeout=3)
        assert err.value.retry is retry
    finally:
        srv.close()


def test_an_internal_address_is_refused_and_not_retried(settings):
    settings.ORCH_EGRESS_ALLOWLIST = ""
    with pytest.raises(sp.StreamError, match="refusée") as err:
        sp.sse_connect("http://169.254.169.254/latest", timeout=1)
    assert err.value.retry is False
    with pytest.raises(sp.StreamError, match="refusée"):
        sp.ws_connect("ws://10.0.0.1/", timeout=1)


def test_headers_with_line_breaks_are_refused():
    with pytest.raises(sp.StreamError, match="En-tête refusé"):
        sp._clean_headers({"X-A": "b\r\nInjected: 1"})
    with pytest.raises(sp.StreamError):
        sp._clean_headers({"Host": "autre"})


# --- WebSocket ----------------------------------------------------------------------------------------------------------------------------
def accept_key(request: str) -> str:
    key = next(
        line.split(":", 1)[1].strip() for line in request.split("\r\n") if line.lower().startswith("sec-websocket-key")
    )
    return base64.b64encode(hashlib.sha1((key + sp.GUID).encode(), usedforsecurity=False).digest()).decode()


def ws_server(frames, accept=True, status="101 Switching Protocols"):
    def handler(conn, seen):
        request = read_request(conn).decode()
        seen["request"] = request
        proof = accept_key(request) if accept else "mauvaise-preuve"
        conn.sendall(
            f"HTTP/1.1 {status}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {proof}\r\n\r\n".encode()
        )
        for frame in frames:
            conn.sendall(frame)
        try:
            seen["received"] = conn.recv(4096)
        except OSError:
            pass
        conn.close()

    return serve_once(handler)


def collect(port, **kw):
    sock, rest = sp.ws_connect(f"ws://127.0.0.1:{port}/ws", timeout=3, **kw)
    out = []
    try:
        for m in sp.ws_messages(sock, rest):
            out.append(m)
    except sp.StreamError as exc:
        out.append(exc)
    return out


def test_websocket_reads_text_messages_ignores_binary_and_answers_pings():
    frames = [
        sp.ws_frame(sp.OP_TEXT, "bonjour é".encode(), mask=False),
        sp.ws_frame(sp.OP_BIN, b"\x00\x01", mask=False),
        sp.ws_frame(sp.OP_PING, b"x", mask=False),
        sp.ws_frame(sp.OP_TEXT, b"deux", mask=False),
        sp.ws_frame(sp.OP_CLOSE, b"\x03\xe8", mask=False),
    ]
    srv, seen, port = ws_server(frames)
    try:
        got = collect(port, headers={"X-Token": "t"})
        assert got[:2] == ["bonjour é", "deux"] and "fermé" in str(got[2])
        assert "X-Token: t" in seen["request"] and "Sec-WebSocket-Version: 13" in seen["request"]
        for _ in range(100):
            if "received" in seen:
                break
            time.sleep(0.02)
        pong = seen["received"]
        assert pong[0] == 0x80 | sp.OP_PONG and pong[1] & 0x80  # le pong du client est masqué
    finally:
        srv.close()


def test_a_fragmented_message_is_reassembled_with_a_ping_in_the_middle():
    first = bytearray(sp.ws_frame(sp.OP_TEXT, b"abc", mask=False))
    first[0] &= 0x7F  # pas la trame finale
    cont = bytearray(sp.ws_frame(sp.OP_CONT, b"def", mask=False))
    cont[0] &= 0x7F
    last = sp.ws_frame(sp.OP_CONT, b"ghi", mask=False)
    srv, _, port = ws_server([bytes(first), sp.ws_frame(sp.OP_PING, b"", mask=False), bytes(cont), last])
    try:
        assert collect(port)[0] == "abcdefghi"
    finally:
        srv.close()


def test_a_long_message_uses_the_extended_length_fields():
    for size in (200, 70_000):
        srv, _, port = ws_server([sp.ws_frame(sp.OP_TEXT, b"a" * size, mask=False)])
        try:
            assert collect(port)[0] == "a" * size
        finally:
            srv.close()


@pytest.mark.parametrize(
    "frame, fragment",
    [
        (sp.ws_frame(sp.OP_TEXT, b"x", mask=True), "non conforme"),  # un serveur n'envoie jamais de trame masquée
        (bytes([0xC1, 0x01, 0x78]), "non conforme"),  # bit réservé
        (sp.ws_frame(0x3, b"x", mask=False), "inconnu"),
        (sp.ws_frame(sp.OP_CONT, b"x", mask=False), "sans début"),
        (sp.ws_frame(sp.OP_TEXT, b"\xff\xfe", mask=False), "UTF-8"),
        (bytes([0x89, 0x7E, 0x01, 0x00]) + b"x" * 256, "contrôle"),  # ping de 256 octets
        (bytes([0x81, 0x7F]) + (sp.MAX_MESSAGE + 1).to_bytes(8, "big"), "taille permise"),
    ],
)
def test_a_server_that_breaks_the_protocol_is_cut_off_and_not_retried(frame, fragment):
    srv, _, port = ws_server([frame])
    try:
        err = collect(port)[0]
        assert isinstance(err, sp.StreamError) and fragment in str(err) and err.retry is False
    finally:
        srv.close()


def test_websocket_refuses_a_wrong_proof_or_status():
    srv, _, port = ws_server([], accept=False)
    try:
        with pytest.raises(sp.StreamError, match="preuve") as err:
            sp.ws_connect(f"ws://127.0.0.1:{port}/", timeout=3)
        assert err.value.retry is False
    finally:
        srv.close()
    srv, _, port = ws_server([], status="403 Forbidden")
    try:
        with pytest.raises(sp.StreamError, match="403"):
            sp.ws_connect(f"ws://127.0.0.1:{port}/", timeout=3)
    finally:
        srv.close()


def test_the_idle_callback_lets_the_caller_ping_and_keep_waiting_or_give_up():
    class Silent:
        def __init__(self):
            self.calls, self.sent = 0, []

        def recv(self, n):
            raise TimeoutError

        def sendall(self, data):
            self.sent.append(data)

    sock = Silent()

    def idle():
        sock.calls += 1
        sp.ws_ping(sock)
        return sock.calls < 3

    with pytest.raises(sp.StreamError, match="trop longtemps"):
        list(sp.ws_messages(sock, on_idle=idle))
    assert sock.calls == 3 and all(s[0] == 0x80 | sp.OP_PING for s in sock.sent)


def test_a_frame_built_for_the_server_is_masked_and_round_trips():
    frame = sp.ws_frame(sp.OP_TEXT, b"salut")
    assert frame[1] & 0x80 and frame[1] & 0x7F == 5
    key, body = frame[2:6], frame[6:]
    assert bytes(b ^ key[i % 4] for i, b in enumerate(body)) == b"salut"
