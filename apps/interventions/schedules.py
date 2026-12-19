"""Jours de travail des intervenants, vus du planning (lot F6, spec 015, D-268, research.md R6).

Le planning ne connaît pas l'app des employés (frontière interventions ← staff,
tests/test_boundaries.py) : elle inscrit au démarrage un lecteur ``half_days(worker_ids, start,
end)`` qui lit, en une requête, les demi-journées de travail de ces personnes sur la période.

Sans lecteur inscrit, chacun travaille toutes les demi-journées : le planning garde ses règles
d'avant le lot F6 (tests de 002, F4 et F5).
"""

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class HalfDays:
    """Demi-journées travaillées d'une personne un jour donné."""

    morning: bool = True
    afternoon: bool = True

    @property
    def none(self) -> bool:
        """Aucune demi-journée travaillée ce jour-là."""
        return not self.morning and not self.afternoon


ALL = HalfDays()


class EveryHalfDay:
    """Sans réglage : toutes les demi-journées, pour chacun et chaque jour."""

    def of(self, worker_id: int, day: date) -> HalfDays:
        return ALL


Reader = Callable[[Iterable[int], date, date], object]

_readers: list[Reader] = []


def register(reader: Reader) -> Reader:
    """Appelée au démarrage par l'app des employés (un seul lecteur)."""
    if reader not in _readers:
        _readers[:] = [reader]
    return reader


def half_days(worker_ids: Iterable[int], start: date, end: date):
    """Objet dont ``of(worker_id, day)`` rend les demi-journées travaillées de ce jour."""
    if not _readers:
        return EveryHalfDay()
    return _readers[0](list(worker_ids), start, end)


@contextmanager
def use(*readers: Reader) -> Iterator[None]:
    """Remplace le lecteur le temps d'un bloc ; sans argument, toutes les demi-journées."""
    saved = list(_readers)
    _readers[:] = list(readers[:1])
    try:
        yield
    finally:
        _readers[:] = saved
