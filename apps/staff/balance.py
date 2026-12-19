"""Solde annuel des vacances (D-184, FR-017, FR-018, research.md R7).

Calculé à la lecture, jamais enregistré : droit + report − jours pris. Jours pris : du lundi au
vendredi des « Vacances » acceptées de l'année, hors jours fériés observés et fermetures
actuels, 1 par jour en Journée et 0,5 le matin ou l'après-midi ; une demande à cheval sur deux
années compte dans chacune pour ses jours. Les demandes en attente sont comptées à part. Un
« Congé » ne compte pas. Lectures en nombre fixe, quel que soit le nombre d'employés.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from apps.interventions.models import AppointmentSlot

from . import holidays
from .models import LeaveEntitlement, LeaveKind, LeaveRequest, LeaveStatus

ONE, HALF, ZERO = Decimal("1"), Decimal("0.5"), Decimal("0")
FRIDAY = 4


def counted_days(
    start: date, end: date, period: str, closed: Mapping[date, str], *, year: int | None = None
) -> Decimal:
    """Jours comptés d'une demande (dans l'année ``year`` si elle est donnée)."""
    if year is not None:
        start, end = max(start, date(year, 1, 1)), min(end, date(year, 12, 31))
    weight = ONE if period == AppointmentSlot.JOURNEE else HALF
    total = ZERO
    day = start
    while day <= end:
        if day.weekday() <= FRIDAY and day not in closed:
            total += weight
        day += timedelta(days=1)
    return total


@dataclass(frozen=True)
class Balance:
    """Solde d'une année : ``entitlement`` vide tant que la Direction ne l'a pas saisi."""

    year: int
    entitlement: Decimal | None
    carryover: Decimal
    taken: Decimal
    pending: Decimal
    # Faux tant que le canton n'est pas choisi : les jours fériés ne sont pas déduits.
    holidays_known: bool = True

    @property
    def available(self) -> Decimal | None:
        """Droit et report de l'année (« Solde annuel » de la maquette)."""
        if self.entitlement is None:
            return None
        return self.entitlement + self.carryover

    @property
    def remaining(self) -> Decimal | None:
        if self.available is None:
            return None
        return self.available - self.taken


def year_closed_days(year: int):
    """Jours fermés de l'année (jours fériés observés et fermetures) ; deux requêtes."""
    return holidays.closed_days(date(year, 1, 1), date(year, 12, 31))


def balances(employee_ids: Iterable[int], year: int, *, closed=None) -> dict[int, Balance]:
    """Solde de chaque employé pour l'année : quatre requêtes au plus, pour tous."""
    ids = list(employee_ids)
    closed = closed or year_closed_days(year)
    first, last = date(year, 1, 1), date(year, 12, 31)
    rights = {
        row.employee_id: row
        for row in LeaveEntitlement.objects.filter(year=year, employee_id__in=ids)
    }
    taken: dict[int, Decimal] = defaultdict(lambda: ZERO)
    pending: dict[int, Decimal] = defaultdict(lambda: ZERO)
    requests = LeaveRequest.objects.filter(
        employee_id__in=ids,
        kind=LeaveKind.VACANCES,
        status__in=(LeaveStatus.ACCEPTED, LeaveStatus.PENDING),
        start_date__lte=last,
        end_date__gte=first,
    ).values_list("employee_id", "status", "start_date", "end_date", "period")
    for employee_id, status, start, end, period in requests:
        days = counted_days(start, end, period, closed.days, year=year)
        if status == LeaveStatus.ACCEPTED:
            taken[employee_id] += days
        else:
            pending[employee_id] += days
    return {
        pk: Balance(
            year=year,
            entitlement=rights[pk].days if pk in rights else None,
            carryover=rights[pk].carryover if pk in rights else ZERO,
            taken=taken[pk],
            pending=pending[pk],
            holidays_known=closed.known,
        )
        for pk in ids
    }


def balance(employee_id: int, year: int, *, closed=None) -> Balance:
    return balances([employee_id], year, closed=closed)[employee_id]


def days_label(value: Decimal | None) -> str:
    """« 4,5 jours », « 1 jour », « 0 jour » ; tiret si rien n'est saisi."""
    if value is None:
        return "–"
    number = f"{value.normalize():f}".replace(".", ",")
    unit = "jour" if abs(value) <= 1 else "jours"
    return f"{number} {unit}"
