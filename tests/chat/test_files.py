"""Fichiers des messages (US2 ; FR-008, FR-009, TM-036) : servis aux seuls membres, avec le type
reconnu à l'envoi, sans cache ni devinette du navigateur ; vignettes des photos gardées sous une
clé propre aux groupes ; documents montrés par leur nom."""

import pytest
from django.core.cache import caches
from django.core.files.storage import default_storage
from django.template.defaultfilters import filesizeformat
from django.urls import reverse

from tests import factories, videos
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
    assert response["Cache-Control"] == "no-store, no-transform"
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


# Vidéos (lot L7, US6 ; FR-027, D-510, D-515, revue R3 et R7) -----------------------------------


def _video(message, name="visite.mp4", content=None, position=0):
    return factories.chat_file(
        message, name=name, content=content or videos.mp4(data=b"\x00" * 4096), position=position
    )


def test_a_video_is_served_whole_with_its_recognised_type(login_client, technicien_b, message):
    item = _video(message, name="Visite fictive.mov", content=videos.mov())
    response = login_client(technicien_b).get(reverse("chat:file", args=[item.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "video/quicktime"
    assert response["Accept-Ranges"] == "bytes"
    assert response["Cache-Control"] == "no-store, no-transform"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Content-Disposition"].startswith("inline")
    assert b"".join(response.streaming_content) == videos.mov()


def test_a_video_is_read_by_ranges_as_the_iphone_asks(login_client, technicien_b, message):
    content = videos.mp4(data=b"\x01" * 4096)
    item = _video(message, content=content)
    client = login_client(technicien_b)
    url = reverse("chat:file", args=[item.pk])
    part = client.get(url, HTTP_RANGE="bytes=0-99")
    assert part.status_code == 206
    assert part["Content-Range"] == f"bytes 0-99/{len(content)}"
    assert b"".join(part.streaming_content) == content[:100]
    beyond = client.get(url, HTTP_RANGE=f"bytes={len(content) + 10}-")
    assert beyond.status_code == 416


def test_the_head_of_a_file_gives_its_headers_without_a_body(login_client, technicien_b, message):
    item = _video(message)
    response = login_client(technicien_b).head(reverse("chat:file", args=[item.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "video/mp4"
    assert int(response["Content-Length"]) == item.size
    # HEAD est servi comme GET puis vidé par le premier middleware (T1, D-152).
    body = b"".join(response.streaming_content) if response.streaming else response.content
    assert body == b""


def test_a_video_has_no_thumbnail(login_client, technicien_b, message):
    item = _video(message)
    assert login_client(technicien_b).get(reverse("chat:thumb", args=[item.pk])).status_code == 404


@pytest.mark.parametrize("method", ["get", "head"])
def test_a_video_is_refused_to_others_and_after_a_retraction(
    login_client, outsider, technicien_b, message, method
):
    item = _video(message)
    url = reverse("chat:file", args=[item.pk])
    assert getattr(login_client(outsider), method)(url).status_code == 403
    message.retracted_at = message.created_at
    message.text = ""
    message.save()
    assert getattr(login_client(technicien_b), method)(url).status_code == 404


def test_the_player_loads_nothing_before_a_tap(login_client, technicien_b, group, message):
    """Rien n'est demandé avant la lecture : la session ne s'allonge pas toute seule (revue R3,
    D-515) ; le nom et la taille ouvrent le fichier."""
    item = _video(message, name="<b>Visite</b>.mp4")
    page = login_client(technicien_b).get(reverse("chat:conversation", args=[group.pk]))
    page = page.content.decode()
    url = reverse("chat:file", args=[item.pk])
    assert (
        f'<video class="chat-video-player" controls preload="none" playsinline src="{url}"' in page
    )
    assert f'<a class="chat-doc i-video" href="{url}" target="_blank" rel="noopener">' in page
    assert "&lt;b&gt;Visite&lt;/b&gt;.mp4" in page
    assert "<b>Visite</b>" not in page
    assert f"Vidéo, {filesizeformat(item.size)}" in page
    assert 'preload="metadata"' not in page and 'preload="auto"' not in page


def test_a_video_brought_by_the_refresh_loads_nothing_either(
    login_client, technicien, technicien_b, group
):
    client = login_client(technicien_b)
    since = factories.chat_message(group, technicien).pk
    _video(factories.chat_message(group, technicien, text=""))
    poll = client.get(
        reverse("chat:poll", args=[group.pk]), {"apres": since, "depuis": since, "actif": "0"}
    ).json()
    assert 'preload="none"' in poll["html"]
    assert "<video" in poll["html"]
