"""Tableau « Chantiers » (US1, FR-003, FR-004, data-model.md « Tableau Chantiers »)."""

from datetime import date

from ..columns import Column, Table
from ..forms import FilterForm

NOUN = ("chantier", "chantiers")
TABLE = Table(
    slug="chantiers",
    title="Chantiers",
    columns=(
        Column("number", "Numéro", "link"),
        Column("name", "Nom", "link"),
        Column("client", "Client"),
        Column("place", "Lieu"),
        Column("manager", "Responsable"),
        Column("state", "État"),
        Column("progress", "Avancement"),
        Column("due", "Échéance", "date"),
        Column("late", "Retard", "days"),
        Column("quote", "Devis", "money"),
        Column("deposits", "Acomptes", "money"),
        Column("remaining", "Reste à facturer", "money"),
        Column("budget", "Budget d'heures", "minutes"),
        Column("hours", "Heures du chantier", "minutes"),
        Column("works", "Travaux à facturer", "int"),
        Column("profit", "Rentabilité", "money", roles="direction"),
    ),
    sort="number",
    empty="Aucun chantier ne correspond à ces filtres.",
)


class Filters(FilterForm):
    search_help = "Numéro, nom, client ou lieu."


def rows(user, filters: dict, today: date) -> list[dict]:
    """Lignes du tableau : chantiers visibles du bureau (US1, à venir)."""
    return []
