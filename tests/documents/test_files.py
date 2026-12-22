"""Table des fichiers que range le bureau, dans la rubrique et sur un chantier (lot F8 ; D-286, R4 ;
D-694) : une seule source pour les contraintes des deux tables, les formulaires, le contrôle et le
nom généré, sans toucher aux pièces jointes."""

import re

from django.utils import timezone

from apps.core import office_files, uploads
from apps.core.spreadsheet import XLSX
from apps.core.uploads import MEGABYTE, PDF
from apps.core.video import MAX_TOTAL_SIZE
from apps.documents import files
from apps.documents.models import Document
from apps.worksites.models import Document as WorksiteDocument


def test_the_table_lists_documents_images_short_videos_and_spreadsheets():
    assert {
        PDF: office_files.FileType((".pdf",), 20 * MEGABYTE, "PDF"),
        "image/jpeg": office_files.FileType((".jpg", ".jpeg"), 20 * MEGABYTE, "image"),
        "image/png": office_files.FileType((".png",), 20 * MEGABYTE, "image"),
        "image/webp": office_files.FileType((".webp",), 20 * MEGABYTE, "image"),
        "video/mp4": office_files.FileType((".mp4", ".m4v"), 50 * MEGABYTE, "vidéo"),
        "video/quicktime": office_files.FileType((".mov",), 50 * MEGABYTE, "vidéo"),
        # Lot L5, rang 18 (D-489) : au bureau seulement.
        XLSX: office_files.FileType((".xlsx",), 20 * MEGABYTE, "tableur"),
        "text/csv": office_files.FileType((".csv",), 20 * MEGABYTE, "tableur"),
    } == office_files.CONTENT_TYPES
    assert {"video/mp4", "video/quicktime"} == office_files.VIDEOS
    assert {XLSX, "text/csv"} == office_files.SPREADSHEETS
    assert office_files.MAX_FILES == 10
    assert MAX_TOTAL_SIZE == 200 * MEGABYTE


def test_the_other_apps_keep_their_own_table():
    """Pièces jointes : ni vidéo, ni tableur, ni changement (revue technique)."""
    assert uploads.EXTENSIONS == {
        PDF: (".pdf",),
        "image/jpeg": (".jpg", ".jpeg"),
        "image/png": (".png",),
        "image/webp": (".webp",),
    }


def test_a_stored_file_gets_a_generated_name_with_the_extension_of_its_type():
    year = timezone.localdate().year
    for content_type, kind in office_files.CONTENT_TYPES.items():
        name = files.generated_name(content_type)
        assert re.fullmatch(rf"documents/{year}/[0-9a-f]{{32}}\{kind.extensions[0]}", name)
    assert files.generated_name("video/mp4").endswith(".mp4")
    assert files.generated_name("video/quicktime").endswith(".mov")
    assert files.generated_name(PDF) != files.generated_name(PDF)


def test_the_file_picker_offers_every_type_and_extension():
    offered = office_files.ACCEPT.split(",")
    assert set(office_files.CONTENT_TYPES) <= set(offered)
    assert {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".mp4", ".m4v", ".mov"} <= set(offered)


def test_the_database_constraints_come_from_the_same_table():
    for model in (Document, WorksiteDocument):
        name = f"{model._meta.app_label}_document_content_type_valid"
        constraint = next(c for c in model._meta.constraints if c.name == name)
        types = sorted(office_files.CONTENT_TYPES)
        assert constraint.condition.children == [("content_type__in", types)]
