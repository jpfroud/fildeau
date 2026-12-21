"""Tableau d'essai des tests de la page et de l'export (lot F15) : valeurs fictives choisies pour
le tri, les filtres et la neutralisation des formules.

Les essais le posent à la place du tableau « Chantiers » (même adresse, même vue), pour
éprouver la page et l'export communs sans dépendre d'une source.
"""

from decimal import Decimal

import pytest
from django import forms

from apps.tables import listings
from apps.tables.columns import Column, Link, Table
from apps.tables.forms import FilterForm, choice

PROFIT = Decimal("8642.75")
TABLE = Table(
    slug="chantiers",
    title="Essai",
    columns=(
        Column("number", "Numéro", "link"),
        Column("client", "Client"),
        Column("amount", "Montant", "money"),
        Column("profit", "Rentabilité", "money", roles="direction"),
    ),
    sort="number",
    empty="Aucune ligne ne correspond à ces filtres (essai).",
)


class Filters(FilterForm):
    search_help = "Numéro ou client."
    etat = choice("État", [("", "Tous"), ("ouvert", "Ouverts"), ("ferme", "Fermés")])
    retard = forms.BooleanField(label="En retard", required=False)


def make_rows(count: int) -> list[dict]:
    clients = ["=1+1 Exemple", "+Sacha Exemple", "-Noé Rivière", "@Camille Exemple"]
    return [
        {
            "number": Link(f"E-{index:05d}", f"/essai/{index}/"),
            "client": clients[index % 4],
            "amount": Decimal(index) + Decimal("0.50"),
            "profit": PROFIT,
            "state": "ouvert" if index % 2 else "ferme",
        }
        for index in range(1, count + 1)
    ]


class Source:
    """Source d'essai : ``count`` lignes, filtrées par l'état et la recherche."""

    def __init__(self, count: int):
        self.count = count
        self.calls: list[dict] = []

    def __call__(self, user, filters, today):
        self.calls.append(filters)
        rows = make_rows(self.count)
        if filters["etat"]:
            rows = [row for row in rows if row["state"] == filters["etat"]]
        if filters["q"]:
            wanted = filters["q"].casefold()
            rows = [
                row
                for row in rows
                if wanted in row["number"].text.casefold() or wanted in row["client"].casefold()
            ]
        return rows


@pytest.fixture
def trial(monkeypatch):
    """Pose le tableau d'essai (4 lignes) ; ``trial(n)`` en pose un de ``n`` lignes."""

    def install(count: int = 4) -> Source:
        source = Source(count)
        listing = listings.Listing(TABLE, Filters, source, "tables:worksites", ("ligne", "lignes"))
        monkeypatch.setitem(listings.LISTINGS, TABLE.slug, listing)
        return source

    install()
    return install
