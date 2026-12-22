"""Photos du terrain : réduites, tournées, sans métadonnées, retirées par leur auteur (T130).

US4-7, FR-026, CA-2, D-026, D-038. Images fictives produites par Pillow.
"""

import fcntl
import hashlib
import io
import struct
import time
import uuid
from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from PIL import Image, ImageFile, ImageOps, WebPImagePlugin

from apps.core import decoding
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
    upright = photos._upright

    def spy(image):
        seen.append(image.size)
        return upright(image)

    monkeypatch.setattr(photos, "_upright", spy)
    with _opened(photos.reduce(files.image("grand.png", "PNG", (3000, 2000)))) as image:
        assert image.size == (2048, 1365)
    assert seen == [(2048, 1365)]


@pytest.mark.parametrize("orientation", [None, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9])
def test_each_orientation_is_turned_like_pillow(orientation):
    """Le redressement propre à Fildeau (D-552) donne la même image que celui de Pillow."""
    image = Image.effect_noise((40, 30), 64).convert("RGB")
    if orientation is not None:
        image.getexif()[ORIENTATION] = orientation
    ours, pillow = photos._upright(image), ImageOps.exif_transpose(image)
    assert ours.size == pillow.size
    assert ours.tobytes() == pillow.tobytes()


def test_unusual_camera_information_does_not_prevent_a_readable_photo():
    """D-552 : une photo lisible est gardée, même si l'appareil a noté le reste à sa façon (ici
    le nom du logiciel sous la forme d'une fraction)."""
    entries = struct.pack("<HHII", ORIENTATION, 3, 1, 6) + struct.pack("<HHII", 0x0131, 5, 1, 38)
    exif = b"Exif\0\0II*\0" + struct.pack("<IH", 8, 2) + entries + struct.pack("<III", 0, 1, 2)
    with _opened(photos.reduce(_jpeg((300, 200), exif=exif))) as image:
        assert image.size == (200, 300)
        assert not image.getexif()


def test_a_png_or_webp_too_large_to_decode_whole_is_refused(monkeypatch):
    """PNG et WebP se décodent en entier : plafond de points propre à chaque format, plus bas
    que pour le JPEG, décodé directement à taille réduite (revues de la PR 11 et de la PR 14)."""
    monkeypatch.setattr(photos, "MAX_PNG_PIXELS", 30 * 20 - 1)
    monkeypatch.setattr(photos, "MAX_WEBP_PIXELS", 30 * 20 - 1)
    with pytest.raises(ValidationError, match="« plan.png » est trop grande"):
        photos.reduce(files.image("plan.png", "PNG", (30, 20)))
    with pytest.raises(ValidationError, match="« vue.webp » est trop grande"):
        photos.reduce(files.image("vue.webp", "WEBP", (30, 20)))
    assert photos.reduce(files.image("petit.png", "PNG", (20, 10))).content
    # Depuis la revue de L6 (M1), un plafond vaut aussi pour un JPEG que draft() ne réduit pas.
    monkeypatch.setattr(photos, "MAX_FULL_DECODE_PIXELS", 30 * 20 - 1)
    with pytest.raises(ValidationError, match="« photo.jpg » est trop grande"):
        photos.reduce(_jpeg((30, 20)))


class Decoding(Exception):
    """Levée à la place du décodage : la photo est allée jusque-là."""


def _replace_decoding(monkeypatch, load):
    # Le WebP décode dans son propre load(), avant celui d'ImageFile (revue de la PR 14).
    monkeypatch.setattr(ImageFile.ImageFile, "load", load)
    monkeypatch.setattr(WebPImagePlugin.WebPImageFile, "load", load)


@pytest.fixture
def no_decoding(monkeypatch):
    """Tout décodage échoue : un refus doit venir de l'en-tête seul (revue de L6, M1)."""

    def load(image):
        raise AssertionError("une image a été décodée")

    _replace_decoding(monkeypatch, load)


@pytest.fixture
def decoding_reached(monkeypatch):
    def load(image):
        raise Decoding

    _replace_decoding(monkeypatch, load)


def _crafted(width, height, **options):
    return SimpleUploadedFile("photo.jpg", files.jpeg_header(width, height, **options))


