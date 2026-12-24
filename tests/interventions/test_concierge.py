"""Concierge de l'immeuble dans « Nouvelle intervention » et sa modification (spéc. 023, FR-025,
SC-009, D-616) : noté une fois sur l'immeuble, rempli d'avance ensuite, jamais retiré d'ici."""

from datetime import date

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.directory.models import Building
from apps.interventions.forms import RequestUpdateForm
from tests import factories
from tests.interventions.test_create import PHONE_CALL, _created

pytestmark = pytest.mark.django_db

URL = "/interventions/nouvelle/"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def building():
    return factories.building(street="Rue des Essais", number="4")


def _with_concierge(building, person):
    Building.objects.filter(pk=building.pk).update(concierge=person)
    building.refresh_from_db()


def _at(building, **changes):
    """La demande téléphonique, pour un logement connu de cet immeuble."""
    place = factories.location(building)
    return {
        **PHONE_CALL,
        "building_id": building.pk,
        "street": "",
        "number": "",
        "postal_code": "",
        "city": "",
        "location_id": place.pk,
        **changes,
    }


def test_a_concierge_written_in_the_form_becomes_the_building_concierge(office, bureau):
    created = _created(
        office.post(
            URL, {**PHONE_CALL, "concierge_name": "Paul Modèle", "concierge_phone": "000 222 22 22"}
        )
    )
    concierge = created.location.building.concierge
    assert (concierge.name, concierge.phone) == ("Paul Modèle", "000 222 22 22")
    entry = AuditEntry.objects.get(action="building.update", field="concierge")
    assert (entry.new_value, entry.actor) == ("Paul Modèle", bureau)


def test_a_concierge_chosen_in_the_directory_becomes_the_building_concierge(office, building):
    person = factories.person(name="Paul Modèle")
    _created(office.post(URL, _at(building, concierge_id=person.pk)))
    building.refresh_from_db()
    assert building.concierge == person


def test_the_next_intervention_shows_the_concierge_without_writing_it_again(office, building):
    _with_concierge(building, factories.person(name="Paul Modèle", phone="000 222 22 22"))
    page = office.get(f"{URL}?immeuble={building.pk}").content.decode()
    picker = page[page.index('id="picker-concierge"') :][:1500]
    assert f'name="concierge_id" value="{building.concierge.pk}"' in picker
    assert "Paul Modèle" in picker


def test_an_empty_concierge_field_keeps_the_building_concierge(office, building):
    person = factories.person(name="Paul Modèle")
    _with_concierge(building, person)
    _created(office.post(URL, _at(building, concierge_id="", concierge_name="")))
    building.refresh_from_db()
    assert building.concierge == person
    assert not AuditEntry.objects.filter(field="concierge").exists()


def test_a_contact_saved_as_concierge_becomes_the_concierge_of_a_building_without_one(
    office, building
):
    created = _created(office.post(URL, _at(building, contact_role="concierge")))
    building.refresh_from_db()
    assert building.concierge == created.onsite_contact


def test_a_contact_saved_as_concierge_never_replaces_the_building_concierge(office, building):
    person = factories.person(name="Paul Modèle")
    _with_concierge(building, person)
    _created(office.post(URL, _at(building, contact_role="concierge")))
    building.refresh_from_db()
    assert building.concierge == person


def test_choosing_a_building_fills_its_concierge(office, building):
    _with_concierge(building, factories.person(name="Paul Modèle"))
    url = reverse("directory:choose", args=["immeubles"])
    page = office.get(f"{url}?id={building.pk}").content.decode()
    picker = page[page.index('id="picker-concierge"') :][:1500]
    assert 'hx-swap-oob="true"' in picker[:200]
    assert "Paul Modèle" in picker


def test_the_correction_shows_the_building_concierge(office, bureau, building):
    _with_concierge(building, factories.person(name="Paul Modèle"))
    job = factories.intervention(bureau, location_=factories.location(building))
    page = office.get(reverse("interventions:update", args=[job.number])).content.decode()
    picker = page[page.index('id="picker-concierge"') :][:1500]
    assert "Paul Modèle" in picker


