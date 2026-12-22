"""Lecture d'un fichier d'import (US6, research.md R5, D-349, revue R3 et R7, TM-087).

.xlsx ou CSV seulement. Un .xlsx est contrôlé comme archive avant d'être ouvert (200 éléments
et 50 Mo décompressés au plus), puis lu par openpyxl (lecture seule, valeurs calculées,
première feuille, classeur fermé) ; openpyxl lit son XML par defusedxml. Un CSV est lu en
UTF-8, avec ou sans marque, sinon en Windows-1252, avec le séparateur de sa ligne de titres et
les guillemets à la manière d'Excel. Titres sur la première ligne non vide ; lignes vides
ignorées ; lecture arrêtée après 1 000 lignes vides de suite (dit à l'aperçu) ; 5 000 lignes
de données au plus. Mémoire et durée bornées quel que soit le fichier (revue GStack du lot
F15) : 50 colonnes lues au plus (un modèle en a 11), sans quoi une cellule en colonne XFD
faisait de chaque ligne 16 384 cellules, et 10 000 lignes vides en tout. Toute erreur de
lecture devient ``Unreadable``, dont le message en français est montré tel quel ; le journal
du serveur ne note que la classe de l'erreur, aucun contenu.
"""

import codecs
import csv
import io
import logging
import zipfile
from collections.abc import Iterator, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import PurePath

from openpyxl import load_workbook

from . import values

logger = logging.getLogger(__name__)

MAX_ROWS = 5_000
MAX_BLANK_RUN = 1_000
MAX_MEMBERS = 200
MAX_UNZIPPED = 50 * 1024 * 1024
MAX_COLUMNS = 50
MAX_BLANKS = 10_000
SAVE_AS = "Enregistrez le fichier en .xlsx (Excel) ou en CSV, puis envoyez-le de nouveau."
BROKEN = (
    "Ce fichier ne se lit pas : il est peut-être abîmé ou protégé par un mot de passe. "
    "Enregistrez-le de nouveau en .xlsx ou en CSV."
)
ARCHIVE = "Ce fichier .xlsx est trop gros une fois ouvert : gardez moins de lignes ou de feuilles."
CELL = "Une cellule du CSV est trop longue ou ses guillemets ne sont pas fermés."
ENCODING = (
    "Les caractères de ce fichier ne se lisent pas : enregistrez-le de nouveau en .xlsx (Excel) "
    "ou en « CSV UTF-8 »."
)
EMPTY = "Ce fichier est vide : la première ligne doit porter les titres des colonnes."
BLANKS = (
    f"Ce fichier a plus de {MAX_BLANKS:_} lignes vides : supprimez-les, puis envoyez-le de nouveau."
).replace("_", "\u202f")
TOO_MANY = f"Ce fichier a plus de {MAX_ROWS:,} lignes : partagez-le en plusieurs fichiers.".replace(
    ",", "\u202f"
)


class Unreadable(Exception):
    """Fichier illisible ou mal formé ; le message, en français, est montré tel quel."""


@dataclass(frozen=True)
class Sheet:
    headings: tuple[str, ...]  # titres tels qu'écrits dans le fichier
    rows: tuple[tuple[int, tuple], ...]  # (numéro de ligne du fichier, cellules)
    stopped: bool = False  # lecture arrêtée après 1 000 lignes vides de suite


def _check_archive(content: bytes) -> None:
    try:
        members = zipfile.ZipFile(io.BytesIO(content)).infolist()
    except zipfile.BadZipFile:
        raise Unreadable(BROKEN) from None
    if len(members) > MAX_MEMBERS or sum(member.file_size for member in members) > MAX_UNZIPPED:
        raise Unreadable(ARCHIVE)


def _xlsx(content: bytes) -> Iterator[tuple]:
    _check_archive(content)
    book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        sheet = book.worksheets[0]
        # Largeur de la feuille annoncée par le fichier, bornée : chaque ligne lue a
        # autant de cellules (au-delà, openpyxl ne garde rien).
        width = min(sheet.max_column or MAX_COLUMNS, MAX_COLUMNS)
        yield from sheet.iter_rows(max_col=width, values_only=True)
    finally:
        book.close()


def _decoded(content: bytes) -> str:
    if content.startswith(codecs.BOM_UTF8):
        return content[len(codecs.BOM_UTF8) :].decode("utf-8")
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("cp1252")


def _csv(content: bytes) -> Iterator[tuple]:
    text = _decoded(content)
    if "\0" in text:
        # Aucun texte n'en contient, et la base les refuse (D-558). Le cas courant : « Texte
        # Unicode » d'Excel (UTF-16), que ce lecteur ne lit pas.
        raise Unreadable(ENCODING)
    first = next((line for line in text.splitlines() if line.strip()), "")
    separator = ";" if first.count(";") >= first.count(",") else ","
    try:
        yield from (
            tuple(row[:MAX_COLUMNS])
            for row in csv.reader(io.StringIO(text, newline=""), delimiter=separator)
        )
    except csv.Error:
        raise Unreadable(CELL) from None


def _blank(cell) -> bool:
    return cell is None or (isinstance(cell, str) and not cell.strip())


def _sheet(lines: Iterator[tuple]) -> Sheet:
    headings: tuple[str, ...] | None = None
    rows: list[tuple[int, tuple]] = []
    blank_run, blanks, stopped = 0, 0, False
    with closing(lines):
        for number, cells in enumerate(lines, start=1):
            if all(_blank(cell) for cell in cells):
                blank_run += 1
                blanks += 1
                if blank_run >= MAX_BLANK_RUN:
                    stopped = True
                    break
                if blanks > MAX_BLANKS:
                    raise Unreadable(BLANKS)
                continue
            blank_run = 0
            if headings is None:
                headings = tuple(values.text(cell) for cell in cells)
            elif len(rows) == MAX_ROWS:
                raise Unreadable(TOO_MANY)
            else:
                rows.append((number, tuple(cells)))
    if headings is None:
        raise Unreadable(EMPTY)
    return Sheet(headings, tuple(rows), stopped)


def read(name: str, content: bytes) -> Sheet:
    """Les titres et les lignes du fichier ; illisible : ``Unreadable`` avec la raison."""
    extension = PurePath(name.lower()).suffix
    if extension not in {".xlsx", ".csv"}:
        raise Unreadable(SAVE_AS)
    try:
        return _sheet(_xlsx(content) if extension == ".xlsx" else _csv(content))
    except Unreadable:
        raise
    except Exception as error:  # noqa: BLE001 : toute erreur de lecture devient un message
        logger.warning("Fichier d'import illisible : %s", type(error).__name__)
        raise Unreadable(BROKEN) from None


def match(
    headings: Sequence[str], declared: Sequence[str], required: Sequence[str]
) -> dict[str, int]:
    """Position de chaque colonne déclarée ; titre inconnu, en double ou colonne obligatoire
    absente : erreur du fichier, qui nomme la colonne."""
    wanted = {values.heading(title): title for title in declared}
    found: dict[str, int] = {}
    for index, title in enumerate(headings):
        if not title:
            continue
        column = wanted.get(values.heading(title))
        if column is None:
            names = ", ".join(f"« {name} »" for name in declared)
            raise Unreadable(f"Colonne inconnue : « {title} ». Les colonnes possibles : {names}.")
        if column in found:
            raise Unreadable(f"La colonne « {column} » est là deux fois.")
        found[column] = index
    missing = [title for title in required if title not in found]
    if missing:
        names = ", ".join(f"« {title} »" for title in missing)
        raise Unreadable(f"Colonne obligatoire absente : {names}.")
    return found
