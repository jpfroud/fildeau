"""Planning, recette du tour 1 (partie P). Données fictives seulement.

- Travail posé sur une absence (R47-1, R28-6, R46-3 ; D-626) : la personne reste comptée et
  montrée absente au mois ; le travail est signalé comme deux rendez-vous à la même heure, au
  jour (« … est absent ce matin-là »), à la semaine et au tableau de bord (barre bordée de rouge,
  la phrase), à la semaine du téléphone et sur la fiche.
- « Toute la journée » couvre les heures de travail (R26-9, D-628) : une visite à 20:30 ne la
  croise pas.
- Une intervention « Matin » sans heure laisse l'après-midi « Disponible », un « + » par plage
  (R24-1, R24-4 ; D-630).
"""

import re
from datetime import date, datetime, time, timedelta
from html import unescape
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import SiteSettings, WorkingDay
from apps.interventions import agenda, away, meetings, planning, planning_person, schedules
from apps.interventions.appointments import Appointment
from apps.interventions.models import Absence
from apps.interventions.schedules import HalfDays
from apps.worksites.models import Step
from apps.worksites.provider import PROVIDER
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 13)  # un dimanche
MONDAY = date(2026, 12, 14)
TUESDAY, WEDNESDAY = MONDAY + timedelta(days=1), MONDAY + timedelta(days=2)
SITE_CSS = Path(__file__).parents[2] / "apps/core/static/core/site.css"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(planning, "today", lambda: TODAY)


@pytest.fixture
def hours():
    """Lundi à vendredi 07:30–12:00 et 13:00–17:00, absences tenues dans Fildeau."""
    WorkingDay.objects.bulk_create(
        WorkingDay(weekday=weekday)
        if weekday >= 5
        else WorkingDay(
            weekday=weekday,
            morning_start=time(7, 30),
            morning_end=time(12),
            afternoon_start=time(13),
            afternoon_end=time(17),
        )
        for weekday in range(7)
    )
    SiteSettings.objects.update_or_create(
        pk=1, defaults={"company_name": "", "absences_tracked": True}
    )


def _absence(worker, actor, start, end=None, *, period="journee", reason="conge"):
    return Absence.objects.create(
        worker=worker,
        start_date=start,
        end_date=end or start,
        period=period,
        reason=reason,
        created_by=actor,
    )


# Règle commune ------------------------------------------------------------------------------


class _Halves:
    def __init__(self, found):
        self.found = found

    def of(self, worker_id, day):
        return self.found.get(day, HalfDays())


def test_an_absence_only_counts_when_it_falls_during_the_work(direction, technicien):
    morning = _absence(technicien, direction, MONDAY, period="matin")
    work = Appointment(MONDAY, MONDAY, "matin")
    off = away.first_off(work, [morning])
    assert off == away.Off(MONDAY, "matin")
    assert off.sentence("Noé Exemple", dated=False) == "Noé Exemple est absent ce matin-là"
    assert off.sentence("Noé Exemple") == "Noé Exemple est absent le matin du lundi 14.12"
    # L'après-midi, ou à 13 h, il est là.
    assert away.first_off(Appointment(MONDAY, MONDAY, "apres_midi"), [morning]) is None
    late = Appointment(MONDAY, MONDAY, "heure", time(13), time(14))
    assert away.first_off(late, [morning]) is None
    # Une absence d'un autre jour ne compte pas ; la journée entière, si.
    assert away.first_off(Appointment(TUESDAY, TUESDAY, "matin"), [morning]) is None
    leave = _absence(technicien, direction, TUESDAY, WEDNESDAY)
    found = away.first_off(Appointment(MONDAY, WEDNESDAY, "journee"), [morning, leave])
    assert found == away.Off(MONDAY, "matin")
    assert away.first_off(Appointment(TUESDAY, TUESDAY, "heure", time(20), time(21)), [leave])


def test_a_half_day_not_worked_counts_like_an_absence():
    halves = _Halves({WEDNESDAY: HalfDays(morning=True, afternoon=False)})
    off = away.first_off(Appointment(WEDNESDAY, WEDNESDAY, "journee"), (), halves, 7)
    assert off == away.Off(WEDNESDAY, "apres_midi", working=True)
    sentence = off.sentence("Rose Fictif", dated=False)
    assert sentence == "Rose Fictif ne travaille pas cet après-midi-là"
    assert away.first_off(Appointment(WEDNESDAY, WEDNESDAY, "matin"), (), halves, 7) is None
    whole = _Halves({WEDNESDAY: HalfDays(morning=False, afternoon=False)})
    off = away.first_off(Appointment(WEDNESDAY, WEDNESDAY, "matin"), (), whole, 7)
    assert off.sentence("Rose Fictif") == "Rose Fictif ne travaille pas le mercredi 16.12"


