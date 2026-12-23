"""Tableurs dans « Documents » (lot L5, rang 18, D-489, TM-103 ; spec 016, US8).

Le bureau range un classeur Excel (.xlsx) ou un CSV ; le terrain ne le voit ni ne le trouve
jamais. Contrôles sans ouvrir le classeur : archive bornée (éléments, taille une fois ouverte),
types déclarés lus par defusedxml, ni macros ni contenu actif ; .xlsm, .xlsb et .xls refusés
(« enregistrez-le en .xlsx ») ; un CSV est du texte. Toujours téléchargé, jamais affiché dans
la page. Données fictives.
"""

import zipfile
from datetime import UTC, datetime

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.core import spreadsheet
from apps.core.spreadsheet import CSV, XLSX
from apps.documents import catalog, services
from apps.documents.models import Document, Nature
from tests import factories
from tests import files as test_files
from tests.worksites import make

from . import spreadsheets as sheets

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    moment = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: moment)


def _nothing_stored(media):
    assert not Document.objects.exists()
    assert not media.exists() or test_files.stored_files(media) == []


def _add(upload, **options):
    (document,) = services.add([upload], target=options.pop("target", None), **options)
    return document


def test_a_plain_workbook_is_filed_office_only(bureau, media):
    document = _add(sheets.upload(sheets.workbook()), actor=bureau)
    document.refresh_from_db()
    assert (document.content_type, document.original_name) == (XLSX, "tarifs.xlsx")
    assert document.file.name.endswith(".xlsx")
    assert document.is_spreadsheet and document.nature == Nature.DOCUMENT
    assert not document.team_visible and not document.is_plan


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-8", "cp1252"])
def test_a_csv_in_utf8_or_windows_encoding_is_filed(bureau, encoding):
    text = "Article;Prix unitaire\nRaccord coudé fictif;12,50\n"
    document = _add(sheets.csv(text, encoding=encoding), actor=bureau)
    assert document.content_type == CSV and document.file.name.endswith(".csv")


@pytest.mark.parametrize(
    ("make_upload", "message"),
    [
        (
            lambda: sheets.upload(
                sheets.rebuilt(sheets.workbook(), add={"xl/vbaProject.bin": b"fictif"})
            ),
            "macros",
        ),
        (
            lambda: sheets.upload(
                sheets.rebuilt(
                    sheets.workbook(), types=sheets.declared(sheets.SHEET_MAIN, sheets.MACRO_MAIN)
                )
            ),
            "macros",
        ),
        (
            lambda: sheets.upload(
                sheets.rebuilt(sheets.workbook(), add={"xl/activeX/activeX1.xml": b"<x/>"})
            ),
            "contenu actif",
        ),
        (
            lambda: sheets.upload(
                sheets.rebuilt(sheets.workbook(), add={"xl/embeddings/oleObject1.bin": b"x"})
            ),
            "contenu actif",
        ),
        (lambda: sheets.upload(sheets.workbook(), name="tarifs.xlsm"), "Classeur Excel (.xlsx)"),
        (lambda: sheets.upload(sheets.workbook(), name="tarifs.xlsb"), "Classeur Excel (.xlsx)"),
        (lambda: sheets.upload(sheets.OLE, name="ancien.xls"), "ancien classeur Excel (.xls)"),
        (lambda: sheets.upload(test_files.PDF), "ne s'ouvre pas comme un classeur Excel"),
        (lambda: sheets.upload(sheets.OLE), "protégé par un mot de passe"),
        (
            lambda: sheets.upload(sheets.rebuilt(sheets.workbook(), drop=("[Content_Types].xml",))),
            "ne s'ouvre pas comme un classeur Excel",
        ),
        (
            lambda: sheets.upload(
                sheets.rebuilt(sheets.workbook(), types=lambda _data: sheets.ENTITIES)
            ),
            "ne s'ouvre pas comme un classeur Excel",
        ),
        (
            lambda: sheets.upload(
                sheets.rebuilt(
                    sheets.workbook(), types=sheets.declared(sheets.SHEET_MAIN, sheets.WORD_MAIN)
                )
            ),
            "ne s'ouvre pas comme un classeur Excel",
        ),
        (
            lambda: sheets.upload(sheets.rebuilt(sheets.workbook(), compression=zipfile.ZIP_LZMA)),
            "ne s'ouvre pas comme un classeur Excel",
        ),
        (
            lambda: sheets.upload(sheets.rebuilt(sheets.workbook(), compression=zipfile.ZIP_BZIP2)),
            "ne s'ouvre pas comme un classeur Excel",
        ),
        (lambda: sheets.csv("Article\x00;3\n"), "n'est pas un fichier CSV lisible"),
        (lambda: sheets.csv("Article;3\n", encoding="utf-16"), "n'est pas un fichier CSV lisible"),
        (lambda: sheets.csv(""), "est vide"),
    ],
    ids=[
        "vba",
        "type-macros",
        "activex",
        "objet-ole",
        "xlsm",
        "xlsb",
        "xls",
        "pdf-nomme-xlsx",
        "ole-nomme-xlsx",
        "sans-types",
        "entites-xml",
        "document-word",
        "compression-lzma",
        "compression-bzip2",
        "csv-nul",
        "csv-utf16",
        "csv-vide",
    ],
)
def test_a_refused_spreadsheet_stores_nothing(bureau, media, make_upload, message):
    with pytest.raises(ValidationError) as caught:
        _add(make_upload(), actor=bureau)
    assert message in " ".join(caught.value.messages)
    _nothing_stored(media)


