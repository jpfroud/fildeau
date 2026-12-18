"""Vignettes des photos du terrain (D-147) : faites par le serveur, gardées en cache, servies
avec les droits de la photo elle-même (FR-027, CA-4) ; rien pour les autres pièces jointes.
"""

import io
import uuid
from datetime import date

import pytest
from django.core.cache import caches
from django.core.files.base import ContentFile
from django.urls import reverse
from PIL import Image

from apps.interventions import attachments, fieldwork, photos
from tests import factories, files

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture(autouse=True)
def empty_cache():
    caches["vignettes"].clear()
    yield
    caches["vignettes"].clear()


@pytest.fixture
def planned(bureau, technicien):
    return factories.planned(bureau, [technicien], MONDAY)


def _photo(intervention, actor, size=(3000, 2000)):
    """Photo du terrain, réduite comme à l'envoi (JPEG de 2048 px au plus)."""
    reduced = photos.reduce(files.image("evier.jpg", "JPEG", size))
    return fieldwork.add_photos(intervention, [reduced], actor=actor, token=uuid.uuid4()).added[0]


def _thumb(client, attachment):
    return client.get(reverse("attachments:thumb", args=[attachment.pk]))


def _size(content: bytes):
    with Image.open(io.BytesIO(content)) as image:
        assert image.format == "JPEG"
        return image.size


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_office_gets_a_small_jpeg_with_safe_headers(
    login_client, request, technicien, planned, role
):
    photo = _photo(planned, technicien)
    response = _thumb(login_client(request.getfixturevalue(role)), photo)
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert response["Cache-Control"] == "no-store"
    assert response["X-Content-Type-Options"] == "nosniff"
    width, height = _size(response.content)
    assert max(width, height) == photos.THUMB_SIDE
    assert width > height  # Proportions gardées, jamais agrandie.
    assert len(response.content) < photo.size


def test_the_assigned_worker_gets_it_and_no_one_else(
    login_client, client, make_user, technicien, technicien_b, planned
):
    photo = _photo(planned, technicien)
    assert _thumb(login_client(technicien), photo).status_code == 200
    assert _thumb(login_client(technicien_b), photo).status_code == 404
    no_field = make_user("tech.bureau", role="technicien", is_field_worker=False)
    assert _thumb(login_client(no_field), photo).status_code == 403
    response = _thumb(client, photo)
    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login"))


def test_a_photo_hidden_from_the_field_is_not_found_for_the_worker(
    login_client, bureau, technicien, planned
):
    photo = _photo(planned, technicien)
    attachments.set_visibility(photo, False, actor=bureau)
    assert _thumb(login_client(technicien), photo).status_code == 404
    assert _thumb(login_client(bureau), photo).status_code == 200


def test_a_removed_photo_has_no_thumbnail(login_client, bureau, technicien, planned):
    photo = _photo(planned, technicien)
    assert _thumb(login_client(bureau), photo).status_code == 200  # Déjà en cache.
    fieldwork.remove_photo(planned, photo.pk, actor=technicien)
    for user in (bureau, technicien):
        assert _thumb(login_client(user), photo).status_code == 404


def test_other_files_and_unknown_ones_have_no_thumbnail(login_client, bureau, planned):
    client = login_client(bureau)
    for name, kind in (("plan.jpg", "document"), ("bon.jpg", "bon")):
        other = attachments.add_attachment(
            planned, files.image(name, "JPEG"), kind=kind, actor=bureau
        )
        assert _thumb(client, other).status_code == 404, kind
    assert client.get(reverse("attachments:thumb", args=[999999])).status_code == 404


def test_a_missing_or_damaged_file_is_not_found(login_client, bureau, technicien, planned):
    client = login_client(bureau)
    missing, damaged = _photo(planned, technicien), _photo(planned, technicien)
    missing.file.storage.delete(missing.file.name)
    with damaged.file.storage.open(damaged.file.name, "wb") as handle:
        handle.write(b"\xff\xd8\xff pas une photo")
    assert _thumb(client, missing).status_code == 404
    assert _thumb(client, damaged).status_code == 404


def test_the_thumbnail_is_made_once_then_served_from_the_cache(
    login_client, technicien, planned, monkeypatch
):
    photo = _photo(planned, technicien)
    made = []
    thumbnail = photos.thumbnail
    monkeypatch.setattr(photos, "thumbnail", lambda stored: made.append(1) or thumbnail(stored))
    client = login_client(technicien)
    first, second = _thumb(client, photo), _thumb(client, photo)
    assert first.status_code == second.status_code == 200
    assert first.content == second.content
    assert made == [1]


def _jpeg(size) -> ContentFile:
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, format="JPEG")
    return ContentFile(buffer.getvalue(), name="photo.jpg")


def test_thumbnail_reduces_a_stored_photo():
    assert _size(photos.thumbnail(_jpeg((2048, 1536)))) == (480, 360)
    # Plus petite que la vignette : gardée telle quelle.
    assert _size(photos.thumbnail(_jpeg((300, 200)))) == (300, 200)


@pytest.mark.parametrize(
    "stored",
    [
        _jpeg((2049, 100)),  # Jamais une photo réduite à l'envoi : pas décodée.
        ContentFile(files.image_bytes("PNG"), name="photo.png"),
        ContentFile(b"\xff\xd8\xff pas une photo", name="photo.jpg"),
    ],
    ids=["too-large", "png", "damaged"],
)
def test_thumbnail_refuses_anything_but_a_reduced_jpeg(stored):
    with pytest.raises(photos.ThumbnailError):
        photos.thumbnail(stored)
