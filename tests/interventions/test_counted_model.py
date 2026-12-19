"""Durée comptée et marque d'une durée en base (lot F6, T007 ; D-262, D-260, data-model.md).

Les contraintes refusent une valeur interdite même si un service se trompe : ces tests
écrivent directement par l'ORM.
"""

from datetime import date, time

import pytest
from django.db import IntegrityError, transaction

from apps.interventions.models import Intervention, TimeEntry
from tests import factories

pytestmark = pytest.mark.django_db

DAY = date(2026, 12, 14)


@pytest.mark.parametrize("minutes", [None, 5, 150, 5995])
def test_the_counted_duration_is_empty_or_five_minutes_steps(bureau, minutes):
    job = factories.intervention(bureau)
    Intervention.objects.filter(pk=job.pk).update(counted_minutes=minutes)
    job.refresh_from_db()
    assert job.counted_minutes == minutes


@pytest.mark.parametrize("minutes", [0, 4, 7, 152, 6000])
def test_the_counted_duration_refuses_other_values(bureau, minutes):
    job = factories.intervention(bureau)
    with pytest.raises(IntegrityError), transaction.atomic():
        Intervention.objects.filter(pk=job.pk).update(counted_minutes=minutes)


def _entry(job, worker, **fields):
    return TimeEntry.objects.create(
        intervention=job, worker=worker, day=DAY, entered_by=worker, **fields
    )


def test_entries_are_unmarked_by_default(bureau, technicien):
    entry = _entry(factories.intervention(bureau), technicien, duration_minutes=90)
    entry.refresh_from_db()
    assert entry.outside_hours is False


def test_the_mark_goes_with_a_duration_only(bureau, technicien):
    job = factories.intervention(bureau)
    marked = _entry(job, technicien, duration_minutes=90, outside_hours=True)
    assert marked.outside_hours
    with pytest.raises(IntegrityError), transaction.atomic():
        _entry(job, technicien, start_time=time(20, 0), end_time=time(22, 0), outside_hours=True)


def test_the_label_says_a_marked_duration_is_outside_the_hours(bureau, technicien):
    job = factories.intervention(bureau)
    plain = _entry(job, technicien, duration_minutes=90)
    marked = _entry(job, technicien, duration_minutes=90, outside_hours=True)
    assert plain.label.endswith("1 h 30")
    assert marked.hours_label == "1 h 30 (en dehors des heures)"
    assert marked.label == f"{plain.label} (en dehors des heures)"
