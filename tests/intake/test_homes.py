"""Le locataire connu dans l'immeuble, un nouveau logement à son nom, le concierge nommé par un bon
(R01-11 à R01-13, D-754 ; recette du 22.12.2026). Personnes et adresses inventées."""

import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.directory import services as directory
from apps.intake import homes
from apps.intake.models import ReceivedOrder
from apps.intake.views import initial_for
from apps.interventions.models import ContactRole, Intervention
from tests import factories
from tests.interventions.test_create import PHONE_CALL

from . import samples

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def building():
    return factories.building(samples.STREET, samples.NUMBER, samples.POSTAL_CODE, samples.CITY)


def _lives(building, bureau, name, *, floor="3", designation=""):
    place = factories.location(building, floor=floor, designation=designation)
    person = factories.person(name)
    directory.record_occupant(
        location=place, person=person, start_date=timezone.localdate(), actor=bureau
    )
    return place


def _bon(deposit, *lines, **changes):
    order = deposit(
        samples.text_pdf(
            "Régie Fictive",
            f"Bon de travail n° {samples.REFERENCE}",
            f"Immeuble : {samples.STREET} {samples.NUMBER}, {samples.POSTAL_CODE} {samples.CITY}",
            *lines,
        )
    )
    if changes:
        ReceivedOrder.objects.filter(pk=order.pk).update(**changes)
        order.refresh_from_db()
    return order


def _form(client, order) -> str:
    response = client.get(reverse("intake:create_request", args=[order.pk]))
    assert response.status_code == 200
    return response.content.decode()


def _send(client, order, **extra) -> Intervention:
    values = {name: value for name, value in initial_for(order).items() if value is not None}
    client.post(reverse("intake:create_request", args=[order.pk]), PHONE_CALL | values | extra)
    return Intervention.objects.latest("pk")


# Le logement (R01-11, R01-12) -------------------------------------------------------------------


def test_the_known_home_of_the_tenant_is_chosen(office, bureau, building, deposit):
    """Le bon ne dit que « 3e étage » : son logement 32 est choisi, aucun autre n'est créé."""
    home = _lives(building, bureau, "Mme Lou Fictif", designation="32")
    order = _bon(deposit, "Locataire : Mme Lou Fictif", "Étage : 3e étage")
    page = _form(office, order)
    assert f'name="location_id" value="{home.pk}"' in page
    assert "Mme Lou Fictif habite « Logement 32, étage 3 »" in page
    job = _send(office, order)
    assert job.location == home and building.locations.count() == 1


@pytest.mark.parametrize("line", ["Étage : 5e étage", "Appartement : 14"])
def test_a_home_that_does_not_fit_the_bon_is_only_said(office, bureau, building, deposit, line):
    """Le bon dit un autre étage ou un autre numéro : rien n'est choisi, la page le dit."""
    _lives(building, bureau, "Mme Lou Fictif", designation="32")
    order = _bon(deposit, "Locataire : Mme Lou Fictif", line)
    page = _form(office, order)
    assert 'name="location_id" value=""' in page
    assert "Le répertoire note Mme Lou Fictif dans « Logement 32, étage 3 »" in page


def test_the_same_floor_of_someone_else_is_never_taken(office, bureau, building, deposit):
    """« 3e étage » est déjà le logement d'une autre personne : un nouveau, au nom du locataire."""
    taken = _lives(building, bureau, "Mme Lou Fictif")
    order = _bon(deposit, "Locataire : M. Eli Fictif", "Étage : 3e étage")
    page = _form(office, order)
    assert 'name="designation" value="Eli Fictif"' in page
    assert "déjà le logement de Mme Lou Fictif" in page and "au nom de M. Eli Fictif" in page
    job = _send(office, order)
    assert job.location != taken and job.location.place == "Logement Eli Fictif, étage 3"
    # Le bon suivant du même locataire retrouve ce logement.
    again = _bon(deposit, "Locataire : M. Eli Fictif", "Étage : 3e", "Fuite de nouveau.")
    assert homes.home_of(again).location == job.location


