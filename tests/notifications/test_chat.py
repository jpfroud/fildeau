"""Notifications des groupes de discussion (spec 012, US3 ; FR-013 à FR-017, FR-022, D-231,
D-235, research.md R4, R8, R9).

Une seule ligne non lue par personne et par groupe dans la cloche (« 3 nouveaux messages »,
remise en haut), un envoi à l'appareil par message, « Nouveau message » seulement ; le nom du
groupe ne se lit qu'aux membres ; un type inconnu ne casse pas la liste.
"""

import json
import uuid
from datetime import timedelta

import pytest
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.chat import services as chat
from apps.notifications import push, services
from apps.notifications.models import FALLBACK, Kind, Notification, kind_info
from tests import factories
from tests.notifications.test_push import Phone

pytestmark = pytest.mark.django_db


@pytest.fixture
def group(bureau, technicien, technicien_b):
    return factories.chat_group(bureau, technicien, technicien_b, name="Secrétariat")


@pytest.fixture
def outsider(make_user):
    return make_user("technicien.c.test", role="technicien", first_name="Sami", last_name="Évier")


def _send(group, author, text="Bonjour"):
    return chat.post(group, author=author, text=text, token=uuid.uuid4()).message


def _sent(group, author, text="Bonjour"):
    """Message validé : les envois programmés après la validation partent."""
    with TestCase.captureOnCommitCallbacks(execute=True):
        return _send(group, author, text)


def _line(user, group):
    return Notification.objects.get(recipient=user, chat_group=group, kind=Kind.CHAT_MESSAGE)


def test_one_unread_line_per_group_counts_the_messages(bureau, technicien, group):
    _send(group, bureau, "Un")
    first = _line(technicien, group)
    assert (first.count, first.text) == (1, "Nouveau message")
    Notification.objects.filter(pk=first.pk).update(created_at=timezone.now() - timedelta(hours=1))
    _send(group, bureau, "Deux")
    _send(group, bureau, "Trois")
    line = _line(technicien, group)
    assert line.pk == first.pk
    assert (line.count, line.text) == (3, "3 nouveaux messages")
    assert line.created_at > timezone.now() - timedelta(minutes=1)  # remise en haut
    assert services.unread_count(technicien) == 1


def test_once_read_a_new_line_starts(bureau, technicien, group):
    _send(group, bureau, "Un")
    services.mark_chat_read(group, technicien)
    _send(group, bureau, "Deux")
    lines = Notification.objects.filter(recipient=technicien, chat_group=group).order_by("pk")
    assert [(note.count, note.read_at is None) for note in lines] == [(1, False), (1, True)]


def test_the_device_gets_one_alert_per_message_without_any_content(
    push_service, bureau, technicien, group
):
    phone = Phone(technicien)
    _sent(group, bureau, "Texte du message")
    _sent(group, bureau, "Encore")
    line = _line(technicien, group)
    assert [phone.read(call) for call in push_service.calls] == [
        {
            "body": "Nouveau message",
            "url": reverse("notifications:open", args=[line.pk]),
            "tag": f"fildeau-{line.pk}-{count}",
        }
        for count in (1, 2)
    ]


def test_an_added_member_is_told(push_service, bureau, outsider, group):
    phone = Phone(outsider)
    with TestCase.captureOnCommitCallbacks(execute=True):
        chat.add_members(group, actor=bureau, users=[outsider])
    note = Notification.objects.get(recipient=outsider)
    assert (note.kind, note.text, note.chat_group_id) == (
        Kind.CHAT_ADDED,
        "Ajout à un groupe",
        group.pk,
    )
    assert phone.read(push_service.calls[0])["body"] == "Ajout à un groupe"
    assert phone.read(push_service.calls[0])["tag"] == f"fildeau-{note.pk}"


def test_opening_the_line_opens_the_conversation_for_a_member_only(
    login_client, bureau, technicien, group
):
    _send(group, bureau)
    line = _line(technicien, group)
    client = login_client(technicien)
    response = client.get(reverse("notifications:open", args=[line.pk]))
    assert response["Location"] == reverse("chat:conversation", args=[group.pk])
    page = client.get(reverse("notifications:list")).content.decode()
    assert "Secrétariat" in page
    chat.remove_member(group, actor=bureau, user=technicien)
    page = client.get(reverse("notifications:list")).content.decode()
    assert "Secrétariat" not in page and "Nouveau message" in page
    response = client.get(reverse("notifications:open", args=[line.pk]))
    assert response.status_code == 200
    assert "Secrétariat" not in response.content.decode()
    assert "plus accessible" in response.content.decode()


def test_reading_the_group_reads_its_lines_only(bureau, technicien, outsider, group):
    other = factories.chat_group(bureau, technicien, name="Autre")
    chat.add_members(group, actor=bureau, users=[outsider])
    _send(group, bureau)
    _send(other, bureau)
    assert services.mark_chat_read(group, technicien) == 1
    assert services.mark_chat_read(group, outsider) == 2  # l'ajout et le message
    assert _line(technicien, other).read_at is None


def test_an_unknown_kind_shows_without_link(technicien):
    """Retour arrière vers une version qui ne connaît pas un type plus récent (R8)."""
    note = Notification(recipient=technicien, kind="type_futur", text="Texte futur")
    assert kind_info("type_futur") == FALLBACK
    assert note.info.bell == "Notification"
    assert services.link(technicien, note, visible=set(), received=set()) == ""
    assert push.push_text("type_futur", "") == "Notification"
    (row,) = services.rows(technicien, [note])
    assert (row.url, row.title) == ("", "")


def test_old_chat_lines_are_purged_like_the_others(bureau, technicien, group):
    _send(group, bureau)
    Notification.objects.update(created_at=timezone.now() - timedelta(days=91))
    services.purge()
    assert not Notification.objects.exists()
    group.refresh_from_db()
    assert group.messages.count() == 1


def test_the_list_reads_group_names_in_one_query(login_client, bureau, technicien):
    client = login_client(technicien)

    def queries() -> int:
        client.get(reverse("notifications:list"))
        with CaptureQueriesContext(connection) as captured:
            response = client.get(reverse("notifications:list"))
        assert response.status_code == 200
        return len(captured)

    first = factories.chat_group(bureau, technicien, name="Groupe 1")
    _send(first, bureau)
    small = queries()
    for index in range(2, 12):
        _send(factories.chat_group(bureau, technicien, name=f"Groupe {index}"), bureau)
    assert queries() == small


def test_bell_and_group_badge_are_read_once(
    django_assert_num_queries, direction, bureau, technicien, group
):
    """Les deux pastilles de chaque page : une seule lecture (budget des écrans, D-042)."""
    archived = factories.chat_group(bureau, technicien, name="Ancien")
    _send(group, bureau)
    _send(group, bureau)
    _send(archived, bureau)
    chat.archive(archived, actor=direction)
    with django_assert_num_queries(1):
        assert services.shell_counts(technicien) == (2, 2)  # deux lignes ; l'archivé ne compte pas


def test_the_bell_counts_group_lines(login_client, bureau, technicien, group):
    _send(group, bureau)
    _send(group, bureau)
    response = login_client(technicien).get(reverse("notifications:bell"))
    assert json.loads(response.content)["unread"] == 1
