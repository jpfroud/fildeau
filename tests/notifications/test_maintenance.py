"""Entretiens périodiques (spec 014, D-254) : le bureau est prévenu à chaque passage.

Une notification par passage et par type, pour chaque compte actif du bureau et de la
Direction, l'auteur de l'entretien compris ; jamais un technicien. Vers l'appareil, le libellé
seulement : ni objet, ni lieu (FR-007, FR-018, TM-053). Le passage lui-même est couvert par
``tests/maintenance/test_generate.py``.
"""

import json
from datetime import date
from types import SimpleNamespace

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.maintenance import notify
from apps.notifications import push
from apps.notifications import services as notifications
from apps.notifications.maintenance import due_text, failed_text
from apps.notifications.models import KINDS, TO_MAINTENANCE, TO_TO_PLAN, Kind, Notification
from tests import factories

pytestmark = pytest.mark.django_db

SUBJECT = "Détartrage du chauffe-eau"


@pytest.fixture
def committed(django_capture_on_commit_callbacks):
    def run(action, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return action(*args, **kwargs)

    return run


@pytest.fixture
def requests(bureau):
    rule = factories.maintenance_rule(bureau, subject=SUBJECT)
    return [factories.occurrence(rule, rule.first_due).intervention]


def _notes(kind):
    return list(Notification.objects.filter(kind=kind).order_by("recipient_id"))


def test_kinds_targets_and_device_texts():
    assert KINDS[Kind.MAINTENANCE_DUE].target == TO_TO_PLAN
    assert KINDS[Kind.MAINTENANCE_FAILED].target == TO_MAINTENANCE
    assert push.push_text(Kind.MAINTENANCE_DUE, "2027-0001") == "Entretien à planifier"
    assert push.push_text(Kind.MAINTENANCE_FAILED, "") == "Entretien non créé"
    assert not KINDS[Kind.MAINTENANCE_DUE].urgent
    assert not KINDS[Kind.MAINTENANCE_FAILED].urgent


def test_the_database_accepts_the_new_kinds_and_the_old_ones(bureau):
    for kind in Kind.values:
        Notification.objects.create(recipient=bureau, kind=kind, text="Texte fictif")
    with pytest.raises(IntegrityError), transaction.atomic():
        Notification.objects.create(recipient=bureau, kind="later_kind", text="Texte fictif")


def test_texts_for_one_and_several(requests):
    """Pour quand, et l'objet une seule fois : la cloche l'écrit déjà en titre (R08-5, D-779)."""
    one = requests[0]
    assert due_text([one]) == "Entretien à planifier avant le 31.08.2027"
    sooner = SimpleNamespace(due_date=date(2027, 8, 20))
    several = "3 entretiens à planifier, le premier avant le 20.08.2027"
    assert due_text([one, sooner, one]) == several
    rule = factories.maintenance_rule(one.created_by, subject="Contrôle des vannes")
    assert failed_text([rule]) == "Entretien non créé : Contrôle des vannes"
    assert failed_text([rule, rule]) == "2 entretiens non créés"


def test_every_office_account_is_told_once_never_a_worker(
    committed, requests, bureau, direction, technicien, make_user
):
    make_user("bureau.parti", role="bureau", is_active=False)
    committed(notify.requests_created, requests)
    notes = _notes(Kind.MAINTENANCE_DUE)
    # L'auteur de l'entretien (bureau) est prévenu comme les autres : personne n'a fait le geste.
    assert [note.recipient for note in notes] == sorted([bureau, direction], key=lambda u: u.pk)
    assert {note.text for note in notes} == {"Entretien à planifier avant le 31.08.2027"}
    assert {note.intervention_id for note in notes} == {requests[0].pk}


def test_one_request_opens_its_detail_several_open_to_plan(committed, requests, direction):
    committed(notify.requests_created, requests)
    note = Notification.objects.get(recipient=direction)
    assert notifications.rows(direction, [note])[0].url == reverse(
        "interventions:detail", args=[requests[0].number]
    )
    second = factories.occurrence(
        factories.maintenance_rule(requests[0].created_by), requests[0].due_date
    ).intervention
    committed(notify.requests_created, [requests[0], second])
    note = Notification.objects.filter(recipient=direction).order_by("-pk").first()
    assert note.text == "2 entretiens à planifier, le premier avant le 31.08.2027"
    assert note.intervention_id is None
    assert notifications.rows(direction, [note])[0].url == reverse("interventions:list")


def test_the_bell_writes_the_subject_once(committed, requests, direction, login_client):
    """Ce qui est à faire en titre, puis pour quand (constat R08-5)."""
    committed(notify.requests_created, requests)
    page = login_client(direction).get(reverse("notifications:list")).content.decode()
    assert page.count(SUBJECT) == 1
    assert "Entretien à planifier avant le 31.08.2027" in page


def test_a_failure_opens_the_maintenance_list(committed, requests, direction):
    rule = factories.maintenance_rule(requests[0].created_by)
    committed(notify.requests_failed, [rule])
    note = Notification.objects.get(recipient=direction, kind=Kind.MAINTENANCE_FAILED)
    assert notifications.rows(direction, [note])[0].url == reverse("maintenance:list")


def test_no_link_for_someone_who_left_the_office(committed, requests, direction):
    committed(notify.requests_created, requests)
    rule = factories.maintenance_rule(requests[0].created_by)
    committed(notify.requests_failed, [rule])
    direction.role = "technicien"
    direction.save(update_fields=["role"])
    notes = Notification.objects.filter(recipient=direction)
    assert [row.url for row in notifications.rows(direction, notes)] == ["", ""]


def test_the_device_text_names_nothing(committed, requests, direction):
    committed(notify.requests_created, requests)
    note = Notification.objects.get(recipient=direction)
    sent = push.payload_for(note).decode()
    assert json.loads(sent)["body"] == "Entretien à planifier"
    for secret in (SUBJECT, requests[0].location.building.street, requests[0].number):
        assert secret not in sent


def test_the_old_version_reads_the_new_kinds_as_unknown(committed, requests, direction):
    """Retour arrière (D-270) : la version d'avant ne connaît pas ces types ; elle lit le texte
    enregistré, sans lien. Simulé en retirant les deux types de la table le temps du test."""
    committed(notify.requests_created, requests)
    saved = {kind: KINDS.pop(kind) for kind in (Kind.MAINTENANCE_DUE, Kind.MAINTENANCE_FAILED)}
    try:
        note = Notification.objects.get(recipient=direction)
        assert notifications.rows(direction, [note])[0].url == ""
        assert push.push_text(note.kind, "") == ""
    finally:
        KINDS.update(saved)
