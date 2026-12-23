"""« Terminer et envoyer le rapport » : le passage signé (F1, US1, FR-007 à FR-018, D-191).

Tout ou rien (FR-008), un passage par envoi (FR-009), la preuve exigée (FR-007, FR-013), le
récapitulatif tel qu'il a été montré (D-193), les lignes couvertes (R1), le journal avec les
empreintes et sans nom ni remarque (R2), les retraits refusés sur le terrain (FR-016).
"""

import json
import uuid
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.http import Http404

from apps.core.models import AuditEntry
from apps.interventions import billing, fieldwork, photos, visits
from apps.interventions.models import (
    Assignment,
    Attachment,
    ContinueReason,
    FieldSubmission,
    Intervention,
    MaterialLine,
    Status,
    TimeEntry,
    Visit,
    VisitOutcome,
    VisitProof,
    VisitSignature,
)
from tests import factories, field_ends, files

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
MONDAY = date(2026, 12, 14)
TODAY = date(2026, 12, 16)
RESCHEDULED = date(2026, 12, 17)
LINE = json.dumps([[[x, 200] for x in range(100, 400, 20)]])
NAME = "Camille Exemple"


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: TODAY)


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def planned(bureau, technicien, technicien_b):
    item = factories.planned(bureau, [technicien, technicien_b], MONDAY)
    Intervention.objects.filter(pk=item.pk).update(
        created_at=datetime(2026, 12, 10, 9, tzinfo=ZURICH)
    )
    item.refresh_from_db()
    return item


def _hours(intervention, actor, start="08:00", end="10:00"):
    return fieldwork.record_hours(
        intervention,
        actor=actor,
        token=uuid.uuid4(),
        day=MONDAY,
        workers=[actor],
        start_time=time.fromisoformat(start),
        end_time=time.fromisoformat(end),
    ).added[0]


def _material(intervention, actor):
    return fieldwork.add_material(
        intervention, actor=actor, token=uuid.uuid4(), quantity="1", unit="pce", label="Joint"
    ).added[0]


def _record(intervention, actor, token=None, reduce=None, **values):
    values.setdefault("outcome", VisitOutcome.TERMINEE)
    values.setdefault("proof", VisitProof.SIGNATURE)
    if values["proof"] == VisitProof.SIGNATURE:
        values.setdefault("signer_name", NAME)
        values.setdefault("strokes", LINE)
    values.setdefault("shown", field_ends.shown(intervention))
    return fieldwork.record_visit(
        intervention,
        reduce or (lambda: None),
        actor=actor,
        token=token or uuid.uuid4(),
        **values,
    )


def _status(intervention):
    intervention.refresh_from_db()
    return intervention.status


def _nothing_recorded(intervention, status=Status.PLANIFIEE):
    assert not Visit.objects.exists() and not VisitSignature.objects.exists()
    assert _status(intervention) == status
    assert not AuditEntry.objects.filter(action="visit.record").exists()


# Trois preuves, deux issues ------------------------------------------------------------------


def test_a_signed_finish_records_the_visit_its_image_and_what_it_covers(planned, technicien):
    entry, line = _hours(planned, technicien), _material(planned, technicien)
    token = uuid.uuid4()
    _record(planned, technicien, token=token, remark="ignorée avec une signature")
    visit = Visit.objects.get()
    assert (visit.outcome, visit.proof, visit.signer_name, visit.remark) == (
        VisitOutcome.TERMINEE,
        VisitProof.SIGNATURE,
        NAME,
        "",
    )
    assert visit.recorded_by == technicien and visit.intervention == planned
    assert _status(planned) == Status.TERMINEE
    image = bytes(visit.signature.image)
    assert image.startswith(b"\x89PNG")
    entry.refresh_from_db()
    line.refresh_from_db()
    assert entry.visit == visit and line.visit == visit
    summary = visits.Summary.from_json(visit.summary)
    assert summary.outcome_line == "Travaux terminés" and summary.total_minutes == 120
    assert summary.recorded == visit.recorded_at.replace(microsecond=0)
    assert FieldSubmission.objects.filter(token=token).exists()


@pytest.mark.parametrize("proof", [VisitProof.ABSENT, VisitProof.REFUS])
@pytest.mark.parametrize("outcome", [VisitOutcome.TERMINEE, VisitOutcome.A_POURSUIVRE])
def test_a_mention_needs_no_signature_and_keeps_an_optional_remark(
    planned, technicien, proof, outcome
):
    reason = {"kind": ContinueReason.AUTRE, "reason": "Revenir avec une échelle"}
    _record(
        planned,
        technicien,
        outcome=outcome,
        proof=proof,
        remark="  Avis   laissé dans la boîte ",
        signer_name="ignoré",
        strokes="ignorés",
        **(reason if outcome == VisitOutcome.A_POURSUIVRE else {}),
    )
    visit = Visit.objects.get()
    assert (visit.proof, visit.signer_name, visit.remark) == (
        proof,
        "",
        "Avis laissé dans la boîte",
    )
    assert not VisitSignature.objects.exists()
    expected = Status.TERMINEE if outcome == VisitOutcome.TERMINEE else Status.A_POURSUIVRE
    assert _status(planned) == expected


