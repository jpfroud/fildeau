"""Carte « Heures – <mois> » de la fiche d'un employé (lot F6, spec 015, s1-14, FR-036).

Les employés ne connaissent pas l'app des heures (frontière staff ← timesheets,
tests/test_boundaries.py) : elle inscrit au démarrage un fournisseur qui rend la carte du mois
en cours d'une personne suivie (heures effectuées, heures supplémentaires) et l'adresse de sa
fiche des heures.

Sans fournisseur inscrit : pas de carte, comme avant le lot F6.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class MonthHours:
    """« Heures – décembre 2026 », « 96 h », « + 6 h » et l'adresse de la fiche des heures."""

    title: str
    worked: str
    extra: str
    url: str

    @property
    def has_extra(self) -> bool:
        """Vrai s'il y a des heures en plus (« + 6 h ») : elles seules sont en vert."""
        return self.extra.startswith("+")


class EmptyProvider:
    """Sans app des heures : aucune carte."""

    def month_card(self, person, now: datetime) -> MonthHours | None:
        return None


EMPTY = EmptyProvider()
_providers: list = []


def register(found) -> object:
    """Appelée au démarrage par l'app des heures (un seul fournisseur)."""
    if found not in _providers:
        _providers[:] = [found]
    return found


def provider():
    return _providers[0] if _providers else EMPTY


def month_card(person, now: datetime) -> MonthHours | None:
    return provider().month_card(person, now)


@contextmanager
def use(found=None) -> Iterator[None]:
    """Remplace le fournisseur le temps d'un bloc ; sans argument, aucun (tests du lot F4)."""
    saved = list(_providers)
    _providers[:] = [found] if found is not None else []
    try:
        yield
    finally:
        _providers[:] = saved
