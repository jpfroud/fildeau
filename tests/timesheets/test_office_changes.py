"""Heures changées par le bureau (lot L6, D-543, FR-041) : la personne est prévenue quand le bureau
ajoute, corrige ou retire des heures à son nom, ou rouvre sa semaine. Une seule notification pour
les changements d'un même jour ; rien pour ses propres gestes, ni pour une semaine validée.

Semaine du critère SC-001 (21.12.2026) vue le mardi 29.12.2026 à 08:00. Données fictives.
"""

import json
from datetime import time, timedelta
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.interventions import corrections, fieldwork
from apps.interventions.models import TimeEntry
from apps.notifications import push
from apps.notifications import services as notifications
from apps.notifications.models import Kind, Notification
from apps.timesheets import notify, overtime, weeks
from tests import factories
from tests.locks import race
from tests.notifications.conftest import (  # noqa: F401
    _push_inline,
    push_keys,
    push_service,
)
from tests.notifications.test_push import Phone
from tests.timesheets.conftest import AFTER_WEEK, WEEK, at, entered, hours_entry

pytestmark = pytest.mark.django_db

TUESDAY, WEDNESDAY = WEEK + timedelta(days=1), WEEK + timedelta(days=2)
MINE = "/profil/heures/?semaine=2026-12-21"


@pytest.fixture
def job(clock, worker, worker_b, bureau):
    """Reçue le vendredi d'avant ; le bureau agit le mardi d'après."""
    clock(at(WEEK - timedelta(days=3)))
    found = factories.planned(bureau, [worker, worker_b], WEEK)
    clock(AFTER_WEEK)
    return found


def _done(action, *args, **kwargs):
    """Le geste, puis ce qui part après l'enregistrement."""
    with TestCase.captureOnCommitCallbacks(execute=True):
        return action(*args, **kwargs)


def _add(job, person, actor, day=TUESDAY, start=17, end=18):
    job.refresh_from_db()
    return _done(
        corrections.add_hours,
        job,
        actor=actor,
        version=job.version,
        worker=person,
        day=day,
        start_time=time(start, 0),
        end_time=time(end, 0),
    )


def _correct(job, entry, actor, day=TUESDAY, start=17, end=19):
    job.refresh_from_db()
    return _done(
        corrections.correct_hours,
        job,
        entry.pk,
        actor=actor,
        version=job.version,
        day=day,
        start_time=time(start, 0),
        end_time=time(end, 0),
    )


def _remove(job, entry, actor):
    job.refresh_from_db()
    return _done(corrections.remove_hours, job, entry.pk, actor=actor, version=job.version)


def _told(person=None):
    found = Notification.objects.filter(kind=Kind.HOURS_CHANGED)
    return list(found.filter(recipient=person) if person else found)


def _text(person) -> str:
    (note,) = _told(person)
    return note.text


# Chaque geste du bureau ------------------------------------------------------------------------


def test_added_corrected_and_removed_hours_are_told_to_the_person_only(
    job, worker, worker_b, bureau, direction, clock
):
    entry = _add(job, worker, bureau)
    assert _text(worker) == "Heures du 22.12.2026 ajoutées par le bureau"
    clock(at(WEEK + timedelta(days=9)))  # un autre jour : une autre notification
    entry = _correct(job, entry, direction)
    assert _told(worker)[0].text == "Heures du 22.12.2026 corrigées par le bureau"
    clock(at(WEEK + timedelta(days=10)))
    _remove(job, entry, bureau)
    assert _told(worker)[0].text == "Heures du 22.12.2026 retirées par le bureau"
    assert {note.recipient for note in _told()} == {worker}


def test_the_notification_opens_the_week_that_changed(job, worker, bureau, login_client):
    _add(job, worker, bureau)
    (note,) = _told(worker)
    assert notifications.rows(worker, [note])[0].url == MINE
    page = login_client(worker).get(MINE)
    assert page.status_code == 200 and "17:00" in page.content.decode()


