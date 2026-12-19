"""Tableur et CSV : fonctions pures, sans base (T158 ; US6-1, CA-8, D-053, D-054).

Une cellule qui commence par =, +, -, @, une tabulation ou un retour chariot ne devient jamais
une formule ; le CSV s'ouvre dans Excel en français (UTF-8 avec BOM, point-virgule, CRLF).
"""

import csv
import io
from datetime import date, datetime
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from apps.exports import spreadsheet

COLUMNS = ("Numéro", "Date", "Demandeur", "Adresse et lieu", "État", "Référence de facture")
ROWS = [
    (
        "2026-0002",
        date(2026, 12, 14),
        "Régie Zürich & Fils ; « Genève »",
        "Rue du Lac 3, 1000 Exempleville\nLogement A, étage 1",
        "Terminée",
        "",
    ),
    (
        "2026-0001",
        date(2026, 12, 1),
        'Gérance "Neuchâtel"',
        "Chemin Vert 5, 1000 Exempleville\nPartie commune : Cave",
        "Facturée",
        "FA-555",
    ),
]


@pytest.mark.parametrize("start", ["=", "+", "-", "@", "\t", "\r"])
def test_a_value_that_could_start_a_formula_gets_an_apostrophe(start):
    assert spreadsheet.neutralize(f"{start}1+1") == f"'{start}1+1"


@pytest.mark.parametrize(
    "value",
    ["", "Régie Alpha", "2026-0001", "FA-2026-0042", " =1+1", "'déjà", "Rue = Lac", "a-b"],
)
def test_other_values_are_kept_as_they_are(value):
    assert spreadsheet.neutralize(value) == value


def test_cell_text_writes_a_date_as_on_screen():
    assert spreadsheet.cell_text(date(2026, 3, 9)) == "09.03.2026"
    assert spreadsheet.cell_text("=SOMME(A1:A9)") == "'=SOMME(A1:A9)"


def test_cell_text_drops_characters_a_spreadsheet_cannot_hold():
    assert spreadsheet.cell_text("Ré\x00gie\x1b \x0bAlpha\x7f") == "Régie Alpha\x7f"
    assert spreadsheet.cell_text("ligne 1\nligne 2\tfin") == "ligne 1\nligne 2\tfin"
    # Retirés d'abord, neutralisée ensuite : un caractère caché ne protège pas une formule.
    assert spreadsheet.cell_text("\x00=1+1") == "'=1+1"


def _csv_rows(content: bytes) -> list[list[str]]:
    text = content.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=";"))


def test_csv_opens_in_french_excel():
    content = spreadsheet.csv_bytes(COLUMNS, ROWS)
    assert content.startswith(b"\xef\xbb\xbf")  # BOM : Excel lit les accents
    text = content.decode("utf-8-sig")
    # Toutes les valeurs entre guillemets (revue de sécurité de L6, B2, D-066).
    assert text.startswith(
        '"Numéro";"Date";"Demandeur";"Adresse et lieu";"État";"Référence de facture"\r\n'
    )
    assert text.endswith("\r\n")
    # Le séparateur et les guillemets d'une valeur sont protégés ; le saut de ligne reste dedans.
    assert '"Régie Zürich & Fils ; « Genève »"' in text
    assert '"Gérance ""Neuchâtel"""' in text
    assert _csv_rows(content) == [
        list(COLUMNS),
        [
            "2026-0002",
            "14.12.2026",
            "Régie Zürich & Fils ; « Genève »",
            "Rue du Lac 3, 1000 Exempleville\nLogement A, étage 1",
            "Terminée",
            "",
        ],
        [
            "2026-0001",
            "01.12.2026",
            'Gérance "Neuchâtel"',
            "Chemin Vert 5, 1000 Exempleville\nPartie commune : Cave",
            "Facturée",
            "FA-555",
        ],
    ]


