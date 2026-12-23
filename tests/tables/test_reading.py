"""Lecture des fichiers d'import (US6, research.md R5, D-349, revue R3 et R7, TM-087) :
chaque encodage et séparateur, extensions refusées, archive piégée, entités XML, fichier abîmé,
cellule trop longue, lignes vides, limites ; jamais d'erreur 500, un message en français."""

import io
import zipfile

import openpyxl.xml
import pytest
from openpyxl import Workbook
from openpyxl.styles import Font

from apps.tables.imports import reading
from tests.tables import files

ROWS = [
    ("Famille", "Article"),
    ("Robinetterie", "Mitigeur évier"),
    (None, None),
    ("Joints", "Joint ½"),
]


def _read(content, name="import.xlsx"):
    return reading.read(name, content)


def test_openpyxl_reads_its_xml_with_defusedxml():
    assert openpyxl.xml.DEFUSEDXML is True


@pytest.mark.parametrize(
    ("content", "name"),
    [
        (files.xlsx(ROWS), "articles.xlsx"),
        (files.csv_bytes(ROWS), "articles.csv"),
        (files.csv_bytes(ROWS, encoding="utf-8", separator=","), "articles.CSV"),
        (files.csv_bytes(ROWS, encoding="cp1252"), "windows.csv"),
    ],
)
def test_each_format_encoding_and_separator(content, name):
    sheet = _read(content, name)
    assert sheet.headings == ("Famille", "Article")
    assert sheet.rows[0] == (2, ("Robinetterie", "Mitigeur évier"))
    assert [number for number, _cells in sheet.rows] == [2, 4]


@pytest.mark.parametrize("name", ["ancien.xls", "macros.xlsm", "libre.ods", "notes.txt", "sans"])
def test_other_files_are_refused_with_what_to_do(name):
    with pytest.raises(reading.Unreadable, match="en .xlsx"):
        _read(b"PK", name)


def _zip(entries) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return out.getvalue()


def test_an_archive_bomb_is_refused_before_opening():
    with pytest.raises(reading.Unreadable, match="trop gros"):
        _read(_zip([("xl/zero.bin", b"\0" * (51 * 1024 * 1024))]))
    with pytest.raises(reading.Unreadable, match="trop gros"):
        _read(_zip([(f"xl/{index}.xml", b"") for index in range(201)]))


def test_xml_entities_are_refused():
    original = zipfile.ZipFile(io.BytesIO(files.xlsx(ROWS)))
    entries = [(item.filename, original.read(item)) for item in original.infolist()]
    doctype = b'<!DOCTYPE b [<!ENTITY a "aaaaaaaa">]>'
    sheet = "xl/worksheets/sheet1.xml"
    entries = [
        (name, doctype + data.split(b"?>", 1)[-1] if name == sheet else data)
        for name, data in entries
    ]
    with pytest.raises(reading.Unreadable, match="ne se lit pas"):
        _read(_zip(entries))


@pytest.mark.parametrize(
    "content", [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64, b"PK\x03\x04abc"]
)
def test_a_broken_or_password_protected_file_says_so(content, caplog):
    with pytest.raises(reading.Unreadable, match="abîmé ou protégé"):
        _read(content)
    assert "Robinetterie" not in caplog.text


def test_a_too_long_csv_cell_is_a_message():
    content = files.csv_bytes([("Famille", "Article"), ("Joints", "x" * 200_000)])
    with pytest.raises(reading.Unreadable, match="trop longue"):
        _read(content, "a.csv")


@pytest.mark.parametrize(
    "content",
    [
        files.csv_bytes([("Famille", "Article"), ("Joints", "Joint\0 plat")]),
        "Famille;Article\r\nJoints;Joint plat\r\n".encode("utf-16"),
    ],
    ids=["caractère nul", "UTF-16"],
)
def test_a_csv_with_null_characters_says_how_to_save_it(content):
    """D-558 : la base les refuserait à l'import ; Excel en écrit dans son « Texte Unicode »."""
    with pytest.raises(reading.Unreadable, match="CSV UTF-8"):
        _read(content, "a.csv")