@pytest.mark.parametrize(
    ("width", "height", "options", "expected"),
    [
        # Très allongée (89 Mpx) : draft() ne la réduirait pas, décodée en entier (1 Go).
        (43_690, 2_047, {}, "trop grande"),
        # Progressive de plus de 24 Mpx : ses coefficients restent en pleine taille.
        (6_000, 5_000, {"progressive": True}, "trop grande"),
        # Non entrelacée (premier balayage d'une seule composante) : de même ; + 384 Mo et
        # + 335 Mo mesurés (revue de la PR 14).
        (13_000, 3_076, {"interleaved": False}, "trop grande"),
        (8_192, 6_100, {"interleaved": False}, "trop grande"),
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


@pytest.mark.parametrize(
    ("name", "data"),
    [
        # Quelques dizaines d'octets, + 682 Mo au décodage (revue de la PR 14).
        pytest.param("vue.webp", files.webp_announcing(6_324, 6_324, alpha=True), id="webp-40"),
        pytest.param("vue.webp", files.webp_announcing(3_163, 3_163), id="webp-10,004"),
        # PNG avec transparence (+ 373 Mo à 40 Mpx) : 10 Mpx au plus.
        pytest.param("plan.png", files.png_announcing(6_324, 6_324, mode="RGBA"), id="rgba-40"),
        pytest.param("plan.png", files.png_announcing(3_163, 3_163, mode="RGBA"), id="rgba-10"),
        pytest.param("plan.png", files.png_announcing(4_000, 3_000, mode="LA"), id="la-12"),
        pytest.param(
            "plan.png", files.png_announcing(4_000, 3_000, mode="P", transparency=0), id="p-12"
        ),
        pytest.param(
            "plan.png", files.png_announcing(4_000, 3_000, transparency=(0, 0, 0)), id="trns-12"
        ),
        # PNG sans transparence : 20 Mpx au plus.
        pytest.param("plan.png", files.png_announcing(5_000, 4_001), id="rgb-20,005"),
    ],
)
def test_a_crafted_png_or_webp_is_refused_before_any_decoding(no_decoding, name, data):
    uploaded = SimpleUploadedFile(name, data)
    assert uploaded.size < 2_000
    with pytest.raises(ValidationError, match=f"« {name} » est trop grande : envoyez-la en JPEG"):
        photos.check(uploaded)
    with pytest.raises(ValidationError, match="trop grande"):
        photos.reduce(uploaded)


@pytest.mark.parametrize(
    ("name", "data"),
    [
        pytest.param("vue.webp", files.webp_announcing(3_162, 3_162, alpha=True), id="webp-10"),
        pytest.param("plan.png", files.png_announcing(3_162, 3_162, mode="RGBA"), id="rgba-10"),
        pytest.param("plan.png", files.png_announcing(5_000, 4_000), id="rgb-20"),
        pytest.param("plan.png", files.png_announcing(5_000, 4_000, mode="L"), id="l-20"),
    ],
)
def test_a_png_or_webp_within_its_limit_goes_on_to_decoding(decoding_reached, name, data):
    uploaded = SimpleUploadedFile(name, data)
    assert photos.check(uploaded).original_name == name
    with pytest.raises(Decoding):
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
        (5_656, 4_243, {"interleaved": False}),  # non entrelacée de 24 Mpx au plus
    ],
)
def test_ordinary_photos_go_on_to_decoding(decoding_reached, width, height, options):
    uploaded = _crafted(width, height, **options)
    assert photos.check(uploaded).content_type == "image/jpeg"
    with pytest.raises(Decoding):
        photos.reduce(uploaded)


def _markers(scanned: int, *, before_scan: bytes = b"", frame: bytes = b"\xff\xc0") -> bytes:
    """JPEG réduit à ses marqueurs : image de 3 composantes, puis ``before_scan``, puis un
    premier balayage de ``scanned`` composantes."""
    sof = frame + struct.pack(">HBHHB", 17, 8, 16, 16, 3) + bytes([1, 17, 0, 2, 17, 0, 3, 17, 0])
    sos = b"\xff\xda" + struct.pack(">HB", 6 + 2 * scanned, scanned)
    sos += bytes([1, 0] * scanned) + b"\x00\x3f\x00"
    return b"\xff\xd8" + sof + before_scan + sos


# Octets parasites, donnée échappée (FF00), marqueurs sans longueur (RST0, TEM), FF de
# remplissage, puis un segment APP1 : ignorés comme par libjpeg.
NOISE = b"\x00bruit" + b"\xff\x00" + b"\xff\xd0" + b"\xff\x01" + b"\xff\xff\xe1\x00\x04ab"