# Mois (R47-1) -------------------------------------------------------------------------------


def _day_of(month, day):
    return next(cell for week in month.weeks for cell in week if cell.day == day)


def test_the_month_counts_a_leave_as_absent_even_with_work(direction, technicien, technicien_b):
    _absence(technicien, direction, MONDAY, TUESDAY)
    factories.planned(direction, [technicien, technicien_b], MONDAY, "journee", end=TUESDAY)
    month = agenda.month(date(2026, 12, 1), today=TODAY)
    for day in (MONDAY, TUESDAY):
        cell = _day_of(month, day)
        assert (cell.taken, cell.away) == (1, 1)
        assert [marker.worker for marker in cell.absent] == [technicien]
        assert [marker.worker for marker in cell.busy] == [technicien_b]


def test_the_month_keeps_the_full_mark_for_a_half_day_away(direction, technicien):
    _absence(technicien, direction, MONDAY, period="matin")
    factories.planned(direction, [technicien], MONDAY, "apres_midi")
    cell = _day_of(agenda.month(date(2026, 12, 1), today=TODAY), MONDAY)
    assert (cell.taken, cell.away) == (1, 0)


def test_the_month_counts_a_day_not_worked_as_absent_when_work_is_on_it(direction, technicien):
    factories.planned(direction, [technicien], WEDNESDAY, "matin")
    off = HalfDays(morning=False, afternoon=False)

    def reader(worker_ids, start, end):
        return _Halves({WEDNESDAY: off})

    with schedules.use(reader):
        cell = _day_of(agenda.month(date(2026, 12, 1), today=TODAY), WEDNESDAY)
    assert (cell.taken, cell.away) == (0, 1)


# Jour, semaine, tableau de bord, fiche (R28-6, R46-3) ------------------------------------------


def test_the_day_shows_the_work_in_red_with_the_sentence(
    hours, login_client, bureau, direction, technicien, technicien_b
):
    _absence(technicien, direction, MONDAY, period="matin")
    planned = factories.planned(direction, [technicien, technicien_b], MONDAY, "matin")
    view = agenda.day(MONDAY, today=TODAY)
    [visit] = [visit for visit in view.visits if visit.intervention == planned]
    assert visit.away_lines == [f"{technicien.display_name} est absent ce matin-là"]
    page = login_client(bureau).get(reverse("planning:day"), {"jour": "2026-12-14"})
    html = unescape(page.content.decode())
    assert 'class="visit--clash"' in html
    assert f"{technicien.display_name} est absent ce matin-là" in html


def test_work_in_the_other_half_day_is_not_flagged(hours, direction, technicien):
    _absence(technicien, direction, MONDAY, period="matin")
    planned = factories.planned(direction, [technicien], MONDAY, "apres_midi")
    [visit] = agenda.day(MONDAY, today=TODAY).visits
    assert visit.intervention == planned and visit.away == ()
    week = planning.office_week(MONDAY, today=TODAY)
    [row] = [row for row in week.rows if row.worker == technicien]
    assert all(not bar.absent for bar in row.bars)


def test_the_week_and_the_dashboard_flag_the_bar(
    hours, login_client, bureau, direction, technicien, monkeypatch
):
    _absence(technicien, direction, TUESDAY, period="apres_midi")
    planned = factories.planned(direction, [technicien], MONDAY, "journee", end=WEDNESDAY)
    week = planning.office_week(MONDAY, today=TODAY)
    [row] = [row for row in week.rows if row.worker == technicien]
    [bar] = [bar for bar in row.bars if bar.entry]
    sentence = f"{technicien.display_name} est absent l'après-midi du mardi 15.12"
    assert bar.absent == sentence
    # Semaine du téléphone : la phrase le jour même seulement.
    days = {found.day: found for found in week.by_day}
    [tuesday] = days[TUESDAY].visits
    assert tuesday.away == (f"{technicien.display_name} est absent cet après-midi-là",)
    assert days[MONDAY].visits[0].away == ()
    client = login_client(bureau)
    html = unescape(
        client.get(reverse("planning:week"), {"semaine": "2026-12-14"}).content.decode()
    )
    assert "bar--clash" in html and sentence in html
    assert f"{technicien.display_name} est absent cet après-midi-là" in html  # téléphone
    # Le tableau de bord montre la semaine en cours : celle du lundi 14.12.
    monkeypatch.setattr(planning, "today", lambda: MONDAY)
    html = unescape(client.get("/").content.decode())
    assert planned.number in html and "bar--clash" in html and sentence in html


