"""Ce que le tableau de bord sait de la rubrique « Documents » (lot F8, spec 016, D-282).

Le tableau de bord ne connaît pas l'app des documents (frontière interventions ← documents,
tests/test_boundaries.py) : elle inscrit au démarrage un fournisseur qui rend la troisième
tuile de la maquette s1-13, « Documents récents » (nombre de documents rangés des sept
derniers jours et adresse de la vue « Documents » ainsi filtrée), et le bloc du bas (les trois
derniers documents rangés). Les adresses viennent du fournisseur : aucun gabarit du tableau de
bord ne nomme une route de la rubrique.

Sans fournisseur inscrit, un fournisseur vide : le tableau de bord garde son état du lot F5
(« À planifier » en troisième tuile, cadre « Bientôt » à la place du bloc).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from .extensions import Box


@dataclass(frozen=True)
class OfficeLibrary:
    """Tuile et bloc « Documents récents » du tableau de bord du bureau (data-model.md)."""

    recent: int = 0  # documents rangés des sept derniers jours (vue « Documents »)
    recent_url: str = ""  # vue « Documents » filtrée sur les sept derniers jours
    recent_box: Box | None = None  # « Documents récents » : trois rangées et « Voir tout »

    @property
    def active(self) -> bool:
        """Vrai dès qu'une app des documents est inscrite (sa tuile remplace « À planifier »)."""
        return bool(self.recent_url)


class EmptyProvider:
    """Sans app des documents : aucune tuile, aucun bloc."""

    def office(self, user, today: date) -> OfficeLibrary:
        return OfficeLibrary()


EMPTY = EmptyProvider()
_providers: list = []


def register(found) -> object:
    """Appelée au démarrage par l'app des documents (un seul fournisseur)."""
    if found not in _providers:
        _providers[:] = [found]
    return found


def provider():
    """Le fournisseur inscrit, sinon le fournisseur vide."""
    return _providers[0] if _providers else EMPTY


@contextmanager
def use(found=None) -> Iterator[None]:
    """Remplace le fournisseur le temps d'un bloc ; sans argument, aucune rubrique (tests)."""
    saved = list(_providers)
    _providers[:] = [found] if found is not None else []
    try:
        yield
    finally:
        _providers[:] = saved
