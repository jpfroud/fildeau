"""Ce que montrent « Mes heures » et la fiche des heures d'une personne (lot F6, spec 015,
FR-008, FR-009, FR-011, research.md R10).

Une lecture groupée (``days.read``) couvre la semaine montrée et le mois : un nombre fixe de
requêtes. Une semaine validée se lit dans son relevé ; le calcul du moment reste à côté pour
l'écart, que seule la fiche du bureau signale (FR-016).
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.utils import timezone

from apps.core.templatetags.texts import de
from apps.core.working_hours import CHIPS
from apps.interventions.appointments import MONTHS, WEEKDAYS, long_date
from apps.interventions.availability import DayHours
from apps.interventions.models import duration_label
from apps.interventions.planning import TITLE_LEAD, week_title
from apps.staff import schedules as staff_schedules

from . import days, overtime, rules
from .models import CorrectionRequest, RequestStatus

# État d'une semaine (FR-009) : libellé, ton de la pastille (research.md R10).
FUTURE = ("À venir", "off")
ONGOING = ("En cours", "live")
TO_VALIDATE = ("À valider", "warn")
VALIDATED = ("Validée", "ok")
HALVES = {
    (True, True): "matin et après-midi",
    (True, False): "matin",
    (False, True): "après-midi",
    (False, False): "ne travaille pas",
}


@dataclass(frozen=True)
class WeekState:
    label: str
    tone: str
    detail: str = ""


def week_state(monday: date, today: date, validation) -> WeekState:
    """« En cours », « À valider », « Validée le 21.12.2026 à 08:15 par … », ou « À venir »."""
    if validation is not None:
        when = timezone.localtime(validation.validated_at)
        detail = (
            f"Validée le {when:%d.%m.%Y} à {when:%H:%M} par {validation.validated_by.display_name}"
        )
        return WeekState(*VALIDATED, detail)
    if monday > today:
        return WeekState(*FUTURE)
    if monday + timedelta(days=6) >= today:
        return WeekState(*ONGOING)
    return WeekState(*TO_VALIDATE)


@dataclass(frozen=True)
class DayView:
    """Un jour de la semaine montrée."""

    count: rules.DayCount
    today: bool
    future: bool

    @property
    def day(self) -> date:
        return self.count.day

    @property
    def base_text(self) -> str:
        return rules.hours_text(self.count.base)

    @property
    def outside_text(self) -> str:
        return rules.hours_text(self.count.outside)

    @property
    def surplus_text(self) -> str:
        return rules.hours_text(self.count.surplus)

    @property
    def name(self) -> str:
        """« Lundi 21.12 »."""
        return f"{WEEKDAYS[self.day.weekday()].capitalize()} {self.day:%d.%m}"

    @property
    def full_name(self) -> str:
        """« lundi 21.12.2026 », lu par les lecteurs d'écran dans la grille."""
        return f"{WEEKDAYS[self.day.weekday()]} {self.day:%d.%m.%Y}"

    @property
    def short_name(self) -> str:
        return CHIPS[self.day.weekday()]

    @property
    def anchor(self) -> str:
        return f"j-{self.day:%Y-%m-%d}"


@dataclass(frozen=True)
class MonthView:
    """Totaux d'un mois : « Heures – Décembre 2026 » (s1-14, FR-036)."""

    first: date
    totals: rules.Totals

    @property
    def title(self) -> str:
        return f"{MONTHS[self.first.month - 1].capitalize()} {self.first.year}"

    @property
    def worked(self) -> str:
        return rules.hours_text(self.totals.total)

    @property
    def extra(self) -> str:
        """« + 6 h » en vert comme s1-14, ou « 0 h »."""
        return f"+ {rules.hours_text(self.totals.extra)}" if self.totals.extra > 0 else "0 h"

    @property
    def previous(self) -> date:
        return (self.first - timedelta(days=1)).replace(day=1)

    @property
    def next(self) -> date:
        return days.month_bounds(self.first)[1] + timedelta(days=1)


@dataclass(frozen=True)
class ScheduleLine:
    weekday: str
    text: str


@dataclass(frozen=True)
class Schedule:
    """Jours de travail en vigueur (FR-009, D-268) : sans ligne, chaque jour ouvert."""

    since: date | None
    lines: tuple[ScheduleLine, ...]


def schedule(worker_id: int, day: date, hours: dict[int, DayHours]) -> Schedule:
    """Les demi-journées travaillées de la ligne en vigueur ce jour-là, limitées aux plages de
    l'entreprise quand ses horaires sont saisis."""
    read = staff_schedules.half_days([worker_id], day, day)
    row = read.row(worker_id, day)
    lines = []
    for weekday, name in enumerate(WEEKDAYS):
        morning, afternoon = row.half_days(weekday) if row is not None else (True, True)
        company = hours.get(weekday)
        if company is not None:
            morning = morning and company.morning is not None
            afternoon = afternoon and company.afternoon is not None
        lines.append(ScheduleLine(name.capitalize(), HALVES[morning, afternoon]))
    return Schedule(row.valid_from if row is not None else None, tuple(lines))


