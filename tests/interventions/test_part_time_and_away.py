"""Temps partiel et congé au planning : ce que la recette a demandé (D-831).

Une demi-journée non travaillée se voit hachurée dans la semaine, un travail posé ce jour-là est
signalé, « Journée » prend aussi un matin sans heure, et l'intervenant en congé le lit en tête de
son accueil. Données fictives.
"""

from datetime import UTC, date, datetime, time

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import WorkingDay
from apps.interventions import agenda, planning
from apps.interventions.availability import NOT_WORKING
from apps.interventions.models import Absence
from apps.staff.models import HALF_DAY_FIELDS, WorkSchedule
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def company_hours(db):
    for weekday in range(7):
        open_day = weekday < 5
        WorkingDay.objects.update_or_create(
            weekday=weekday,
            defaults={
                "morning_start": time(7, 30) if open_day else None,
                "morning_end": time(12) if open_day else None,
                "afternoon_start": time(13) if open_day else None,
                "afternoon_end": time(16, 30) if open_day else None,
            },
        )


@pytest.fixture
def off_mondays(company_hours, direction, technicien):
    """Ne travaille pas le lundi, ni le mardi après-midi."""
    off = {"monday_morning", "monday_afternoon", "tuesday_afternoon"}
    return WorkSchedule.objects.create(
        employee=technicien,
        valid_from=MONDAY,
        created_by=direction,
        **{name: name not in off for name in HALF_DAY_FIELDS},
    )


def test_a_whole_day_and_a_morning_clash(bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY, "journee")
    factories.planned(bureau, [technicien], MONDAY, "matin")
    view = agenda.day(MONDAY, today=MONDAY)
    assert [visit.clashes for visit in view.visits] == [frozenset({technicien.pk})] * 2


def test_a_work_on_a_day_off_is_said_first(bureau, technicien, off_mondays):
    factories.planned(bureau, [technicien], MONDAY, "matin")
    lines = agenda.worker_lines(MONDAY)[technicien.pk]
    assert lines[0].text == NOT_WORKING
    assert len(lines) > 1


def test_the_week_hatches_the_half_days_off(login_client, bureau, technicien, off_mondays):
    row = next(
        row
        for row in planning.office_week(MONDAY, today=MONDAY).rows
        if row.worker.pk == technicien.pk
    )
    assert row.off_halves == (1, 2, 4)
    assert row.off_days == "lundi, mardi après-midi"
    page = login_client(bureau).get(reverse("planning:week") + "?semaine=2026-12-14")
    assert "Ne travaille pas : lundi, mardi après-midi" in page.content.decode()


@pytest.mark.parametrize(
    ("period", "reason", "words"),
    [
        ("journee", "conge", "Vous êtes en congé aujourd'hui"),
        ("matin", "formation", "Vous êtes en formation ce matin"),
        ("apres_midi", "autre", "Votre absence est notée cet après-midi"),
    ],
)
def test_the_worker_reads_their_own_leave_first(
    login_client, direction, technicien, technicien_b, period, reason, words
):
    Absence.objects.create(
        worker=technicien,
        start_date=MONDAY,
        end_date=MONDAY,
        period=period,
        reason=reason,
        created_by=direction,
    )
    assert planning.worker_lists(technicien, today=MONDAY).away_today == words
    shown = words.replace("'", "&#x27;")
    assert shown in login_client(technicien).get(reverse("home")).content.decode()
    assert "away-today" not in login_client(technicien_b).get(reverse("home")).content.decode()
