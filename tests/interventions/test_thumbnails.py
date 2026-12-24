"""Vignettes des photos (D-147) : faites par le serveur, gardées en cache, servies avec les
droits de la photo elle-même (FR-027, CA-4) ; photos du terrain et photos JPEG jointes par le
bureau (recette R10-13, D-765), rien pour les autres pièces jointes.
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


def test_a_photo_joined_by_the_office_has_one_and_other_files_none(login_client, bureau, planned):
    """Recette R10-13 (D-765) : une photo JPEG jointe par le bureau a sa vignette, quelle que
    soit sa rubrique ; un PDF ou une image d'un autre format garde sa tuile."""
    client = login_client(bureau)
    for name, kind in (("degat.jpg", "document"), ("bon.jpg", "bon")):
        joined = attachments.add_attachment(
            planned, files.image(name, "JPEG", (64, 48)), kind=kind, actor=bureau
        )
        assert _size(_thumb(client, joined).content) == (64, 48), kind
    for upload in (files.image("plan.png"), files.pdf("note.pdf")):
        other = attachments.add_attachment(planned, upload, kind="document", actor=bureau)
        assert _thumb(client, other).status_code == 404, upload.name
    assert client.get(reverse("attachments:thumb", args=[999999])).status_code == 404


def test_the_sheets_show_the_office_photos_as_thumbnails(login_client, bureau, technicien, planned):
    photo = attachments.add_attachment(
        planned, files.image("degat.jpg", "JPEG"), kind="document", actor=bureau, shown=True
    )
    note = attachments.add_attachment(
        planned, files.pdf("note.pdf"), kind="document", actor=bureau, shown=True
    )
    thumb = reverse("attachments:thumb", args=[photo.pk])
    sheet = login_client(technicien).get(reverse("field:detail", args=[planned.number]))
    sheet = sheet.content.decode()
    assert "Documents / Photos (2)</h2>" in sheet
    opened, sheet_icon = (reverse("attachments:serve", args=[a.pk]) for a in (photo, note))
    apart = 'target="_blank" rel="noopener"'  # T2c-3
    assert f'<a class="media-tile media-thumb" href="{opened}" {apart}><img src="{thumb}"' in sheet
    assert (
        f'<a class="media-tile i-file" href="{sheet_icon}" target="_blank"' in sheet
    )  # le PDF garde sa feuille
    office = login_client(bureau).get(reverse("interventions:detail", args=[planned.number]))
    assert f'<img class="photo-row-img" src="{thumb}"' in office.content.decode()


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
    # Photo du bureau gardée telle quelle, jusqu'à 8192 px (R10-13).
    assert _size(photos.thumbnail(_jpeg((8192, 512)))) == (480, 30)


def test_a_large_photo_has_a_thumbnail_only_when_it_is_reduced_while_read():
    """Un JPEG progressif est lu en pleine taille : au-delà de 2048 px, sa tuile garde son texte."""

    def progressive(size):
        buffer = io.BytesIO()
        Image.new("RGB", size, "white").save(buffer, format="JPEG", progressive=True)
        return ContentFile(buffer.getvalue(), name="degat.jpg")

    assert _size(photos.thumbnail(progressive((2048, 64)))) == (480, 15)
    with pytest.raises(photos.ThumbnailError):
        photos.thumbnail(progressive((2049, 64)))


def test_the_thumbnail_of_an_office_photo_is_upright():
    """Gardée telle quelle, la photo du bureau garde l'orientation notée par le téléphone."""
    exif = Image.Exif()
    exif[0x0112] = 6  # prise téléphone tourné : à faire pivoter de 90°
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), "white").save(buffer, format="JPEG", exif=exif)
    assert _size(photos.thumbnail(ContentFile(buffer.getvalue(), name="degat.jpg"))) == (48, 64)


@pytest.mark.parametrize(
    "stored",
    [
        _jpeg((8193, 10)),  # Plus grande qu'un appareil de 48 mégapixels : pas décodée.
        ContentFile(files.image_bytes("PNG"), name="photo.png"),
        ContentFile(b"\xff\xd8\xff pas une photo", name="photo.jpg"),
    ],
    ids=["too-large", "png", "damaged"],
)
def test_thumbnail_refuses_anything_but_a_reduced_jpeg(stored):
    with pytest.raises(photos.ThumbnailError):
        photos.thumbnail(stored)
