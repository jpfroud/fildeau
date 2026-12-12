"""Semaine du planning et fuseau Europe/Zurich (FR-032, US3-1 à US3-3, D-034, T116)."""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.utils import timezone

from apps.interventions import planning, services
from apps.interventions.models import Intervention
from apps.interventions.planning import Appointment
from tests import factories

MONDAY = date(2026, 12, 14)
NEXT_MONDAY = date(2026, 12, 21)


def test_week_starts_on_monday():
    assert planning.monday_of(date(2026, 12, 20)) == MONDAY  # dimanche
    assert planning.monday_of(MONDAY) == MONDAY
    assert planning.monday_of(date(2026, 12, 17)) == MONDAY


def test_today_is_the_date_in_zurich_not_in_utc(monkeypatch):
    # Dimanche 13.12.2026 à 23 h 30 UTC = lundi 14.12.2026 à 0 h 30 à Zurich.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 13, 23, 30, tzinfo=UTC))
    assert planning.today() == MONDAY
    assert planning.week_from(None, today=planning.today()) == MONDAY


@pytest.mark.parametrize(
    ("value", "monday"),
    [
        ("2026-12-16", MONDAY),
        ("2026-12-21", NEXT_MONDAY),
        ("", MONDAY),
        (None, MONDAY),
        ("pas-une-date", MONDAY),
        ("2026-02-30", MONDAY),
        ("0001-01-01", MONDAY),
        ("9999-12-31", MONDAY),
    ],
)
def test_week_parameter(value, monday):
    assert planning.week_from(value, today=date(2026, 12, 17)) == monday


pytestmark_db = pytest.mark.django_db


@pytestmark_db
def test_office_week_has_one_row_per_active_field_worker(
    bureau, technicien, technicien_b, make_user
):
    make_user("bureau.seul", role="bureau")
    make_user("ancien.tech", role="technicien", is_active=False, last_name="Ancien")
    week = planning.office_week(MONDAY, today=date(2026, 12, 17))
    # Triés par nom : Lavabo, puis Terrain.
    assert [row.worker for row in week.rows] == [technicien_b, technicien]
    assert week.days == [MONDAY + timedelta(days=n) for n in range(7)]
    assert (week.previous, week.next) == (date(2026, 12, 7), NEXT_MONDAY)
    assert week.today == date(2026, 12, 17)
    assert not week.has_entries


@pytestmark_db
def test_an_intervention_with_two_workers_is_on_both_rows(bureau, technicien, technicien_b):
    shared = factories.planned(bureau, [technicien, technicien_b], date(2026, 12, 15), "apres_midi")
    week = planning.office_week(MONDAY)
    assert week.has_entries
    for row in week.rows:
        assert [[entry.intervention for entry in cell] for cell in row.cells] == [
            [],
            [shared],
            [],
            [],
            [],
            [],
            [],
        ]
        assert row.cells[1][0].when == "après-midi"


@pytestmark_db
def test_several_days_appear_each_day_of_each_week(bureau, technicien):
    factories.planned(bureau, [technicien], date(2026, 12, 19), "journee", end=date(2026, 12, 22))
    first = planning.office_week(MONDAY).rows[0]
    second = planning.office_week(NEXT_MONDAY).rows[0]
    assert [bool(cell) for cell in first.cells] == [False] * 5 + [True, True]
    assert [bool(cell) for cell in second.cells] == [True, True] + [False] * 5


@pytestmark_db
def test_entries_of_a_day_are_in_time_order(bureau, technicien):
    afternoon = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(14), end_time=time(15)
    )
    morning = factories.planned(bureau, [technicien], MONDAY, "matin")
    early = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(7), end_time=time(8)
    )
    cell = planning.office_week(MONDAY).rows[0].cells[0]
    assert [entry.intervention for entry in cell] == [morning, early, afternoon]
    assert [entry.when for entry in cell] == ["matin", "07:00–08:00", "14:00–15:00"]


@pytestmark_db
def test_deactivated_worker_keeps_a_row_while_assigned(bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY)
    technicien.is_active = False
    technicien.save()
    rows = planning.office_week(MONDAY).rows
    assert [row.worker for row in rows] == [technicien]
    assert planning.office_week(NEXT_MONDAY).rows == []


@pytestmark_db
def test_to_plan_and_cancelled_interventions_are_not_in_the_planning(bureau, technicien):
    partial = factories.intervention(bureau)
    services.plan_intervention(
        partial,
        appointment=Appointment(MONDAY, MONDAY, "matin"),
        workers=[],
        version=partial.version,
        actor=bureau,
    )
    cancelled = factories.planned(bureau, [technicien], MONDAY)
    Intervention.objects.filter(pk=cancelled.pk).update(status="annulee")
    [row] = planning.office_week(MONDAY).rows
    assert all(not cell for cell in row.cells)


@pytestmark_db
def test_worker_week_lists_only_their_planned_interventions(bureau, technicien, technicien_b):
    mine = factories.planned(bureau, [technicien], date(2026, 12, 15), "matin")
    factories.planned(bureau, [technicien_b], date(2026, 12, 15), "matin")
    without_date = factories.intervention(bureau)
    services.plan_intervention(
        without_date,
        appointment=Appointment(),
        workers=[technicien],
        version=without_date.version,
        actor=bureau,
    )
    week = planning.worker_week(technicien, MONDAY)
    assert [(day.day, [e.intervention for e in day.entries]) for day in week.days] == [
        (date(2026, 12, 15), [mine])
    ]
    assert (week.previous, week.next) == (date(2026, 12, 7), NEXT_MONDAY)


@pytestmark_db
def test_summary_counts_by_status(bureau, technicien):
    today = MONDAY
    factories.intervention(bureau)  # à planifier
    factories.intervention(bureau, priority="urgent")  # à planifier, urgente
    planned_today = factories.planned(bureau, [technicien], today, priority="urgent")
    factories.planned(bureau, [technicien], NEXT_MONDAY)  # pas aujourd'hui
    for status in ("a_poursuivre", "terminee", "annulee"):
        other = factories.intervention(bureau, priority="urgent")
        Intervention.objects.filter(pk=other.pk).update(status=status)
    assert planned_today.status == "planifiee"
    assert planning.summary(today=today) == {
        "a_planifier": 2,
        "urgentes": 3,  # à planifier, planifiée et à poursuivre ; ni terminée ni annulée
        "aujourdhui": 1,
        "a_reprogrammer": 1,
        "a_facturer": 1,
    }
