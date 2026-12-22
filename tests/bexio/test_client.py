"""Client de bexio (research.md R6, D-389) : délais, tailles, sortes d'erreurs, adresses fixes."""

import contextlib
import json
import socket
import ssl
import threading
import time
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from apps.bexio import client
from apps.bexio.models import Problem
from tests import network
from tests.bexio_fake import Reply

API = client.API_ORIGIN + "/3.0/users/me"


def deadline():
    return client.Deadline()


def fails(kind, url=API, **extra):
    with pytest.raises(client.BexioError) as caught:
        client.request("GET", url, deadline=deadline(), token="jeton-factice", **extra)
    assert caught.value.kind == kind
    return caught.value


def test_the_real_transport_is_blocked_in_tests():
    with pytest.raises(network.NetworkCallBlocked):
        client.transport("GET", API, headers={}, body=None, timeout=1)


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (401, Problem.RENEW),
        (403, Problem.FORBIDDEN),
        (404, Problem.NOT_FOUND),
        (400, Problem.REFUSED),
        (422, Problem.REFUSED),
        (429, Problem.RATE_LIMITED),
        (503, Problem.MAINTENANCE),
        (500, Problem.ERROR),
        (502, Problem.ERROR),
    ],
)
def test_each_status_becomes_a_kind_with_a_french_message(monkeypatch, status, kind):
    monkeypatch.setattr(
        client, "transport", lambda *a, **k: Reply(status, {}, b'{"error":"texte de bexio"}')
    )
    error = fails(kind)
    assert error.status == status
    assert "texte de bexio" not in error.message
    assert error.message


@pytest.mark.parametrize(
    ("raised", "kind"),
    [
        (TimeoutError(), Problem.SLOW),
        (ConnectionRefusedError(), Problem.UNREACHABLE),
        (ssl.SSLError(), Problem.UNREACHABLE),
        (OSError(), Problem.UNREACHABLE),
    ],
)
def test_network_failures_become_kinds(monkeypatch, raised, kind):
    def broken(*args, **kwargs):
        raise raised

    monkeypatch.setattr(client, "transport", broken)
    fails(kind)


def test_unreadable_or_too_large_answers(monkeypatch):
    monkeypatch.setattr(client, "transport", lambda *a, **k: Reply(200, {}, b"<html>"))
    fails(Problem.UNREADABLE)
    monkeypatch.setattr(client, "transport", lambda *a, **k: Reply(200, {}, b"[", truncated=True))
    fails(Problem.UNREADABLE)


@pytest.mark.parametrize(
    ("headers", "seconds"),
    [
        ({"retry-after": "120"}, 120),
        ({"ratelimit-reset": "30", "retry-after": "120"}, 30),
        ({}, 60),
        ({"retry-after": "jamais"}, 60),
        ({"retry-after": "999999"}, 3600),
    ],
)
def test_pause_asked_by_bexio_is_read_and_bounded(monkeypatch, headers, seconds):
    monkeypatch.setattr(client, "transport", lambda *a, **k: Reply(429, headers, b""))
    assert fails(Problem.RATE_LIMITED).pause == seconds


def test_refused_grant_means_connection_to_renew(monkeypatch):
    monkeypatch.setattr(
        client, "transport", lambda *a, **k: Reply(400, {}, b'{"error":"invalid_grant"}')
    )
    fails(Problem.RENEW, url=client.AUTH_ORIGIN + client.GRANT_PATH)


def test_only_fixed_origins_are_allowed(monkeypatch, settings):
    called = []
    monkeypatch.setattr(client, "transport", lambda *a, **k: called.append(a) or Reply(200))
    fails(Problem.REFUSED, url="https://ailleurs.example.com/3.0/users/me")
    fails(Problem.REFUSED, url="http://api.bexio.com/3.0/users/me")
    assert called == []
    settings.BEXIO_KIT_ORIGIN = "http://faux-bexio:8080"
    assert client.api_origin() == client.auth_origin() == "http://faux-bexio:8080"
    client.request("GET", "http://faux-bexio:8080/3.0/users/me", deadline=deadline())
    assert len(called) == 1


def test_a_gesture_never_waits_more_than_its_deadline():
    now = [0.0]
    limit = client.Deadline(15, clock=lambda: now[0])
    assert limit.timeout() == 10
    now[0] = 9
    assert limit.timeout() == 6
    now[0] = 14.8
    with pytest.raises(client.BexioError) as caught:
        limit.timeout()
    assert caught.value.kind == Problem.SLOW


