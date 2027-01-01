"""Purge de nuit des fichiers de chantiers restés sans ligne (D-907, TM-170) : elle efface des
fichiers, donc surtout des essais négatifs. Données fictives."""

import io
import os
import uuid
from datetime import timedelta
from unittest import mock

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import CommandError, call_command
from django.db import DatabaseError
from django.urls import reverse
from django.utils import timezone

from apps.worksites import files, leftovers
from apps.worksites.models import Document
from tests import factories
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def _file(path: str, *, days: float = 2) -> str:
    name = default_storage.save(path, ContentFile(b"%PDF-fictif"))
    _age(name, days)
    return name


def _age(name: str, days: float) -> None:
    moment = (timezone.now() - timedelta(days=days)).timestamp()
    os.utime(default_storage.path(name), (moment, moment))


def _lost(folder: str = files.DOCUMENTS, **options) -> str:
    return _file(f"{folder}/2026/{uuid.uuid4().hex}.pdf", **options)


@pytest.fixture
def kept(bureau):
    """Un fichier de chantier encore nommé en base : sans lui, la purge ne touche à rien."""
    photo = make.photo(make.worksite(bureau), bureau)
    _age(photo.file.name, 400)
    return photo.file.name


def test_old_files_without_a_row_are_erased(kept):
    lost = [_lost(), _lost(files.PHOTOS)]
    assert leftovers.purge() == "Chantiers : 2 fichier(s) sans ligne effacé(s)."
    assert not any(default_storage.exists(name) for name in lost)
    assert default_storage.exists(kept)
    assert leftovers.purge() == ""


def test_a_recent_file_waits_a_full_day(kept):
    recent = _lost(days=0.9)
    assert leftovers.purge() == ""
    assert default_storage.exists(recent)


def test_a_file_named_anywhere_stays(kept, bureau):
    """Ligne retirée, ou champ de fichier d'une autre application : le fichier reste."""
    site = make.worksite(bureau)
    removed = make.photo(site, bureau)
    _age(removed.file.name, 3)
    type(removed).objects.filter(pk=removed.pk).update(removed_at=timezone.now(), removed_by=bureau)
    elsewhere = _lost()
    document = factories.document(bureau)
    type(document).objects.filter(pk=document.pk).update(file=elsewhere)
    assert leftovers.purge() == ""
    assert default_storage.exists(removed.file.name) and default_storage.exists(elsewhere)


@pytest.mark.parametrize(
    "path",
    [
        f"documents/2026/{'a' * 32}.pdf",
        f"interventions/2026/{'a' * 32}.pdf",
        f"chantiers/autre/2026/{'a' * 32}.pdf",
        f"chantiers/documents/{'a' * 32}.pdf",
        f"chantiers/documents/archives/{'a' * 32}.pdf",
        "chantiers/documents/2026/plan-pose-a-la-main.pdf",
    ],
)
def test_nothing_outside_the_two_folders_nor_under_another_name(kept, path):
    name = _file(path)
    assert leftovers.purge() == ""
    assert default_storage.exists(name)


def test_nothing_is_erased_when_the_rows_cannot_be_read(kept):
    lost = _lost()
    with (
        mock.patch.object(Document._base_manager, "filter", side_effect=DatabaseError),
        mock.patch.object(type(Document._base_manager), "filter", side_effect=DatabaseError),
        pytest.raises(DatabaseError),
    ):
        leftovers.purge()
    assert default_storage.exists(lost)


def test_nothing_is_erased_when_no_row_names_a_file():
    """Base vide ou restaurée à moitié : les fichiers sont peut-être tout ce qui reste."""
    lost = _lost()
    assert leftovers.purge() == ""
    assert default_storage.exists(lost)


def test_a_failed_read_is_reported_by_the_night_command(kept):
    lost = _lost()
    with (
        mock.patch.object(leftovers, "_named", side_effect=DatabaseError),
        pytest.raises(CommandError),
    ):
        call_command("purge_expired", stdout=io.StringIO())
    assert default_storage.exists(lost)


def test_a_page_that_fails_after_recording_leaves_a_file_the_night_erases(
    kept, login_client, bureau
):
    """Le cas d'origine : la base annule la ligne, le fichier reste, puis la nuit l'efface."""
    client = login_client(bureau)
    client.raise_request_exception = False
    url = reverse("worksites:document_add", args=[make.worksite(bureau).number])
    data = {"uploads": test_files.pdf("plan.pdf"), "visibility": "bureau"}
    written = []
    save = files.save_upload

    def noted(name, uploaded):
        written.append(save(name, uploaded))
        return written[-1]

    with (
        mock.patch.object(files, "save_upload", noted),
        mock.patch("apps.worksites.views_files.messages.success", side_effect=RuntimeError),
    ):
        assert client.post(url, data).status_code == 500
    assert len(written) == 1 and default_storage.exists(written[0])
    assert leftovers.purge() == "" and default_storage.exists(written[0])
    _age(written[0], 2)
    out = io.StringIO()
    call_command("purge_expired", stdout=out)
    assert "Chantiers : 1 fichier(s) sans ligne effacé(s)." in out.getvalue()
    assert not default_storage.exists(written[0]) and default_storage.exists(kept)
