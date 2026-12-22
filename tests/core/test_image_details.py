"""Image gardée telle quelle : même image, sans la position ni les informations du téléphone
(D-554). Images fictives produites par Pillow."""

import io
import struct

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile, TemporaryUploadedFile
from PIL import Image, ImageCms, PngImagePlugin

from apps.core import image_details
from apps.core.uploads import MEGABYTE, check_file

GPS_IFD, MODEL, ORIENTATION = 0x8825, 0x0110, 0x0112
PHONE = b"Telephone-Fictif"
NOTE = b"note-fictive"
XMP = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><note>' + NOTE + b"</note></x:xmpmeta>"
PROFILE = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
NAMES = {"JPEG": "recu.jpg", "MPO": "recu.jpg", "PNG": "recu.png", "WEBP": "recu.webp"}


def _exif(orientation=6) -> Image.Exif:
    exif = Image.Exif()
    exif[ORIENTATION] = orientation
    exif[MODEL] = PHONE.decode()
    exif.get_ifd(GPS_IFD)[2] = (46.0, 31.0, 0.0)
    return exif


def _png_texts() -> PngImagePlugin.PngInfo:
    texts = PngImagePlugin.PngInfo()
    texts.add_text("Comment", NOTE.decode())
    texts.add_itxt("XML:com.adobe.xmp", XMP.decode())
    texts.add(b"tIME", struct.pack(">HBBBBB", 2026, 12, 14, 9, 30, 0))
    return texts


def _picture(mode="RGB", size=(120, 80)) -> Image.Image:
    return Image.effect_noise(size, 64).convert(mode)


def _saved(fmt, mode="RGB", **options) -> bytes:
    buffer = io.BytesIO()
    _picture(mode).save(buffer, format=fmt, **options)
    return buffer.getvalue()


def _cleaned(data: bytes, fmt="JPEG") -> bytes:
    uploaded = SimpleUploadedFile(NAMES[fmt], data)
    checked = check_file(uploaded, max_size=20 * MEGABYTE, strip_details=True)
    content = uploaded.read()
    assert checked.size == uploaded.size == len(content)
    return content


def _frames(data: bytes) -> list[bytes]:
    frames = []
    with Image.open(io.BytesIO(data)) as image:
        for index in range(getattr(image, "n_frames", 1)):
            image.seek(index)
            frames.append(image.convert("RGBA").tobytes())
    return frames


NOTED = {"exif": _exif(), "xmp": XMP, "icc_profile": PROFILE}
SECOND = {"save_all": True, "append_images": [_picture(size=(120, 80))]}
IMAGES = {
    "photo": ("JPEG", "RGB", NOTED | {"comment": NOTE}),
    "photo progressive": ("JPEG", "RGB", NOTED | {"progressive": True}),
    "photo avec reprises": ("JPEG", "RGB", NOTED | {"restart_marker_blocks": 2}),
    "gris": ("JPEG", "L", NOTED),
    "quatre couleurs": ("JPEG", "CMYK", NOTED),
    "capture d'écran": ("PNG", "RGB", {**NOTED, "pnginfo": _png_texts()}),
    "transparente": ("PNG", "RGBA", {**NOTED, "pnginfo": _png_texts()}),
    "palette": ("PNG", "P", {**NOTED, "transparency": 0, "pnginfo": _png_texts()}),
    "PNG animé": ("PNG", "RGB", {**NOTED, **SECOND, "pnginfo": _png_texts()}),
    "WebP": ("WEBP", "RGB", NOTED),
    "WebP sans perte": ("WEBP", "RGBA", NOTED | {"lossless": True}),
    "WebP animé": ("WEBP", "RGB", {**NOTED, **SECOND}),
}


