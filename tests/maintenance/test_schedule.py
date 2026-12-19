"""Calendrier des entretiens (research.md R1, R2 ; TM-052) : fonctions pures, sans base ni heure.

Chaque échéance se calcule depuis la première de la série, jamais depuis la précédente : « le 31 »
reste le 31 (ou le dernier jour du mois), « le 29 février » revient les années bissextiles.
"""

import calendar
from datetime import date, timedelta

import pytest

from apps.maintenance import schedule
from apps.maintenance.models import Unit
from apps.maintenance.schedule import Next, Rhythm


def monthly(first, every=1, **extra):
    return Rhythm(every=every, unit=Unit.MONTH, first_due=first, **extra)


def test_every_month_end_from_2027_to_2032_keeps_the_31st():
    rhythm = monthly(date(2027, 1, 31))
    for k in range(72):
        year, month = 2027 + k // 12, k % 12 + 1
        expected = date(year, month, min(31, calendar.monthrange(year, month)[1]))
        assert schedule.due(rhythm, k) == expected
    # Jamais 28.03 après 28.02 : chaque échéance vient de la première.
    assert schedule.due(rhythm, 1) == date(2027, 2, 28)
    assert schedule.due(rhythm, 2) == date(2027, 3, 31)


def test_every_month_from_the_30th_and_29th():
    assert schedule.due(monthly(date(2027, 1, 30)), 1) == date(2027, 2, 28)
    assert schedule.due(monthly(date(2027, 1, 30)), 2) == date(2027, 3, 30)
    assert schedule.due(monthly(date(2028, 1, 29)), 1) == date(2028, 2, 29)


def test_every_year_from_the_29th_of_february():
    rhythm = Rhythm(every=1, unit=Unit.YEAR, first_due=date(2028, 2, 29))
    assert [schedule.due(rhythm, k) for k in range(5)] == [
        date(2028, 2, 29),
        date(2029, 2, 28),
        date(2030, 2, 28),
        date(2031, 2, 28),
        date(2032, 2, 29),
    ]


def test_every_six_months_from_the_31st_of_august():
    rhythm = monthly(date(2027, 8, 31), every=6)
    assert [schedule.due(rhythm, k) for k in range(6)] == [
        date(2027, 8, 31),
        date(2028, 2, 29),
        date(2028, 8, 31),
        date(2029, 2, 28),
        date(2029, 8, 31),
        date(2030, 2, 28),
    ]


def test_days_and_weeks():
    days = Rhythm(every=10, unit=Unit.DAY, first_due=date(2027, 3, 1))
    weeks = Rhythm(every=2, unit=Unit.WEEK, first_due=date(2027, 3, 1))
    assert schedule.due(days, 3) == date(2027, 3, 31)
    assert schedule.due(weeks, 2) == date(2027, 3, 29)
    assert schedule.due(Rhythm(every=1, unit=Unit.DAY, first_due=date(2027, 12, 31)), 1) == date(
        2028, 1, 1
    )


def test_creation_day_is_the_lead_before_the_due_date():
    rhythm = monthly(date(2027, 8, 31), every=6, lead_days=30)
    assert schedule.creation_day(rhythm, 0) == date(2027, 8, 1)
    assert schedule.creation_day(rhythm, 1) == date(2028, 1, 30)


def test_a_lead_longer_than_the_rhythm_never_creates_before_the_previous_due_date():
    """Toutes les 2 semaines avec 30 jours d'avance : jamais plus d'une demande d'avance."""
    rhythm = Rhythm(every=2, unit=Unit.WEEK, first_due=date(2027, 3, 1), lead_days=30)
    assert schedule.creation_day(rhythm, 0) == date(2027, 1, 30)
    for k in range(1, 10):
        assert schedule.creation_day(rhythm, k) == schedule.due(rhythm, k - 1)


