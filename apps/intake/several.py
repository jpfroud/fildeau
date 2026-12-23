"""Plusieurs bons dans un seul PDF (recette du 22.12.2026, R01-8, D-755).

Une régie met parfois deux bons dans un fichier, un par page. Chaque page qui écrit en haut un
autre numéro de bon en ouvre un ; une page sans numéro suit celle d'avant. Sans numéros clairs, le
PDF n'est jamais coupé : la page du bon dit seulement qu'il en contient peut-être plusieurs.
"""

from dataclasses import dataclass

from . import labels
from .places import read_addresses
from .proposals import reference_in
from .words import MAX_TEXT, PAGE, TITLE_LINES, prepared, work_part

READ_PAGES = 5  # pages lues au plus par ``pdftext`` : au-delà, le dernier bon serait incomplet


@dataclass(frozen=True)
class Bons:
    """``texts`` : le texte de chaque bon ; ``maybe`` : il y en a peut-être plusieurs."""

    texts: tuple[str, ...]
    maybe: bool = False


def _number(page: str) -> str:
    """Numéro du bon écrit en haut d'une page (« Bon de travail n° BT-2026-0042 »)."""
    text = prepared(page)
    for line, folded in list(zip(text.lines, text.folded, strict=True))[:TITLE_LINES]:
        if labels.BON_NUMBER.match(folded) and (number := reference_in([line])):
            return "".join(sign for sign in number.upper() if sign.isalnum())
    return ""


def _places(pages: list[str]) -> set[str]:
    """Adresses des travaux, lues page par page."""
    found = (read_addresses(prepared(work_part(page))).address for page in pages)
    return {f"{place.street} {place.number}".casefold() for place in found if place}


def bons_in(text: str, pages: int = 0) -> Bons:
    """Les bons d'un PDF ; ``pages`` : son nombre de pages, lues ou non."""
    parts = text.split(PAGE)
    if len(parts) < 2:
        return Bons((text,))
    numbers = [_number(part) for part in parts]
    groups: list[list[str]] = [[]]
    opened: list[str] = []
    for part, number in zip(parts, numbers, strict=True):
        if number and (not opened or number != opened[-1]):
            if opened:
                groups.append([])
            opened.append(number)
        groups[-1].append(part)
    if len(opened) < 2:
        return Bons((text,), maybe=len(_places(parts)) > 1)
    # Un numéro qui revient après un autre, ou des pages jamais lues : on ne sait pas où couper.
    if len(set(opened)) < len(opened) or pages > READ_PAGES or len(text) >= MAX_TEXT:
        return Bons((text,), maybe=True)
    return Bons(tuple(PAGE.join(group) for group in groups))
