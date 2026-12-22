"""Planning : la semaine au téléphone, rangée par jour (R-135 de la relecture de l'iPhone, B-G2).

Spécification 002 (FR-003b). Un titre par jour, « Aujourd'hui » mis en valeur, « Fermé » dans
le titre d'un jour fermé ; les interventions par heure, chacune une fois avec le repère et le
prénom de ses intervenants ; une étape de chantier une fois par jour avec toute son équipe ; les
absents sur une ligne, jamais le motif. Données fictives. La mise en page (liste au téléphone,
grille dès 768 px) est vérifiée par `tests/e2e/test_planning_l4b.py`, dans les polices de la CI.
"""

import re
from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import closures, planning
from apps.interventions.absences import add_absence
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
TUESDAY = MONDAY + timedelta(days=1)
WEDNESDAY = MONDAY + timedelta(days=2)
THURSDAY = MONDAY + timedelta(days=3)
FRIDAY = MONDAY + timedelta(days=4)
CLOSED = closures.ClosedDays({FRIDAY: "Fermeture d'hiver"})


@pytest.fixture(autouse=True)
def on_wednesday(monkeypatch):
    # 9 h à Zurich, un mercredi : le jour de la semaine en cours qui sépare le passé du reste.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 16, 8, 0, tzinfo=UTC))
    with closures.use(lambda start, end: CLOSED):
        yield


def _away(worker, actor, start, end=None, period="journee", reason="conge"):
    return add_absence(
        worker=worker,
        start_date=start,
        end_date=end or start,
        period=period,
        reason=reason,
        actor=actor,
    ).absence


def _day(week, day):
    return next(found for found in week.by_day if found.day == day)


def _names(people):
    return [marker.short_name for marker in people]


def test_each_shown_day_has_its_title_and_closed_days_say_so(bureau, technicien):
    week = planning.office_week(MONDAY, today=WEDNESDAY)
    assert [(found.title, found.closed, found.today) for found in week.by_day] == [
        ("Lundi 14.12", "", False),
        ("Mardi 15.12", "", False),
        ("Mercredi 16.12", "", True),
        ("Jeudi 17.12", "", False),
        ("Vendredi 18.12", "Fermeture d'hiver", False),
    ]


def test_a_visit_is_listed_once_with_all_its_people_by_the_hour(bureau, technicien, technicien_b):
    late = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(14), end_time=time(16)
    )
    whole = factories.planned(bureau, [technicien_b], MONDAY, "journee")
    early = factories.planned(
        bureau, [technicien, technicien_b], MONDAY, "heure", start_time=time(8), end_time=time(10)
    )
    monday = _day(planning.office_week(MONDAY, today=WEDNESDAY), MONDAY)
    # Comme la page du jour (R-32) : le matin et ses heures, « journée », puis l'après-midi.
    assert [visit.entry.intervention for visit in monday.visits] == [early, whole, late]
    assert [_names(visit.people) for visit in monday.visits] == [
        ["Lou L.", "Tom T."],
        ["Lou L."],
        ["Tom T."],
    ]
    assert monday.visits[0].entry.card_when == "08:00 – 10:00"


def test_a_three_day_step_is_listed_once_a_day_with_its_whole_team(
    bureau, technicien, technicien_b
):
    site = make.worksite(bureau, name="Villa des Essais", team=[technicien, technicien_b])
    make.step(
        site, bureau, label="Dépose", start=MONDAY, end=WEDNESDAY, team=[technicien, technicien_b]
    )
    week = planning.office_week(MONDAY, today=WEDNESDAY)
    for day in (MONDAY, TUESDAY, WEDNESDAY):
        [step] = _day(week, day).sites
        assert (step.span.step, _names(step.people)) == ("Dépose", ["Lou L.", "Tom T."])
    assert _day(week, THURSDAY).sites == ()


def test_absents_are_on_one_line_without_their_reason(bureau, technicien, technicien_b):
    _away(technicien, bureau, TUESDAY)
    _away(technicien_b, bureau, TUESDAY, period="apres_midi", reason="formation")
    tuesday = _day(planning.office_week(MONDAY, today=WEDNESDAY), TUESDAY)
    # Dans l'ordre des lignes du planning (par nom de famille).
    assert [item.text for item in tuesday.absent] == [
        "Lou L. (absent, après-midi)",
        "Tom T. (congé)",
    ]


def test_a_closed_day_does_not_list_the_absents(bureau, technicien):
    # Une absence du jeudi au vendredi : le jeudi la dit, le vendredi fermé non.
    _away(technicien, bureau, THURSDAY, FRIDAY)
    week = planning.office_week(MONDAY, today=WEDNESDAY)
    assert [item.text for item in _day(week, THURSDAY).absent] == ["Tom T. (congé)"]
    assert _day(week, FRIDAY).absent == ()


def test_the_current_week_folds_its_past_days_only(bureau, technicien):
    week = planning.office_week(MONDAY, today=WEDNESDAY)
    assert [found.folded for found in week.by_day] == [True, True, False, False, False]
    following = planning.office_week(MONDAY + timedelta(days=7), today=WEDNESDAY)
    assert not any(found.folded for found in following.by_day)


def test_a_folded_day_says_what_it_holds(bureau, technicien, technicien_b):
    factories.planned(bureau, [technicien], MONDAY, "matin")
    factories.planned(bureau, [technicien_b], MONDAY, "apres_midi")
    site = make.worksite(bureau, name="Villa des Essais", team=[technicien])
    make.step(site, bureau, start=MONDAY, team=[technicien])
    _away(technicien_b, bureau, MONDAY, period="matin")
    week = planning.office_week(MONDAY, today=WEDNESDAY)
    assert _day(week, MONDAY).summary == "2 interventions, 1 étape de chantier, 1 absent"
    assert _day(week, TUESDAY).summary == "Rien de planifié"


def test_the_week_page_lists_the_days_and_the_dashboard_does_not(login_client, bureau, technicien):
    factories.planned(bureau, [technicien], WEDNESDAY, "matin")
    _away(technicien, bureau, THURSDAY, reason="formation")
    office = login_client(bureau)
    page = office.get(reverse("planning:week")).content.decode()
    days = page[page.index('<div class="plan-days">') :]
    assert '<span class="plan-day-now">Aujourd\'hui</span> Mercredi 16.12' in days
    closed = '<span class="plan-day-closed" title="Fermeture d&#x27;hiver">Fermé</span>'
    assert f"Vendredi 18.12 {closed}" in days
    # Jours passés de la semaine en cours repliés ; aujourd'hui et la suite ouverts.
    opened = re.findall(r'<details class="plan-day[^"]*"( open)?>', days)
    assert opened == ["", "", " open", " open", " open"]
    # « Absent », jamais le motif (FR-012, D-462).
    assert "Tom T. (absent)" in days and "ormation" not in days
    home = office.get(reverse("home")).content.decode()
    assert 'class="plan-days"' not in home


def test_the_planning_of_one_person_lists_only_theirs(
    login_client, bureau, technicien, technicien_b
):
    together = factories.planned(bureau, [technicien, technicien_b], MONDAY, "matin")
    alone = factories.planned(bureau, [technicien_b], TUESDAY, "matin")
    page = (
        login_client(bureau)
        .get(reverse("planning:week"), {"semaine": "2026-12-14", "personne": technicien.pk})
        .content.decode()
    )
    days = page[page.index('<div class="plan-days">') :]
    assert reverse("interventions:detail", args=[together.number]) in days
    assert reverse("interventions:detail", args=[alone.number]) not in days