def test_a_continued_visit_keeps_a_copy_of_the_reason(planned, technicien):
    _record(
        planned,
        technicien,
        outcome=VisitOutcome.A_POURSUIVRE,
        kind=ContinueReason.ACCES_IMPOSSIBLE,
        access="cle_indisponible",
        reason="Concierge absent",
    )
    visit = Visit.objects.get()
    assert (visit.continue_reason_kind, visit.continue_access, visit.continue_reason) == (
        ContinueReason.ACCES_IMPOSSIBLE,
        "cle_indisponible",
        "Concierge absent",
    )
    assert "Concierge absent" not in visit.summary  # le motif n'est jamais montré au client
    planned.refresh_from_db()
    assert planned.continue_reason_display.startswith("Accès impossible")


def test_starts_are_cleared_as_in_v1(planned, technicien, technicien_b):
    fieldwork.start(planned, actor=technicien_b, token=uuid.uuid4())
    _record(planned, technicien)
    assert not Assignment.objects.filter(started_at__isnull=False).exists()


# Ce qui manque : rien n'est enregistré, tout est dit en une fois -----------------------------


@pytest.mark.parametrize(
    ("values", "fields"),
    [
        ({"proof": ""}, {"proof"}),
        ({"proof": "autre"}, {"proof"}),
        ({"outcome": ""}, {"outcome"}),
        ({"signer_name": "  "}, {"signer_name"}),
        ({"signer_name": "N" * 101}, {"signer_name"}),
        ({"strokes": ""}, {"strokes"}),
        ({"strokes": json.dumps([[[1, 1], [2, 2]]])}, {"strokes"}),
        ({"signer_name": "", "strokes": ""}, {"signer_name", "strokes"}),
        ({"proof": VisitProof.ABSENT, "remark": "R" * 301}, {"remark"}),
        (
            {"outcome": VisitOutcome.A_POURSUIVRE, "kind": "", "signer_name": ""},
            {"kind", "signer_name"},
        ),
        (
            {"outcome": VisitOutcome.A_POURSUIVRE, "kind": ContinueReason.PIECE_MANQUANTE},
            {"reason"},
        ),
    ],
)
def test_an_incomplete_end_records_nothing(planned, technicien, values, fields):
    token = uuid.uuid4()
    with pytest.raises(ValidationError) as error:
        _record(planned, technicien, token=token, **values)
    assert set(error.value.message_dict) == fields
    _nothing_recorded(planned)
    assert not FieldSubmission.objects.filter(token=token).exists()


def test_an_incomplete_end_never_decodes_the_photo(planned, technicien):
    def no_decoding():
        raise AssertionError("photo décodée sans raison (D-065)")

    with pytest.raises(ValidationError):
        _record(
            planned,
            technicien,
            reduce=no_decoding,
            outcome=VisitOutcome.A_POURSUIVRE,
            kind=ContinueReason.AUTRE,
            reason="Texte",
            proof="",
        )


# Récapitulatif changé, double envoi, collègues ------------------------------------------------


def test_a_summary_changed_during_the_signature_records_nothing(planned, technicien, bureau):
    shown = field_ends.shown(planned)
    _hours(planned, technicien)  # saisie d'un collègue pendant la signature
    with pytest.raises(fieldwork.SummaryChangedError):
        _record(planned, technicien, shown=shown)
    _nothing_recorded(planned, Status.EN_COURS)


def test_a_new_subject_during_the_signature_does_not_matter(planned, technicien):
    shown = field_ends.shown(planned)
    Intervention.objects.filter(pk=planned.pk).update(subject="Objet changé par le bureau")
    _record(planned, technicien, shown=shown)
    assert (
        visits.Summary.from_json(Visit.objects.get().summary).title == "Objet changé par le bureau"
    )


def test_the_same_form_sent_twice_records_one_visit(planned, technicien):
    token = uuid.uuid4()
    first = _record(planned, technicien, token=token)
    again = _record(planned, technicien, token=token, shown="peu importe")
    assert not first.replayed and again.replayed
    assert Visit.objects.count() == 1 and VisitSignature.objects.count() == 1


def test_a_colleague_who_finished_first_locks_the_screen(planned, technicien, technicien_b):
    _record(planned, technicien_b)
    with pytest.raises(fieldwork.FieldLockedError) as error:
        _record(planned, technicien)
    assert error.value.message.endswith("est « Terminée » : dites au bureau ce qui doit changer.")
    assert Visit.objects.count() == 1


