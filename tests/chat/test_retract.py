"""Retrait d'un message par son auteur (US4 ; FR-012, TM-036, TM-038) : « Message retiré » pour
tous, texte et fichiers effacés (stockage compris, une fois la transaction validée), journal
sans le contenu ; l'auteur seul, groupe actif seulement."""

import json

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from apps.chat import services
from apps.chat.models import Message, MessageFile
from apps.core.models import AuditEntry
from tests import factories
from tests.files import image_bytes

pytestmark = pytest.mark.django_db
JSON = {"HTTP_ACCEPT": "application/json"}


@pytest.fixture
def with_files(group, technicien):
    message = factories.chat_message(group, technicien, text="Plan et photo")
    factories.chat_file(message, name="plan.pdf")
    factories.chat_file(message, name="photo.jpg", content=image_bytes("JPEG"), position=1)
    return message


def _url(group, message) -> str:
    return reverse("chat:retract", args=[group.pk, message.pk])


def test_the_author_retracts_text_and_files(
    django_capture_on_commit_callbacks, media, login_client, technicien, group, with_files
):
    names = list(with_files.files.values_list("file", flat=True))
    assert all((media / name).exists() for name in names)
    with django_capture_on_commit_callbacks(execute=True):
        response = login_client(technicien).post(_url(group, with_files), **JSON)
    assert response.status_code == 200
    assert json.loads(response.content) == {"retracted": with_files.pk}
    with_files.refresh_from_db()
    assert with_files.text == "" and with_files.retracted_at is not None
    assert not MessageFile.objects.exists()
    assert not any((media / name).exists() for name in names)
    entry = AuditEntry.objects.get(action="chat.retract")
    assert (entry.object_id, entry.field, entry.new_value) == (
        str(group.pk),
        "message",
        str(with_files.pk),
    )


def test_files_stay_if_the_retract_fails(media, technicien, group, with_files, monkeypatch):
    names = list(with_files.files.values_list("file", flat=True))

    def broken(*args, **kwargs):
        raise RuntimeError("journal indisponible")

    monkeypatch.setattr(services, "_journal", broken)
    with pytest.raises(RuntimeError):
        services.retract(group, with_files.pk, actor=technicien)
    assert MessageFile.objects.count() == 2
    assert all((media / name).exists() for name in names)


def test_only_the_author_retracts(login_client, technicien_b, bureau, group, with_files):
    assert login_client(technicien_b).post(_url(group, with_files)).status_code == 403
    with pytest.raises(PermissionDenied):
        services.retract(group, with_files.pk, actor=bureau)
    assert Message.objects.get(pk=with_files.pk).text == "Plan et photo"


def test_a_message_of_another_group_or_a_line_is_404(login_client, bureau, technicien, group):
    other = factories.chat_group(bureau, technicien, name="Autre")
    elsewhere = factories.chat_message(other, technicien, text="Ailleurs")
    line = factories.chat_message(group, technicien, text="", kind="event", event="created")
    client = login_client(technicien)
    assert client.post(_url(group, elsewhere)).status_code == 404
    assert client.post(_url(group, line)).status_code == 404
    assert Message.objects.get(pk=elsewhere.pk).text == "Ailleurs"


def test_retracting_twice_changes_nothing(technicien, group, with_files):
    assert services.retract(group, with_files.pk, actor=technicien) is True
    assert services.retract(group, with_files.pk, actor=technicien) is False
    assert AuditEntry.objects.filter(action="chat.retract").count() == 1


def test_without_script_the_page_comes_back(login_client, technicien, group, with_files):
    response = login_client(technicien).post(_url(group, with_files))
    assert response.status_code == 302
    assert response["Location"] == reverse("chat:conversation", args=[group.pk])


def test_a_retracted_message_has_no_file_to_open(
    login_client, technicien, bureau, group, with_files
):
    item = with_files.files.get(position=1)
    services.retract(group, with_files.pk, actor=technicien)
    client = login_client(bureau)
    assert client.get(reverse("chat:file", args=[item.pk])).status_code == 404
    assert client.get(reverse("chat:thumb", args=[item.pk])).status_code == 404


def test_an_archived_group_keeps_its_messages(
    login_client, direction, technicien, group, with_files
):
    services.archive(group, actor=direction)
    client = login_client(technicien)
    response = client.post(_url(group, with_files), **JSON)
    assert response.status_code == 409
    assert json.loads(response.content) == {"errors": [services.ARCHIVED], "writable": False}
    assert client.post(_url(group, with_files)).status_code == 302
    assert Message.objects.get(pk=with_files.pk).text == "Plan et photo"
    assert MessageFile.objects.count() == 2