def test_the_sheet_says_who_is_away_during_the_appointment(
    login_client, bureau, direction, technicien, technicien_b
):
    _absence(technicien, direction, TUESDAY)
    _absence(technicien_b, direction, date(2026, 12, 21))
    planned = factories.planned(direction, [technicien, technicien_b], MONDAY, "matin", end=TUESDAY)
    assert planning.away_from(planned) == [
        f"{technicien.display_name} est absent le mardi 15.12.2026"
    ]
    html = unescape(
        login_client(bureau)
        .get(reverse("interventions:detail", args=[planned.number]))
        .content.decode()
    )
    assert f"{technicien.display_name} est absent le mardi 15.12.2026" in html
    assert technicien_b.display_name + " est absent" not in html


# « Journée » = heures de travail (R26-9, D-628) ------------------------------------------------


def _visit(actor, people, start, end):
    from apps.interventions import meetings

    return meetings.create_meeting(
        actor=actor,
        people=people,
        title="Visite fictive",
        kind="visite",
        start_date=MONDAY,
        end_date=None,
        slot="heure",
        start_time=start,
        end_time=end,
        place="",
        note="",
    )


@pytest.mark.parametrize("slot", ["journee", "apres_midi"])
def test_an_evening_visit_does_not_clash_with_the_day(hours, bureau, direction, technicien, slot):
    """« Après-midi » aussi finit avec les horaires de l'entreprise (R15-T1, D-851)."""
    planned = factories.planned(direction, [technicien], MONDAY, slot)
    saved = _visit(bureau, [technicien], time(20, 30), time(21, 30))
    assert not any(planned.number in alert for alert in saved.alerts)
    view = agenda.day(MONDAY, today=TODAY)
    assert all(not visit.clashes for visit in view.visits)


def test_a_visit_during_working_hours_still_clashes(hours, bureau, direction, technicien):
    planned = factories.planned(direction, [technicien], MONDAY, "journee")
    saved = _visit(bureau, [technicien], time(10), time(11))
    assert any(planned.number in alert for alert in saved.alerts)
    view = agenda.day(MONDAY, today=TODAY)
    assert all(visit.clashes == {technicien.pk} for visit in view.visits)


# « Matin » sans heure, un « + » par plage (R24-1, R24-4, D-630) --------------------------------


def test_a_morning_job_leaves_the_afternoon_free_each_range_with_its_plus(
    hours, login_client, bureau, direction, technicien, technicien_b
):
    factories.planned(direction, [technicien], MONDAY, "matin")
    factories.planned(
        direction, [technicien_b], MONDAY, "heure", start_time=time(8), end_time=time(10)
    )
    page = login_client(bureau).get(reverse("planning:day"), {"jour": "2026-12-14"})
    html = unescape(page.content.decode())
    create = reverse("interventions:create")
    # Le matin pris, l'après-midi libre, avec son « + ».
    assert 'Disponible <span class="free-span">13:00–17:00 <a' in html
    assert (
        f"{create}?jour=2026-12-14&personne={technicien.pk}&moment=heure&debut=13:00&fin=17:00"
        in html
    )
    assert f"personne={technicien.pk}&moment=heure&debut=07:30" not in html
    # Trois plages libres, trois « + », chacun la sienne.
    for start, end in (("07:30", "08:00"), ("10:00", "12:00"), ("13:00", "17:00")):
        assert (
            f"{create}?jour=2026-12-14&personne={technicien_b.pk}"
            f"&moment=heure&debut={start}&fin={end}"
        ) in html


# Barres de la semaine (recette R25-1, R23-6, R24-8, D-633, D-634) ------------------------------


def test_a_bar_with_free_halves_after_it_is_extended_and_one_without_is_tight(
    hours, direction, technicien, login_client, bureau
):
    """Après-midi et jours libres après lui : le libellé d'un travail du lundi matin déborde sur les
    demi-journées libres (``fill`` : sa vraie durée). Un travail du jeudi matin suivi d'un autre
    l'après-midi n'a pas de place : son libellé passe sur deux lignes (``tight``). Sous 1024 px,
    chaque barre prend son jour entier (``day_start``, ``day_span``)."""
    thursday = MONDAY + timedelta(days=3)
    factories.planned(direction, [technicien], MONDAY, "matin")
    factories.planned(direction, [technicien], thursday, "matin")
    factories.planned(direction, [technicien], thursday, "apres_midi")
    week = planning.office_week(MONDAY, today=TODAY, lane_px=planning.WEEK_LANE_PX)
    [row] = [row for row in week.rows if row.worker == technicien]
    monday, morning, afternoon = (bar for bar in row.bars if bar.entry)
    assert (monday.start, monday.fill, monday.span > 1, monday.tight) == (1, 1, True, False)
    assert (morning.start, morning.span, morning.fill, morning.tight) == (7, 1, 0, True)
    assert [(bar.day_start, bar.day_span) for bar in (monday, morning, afternoon)] == [
        (1, 2),
        (7, 2),
        (7, 2),
    ]
    html = login_client(bureau).get(reverse("planning:week"), {"semaine": "2026-12-14"})
    html = html.content.decode()
    assert 'class="bar at-7 span-1 dat-7 dsp-2 bar--tight"' in html
    assert re.search(r'class="bar at-1 span-\d+ dat-1 dsp-2 bar--extended fill-1"', html)


