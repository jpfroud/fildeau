"""Le même bon deux fois (recette du 22.12.2026, D-748 et D-749) : deux personnes qui le traitent en
même temps, une régie qui renvoie le même bon ou relance avec la même référence. Données fictives.
"""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils.html import escape

from apps.intake import already, second, services
from apps.intake.models import OrderStatus, ReceivedOrder
from apps.interventions.access import interventions_visible_to
from apps.interventions.models import Intervention
from tests import factories, files
from tests.interventions.test_create import PHONE_CALL

from . import samples
from .test_services import _request_data

pytestmark = pytest.mark.django_db

WORDS = "elle est là seulement après 17 h"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def colleague(login_client, direction):
    return login_client(direction)


def _create(client, order, **extra):
    return client.post(reverse("intake:create_request", args=[order.pk]), PHONE_CALL | extra)


# Deux personnes (R07-1) -----------------------------------------------------------------------


def test_the_second_person_keeps_what_she_wrote(office, colleague, deposit, bureau):
    """La seconde personne perdait tout : « Ce bon a déjà été traité », et une page vide."""
    order = deposit()
    first = _create(office, order, description="Fuite sous l'évier.")
    job = Intervention.objects.get()
    assert first["Location"] == reverse("interventions:detail", args=[job.number])

    response = _create(
        colleague, order, description=f"Fuite sous l'évier. {WORDS}", priority="urgent"
    )
    page = response.content.decode()
    assert response.status_code == 409 and Intervention.objects.count() == 1
    who = f"Ce bon a déjà été traité par {bureau.display_name} : intervention {job.number}."
    assert who in page and "Ce que vous aviez écrit" in page
    assert WORDS in page and "Dans l'intervention : Fuite sous l&#x27;évier." in page
    assert reverse("interventions:update", args=[job.number]) in page
    # Seulement ce qui diffère : le demandeur, l'adresse et le contact sont les mêmes.
    labels = [item.label for item in response.context["written"]]
    assert labels == ["Description", "Priorité"]


def test_everything_is_shown_when_the_bon_was_set_aside(office, colleague, deposit, direction):
    order = deposit()
    services.dismiss(order, "Publicité", actor=direction)
    page = _create(office, order, description=WORDS).content.decode()
    said = f"Ce bon a déjà été traité par {direction.display_name} : sans suite."
    assert said in page and WORDS in page and PHONE_CALL["street"] in page
    assert reverse("intake:detail", args=[order.pk]) in page
    assert "Dans l'intervention" not in page


def test_the_chosen_documents_are_said_not_added(office, colleague, deposit):
    order = deposit()
    _create(office, order)
    photo = SimpleUploadedFile("plan.jpg", files.image_bytes("JPEG"), "image/jpeg")
    page = _create(colleague, order, files=[photo], description=WORDS).content.decode()
    assert "Les documents choisis ne sont pas ajoutés." in page


def test_a_double_send_by_the_same_person_opens_her_intervention(office, deposit):
    order = deposit()
    _create(office, order)
    job = Intervention.objects.get()
    again = _create(office, order)
    assert again.status_code == 302
    assert again["Location"] == reverse("interventions:detail", args=[job.number])
    assert Intervention.objects.count() == 1


def test_a_bon_processed_while_the_form_is_being_saved(office, deposit, direction, monkeypatch):
    """Course perdue pendant l'enregistrement lui-même : même page, une seule intervention."""
    order = deposit()
    monkeypatch.setattr(services, "is_processed", lambda pk: False)
    real = services.create_request

    def late(*args, **kwargs):
        services.dismiss(ReceivedOrder.objects.get(pk=order.pk), "Doublon", actor=direction)
        return real(*args, **kwargs)

    monkeypatch.setattr(services, "create_request", late)
    response = _create(office, order, description=WORDS)
    assert response.status_code == 409 and WORDS in response.content.decode()
    assert not Intervention.objects.exists()


def test_what_was_written_is_escaped_and_never_kept(office, colleague, deposit):
    order = deposit()
    _create(office, order)
    page = _create(colleague, order, description="<script>alert(1)</script>").content.decode()
    assert "<script>alert(1)" not in page and escape("<script>alert(1)</script>") in page
    from apps.core.models import AuditEntry

    assert not AuditEntry.objects.filter(new_value__contains="alert(1)").exists()


def test_a_technician_never_reaches_the_second_page(login_client, technicien, office, deposit):
    order = deposit()
    _create(office, order)
    assert _create(login_client(technicien), order).status_code == 403


