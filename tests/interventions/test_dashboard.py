"""Tableau de bord du bureau et planning des équipes en barres (maquette M4, D-130, D-131).

Tuiles, planning de la semaine en barres (jours ouverts et jours avec un rendez-vous),
interventions urgentes et interventions du jour ; rien de la facturation pour le terrain.
"""

from datetime import date, time, timedelta

import pytest
from django.urls import reverse

from apps.core.models import WorkingDay
from apps.interventions import planning
from apps.interventions.models import Intervention, Priority, Status
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


# --- Titre de la semaine et jours montrés -----------------------------------------------------


def test_week_title_names_the_month_and_year_once():
    assert planning.week_title(MONDAY) == "Semaine du 14 au 20 décembre 2026"
    assert planning.week_title(date(2026, 11, 30)) == "Semaine du 30 novembre au 6 décembre 2026"
    assert (
        planning.week_title(date(2026, 12, 28)) == "Semaine du 28 décembre 2026 au 3 janvier 2027"
    )
    assert planning.week_title(date(2027, 2, 1)) == "Semaine du 1er au 7 février 2027"


def test_week_dates_drop_the_lead_when_space_is_short(bureau, technicien):
    week = planning.office_week(MONDAY)
    assert week.dates == "14 au 20 décembre 2026"
    assert week.is_current is (planning.today() in week.days)


def test_open_weekdays_are_monday_to_friday_until_the_hours_are_set():
    assert planning.open_weekdays() == frozenset(range(5))


def test_open_weekdays_follow_the_company_hours():
    for weekday in range(7):
        hours = {"morning_start": time(8), "morning_end": time(12)} if weekday < 6 else {}
        WorkingDay.objects.create(weekday=weekday, **hours)
    assert planning.open_weekdays() == frozenset(range(6))


def test_week_shows_open_days_and_every_day_with_an_appointment(bureau, technicien):
    saturday = MONDAY + timedelta(days=5)
    factories.planned(bureau, [technicien], saturday)
    week = planning.office_week(MONDAY)
    assert week.shown == [MONDAY + timedelta(days=offset) for offset in range(6)]


# --- Barres ------------------------------------------------------------------------------------


def test_a_bar_spans_the_days_of_its_appointment(bureau, technicien):
    tuesday = MONDAY + timedelta(days=1)
    two_days = factories.planned(
        bureau, [technicien], tuesday, "journee", end=tuesday + timedelta(days=1)
    )
    (row,) = planning.office_week(MONDAY).rows
    (bar,) = row.bars
    assert bar.entry.intervention == two_days
    assert (bar.start, bar.span, bar.before, bar.after) == (2, 2, False, False)


def test_a_bar_from_the_previous_week_touches_the_edge(bureau, technicien):
    factories.planned(
        bureau, [technicien], MONDAY - timedelta(days=2), "journee", end=MONDAY + timedelta(days=1)
    )
    (row,) = planning.office_week(MONDAY).rows
    (bar,) = row.bars
    assert (bar.start, bar.span, bar.before, bar.after) == (1, 2, True, False)


def test_bars_of_a_row_are_in_day_then_time_order(bureau, technicien):
    afternoon = factories.planned(bureau, [technicien], MONDAY, "apres_midi")
    morning = factories.planned(bureau, [technicien], MONDAY, "matin")
    wednesday = factories.planned(bureau, [technicien], MONDAY + timedelta(days=2))
    (row,) = planning.office_week(MONDAY).rows
    assert [bar.entry.intervention for bar in row.bars] == [morning, afternoon, wednesday]


def test_week_page_draws_one_bar_per_worker(office, bureau, technicien, technicien_b):
    both = factories.planned(
        bureau, [technicien, technicien_b], MONDAY, "journee", end=MONDAY + timedelta(days=1)
    )
    page = office.get(reverse("planning:week") + "?semaine=2026-12-14").content.decode()
    detail = reverse("interventions:detail", args=[both.number])
    assert page.count(f'href="{detail}"') == 2
    assert "at-1 span-2" in page
    assert "days-5" in page
    assert "14 au 20 décembre 2026" in page
    assert 'class="week-step i-chevron-left"' in page


def test_urgent_bar_says_it_in_words_not_only_in_red(office, bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY, priority=Priority.URGENT)
    page = office.get(reverse("planning:week") + "?semaine=2026-12-14").content.decode()
    assert "bar--urgent" in page
    assert '<strong class="bar-urgent">Urgent</strong>' in page
    assert "bar-link i-alert" in page


# --- Lignes des cartes -------------------------------------------------------------------------


def test_headline_is_the_first_sentence_cut_at_a_word():
    assert planning.headline("Fuite d'eau. Le locataire a coupé l'eau.") == "Fuite d'eau"
    assert planning.headline("\n  WC bouché au 2e\nAppeler avant.") == "WC bouché au 2e"
    assert planning.headline("Remplacement du chauffe-eau électrique") == "Remplacement du…"
    # Regression: revue GStack de la partie B2 — le mot qui finit juste à la limite était perdu.
    sink = "Fuite d'eau sous l'évier de la cuisine"
    assert planning.headline(sink) == "Fuite d'eau sous l'évier…"
    assert planning.headline("a" * 30) == "a" * 24 + "…"
    assert planning.headline("") == ""


