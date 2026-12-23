"""Recette P50-1 (D-788) : « Heures suivies depuis le », dans « Horaires ».

Avant ce jour, aucune heure attendue ni semaine à valider, même pour une personne entrée plus tôt
(1 984 h attendues pour quelqu'un qui n'avait rien saisi). Sans date choisie (une base déjà en
service), les heures partent de la plus ancienne journée notée : rien ne disparaît.
"""

from datetime import date, timedelta

import pytest

from apps.core import working_hours
from apps.core.models import SiteSettings
from apps.timesheets import days, rules
from apps.timesheets.models import Overtime, WeekValidation
from tests.timesheets.conftest import AFTER_WEEK, WEEK, entered

pytestmark = pytest.mark.django_db

SUNDAY = WEEK + timedelta(days=6)
LONG_AGO = date(2020, 1, 6)


def track_from(day):
    SiteSettings.objects.update_or_create(pk=1, defaults={"company_name": "", "hours_since": day})


def test_before_the_tracking_start_nothing_is_expected(worker):
    entered(worker, LONG_AGO)
    track_from(WEEK + timedelta(days=2))
    week = days.read([worker], WEEK, SUNDAY, now=AFTER_WEEK).week(worker.pk, WEEK)
    assert [day.kind for day in week[:3]] == [rules.BEFORE_START, rules.BEFORE_START, rules.WORK]
    assert [day.label for day in week[:2]] == [rules.BEFORE_TRACKING_LABEL] * 2
    assert [day.total for day in week[:3]] == [0, 0, 480]


def test_without_a_tracking_start_everything_counts_from_the_entry(worker):
    entered(worker, LONG_AGO)
    week = days.read([worker], WEEK, SUNDAY, now=AFTER_WEEK).week(worker.pk, WEEK)
    assert [day.total for day in week[:3]] == [480, 480, 480]


def test_a_week_before_the_tracking_start_is_not_to_validate(worker):
    entered(worker, LONG_AGO)
    track_from(WEEK + timedelta(days=6))  # le dimanche : la semaine reste à valider
    employed = days.employment(worker)
    assert employed.first == LONG_AGO  # l'entrée ne change pas
    assert employed.outside(WEEK - timedelta(days=7)) == rules.BEFORE_TRACKING_LABEL
    assert employed.outside(WEEK) == ""
    assert days.Employment(WEEK + timedelta(days=7)).outside(WEEK) == rules.BEFORE_START_LABEL


def test_the_page_never_proposes_a_day_after_a_saved_one(worker, bureau):
    earlier = WEEK - timedelta(days=40)
    Overtime.objects.create(worker=worker, day=earlier, minutes=30, entered_by=bureau)
    assert days.saved_since() == earlier
    assert working_hours.proposed_since(WEEK) == date(2026, 11, 1)  # le premier de son mois
    assert working_hours.proposed_since(WEEK + timedelta(days=80)) == date(2026, 11, 1)


def test_the_page_proposes_the_first_of_the_month_on_an_empty_base(db):
    assert days.saved_since() is None
    assert working_hours.proposed_since(WEEK) == date(2026, 12, 1)


def test_without_a_chosen_date_the_oldest_saved_day_starts_the_hours(worker, bureau):
    """Une base déjà en service, sans date choisie : rien de ce qui est noté ne disparaît."""
    entered(worker, LONG_AGO)
    assert days.tracking_start() is None  # rien de noté : aucune limite
    assert days.employment(worker).outside(LONG_AGO) == ""
    Overtime.objects.create(worker=worker, day=WEEK, minutes=30, entered_by=bureau)
    WeekValidation.objects.create(
        worker=worker, monday=WEEK - timedelta(days=14), validated_by=bureau, snapshot={}
    )
    # Le premier du mois de la plus ancienne (le 07.12) : la semaine du 30.11 n'est pas coupée.
    assert days.tracking_start() == date(2026, 12, 1)
    assert days.employment(worker).outside(WEEK - timedelta(days=21)) == ""
    assert days.employment(worker).outside(WEEK - timedelta(days=28)) == (
        rules.BEFORE_TRACKING_LABEL
    )
    track_from(WEEK + timedelta(days=1))
    assert days.tracking_start() == WEEK + timedelta(days=1)  # la date choisie l'emporte


def test_a_validated_week_across_two_months_never_opens_the_month_before(worker, bureau):
    """T3b-1, D-856 : valider la semaine du 30.11 ne fait pas partir le suivi au 01.11."""
    entered(worker, LONG_AGO)
    Overtime.objects.create(worker=worker, day=WEEK, minutes=30, entered_by=bureau)
    assert days.tracking_start() == date(2026, 12, 1)
    WeekValidation.objects.create(
        worker=worker, monday=date(2026, 11, 30), validated_by=bureau, snapshot={}
    )
    assert days.tracking_start() == date(2026, 12, 1)
    assert working_hours.proposed_since(WEEK) == date(2026, 12, 1)


def test_a_proposed_date_that_moves_is_not_a_correction(monkeypatch):
    """Page ouverte le dernier soir du mois, envoyée le lendemain : la date proposée a changé,
    personne n'a rien corrigé. Une date choisie entre-temps, elle, se dit."""

    def lost(opened):
        page = working_hours.initial_values()
        data = {"seen": opened, "hours_since": "2026-11-15"}
        form = working_hours.WorkingHoursForm(data, initial=page)
        form.is_valid()
        return form._lost()

    for first in (date(2026, 12, 1), date(2027, 1, 1)):
        monkeypatch.setattr(working_hours, "proposed_since", lambda today, first=first: first)
        if first.year == 2026:
            blank = working_hours.WorkingHoursForm(initial=working_hours.initial_values())
            opened = blank["seen"].value()
    assert lost(opened) == []
    track_from(date(2026, 12, 7))
    assert lost(opened) == ["hours_since"]
