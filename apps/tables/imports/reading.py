"""Lecture d'un fichier d'import (US6, research.md R5, D-349, revue R3 et R7, TM-087).

.xlsx ou CSV seulement. Un .xlsx est contrôlé comme archive avant d'être ouvert (200 éléments
et 50 Mo décompressés au plus), puis lu par openpyxl (lecture seule, valeurs calculées,
première feuille, classeur fermé) ; openpyxl lit son XML par defusedxml. Un CSV est lu en
UTF-8, avec ou sans marque, sinon en Windows-1252, avec le séparateur de sa ligne de titres et
les guillemets à la manière d'Excel. Titres cherchés dans les dix premières lignes remplies, un
titre au-dessus du tableau ne gêne donc pas (constat R56-12, D-734) ; lignes vides ignorées ;
lecture arrêtée après 1 000 lignes vides de suite (dit à l'aperçu) ; 5 000 lignes de données au
plus. Mémoire et durée bornées quel que soit le fichier (revue GStack du lot F15) : 50 colonnes
lues au plus (un modèle en a 12), sans quoi une cellule en colonne XFD faisait de chaque ligne
16 384 cellules, et 10 000 lignes vides en tout. Toute erreur de lecture devient ``Unreadable``,
dont le message en français est montré tel quel ; le journal du serveur ne note que la classe de
l'erreur, aucun contenu.
"""

import codecs
import csv
import io
import logging
import zipfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from itertools import islice
from pathlib import PurePath

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from . import values

logger = logging.getLogger(__name__)

MAX_ROWS = 5_000
MAX_BLANK_RUN = 1_000
MAX_MEMBERS = 200
MAX_UNZIPPED = 50 * 1024 * 1024
MAX_COLUMNS = 50
MAX_BLANKS = 10_000
HEAD_LINES = 10  # lignes remplies où les titres sont cherchés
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
EMPTY = "Ce fichier est vide : il lui faut une ligne de titres, puis une ligne par fiche."
BLANKS = (
    f"Ce fichier a plus de {MAX_BLANKS:_} lignes vides : supprimez-les, puis envoyez-le de nouveau."
).replace("_", "\u202f")
TOO_MANY = f"Ce fichier a plus de {MAX_ROWS:,} lignes : partagez-le en plusieurs fichiers.".replace(
    ",", "\u202f"
)


class Unreadable(Exception):
    """Fichier illisible ou mal formé ; le message, en français, est montré tel quel."""


class Missing(Unreadable):
    """Il manque des colonnes obligatoires : le modèle est proposé avec le message (D-734)."""


# Ce que vaut une ligne comme ligne de titres : plus c'est grand, plus elle en a de connus.
Rank = Callable[[Sequence[str]], int]


def first_line(titles: Sequence[str]) -> int:
    """Sans rien savoir des titres attendus : la première ligne remplie."""
    return 0


@dataclass(frozen=True)
class Sheet:
    headings: tuple[str, ...]  # titres tels qu'écrits dans le fichier
    rows: tuple[tuple[int, tuple], ...]  # (numéro de ligne du fichier, cellules) sous les titres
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
        # La taille que le fichier annonce peut être fausse : trop courte, des lignes et des
        # colonnes se perdaient sans un mot (D-890). Lu tel quel, borné ici et par ``_sheet``.
        width = min(sheet.max_column or 0, MAX_COLUMNS)
        sheet.reset_dimensions()
        for cells in sheet.iter_rows(max_col=MAX_COLUMNS, values_only=True):
            filled = len(cells)
            while filled > width and cells[filled - 1] is None:
                filled -= 1
            yield cells[:filled]
    finally:
        book.close()


def _decoded(content: bytes) -> str:
    if content.startswith(codecs.BOM_UTF8):
        return content[len(codecs.BOM_UTF8) :].decode("utf-8")
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("cp1252")


def _separator(text: str, rank: Rank) -> str:
    """Celui de la première ligne remplie, sauf si l'autre fait lire plus de titres connus dans les
    premières lignes : un titre au-dessus du tableau ne décide pas."""
    head = list(islice((line for line in text.splitlines() if line.strip()), HEAD_LINES))
    first = head[0] if head else ""
    usual, other = (";", ",") if first.count(";") >= first.count(",") else (",", ";")

    def read(separator: str) -> int:
        # Un titre n'a ni guillemet ouvert ni saut de ligne : chaque ligne se lit seule.
        return max((rank(_titles(line.split(separator))) for line in head), default=0)

    return other if read(other) > read(usual) else usual


def _csv(content: bytes, rank: Rank) -> Iterator[tuple]:
    text = _decoded(content)
    if "\0" in text:
        # Aucun texte n'en contient, et la base les refuse (D-558). Le cas courant : « Texte
        # Unicode » d'Excel (UTF-16), que ce lecteur ne lit pas.
        raise Unreadable(ENCODING)
    lines = csv.reader(io.StringIO(text, newline=""), delimiter=_separator(text, rank))
    try:
        yield from (tuple(row[:MAX_COLUMNS]) for row in lines)
    except csv.Error:
        raise Unreadable(CELL) from None