@pytest.mark.parametrize(
    ("street", "roomy"), [("Boulevard des Essais", True), ("Boulevard de l'Essai-du-Rivage", False)]
)
def test_a_tight_label_goes_back_to_one_line_on_a_large_screen(
    hours, direction, technicien, login_client, bureau, street, roomy
):
    """Deux journées qui se suivent : aucune place après le lundi. Un libellé un peu trop long à
    1280 px tient sur une ligne dès 1440 px, où les jours sont plus larges (D-726) ; un libellé bien
    plus long garde ses deux lignes."""
    place = factories.location(factories.building(street=street, number="12"))
    factories.planned(direction, [technicien], MONDAY, "journee", location_=place)
    factories.planned(direction, [technicien], MONDAY + timedelta(days=1), "journee")
    week = planning.office_week(MONDAY, today=TODAY, lane_px=planning.WEEK_LANE_PX)
    [row] = [row for row in week.rows if row.worker == technicien]
    assert (row.bars[0].tight, row.bars[0].roomy) == (True, roomy)
    html = login_client(bureau).get(reverse("planning:week"), {"semaine": MONDAY.isoformat()})
    name = "bar at-1 span-2 dat-1 dsp-2 bar--tight" + (" bar--roomy" if roomy else "")
    assert f'class="{name}"' in html.content.decode()


# Étape terminée avant sa date (recette R33-10, D-672) ------------------------------------------


def test_a_step_finished_early_frees_the_next_days(hours, login_client, direction, technicien):
    """Terminée le mardi, une étape prévue du lundi au vendredi s'arrête au mardi au planning, avec
    sa coche (``done``) ; dès le mercredi, la personne est libre dans « Qui est disponible » et
    l'étape n'est plus dans ses jours à venir. La règle est ``Step.last_day`` (D-672)."""
    site = make.worksite(direction, name="Villa des Essais", team=[technicien])
    friday = MONDAY + timedelta(days=4)
    step = make.step(
        site, direction, label="Gros œuvre", start=MONDAY, end=friday, team=[technicien]
    )
    finished = timezone.make_aware(datetime.combine(TUESDAY, time(16)))
    Step.objects.filter(pk=step.pk).update(done_at=finished, done_by=direction)
    week = planning.office_week(MONDAY, today=WEDNESDAY, lane_px=planning.WEEK_LANE_PX)
    [row] = [row for row in week.rows if row.worker == technicien]
    [bar] = [bar for bar in row.bars if bar.site]
    assert (bar.start, bar.halves, bar.site.end, bar.site.done) == (1, 4, TUESDAY, True)
    by_day = {shown.day: shown for shown in week.by_day}
    assert by_day[TUESDAY].sites and not by_day[WEDNESDAY].sites
    day = agenda.day(WEDNESDAY)
    [worker] = [found for found in day.workers if found.marker.worker == technicien]
    assert not any("Sur chantier" in line.text for line in worker.lines)
    assert PROVIDER.field(technicien, WEDNESDAY).ahead == ()
    page = login_client(direction).get(reverse("planning:week"), {"semaine": "2026-12-14"})
    page = unescape(page.content.decode())
    assert "ws-bar--done" in page and "i-check-circle" in page and "· Terminée" in page
    # Rouverte, elle reprend sa fin prévue.
    Step.objects.filter(pk=step.pk).update(done_at=None, done_by=None)
    week = planning.office_week(MONDAY, today=WEDNESDAY, lane_px=planning.WEEK_LANE_PX)
    [row] = [row for row in week.rows if row.worker == technicien]
    [bar] = [bar for bar in row.bars if bar.site]
    assert (bar.site.end, bar.site.done) == (friday, False)


# Les chantiers du jour dans la liste du jour (recette R25-2) ---------------------------------


