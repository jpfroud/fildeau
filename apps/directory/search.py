"""Recherche dans le répertoire : début des mots, sans accents ni casse, dans le désordre.

Ses quatre groupes de la recherche globale (lot F8, R6) cherchent avec les mêmes fonctions que
la page du répertoire, vers laquelle mène « Voir tout » : leur nombre est celui de la page. Un
numéro de téléphone se cherche partout sur ses chiffres seuls (``phone_matches``, D-781).
"""

import re
from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import (
    Case,
    Count,
    Exists,
    Func,
    IntegerField,
    OuterRef,
    Q,
    TextField,
    Value,
    When,
    Window,
)
from django.db.models.lookups import Contains
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Company, User
from apps.core.search import SHOWN, Group, Hit, full_text, key_patterns, matching
from apps.core.search import words as search_words

from . import normalize, ordering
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


def phone_matches(field, typed) -> Q:
    """Le téléphone ``field`` (colonne ou expression) a le numéro tapé, sur leurs chiffres seuls
    (R09-8, D-781) ; jamais, si ce qui est tapé n'est pas un numéro d'au moins six chiffres."""
    digits = Func(
        field,
        Value("[^0-9]"),
        Value(""),
        Value("g"),
        function="REGEXP_REPLACE",
        output_field=TextField(),
    )
    found = Q(pk__in=[])
    for part in normalize.phone_parts(typed):
        found |= Q(Contains(digits, part))
    return found


def companies(typed: str):
    """Entreprises des sous-traitants (lot F11, FR-006) : chaque mot tapé commence un mot du
    nom ou du métier, sans accents ni majuscules ; ou leur numéro, ou celui d'un des leurs."""
    words = search_words(typed)
    if not enough(words):
        return Company.objects.none()
    theirs = User.objects.filter(phone_matches("phone", typed), company__isnull=False)
    return Company.objects.filter(
        matching(full_text("name", "trade"), words)
        | phone_matches("phone", typed)
        | Q(pk__in=theirs.values("company"))
    ).order_by("name_key", "pk")


def requesters(typed: str):
    words = normalize.tokens(typed)
    if not enough(words):
        return Requester.objects.none()
    return Requester.objects.filter(
        starting_with("name_key", words) | phone_matches("phone", typed)
    ).listed()


STREET_NAMES = frozenset(normalize.STREET_TYPES.values())
# La clé d'un immeuble finit par son numéro, son NPA et sa localité. Un nombre de trois chiffres au
# plus est un numéro, ou un mot de la rue ; jamais le début d'un NPA, qui commence par 12 dans tout
# un canton (constat R04-9, D-740).
_SHORT_NUMBER = re.compile(r"[0-9]{1,3}[a-z]?")
_POSTAL = "[0-9]{4,5}( |$)"


# Les petits mots de ce qu'on entend au téléphone (« chez Mme Truelle, à l'avenue des Démos ») : ni
# un nom, ni une rue, ni une commune.
_SMALL = re.compile(
    "a|au|aux|chez|d|de|des|du|en|et|l|la|le|les|m|madame|mlle|mm|mme|mmes|monsieur|mr"
)


@dataclass(frozen=True)
class Word:
    """Un mot tapé, et ses motifs dans les clés normalisées : une seule règle pour les immeubles,
    les personnes et les interventions (D-793, D-795). ``street`` : dans la rue ou son numéro, donc
    avant le NPA ; vide pour un mot qui ne peut pas être aussi celui d'une commune."""

    text: str
    name: str
    address: str
    street: str = ""

    @property
    def small(self) -> bool:
        return bool(_SMALL.fullmatch(self.text))


def typed_words(typed: str) -> list[Word]:
    words, expanded = normalize.tokens(typed), normalize.address_tokens(typed)
    read = []
    patterns = zip(words, expanded, key_patterns(words), key_patterns(expanded), strict=True)
    for word, address, in_name, in_address in patterns:
        before_postal = rf"(^| ){address}[0-9a-z]* ([0-9a-z]+ )*{_POSTAL}"
        if _SHORT_NUMBER.fullmatch(address):
            read.append(Word(word, in_name, before_postal))
        elif address.isdigit() or address in STREET_NAMES or _SMALL.fullmatch(address):
            read.append(Word(word, in_name, in_address))
        else:
            read.append(Word(word, in_name, in_address, before_postal))
    return read


