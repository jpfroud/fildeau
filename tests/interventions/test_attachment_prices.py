"""Documents d'une intervention et prix (D-643) : « Bureau seulement » d'avance, à l'ajout sur la
fiche, dans « Nouvelle intervention » et pour un bon reçu ; « Contient des prix » les garde au
bureau ; « Montrer au technicien » en un toucher ; les photos restent montrées. Mêmes règle et
mots que les documents d'un chantier (C-G11). Fichiers fictifs seulement."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.intake import services as intake
from apps.intake.models import Problem, Source
from apps.interventions import attachments
from apps.interventions.models import Attachment, AttachmentKind
from tests import factories, files
from tests.intake import samples
from tests.intake.conftest import upload
from tests.interventions.test_create import PHONE_CALL, URL

pytestmark = pytest.mark.django_db

PRICES_HIDDEN = (
    "Un document qui contient des prix reste au bureau : choisissez «\u00a0Bureau "
    "seulement\u00a0» ou décochez «\u00a0Contient des prix\u00a0»."
)


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _add(client, intervention, **data):
    return client.post(reverse("interventions:attachments_add", args=[intervention.number]), data)


def _state():
    return list(Attachment.objects.values_list("kind", "visible_to_field", "has_prices"))


def test_a_document_added_on_the_sheet_stays_at_the_office(office, bureau):
    job = factories.intervention(bureau)
    assert _add(office, job, documents=[files.pdf("devis.pdf")]).status_code == 302
    assert _state() == [("document", False, False)]


def test_shown_to_the_technician_when_chosen(office, bureau):
    job = factories.intervention(bureau)
    _add(office, job, documents=[files.pdf("plan.pdf")], visibility="equipe")
    assert _state() == [("document", True, False)]


def test_a_document_with_prices_is_never_shown(office, bureau):
    job = factories.intervention(bureau)
    sent = {"documents": [files.pdf("devis.pdf")], "has_prices": "on", "visibility": "equipe"}
    response = _add(office, job, **sent)
    assert response.status_code == 200
    assert PRICES_HIDDEN in response.content.decode()
    assert not Attachment.objects.exists()
    _add(office, job, documents=[files.pdf("devis.pdf")], has_prices="on")
    assert _state() == [("document", False, True)]
    attachment = Attachment.objects.get()
    assert attachments.set_visibility(attachment, True, actor=bureau) is False
    url = reverse("attachments:visibility", args=[attachment.pk])
    page = office.post(url, {"visible": "1"}, follow=True).content.decode()
    assert "Un document qui contient des prix reste au bureau." in page
    assert "Montrer au technicien<span" not in page and "Contient des prix" in page
    assert _state() == [("document", False, True)]


def test_the_technician_opens_only_what_is_shown(office, bureau, technicien, login_client):
    job = factories.planned(bureau, [technicien], timezone.localdate() + timedelta(days=3))
    _add(office, job, documents=[files.pdf("devis.pdf")], has_prices="on")
    _add(office, job, documents=[files.pdf("plan.pdf")], visibility="equipe")
    priced, plan = Attachment.objects.order_by("pk")
    field = login_client(technicien)
    assert field.get(reverse("attachments:serve", args=[priced.pk])).status_code == 404
    assert field.get(reverse("attachments:serve", args=[plan.pk])).status_code == 200


def test_new_intervention_and_a_received_work_order_keep_documents_at_the_office(office, bureau):
    sent = {**PHONE_CALL, "documents": [files.pdf("devis.pdf")], "visibility": "equipe"}
    sent["has_prices"] = "on"
    assert PRICES_HIDDEN in office.post(URL, sent).content.decode()
    assert not Attachment.objects.exists()
    office.post(URL, {**PHONE_CALL, "documents": [files.pdf("devis.pdf")]})
    assert _state() == [("document", False, False)]
    # Bon reçu par e-mail : ses documents passent par la même porte, sans choix ; une photo du
    # bureau reste montrée.
    job = factories.intervention(bureau)
    added = attachments.add_all(
        job,
        [
            (AttachmentKind.DOCUMENT, files.pdf("devis.pdf"), None),
            (AttachmentKind.PHOTO, files.image("photo.jpg", "JPEG"), None),
        ],
        actor=bureau,
    )
    assert [(a.kind, a.visible_to_field) for a in added] == [("document", False), ("photo", True)]


def test_a_received_order_keeps_the_choices_for_its_documents(office, bureau):
    """« Créer l'intervention » d'un bon reçu (D-643) : avec le fichier du bon, « Montré au
    technicien » montre l'autre document ; sans fichier (D-449), « Contient des prix » le garde
    au bureau, et le montrer ensuite est refusé."""
    prepared = intake.prepare(upload(samples.bon_pdf(), "bon.pdf", "application/pdf"))
    with_file = intake.store([prepared], source=Source.DEPOT, actor=bureau)[0]
    without_file = factories.received_order(problem=Problem.NO_ATTACHMENT)
    added = []
    for order, choice in (
        (with_file, {"visibility": "equipe"}),
        (without_file, {"has_prices": "on"}),
    ):
        url = reverse("intake:create_request", args=[order.pk])
        sent = PHONE_CALL | {"documents": [files.pdf("devis.pdf")]} | choice
        response = office.post(url, sent)
        assert response.status_code == 302, response.content.decode()[:2000]
        assert response["Location"].startswith("/interventions/"), response["Location"]
        added.append(Attachment.objects.filter(kind=AttachmentKind.DOCUMENT).latest("pk"))
    shown, priced = added
    assert (shown.visible_to_field, shown.has_prices) == (True, False)
    assert (priced.visible_to_field, priced.has_prices) == (False, True)
    url = reverse("attachments:visibility", args=[priced.pk])
    page = office.post(url, {"visible": "1"}, follow=True).content.decode()
    assert "Un document qui contient des prix reste au bureau." in page
    priced.refresh_from_db()
    assert not priced.visible_to_field


def test_the_add_box_says_who_sees_each_file(office, bureau):
    """Constat R05-9 : « Ajouter un fichier » de la fiche dit en une phrase directe qui voit
    chaque fichier, comme « Nouvelle intervention »."""
    job = factories.intervention(bureau)
    url = reverse("interventions:detail", args=[job.number])
    page = office.get(url).content.decode().replace("&#x27;", "'")
    assert "Caché au technicien ; vous pourrez le lui montrer." in page
    assert "« Bureau seulement » d'avance ; vous pourrez les montrer au technicien." in page
    assert "sauf si vous" not in page
