"""Pièces jointes d'une demande : formats, visibilité, ajout tardif, retrait.

FR-025, FR-026, FR-028, CA-2, US2-5 à US2-7, D-020, D-026. Fichiers fictifs seulement.
"""

import errno
import hashlib
import os

import pytest
from django.core.files.storage import FileSystemStorage
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.interventions import attachments
from apps.interventions.models import Attachment, Intervention
from tests import factories, files
from tests.interventions.test_create import PHONE_CALL, URL

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def request_(bureau):
    return factories.intervention(bureau)


def _add(client, intervention, **data):
    url = reverse("interventions:attachments_add", args=[intervention.number])
    return client.post(url, data)


def test_work_order_attached_at_creation_is_hidden_from_technicians(office, media):
    response = office.post(URL, {**PHONE_CALL, "work_order_file": files.pdf("bon de régie.pdf")})
    assert response.status_code == 302, response.content.decode()[:2000]
    attachment = Attachment.objects.get()
    assert attachment.intervention == Intervention.objects.get()
    assert (attachment.kind, attachment.visible_to_field) == ("bon", False)
    assert (attachment.content_type, attachment.size) == ("application/pdf", len(files.PDF))
    assert attachment.sha256 == hashlib.sha256(files.PDF).hexdigest()
    assert attachment.original_name == "bon de régie.pdf"
    # Nom généré sur le disque : jamais le nom envoyé par le navigateur.
    stored = files.stored_files(media)
    assert stored == [attachment.file.name]
    assert "régie" not in attachment.file.name and attachment.file.name.endswith(".pdf")


def test_other_documents_stay_at_the_office_by_default(office):
    """D-643 : « Bureau seulement » d'avance, comme les documents d'un chantier."""
    documents = [files.image("plan.png"), files.image("photo.jpg", "JPEG")]
    response = office.post(URL, {**PHONE_CALL, "documents": documents})
    assert response.status_code == 302
    kinds = sorted(Attachment.objects.values_list("kind", "visible_to_field", "content_type"))
    assert kinds == [("document", False, "image/jpeg"), ("document", False, "image/png")]


@pytest.mark.parametrize(
    ("upload", "content_type"),
    [
        (lambda: files.pdf("devis.pdf"), "application/pdf"),
        (lambda: files.image("plan.png", "PNG"), "image/png"),
        (lambda: files.image("photo.jpeg", "JPEG"), "image/jpeg"),
        (lambda: files.image("photo.JPG", "JPEG"), "image/jpeg"),
        (lambda: files.image("photo.webp", "WEBP"), "image/webp"),
        # Type annoncé par le navigateur ignoré : seul le contenu compte.
        (lambda: files.image("plan.png", "PNG", declared="text/html"), "image/png"),
    ],
)
def test_accepted_formats_are_recognised_by_their_content(office, request_, upload, content_type):
    response = _add(office, request_, documents=[upload()])
    assert response.status_code == 302
    assert Attachment.objects.get().content_type == content_type


@pytest.mark.parametrize(
    ("upload", "message"),
    [
        (lambda: files.big_pdf(21), "dépasse 20 Mo"),
        (lambda: files.pdf("notes.txt", b"Simple texte"), "ni un PDF ni une image"),
        (
            lambda: files.pdf("bon.pdf", b"<html><script>alert(1)</script>"),
            "ni un PDF ni une image",
        ),
        (lambda: files.pdf("vide.pdf", b""), "est vide"),
        # Extension trompeuse : une image nommée comme un PDF.
        (lambda: files.image("bon.pdf", "PNG"), "ne correspond pas à son contenu"),
        (lambda: files.pdf("bon.png"), "ne correspond pas à son contenu"),
        (lambda: files.pdf("bon"), "ne correspond pas à son contenu"),
        # Format lu par Pillow mais non admis (D-026).
        (lambda: files.image("anim.gif", "GIF", declared="image/gif"), "ni un PDF ni une image"),
        # En-tête annonçant une image géante : refusée sans être décodée.
        (lambda: files.pdf("geante.png", files.png_header(30000, 30000)), "trop grande"),
        (lambda: files.pdf("grande.png", files.png_header(10000, 10000)), "trop grande"),
    ],
)
# Pillow avertit avant le refus explicite d'une image trop grande : attendu ici.
@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
def test_refused_files_are_explained(office, request_, media, upload, message):
    response = _add(office, request_, documents=[upload()])
    assert response.status_code == 200
    assert message in response.content.decode()
    assert not Attachment.objects.exists()
    assert files.stored_files(media) == []


def test_a_refused_file_refuses_the_whole_request(office, media):
    data = {**PHONE_CALL, "work_order_file": files.pdf("bon.pdf"), "documents": [files.big_pdf()]}
    response = office.post(URL, data)
    page = response.content.decode()
    assert response.status_code == 200
    assert "dépasse 20 Mo" in page
    assert "Joignez à nouveau vos fichiers" in page
    assert not Intervention.objects.exists()
    assert files.stored_files(media) == []


def test_too_many_files_at_once_are_refused(office, request_):
    documents = [files.image(f"photo-{n}.png") for n in range(11)]
    response = _add(office, request_, documents=documents)
    assert "10 fichiers au plus" in response.content.decode()
    assert not Attachment.objects.exists()


def test_nothing_to_attach(office, request_):
    response = _add(office, request_)
    assert "Choisissez au moins un fichier." in response.content.decode()


