"""Tests sans réseau (lot F12, revue R9, D11) : la garde automatique bloque le vrai transport de
la conversion des adresses ; le faux transport enregistre chaque demande ; le vrai transport ne
fait qu'une demande ``GET`` bornée, sans suivre de redirection."""

import pytest

from apps.fleet import geocoding
from tests.network import NetworkCallBlocked, Request

HOST = "api3.geo.admin.ch"
PARAMS = {"searchText": "Rue Fictive 1 1000 Exempleville"}
HEADERS = {"User-Agent": "geocodage/1.0", "Accept": "application/json"}


def test_the_real_transport_cannot_reach_the_network_in_tests():
    with pytest.raises(NetworkCallBlocked):
        geocoding.transport(HOST, "/rest/services/ech/SearchServer", PARAMS, HEADERS)


def test_the_fake_transport_records_each_request(geocoder):
    geocoder.reply(HOST, geocoding.Reply(200, b'{"results": []}'))
    reply = geocoding.transport(HOST, "/chemin", PARAMS, HEADERS)
    assert reply == geocoding.Reply(200, b'{"results": []}')
    assert geocoder.requests == [Request(HOST, "/chemin", PARAMS, HEADERS)]


def test_the_fake_transport_answers_from_the_request_and_simulates_failures(geocoder):
    def unreachable(request):
        raise OSError("injoignable")

    geocoder.reply(HOST, lambda request: geocoding.Reply(200, request.params["q"].encode()))
    geocoder.reply("data.geopf.fr", unreachable)
    assert geocoding.transport(HOST, "/", {"q": "écho"}, {}).body == "écho".encode()
    with pytest.raises(OSError):
        geocoding.transport("data.geopf.fr", "/", {}, {})
    assert [request.host for request in geocoder.requests] == [HOST, "data.geopf.fr"]


def test_the_fake_transport_never_guesses_a_provider(geocoder):
    with pytest.raises(AssertionError, match="Aucune réponse prévue"):
        geocoding.transport("ailleurs.example", "/", {}, {})


class _Response:
    def __init__(self, status, body, headers):
        self.status, self._body, self._headers = status, body, headers
        self.asked = None

    def read1(self, amount):
        """Un morceau, comme ``http.client`` : ce qui reste, ``amount`` octets au plus ; le
        premier nombre demandé est gardé (la borne du corps)."""
        if self.asked is None:
            self.asked = amount
        part, self._body = self._body[:amount], self._body[amount:]
        return part

    def getheader(self, name):
        return self._headers.get(name)


def _connections(monkeypatch, status=200, body=b"{}", headers=None, fail=None):
    made = []

    class Connection:
        def __init__(self, host, timeout):
            self.host, self.timeout, self.closed = host, timeout, False
            self.response = _Response(status, body, headers or {})
            made.append(self)

        def request(self, method, url, headers):
            if fail:
                raise fail
            self.method, self.url, self.headers = method, url, headers

        def getresponse(self):
            return self.response

        def close(self):
            self.closed = True

    monkeypatch.setattr(geocoding, "HTTPSConnection", Connection)
    return made


def test_the_real_transport_makes_one_bounded_get(monkeypatch):
    made = _connections(monkeypatch, body=b"x" * (geocoding.MAX_BODY + 10))
    reply = geocoding.transport(HOST, "/chemin", {"q": "Rue 1", "limit": "5"}, HEADERS)
    [connection] = made
    assert (connection.host, connection.timeout) == (HOST, 3)
    assert (connection.method, connection.url) == ("GET", "/chemin?q=Rue+1&limit=5")
    assert connection.headers == HEADERS
    assert connection.response.asked == geocoding.MAX_BODY + 1
    assert len(reply.body) == geocoding.MAX_BODY + 1  # trop long : refusé par l'appelant
    assert connection.closed


def test_the_real_transport_follows_no_redirect_and_keeps_the_announced_delay(monkeypatch):
    made = _connections(monkeypatch, status=302, body=b"", headers={"Location": "https://x.test"})
    assert geocoding.transport(HOST, "/", {}, {}) == geocoding.Reply(302, b"", "")
    made = _connections(monkeypatch, status=429, body=b"", headers={"Retry-After": "120"})
    assert geocoding.transport(HOST, "/", {}, {}).retry_after == "120"
    assert len(made) == 1


def test_the_real_transport_closes_its_connection_on_error(monkeypatch):
    made = _connections(monkeypatch, fail=TimeoutError("lent"))
    with pytest.raises(TimeoutError):
        geocoding.transport(HOST, "/", {}, {})
    assert made[0].closed
