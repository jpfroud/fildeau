"""État du jour des employés : pastille de la liste « Employés » et de la fiche (FR-003, D-181).

Seule source de cet état (revue R1) : Désactivé ; En congé (congé accepté, ou absence « Congé »
du planning) ; Absent (autre absence) ; En intervention (rendez-vous ce jour, même un jour
fermé : une urgence) ; Férié (jour férié observé) ; Fermé (fermeture, ou jour fermé selon les
horaires) ; Ne travaille pas (aucune de ses demi-journées travaillées n'a de plage ce jour-là,
lot F6, D-268) ; En poste. Lectures en nombre fixe, quel que soit le nombre d'employés.

Aujourd'hui (``at``), l'état du moment remplace « En intervention » toute la journée (B-G12,
look-c n° 6 de la recette finale : la pastille le disait encore le soir) : « En intervention
jusqu'à 11:30 » (« En rendez-vous » pour un rendez-vous simple), « Rendez-vous aujourd'hui,
matin » pour un rendez-vous sans heure de ce moment, « Libre jusqu'à 14:00 » avant le prochain,
« En poste » si un chantier l'occupe à ce moment-là (T3a-2, D-855) ;
sans rendez-vous à venir, l'état du jour (« En poste », « Fermé »…).
Le soir (recette R15-1, D-812), après les horaires de l'entreprise et le dernier rendez-vous :
« Journée finie » ; « En intervention » seulement si un chronomètre tourne encore.
« En congé » et « Absent » disent aussi jusqu'à quand (FR-026, D-421) : « jusqu'au 24.12 »,
dernier jour compris ; « aujourd'hui » le dernier jour ; « ce matin » ou « cet après-midi ».
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from apps.core.working_hours import company_hours
from apps.interventions import fieldwork, sites
from apps.interventions.absences import periods_from
from apps.interventions.agenda import busy_on, working_on
from apps.interventions.appointments import SHORT
from apps.interventions.availability import DayHours, DayWork, clock
from apps.interventions.models import AbsenceReason, AppointmentSlot

from . import holidays, schedules
from .models import LeaveRequest, LeaveStatus


@dataclass(frozen=True)
class Presence:
    """Libellé et ton de la pastille (classes ``status--ok``, ``--warn``, ``--live``, ``--off``) ;
    ``detail`` : le moment, écrit en petit sous l'état (« jusqu'à 11:30 », B-G12)."""

    label: str
    tone: str
    detail: str = ""


OFF = Presence("Désactivé", "off")
WORKING = Presence("En intervention", "live")
HOLIDAY = Presence("Férié", "off")
CLOSED = Presence("Fermé", "off")
NOT_WORKING = Presence("Ne travaille pas", "off")
PRESENT = Presence("En poste", "ok")
FINISHED = Presence("Journée finie", "off")
FREE = "Libre"


# Au-delà de six mois, « jusqu'au 24.12 » se lirait comme une date proche : l'année est écrite.
YEAR_WRITTEN_AFTER = timedelta(days=183)


@dataclass(frozen=True)
class Period:
    """Jours d'un congé ou d'une absence, et son moment, qui vaut chaque jour."""

    start: date
    end: date
    slot: str


def _periods(ids, day: date) -> tuple[dict[int, list[Period]], dict[int, list[Period]]]:
    """Congés, puis autres absences de chaque personne, ce jour et après ; deux lectures."""
    leaves, others = defaultdict(list), defaultdict(list)
    accepted = LeaveRequest.objects.filter(
        employee_id__in=ids, status=LeaveStatus.ACCEPTED, end_date__gte=day
    )
    for person, *period in accepted.values_list("employee_id", "start_date", "end_date", "period"):
        leaves[person].append(Period(*period))
    for person, reason, *period in periods_from(day):
        kind = leaves if reason == AbsenceReason.CONGE else others
        kind[person].append(Period(*period))
    return leaves, others


def _next_weekday(day: date) -> date:
    """Le jour suivant, ou le lundi : un week-end ne sépare pas deux congés qui se suivent."""
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def _until(name: str, periods: list[Period], day: date) -> Presence | None:
    """« En congé » ou « Absent » avec sa fin (FR-026) ; None si aucune période ne couvre ce
    jour. Les journées entières qui se suivent n'en font qu'une."""
    slots = {period.slot for period in periods if period.start <= day <= period.end}
    if not slots:
        return None
    if slots == {AppointmentSlot.MATIN}:
        return Presence(f"{name} ce matin", "warn")
    if slots == {AppointmentSlot.APRES_MIDI}:
        return Presence(f"{name} cet après-midi", "warn")
    last = day
    for period in sorted(periods, key=lambda period: period.start):
        if period.slot == AppointmentSlot.JOURNEE and period.start <= _next_weekday(last):
            last = max(last, period.end)
    if last == day:
        return Presence(f"{name} aujourd'hui", "warn")
    written = f"{last:%d.%m.%Y}" if last - day > YEAR_WRITTEN_AFTER else f"{last:%d.%m}"
    return Presence(f"{name} jusqu'au {written}", "warn")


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


def _closing(day_hours: DayHours | None) -> int | None:
    """Fin de la dernière plage du jour, en minutes ; None un jour fermé ou sans horaires."""
    ranges = day_hours.ranges() if day_hours else []
    return max(end for _, end in ranges) if ranges else None


def _finished(half, day_hours: DayHours | None, minute: int) -> bool:
    """La dernière de ses demi-journées de travail est passée (recette R15-1, D-812)."""
    if day_hours is None:
        return False
    end = _closing(day_hours.limited(half.morning, half.afternoon))
    return end is not None and minute >= end


def _moment(
    works: list[DayWork], minute: int, *, closing: int | None = None, timer: bool = False
) -> Presence | None:
    """L'état du moment d'une personne qui a des rendez-vous aujourd'hui (B-G12) ; rien quand ils
    sont tous passés. Une intervention « En cours » l'emporte sur l'heure prévue : commencée plus
    tôt ou finie plus tard, la personne y est (relecture de f4, 22.12.2026).

    Après ``closing``, l'heure de fin de l'entreprise (recette R15-1, D-812), une intervention « En
    cours » qui continue demain n'occupe plus personne, sauf si son chronomètre tourne
    (``timer``), et un rendez-vous sans heure est passé."""
    evening = closing is not None and minute >= closing
    running = [work for work in works if work.running]
    if timer or (running and not evening):
        ends = [work.end for work in running if work.precise and work.end > minute]
        return Presence("En intervention", "live", f"jusqu'à {clock(max(ends))}" if ends else "")
    if evening:
        works = [work for work in works if work.precise]
    now = sorted((work for work in works if work.start <= minute < work.end), key=lambda w: w.start)
    timed = [work for work in now if work.precise]
    if timed:
        word = "En rendez-vous" if all(work.meeting for work in timed) else "En intervention"
        return Presence(word, "live", f"jusqu'à {clock(max(work.end for work in timed))}")
    if now:
        return Presence("Rendez-vous", "live", f"aujourd'hui, {SHORT[now[0].slot]}")
    later = sorted((work for work in works if work.start > minute), key=lambda work: work.start)
    if not later:
        return None
    if later[0].precise:
        return Presence(FREE, "ok", f"jusqu'à {clock(later[0].start)}")
    return Presence("Rendez-vous", "live", f"aujourd'hui, {SHORT[later[0].slot]}")


def presences(users, day: date, *, at: datetime | None = None) -> dict[int, Presence]:
    """État du jour de chaque compte, congés et absences avec leur fin (FR-026) ; ``at`` (le
    moment présent, s'il est de ce jour) : l'état du moment (B-G12)."""
    users = list(users)
    ids = [user.pk for user in users]
    leaves, others = _periods(ids, day)
    moment = at is not None and at.date() == day
    busy = busy_on(day) if moment else {}
    working = set() if moment else working_on(day)
    timers = fieldwork.running_starts(ids, day, day) if moment else {}
    minute = at.hour * 60 + at.minute if moment else 0
    staff_settings = holidays.current_settings()
    holiday = bool(holidays.observed_holidays(staff_settings, day, day))
    day_hours = _day_hours(day)
    closed = bool(holidays.closure_days(day, day)) or bool(day_hours and day_hours.closed)
    closing = _closing(None if closed else day_hours)
    worked = schedules.half_days(ids, day, day)
    found = {}
    for user in users:
        if user.is_archived:
            found[user.pk] = Presence("Inactif", "off", user.departure)
        elif not user.is_active:
            found[user.pk] = OFF
        elif on_leave := _until("En congé", leaves[user.pk], day):
            found[user.pk] = on_leave
        elif away := _until("Absent", others[user.pk], day):
            found[user.pk] = away
        elif state := _moment(
            busy.get(user.pk, []), minute, closing=closing, timer=user.pk in timers
        ):
            found[user.pk] = state
        elif user.pk in working:
            found[user.pk] = WORKING
        elif holiday:
            found[user.pk] = HOLIDAY
        elif closed:
            found[user.pk] = CLOSED
        elif _not_working(worked.of(user.pk, day), day_hours):
            found[user.pk] = NOT_WORKING
        elif moment and _finished(worked.of(user.pk, day), day_hours, minute):
            found[user.pk] = FINISHED
        else:
            found[user.pk] = PRESENT
    free = {pk for pk, state in found.items() if state.label == FREE}
    if free and not (holiday or closed):
        for pk in free & _on_site(day, minute):
            found[pk] = PRESENT
    return found


def _on_site(day: date, minute: int) -> set[int]:
    """Ceux qu'une étape de chantier occupe à cette minute du jour."""
    spans = sites.provider().spans(day, day, today=day)
    return {
        span.worker_id
        for span in spans
        if span.moment.minutes()[0] <= minute < span.moment.minutes()[1]
    }


def presence(user, day: date, *, at: datetime | None = None) -> Presence:
    return presences([user], day, at=at)[user.pk]
