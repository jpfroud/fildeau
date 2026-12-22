"""Bons reçus : réception, traitement une seule fois, conservation (spec 009, R1, R5).

FR-001, FR-002, FR-008, FR-009, FR-012, FR-016 à FR-021, D-176, D-177. Fichiers fictifs.
"""

from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.intake import services
from apps.intake.models import (
    OrderStatus,
    Problem,
    ProposedFrom,
    ReadFrom,
    Reading,
    ReceivedOrder,
    SenderMemory,
    Source,
)
from apps.interventions.models import Attachment, AttachmentKind
from tests import factories, files
from tests.interventions.test_create import PHONE_CALL

from . import samples
from .conftest import upload

pytestmark = pytest.mark.django_db


def _request_data(**extra):
    """Données du formulaire de la V1 nettoyées, telles que submit_request les reçoit."""
    from apps.interventions.forms import RequestForm

    form = RequestForm(PHONE_CALL | extra)
    assert form.is_valid(), form.errors
    return form.cleaned_data


def test_pdf_deposit_is_read_and_proposes(deposit, regie, media):
    order = deposit()
    assert order.status == OrderStatus.A_TRAITER
    assert order.source == Source.DEPOT
    assert order.reading == Reading.FOUND
    assert order.content_type == "application/pdf"
    assert order.proposed_requester == regie
    assert order.proposed_from == ProposedFrom.TEXT
    assert order.proposed_reference == samples.REFERENCE
    assert order.proposed_address == "Rue des Essais 12, 1000 Exempleville"
    assert order.file.name.startswith("bons-recus/")
    assert files.stored_files(media) == [order.file.name]
    entry = AuditEntry.objects.get(action="bon.receive")
    assert entry.object_id == str(order.pk) and entry.new_value == "Dépôt : bon.pdf"


def test_photo_is_received_without_extraction(deposit):
    order = deposit(samples.photo(), "bon.jpg", "image/jpeg")
    assert order.reading == Reading.NONE
    assert order.content_type == "image/jpeg"
    assert not order.proposed_reference and order.proposed_requester is None


def test_a_pdf_with_text_proposes_the_four_informations(deposit):
    """Spéc. 026 (US1) : contact, téléphone, étage et problème lus dans le PDF déposé."""
    order = deposit(samples.full_pdf())
    assert order.proposed_contact_name == samples.TENANT
    assert order.proposed_contact_role == "occupant"
    assert order.proposed_contact_phone == samples.TENANT_PHONE
    assert order.proposed_floor == samples.FLOOR
    assert order.proposed_problem == samples.PROBLEM
    assert {
        order.contact_read_from,
        order.phone_read_from,
        order.floor_read_from,
        order.problem_read_from,
    } == {ReadFrom.PDF}
    assert order.message_text == ""


def test_a_scanned_pdf_or_a_photo_gets_nothing_read(deposit):
    """SC-006 : aucune lecture d'image ; un dépôt n'a pas de corps d'e-mail."""
    for order in (deposit(samples.text_pdf()), deposit(samples.photo(), "bon.jpg", "image/jpeg")):
        assert (order.proposed_contact_name, order.proposed_problem, order.message_text) == (
            "",
            "",
            "",
        )


def test_the_body_goes_with_one_bon_only():
    """R20 : un corps passé avec plus d'un bon est une erreur de programmation, rien n'est
    écrit ; une ligne dont une pièce a été écartée ne garde jamais de texte (D-449)."""
    prepared = [services.prepare(upload(samples.bon_pdf(f"BT-{n}"))) for n in (1, 2)]
    with pytest.raises(ValueError):
        services.store(prepared, source=Source.EMAIL, body="Locataire : M. Paul Fictif")
    with pytest.raises(ValueError):
        services.store_problem(
            Problem.HEIC, envelope=services.Envelope(message_key="h" * 64), body="Texte"
        )
    assert not ReceivedOrder.objects.exists()


def test_photo_keeps_the_hash_of_what_was_received(deposit):
    content = samples.photo((3000, 2000))
    order = deposit(content, "grande.jpg", "image/jpeg")
    import hashlib

    assert order.sha256 == hashlib.sha256(content).hexdigest()
    assert order.size < len(content)  # photo réduite comme celles des demandes


