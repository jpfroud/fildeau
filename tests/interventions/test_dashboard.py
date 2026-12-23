"""Tableau de bord du bureau et planning des équipes en barres (maquette M4, D-130, D-131).

Tuiles, planning de la semaine en barres (jours ouverts et jours avec un rendez-vous),
interventions urgentes et interventions du jour ; rien de la facturation pour le terrain.
"""

import re
from datetime import date, time, timedelta

import pytest
from django.urls import reverse

from apps.core.models import WorkingDay
from apps.interventions import extensions, library, planning, sites
from apps.interventions.models import Intervention, Priority, Status
from apps.interventions.text import headline
from tests import factories, pages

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


def _place(street="Rue Courte", number="1"):
    return factories.location(factories.building(street=street, number=number))


def test_a_bar_spans_the_half_days_of_its_appointment(bureau, technicien):
    # Mardi et mercredi, journée : de la 3e à la 6e demi-journée (lundi = 1 et 2).
    tuesday = MONDAY + timedelta(days=1)
    wednesday = tuesday + timedelta(days=1)
    two_days = factories.planned(
        bureau, [technicien], tuesday, "journee", end=wednesday, location_=_place()
    )
    (row,) = planning.office_week(MONDAY).rows
    (bar,) = row.bars
    assert bar.entry.intervention == two_days
    assert (bar.start, bar.span, bar.before, bar.after) == (3, 4, False, False)
    assert bar.label == "Dépannage – Rue Courte 1"


def test_a_bar_starts_at_its_half_day(bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY + timedelta(days=2), "apres_midi")
    friday = MONDAY + timedelta(days=4)
    factories.planned(bureau, [technicien], friday, "heure", start_time=time(8), end_time=time(9))
    (row,) = planning.office_week(MONDAY).rows
    afternoon, morning = row.bars
    assert afternoon.start == 6  # mercredi après-midi
    assert morning.start == 9  # vendredi matin


def test_a_short_bar_grows_to_write_its_label_but_not_over_the_next_one(bureau, technicien):
    # D-137 : la barre d'un matin s'allonge dans la place libre pour écrire « Dépannage – rue »,
    # jusqu'à la barre suivante ou au bout de la semaine ; jamais avant son créneau.
    long_street = _place("Avenue des Exemples Fictifs", "12")
    first = factories.planned(bureau, [technicien], MONDAY, "matin", location_=long_street)
    (row,) = planning.office_week(MONDAY).rows
    (alone,) = row.bars
    wanted = planning.label_halves(alone.label, 5, planning.DASHBOARD_LANE_PX)
    assert (alone.start, alone.span) == (1, wanted)
    assert wanted > 1
    factories.planned(bureau, [technicien], MONDAY + timedelta(days=1), "matin")
    (row,) = planning.office_week(MONDAY).rows
    squeezed, after = row.bars
    assert squeezed.entry.intervention == first
    assert (squeezed.start, squeezed.span) == (1, 2)
    assert after.start == 3


def test_a_bar_never_goes_past_the_end_of_the_week(bureau, technicien):
    friday = MONDAY + timedelta(days=4)
    far = _place("Chemin Très Long Fictif", "99")
    factories.planned(bureau, [technicien], friday, "apres_midi", location_=far)
    (row,) = planning.office_week(MONDAY).rows
    (bar,) = row.bars
    assert (bar.start, bar.span) == (10, 1)


def test_overlapping_appointments_keep_their_true_place(bureau, technicien):
    # Deux rendez-vous le même matin : les deux barres commencent au même endroit et passent
    # l'une sous l'autre (placement « dense » de la grille).
    one = factories.planned(bureau, [technicien], MONDAY, "matin")
    two = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(10), end_time=time(11)
    )
    (row,) = planning.office_week(MONDAY).rows
    assert [bar.entry.intervention for bar in row.bars] == [one, two]
    assert [bar.start for bar in row.bars] == [1, 1]


