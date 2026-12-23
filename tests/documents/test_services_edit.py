"""Modifier et retirer un document de la rubrique (lot F8 ; FR-008, FR-027, US6, T033).

Bureau seulement ; la ligne verrouillée ; chaque champ changé au journal avec avant et après ;
« prix » avec « équipe » refusé ; rattachement disparu refusé ; un retrait garde la ligne et le
journal, efface le fichier après l'enregistrement, et un échec de l'effacement reste noté sans
annuler le retrait. Deux retraits en même temps : tests/documents/test_concurrency.py.
"""

import logging

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.storage import default_storage

from apps.core import office_files
from apps.core.models import AuditEntry
from apps.documents import services
from apps.documents.models import Document
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def mine(bureau, technicien):
    return factories.planned(bureau, [technicien], make.today())


def _journal(action: str) -> list[tuple[str, str, str]]:
    entries = AuditEntry.objects.filter(action=action).order_by("pk")
    return [(entry.field, entry.old_value, entry.new_value) for entry in entries]


def test_moving_then_showing_writes_each_change_with_before_and_after(bureau, mine):
    document = factories.document(bureau, intervention=mine, label="Schéma")
    building = mine.location.building
    services.update(document, actor=bureau, target=building, label="Schéma")
    services.update(document, actor=bureau, target=building, label="Schéma", team_visible=True)
    document.refresh_from_db()
    assert (document.building, document.intervention, document.team_visible) == (
        building,
        None,
        True,
    )
    assert _journal("document.update") == [
        ("target", f"Intervention {mine.number}", f"Immeuble : {building}"),
        ("visibility", "bureau seulement", "montré à l'équipe"),
    ]


def test_label_and_plan_changes(bureau):
    document = factories.document(bureau, name="scan.pdf")
    services.update(document, actor=bureau, target=None, label="  Plan   du toit ", is_plan=True)
    document.refresh_from_db()
    assert (document.label, document.is_plan, document.title) == (
        "Plan du toit",
        True,
        "Plan du toit",
    )
    assert _journal("document.update") == [
        ("label", "scan.pdf", "Plan du toit"),
        ("is_plan", "non", "oui"),
    ]


def test_nothing_changed_writes_nothing(bureau):
    document = factories.document(bureau, label="Notice")
    services.update(document, actor=bureau, target=None, label="Notice")
    assert _journal("document.update") == []


def test_prices_with_the_team_are_refused(bureau):
    document = factories.document(bureau)
    with pytest.raises(ValidationError) as refused:
        services.update(document, actor=bureau, target=None, team_visible=True, has_prices=True)
    assert refused.value.messages == [services.PRICES_STAY_IN_OFFICE]
    document.refresh_from_db()
    assert (document.team_visible, document.has_prices) == (False, False)


def test_a_video_is_never_a_plan(bureau):
    from tests import videos

    clip = factories.document(
        bureau, name="essai.mp4", content=videos.mp4(), content_type="video/mp4"
    )
    with pytest.raises(ValidationError) as refused:
        services.update(clip, actor=bureau, target=None, is_plan=True)
    assert refused.value.messages == [office_files.VIDEO_NOT_PLAN]


def test_a_target_that_no_longer_exists_is_refused(bureau):
    document = factories.document(bureau)
    gone = factories.building()
    gone_pk = gone.pk
    gone.delete()
    gone.pk = gone_pk
    with pytest.raises(ValidationError) as refused:
        services.update(document, actor=bureau, target=gone)
    assert refused.value.messages == [services.TARGET_GONE]


def test_only_the_office_changes_or_removes(bureau, technicien):
    document = factories.document(bureau)
    with pytest.raises(PermissionDenied):
        services.update(document, actor=technicien, target=None)
    with pytest.raises(PermissionDenied):
        services.remove(document, actor=technicien)
    document.refresh_from_db()
    assert not document.is_removed


def test_a_removed_document_is_not_changed(bureau):
    document = factories.document(bureau)
    services.remove(document, actor=bureau)
    with pytest.raises(ValidationError) as refused:
        services.update(document, actor=bureau, target=None, label="Trop tard")
    assert refused.value.messages == [services.ALREADY_REMOVED]


def test_removal_keeps_the_row_and_the_journal_and_erases_the_file(
    bureau, django_capture_on_commit_callbacks
):
    document = factories.document(bureau, label="Ancien plan")
    name = document.file.name
    assert default_storage.exists(name)
    with django_capture_on_commit_callbacks(execute=True):
        services.remove(document, actor=bureau)
    document.refresh_from_db()
    assert document.is_removed and document.removed_by == bureau
    assert not default_storage.exists(name)
    assert _journal("document.remove") == [("Notre entreprise", "Ancien plan", "")]
    with pytest.raises(ValidationError) as again:
        services.remove(document, actor=bureau)
    assert again.value.messages == [services.ALREADY_REMOVED]
    assert Document.objects.filter(pk=document.pk).exists()


def test_a_failed_erase_keeps_the_removal_and_is_noted(
    bureau, monkeypatch, caplog, django_capture_on_commit_callbacks
):
    document = factories.document(bureau)

    class ReadOnlyDisk:
        def delete(self, name):
            raise PermissionError("disque en lecture seule")

    monkeypatch.setattr(services, "default_storage", ReadOnlyDisk())
    with (
        caplog.at_level(logging.WARNING, logger="apps.documents.services"),
        django_capture_on_commit_callbacks(execute=True),
    ):
        services.remove(document, actor=bureau)
    document.refresh_from_db()
    assert document.is_removed
    assert "non effacé" in caplog.text
