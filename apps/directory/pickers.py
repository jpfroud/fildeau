"""Sélecteurs du répertoire dans un formulaire : un élément choisi, ou la saisie d'un nouveau.

Les gabarits de ``directory/pickers/`` rendent ces sélecteurs ; la saisie d'une demande et
les fragments HTMX (views_suggest) les partagent. Noms des champs envoyés :

- demandeur et destinataire de la facture : ``<préfixe>_id``, ``_name``, ``_kind``,
  ``_phone``, ``_email`` (préfixes ``requester`` et ``invoice``) ;
- immeuble : ``building_id``, ``street``, ``number``, ``postal_code``, ``city`` ;
- lieu : ``location_id``, ``location_kind``, ``floor``, ``designation`` ;
- contact sur place : ``contact_id``, ``contact_name``, ``contact_phone``, ou la case
  ``contact_is_requester`` (« C'est le demandeur », D-735), qui les cache et les remplace.
"""

from dataclasses import dataclass, field

from django.urls import reverse

from . import normalize, search
from .models import COMMON_PLACES, LocationKind, RequesterKind

REQUESTER_PREFIXES = ("requester", "invoice")
# Personnes : le contact sur place et le concierge de l'immeuble (demande A10, D-617).
PERSON_PREFIXES = ("contact", "concierge")
OPTIONS_SHOWN = 8
# Au-delà, aucun identifiant de la base (entier sur 64 bits) : inutile de le convertir.
MAX_ID_DIGITS = 18

_TEMPLATES = {
    "requester": "directory/pickers/requester.html",
    "invoice": "directory/pickers/requester.html",
    "building": "directory/pickers/building.html",
    "location": "directory/pickers/location.html",
    "contact": "directory/pickers/contact.html",
    "concierge": "directory/pickers/concierge.html",
}
# Type d'élément du répertoire dans les adresses des fragments (contracts/routes.md).
KINDS = {
    "requester": "demandeurs",
    "invoice": "demandeurs",
    "building": "immeubles",
    "location": "lieux",
    "contact": "personnes",
    "concierge": "personnes",
}


def parse_id(value) -> int | None:
    """Identifiant envoyé par le navigateur : chiffres ASCII seulement, sinon rien (jamais 500)."""
    text = str(value or "")
    if text.isascii() and text.isdigit() and len(text) <= MAX_ID_DIGITS:
        return int(text)
    return None


def choose_url(prefix: str) -> str:
    """Adresse qui remplit le sélecteur avec l'élément choisi (identifiant ajouté à la fin)."""
    url = reverse("directory:choose", args=[KINDS[prefix]])
    # Le contact garde son adresse sans préfixe (pages ouvertes avant une mise en ligne, D-071).
    if prefix in REQUESTER_PREFIXES or prefix == "concierge":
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
    def requester_kinds(self):
        return RequesterKind.choices

    @property
    def location_kinds(self):
        return LocationKind.choices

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
        (« Facturer à quelqu'un d'autre », spéc. 023, D-468)."""
        typed = any(str(value).strip() for value in self.values.values())
        return bool(self.selected or self.errors or typed)


@dataclass(frozen=True)
class SamePerson:
    """La case « C'est le demandeur (Mme Modèle, 079 000 60 01) » du contact sur place (D-735)."""

    ticked: bool
    who: str

    template = "directory/pickers/same_person.html"


def requester_picker(prefix, *, selected=None, values=None, errors=None, oob=False) -> Picker:
    if prefix not in REQUESTER_PREFIXES:
        raise ValueError(prefix)
    return Picker(prefix, selected, values or {}, errors or {}, oob=oob)


def building_picker(*, selected=None, values=None, errors=None, oob=False) -> Picker:
    return Picker("building", selected, values or {}, errors or {}, oob=oob)


def location_picker(*, building=None, selected=None, values=None, errors=None, oob=False):
    """Lieu : choisi, ou à saisir avec les lieux connus de l'immeuble choisi. Une adresse seule se
    montre comme elle s'écrit : l'immeuble choisi, étage et logement vides (D-737)."""
    if selected is not None:
        building = selected.building
        if selected.is_unspecified:
            selected, values = None, {}
    options = []
    if building is not None and selected is None:
        options = [
            search.Suggestion(location.pk, location.place)
            for location in search.locations(building)[:OPTIONS_SHOWN]
        ]
    return Picker("location", selected, values or {}, errors or {}, building, options, oob)


def person_picker(prefix, *, selected=None, values=None, errors=None, oob=False) -> Picker:
    if prefix not in PERSON_PREFIXES:
        raise ValueError(prefix)
    return Picker(prefix, selected, values or {}, errors or {}, oob=oob)


def contact_picker(*, selected=None, values=None, errors=None, oob=False) -> Picker:
    return person_picker("contact", selected=selected, values=values, errors=errors, oob=oob)


def common_places() -> tuple[str, ...]:
    return COMMON_PLACES
