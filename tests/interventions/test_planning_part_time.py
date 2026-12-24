"""Demi-journée non travaillée d'un temps partiel : hachurée à la semaine (constat R44-1, D-831).
Données fictives."""

from datetime import date

import pytest
from django.urls import reverse

from apps.interventions import closures, planning
from apps.staff import schedules
from apps.staff.models import HALF_DAY_FIELDS

pytestmark = pytest.mark.django_db

MONDAY = date(2027, 3, 1)


@pytest.fixture
def part_time(direction, technicien, technicien_b):
    off = ("friday_morning", "friday_afternoon", "wednesday_afternoon")
    values = {name: name not in off for name in HALF_DAY_FIELDS}
    schedules.save_schedule(technicien, valid_from=date(2027, 1, 4), values=values, actor=direction)
    return technicien


def test_the_halves_not_worked_are_hatched_and_still_open_a_job(login_client, bureau, part_time):
    page = login_client(bureau).get(reverse("planning:week"), {"semaine": "2027-03-01"})
    page = page.content.decode()
    assert page.count('class="off-half at-') == 3
    assert "Ne travaille pas : mercredi après-midi, vendredi" in page
    assert f"personne={part_time.pk}&amp;moment=matin" in page


def test_a_full_time_and_a_closed_day_stay_as_they_are(part_time, technicien_b):
    week = planning.office_week(MONDAY)
    rows = {row.worker.pk: row for row in week.rows}
    assert rows[technicien_b.pk].off_halves == ()
    assert rows[part_time.pk].off_halves == (6, 9, 10)
    # Un jour fermé l'est pour tous : son titre le dit déjà.
    with closures.use(lambda first, last: closures.ClosedDays({date(2027, 3, 5): "Pont"})):
        rows = {row.worker.pk: row for row in planning.office_week(MONDAY).rows}
    assert 9 not in rows[part_time.pk].off_halves and 10 not in rows[part_time.pk].off_halves