def test_a_correction_that_only_changes_the_concierge_says_it_is_saved(office, bureau, building):
    job = factories.intervention(bureau, location_=factories.location(building))
    data = {
        name: "" if value is None else value
        for name, value in RequestUpdateForm.initial_for(job).items()
    }
    data |= {"description": job.description, "concierge_name": "Paul Modèle"}
    response = office.post(reverse("interventions:update", args=[job.number]), data, follow=True)
    assert "enregistrée" in response.content.decode()
    building.refresh_from_db()
    assert building.concierge.name == "Paul Modèle"


# Fiches (FR-026) et droits (FR-027) -------------------------------------------------------------

DAY = date(2026, 3, 10)


@pytest.fixture
def concierge():
    return factories.person(name="Paul Modèle", phone="000 222 22 22")


@pytest.fixture
def job(bureau, building, concierge):
    _with_concierge(building, concierge)
    return factories.intervention(bureau, location_=factories.location(building))


def test_the_office_sheet_shows_the_concierge(office, job, concierge):
    page = office.get(reverse("interventions:detail", args=[job.number])).content.decode()
    assert "<dt>Concierge</dt>" in page
    assert reverse("directory:person", args=[concierge.pk]) in page
    assert 'href="tel:0002222222"' in page


def test_the_office_sheet_never_shows_the_same_person_twice(office, job, concierge):
    job.__class__.objects.filter(pk=job.pk).update(
        onsite_contact=concierge, onsite_contact_role="concierge"
    )
    page = office.get(reverse("interventions:detail", args=[job.number])).content.decode()
    assert "<dt>Concierge</dt>" not in page
    assert "Paul Modèle" in page


def test_the_worker_sheet_shows_the_concierge_with_call(bureau, technicien, job, login_client):
    factories.planned(bureau, [technicien], DAY, intervention_=job)
    page = login_client(technicien).get(reverse("field:detail", args=[job.number])).content
    page = page.decode()
    card = page[page.index('aria-labelledby="concierge"') :][:900]
    assert "Paul Modèle" in card
    assert 'href="tel:0002222222"' in card
    assert "Appeler" in card


def test_the_worker_sheet_never_shows_the_same_person_twice(
    bureau, technicien, job, concierge, login_client
):
    job.__class__.objects.filter(pk=job.pk).update(
        onsite_contact=concierge, onsite_contact_role="concierge"
    )
    factories.planned(bureau, [technicien], DAY, intervention_=job)
    page = login_client(technicien).get(reverse("field:detail", args=[job.number])).content
    assert b'aria-labelledby="concierge"' not in page
    assert page.decode().count("Paul Modèle") == 2  # le nom, puis « Appeler Paul Modèle »


def test_the_field_reads_the_concierge_only_on_its_own_interventions(
    bureau, technicien, technicien_b, job, building, concierge, login_client
):
    factories.planned(bureau, [technicien], DAY, intervention_=job)
    sub = factories.subcontractor(factories.company(bureau))
    for user in (technicien_b, sub):
        client = login_client(user)
        response = client.get(reverse("field:detail", args=[job.number]))
        assert response.status_code in (403, 404)
        assert b"Paul Mod" not in response.content


def test_the_directory_and_its_pickers_stay_closed_to_the_field(
    bureau, technicien, job, building, concierge, login_client
):
    """Le sous-traitant ne voit aucun dépannage : seulement les chantiers de son équipe."""
    sub = factories.subcontractor(factories.company(bureau))
    factories.planned(bureau, [technicien], DAY, intervention_=job)
    urls = [
        reverse("directory:person", args=[concierge.pk]),
        reverse("directory:building", args=[building.pk]),
        reverse("directory:building_update", args=[building.pk]),
        reverse("directory:suggest", args=["personnes"]) + "?prefixe=concierge&concierge_name=Paul",
        reverse("directory:choose", args=["personnes"]) + f"?prefixe=concierge&id={concierge.pk}",
        reverse("directory:choose", args=["immeubles"]) + f"?id={building.pk}",
    ]
    for user in (technicien, sub):
        client = login_client(user)
        for url in urls:
            response = client.get(url)
            assert response.status_code in (302, 403, 404), url
            assert b"Paul Mod" not in response.content, url
    # Sur sa propre intervention, le technicien le voit comme le contact (FR-027).
    page = login_client(technicien).get(reverse("field:detail", args=[job.number]))
    assert b"Paul Mod" in page.content
