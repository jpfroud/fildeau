"""Réponse prête avant la fin de l'envoi (D-550) : l'envoi est reçu et jeté, dans des limites fixes.

Les essais passent par la vraie lecture de gunicorn, sur une paire de connexions : c'est elle qui
garde ce qu'une lecture interrompue avait déjà reçu, et le compte des octets en dépend.
"""

import contextlib
import socket
import threading
import time

import pytest
from django.http import HttpResponse
from django.test import Client, RequestFactory
from gunicorn.http.body import Body, LengthReader
from gunicorn.http.unreader import SocketUnreader

from apps.core import unread_body

pytestmark = pytest.mark.django_db  # close() envoie request_finished, qui relit la connexion

NEXT = b"la suite de la connexion"
SIZE = 3_000_000


class Upload:
    """Un envoi en cours : ``proxy`` est le côté de Caddy, ``server`` celui de l'application."""

    def __init__(self, length=SIZE):
        self.proxy, self.server = socket.socketpair()
        self.length = length
        self.unreader = SocketUnreader(self.server)
        self.sender = None

    @property
    def environ(self) -> dict:
        return {
            "wsgi.input": Body(LengthReader(self.unreader, self.length)),
            "gunicorn.socket": self.server,
            "CONTENT_LENGTH": str(self.length),
            "CONTENT_TYPE": "multipart/form-data; boundary=limite",
        }

    def request(self, method="POST"):
        return RequestFactory().generic(method, "/interventions/nouvelle/", **self.environ)

    def send(self, size, *, then=b"", piece=7_001):
        """Envoie par petits morceaux, dans un autre fil : l'application lit plus vite qu'eux."""

        def work():
            with contextlib.suppress(OSError):  # connexion fermée par l'application
                left = size
                while left:
                    self.proxy.sendall(b"x" * min(piece, left))
                    left -= min(piece, left)
                self.proxy.sendall(then)

        self.sender = threading.Thread(target=work, daemon=True)
        self.sender.start()
        return self

    def left(self) -> bytes:
        """Ce que l'application n'a pas pris, une fois tout envoyé."""
        self.sender.join(10)
        self.proxy.shutdown(socket.SHUT_WR)
        rest = self.unreader.take_buffered()
        while piece := self.server.recv(65_536):
            rest += piece
        return rest

    def close(self):
        self.proxy.close()
        self.server.close()


@pytest.fixture
def upload():
    opened = []

    def start(length=SIZE):
        opened.append(Upload(length))
        return opened[-1]

    yield start
    for item in opened:
        item.close()


@pytest.fixture
def quick(monkeypatch):
    """Les mêmes règles, avec des attentes courtes."""
    monkeypatch.setattr(unread_body, "RECEIVING", 0.1)
    monkeypatch.setattr(unread_body, "LINGERING", 0.1)


@pytest.mark.parametrize("read_by_the_view", [0, 10_000], ids=["rien de lu", "début lu"])
def test_the_rest_of_the_upload_is_received_before_the_answer(upload, read_by_the_view):
    """Le compte des octets est exact : la suite de la connexion n'est pas touchée."""
    sent = upload().send(SIZE, then=NEXT)
    request = sent.request()
    assert len(request.read(read_by_the_view)) == read_by_the_view
    response = HttpResponse("refusé")
    close = response.close
    assert unread_body.finish(request, response) is response
    assert response.close == close  # rien à faire de plus après la réponse
    assert request.read(1) == b""
    assert sent.left() == NEXT


def test_an_upload_read_by_the_view_takes_no_turn(upload, monkeypatch):
    monkeypatch.setattr(unread_body, "TURNS", None)  # y toucher serait une erreur
    sent = upload().send(SIZE)
    request = sent.request()
    assert len(request.read()) == SIZE
    unread_body.finish(request, HttpResponse())


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
def test_a_page_opened_for_reading_is_never_waited_for(upload, method):
    request = upload().request(method)
    unread_body.finish(request, HttpResponse())
    assert request.META["gunicorn.socket"].getblocking()


def test_nothing_happens_without_gunicorn():
    request = RequestFactory().post("/interventions/nouvelle/", {"a": "b"})
    response = HttpResponse()
    assert unread_body.finish(request, response) is response
    assert request.POST["a"] == "b"


def _answer_goes_first(sent, response):
    """La réponse part, puis la connexion se ferme d'un côté et le reste est jeté."""
    response.close()
    assert sent.proxy.recv(1) == b""


def test_an_upload_that_stops_does_not_hold_the_answer(upload, quick):
    """Expéditeur muet : la réponse part au bout du délai, et le tour est rendu."""
    sent = upload().send(1_000)
    started = time.monotonic()
    response = unread_body.finish(sent.request(), HttpResponse())
    assert time.monotonic() - started < 5
    _answer_goes_first(sent, response)
    assert [unread_body.TURNS.acquire(blocking=False) for _ in range(3)] == [True, True, False]
    unread_body.TURNS.release(2)


def test_the_delay_counts_from_the_start_whatever_the_pace(upload, quick):
    """Un octet de temps en temps ne prolonge pas l'attente."""
    sent = upload()
    stop = threading.Event()

    def drip():
        with contextlib.suppress(OSError):
            while not stop.wait(0.02):
                sent.proxy.sendall(b"x")

    dripping = threading.Thread(target=drip, daemon=True)
    dripping.start()
    started = time.monotonic()
    response = unread_body.finish(sent.request(), HttpResponse())
    response.close()
    assert time.monotonic() - started < 5
    stop.set()
    dripping.join(5)


def test_two_threads_at_most_wait_in_each_process(upload):
    """Au-delà, la réponse part tout de suite : le délai de 120 s n'est pas attendu."""
    assert unread_body.TURNS.acquire(blocking=False) and unread_body.TURNS.acquire(blocking=False)
    try:
        sent = upload().send(1_000)
        response = unread_body.finish(sent.request(), HttpResponse())
    finally:
        unread_body.TURNS.release(2)
    sent.sender.join(10)
    sent.proxy.close()  # Caddy a transmis la réponse
    response.close()  # rend la main dès que Caddy ferme


def test_a_cut_connection_is_not_an_error(upload):
    sent = upload().send(1_000)
    sent.sender.join(10)
    sent.proxy.close()
    unread_body.finish(sent.request(), HttpResponse()).close()


def test_photos_sent_without_account_are_received_then_answered(upload):
    """Par toute l'application : la page de connexion, l'envoi reçu en entier et jeté."""
    sent = upload().send(SIZE, then=NEXT)
    response = Client().generic("POST", "/interventions/nouvelle/", **sent.environ)
    assert response.status_code == 302
    assert response.url == "/connexion/?next=/interventions/nouvelle/"
    assert sent.left() == NEXT


@pytest.mark.parametrize("path", ["/adresse-inconnue/", "/healthz", "/sw.js"])
def test_every_early_answer_receives_the_upload(upload, path):
    sent = upload().send(SIZE, then=NEXT)
    response = Client().generic("POST", path, **sent.environ)
    assert response.status_code in {404, 405}
    assert sent.left() == NEXT
