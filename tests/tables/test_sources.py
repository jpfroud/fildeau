"""Source du tableau « Chantiers » (US1, FR-003, FR-004, data-model.md « Tableau Chantiers »).

Chaque ligne lit les mêmes chiffres que la fiche du chantier (lots F5 et F7) ; un chantier
facturé n'a plus de reste à facturer ; les annulés n'apparaissent qu'avec leur filtre ; la
rentabilité n'existe que pour la Direction. Chantiers fictifs de ``make.table_sites``.
"""

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions.models import Status
from apps.tables.columns import Link, Note
from apps.tables.sources import hours as month_hours
from apps.tables.sources import no_order
from apps.tables.sources import worksites as source
from apps.timesheets import days, rules
from apps.worksites import finance, hours
from tests import factories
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


# Tableau « Sans bon reçu » (US2, FR-005, data-model.md « Tableau Sans bon reçu ») --------------


@pytest.fixture
def orders(bureau, technicien, technicien_b):
    """Interventions fictives : sans bon depuis 12 jours, bon joint, bon retiré, référence
    écrite sans fichier, annulée, et une reçue ce jour à 0 h (heure suisse)."""
    found = SimpleNamespace()
    found.waiting = make.created_days_ago(
        factories.planned(bureau, [technicien_b, technicien], make.worksite_make.today()), 12
    )
    found.joined = make.created_days_ago(factories.intervention(bureau), 20)
    make.work_order(found.joined, bureau)
    found.removed = make.created_days_ago(factories.intervention(bureau), 15)
    make.work_order(found.removed, bureau, removed=True)
    found.written = make.created_days_ago(factories.intervention(bureau, work_order_ref="B-77"), 8)
    found.cancelled = make.created_days_ago(factories.intervention(bureau), 40)
    factories.force_status(found.cancelled, Status.ANNULEE)
    found.midnight = make.created_days_ago(factories.intervention(bureau), 0, hour=0)
    return found


def _orders(user, **params):
    filters = no_order.Filters({key: str(value) for key, value in params.items()}).filters()
    return {
        row["number"].text: row for row in no_order.rows(user, filters, make.worksite_make.today())
    }


def test_interventions_without_a_kept_work_order(bureau, technicien, technicien_b, orders):
    found = _orders(bureau)
    assert set(found) == {
        orders.waiting.number,
        orders.removed.number,
        orders.written.number,
        orders.midnight.number,
    }
    waiting = found[orders.waiting.number]
    assert waiting["since"] == 12
    assert waiting["number"].url == reverse("interventions:detail", args=[orders.waiting.number])
    assert waiting["client"] == orders.waiting.requester.name
    assert waiting["state"] == orders.waiting.get_status_display()
    names = sorted([technicien, technicien_b], key=lambda user: (user.last_name, user.first_name))
    assert waiting["workers"] == ", ".join(user.display_name for user in names)
    assert found[orders.midnight.number]["since"] == 0  # 0 h à Zurich : 23 h la veille en UTC


def test_no_order_filters(bureau, orders):
    assert set(_orders(bureau, depuis=7)) == {
        orders.waiting.number,
        orders.removed.number,
        orders.written.number,
    }
    assert set(_orders(bureau, depuis=14)) == {orders.removed.number}
    assert set(_orders(bureau, depuis=30)) == set()
    assert set(_orders(bureau, depuis="inconnu")) == set(_orders(bureau))
    assert set(_orders(bureau, q=orders.written.number)) == {orders.written.number}
    state = orders.waiting.status
    assert orders.waiting.number in _orders(bureau, etat=state)
    assert set(_orders(bureau, etat=Status.ANNULEE)) == set(_orders(bureau))  # jamais les annulées


# Tableau « Heures par mois » (US3, FR-006, data-model.md « Tableau Heures par mois ») ---------


def _hours(user, **params):
    filters = month_hours.Filters({key: str(value) for key, value in params.items()}).filters()
    found = month_hours.rows(user, filters, make.HOURS_NOW.date())
    return {row["person"].text: row for row in found}


def _card(person, first):
    """La carte du mois de la personne (lot F6) : mêmes journées, même somme."""
    first, last = days.month_bounds(first)
    sheet = days.read([person], first, last, now=make.HOURS_NOW)
    return rules.totals(sheet.span(person.pk, first, last))


def test_hours_of_a_month_are_those_of_the_person_card(
    bureau, technicien, technicien_b, team_hours
):
    november = _hours(bureau, mois="2026-11")
    tom, lou = november[technicien.display_name], november[technicien_b.display_name]
    assert (lou["worked"], lou["extra"], lou["weeks"]) == (make.FULL_NOVEMBER, 0, "0 sur 5")
    assert (tom["worked"], tom["extra"], tom["weeks"]) == (make.FULL_NOVEMBER + 120, 120, "2 sur 5")
    assert tom["person"].url == reverse("timesheets:person", args=[technicien.pk])
    december = _hours(bureau, mois="2026-12")
    for person in (technicien, technicien_b):
        for first, found in ((date(2026, 11, 1), november), (date(2026, 12, 1), december)):
            card = _card(person, first)
            assert found[person.display_name]["worked"] == card.total
            assert found[person.display_name]["extra"] == max(card.extra, 0)
    assert december[technicien.display_name]["extra"] == 180  # le 2 décembre seulement
    counted = december[technicien_b.display_name]["weeks"].split(" sur ")[1]
    assert december[technicien.display_name]["weeks"] == f"1 sur {counted}"  # semaine du 30.11


def test_the_total_is_the_sum_of_the_rows(bureau, team_hours):
    filters = month_hours.Filters({"mois": "2026-11"}).filters()
    found = month_hours.rows(bureau, filters, make.HOURS_NOW.date())
    assert month_hours.total(found) == {
        "person": "Total",
        "worked": sum(row["worked"] for row in found),
        "extra": 120,
        "weeks": "2 sur 10",
    }


@pytest.mark.parametrize("month", ["2027-01", "2026-13", "novembre", "", "2024-11"])
def test_a_future_or_badly_written_month_reads_the_current_month(bureau, team_hours, month):
    assert month_hours.Filters({"mois": month}).filters()["mois"] == "2026-12"
    assert _hours(bureau, mois=month) == _hours(bureau)


def test_search_finds_a_person(bureau, technicien_b, team_hours):
    assert set(_hours(bureau, mois="2026-11", q="LAVABO")) == {technicien_b.display_name}
    assert _hours(bureau, q="personne inconnue") == {}
