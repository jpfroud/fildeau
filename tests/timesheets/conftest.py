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
from apps.interventions.absences import add_absence
from apps.interventions.models import TimeEntry
from apps.staff import holidays
from apps.staff.models import Employee
from tests import factories

WEEK = date(2026, 12, 21)  # lundi ; Noël le vendredi
HOURS = (time(7, 30), time(12, 0), time(13, 0), time(16, 30))
ENTRY = date(2020, 1, 1)


def at(day: date, hour: int = 8, minute: int = 0) -> datetime:
    """Instant à Zurich."""
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


AFTER_WEEK = at(WEEK + timedelta(days=8))
# Ce qu'un technicien ne voit jamais (FR-021), cherché dans chaque réponse du terrain.
OFFICE_ONLY = (
    "Durée comptée",
    "durée comptée",
    "Heures facturables",
    "facturables",
    "Dépassement",
    "dépassement",
    "À facturer",
    "CHF",
)


@pytest.fixture
def clock(monkeypatch):
    """Instant des vues et des services (« now ») : le 29.12.2026 à 08:00 par défaut, après la
    semaine du critère ; ``clock(at(...))`` le change. À demander avant de se connecter."""

    def set_now(moment):
        monkeypatch.setattr(timezone, "now", lambda: moment)

    set_now(AFTER_WEEK)
    return set_now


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


def fictitious_week(person, author):
    """La semaine du critère SC-001 : chantier lundi, urgence de jour mardi (10:00–11:30),
    urgence de nuit mercredi (20:00–23:00), congé jeudi, Noël vendredi."""
    job = factories.intervention(author)
    hours_entry(job, person, WEEK + timedelta(days=1), time(10, 0), time(11, 30))
    hours_entry(job, person, WEEK + timedelta(days=2), time(20, 0), time(23, 0))
    add_absence(
        worker=person,
        start_date=WEEK + timedelta(days=3),
        end_date=WEEK + timedelta(days=3),
        period="journee",
        reason="conge",
        actor=author,
    )
    return job
