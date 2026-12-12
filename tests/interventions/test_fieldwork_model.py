"""Données du terrain en base : heures, matériel, motif, jetons d'envoi (T128, L3).

Les règles tenues par la base (data-model, D-035 à D-040) refusent une ligne incohérente même
si un service se trompe : ces tests écrivent directement par l'ORM.
"""

import uuid
from datetime import date, time
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.interventions.models import (
    ContinueReason,
    FieldSubmission,
    Intervention,
    MaterialLine,
    Status,
    TimeEntry,
    duration_label,
)
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture
def planned(bureau, technicien):
    return factories.planned(bureau, [technicien], MONDAY)


def _refused(create):
    with pytest.raises(IntegrityError), transaction.atomic():
        create()


def _hours(intervention, worker, **values):
    return TimeEntry.objects.create(
        intervention=intervention, worker=worker, entered_by=worker, day=MONDAY, **values
    )


def test_hours_are_a_span_or_a_duration(planned, technicien):
    span = _hours(planned, technicien, start_time=time(8), end_time=time(10, 30))
    duration = _hours(planned, technicien, duration_minutes=90)
    assert span.minutes == 150
    assert span.hours_label == "08:00–10:30 (2 h 30)"
    assert duration.minutes == 90
    assert duration.label == "lundi 14.12.2026, 1 h 30"


@pytest.mark.parametrize(
    "values",
    [
        {"start_time": time(8)},
        {"end_time": time(8)},
        {"start_time": time(10), "end_time": time(10)},
        {"start_time": time(10), "end_time": time(9)},
        {"start_time": time(8), "end_time": time(9), "duration_minutes": 60},
        {"duration_minutes": 0},
        {"duration_minutes": 24 * 60 + 1},
        {},
    ],
)
def test_incoherent_hours_are_refused(planned, technicien, values):
    _refused(lambda: _hours(planned, technicien, **values))


def test_removal_needs_its_date_and_author(planned, technicien):
    _refused(lambda: _hours(planned, technicien, duration_minutes=30, removed_at=timezone.now()))
    _refused(lambda: _hours(planned, technicien, duration_minutes=30, removed_by=technicien))


def _material(intervention, worker, **values):
    values = {"quantity": Decimal(1), "unit": "pce", "label": "Joint", **values}
    return MaterialLine.objects.create(intervention=intervention, added_by=worker, **values)


@pytest.mark.parametrize(
    ("quantity", "shown"),
    [(Decimal(2), "2"), (Decimal("1.50"), "1,5"), (Decimal("0.25"), "0,25"), (Decimal(10), "10")],
)
def test_material_quantity_is_shown_without_useless_zeros(planned, technicien, quantity, shown):
    line = _material(planned, technicien, quantity=quantity)
    line.refresh_from_db()
    assert line.quantity_display == shown
    assert str(line) == f"{shown} pce · Joint"


@pytest.mark.parametrize(
    "values",
    [
        {"quantity": Decimal(0)},
        {"quantity": Decimal(-1)},
        {"unit": ""},
        {"label": ""},
        {"removed_at": timezone.now()},
    ],
)
def test_incoherent_material_is_refused(planned, technicien, values):
    _refused(lambda: _material(planned, technicien, **values))


def _set(intervention, **values):
    Intervention.objects.filter(pk=intervention.pk).update(**values)


@pytest.mark.parametrize(
    "values",
    [
        {"continue_reason_kind": ""},
        {"continue_reason_kind": ContinueReason.AUTRE, "continue_reason": ""},
        {"continue_reason_kind": "inconnu", "continue_reason": "Texte"},
    ],
)
def test_to_continue_always_has_a_reason(planned, values):
    _refused(lambda: _set(planned, status=Status.A_POURSUIVRE, **values))


def test_reasons_that_are_accepted(planned):
    _set(planned, status=Status.A_POURSUIVRE, continue_reason_kind=ContinueReason.PIECE_MANQUANTE)
    planned.refresh_from_db()
    assert planned.continue_reason_display == "Pièce manquante"
    _set(planned, continue_reason_kind=ContinueReason.AUTRE, continue_reason="Client absent")
    planned.refresh_from_db()
    assert planned.continue_reason_display == "Client absent"
    # Le motif reste une fois l'intervention reprise (le journal garde les précédents).
    _set(planned, status=Status.PLANIFIEE)


def test_new_columns_have_database_defaults(planned):
    """Une version précédente qui crée une demande sans ces colonnes reste compatible."""
    planned.refresh_from_db()
    assert planned.report == ""
    assert planned.continue_reason_kind == ""
    assert planned.continue_reason == ""
    assert planned.report_updated_by is None


def test_a_submission_token_is_recorded_once(planned, technicien):
    token = uuid.uuid4()
    FieldSubmission.objects.create(token=token, intervention=planned, actor=technicien)
    _refused(
        lambda: FieldSubmission.objects.create(token=token, intervention=planned, actor=technicien)
    )


@pytest.mark.parametrize(
    ("minutes", "label"), [(45, "45 min"), (60, "1 h"), (150, "2 h 30"), (1440, "24 h")]
)
def test_duration_label(minutes, label):
    assert duration_label(minutes) == label


def test_field_open_statuses(planned):
    assert planned.is_field_open
    for status in (Status.EN_COURS,):
        planned.status = status
        assert planned.is_field_open
    for status in (Status.TERMINEE, Status.A_POURSUIVRE, Status.FACTUREE, Status.ANNULEE):
        planned.status = status
        assert not planned.is_field_open