def test_refused_file_is_never_written(bureau, media):
    with pytest.raises(ValidationError):
        services.prepare(upload(b"<html>pas un bon</html>", "bon.pdf"))
    with pytest.raises(ValidationError, match="ne correspond pas"):
        services.prepare(upload(samples.bon_pdf(), "bon.jpg", "image/jpeg"))
    assert not media.exists() or files.stored_files(media) == []


def test_email_attachment_gets_the_extension_of_its_content():
    prepared = services.prepare(upload(samples.bon_pdf(), "bon.dat"), fix_extension=True)
    assert prepared.checked.original_name == "bon.pdf"
    prepared = services.prepare(upload(samples.photo(), "scan"), fix_extension=True)
    assert prepared.checked.original_name == "scan.jpg"


def test_email_attachment_name_stays_short_whatever_follows_its_last_dot():
    # Revue de sécurité du lot : un nom qui finissait par un long faux « suffixe » dépassait
    # 255 caractères, et l'e-mail entier échouait (trois essais, puis « à lire »).
    long_name = "Bon." + "x" * 250
    prepared = services.prepare(upload(samples.bon_pdf(), long_name), fix_extension=True)
    name = prepared.checked.original_name
    assert name.endswith(".pdf")
    assert len(name) <= 110
    [order] = services.store([prepared], source=Source.EMAIL)
    assert order.original_name == name
    # Une date n'est pas une extension : le nom la garde et reçoit celle du contenu.
    prepared = services.prepare(upload(samples.bon_pdf(), "Bon du 12.03"), fix_extension=True)
    assert prepared.checked.original_name == "Bon du 12.03.pdf"


def test_same_file_twice_is_flagged_not_refused(deposit):
    first = deposit()
    second = deposit()
    rows = {order.pk: order for order in ReceivedOrder.objects.with_duplicates()}
    assert rows[first.pk].duplicate_of_id is None
    assert rows[second.pk].duplicate_of_id == first.pk
    assert rows[second.pk].duplicate_received_at == first.received_at


def test_failed_store_removes_the_written_files(bureau, media, monkeypatch):
    prepared = [services.prepare(upload(samples.bon_pdf()))]

    def broken(*args, **kwargs):
        raise RuntimeError("panne simulée")

    monkeypatch.setattr(services.proposals, "propose", broken)
    with pytest.raises(RuntimeError):
        services.store(prepared, source=Source.DEPOT, actor=bureau)
    assert files.stored_files(media) == []
    assert not ReceivedOrder.objects.exists()


def test_create_request_attaches_the_bon_hidden_from_the_field(
    deposit, bureau, regie, media, django_capture_on_commit_callbacks
):
    order = deposit()
    data = _request_data(requester_id=str(regie.pk), work_order_ref=samples.REFERENCE)
    with django_capture_on_commit_callbacks(execute=True):
        intervention, added = services.create_request(order, data, actor=bureau)
    order.refresh_from_db()
    assert order.status == OrderStatus.DEMANDE
    assert order.intervention == intervention and order.processed_by == bureau
    assert order.file.name == ""  # le fichier est devenu la pièce jointe
    attachment = added[0]
    assert order.attachment == attachment
    assert attachment.kind == AttachmentKind.BON and not attachment.visible_to_field
    assert attachment.sha256 == order.sha256
    assert intervention.work_order_ref == samples.REFERENCE
    assert files.stored_files(media) == [attachment.file.name]
    assert SenderMemory.objects.filter(requester=regie).count() == 0  # dépôt : pas d'expéditeur
    actions = set(AuditEntry.objects.values_list("action", flat=True))
    assert {"bon.receive", "bon.demand", "attachment.add", "intervention.create"} <= actions


def test_email_sender_is_remembered_for_the_chosen_regie(bureau, regie):
    order = _email_order()
    services.create_request(order, _request_data(requester_id=str(regie.pk)), actor=bureau)
    memory = SenderMemory.objects.get()
    assert (memory.address, memory.requester, memory.ambiguous) == (
        "secretariat@regie-fictive.test",
        regie,
        False,
    )
    # La même adresse choisie ensuite pour une autre régie : plus de proposition (R5).
    other = factories.requester("Gérance Autre SA")
    services.create_request(
        _email_order("autre"), _request_data(requester_id=str(other.pk)), actor=bureau
    )
    assert SenderMemory.objects.get().ambiguous


def _email_order(key="cle"):
    prepared = services.prepare(upload(samples.bon_pdf()), fix_extension=True)
    envelope = services.Envelope(
        sender="secretariat@regie-fictive.test", subject="Bon", message_key=key * 4
    )
    return services.store([prepared], source=Source.EMAIL, envelope=envelope)[0]


