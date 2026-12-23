"""Absence notée au planning pour un jour à venir (constat R28-11, D-642).

La sorte « Congé » est réutilisée : la cloche dit « Votre absence est ajoutée : le … », jamais le
motif ; l'appareil « Absence ajoutée » ; le lien ouvre la semaine de ce jour. Une seule alerte
par enregistrement, jamais à l'auteur du geste ni pour un jour passé ; de même au retrait.
"""

import json
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions.models import Absence
from apps.interventions.planning import monday_of
from apps.notifications import push, services
from apps.notifications.models import Kind, Notification
from apps.staff import leave
from tests.staff.conftest import leave_data, next_monday

pytestmark = pytest.mark.django_db


@pytest.fixture
def committed(django_capture_on_commit_callbacks):
    """Les alertes partent après la validation."""

    def run(action, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return action(*args, **kwargs)

    return run


def _form(person, day, **data) -> dict:
    return {
        "worker": person.pk,
        "start_date": f"{day:%Y-%m-%d}",
        "end_date": "",
        "period": "matin",
        "reason": "formation",
    } | data


def _notes(user) -> list[Notification]:
    return list(Notification.objects.filter(recipient=user).order_by("pk"))


def _device(note) -> str:
    """Ce que l'écran verrouillé affiche."""
    return json.loads(push.payload_for(note).decode())["body"]


def test_an_absence_to_come_is_told_without_its_reason(committed, login_client, bureau, technicien):
    day = next_monday()
    committed(login_client(bureau).post, reverse("planning:absences"), _form(technicien, day))
    assert Absence.objects.filter(worker=technicien).count() == 1
    [note] = _notes(technicien)
    assert note.kind == Kind.LEAVE_DECISION
    assert note.text == f"Votre absence est ajoutée : le {day:%d.%m.%Y} (matin)"
    assert _device(note) == "Absence ajoutée"
    week = f"{reverse('field:week')}?semaine={monday_of(day):%Y-%m-%d}"
    assert services.rows(technicien, [note])[0].url == week
    assert _notes(bureau) == []
    assert not Notification.objects.filter(text__icontains="formation").exists()


def test_a_removed_absence_is_told_too(committed, login_client, bureau, technicien):
    day = next_monday()
    office = login_client(bureau)
    committed(office.post, reverse("planning:absences"), _form(technicien, day, period="journee"))
    absence = Absence.objects.get(worker=technicien)
    committed(office.post, reverse("planning:absence_remove", args=[absence.pk]))
    notes = _notes(technicien)
    assert [note.text for note in notes] == [
        f"Votre absence est ajoutée : le {day:%d.%m.%Y}",
        f"Votre absence est retirée : le {day:%d.%m.%Y}",
    ]
    assert [_device(note) for note in notes] == ["Absence ajoutée", "Absence retirée"]


def test_nothing_for_a_day_already_gone(committed, login_client, bureau, technicien):
    gone = timezone.localdate() - timedelta(days=1)
    committed(login_client(bureau).post, reverse("planning:absences"), _form(technicien, gone))
    assert Absence.objects.filter(worker=technicien).exists()
    assert _notes(technicien) == []


def test_never_to_the_one_who_records_it(committed, login_client, direction):
    direction.is_field_worker = True
    direction.save(update_fields=["is_field_worker"])
    day = next_monday()
    committed(login_client(direction).post, reverse("planning:absences"), _form(direction, day))
    assert Absence.objects.filter(worker=direction).exists()
    assert _notes(direction) == []


def test_a_leave_keeps_its_single_alert(committed, direction, technicien):
    """L'absence née d'un congé n'ajoute rien : l'alerte du congé suffit."""
    monday = next_monday()
    committed(leave.add_leave, technicien, leave_data(monday), actor=direction)
    assert [note.text for note in _notes(technicien)] == [
        f"Un congé vous a été ajouté : le {monday:%d.%m.%Y}"
    ]
