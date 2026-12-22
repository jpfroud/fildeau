"""« Détacher ce bon » (décision 25 du plan commun, D-442) : un bon rattaché, ou devenu une
intervention, revient « À traiter » avec son fichier ; sa pièce jointe est retirée de
l'intervention, la ligne et le journal restent. Ce qu'il avait écrit sur l'intervention part avec
lui, ce qui se lit dans son PDF revient (recette du 22.12.2026, D-747). Données fictives.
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
    # La référence qu'il avait apportée part avec lui (recette du 22.12.2026, R06-1, D-747).
    intervention.refresh_from_db()
    assert intervention.work_order_ref == ""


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


# Ce que le bon avait écrit sur l'intervention (recette du 22.12.2026, R06-1, D-747) ------------


def _attached(deposit, bureau, intervention, given, reference="RPF-7001", **contact):
    order = deposit(samples.bon_pdf(given), f"{given}.pdf")
    read = services.ReadContact(**contact) if contact else None
    services.attach(order, intervention, reference, actor=bureau, contact=read)
    order.refresh_from_db()
    return order


def test_detach_takes_its_reference_away(deposit, bureau, office):
    """« RPF-7001 » restait sur la mauvaise intervention : fiche, recherche, rapport envoyé."""
    job = factories.intervention(bureau)
    order = _attached(deposit, bureau, job, "RPF-7001")
    said = f"La référence RPF-7001 est retirée de {job.number}."
    # Dit avant le choix, sur la page du bon et sur la fiche de l'intervention.
    assert said in office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    fiche = office.get(reverse("interventions:detail", args=[job.number])).content.decode()
    assert said in fiche
    response = office.post(reverse("intake:detach", args=[order.pk]), follow=True)
    assert said in response.content.decode()
    job.refresh_from_db()
    assert job.work_order_ref == ""
    changes = AuditEntry.objects.filter(action="intervention.update", field="work_order_ref")
    entry = changes.order_by("pk").last()
    assert entry.old_value == "RPF-7001" and entry.new_value == ""


def test_detach_brings_the_former_reference_back(deposit, bureau, office):
    job = factories.intervention(bureau, work_order_ref="BT-2026-0101")
    order = _attached(deposit, bureau, job, "BT-7003", "BT-7003")
    page = office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert f"La référence BT-7003 est retirée de {job.number} : BT-2026-0101 y revient." in page
    services.detach(order, actor=bureau)
    job.refresh_from_db()
    assert job.work_order_ref == "BT-2026-0101"


def test_a_reference_changed_by_hand_stays(deposit, bureau, office):
    from apps.interventions import services as interventions

    job = factories.intervention(bureau)
    order = _attached(deposit, bureau, job, "RPF-7001")
    interventions.set_work_order_ref(job, "BT-A-LA-MAIN", actor=bureau)
    said = f"La référence de {job.number}, changée depuis à la main, reste BT-A-LA-MAIN."
    assert said in office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    services.detach(order, actor=bureau)
    job.refresh_from_db()
    assert job.work_order_ref == "BT-A-LA-MAIN"


def test_the_same_reference_already_there_stays(deposit, bureau, office):
    """L'intervention, notée au téléphone, avait déjà cette référence : le bon n'a rien écrit."""
    job = factories.intervention(bureau, work_order_ref="RPF-7001")
    order = _attached(deposit, bureau, job, "RPF-7001")
    page = office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert f"La référence RPF-7001 reste sur {job.number}." in page
    services.detach(order, actor=bureau)
    job.refresh_from_db()
    assert job.work_order_ref == "RPF-7001"


def test_a_bon_attached_before_the_trace_existed(deposit, bureau):
    """Rattaché par la version d'avant : la référence lue sur le bon est la sienne."""
    job = factories.intervention(bureau)
    order = _attached(deposit, bureau, job, "RPF-7001")
    ReceivedOrder.objects.filter(pk=order.pk).update(given_reference="", replaced_reference="")
    services.detach(ReceivedOrder.objects.get(pk=order.pk), actor=bureau)
    job.refresh_from_db()
    assert job.work_order_ref == ""


