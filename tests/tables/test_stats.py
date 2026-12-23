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
from apps.interventions import services
from apps.interventions.appointments import AppointmentSlot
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
    """Demande saisie à ``moment`` : sa date et sa création au journal (recette R55-1, suite)."""
    found = factories.intervention(actor)
    type(found).objects.filter(pk=found.pk).update(created_at=moment)
    AuditEntry.objects.filter(
        action=stats.CREATED, object_type="intervention", object_id=str(found.pk)
    ).update(at=moment)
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
def test_imported_interventions_count_in_the_month_of_their_work_never_in_the_delays(
    bureau, direction, count, django_assert_num_queries
):
    """Recette R56-2 (D-656, remplace D-477) : des interventions sans bon de novembre, importées
    en décembre, comptent en novembre, demandées et terminées (« Facturée » comprise), même
    remises à facturer après l'import ; jamais dans les délais, faute de jour de demande connu ;
    quatre lectures, quel que soit leur nombre."""
    created = _at(2026, 11, 2)
    followed = _request(bureau, created)
    _journal(followed, stats.STARTED, created + timedelta(hours=24))
    _journal(followed, stats.STATUS, created + timedelta(hours=48), "Terminée")
    client, place = factories.requester(), factories.location()
    for rank in range(count):
        imported = services.create_closed_intervention(
            actor=bureau,
            requester=client,
            location=place,
            description="Travail repris d'un fichier.",
            day=date(2026, 11, 5 + rank % 20),
            invoice_ref=factories.INVOICE_REF if rank == 0 else "",
        )
    _journal(imported, stats.STATUS, _at(2026, 12, 3), "Terminée")  # remise à facturer
    with django_assert_num_queries(4):
        months = stats.interventions(direction, stats.period("", TODAY))
    november = next(month for month in months if month.first == date(2026, 11, 1))
    december = next(month for month in months if month.first == date(2026, 12, 1))
    assert (november.requested, november.finished) == (1 + count, 1 + count)
    assert (december.requested, december.finished) == (0, 0)
    assert november.start_delay == stats.Delay(Decimal("1.0"), 1)
    assert november.end_delay == stats.Delay(Decimal("2.0"), 1)


def _done_on(job, first, last=None):
    type(job).objects.filter(pk=job.pk).update(
        appointment_start_date=first,
        appointment_end_date=last or first,
        appointment_slot=AppointmentSlot.JOURNEE,
    )


def test_work_noted_afterwards_counts_in_the_month_it_was_done(bureau, direction):
    """Recette R56-3 (D-656) : deux travaux faits le 12.11 et le 15.10, saisis le 18.12 avec un
    rendez-vous passé et « Terminée » aussitôt (« Travail déjà fait »), comptent en novembre et en
    octobre, demandés et terminés, et n'entrent pas dans les délais (« le jour même » faux). Une
    intervention suivie, fermée au bureau après son rendez-vous, compte le jour du rendez-vous ;
    ses délais restent ceux de D-342."""
    noted = _at(2026, 12, 18, 10)
    for day in (date(2026, 11, 12), date(2026, 10, 15)):
        job = _request(bureau, noted)
        _done_on(job, day)
        _journal(job, stats.STATUS, noted + timedelta(seconds=1), "Terminée")
    followed = _request(bureau, _at(2026, 11, 2))
    _done_on(followed, date(2026, 11, 3), date(2026, 11, 4))
    _journal(followed, stats.STARTED, _at(2026, 11, 3))
    _journal(followed, stats.STATUS, _at(2026, 12, 1, 9), "Terminée")
    found = {m.first: m for m in stats.interventions(direction, stats.period("", TODAY))}
    october, november, december = (found[date(2026, month, 1)] for month in (10, 11, 12))
    assert (october.requested, october.finished) == (1, 1)
    assert (november.requested, november.finished) == (2, 2)
    assert (december.requested, december.finished) == (0, 0)
    assert october.end_delay == december.end_delay == stats.Delay(None, 0)
    assert november.start_delay == stats.Delay(Decimal("1.0"), 1)
    assert november.end_delay == stats.Delay(Decimal("29.0"), 1)
    later = stats.interventions(direction, stats.period("2025", TODAY))
    assert sum(month.requested + month.finished for month in later) == 0


