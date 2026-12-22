"""Ce qui est encore au nom d'une personne (lot L6, spec 010, FR-040, D-540).

Avant de désactiver un compte, la Direction voit ce que la personne laisse : interventions,
étapes de chantier, demandes de congé, semaines d'heures à valider. Cette app ne connaît aucune
de ces choses (frontières : accounts ← interventions ← staff et worksites ← timesheets,
tests/test_boundaries.py) : chaque app du dessus inscrit au démarrage, à sa place, une fonction
qui rend son groupe, avec les adresses où chaque chose se règle.

Réservé à la Direction : les pages qui montrent ces groupes ont cette politique.
"""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass

# Places dans la liste : ce qui attend sur le terrain d'abord, puis ce qui ne tient qu'à elle.
INTERVENTIONS, STEPS, LEAVES, WEEKS = range(4)


@dataclass(frozen=True)
class Item:
    """Une chose à régler, et la page où elle se règle."""

    text: str
    url: str
    detail: str = ""


@dataclass(frozen=True)
class Group:
    """Une sorte de choses encore à son nom : « 3 interventions à venir ou en cours ».

    ``items`` peut n'en montrer que les premières : ``count`` dit toujours le vrai nombre.
    ``icon`` : la classe de l'icône de sa rubrique (docs/project/look.md)."""

    anchor: str
    icon: str
    count: int
    one: str
    many: str
    items: tuple[Item, ...]
    advice: str = ""

    @property
    def label(self) -> str:
        return self.one if self.count == 1 else self.many

    @property
    def more(self) -> int:
        """Combien d'autres ne sont pas montrées."""
        return max(self.count - len(self.items), 0)


Provider = Callable[..., Group | None]

_providers: dict[int, Provider] = {}


def register(place: int, provider: Provider) -> Provider:
    """Appelée au démarrage par l'app qui connaît ces choses."""
    _providers[place] = provider
    return provider


def of(account) -> tuple[Group, ...]:
    """Les groupes non vides de ce compte, actif ou non."""
    found = (_providers[place](account) for place in sorted(_providers))
    return tuple(group for group in found if group is not None and group.count)


@contextmanager
def use(*providers: Provider):
    """Remplace les fonctions inscrites le temps d'un essai."""
    before = dict(_providers)
    _providers.clear()
    _providers.update(enumerate(providers))
    try:
        yield
    finally:
        _providers.clear()
        _providers.update(before)