def test_a_bar_from_the_previous_week_touches_the_edge(bureau, technicien):
    factories.planned(
        bureau,
        [technicien],
        MONDAY - timedelta(days=2),
        "journee",
        end=MONDAY + timedelta(days=1),
        location_=_place(),
    )
    (row,) = planning.office_week(MONDAY).rows
    (bar,) = row.bars
    assert (bar.start, bar.span, bar.before, bar.after) == (1, 4, True, False)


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
    # Une barre par intervenant dans la grille ; au téléphone, une ligne par jour (R-135).
    grid, days = page.split('<div class="plan-days">')
    assert grid.count(f'href="{detail}"') == 2
    assert days.count(f'href="{detail}"') == 2
    assert "at-1 span-4" in page
    assert "days-5" in page
    assert ">Équipes / Ouvriers</th>" in page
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
    def short(text):
        return headline(text, planning.HEADLINE_CHARS)

    assert short("Fuite d'eau. Le locataire a coupé l'eau.") == "Fuite d'eau"
    assert short("\n  WC bouché au 2e\nAppeler avant.") == "WC bouché au 2e"
    assert short("Remplacement du chauffe-eau électrique") == "Remplacement du…"
    # Regression: revue GStack de la partie B2 — le mot qui finit juste à la limite était perdu.
    sink = "Fuite d'eau sous l'évier de la cuisine"
    assert short(sink) == "Fuite d'eau sous l'évier…"
    assert short("a" * 30) == "a" * 24 + "…"
    assert short("") == ""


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
    # Deux lignes (D-207) : la demande sans date d'abord, puis le rendez-vous le plus proche ; la
    # plus lointaine ensuite, montrée sur un écran assez haut seulement (décision 30).
    assert [(line.intervention, line.extra) for line in lines] == [
        (waiting, False),
        (sooner, False),
        (later, True),
    ]
    assert lines[0].label == "Fuite d'essai sous…"
    # Elle monte quand une place se libère.
    factories.force_status(waiting, Status.ANNULEE)
    lines = planning.urgent_open(Intervention.objects.all(), today=MONDAY)
    assert [(line.intervention, line.extra) for line in lines] == [(sooner, False), (later, False)]


def test_urgent_card_shows_two_lines_and_two_more_for_a_tall_screen(bureau):
    # Deux, comme s1-13 : la colonne de droite tient à côté du planning sur 1280 × 720 (D-207) ;
    # deux de plus lues et marquées, montrées sur un écran assez haut (décision 30, look-c n° 11).
    assert planning.URGENT_ROWS == 2 and extensions.MORE_ROWS == 2
    for _ in range(planning.URGENT_ROWS + extensions.MORE_ROWS + 1):
        factories.intervention(bureau, priority=Priority.URGENT)
    lines = planning.urgent_open(Intervention.objects.all(), today=MONDAY)
    assert [line.extra for line in lines] == [False, False, True, True, True]
    # Au-delà, montrée seulement quand la colonne a la place (core/dash_fill.js, D-829).
    assert [line.rest for line in lines] == [False, False, False, False, True]


