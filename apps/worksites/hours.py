"""Heures d'un chantier, vues du panneau du bureau (lot F6, spec 015, D-264, research.md R7).

Les chantiers ne connaissent pas l'app des heures (frontière worksites ← timesheets,
tests/test_boundaries.py) : elle inscrit au démarrage un fournisseur qui rend, pour un
chantier, le total de ses heures jusqu'à maintenant et la part de chaque personne. Le panneau
du bureau et le tableau « Chantiers » (lot F15, lecture groupée ``many``) seuls le montrent
(D-221), jamais le terrain.

Sans fournisseur inscrit : rien, et le panneau garde son contenu d'avant le lot F6.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime

from apps.core.templatetags.texts import de


@dataclass(frozen=True)
class LeftOut:
    """Une personne dont des jours prévus sur le chantier ne comptent pas : sa fiche n'a pas de
    date d'entrée, ses heures partent de la création de son compte, ``since`` (R37-1, D-675).
    ``edit_url`` : sa fiche, que la Direction complète."""

    name: str
    since: date
    edit_url: str

    @property
    def text(self) -> str:
        return (
            f"Les jours {de(self.name)} avant le {self.since:%d.%m.%Y} ne sont pas comptés : "
            "sa date d'entrée manque."
        )


@dataclass(frozen=True)
class WorkedDay:
    """Un jour d'une personne sur un chantier (R17-1, D-683) : « 6 h 30 », et ce qui l'explique
    (« 1 h 30 d'intervention retirée », « journée partagée entre 2 chantiers »)."""

    day: date
    minutes: int
    text: str
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class WorksiteHours:
    """« 22 h 30 » en tout, et (nom, « 7 h 30 ») par personne, par nom.

    ``minutes`` (lot F7, D-337) : le même total, en minutes entières, pour le budget d'heures
    et la rentabilité. ``None`` par défaut : un fournisseur qui ne le donne pas laisse le
    suivi financier écrire « Heures pas disponibles », jamais 0 h (revue technique, 1.4).
    ``left_out`` : les personnes dont des jours manquent à ce total, par nom (D-675).
    ``days`` : les jours comptés de chacune, dans l'ordre de ``people`` ; ils font exactement ses
    heures (D-683).
    """

    total: str
    people: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    minutes: int | None = None
    left_out: tuple[LeftOut, ...] = ()
    days: tuple[tuple[WorkedDay, ...], ...] = field(default=(), compare=False, repr=False)

    @property
    def rows(self) -> tuple[tuple[str, str, tuple[WorkedDay, ...]], ...]:
        """(nom, « 7 h 30 », ses jours) ; aucun jour quand le fournisseur ne les donne pas."""
        days = self.days or ((),) * len(self.people)
        return tuple((*person, found) for person, found in zip(self.people, days, strict=True))


class EmptyProvider:
    """Sans app des heures : aucune carte."""

    def of(self, worksite, now: datetime) -> WorksiteHours | None:
        return None

    def many(self, worksites, now: datetime) -> dict[int, WorksiteHours]:
        return {}


EMPTY = EmptyProvider()
_providers: list = []


def register(found) -> object:
    """Appelée au démarrage par l'app des heures (un seul fournisseur)."""
    if found not in _providers:
        _providers[:] = [found]
    return found


def provider():
    return _providers[0] if _providers else EMPTY


def of(worksite, now: datetime) -> WorksiteHours | None:
    return provider().of(worksite, now)


def many(worksites, now: datetime) -> dict[int, WorksiteHours]:
    """Heures de plusieurs chantiers d'un coup, par identifiant (lot F15, tableau « Chantiers »,
    research.md R2) : même règle que ``of``, lectures en nombre fixe ; sans fournisseur, rien."""
    return provider().many(worksites, now)


@contextmanager
def use(found=None) -> Iterator[None]:
    """Remplace le fournisseur le temps d'un bloc ; sans argument, aucun (tests du lot F5)."""
    saved = list(_providers)
    _providers[:] = [found] if found is not None else []
    try:
        yield
    finally:
        _providers[:] = saved