def test_requests_carry_the_token_and_a_generic_agent(bexio_fake):
    bexio_fake.access.add("jeton-factice")
    answer = client.request("GET", API, deadline=deadline(), token="jeton-factice")
    assert answer.data["id"] == bexio_fake.user_id
    seen = bexio_fake.requests[-1]
    assert seen.headers["Authorization"] == "Bearer jeton-factice"
    assert seen.headers["User-Agent"] == "Fildeau"


@pytest.mark.parametrize(
    "row",
    [None, [], {}, {"id": None}, {"id": ""}, {"id": "abc"}, {"id": -4}, {"id": 0}, {"id": 1.5}]
    + [{"id": "²"}, {"id": "١٢"}, {"id": 10**18}, {"id": True}],
)
def test_an_unexpected_identifier_is_unreadable(row):
    """Revue GStack du lot F13 : un identifiant inattendu n'est jamais lu comme un autre."""
    with pytest.raises(client.BexioError) as caught:
        client.bexio_id(row)
    assert caught.value.kind == Problem.UNREADABLE


def test_identifiers_and_states_read_from_bexio():
    assert client.bexio_id({"id": 42}) == 42 and client.bexio_id({"id": "42"}) == 42
    assert client.bexio_id({"id": 10**18 - 1}) == 10**18 - 1
    states = [client.bexio_status(value) for value in (9, "16", None, "neuf", -1, 1.0, 1000)]
    assert states == [9, 16, None, None, None, None, None]


@pytest.mark.parametrize(("value", "seconds"), [("30", 30), ("²", 60), ("1" * 5000, 60), ("", 60)])
def test_an_odd_pause_header_falls_back_to_the_default_pause(value, seconds):
    """Revue GStack du lot F13 : un en-tête exotique ne fait jamais échouer le geste."""
    assert client.pause_seconds({"retry-after": value}) == seconds


# Revue de sécurité dédiée du lot F13 ---------------------------------------------------------


class Drip:
    """Serveur local qui répond un octet à la fois (revue de sécurité du lot F13, C2) : les
    en-têtes, ou le corps après des en-têtes complets. Il s'arrête de lui-même après ``during``
    secondes ; seul 127.0.0.1 est joint."""

    def __init__(self, *, slow_head: bool, every: float = 0.1, during: float = 6.0):
        self.server = socket.create_server(("127.0.0.1", 0))
        self.origin = f"http://127.0.0.1:{self.server.getsockname()[1]}"
        self.slow_head, self.every, self.during = slow_head, every, during
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        with contextlib.suppress(OSError):
            answer, _ = self.server.accept()
            with answer:
                answer.settimeout(self.during)
                asked = b""
                while b"\r\n\r\n" not in asked:
                    chunk = answer.recv(1024)
                    if not chunk:
                        return
                    asked += chunk
                head = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                head += b"Content-Length: 100000\r\n\r\n"
                if not self.slow_head:
                    answer.sendall(head)
                end = time.monotonic() + self.during
                for byte in (head if self.slow_head else b"") + b" " * 100000:
                    if time.monotonic() > end:
                        return
                    answer.sendall(bytes([byte]))
                    time.sleep(self.every)

    def close(self):
        self.server.close()


@pytest.mark.parametrize("slow_head", [True, False], ids=["en-tetes", "corps"])
def test_a_dripping_bexio_is_cut_at_the_deadline(settings, monkeypatch, slow_head):
    """Un bexio qui répond goutte à goutte n'occupe pas un fil au-delà du délai : échéance
    absolue pour tout l'appel, pas seulement pour chaque lecture (revue de sécurité, C2)."""
    monkeypatch.setattr(client, "HTTPConnection", HTTPConnection)  # vrai transport, 127.0.0.1
    drip = Drip(slow_head=slow_head)
    settings.BEXIO_KIT_ORIGIN = drip.origin
    start = time.monotonic()
    try:
        with pytest.raises(client.BexioError) as caught:
            client.request(
                "GET", drip.origin + "/3.0/users/me", deadline=client.Deadline(1.5), token="x"
            )
    finally:
        drip.close()
    assert caught.value.kind == Problem.SLOW
    assert time.monotonic() - start < 2.5


def test_a_deeply_nested_answer_is_unreadable(monkeypatch):
    """JSON imbriqué à l'excès (moins de 1 Mio) : illisible, jamais une erreur 500 (C6)."""
    nested = b"[" * 100_000 + b"]" * 100_000
    monkeypatch.setattr(client, "transport", lambda *a, **k: Reply(200, {}, nested))
    fails(Problem.UNREADABLE)