@pytest.mark.parametrize(("fmt", "mode", "options"), IMAGES.values(), ids=IMAGES.keys())
def test_only_the_picture_its_colours_and_its_orientation_remain(fmt, mode, options):
    data = _saved(fmt, mode, **options)
    assert PHONE in data and NOTE in data  # l'image envoyée les contient bien
    kept = _cleaned(data, fmt)
    assert PHONE not in kept and NOTE not in kept
    with Image.open(io.BytesIO(kept)) as image:
        assert dict(image.getexif()) == {ORIENTATION: 6}
        assert image.info.get("icc_profile") == PROFILE
    assert _frames(kept) == _frames(data)


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_a_straight_image_keeps_no_exif_block(fmt):
    kept = _cleaned(_saved(fmt, exif=_exif(orientation=1)), fmt)
    with Image.open(io.BytesIO(kept)) as image:
        assert not image.getexif()
    assert b"Exif\0\0" not in kept and b"eXIf" not in kept and b"EXIF" not in kept


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_an_image_without_details_is_not_changed(fmt):
    data = _saved(fmt)
    assert _cleaned(data, fmt) == data


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_a_second_check_changes_nothing(fmt):
    once = _cleaned(_saved(fmt, exif=_exif()), fmt)
    assert _cleaned(once, fmt) == once


def test_the_second_picture_of_a_phone_is_removed():
    """Contraste étendu : le téléphone range une seconde image, avec ses propres informations,
    après la photo. La photo reste, lisible partout."""
    data = _saved("MPO", exif=_exif(), save_all=True, append_images=[_picture(size=(60, 40))])
    second = _saved("JPEG", exif=_exif())
    kept = _cleaned(data + second, "MPO")
    assert PHONE not in kept and b"MPF" not in kept
    assert kept.count(b"\xff\xd9") == 1 and kept.endswith(b"\xff\xd9")
    with Image.open(io.BytesIO(kept)) as image, Image.open(io.BytesIO(data)) as sent:
        assert image.format == "JPEG"
        assert dict(image.getexif()) == {ORIENTATION: 6}
        assert image.tobytes() == sent.tobytes()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_what_a_phone_adds_after_the_picture_is_removed(fmt):
    data = _saved(fmt)
    assert _cleaned(data + b"\0\0\0\x18ftypmp42" + NOTE * 40, fmt) == data


def test_a_large_upload_kept_on_disk_is_cleaned_too():
    data = _saved("PNG", exif=_exif()) + NOTE * 300_000
    uploaded = TemporaryUploadedFile("scan.png", "image/png", len(data), None)
    uploaded.write(data)
    checked = check_file(uploaded, max_size=20 * MEGABYTE, strip_details=True)
    with open(uploaded.temporary_file_path(), "rb") as stored:
        content = stored.read()
    assert len(content) == checked.size == uploaded.size < 60_000
    assert PHONE not in content and _frames(content) == _frames(data)


def test_a_photo_cut_after_its_points_is_still_shown():
    """Envoi interrompu par l'appareil : le haut du document se lit encore."""
    data = _saved("JPEG", exif=_exif())
    kept = _cleaned(data[: len(data) - 400])
    assert PHONE not in kept
    with Image.open(io.BytesIO(kept)) as image:
        assert image.size == (120, 80)


def test_an_image_whose_blocks_cannot_be_read_is_refused():
    data = _saved("JPEG")
    tables = data.index(b"\xff\xdb")
    broken = data[:tables] + b"\xff\xfe\xff\xf0" + data[tables:]  # un bloc plus long que le fichier
    with pytest.raises(image_details.Damaged):
        image_details.strip(SimpleUploadedFile("recu.jpg", broken), "image/jpeg")


def test_a_damaged_image_is_refused_with_what_to_do(monkeypatch):
    def damaged(uploaded, content_type):
        raise image_details.Damaged

    monkeypatch.setattr(image_details, "strip", damaged)
    with pytest.raises(ValidationError, match="abîmée ou incomplète : reprenez-la"):
        _cleaned(_saved("JPEG"))


@pytest.mark.parametrize("order", ["<", ">"])
def test_a_block_that_only_holds_the_orientation_stays(order):
    """Le plus court bloc possible : rien d'autre n'y tient, il n'est pas réécrit."""
    head = b"II*\0" if order == "<" else b"MM\0*"
    block = head + struct.pack(order + "IHHHIHH", 8, 1, ORIENTATION, 3, 1, 8, 0)
    data = _saved("JPEG", exif=b"Exif\0\0" + block)
    kept = _cleaned(data)
    assert kept == data
    with Image.open(io.BytesIO(kept)) as image:
        assert image.getexif()[ORIENTATION] == 8
