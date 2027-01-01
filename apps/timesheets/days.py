"""Lecture groupée des journées (lot F6, spec 015, research.md R2, R12).

Pour des personnes et une période, un nombre fixe de requêtes, quel que soit le nombre de
personnes et de jours : horaires de l'entreprise, réglage des jours fériés, fermetures,
absences, jours de travail, heures saisies gardées, heures notées gardées, semaines validées
actives et fiches (date d'entrée). Puis un ``DayCount`` par personne et par jour (``rules``).

Un jour d'une semaine validée se lit dans son relevé ; le calcul du moment reste à côté, pour
l'écart (D-261). Les heures saisies d'une intervention annulée, ou d'un intervenant retiré,
restent comptées (FR-014).
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from django.db.models import Value
from django.utils import timezone

from apps.core.working_hours import company_hours, hours_since
from apps.interventions.appointments import AppointmentSlot
from apps.interventions.availability import DayHours, minutes
from apps.interventions.models import Absence, AbsenceReason, TimeEntry, duration_label
from apps.interventions.planning import monday_of
from apps.staff import holidays
from apps.staff import schedules as staff_schedules
from apps.staff.models import Employee

from . import rules
from .models import CorrectionRequest, Overtime, WeekValidation

HOURS_MISSING = (
    "Horaires de l'entreprise non saisis : la journée de base n'est pas comptée, seules les "
    "heures saisies et notées le sont."
)
HOLIDAYS_UNKNOWN = "Canton non choisi : les jours fériés ne sont pas déduits."
# Libellés des absences dans les heures et le relevé : leur type, jamais une remarque.
ABSENCE_LABELS = {
    AbsenceReason.CONGE: "Congé",
    AbsenceReason.FORMATION: "Formation",
    AbsenceReason.AUTRE: "Absence",
}
OVERTIME_TEXT = "Heures supplémentaires"


def tracked(user) -> bool:
    """Personne suivie : compte actif qui intervient sur le terrain."""
    return user.allows("field")


def counts(user, employed: Employment, day: date) -> bool:
    """Ses journées comptent ce jour-là : une personne suivie ; un compte fermé qui intervenait sur
    le terrain, jusqu'à son dernier jour, à l'écran, au mois, à l'export et dans « Tableaux »
    (recette R48-1, D-647)."""
    if employed.last is None and user.still_here():
        return tracked(user)
    return (
        user.is_field_worker
        and not user.is_subcontractor
        and employed.last is not None
        and day <= employed.last
    )


def may_validate(user, monday: date, employed: Employment | None = None) -> bool:
    """Ses heures de cette semaine se valident ou se rouvrent : une personne suivie, ou un compte
    fermé qui intervenait et qui était encore là cette semaine, sans le rouvrir (D-647)."""
    if user.still_here():
        return tracked(user)
    return counts(user, employed or employment(user), monday)


def start_missing(user) -> bool:
    """Sans « Entrée en fonction », les heures comptent dès la création du compte (B-G10)."""
    return not Employee.objects.filter(user=user, start_date__isnull=False).exists()


@dataclass(frozen=True)
class Employment:
    """Le temps d'une personne dans l'entreprise : du premier jour compté (``first``) au dernier
    d'un compte désactivé ou d'une personne dont la date de sortie est notée (``last``, vide
    sinon). ``dated`` : sa date d'entrée est notée ; sinon
    ``first`` est le jour de la création du compte."""

    first: date
    last: date | None = None
    dated: bool = field(default=True, compare=False)
    # Recette P50-1 (D-788) : « Heures suivies depuis le » de « Horaires », vide sinon.
    since: date | None = field(default=None, compare=False)
    # Sa sortie est notée, mais la personne entre encore : sa dernière semaine attend (D-868).
    still_here: bool = field(default=False, compare=False)

    def outside(self, monday: date) -> str:
        """« Avant l'entrée », « Avant le suivi des heures » ou « Après le départ » : la semaine
        entière est hors de ce temps, et personne n'a à la valider (D-611, P50-1). "" pour les
        autres, même à cheval sur l'entrée."""
        if monday + timedelta(days=6) < self.first:
            return rules.BEFORE_START_LABEL
        if self.since is not None and monday + timedelta(days=6) < self.since:
            return rules.BEFORE_TRACKING_LABEL
        if self.last is not None and monday > self.last:
            return rules.AFTER_LEAVING_LABEL
        return ""

    def finished(self, monday: date, today: date) -> bool:
        """La semaine se valide : son dimanche est passé, ou elle contient le dernier jour d'un
        compte fermé (recette R48-6 : la dernière se valide dès le départ, D-647)."""
        if monday + timedelta(days=6) < today:
            return True
        return self.last is not None and monday <= self.last <= today and not self.still_here


