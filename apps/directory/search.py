"""Recherche dans le répertoire : début des mots, sans accents ni casse, dans le désordre.

Ses trois groupes de la recherche globale (lot F8, R6) cherchent avec les mêmes fonctions que
la page du répertoire, vers laquelle mène « Voir tout » : leur nombre est celui de la page.
"""

import re
from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import Count, Exists, OuterRef, Q, Window
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Company
from apps.core.search import SHOWN, Group, Hit, full_text, matching
from apps.core.search import words as search_words

from . import normalize
from .models import Building, Location, Occupancy, Person, Requester

MIN_LETTERS = 2


@dataclass(frozen=True)
class Suggestion:
    pk: int
    label: str
    hint: str = ""


def starting_with(field: str, words: list[str]) -> Q:
    """Chaque mot tapé doit commencer un mot de la clé normalisée."""
    condition = Q()
    for word in words:
        condition &= Q(**{f"{field}__regex": rf"(^| ){re.escape(word)}"})
    return condition


def enough(words: list[str]) -> bool:
    return len("".join(words)) >= MIN_LETTERS


def companies(typed: str):
    """Entreprises des sous-traitants (lot F11, FR-006) : chaque mot tapé commence un mot du
    nom ou du métier, sans accents ni majuscules."""
    words = search_words(typed)
    if not enough(words):
        return Company.objects.none()
    return Company.objects.filter(matching(full_text("name", "trade"), words)).order_by(
        "name_key", "pk"
    )


def requesters(typed: str):
    words = normalize.tokens(typed)
    if not enough(words):
        return Requester.objects.none()
    return Requester.objects.filter(starting_with("name_key", words)).order_by("name_key", "pk")


# La clé d'un immeuble finit par son numéro, son NPA et sa localité. Un nombre de trois chiffres au
# plus est un numéro, ou un mot de la rue ; jamais le début d'un NPA, qui commence par 12 dans tout
# un canton (constat R04-9, D-740).
_SHORT_NUMBER = re.compile(r"[0-9]{1,3}[a-z]?")
_POSTAL = "[0-9]{4,5}( |$)"


def buildings(typed: str, *, number: str = "", postal_code: str = ""):
    """Immeubles dont l'adresse a chaque mot tapé. Tapés dans leurs champs, le numéro se compare au
    numéro de l'immeuble et le NPA à son NPA."""
    words = normalize.address_tokens(typed)
    number = normalize.house_number(number)
    if not enough([*words, number]):
        return Building.objects.none()
    found = Building.objects.filter(
        starting_with("normalized_key", [w for w in words if not _SHORT_NUMBER.fullmatch(w)])
    )
    for word in filter(_SHORT_NUMBER.fullmatch, words):
        found = found.filter(normalized_key__regex=rf"(^| ){word}[0-9a-z]* ([0-9a-z]+ )*{_POSTAL}")
    if number:
        found = found.filter(normalized_key__regex=rf"(^| ){number}[0-9a-z]* {_POSTAL}")
    if digits := re.sub(r"\D", "", postal_code):
        found = found.filter(postal_code__startswith=digits)
    return found.select_related("managing_agency").order_by("normalized_key")


def persons(typed: str, *, location=None):
    """Personnes de ce nom ; l'occupant du jour du lieu d'abord, jamais un ancien (R09-22)."""
    words = normalize.tokens(typed)
    if not enough(words):
        return Person.objects.none()
    found = Person.objects.filter(starting_with("name_key", words))
    if location is None:
        return found.order_by("name_key", "pk")
    today = Occupancy.objects.on(timezone.localdate())
    lives_here = today.filter(person=OuterRef("pk"), location=location)
    return found.annotate(lives_here=Exists(lives_here)).order_by("-lives_here", "name_key", "pk")


def locations(building, *, floor: str = "", designation: str = ""):
    """Lieux d'un immeuble, filtrés par l'étage et la désignation tapés ; jamais l'adresse seule,
    qui n'a rien à montrer (D-737)."""
    found = Location.objects.named().filter(building=building)
    if floor_key := normalize.floor_key(floor):
        found = found.filter(floor_key__startswith=floor_key)
    if words := normalize.designation_key(designation).split():
        found = found.filter(starting_with("designation_key", words))
    return found.order_by("kind", "floor_key", "designation_key", "pk")


def current_places(people) -> dict[int, Location]:
    """Logement actuel de chaque personne, pour distinguer les homonymes."""
    current = (
        Occupancy.objects.on(timezone.localdate())
        .filter(person__in=people)
        .select_related("location__building")
        .order_by("-start_date")
    )
    places: dict[int, Location] = {}
    for occupancy in current:
        places.setdefault(occupancy.person_id, occupancy.location)
    return places


def first(found, size: int) -> tuple[list, int]:
    """Les ``size`` premiers et leur nombre total, en une lecture (page et recherche globale)."""
    rows = list(found.annotate(found_total=Window(Count("pk")))[:size])
    return rows, rows[0].found_total if rows else 0


def _more(text: str) -> str:
    return f"{reverse('directory:index')}?{urlencode({'q': text})}"


class BuildingSearch:
    title = "Immeubles"

    def search(self, user, text: str) -> Group | None:
        if not user.allows("office"):
            return None
        rows, total = first(buildings(text), SHOWN)
        if not rows:
            return None
        hits = [
            Hit(
                str(building),
                f"Régie : {building.managing_agency}" if building.managing_agency else "",
                reverse("directory:building", args=[building.pk]),
                "i-building",
            )
            for building in rows
        ]
        return Group(self.title, total, hits, _more(text))


class RequesterSearch:
    # « Clients et régies », comme le répertoire (décision 23, liste t1 n° 16).
    title = "Clients et régies"

    def search(self, user, text: str) -> Group | None:
        if not user.allows("office"):
            return None
        rows, total = first(requesters(text), SHOWN)
        if not rows:
            return None
        hits = [
            Hit(
                requester.name,
                requester.get_kind_display(),
                reverse("directory:requester", args=[requester.pk]),
                "i-users",
            )
            for requester in rows
        ]
        return Group(self.title, total, hits, _more(text))


class PersonSearch:
    """Deux lectures : les personnes avec leur nombre, puis le logement actuel des dix montrées,
    qui distingue les homonymes comme sur la page du répertoire."""

    title = "Personnes"

    def search(self, user, text: str) -> Group | None:
        if not user.allows("office"):
            return None
        rows, total = first(persons(text), SHOWN)
        if not rows:
            return None
        places = current_places(rows)
        hits = [
            Hit(
                person.name,
                str(places[person.pk]) if person.pk in places else "",
                reverse("directory:person", args=[person.pk]),
                "i-user",
            )
            for person in rows
        ]
        return Group(self.title, total, hits, _more(text))