@pytest.mark.parametrize(("lead", "expected"), [(0, date(2027, 8, 31)), (365, date(2026, 8, 31))])
def test_lead_of_zero_and_of_a_year(lead, expected):
    rhythm = monthly(date(2027, 8, 31), every=12, lead_days=lead)
    assert schedule.creation_day(rhythm, 0) == expected


def test_first_rank_from_the_counting_day():
    rhythm = monthly(date(2027, 1, 31))
    assert schedule.first_rank(rhythm, date(2026, 12, 1)) == 0
    assert schedule.first_rank(rhythm, date(2027, 1, 31)) == 0
    assert schedule.first_rank(rhythm, date(2027, 2, 1)) == 1
    assert schedule.first_rank(rhythm, date(2027, 4, 30)) == 3
    assert schedule.first_rank(rhythm, date(2027, 5, 1)) == 4
    weekly = Rhythm(every=3, unit=Unit.WEEK, first_due=date(2027, 1, 4))
    assert schedule.first_rank(weekly, date(2027, 1, 25)) == 1
    assert schedule.first_rank(weekly, date(2027, 1, 26)) == 2
    yearly = Rhythm(every=2, unit=Unit.YEAR, first_due=date(2028, 2, 29))
    assert schedule.first_rank(yearly, date(2030, 2, 28)) == 1
    assert schedule.first_rank(yearly, date(2030, 3, 1)) == 2


def test_first_rank_matches_a_plain_search_for_every_unit():
    for unit in Unit.values:
        for every in (1, 2, 7, 13):
            rhythm = Rhythm(every=every, unit=unit, first_due=date(2027, 1, 31))
            for offset in range(0, 900, 37):
                since = date(2027, 1, 1) + timedelta(days=offset)
                k = schedule.first_rank(rhythm, since)
                assert schedule.due(rhythm, k) >= since
                assert k == 0 or schedule.due(rhythm, k - 1) < since


def test_pending_creates_each_unserved_due_date_once_on_its_day():
    rhythm = monthly(date(2027, 1, 31), lead_days=30)
    since = date(2027, 1, 1)
    assert schedule.pending(rhythm, since, set(), date(2026, 12, 31)) == []
    assert schedule.pending(rhythm, since, set(), date(2027, 1, 1)) == [date(2027, 1, 31)]
    assert schedule.pending(rhythm, since, {date(2027, 1, 31)}, date(2027, 1, 30)) == []
    # Le 28.02 se crée au plus tôt le 31.01, jour de l'échéance précédente.
    assert schedule.pending(rhythm, since, {date(2027, 1, 31)}, date(2027, 1, 31)) == [
        date(2027, 2, 28)
    ]


def test_pending_after_a_long_outage_lists_every_missed_due_date():
    rhythm = Rhythm(every=1, unit=Unit.DAY, first_due=date(2027, 3, 1), lead_days=0)
    found = schedule.pending(rhythm, date(2027, 3, 1), set(), date(2027, 6, 8))
    assert len(found) == 100
    assert found[0] == date(2027, 3, 1)
    assert found[-1] == date(2027, 6, 8)


def test_pending_never_goes_before_the_counting_day_nor_past_the_end():
    rhythm = monthly(date(2027, 1, 31), lead_days=0, ends_on=date(2027, 4, 30))
    assert schedule.pending(rhythm, date(2027, 3, 1), set(), date(2027, 12, 31)) == [
        date(2027, 3, 31),
        date(2027, 4, 30),
    ]


def test_an_end_on_the_first_due_date_gives_a_single_request():
    rhythm = monthly(date(2027, 1, 31), lead_days=0, ends_on=date(2027, 1, 31))
    assert schedule.pending(rhythm, date(2027, 1, 1), set(), date(2030, 1, 1)) == [
        date(2027, 1, 31)
    ]
    assert schedule.next_due(rhythm, date(2027, 1, 1), {date(2027, 1, 31)}) is None