@pytest.mark.parametrize(
    "lines",
    [
        ("Locataire : M. Eli Fictif", "Étage : 4e étage"),
        ("Locataire : M. Eli Fictif", "Étage : 3e étage", "Appartement : 31"),
        ("Locataire : M. Eli Fictif",),
        ("Étage : 3e étage",),
        ("Concierge : M. Eli Fictif", "Étage : 3e étage"),
    ],
)
def test_nothing_is_said_when_nothing_is_mixed(bureau, building, deposit, lines):
    _lives(building, bureau, "Mme Lou Fictif")
    assert homes.home_of(_bon(deposit, *lines)) == homes.NOWHERE


def test_two_tenants_of_the_same_name_choose_nothing(bureau, building, deposit):
    _lives(building, bureau, "Mme Lou Fictif", designation="31")
    _lives(building, bureau, "Mme Lou Fictif", designation="32")
    order = _bon(deposit, "Locataire : Mme Lou Fictif", "Étage : 3e étage")
    assert homes.home_of(order) == homes.NOWHERE


def test_a_former_tenant_has_no_home_here(bureau, building, deposit):
    home = _lives(building, bureau, "Mme Lou Fictif", designation="32")
    home.occupancies.update(end_date=timezone.localdate())
    order = _bon(deposit, "Locataire : Mme Lou Fictif", "Étage : 3e étage")
    assert homes.home_of(order) == homes.NOWHERE


# Le concierge (R01-13) ----------------------------------------------------------------------


@pytest.fixture
def kept(building):
    building.concierge = factories.person("M. Guy Fictif", "079 000 00 60")
    building.save(update_fields=["concierge"])
    return building.concierge


NAMED = ("Concierge : Mme Nina Fictif, 079 000 00 61", "Locataire : Mme Lou Fictif")


def test_the_concierge_of_the_building_stays(office, building, kept, deposit):
    order = _bon(deposit, *NAMED)
    assert order.proposed_concierge_name == "Mme Nina Fictif"
    page = _form(office, order)
    assert f'name="concierge_id" value="{kept.pk}"' in page
    assert re.search(r"Le bon nomme <strong>Mme Nina Fictif</strong>, 079 000 00 61\.", page)
    assert reverse("directory:replace_concierge") in page
    _send(office, order)
    building.refresh_from_db()
    assert building.concierge == kept


def test_replacing_the_concierge_is_one_touch(office, building, kept, deposit):
    url = reverse("directory:replace_concierge")
    named = {"concierge_name": "Mme Nina Fictif", "concierge_phone": "079 000 00 61"}
    page = office.get(url, named).content.decode()
    assert 'name="concierge_id" value=""' in page
    assert 'value="Mme Nina Fictif"' in page and 'value="079 000 00 61"' in page
    _send(office, _bon(deposit, *NAMED), concierge_id="", **named)
    building.refresh_from_db()
    assert building.concierge.name == "Mme Nina Fictif"


def test_the_same_concierge_written_again_says_nothing(office, building, kept, deposit):
    page = _form(office, _bon(deposit, "Concierge : M. Guy Fictif, 079 000 00 60"))
    assert "Le bon nomme" not in page
    page = _form(office, _bon(deposit, "Étage : 2e étage"))
    assert "Le bon nomme" not in page and f'name="concierge_id" value="{kept.pk}"' in page


def test_a_technician_replaces_nobody(login_client, technicien):
    response = login_client(technicien).get(
        reverse("directory:replace_concierge"), {"concierge_name": "Mme Nina Fictif"}
    )
    assert response.status_code == 403 and b"Nina" not in response.content


def test_the_tenant_read_as_a_concierge_has_no_home(bureau, building):
    _lives(building, bureau, "M. Guy Fictif")
    order = ReceivedOrder(
        proposed_building=building,
        proposed_contact_name="M. Guy Fictif",
        proposed_contact_role=ContactRole.CONCIERGE,
        proposed_floor="3e",
    )
    assert homes.home_of(order) == homes.NOWHERE
