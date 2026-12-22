"""Notifications des heures (lot F6, spec 015, research.md R8, FR-029).

Une demande de correction prévient chaque compte actif de la Direction ; la réponse prévient
la personne ; jamais l'auteur du geste. À la cloche, le prénom et l'initiale et le jour ; vers
l'appareil, le libellé seulement : ni nom, ni message, ni réponse. Jamais urgentes. Lien vers
les demandes (Direction) ou « Mes heures » (personne qui intervient encore), sinon aucun.
"""

import json

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.interventions.planning import monday_of
from apps.notifications import push
from apps.notifications import services as notifications
from apps.notifications.models import KINDS, TO_HOURS_REVIEW, TO_MY_HOURS, Kind, Notification
from apps.timesheets import corrections, notify

pytestmark = pytest.mark.django_db

MESSAGE = "Chronomètre oublié : fin à 17 h 30, détail fictif."
ANSWER = "Corrigé, réponse fictive."


@pytest.fixture
def committed(django_capture_on_commit_callbacks):
    def run(action, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return action(*args, **kwargs)

    return run


@pytest.fixture
def asked(committed, direction, technicien):
    """Une demande du technicien, la Direction déjà là."""
    return committed(corrections.create, technicien, day=timezone.localdate(), message=MESSAGE)


def _notes(kind):
    return list(Notification.objects.filter(kind=kind).order_by("recipient_id"))


def test_kinds_targets_and_device_texts():
    assert KINDS[Kind.HOURS_REQUEST].target == TO_HOURS_REVIEW
    assert KINDS[Kind.HOURS_ANSWER].target == TO_MY_HOURS
    assert push.push_text(Kind.HOURS_REQUEST, "") == "Demande de correction des heures"
    assert push.push_text(Kind.HOURS_ANSWER, "") == "Réponse à votre demande de correction"
    assert not KINDS[Kind.HOURS_REQUEST].urgent
    assert not KINDS[Kind.HOURS_ANSWER].urgent


def test_the_database_accepts_the_new_kinds_and_the_old_ones(bureau):
    """Migration 0006 : la contrainte du type admet les types des lots F14 et F6."""
    for kind in Kind.values:
        Notification.objects.create(recipient=bureau, kind=kind, text="Texte fictif")
    assert {"maintenance_due", "hours_request", "hours_answer"} <= set(Kind.values)
    with pytest.raises(IntegrityError), transaction.atomic():
        Notification.objects.create(recipient=bureau, kind="later_kind", text="Texte fictif")


def test_a_request_tells_every_active_direction_account(
    committed, direction, bureau, technicien, make_user
):
    other = make_user("direction.deux", role="direction")
    make_user("direction.partie", role="direction", is_active=False)
    committed(corrections.create, technicien, day=timezone.localdate(), message=MESSAGE)
    notes = _notes(Kind.HOURS_REQUEST)
    assert [note.recipient for note in notes] == sorted([direction, other], key=lambda u: u.pk)
    day = f"{timezone.localdate():%d.%m.%Y}"
    assert {note.text for note in notes} == {
        f"Demande de correction des heures : {notifications.name_of(technicien)}, {day}"
    }
    assert not Notification.objects.filter(recipient__in=[bureau, technicien]).exists()


def test_the_answer_tells_the_person_only(committed, asked, direction, technicien):
    committed(corrections.answer, asked.pk, actor=direction, text=ANSWER)
    notes = _notes(Kind.HOURS_ANSWER)
    assert [note.recipient for note in notes] == [technicien]
    assert notes[0].text == (
        f"Réponse à votre demande de correction : {timezone.localdate():%d.%m.%Y}"
    )


def test_a_withdrawal_tells_nobody(committed, asked, technicien):
    before = Notification.objects.count()
    committed(corrections.withdraw, asked.pk, actor=technicien)
    assert Notification.objects.count() == before


def test_neither_name_nor_message_goes_to_the_device(committed, asked, direction, technicien):
    committed(corrections.answer, asked.pk, actor=direction, text=ANSWER)
    for note, body in (
        (_notes(Kind.HOURS_REQUEST)[0], "Demande de correction des heures"),
        (_notes(Kind.HOURS_ANSWER)[0], "Réponse à votre demande de correction"),
    ):
        sent = push.payload_for(note).decode()
        assert json.loads(sent)["body"] == body
        for secret in (MESSAGE, ANSWER, technicien.first_name, technicien.last_name):
            assert secret not in sent


def test_links_while_the_page_is_reachable(committed, asked, direction, technicien):
    committed(corrections.answer, asked.pk, actor=direction, text=ANSWER)
    note = _notes(Kind.HOURS_REQUEST)[0]
    assert notifications.rows(direction, [note])[0].url == reverse("timesheets:requests")
    note = _notes(Kind.HOURS_ANSWER)[0]
    # Constat R42-4 : la semaine du jour corrigé, pas la semaine en cours.
    week = f"?semaine={monday_of(asked.day):%Y-%m-%d}"
    assert notifications.rows(technicien, [note])[0].url == reverse("timesheets:mine") + week


def test_no_link_once_the_access_is_lost(committed, asked, direction, technicien):
    committed(corrections.answer, asked.pk, actor=direction, text=ANSWER)
    direction.role = "bureau"
    direction.save(update_fields=["role"])
    technicien.is_field_worker = False
    technicien.save(update_fields=["is_field_worker"])
    request_note = _notes(Kind.HOURS_REQUEST)[0]
    answer_note = _notes(Kind.HOURS_ANSWER)[0]
    assert notifications.rows(direction, [request_note])[0].url == ""
    assert notifications.rows(technicien, [answer_note])[0].url == ""


def test_a_failing_listener_never_breaks_the_request(committed, technicien, caplog):
    def broken(request, event, actor):
        raise RuntimeError("panne fictive")

    notify.register(broken)
    try:
        item = committed(corrections.create, technicien, day=timezone.localdate(), message=MESSAGE)
    finally:
        notify._listeners.remove(broken)
    assert item.pk
    assert "notification des heures non créée (RuntimeError)" in caplog.text


def test_the_old_version_reads_the_new_kinds_as_unknown(committed, asked, direction):
    """Retour arrière (D-270) : la version d'avant lit le texte enregistré, sans lien."""
    saved = {kind: KINDS.pop(kind) for kind in (Kind.HOURS_REQUEST, Kind.HOURS_ANSWER)}
    try:
        note = _notes(Kind.HOURS_REQUEST)[0]
        assert notifications.rows(direction, [note])[0].url == ""
        assert push.push_text(note.kind, "") == ""
    finally:
        KINDS.update(saved)
