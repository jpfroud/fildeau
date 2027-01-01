"""Un jour après le départ n'est pas un jour de travail (D-893)."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.timesheets import days, rules

pytestmark = pytest.mark.django_db


def test_the_days_after_the_last_one_are_named(worker, clock):
    now = timezone.localtime()
    monday = days.monday_of(now.date())
    worker.last_day = monday + timedelta(days=1)
    sheet = days.read([worker], monday, monday + timedelta(days=4), now=now)
    labels = [day.label for day in sheet.span(worker.pk, monday, monday + timedelta(days=4))]
    assert labels[2:] == [rules.AFTER_LEAVING_LABEL] * 3
    assert rules.AFTER_LEAVING_LABEL not in labels[:2]