def test_work_order_received_later_goes_on_the_same_request(office, request_, bureau):
    version = request_.version
    response = _add(
        office, request_, work_order_file=files.pdf("bon.pdf"), work_order_ref="BON-2026-17"
    )
    assert response.status_code == 302
    assert response.url == reverse("interventions:detail", args=[request_.number])
    request_.refresh_from_db()
    assert Intervention.objects.count() == 1
    assert request_.work_order_ref == "BON-2026-17"
    assert request_.version == version + 1
    assert request_.attachments.get().kind == "bon"
    entry = AuditEntry.objects.get(action="intervention.update")
    assert (entry.object_id, entry.field, entry.new_value) == (
        str(request_.pk),
        "work_order_ref",
        "BON-2026-17",
    )


def test_attachment_is_journaled_on_its_request(office, request_):
    _add(office, request_, documents=[files.image("plan.png")])
    entry = AuditEntry.objects.get(action="attachment.add")
    assert (entry.object_type, entry.object_id) == ("intervention", str(request_.pk))
    assert (entry.field, entry.new_value) == ("document", "plan.png")


def test_visibility_is_changed_and_journaled(office, request_, bureau):
    attachment = attachments.add_attachment(request_, files.pdf(), kind="bon", actor=bureau)
    url = reverse("attachments:visibility", args=[attachment.pk])

    assert office.post(url, {"visible": "1"}).status_code == 302
    attachment.refresh_from_db()
    assert attachment.visible_to_field is True
    office.post(url, {"visible": "0"})
    attachment.refresh_from_db()
    assert attachment.visible_to_field is False

    entries = AuditEntry.objects.filter(action="attachment.visibility").order_by("id")
    assert [(e.object_id, e.old_value, e.new_value) for e in entries] == [
        (str(request_.pk), "non", "oui"),
        (str(request_.pk), "oui", "non"),
    ]


def test_removal_erases_the_file_and_keeps_the_trace(
    office, request_, bureau, media, django_capture_on_commit_callbacks
):
    attachment = attachments.add_attachment(
        request_, files.image("erreur.png"), kind="document", actor=bureau
    )
    url = reverse("attachments:remove", args=[attachment.pk])
    assert "erreur.png" in office.get(url).content.decode()

    with django_capture_on_commit_callbacks(execute=True):
        response = office.post(url)

    assert response.status_code == 302
    attachment.refresh_from_db()
    assert attachment.removed_at is not None and attachment.removed_by == bureau
    assert files.stored_files(media) == []
    entry = AuditEntry.objects.get(action="attachment.remove")
    assert (entry.object_id, entry.new_value) == (str(request_.pk), "erreur.png")
    assert office.get(reverse("attachments:serve", args=[attachment.pk])).status_code == 404
    # Déjà retirée : rien ne change, pas de seconde entrée.
    office.post(url)
    assert AuditEntry.objects.filter(action="attachment.remove").count() == 1


def test_detail_page_lists_attachments_with_their_visibility(office, request_, bureau):
    attachments.add_attachment(request_, files.pdf("bon.pdf"), kind="bon", actor=bureau)
    removed = attachments.add_attachment(
        request_, files.image("retirée.png"), kind="document", actor=bureau
    )
    attachments.remove_attachment(removed, actor=bureau)
    page = office.get(reverse("interventions:detail", args=[request_.number])).content.decode()
    assert "bon.pdf" in page
    assert "Non visible par le technicien" in page
    assert "retirée.png" in page and "Retirée le" in page


def test_failure_while_saving_leaves_no_file(request_, bureau, media, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("panne simulée")

    monkeypatch.setattr(attachments, "record", broken)
    with pytest.raises(RuntimeError):
        attachments.add_attachment(request_, files.pdf(), kind="bon", actor=bureau)
    assert files.stored_files(media) == []
    assert not Attachment.objects.exists()


def test_failure_on_a_later_file_erases_the_files_already_written(
    request_, bureau, media, monkeypatch
):
    real, calls = attachments.record, []

    def fails_the_second_time(*args, **kwargs):
        calls.append(args)
        if len(calls) == 2:
            raise RuntimeError("panne simulée")
        return real(*args, **kwargs)

    monkeypatch.setattr(attachments, "record", fails_the_second_time)
    uploads = [("bon", files.pdf()), ("document", files.image())]
    batch = [(kind, upload, attachments.check(upload)) for kind, upload in uploads]
    with pytest.raises(RuntimeError):
        attachments.add_all(request_, batch, actor=bureau)
    # Dans la vue, la transaction de la requête annule aussi les lignes.
    assert files.stored_files(media) == []


def test_unchanged_visibility_writes_no_journal(office, request_, bureau):
    attachment = attachments.add_attachment(request_, files.pdf(), kind="bon", actor=bureau)
    office.post(reverse("attachments:visibility", args=[attachment.pk]), {"visible": "0"})
    assert not AuditEntry.objects.filter(action="attachment.visibility").exists()


def test_a_half_written_file_is_erased(request_, bureau, media, monkeypatch):
    """Disque plein pendant l'écriture : Django laisse le début du fichier, Fildeau l'efface."""

    def disk_full(storage, name, content):
        path = storage.path(name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as partial:
            partial.write(files.PDF[:5])
        raise OSError(errno.ENOSPC, "plus de place sur le disque")

    monkeypatch.setattr(FileSystemStorage, "_save", disk_full)
    with pytest.raises(OSError):
        attachments.add_attachment(request_, files.pdf(), kind="bon", actor=bureau)
    assert files.stored_files(media) == []
    assert not Attachment.objects.exists()
