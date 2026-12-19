"""État du jour des employés : pastille de la liste « Employés » et de la fiche (FR-003, D-181).

Seule source de cet état (revue R1) : Désactivé ; En congé (congé accepté, ou absence « Congé »
du planning) ; Absent (autre absence) ; En intervention (rendez-vous ce jour, même un jour
fermé : une urgence) ; Férié (jour férié observé) ; Fermé (fermeture, ou jour fermé selon les
horaires) ; En poste. Lectures en nombre fixe, quel que soit le nombre d'employés.
"""

from dataclasses import dataclass
from datetime import date

from apps.core.working_hours import company_hours
from apps.interventions.absences import away_on
from apps.interventions.agenda import working_on
from apps.interventions.availability import DayHours
from apps.interventions.models import AbsenceReason

from . import holidays
from .models import LeaveRequest, LeaveStatus


@dataclass(frozen=True)
class Presence:
    """Libellé et ton de la pastille (classes ``status--ok``, ``--warn``, ``--live``, ``--off``)."""

    label: str
    tone: str


OFF = Presence("Désactivé", "off")
ON_LEAVE = Presence("En congé", "warn")
AWAY = Presence("Absent", "warn")
WORKING = Presence("En intervention", "live")
HOLIDAY = Presence("Férié", "off")
CLOSED = Presence("Fermé", "off")
PRESENT = Presence("En poste", "ok")


def _closed_by_hours(day: date) -> bool:
    hours = company_hours()
    if len(hours) != 7:
        return False
    return DayHours.of(hours[day.weekday()]).closed


def presences(users, day: date) -> dict[int, Presence]:
    """État du jour de chaque compte."""
    users = list(users)
    ids = [user.pk for user in users]
    on_leave = set(
        LeaveRequest.objects.filter(
            employee_id__in=ids,
            status=LeaveStatus.ACCEPTED,
            start_date__lte=day,
            end_date__gte=day,
        ).values_list("employee_id", flat=True)
    )
    away = away_on(day)
    working = working_on(day)
    staff_settings = holidays.current_settings()
    holiday = bool(holidays.observed_holidays(staff_settings, day, day))
    closed = bool(holidays.closure_days(day, day)) or _closed_by_hours(day)
    found = {}
    for user in users:
        reason = away.get(user.pk)
        if not user.is_active:
            found[user.pk] = OFF
        elif user.pk in on_leave or reason == AbsenceReason.CONGE:
            found[user.pk] = ON_LEAVE
        elif reason:
            found[user.pk] = AWAY
        elif user.pk in working:
            found[user.pk] = WORKING
        elif holiday:
            found[user.pk] = HOLIDAY
        elif closed:
            found[user.pk] = CLOSED
        else:
            found[user.pk] = PRESENT
    return found


def presence(user, day: date) -> Presence:
    return presences([user], day)[user.pk]
