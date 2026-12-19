"""Point d'appel des notifications des entretiens (research.md R8) : sans auditeur, l'app
marche seule ; une erreur d'un auditeur n'annule rien et ne journalise que son type."""

import logging

import pytest

from apps.maintenance import notify


@pytest.fixture
def listeners():
    saved = {event: list(found) for event, found in notify._listeners.items()}
    for found in notify._listeners.values():
        found.clear()
    yield notify._listeners
    for event, found in saved.items():
        notify._listeners[event][:] = found


def test_each_listener_is_called_once_with_the_list(listeners):
    calls = []

    def listener(items):
        calls.append(items)

    notify.register("requests_created", listener)
    notify.register("requests_created", listener)
    notify.requests_created(iter(["a", "b"]))
    assert calls == [["a", "b"]]


def test_nothing_is_announced_for_an_empty_pass(listeners):
    calls = []
    notify.register("requests_failed", calls.append)
    notify.requests_failed([])
    assert calls == []


def test_an_unknown_event_is_refused(listeners):
    with pytest.raises(ValueError):
        notify.register("autre", print)


def test_a_failing_listener_is_logged_without_its_message(listeners, caplog):
    secret = "Rue des Essais 9, objet confidentiel"
    calls = []

    def broken(items):
        raise RuntimeError(secret)

    notify.register("requests_created", broken)
    notify.register("requests_created", calls.append)
    with caplog.at_level(logging.ERROR, logger="apps.maintenance.notify"):
        notify.requests_created(["demande"])
    assert calls == [["demande"]]
    assert "RuntimeError" in caplog.text
    assert secret not in caplog.text