@pytest.mark.parametrize(
    ("body", "deep"),
    [
        (b"[" * 32 + b"]" * 32, False),
        (b"[" * 33 + b"]" * 33, True),
        (b'{"a": "' + b"[" * 100 + b'"}', False),  # dans une chaîne
        (b'{"a": "\\"' + b"[" * 40 + b'"}', False),  # après un guillemet échappé
    ],
)
def test_the_depth_is_counted_outside_the_strings(body, deep):
    """Imbrication comptée avant le décodage, la même sur toute machine (C6)."""
    assert client.too_deep(body) is deep


@pytest.mark.parametrize("encoding", ["utf-16-le", "utf-16", "utf-32-be"])
def test_an_answer_outside_utf8_is_unreadable(monkeypatch, encoding):
    """JSON en UTF-16 ou UTF-32, que le décodeur reconnaît : illisible, sans quoi un guillemet
    échappé décalait le compte de l'imbrication (revue GStack du correctif C6)."""
    nested = ('["\\"",' + "[" * 40 + "]" * 40 + "]").encode(encoding)
    monkeypatch.setattr(client, "transport", lambda *a, **k: Reply(200, {}, nested))
    fails(Problem.UNREADABLE)


def test_a_utf8_answer_may_start_with_a_byte_order_mark(monkeypatch):
    """Marque d'ordre UTF-8 en tête : lue comme avant (``json.loads`` l'acceptait déjà)."""
    body = "\ufeff".encode() + b'{"id": 7, "name": "Exemple Sanitaire SA"}'
    monkeypatch.setattr(client, "transport", lambda *a, **k: Reply(200, {}, body))
    answer = client.request("GET", API, deadline=deadline(), token="jeton-factice")
    assert answer.data == {"id": 7, "name": "Exemple Sanitaire SA"}


@pytest.mark.parametrize(
    "raised",
    [
        ValueError("Invalid header value b'Bearer canari'"),
        UnicodeEncodeError("ascii", "canari", 0, 1, "canari"),
    ],
)
def test_an_invalid_request_never_carries_its_header_out(monkeypatch, raised):
    """Un en-tête refusé par http.client (jeton malformé) : erreur sans le texte, ni cause
    attachée qui le porterait dans un rapport (revue de sécurité, C5)."""

    def broken(*args, **kwargs):
        raise raised

    monkeypatch.setattr(client, "transport", broken)
    error = fails(Problem.UNREADABLE)
    assert "canari" not in str(error) and "canari" not in error.message
    assert error.__cause__ is None and error.__suppress_context__


class _Answer(BaseHTTPRequestHandler):
    """Serveur local qui répond tout de suite, d'un bloc, en morceaux ou en fermant la connexion
    après la réponse (127.0.0.1 seulement). Le corps dépasse la mémoire tampon de la lecture
    (8 Kio) : il se lit toujours en plusieurs fois."""

    protocol_version = "HTTP/1.1"
    body = json.dumps({"id": 3, "name": "Exemple Sanitaire SA", "remarques": "x" * 50_000}).encode()

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        if self.path == "/fermee":
            # Comme le faux bexio du kit (HTTP/1.0) : la connexion se ferme après la réponse, et
            # http.client lâche la socket dès les en-têtes lus (revue GStack des corrections, C2).
            self.send_header("Connection", "close")
        if self.path == "/morceaux":
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for part in (self.body[:7], self.body[7:]):
                self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
            self.wfile.write(b"0\r\n\r\n")
        else:
            self.send_header("Content-Length", str(len(self.body)))
            self.end_headers()
            self.wfile.write(self.body)

    def log_message(self, *args):
        pass


@pytest.mark.parametrize("path", ["/longueur", "/morceaux", "/fermee"])
def test_the_real_transport_reads_a_whole_answer(settings, monkeypatch, path):
    """Le vrai transport, échéance comprise (C2), lit une réponse entière, d'un bloc, en
    morceaux, ou quand bexio ferme la connexion après la réponse."""
    monkeypatch.setattr(client, "HTTPConnection", HTTPConnection)  # vrai transport, 127.0.0.1
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings.BEXIO_KIT_ORIGIN = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        answer = client.request(
            "GET", settings.BEXIO_KIT_ORIGIN + path, deadline=client.Deadline(), token="x"
        )
    finally:
        server.shutdown()
        server.server_close()
    assert answer.status == 200
    assert answer.data == json.loads(_Answer.body)
