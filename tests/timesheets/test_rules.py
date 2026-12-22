"""Règles pures de la journée comptée (lot F6, T010 ; D-260, research.md R2, critère SC-001).

Aucune base de données : les horaires, demi-journées, absences, saisies et heures notées d'un
jour sont donnés tels quels. Horaires de la semaine fictive : 07:30–12:00 et 13:00–16:30.
"""

from datetime import date, timedelta

import pytest

from apps.interventions.appointments import AppointmentSlot
from apps.interventions.availability import DayHours
from apps.interventions.schedules import HalfDays
from apps.timesheets import rules
from apps.timesheets.rules import DayFacts, Entry, Item


def m(text: str) -> int:
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)


HOURS = DayHours((m("07:30"), m("12:00")), (m("13:00"), m("16:30")))
MONDAY = date(2026, 12, 14)


def entry(start, end, number="2026-0001"):
    return Entry(minutes=m(end) - m(start), start=m(start), end=m(end), number=number)


def duration(minutes, *, outside=False, number="2026-0001"):
    return Entry(minutes=minutes, outside=outside, number=number)


def count(**facts):
    facts.setdefault("day", MONDAY)
    facts.setdefault("hours", HOURS)
    return rules.count_day(DayFacts(**facts))


# Journée de base -----------------------------------------------------------------------------


def test_a_plain_day_counts_its_two_ranges_without_the_pause():
    day = count()
    assert (day.kind, day.label) == (rules.WORK, "Travail")
    assert (day.base, day.inside, day.outside, day.total, day.extra) == (480, 0, 0, 480, 0)


@pytest.mark.parametrize(
    ("morning", "afternoon", "base"),
    [(True, True, 480), (True, False, 270), (False, True, 210)],
)
def test_the_base_follows_the_worked_half_days(morning, afternoon, base):
    assert count(half_days=HalfDays(morning, afternoon)).base == base


def test_no_worked_half_day_is_a_day_off():
    day = count(half_days=HalfDays(False, False))
    assert (day.kind, day.label, day.base) == (rules.OFF, "Non travaillé", 0)


def test_a_half_day_where_the_company_has_no_range_does_not_count():
    """Samedi matin seul à l'entreprise, la personne ne travaille que l'après-midi."""
    saturday = DayHours((m("08:00"), m("12:00")), None)
    day = count(hours=saturday, half_days=HalfDays(False, True))
    assert (day.kind, day.base) == (rules.OFF, 0)


def test_a_closed_weekday_is_not_worked():
    day = count(hours=DayHours())
    assert (day.kind, day.label, day.base) == (rules.OFF, "Non travaillé", 0)


# Heures saisies avec leurs heures --------------------------------------------------------------


def test_an_emergency_during_the_ranges_is_not_counted_twice():
    day = count(entries=(entry("10:00", "11:30"),))
    assert (day.base, day.inside, day.outside, day.total) == (480, 90, 0, 480)


def test_an_emergency_at_night_is_added():
    day = count(entries=(entry("20:00", "23:00"),))
    assert (day.base, day.inside, day.outside, day.total, day.extra) == (480, 0, 180, 660, 180)


def test_the_pause_between_two_worked_ranges_never_counts():
    day = count(entries=(entry("11:30", "13:30"),))
    assert (day.inside, day.outside, day.total) == (60, 0, 480)


def test_the_pause_counts_when_only_one_range_is_worked():
    """Absente le matin, elle intervient à 12:30 : ses minutes réelles comptent."""
    day = count(
        absence=AppointmentSlot.MATIN, absence_label="Congé", entries=(entry("12:30", "13:30"),)
    )
    assert (day.base, day.inside, day.outside, day.total) == (210, 30, 30, 240)
    assert day.label == "Travail · absence le matin"


def test_hours_before_the_morning_range_are_split():
    day = count(entries=(entry("06:00", "08:00"),))
    assert (day.inside, day.outside, day.total) == (30, 90, 570)


def test_overlapping_entries_never_count_a_minute_twice():
    day = count(entries=(entry("20:00", "22:00"), entry("21:00", "23:00", "2026-0002")))
    assert (day.outside, day.total) == (180, 660)