def test_blank_rows_stop_the_reading_after_a_thousand():
    book = Workbook()
    sheet = book.active
    for row in ROWS:
        sheet.append(list(row))
    sheet.cell(row=100_000, column=1).font = Font(bold=True)  # mise en forme jusqu'en bas
    sheet.cell(row=1_200, column=1, value="Oubliée")
    out = io.BytesIO()
    book.save(out)
    found = _read(out.getvalue())
    assert found.stopped and [number for number, _cells in found.rows] == [2, 4]


def test_only_the_first_fifty_columns_are_read():
    """Revue GStack du lot F15 : une cellule en colonne XFD faisait de chaque ligne 16 384
    cellules (650 Mo pour 5 000 lignes) ; au-delà de la 50e colonne, plus rien n'est lu."""
    book = Workbook()
    sheet = book.active
    for row in ROWS:
        sheet.append(list(row))
    for number in range(1, len(ROWS) + 1):
        sheet.cell(row=number, column=16_384, value="Loin")
    out = io.BytesIO()
    book.save(out)
    found = _read(out.getvalue())
    assert found.headings[:2] == ("Famille", "Article")
    assert len(found.headings) == reading.MAX_COLUMNS
    assert [number for number, _cells in found.rows] == [2, 4]
    assert {len(cells) for _number, cells in found.rows} == {reading.MAX_COLUMNS}
    wide = [(*row, *[""] * 60, "Loin") for row in (("Famille", "Article"), ("Joints", "Joint ½"))]
    found = _read(files.csv_bytes(wide), "large.csv")
    assert found.headings[:2] == ("Famille", "Article")
    assert "Loin" not in found.headings
    assert [len(cells) for _number, cells in found.rows] == [reading.MAX_COLUMNS]


def test_too_many_blank_rows_in_all_are_refused():
    """Revue GStack du lot F15 : des lignes vides intercalées, jamais 1 000 de suite, sont
    comptées en tout ; au-delà de 10 000, le fichier est refusé avec ce qu'il faut faire."""
    rows = [("Famille", "Article")]
    for index in range(11):
        rows += [("", "")] * 999 + [("Joints", f"Joint {index}")]
    with pytest.raises(reading.Unreadable, match="plus de 10\u202f000 lignes vides"):
        _read(files.csv_bytes(rows), "vides.csv")
    assert len(_read(files.csv_bytes(rows[: 1 + 10 * 1_000]), "dix.csv").rows) == 10


def test_empty_files_and_too_many_rows():
    for content, name in ((b"", "a.csv"), (files.csv_bytes([("", ""), ("", "")]), "b.csv")):
        with pytest.raises(reading.Unreadable, match="vide"):
            _read(content, name)
    rows = [("Famille", "Article"), *(("Joints", f"Joint {index}") for index in range(5_001))]
    with pytest.raises(reading.Unreadable, match="plus de 5"):
        _read(files.csv_bytes(rows), "c.csv")
    assert len(_read(files.csv_bytes(rows[:5_001]), "d.csv").rows) == 5_000


def test_columns_are_matched_by_their_heading():
    names = {"Famille": (), "Article": ("Désignation",), "Seuil d'alerte": ()}
    required = [("Famille",), ("Article",)]
    found = reading.match(("ARTICLE", " famille ", "", "Seuil d’alerte *"), names, required)
    assert found == {"Article": [0], "Famille": [1], "Seuil d'alerte": [3]}
    # Deux colonnes pour un titre : celle du modèle d'abord (R56-12) ; une inconnue ne gêne pas.
    both = ("Désignation", "Famille", "Article", "Prix")
    assert reading.match(both, names, required) == {"Article": [2, 0], "Famille": [1]}
    with pytest.raises(reading.Missing, match="obligatoire absente : « Article »"):
        reading.match(("Famille",), names, required)
    with pytest.raises(reading.Unreadable, match="deux fois"):
        reading.match(("Famille", "famille", "Article"), names, required)
