"""État du jour des employés et jours de travail (lot F6, spec 015, US6, D-268, FR-031).

« Ne travaille pas » (ton « off ») après « Fermé » et avant « En poste » ; appelée en urgence ce
jour-là, la personne est « En intervention ». Aujourd'hui, l'état du moment (B-G12, look-c n° 6
de la recette finale). Données fictives seulement.
"""

from datetime import date, datetime, time, timedelta

import pytest
from django.utils import timezone

from apps.core.models import WorkingDay
from apps.interventions import meetings
from apps.interventions.models import Status
from apps.staff import holidays
from apps.staff.models import HALF_DAY_FIELDS, LeaveRequest, LeaveStatus, WorkSchedule
from apps.staff.presence import CLOSED, NOT_WORKING, PRESENT, WORKING, Presence, presences
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2027, 1, 11)
FRIDAY = MONDAY + timedelta(days=4)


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
    assert _state(technicien, MONDAY, 19) == PRESENT
    # Sans le moment, ou un autre jour : l'état du jour, comme avant.
    assert presences([technicien], MONDAY)[technicien.pk] == WORKING
    assert presences([technicien], MONDAY, at=_at(FRIDAY, 10))[technicien.pk] == WORKING


def test_an_appointment_without_hours_says_its_moment(company_hours, bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY, "apres_midi")
    afternoon = Presence("Rendez-vous", "live", "aujourd'hui, après-midi")
    assert _state(technicien, MONDAY, 9) == afternoon
    assert _state(technicien, MONDAY, 14) == afternoon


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
    assert _state(technicien, MONDAY, 10, 15).label == "En congé"