@pytest.mark.parametrize(
    ("data", "kept"),
    [
        pytest.param(_markers(3), False, id="entrelacé"),  # décodé en une passe
        pytest.param(_markers(3, before_scan=NOISE), False, id="entrelacé-bruit"),
        pytest.param(_markers(1), True, id="non-entrelacé"),
        pytest.param(_markers(2, before_scan=NOISE), True, id="non-entrelacé-bruit"),
        pytest.param(_markers(3, frame=b"\xff\xc2"), True, id="progressif"),
        pytest.param(_markers(3, frame=b"\xff\xc9"), False, id="arithmétique-entrelacé"),
        # Illisible ou inattendu : le plafond le plus bas s'applique.
        pytest.param(b"GIF89a", True, id="pas-un-jpeg"),
        pytest.param(_markers(3)[:-14], True, id="sans-balayage"),
        pytest.param(_markers(3)[:8], True, id="en-tête-coupé"),
        pytest.param(b"\xff\xd8\xff\xe1\x00", True, id="longueur-coupée"),
        pytest.param(b"\xff\xd8\xff\xe1\x00\x01" + _markers(3)[2:], True, id="longueur-1"),
        pytest.param(_markers(3, before_scan=b"\xff\xd9"), True, id="fin-avant-balayage"),
        pytest.param(_markers(3, before_scan=b"\xff\xd8"), True, id="second-début"),
        pytest.param(_markers(3, before_scan=_markers(3)[2:21]), True, id="deux-en-têtes"),
        pytest.param(b"\xff\xd8" + _markers(3)[21:], True, id="balayage-sans-en-tête"),
        pytest.param(_markers(3)[:25], True, id="balayage-coupé"),
    ],
)
def test_jpeg_markers_are_read_like_libjpeg_up_to_the_first_scan(data, kept):
    """Revue de la PR 14 : libjpeg garde tous les coefficients si le premier balayage a moins
    de composantes que l'image ; seuls les marqueurs sont lus, rien n'est décodé."""
    assert photos._keeps_all_coefficients(io.BytesIO(data)) is kept


def test_a_small_progressive_photo_is_reduced():
    buffer = io.BytesIO()
    Image.new("RGB", (640, 480), "white").save(buffer, format="JPEG", progressive=True)
    uploaded = SimpleUploadedFile("IMG_0004.jpg", buffer.getvalue())
    with _opened(photos.reduce(uploaded)) as image:
        assert image.size == (640, 480)


@pytest.fixture
def lock(monkeypatch, tmp_path):
    """Verrou du décodage propre au test : il n'attend ni ne bloque aucun autre test."""
    path = tmp_path / "decodage.lock"
    monkeypatch.setattr(decoding, "DECODING_LOCK", path)
    return path


def _held_elsewhere(path) -> bool:
    """Le verrou est-il tenu ? Essai par une autre ouverture du fichier, comme un autre
    processus de l'application."""
    with open(path, "a", encoding="utf-8") as other:
        try:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(other, fcntl.LOCK_UN)
        return False


def test_one_photo_is_decoded_at_a_time_in_the_container(monkeypatch, lock):
    """Revue de la PR 14 (D-065) : les fils du processus attendent au sémaphore, les autres
    processus au verrou de fichier ; les deux sont tenus pendant tout le décodage."""
    held = []

    def load(image):
        free = decoding.DECODING.acquire(blocking=False)
        if free:
            decoding.DECODING.release()
        held.append((not free, _held_elsewhere(lock)))
        raise Decoding

    _replace_decoding(monkeypatch, load)
    with pytest.raises(Decoding):
        photos.reduce(_jpeg((3000, 2000)))
    assert held == [(True, True)]
    # Rendus après l'erreur : la photo suivante se décode.
    assert not _held_elsewhere(lock)
    assert decoding.DECODING.acquire(blocking=False)
    decoding.DECODING.release()


def test_a_photo_waits_its_turn_then_gives_up_with_a_clear_message(monkeypatch, lock):
    monkeypatch.setattr(decoding, "DECODING_WAIT", 0.2)
    with open(lock, "a", encoding="utf-8") as other:
        fcntl.flock(other, fcntl.LOCK_EX)  # un autre processus décode
        started = time.monotonic()
        with pytest.raises(ValidationError, match="« photo.jpg » n'a pas pu être traitée") as busy:
            photos.reduce(_jpeg())
        assert time.monotonic() - started >= 0.2
    assert busy.value.code == photos.BUSY
    assert "Réessayez dans une minute." in busy.value.messages[0]
    # Sémaphore rendu, verrou libéré : la photo passe.
    assert photos.reduce(_jpeg()).content


def test_another_thread_decoding_makes_the_photo_wait_too(monkeypatch, lock):
    monkeypatch.setattr(decoding, "DECODING_WAIT", 0.1)
    assert decoding.DECODING.acquire(blocking=False)  # un autre fil du processus décode
    try:
        with pytest.raises(ValidationError, match="Réessayez dans une minute"):
            photos.reduce(_jpeg())
    finally:
        decoding.DECODING.release()
    assert photos.reduce(_jpeg()).content


def test_without_file_locks_the_process_semaphore_still_applies(monkeypatch, lock):
    """Poste Windows, sans fcntl : un seul décodage à la fois par processus."""
    monkeypatch.setattr(decoding, "fcntl", None)
    assert photos.reduce(_jpeg()).content
    assert not lock.exists()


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