def test_two_bons_leave_nothing_behind_in_any_order(deposit, bureau):
    job = factories.intervention(bureau, work_order_ref="BT-0001")
    first = _attached(deposit, bureau, job, "BT-1111", "BT-1111")
    second = _attached(deposit, bureau, job, "BT-2222", "BT-2222")
    services.detach(first, actor=bureau)
    job.refresh_from_db()
    assert job.work_order_ref == "BT-2222"
    services.detach(second, actor=bureau)
    job.refresh_from_db()
    assert job.work_order_ref == "BT-0001"


def test_a_created_intervention_loses_the_reference_of_its_bon(deposit, bureau, regie):
    order = deposit()
    data = _request_data(requester_id=str(regie.pk), work_order_ref=samples.REFERENCE)
    job, _ = services.create_request(order, data, actor=bureau)
    services.detach(ReceivedOrder.objects.get(pk=order.pk), actor=bureau)
    job.refresh_from_db()
    assert job.work_order_ref == ""


def test_the_contact_of_the_bon_leaves_with_it(deposit, bureau, office):
    """Un bon rattaché par erreur ne laisse pas non plus son locataire (R06-1 avec R06-3)."""
    former = factories.person("Mme Quinte Modèle", "078 000 71 05")
    job = factories.intervention(bureau, onsite_contact=former, onsite_contact_role="concierge")
    contact = {"name": "M. Quatuor Modèle", "phone": "078 000 71 04", "role": "occupant"}
    order = _attached(deposit, bureau, job, "RPF-7001", **contact)
    job.refresh_from_db()
    assert job.onsite_contact.name == "M. Quatuor Modèle"
    assert job.onsite_contact.phone == "078 000 71 04" and job.onsite_contact_role == "occupant"
    page = office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert "Le contact ajouté avec ce bon est retiré aussi : celui d&#x27;avant y revient." in page
    services.detach(order, actor=bureau)
    job.refresh_from_db()
    assert job.onsite_contact == former and job.onsite_contact_role == "concierge"


def test_a_contact_changed_by_hand_stays(deposit, bureau):
    job = factories.intervention(bureau)
    order = _attached(deposit, bureau, job, "RPF-7001", name="M. Quatuor Modèle")
    chosen = factories.person("Mme Choisie Modèle")
    type(job).objects.filter(pk=job.pk).update(onsite_contact=chosen)
    services.detach(order, actor=bureau)
    job.refresh_from_db()
    assert job.onsite_contact == chosen


def test_everything_read_in_the_pdf_comes_back(deposit, bureau, office):
    """R06-2 : contact, téléphone et problème, effacés au traitement (D-446), sont relus."""
    lines = (
        samples.REGIE,
        "Bon de travail n° RPF-7001",
        f"Immeuble : {samples.STREET} 12, {samples.POSTAL_CODE} {samples.CITY}",
        "Étage : 4e",
        "Locataire : M. Quatuor Modèle",
        "Téléphone : 078 000 71 04",
        "Problème :",
        "Robinet de la cuisine à remplacer.",
    )
    order = deposit(samples.text_pdf(*lines))
    job = factories.intervention(bureau)
    services.attach(order, job, "RPF-7001", actor=bureau)
    order.refresh_from_db()
    assert not order.proposed_contact_name and not order.proposed_problem
    services.detach(order, actor=bureau)
    order.refresh_from_db()
    assert order.proposed_contact_name == "M. Quatuor Modèle"
    assert order.proposed_contact_phone == "078 000 71 04"
    assert order.proposed_problem == "Robinet de la cuisine à remplacer."
    page = office.get(reverse("intake:create_request", args=[order.pk])).content.decode()
    assert "M. Quatuor Modèle" in page and "Robinet de la cuisine à remplacer." in page


def test_detach_goes_on_when_the_pdf_cannot_be_read_again(attached, bureau, monkeypatch):
    from apps.intake import reading

    order, _, _ = attached
    monkeypatch.setattr(reading, "read_pdf", lambda *args, **kwargs: reading.NOT_READ)
    services.detach(order, actor=bureau)
    order.refresh_from_db()
    assert order.is_open and order.proposed_reference == samples.REFERENCE
