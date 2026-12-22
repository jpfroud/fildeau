"""Une adresse écrite en une fois : rue et numéro, NPA et localité (constat R56-1, D-731).

La fiche d'un client garde son adresse en texte libre. ``written`` l'écrit toujours de la même
façon : la rue et son numéro, puis le NPA et la localité à la ligne. ``parts`` la relit en trois
morceaux pour remplir les champs d'un immeuble ; une adresse qui ne se lit pas sûrement (case
postale, « chez », un seul morceau, quatre) rend ``None`` : elle est montrée, jamais devinée.
"""

import re
from dataclasses import dataclass

from django.urls import reverse

from . import normalize
from .models import Building, Requester, RequesterKind

# Un mot à la fois : « 3 », « 3b », « 12-14 » ; « 31-Décembre » n'est pas un numéro.
_NUMBER = re.compile(r"\d+[a-z]?(?:[-/]\d+[a-z]?)?", re.IGNORECASE)
_NUMBER_END = re.compile(r"bis|ter|quater|[a-z]", re.IGNORECASE)
_PLACE = re.compile(r"(?:CH-|F-)?(\d{4,5}) (\D.*)", re.IGNORECASE)
_NOT_A_STREET = ("case postale", "cp ", "c.p.", "c/o", "chez ", "p.a.")


def _pieces(address: str) -> list[str]:
    """Les morceaux d'une adresse, séparés par une ligne ou une virgule, sans espaces en trop."""
    found = (" ".join(piece.split()) for piece in re.split(r"[\r\n,]", address or ""))
    return [piece for piece in found if piece]


def written(*, street: str, number: str, postal_code: str, city: str) -> str:
    """L'adresse telle qu'une fiche la garde, sur deux lignes."""
    return f"{street} {number}".strip() + f"\n{postal_code} {city}"


def split_street(text: str) -> tuple[str, str]:
    """« Chemin du Modèle 3 » : la rue, puis son numéro (« » s'il n'y en a pas) ; « 3 b » et
    « 3 bis » sont un numéro."""
    words = text.split()
    for size in (2, 1):
        head, tail = words[:-size], words[-size:]
        if not head or not _NUMBER.fullmatch(tail[0]):
            continue
        if size == 1 or _NUMBER_END.fullmatch(tail[1]):
            return " ".join(head).rstrip(" ,"), " ".join(tail)
    return " ".join(words), ""


def parts(address: str) -> dict | None:
    """Rue, numéro, NPA et localité d'une adresse écrite, ou ``None`` si elle ne se lit pas
    sûrement en rue, puis NPA et localité."""
    pieces = _pieces(address)
    place = _PLACE.fullmatch(pieces[-1]) if len(pieces) == 2 else None
    if place is None or f"{pieces[0]} ".lower().startswith(_NOT_A_STREET):
        return None
    street, number = split_street(pieces[0])
    return {"street": street, "number": number, "postal_code": place[1], "city": place[2]}


def same(first: str, second: str) -> bool:
    """Deux adresses comparées comme deux immeubles : « ch. du Modèle 3 » vaut « Chemin du
    Modèle 3 » ; celles qui ne se lisent pas en morceaux, mot à mot."""
    return _key(first) == _key(second)


def _key(address: str) -> str:
    read = parts(address)
    return normalize.building_key(**read) if read else normalize.text(address)


# « Son adresse » sous « Immeuble » (« Nouvelle intervention ») ------------------------------------


@dataclass(frozen=True)
class OwnAddress:
    """La ligne « Son adresse : … · Choisir ». Vide, elle efface celle du client d'avant ;
    ``choose_url`` manque quand l'adresse ne remplit pas les champs."""

    text: str = ""
    choose_url: str = ""
    oob: bool = False

    template = "directory/pickers/own_address.html"


def _known(requester: Requester | None) -> bool:
    """Un client privé dont la fiche a une adresse ; jamais une régie : la sienne n'est pas celle
    de l'immeuble."""
    return (
        requester is not None
        and requester.kind != RequesterKind.REGIE
        and bool(requester.address.strip())
    )


def own_address(requester: Requester | None, *, place: str = "", oob: bool = False) -> OwnAddress:
    """L'adresse du client, proposée ; rien pour une régie, sans adresse, ou si l'immeuble déjà
    choisi ou écrit (``place``, sa clé normalisée) est le sien."""
    if not _known(requester):
        return OwnAddress(oob=oob)
    read = parts(requester.address)
    if read is not None and normalize.building_key(**read) == place:
        return OwnAddress(oob=oob)
    url = f"{reverse('directory:choose', args=['immeubles'])}?demandeur={requester.pk}"
    return OwnAddress(", ".join(_pieces(requester.address)), url if read else "", oob)


def home(pk: int | None) -> tuple[Building | None, dict]:
    """« Choisir » : l'immeuble connu à l'adresse de ce client, sinon les champs à remplir."""
    requester = Requester.objects.filter(pk=pk).first() if pk else None
    read = parts(requester.address) if _known(requester) else None
    if read is None:
        return None, {}
    known = Building.objects.select_related("managing_agency", "concierge")
    return known.filter(normalized_key=normalize.building_key(**read)).first(), read
