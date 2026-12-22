"""Statistiques de la Direction (US5, data-model.md « Séries des statistiques », D-342,
research.md R7) : demandées et terminées par mois, délais médians, heures par personne et
rentabilité des chantiers terminés. Données fictives ; le 21.12.2026 à 8 h, heure suisse."""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.tables import stats
from apps.tables.sources import hours as month_hours
from apps.worksites import finance
from apps.worksites.models import Worksite
from tests import factories
from tests.tables import make

pytestmark = pytest.mark.django_db
TODAY = make.HOURS_NOW.date()


def _at(year, month, day, hour=9, minute=0):
    return timezone.make_aware(datetime(year, month, day, hour, minute))


def _request(actor, moment):
    found = factories.intervention(actor)
    type(found).objects.filter(pk=found.pk).update(created_at=moment)
    return found


def _journal(intervention, action, moment, new=""):
    AuditEntry.objects.create(
        action=action,
        object_type="intervention",
        object_id=str(intervention.pk),
        at=moment,
        new_value=new,
    )


@pytest.mark.parametrize(
    ("value", "first", "key"),
    [
        ("", date(2026, 1, 1), "12-mois"),
        ("12-mois", date(2026, 1, 1), "12-mois"),
        ("2025", date(2025, 1, 1), "2025"),
        ("2027", date(2026, 1, 1), "12-mois"),
        ("2021", date(2026, 1, 1), "12-mois"),
        ("abc", date(2026, 1, 1), "12-mois"),
    ],
)
def test_the_period_is_twelve_months_or_a_calendar_year(value, first, key):
    chosen = stats.period(value, TODAY)
    assert (chosen.key, chosen.first, len(chosen.months)) == (key, first, 12)
    assert chosen.last == date(chosen.first.year, 12, 31)


def test_january_reads_january_only(direction):
    """V-G12 (relecture du bureau) : en janvier 2027, « Année 2027 » montrait douze mois, dont
    onze à venir à zéro, et la tuile « Demandes – Décembre 2027 : 0 ». Elle s'arrête au mois en
    cours ; une année passée garde ses douze mois. Le mois se lit une fois, au-dessus des tuiles
    (G11)."""
    january = date(2027, 1, 4)
    chosen = stats.period("2027", january)
    assert chosen.months == (date(2027, 1, 1),)
    assert (chosen.first, chosen.last) == (date(2027, 1, 1), date(2027, 1, 31))
    assert len(stats.period("2026", january).months) == 12
    assert len(stats.period("2026", TODAY).months) == 12  # en décembre : toute l'année
    # La page elle-même, sans avancer l'horloge de la connexion (session, double authentification).
    shown = stats.page(direction, chosen, january, timezone.make_aware(datetime(2027, 1, 4, 10)))
    assert shown["month"] == "Janvier 2027"
    assert [tile.label for tile in shown["tiles"]][:2] == ["Demandes", "Terminées"]
    cards = repr(shown["cards"])
    assert "écembre 2027" not in cards
    assert "en janvier 2027" in cards


def test_requested_and_finished_by_swiss_month(bureau, direction):
    for day in range(5):
        _request(bureau, _at(2026, 10, 1 + day))
    november = [_request(bureau, _at(2026, 11, 2 + day)) for day in range(8)]
    _request(bureau, _at(2026, 12, 1, 0, 30))  # 30.11 à 23 h 30 en UTC : décembre en Suisse
    _journal(november[0], stats.STATUS, _at(2026, 10, 30), "Terminée")  # impossible, mais lu
    _journal(november[0], stats.STATUS, _at(2026, 11, 20), "Terminée")  # pas une seconde fois
    _journal(november[1], stats.STATUS, _at(2026, 11, 21), "En cours")
    _journal(november[2], stats.STATUS, _at(2026, 12, 1, 0, 30), "Terminée")
    found = {
        month.first: month for month in stats.interventions(direction, stats.period("", TODAY))
    }
    assert (found[date(2026, 10, 1)].requested, found[date(2026, 11, 1)].requested) == (5, 8)
    assert found[date(2026, 12, 1)].requested == 1
    assert found[date(2026, 9, 1)].requested == found[date(2026, 9, 1)].finished == 0
    assert [found[date(2026, m, 1)].finished for m in (10, 11, 12)] == [1, 0, 1]


