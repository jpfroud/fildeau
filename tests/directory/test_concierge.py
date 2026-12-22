"""Concierge de l'immeuble (demande A10, D-616, D-617) : écrit une fois sur l'immeuble, choisi
ou écrit comme le contact sur place, au journal sans son téléphone (D-027)."""

from datetime import date

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.directory import services
from apps.directory.models import Building, Person
from tests import factories
from tests.seen import second_one_is_told

pytestmark = pytest.mark.django_db

ADDRESS = {"street": "Rue des Essais", "number": "4", "postal_code": "1000", "city": "Exempleville"}


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def building():
    return factories.building(street="Rue des Essais", number="4")


def _update(client, building, **concierge):
    url = reverse("directory:building_update", args=[building.pk])
    return client.post(url, {**ADDRESS, **concierge})


def _with_concierge(building, person):
    Building.objects.filter(pk=building.pk).update(concierge=person)


def test_a_known_person_becomes_the_concierge(office, bureau, building):
    person = factories.person(name="Paul Modèle")

    response = _update(office, building, concierge_id=str(person.pk))

    assert response.status_code == 302
    building.refresh_from_db()
    assert building.concierge == person
    entry = AuditEntry.objects.get(action="building.update", field="concierge")
    assert (entry.old_value, entry.new_value, entry.actor) == ("", "Paul Modèle", bureau)


def test_a_written_concierge_is_created_and_the_phone_stays_out_of_the_journal(office, building):
    _update(office, building, concierge_name="Paul Modèle", concierge_phone="000 444 55 66")

    building.refresh_from_db()
    assert (building.concierge.name, building.concierge.phone) == ("Paul Modèle", "000 444 55 66")
    values = AuditEntry.objects.values_list("old_value", "new_value")
    assert not any("444" in value for pair in values for value in pair)


def test_the_same_name_takes_back_the_concierge_and_completes_the_phone(office, building):
    concierge = factories.person(name="Paul Modèle", phone="")
    _with_concierge(building, concierge)

    response = _update(office, building, concierge_name="paul modele", concierge_phone="000 1")

    assert response.status_code == 302
    assert Person.objects.count() == 1
    assert "Modifications enregistrées." in office.get(response.url).content.decode()
    concierge.refresh_from_db()
    assert concierge.phone == "000 1"
    assert not AuditEntry.objects.filter(action="building.update").exists()


def test_an_occupant_of_the_building_is_taken_back_instead_of_a_double(office, bureau, building):
    occupant = factories.person(name="Anne Exemple")
    services.record_occupant(
        location=factories.location(building),
        person=occupant,
        start_date=date(2025, 1, 1),
        actor=bureau,
    )

    _update(office, building, concierge_name="Anne Exemple")

    building.refresh_from_db()
    assert building.concierge == occupant
    assert Person.objects.filter(name="Anne Exemple").count() == 1


def test_an_empty_picker_removes_the_concierge(office, building):
    _with_concierge(building, factories.person(name="Paul Modèle"))

    _update(office, building)

    building.refresh_from_db()
    assert building.concierge is None
    entry = AuditEntry.objects.get(action="building.update", field="concierge")
    assert (entry.old_value, entry.new_value) == ("Paul Modèle", "")


def test_a_person_gone_from_the_directory_is_refused(office, building):
    response = _update(office, building, concierge_id="999999999")

    assert response.status_code == 200
    assert "recherchez-la à nouveau" in response.content.decode()
    building.refresh_from_db()
    assert building.concierge is None


def test_the_building_and_person_pages_show_the_concierge(office, building):
    concierge = factories.person(name="Paul Modèle", phone="000 444 55 66")
    _with_concierge(building, concierge)

    sheet = office.get(reverse("directory:building", args=[building.pk])).content.decode()
    page = office.get(reverse("directory:person", args=[concierge.pk])).content.decode()
    form = office.get(reverse("directory:building_update", args=[building.pk])).content.decode()

    assert "Paul Modèle" in sheet and 'href="tel:' in sheet
    assert "Concierge de" in page and str(building) in page
    assert f'name="concierge_id" value="{concierge.pk}"' in form


def test_the_concierge_picker_suggests_and_chooses_people(office):
    person = factories.person(name="Paul Modèle")
    suggest_url = reverse("directory:suggest", args=["personnes"])
    choose_url = reverse("directory:choose", args=["personnes"])

    suggested = office.get(suggest_url, {"prefixe": "concierge", "concierge_name": "Paul Mod"})
    chosen = office.get(choose_url, {"prefixe": "concierge", "id": person.pk})

    assert "Paul Modèle" in suggested.content.decode()
    assert "#picker-concierge" in suggested.content.decode()
    assert f'name="concierge_id" value="{person.pk}"' in chosen.content.decode()
    assert office.get(choose_url, {"prefixe": "invoice"}).status_code == 404


def test_the_field_cannot_set_a_concierge(login_client, technicien, building):
    person = factories.person()

    response = _update(login_client(technicien), building, concierge_id=str(person.pk))

    assert response.status_code == 403
    building.refresh_from_db()
    assert building.concierge is None


def test_two_people_changing_the_concierge_the_second_is_told(
    login_client, bureau, direction, building
):
    """Fusion avec la version commune (D-661) : le concierge entre dans l'empreinte de la fiche ;
    deux personnes qui le changent, la deuxième est avertie et rien d'elle n'est écrit."""
    first, other = factories.person(name="Paul Modèle"), factories.person(name="Lina Essai")
    url = reverse("directory:building_update", args=[building.pk])
    two = login_client(bureau), login_client(direction)
    change, later = {"concierge_id": str(first.pk)}, {"concierge_id": str(other.pk)}
    second_one_is_told(*two, url, change=change, other=later, label="(Concierge)")
    building.refresh_from_db()
    assert building.concierge == first