def _employment(
    user,
    start_date: date | None,
    inactive_since: date | None,
    today: date | None = None,
    since: date | None = None,
) -> Employment:
    """Premier jour compté : l'entrée en fonction, sinon la création du compte. ``inactive_since``
    est posé par la purge de la nuit qui suit la désactivation (D-423) : le dernier jour est la
    veille ; pas encore posé, le compte vient d'être désactivé. La date de sortie d'un employé
    archivé passe avant (D-868)."""
    last = user.last_day
    if last is None and not user.is_active:
        # Purge de la nuit pas encore passée : le compte a été fermé aujourd'hui (recette R48-6).
        last = (
            inactive_since - timedelta(days=1) if inactive_since else today or timezone.localdate()
        )
    first = start_date or timezone.localdate(user.date_joined)
    return Employment(
        first,
        last,
        dated=start_date is not None,
        since=since,
        still_here=user.still_here(today),
    )


def employment(user) -> Employment:
    card = Employee.objects.filter(user=user).values_list("start_date", "inactive_since").first()
    return _employment(user, *(card or (None, None)), since=tracking_start())


def employments(people, *, today: date) -> dict[int, Employment]:
    """Le temps dans l'entreprise de chacune de ces personnes, en deux lectures."""
    cards = {
        user_id: dates
        for user_id, *dates in Employee.objects.filter(
            user_id__in=[person.pk for person in people]
        ).values_list("user_id", "start_date", "inactive_since")
    }
    since = tracking_start()
    return {
        person.pk: _employment(
            person, *cards.get(person.pk, (None, None)), today=today, since=since
        )
        for person in people
    }


def _first(rows, field: str, *, week: bool = False):
    return rows.order_by(field).values_list(field, Value(week))[:1]


def saved_since() -> date | None:
    """Plus ancienne journée notée : heures, heures supplémentaires, semaine validée ou absence
    gardées (recette P50-1, D-788) ; une requête. Inscrite dans « Horaires » : la date proposée
    ne la dépasse jamais. Une semaine validée à cheval sur deux mois compte dès le premier du
    second : elle seule ne fait pas partir le suivi un mois plus tôt (T3b-1, D-856)."""
    found = _first(TimeEntry.objects.filter(removed_at__isnull=True), "day").union(
        _first(Overtime.objects.filter(removed_at__isnull=True), "day"),
        _first(WeekValidation.objects.all(), "monday", week=True),
        _first(Absence.objects.filter(removed_at__isnull=True), "start_date"),
        all=True,
    )
    return min(
        (
            max(day, (day + timedelta(days=6)).replace(day=1)) if week else day
            for day, week in found
        ),
        default=None,
    )


def tracking_start() -> date | None:
    """Premier jour des heures (recette P50-1, D-788) : « Heures suivies depuis le », choisi dans
    « Horaires » ; sans lui (une base déjà en service), le premier du mois de la plus ancienne
    journée notée, comme la date que la page propose : rien de noté ne disparaît, et un mois ou
    une semaine déjà validée n'est pas coupé avant elle. Rien de noté : aucune limite, jusqu'au
    premier enregistrement de « Horaires », qui garde la date proposée."""
    if (since := hours_since()) is not None:
        return since
    saved = saved_since()
    return saved.replace(day=1) if saved else None


def first_day(user) -> date:
    """Premier jour compté : l'entrée en fonction, sinon la création du compte."""
    return employment(user).first


def ever_tracked(user) -> bool:
    """Suivie, ou l'a été : ses heures restent lisibles depuis sa fiche (spec, cas limites). Un
    compte désactivé qui intervenait l'a été, même sans une seule saisie : ses semaines pas
    validées y mènent (lot L6, D-540)."""
    return (
        user.is_field_worker
        or TimeEntry.objects.filter(worker=user).exists()
        or Overtime.objects.filter(worker=user).exists()
        or WeekValidation.objects.filter(worker=user).exists()
        or CorrectionRequest.objects.filter(worker=user).exists()
    )


