"""Contrôle et facturation par le bureau : transitions, référence, motif et journal (T144).

US5-2, US5-3, US5-6, US5-9 ; FR-041, FR-043, FR-045 (rien n'est supprimé, B-77), FR-047 ;
CA-6 (journal : qui, quand, l'élément, avant et après) ; D-044 à D-046, D-048.
"""

import threading
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions import billing, fieldwork, photos, services
from apps.interventions.models import (
    Assignment,
    Attachment,
    Intervention,
    MaterialLine,
    Status,
    TimeEntry,
)
from apps.interventions.planning import Appointment
from tests import factories, field_ends, files

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
MONDAY = date(2026, 12, 14)
TODAY = date(2026, 12, 16)

SOURCES = {
    billing.INVOICE: ("terminee",),
    billing.CORRECT_REFERENCE: ("facturee",),
    billing.NOT_BILLABLE: ("terminee",),
    billing.BACK_TO_COMPLETED: ("facturee", "non_facturable"),
    billing.COMPLETE: ("planifiee", "en_cours", "a_poursuivre"),
    billing.REOPEN: ("terminee",),
    billing.CANCEL: ("a_planifier", "planifiee", "en_cours", "a_poursuivre"),
    billing.REACTIVATE: ("annulee",),
}
TARGET = {
    billing.INVOICE: "facturee",
    billing.CORRECT_REFERENCE: "facturee",
    billing.NOT_BILLABLE: "non_facturable",
    billing.BACK_TO_COMPLETED: "terminee",
    billing.COMPLETE: "terminee",
    billing.REOPEN: "en_cours",
    billing.CANCEL: "annulee",
    billing.REACTIVATE: "a_planifier",
}
DETAILS = {
    billing.INVOICE: {"reference": "FA-1001"},
    billing.CORRECT_REFERENCE: {"reference": "FA-1002"},
    billing.NOT_BILLABLE: {"reason": "Garantie du chauffe-eau"},
    billing.CANCEL: {"reason": "Demande retirée par la régie"},
}
ALLOWED = [(action, source) for action, sources in SOURCES.items() for source in sources]
REFUSED = [
    (action, status)
    for action, sources in SOURCES.items()
    for status in Status.values
    if status not in sources
]


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: TODAY)


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def planned(bureau, technicien):
    intervention = factories.planned(bureau, [technicien], MONDAY)
    Intervention.objects.filter(pk=intervention.pk).update(
        created_at=datetime(2026, 12, 10, 9, tzinfo=ZURICH)
    )
    intervention.refresh_from_db()
    return intervention


def _at(intervention, status):
    factories.force_status(intervention, status)
    intervention.refresh_from_db()
    return intervention


@pytest.fixture
def completed(planned):
    return _at(planned, "terminee")


def _apply(intervention, action, actor, *, version=None, **details):
    intervention.refresh_from_db()
    return billing.apply(
        intervention,
        action,
        actor=actor,
        version=intervention.version if version is None else version,
        **details,
    )


def _journal(intervention, action=None):
    entries = AuditEntry.objects.filter(object_type="intervention", object_id=str(intervention.pk))
    if action:
        entries = entries.filter(action=action)
    return list(entries.order_by("pk"))


def _state(intervention):
    intervention.refresh_from_db()
    return (
        intervention.status,
        intervention.version,
        intervention.invoice_ref,
        intervention.closing_reason,
    )


# Transitions --------------------------------------------------------------------------------


@pytest.mark.parametrize(("action", "source"), ALLOWED)
def test_each_transition_from_its_statuses(planned, bureau, action, source):
    _at(planned, source)
    version = planned.version
    outcome = _apply(planned, action, bureau, **DETAILS.get(action, {}))
    planned.refresh_from_db()
    assert outcome.changed
    assert planned.status == TARGET[action]
    assert planned.version == version + 1
    assert bool(planned.invoice_ref) == (planned.status == Status.FACTUREE)
    assert bool(planned.closing_reason) == (planned.status in ("non_facturable", "annulee"))


@pytest.mark.parametrize(("action", "status"), REFUSED)
def test_each_transition_is_refused_from_other_statuses(planned, bureau, action, status):
    _at(planned, status)
    before, journal = _state(planned), len(_journal(planned))
    with pytest.raises(ValidationError, match="n'est pas possible"):
        _apply(planned, action, bureau, **DETAILS.get(action, {}))
    assert _state(planned) == before
    assert len(_journal(planned)) == journal