def test_hours_moved_to_another_day_name_both_days(job, worker, bureau):
    entry = hours_entry(job, worker, TUESDAY, time(17, 0), time(18, 0))
    _correct(job, entry, bureau, day=WEDNESDAY)
    assert _text(worker) == "Heures du 22.12.2026 et du 23.12.2026 corrigées par le bureau"


def test_overtime_noted_or_removed_by_the_office(clock, worker, bureau):
    entry = _done(overtime.add, worker, actor=bureau, day=TUESDAY, minutes=90)
    assert _text(worker) == "Heures supplémentaires du 22.12.2026 notées par le bureau"
    Notification.objects.all().delete()
    _done(overtime.remove, entry.pk, actor=bureau)
    assert _text(worker) == "Heures supplémentaires du 22.12.2026 retirées par le bureau"


def test_a_reopened_week_is_told_a_validated_one_is_not(clock, worker, direction):
    _done(weeks.validate, [worker.pk], WEEK, actor=direction)
    assert _told() == []
    assert _done(weeks.reopen, worker.pk, WEEK, actor=direction) is None
    assert _text(worker) == "Semaine du 21.12.2026 au 27.12.2026 rouverte par la Direction"
    (note,) = _told(worker)
    assert notifications.rows(worker, [note])[0].url == MINE


# Une seule notification par jour -----------------------------------------------------------------


def test_several_changes_of_one_day_are_one_notification(
    job,
    worker,
    bureau,
    clock,
    push_service,  # noqa: F811
):
    phone = Phone(worker)
    entry = _add(job, worker, bureau)
    notifications_read = Notification.objects.filter(recipient=worker)
    notifications_read.update(read_at=timezone.now())  # lue entre-temps
    clock(at(WEEK + timedelta(days=8), 17))
    entry = _correct(job, entry, bureau)
    _add(job, worker, bureau, day=WEDNESDAY)
    (note,) = _told(worker)
    assert note.text == "Heures du 23.12.2026 ajoutées par le bureau (et 2 autres changements)"
    assert note.count == 3 and note.read_at is None  # de nouveau à lire, en tête de la cloche
    assert note.created_at == timezone.now()
    assert len(push_service.calls) == 1  # le téléphone n'a sonné qu'une fois
    sent = phone.read(push_service.calls[0])
    assert sent["body"] == "Vos heures ont changé"


def test_the_next_day_is_another_notification(job, worker, bureau, clock, push_service):  # noqa: F811
    Phone(worker)
    clock(at(WEEK + timedelta(days=8), 23, 50))
    _add(job, worker, bureau)
    clock(at(WEEK + timedelta(days=9), 0, 10))
    _add(job, worker, bureau, day=WEDNESDAY)
    assert [note.text for note in _told(worker)] == [
        "Heures du 23.12.2026 ajoutées par le bureau",
        "Heures du 22.12.2026 ajoutées par le bureau",
    ]
    assert len(push_service.calls) == 2


@pytest.mark.django_db(transaction=True)
def test_two_changes_at_the_same_time_are_one_line(clock, worker, bureau):
    change = notify.HoursChange(worker.pk, TUESDAY, "Heures du 22.12.2026 corrigées par le bureau")

    def tell():
        return notifications.notify_hours_changed(change, bureau)

    race(tell, tell)
    (note,) = _told(worker)
    assert note.count == 2


# Personne à prévenir ----------------------------------------------------------------------------


def test_nobody_is_told_of_their_own_gestures(job, worker, worker_b, bureau, login_client):
    """Ses heures au terrain, celles qu'il note pour son collègue sur place, et le bureau qui
    intervient et corrige les siennes."""
    _done(
        fieldwork.record_hours,
        job,
        actor=worker,
        token=uuid4(),
        workers=[worker, worker_b],
        day=TUESDAY,
        start_time=time(17, 0),
        end_time=time(18, 0),
    )
    _done(overtime.add, worker, actor=worker, day=TUESDAY, minutes=30)
    bureau.is_field_worker = True
    bureau.save(update_fields=["is_field_worker"])
    entered(bureau)
    mine = hours_entry(job, bureau, TUESDAY, time(17, 0), time(18, 0))
    _remove(job, mine, bureau)
    _done(overtime.add, bureau, actor=bureau, day=TUESDAY, minutes=30)
    assert _told() == []


