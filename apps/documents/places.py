"""« Rattaché à » en tapant (recette du 22.12.2026, R52-1 et R52-2, D-692).

Une intervention, un chantier ou un immeuble se trouve par un numéro, une rue ou un nom, dans
n'importe quel ordre, comme les sélecteurs de « Nouvelle intervention » (``directory.search``) :
chaque mot tapé est cherché partout, le nom et la rue ensemble trouvent donc le travail.

La ligne touchée part sous sa clé (« immeuble-12 », ``targets.key``), relue ici. Sans la toucher,
un numéro entier ou une adresse entière suffisent ; rien d'autre n'est deviné. Pour le bureau
seulement : l'aide lit les demandeurs, les occupants et les régies.
"""

from dataclasses import dataclass

from django.db.models import Q
from django.utils import timezone

from apps.core.search import full_text, matching
from apps.core.templatetags.texts import long_date
from apps.directory import normalize
from apps.directory import search as directory
from apps.directory.models import Building, Occupancy, Person
from apps.directory.pickers import parse_id
from apps.directory.search import starting_with
from apps.interventions import tracking
from apps.interventions.access import interventions_visible_to
from apps.interventions.models import Status
from apps.worksites.access import worksites_visible_to
from apps.worksites.forms import search_filter
from apps.worksites.models import Worksite
from apps.worksites.sheets import place_of

from . import targets
from .services import TARGET_GONE

SHOWN = 8
MAX_TYPED = 100
# Une adresse entière désigne un seul immeuble : la même rue dans deux localités se choisit.
SAME_ADDRESS = 20

NOTHING_TYPED = "Tapez un numéro, une rue ou un nom, puis touchez la bonne ligne."
TOUCH_A_LINE = "Touchez la bonne ligne de la liste."
NOT_FOUND = (
    "Aucune intervention, aucun chantier ni immeuble trouvé : vérifiez ce que vous avez tapé."
)
NOT_FOUND_FILED = "Aucune intervention ni immeuble trouvé : vérifiez ce que vous avez tapé."
# Un chantier garde lui-même ses plans et documents (D-289) : un fichier déjà rangé n'y passe pas.
FILED_STAYS_OUT = (
    "Un document déjà rangé ne passe pas dans un chantier : ajoutez-le de nouveau avec "
    "« Ajouter un document »."
)


@dataclass(frozen=True)
class Place:
    """Une ligne proposée, ou la ligne choisie."""

    key: str
    icon: str
    title: str
    detail: str


@dataclass(frozen=True)
class Found:
    items: tuple[Place, ...] = ()
    more: bool = False
    # Assez de lettres pour chercher : sans résultat, la page le dit.
    searched: bool = False


@dataclass(frozen=True)
class Picker:
    """Ce que montre « Rattaché à » : la ligne choisie, ou le champ et ses propositions."""

    chosen: Place | None = None
    typed: str = ""
    found: Found = Found()
    errors: tuple[str, ...] = ()
    worksites: bool = True
    # Remplacé dans la page par HTMX : le clavier et le lecteur d'écran y continuent.
    swapped: bool = False

    @property
    def not_found(self) -> str:
        return not_found(worksites=self.worksites)


def not_found(*, worksites: bool) -> str:
    return NOT_FOUND if worksites else NOT_FOUND_FILED


def describe(target) -> Place:
    """La ligne d'un objet : son nom, puis ce qu'il est et où il est."""
    if isinstance(target, Building):
        agency = target.managing_agency
        detail = f"Immeuble · Régie : {agency}" if agency else "Immeuble"
        return Place(targets.key(target), "i-building", str(target), detail)
    if isinstance(target, Worksite):
        return Place(
            targets.key(target),
            "i-helmet",
            f"{target.number} · {target.name}",
            f"Chantier · {place_of(target.building)}",
        )
    day = target.appointment_start_date
    facts = ["Intervention", target.location.building.street_line]
    if day:
        facts.append(long_date(day))
    if target.status == Status.ANNULEE:
        facts.append("annulée")
    title = f"{target.number} · {target.title}"
    return Place(targets.key(target), "i-wrench", title, " · ".join(facts))


def _buildings(typed: str):
    """L'adresse ou la régie ; chaque mot commence un mot de l'une ou de l'autre."""
    found = Building.objects.select_related("managing_agency").order_by("normalized_key")
    for word in normalize.tokens(typed):
        found = found.filter(
            starting_with("normalized_key", normalize.address_tokens(word))
            | starting_with("managing_agency__name_key", [word])
        )
    return found


def _worksites(user, typed: str):
    """La règle de la liste des chantiers (``search_filter``), avec les abréviations d'une adresse
    en plus (« ch. » pour « chemin ») ; jamais un chantier annulé, où rien ne s'ajoute."""
    found = worksites_visible_to(user).filter(cancelled_at__isnull=True)
    for word in normalize.tokens(typed):
        found = found.filter(
            search_filter(word, office=True)
            | starting_with("building__normalized_key", normalize.address_tokens(word))
        )
    return found.select_related("building").order_by("-created_at", "-pk")


