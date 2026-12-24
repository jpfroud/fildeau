"""Le logement du locataire nommé par un bon (recette du 22.12.2026, R01-11, R01-12, D-754).

Un bon donne presque toujours l'étage sans le numéro. Le logement où le répertoire dit que cette
personne habite est choisi d'avance, si rien sur le bon ne dit le contraire. Au même étage, un
logement sans numéro habité par quelqu'un d'autre n'est jamais repris en silence : un nouveau est
proposé, au nom du locataire. La page du bureau dit chaque fois pourquoi.
"""

import re
from dataclasses import dataclass

from apps.directory import normalize
from apps.directory.models import Location, LocationKind
from apps.directory.services import current_occupants
from apps.interventions.models import ContactRole

from .people import CIVILITY, same_name
from .words import fold


@dataclass(frozen=True)
class Home:
    """``location`` : à choisir d'avance ; ``designation`` : « N° ou nom du logement » d'un
    nouveau ; ``said`` : la phrase de la page."""

    location: Location | None = None
    designation: str = ""
    said: str = ""


NOWHERE = Home()


def _bare(name: str) -> str:
    """« Mme Lou Fictif » : « Lou Fictif »."""
    civility = re.match(CIVILITY, fold(name))
    return name[civility.end() :] if civility else name


def _agree(written: str, known: str) -> bool:
    return not written or not known or written == known


def home_of(order) -> Home:
    building, name = order.proposed_building, order.proposed_contact_name
    if building is None or not name or order.proposed_contact_role == ContactRole.CONCIERGE:
        return NOWHERE
    floor = normalize.floor_key(order.proposed_floor)
    lodging = normalize.designation_key(order.proposed_lodging)
    places = list(building.locations.filter(kind=LocationKind.LOGEMENT).order_by("pk"))
    living = current_occupants(places)
    own = [
        place
        for place in places
        if place.pk in living and same_name(living[place.pk].person.name, name)
    ]
    if len(own) == 1:
        [place] = own
        person = living[place.pk].person.name
        if _agree(floor, place.floor_key) and _agree(lodging, place.designation_key):
            return Home(place, said=f"{person} habite « {place.place} » : ce logement est choisi.")
        return Home(said=f"Le répertoire note {person} dans « {place.place} » : vérifiez le lieu.")
    if own or lodging or not floor:
        return NOWHERE
    for place in places:
        if place.floor_key == floor and not place.designation_key and place.pk in living:
            other = living[place.pk].person.name
            return Home(
                designation=_bare(name)[:100],
                said=f"À cet étage, le répertoire note déjà le logement de {other} : un nouveau "
                f"est proposé, au nom de {name}.",
            )
    return NOWHERE