def test_delays_are_medians_in_tenths_of_a_day_with_their_count(bureau, direction):
    created = _at(2026, 11, 2)
    jobs = [_request(bureau, created) for _ in range(4)]
    for job, hours_later in zip(jobs, (60, 24, 96), strict=False):  # le 4e jamais démarré
        _journal(job, stats.STARTED, created + timedelta(hours=hours_later))
    _journal(jobs[0], stats.STARTED, created + timedelta(hours=200))  # seul le premier compte
    _journal(jobs[0], stats.STATUS, created + timedelta(hours=30), "Terminée")
    november = next(
        month
        for month in stats.interventions(direction, stats.period("", TODAY))
        if month.first == date(2026, 11, 1)
    )
    assert november.start_delay == stats.Delay(Decimal("2.5"), 3)  # 2,5 j, 1 j et 4 j
    assert november.end_delay == stats.Delay(Decimal("1.3"), 1)  # 1,25 j arrondi au dixième
    october = next(
        m
        for m in stats.interventions(direction, stats.period("", TODAY))
        if m.first == date(2026, 10, 1)
    )
    assert october.start_delay == stats.Delay(None, 0)


@pytest.mark.parametrize("count", [3, 30])
def test_imported_interventions_are_neither_requested_nor_timed(
    bureau, direction, count, django_assert_num_queries
):
    """D-477 : une intervention importée (journal « Importée ») n'est ni demandée, ni terminée,
    ni dans les délais, même remise à facturer après l'import (« Facturée » puis « Terminée ») ;
    les autres comptent comme avant ; une requête de plus, quel que soit leur nombre."""
    created = _at(2026, 11, 2)
    followed = _request(bureau, created)
    _journal(followed, stats.STARTED, created + timedelta(hours=24))
    _journal(followed, stats.STATUS, created + timedelta(hours=48), "Terminée")
    for _ in range(count):
        imported = _request(bureau, created)
        _journal(imported, stats.IMPORTED, _at(2026, 12, 1))
        _journal(imported, stats.STATUS, _at(2026, 12, 3), "Terminée")  # remise à facturer
    with django_assert_num_queries(4):
        months = stats.interventions(direction, stats.period("", TODAY))
    november = next(month for month in months if month.first == date(2026, 11, 1))
    december = next(month for month in months if month.first == date(2026, 12, 1))
    assert (november.requested, november.finished) == (1, 1)
    assert (december.requested, december.finished) == (0, 0)
    assert november.start_delay == stats.Delay(Decimal("1.0"), 1)
    assert november.end_delay == stats.Delay(Decimal("2.0"), 1)


def test_hours_by_person_equal_the_monthly_table(bureau, technicien, technicien_b, team_hours):
    chosen = stats.period("", TODAY)
    found = dict(stats.hours_by_person(chosen, make.HOURS_NOW))
    for person in (technicien, technicien_b):
        monthly = 0
        for first in chosen.months:
            filters = month_hours.Filters({"mois": f"{first:%Y-%m}"}).filters()
            rows = month_hours.rows(bureau, filters, TODAY)
            monthly += sum(
                row["worked"] for row in rows if row["person"].text == person.display_name
            )
        assert found[person.display_name] == monthly


def test_profitability_of_the_finished_worksites(bureau, sites):
    chosen = stats.period("", sites.today)
    assert stats.profitability(chosen, sites.today, timezone.now()) is None  # pas de coût horaire
    make.hourly_rate(bureau)
    found = stats.profitability(chosen, sites.today, timezone.now())
    assert {site.number: site.amount for site in found.sites} == {
        sites.finished.number: make.FINISHED_PROFIT,
        sites.billed.number: Decimal("48064.00"),  # 48 763,20 − 480 min × 87,40 ÷ 60
    }
    assert found.missing == 0


def test_the_page_says_when_the_hourly_cost_is_not_set(boss, bureau, sites):
    page = boss.get("/tableaux/statistiques/").content.decode()
    assert stats.NO_RATE in page
    make.hourly_rate(bureau)
    page = boss.get("/tableaux/statistiques/", {"periode": "abc"}).content.decode()
    assert stats.NO_RATE not in page
    assert 'id="stat-rentabilite-titre"' in page
    assert '<option value="12-mois" selected>12 derniers mois</option>' in page