def test_next_due_and_upcoming_skip_the_served_dates():
    rhythm = monthly(date(2027, 1, 31))
    served = {date(2027, 1, 31), date(2027, 2, 28)}
    assert schedule.next_due(rhythm, date(2027, 1, 1), served) == date(2027, 3, 31)
    assert schedule.upcoming(rhythm, date(2027, 1, 1), served) == [
        Next(date(2027, 3, 31), date(2027, 3, 1)),
        Next(date(2027, 4, 30), date(2027, 3, 31)),
        Next(date(2027, 5, 31), date(2027, 5, 1)),
    ]


def test_upcoming_stops_at_the_end():
    rhythm = monthly(date(2027, 1, 31), ends_on=date(2027, 2, 28))
    assert [step.due for step in schedule.upcoming(rhythm, date(2027, 1, 1), set())] == [
        date(2027, 1, 31),
        date(2027, 2, 28),
    ]


def test_a_served_date_of_an_older_series_does_not_hide_earlier_dates():
    """Revue technique R14 : une demande de l'ancienne série datée dans la nouvelle ne fait pas
    sauter les échéances plus anciennes de la nouvelle série."""
    rhythm = Rhythm(every=1, unit=Unit.WEEK, first_due=date(2027, 3, 1), lead_days=0)
    served_old = {date(2027, 3, 29)}  # échéance de l'ancien rythme, déjà servie
    found = schedule.pending(rhythm, date(2027, 3, 1), served_old, date(2027, 4, 5))
    assert found == [
        date(2027, 3, 1),
        date(2027, 3, 8),
        date(2027, 3, 15),
        date(2027, 3, 22),
        date(2027, 4, 5),
    ]


@pytest.mark.parametrize(
    ("every", "unit", "text"),
    [
        (1, Unit.DAY, "Tous les jours"),
        (2, Unit.DAY, "Tous les 2 jours"),
        (1, Unit.WEEK, "Toutes les semaines"),
        (2, Unit.WEEK, "Toutes les 2 semaines"),
        (1, Unit.MONTH, "Tous les mois"),
        (6, Unit.MONTH, "Tous les 6 mois"),
        (1, Unit.YEAR, "Tous les ans"),
        (3, Unit.YEAR, "Tous les 3 ans"),
    ],
)
def test_describe(every, unit, text):
    assert schedule.describe(every, unit) == text


def test_the_highest_rank_ends_the_series():
    rhythm = Rhythm(every=1, unit=Unit.DAY, first_due=date(2027, 1, 1))
    assert schedule.due(rhythm, schedule.MAX_RANK) is not None
    assert schedule.due(rhythm, schedule.MAX_RANK + 1) is None


@pytest.mark.parametrize(
    ("every", "unit", "last_rank"),
    [(999, Unit.YEAR, 7), (999, Unit.MONTH, 95), (999, Unit.WEEK, 416), (999, Unit.DAY, 2914)],
)
def test_a_due_date_past_the_last_possible_date_ends_the_series(every, unit, last_rank):
    """Revue technique (constat Qualité n°7) : jamais ``OverflowError`` au-delà du 31.12.9999."""
    rhythm = Rhythm(every=every, unit=unit, first_due=date(2027, 1, 1), lead_days=365)
    assert schedule.due(rhythm, last_rank) is not None
    assert schedule.due(rhythm, last_rank + 1) is None
    assert schedule.creation_day(rhythm, last_rank + 1) is None
    last = schedule.due(rhythm, last_rank)
    assert schedule.first_rank(rhythm, last) == last_rank
    assert schedule.first_rank(rhythm, last + timedelta(days=1)) is None
    assert schedule.add_months(date(9999, 12, 31), 1) is None
    served = {schedule.due(rhythm, k) for k in range(last_rank + 1)}
    assert schedule.next_due(rhythm, date(2027, 1, 1), served) is None
    assert schedule.pending(rhythm, date(2027, 1, 1), served, date(9999, 12, 31)) == []