@pytest.mark.parametrize("status", Status.values)
def test_offered_actions_are_exactly_the_allowed_ones(status):
    offered = {transition.action for transition in billing.actions_for(status)}
    assert offered == {action for action, sources in SOURCES.items() if status in sources}


def test_unknown_action_is_refused(completed, bureau):
    before = _state(completed)
    with pytest.raises(ValidationError):
        _apply(completed, "delete", bureau)
    assert _state(completed) == before


def test_direction_makes_the_same_changes(completed, direction):
    _apply(completed, billing.INVOICE, direction, reference="FA-7")
    _apply(completed, billing.BACK_TO_COMPLETED, direction)
    _apply(completed, billing.NOT_BILLABLE, direction, reason="Geste commercial")
    assert _state(completed)[0] == Status.NON_FACTURABLE


@pytest.mark.parametrize("actor_name", ["technicien", "inactive_office"])
def test_accounts_outside_the_office_are_refused_by_the_service(
    completed, request, make_user, actor_name
):
    if actor_name == "technicien":
        actor = request.getfixturevalue("technicien")
    else:
        actor = make_user("ancien.bureau", role="bureau", is_active=False)
    before = _state(completed)
    with pytest.raises(PermissionDenied):
        _apply(completed, billing.INVOICE, actor, reference="FA-1")
    assert _state(completed) == before
    assert not _journal(completed, "intervention.update")


# Référence de la facture --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("FA-2026-0042", "FA-2026-0042"),
        ("  re 12 /   3  ", "re 12 / 3"),
        ("2026.12_7#A", "2026.12_7#A"),
        ("Réf-12", "Réf-12"),
        ("x" * 40, "x" * 40),
    ],
)
def test_reference_is_kept_as_typed_without_extra_spaces(completed, bureau, typed, kept):
    _apply(completed, billing.INVOICE, bureau, reference=typed)
    completed.refresh_from_db()
    assert completed.invoice_ref == kept


@pytest.mark.parametrize(
    "typed",
    ["", "   ", "-12", "=SOMME(A1)", "+41 79", "@facture", "FA;12", "<b>12</b>", "x" * 41],
)
def test_invalid_references_are_refused(completed, bureau, typed):
    before = _state(completed)
    with pytest.raises(ValidationError):
        _apply(completed, billing.INVOICE, bureau, reference=typed)
    assert _state(completed) == before


def test_duplicate_reference_is_allowed_and_signalled(bureau, technicien):
    first = factories.planned(bureau, [technicien], MONDAY)
    second = factories.planned(bureau, [technicien], MONDAY, "apres_midi")
    third = factories.planned(bureau, [technicien], MONDAY, "journee")
    for intervention in (first, second, third):
        _at(intervention, "terminee")
    assert _apply(first, billing.INVOICE, bureau, reference="FA-77").duplicates == ()
    outcome = _apply(third, billing.INVOICE, bureau, reference="fa-77")
    assert outcome.duplicates == (first.number,)
    outcome = _apply(second, billing.INVOICE, bureau, reference="FA-77")
    assert outcome.duplicates == (first.number, third.number)
    assert {i.invoice_ref for i in Intervention.objects.all()} == {"FA-77", "fa-77"}


def test_wrong_reference_is_corrected_and_journaled(completed, bureau, direction):
    _apply(completed, billing.INVOICE, bureau, reference="FA-1OO")
    version = _state(completed)[1]
    _apply(completed, billing.CORRECT_REFERENCE, direction, reference="FA-100")
    completed.refresh_from_db()
    assert (completed.status, completed.invoice_ref) == (Status.FACTUREE, "FA-100")
    assert completed.version == version + 1
    [entry] = [e for e in _journal(completed, "intervention.update") if e.actor == direction]
    assert (entry.field, entry.old_value, entry.new_value) == ("invoice_ref", "FA-1OO", "FA-100")
    assert [e.new_value for e in _journal(completed, "intervention.status")][-1] == "Facturée"


def test_same_reference_changes_nothing(completed, bureau):
    _apply(completed, billing.INVOICE, bureau, reference="FA-5")
    before, journal = _state(completed), len(_journal(completed))
    outcome = _apply(completed, billing.CORRECT_REFERENCE, bureau, reference=" FA-5 ")
    assert not outcome.changed
    assert _state(completed) == before
    assert len(_journal(completed)) == journal


