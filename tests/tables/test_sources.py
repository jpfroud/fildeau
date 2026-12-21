"""Source du tableau « Chantiers » (US1, FR-003, FR-004, data-model.md « Tableau Chantiers »).

Chaque ligne lit les mêmes chiffres que la fiche du chantier (lots F5 et F7) ; un chantier
facturé n'a plus de reste à facturer ; les annulés n'apparaissent qu'avec leur filtre ; la
rentabilité n'existe que pour la Direction. Chantiers fictifs de ``make.table_sites``.
"""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.tables.columns import Link, Note
from apps.tables.sources import worksites as source
from apps.worksites import finance, hours
from tests.tables import make

pytestmark = pytest.mark.django_db


def _rows(user, sites, **params):
    filters = source.Filters({key: str(value) for key, value in params.items()}).filters()
    return {row["number"].text: row for row in source.rows(user, filters, sites.today)}


def test_each_row_reads_like_the_worksite_sheet(bureau, technicien, sites):
    found = _rows(bureau, sites)
    running = found[sites.running.number]
    url = reverse("worksites:detail", args=[sites.running.number])
    assert running == {
        "number": Link(sites.running.number, url),
        "name": Link("Villa Exemple", url),
        "client": sites.running.requester.name,
        "place": f"{sites.running.building.street_line}, {sites.running.building.city}",
        "manager": technicien.display_name,
        "state": "En cours",
        "progress": "1 / 2",
        "due": sites.today + timedelta(days=7),
        "late": None,
        "quote": Decimal("48763.20"),
        "deposits": Decimal("10000.00"),
        "remaining": Decimal("38763.20"),
        "budget": 40 * 60,
        "hours": 1530,
        "works": 2,
    }
    late = found[sites.late.number]
    assert (late["state"], late["progress"], late["due"], late["late"]) == (
        "En cours",
        "0 / 1",
        sites.today - timedelta(days=3),
        3,
    )
    finished = found[sites.finished.number]
    assert (finished["state"], finished["progress"], finished["due"]) == ("Terminé", "1 / 1", None)
    assert finished["deposits"] == Decimal("5000.00")
    assert finished["remaining"] == Decimal("15000.00")
    billed = found[sites.billed.number]
    assert (billed["state"], billed["remaining"]) == ("Facturé", None)
    no_quote = found[sites.no_quote.number]
    assert (no_quote["state"], no_quote["progress"]) == ("En préparation", "0 / 0")
    assert (no_quote["quote"], no_quote["remaining"]) == (None, None)
    assert no_quote["hours"] == Note("Heures pas disponibles")
    assert sites.cancelled.number not in found
    assert all("profit" not in row for row in found.values())


@pytest.mark.parametrize("name", ["running", "finished"])
def test_the_figures_are_those_of_the_financial_card(bureau, sites, name):
    """Même règle que la carte « Suivi financier » du panneau du bureau (lot F7)."""
    worksite = getattr(sites, name)
    card = finance.card(
        worksite,
        works=list(worksite.extra_works.all()),
        hours=hours.of(worksite, timezone.now()),
        finished=name == "finished",
        direction=False,
    )
    row = _rows(bureau, sites)[worksite.number]
    assert row["quote"] == card.quote
    assert row["deposits"] == card.balance.deposits
    assert row["remaining"] == card.balance.remaining
    assert row["works"] == card.billable
    if card.budget is not None:
        assert row["budget"] == card.budget.hours * 60
    assert row["hours"] == hours.of(worksite, timezone.now()).minutes


def test_direction_reads_the_profitability(bureau, direction, sites):
    make.hourly_rate(bureau)
    found = _rows(direction, sites)
    assert found[sites.running.number]["profit"] == make.RUNNING_PROFIT
    assert found[sites.finished.number]["profit"] == make.FINISHED_PROFIT
    assert found[sites.no_quote.number]["profit"] == Note(
        "Il manque le montant du devis, les heures du chantier"
    )


def test_without_hourly_rate_the_profitability_says_what_is_missing(direction, sites):
    assert _rows(direction, sites)[sites.running.number]["profit"] == Note(
        "Il manque le coût horaire moyen"
    )


def test_filters_change_the_rows(bureau, technicien, sites):
    def numbers(**params):
        return set(_rows(bureau, sites, **params))

    everyone = {
        sites.running.number,
        sites.late.number,
        sites.finished.number,
        sites.billed.number,
        sites.no_quote.number,
    }
    assert numbers() == everyone
    assert numbers(etat="annules") == {sites.cancelled.number}
    assert numbers(etat="tous") == everyone | {sites.cancelled.number}
    assert numbers(etat="termines") == {sites.finished.number, sites.billed.number}
    assert numbers(responsable=technicien.pk) == {sites.running.number}
    assert numbers(retard="on") == {sites.late.number}
    assert numbers(reste="on") == {sites.running.number, sites.late.number, sites.finished.number}
    assert numbers(q="riviere") == {sites.finished.number}
    assert numbers(q=sites.late.number) == {sites.late.number}


def test_unknown_filter_values_are_ignored(bureau, sites):
    assert set(_rows(bureau, sites, etat="inconnu", responsable="999999")) == (
        set(_rows(bureau, sites))
    )
