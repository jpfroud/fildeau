"""Planning (US3) : chevauchements, semaines du bureau et de l'intervenant, résumé d'accueil.

Les jours sont ceux de Zurich (TIME_ZONE). Une semaine va du lundi au dimanche (FR-032, D-034).
Les règles du rendez-vous sont dans ``appointments`` (D-032).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.utils import timezone

from .access import worker_note
from .appointments import Appointment, long_date, overlapping_days
from .models import IN_PLANNING, Assignment, Intervention, Priority, Status

__all__ = ["Appointment", "overlapping_days"]

# Un chevauchement ne compte qu'avec une intervention planifiée ou en cours (FR-033).
BUSY = (Status.PLANIFIEE, Status.EN_COURS)
# Urgentes qui restent à traiter : ni terminées, ni facturées, ni annulées (D-034).
OPEN = (Status.A_PLANIFIER, Status.PLANIFIEE, Status.EN_COURS, Status.A_POURSUIVRE)
# Semaines demandées dans l'adresse : hors de ces années, la semaine en cours.
YEARS = range(2000, 2101)


def today() -> date:
    """Jour en cours à Zurich (et non en UTC)."""
    return timezone.localdate()


# Les fonctions ci-dessous acceptent un paramètre « today » qui masque ce nom.
_current_day = today


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def week_from(value, *, today: date | None = None) -> date:
    """Lundi de la semaine demandée (``?semaine=AAAA-MM-JJ``), sinon de la semaine en cours."""
    try:
        day = date.fromisoformat(value) if value else None
    except TypeError, ValueError:
        day = None
    if day is None or day.year not in YEARS:
        day = today or _current_day()
    return monday_of(day)


def week_label(monday: date) -> str:
    return f"Semaine du {monday:%d.%m.%Y} au {monday + timedelta(days=6):%d.%m.%Y}"


# Chevauchements -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Conflict:
    """Un intervenant a déjà une autre intervention qui chevauche ce rendez-vous."""

    worker: object
    other: Intervention
    day: date

    def message(self) -> str:
        return (
            f"Attention : {self.worker.display_name} a déjà la demande {self.other.number} "
            f"le {long_date(self.day)} ({Appointment.of(self.other).when()})."
        )


def find_conflicts(intervention) -> list[Conflict]:
    """Une alerte par intervenant et par autre intervention, au premier jour commun."""
    appointment = Appointment.of(intervention)
    if not appointment:
        return []
    others = (
        Assignment.objects.filter(
            worker__in=Assignment.objects.filter(intervention=intervention).values("worker"),
            intervention__status__in=BUSY,
            intervention__appointment_start_date__lte=appointment.end_date,
            intervention__appointment_end_date__gte=appointment.start_date,
        )
        .exclude(intervention=intervention)
        .select_related("worker", "intervention")
        .order_by("worker__last_name", "worker__first_name", "intervention__number")
    )
    conflicts = []
    for other in others:
        days = overlapping_days(appointment, Appointment.of(other.intervention))
        if days:
            conflicts.append(Conflict(other.worker, other.intervention, days[0]))
    return conflicts


# Semaines -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    intervention: Intervention
    when: str
    order: tuple


def _entry(intervention) -> Entry:
    appointment = Appointment.of(intervention)
    start, end = appointment.minutes()
    return Entry(intervention, appointment.when(), (start, end, intervention.number))


def _order(entry: Entry) -> tuple:
    return entry.order


class Cell(list):
    """Interventions d'un intervenant pour un jour du planning."""

    def __init__(self, day: date):
        super().__init__()
        self.day = day


@dataclass
class Row:
    worker: object
    cells: list[Cell]

    @property
    def note(self) -> str:
        return worker_note(self.worker)


