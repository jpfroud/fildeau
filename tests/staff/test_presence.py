"""État du jour des employés et jours de travail (lot F6, spec 015, US6, D-268, FR-031).

« Ne travaille pas » (ton « off ») après « Fermé » et avant « En poste » ; appelée en urgence ce
jour-là, la personne est « En intervention ». Données fictives seulement.
"""

from datetime import date, time, timedelta

import pytest

from apps.core.models import WorkingDay
from apps.staff import holidays
from apps.staff.models import HALF_DAY_FIELDS, WorkSchedule
from apps.staff.presence import CLOSED, NOT_WORKING, PRESENT, WORKING, presences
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
