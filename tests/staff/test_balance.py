"""Solde des vacances, calculé à la lecture (D-184, FR-017, FR-018, research.md R7)."""

from datetime import date
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.interventions.schedules import ALL
from apps.staff import balance, holidays
from apps.staff.models import LeaveEntitlement, LeaveRequest

pytestmark = pytest.mark.django_db


def every_half(day):
    """Sans réglage : toutes les demi-journées."""
    return ALL


def _leave(employee, start, end, *, status="accepted", kind="vacances", period="journee"):
    decided = status != "pending"
    return LeaveRequest.objects.create(
        employee=employee,
        kind=kind,
        start_date=start,
        end_date=end,
        period=period,
        status=status,
        created_by=employee,
        decided_by=employee if decided else None,
        decided_at=timezone.now() if decided else None,
    )


def test_counted_days_skip_weekends_and_closed_days():
    closed = {date(2026, 5, 14): "Ascension"}
    # Du lundi 11 au dimanche 17 mai 2026 : cinq jours ouvrés, moins l'Ascension.
    assert (
        balance.counted_days(date(2026, 5, 11), date(2026, 5, 17), "journee", closed, every_half)
        == 4
    )
    assert balance.counted_days(date(2026, 5, 11), date(2026, 5, 12), "matin", {}, every_half) == 1
    assert (
        balance.counted_days(date(2026, 5, 16), date(2026, 5, 17), "journee", {}, every_half) == 0
    )


def test_a_leave_over_new_year_counts_in_each_year():
    start, end = date(2026, 12, 28), date(2027, 1, 8)
    assert balance.counted_days(start, end, "journee", {}, every_half, year=2026) == 4
    assert balance.counted_days(start, end, "journee", {}, every_half, year=2027) == 6


def test_days_label():
    assert balance.days_label(None) == "–"
    assert balance.days_label(Decimal("4.5")) == "4,5 jours"
    assert balance.days_label(Decimal("1.0")) == "1 jour"
    assert balance.days_label(Decimal("0.5")) == "0,5 jour"
    assert balance.days_label(Decimal("20.0")) == "20 jours"


def test_balance_counts_accepted_holidays_and_shows_pending_apart(
    direction, technicien, geneva, django_assert_num_queries
):
    LeaveEntitlement.objects.create(
        employee=technicien,
        year=2026,
        days=Decimal("25"),
        carryover=Decimal("2.5"),
        updated_by=direction,
    )
    _leave(technicien, date(2026, 5, 11), date(2026, 5, 15))  # 4 jours : Ascension
    _leave(technicien, date(2026, 7, 6), date(2026, 7, 6), period="apres_midi")  # 0,5
    _leave(technicien, date(2026, 8, 3), date(2026, 8, 4), status="pending")  # 2 en attente
    _leave(technicien, date(2026, 8, 10), date(2026, 8, 14), kind="conge")  # hors solde
    _leave(technicien, date(2026, 9, 1), date(2026, 9, 2), status="refused")
    _leave(technicien, date(2026, 9, 7), date(2026, 9, 8), status="withdrawn")
    with django_assert_num_queries(5):
        found = balance.balance(technicien.pk, 2026)
    assert found.entitlement == Decimal("25")
    assert found.available == Decimal("27.5")
    assert found.taken == Decimal("4.5")
    assert found.pending == Decimal("2")
    assert found.remaining == Decimal("23.0")
    assert found.holidays_known is True


def test_without_entitlement_the_balance_is_blank(technicien):
    _leave(technicien, date(2026, 5, 11), date(2026, 5, 15))
    found = balance.balance(technicien.pk, 2026)
    assert found.entitlement is None and found.available is None and found.remaining is None
    assert found.taken == Decimal("5")  # canton pas choisi : l'Ascension n'est pas déduite
    assert found.holidays_known is False


def test_balances_of_many_employees_take_fixed_reads(make_user, django_assert_num_queries):
    people = [make_user(f"employe.{index}", role="technicien") for index in range(5)]
    for person in people:
        _leave(person, date(2026, 3, 2), date(2026, 3, 3))
    closed = holidays.closed_days(date(2026, 1, 1), date(2026, 12, 31))
    with django_assert_num_queries(3):
        found = balance.balances([person.pk for person in people], 2026, closed=closed)
    assert {value.taken for value in found.values()} == {Decimal("2")}