def test_an_archive_too_big_once_opened_or_with_too_many_parts_is_refused(
    bureau, media, monkeypatch
):
    content = sheets.workbook()
    monkeypatch.setattr(spreadsheet, "MAX_UNZIPPED", 100)
    with pytest.raises(ValidationError, match="trop gros une fois ouvert"):
        _add(sheets.upload(content), actor=bureau)
    monkeypatch.setattr(spreadsheet, "MAX_UNZIPPED", 50 * 1024 * 1024)
    monkeypatch.setattr(spreadsheet, "MAX_MEMBERS", 3)
    with pytest.raises(ValidationError, match="trop gros une fois ouvert"):
        _add(sheets.upload(content), actor=bureau)
    _nothing_stored(media)


def test_a_workbook_stored_without_compression_is_filed(bureau, media):
    """Stocké ou deflate : les deux méthodes qu'écrivent Excel et LibreOffice (revue du lot L5) ;
    toute autre est refusée avant d'ouvrir un élément (TM-103)."""
    upload = sheets.upload(sheets.rebuilt(sheets.workbook(), compression=zipfile.ZIP_STORED))
    assert _add(upload, actor=bureau).is_spreadsheet


def test_a_spreadsheet_is_never_shown_to_the_team_nor_a_plan(bureau, media):
    with pytest.raises(ValidationError, match="reste au bureau"):
        _add(sheets.upload(sheets.workbook()), actor=bureau, team_visible=True)
    with pytest.raises(ValidationError, match="jamais un plan"):
        _add(sheets.csv(), actor=bureau, is_plan=True)
    _nothing_stored(media)
    document = _add(sheets.upload(sheets.workbook()), actor=bureau)
    with pytest.raises(ValidationError, match="reste au bureau"):
        services.update(document, actor=bureau, target=None, team_visible=True)
    document.refresh_from_db()
    assert not document.team_visible


def test_the_database_keeps_spreadsheets_in_the_office(bureau):
    for constraint, fields in (
        ("spreadsheet_office_only", {"team_visible": True}),
        ("plan_not_spreadsheet", {"is_plan": True}),
    ):
        with (
            pytest.raises(IntegrityError, match=f"documents_document_{constraint}"),
            transaction.atomic(),
        ):
            factories.document(bureau, name="t.xlsx", content_type=XLSX, **fields)
    assert factories.document(bureau, name="t.csv", content_type=CSV).is_spreadsheet


