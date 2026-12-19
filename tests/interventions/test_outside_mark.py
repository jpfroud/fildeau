"""Marque « En dehors des heures de travail » d'une durée (lot F6, T014 ; FR-004, FR-038).

Au terrain comme au bureau, elle va avec une durée seule ; les règles de saisie en service
restent (chevauchement, 24 h par jour, nombre de saisies, collègues cochés, heures couvertes
par un passage) : leurs tests de 002 passent sans changement, et une durée marquée y compte.
"""

import re
import uuid
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.interventions import corrections, fieldwork
from apps.interventions.forms_field import HoursForm
from apps.interventions.models import Intervention, TimeEntry
from tests import factories

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
MONDAY = date(2026, 12, 14)
TODAY = date(2026, 12, 16)


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: TODAY)


@pytest.fixture
def planned(bureau, technicien, technicien_b):
    job = factories.planned(bureau, [technicien, technicien_b], MONDAY)
    Intervention.objects.filter(pk=job.pk).update(
        created_at=datetime(2026, 12, 10, 9, tzinfo=ZURICH)
    )
    job.refresh_from_db()
    return job


def _form(**data):
    return HoursForm({"day": "2026-12-14", **data})


def test_the_form_takes_the_mark_with_a_duration():
    form = _form(duration="3", outside_hours="on")
    assert form.is_valid(), form.errors
    assert form.times()["outside_hours"] is True
    plain = _form(duration="3")
    assert plain.is_valid() and plain.times()["outside_hours"] is False


def test_the_form_refuses_the_mark_with_a_start_and_an_end():
    form = _form(start_time="20:00", end_time="23:00", outside_hours="on")
    assert not form.is_valid()
    assert form.errors["outside_hours"] == [fieldwork.OUTSIDE_NEEDS_DURATION]


def _record(job, actor, **times):
    return fieldwork.record_hours(
        job, actor=actor, token=uuid.uuid4(), day=MONDAY, workers=[actor], **times
    )


def test_a_marked_duration_from_the_field(planned, technicien):
    _record(planned, technicien, duration_minutes=180, outside_hours=True)
    entry = TimeEntry.objects.get(intervention=planned)
    assert entry.outside_hours and entry.duration_minutes == 180
    journal = AuditEntry.objects.get(action="time_entry.add")
    assert journal.new_value == "lundi 14.12.2026, 3 h (en dehors des heures)"


def test_the_service_refuses_the_mark_with_times(planned, technicien):
    with pytest.raises(ValidationError) as refused:
        _record(planned, technicien, start_time=time(20), end_time=time(23), outside_hours=True)
    assert refused.value.messages == [fieldwork.OUTSIDE_NEEDS_DURATION]
    assert not TimeEntry.objects.exists()


def test_colleagues_get_the_same_marked_duration(planned, technicien, technicien_b):
    fieldwork.record_hours(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        day=MONDAY,
        workers=[technicien, technicien_b],
        duration_minutes=120,
        outside_hours=True,
    )
    assert list(TimeEntry.objects.values_list("outside_hours", flat=True)) == [True, True]


def test_a_marked_duration_still_counts_in_the_24_hours(planned, technicien):
    _record(planned, technicien, duration_minutes=23 * 60)
    with pytest.raises(ValidationError, match="plus de 24 heures"):
        _record(planned, technicien, duration_minutes=120, outside_hours=True)


def test_the_office_adds_and_corrects_the_mark(planned, bureau, technicien):
    entry = corrections.add_hours(
        planned,
        actor=bureau,
        version=planned.version,
        worker=technicien,
        day=MONDAY,
        duration_minutes=90,
        outside_hours=True,
    )
    assert entry.outside_hours
    planned.refresh_from_db()
    unchanged = corrections.correct_hours(
        planned,
        entry.pk,
        actor=bureau,
        version=planned.version,
        day=MONDAY,
        duration_minutes=90,
        outside_hours=True,
    )
    assert unchanged is None
    new = corrections.correct_hours(
        planned,
        entry.pk,
        actor=bureau,
        version=planned.version,
        day=MONDAY,
        duration_minutes=90,
        outside_hours=False,
    )
    assert new is not None and not new.outside_hours and new.duration_minutes == 90
    journal = AuditEntry.objects.get(action="time_entry.update")
    assert journal.old_value.endswith("1 h 30 (en dehors des heures)")
    assert journal.new_value.endswith("1 h 30")


def test_the_office_cannot_mark_times(planned, bureau, technicien):
    with pytest.raises(ValidationError):
        corrections.add_hours(
            planned,
            actor=bureau,
            version=planned.version,
            worker=technicien,
            day=MONDAY,
            start_time=time(8),
            end_time=time(9),
            outside_hours=True,
        )


def test_the_field_form_posts_the_mark(planned, technicien, login_client):
    client = login_client(technicien)
    url = reverse("field:hours", args=[planned.number])
    page = client.get(url).content.decode()
    assert 'name="outside_hours"' in page and "En dehors des heures de travail" in page
    response = client.post(
        url,
        {
            "day": "2026-12-14",
            "duration": "2:30",
            "outside_hours": "on",
            "workers": [technicien.pk],
            "token": str(uuid.uuid4()),
        },
    )
    assert response.status_code == 302
    assert TimeEntry.objects.get(intervention=planned).outside_hours


def test_the_office_forms_show_and_keep_the_mark(planned, bureau, technicien, login_client):
    client = login_client(bureau)
    url = reverse("interventions:hours", args=[planned.number])
    response = client.post(
        url,
        {
            "version": planned.version,
            "worker": technicien.pk,
            "day": "2026-12-14",
            "duration": "1:30",
            "outside_hours": "on",
        },
    )
    assert response.status_code == 302
    entry = TimeEntry.objects.get(intervention=planned)
    assert entry.outside_hours
    listing = client.get(url).content.decode()
    assert "1 h 30 (en dehors des heures)" in listing
    correct = client.get(reverse("interventions:hours_correct", args=[planned.number, entry.pk]))
    assert re.search(
        r'<input type="checkbox" name="outside_hours"[^>]* checked', correct.content.decode()
    )