def test_csv_neutralizes_every_cell():
    rows = [("2026-0003", date(2026, 12, 2), '=HYPERLINK("x")', "@SUM(A1)\nCave", "+41", "-")]
    assert _csv_rows(spreadsheet.csv_bytes(COLUMNS, rows))[1] == [
        "2026-0003",
        "02.12.2026",
        '\'=HYPERLINK("x")',
        "'@SUM(A1)\nCave",
        "'+41",
        "'-",
    ]


@pytest.mark.parametrize("separator", [",", "\t", ";"])
@pytest.mark.parametrize(
    "value",
    [
        "Régie,=1+1",
        "Régie\t=1+1",
        "Régie, @SOMME(A1)",
        "Régie\n=1+1",
        "Régie,\t-1",
        "Régie;=1+1",
        # Guillemet entre le séparateur et la formule (revue de la PR 14).
        'Régie,"=1+1,',
        'Régie\t"=1+1',
    ],
)
def test_no_csv_cell_starts_a_formula_whatever_the_separator(separator, value):
    """Revue de sécurité de L6, B2, et revue de la PR 14 (D-066) : relu avec la virgule, la
    tabulation ou le point-virgule comme séparateur, aucune cellule ne commence une formule."""
    rows = [
        ("2026-0004", date(2026, 12, 3), value, "Rue du Lac 3, 1000 Exempleville\nCave", "Terminée")
    ]
    text = spreadsheet.csv_bytes(COLUMNS[:5], rows).decode("utf-8-sig")
    cells = [
        cell
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=separator)
        for cell in row
    ]
    assert cells
    assert [cell for cell in cells if cell.startswith(("=", "+", "-", "@"))] == []


def test_csv_keeps_the_value_readable_with_the_semicolon():
    """Lu avec le point-virgule (Excel en français de Suisse, D-054) : seule une apostrophe est
    ajoutée devant le caractère de formule ; une virgule ordinaire ne change rien."""
    rows = [("2026-0005", date(2026, 12, 4), "Régie,=1+1", "Rue du Lac 3, 1000 Exempleville")]
    assert _csv_rows(spreadsheet.csv_bytes(COLUMNS[:4], rows))[1] == [
        "2026-0005",
        "04.12.2026",
        "Régie,'=1+1",
        "Rue du Lac 3, 1000 Exempleville",
    ]
    assert spreadsheet.csv_text("Dupont, Jean-Pierre") == "Dupont, Jean-Pierre"


def test_csv_with_no_row_has_its_headers():
    assert _csv_rows(spreadsheet.csv_bytes(COLUMNS, [])) == [list(COLUMNS)]


def _sheet(content: bytes):
    workbook = load_workbook(io.BytesIO(content))
    return workbook, workbook.active


def test_xlsx_has_the_headers_then_the_rows_with_real_dates():
    content = spreadsheet.xlsx_bytes(COLUMNS, ROWS)
    assert content.startswith(b"PK")
    workbook, sheet = _sheet(content)
    assert workbook.sheetnames == ["Suivi"]
    values = [[cell.value for cell in row] for row in sheet.iter_rows()]
    assert values[0] == list(COLUMNS)
    assert values[1][0] == "2026-0002"
    assert values[1][1] == datetime(2026, 12, 14)
    assert values[1][2:] == [
        "Régie Zürich & Fils ; « Genève »",
        "Rue du Lac 3, 1000 Exempleville\nLogement A, étage 1",
        "Terminée",
        None,
    ]
    assert values[2][5] == "FA-555"
    assert len(values) == 3
    date_cell = sheet["B2"]
    assert date_cell.is_date
    assert date_cell.number_format == "DD.MM.YYYY"


def test_xlsx_is_ready_to_read_and_sort():
    # Les colonnes de la vue de suivi depuis F1 : l'objet après la date (FR-029).
    columns = (*COLUMNS[:2], "Objet", *COLUMNS[2:])
    rows = [(*row[:2], "Fuite sous l'évier", *row[2:]) for row in ROWS]
    _, sheet = _sheet(spreadsheet.xlsx_bytes(columns, rows))
    assert all(cell.font.bold for cell in sheet[1])
    assert sheet.freeze_panes == "A2"
    assert sheet.auto_filter.ref == "A1:G3"
    assert sheet["E2"].alignment.wrap_text
    assert sheet.column_dimensions["E"].width >= 40
    assert sheet.column_dimensions["C"].width >= 32


