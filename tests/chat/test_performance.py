"""1 000 messages (SC-003, D-236) : la conversation, « Messages précédents », le rafraîchissement
et la liste des groupes lisent la base un nombre fixe de fois, quels que soient le nombre de
messages et de fichiers, et répondent en moins d'une seconde."""

import time
import uuid

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.chat.models import Group, Message, MessageFile, ThumbsUp
from tests import factories

pytestmark = pytest.mark.django_db


def _fill(group, authors, count) -> list[Message]:
    """``count`` messages, un sur dix avec deux fichiers (un PDF et une photo), un sur cinq
    avec des pouces."""
    messages = Message.objects.bulk_create(
        Message(
            group=group,
            author=authors[index % len(authors)],
            text=f"Message {index}",
            token=uuid.uuid4(),
        )
        for index in range(count)
    )
    MessageFile.objects.bulk_create(
        MessageFile(
            message=message,
            file=f"discussions/2026/{uuid.uuid4().hex}{suffix}",
            original_name=f"fichier{suffix}",
            content_type=content_type,
            size=1000,
            sha256="0" * 64,
            position=position,
        )
        for message in messages[::10]
        for position, (suffix, content_type) in enumerate(
            [(".pdf", "application/pdf"), (".jpg", "image/jpeg")]
        )
    )
    # Pouces de deux comptes sur un message sur cinq (lot L7, revue P3) : lus en une fois.
    ThumbsUp.objects.bulk_create(
        ThumbsUp(message=message, user=user)
        for message in messages[::5]
        for user in authors[:2]
        if user.pk != message.author_id
    )
    Group.objects.filter(pk=group.pk).update(last_message_at=timezone.now())
    return messages


def _measure(client, url, params=None) -> tuple[int, float]:
    client.get(url, params)  # première visite : réglages et couleurs lus une fois
    with CaptureQueriesContext(connection) as captured:
        start = time.perf_counter()
        response = client.get(url, params)
        elapsed = time.perf_counter() - start
    assert response.status_code == 200
    return len(captured), elapsed


def test_the_conversation_with_1000_messages(login_client, bureau, technicien, technicien_b):
    small = factories.chat_group(bureau, technicien, technicien_b, name="Petit")
    large = factories.chat_group(bureau, technicien, technicien_b, name="Grand")
    _fill(small, [bureau, technicien_b], 60)
    messages = _fill(large, [bureau, technicien_b, technicien], 1000)
    client = login_client(technicien)
    few, _ = _measure(client, reverse("chat:conversation", args=[small.pk]))
    many, elapsed = _measure(client, reverse("chat:conversation", args=[large.pk]))
    assert many == few
    assert elapsed < 1
    older = reverse("chat:older", args=[large.pk])
    queries, elapsed = _measure(client, older, {"avant": messages[500].id})
    assert elapsed < 1
    assert _measure(client, older, {"avant": messages[100].id})[0] == queries


def test_a_poll_reads_a_fixed_number_of_times(
    login_client, bureau, technicien, technicien_b, group
):
    messages = _fill(group, [bureau, technicien_b], 1000)
    client = login_client(technicien)
    url = reverse("chat:poll", args=[group.pk])
    few, _ = _measure(
        client, url, {"apres": messages[-3].id, "depuis": messages[-50].id, "actif": "1"}
    )
    many, elapsed = _measure(
        client, url, {"apres": messages[0].id, "depuis": messages[0].id, "actif": "1"}
    )
    assert many == few
    assert elapsed < 1


def test_the_list_reads_a_fixed_number_of_times(login_client, bureau, technicien):
    client = login_client(technicien)
    _fill(factories.chat_group(bureau, technicien, name="Groupe 0"), [bureau], 5)
    few, _ = _measure(client, reverse("chat:groups"))
    for index in range(1, 15):
        _fill(factories.chat_group(bureau, technicien, name=f"Groupe {index}"), [bureau], 30)
    many, elapsed = _measure(client, reverse("chat:groups"))
    assert many == few
    assert elapsed < 1


def test_all_groups_reads_a_fixed_number_of_times(login_client, direction, bureau, technicien):
    client = login_client(direction)
    factories.chat_group(bureau, technicien, name="Groupe 0")
    few, _ = _measure(client, reverse("chat:all"))
    for index in range(1, 15):
        factories.chat_group(bureau, technicien, name=f"Groupe {index}")
    assert _measure(client, reverse("chat:all"))[0] == few
