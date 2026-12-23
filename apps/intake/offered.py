"""Plusieurs adresses sur un même bon (recette du 22.12.2026, R01-1, R04-7 ; D-742, D-752).

Sur un PDF, on ne sait pas laquelle est celle des travaux : rien n'est rempli, chacune l'est en un
toucher. Dans un e-mail sans PDF, ce sont plusieurs demandes : chacune devient son intervention, et
l'e-mail reste à traiter tant qu'il en reste une.
"""

from dataclasses import dataclass

from . import proposals
from .models import DONE, ReceivedOrder
from .places import Address


@dataclass(frozen=True)
class Offer:
    """Une adresse à choisir ; ``number`` : l'intervention déjà créée pour elle."""

    rank: int
    text: str
    current: bool = False
    number: str = ""


def _address(entry: dict) -> Address:
    return Address(entry["street"], entry["number"], entry["postal_code"], entry["city"])


def _text(entry: dict) -> str:
    street = f"{entry['street']} {entry['number']}".strip()
    place = f"{entry['postal_code']} {entry['city']}".strip()
    return ", ".join(part for part in (street, place) if part)


def number_of(order: ReceivedOrder, rank: int) -> str:
    """Numéro de l'intervention déjà créée pour cette adresse ; vide sinon, ou quand le bon vient
    d'être clos par une autre personne (ses adresses sont effacées)."""
    if not 0 < rank <= len(order.proposed_addresses):
        return ""
    return order.proposed_addresses[rank - 1].get(DONE, "")


def left(order: ReceivedOrder, rank: int = 0) -> int:
    """Demandes de l'e-mail encore à créer, sans compter celle qui est choisie."""
    if not order.has_several_requests:
        return 0
    return sum(
        1
        for place, entry in enumerate(order.proposed_addresses, start=1)
        if place != rank and not entry.get(DONE)
    )


def asked(order: ReceivedOrder, value) -> int:
    """Rang de l'adresse choisie (« ?adresse=2 ») ; sans choix, la première demande d'un e-mail
    encore à créer, et rien (0) pour un PDF."""
    text = str(value or "")
    if text.isascii() and text.isdecimal() and 0 < int(text[:3]) <= len(order.proposed_addresses):
        return int(text[:3])
    if not order.has_several_requests:
        return 0
    for place, entry in enumerate(order.proposed_addresses, start=1):
        if not entry.get(DONE):
            return place
    return 1


def offers(order: ReceivedOrder, rank: int = 0) -> list[Offer]:
    if len(order.proposed_addresses) < 2:
        return []
    return [
        Offer(place, _text(entry), place == rank, entry.get(DONE, ""))
        for place, entry in enumerate(order.proposed_addresses, start=1)
    ]


def located(order: ReceivedOrder, rank: int):
    """L'adresse choisie d'un bon et l'immeuble du répertoire, s'il est connu."""
    return proposals.located(_address(order.proposed_addresses[rank - 1]))


def choose(order: ReceivedOrder, rank: int) -> None:
    """Les propositions du bon deviennent celles de l'adresse choisie : d'un e-mail, toute la
    demande est relue (contact, étage, problème) ; d'un PDF, seulement l'adresse change. En
    mémoire : ouvrir une page n'écrit rien."""
    if order.has_several_requests:
        values = proposals.propose(
            "",
            order.sender,
            order.message_text,
            sender_name=order.sender_name,
            subject=order.subject,
            rank=rank - 1,
        ).fields()
        del values["proposed_addresses"]
        for name, value in values.items():
            setattr(order, name, value)
    else:
        address, order.proposed_building = located(order, rank)
        order.proposed_street, order.proposed_number = address.street, address.number
        order.proposed_postal_code, order.proposed_city = address.postal_code, address.city
