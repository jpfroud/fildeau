"""Aides des tests des tableaux (lot F15) : données fictives, lecture des fichiers exportés et
recherche des fuites vers le Bureau.

Noms fictifs seulement (« Exemple Sanitaire SA », « Sacha Exemple », « Noé Rivière »,
« Camille Exemple »). Les montants de rentabilité et le coût horaire sont des valeurs choisies
pour ne paraître nulle part ailleurs : les tests de fuite les cherchent sous toutes leurs
écritures suisses, dans les pages et dans les fichiers.
"""

import csv
import io
from decimal import Decimal

from openpyxl import load_workbook

from tests import pages
from tests.worksites.test_finance_access import amount_texts

# Ce que le Bureau ne reçoit jamais (FR-004, SC-005, TM-085) : le mot, quelle que soit sa casse.
PROFIT_WORDS = ("Rentabilité", "Coût horaire")


def office_forbidden(*amounts: Decimal) -> tuple[str, ...]:
    """Mots et montants de la rentabilité (coût horaire, rentabilités) qu'aucune page ni aucun
    fichier du Bureau ne contient, dans toutes les écritures suisses."""
    return (*PROFIT_WORDS, *(text for amount in amounts for text in amount_texts(amount)))


def assert_no_office_leak(content: str, amounts, where) -> None:
    pages.assert_absent(content, office_forbidden(*amounts), where)
    pages.assert_absent(content, [word.lower() for word in PROFIT_WORDS], where, ignore_case=True)


def sheet_rows(data: bytes) -> list[tuple]:
    """Lignes de la première feuille d'un fichier .xlsx, valeurs telles que le tableur les lit."""
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        return [tuple(row) for row in book.worksheets[0].iter_rows(values_only=True)]
    finally:
        book.close()


def csv_rows(data: bytes) -> list[list[str]]:
    """Lignes d'un fichier CSV exporté (UTF-8 avec marque, séparateur « ; »)."""
    text = data.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text), delimiter=";"))


def file_text(rows) -> str:
    """Toutes les cellules d'un fichier, à la suite, pour y chercher un mot ou un montant."""
    return "\n".join("\t".join("" if cell is None else str(cell) for cell in row) for row in rows)
