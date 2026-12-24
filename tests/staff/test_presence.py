"""État du jour des employés : jours de travail (lot F6, spec 015, US6, D-268, FR-031) et fin d'un
congé ou d'une absence (lot L6, spec 010, FR-026, D-421).

« Ne travaille pas » (ton « off ») après « Fermé » et avant « En poste » ; appelée en urgence ce
jour-là, la personne est « En intervention ». « En congé » et « Absent » disent jusqu'à quand.
Aujourd'hui, l'état du moment (B-G12, look-c n° 6 de la recette finale). Données fictives seulement.
"""

from datetime import date, datetime, time, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core.models import WorkingDay
from apps.interventions import extensions, meetings
from apps.interventions.absences import add_absence
from apps.interventions.models import Absence, Status
from apps.staff import holidays, leave
from apps.staff.models import HALF_DAY_FIELDS, LeaveRequest, LeaveStatus, WorkSchedule
from apps.staff.presence import (
    CLOSED,
    FINISHED,
    NOT_WORKING,
    PRESENT,
    WORKING,
    Presence,
    presences,
)
from tests import factories
from tests.staff.conftest import leave_data
from tests.worksites import make as worksites

pytestmark = pytest.mark.django_db

MONDAY = date(2027, 1, 11)
WEDNESDAY = MONDAY + timedelta(days=2)
FRIDAY = MONDAY + timedelta(days=4)
NEXT_MONDAY = MONDAY + timedelta(days=7)
NEXT_FRIDAY = FRIDAY + timedelta(days=7)


@pytest.fixture
def company_hours(db):
    for weekday in range(7):
        open_day = weekday < 5
        WorkingDay.objects.update_or_create(
            weekday=weekday,
            defaults={
                "morning_start": time(7, 30) if open_day else None,
                "morning_end": time(12) if open_day else None,
                "afternoon_start": time(13) if open_day else None,
                "afternoon_end": time(16, 30) if open_day else None,
            },
        )


@pytest.fixture
def monday_to_thursday(direction, technicien):
    return WorkSchedule.objects.create(
        employee=technicien,
        valid_from=MONDAY,
        created_by=direction,
        **{name: not name.startswith(("friday", "saturday", "sunday")) for name in HALF_DAY_FIELDS},
    )


def test_not_working_on_a_day_without_a_worked_half_day(
    company_hours, monday_to_thursday, technicien, technicien_b
):
    found = presences([technicien, technicien_b], FRIDAY)
    assert found[technicien.pk] == NOT_WORKING
    assert (NOT_WORKING.label, NOT_WORKING.tone) == ("Ne travaille pas", "off")
    assert found[technicien_b.pk] == PRESENT
    assert presences([technicien], MONDAY)[technicien.pk] == PRESENT
    assert presences([technicien], FRIDAY - timedelta(days=7))[technicien.pk] == PRESENT


def test_closed_comes_first(company_hours, monday_to_thursday, direction, technicien):
    holidays.add_closure(start_date=FRIDAY, end_date=FRIDAY, label="Pont fictif", actor=direction)
    assert presences([technicien], FRIDAY)[technicien.pk] == CLOSED
    assert presences([technicien], FRIDAY + timedelta(days=1))[technicien.pk] == CLOSED


def test_called_on_a_day_off_she_is_working(company_hours, monday_to_thursday, bureau, technicien):
    factories.planned(bureau, [technicien], FRIDAY, "heure", start_time=time(19), end_time=time(20))
    assert presences([technicien], FRIDAY)[technicien.pk] == WORKING


def test_without_company_hours_only_an_empty_schedule_counts(direction, technicien):
    WorkSchedule.objects.create(
        employee=technicien,
        valid_from=MONDAY,
        created_by=direction,
        **dict.fromkeys(HALF_DAY_FIELDS, False),
    )
    assert presences([technicien], MONDAY)[technicien.pk] == NOT_WORKING


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def _state(person, day: date, hour: int, minute: int = 0) -> Presence:
    return presences([person], day, at=_at(day, hour, minute))[person.pk]


def test_nobody_on_a_worksite_is_said_free(company_hours, bureau, technicien, technicien_b):
    """T3a-2, D-855 : un rendez-vous à 14 h ne rend pas libre une personne sur un chantier."""
    for worker in (technicien, technicien_b):
        factories.planned(bureau, [worker], MONDAY, "heure", start_time=time(14), end_time=time(15))
    site = worksites.worksite(bureau, team=[technicien])
    worksites.step(site, bureau, start=MONDAY, end=MONDAY, team=[technicien])
    assert _state(technicien, MONDAY, 13) == PRESENT
    assert _state(technicien_b, MONDAY, 13) == Presence("Libre", "ok", "jusqu'à 14:00")
    assert _state(technicien, MONDAY, 14, 10).label == "En intervention"


