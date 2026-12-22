"""Dernier jour qui compte d'une étape (recette du 22.12.2026, R37-2, D-672) : le plus tôt de sa
fin prévue et du jour, à l'heure suisse, où elle a été terminée ; jamais avant son début.

Une seule règle, en deux écritures : ``Step.last_day`` et ``step_last_day`` en base. Les heures d'un
chantier (``apps/timesheets/sites.py``) et les chantiers proposés aux heures supplémentaires la
lisent. Données fictives.
"""

from datetime import date, datetime, time, timedelta

import pytest
from django.utils import timezone

from apps.worksites import services
from apps.worksites.models import Step
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY, FRIDAY = date(2026, 1, 5), date(2026, 1, 9)


def _swiss(day: date, hour: int, minute: int = 0) -> datetime:
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


@pytest.fixture
def step(bureau):
    return make.step(make.worksite(bureau), bureau, start=MONDAY, end=FRIDAY)


@pytest.mark.parametrize(
    ("done", "last"),
    [
        (None, FRIDAY),
        (_swiss(MONDAY, 7, 37), MONDAY),
        # Le jour suisse : 0 h 30 le jeudi est encore 23 h 30 le mercredi en heure universelle.
        (_swiss(MONDAY + timedelta(days=3), 0, 30), MONDAY + timedelta(days=3)),
        (_swiss(MONDAY + timedelta(days=2), 23, 59), MONDAY + timedelta(days=2)),
        (_swiss(FRIDAY + timedelta(days=4), 9), FRIDAY),
        (_swiss(MONDAY - timedelta(days=6), 9), MONDAY),
    ],
)
def test_the_last_day_of_a_step(step, bureau, done, last):
    Step.objects.filter(pk=step.pk).update(done_at=done, done_by=bureau if done else None)
    step.refresh_from_db()
    assert step.last_day == last
    # En base, la même règle : elle occupe son dernier jour, et plus le lendemain.
    occupying = Step.objects.occupying
    assert occupying(last, last).get() == step
    assert not occupying(last + timedelta(days=1), last + timedelta(days=30)).exists()
    assert occupying(MONDAY - timedelta(days=9), MONDAY).get() == step
    assert not occupying(MONDAY - timedelta(days=9), MONDAY - timedelta(days=1)).exists()


def test_a_reopened_step_takes_its_dates_back(step, bureau, monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: _swiss(MONDAY, 8))
    make.finish(step, bureau)
    step.refresh_from_db()
    assert step.last_day == MONDAY
    services.reopen_step(step, actor=bureau)
    step.refresh_from_db()
    assert step.last_day == FRIDAY
