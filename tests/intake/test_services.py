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
from apps.intake.body import KEPT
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


def test_the_text_of_an_email_with_several_bons_is_shown_and_fills_nothing():
    """D-447, D-746 : deux PDF dans le même e-mail, son texte est gardé sur chacun ; lequel il
    décrit n'est pas sûr, il ne remplit donc aucun champ."""
    prepared = [services.prepare(upload(samples.bon_pdf(f"BT-{n}"))) for n in (1, 2)]
    text = "Locataire : M. Paul Fictif"
    orders = services.store(prepared, source=Source.EMAIL, body=text)
    assert [(order.message_text, order.proposed_contact_name) for order in orders] == [
        (text, ""),
        (text, ""),
    ]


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


def _line(problem, key: str, body: str = ""):
    return services.store_problem(
        problem, envelope=services.Envelope(message_key=key * 64), body=body
    )


def test_a_line_without_any_attachment_becomes_a_request_without_a_bon(bureau):
    """Contrat de non-régression (R9, D-746) : une ligne « aucune pièce jointe » devient une
    intervention sans pièce « Bon de travail » ; une ligne sans texte dont la pièce a été écartée
    reste refusée ; « Rattacher » refuse toute ligne sans fichier (``NO_FILE``)."""
    line = _line(Problem.NO_ATTACHMENT, "k", "Fuite au salon.")
    intervention, added = services.create_request(line, _request_data(), actor=bureau)
    assert added == []
    assert not Attachment.objects.filter(intervention=intervention).exists()
    line.refresh_from_db()
    assert line.status == OrderStatus.DEMANDE and line.intervention == intervention
    assert line.attachment is None and not line.file
    heic = _line(Problem.HEIC, "h")
    with pytest.raises(ValidationError) as refused:
        services.create_request(heic, _request_data(), actor=bureau)
    assert refused.value.code == services.NO_FILE
    assert refused.value.messages == [services.ONLY_DISMISS_MESSAGE]
    other = factories.intervention(bureau)
    for order, message in (
        (heic, services.ONLY_DISMISS_MESSAGE),
        (_line(Problem.NO_ATTACHMENT, "n"), services.NO_FILE_MESSAGE),
    ):
        with pytest.raises(ValidationError) as refused:
            services.attach(order, other, actor=bureau)
        assert refused.value.code == services.NO_FILE
        assert refused.value.messages == [message]
    services.dismiss(heic, "Rien à faire", actor=bureau)


@pytest.mark.parametrize(
    "problem",
    [
        Problem.HEIC,
        Problem.TOO_LARGE,
        Problem.UNSUPPORTED,
        Problem.TOO_MANY,
        Problem.MESSAGE_TOO_LARGE,
        Problem.UNREADABLE_MESSAGE,
    ],
)
def test_a_line_with_a_dropped_attachment_needs_the_text_to_be_created(problem, bureau):
    """R03-1 (D-746) : sans texte, il n'y a rien à lire, la ligne se classe seulement ; avec le
    texte de l'e-mail, elle devient une intervention, sans pièce « Bon de travail »."""
    line = _line(problem, "p")
    assert (line.message_text, line.message_cut, line.can_create) == ("", False, False)
    with pytest.raises(ValidationError) as refused:
        services.create_request(line, _request_data(), actor=bureau)
    assert refused.value.code == services.NO_FILE
    line.refresh_from_db()
    assert line.status == OrderStatus.A_TRAITER
    told = _line(problem, "t", "Problème : fuite au salon.")
    assert told.can_create and told.proposed_problem == "fuite au salon."
    intervention, added = services.create_request(told, _request_data(), actor=bureau)
    assert added == [] and _erased(told)
    assert told.status == OrderStatus.DEMANDE and told.intervention == intervention


def test_the_text_of_a_line_without_attachment_is_kept_clean_and_cut():
    """FR-006 : texte nettoyé (caractères invisibles retirés), coupé à 5 000 caractères."""
    line = _line(Problem.NO_ATTACHMENT, "c", "Fuite\u202e au salon.\n" + "x" * 6000)
    assert line.can_create and line.message_cut
    assert line.message_text.startswith("Fuite au salon.\n")
    assert len(line.message_text) <= KEPT
    short = _line(Problem.NO_ATTACHMENT, "s", "Fuite au salon.")
    assert (short.message_text, short.message_cut) == ("Fuite au salon.", False)