# Durées sans heures ----------------------------------------------------------------------------


def test_an_unmarked_duration_is_inside_the_ranges():
    day = count(entries=(duration(90),))
    assert (day.inside, day.outside, day.total) == (90, 0, 480)


def test_a_marked_duration_is_added():
    day = count(entries=(duration(90, outside=True),))
    assert (day.inside, day.outside, day.total) == (0, 90, 570)
    assert day.items == (Item("2026-0001", "1 h 30 (en dehors des heures)"),)


def test_a_duration_on_a_day_without_base_counts_whole():
    day = count(holiday="Noël", entries=(duration(90),))
    assert (day.kind, day.base, day.outside, day.total) == (rules.HOLIDAY, 0, 90, 90)


# 16 heures, heures notées, « en plus » ---------------------------------------------------------


def test_at_most_sixteen_hours_are_counted_and_the_surplus_is_shown():
    day = count(entries=(entry("16:30", "23:59"), duration(200, outside=True)))
    assert day.outside == 449 + 200
    assert (day.total, day.surplus, day.extra) == (960, 480 + 649 - 960, 480)


# Horaires d'une faute de frappe, enregistrés avant qu'ils soient refusés (recette R57-2).
ABSURD = DayHours((0, m("12:00")), (m("13:00"), m("23:59")))


@pytest.mark.parametrize(
    ("facts", "surplus"),
    [
        ({}, 1379 - 960),
        ({"entries": (duration(60, outside=True),)}, 1379 + 60 - 960),
        ({"overtime": 90}, 1379 + 90 - 960),
        ({"entries": (entry("09:00", "11:00"),)}, 1379 - 960),
    ],
)
def test_a_base_above_sixteen_hours_never_makes_negative_overtime(facts, surplus):
    """Recette R57-2 (D-714) : 23 h d'horaires et 16 h comptées donnaient « -7 h »."""
    day = count(hours=ABSURD, **facts)
    assert (day.base, day.total, day.extra, day.surplus) == (960, 960, 0, surplus)


def test_a_week_validated_with_such_a_base_reads_back_without_negative_overtime():
    """Le relevé gardé n'est pas réécrit : il se lit avec la même limite, sans écart inventé."""
    day = count(hours=ABSURD)
    (saved, *_) = rules.snapshot([day] * 7, hours_set=True, holidays_known=True)["days"]
    before = saved | {"base": 1379}  # écrit par la version d'avant
    assert rules.from_snapshot(before) == day
    assert rules.from_snapshot(before).extra == 0


def test_noted_overtime_counts_in_the_day_and_in_extra():
    day = count(overtime=90, overtime_items=(Item("", "Heures supplémentaires 1 h 30"),))
    assert (day.overtime, day.total, day.extra) == (90, 570, 90)
    assert day.items == (Item("", "Heures supplémentaires 1 h 30"),)


# Aujourd'hui jusqu'à l'instant -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("now", "base"),
    [("07:00", 0), ("10:00", 150), ("12:30", 270), ("14:00", 330), ("18:00", 480)],
)
def test_today_the_ranges_stop_at_the_instant(now, base):
    assert count(now=m(now)).base == base


def test_today_entered_hours_count_whole_and_later_ranges_are_not_added_twice():
    day = count(now=m("10:00"), entries=(entry("06:00", "07:00"), entry("14:00", "15:00")))
    assert (day.base, day.inside, day.outside, day.total) == (150, 60, 60, 210)


# Type du jour, et son ordre --------------------------------------------------------------------


