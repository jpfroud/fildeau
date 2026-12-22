"""Aucune image enregistrée ne garde la position ni les informations du téléphone (D-038, D-554).

Un cas par endroit qui écrit un fichier envoyé (``save_upload``). Un nouvel endroit s'ajoute ici :
il réenregistre l'image (``photos.reduce``) ou demande ``strip_details`` à ``check_file``.
"""

import io
import re
import uuid
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.chat import services as chat_services
from apps.core.site_settings import SiteSettingsForm, save_settings
from apps.documents import services as document_services
from apps.intake import services as intake_services
from apps.intake.models import Source
from apps.interventions import attachments
from apps.staff import documents as staff_documents
from apps.staff import photos as staff_photos
from apps.worksites import files as worksite_files
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

APPS = Path(__file__).resolve().parent.parent / "apps"
GPS_IFD, MODEL, ORIENTATION = 0x8825, 0x0110, 0x0112
PHONE = "Telephone-Fictif"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


def _picture() -> SimpleUploadedFile:
    """Photo fictive avec une position, un modèle de téléphone et une orientation."""
    exif = Image.Exif()
    exif[ORIENTATION], exif[MODEL] = 6, PHONE
    exif.get_ifd(GPS_IFD)[2] = (46.0, 31.0, 0.0)
    buffer = io.BytesIO()
    Image.effect_noise((90, 60), 64).convert("RGB").save(buffer, format="JPEG", exif=exif)
    return SimpleUploadedFile("recu.jpg", buffer.getvalue(), content_type="image/jpeg")


def _chat(direction, bureau):
    group = factories.chat_group(bureau, direction)
    chat_services.post(group, author=bureau, uploads=[_picture()], token=uuid.uuid4())


def _logo(direction, bureau):
    form = SiteSettingsForm({"company_name": "Entreprise fictive"}, {"logo": _picture()})
    assert form.is_valid(), form.errors
    save_settings(form.cleaned_data, actor=direction)


def _document(direction, bureau):
    document_services.add([_picture()], target=None, actor=bureau)


def _received_order(direction, bureau):
    prepared = intake_services.prepare(_picture())
    intake_services.store([prepared], source=Source.DEPOT, actor=bureau)


def _attachment(direction, bureau):
    intervention = factories.intervention(bureau)
    attachments.add_attachment(intervention, _picture(), kind="document", actor=bureau)


def _employee_document(direction, bureau):
    staff_documents.add(bureau, kind="permis", uploaded=_picture(), actor=direction)


def _employee_photo(direction, bureau):
    staff_photos.set_photo(bureau, staff_photos.reduce(_picture()), actor=direction)


def _worksite(direction, bureau):
    site = make.worksite(bureau)
    choices = {"kind": "document", "label": "", "has_prices": False, "team_visible": True}
    worksite_files.add_document(site, _picture(), actor=bureau, **choices)
    worksite_files.add_photos(site, worksite_files.reduce_all([_picture()]), actor=bureau)


ENTRIES = {
    "chat/files.py": (_chat, 1),
    "core/site_settings.py": (_logo, 1),
    "documents/services.py": (_document, 1),
    "intake/services.py": (_received_order, 1),
    "interventions/attachments.py": (_attachment, 1),
    "staff/documents.py": (_employee_document, 1),
    "staff/photos.py": (_employee_photo, 1),
    "worksites/files.py": (_worksite, 2),
}


@pytest.mark.parametrize("entry", ENTRIES)
def test_a_stored_image_has_no_position_nor_phone(entry, direction, bureau, media):
    store, count = ENTRIES[entry]
    store(direction, bureau)
    stored = [path for path in media.rglob("*") if path.is_file()]
    assert len(stored) == count
    for path in stored:
        assert PHONE.encode() not in path.read_bytes()
        with Image.open(path) as image:
            exif = image.getexif()
            assert not exif.get_ifd(GPS_IFD)
            # Tournée une fois pour toutes, ou son orientation notée : lue droite dans tous les cas.
            noted = ((90, 60), {ORIENTATION: 6})
            assert image.size == (60, 90) or (image.size, dict(exif)) == noted


def test_every_place_that_stores_a_file_is_listed():
    callers = {
        path.relative_to(APPS).as_posix()
        for path in APPS.rglob("*.py")
        if re.search(r"(?<!def )\bsave_upload\(", path.read_text(encoding="utf-8"))
    }
    assert callers == set(ENTRIES)
