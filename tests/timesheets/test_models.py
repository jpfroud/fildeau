"""Modèles des heures en base (lot F6, T009 ; data-model.md) : chaque contrainte refuse sa
valeur interdite, même si un service se trompe. Écriture directe par l'ORM."""

from datetime import date

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.timesheets.models import CorrectionRequest, Overtime, RequestStatus, WeekValidation

pytestmark = pytest.mark.django_db

DAY = date(2026, 12, 15)
MONDAY = date(2026, 12, 14)


def overtime(person, **fields):
    fields.setdefault("minutes", 90)
    return Overtime.objects.create(worker=person, day=DAY, entered_by=person, **fields)


@pytest.mark.parametrize("minutes", [5, 90, 720])
def test_overtime_accepts_five_minute_steps_up_to_twelve_hours(technicien, minutes):
    assert overtime(technicien, minutes=minutes).minutes == minutes


@pytest.mark.parametrize("minutes", [0, 3, 7, 725, 1000])
def test_overtime_refuses_other_durations(technicien, minutes):
    with pytest.raises(IntegrityError), transaction.atomic():
        overtime(technicien, minutes=minutes)


def test_overtime_removal_needs_when_and_who(technicien):
    with pytest.raises(IntegrityError), transaction.atomic():
        overtime(technicien, removed_at=timezone.now())
    removed = overtime(technicien, removed_at=timezone.now(), removed_by=technicien)
    assert removed.is_removed


def validation(person, author, monday=MONDAY, **fields):
    return WeekValidation.objects.create(
        worker=person, monday=monday, validated_by=author, snapshot={"version": 1}, **fields
    )


def test_a_validation_is_for_a_monday(technicien, direction):
    with pytest.raises(IntegrityError), transaction.atomic():
        validation(technicien, direction, monday=DAY)


def test_one_active_validation_per_person_and_week(technicien, technicien_b, direction):
    first = validation(technicien, direction)
    validation(technicien_b, direction)
    with pytest.raises(IntegrityError), transaction.atomic():
        validation(technicien, direction)
    WeekValidation.objects.filter(pk=first.pk).update(
        reopened_at=timezone.now(), reopened_by=direction
    )
    again = validation(technicien, direction)
    assert again.is_active and WeekValidation.objects.filter(worker=technicien).count() == 2


def test_a_reopening_needs_when_and_who(technicien, direction):
    with pytest.raises(IntegrityError), transaction.atomic():
        validation(technicien, direction, reopened_at=timezone.now())


def request(person, **fields):
    fields.setdefault("message", "Il manque mon urgence du soir.")
    return CorrectionRequest.objects.create(worker=person, day=DAY, **fields)


def test_one_pending_request_per_person_and_day(technicien):
    first = request(technicien)
    with pytest.raises(IntegrityError), transaction.atomic():
        request(technicien)
    CorrectionRequest.objects.filter(pk=first.pk).update(
        status=RequestStatus.WITHDRAWN, withdrawn_at=timezone.now()
    )
    assert request(technicien).is_pending


def test_a_request_status_is_one_of_three(technicien):
    with pytest.raises(IntegrityError), transaction.atomic():
        request(technicien, status="perdue")


@pytest.mark.parametrize(
    "fields",
    [
        {"status": RequestStatus.PENDING, "withdrawn_at": "now"},
        {"status": RequestStatus.WITHDRAWN},
        {"status": RequestStatus.ANSWERED, "answered_at": "now"},
        {"status": RequestStatus.ANSWERED, "answered_by": "self"},
        {"status": RequestStatus.WITHDRAWN, "withdrawn_at": "now", "answered_at": "now"},
    ],
)
def test_the_state_fields_follow_the_status(technicien, fields):
    values = {
        key: timezone.now() if value == "now" else technicien if value == "self" else value
        for key, value in fields.items()
    }
    with pytest.raises(IntegrityError), transaction.atomic():
        request(technicien, **values)


def test_an_answered_request_keeps_who_and_when(technicien, direction):
    done = request(
        technicien,
        status=RequestStatus.ANSWERED,
        answered_at=timezone.now(),
        answered_by=direction,
        answer="Ajoutée.",
    )
    assert not done.is_pending