def _jobs(user, typed: str):
    """Numéro, adresse, demandeur, occupant, contact sur place, objet ou description ; dans
    l'ordre du suivi : aujourd'hui, puis les plus proches."""
    found = tracking.filter_interventions(interventions_visible_to(user), {"etat": tracking.ALL})
    for word in normalize.tokens(typed):
        people = Person.objects.filter(starting_with("name_key", [word]))
        entered = Occupancy.objects.entered(timezone.localdate())
        lived_there = entered.filter(person__in=people).values("location")
        found = found.filter(
            Q(number__contains=word)
            | starting_with("location__building__normalized_key", normalize.address_tokens(word))
            | starting_with("requester__name_key", [word])
            | Q(onsite_contact__in=people)
            | Q(location__in=lived_there)
            | matching(full_text("subject", "description"), [word])
        )
    return found


def _shared(groups: list[list], size: int) -> list:
    """Les ``size`` lignes montrées : une de chaque sorte à tour de rôle, pour que vingt
    interventions à une adresse ne cachent ni l'immeuble ni le chantier ; rangées par sorte."""
    taken = [0] * len(groups)
    turn = 0
    while sum(taken) < min(size, sum(map(len, groups))):
        place = turn % len(groups)
        if taken[place] < len(groups[place]):
            taken[place] += 1
        turn += 1
    return [row for group, count in zip(groups, taken, strict=True) for row in group[:count]]


def suggestions(user, typed: str, *, worksites: bool = True) -> Found:
    """Les propositions pendant la frappe : immeubles, chantiers, puis interventions."""
    typed = str(typed or "")[:MAX_TYPED]
    if not user.allows("office") or not directory.enough(normalize.tokens(typed)):
        return Found()
    querysets = [_buildings(typed), _jobs(user, typed)]
    if worksites:
        querysets.insert(1, _worksites(user, typed))
    groups = [list(rows[: SHOWN + 1]) for rows in querysets]
    shown = _shared(groups, SHOWN)
    return Found(
        items=tuple(describe(row) for row in shown),
        more=sum(map(len, groups)) > len(shown),
        searched=True,
    )


def find(user, key: str):
    """L'objet d'une clé envoyée par la page, ou None (inventée, ou disparu entre-temps)."""
    kind, _, value = str(key or "").partition("-")
    pk = parse_id(value)
    if pk is None or not user.allows("office"):
        return None
    if kind == "immeuble":
        rows = Building.objects.select_related("managing_agency")
    elif kind == "chantier":
        rows = worksites_visible_to(user).select_related("building")
    elif kind == "intervention":
        rows = interventions_visible_to(user).select_related("location__building")
    else:
        return None
    return rows.filter(pk=pk).first()


def exact(user, typed: str):
    """Ce que désigne sans aucun doute le texte tapé : le numéro entier d'une intervention ou d'un
    chantier, ou l'adresse entière d'un seul immeuble ; None sinon."""
    if not user.allows("office"):
        return None
    typed = str(typed or "")[:MAX_TYPED]
    number = "".join(typed.split())
    if not number:
        return None
    jobs = interventions_visible_to(user).select_related("location__building")
    sites = worksites_visible_to(user).select_related("building")
    if found := jobs.filter(number=number).first() or sites.filter(number__iexact=number).first():
        return found
    words = normalize.address_tokens(typed)
    same = [row for row in directory.buildings(typed)[:SAME_ADDRESS] if _is_whole(row, words)]
    return same[0] if len(same) == 1 else None


def _is_whole(building: Building, words: list[str]) -> bool:
    """La rue et son numéro en entier, puis au plus le NPA et la localité, dans l'ordre écrit."""
    street = normalize.building_key(building.street, building.number, "", "").split()
    return len(words) >= len(street) and building.normalized_key.split()[: len(words)] == words


def read(user, *, key: str = "", typed: str = "", worksites: bool = True):
    """``(objet, message)`` d'un choix envoyé : la ligne touchée, sinon le texte tapé."""
    typed = str(typed or "").strip()
    if key:
        target, refusal = find(user, key), TARGET_GONE
    elif not typed:
        return None, NOTHING_TYPED
    else:
        target, refusal = exact(user, typed), ""
    if isinstance(target, Worksite) and not worksites:
        return None, FILED_STAYS_OUT
    if target is not None:
        return target, ""
    if not refusal:
        known = suggestions(user, typed, worksites=worksites).items
        refusal = TOUCH_A_LINE if known else not_found(worksites=worksites)
    return None, refusal


def picker(
    user, *, target=None, typed: str = "", errors=(), worksites: bool = True, swapped: bool = False
) -> Picker:
    """Le sélecteur : l'objet choisi, ou le champ avec ce qu'on a tapé et ses propositions."""
    typed = str(typed or "")[:MAX_TYPED]
    return Picker(
        chosen=describe(target) if target is not None else None,
        typed=typed,
        found=suggestions(user, typed, worksites=worksites) if target is None else Found(),
        errors=tuple(errors),
        worksites=worksites,
        swapped=swapped,
    )
