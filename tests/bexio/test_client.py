"""Client de bexio (research.md R6, D-389) : délais, tailles, sortes d'erreurs, adresses fixes."""

import ssl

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
