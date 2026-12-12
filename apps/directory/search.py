"""Recherche dans le répertoire : début des mots, sans accents ni casse, dans le désordre."""

import re
from dataclasses import dataclass

from django.db.models import Exists, OuterRef, Q

from . import normalize
from .models import Building, Location, Occupancy, Person, Requester

MIN_LETTERS = 2


@dataclass(frozen=True)
class Suggestion:
    pk: int
    label: str
    hint: str = ""


def _starting_with(field: str, words: list[str]) -> Q:
    """Chaque mot tapé doit commencer un mot de la clé normalisée."""
    condition = Q()
    for word in words:
        condition &= Q(**{f"{field}__regex": rf"(^| ){re.escape(word)}"})
    return condition


def enough(words: list[str]) -> bool:
    return len("".join(words)) >= MIN_LETTERS


def requesters(typed: str):
    words = normalize.tokens(typed)
    if not enough(words):
        return Requester.objects.none()
    return Requester.objects.filter(_starting_with("name_key", words)).order_by("name_key", "pk")


def buildings(typed: str):
    words = normalize.address_tokens(typed)
    if not enough(words):
        return Building.objects.none()
    return (
        Building.objects.filter(_starting_with("normalized_key", words))
        .select_related("managing_agency")
        .order_by("normalized_key")
    )


def persons(typed: str, *, location=None):
    """Personnes de ce nom ; les occupants du lieu d'abord."""
    words = normalize.tokens(typed)
    if not enough(words):
        return Person.objects.none()
    found = Person.objects.filter(_starting_with("name_key", words))
    if location is None:
        return found.order_by("name_key", "pk")
    lives_here = Occupancy.objects.filter(person=OuterRef("pk"), location=location)
    return found.annotate(lives_here=Exists(lives_here)).order_by("-lives_here", "name_key", "pk")


def locations(building, *, floor: str = "", designation: str = ""):
    """Lieux d'un immeuble, filtrés par l'étage et la désignation tapés."""
    found = Location.objects.filter(building=building)
    if floor_key := normalize.floor_key(floor):
        found = found.filter(floor_key__startswith=floor_key)
    if words := normalize.designation_key(designation).split():
        found = found.filter(_starting_with("designation_key", words))
    return found.order_by("kind", "floor_key", "designation_key", "pk")


def current_places(people) -> dict[int, Location]:
    """Logement actuel de chaque personne, pour distinguer les homonymes."""
    current = (
        Occupancy.objects.filter(person__in=people, end_date__isnull=True)
        .select_related("location__building")
        .order_by("-start_date")
    )
    places: dict[int, Location] = {}
    for occupancy in current:
        places.setdefault(occupancy.person_id, occupancy.location)
    return places
