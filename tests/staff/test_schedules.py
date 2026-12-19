"""Lecture des jours de travail (lot F6, T008 ; D-268, data-model.md ``WorkSchedule``).

Sans ligne : toutes les demi-journées ; sinon la ligne la plus récente avant le jour ;
l'historique reste ; une seule ligne par personne et par date. Données fictives seulement.
"""

from datetime import date

import pytest
from django.db import IntegrityError, transaction

from apps.interventions import schedules as registry
from apps.interventions.schedules import HalfDays
from apps.staff.models import HALF_DAY_FIELDS, WorkSchedule
from apps.staff.schedules import half_days

pytestmark = pytest.mark.django_db

MONDAY = date(2027, 1, 4)


def part_time(person, author, valid_from, **days):
    """Du lundi au jeudi par défaut ; ``days`` change des demi-journées."""
    fields = {
        name: not name.startswith(("friday", "saturday", "sunday")) for name in HALF_DAY_FIELDS
    }
    fields.update(days)
    return WorkSchedule.objects.create(
        employee=person, valid_from=valid_from, created_by=author, **fields
    )


def test_without_a_row_every_half_day_is_worked(technicien):
    found = half_days([technicien.pk], MONDAY, MONDAY)
    assert found.of(technicien.pk, MONDAY) == HalfDays(True, True)
    assert found.row(technicien.pk, MONDAY) is None


def test_the_most_recent_row_before_the_day_applies(technicien, direction):
    part_time(technicien, direction, date(2027, 1, 1))
    later = part_time(technicien, direction, date(2027, 2, 1), wednesday_afternoon=False)
    found = half_days([technicien.pk], MONDAY, date(2027, 2, 28))
    friday = date(2027, 1, 8)
    assert found.of(technicien.pk, friday) == HalfDays(False, False)
    assert found.of(technicien.pk, date(2027, 1, 6)) == HalfDays(True, True)
    assert found.of(technicien.pk, date(2027, 2, 3)) == HalfDays(True, False)
    assert found.row(technicien.pk, date(2027, 2, 3)) == later
    assert found.of(technicien.pk, date(2026, 12, 31)) == HalfDays(True, True)


def test_the_history_stays_and_one_row_per_date(technicien, direction):
    part_time(technicien, direction, date(2027, 1, 1))
    part_time(technicien, direction, date(2027, 2, 1))
    assert WorkSchedule.objects.filter(employee=technicien).count() == 2
    with pytest.raises(IntegrityError), transaction.atomic():
        part_time(technicien, direction, date(2027, 2, 1))


def test_one_query_for_several_people(
    technicien, technicien_b, direction, django_assert_num_queries
):
    part_time(technicien, direction, date(2027, 1, 1))
    with django_assert_num_queries(1):
        found = half_days([technicien.pk, technicien_b.pk], MONDAY, date(2027, 1, 31))
    assert found.of(technicien_b.pk, date(2027, 1, 8)) == HalfDays(True, True)
    assert found.of(technicien.pk, date(2027, 1, 8)) == HalfDays(False, False)


def test_the_planning_reads_them_through_its_registry(technicien, direction):
    part_time(technicien, direction, date(2027, 1, 1))
    found = registry.half_days([technicien.pk], MONDAY, date(2027, 1, 10))
    assert found.of(technicien.pk, date(2027, 1, 9)).none


def test_a_half_day_without_company_range_is_left_to_the_hours(technicien, direction):
    """Le réglage garde la case ; c'est l'horaire de l'entreprise qui la retire (DayHours)."""
    row = part_time(technicien, direction, date(2027, 1, 1), saturday_morning=True)
    assert row.half_days(5) == (True, False)
