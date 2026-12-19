"""Présence et notifications coupées (US3 ; FR-013, FR-016, FR-019, research.md R3).

Qui a la conversation ouverte et utilisée n'est pas prévenu pendant 30 s ; la page cachée, les
notifications reprennent aussitôt. Couper les notifications d'un groupe ne vaut que pour soi,
et les non-lus continuent de compter.
"""

import json
import uuid
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.chat import services, unread
from apps.chat.models import Membership
from apps.notifications.models import Kind as NotificationKind
from apps.notifications.models import Notification

pytestmark = pytest.mark.django_db


def _send(group, author, text="Bonjour"):
    return services.post(group, author=author, text=text, token=uuid.uuid4()).message


def _line(user, group):
    return Notification.objects.filter(
        recipient=user, chat_group=group, kind=NotificationKind.CHAT_MESSAGE
    ).first()


def test_a_member_reading_the_conversation_is_not_told(login_client, bureau, technicien, group):
    client = login_client(technicien)
    client.get(reverse("chat:conversation", args=[group.pk]))
    _send(group, bureau, "Pendant la lecture")
    assert _line(technicien, group) is None
    client.post(reverse("chat:away", args=[group.pk]))  # page cachée
    _send(group, bureau, "Après")
    assert _line(technicien, group).text == "Nouveau message"


def test_presence_ends_after_30_seconds_without_use(bureau, technicien, group):
    membership = group.memberships.get(user=technicien)
    services.seen(membership)
    _send(group, bureau, "Lu à l'écran")
    assert _line(technicien, group) is None
    Membership.objects.filter(pk=membership.pk).update(
        present_until=timezone.now() - timedelta(seconds=1)
    )
    _send(group, bureau, "Page plus utilisée")
    assert _line(technicien, group) is not None


def test_muting_a_group_is_personal_and_unread_still_count(bureau, technicien, technicien_b, group):
    services.set_muted(group.memberships.get(user=technicien), True)
    _send(group, bureau, "Un")
    _send(group, bureau, "Deux")
    assert _line(technicien, group) is None
    assert _line(technicien_b, group).text == "2 nouveaux messages"
    assert unread.total(technicien) == 2
    assert unread.per_group(technicien, [group.pk]) == {group.pk: 2}


def test_the_bell_line_is_read_only_with_the_messages_shown(
    login_client, bureau, technicien, group
):
    _send(group, bureau, "Premier")
    client = login_client(technicien)
    response = client.get(reverse("chat:poll", args=[group.pk]), {"apres": 0, "actif": "1"})
    assert "Premier" in json.loads(response.content)["html"]
    assert _line(technicien, group).read_at is not None
    client.post(reverse("chat:away", args=[group.pk]))
    _send(group, bureau, "Second")
    response = client.get(reverse("chat:poll", args=[group.pk]), {"apres": 0, "actif": "0"})
    assert "Second" in json.loads(response.content)["html"]
    unread_lines = Notification.objects.filter(recipient=technicien, read_at__isnull=True)
    assert unread_lines.count() == 1  # page laissée sans interaction : rien n'est lu