def at_address(key: str, typed: str) -> Q:
    """L'adresse ``key`` (la clé d'un immeuble) a chaque mot tapé."""
    condition = Q()
    for word in typed_words(typed):
        condition &= Q(**{f"{key}__regex": word.address})
    return condition


def _streets(typed: str) -> list[str]:
    """Le début d'adresse que désigne ce qui est tapé : tout, puis dès le premier type de voie
    (« Truelle, avenue des Démos 12 ») ; jusqu'au numéro de la rue, jamais le NPA."""
    words = normalize.address_tokens(typed)
    road = next((place for place, word in enumerate(words) if word in STREET_NAMES), 0)
    found = []
    for start in dict.fromkeys((0, road)):
        street = []
        for word in words[start:]:
            if word.isdigit() and not _SHORT_NUMBER.fullmatch(word):
                break
            street.append(word)
            if _SHORT_NUMBER.fullmatch(word):
                break
        if any(word.isalpha() for word in street):
            found.append(" ".join(street))
    return found


def starting_the_street(key: str, typed: str) -> list[Case]:
    """D'abord les adresses qui commencent par les mots tapés, dans l'ordre : en entier (le « 1 »),
    puis comme un début (« 12 »). Rien si ce qui est tapé n'a pas de mot."""
    streets = _streets(typed)
    starts = [f"^{street}( |$)" for street in streets] + [f"^{street}" for street in streets]
    ranked = [When(**{f"{key}__regex": start}, then=rank) for rank, start in enumerate(starts)]
    return [Case(*ranked, default=len(starts), output_field=IntegerField())] if ranked else []


def street_first(key: str, typed: str) -> list:
    """L'ordre d'une recherche par adresse (R22-2, D-795) : la rue qui commence par les mots tapés,
    puis celles qui les ont tous, puis celles qui n'en ont un que par leur commune. « Rue de
    l'Exemple » passe ainsi avant les autres rues d'Exempleville."""
    in_town = [
        Case(When(**{f"{key}__regex": word.street}, then=0), default=1, output_field=IntegerField())
        for word in typed_words(typed)
        if word.street
    ]
    return [*starting_the_street(key, typed), *([sum(in_town[1:], in_town[0])] if in_town else [])]


def buildings(typed: str, *, number: str = "", postal_code: str = ""):
    """Immeubles dont l'adresse a chaque mot tapé. Tapés dans leurs champs, le numéro se compare au
    numéro de l'immeuble et le NPA à son NPA."""
    number = normalize.house_number(number)
    if not enough([*normalize.address_tokens(typed), number]):
        return Building.objects.none()
    found = Building.objects.filter(at_address("normalized_key", typed))
    if number:
        # « 12 » trouve aussi « 12-14 », dont la clé garde les deux numéros (D-895).
        house = rf"{number}[0-9a-z]*( [0-9]+[a-z]*)?"
        found = found.filter(normalized_key__regex=rf"(^| ){house} {_POSTAL}")
    if digits := re.sub(r"\D", "", postal_code):
        found = found.filter(postal_code__startswith=digits)
    order = *street_first("normalized_key", typed), *ordering.addresses()
    return found.select_related("managing_agency").order_by(*order)


def persons(typed: str, *, location=None):
    """Personnes de ce nom ou de ce numéro ; l'occupant du jour du lieu d'abord, jamais un ancien
    (R09-22)."""
    words = normalize.tokens(typed)
    if not enough(words):
        return Person.objects.none()
    found = Person.objects.filter(starting_with("name_key", words) | phone_matches("phone", typed))
    if location is None:
        return found.listed()
    today = Occupancy.objects.on(timezone.localdate())
    lives_here = today.filter(person=OuterRef("pk"), location=location)
    return found.annotate(lives_here=Exists(lives_here)).order_by("-lives_here", *ordering.names())


def locations(building, *, floor: str = "", designation: str = ""):
    """Lieux d'un immeuble, filtrés par l'étage et la désignation tapés ; jamais l'adresse seule,
    qui n'a rien à montrer (D-737)."""
    found = Location.objects.named().filter(building=building)
    if floor_key := normalize.floor_key(floor):
        found = found.filter(floor_key__startswith=floor_key)
    if words := normalize.designation_key(designation).split():
        found = found.filter(starting_with("designation_key", words))
    order = ordering.numbered("floor_key"), ordering.numbered("designation_key")
    return found.order_by("kind", *order, "pk")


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


