"""Écritures simultanées (FR-011, research.md R2, R4, R7 ; revue technique R3).

Deux envois d'un groupe sont validés dans l'ordre de leurs identifiants (le rafraîchissement
n'en oublie aucun) ; un même envoi répété en même temps ne crée qu'un message ; la lecture de la
conversation et un nouveau message ne perdent jamais la ligne de la cloche.
"""

import uuid

import pytest

from apps.chat import services
from apps.chat.models import Message, MessageFile
from apps.notifications.models import Kind as NotificationKind
from apps.notifications.models import Notification
from tests.files import pdf
from tests.locks import race

pytestmark = pytest.mark.django_db(transaction=True)


def _send(group, author, text, token=None, uploads=()):
    return services.post(
        group, author=author, text=text, uploads=uploads, token=token or uuid.uuid4()
    )


def _lines(user, group) -> list[tuple]:
    return list(
        Notification.objects.filter(
            recipient=user, chat_group=group, kind=NotificationKind.CHAT_MESSAGE
        )
        .order_by("pk")
        .values_list("count", "read_at")
    )


def test_two_senders_of_a_group_are_committed_in_order(bureau, technicien_b, group):
    outcomes = race(
        lambda: _send(group, bureau, "Premier"),
        lambda: _send(group, technicien_b, "Second"),
    )
    first, second = outcomes["first"].message, outcomes["second"].message
    assert first.id < second.id
    assert [m.text for m in services.after(group, 0).messages] == ["Premier", "Second"]


def test_the_same_send_twice_at_once_makes_one_message(media, technicien, group):
    token = uuid.uuid4()
    outcomes = race(
        lambda: _send(group, technicien, "Une fois", token, [pdf("plan.pdf")]),
        lambda: _send(group, technicien, "Une fois", token, [pdf("plan.pdf")]),
    )
    assert outcomes["first"].created and not outcomes["second"].created
    assert outcomes["second"].message.pk == outcomes["first"].message.pk
    assert Message.objects.count() == 1
    assert MessageFile.objects.count() == 1
    stored = [path for path in (media / "discussions").rglob("*") if path.is_file()]
    assert len(stored) == 1


def test_reading_while_a_message_arrives_shows_it(bureau, technicien, group):
    _send(group, bureau, "Avant")
    membership = group.memberships.select_related("group", "user").get(user=technicien)
    outcomes = race(
        lambda: _send(group, bureau, "Pendant"),
        lambda: services.seen(membership),
    )
    assert [m.text for m in outcomes["second"].messages][-1] == "Pendant"
    (line,) = _lines(technicien, group)
    assert line[0] == 2 and line[1] is not None


def test_a_message_arriving_while_reading_starts_a_new_line(bureau, technicien, group):
    _send(group, bureau, "Avant")
    membership = group.memberships.select_related("group", "user").get(user=technicien)
    race(
        lambda: services.seen(membership),
        lambda: _send(group, bureau, "Pendant"),
    )
    lines = _lines(technicien, group)
    assert [(count, read_at is None) for count, read_at in lines] == [(1, False), (1, True)]