def test_work_already_done_keeps_out_of_the_delays_with_its_real_entry_moment(bureau, direction):
    """Recette R55-1, suite : « Travail déjà fait » saisi le 18.12 pour le 12.11 porte le 12.11
    comme réception (D-639), mais le journal garde le 18.12 : le travail compte en novembre,
    demandé et terminé, sans entrer dans les délais (sinon 36 jours, ou « le jour même »)."""
    noted = _at(2026, 12, 18, 10)
    job = _request(bureau, noted)
    type(job).objects.filter(pk=job.pk).update(created_at=_at(2026, 11, 12, 8))
    _done_on(job, date(2026, 11, 12))
    _journal(job, stats.STATUS, noted + timedelta(seconds=1), "Terminée")
    found = {m.first: m for m in stats.interventions(direction, stats.period("", TODAY))}
    november, december = found[date(2026, 11, 1)], found[date(2026, 12, 1)]
    assert (november.requested, november.finished) == (1, 1)
    assert (december.requested, december.finished) == (0, 0)
    assert november.start_delay == november.end_delay == stats.Delay(None, 0)
    assert december.start_delay == december.end_delay == stats.Delay(None, 0)


def test_the_delays_say_what_they_leave_out(bureau, direction):
    """R56-3 : la carte des délais dit sous son graphique ce qu'elle ne compte pas, et aussi
    quand aucun délai n'est encore à montrer."""
    chosen = stats.period("", TODAY)
    empty = stats.page(direction, chosen, TODAY, make.HOURS_NOW)
    job = _request(bureau, _at(2026, 11, 2))
    _journal(job, stats.STARTED, _at(2026, 11, 3))
    shown = stats.page(direction, chosen, TODAY, make.HOURS_NOW)
    for page in (empty, shown):
        delays = next(card for card in page["cards"] if card.title == "Délais par mois")
        assert delays.reserve == stats.NOT_TIMED


def test_the_tiles_and_tables_give_the_whole_chosen_year(bureau, direction, boss):
    """Recette R55-6 (D-657) : « Année 2025 » : les tuiles disent l'année entière (sommes, délais
    médians de toutes ses interventions, pas la médiane des mois) sous « Janvier à décembre
    2025 », et chaque tableau des chiffres finit par sa ligne de toute la période."""
    for month, count in ((3, 2), (12, 1)):
        for _ in range(count):
            job = _request(bureau, _at(2025, month, 3))
            _journal(job, stats.STARTED, _at(2025, month, 4))
            _journal(job, stats.STATUS, _at(2025, month, 6), "Terminée")
    late = _request(bureau, _at(2025, 6, 2))
    _journal(late, stats.STARTED, _at(2025, 6, 12))
    shown = stats.page(direction, stats.period("2025", TODAY), TODAY, make.HOURS_NOW)
    assert shown["month"] == "Année 2025"
    tiles = {tile.label: (tile.count, tile.unit) for tile in shown["tiles"]}
    assert (tiles["Demandes"][0], tiles["Terminées"][0]) == ("4", "3")
    assert tiles["Délai avant le début"] == ("1", "jour")  # 1, 1, 1 et 10 jours
    assert tiles["Délai jusqu'à la fin"] == ("3", "jours")
    counts, delays = (
        next(card for card in shown["cards"] if card.title == title)
        for title in ("Interventions par mois", "Délais par mois")
    )
    assert counts.figures.total == ("Total", "4", "3")
    assert delays.figures.total == ("Toute la période", "1 jour", "4", "3 jours", "3")
    html = boss.get(reverse("tables:stats"), {"periode": "2025"}).content.decode()
    assert '<tfoot><tr><th scope="row">Total</th><td class="tbl-int">4</td>' in html
    assert ">Année 2025<" in html
    assert stats.count_text(2891) == "2'891"
    assert stats.span_title(date(2026, 4, 1), date(2027, 3, 1)) == "Avril 2026 à mars 2027"
    assert stats.span_title(date(2025, 1, 1), date(2025, 6, 1)) == "Janvier à juin 2025"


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
    link = f'<a class="button secondary" href="{reverse("hourly_cost:settings")}">Régler le coût'
    assert stats.NO_RATE in page and link in page  # la carte mène au réglage (recette, P50-9)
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
    assert found["month"] == "Année 2026"  # recette R55-6 (D-657) : le titre dit la période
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
