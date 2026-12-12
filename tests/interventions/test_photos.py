"""Photos du terrain : réduites, tournées, sans métadonnées, retirées par leur auteur (T130).

US4-7, FR-026, CA-2, D-026, D-038. Images fictives produites par Pillow.
"""

import hashlib
import io
import uuid
from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from PIL import Image, ImageFile, ImageOps

from apps.core.models import AuditEntry
from apps.interventions import attachments, fieldwork, photos
from apps.interventions.models import Attachment, AttachmentKind
from tests import factories, files

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
GPS_IFD = 0x8825
ORIENTATION = 0x0112
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 64


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def planned(bureau, technicien, technicien_b):
    return factories.planned(bureau, [technicien, technicien_b], MONDAY)


def _jpeg(size=(64, 48), *, exif=None, color="white", name="photo.jpg"):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG", exif=exif or Image.Exif())
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def _opened(reduced):
    return Image.open(io.BytesIO(reduced.content))


def _truncated() -> SimpleUploadedFile:
    """JPEG coupé au milieu de l'image : les en-têtes sont lisibles, pas les points."""
    buffer = io.BytesIO()
    Image.effect_noise((400, 300), 64).convert("RGB").save(buffer, format="JPEG")
    data = buffer.getvalue()
    return SimpleUploadedFile("abime.jpg", data[: len(data) // 2])


def test_a_large_photo_is_reduced_to_2048_pixels():
    reduced = photos.reduce(_jpeg((3000, 2000), name="IMG_0001.JPG"))
    with _opened(reduced) as image:
        assert image.format == "JPEG"
        assert image.size == (2048, 1365)
    assert reduced.checked.content_type == "image/jpeg"
    assert reduced.checked.original_name == "IMG_0001.jpg"
    assert reduced.checked.size == len(reduced.content)
    assert reduced.checked.sha256 == hashlib.sha256(reduced.content).hexdigest()


def test_a_small_photo_keeps_its_size():
    with _opened(photos.reduce(_jpeg((640, 480)))) as image:
        assert image.size == (640, 480)


def test_the_photo_is_turned_upright_and_loses_its_metadata():
    exif = Image.Exif()
    exif[ORIENTATION] = 6  # prise téléphone tourné : à faire pivoter de 90°
    exif.get_ifd(GPS_IFD)[2] = (46.0, 31.0, 0.0)  # latitude fictive
    source = _jpeg((300, 200), exif=exif)
    with Image.open(source) as original:
        assert original.getexif().get_ifd(GPS_IFD)  # la position est bien dans l'original
    source.seek(0)
    reduced = photos.reduce(source)
    with _opened(reduced) as image:
        assert image.size == (200, 300)
        kept = image.getexif()
        assert ORIENTATION not in kept
        assert not kept.get_ifd(GPS_IFD)


def test_the_photo_is_reduced_before_it_is_turned(monkeypatch):
    """Tourner l'image réduite, pas l'image entière : pas de copie de plusieurs centaines de Mo
    pour un grand PNG ou WebP (revue de la PR 11). Le cadre est carré : même résultat."""
    seen = []
    transpose = ImageOps.exif_transpose

    def spy(image, **options):
        seen.append(image.size)
        return transpose(image, **options)

    monkeypatch.setattr(photos.ImageOps, "exif_transpose", spy)
    with _opened(photos.reduce(files.image("grand.png", "PNG", (3000, 2000)))) as image:
        assert image.size == (2048, 1365)
    assert seen == [(2048, 1365)]


def test_a_png_or_webp_too_large_to_decode_whole_is_refused(monkeypatch):
    """PNG et WebP se décodent en entier : plafond de points plus bas que pour le JPEG, décodé
    directement à taille réduite (revue de la PR 11)."""
    monkeypatch.setattr(photos, "MAX_FULL_DECODE_PIXELS", 30 * 20 - 1)
    with pytest.raises(ValidationError, match="« plan.png » est trop grande"):
        photos.reduce(files.image("plan.png", "PNG", (30, 20)))
    with pytest.raises(ValidationError, match="« vue.webp » est trop grande"):
        photos.reduce(files.image("vue.webp", "WEBP", (30, 20)))
    assert photos.reduce(files.image("petit.png", "PNG", (20, 10))).content
    # Depuis la revue de L6 (M1), le même plafond vaut pour un JPEG que draft() ne réduit pas.
    with pytest.raises(ValidationError, match="« photo.jpg » est trop grande"):
        photos.reduce(_jpeg((30, 20)))


class Decoding(Exception):
    """Levée à la place du décodage : la photo est allée jusque-là."""


@pytest.fixture
def no_decoding(monkeypatch):
    """Tout décodage échoue : un refus doit venir de l'en-tête seul (revue de L6, M1)."""

    def load(image):
        raise AssertionError("une image a été décodée")

    monkeypatch.setattr(ImageFile.ImageFile, "load", load)


@pytest.fixture
def decoding_reached(monkeypatch):
    def load(image):
        raise Decoding

    monkeypatch.setattr(ImageFile.ImageFile, "load", load)


def _crafted(width, height, **options):
    return SimpleUploadedFile("photo.jpg", files.jpeg_header(width, height, **options))


@pytest.mark.parametrize(
    ("width", "height", "options", "expected"),
    [
        # Très allongée (89 Mpx) : draft() ne la réduirait pas, décodée en entier (1 Go).
        (43_690, 2_047, {}, "trop grande"),
        # Progressive de plus de 24 Mpx : ses coefficients restent en pleine taille.
        (6_000, 5_000, {"progressive": True}, "trop grande"),
        # CMJN, même petite.
        (640, 480, {"mode": "CMYK"}, "CMJN"),
        # Plus de 50 Mpx.
        (10_000, 6_000, {}, "trop grande"),
    ],
)
def test_a_crafted_jpeg_is_refused_before_any_decoding(
    no_decoding, width, height, options, expected
):
    uploaded = _crafted(width, height, **options)
    assert uploaded.size < 2_000  # quelques centaines d'octets, aucun gros fichier
    with pytest.raises(ValidationError, match=expected):
        photos.check(uploaded)
    with pytest.raises(ValidationError, match=expected):
        photos.reduce(uploaded)


def test_a_jpeg_that_draft_cannot_reduce_is_refused_before_decoding(no_decoding):
    """48 Mpx en bande de 2000 points : admise par l'en-tête, mais draft() ne la réduit pas ;
    plus de 40 Mpx à décoder en entier : refusée avant."""
    uploaded = _crafted(24_000, 2_000)
    assert photos.check(uploaded).content_type == "image/jpeg"
    with pytest.raises(ValidationError, match="trop grande"):
        photos.reduce(uploaded)


@pytest.mark.parametrize(
    ("width", "height", "options"),
    [
        (8_064, 6_048, {}),  # 48 Mpx : décodée à moitié taille par draft()
        (4_000, 3_000, {"progressive": True}),  # 12 Mpx progressive, comme un téléphone
        (4_000, 3_000, {"mode": "L"}),  # noir et blanc
    ],
)
def test_ordinary_photos_go_on_to_decoding(decoding_reached, width, height, options):
    uploaded = _crafted(width, height, **options)
    assert photos.check(uploaded).content_type == "image/jpeg"
    with pytest.raises(Decoding):
        photos.reduce(uploaded)


def test_a_small_progressive_photo_is_reduced():
    buffer = io.BytesIO()
    Image.new("RGB", (640, 480), "white").save(buffer, format="JPEG", progressive=True)
    uploaded = SimpleUploadedFile("IMG_0004.jpg", buffer.getvalue())
    with _opened(photos.reduce(uploaded)) as image:
        assert image.size == (640, 480)


def test_one_photo_is_decoded_at_a_time_per_process(monkeypatch):
    held = []

    def load(image):
        free = photos.DECODING.acquire(blocking=False)
        if free:
            photos.DECODING.release()
        held.append(not free)
        raise Decoding

    monkeypatch.setattr(ImageFile.ImageFile, "load", load)
    with pytest.raises(Decoding):
        photos.reduce(_jpeg((3000, 2000)))
    assert held == [True]
    # Libéré après l'erreur : la photo suivante se décode.
    assert photos.DECODING.acquire(blocking=False)
    photos.DECODING.release()


def test_png_and_webp_become_jpeg_on_white():
    buffer = io.BytesIO()
    Image.new("RGBA", (20, 10), (0, 0, 0, 0)).save(buffer, format="PNG")
    transparent = SimpleUploadedFile("capture.png", buffer.getvalue(), content_type="image/png")
    reduced = photos.reduce(transparent)
    assert reduced.checked.original_name == "capture.jpg"
    with _opened(reduced) as image:
        assert image.mode == "RGB"
        assert image.getpixel((5, 5)) == (255, 255, 255)
    webp = photos.reduce(files.image("vue.webp", "WEBP", (30, 20)))
    assert webp.checked.original_name == "vue.jpg"


@pytest.mark.parametrize(
    ("uploaded", "expected"),
    [
        (SimpleUploadedFile("IMG_0002.HEIC", HEIC), "HEIC"),
        (files.pdf("bon.pdf"), "n'est pas une image"),
        (files.image("anim.gif", "GIF"), "n'est pas une image"),
        (_truncated(), "abîmée"),
    ],
)
def test_unreadable_photos_are_refused_with_a_clear_message(uploaded, expected):
    with pytest.raises(ValidationError, match=expected):
        photos.reduce(uploaded)


def test_heic_message_says_what_to_do():
    with pytest.raises(ValidationError) as refused:
        photos.reduce(SimpleUploadedFile("IMG_0003.heic", HEIC))
    message = refused.value.messages[0]
    assert "IMG_0003.heic" in message
    assert "Le plus compatible" in message


def test_a_photo_over_20_megabytes_is_refused():
    big = SimpleUploadedFile("lourde.jpg", files.image_bytes("JPEG") + b"\0" * 21 * 1024 * 1024)
    with pytest.raises(ValidationError, match="20 Mo"):
        photos.reduce(big)


def _add(intervention, actor, *uploads):
    reduced = [photos.reduce(uploaded) for uploaded in uploads]
    return fieldwork.add_photos(intervention, reduced, actor=actor, token=uuid.uuid4()).added


def test_photos_are_stored_reduced_and_visible_to_the_field(planned, technicien, media):
    first, second = _add(planned, technicien, _jpeg((3000, 2000)), _jpeg(name="evier.jpg"))
    assert [a.kind for a in (first, second)] == [AttachmentKind.PHOTO] * 2
    assert all(a.visible_to_field and a.uploaded_by == technicien for a in (first, second))
    assert first.content_type == "image/jpeg"
    assert first.file.name.startswith("pieces-jointes/") and first.file.name.endswith(".jpg")
    stored = default_storage.open(first.file.name).read()
    assert hashlib.sha256(stored).hexdigest() == first.sha256
    with Image.open(io.BytesIO(stored)) as image:
        assert max(image.size) == 2048
    added = AuditEntry.objects.filter(action="attachment.add", object_id=str(planned.pk)).order_by(
        "pk"
    )
    assert [entry.new_value for entry in added] == ["photo.jpg", "evier.jpg"]
    # Le collègue affecté les voit ; le bureau aussi.
    assert set(attachments.attachments_visible_to(technicien)) == {first, second}


def test_only_the_author_removes_a_photo(
    planned, bureau, technicien, technicien_b, media, django_capture_on_commit_callbacks
):
    (photo,) = _add(planned, technicien, _jpeg())
    document = attachments.add_attachment(
        planned, files.image("plan.png"), kind=AttachmentKind.DOCUMENT, actor=bureau
    )
    with pytest.raises(Http404):
        fieldwork.remove_photo(planned, photo.pk, actor=technicien_b)
    with pytest.raises(Http404):
        fieldwork.remove_photo(planned, document.pk, actor=technicien)
    with django_capture_on_commit_callbacks(execute=True):
        assert fieldwork.remove_photo(planned, photo.pk, actor=technicien)
    photo.refresh_from_db()
    assert photo.removed_by == technicien
    assert not default_storage.exists(photo.file.name)
    assert Attachment.objects.filter(pk=photo.pk).exists()


def test_a_photo_hidden_by_the_office_is_not_removed_by_its_author(
    planned, bureau, technicien, media
):
    """Masquée par le bureau (D-020), elle n'existe plus pour le terrain (revue de la PR 11)."""
    (photo,) = _add(planned, technicien, _jpeg())
    attachments.set_visibility(photo, False, actor=bureau)
    with pytest.raises(Http404):
        fieldwork.remove_photo(planned, photo.pk, actor=technicien)
    photo.refresh_from_db()
    assert not photo.is_removed
    assert default_storage.exists(photo.file.name)


def test_nothing_is_left_on_disk_when_saving_fails(planned, technicien, media, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("panne simulée")

    monkeypatch.setattr(fieldwork, "_store_token", broken)
    with pytest.raises(RuntimeError):
        _add(planned, technicien, _jpeg(), _jpeg(name="deux.jpg"))
    assert files.stored_files(media) == []
    assert not Attachment.objects.exists()