def with_roles(people) -> list[Person]:
    """Les mêmes personnes, avec ``roles`` : ce qui se lit sous leur nom pour savoir qui c'est
    (R09-21, D-785). Le logement de l'occupant du jour ou de demain, « Concierge de … » ; de qui
    n'est plus ni l'un ni l'autre, « Ancien occupant de … ». Deux lectures."""
    today = timezone.localdate()
    here = Occupancy.objects.on(today).filter(pk=OuterRef("pk"))
    homes = (
        Occupancy.objects.filter(person__in=people)
        .annotate(here=Exists(here))
        .select_related("location__building")
        .order_by("person_id", "-here", "-start_date", "-pk")
        .distinct("person_id")
    )
    home = {row.person_id: row for row in homes}
    watched: dict[int, list[str]] = {}
    for building in Building.objects.filter(concierge__in=people).listed():
        watched.setdefault(building.concierge_id, []).append(building.street_line)
    for person in people:
        row, streets = home.get(person.pk), watched.get(person.pk)
        person.roles = []
        if row and row.here:
            person.roles.append(str(row.location))
        elif row and row.start_date > today:
            person.roles.append(f"À partir du {row.start_date:%d.%m.%Y} : {row.location}")
        elif row and not streets:
            person.roles.append(f"Ancien occupant de {row.location}")
        if streets:
            others = f" et {len(streets) - 2} de plus" if len(streets) > 2 else ""
            person.roles.append(f"Concierge de {', '.join(streets[:2])}{others}")
    return people


def first(found, size: int) -> tuple[list, int]:
    """Les ``size`` premiers et leur nombre total, en une lecture (page et recherche globale)."""
    rows = list(found.annotate(found_total=Window(Count("pk")))[:size])
    return rows, rows[0].found_total if rows else 0


def _more(text: str) -> str:
    return f"{reverse('directory:index')}?{urlencode({'q': text})}"


class _Search:
    """Un groupe de la recherche globale, au bureau seulement : dix lignes et leur nombre."""

    title = ""

    def search(self, user, text: str) -> Group | None:
        if not user.allows("office"):
            return None
        rows, total = first(self.found(text), SHOWN)
        if not rows:
            return None
        by_phone = bool(normalize.phone_parts(text))
        return Group(self.title, total, self.hits(rows, by_phone=by_phone), _more(text))


def _detail(row, by_phone: bool, *others: str) -> str:
    """Sous le nom ; le téléphone d'abord quand c'est un numéro qui l'a fait trouver (R09-8)."""
    return " · ".join(filter(None, (row.phone if by_phone else "", *others)))


class BuildingSearch(_Search):
    title = "Immeubles"
    found = staticmethod(buildings)

    def hits(self, rows, *, by_phone: bool) -> list[Hit]:
        return [
            Hit(
                str(building),
                f"Régie : {building.managing_agency}" if building.managing_agency else "",
                reverse("directory:building", args=[building.pk]),
                "i-building",
            )
            for building in rows
        ]


class RequesterSearch(_Search):
    # « Clients et régies », comme le répertoire (décision 23, liste t1 n° 16).
    title = "Clients et régies"
    found = staticmethod(requesters)

    def hits(self, rows, *, by_phone: bool) -> list[Hit]:
        return [
            Hit(
                requester.name,
                _detail(requester, by_phone, requester.get_kind_display()),
                reverse("directory:requester", args=[requester.pk]),
                "i-users",
            )
            for requester in rows
        ]


class PersonSearch(_Search):
    """Trois lectures : les personnes avec leur nombre, puis ce qui dit qui elles sont, comme sur
    la page du répertoire (``with_roles``)."""

    title = "Personnes"
    found = staticmethod(persons)

    def hits(self, rows, *, by_phone: bool) -> list[Hit]:
        return [
            Hit(
                person.name,
                _detail(person, by_phone, *person.roles),
                reverse("directory:person", args=[person.pk]),
                "i-user",
            )
            for person in with_roles(rows)
        ]


class CompanySearch(_Search):
    title = "Entreprises sous-traitantes"
    found = staticmethod(companies)

    def hits(self, rows, *, by_phone: bool) -> list[Hit]:
        return [
            Hit(
                company.name,
                _detail(company, by_phone, company.trade),
                reverse("directory:company", args=[company.pk]),
                "i-helmet",
            )
            for company in rows
        ]