def test_urgent_card_links_to_all_of_them_from_its_head_only_when_some_are_hidden(office, bureau):
    """« Voir tout » des urgentes (D-207) : le chevron dans l'en-tête de la carte, à côté du
    titre et de son nombre, seulement s'il y a plus d'urgentes que de lignes ; il mène au suivi
    des urgentes (décision 27 de la recette finale, look-c n° 4)."""
    see_all = (
        f'<a class="see-all dash-see-all" href="{reverse("billing:tracking")}?priorite=urgent">'
        '<span class="visually-hidden">Voir tout : les interventions urgentes</span></a>'
    )

    def card() -> tuple[str, str]:
        page = office.get("/").content.decode()
        found = page[page.index('<section class="card dash-urgent"') :]
        found = found[: found.index("</section>")]
        return found[found.index('<div class="card-head">') : found.index("</div>")], found

    for _ in range(planning.URGENT_ROWS):
        factories.intervention(bureau, priority=Priority.URGENT)
    head, found = card()
    assert "Interventions urgentes&nbsp;(2)</span></h2>" in head
    assert "see-all" not in found and 'class="dash-more"' not in found
    # Une de plus : montrée sur un écran assez haut seulement ; « Voir tout » ailleurs.
    factories.intervention(bureau, priority=Priority.URGENT)
    head, found = card()
    assert "Interventions urgentes&nbsp;(3)</span></h2>" in head
    assert see_all.replace("dash-see-all", "dash-see-all dash-short-only") in head
    assert found.count('class="dash-row dash-row--urgent') == planning.URGENT_ROWS + 1
    assert found.count('<li class="dash-more">') == 1
    # Plus que les quatre lignes lues : « Voir tout » partout.
    for _ in range(extensions.MORE_ROWS):
        factories.intervention(bureau, priority=Priority.URGENT)
    head, found = card()
    assert "Interventions urgentes&nbsp;(5)</span></h2>" in head
    assert see_all in head
    assert found.count('<li class="dash-more">') == extensions.MORE_ROWS


def test_urgent_rows_put_the_street_first(office, bureau):
    """N-G6 (décision 30, look-c n° 7) : la rue d'abord, puis le début du travail."""
    found = factories.intervention(bureau, priority=Priority.URGENT)
    street = found.location.building.street_line
    card = office.get("/").content.decode()
    card = card[card.index('<section class="card dash-urgent"') :]
    assert f'<span class="dash-row-title">{street} – Fuite d&#x27;essai' in card
    assert f'title="{street} – Fuite d&#x27;essai' in card


def test_today_card_lists_what_is_left_first_in_time_order_with_a_state(bureau, technicien):
    """N-G5 (décision 30) : en cours et à venir d'abord, puis la visite du jour finie
    (terminée, à poursuivre), chacun dans l'ordre des heures."""
    afternoon = factories.planned(bureau, [technicien], MONDAY, "apres_midi")
    morning = factories.planned(bureau, [technicien], MONDAY, "matin")
    finished = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(7), end_time=time(8)
    )
    factories.force_status(finished, Status.TERMINEE)
    later = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(9), end_time=time(10)
    )
    factories.force_status(later, Status.A_POURSUIVRE)
    urgent = factories.planned(bureau, [technicien], MONDAY, "apres_midi", priority=Priority.URGENT)
    factories.planned(bureau, [technicien], MONDAY + timedelta(days=1))
    lines = planning.today_interventions(Intervention.objects.all(), today=MONDAY)
    assert [line.intervention for line in lines] == [morning, afternoon, urgent, finished, later]
    assert [line.tone for line in lines] == ["todo", "todo", "urgent", "done", "later"]


def test_today_card_keeps_the_afternoon_when_the_morning_is_done(bureau, technicien):
    """À 16 h, les cinq interventions finies du matin ne prennent plus le bloc (N-G5)."""
    for hour in range(7, 7 + planning.TODAY_ROWS):
        done = factories.planned(
            bureau, [technicien], MONDAY, "heure", start_time=time(hour), end_time=time(hour + 1)
        )
        factories.force_status(done, Status.TERMINEE)
    left = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(16), end_time=time(17)
    )
    lines = planning.today_interventions(Intervention.objects.all(), today=MONDAY)
    assert lines[0].intervention == left
    # Cinq lignes, et la sixième pour un écran assez haut (décision 30, look-c n° 11).
    assert [line.extra for line in lines] == [False] * planning.TODAY_ROWS + [True]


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
    markers = [
        'class="summary"',
        'id="planning-equipes"',
        'id="urgentes"',
        'id="echeances"',
        'id="du-jour"',
        'id="chantiers-en-cours"',
        'id="documents-recents"',
    ]
    positions = [page.index(marker) for marker in markers]
    assert positions == sorted(positions)
    assert "Interventions urgentes&nbsp;(1)</span></h2>" in page
    assert " – Fuite d&#x27;eau" in page  # la rue d'abord (N-G6, look-c n° 7)
    assert today.number in page
    assert "planning planning--compact" in page
    # Les tuiles du tableau de bord ; l'accueil du téléphone, qui le suit, a les siennes (D-119).
    desk = page[page.index('<div class="home-desk">') : page.index('<div class="home-phone">')]
    labels = re.findall(r'<span class="label">([^<]+)</span>', desk)
    # Lot F5 (s1-13, D-220) : « Chantiers en cours » en deuxième ; lot F8 (D-282) : « Documents
    # récents » en troisième, comme la maquette, « À planifier » en pastille sur « Planning ».
    assert labels == [
        "Interventions du jour",
        "Chantiers en cours",
        "Documents récents",
        "À facturer",
    ]


