"""Tableau « À facturer » (US4, FR-007, data-model.md « Tableau À facturer »).

Les éléments de la page « À facturer », lus par les mêmes fonctions (research.md R6) : les
interventions « Terminée » (``billing.ready_to_invoice``) et les chantiers terminés sans
référence de facture du fournisseur des chantiers (``sites.provider().office``), avec leurs
travaux supplémentaires « À facturer ». Rien pour un compte qui n'est pas du bureau.
"""

from datetime import date

from django.urls import reverse

from apps.core.search import fold
from apps.interventions import billing, sites, tracking

from ..columns import Column, Link, Table
from ..forms import FilterForm, choice
from . import intervention_place

NOUN = ("élément", "éléments")
INTERVENTION, WORKSITE = "Intervention", "Chantier"
TABLE = Table(
    slug="a-facturer",
    title="À facturer",
    columns=(
        Column("type", "Type"),
        Column("number", "Numéro", "link"),
        Column("client", "Client"),
        Column("place", "Lieu"),
        Column("end", "Fin", "date"),
        Column("works", "Travaux à facturer", "int"),
    ),
    sort="end",
    order="asc",
    empty="Rien à facturer pour ces filtres.",
)
TYPES = [("", "Tous"), ("interventions", "Interventions"), ("chantiers", "Chantiers")]


class Filters(FilterForm):
    search_help = "Numéro, client, lieu ou objet."
    type = choice("Type", TYPES)


def _interventions(user, text: str) -> list[dict]:
    found, _text = tracking.searched(billing.ready_to_invoice(user), {"q": text})
    return [
        {
            "type": INTERVENTION,
            "number": Link(
                intervention.number, reverse("interventions:detail", args=[intervention.number])
            ),
            "client": intervention.requester.name,
            "place": intervention_place(intervention.location),
            # La « Date » de la page « À facturer » : le jour de l'intervention.
            "end": intervention.intervention_date,
            "works": None,
        }
        for intervention in found
    ]


def _worksites(today: date, text: str) -> list[dict]:
    box = sites.provider().office(today).invoice_box
    if box is None:  # aucune app des chantiers inscrite
        return []
    wanted = fold(text)
    lines = []
    for line in box.context["lines"].rows:
        card = line.card
        if wanted and wanted not in fold(f"{card.number} {card.name} {card.client} {card.place}"):
            continue
        lines.append(
            {
                "type": WORKSITE,
                "number": Link(card.number, card.url),
                "client": card.client,
                "place": card.place,
                "end": card.last_day,
                "works": line.billable,
            }
        )
    return lines


def rows(user, filters: dict, today: date) -> list[dict]:
    """Ce que montre « À facturer » à ce compte du bureau, filtré par type et recherche."""
    if not user.allows("office"):
        return []
    lines = []
    if filters["type"] != "chantiers":
        lines += _interventions(user, filters["q"])
    if filters["type"] != "interventions":
        lines += _worksites(today, filters["q"])
    return lines
