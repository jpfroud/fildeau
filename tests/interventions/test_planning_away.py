"""Absences à la semaine et au tableau de bord (rang 13 du plan des manques, D-481).

Une barre grise en pointillé « Congé » ou « Absent » sur les demi-journées de l'absence, comme
au mois et au jour : jamais le motif (FR-012, D-462), aucun lien. Elle ne s'allonge pas pour son
libellé et aucune autre barre ne passe dessus. Données fictives seulement.
"""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import planning
from apps.interventions.models import Absence
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
TUESDAY, WEDNESDAY, THURSDAY, FRIDAY = (MONDAY + timedelta(days=n) for n in range(1, 5))
AWAY_BAR = re.compile(r'<li class="bar away-bar[^"]*"[^>]*>.*?</li>', re.DOTALL)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    # 9 h à Zurich, un lundi.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


def _absence(worker, actor, start, end=None, *, period="journee", reason="conge", **extra):
    return Absence.objects.create(
        worker=worker,
        start_date=start,
        end_date=end or start,
        period=period,
        reason=reason,
        created_by=actor,
        **extra,
    )


def _away(monday, worker):
    week = planning.office_week(monday, today=MONDAY)
    assert week.shown[:5] == [monday + timedelta(days=n) for n in range(5)]
    [row] = [row for row in week.rows if row.worker.pk == worker.pk]
    return [(bar.label, bar.start, bar.span, bar.before, bar.after) for bar in row.bars if bar.away]


def test_a_leave_and_the_other_absences_sit_on_their_half_days(direction, technicien):
    _absence(technicien, direction, MONDAY, TUESDAY)
    _absence(technicien, direction, WEDNESDAY, period="matin", reason="formation")
    _absence(technicien, direction, THURSDAY, period="apres_midi", reason="autre")
    assert _away(MONDAY, technicien) == [
        ("Congé", 1, 4, False, False),
        ("Absent", 5, 1, False, False),
        ("Absent", 8, 1, False, False),
    ]


def test_an_absence_across_the_weekend_touches_both_edges(direction, technicien):
    _absence(technicien, direction, FRIDAY, MONDAY + timedelta(days=7))
    assert _away(MONDAY, technicien) == [("Congé", 9, 2, False, True)]
    assert _away(MONDAY + timedelta(days=7), technicien) == [("Congé", 1, 2, True, False)]


def test_an_absence_never_stretches_and_no_bar_runs_over_it(bureau, direction, technicien):
    factories.planned(bureau, [technicien], MONDAY, "matin")
    _absence(technicien, direction, MONDAY, period="apres_midi", reason="formation")
    week = planning.office_week(MONDAY, today=MONDAY)
    [row] = [row for row in week.rows if row.worker.pk == technicien.pk]
    work, away = sorted(row.bars, key=lambda bar: bar.start)
    # Sans l'absence, « Dépannage – rue » s'allongerait sur l'après-midi.
    assert (work.start, work.span, work.away) == (1, 1, None)
    assert (away.start, away.span, away.label) == (2, 1, "Absent")


def test_a_removed_absence_is_not_shown(direction, technicien):
    _absence(technicien, direction, MONDAY, removed_at=timezone.now(), removed_by=direction)
    assert _away(MONDAY, technicien) == []


@pytest.mark.parametrize("where", ["week", "dashboard"])
def test_the_week_and_the_dashboard_show_absences_without_their_reason(
    login_client, bureau, direction, technicien, where
):
    _absence(technicien, direction, MONDAY, TUESDAY)
    _absence(technicien, direction, WEDNESDAY, period="matin", reason="formation")
    office = login_client(bureau)
    if where == "week":
        response = office.get(reverse("planning:week"), {"semaine": MONDAY.isoformat()})
    else:
        response = office.get("/")
    bars = AWAY_BAR.findall(response.content.decode())
    assert len(bars) == 2, bars
    leave, other = bars
    # Sous 1024 px, ses jours entiers (recette R24-8, D-634).
    assert 'class="bar away-bar at-1 span-4 dat-1 dsp-4"' in leave
    assert '<span class="bar-place">Congé</span>' in leave
    assert "du lundi 14.12 au mardi 15.12, journée" in leave
    assert 'class="bar away-bar at-5 span-1 dat-5 dsp-2"' in other
    assert '<span class="bar-place">Absent</span>' in other and "mercredi 16.12, matin" in other
    for bar in bars:
        assert "<a " not in bar and "ormation" not in bar and "utre" not in bar
