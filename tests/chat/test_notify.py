"""Point d'appel des groupes (D-231, research.md R9) : les notifications s'y inscrivent sans que
``chat`` les connaisse ; une erreur d'un auditeur annule l'écriture."""

import pytest

from apps.chat import notify


def test_listeners_are_called_in_their_order_with_the_event_arguments():
    calls = []

    def first(group, user, actor):
        calls.append(("first", group, user, actor))

    def second(group, user, actor):
        calls.append(("second", group, user, actor))

    with notify.isolated():
        notify.register("member_added", first)
        notify.register("member_added", second)
        notify.member_added("groupe", "personne", "auteur")
    assert calls == [
        ("first", "groupe", "personne", "auteur"),
        ("second", "groupe", "personne", "auteur"),
    ]


def test_a_listener_registered_twice_is_called_once():
    calls = []

    def listener(group, user):
        calls.append(user)

    with notify.isolated():
        notify.register("group_read", listener)
        notify.register("group_read", listener)
        notify.group_read("groupe", "personne")
    assert calls == ["personne"]


def test_recipients_reach_the_listener_as_a_list():
    received = []
    with notify.isolated(message_posted=lambda message, people, actor: received.append(people)):
        notify.message_posted("message", (person for person in ("a", "b")), "auteur")
    assert received == [["a", "b"]]


def test_an_unknown_event_is_refused():
    with pytest.raises(ValueError, match="inconnu"):
        notify.register("message_deleted", lambda: None)


def test_a_listener_error_reaches_the_caller():
    def broken(group, user):
        raise RuntimeError("auditeur en panne")

    with notify.isolated(group_read=broken), pytest.raises(RuntimeError):
        notify.group_read("groupe", "personne")


def test_without_listeners_the_events_do_nothing():
    with notify.isolated():
        notify.message_posted("message", ["a"], "auteur")
        notify.member_added("groupe", "personne", "auteur")
        notify.group_read("groupe", "personne")


def test_isolated_puts_the_registered_listeners_back():
    before = {event: list(found) for event, found in notify._listeners.items()}
    with notify.isolated(group_read=lambda group, user: None):
        pass
    assert notify._listeners == before