def _blank(cell) -> bool:
    return cell is None or (isinstance(cell, str) and not cell.strip())


def _titles(cells: Sequence) -> tuple[str, ...]:
    return tuple(values.text(cell).strip('"') for cell in cells[:MAX_COLUMNS])


def _sheet(lines: Iterator[tuple], rank: Rank) -> Sheet:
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
            rows.append((number, tuple(cells)))
            if len(rows) > MAX_ROWS + HEAD_LINES:
                raise Unreadable(TOO_MANY)
    if not rows:
        raise Unreadable(EMPTY)
    head = [tuple(values.text(cell) for cell in cells) for _number, cells in rows[:HEAD_LINES]]
    ranks = [rank(titles) for titles in head]
    at = ranks.index(max(ranks))  # la première des meilleures
    below = tuple(rows[at + 1 :])
    if len(below) > MAX_ROWS:
        raise Unreadable(TOO_MANY)
    return Sheet(head[at], below, stopped)


def read(name: str, content: bytes, rank: Rank = first_line) -> Sheet:
    """Les titres et les lignes du fichier ; illisible : ``Unreadable`` avec la raison."""
    extension = PurePath(name.lower()).suffix
    if extension not in {".xlsx", ".csv"}:
        raise Unreadable(SAVE_AS)
    try:
        lines = _xlsx(content) if extension == ".xlsx" else _csv(content, rank)
        return _sheet(lines, rank)
    except Unreadable:
        raise
    except Exception as error:  # noqa: BLE001 : toute erreur de lecture devient un message
        logger.warning("Fichier d'import illisible : %s", type(error).__name__)
        raise Unreadable(BROKEN) from None


# Les colonnes attendues : chaque titre du modèle, avec les autres noms sous lesquels on l'écrit.
Names = Mapping[str, Sequence[str]]


def title_key(title: str) -> str:
    """Un titre comparé sans majuscules, accents ni signe final : « Tél. : » vaut « tel »."""
    return values.heading(title).strip(" .:*")


def known(names: Names) -> dict[str, tuple[int, str]]:
    """Chaque nom connu : sa préférence (0, le titre du modèle) et la colonne qu'il désigne."""
    return {
        title_key(name): (place, title)
        for title, others in names.items()
        for place, name in enumerate((title, *others))
    }


def ranked(names: Names, required: Sequence[Sequence[str]]) -> Rank:
    """Les titres : la première ligne qui a toutes les colonnes obligatoires, sinon celle qui a le
    plus de titres connus."""
    wanted = known(names)

    def rank(titles: Sequence[str]) -> int:
        found = {wanted[title_key(t)][1] for t in titles if title_key(t) in wanted}
        return MAX_COLUMNS + 1 if not absent(found, required) else len(found)

    return rank


def absent(found, required: Sequence[Sequence[str]]) -> list[str]:
    """Les colonnes obligatoires qui manquent ; chacune peut avoir une remplaçante (« Adresse »
    pour « Rue »)."""
    return [names[0] for names in required if not set(names) & set(found)]


def match(
    headings: Sequence[str], names: Names, required: Sequence[Sequence[str]]
) -> dict[str, list[int]]:
    """Où se lit chaque colonne attendue : souvent une place, plusieurs quand le fichier a deux
    colonnes pour elle (« Téléphone » et « Natel »), la préférée d'abord. Un titre en double ou une
    colonne obligatoire absente : erreur du fichier, qui nomme la colonne."""
    wanted, seen = known(names), set()
    found: dict[str, list[tuple[int, int]]] = {}
    for index, title in enumerate(headings):
        key = title_key(title)
        if key not in wanted:
            continue
        if key in seen:
            raise Unreadable(f"La colonne « {title} » est là deux fois.")
        seen.add(key)
        place, column = wanted[key]
        found.setdefault(column, []).append((place, index))
    missing = absent(found, required)
    if missing:
        one = f"Colonne obligatoire absente : « {missing[0]} »."
        several = [f"« {title} »" for title in missing]
        some = f"Colonnes obligatoires absentes : {', '.join(several[:-1])} et {several[-1]}."
        raise Missing(some if missing[1:] else one)
    return {column: [index for _, index in sorted(places)] for column, places in found.items()}


def left_out(sheet: Sheet, places: Mapping[str, Sequence[int]]) -> list[str]:
    """Les colonnes que l'import ne lit pas, nommées comme dans le fichier ; une colonne sans titre
    compte seulement si une ligne y a quelque chose."""
    read_ones = {index for indexes in places.values() for index in indexes}
    width = max((len(cells) for _number, cells in sheet.rows), default=0)
    names = []
    for index in range(max(width, len(sheet.headings))):
        title = sheet.headings[index] if index < len(sheet.headings) else ""
        if index in read_ones:
            continue
        if title:
            names.append(f"« {values.cut(title, values.QUOTED)} »")
        elif any(len(cells) > index and not _blank(cells[index]) for _number, cells in sheet.rows):
            names.append(f"la colonne {get_column_letter(index + 1)} (sans titre)")
    return names