def test_a_worker_removed_meanwhile_gets_404(planned, technicien):
    Assignment.objects.filter(intervention=planned, worker=technicien).delete()
    with pytest.raises(Http404):
        _record(planned, technicien)
    assert not Visit.objects.exists()


def test_a_failure_after_the_reason_photo_leaves_no_file(planned, technicien, monkeypatch, media):
    def broken(*args, **kwargs):
        raise RuntimeError("panne simulée")

    monkeypatch.setattr(fieldwork, "_store_visit", broken)
    reduced = photos.reduce(files.image("piece.jpg", "JPEG", (64, 48)))
    with pytest.raises(RuntimeError):
        _record(
            planned,
            technicien,
            reduce=lambda: reduced,
            outcome=VisitOutcome.A_POURSUIVRE,
            kind=ContinueReason.PIECE_MANQUANTE,
            reason="Vanne 3/4",
        )
    assert not Attachment.objects.exists()
    assert files.stored_files(media) == []
    _nothing_recorded(planned)


def test_the_reason_photo_counts_in_the_next_visit(planned, technicien):
    reduced = photos.reduce(files.image("piece.jpg", "JPEG", (64, 48)))
    _record(
        planned,
        technicien,
        reduce=lambda: reduced,
        outcome=VisitOutcome.A_POURSUIVRE,
        kind=ContinueReason.PIECE_MANQUANTE,
        reason="Vanne 3/4",
    )
    photo = Attachment.objects.get()
    assert photo.visit_id is None
    assert visits.Summary.from_json(Visit.objects.get().summary).photos == 0


def test_a_second_visit_covers_only_what_came_after_the_first(planned, technicien, bureau):
    first_entry = _hours(planned, technicien)
    _record(
        planned,
        technicien,
        outcome=VisitOutcome.A_POURSUIVRE,
        kind=ContinueReason.AUTRE,
        reason="Pièce à commander",
    )
    factories.planned(bureau, [technicien], RESCHEDULED, intervention_=planned)  # reprogrammée
    second_entry = _hours(planned, technicien, "13:00", "14:00")
    _record(planned, technicien, proof=VisitProof.REFUS)
    first, second = Visit.objects.order_by("recorded_at", "pk")
    assert TimeEntry.objects.get(pk=first_entry.pk).visit == first
    assert TimeEntry.objects.get(pk=second_entry.pk).visit == second
    assert visits.Summary.from_json(second.summary).total_minutes == 60


# Journal : empreintes, ni nom ni remarque (R2) -----------------------------------------------


def test_the_journal_keeps_the_fingerprints_and_no_personal_data(planned, technicien):
    _record(planned, technicien)
    visit = Visit.objects.get()
    entry = AuditEntry.objects.get(action="visit.record")
    assert entry.actor == technicien and entry.field == "visit"
    assert visits.sha256(visit.summary) in entry.new_value
    assert visits.sha256(bytes(visit.signature.image)) in entry.new_value
    assert entry.new_value.startswith("Passage 1 · Intervention terminée · Signature du client")
    assert NAME not in entry.new_value


def test_a_mention_journal_has_no_remark(planned, technicien):
    _record(planned, technicien, proof=VisitProof.ABSENT, remark="Personne au domicile")
    entry = AuditEntry.objects.get(action="visit.record")
    assert "Personne" not in entry.new_value and "signature SHA-256" not in entry.new_value


# Retraits sur le terrain (FR-016) -----------------------------------------------------------


def test_covered_lines_cannot_be_removed_on_the_field(planned, technicien, bureau):
    entry, line = _hours(planned, technicien), _material(planned, technicien)
    reduced = photos.reduce(files.image("chantier.jpg", "JPEG", (64, 48)))
    photo = fieldwork.add_photos(planned, [reduced], actor=technicien, token=uuid.uuid4())
    _record(
        planned,
        technicien,
        outcome=VisitOutcome.A_POURSUIVRE,
        kind=ContinueReason.AUTRE,
        reason="Pièce à commander",
    )
    factories.planned(bureau, [technicien], RESCHEDULED, intervention_=planned)  # reprogrammée
    with pytest.raises(fieldwork.CoveredLineError, match="Ces heures font partie"):
        fieldwork.remove_time_entry(planned, entry.pk, actor=technicien)
    with pytest.raises(fieldwork.CoveredLineError, match="Ce matériel fait partie"):
        fieldwork.remove_material(planned, line.pk, actor=technicien)
    assert fieldwork.remove_photo(planned, photo.added[0].pk, actor=technicien)
    assert TimeEntry.objects.get(pk=entry.pk).removed_at is None
    assert MaterialLine.objects.get(pk=line.pk).removed_at is None


def test_the_office_end_records_no_visit(planned, bureau):
    planned.refresh_from_db()
    billing.apply(planned, billing.COMPLETE, actor=bureau, version=planned.version)
    assert _status(planned) == Status.TERMINEE
    assert not Visit.objects.exists()