def test_spaces_accents_and_phone_forms_are_not_a_difference(bureau, deposit):
    order = deposit()
    job, _ = services.create_request(order, _request_data(), actor=bureau)
    sent = PHONE_CALL | {
        "requester_name": PHONE_CALL["requester_name"].upper(),
        "contact_phone": PHONE_CALL["contact_phone"].replace(" ", ""),
    }
    assert second.not_kept(sent, job) == []


# Même référence, ou même fichier (R07-2) ------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "key"),
    [
        ("BT-7101", "BT7101"),
        ("bt 7101", "BT7101"),
        ("Bt.7101/é", "BT7101E"),
        ("12", ""),
        ("ABCDE", ""),
        ("", ""),
    ],
)
def test_reference_key(written, key):
    assert already.reference_key(written) == key


def _job(bureau, reference, status="a_planifier"):
    job = factories.intervention(bureau, work_order_ref=reference)
    if status != "a_planifier":
        factories.force_status(job, status)
    return job


def _reminder(deposit, reference="BT-7101", number="13"):
    return deposit(samples.bon_pdf(reference, number), f"rappel-{number}.pdf")


def test_the_same_reference_is_said_on_the_bon_and_in_the_form(office, deposit, bureau):
    job = _job(bureau, "BT 7101")
    order = _reminder(deposit)
    said = "Une intervention existe déjà pour BT-7101 :"
    attach = f"{reverse('intake:attach', args=[order.pk])}?demande={job.number}"
    page = office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert said in page and "</a>, à planifier." in page
    assert f'<a class="button" href="{attach}">Rattacher à {job.number}</a>' in page
    assert ">Créer quand même</a>" in page
    form = office.get(reverse("intake:create_request", args=[order.pk])).content.decode()
    assert said in form and attach in form
    # Jamais bloquant.
    assert _create(office, order).status_code == 302


def test_the_proposed_intervention_is_already_chosen(office, deposit, bureau):
    job = _job(bureau, "BT-7101")
    factories.intervention(bureau)
    order = _reminder(deposit)
    url = f"{reverse('intake:attach', args=[order.pk])}?demande={job.number}"
    page = office.get(url).content.decode()
    assert f">Rattacher à {job.number}</button>" in page
    assert page.index(">Même référence</h3>") < page.index(">Autres interventions</h3>")
    assert f'value="{job.number}" id="demande-1-1"' in page


def test_the_same_file_is_said_even_without_a_reference(office, deposit, bureau):
    content = samples.text_pdf("Régie Fictive SA", "Fuite au troisième étage, merci de passer.")
    first = deposit(content, "a.pdf")
    job, _ = services.create_request(first, _request_data(), actor=bureau)
    order = deposit(content, "b.pdf")
    page = office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert "Une intervention existe déjà pour ce fichier :" in page and job.number in page
    assert "Ce fichier a déjà été reçu" not in page  # une seule phrase pour le même fait


def test_a_cancelled_intervention_says_nothing(office, deposit, bureau):
    _job(bureau, "BT-7101", "annulee")
    order = _reminder(deposit)
    page = office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert "existe déjà pour" not in page and ">Créer l'intervention</a>" in page


def test_two_waiting_bons_with_the_same_reference(office, deposit):
    first, second_bon = _reminder(deposit), _reminder(deposit, number="14")
    page = office.get(reverse("intake:detail", args=[second_bon.pk])).content.decode()
    assert "BT-7101 est aussi la référence d'un autre bon à traiter :" in page
    assert reverse("intake:detail", args=[first.pk]) in page


def test_the_list_marks_what_is_already_received(office, deposit, bureau):
    _job(bureau, "BT-7101")
    known, fresh = _reminder(deposit), _reminder(deposit, "BT-9999", "15")
    marked = already.known_references([known, fresh])
    assert marked == {known.pk}
    page = office.get(reverse("intake:inbox")).content.decode()
    assert page.count('<span class="hint">Déjà reçu</span>') == 1


def test_the_first_of_two_waiting_bons_is_not_marked(deposit):
    first, again = _reminder(deposit), _reminder(deposit, number="14")
    assert already.known_references([first, again]) == {again.pk}


def test_a_processed_bon_says_nothing_more(deposit, bureau):
    _job(bureau, "BT-7101")
    order = _reminder(deposit)
    services.dismiss(order, "Doublon", actor=bureau)
    order.refresh_from_db()
    assert order.status == OrderStatus.SANS_SUITE
    assert not already.already(order, interventions_visible_to(bureau))