def test_clearing_the_reference_brings_it_back_to_invoice(completed, bureau):
    _apply(completed, billing.INVOICE, bureau, reference="FA-9")
    _apply(completed, billing.BACK_TO_COMPLETED, bureau)
    completed.refresh_from_db()
    assert (completed.status, completed.invoice_ref) == (Status.TERMINEE, "")
    status, reference = _journal(completed)[-2:]
    assert (status.field, status.old_value, status.new_value) == (
        "status",
        "Facturée",
        "Terminée",
    )
    assert (reference.field, reference.old_value, reference.new_value) == (
        "invoice_ref",
        "FA-9",
        "",
    )


# Motifs -------------------------------------------------------------------------------------


@pytest.mark.parametrize("action", [billing.NOT_BILLABLE, billing.CANCEL])
@pytest.mark.parametrize("reason", ["", "   \n  ", "x" * 1001])
def test_reason_is_required_and_bounded(planned, bureau, action, reason):
    _at(planned, "terminee" if action == billing.NOT_BILLABLE else "planifiee")
    before = _state(planned)
    with pytest.raises(ValidationError):
        _apply(planned, action, bureau, reason=reason)
    assert _state(planned) == before


def test_reason_keeps_its_lines(completed, bureau):
    _apply(completed, billing.NOT_BILLABLE, bureau, reason="  Garantie.\r\nVoir la régie.  ")
    completed.refresh_from_db()
    assert completed.closing_reason == "Garantie.\nVoir la régie."


def test_not_billable_and_back_are_journaled(completed, bureau):
    _apply(completed, billing.NOT_BILLABLE, bureau, reason="Garantie")
    status, reason = _journal(completed)[-2:]
    assert (status.action, status.old_value, status.new_value) == (
        "intervention.status",
        "Terminée",
        "Non facturable",
    )
    assert (reason.action, reason.field, reason.old_value, reason.new_value) == (
        "intervention.update",
        "closing_reason",
        "",
        "Garantie",
    )
    assert status.actor == reason.actor == bureau
    _apply(completed, billing.BACK_TO_COMPLETED, bureau)
    completed.refresh_from_db()
    assert (completed.status, completed.closing_reason) == (Status.TERMINEE, "")
    assert _journal(completed)[-1].old_value == "Garantie"


# Annulation et réactivation -----------------------------------------------------------------


def _worked(intervention, technicien):
    """Heures, matériel, photo et démarrage du terrain sur l'intervention."""
    fieldwork.start(intervention, actor=technicien, token=uuid.uuid4())
    fieldwork.record_hours(
        intervention,
        actor=technicien,
        token=uuid.uuid4(),
        day=MONDAY,
        workers=[technicien],
        duration_minutes=90,
    )
    fieldwork.add_material(
        intervention, actor=technicien, token=uuid.uuid4(), quantity=1, unit="pce", label="Joint"
    )
    photo = photos.reduce(files.image("evier.jpg", "JPEG", (32, 24)))
    fieldwork.add_photos(intervention, [photo], actor=technicien, token=uuid.uuid4())
    intervention.refresh_from_db()


def test_cancelling_deletes_nothing(planned, bureau, technicien):
    _worked(planned, technicien)
    appointment = Appointment.of(planned)
    _apply(planned, billing.CANCEL, bureau, reason="Doublon d'une autre demande")
    planned.refresh_from_db()
    assert planned.status == Status.ANNULEE
    assert Appointment.of(planned) == appointment
    assert Assignment.objects.filter(intervention=planned).count() == 1
    assert TimeEntry.objects.filter(intervention=planned, removed_at__isnull=True).count() == 1
    assert MaterialLine.objects.filter(intervention=planned, removed_at__isnull=True).count() == 1
    assert Attachment.objects.filter(intervention=planned, removed_at__isnull=True).count() == 1
    assert Intervention.objects.filter(pk=planned.pk).exists()


@pytest.mark.parametrize("action", [billing.CANCEL, billing.COMPLETE])
def test_cancelling_or_completing_clears_the_starts(planned, bureau, technicien, action):
    fieldwork.start(planned, actor=technicien, token=uuid.uuid4())
    assert Assignment.objects.get(intervention=planned).started_at is not None
    _apply(planned, action, bureau, **DETAILS.get(action, {}))
    assert Assignment.objects.get(intervention=planned).started_at is None


