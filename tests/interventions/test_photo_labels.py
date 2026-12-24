"""Étiquettes des photos : « Avant », « Pendant », « Après » (F1, US4, D-197 ; FR-023, FR-024).

Choisie à l'envoi (aucune par défaut), changée sur le terrain tant que l'intervention est
ouverte et au bureau à tout moment ; chaque changement passe au journal ; le PDF la reprend.
"""

import io
import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from PIL import Image

from apps.core.models import AuditEntry
from apps.exports import report
from apps.interventions import attachments
from apps.interventions.models import Attachment, AttachmentKind, PhotoLabel, Status
from tests import factories, files, pages

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def planned(bureau, technicien, technicien_b):
    return factories.planned(bureau, [technicien, technicien_b], timezone.localdate())


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _jpeg(name="photo.jpg", color="white"):
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buffer, format="JPEG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def _upload(client, intervention, **data):
    url = reverse("field:photos", args=[intervention.number])
    return client.post(url, {"token": str(uuid.uuid4()), **data})


def _label_url(intervention, photo):
    return reverse("field:photo_label", args=[intervention.number, photo.pk])


def _photo(client, intervention, **data) -> Attachment:
    assert _upload(client, intervention, gallery=[_jpeg()], **data).status_code == 302
    return Attachment.objects.filter(intervention=intervention).latest("pk")


def test_the_label_is_chosen_when_sending_and_none_by_default(field, planned):
    page = field.get(reverse("field:photos", args=[planned.number])).content.decode()
    for value, text in attachments.LABELS.items():
        assert f'value="{value}"' in page and text in page
    response = _upload(field, planned, gallery=[_jpeg("a.jpg"), _jpeg("b.jpg")], label="avant")
    assert response.status_code == 302
    assert set(Attachment.objects.values_list("label", flat=True)) == {PhotoLabel.AVANT}
    assert _photo(field, planned).label == ""


def test_an_unknown_label_is_refused_when_sending(field, planned):
    response = _upload(field, planned, gallery=[_jpeg()], label="hier")
    assert response.status_code == 200
    assert not Attachment.objects.exists()


def test_any_assigned_worker_changes_the_label_and_it_is_journalised(
    login_client, field, planned, technicien_b
):
    photo = _photo(field, planned)
    colleague = login_client(technicien_b)
    response = colleague.post(_label_url(planned, photo), {"label": "apres"})
    assert response.status_code == 302
    assert response.url == reverse("field:photos", args=[planned.number])
    photo.refresh_from_db()
    assert photo.label == PhotoLabel.APRES
    entry = AuditEntry.objects.get(action="attachment.label")
    assert (entry.object_type, entry.object_id) == ("intervention", str(planned.pk))
    assert (entry.old_value, entry.new_value, entry.actor) == ("Aucune", "Après", technicien_b)
    page = pages.as_read(colleague.get(response.url).content.decode())
    assert "Étiquette enregistrée." in page
    assert '<summary class="i-pen"><span>Après</span>' in page
    # Retour à « aucune », journalisé lui aussi.
    colleague.post(_label_url(planned, photo), {"label": ""})
    photo.refresh_from_db()
    assert photo.label == ""
    assert AuditEntry.objects.filter(action="attachment.label").count() == 2


def test_a_closed_intervention_keeps_its_labels_on_the_field(field, planned):
    photo = _photo(field, planned)
    factories.force_status(planned, Status.TERMINEE)
    response = field.post(_label_url(planned, photo), {"label": "apres"})
    assert response.status_code == 302
    assert response.url == reverse("field:detail", args=[planned.number])
    photo.refresh_from_db()
    assert photo.label == ""
    assert not AuditEntry.objects.filter(action="attachment.label").exists()


def test_the_field_cannot_label_what_it_does_not_see(field, planned, bureau, technicien):
    photo = _photo(field, planned)
    other = factories.planned(bureau, [technicien], timezone.localdate())
    assert field.post(_label_url(other, photo), {"label": "apres"}).status_code == 404
    attachments.set_visibility(photo, False, actor=bureau)
    assert field.post(_label_url(planned, photo), {"label": "apres"}).status_code == 404
    photo.refresh_from_db()
    assert photo.label == ""


def test_an_unknown_label_changes_nothing(field, planned):
    photo = _photo(field, planned, label="avant")
    response = field.post(_label_url(planned, photo), {"label": "<script>"}, follow=True)
    assert escape(attachments.UNKNOWN_LABEL) in response.content.decode()
    photo.refresh_from_db()
    assert photo.label == PhotoLabel.AVANT


def test_the_office_changes_a_label_at_any_status(office, field, planned, bureau):
    photo = _photo(field, planned)
    factories.force_status(planned, Status.FACTUREE)
    response = office.post(reverse("attachments:label", args=[photo.pk]), {"label": "pendant"})
    assert response.status_code == 302
    assert response.url == reverse("interventions:detail", args=[planned.number])
    photo.refresh_from_db()
    assert photo.label == PhotoLabel.PENDANT
    page = pages.as_read(office.get(response.url).content.decode())
    assert "Photo · Pendant · ajoutée par" in page
    journal = office.get(reverse("interventions:journal", args=[planned.number]))
    assert "Étiquette d&#x27;une photo" in journal.content.decode()


def test_only_photos_have_a_label(office, planned, bureau):
    document = attachments.add_attachment(
        planned,
        SimpleUploadedFile("plan.pdf", files.PDF, content_type="application/pdf"),
        kind=AttachmentKind.DOCUMENT,
        actor=bureau,
    )
    url = reverse("attachments:label", args=[document.pk])
    assert office.post(url, {"label": "avant"}).status_code == 404
    document.refresh_from_db()
    assert document.label == ""


def test_the_technician_never_uses_the_office_address(field, planned):
    photo = _photo(field, planned)
    assert (
        field.post(reverse("attachments:label", args=[photo.pk]), {"label": "apres"}).status_code
        == 403
    )


def test_the_pdf_caption_has_the_label(field, planned):
    _photo(field, planned, label="apres")
    _photo(field, planned)
    data = report.build(planned, produced_at=timezone.now())
    captions = [photo.caption for photo in data.photos]
    assert captions[0].startswith("Photo 1 · Après · ajoutée le ")
    assert captions[1].startswith("Photo 2 · ajoutée le ")