def test_xlsx_never_holds_a_formula():
    rows = [("2026-0003", date(2026, 12, 2), "=1+1", "@SUM(A1)\nCave", "+41 00", "-2")]
    _, sheet = _sheet(spreadsheet.xlsx_bytes(COLUMNS, rows))
    cells = [cell for row in sheet.iter_rows() for cell in row]
    assert all(cell.data_type != "f" for cell in cells)
    assert [cell.value for cell in sheet[2]][2:] == ["'=1+1", "'@SUM(A1)\nCave", "'+41 00", "'-2"]
    assert all(cell.data_type == "s" for cell in sheet[2] if cell.column != 2)


def test_xlsx_properties_name_no_person():
    workbook, _ = _sheet(spreadsheet.xlsx_bytes(COLUMNS, ROWS))
    assert workbook.properties.creator == "Fildeau"
    assert workbook.properties.title == "Suivi des interventions"
    assert workbook.properties.lastModifiedBy in (None, "Fildeau")


def test_xlsx_with_no_row_has_its_headers():
    _, sheet = _sheet(spreadsheet.xlsx_bytes(COLUMNS, []))
    assert [[cell.value for cell in row] for row in sheet.iter_rows()] == [list(COLUMNS)]
    assert sheet.auto_filter.ref == "A1:F1"


def test_file_name_carries_only_the_day():
    assert spreadsheet.filename("xlsx", date(2026, 12, 14)) == "suivi-2026-12-14.xlsx"
    assert spreadsheet.filename("csv", date(2027, 1, 5)) == "suivi-2027-01-05.csv"


# Heures (lot F6, D-269) : titres, largeurs et nombres, les exports existants inchangés ----------


def test_defaults_keep_the_existing_exports_identical():
    plain = spreadsheet.xlsx_bytes(COLUMNS, ROWS)
    named = spreadsheet.xlsx_bytes(
        COLUMNS,
        ROWS,
        sheet_title=spreadsheet.SHEET_TITLE,
        title=spreadsheet.DOCUMENT_TITLE,
        widths=spreadsheet.WIDTHS,
    )
    first, second = _sheet(plain), _sheet(named)
    assert first[0].sheetnames == second[0].sheetnames == ["Suivi"]
    assert [[c.value for c in row] for row in first[1].iter_rows()] == [
        [c.value for c in row] for row in second[1].iter_rows()
    ]
    assert spreadsheet.csv_bytes(COLUMNS, ROWS) == spreadsheet.csv_bytes(COLUMNS, list(ROWS))


def test_a_decimal_is_an_exact_number_shown_with_two_decimals():
    hours = Decimal(20) / Decimal(60)
    content = spreadsheet.xlsx_bytes(
        ("Jour", "Heures"),
        [(date(2026, 12, 1), Decimal("8.5")), (date(2026, 12, 2), hours)],
        sheet_title="Heures 2026-12",
        title="Heures 12.2026",
        widths=(12, 10),
    )
    workbook, sheet = _sheet(content)
    assert workbook.sheetnames == ["Heures 2026-12"]
    assert workbook.properties.title == "Heures 12.2026"
    assert sheet["B2"].value == 8.5 and sheet["B2"].number_format == "0.00"
    assert sheet["B3"].data_type == "n"
    assert abs(sheet["B3"].value - 1 / 3) < 1e-12
    assert sheet.column_dimensions["B"].width == 10


def test_a_decimal_has_two_decimals_and_a_point_in_the_csv():
    assert spreadsheet.cell_text(Decimal(20) / Decimal(60)) == "0.33"
    assert spreadsheet.csv_text(Decimal("8.5")) == "8.50"
    content = spreadsheet.csv_bytes(("Heures",), [(Decimal("1.5"),), (Decimal(0),)])
    assert _csv_rows(content) == [["Heures"], ["1.50"], ["0.00"]]
