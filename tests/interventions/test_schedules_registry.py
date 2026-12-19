"""Registre des jours de travail du planning (lot F6, T005 ; D-268, research.md R6) : sans
lecteur, chacun travaille toutes les demi-journées, comme avant le lot ; un seul lecteur."""

from datetime import date

from apps.interventions import schedules
from apps.staff.schedules import half_days


def test_staff_app_registers_its_reader():
    assert schedules._readers == [half_days]


def test_without_reader_every_half_day_is_worked():
    with schedules.use():
        found = schedules.half_days([1, 2], date(2026, 12, 14), date(2026, 12, 20))
        assert found.of(1, date(2026, 12, 19)) == schedules.HalfDays(True, True)
        assert not found.of(2, date(2026, 12, 20)).none
    assert schedules._readers == [half_days]


def test_one_reader_at_a_time():
    def first(ids, start, end):
        return "first"

    def second(ids, start, end):
        return "second"

    with schedules.use():
        assert schedules.register(first) is first
        schedules.register(second)
        schedules.register(second)
        assert schedules.half_days([1], date(2026, 1, 1), date(2026, 1, 2)) == "second"
    assert schedules._readers == [half_days]


def test_half_days_none():
    assert schedules.HalfDays(False, False).none
    assert not schedules.HalfDays(True, False).none
