"""Fichiers envoyés : une photo HEIC est reconnue et refusée avec un message utile (D-038)."""

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.core.uploads import MEGABYTE, check_file

HEIF_BRANDS = ("heic", "heix", "hevc", "mif1", "msf1")


def _heif(brand: str, name: str = "IMG_0004.HEIC") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, b"\x00\x00\x00\x18ftyp" + brand.encode() + b"\x00" * 80)


@pytest.mark.parametrize("brand", HEIF_BRANDS)
@pytest.mark.parametrize("images_only", [True, False])
def test_heif_photos_are_refused_with_what_to_do(brand, images_only):
    with pytest.raises(ValidationError) as refused:
        check_file(_heif(brand), max_size=20 * MEGABYTE, images_only=images_only)
    message = refused.value.messages[0]
    assert "IMG_0004.heic" in message
    assert "HEIC" in message
    assert "Le plus compatible" in message


def test_other_unknown_files_keep_the_usual_message():
    unknown = SimpleUploadedFile("notes.txt", b"\x00\x00\x00\x18ftypisom" + b"\x00" * 80)
    with pytest.raises(ValidationError, match="ni un PDF ni une image"):
        check_file(unknown, max_size=MEGABYTE)