def test_bon_is_processed_only_once(deposit, bureau, regie):
    order = deposit()
    services.dismiss(order, "Doublon", actor=bureau)
    with pytest.raises(ValidationError) as refused:
        services.create_request(order, _request_data(), actor=bureau)
    assert refused.value.code == services.PROCESSED
    stale = ReceivedOrder.objects.get(pk=order.pk)
    with pytest.raises(ValidationError):
        services.dismiss(stale, "Encore", actor=bureau)
    assert not Attachment.objects.exists()


def test_attach_to_an_existing_request(deposit, bureau):
    order = deposit()
    intervention = factories.intervention(bureau)
    attachment = services.attach(order, intervention, "BT-77", actor=bureau)
    order.refresh_from_db()
    intervention.refresh_from_db()
    assert order.status == OrderStatus.RATTACHE and order.intervention == intervention
    assert attachment.intervention == intervention and attachment.kind == AttachmentKind.BON
    assert intervention.work_order_ref == "BT-77"
    assert AuditEntry.objects.filter(action="bon.attach", object_id=str(order.pk)).exists()


def test_dismiss_needs_a_reason_and_restore_brings_it_back(deposit, bureau):
    order = deposit()
    with pytest.raises(ValidationError):
        services.dismiss(order, "   ", actor=bureau)
    services.dismiss(order, "  Publicité\nreçue  ", actor=bureau)
    order.refresh_from_db()
    assert order.status == OrderStatus.SANS_SUITE and order.dismiss_reason == "Publicité reçue"
    services.restore(order, actor=bureau)
    order.refresh_from_db()
    assert order.status == OrderStatus.A_TRAITER
    assert order.dismiss_reason == "" and order.processed_at is None
    restored = AuditEntry.objects.get(action="bon.restore")
    assert restored.old_value == "Publicité reçue"
    with pytest.raises(ValidationError):
        services.restore(order, actor=bureau)


def test_line_without_file_cannot_become_a_request(bureau):
    line = services.store_problem("no_attachment", envelope=services.Envelope(message_key="k" * 64))
    with pytest.raises(ValidationError) as refused:
        services.create_request(line, _request_data(), actor=bureau)
    assert refused.value.code == services.NO_FILE
    services.dismiss(line, "Rien à faire", actor=bureau)


def test_dismissed_bons_are_erased_after_90_days(
    deposit, bureau, media, django_capture_on_commit_callbacks
):
    old, recent, kept = deposit(), deposit(), deposit()
    for order in (old, recent):
        services.dismiss(order, "Publicité", actor=bureau)
    ReceivedOrder.objects.filter(pk=old.pk).update(
        processed_at=timezone.now() - services.RETENTION - timedelta(hours=1)
    )
    old_file = old.file.name
    with django_capture_on_commit_callbacks(execute=True):
        message = services.purge()
    assert "1" in message
    assert set(ReceivedOrder.objects.values_list("pk", flat=True)) == {recent.pk, kept.pk}
    assert not default_storage.exists(old_file)
    assert default_storage.exists(recent.file.name) and default_storage.exists(kept.file.name)
    assert AuditEntry.objects.filter(action="bon.purge").count() == 1
    assert services.purge() == ""  # rien à effacer : rien d'écrit


def test_purge_removes_orphan_files_only_after_two_days(deposit, media):
    kept = deposit()
    orphan = media / "bons-recus" / "2026" / "orphelin.pdf"
    orphan.write_bytes(samples.bon_pdf())
    services.purge()
    assert orphan.exists()  # trop récent : peut-être en cours d'enregistrement
    old = (timezone.now() - services.ORPHAN_AGE - timedelta(hours=1)).timestamp()
    import os

    os.utime(orphan, (old, old))
    os.utime(media / kept.file.name, (old, old))
    services.purge()
    assert not orphan.exists()
    assert (media / kept.file.name).exists()


def test_purge_hook_is_called_by_purge_expired(deposit, bureau):
    from django.core.management import call_command

    order = deposit()
    services.dismiss(order, "Publicité", actor=bureau)
    ReceivedOrder.objects.filter(pk=order.pk).update(
        processed_at=timezone.now() - services.RETENTION - timedelta(days=1)
    )
    import io

    out = io.StringIO()
    call_command("purge_expired", stdout=out)
    assert not ReceivedOrder.objects.exists()
    assert "bon" in out.getvalue()
