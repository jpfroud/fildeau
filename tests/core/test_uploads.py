"""Fichiers envoyés : une photo HEIC est reconnue et refusée avec un message utile (D-038)."""

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404

from apps.core.uploads import MEGABYTE, check_file, private_file
from tests.files import image_bytes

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


@pytest.mark.parametrize("name", ["lettre.docx", "Lettre.DOC", "note.odt", "note.pages"])
def test_a_letter_is_refused_with_what_to_do(name):
    """R52-3 : une lettre Word s'enregistre en PDF ; une photo attendue garde son refus."""
    letter = SimpleUploadedFile(name, b"PK\x03\x04" + b"\x00" * 80)
    with pytest.raises(ValidationError) as refused:
        check_file(letter, max_size=MEGABYTE)
    assert "enregistrez-le en PDF" in refused.value.messages[0]
    with pytest.raises(ValidationError, match="n'est pas une image"):
        check_file(letter, max_size=MEGABYTE, images_only=True)


def test_a_file_too_heavy_is_refused_with_what_to_do():
    heavy = SimpleUploadedFile("plan.pdf", b"%PDF-1.4")
    heavy.size = 20 * MEGABYTE + 1
    with pytest.raises(ValidationError, match="dépasse 20 Mo : réduisez-le, ou envoyez un PDF"):
        check_file(heavy, max_size=20 * MEGABYTE)
    with pytest.raises(ValidationError, match="dépasse 20 Mo : choisissez-en une plus légère"):
        check_file(heavy, max_size=20 * MEGABYTE, images_only=True)


def test_private_file_is_never_cached_nor_sniffed(tmp_path):
    """Contrat commun des fichiers servis après le contrôle des droits (revue du plan F5, R5)."""
    storage = FileSystemStorage(location=tmp_path)
    name = storage.save("plan.pdf", ContentFile(b"%PDF-1.4 essai"))
    response = private_file(
        storage.open(name), content_type="application/pdf", filename="plan du sous-sol.pdf"
    )
    assert response["Content-Type"] == "application/pdf"
    assert response["Cache-Control"] == "no-store"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "plan du sous-sol.pdf" in response["Content-Disposition"]
    assert b"".join(response.streaming_content) == b"%PDF-1.4 essai"


class _Gone:
    """Fichier d'un champ dont le fichier a disparu du stockage."""

    def open(self, mode):
        raise FileNotFoundError


def test_private_file_missing_is_404():
    with pytest.raises(Http404):
        private_file(_Gone(), content_type="application/pdf", filename="parti.pdf")


def test_a_jfif_photo_is_a_jpeg():
    """Windows enregistre ainsi des photos du web (D-902) ; un autre contenu reste refusé."""
    photo = check_file(
        SimpleUploadedFile("fuite.jfif", image_bytes("JPEG", (60, 40))), max_size=MEGABYTE
    )
    assert (photo.content_type, photo.extension) == ("image/jpeg", ".jpg")
    with pytest.raises(ValidationError):
        check_file(
            SimpleUploadedFile("fuite.jfif", image_bytes("PNG", (60, 40))), max_size=MEGABYTE
        )
