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

from apps.interventions.counted import billable
from apps.interventions.models import Status
from apps.maintenance.models import MaintenanceRule
from apps.maintenance.models import State as MaintenanceState
from apps.tables.columns import Column, Link, Note, Pill, file_rows
from apps.tables.sources import hours as month_hours
from apps.tables.sources import maintenance as upcoming
from apps.tables.sources import no_order, to_invoice
from apps.tables.sources import worksites as source
from apps.timesheets import days, rules
from apps.worksites import finance, hours
from apps.worksites.models import ExtraWorkState
from tests import factories
from tests.tables import make
from tests.worksites import make as worksite_make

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
        "state": Pill("En cours", "ok"),
        "progress": "1 étape sur 2",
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
        Pill("En cours", "late"),
        "0 étape sur 1",
        sites.today - timedelta(days=3),
        3,
    )
    finished = found[sites.finished.number]
    assert (finished["state"], finished["progress"], finished["due"]) == (
        Pill("Terminé", "ok"),  # en vert, comme la fiche (lot L5, décision 19)
        "1 étape sur 1",
        None,
    )
    assert finished["deposits"] == Decimal("5000.00")
    assert finished["remaining"] == Decimal("15000.00")
    billed = found[sites.billed.number]
    assert (billed["state"], billed["remaining"]) == (Pill("Facturé", "off"), None)
    no_quote = found[sites.no_quote.number]
    assert (no_quote["state"], no_quote["progress"]) == (
        Pill("En préparation", "warn"),
        "Aucune étape",
    )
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
    """Décision 20 du plan du bureau (lot L5, D-411) : un chiffre pour un chantier terminé ou
    facturé ; rien (« — ») tant qu'il ne l'est pas, son chiffre changerait à chaque journée."""
    make.hourly_rate(bureau)
    found = _rows(direction, sites)
    assert found[sites.finished.number]["profit"] == make.FINISHED_PROFIT
    assert found[sites.billed.number]["profit"] == make.BILLED_PROFIT
    for name in ("running", "late", "no_quote"):
        assert found[getattr(sites, name).number]["profit"] is None, name
    # Une seule réserve, celle de la fiche du chantier, sous le tableau (D-430 et D-411 réunies).
    assert source.TABLE.columns[-1].note == finance.PROFIT_RESERVE


def test_a_finished_site_says_what_is_missing(bureau, direction, sites):
    site = worksite_make.worksite(bureau, name="Garage Fini", quote_amount=None)
    make.dated_step(
        site, bureau, start=sites.today - timedelta(9), end=sites.today - timedelta(8), done=True
    )
    assert _rows(direction, sites)[site.number]["profit"] == Note(
        "Il manque le montant du devis, les heures du chantier, le coût horaire moyen"
    )