def test_the_day_list_shows_the_steps_of_the_day_in_green(
    hours, login_client, direction, bureau, technicien
):
    """La liste du jour montre tout le travail du jour, chantiers compris, comme la semaine : une
    rangée verte par étape, à son moment (« Matin » avant « Journée », R-32), avec son équipe ;
    « Qui est disponible » les dit toujours sous le nom de chacun."""
    site = make.worksite(direction, name="Villa des Essais", team=[technicien])
    team = [technicien]
    make.step(site, direction, label="Gros œuvre", start=MONDAY, end=WEDNESDAY, team=team)
    morning = make.step(site, direction, label="Sanitaire", start=TUESDAY, team=team)
    Step.objects.filter(pk=morning.pk).update(slot="matin")
    view = agenda.day(TUESDAY, today=MONDAY)
    shown = [
        (visit.when, visit.site.step, [m.worker for m in visit.people]) for visit in view.visits
    ]
    assert shown == [("Matin", "Sanitaire", [technicien]), ("Journée", "Gros œuvre", [technicien])]
    page = login_client(bureau).get(reverse("planning:day"), {"jour": TUESDAY.isoformat()})
    page = unescape(page.content.decode())
    assert page.count('<span class="bar visit-bar ws-bar">') == 2
    assert "Villa des Essais – Gros œuvre" in page and "Étape 1 sur 2" in page
    assert "Aucun rendez-vous ce jour." not in page


# Lignes de barres qui se partagent la hauteur de l'écran (D-726) ------------------------------


def test_the_week_counts_its_lines_of_bars():
    """Une rangée compte une ligne, ou autant que de barres qui se croisent ; la feuille de style a
    une règle par nombre, jusqu'à dix-neuf (au-delà, vingt)."""

    def row(*places) -> planning.Row:
        bars = [planning.Bar(None, start, span, False, False) for start, span in places]
        return planning.Row(worker=None, cells=[], bars=bars)

    assert [row().lines, row((1, 4), (5, 2)).lines, row((1, 4), (3, 2), (4, 6)).lines] == [1, 1, 3]
    week = planning.OfficeWeek(MONDAY, [row(), row((1, 4), (3, 2))], MONDAY)
    assert (week.lines, week.offer_lines) == (3, 0)
    styles = SITE_CSS.read_text(encoding="utf-8")
    missing = [n for n in range(1, 20) if f".lines-{n} {{ --lines: {n}; }}" not in styles]
    assert missing == []


# Offres à rendre dans la semaine (recette R26-4) ---------------------------------------------


def test_the_week_shows_the_offers_to_hand_in(hours, login_client, bureau, technicien):
    """Tout ce qu'on note se voit au planning : l'offre à rendre a une rangée à elle en tête de la
    grille, au jour où elle est à rendre, et vient en tête de son jour au téléphone, qui ne dit
    plus « Rien de planifié » ; le planning d'une personne ne la montre pas (elle n'a personne)."""
    offer = meetings.create_meeting(
        actor=bureau,
        people=[],
        title="Rénovation Exemple",
        kind="offre",
        start_date=WEDNESDAY,
        end_date=None,
        slot="",
        start_time=None,
        end_time=None,
        place="",
        note="",
    ).meeting
    week = planning.office_week(MONDAY, today=MONDAY, lane_px=planning.WEEK_LANE_PX)
    assert week.offer_bars == [(5, offer)]
    assert week.offer_lines == 1
    by_day = {shown.day: shown for shown in week.by_day}
    assert by_day[WEDNESDAY].offers == (offer,)
    assert by_day[WEDNESDAY].summary.startswith("1 offre à rendre")
    page = login_client(bureau).get(reverse("planning:week"), {"semaine": MONDAY.isoformat()})
    page = unescape(page.content.decode())
    assert '<tr class="offers-row">' in page
    assert f'<table class="planning lines-{week.lines + 1}">' in page
    assert 'class="bar meeting-bar offer-bar at-5 span-2 dat-5 dsp-2 bar--tight"' in page
    assert "Offre à rendre – Rénovation Exemple" in page
    # Au bureau comme sur tablette, chaque barre a sa place dans la feuille de style : une classe
    # sans règle la remettait au lundi.
    places = set(re.findall(r"\b(?:at|span|dat|dsp)-\d+\b", page))
    styles = SITE_CSS.read_text(encoding="utf-8")
    assert places and {place for place in places if f".{place} {{" not in styles} == set()
    query = {"semaine": MONDAY.isoformat(), planning_person.PARAM: technicien.pk}
    mine = login_client(bureau).get(reverse("planning:week"), query)
    assert "Rénovation Exemple" not in mine.content.decode()