def test_the_state_of_the_moment_follows_the_hours(company_hours, bureau, technicien):
    """B-G12 : plus « En intervention » toute la journée, le soir compris."""
    factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(10), end_time=time(11, 30)
    )
    assert _state(technicien, MONDAY, 8) == Presence("Libre", "ok", "jusqu'à 10:00")
    assert _state(technicien, MONDAY, 10, 15) == Presence(
        "En intervention", "live", "jusqu'à 11:30"
    )
    assert _state(technicien, MONDAY, 11, 30) == PRESENT
    assert _state(technicien, MONDAY, 19) == FINISHED
    # Sans le moment, ou un autre jour : l'état du jour, comme avant.
    assert presences([technicien], MONDAY)[technicien.pk] == WORKING
    assert presences([technicien], MONDAY, at=_at(FRIDAY, 10))[technicien.pk] == WORKING


def test_an_appointment_without_hours_says_its_moment(company_hours, bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY, "apres_midi")
    afternoon = Presence("Rendez-vous", "live", "aujourd'hui, après-midi")
    assert _state(technicien, MONDAY, 9) == afternoon
    assert _state(technicien, MONDAY, 14) == afternoon


# Le soir (recette R15-1, D-812) ----------------------------------------------------------------


def test_the_day_is_over_after_the_closing_hour(company_hours, bureau, technicien, technicien_b):
    """« Journée finie », en gris, dès 16:30 ; un rendez-vous sans heure est passé aussi."""
    factories.planned(bureau, [technicien], MONDAY, "apres_midi")
    assert (FINISHED.label, FINISHED.tone) == ("Journée finie", "off")
    assert _state(technicien_b, MONDAY, 16, 29) == PRESENT
    for person in (technicien, technicien_b):
        assert _state(person, MONDAY, 16, 30) == FINISHED
        assert _state(person, MONDAY, 23) == FINISHED
    # Un jour fermé reste « Fermé », le soir compris.
    assert _state(technicien_b, FRIDAY + timedelta(days=1), 20) == CLOSED


def test_an_evening_appointment_ends_the_day_later(company_hours, bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY, "heure", start_time=time(18), end_time=time(19))
    assert _state(technicien, MONDAY, 17) == Presence("Libre", "ok", "jusqu'à 18:00")
    assert _state(technicien, MONDAY, 18, 30) == Presence(
        "En intervention", "live", "jusqu'à 19:00"
    )
    assert _state(technicien, MONDAY, 19) == FINISHED


def test_only_a_running_timer_keeps_her_at_work_in_the_evening(company_hours, bureau, technicien):
    """Un travail de plusieurs jours reste « En cours » le soir : sans chronomètre, la journée est
    finie ; s'il tourne, « En intervention », même si le travail est prévu un autre jour."""
    job = factories.planned(bureau, [technicien], MONDAY, "journee", end=WEDNESDAY)
    factories.force_status(job, Status.EN_COURS)
    assert _state(technicien, MONDAY, 15) == WORKING
    assert _state(technicien, MONDAY, 20) == FINISHED
    job.assignments.update(started_at=_at(MONDAY, 19, 45))
    assert _state(technicien, MONDAY, 20) == WORKING
    other = factories.planned(bureau, [technicien], FRIDAY, "matin")
    job.assignments.update(started_at=None)
    other.assignments.update(started_at=_at(MONDAY, 19, 45))
    assert _state(technicien, MONDAY, 20) == WORKING


def test_a_morning_worker_is_done_at_noon(company_hours, direction, technicien):
    WorkSchedule.objects.create(
        employee=technicien,
        valid_from=MONDAY,
        created_by=direction,
        **{name: name.endswith("morning") for name in HALF_DAY_FIELDS},
    )
    assert _state(technicien, MONDAY, 11) == PRESENT
    assert _state(technicien, MONDAY, 12) == FINISHED


def test_without_company_hours_nothing_says_the_day_is_over(bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY, "heure", start_time=time(8), end_time=time(9))
    assert _state(technicien, MONDAY, 20) == PRESENT


def test_a_finished_visit_frees_the_person(company_hours, bureau, technicien):
    done = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(10), end_time=time(11, 30)
    )
    later = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(14), end_time=time(15)
    )
    factories.force_status(done, Status.TERMINEE)
    assert _state(technicien, MONDAY, 10, 15) == Presence("Libre", "ok", "jusqu'à 14:00")
    factories.force_status(later, Status.A_POURSUIVRE)
    assert _state(technicien, MONDAY, 14, 30) == PRESENT