def test_without_worksites_the_dashboard_keeps_its_counters(office, bureau, technicien):
    """Sans app des chantiers inscrite, le tableau de bord d'avant le lot F5 (FR-025)."""
    factories.planned(bureau, [technicien], planning.today())
    with sites.use(), library.use():
        page = office.get("/").content.decode()
    desk = page[page.index('<div class="home-desk">') : page.index('<div class="home-phone">')]
    labels = re.findall(r'<span class="label">([^<]+)</span>', desk)
    assert labels == ["Interventions du jour", "À planifier", "À reprogrammer", "À facturer"]
    soon = re.findall(r'<section class="card dash-soon".*?</section>', page, re.S)
    assert len(soon) == 3


def test_blocks_of_future_functions_say_so_and_invent_nothing(office, bureau, technicien):
    # D-138 : « Documents récents » (F8) a son cadre de la maquette, « Bientôt » et une phrase
    # vraie ; aucune ligne, aucun chiffre. Échéances et chantiers en cours : lot F5.
    factories.planned(bureau, [technicien], planning.today())
    with library.use():  # sans la rubrique « Documents » (lot F8), son cadre « Bientôt »
        page = office.get("/").content.decode()
    soon = re.findall(r'<section class="card dash-soon".*?</section>', page, re.S)
    assert len(soon) == 1
    assert 'id="documents-recents"' in soon[0]
    for block in soon:
        assert '<span class="soon-tag">Bientôt</span>' in block
        assert '<p class="dash-empty">' in block
        assert "<li" not in block and "href=" not in block
        assert not re.search(r"\d", re.sub(r"<[^>]+>", "", block))


def test_today_tile_counts_every_intervention_of_the_day(office, bureau, technicien):
    factories.planned(bureau, [technicien], planning.today(), "matin")
    finished = factories.planned(bureau, [technicien], planning.today(), "apres_midi")
    factories.force_status(finished, Status.TERMINEE)
    factories.planned(bureau, [technicien], planning.today() + timedelta(days=7))
    assert planning.summary()["aujourdhui"] == 2
    page = office.get("/").content.decode()
    tile = re.search(r'<a class="tile" href="/planning/jour/">.*?</a>', page, re.S).group(0)
    assert '<span class="count">2</span>' in tile


def test_dashboard_says_when_a_card_is_empty(office):
    page = office.get("/").content.decode()
    assert "Aucune intervention urgente à traiter." in page
    assert "Aucune intervention au planning aujourd'hui." in page


def test_field_worker_home_shows_no_dashboard_and_no_billing(login_client, bureau, technicien):
    invoiced = factories.planned(bureau, [technicien], planning.today(), priority=Priority.URGENT)
    factories.force_status(invoiced, Status.FACTUREE)
    page = login_client(technicien).get("/").content.decode()
    assert "Mes interventions du jour" in page
    absent = (
        "Tableau de bord</h1>",
        'id="urgentes"',
        "planning-equipes",
        "À facturer",
        "Facturée",
        "status--off",
        "status--due",
    )
    pages.assert_absent(page, absent)
    # « Terminée » et sa coche (recette R10-14), les mêmes avant et après la facturation.
    assert '<span class="status status--ok status--check">Terminée</span>' in page