def test_the_chart_carries_the_reserve_and_writes_a_loss_in_words(boss, bureau, sites):
    """Décision 20 du plan du bureau (lot L5, D-411) : la réserve du tableau « Chantiers » sous
    le graphique ; une perte s'écrit « Perte de CHF … », sur la barre et dans ses chiffres."""

    Worksite.objects.filter(pk=sites.finished.pk).update(quote_amount=Decimal("1000.00"))
    make.hourly_rate(bureau)
    page = boss.get("/tableaux/statistiques/").content.decode()
    assert f'<p class="hint tbl-note">{escape(finance.PROFIT_RESERVE)}</p>' in page
    assert ">Perte de CHF 2&#x27;496.00<" in page
    assert "CHF -2" not in page


def test_each_tile_carries_its_icon(boss):
    """Tuiles comme celles du tableau de bord : une icône en couleur chacune (planche T046)."""
    response = boss.get(reverse("tables:stats"))
    tiles = response.context["tiles"]
    assert [tile.icon for tile in tiles] == [
        "tbl-tile--requested",
        "tbl-tile--finished",
        "tbl-tile--start",
        "tbl-tile--end",
    ]
    assert response.content.decode().count('class="tile tbl-tile--') == 4


def test_the_second_series_shows_its_hatching(boss):
    """Une règle CSS « fill » l'emporterait sur fill="url(#…)" : la barre hachurée n'a pas la
    classe tbl-bar (planche T046, SC-006), ni dans le graphique ni dans la légende."""
    html = boss.get(reverse("tables:stats")).content.decode()
    hatched = re.findall(r'<rect class="([^"]*)"[^>]*fill="url\(#[^"]*-hachures\)"', html)
    assert hatched and set(hatched) == {"tbl-bar--hatched"}


def test_the_current_year_stops_at_the_current_month():
    """G12 : dès janvier, l'année en cours ne montre pas les mois à venir à zéro ; une année
    passée garde ses douze mois."""
    march = date(2027, 3, 15)
    chosen = stats.period("2027", march)
    assert chosen.months == (date(2027, 1, 1), date(2027, 2, 1), date(2027, 3, 1))
    assert chosen.last == date(2027, 3, 31)
    assert len(stats.period("2026", march).months) == 12


def test_delays_are_said_in_plain_words(bureau, direction):
    """G11, R-15 et relecture du 22.12.2026 : le mois une fois au-dessus des tuiles, des titres
    courts (« Délai jusqu'à la fin ») et une valeur avec son unité, jamais « médiane » ; deux
    colonnes de nombres aux titres distincts ; une phrase au lieu d'un graphique vide."""
    for day in (2, 3):
        request = _request(bureau, _at(2026, 11, day))
        _journal(request, stats.STATUS, _at(2026, 11, day + 2), "Terminée")
    chosen = stats.period("2026", TODAY)
    found = stats.page(direction, chosen, TODAY, timezone.now())
    assert found["month"] == "Décembre 2026"
    labels = [tile.label for tile in found["tiles"]]
    assert labels == ["Demandes", "Terminées", "Délai avant le début", "Délai jusqu'à la fin"]
    assert "médiane" not in " ".join(labels)
    delays = next(card for card in found["cards"] if card.title == "Délais par mois")
    assert delays.figures.headers[2:5:2] == ("Interventions démarrées", "Interventions terminées")
    short = ("Délai avant le début", "Délai jusqu'à la fin")  # les titres des tuiles
    assert delays.figures.headers[1:4:2] == short
    assert tuple(label for label, _hatched in delays.chart.legend) == short
    november = next(row for row in delays.figures.rows if row[0] == "Novembre 2026")
    assert (november[1], november[3]) == ("—", "2 jours")  # le délai avec son unité
    assert stats._delay_words(stats.Delay(Decimal("0.0"), 1)) == "le jour même"
    assert stats._delay_words(stats.Delay(Decimal("1.5"), 1)) == "1,5 jour"
    for median, count, unit in (
        ("0.0", "", "le jour même"),
        ("1.0", "1", "jour"),
        ("1.5", "1,5", "jour"),
        ("2.5", "2,5", "jours"),
    ):
        tile = stats._delay_tile(stats.Delay(Decimal(median), 2), "Délai", "tbl-tile--end")
        assert (tile.count, tile.unit) == (count, unit), median
    assert stats._delay_tile(stats.Delay(None, 0), "Délai", "x").count == "—"
    empty = stats.page(direction, stats.period("2025", TODAY), TODAY, timezone.now())
    assert next(card for card in empty["cards"] if card.title == "Délais par mois").note == (
        stats.NO_DELAY
    )
