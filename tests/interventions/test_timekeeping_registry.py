"""Registre des heures du planning (lot F6, T005 ; D-265, D-266, research.md R1) : sans
fournisseur, rien n'est verrouillé et le compteur de l'accueil montre les minutes saisies du
jour, sans lien, comme avant le lot ; un seul fournisseur inscrit."""

from datetime import date, datetime, time

import pytest
from django.utils import timezone

from apps.interventions import timekeeping
from apps.interventions.models import TimeEntry
from apps.timesheets.provider import KEEPER
from tests.factories import intervention


def test_timesheets_app_registers_its_provider():
    assert timekeeping.provider() is KEEPER


def test_one_provider_at_a_time():
    first, second = object(), object()
    with timekeeping.use():
        assert timekeeping.register(first) is first
        timekeeping.register(second)
        timekeeping.register(second)
        assert timekeeping.provider() is second
    assert timekeeping.provider() is KEEPER


def test_without_provider_nothing_is_locked():
    with timekeeping.use():
        assert timekeeping.provider() is timekeeping.EMPTY
        assert timekeeping.check_open([1, 2], [date(2026, 12, 14)], actor=None) is None


@pytest.mark.django_db
def test_without_provider_the_counter_shows_the_entered_minutes_without_link(bureau, technicien):
    day = date(2026, 12, 15)
    now = timezone.make_aware(datetime.combine(day, time(17, 0)))
    job = intervention(bureau)
    with timekeeping.use():
        assert timekeeping.home(technicien, now) == timekeeping.HomeHours("0 h", "")
        TimeEntry.objects.create(
            intervention=job,
            worker=technicien,
            day=day,
            start_time=time(8, 0),
            end_time=time(10, 30),
            entered_by=technicien,
        )
        TimeEntry.objects.create(
            intervention=job,
            worker=technicien,
            day=day,
            duration_minutes=45,
            entered_by=technicien,
            removed_at=now,
            removed_by=technicien,
        )
        assert timekeeping.home(technicien, now) == timekeeping.HomeHours("2 h 30", "")