@dataclass
class Sheet:
    """Les journées comptées de personnes sur une période."""

    start: date
    end: date
    today: date
    hours_set: bool
    holidays_known: bool
    days: dict[tuple[int, date], rules.DayCount] = field(default_factory=dict)
    # Horaires de l'entreprise par jour de la semaine : la séparation du matin (spec 024, R8).
    hours: dict = field(default_factory=dict)
    validations: dict[tuple[int, date], WeekValidation] = field(default_factory=dict)
    employments: dict[int, Employment] = field(default_factory=dict)

    def day(self, worker_id: int, day: date) -> rules.DayCount:
        return self.days[worker_id, day]

    def span(self, worker_id: int, first: date, last: date) -> list[rules.DayCount]:
        found = []
        day = max(first, self.start)
        while day <= min(last, self.end):
            found.append(self.days[worker_id, day])
            day += timedelta(days=1)
        return found

    def week(self, worker_id: int, monday: date) -> list[rules.DayCount]:
        return self.span(worker_id, monday, monday + timedelta(days=6))

    def validation(self, worker_id: int, monday: date) -> WeekValidation | None:
        return self.validations.get((worker_id, monday))

    @property
    def notices(self) -> list[str]:
        found = []
        if not self.hours_set:
            found.append(HOURS_MISSING)
        if not self.holidays_known:
            found.append(HOLIDAYS_UNKNOWN)
        return found


def company_hours_by_weekday() -> dict[int, DayHours]:
    """Plages de l'entreprise par jour de la semaine (0 pour lundi) ; vide sans horaires."""
    days = company_hours()
    if len(days) != 7:
        return {}
    return {day.weekday: DayHours.of(day) for day in days}


def _absences(ids, start: date, end: date) -> dict[tuple[int, date], tuple[str, str]]:
    """Moment et libellé de l'absence de chaque personne chaque jour : matin et après-midi
    font une journée ; le congé l'emporte, sinon la première saisie."""
    periods: dict[tuple[int, date], set[str]] = defaultdict(set)
    reasons: dict[tuple[int, date], str] = {}
    rows = (
        Absence.objects.filter(
            worker_id__in=ids, removed_at__isnull=True, start_date__lte=end, end_date__gte=start
        )
        .order_by("pk")
        .values_list("worker_id", "start_date", "end_date", "period", "reason")
    )
    for worker_id, first, last, period, reason in rows:
        day = max(first, start)
        while day <= min(last, end):
            key = (worker_id, day)
            periods[key].add(period)
            if key not in reasons or reason == AbsenceReason.CONGE:
                reasons[key] = reason
            day += timedelta(days=1)
    found = {}
    for key, found_periods in periods.items():
        if AppointmentSlot.JOURNEE in found_periods or len(found_periods) > 1:
            period = AppointmentSlot.JOURNEE
        else:
            period = next(iter(found_periods))
        found[key] = (period, ABSENCE_LABELS.get(reasons[key], "Absence"))
    return found


def _entries(ids, start: date, end: date) -> dict[tuple[int, date], list[rules.Entry]]:
    found: dict[tuple[int, date], list[rules.Entry]] = defaultdict(list)
    rows = TimeEntry.objects.filter(
        worker_id__in=ids, day__gte=start, day__lte=end, removed_at__isnull=True
    ).values_list(
        "worker_id",
        "day",
        "start_time",
        "end_time",
        "duration_minutes",
        "outside_hours",
        "intervention__number",
    )
    for worker_id, day, first, last, duration, outside, number in rows:
        if first is not None:
            begin, finish = minutes(first), minutes(last)
            found[worker_id, day].append(rules.Entry(finish - begin, begin, finish, number=number))
        else:
            found[worker_id, day].append(
                rules.Entry(duration, outside=bool(outside), number=number)
            )
    return found


