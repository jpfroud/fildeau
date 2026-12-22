"""Adresse de l'immeuble lue dans un bon (FR-011, D-173)."""

import re
from dataclasses import dataclass

from apps.directory import normalize
from apps.directory.models import Requester

from .words import lines_of

_STREET = re.compile(
    r"\b((?:rue|avenue|av|chemin|ch|chem|route|rte|boulevard|bd|boul|place|pl|quai|"
    r"promenade|prom|all[ée]e|impasse|imp|passage|sentier|ruelle|rampe|square|esplanade|"
    r"cours|clos|parc|voie|mont[ée]e|faubourg|fbg|cit[ée]|carrefour)\.? [^\d,;:()]{1,60}?)"
    r",? (\d{1,4}(?: ?(?:bis|ter|[a-z]))?)\b",
    re.IGNORECASE,
)
_PLACE = re.compile(
    r"(?<![\d-])(?:ch-)?([1-9]\d{3}) ([^\W\d_][\w'’.-]*(?: [^\W\d_][\w'’.-]*){0,3})", re.I
)
# NPA cherché juste après le numéro de la rue (ou au début de la ligne suivante).
PLACE_WINDOW = 60
_PLACE_STOP = frozenset({"tel", "tél", "téléphone", "telephone", "fax", "e-mail", "email",
                         "www", "case", "cp", "suisse", "switzerland"})  # fmt: skip
NEAR_WORDS = frozenset({
    "immeuble", "adresse", "lieu", "objet", "concerne", "batiment", "logement", "appartement",
})  # fmt: skip


@dataclass
class Address:
    street: str
    number: str
    postal_code: str
    city: str
    near: bool = False

    @property
    def key(self) -> str:
        return normalize.building_key(self.street, self.number, self.postal_code, self.city)


def _place(text: str) -> tuple[str, str] | None:
    match = _PLACE.search(text)
    if match is None:
        return None
    words = []
    for word in match.group(2).split():
        if normalize.text(word) in _PLACE_STOP or word.casefold() in _PLACE_STOP:
            break
        words.append(word)
    city = " ".join(words).strip(" .,-")
    return (match.group(1), city) if city else None


def addresses_in(lines: list[str]) -> list[Address]:
    """Adresses suisses « <voie> <nom> <numéro> », NPA et localité sur la ligne ou la suivante."""
    found = []
    for index, line in enumerate(lines):
        for match in _STREET.finditer(line):
            place = _place(line[match.end() : match.end() + PLACE_WINDOW])
            if place is None and index + 1 < len(lines):
                place = _place(lines[index + 1][:PLACE_WINDOW])
            if place is None:
                continue
            nearby = normalize.text(" ".join(lines[max(0, index - 1) : index + 1])).split()
            found.append(
                Address(
                    street=" ".join(match.group(1).split()).strip(" ,"),
                    number=match.group(2).replace(" ", ""),
                    postal_code=place[0],
                    city=place[1],
                    near=bool(NEAR_WORDS.intersection(nearby)),
                )
            )
    return found


def _requester_keys(requester: Requester | None) -> set[str]:
    if requester is None or not requester.address:
        return set()
    return {address.key for address in addresses_in(lines_of(requester.address))}


def choose_address(addresses: list[Address], requester: Requester | None) -> Address | None:
    """L'adresse de l'immeuble avant celle de la régie (FR-011) : d'abord près des mots
    « immeuble », « adresse », « objet »… ; jamais l'adresse de la régie proposée."""
    excluded = _requester_keys(requester)
    candidates = [address for address in addresses if address.key not in excluded]
    near = [address for address in candidates if address.near]
    return (near or candidates or [None])[0]
