"""Contraintes des tables des groupes (data-model.md) : chaque ligne fautive est refusée par la
base elle-même, quel que soit le code qui l'écrit."""

import uuid

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.chat.models import Event, Group, Kind, Membership, Message, MessageFile
from tests import factories

pytestmark = pytest.mark.django_db


def refused(**fields):
    """La création est refusée par une contrainte de la base."""
    model = fields.pop("model")
    with pytest.raises(IntegrityError), transaction.atomic():
        model.objects.create(**fields)


def test_an_active_name_is_unique_whatever_the_case(bureau):
    Group.objects.create(name="Chantier Dupont", created_by=bureau)
    refused(model=Group, name="chantier dupont", created_by=bureau)


def test_an_archived_group_frees_its_name(bureau, direction):
    Group.objects.create(
        name="Chantier Dupont",
        created_by=bureau,
        archived_at=timezone.now(),
        archived_by=direction,
    )
    Group.objects.create(name="Chantier Dupont", created_by=bureau)
    assert Group.objects.filter(name="Chantier Dupont").count() == 2


def test_a_group_has_a_name(bureau):
    refused(model=Group, name="", created_by=bureau)


def test_a_person_archives_only_an_archived_group(bureau, direction):
    """Une personne qui archive, toujours avec la date ; la nuit archive sans personne (groupe
    d'une entreprise dont plus aucun accès ne court, lot L7, D-513)."""
    refused(model=Group, name="Sans date", created_by=bureau, archived_by=direction)
    night = Group.objects.create(name="La nuit", created_by=bureau, archived_at=timezone.now())
    assert night.archived_by is None


def test_a_person_is_member_once(bureau, technicien):
    group = factories.chat_group(bureau, technicien)
    refused(model=Membership, group=group, user=technicien)


def test_the_last_message_read_is_never_negative(bureau, technicien):
    group = factories.chat_group(bureau)
    refused(model=Membership, group=group, user=technicien, last_read_id=-1)


def test_a_message_has_a_known_kind(bureau):
    group = factories.chat_group(bureau)
    refused(model=Message, group=group, author=bureau, kind="autre")


def test_only_an_information_line_has_an_event(bureau, technicien):
    group = factories.chat_group(bureau)
    refused(model=Message, group=group, author=bureau, event=Event.ADDED, subject=technicien)
    refused(model=Message, group=group, author=bureau, kind=Kind.EVENT)
    refused(model=Message, group=group, author=bureau, kind=Kind.EVENT, event="inconnu")
    Message.objects.create(
        group=group, author=bureau, kind=Kind.EVENT, event=Event.ADDED, subject=technicien
    )


def test_a_retracted_message_keeps_no_text(bureau):
    group = factories.chat_group(bureau)
    now = timezone.now()
    refused(model=Message, group=group, author=bureau, text="Gardé", retracted_at=now)
    refused(
        model=Message,
        group=group,
        author=bureau,
        kind=Kind.EVENT,
        event=Event.CREATED,
        retracted_at=now,
    )
    Message.objects.create(group=group, author=bureau, text="", retracted_at=now)


def test_a_sending_token_is_used_once_per_author(bureau, technicien):
    group = factories.chat_group(bureau, technicien)
    token = uuid.uuid4()
    Message.objects.create(group=group, author=bureau, text="Premier", token=token)
    refused(model=Message, group=group, author=bureau, text="Doublon", token=token)
    # Le même jeton chez quelqu'un d'autre ne gêne personne.
    Message.objects.create(group=group, author=technicien, text="Autre", token=token)


@pytest.mark.parametrize(
    ("position", "content_type"),
    [(10, "application/pdf"), (0, "image/png"), (0, "text/html")],
)
def test_a_message_file_is_a_pdf_or_a_jpeg_in_ten_places(bureau, position, content_type):
    group = factories.chat_group(bureau)
    message = factories.chat_message(group, bureau)
    refused(
        model=MessageFile,
        message=message,
        file="discussions/2026/fictif.pdf",
        original_name="fictif.pdf",
        content_type=content_type,
        size=10,
        sha256="0" * 64,
        position=position,
    )


def test_two_files_of_a_message_never_share_a_place(bureau):
    group = factories.chat_group(bureau)
    message = factories.chat_message(group, bureau)
    factories.chat_file(message, position=3)
    refused(
        model=MessageFile,
        message=message,
        file="discussions/2026/autre.pdf",
        original_name="autre.pdf",
        content_type="application/pdf",
        size=10,
        sha256="0" * 64,
        position=3,
    )
