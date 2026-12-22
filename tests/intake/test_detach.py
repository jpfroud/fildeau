"""« Détacher ce bon » (décision 25 du plan commun, D-442) : un bon rattaché, ou devenu une
intervention, revient « À traiter » avec son fichier ; sa pièce jointe est retirée de
l'intervention, la ligne et le journal restent. Données fictives.
"""

import pytest
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.intake import services
from apps.intake.models import OrderStatus, ReceivedOrder
from apps.interventions import attachments
from apps.interventions.models import AttachmentKind
from tests import factories

from . import samples
from .test_services import _request_data

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def attached(deposit, bureau):
    """Un bon déposé puis rattaché à une intervention existante."""
    order = deposit()
    intervention = factories.intervention(bureau)
    attachment = services.attach(order, intervention, "BT-77", actor=bureau)
    order.refresh_from_db()
    return order, intervention, attachment


def test_detach_brings_the_bon_back_with_its_file(
    attached, bureau, django_capture_on_commit_callbacks
):
    order, intervention, attachment = attached
    with django_capture_on_commit_callbacks(execute=True):
        services.detach(order, actor=bureau)
    order.refresh_from_db()
    attachment.refresh_from_db()
    assert order.status == OrderStatus.A_TRAITER and order.is_open
    assert order.intervention is None and order.attachment is None
    assert order.processed_at is None and order.processed_by is None
    # Le fichier est de nouveau celui du bon, dans les bons reçus ; la pièce jointe est retirée.
    assert order.file.name.startswith("bons-recus/")
    with default_storage.open(order.file.name, "rb") as handle:
        assert handle.read() == samples.bon_pdf()
    assert attachment.is_removed and not default_storage.exists(attachment.file.name)
    entry = AuditEntry.objects.get(action="bon.detach", object_id=str(order.pk))
    assert entry.old_value == intervention.number
    # L'intervention et sa référence ne changent pas.
    intervention.refresh_from_db()
    assert intervention.work_order_ref == "BT-77"


def test_a_detached_bon_can_be_attached_again(attached, bureau):
    order, _, _ = attached
    services.detach(order, actor=bureau)
    other = factories.intervention(bureau)
    services.attach(order, other, actor=bureau)
    order.refresh_from_db()
    assert order.status == OrderStatus.RATTACHE and order.intervention == other
    assert other.attachments.filter(kind=AttachmentKind.BON, removed_at=None).count() == 1


def test_a_bon_that_became_an_intervention_can_be_detached(deposit, bureau, regie):
    order = deposit()
    data = _request_data(requester_id=str(regie.pk), work_order_ref=samples.REFERENCE)
    intervention, _ = services.create_request(order, data, actor=bureau)
    services.detach(order, actor=bureau)
    order.refresh_from_db()
    assert order.status == OrderStatus.A_TRAITER and order.has_file
    assert not intervention.attachments.filter(removed_at=None).exists()


def test_nothing_changes_twice_or_once_the_file_was_removed(attached, bureau):
    order, _, attachment = attached
    services.detach(order, actor=bureau)
    with pytest.raises(ValidationError, match="plus joint"):
        services.detach(order, actor=bureau)

    other = factories.intervention(bureau)
    again = services.attach(ReceivedOrder.objects.get(pk=order.pk), other, actor=bureau)
    attachments.remove_attachment(again, actor=bureau)
    with pytest.raises(ValidationError, match="a été retiré"):
        services.detach(order, actor=bureau)
    order.refresh_from_db()
    assert order.status == OrderStatus.RATTACHE and order.intervention == other


def test_detach_from_the_bon_page(office, attached):
    order, intervention, _ = attached
    page = office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert reverse("intake:detach", args=[order.pk]) in page
    response = office.post(reverse("intake:detach", args=[order.pk]))
    assert response["Location"] == reverse("intake:detail", args=[order.pk])
    page = office.get(response["Location"]).content.decode()
    assert f"détaché de l&#x27;intervention {intervention.number}" in page
    assert reverse("intake:attach", args=[order.pk]) in page
    # Une seconde fois (autre onglet) : un message, rien d'autre.
    office.post(reverse("intake:detach", args=[order.pk]))
    page = office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert "plus joint à une intervention" in page


def test_the_office_fiche_offers_detach(office, attached, login_client, technicien):
    order, intervention, _ = attached
    fiche = office.get(reverse("interventions:detail", args=[intervention.number]))
    assert reverse("intake:detach", args=[order.pk]) in fiche.content.decode()
    # Jamais pour le technicien, ni sur la fiche d'une intervention sans bon joint.
    plain = factories.intervention(order.processed_by)
    fiche = office.get(reverse("interventions:detail", args=[plain.number]))
    assert "Détacher ce bon" not in fiche.content.decode()
    technician = login_client(technicien)
    assert technician.post(reverse("intake:detach", args=[order.pk])).status_code == 403
    order.refresh_from_db()
    assert order.status == OrderStatus.RATTACHE


def test_detach_is_post_only(office, attached):
    order, _, _ = attached
    assert office.get(reverse("intake:detach", args=[order.pk])).status_code == 405
