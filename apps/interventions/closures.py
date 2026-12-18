"""Jours fermés de l'entreprise pour le planning : jours fériés observés et fermetures (lot F4).

Le planning ne connaît pas l'app des employés (frontière interventions ← staff,
tests/test_boundaries.py) : celle-ci inscrit au démarrage une fonction qui rend, pour une
période, le nom de chaque jour fermé et si les jours fériés sont connus (canton choisi).

Contrat avec le planning (spec 010, FR-015 ; plan.md, R3) :

- un jour fermé est « Fermé · nom » (mois, semaine, jour), jamais « Disponible » ;
- tant que les jours fériés ne sont pas connus, personne n'est « Disponible » ;
- sans lecteur inscrit, aucun jour n'est fermé et les jours fériés sont réputés connus : le
  planning garde alors exactement ses règles d'avant le lot F4 (tests de 002, R7).
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class ClosedDays:
    """Jours fermés d'une période : nom de chaque jour (« Ascension », « Fermeture d'été »)."""

    days: dict[date, str] = field(default_factory=dict)
    known: bool = True  # faux tant que la Direction n'a pas choisi le canton

    def name(self, day: date) -> str:
        return self.days.get(day, "")


Reader = Callable[[date, date], ClosedDays]

_readers: list[Reader] = []


def register(reader: Reader) -> Reader:
    """Appelée au démarrage par l'app qui tient le calendrier (une seule fois par fonction)."""
    if reader not in _readers:
        _readers.append(reader)
    return reader


def closed_days(start: date, end: date) -> ClosedDays:
    """Jours fermés entre ``start`` et ``end`` (inclus) ; une lecture par lecteur inscrit."""
    days: dict[date, str] = {}
    known = True
    for reader in _readers:
        found = reader(start, end)
        for day, name in found.days.items():
            days.setdefault(day, name)
        known = known and found.known
    return ClosedDays(days, known)


@contextmanager
def use(*readers: Reader) -> Iterator[None]:
    """Remplace les lecteurs le temps d'un bloc : sans argument, aucun jour fermé (tests de 002)."""
    saved = list(_readers)
    _readers[:] = readers
    try:
        yield
    finally:
        _readers[:] = saved
