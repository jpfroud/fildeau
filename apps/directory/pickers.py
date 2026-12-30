"""Sélecteurs du répertoire dans un formulaire : un élément choisi, ou la saisie d'un nouveau.

Les gabarits de ``directory/pickers/`` rendent ces sélecteurs ; la saisie d'une demande et
les fragments HTMX (views_suggest) les partagent. Noms des champs envoyés :

- demandeur et destinataire de la facture : ``<préfixe>_id``, ``_name``, ``_kind``,
  ``_phone``, ``_email`` (préfixes ``requester`` et ``invoice``) ;
- immeuble : ``building_id``, ``street``, ``number``, ``postal_code``, ``city`` ;
- lieu : ``location_id``, ``location_kind``, ``floor``, ``designation`` ;
- contact sur place : ``contact_id``, ``contact_name``, ``contact_phone``, ou la case
  ``contact_is_requester`` (« C'est le demandeur », D-735), qui les cache et les remplace ;
- contacts suivants (D-872) : ``contact2_id``, ``contact2_name``, ``contact2_phone``, et ainsi de
  suite jusqu'à ``MAX_CONTACTS``.
"""

from dataclasses import dataclass, field

from django.urls import reverse
from django.utils import timezone

from . import normalize, search
from .models import COMMON_PLACES, LocationKind, Occupancy, Requester, RequesterKind
from .services import current_occupants

REQUESTER_PREFIXES = ("requester", "invoice")
# Contacts sur place d'une intervention, le premier compris ; les suivants (D-872).
MAX_CONTACTS = 5
MORE_CONTACTS = tuple(f"contact{number}" for number in range(2, MAX_CONTACTS + 1))
CONTACT_PREFIXES = ("contact", *MORE_CONTACTS)
# Personnes : les contacts sur place et le concierge de l'immeuble (demande A10, D-617).
PERSON_PREFIXES = (*CONTACT_PREFIXES, "concierge")
OPTIONS_SHOWN = 8
# Au-delà, aucun identifiant de la base (entier sur 64 bits) : inutile de le convertir.
MAX_ID_DIGITS = 18

_TEMPLATES = {
    "requester": "directory/pickers/requester.html",
    "invoice": "directory/pickers/requester.html",
    "building": "directory/pickers/building.html",
    "location": "directory/pickers/location.html",
    **dict.fromkeys(CONTACT_PREFIXES, "directory/pickers/contact.html"),
    "concierge": "directory/pickers/concierge.html",
}
# Type d'élément du répertoire dans les adresses des fragments (contracts/routes.md).
KINDS = {
    "requester": "demandeurs",
    "invoice": "demandeurs",
    "building": "immeubles",
    "location": "lieux",
    **dict.fromkeys(CONTACT_PREFIXES, "personnes"),
    "concierge": "personnes",
}


def parse_id(value) -> int | None:
    """Identifiant envoyé par le navigateur : chiffres ASCII seulement, sinon rien (jamais 500)."""
    text = str(value or "")
    if text.isascii() and text.isdigit() and len(text) <= MAX_ID_DIGITS:
        return int(text)
    return None


# Une ligne à choisir dit qui et où ---------------------------------------------------------------


def place_suggestions(locations) -> list[search.Suggestion]:
    """Lieux d'un immeuble, chacun avec son occupant du jour : on choisit en voyant qui habite là
    (constat R09-12, D-740)."""
    places = list(locations)
    occupants = current_occupants(places)
    return [
        search.Suggestion(
            place.pk,
            place.place,
            occupants[place.pk].person.name if place.pk in occupants else "",
        )
        for place in places
    ]


def person_suggestions(people, *, location=None) -> list[search.Suggestion]:
    """Personnes, chacune avec sa rue puis son logement : deux homonymes se distinguent (constat
    R09-14). Pour le lieu choisi, ou sans autre adresse, un ancien occupant et un futur le disent
    (constat R09-22). Sans logement connu : le téléphone."""
    people, today = list(people), timezone.localdate()
    homes: dict[int, list[Occupancy]] = {}
    rows = Occupancy.objects.filter(person__in=people).select_related("location__building")
    for row in rows.order_by("start_date", "pk"):
        homes.setdefault(row.person_id, []).append(row)
    return [
        search.Suggestion(
            person.pk,
            person.name,
            _lives(homes.get(person.pk, []), location, today) or person.phone,
        )
        for person in people
    ]


def _lives(rows: list[Occupancy], location, today) -> str:
    here = [row for row in rows if location is not None and row.location_id == location.pk]
    rows = here or rows
    entered = [row for row in rows if row.start_date <= today]
    now = [row for row in entered if row.end_date is None or row.end_date > today]
    announced = [row for row in rows if row.start_date > today]
    if now:
        return now[-1].location.street_and_place
    if announced:
        row, when = announced[0], f"à partir du {announced[0].start_date:%d.%m.%Y}"
    elif entered:
        row, when = entered[-1], f"ancien occupant, parti le {entered[-1].end_date:%d.%m.%Y}"
    else:
        return ""
    return when if here else f"{row.location.street_and_place} · {when}"


def choose_url(prefix: str) -> str:
    """Adresse qui remplit le sélecteur avec l'élément choisi (identifiant ajouté à la fin)."""
    url = reverse("directory:choose", args=[KINDS[prefix]])
    # Le premier contact garde son adresse sans préfixe (pages ouvertes avant une mise en ligne,
    # D-071).
    if prefix in REQUESTER_PREFIXES or (prefix in PERSON_PREFIXES and prefix != "contact"):
        return f"{url}?prefixe={prefix}&id="
    return f"{url}?id="