def test_moment_says_when_in_short(bureau, technicien):
    at_two = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(14), end_time=time(15)
    )
    tomorrow = factories.planned(bureau, [technicien], MONDAY + timedelta(days=1))
    waiting = factories.intervention(bureau)
    assert planning.moment(at_two, MONDAY) == "Aujourd'hui – 14:00"
    assert planning.moment(tomorrow, MONDAY) == "Demain – matin"
    assert planning.moment(waiting, MONDAY) == "À planifier"
    assert planning.day_word(MONDAY - timedelta(days=1), MONDAY) == "Hier"
    assert planning.day_word(MONDAY + timedelta(days=3), MONDAY) == "Jeudi 17.12"


def test_urgent_card_lists_open_urgent_ones_without_date_first(bureau, technicien):
    later = factories.planned(
        bureau, [technicien], MONDAY + timedelta(days=2), priority=Priority.URGENT
    )
    sooner = factories.planned(bureau, [technicien], MONDAY, priority=Priority.URGENT)
    waiting = factories.intervention(bureau, priority=Priority.URGENT)
    factories.intervention(bureau)
    done = factories.planned(bureau, [technicien], MONDAY, priority=Priority.URGENT)
    factories.force_status(done, Status.TERMINEE)
    lines = planning.urgent_open(Intervention.objects.all(), today=MONDAY)
    assert [line.intervention for line in lines] == [waiting, sooner, later]
    assert lines[0].label == "Fuite d'essai sous…"


def test_urgent_card_shows_at_most_four_lines(bureau):
    for _ in range(planning.URGENT_ROWS + 1):
        factories.intervention(bureau, priority=Priority.URGENT)
    lines = planning.urgent_open(Intervention.objects.all(), today=MONDAY)
    assert len(lines) == planning.URGENT_ROWS


def test_today_card_lists_the_day_in_time_order_with_a_state(bureau, technicien):
    afternoon = factories.planned(bureau, [technicien], MONDAY, "apres_midi")
    morning = factories.planned(bureau, [technicien], MONDAY, "matin")
    finished = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(7), end_time=time(8)
    )
    factories.force_status(finished, Status.TERMINEE)
    urgent = factories.planned(bureau, [technicien], MONDAY, "apres_midi", priority=Priority.URGENT)
    factories.planned(bureau, [technicien], MONDAY + timedelta(days=1))
    lines = planning.today_interventions(Intervention.objects.all(), today=MONDAY)
    assert [line.intervention for line in lines] == [morning, finished, afternoon, urgent]
    assert [line.tone for line in lines] == ["todo", "done", "todo", "urgent"]


def test_day_tone_of_each_state(bureau, technicien):
    planned = factories.planned(bureau, [technicien], MONDAY)
    for status, tone in (
        (Status.EN_COURS, "live"),
        (Status.A_POURSUIVRE, "later"),
        (Status.FACTUREE, "done"),
        (Status.PLANIFIEE, "todo"),
    ):
        factories.force_status(planned, status)
        planned.refresh_from_db()
        assert planning.day_tone(planned) == tone, status


# --- Page d'accueil ----------------------------------------------------------------------------


def test_dashboard_blocks_are_where_the_mockup_puts_them(office, bureau, technicien):
    factories.intervention(bureau, priority=Priority.URGENT, description="Fuite d'eau. Vite.")
    today = factories.planned(bureau, [technicien], planning.today())
    page = office.get("/").content.decode()
    assert "<h1>Tableau de bord</h1>" in page
    markers = ['class="summary"', 'id="planning-equipes"', 'id="urgentes"', 'id="du-jour"']
    positions = [page.index(marker) for marker in markers]
    assert positions == sorted(positions)
    assert "Interventions urgentes (1)" in page
    assert "Fuite d&#x27;eau – " in page
    assert today.number in page
    assert "planning planning--compact" in page
    # Pas de tuile pour une fonction qui n'existe pas encore (D-086), ni « Urgentes ».
    for absent in ("Chantiers", "Documents récents", "Échéances", '<span class="label">Urgentes'):
        assert absent not in page, absent


def test_dashboard_says_when_a_card_is_empty(office):
    page = office.get("/").content.decode()
    assert "Aucune intervention urgente à traiter." in page
    assert "Aucune intervention au planning aujourd'hui." in page


def test_field_worker_home_shows_no_dashboard_and_no_billing(login_client, bureau, technicien):
    invoiced = factories.planned(bureau, [technicien], planning.today(), priority=Priority.URGENT)
    factories.force_status(invoiced, Status.FACTUREE)
    page = login_client(technicien).get("/").content.decode()
    assert "Mon planning" in page
    for absent in (
        "Tableau de bord</h1>",
        'id="urgentes"',
        "planning-equipes",
        "À facturer",
        "Facturée",
        "status--off",
    ):
        assert absent not in page, absent
