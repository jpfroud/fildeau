"""État du jour des employés : pastille de la liste « Employés » et de la fiche (FR-003, D-181).

Seule source de cet état (revue R1) : Désactivé ; En congé (congé accepté, ou absence « Congé »
du planning) ; Absent (autre absence) ; Rendez-vous aujourd'hui (B-G12 : un rendez-vous ce
jour, pas forcément en ce moment, même un jour
fermé : une urgence) ; Férié (jour férié observé) ; Fermé (fermeture, ou jour fermé selon les
horaires) ; Ne travaille pas (aucune de ses demi-journées travaillées n'a de plage ce jour-là,
lot F6, D-268) ; En poste. Lectures en nombre fixe, quel que soit le nombre d'employés.
"""

from dataclasses import dataclass
from datetime import date

from apps.core.working_hours import company_hours
from apps.interventions.absences import away_on
from apps.interventions.agenda import working_on
from apps.interventions.availability import DayHours
from apps.interventions.models import AbsenceReason

from . import holidays, schedules
from .models import LeaveRequest, LeaveStatus


@dataclass(frozen=True)
class Presence:
    """Libellé et ton de la pastille (classes ``status--ok``, ``--warn``, ``--live``, ``--off``)."""

    label: str
    tone: str


OFF = Presence("Désactivé", "off")
ON_LEAVE = Presence("En congé", "warn")
AWAY = Presence("Absent", "warn")
WORKING = Presence("Rendez-vous aujourd'hui", "live")
HOLIDAY = Presence("Férié", "off")
CLOSED = Presence("Fermé", "off")
NOT_WORKING = Presence("Ne travaille pas", "off")
PRESENT = Presence("En poste", "ok")


def _day_hours(day: date) -> DayHours | None:
    """Plages de l'entreprise ce jour-là ; None tant que les horaires ne sont pas saisis."""
    hours = company_hours()
    if len(hours) != 7:
        return None
    return DayHours.of(hours[day.weekday()])


def _not_working(half, day_hours: DayHours | None) -> bool:
    """Aucune demi-journée travaillée qui ait une plage ce jour-là (D-268) ; sans horaires
    saisis, aucune demi-journée cochée."""
    if day_hours is None:
        return half.none
    return day_hours.limited(half.morning, half.afternoon).closed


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
    day_hours = _day_hours(day)
    closed = bool(holidays.closure_days(day, day)) or bool(day_hours and day_hours.closed)
    worked = schedules.half_days(ids, day, day)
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
        elif _not_working(worked.of(user.pk, day), day_hours):
            found[user.pk] = NOT_WORKING
        else:
            found[user.pk] = PRESENT
    return found


def presence(user, day: date) -> Presence:
    return presences([user], day)[user.pk]