# Effacement au traitement (spéc. 026, US3, D-446, revue technique R3).

FILLED = {
    "message_text": "Texte de l'e-mail",
    "message_cut": True,
    "proposed_contact_name": "M. Paul Fictif",
    "proposed_contact_role": "occupant",
    "proposed_contact_phone": "079 000 00 03",
    "proposed_problem": "Fuite au salon.",
    "contact_read_from": "email",
    "phone_read_from": "email",
    "problem_read_from": "email",
    "proposed_floor": "2e",
    "floor_read_from": "email",
    "proposed_concierge_name": "M. Jean Fictif",
    "proposed_concierge_phone": "079 000 00 08",
    "concierge_read_from": "email",
}


def _filled(order):
    """Texte et propositions personnelles, comme une ligne lue dans un e-mail en garde."""
    ReceivedOrder.objects.filter(pk=order.pk).update(**FILLED)
    order.refresh_from_db()
    return order


def _erased(order) -> bool:
    order.refresh_from_db()
    return all(getattr(order, name) == value for name, value in ReceivedOrder.erased().items())


def test_processing_erases_the_text_and_the_personal_proposals(deposit, bureau):
    """Création et rattachement vident la liste ``PERSONAL_FIELDS`` ; l'étage, qui ne nomme
    personne, reste ; « Classer sans suite » et « Remettre à traiter » n'y touchent pas."""
    created = _filled(deposit())
    services.create_request(created, _request_data(), actor=bureau)
    assert _erased(created) and created.proposed_floor == "2e"
    attached = _filled(deposit())
    services.attach(attached, factories.intervention(bureau), actor=bureau)
    assert _erased(attached)
    line = _filled(_line(Problem.NO_ATTACHMENT, "e", "Fuite au salon."))
    services.create_request(line, _request_data(), actor=bureau)
    assert _erased(line)
    kept = _filled(deposit())
    services.dismiss(kept, "Publicité", actor=bureau)
    services.restore(kept, actor=bureau)
    kept.refresh_from_db()
    assert {name: getattr(kept, name) for name in FILLED} == FILLED


def test_the_purge_empties_what_a_processed_bon_still_keeps(
    deposit, bureau, django_capture_on_commit_callbacks
):
    """D-071 : un bon traité par la version d'avant garde son texte ; la purge de nuit le vide
    et le compte, sans rien dire du contenu ; un bon à traiter garde tout."""
    processed = deposit()
    services.create_request(processed, _request_data(), actor=bureau)
    _filled(processed)
    waiting = _filled(deposit())
    with django_capture_on_commit_callbacks(execute=True):
        message = services.purge()
    assert _erased(processed) and not _erased(waiting)
    assert "1 bon(s) traité(s) vidé(s) de leur texte et de leurs propositions" in message
    assert not [value for value in FILLED.values() if str(value) in message]
    assert services.purge() == ""


def test_the_journal_never_keeps_the_text_nor_a_proposal(
    bureau, django_capture_on_commit_callbacks
):
    """FR-013 : réception, notification, création : ni texte ni proposition au journal."""
    body = "Locataire : M. Marqueur Fictif, tél. 079 000 00 77\nProblème : panne-marqueur."
    with django_capture_on_commit_callbacks(execute=True):
        line = _line(Problem.NO_ATTACHMENT, "j", body)
        services.announce([line])
    assert line.proposed_contact_name == "M. Marqueur Fictif"
    services.create_request(line, _request_data(), actor=bureau)
    journal = " ".join(str(value) for row in AuditEntry.objects.values_list() for value in row)
    assert [
        marker for marker in ("Marqueur", "079 000 00 77", "panne-marqueur") if marker in journal
    ] == []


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
    import os

    kept = deposit()
    # À côté du bon déposé : son dossier porte l'année du jour (« bons-recus/2027 » en 2027).
    orphan = (media / kept.file.name).parent / "orphelin.pdf"
    orphan.write_bytes(samples.bon_pdf())
    # Date du fichier prise sur l'horloge de l'application : celle du disque peut différer
    # (essais à une date avancée, où seule l'horloge du processus est décalée).
    now = timezone.now().timestamp()
    os.utime(orphan, (now, now))
    services.purge()
    assert orphan.exists()  # trop récent : peut-être en cours d'enregistrement
    old = (timezone.now() - services.ORPHAN_AGE - timedelta(hours=1)).timestamp()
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