@dataclass
class Picker:
    prefix: str
    selected: object = None
    values: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    building: object = None
    options: list = field(default_factory=list)
    oob: bool = False

    @property
    def template(self) -> str:
        return _TEMPLATES[self.prefix]

    @property
    def choose_url(self) -> str:
        return choose_url(self.prefix)

    @property
    def change_url(self) -> str:
        """« Changer » : le même sélecteur, vide."""
        return self.choose_url.removesuffix("id=").rstrip("?&")

    @property
    def suggest_url(self) -> str:
        url = reverse("directory:suggest", args=[KINDS[self.prefix]])
        return url if self.prefix == "contact" else f"{url}?prefixe={self.prefix}"

    @property
    def requester_kinds(self):
        return RequesterKind.choices

    @property
    def location_kinds(self):
        return LocationKind.choices

    @property
    def no_place(self) -> str:
        """Sous un lieu déjà écrit, rien à dire : il sera ajouté."""
        typed = self.values.get("floor") or self.values.get("designation")
        return "" if typed else "Aucun lieu connu dans cet immeuble."

    @property
    def common_examples(self) -> str:
        """Les premières parties communes de la liste, citées dans l'aide (constat R05-2)."""
        return ", ".join(COMMON_PLACES[:2])

    @property
    def kind(self) -> str:
        """Nature du lieu saisi ; logement par défaut."""
        return self.values.get("kind") or LocationKind.LOGEMENT

    @property
    def who(self) -> str:
        """Le demandeur choisi ou écrit, avec son téléphone : « Mme Modèle, 079 000 60 01 »."""
        chosen = self.selected
        told = (
            (chosen.name, chosen.phone)
            if chosen
            else (self.values.get("name"), self.values.get("phone"))
        )
        return ", ".join(" ".join(text.split()) for text in told if text and text.strip())

    @property
    def other(self) -> bool:
        """Quelqu'un d'autre est écrit à côté de la personne choisie : un bon nomme un autre
        concierge que celui de l'immeuble (constat R01-13)."""
        name = str(self.values.get("name") or "").strip()
        if self.selected is None or not name:
            return False
        return normalize.name_key(name) != normalize.name_key(self.selected.name)

    @property
    def who_kind(self) -> str:
        """Type du demandeur choisi ou écrit."""
        return self.selected.kind if self.selected else self.values.get("kind", "")

    @property
    def filled(self) -> bool:
        """Un choix, une valeur saisie ou une erreur : la partie repliée qui le porte s'ouvre
        (« Facturer à quelqu'un d'autre », spéc. 023, D-468). ``errors`` a une entrée par champ,
        souvent vide : une erreur ailleurs dans la page ne compte pas (constat R25-11)."""
        typed = any(str(value).strip() for value in self.values.values())
        return bool(self.selected or any(self.errors.values()) or typed)


@dataclass(frozen=True)
class SamePerson:
    """La case « C'est le demandeur (Mme Modèle, 079 000 60 01) » du contact sur place (D-735)."""

    ticked: bool
    who: str

    template = "directory/pickers/same_person.html"


@dataclass(frozen=True)
class BuildingAgency:
    """« Régie Exemple, régie de cet immeuble · Choisir », en tête de « Demandeur » encore vide
    (constat R09-7, D-740) ; sans régie à proposer, le fragment vide efface celle d'avant."""

    agency: Requester | None = None
    oob: bool = False

    template = "directory/pickers/building_agency.html"

    @property
    def choose_url(self) -> str:
        return f"{choose_url('requester')}{self.agency.pk}" if self.agency else ""


def building_agency(building, *, requester, oob=False) -> BuildingAgency:
    """La régie de l'immeuble choisi, proposée et jamais choisie d'office ; ``requester`` : ce que
    « Demandeur » contient déjà, choisi ou écrit."""
    agency = building.managing_agency if building and not requester else None
    return BuildingAgency(agency, oob)


def requester_picker(prefix, *, selected=None, values=None, errors=None, oob=False) -> Picker:
    if prefix not in REQUESTER_PREFIXES:
        raise ValueError(prefix)
    return Picker(prefix, selected, values or {}, errors or {}, oob=oob)


def building_picker(*, selected=None, values=None, errors=None, oob=False) -> Picker:
    return Picker("building", selected, values or {}, errors or {}, oob=oob)


def location_picker(
    *, building=None, selected=None, values=None, errors=None, oob=False, written=False
):
    """Lieu : choisi, ou à saisir avec les lieux connus de l'immeuble choisi. Une adresse seule se
    montre comme elle s'écrit : l'immeuble choisi, étage et logement vides (D-737)."""
    if selected is not None:
        building = selected.building
        if selected.is_unspecified:
            selected, values = None, {}
    options = []
    if building is not None and selected is None:
        # Page refusée (``written``) : sous un lieu déjà écrit, les seuls lieux connus qui lui
        # ressemblent, comme en tapant (R05-T3).
        typed = {
            name: str((values or {}).get(name) or "") if written else ""
            for name in ("floor", "designation")
        }
        options = place_suggestions(search.locations(building, **typed)[:OPTIONS_SHOWN])
    return Picker("location", selected, values or {}, errors or {}, building, options, oob)


def person_picker(prefix, *, selected=None, values=None, errors=None, oob=False) -> Picker:
    if prefix not in PERSON_PREFIXES:
        raise ValueError(prefix)
    return Picker(prefix, selected, values or {}, errors or {}, oob=oob)


def contact_picker(*, selected=None, values=None, errors=None, oob=False) -> Picker:
    return person_picker("contact", selected=selected, values=values, errors=errors, oob=oob)


def common_places() -> tuple[str, ...]:
    return COMMON_PLACES
