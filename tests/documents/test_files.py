"""Table des types de la rubrique (lot F8 ; D-286, R4) : une seule source pour la contrainte de
la base, le formulaire, le contrôle et le nom généré, sans toucher aux autres apps."""

import re

from django.utils import timezone

from apps.core import uploads
from apps.core.uploads import MEGABYTE, PDF
from apps.documents import files
from apps.documents.models import Document


def test_the_table_lists_documents_images_short_videos_and_spreadsheets():
    assert {
        PDF: files.FileType((".pdf",), 20 * MEGABYTE, "PDF"),
        "image/jpeg": files.FileType((".jpg", ".jpeg"), 20 * MEGABYTE, "image"),
        "image/png": files.FileType((".png",), 20 * MEGABYTE, "image"),
        "image/webp": files.FileType((".webp",), 20 * MEGABYTE, "image"),
        "video/mp4": files.FileType((".mp4", ".m4v"), 50 * MEGABYTE, "vidéo"),
        "video/quicktime": files.FileType((".mov",), 50 * MEGABYTE, "vidéo"),
        # Lot L5, rang 18 (D-489) : au bureau seulement.
        files.XLSX: files.FileType((".xlsx",), 20 * MEGABYTE, "tableur"),
        "text/csv": files.FileType((".csv",), 20 * MEGABYTE, "tableur"),
    } == files.CONTENT_TYPES
    assert {"video/mp4", "video/quicktime"} == files.VIDEOS
    assert {files.XLSX, "text/csv"} == files.SPREADSHEETS
    assert files.MAX_FILES == 10
    assert files.MAX_TOTAL_SIZE == 200 * MEGABYTE


def test_the_other_apps_keep_their_own_table():
    """Pièces jointes et documents des chantiers : ni vidéo, ni changement (revue technique)."""
    assert uploads.EXTENSIONS == {
        PDF: (".pdf",),
        "image/jpeg": (".jpg", ".jpeg"),
        "image/png": (".png",),
        "image/webp": (".webp",),
    }


def test_a_stored_file_gets_a_generated_name_with_the_extension_of_its_type():
    year = timezone.localdate().year
    for content_type, kind in files.CONTENT_TYPES.items():
        name = files.generated_name(content_type)
        assert re.fullmatch(rf"documents/{year}/[0-9a-f]{{32}}\{kind.extensions[0]}", name)
    assert files.generated_name("video/mp4").endswith(".mp4")
    assert files.generated_name("video/quicktime").endswith(".mov")
    assert files.generated_name(PDF) != files.generated_name(PDF)


def test_the_file_picker_offers_every_type_and_extension():
    offered = files.ACCEPT.split(",")
    assert set(files.CONTENT_TYPES) <= set(offered)
    assert {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".mp4", ".m4v", ".mov"} <= set(offered)


def test_the_database_constraint_comes_from_the_same_table():
    constraint = next(
        c for c in Document._meta.constraints if c.name == "documents_document_content_type_valid"
    )
    assert constraint.condition.children == [("content_type__in", sorted(files.CONTENT_TYPES))]
