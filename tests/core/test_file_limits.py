"""Chaque champ de fichier connaît sa limite et sa phrase (constats R49-5 et R49-6, D-845) : la page
refuse un fichier trop lourd dès le choix (core/field.js) ; le serveur refait le contrôle."""

import ast
from pathlib import Path

import pytest

from apps.chat.forms import MessageForm
from apps.core.site_settings import MAX_LOGO_SIZE, SiteSettingsForm
from apps.core.uploads import MEGABYTE
from apps.intake.forms import UploadForm
from apps.interventions.forms import AttachmentForm
from apps.interventions.forms_field import PhotoForm
from apps.staff.forms import DocumentForm, EmployeeForm, PayslipForm
from apps.tables.views_import import ImportForm
from apps.worksites.forms import DocumentAddForm, TeamDocumentForm, WorksiteForm

FIELDS = [
    (MessageForm, "files", 20),
    (SiteSettingsForm, "logo", MAX_LOGO_SIZE // MEGABYTE),
    (UploadForm, "bons", 20),
    (AttachmentForm, "work_order_file", 20),
    (AttachmentForm, "documents", 20),
    (PhotoForm, "camera", 20),
    (PhotoForm, "gallery", 20),
    (EmployeeForm, "photo", 20),
    (DocumentForm, "file", 20),
    (PayslipForm, "file", 20),
    (ImportForm, "fichier", 5),
    (WorksiteForm, "cover_upload", 20),
    (DocumentAddForm, "uploads", 20),
    (TeamDocumentForm, "file", 20),
]


@pytest.mark.parametrize(
    ("form", "name", "most"), FIELDS, ids=[f"{form.__name__}.{name}" for form, name, _ in FIELDS]
)
def test_a_file_field_carries_its_limit_and_what_to_do(form, name, most):
    attrs = form.base_fields[name].widget.attrs
    assert attrs["data-max-file"] == str(most * MEGABYTE)
    assert f"{most} Mo" in attrs["data-too-large-file"]
    if "data-max-video" in attrs:
        assert "raccourcissez-la" in attrs["data-too-large-video"]


def test_a_logo_and_the_other_documents_are_never_reduced():
    """Un logo transparent et un plan doivent rester tels quels."""
    assert "data-reduce" not in SiteSettingsForm.base_fields["logo"].widget.attrs
    assert "data-reduce" not in AttachmentForm.base_fields["documents"].widget.attrs
    assert "data-reduce" not in DocumentAddForm.base_fields["uploads"].widget.attrs
    for form, name in (
        (DocumentForm, "file"),
        (UploadForm, "bons"),
        (WorksiteForm, "cover_upload"),
    ):
        assert "data-reduce" in form.base_fields[name].widget.attrs


def test_no_file_field_is_forgotten():
    """Un champ de fichier ajouté plus tard est à inscrire ci-dessus. « Documents » a son
    contrôle dans le formulaire (documents/upload.js) ; les photos d'un chantier suivent celles
    du terrain."""
    found = set()
    for path in Path("apps").rglob("*form*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ClassDef):
                for line in node.body:
                    call = getattr(line, "value", None)
                    if isinstance(line, ast.Assign) and isinstance(call, ast.Call):
                        kind = getattr(call.func, "attr", getattr(call.func, "id", ""))
                        if kind in ("FileField", "MultipleFileField"):
                            found.add((node.name, line.targets[0].id))
    listed = {(form.__name__, name) for form, name, _ in FIELDS}
    photo = {("VisitForm", "photo"), ("CardFields", "photo")}
    assert found - listed - photo - {("AddForm", "fichiers")} == set()
