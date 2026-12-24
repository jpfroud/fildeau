"""Écritures simultanées (FR-011, research.md R2, R4, R7 ; revue technique R3).

Deux envois d'un groupe sont validés dans l'ordre de leurs identifiants (le rafraîchissement
n'en oublie aucun) ; un même envoi répété en même temps ne crée qu'un message ; la lecture de la
conversation et un nouveau message ne perdent jamais la ligne de la cloche.
"""

import uuid

import pytest

from apps.chat import services
from apps.chat.models import Membership, Message, MessageFile, ThumbsUp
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


# Pouce (lot L7, FR-028 ; D-511) -----------------------------------------------------------------


def _thumb(group, user, message, on=True):
    membership = Membership.objects.get(group=group, user=user)
    return services.set_thumbs_up(membership, message.pk, on=on)


def test_two_members_putting_a_thumb_at_once_both_count(bureau, technicien, technicien_b, group):
    message = services.post(
        group, author=technicien, text="Photo du compteur", uploads=(), token=uuid.uuid4()
    ).message
    race(lambda: _thumb(group, bureau, message), lambda: _thumb(group, technicien_b, message))
    assert ThumbsUp.objects.filter(message=message).count() == 2


def test_the_same_thumb_twice_at_once_counts_once(technicien, technicien_b, group):
    message = services.post(
        group, author=technicien, text="Fuite", uploads=(), token=uuid.uuid4()
    ).message
    outcomes = race(
        lambda: _thumb(group, technicien_b, message), lambda: _thumb(group, technicien_b, message)
    )
    assert sorted([outcomes["first"], outcomes["second"]]) == [False, True]
    assert ThumbsUp.objects.filter(message=message).count() == 1


def test_a_thumb_waiting_for_a_retraction_finds_the_message_retracted(
    technicien, technicien_b, group
):
    message = services.post(
        group, author=technicien, text="Fuite", uploads=(), token=uuid.uuid4()
    ).message

    def late_thumb():
        try:
            return _thumb(group, technicien_b, message)
        except services.Retracted:
            return "retiré"

    outcomes = race(lambda: services.retract(group, message.pk, actor=technicien), late_thumb)
    assert outcomes == {"first": True, "second": "retiré"}
    assert not ThumbsUp.objects.exists()