def test_nothing_for_a_refused_change(job, worker, bureau, direction):
    """Semaine validée, fiche changée entre-temps, correction qui ne change rien."""
    entry = hours_entry(job, worker, TUESDAY, time(17, 0), time(18, 0))
    assert _correct(job, entry, bureau, end=18) is None
    with pytest.raises(ValidationError):
        _done(corrections.remove_hours, job, entry.pk, actor=bureau, version=job.version - 1)
    _done(weeks.validate, [worker.pk], WEEK, actor=direction)
    for gesture in (
        lambda: _add(job, worker, bureau, day=WEDNESDAY),
        lambda: _correct(job, entry, bureau),
        lambda: _remove(job, entry, bureau),
        lambda: _done(overtime.add, worker, actor=bureau, day=TUESDAY, minutes=30),
    ):
        with pytest.raises(ValidationError):
            gesture()
    assert _told() == []
    assert TimeEntry.objects.filter(removed_at__isnull=False).count() == 0


def test_a_person_who_left_is_not_told(job, worker, bureau):
    entry = hours_entry(job, worker, TUESDAY, time(17, 0), time(18, 0))
    worker.is_active = False
    worker.save(update_fields=["is_active"])
    _remove(job, entry, bureau)
    assert _told() == []


# Ce qui se lit, et par qui ------------------------------------------------------------------------


def test_the_device_reads_neither_name_nor_day(job, worker, bureau):
    _add(job, worker, bureau)
    sent = push.payload_for(_told(worker)[0]).decode()
    assert json.loads(sent)["body"] == "Vos heures ont changé"
    for secret in (worker.first_name, worker.last_name, "22.12", job.number):
        assert secret not in sent


def test_a_colleague_never_reads_it(job, worker, worker_b, bureau, login_client):
    _add(job, worker, bureau)
    (note,) = _told(worker)
    client = login_client(worker_b)
    assert "ajoutées par le bureau" not in client.get("/notifications/").content.decode()
    assert client.get(f"/notifications/{note.pk}/").status_code == 404


def test_no_link_once_the_person_no_longer_intervenes(job, worker, bureau):
    _add(job, worker, bureau)
    worker.is_field_worker = False
    worker.role = Role.BUREAU
    worker.save(update_fields=["is_field_worker", "role"])
    (note,) = _told(worker)
    assert notifications.rows(worker, [note])[0].url == ""


def test_a_failing_listener_never_breaks_the_correction(job, worker, bureau, caplog):
    def broken(change, actor):
        raise RuntimeError("panne fictive")

    notify.register_changes(broken)
    try:
        entry = _add(job, worker, bureau)
    finally:
        notify._change_listeners.remove(broken)
    assert entry.pk and _told(worker)
    assert "notification des heures non créée (RuntimeError)" in caplog.text


def test_the_office_reads_that_the_person_is_told(job, worker, bureau, direction, login_client):
    client = login_client(direction)
    entry = hours_entry(job, worker, TUESDAY, time(17, 0), time(18, 0))
    told = "La personne est prévenue."
    page = client.get(reverse("interventions:hours", args=[job.number])).content.decode()
    assert page.count(told) == 2  # au retrait et à l'ajout
    for address in (
        reverse("interventions:hours_correct", args=[job.number, entry.pk]),
        reverse("timesheets:overtime_add", args=[worker.pk]),
    ):
        assert told in client.get(address).content.decode(), address
    weeks.validate([worker.pk], WEEK, actor=direction)
    reopened = client.post(
        reverse("timesheets:reopen", args=[worker.pk]), {"semaine": "2026-12-21"}, follow=True
    )
    assert told in reopened.content.decode()