@dataclass(frozen=True)
class PersonWeek:
    """La semaine d'une personne, son état, le mois en cours, ses jours de travail."""

    person: object
    monday: date
    today: date
    days: tuple[DayView, ...]
    totals: rules.Totals
    state: WeekState
    validation: object
    month: MonthView
    schedule: Schedule
    notices: tuple[str, ...]
    hours_set: bool = True
    holidays_known: bool = True

    @property
    def title(self) -> str:
        return week_title(self.monday)

    @property
    def dates(self) -> str:
        return self.title.removeprefix(TITLE_LEAD)

    @property
    def previous(self) -> date:
        return self.monday - timedelta(days=7)

    @property
    def next(self) -> date:
        return self.monday + timedelta(days=7)

    @property
    def total(self) -> str:
        return rules.hours_text(self.totals.total)

    @property
    def extra(self) -> str:
        return rules.hours_text(self.totals.extra)

    @property
    def surplus(self) -> str:
        return rules.hours_text(self.totals.surplus) if self.totals.surplus else ""

    @property
    def differs(self) -> bool:
        """Écart entre le relevé et le calcul du moment (fiche du bureau seulement, FR-016)."""
        return any(day.count.differs for day in self.days)


def person_week(person, monday: date, *, now: datetime, month: date | None = None) -> PersonWeek:
    """La semaine du ``monday`` et le mois de ``month`` (le mois en cours sans valeur), en une
    lecture groupée."""
    now = timezone.localtime(now)
    today = now.date()
    first, last = days.month_bounds(month or today)
    sunday = monday + timedelta(days=6)
    sheet = days.read([person], min(monday, first), max(sunday, last), now=now)
    week = sheet.week(person.pk, monday)
    validation = sheet.validation(person.pk, monday)
    return PersonWeek(
        person=person,
        monday=monday,
        today=today,
        days=tuple(DayView(count, count.day == today, count.day > today) for count in week),
        totals=rules.totals(week),
        state=week_state(monday, today, validation),
        validation=validation,
        month=MonthView(first, rules.totals(sheet.span(person.pk, first, last))),
        schedule=schedule(person.pk, today, days.company_hours_by_weekday()),
        notices=tuple(sheet.notices),
        hours_set=sheet.hours_set,
        holidays_known=sheet.holidays_known,
    )


@dataclass(frozen=True)
class OvertimeRow:
    """Des heures supplémentaires notées de la semaine : texte, auteur, retrait permis."""

    text: str
    author: str
    remove_url: str = ""


def overtime_rows(person, monday: date, *, validated: bool, remove_url) -> list[OvertimeRow]:
    """Les heures supplémentaires gardées de la semaine ; ``remove_url(entry)`` donne l'adresse
    du retrait, ou "" s'il n'est pas permis. Semaine validée : aucun retrait (FR-014)."""
    rows = []
    for entry in overtime.week_entries(person, monday):
        text = f"{long_date(entry.day)}, {duration_label(entry.minutes)}"
        if entry.worksite_id:
            text += f", chantier {entry.worksite.number}"
        if entry.note:
            text += f" : {entry.note}"
        url = "" if validated else remove_url(entry)
        rows.append(OvertimeRow(text, entry.entered_by.display_name, url))
    return rows


# Demandes de correction (US5) : pastille de l'état, comme les états de s1-16.
REQUEST_TONES = {
    RequestStatus.PENDING: "warn",
    RequestStatus.ANSWERED: "ok",
    RequestStatus.WITHDRAWN: "off",
}


def _moment(value) -> str:
    return f"{timezone.localtime(value):%d.%m.%Y à %H:%M}"


@dataclass(frozen=True)
class RequestRow:
    """Une demande de correction : la personne, le jour, l'état, le message et la réponse."""

    pk: int
    person: str
    day: str
    sent: str
    status: str
    tone: str
    message: str
    answer: str = ""
    answered: str = ""
    week_url: str = ""
    answer_url: str = ""
    withdraw_url: str = ""


def request_row(item: CorrectionRequest, *, week_url="", answer_url="", withdraw_url=""):
    """« mardi 22.12.2026 », envoyée le…, « En attente » ; la réponse et qui l'a donnée."""
    answered = ""
    if item.status == RequestStatus.ANSWERED:
        answered = f"Réponse {de(item.answered_by.display_name)} le {_moment(item.answered_at)}"
    elif item.status == RequestStatus.WITHDRAWN:
        answered = f"Retirée le {_moment(item.withdrawn_at)}"
    return RequestRow(
        pk=item.pk,
        person=item.worker.display_name,
        day=long_date(item.day),
        sent=f"Envoyée le {_moment(item.created_at)}",
        status=item.get_status_display(),
        tone=REQUEST_TONES.get(item.status, "off"),
        message=item.message,
        answer=item.answer,
        answered=answered,
        week_url=week_url,
        answer_url=answer_url if item.is_pending else "",
        withdraw_url=withdraw_url if item.is_pending else "",
    )
