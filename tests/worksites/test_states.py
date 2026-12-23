"""Règles pures des chantiers (data-model.md, tableaux d'état) : sans base de données."""

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from apps.worksites import states

TODAY = date(2026, 12, 21)


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"cancelled": True, "steps_total": 2, "steps_done": 2}, states.CANCELLED),
        ({"cancelled": True, "invoiced": False}, states.CANCELLED),
        ({"steps_total": 2, "steps_done": 2}, states.FINISHED),
        ({"steps_total": 2, "steps_done": 2, "invoiced": True}, states.INVOICED),
        ({"steps_total": 3, "steps_done": 1}, states.RUNNING),
        ({"steps_total": 3, "first_day": TODAY}, states.RUNNING),
        ({"steps_total": 3, "first_day": TODAY - timedelta(days=10)}, states.RUNNING),
        ({"steps_total": 3, "first_day": TODAY + timedelta(days=1)}, states.PREPARATION),
        ({}, states.PREPARATION),
    ],
)
def test_worksite_state(kwargs, expected):
    values = {
        "cancelled": False,
        "invoiced": False,
        "steps_total": 0,
        "steps_done": 0,
        "first_day": None,
        "today": TODAY,
    } | kwargs
    assert states.worksite_state(**values) == expected


@pytest.mark.parametrize(
    ("done", "start", "end", "expected"),
    [
        (True, -5, -2, states.DONE),
        (True, 2, 4, states.DONE),
        (False, -5, -1, states.LATE),  # dès le lendemain de la fin (D-223)
        (False, -5, 0, states.CURRENT),  # le dernier jour n'est pas encore un retard
        (False, 0, 3, states.CURRENT),
        (False, 1, 3, states.TODO),
    ],
)
def test_step_state(done, start, end, expected):
    state = states.step_state(
        done=done,
        start_date=TODAY + timedelta(days=start),
        end_date=TODAY + timedelta(days=end),
        today=TODAY,
    )
    assert state == expected
    # Un chantier annulé n'a plus d'étape en cours ni en retard (R35-5).
    kept = states.step_state(
        done=done,
        start_date=TODAY + timedelta(days=start),
        end_date=TODAY + timedelta(days=end),
        today=TODAY,
        cancelled=True,
    )
    assert kept == (states.DONE if done else states.CANCELLED)


@pytest.mark.parametrize(
    ("done", "total", "expected"), [(0, 0, 0), (0, 3, 0), (1, 3, 33), (2, 3, 66), (3, 3, 100)]
)
def test_progress_is_an_integer_rounded_down(done, total, expected):
    assert states.progress(done, total) == expected


def test_dates_text():
    assert states.dates_text(None, None) == "Dates à fixer"
    assert states.dates_text(TODAY, TODAY) == "Le 21.12.2026"
    assert states.dates_text(TODAY, date(2027, 1, 8)) == "Du 21.12.2026 au 08.01.2027"
    assert states.step_dates(TODAY, TODAY) == "Le 21.12.2026"
    assert states.step_dates(TODAY, date(2026, 12, 23)) == "Du 21.12.2026 au 23.12.2026"
    assert states.step_dates(TODAY, date(2027, 1, 8)) == "Du 21.12.2026 au 08.01.2027"


def _step(pk, start, end, done=False, removed=False):
    return SimpleNamespace(
        pk=pk,
        start_date=TODAY + timedelta(days=start),
        end_date=TODAY + timedelta(days=end),
        done_at=TODAY if done else None,
        removed_at=TODAY if removed else None,
    )


def test_segments_and_positions_follow_the_dates():
    steps = [
        _step(3, 2, 5),
        _step(1, -9, -6, done=True),
        _step(2, -5, -1),
        _step(4, -1, 1, removed=True),
    ]
    assert states.segments(steps, TODAY) == (states.DONE, states.LATE, states.TODO)
    assert states.positions(steps) == {1: (1, 3), 2: (2, 3), 3: (3, 3)}


def test_summary_marks_late_only_a_running_worksite():
    row = SimpleNamespace(
        cancelled_at=None,
        invoice_reference="",
        steps_total=2,
        steps_done=1,
        steps_late=1,
        first_day=TODAY - timedelta(days=5),
        last_day=TODAY + timedelta(days=5),
        next_end=TODAY - timedelta(days=1),
    )
    summary = states.summary(row, TODAY)
    assert (summary.state, summary.late, summary.progress) == (states.RUNNING, True, 50)
    cancelled = SimpleNamespace(**{**vars(row), "cancelled_at": TODAY})
    assert states.summary(cancelled, TODAY).late is False


def test_field_labels_never_say_invoiced():
    assert states.FIELD_LABELS[states.INVOICED] == "Terminé"
    assert "Facturé" not in states.FIELD_LABELS.values()
    assert "annules" not in states.FIELD_FILTERS