def test_reactivating_keeps_appointment_and_workers(planned, bureau, technicien):
    appointment = Appointment.of(planned)
    _apply(planned, billing.CANCEL, bureau, reason="Locataire absent")
    _apply(planned, billing.REACTIVATE, bureau)
    planned.refresh_from_db()
    assert (planned.status, planned.closing_reason) == (Status.A_PLANIFIER, "")
    assert Appointment.of(planned) == appointment
    assert list(planned.assignments.values_list("worker", flat=True)) == [technicien.pk]
    status, reason = _journal(planned)[-2:]
    assert (status.old_value, status.new_value) == ("Annulée", "À planifier")
    assert (reason.field, reason.old_value, reason.new_value) == (
        "closing_reason",
        "Locataire absent",
        "",
    )


def test_cancelled_intervention_disappears_for_the_technician(planned, bureau, technicien):
    from apps.interventions.access import interventions_assigned_to

    assert interventions_assigned_to(technicien).filter(pk=planned.pk).exists()
    _apply(planned, billing.CANCEL, bureau, reason="Annulée par la régie")
    assert not interventions_assigned_to(technicien).filter(pk=planned.pk).exists()


def test_office_completion_and_reopening(planned, bureau, technicien):
    _apply(planned, billing.COMPLETE, bureau)
    planned.refresh_from_db()
    assert planned.status == Status.TERMINEE
    assert _journal(planned, "intervention.status")[-1].old_value == "Planifiée"
    _apply(planned, billing.REOPEN, bureau)
    planned.refresh_from_db()
    assert planned.status == Status.EN_COURS
    # L'intervenant peut de nouveau saisir (D-044).
    fieldwork.record_hours(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        day=MONDAY,
        workers=[technicien],
        duration_minutes=30,
    )
    assert TimeEntry.objects.filter(intervention=planned).count() == 1


def test_completing_a_to_continue_keeps_its_reason(planned, bureau):
    _at(planned, "a_poursuivre")
    _apply(planned, billing.COMPLETE, bureau)
    planned.refresh_from_db()
    assert planned.status == Status.TERMINEE
    assert planned.continue_reason_kind == "autre"


# Versions -----------------------------------------------------------------------------------


def test_stale_version_changes_nothing(completed, bureau, direction):
    seen = completed.version
    _apply(completed, billing.INVOICE, direction, version=seen, reference="FA-1")
    before, journal = _state(completed), len(_journal(completed))
    with pytest.raises(services.StaleVersionError):
        _apply(completed, billing.NOT_BILLABLE, bureau, version=seen, reason="Garantie")
    with pytest.raises(services.StaleVersionError):
        _apply(completed, billing.CORRECT_REFERENCE, bureau, version=seen, reference="FA-2")
    assert _state(completed) == before
    assert len(_journal(completed)) == journal


def test_a_field_change_makes_the_office_form_stale(planned, bureau, technicien):
    seen = planned.version
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4())
    with pytest.raises(services.StaleVersionError):
        _apply(planned, billing.CANCEL, bureau, version=seen, reason="Doublon")
    assert _state(planned)[0] == Status.TERMINEE


def test_journal_entries_are_written_now_by_the_actor(completed, bureau):
    start = timezone.now()
    _apply(completed, billing.INVOICE, bureau, reference="FA-3")
    for entry in _journal(completed)[-2:]:
        assert entry.actor == bureau
        assert entry.at >= start
        assert entry.object_type == "intervention"


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_changes_never_overwrite(bureau, direction, technicien):
    intervention = _at(factories.planned(bureau, [technicien], MONDAY), "terminee")
    seen = intervention.version
    barrier = threading.Barrier(2)
    outcomes, errors = [], []

    def change(actor, action, details):
        try:
            barrier.wait(timeout=10)
            billing.apply(
                Intervention.objects.get(pk=intervention.pk),
                action,
                actor=actor,
                version=seen,
                **details,
            )
            outcomes.append("enregistré")
        except services.StaleVersionError:
            outcomes.append("refusé")
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    threads = [
        threading.Thread(target=change, args=(bureau, billing.INVOICE, {"reference": "FA-1"})),
        threading.Thread(
            target=change, args=(direction, billing.NOT_BILLABLE, {"reason": "Garantie"})
        ),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert sorted(outcomes) == ["enregistré", "refusé"]
    intervention.refresh_from_db()
    assert intervention.version == seen + 1
    assert intervention.status in (Status.FACTUREE, Status.NON_FACTURABLE)
    changes = AuditEntry.objects.filter(
        action="intervention.status", object_id=str(intervention.pk), old_value="Terminée"
    )
    assert changes.count() == 1
