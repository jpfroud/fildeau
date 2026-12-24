"""Notifications des congés (spec 004, T021 ; D-188, D-215) : demande et annulation vers la
Direction, décisions vers l'employé ; jamais l'auteur, jamais la remarque ni le motif.
"""

import json
import logging
from datetime import timedelta

import pytest
from django.urls import reverse

from apps.notifications import push, services
from apps.notifications.models import Notification
from apps.staff import leave
from tests.staff.conftest import leave_data, next_monday

pytestmark = pytest.mark.django_db


@pytest.fixture
def monday():
    return next_monday()


@pytest.fixture
def committed(django_capture_on_commit_callbacks):
    """Les notifications des congés partent après la validation (D-188)."""

    def run(action, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return action(*args, **kwargs)

    return run


def _device(note) -> str:
    """Ce que l'écran verrouillé affiche."""
    return json.loads(push.payload_for(note).decode())["body"]


def _texts(user) -> list[str]:
    notes = Notification.objects.filter(recipient=user).order_by("pk")
    return list(notes.values_list("text", flat=True))


def test_a_request_goes_to_the_direction_without_the_note(
    committed, direction, bureau, technicien, monday
):
    data = leave_data(monday, monday + timedelta(days=4)) | {"note": "Mariage de ma sœur"}
    item = committed(leave.request_leave, data, actor=technicien)
    friday = monday + timedelta(days=4)
    assert _texts(direction) == [
        f"Nouvelle demande de congé : Tom T., du {monday:%d.%m.%Y} au {friday:%d.%m.%Y}"
    ]
    assert _texts(bureau) == []
    assert _texts(technicien) == []
    note = Notification.objects.get(recipient=direction)
    assert note.leave == item
    assert services.rows(direction, [note])[0].url == reverse("staff:leave")
    assert not Notification.objects.filter(text__contains="Mariage").exists()


def test_decisions_go_to_the_employee(committed, direction, technicien, monday):
    first = committed(leave.request_leave, leave_data(monday), actor=technicien)
    committed(leave.accept, first.pk, actor=direction)
    second = committed(
        leave.request_leave,
        leave_data(monday + timedelta(days=7), period="matin"),
        actor=technicien,
    )
    committed(leave.refuse, second.pk, actor=direction, note="Trop de monde absent")
    committed(leave.withdraw, first.pk, actor=direction, note="Chantier imprévu")
    later = monday + timedelta(days=7)
    assert _texts(technicien) == [
        f"Votre congé est accepté : le {monday:%d.%m.%Y}",
        f"Votre congé est refusé : le {later:%d.%m.%Y} (matin)",
        f"Votre congé est retiré : le {monday:%d.%m.%Y}",
    ]
    assert not Notification.objects.filter(text__contains="monde").exists()
    # Constat R44-2 : l'alerte ouvre l'année du congé (fin décembre, le suivant est en janvier).
    notes = list(Notification.objects.filter(recipient=technicien).order_by("pk"))
    years = [first.start_date.year, second.start_date.year, first.start_date.year]
    assert [row.url for row in services.rows(technicien, notes)] == [
        f"{reverse('staff:my_leave')}?annee={year}" for year in years
    ]
    # Constat R46-6 (D-641) : un motif facultatif au retrait, lu sur « Mes congés », jamais
    # dans une notification.
    first.refresh_from_db()
    assert first.decision_note == "Chantier imprévu"
    assert not Notification.objects.filter(text__contains="imprévu").exists()
    # Constats R44-3 et R46-6 (D-641) : le téléphone dit le geste, jamais les dates ni le motif.
    assert [_device(note) for note in notes] == [
        "Réponse à votre demande de congé",
        "Réponse à votre demande de congé",
        "Votre congé a été retiré",
    ]


def test_an_added_leave_and_a_cancelled_request(committed, direction, technicien, monday):
    committed(leave.add_leave, technicien, leave_data(monday), actor=direction)
    assert _texts(technicien) == [f"Un congé vous a été ajouté : le {monday:%d.%m.%Y}"]
    # Constat R44-3 (D-641) : pas « Réponse à votre demande », il n'y en a pas eu.
    assert _device(Notification.objects.get(recipient=technicien)) == "Un congé vous a été ajouté"
    later = monday + timedelta(days=14)
    item = committed(leave.request_leave, leave_data(later), actor=technicien)
    committed(leave.cancel, item.pk, actor=technicien)
    assert _texts(direction)[-1] == f"Congé annulé : Tom T., le {later:%d.%m.%Y}"
    assert len(_texts(technicien)) == 1


def test_the_direction_is_not_told_of_its_own_request(committed, direction, make_user, monday):
    other = make_user("direction.b.test", role="direction", first_name="Dora", last_name="Deux")
    committed(leave.request_leave, leave_data(monday), actor=direction)
    assert _texts(direction) == []
    assert _texts(other) == [f"Nouvelle demande de congé : Dana D., le {monday:%d.%m.%Y}"]


def test_a_failed_notification_keeps_the_leave(
    committed, direction, technicien, monday, monkeypatch, caplog
):
    def broken(*args, **kwargs):
        raise RuntimeError("panne")

    monkeypatch.setattr(services, "notify", broken)
    with caplog.at_level(logging.ERROR, logger="apps.staff.notify"):
        item = committed(leave.request_leave, leave_data(monday), actor=technicien)
    item.refresh_from_db()
    assert item.status == "pending"
    assert "notification de congé non créée (RuntimeError)" in caplog.text
    assert not Notification.objects.exists()