def test_the_kind_of_the_day_follows_its_order():
    everything = {
        "before_start": True,
        "holiday": "Noël",
        "closure": "Fermeture d'hiver",
        "half_days": HalfDays(False, False),
        "absence": AppointmentSlot.JOURNEE,
        "absence_label": "Congé",
    }
    expected = [
        (rules.BEFORE_START, "Avant l'entrée"),
        (rules.HOLIDAY, "Férié · Noël"),
        (rules.CLOSURE, "Fermé · Fermeture d'hiver"),
        (rules.OFF, "Non travaillé"),
        (rules.ABSENCE, "Congé"),
        (rules.WORK, "Travail"),
    ]
    keys = ["before_start", "holiday", "closure", "half_days", "absence"]
    for index, wanted in enumerate(expected):
        facts = {key: everything[key] for key in keys[index:]}
        if "absence" in facts:
            facts["absence_label"] = "Congé"
        day = count(**facts)
        assert (day.kind, day.label) == wanted
        assert day.base == (480 if wanted[0] == rules.WORK else 0)


@pytest.mark.parametrize(
    ("absence", "label", "base"),
    [
        (AppointmentSlot.MATIN, "Travail · absence le matin", 210),
        (AppointmentSlot.APRES_MIDI, "Travail · absence l'après-midi", 270),
    ],
)
def test_a_half_day_absence_leaves_one_range(absence, label, base):
    day = count(absence=absence, absence_label="Formation")
    assert (day.kind, day.label, day.base) == (rules.WORK, label, base)


def test_an_absence_over_the_only_worked_half_day_is_an_absence():
    day = count(
        half_days=HalfDays(True, False), absence=AppointmentSlot.MATIN, absence_label="Absence"
    )
    assert (day.kind, day.label, day.base) == (rules.ABSENCE, "Absence", 0)


def test_before_the_start_nothing_is_based_but_entries_count():
    day = count(before_start=True, entries=(entry("10:00", "11:00"),))
    assert (day.kind, day.base, day.outside, day.total) == (rules.BEFORE_START, 0, 60, 60)


def test_a_coming_day_counts_nothing():
    day = count(future=True)
    assert (day.kind, day.base, day.total) == (rules.WORK, 0, 0)


def test_an_untracked_account_has_no_base_but_keeps_its_entries():
    day = count(tracked=False, entries=(entry("10:00", "11:00"),))
    assert (day.base, day.outside, day.total) == (0, 60, 60)


def test_without_company_hours_only_entries_and_overtime_count():
    day = count(hours=None, entries=(entry("10:00", "11:00"), duration(30)), overtime=60)
    assert (day.kind, day.base, day.outside, day.total) == (rules.WORK, 0, 90, 150)


def test_daylight_saving_days_follow_the_displayed_hours():
    for day in (date(2026, 3, 29), date(2026, 10, 25)):
        assert count(day=day).base == 480


# Semaine du critère SC-001 --------------------------------------------------------------------


def test_the_fictitious_week_gives_exactly_the_expected_totals():
    week = [
        count(day=MONDAY),
        count(day=date(2026, 12, 15), entries=(entry("10:00", "11:30"),)),
        count(day=date(2026, 12, 16), entries=(entry("20:00", "23:00"),)),
        count(day=date(2026, 12, 17), absence=AppointmentSlot.JOURNEE, absence_label="Congé"),
        count(day=date(2026, 12, 18), holiday="Fête fictive"),
    ]
    assert [day.total for day in week] == [480, 480, 660, 0, 0]
    totals = rules.totals(week)
    assert (totals.base, totals.outside, totals.total, totals.extra) == (1440, 180, 1620, 180)
    assert rules.hours_text(totals.total) == "27 h" and rules.hours_text(totals.extra) == "3 h"


# Relevé -----------------------------------------------------------------------------------------


def test_the_snapshot_keeps_each_day_and_reads_it_back():
    week = [
        count(day=MONDAY + timedelta(days=offset), entries=(entry("20:00", "21:30"),))
        for offset in range(7)
    ]
    saved = rules.snapshot(week, hours_set=True, holidays_known=True)
    assert saved["version"] == 1 and len(saved["days"]) == 7
    assert saved["totals"]["total"] == sum(day.total for day in week)
    assert [rules.from_snapshot(item) for item in saved["days"]] == week


@pytest.mark.parametrize(
    ("minutes", "text"), [(0, "0 h"), (45, "45 min"), (480, "8 h"), (150, "2 h 30")]
)
def test_hours_text(minutes, text):
    assert rules.hours_text(minutes) == text
