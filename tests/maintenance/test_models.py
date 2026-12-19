"""Contraintes de la base des entretiens (data-model.md, research.md R3) : chaque ligne fautive
est refusée par PostgreSQL, même écrite sans passer par les formulaires."""

import datetime

import pytest
from django.db import IntegrityError, transaction

from apps.maintenance.models import MaintenanceRule, Occurrence, State
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "fields",
    [
        {"every": 0},
        {"every": 1000},
        {"unit": "decade"},
        {"state": "paused"},
        {"lead_days": 366},
        {"ends_on": datetime.date(2027, 8, 30)},
        {"subject": ""},
        {"description": ""},
    ],
)
def test_each_constraint_refuses_its_faulty_row(rule, fields):
    with pytest.raises(IntegrityError), transaction.atomic():
        MaintenanceRule.objects.filter(pk=rule.pk).update(**fields)


def test_valid_limits_are_accepted(rule):
    MaintenanceRule.objects.filter(pk=rule.pk).update(
        every=999, lead_days=365, ends_on=rule.first_due, state=State.SUSPENDED
    )
    MaintenanceRule.objects.filter(pk=rule.pk).update(every=1, lead_days=0, ends_on=None)


def test_a_due_date_is_served_only_once(rule):
    factories.occurrence(rule, datetime.date(2027, 8, 31))
    other = factories.intervention(rule.created_by)
    with pytest.raises(IntegrityError), transaction.atomic():
        Occurrence.objects.create(
            rule=rule, due_date=datetime.date(2027, 8, 31), intervention=other
        )


def test_a_request_belongs_to_one_due_date_only(rule):
    served = factories.occurrence(rule, datetime.date(2027, 8, 31))
    with pytest.raises(IntegrityError), transaction.atomic():
        Occurrence.objects.create(
            rule=rule, due_date=datetime.date(2028, 2, 29), intervention=served.intervention
        )


def test_a_rule_with_requests_is_never_deleted(rule):
    from django.db.models import ProtectedError

    factories.occurrence(rule, datetime.date(2027, 8, 31))
    with pytest.raises(ProtectedError):
        rule.delete()
