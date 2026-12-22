"""Tableur et CSV de la liste filtrée (US6-1, CA-8, D-053, D-054).

Fonctions pures, sans Django : des en-têtes et des lignes en entrée, les octets du fichier en
sortie. Une valeur qui commencerait une formule (=, +, -, @, tabulation, retour chariot) reçoit
une apostrophe devant, dans le CSV comme dans le tableur, où elle est de plus écrite comme du
texte : un nom ou une adresse ne s'exécute jamais (OWASP, « CSV Injection »).

Le CSV peut aussi être lu avec la virgule ou la tabulation comme séparateur (Excel dans une
autre langue, autre tableur) : toutes ses valeurs sont entre guillemets, et un caractère de
formule après une virgule, une tabulation ou un saut de ligne, même précédé d'espaces ou de
guillemets, reçoit lui aussi une apostrophe (revue de sécurité de L6, B2, et revue de la PR 14,
D-066).

Les heures (lot F6, D-269) lisent aussi ce module, par cette seule porte : titres de la feuille
et du document, largeurs et cellules ``Decimal`` (un nombre au format ``0.00`` dans le tableur,
deux décimales et un point dans le CSV). Les valeurs par défaut gardent les exports existants à
l'identique. Les tableaux du bureau y ajoutent des nombres entiers (``int``, sans décimales) et
des durées (``Duration``, « 16:07 », additionnables dans le tableur), recette R55-2 et R55-3.
"""

import csv
import io
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
# Dans le CSV : un caractère de formule qui commencerait une cellule si le fichier était coupé
# aux virgules, aux tabulations ou aux sauts de ligne (B2), même après des guillemets : relu avec
# la virgule comme séparateur, le nom Régie,"=1+1, donnait une cellule =1+1 (revue de la PR 14).
AFTER_SEPARATOR = re.compile(r'([,\t\r\n][\s"]*)([=+\-@])')
# Caractères de contrôle qu'un fichier .xlsx (XML) ne peut pas contenir ; invisibles à l'écran.
UNWRITABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
DATE_FORMAT = "DD.MM.YYYY"
NUMBER_FORMAT = "0.00"
WHOLE_FORMAT = "0"
DURATION_FORMAT = "[h]:mm"
SHEET_TITLE = "Suivi"
DOCUMENT_TITLE = "Suivi des interventions"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV_TYPE = "text/csv; charset=utf-8"
# Largeurs des colonnes du tableur, en caractères (numéro, date, demandeur, adresse, état…).
WIDTHS = (12, 12, 40, 32, 48, 16, 22)
HEADER_FONT = Font(bold=True)
TOP = Alignment(vertical="top")
WRAPPED = Alignment(vertical="top", wrap_text=True)


@dataclass(frozen=True)
class Duration:
    """Durée en minutes, écrite « 16:07 » comme à l'écran ; une vraie durée dans le tableur."""

    minutes: int

    def __str__(self) -> str:
        sign = "-" if self.minutes < 0 else ""
        hours, rest = divmod(abs(self.minutes), 60)
        return f"{sign}{hours}:{rest:02d}"


type Cell = str | date | Decimal | int | Duration


def neutralize(value: str) -> str:
    """Apostrophe devant une valeur qu'un tableur prendrait pour une formule."""
    return f"'{value}" if value.startswith(FORMULA_STARTS) else value


def cell_text(value: Cell) -> str:
    """Valeur écrite : une date comme à l'écran (JJ.MM.AAAA), un nombre à deux décimales avec un
    point (« 8.50 »), un texte nettoyé puis neutralisé."""
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, Duration | int):
        return str(value)
    if isinstance(value, date):
        return f"{value:%d.%m.%Y}"
    return neutralize(UNWRITABLE.sub("", value))


def csv_text(value: Cell) -> str:
    """Valeur du CSV : comme dans le tableur, et neutralisée aussi après un séparateur (B2)."""
    if isinstance(value, Decimal | Duration | int):
        return cell_text(value)
    return AFTER_SEPARATOR.sub(r"\1'\2", cell_text(value))


def csv_bytes(columns: Sequence[str], rows: Iterable[Sequence[Cell]]) -> bytes:
    """CSV pour Excel en français : UTF-8 avec BOM, point-virgule, valeurs entre guillemets,
    fins de ligne CRLF."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n", quoting=csv.QUOTE_ALL)
    writer.writerow([csv_text(column) for column in columns])
    writer.writerows([csv_text(value) for value in row] for row in rows)
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")  # BOM : Excel lit l'UTF-8


def _cell(sheet, value: Cell, *, wrapped: bool) -> WriteOnlyCell:
    if isinstance(value, Decimal):
        cell = WriteOnlyCell(sheet, value=value)
        cell.number_format = NUMBER_FORMAT  # valeur exacte, affichée à deux décimales
    elif isinstance(value, Duration) and value.minutes >= 0:
        cell = WriteOnlyCell(sheet, value=timedelta(minutes=value.minutes))
        cell.number_format = DURATION_FORMAT  # additionnable : 16:07 + 0:53 = 17:00
    elif isinstance(value, int) and not isinstance(value, bool):
        cell = WriteOnlyCell(sheet, value=value)
        cell.number_format = WHOLE_FORMAT
    elif isinstance(value, date):
        cell = WriteOnlyCell(sheet, value=value)
        cell.number_format = DATE_FORMAT
    else:
        cell = WriteOnlyCell(sheet, value=cell_text(value) or None)
        if cell.value is not None:
            cell.data_type = "s"  # toujours du texte, jamais une formule
    cell.alignment = WRAPPED if wrapped else TOP
    return cell


def xlsx_bytes(
    columns: Sequence[str],
    rows: Iterable[Sequence[Cell]],
    *,
    sheet_title: str = SHEET_TITLE,
    title: str = DOCUMENT_TITLE,
    widths: Sequence[int] = WIDTHS,
) -> bytes:
    """Tableur d'une feuille (« Suivi » par défaut) : en-têtes figés avec filtre, dates
    triables, nombres additionnables."""
    workbook = Workbook(write_only=True)
    workbook.properties.creator = "Fildeau"
    workbook.properties.lastModifiedBy = "Fildeau"
    workbook.properties.title = title
    sheet = workbook.create_sheet(sheet_title)
    # Avant la première ligne : le mode d'écriture en continu écrit d'abord la vue et les colonnes.
    sheet.freeze_panes = "A2"
    for index, width in enumerate(widths[: len(columns)], start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    header = []
    for column in columns:
        cell = WriteOnlyCell(sheet, value=cell_text(column))
        cell.font = HEADER_FONT
        header.append(cell)
    sheet.append(header)
    count = 0
    for row in rows:
        sheet.append([_cell(sheet, value, wrapped="\n" in str(value)) for value in row])
        count += 1
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{count + 1}"
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def filename(extension: str, day: date) -> str:
    """« suivi-AAAA-MM-JJ.xlsx » : le jour de l'export, jamais un filtre ni un nom."""
    return f"suivi-{day:%Y-%m-%d}.{extension}"