@dataclass
class OfficeWeek:
    monday: date
    rows: list[Row]
    today: date
    days: list[date] = field(init=False)

    def __post_init__(self):
        self.days = [self.monday + timedelta(days=n) for n in range(7)]

    @property
    def previous(self) -> date:
        return self.monday - timedelta(days=7)

    @property
    def next(self) -> date:
        return self.monday + timedelta(days=7)

    @property
    def label(self) -> str:
        return week_label(self.monday)

    @property
    def has_entries(self) -> bool:
        return any(cell for row in self.rows for cell in row.cells)


def _week_assignments(monday: date):
    """Affectations des interventions au planning qui touchent cette semaine."""
    return Assignment.objects.filter(
        intervention__status__in=IN_PLANNING,
        intervention__appointment_start_date__lte=monday + timedelta(days=6),
        intervention__appointment_end_date__gte=monday,
    ).select_related("worker", "intervention__location__building")


def name_order(worker) -> tuple:
    """Ordre alphabétique des intervenants : nom, puis prénom."""
    return (worker.last_name.casefold(), worker.first_name.casefold(), worker.username)


def office_week(monday: date, *, today: date | None = None) -> OfficeWeek:
    """Une ligne par intervenant actif du terrain, plus ceux encore affectés cette semaine."""
    week = OfficeWeek(monday=monday, rows=[], today=today or _current_day())
    assignments = list(_week_assignments(monday))
    workers = {
        worker.pk: worker
        for worker in get_user_model().objects.filter(is_active=True, is_field_worker=True)
    }
    for assignment in assignments:
        workers.setdefault(assignment.worker_id, assignment.worker)
    cells = {pk: [Cell(day) for day in week.days] for pk in workers}
    for assignment in assignments:
        appointment = Appointment.of(assignment.intervention)
        for cell in cells[assignment.worker_id]:
            if appointment.covers(cell.day):
                cell.append(_entry(assignment.intervention))
    for worker in sorted(workers.values(), key=name_order):
        for cell in cells[worker.pk]:
            cell.sort(key=_order)
        week.rows.append(Row(worker=worker, cells=cells[worker.pk]))
    return week


@dataclass
class Day:
    day: date
    entries: list[Entry]


@dataclass
class WorkerWeek:
    monday: date
    days: list[Day]

    @property
    def previous(self) -> date:
        return self.monday - timedelta(days=7)

    @property
    def next(self) -> date:
        return self.monday + timedelta(days=7)

    @property
    def label(self) -> str:
        return week_label(self.monday)


def worker_week(worker, monday: date) -> WorkerWeek:
    """Les jours de la semaine où cet intervenant a une intervention, dans l'ordre."""
    interventions = [
        assignment.intervention for assignment in _week_assignments(monday).filter(worker=worker)
    ]
    days = []
    for offset in range(7):
        day = monday + timedelta(days=offset)
        entries = [_entry(i) for i in interventions if Appointment.of(i).covers(day)]
        if entries:
            days.append(Day(day=day, entries=sorted(entries, key=_order)))
    return WorkerWeek(monday=monday, days=days)


# Résumé de l'accueil du bureau ------------------------------------------------------------


def summary(*, today: date | None = None, interventions=None) -> dict[str, int]:
    """Vrais comptages (D-034) ; « À reprogrammer » et « À facturer » restent à zéro avant L3."""
    day = today or _current_day()
    queryset = Intervention.objects.all() if interventions is None else interventions
    return queryset.aggregate(
        a_planifier=Count("pk", filter=Q(status=Status.A_PLANIFIER)),
        urgentes=Count("pk", filter=Q(priority=Priority.URGENT, status__in=OPEN)),
        aujourdhui=Count(
            "pk",
            filter=Q(
                status__in=BUSY,
                appointment_start_date__lte=day,
                appointment_end_date__gte=day,
            ),
        ),
        a_reprogrammer=Count("pk", filter=Q(status=Status.A_POURSUIVRE)),
        a_facturer=Count("pk", filter=Q(status=Status.TERMINEE)),
    )