def test_without_hourly_rate_the_profitability_says_what_is_missing(direction, sites):
    assert _rows(direction, sites)[sites.finished.number]["profit"] == Note(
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
    écrite sans fichier, annulée, une reçue ce jour à 0 h (heure suisse) ; puis, cachées par
    défaut (D-471), celle d'un particulier, une facturée et une non facturable."""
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
    private = factories.requester("Client Privé Fictif", kind="particulier")
    found.private = make.created_days_ago(
        factories.intervention(bureau, private, subject="Chauffe-eau à détartrer"), 9
    )
    found.invoiced = make.created_days_ago(factories.intervention(bureau), 25)
    factories.force_status(found.invoiced, Status.FACTUREE)
    found.unbilled = make.created_days_ago(factories.intervention(bureau), 18)
    factories.force_status(found.unbilled, Status.NON_FACTURABLE)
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
    assert waiting["state"].text == orders.waiting.get_status_display()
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


def test_no_order_shows_the_date_the_work_and_the_invoice_number(bureau, orders):
    """Rang 8 (D-470, D-586) : les colonnes de son tableau Excel ; « Intervention » est le jour
    du rendez-vous, rien sans rendez-vous ; « — » tant qu'aucune facture n'est notée."""
    found = _orders(bureau, etat="toutes", clients="tous")
    waiting = found[orders.waiting.number]
    assert waiting["date"] == make.worksite_make.today()
    assert waiting["work"] == orders.waiting.title
    assert waiting["invoice"] == ""
    assert found[orders.written.number]["date"] is None
    # L'export garde la date de « Suivi » (D-470) : sans rendez-vous, le jour de la réception.
    written = timezone.localdate(orders.written.created_at)
    assert found[orders.written.number]["tracked"] == written
    assert found[orders.private.number]["work"] == "Chauffe-eau à détartrer"
    assert found[orders.invoiced.number]["invoice"] == factories.INVOICE_REF
    columns = [column.key for column in no_order.TABLE.columns]
    assert columns == [
        "number",
        "date",
        "since",
        "client",
        "place",
        "work",
        "state",
        "workers",
        "invoice",
    ]


def test_no_order_leaves_out_private_clients_and_closed_work(bureau, orders):
    """Rang 8 (D-471) : un particulier n'envoie jamais de bon, une intervention close (facturée
    ou non facturable) n'en attend plus ; deux filtres les font revoir."""
    default = set(_orders(bureau))
    hidden = {orders.private.number, orders.invoiced.number, orders.unbilled.number}
    assert not default & hidden
    assert set(_orders(bureau, clients="particuliers")) == {orders.private.number}
    assert set(_orders(bureau, clients="tous")) == default | {orders.private.number}
    assert set(_orders(bureau, etat=Status.FACTUREE)) == {orders.invoiced.number}
    assert set(_orders(bureau, etat=Status.NON_FACTURABLE)) == {orders.unbilled.number}
    closed = {orders.invoiced.number, orders.unbilled.number}
    assert set(_orders(bureau, etat="toutes")) == default | closed
    assert set(_orders(bureau, etat="toutes", clients="tous")) == default | hidden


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


# Tableau « À facturer » (US4, FR-007, data-model.md « Tableau À facturer », R6) -------------


@pytest.fixture
def ready(bureau, sites):
    """Une intervention terminée (à facturer), une en cours et une facturée ; le chantier
    terminé de ``sites`` a un travail « À facturer »."""
    found = SimpleNamespace(done=factories.intervention(bureau))
    found.open = factories.intervention(bureau)
    factories.force_status(found.done, Status.TERMINEE)
    found.invoiced = factories.intervention(bureau)
    factories.force_status(found.invoiced, Status.FACTUREE)
    make.extra_work(sites.finished, bureau, ExtraWorkState.BILLABLE)
    return found


def _ready(user, **params):
    filters = to_invoice.Filters({key: str(value) for key, value in params.items()}).filters()
    found = to_invoice.rows(user, filters, make.worksite_make.today())
    return {row["number"].text: row for row in found}


def test_to_invoice_shows_the_items_of_the_to_invoice_page(office, bureau, sites, ready):
    found = _ready(bureau)
    assert set(found) == {ready.done.number, sites.finished.number}
    page = office.get(reverse("billing:to_invoice")).content.decode()
    for row in found.values():
        assert f'href="{row["number"].url}"' in page
    for absent in (ready.open, ready.invoiced):
        assert reverse("interventions:detail", args=[absent.number]) not in page
    done, site = found[ready.done.number], found[sites.finished.number]
    assert (done["type"], done["client"], done["works"]) == (
        "Intervention",
        ready.done.requester.name,
        None,
    )
    assert (site["type"], site["client"], site["works"]) == (
        "Chantier",
        sites.finished.requester.name,
        1,
    )
    assert site["end"] == sites.today - timedelta(days=15)
    # G9 : de quoi il s'agit et ce qui se facture, comme la page « À facturer ».
    assert (done["subject"], site["subject"]) == (ready.done.title, sites.finished.name)
    assert site["billable"] is None
    counted = billable(ready.done.time_entries.all(), ready.done.counted_minutes).billable
    assert done["billable"] == (counted or None)


def test_to_invoice_filters(bureau, technicien, sites, ready):
    assert set(_ready(bureau, type="interventions")) == {ready.done.number}
    assert set(_ready(bureau, type="chantiers")) == {sites.finished.number}
    assert set(_ready(bureau, q=sites.finished.number)) == {sites.finished.number}
    assert set(_ready(bureau, q=ready.done.number)) == {ready.done.number}
    assert _ready(technicien) == {}  # jamais « à facturer » au terrain, même hors de la page


def test_to_invoice_finds_a_worksite_like_the_worksite_list(bureau, sites, ready):
    """R36-1, R38-11 (D-678) : l'adresse entière et le numéro du devis, dans n'importe quel
    ordre."""
    site = sites.finished
    type(site).objects.filter(pk=site.pk).update(quote_reference="DE-2026-0147")
    place = site.building
    for typed in (
        "DE-2026-0147",
        f"{place.number} {place.street}",
        f"{place.postal_code} {place.city} {place.number}",
    ):
        assert set(_ready(bureau, type="chantiers", q=typed)) == {site.number}, typed
    assert _ready(bureau, type="chantiers", q="DE-2026-0999") == {}


def test_the_worksite_table_finds_the_quote_and_the_invoice(bureau, sites):
    """R38-11 (D-678) : la même recherche que la liste des chantiers."""
    type(sites.finished).objects.filter(pk=sites.finished.pk).update(quote_reference="DE-2026-0147")
    assert set(_rows(bureau, sites, q="DE-2026-0147")) == {sites.finished.number}


# Tableau « Entretiens à venir » (US4, FR-008, data-model.md « Tableau Entretiens à venir ») --


@pytest.fixture
def upkeep(bureau):
    """Entretiens actifs à 100, 10 et 40 jours, et un suspendu à 20 jours."""
    today = make.worksite_make.today()
    for days_ahead in (100, 10, 40, 20):
        rule = factories.maintenance_rule(
            bureau,
            first_due=today + timedelta(days=days_ahead),
            subject=f"Contrôle à {days_ahead} jours",
        )
    MaintenanceRule.objects.filter(pk=rule.pk).update(state=MaintenanceState.SUSPENDED)
    return today


def _dues(user, today, **params):
    filters = upcoming.Filters({key: str(value) for key, value in params.items()}).filters()
    return [(row["due"] - today).days for row in upcoming.rows(user, filters, today)]


def test_upcoming_maintenance_in_the_chosen_period(bureau, upkeep):
    assert _dues(bureau, upkeep) == [10, 40]  # 60 prochains jours par défaut, par échéance
    assert _dues(bureau, upkeep, periode=30) == [10]
    assert _dues(bureau, upkeep, periode=90) == [10, 40]
    assert _dues(bureau, upkeep, periode=45) == _dues(bureau, upkeep, periode="") == [10, 40]
    assert _dues(bureau, upkeep, periode=90, q="40 JOURS") == [40]
    row = upcoming.rows(bureau, upcoming.Filters({}).filters(), upkeep)[0]
    assert row["subject"].text == "Contrôle à 10 jours"
    assert row["state"] == Pill("Actif", "ok")  # G13 : pastille de la liste des entretiens
    assert row["rhythm"] == "Tous les 6 mois"
    assert row["created"] <= row["due"]


def test_the_file_takes_the_value_kept_for_the_export():
    """D-586 : la page montre « Intervention » (le rendez-vous, rien sans rendez-vous) ; le
    fichier garde « Date » et sa valeur, la date de « Suivi » (D-470), lue sous ``export_key``."""
    day = date(2026, 12, 8)
    page = Column("date", "Intervention", "date", export_label="Date", export_key="tracked")
    plain = Column("date", "Date", "date")
    work = Column("work", "Travail")
    kept = file_rows([{"date": None, "tracked": day, "work": "Fuite"}], [page, work])
    assert kept == file_rows([{"date": day, "work": "Fuite"}], [plain, work])
