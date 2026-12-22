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


def balances_by_year(
    employee_ids: Iterable[int], years: Iterable[int], *, closed=None
) -> dict[tuple[int, int], Balance]:
    """Solde de chaque employé pour chaque année, rangé par (employé, année) : quatre requêtes au
    plus, quel que soit le nombre d'employés et d'années. ``closed`` : les jours fermés de toutes
    ces années, s'ils sont déjà lus."""
    ids, years = list(employee_ids), sorted(set(years))
    if not ids or not years:
        return {}
    first, last = date(years[0], 1, 1), date(years[-1], 12, 31)
    closed = closed or holidays.closed_days(first, last)
    rights = {
        (row.employee_id, row.year): row
        for row in LeaveEntitlement.objects.filter(year__in=years, employee_id__in=ids)
    }
    taken: dict[tuple[int, int], Decimal] = defaultdict(lambda: ZERO)
    pending: dict[tuple[int, int], Decimal] = defaultdict(lambda: ZERO)
    requests = LeaveRequest.objects.filter(
        employee_id__in=ids,
        kind=LeaveKind.VACANCES,
        status__in=(LeaveStatus.ACCEPTED, LeaveStatus.PENDING),
        start_date__lte=last,
        end_date__gte=first,
    ).values_list("employee_id", "status", "start_date", "end_date", "period")
    for employee_id, status, start, end, period in requests:
        counted = taken if status == LeaveStatus.ACCEPTED else pending
        for year in years:
            if start.year <= year <= end.year:
                counted[employee_id, year] += counted_days(
                    start, end, period, closed.days, year=year
                )
    return {
        key: Balance(
            year=key[1],
            entitlement=rights[key].days if key in rights else None,
            carryover=rights[key].carryover if key in rights else ZERO,
            taken=taken[key],
            pending=pending[key],
            holidays_known=closed.known,
        )
        for key in ((pk, year) for pk in ids for year in years)
    }


def balances(employee_ids: Iterable[int], year: int, *, closed=None) -> dict[int, Balance]:
    """Solde de chaque employé pour l'année : quatre requêtes au plus, pour tous."""
    found = balances_by_year(employee_ids, [year], closed=closed)
    return {employee_id: item for (employee_id, _), item in found.items()}


def balance(employee_id: int, year: int, *, closed=None) -> Balance:
    return balances([employee_id], year, closed=closed)[employee_id]


@dataclass(frozen=True)
class YearAfter:
    """Une année touchée par un congé : son solde, les jours de ce congé et ce qu'il en reste
    après (E-G2, D-426). Ce qui attend encore une décision n'est jamais déduit."""

    balance: Balance
    days: Decimal = ZERO

    @property
    def year(self) -> int:
        return self.balance.year

    @property
    def after(self) -> Decimal | None:
        if self.balance.remaining is None:
            return None
        return self.balance.remaining - self.days

    @property
    def missing(self) -> Decimal:
        """Les jours qui manquent pour ce congé, ou 0."""
        return max(-self.after, ZERO) if self.after is not None else ZERO


def years_after(
    found: Mapping[tuple[int, int], Balance], employee_id: int, start, end, period: str, closed
) -> list[YearAfter]:
    """Les années où ce congé prend des jours, d'après les soldes déjà lus."""
    lines = []
    for year in range(start.year, end.year + 1):
        days = counted_days(start, end, period, closed, year=year)
        if days and (employee_id, year) in found:
            lines.append(YearAfter(found[employee_id, year], days))
    return lines


def plain(value: Decimal) -> Decimal:
    """Sans zéro inutile, pour un champ : 25 et non 25.0, 4.5 et non 4.50."""
    return Decimal(f"{value.normalize():f}")


def days_number(value: Decimal | None) -> str:
    """« 4,5 », « 25 » ; tiret si rien n'est saisi."""
    return "–" if value is None else str(plain(value)).replace(".", ",")


def days_label(value: Decimal | None) -> str:
    """« 4,5 jours », « 1 jour », « 0 jour » ; tiret si rien n'est saisi."""
    if value is None:
        return "–"
    unit = "jour" if abs(value) <= 1 else "jours"
    return f"{days_number(value)} {unit}"