def test_an_intervention_in_progress_keeps_the_person_busy(company_hours, bureau, technicien):
    """Relecture de f4 (22.12.2026) : commencée avant son heure ou finie après, l'intervention
    « En cours » garde la personne « En intervention » (liste « Employés », envoi d'une urgence)."""
    early = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(14), end_time=time(15)
    )
    factories.force_status(early, Status.EN_COURS)
    assert _state(technicien, MONDAY, 13, 30) == Presence(
        "En intervention", "live", "jusqu'à 15:00"
    )
    assert _state(technicien, MONDAY, 15, 30) == WORKING


def test_a_simple_meeting_is_a_rendez_vous(company_hours, bureau, technicien):
    meetings.create_meeting(
        actor=bureau,
        people=[technicien],
        title="Séance fictive",
        kind="seance",
        start_date=MONDAY,
        end_date=None,
        slot="heure",
        start_time=time(14),
        end_time=time(15),
        place="",
        note="",
    )
    assert _state(technicien, MONDAY, 14, 30) == Presence("En rendez-vous", "live", "jusqu'à 15:00")


def test_leave_still_comes_first(company_hours, bureau, direction, technicien):
    factories.planned(bureau, [technicien], MONDAY, "heure", start_time=time(10), end_time=time(11))
    LeaveRequest.objects.create(
        employee=technicien,
        kind="vacances",
        start_date=MONDAY,
        end_date=MONDAY,
        period="journee",
        status=LeaveStatus.ACCEPTED,
        created_by=technicien,
        decided_by=direction,
        decided_at=timezone.now(),
    )
    # Sa fin écrite (lot L6, FR-026) : le congé finit ce jour.
    assert _state(technicien, MONDAY, 10, 15).label == "En congé aujourd'hui"


# Jusqu'à quand (lot L6, FR-026, D-421) ----------------------------------------------------------


def _away(worker, start, end, *, period="journee", reason="conge", **extra):
    return Absence.objects.create(
        worker=worker,
        start_date=start,
        end_date=end,
        period=period,
        reason=reason,
        created_by=worker,
        **extra,
    )


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (MONDAY - timedelta(days=3), "En poste"),
        (MONDAY, "En congé jusqu'au 15.01"),
        (WEDNESDAY, "En congé jusqu'au 15.01"),
        (FRIDAY - timedelta(days=1), "En congé jusqu'au 15.01"),
        (FRIDAY, "En congé aujourd'hui"),
        (NEXT_MONDAY, "En poste"),
    ],
)
def test_a_leave_says_its_last_day(technicien, day, expected):
    _away(technicien, MONDAY, FRIDAY)
    assert presences([technicien], day)[technicien.pk].label == expected


def test_an_accepted_leave_gives_the_same_words_and_a_pending_one_nothing(
    direction, technicien, technicien_b
):
    leave.add_leave(technicien, leave_data(MONDAY, FRIDAY), actor=direction)
    LeaveRequest.objects.create(
        employee=technicien_b, created_by=technicien_b, **leave_data(MONDAY, FRIDAY)
    )
    found = presences([technicien, technicien_b], WEDNESDAY)
    assert (found[technicien.pk].label, found[technicien.pk].tone) == (
        "En congé jusqu'au 15.01",
        "warn",
    )
    assert found[technicien_b.pk] == PRESENT


@pytest.mark.parametrize(
    ("slots", "expected"),
    [
        (["matin"], "En congé ce matin"),
        (["apres_midi"], "En congé cet après-midi"),
        (["matin", "apres_midi"], "En congé aujourd'hui"),
        (["matin", "journee"], "En congé jusqu'au 15.01"),
    ],
)
def test_half_days_say_which_half(technicien, slots, expected):
    """Le moment d'un congé vaut chaque jour : une semaine de matins reste « ce matin »."""
    for slot in slots:
        _away(technicien, MONDAY, FRIDAY, period=slot)
    assert presences([technicien], WEDNESDAY)[technicien.pk].label == expected


@pytest.mark.parametrize(
    ("second_start", "expected"),
    [
        (FRIDAY + timedelta(days=1), "En congé jusqu'au 22.01"),
        (NEXT_MONDAY, "En congé jusqu'au 22.01"),  # seul le week-end les sépare
        (NEXT_MONDAY + timedelta(days=1), "En congé jusqu'au 15.01"),  # elle travaille le lundi
    ],
)
def test_two_leaves_in_a_row_read_as_one(technicien, second_start, expected):
    _away(technicien, second_start, NEXT_FRIDAY)
    _away(technicien, MONDAY, FRIDAY)
    assert presences([technicien], WEDNESDAY)[technicien.pk].label == expected


def test_a_half_day_after_a_leave_does_not_extend_it(technicien):
    _away(technicien, MONDAY, FRIDAY)
    _away(technicien, NEXT_MONDAY, NEXT_MONDAY, period="matin")
    assert presences([technicien], WEDNESDAY)[technicien.pk].label == "En congé jusqu'au 15.01"


