"""Ce qui est encore au nom d'une personne (lot L6, spec 010, FR-040, D-540 et D-549).

Avant de désactiver un compte, la Direction voit ce que la personne laisse : interventions,
rendez-vous à venir, étapes de chantier, chantiers ouverts (responsable, équipe par défaut),
véhicules, demandes de congé, semaines d'heures à valider, demandes de correction en attente,
groupes de discussion. Ceux-ci comptent aussi pour un compte actif qui change de rôle : il les lit
encore. Cette app ne connaît aucune de ces choses
(frontières : accounts ← interventions ← staff, worksites et chat ← timesheets et fleet,
tests/test_boundaries.py) : chaque app du dessus inscrit au démarrage, à sa place, une fonction qui
rend son groupe, avec les adresses où chaque chose se règle.

Réservé à la Direction : les pages qui montrent ces groupes ont cette politique.
"""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta

from django.template.loader import render_to_string
from django.utils import timezone

from apps.core import back

# Places dans la liste : ce qui attend sur le terrain d'abord, puis ce qui ne tient qu'à elle.
# Rendez-vous et demandes de correction : recette R48-3 (D-652).
(
    INTERVENTIONS,
    MEETINGS,
    STEPS,
    MANAGED,
    TEAMS,
    VEHICLES,
    LEAVES,
    LEAVES_AFTER,
    WEEKS,
    CORRECTIONS,
    DISCUSSIONS,
) = range(11)


@dataclass(frozen=True)
class Removal:
    """« Retirer » à côté d'une chose, sans ouvrir sa page : l'adresse de l'envoi, qui ramène à la
    liste ; ``what`` complète le bouton (« du groupe « Équipe » ») ; la question posée avant."""

    url: str
    what: str
    question: str


@dataclass(frozen=True)
class Item:
    """Une chose à régler, et la page où elle se règle."""

    text: str
    url: str
    detail: str = ""
    removal: Removal | None = None


@dataclass(frozen=True)
class Group:
    """Une sorte de choses encore à son nom : « 3 interventions à venir ou en cours ».

    ``items`` peut n'en montrer que les premières : ``count`` dit toujours le vrai nombre.
    ``icon`` : la classe de l'icône de sa rubrique (docs/design/look-noir-premium.md).
    ``reads`` : ce que le compte lit tant qu'il est actif, et pas seulement ce qu'il laisse."""

    anchor: str
    icon: str
    count: int
    one: str
    many: str
    items: tuple[Item, ...]
    advice: str = ""
    reads: bool = False

    @property
    def label(self) -> str:
        return self.one if self.count == 1 else self.many

    @property
    def removable(self) -> bool:
        """Ses choses se règlent ici même : « Retirer » à côté de chacune."""
        return any(item.removal for item in self.items)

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


def one(place: int, account) -> Group | None:
    """Une seule sorte de choses encore à son nom."""
    provider = _providers.get(place)
    return provider(account) if provider else None


# La liste d'où l'on règle les choses (constat R48-4, D-843) : retenue une heure, pour y revenir
# après l'enregistrement suivant ; oubliée ensuite, et quand il n'y reste rien.
FROM_LIST = "open_work_list"
KEPT = timedelta(hours=1)


def remember(request, account) -> None:
    if account is None:
        request.session.pop(FROM_LIST, None)
        return
    request.session[FROM_LIST] = {
        "pk": account.pk,
        "name": account.display_name,
        "until": (timezone.now() + KEPT).isoformat(),
    }
    back.remember(request, "Retour à « Encore à son nom »")


def follow_up(request) -> str:
    """Sous le message d'un enregistrement fait depuis la liste : le retour à elle."""
    found = request.session.get(FROM_LIST)
    page = request.resolver_match
    if not isinstance(found, dict) or not request.user.allows("direction"):
        return ""
    if page is not None and page.view_name == "accounts:open_work":
        return ""
    if timezone.now().isoformat() > str(found.get("until", "")):
        request.session.pop(FROM_LIST, None)
        return ""
    request.session.pop(FROM_LIST)  # une fois : la suite peut ne rien avoir à voir (T3b-2)
    return render_to_string("accounts/_open_work_next.html", {"found": found})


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
