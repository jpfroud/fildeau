"""Fixtures des heures (lot F6, spec 015) : personnes suivies, horaires de l'entreprise
07:30–12:00 et 13:00–16:30 du lundi au vendredi, canton choisi. Données fictives seulement.

La semaine du critère SC-001 est celle du lundi 21.12.2026 : le vendredi 25 est Noël, jour
férié observé à Genève. Chaque test passe l'instant (``now``) qu'il lui faut : la date du jour
réelle ne compte jamais.
"""

from datetime import date, datetime, time, timedelta

import pytest
from django.utils import timezone

from apps.core.models import WorkingDay
from apps.core.working_hours import PARTS
from apps.interventions.models import TimeEntry
from apps.staff import holidays
from apps.staff.models import Employee

WEEK = date(2026, 12, 21)  # lundi ; Noël le vendredi
HOURS = (time(7, 30), time(12, 0), time(13, 0), time(16, 30))
ENTRY = date(2020, 1, 1)


def at(day: date, hour: int = 8, minute: int = 0) -> datetime:
    """Instant à Zurich."""
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


AFTER_WEEK = at(WEEK + timedelta(days=8))


def set_company_hours(parts=HOURS, *, weekdays=range(5)) -> None:
    for weekday in range(7):
        values = parts if weekday in weekdays else (None, None, None, None)
        WorkingDay.objects.update_or_create(
            weekday=weekday, defaults=dict(zip(PARTS, values, strict=True))
        )


@pytest.fixture
def company_hours(db):
    set_company_hours()


@pytest.fixture
def canton(direction):
    holidays.save_settings(canton="GE", observed=[], actor=direction)
    return "GE"


def entered(person, day: date = ENTRY):
    """Date d'entrée connue : la journée de base compte dès ce jour."""
    Employee.objects.filter(user=person).update(start_date=day)
    return person


@pytest.fixture
def worker(technicien, company_hours, canton):
    return entered(technicien)


@pytest.fixture
def worker_b(technicien_b, company_hours, canton):
    return entered(technicien_b)


def hours_entry(job, person, day, start=None, end=None, *, minutes=None, outside=False):
    """Saisie écrite directement (sans le contrôle « pas un jour à venir » du service)."""
    return TimeEntry.objects.create(
        intervention=job,
        worker=person,
        day=day,
        start_time=start,
        end_time=end,
        duration_minutes=minutes,
        outside_hours=outside,
        entered_by=person,
    )
