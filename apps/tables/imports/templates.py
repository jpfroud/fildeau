"""Modèles de fichier à télécharger (US6, T037) : les colonnes de chaque sorte, une ligne
d'exemple fictive et les consignes. En .xlsx : feuille « Import », puis « Consignes » ; en
CSV (point-virgule, UTF-8 pour Excel) : les consignes sont sur la page d'import. La ligne
d'exemple laissée telle quelle est refusée à la vérification (``base.EXAMPLE``).
"""

import io

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from apps.exports import spreadsheet

from . import reading
from .base import Kind

FORMATS = ("xlsx", "csv")
EXAMPLE_LINE = "La ligne 2 est un exemple : remplacez-la par vos lignes."


# Le nombre de lignes vient de la lecture : le texte ne peut pas la contredire.
def _limits(rows: int) -> str:
    return f"Au plus {rows:_} lignes et 5 Mo, un fichier Excel ou CSV.".replace("_", "\u202f")


LIMITS = _limits(reading.MAX_ROWS)


def limits(kind: Kind) -> str:
    """Les limites d'un fichier de cette sorte (D-646 : une sorte lourde prend moins de lignes)."""
    return _limits(kind.max_rows)


def form_limits(kinds) -> str:
    """Sous le formulaire : la limite commune, et celle des sortes qui en prennent moins."""
    said = ", ".join(
        f"{kind.max_rows:_} pour « {kind.title} »"
        for kind in kinds
        if kind.max_rows < reading.MAX_ROWS
    ).replace("_", "\u202f")
    return LIMITS.replace(" lignes et ", f" lignes ({said}) et ") if said else LIMITS


def instructions(kind: Kind) -> list[str]:
    return [
        f"Modèle « {kind.title} » de Fildeau.",
        EXAMPLE_LINE,
        *kind.notes,
        f"Colonnes obligatoires : {', '.join(kind.required)}.",
        limits(kind),
    ]


def _example(kind: Kind) -> list[str]:
    return [column.example for column in kind.columns]


def xlsx(kind: Kind) -> bytes:
    book = Workbook()
    book.properties.creator = "Fildeau"
    sheet = book.active
    sheet.title = "Import"
    sheet.append(list(kind.declared))
    sheet.append(_example(kind))
    for index, column in enumerate(kind.columns, start=1):
        sheet.cell(row=1, column=index).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(index)].width = max(14, len(column.title) + 4)
    sheet.freeze_panes = "A2"
    notes = book.create_sheet("Consignes")
    notes.column_dimensions["A"].width = 100
    for line in instructions(kind):
        notes.append([line])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def content(kind: Kind, fmt: str) -> bytes:
    if fmt == "xlsx":
        return xlsx(kind)
    return spreadsheet.csv_bytes(kind.declared, [_example(kind)])


def filename(kind: Kind, fmt: str) -> str:
    return f"modele-{kind.slug}.{fmt}"
