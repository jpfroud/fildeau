"""Fichiers des messages (US2 ; FR-008, FR-009, TM-036) : servis aux seuls membres, avec le type
reconnu à l'envoi, sans cache ni devinette du navigateur ; vignettes des photos gardées sous une
clé propre aux groupes ; documents montrés par leur nom."""

import pytest
from django.core.cache import caches
from django.core.files.storage import default_storage
from django.urls import reverse

from tests import factories
from tests.files import image_bytes

pytestmark = pytest.mark.django_db


@pytest.fixture
def message(group, technicien):
    return factories.chat_message(group, technicien, text="")


def test_a_document_is_served_as_it_was_recognised(login_client, technicien_b, message):
    item = factories.chat_file(message, name="Devis fictif.pdf")
    response = login_client(technicien_b).get(reverse("chat:file", args=[item.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response["Cache-Control"] == "no-store"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert 'filename="Devis fictif.pdf"' in response["Content-Disposition"]
    assert b"".join(response.streaming_content) == factories.FICTITIOUS_PDF


def test_a_photo_has_a_thumbnail_kept_under_its_own_key(login_client, technicien_b, message):
    item = factories.chat_file(message, name="photo.jpg", content=image_bytes("JPEG", (900, 600)))
    client = login_client(technicien_b)
    response = client.get(reverse("chat:thumb", args=[item.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert response["Cache-Control"] == "no-store"
    assert caches["vignettes"].get(f"vignette-chat:{item.pk}:{item.sha256}") == response.content


def test_a_document_has_no_thumbnail(login_client, technicien_b, message):
    item = factories.chat_file(message, name="plan.pdf")
    assert login_client(technicien_b).get(reverse("chat:thumb", args=[item.pk])).status_code == 404


def test_an_unreadable_photo_or_a_missing_file_is_404(login_client, technicien_b, message):
    broken = factories.chat_file(message, name="photo.jpg", content=b"pas une image")
    missing = factories.chat_file(message, name="plan.pdf", position=1)
    default_storage.delete(missing.file.name)
    client = login_client(technicien_b)
    assert client.get(reverse("chat:thumb", args=[broken.pk])).status_code == 404
    assert client.get(reverse("chat:file", args=[missing.pk])).status_code == 404


def test_the_conversation_shows_thumbnails_and_document_names(
    login_client, technicien_b, group, message
):
    photo = factories.chat_file(message, name="photo.jpg", content=image_bytes("JPEG"))
    document = factories.chat_file(message, name="<b>Devis</b>.pdf", position=1)
    page = login_client(technicien_b).get(reverse("chat:conversation", args=[group.pk]))
    page = page.content.decode()
    assert f'<img src="{reverse("chat:thumb", args=[photo.pk])}" alt="Photo 1' in page
    assert reverse("chat:file", args=[document.pk]) in page
    assert "&lt;b&gt;Devis&lt;/b&gt;.pdf" in page
    assert "<b>Devis</b>" not in page
