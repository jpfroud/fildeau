"""Passages et signatures en ajout seul (F1, FR-015, SC-003, R13) ; contraintes de la base.

Aucune modification ni aucun retrait, par aucun chemin de l'ORM : la garde du modèle et du
gestionnaire refuse, sans exception. La base vérifie les règles entre colonnes.
"""

import pytest
from django.db import IntegrityError, transaction

from apps.interventions.models import (
    MAX_SIGNATURE_BYTES,
    AppendOnlyError,
    Visit,
    VisitOutcome,
    VisitProof,
    VisitSignature,
)
from tests import factories

pytestmark = pytest.mark.django_db

SUMMARY = '{"version":1}'
NAME = "Camille Exemple"


def _visit(intervention, actor, **extra):
    values = {
        "intervention": intervention,
        "recorded_by": actor,
        "outcome": VisitOutcome.TERMINEE,
        "proof": VisitProof.ABSENT,
        "summary": SUMMARY,
    }
    return Visit.objects.create(**values | extra)


@pytest.fixture
def visit(bureau, technicien):
    return _visit(factories.intervention(bureau), technicien)


@pytest.fixture
def signed(bureau, technicien):
    visit = _visit(
        factories.intervention(bureau), technicien, proof=VisitProof.SIGNATURE, signer_name=NAME
    )
    return VisitSignature.objects.create(visit=visit, image=b"\x89PNG fictive")


def test_a_visit_is_never_modified(visit):
    visit.remark = "Changée"
    with pytest.raises(AppendOnlyError):
        visit.save()
    with pytest.raises(AppendOnlyError):
        visit.save(update_fields=["remark"])
    visit.refresh_from_db()
    assert visit.remark == ""


def test_a_visit_is_never_deleted(visit):
    with pytest.raises(AppendOnlyError):
        visit.delete()
    assert Visit.objects.filter(pk=visit.pk).exists()


def test_bulk_changes_are_refused_on_every_manager(visit):
    refused = (
        lambda: Visit.objects.filter(pk=visit.pk).update(remark="Changée"),
        lambda: Visit.objects.filter(pk=visit.pk).delete(),
        lambda: Visit.objects.bulk_update([visit], ["remark"]),
        lambda: visit.intervention.visits.update(remark="Changée"),
        lambda: visit.intervention.visits.all().delete(),
        lambda: Visit.objects.update_or_create(pk=visit.pk, defaults={"remark": "Changée"}),
        lambda: Visit.objects.bulk_create(
            [visit], update_conflicts=True, unique_fields=["id"], update_fields=["remark"]
        ),
    )
    for attempt in refused:
        with pytest.raises(AppendOnlyError):
            attempt()
    visit.refresh_from_db()
    assert visit.remark == ""


def test_a_new_instance_never_replaces_an_existing_visit(visit, technicien):
    clone = Visit(
        pk=visit.pk,
        intervention=visit.intervention,
        recorded_by=technicien,
        outcome=VisitOutcome.TERMINEE,
        proof=VisitProof.REFUS,
        summary=SUMMARY,
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        clone.save()
    visit.refresh_from_db()
    assert visit.proof == VisitProof.ABSENT


def test_a_signature_is_append_only_too(signed):
    signed.image = b"autre"
    for attempt in (
        signed.save,
        signed.delete,
        lambda: VisitSignature.objects.filter(pk=signed.pk).update(image=b"autre"),
        lambda: VisitSignature.objects.all().delete(),
    ):
        with pytest.raises(AppendOnlyError):
            attempt()
    signed.refresh_from_db()
    assert bytes(signed.image) == b"\x89PNG fictive"


@pytest.mark.parametrize(
    "values",
    [
        {"proof": VisitProof.SIGNATURE},  # signature sans nom
        {"signer_name": NAME},  # nom sans signature
        {"proof": VisitProof.SIGNATURE, "signer_name": NAME, "remark": "Remarque"},
        {"continue_reason_kind": "autre", "continue_reason": "Motif fictif"},  # terminée
        {"outcome": VisitOutcome.A_POURSUIVRE},  # à poursuivre sans motif
        {"summary": ""},
        {"outcome": "autre"},
        {"proof": "autre"},
        {"outcome": VisitOutcome.A_POURSUIVRE, "continue_reason_kind": "inconnu"},
    ],
)
def test_the_database_refuses_an_inconsistent_visit(bureau, technicien, values):
    intervention = factories.intervention(bureau)
    with pytest.raises(IntegrityError), transaction.atomic():
        _visit(intervention, technicien, **values)


def test_a_continued_visit_keeps_its_reason(bureau, technicien):
    visit = _visit(
        factories.intervention(bureau),
        technicien,
        outcome=VisitOutcome.A_POURSUIVRE,
        continue_reason_kind="piece_manquante",
        continue_reason="Joint de 3/4",
    )
    assert visit.continue_reason == "Joint de 3/4"


@pytest.mark.parametrize("image", [b"", b"x" * (MAX_SIGNATURE_BYTES + 1)])
def test_the_database_refuses_an_empty_or_heavy_signature(bureau, technicien, image):
    visit = _visit(
        factories.intervention(bureau), technicien, proof=VisitProof.SIGNATURE, signer_name=NAME
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        VisitSignature.objects.create(visit=visit, image=image)
