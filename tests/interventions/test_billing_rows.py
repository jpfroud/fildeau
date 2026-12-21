"""Lignes « À facturer » partagées (lot F15, tâche T6 de la revue, R6 et R8).

La page « À facturer » et le tableau du même nom lisent les mêmes lignes : exactement les
interventions « Terminée » que le compte voit, urgentes d'abord puis les plus anciennes (D-049),
avec leurs heures saisies gardées et facturables (lot F6, FR-019, FR-020). Données fictives.
"""

from datetime import date, time

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.interventions import billing
from apps.interventions.models import Status, TimeEntry
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


def _at(bureau, worker, status, day=MONDAY, **extra):
    intervention = factories.planned(bureau, [worker], day, **extra)
    factories.force_status(intervention, status)
    intervention.refresh_from_db()
    return intervention


def _hours(intervention, worker, **values):
    return TimeEntry.objects.create(
        intervention=intervention, worker=worker, entered_by=worker, day=MONDAY, **values
    )


def test_exactly_the_completed_ones_urgent_first_then_oldest(bureau, technicien):
    for status in Status.values:
        if status != Status.TERMINEE:
            _at(bureau, technicien, status)
    recent = _at(bureau, technicien, Status.TERMINEE, date(2026, 12, 14))
    urgent = _at(bureau, technicien, Status.TERMINEE, date(2026, 12, 16), priority="urgent")
    oldest = _at(bureau, technicien, Status.TERMINEE, date(2026, 12, 7))
    rows = billing.invoice_rows(billing.ready_to_invoice(bureau))
    assert [row.intervention.pk for row in rows] == [urgent.pk, oldest.pk, recent.pk]


def test_entered_and_billable_hours_of_each_row(bureau, technicien, technicien_b):
    plain = _at(bureau, technicien, Status.TERMINEE, date(2026, 12, 7))
    _hours(plain, technicien, start_time=time(8), end_time=time(10))
    _hours(plain, technicien_b, duration_minutes=30)
    removed = _hours(plain, technicien, duration_minutes=600)
    TimeEntry.objects.filter(pk=removed.pk).update(removed_at=removed.created_at, removed_by=bureau)
    counted = _at(bureau, technicien, Status.TERMINEE, date(2026, 12, 8))
    _hours(counted, technicien, duration_minutes=180)
    type(counted).objects.filter(pk=counted.pk).update(counted_minutes=120)
    empty = _at(bureau, technicien, Status.TERMINEE, date(2026, 12, 9))
    rows = billing.invoice_rows(billing.ready_to_invoice(bureau))
    found = {row.intervention.pk: row for row in rows}
    assert (found[plain.pk].total, found[plain.pk].hours.billable) == ("2 h 30", 150)
    assert found[plain.pk].hours.overrun == 0
    assert (found[counted.pk].total, found[counted.pk].hours.billable) == ("3 h", 120)
    assert found[counted.pk].hours.overrun == 60
    assert (found[empty.pk].total, found[empty.pk].hours.billable) == ("", 0)


def test_the_technician_reads_no_row(bureau, technicien):
    _at(bureau, technicien, Status.TERMINEE)
    assert billing.invoice_rows(billing.ready_to_invoice(technicien)) == []


def test_a_fixed_number_of_reads(bureau, technicien, technicien_b):
    def reads() -> int:
        with CaptureQueriesContext(connection) as captured:
            billing.invoice_rows(billing.ready_to_invoice(bureau))
        return len(captured)

    first = _at(bureau, technicien, Status.TERMINEE)
    _hours(first, technicien, duration_minutes=60)
    small = reads()
    for _ in range(5):
        more = _at(bureau, technicien_b, Status.TERMINEE)
        _hours(more, technicien_b, duration_minutes=45)
    assert reads() == small
