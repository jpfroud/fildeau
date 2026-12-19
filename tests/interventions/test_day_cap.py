"""Plafond de plages d'heures par personne et par jour (T1, US4, B1, D-156).

48 plages actives au plus pour une personne sur un jour, toutes interventions confondues,
au terrain comme au bureau ; une correction remplace une plage, elle passe au plafond ; les
plages retirées ne comptent pas.
"""

import uuid

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.interventions import corrections, fieldwork
from apps.interventions.models import TimeEntry
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def planned(bureau, technicien, today):
    return factories.planned(bureau, [technicien], today)


def _fill(intervention, worker, day, count):
    return TimeEntry.objects.bulk_create(
        TimeEntry(
            intervention=intervention,
            worker=worker,
            day=day,
            duration_minutes=10,
            entered_by=worker,
        )
        for _ in range(count)
    )


def _field_hours(intervention, technicien, day):
    return fieldwork.record_hours(
        intervention,
        actor=technicien,
        token=uuid.uuid4(),
        day=day,
        workers=[technicien],
        duration_minutes=15,
    )


def _active(worker, day):
    return TimeEntry.objects.filter(worker=worker, day=day, removed_at__isnull=True).count()


def test_a_49th_range_is_refused_in_the_field(planned, bureau, technicien, today):
    other = factories.planned(bureau, [technicien], today)
    _fill(planned, technicien, today, 40)
    _fill(other, technicien, today, 8)  # toutes interventions confondues
    with pytest.raises(ValidationError, match="déjà 48 plages d'heures"):
        _field_hours(planned, technicien, today)
    assert _active(technicien, today) == fieldwork.MAX_DAY_ENTRIES


def test_the_48th_range_still_passes(planned, technicien, today):
    _fill(planned, technicien, today, fieldwork.MAX_DAY_ENTRIES - 1)
    _field_hours(planned, technicien, today)
    assert _active(technicien, today) == fieldwork.MAX_DAY_ENTRIES


def test_removed_ranges_do_not_count(planned, technicien, today):
    entries = _fill(planned, technicien, today, fieldwork.MAX_DAY_ENTRIES)
    TimeEntry.objects.filter(pk=entries[0].pk).update(
        removed_at=timezone.now(), removed_by=technicien
    )
    _field_hours(planned, technicien, today)
    assert _active(technicien, today) == fieldwork.MAX_DAY_ENTRIES


def test_another_day_is_not_affected(planned, technicien, today):
    _fill(planned, technicien, today - timezone.timedelta(days=1), fieldwork.MAX_DAY_ENTRIES)
    _field_hours(planned, technicien, today)


def _version(intervention):
    intervention.refresh_from_db()
    return intervention.version


def test_the_office_cannot_add_a_49th_range(planned, bureau, technicien, today):
    _fill(planned, technicien, today, fieldwork.MAX_DAY_ENTRIES)
    with pytest.raises(ValidationError, match="déjà 48 plages d'heures"):
        corrections.add_hours(
            planned,
            actor=bureau,
            version=_version(planned),
            worker=technicien,
            day=today,
            duration_minutes=30,
        )
    assert _active(technicien, today) == fieldwork.MAX_DAY_ENTRIES


def test_a_correction_at_the_cap_replaces_a_range(planned, bureau, technicien, today):
    entries = _fill(planned, technicien, today, fieldwork.MAX_DAY_ENTRIES)
    new = corrections.correct_hours(
        planned,
        entries[0].pk,
        actor=bureau,
        version=_version(planned),
        day=today,
        duration_minutes=25,
    )
    assert new is not None and new.duration_minutes == 25
    assert _active(technicien, today) == fieldwork.MAX_DAY_ENTRIES


def test_a_correction_moved_to_a_full_day_is_refused(planned, bureau, technicien, today):
    yesterday = today - timezone.timedelta(days=1)
    (moved,) = _fill(planned, technicien, yesterday, 1)
    _fill(planned, technicien, today, fieldwork.MAX_DAY_ENTRIES)
    with pytest.raises(ValidationError, match="déjà 48 plages d'heures"):
        corrections.correct_hours(
            planned,
            moved.pk,
            actor=bureau,
            version=_version(planned),
            day=today,
            duration_minutes=10,
        )