def test_the_field_never_sees_nor_finds_it(office, field, bureau, technicien):
    mine = factories.planned(bureau, [technicien], make.today())
    building = mine.location.building
    sheet = factories.document(
        bureau, name="tarifs-fictifs.xlsx", content_type=XLSX, building=building
    )
    shown = factories.document(
        bureau, name="tarifs-fictifs.pdf", building=building, team_visible=True
    )
    listed = field.get(reverse("documents:list"), {"vue": "tous", "q": "tarifs"})
    page = listed.content.decode()
    assert "tarifs-fictifs.pdf" in page and "tarifs-fictifs.xlsx" not in page
    for name in ("documents:detail", "documents:file"):
        assert field.get(reverse(name, args=[sheet.pk])).status_code == 404, name
        assert field.get(reverse(name, args=[shown.pk])).status_code == 200, name
    office_page = office.get(reverse("documents:list"), {"nature": "document", "q": "tarifs"})
    assert "tarifs-fictifs.xlsx" in office_page.content.decode()


@pytest.mark.parametrize(("name", "content_type"), [("t.xlsx", XLSX), ("t.csv", CSV)])
def test_it_is_always_downloaded_never_shown(office, bureau, name, content_type):
    document = factories.document(bureau, name=name, content_type=content_type)
    response = office.get(reverse("documents:file", args=[document.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == content_type
    assert response["Content-Disposition"].startswith("attachment")
    assert response["X-Content-Type-Options"] == "nosniff"
    page = office.get(reverse("documents:detail", args=[document.pk])).content.decode()
    assert "Ouvrir le PDF" not in page and "<img" not in page
    assert "Aperçu impossible pour un tableur" in page
    assert reverse("documents:file", args=[document.pk]) in page


def test_the_edit_form_keeps_it_in_the_office(office, bureau):
    document = factories.document(bureau, name="t.xlsx", content_type=XLSX)
    url = reverse("documents:edit", args=[document.pk])
    form = office.get(url).context["form"]
    assert [value for value, _ in form.fields["visibilite"].choices] == ["bureau"]
    assert "plan" not in form.fields
    data = {"rattachement": "entreprise", "visibilite": "equipe", "libelle": "Tarifs"}
    assert office.post(url, data).status_code == 200
    document.refresh_from_db()
    assert (document.team_visible, document.label) == (False, "")
    data["visibilite"] = "bureau"
    assert office.post(url, data).status_code == 302
    document.refresh_from_db()
    assert document.label == "Tarifs"


def test_the_office_adds_one_through_the_form(office, media):
    url = reverse("documents:add")
    data = {"rattachement": "entreprise", "visibilite": "equipe"}
    response = office.post(url, {**data, "fichiers": [sheets.upload(sheets.workbook())]})
    assert response.status_code == 200
    assert "reste au bureau" in response.content.decode()
    _nothing_stored(media)
    data["visibilite"] = "bureau"
    response = office.post(url, {**data, "fichiers": [sheets.upload(sheets.workbook())]})
    assert response.status_code == 302
    assert Document.objects.get().content_type == XLSX


def test_the_file_picker_offers_xlsx_and_csv_but_not_the_old_formats(office):
    page = office.get(reverse("documents:add")).content.decode()
    accept = page.split('accept="', 1)[1].split('"', 1)[0].split(",")
    assert {".xlsx", ".csv", XLSX, CSV} <= set(accept)
    assert not {".xls", ".xlsm", ".xlsb"} & set(accept)
    assert "tableur" in page


def test_the_recent_block_gives_it_a_file_icon():
    assert catalog.Row(
        "DOC", 1, "t", Nature.DOCUMENT, None, "", "", content_type=XLSX
    ).file_kind == ("sheet")
