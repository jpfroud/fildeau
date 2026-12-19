"""Archivage, réactivation et « M'ajouter » (US5 ; FR-002a, FR-004, FR-005, D-238).

Un groupe archivé reste lisible par ses membres et refuse tout envoi, retrait et changement ;
la purge de nuit ne touche à aucun groupe ni message.
"""

import io
import uuid

import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.chat import services
from apps.chat.models import Group, Membership, Message, MessageFile
from tests import factories

pytestmark = pytest.mark.django_db


def test_the_direction_archives_from_the_members_page(login_client, direction, group):
    client = login_client(direction)
    page = client.get(reverse("chat:members", args=[group.pk])).content.decode()
    assert reverse("chat:archive", args=[group.pk]) in page
    response = client.post(reverse("chat:archive", args=[group.pk]))
    assert response["Location"] == reverse("chat:all")  # pas membre : retour à tous les groupes
    group.refresh_from_db()
    assert not group.is_active
    assert client.post(reverse("chat:archive", args=[group.pk])).status_code == 400
    page = client.get(reverse("chat:members", args=[group.pk])).content.decode()
    assert reverse("chat:reactivate", args=[group.pk]) in page
    client.post(reverse("chat:reactivate", args=[group.pk]))
    group.refresh_from_db()
    assert group.is_active
    assert client.post(reverse("chat:reactivate", args=[group.pk])).status_code == 400


def test_reactivation_refused_while_the_name_is_taken(login_client, direction, bureau, group):
    services.archive(group, actor=direction)
    services.create_group(actor=bureau, name="secrétariat")
    client = login_client(direction)
    response = client.post(reverse("chat:reactivate", args=[group.pk]), follow=True)
    group.refresh_from_db()
    assert not group.is_active
    assert "Renommez d&#x27;abord le groupe actif." in response.content.decode()


def test_members_and_name_no_longer_change_once_archived(
    login_client, direction, bureau, technicien, outsider, group
):
    services.archive(group, actor=direction)
    client = login_client(bureau)
    url = reverse("chat:members", args=[group.pk])
    page = client.get(url).content.decode()
    assert "Ajouter des membres" not in page and "Renommer le groupe" not in page
    for data in (
        {"action": "rename", "name": "Autre"},
        {"action": "add", "members": outsider.pk},
        {"action": "remove", "user": technicien.pk},
    ):
        assert client.post(url, data).status_code == 409
    group.refresh_from_db()
    assert group.name == "Secrétariat"
    assert group.memberships.count() == 3


def test_the_direction_adds_itself_then_reads(login_client, direction, bureau, group):
    factories.chat_message(group, bureau, text="Message d'avant")
    client = login_client(direction)
    page = client.get(reverse("chat:all")).content.decode()
    assert "M'ajouter" in page
    response = client.post(reverse("chat:join", args=[group.pk]))
    assert response["Location"] == reverse("chat:conversation", args=[group.pk])
    assert Membership.objects.filter(group=group, user=direction).exists()
    page = client.get(reverse("chat:conversation", args=[group.pk])).content.decode()
    assert "Message d&#x27;avant" in page
    assert "Dana D. a rejoint le groupe" in page


def test_joining_an_archived_group_is_refused(login_client, direction, group):
    services.archive(group, actor=direction)
    response = login_client(direction).post(reverse("chat:join", args=[group.pk]))
    assert response["Location"] == reverse("chat:all")
    assert not Membership.objects.filter(group=group, user=direction).exists()


def test_the_nightly_purge_keeps_every_group_and_message(media, direction, technicien, group):
    posted = services.post(group, author=technicien, text="Gardé", token=uuid.uuid4()).message
    factories.chat_file(posted)
    services.archive(group, actor=direction)
    Message.objects.update(created_at=posted.created_at.replace(year=2020))
    before = (Group.objects.count(), Message.objects.count(), MessageFile.objects.count())
    call_command("purge_expired", stdout=io.StringIO())
    assert (Group.objects.count(), Message.objects.count(), MessageFile.objects.count()) == before
    assert (media / posted.files.get().file.name).exists()