def _overtime(ids, start: date, end: date):
    totals: dict[tuple[int, date], int] = defaultdict(int)
    items: dict[tuple[int, date], list[rules.Item]] = defaultdict(list)
    rows = (
        Overtime.objects.filter(
            worker_id__in=ids, day__gte=start, day__lte=end, removed_at__isnull=True
        )
        .order_by("day", "created_at", "pk")
        .values_list(
            "worker_id",
            "day",
            "minutes",
            "worksite__number",
            "note",
            "entered_by__first_name",
            "entered_by__last_name",
            "entered_by__username",
        )
    )
    for worker_id, day, amount, worksite, note, first, last, username in rows:
        totals[worker_id, day] += amount
        items[worker_id, day].append(
            rules.Item(worksite or "", overtime_text(amount, note, (first, last, username)))
        )
    return totals, items


def overtime_text(minutes: int, note: str, author: tuple[str, str, str]) -> str:
    """« Heures supplémentaires 1 h 30, notées par Bea Bureau : remarque » : l'auteur se lit
    toujours (FR-009)."""
    first, last, username = author
    name = f"{first} {last}".strip() or username
    text = f"{OVERTIME_TEXT} {duration_label(minutes)}, notées par {name}"
    return f"{text} : {note}" if note else text


def read(users, start: date, end: date, *, now: datetime | None = None) -> Sheet:
    """Journées de ces personnes du ``start`` au ``end`` inclus."""
    now = timezone.localtime(now or timezone.now())
    today = now.date()
    users = list(users)
    ids = [user.pk for user in users]
    hours = company_hours_by_weekday()
    staff_settings = holidays.current_settings()
    observed = holidays.observed_holidays(staff_settings, start, end)
    closures = holidays.closure_days(start, end)
    sheet = Sheet(
        start=start,
        end=end,
        today=today,
        hours_set=bool(hours),
        holidays_known=bool(staff_settings.canton),
        hours=hours,
    )
    if not ids:
        return sheet
    absences = _absences(ids, start, end)
    plans = staff_schedules.half_days(ids, start, end)
    entries = _entries(ids, start, end)
    overtime, overtime_items = _overtime(ids, start, end)
    cards = {
        user_id: dates
        for user_id, *dates in Employee.objects.filter(user_id__in=ids).values_list(
            "user_id", "start_date", "inactive_since"
        )
    }
    validations = WeekValidation.objects.filter(
        worker_id__in=ids,
        reopened_at__isnull=True,
        monday__gte=monday_of(start),
        monday__lte=end,
    ).select_related("validated_by")
    for validation in validations:
        sheet.validations[validation.worker_id, validation.monday] = validation
    frozen: dict[tuple[int, date], dict] = {}
    for (worker_id, _monday), validation in sheet.validations.items():
        for item in validation.snapshot.get("days", ()):
            frozen[worker_id, date.fromisoformat(item["day"])] = item

    now_minutes = now.hour * 60 + now.minute
    since = tracking_start()
    for user in users:
        employed = _employment(user, *cards.get(user.pk, (None, None)), today=today, since=since)
        sheet.employments[user.pk] = employed
        day = start
        while day <= end:
            key = (user.pk, day)
            absence, absence_label = absences.get(key, ("", ""))
            facts = rules.DayFacts(
                day=day,
                hours=hours.get(day.weekday()) if hours else None,
                half_days=plans.of(user.pk, day),
                holiday=observed.get(day, ""),
                closure="" if day in observed else closures.get(day, ""),
                absence=absence,
                absence_label=absence_label,
                before_start=day < employed.first,
                before_tracking=since is not None and day < since,
                after_leaving=employed.last is not None and day > employed.last,
                tracked=counts(user, employed, day),
                entries=tuple(entries.get(key, ())),
                overtime=overtime.get(key, 0),
                overtime_items=tuple(overtime_items.get(key, ())),
                now=now_minutes if day == today else None,
                future=day > today,
            )
            live = rules.count_day(facts)
            if key in frozen:
                validation = sheet.validations[user.pk, monday_of(day)]
                sheet.days[key] = replace(
                    rules.from_snapshot(frozen[key]), validation=validation, live=live
                )
            else:
                sheet.days[key] = live
            day += timedelta(days=1)
    return sheet


def month_bounds(first: date) -> tuple[date, date]:
    """Premier et dernier jour du mois de ``first``."""
    following = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return first.replace(day=1), following - timedelta(days=1)