def test_the_year_is_written_for_a_far_end(technicien, technicien_b):
    _away(technicien, MONDAY, date(2027, 7, 13))  # 183 jours : six mois
    _away(technicien_b, MONDAY, date(2027, 7, 14))
    found = presences([technicien, technicien_b], MONDAY)
    assert found[technicien.pk].label == "En congé jusqu'au 13.07"
    assert found[technicien_b.pk].label == "En congé jusqu'au 14.07.2027"


def test_another_absence_says_it_too_without_its_reason(technicien):
    _away(technicien, MONDAY, FRIDAY, reason="autre")
    found = presences([technicien], WEDNESDAY)[technicien.pk]
    assert (found.label, found.tone) == ("Absent jusqu'au 15.01", "warn")


def test_a_leave_hides_the_absence_that_follows_it(technicien):
    """Le congé l'emporte ce jour-là ; l'absence qui suit n'est pas un congé."""
    _away(technicien, MONDAY, WEDNESDAY)
    _away(technicien, MONDAY, FRIDAY, reason="formation")
    assert presences([technicien], MONDAY)[technicien.pk].label == "En congé jusqu'au 13.01"
    assert presences([technicien], FRIDAY)[technicien.pk].label == "Absent aujourd'hui"


def test_a_removed_absence_says_nothing(technicien):
    _away(technicien, MONDAY, FRIDAY, removed_at=timezone.now(), removed_by=technicien)
    assert presences([technicien], WEDNESDAY)[technicien.pk] == PRESENT


def test_the_dashboard_says_until_when_under_the_name(
    monkeypatch, login_client, bureau, technicien, technicien_b
):
    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: MONDAY)
    _away(technicien, MONDAY, FRIDAY)
    office = login_client(bureau)
    page = office.get("/").content.decode()
    assert page.count('class="worker-away"') == 1
    assert '<span class="worker-away">En congé jusqu&#x27;au 15.01</span>' in page
    # Le planning de la semaine montre l'absence dans ses jours, pas l'état du jour.
    assert "worker-away" not in office.get(reverse("planning:week")).content.decode()


# Point vert du tableau de bord (s1-13, lot L8) ------------------------------------------------


def test_the_dashboard_marks_who_is_in_today(
    monkeypatch, login_client, bureau, technicien, technicien_b
):
    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: MONDAY)
    add_absence(
        worker=technicien_b,
        start_date=MONDAY,
        end_date=MONDAY,
        period="journee",
        reason="autre",
        actor=bureau,
    )
    office = login_client(bureau)
    page = office.get("/").content.decode()
    # En poste : le point, son infobulle et le mot pour les lecteurs d'écran.
    dot = '<span class="presence-dot" title="En poste" aria-hidden="true"></span>'
    assert page.count('class="presence-dot"') == page.count(dot) == 1
    assert "Tom Terrain, en poste</span>" in page
    # Absente : ni point ni mot.
    assert '<span class="visually-hidden">Lou Lavabo</span>' in page
    factories.planned(bureau, [technicien], MONDAY)
    assert "Tom Terrain, en intervention</span>" in office.get("/").content.decode()
    # Le planning d'une semaine n'est pas celui du jour : sans point.
    assert "presence-dot" not in office.get(reverse("planning:week")).content.decode()


def test_presences_are_read_once_for_the_whole_team(bureau, make_user, django_assert_num_queries):
    team = [make_user(f"equipe.{n}.test", role="technicien") for n in range(6)]
    with CaptureQueriesContext(connection) as alone:
        assert extensions.presences(team[:1], MONDAY)[team[0].pk] == PRESENT
    with django_assert_num_queries(len(alone)):
        assert len(extensions.presences(team, MONDAY)) == 6
    # L'application ne sait pas quand un sous-traitant travaille : elle n'en dit rien.
    outside = factories.subcontractor(factories.company(bureau))
    assert extensions.presences([outside], MONDAY) == {}
    with extensions.use():
        assert extensions.presences(team, MONDAY) == {}


def test_the_dashboard_has_no_green_dot_once_the_day_is_done(
    company_hours, bureau, technicien, login_client, monkeypatch
):
    """Recette R23-16 : à 20 h, « Employés » dit « Journée finie » ; le tableau de bord ne montre
    plus la personne en poste."""
    monkeypatch.setattr(timezone, "now", lambda: _at(MONDAY, 10))
    office = login_client(bureau)
    assert "presence-dot" in office.get("/").content.decode()
    monkeypatch.setattr(timezone, "now", lambda: _at(MONDAY, 20))
    assert "presence-dot" not in login_client(bureau).get("/").content.decode()
