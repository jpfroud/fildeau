"""Choisir ou changer d'immeuble garde ce que la page sait déjà (constat R04-4, D-740).

Ce qui est écrit, ou lu sur le bon reçu, reste : l'étage, le logement, le contact, le concierge d'un
immeuble qui n'en a pas. Un lieu connu qui correspond est proposé, jamais imposé. Tout est fictif.
"""

import html
import re
from datetime import date

import pytest
from django.urls import reverse

from apps.directory import services
from tests import factories

pytestmark = pytest.mark.django_db

EMPTY = {"location_id": "", "location_kind": "logement", "floor": "", "designation": ""}


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def building():
    found = factories.building(street="Rue des Essais", number="5")
    for floor, designation in (("2", "21"), ("2", "22"), ("3", "31")):
        factories.location(found, floor=floor, designation=designation)
    return found


def _choose(client, kind="immeubles", **params) -> str:
    response = client.get(reverse("directory:choose", args=[kind]), params)
    assert response.status_code == 200
    return response.content.decode()


def _value(page: str, name: str) -> str | None:
    """Ce qu'un champ de la réponse contient, ou None s'il n'y est pas."""
    found = re.search(rf'name="{name}" value="([^"]*)"', page)
    return html.unescape(found[1]) if found else None


def _known(page: str) -> list[str]:
    """Les lieux proposés."""
    listed = page.partition('id="suggest-location"')[2].partition("</div>")[0]
    return re.findall(r'class="suggestion"[^>]*>([^<]+)', listed)


# L'étage et le logement --------------------------------------------------------------------------


def test_choosing_a_building_keeps_the_floor_and_the_lodging_already_written(office, building):
    page = _choose(office, id=building.pk, **EMPTY | {"floor": "2e", "designation": "N° 21"})
    assert (_value(page, "floor"), _value(page, "designation")) == ("2e", "N° 21")
    assert _value(page, "location_id") == ""


def test_the_known_lodging_is_proposed_never_imposed(office, building):
    written = EMPTY | {"floor": "2ème étage", "designation": "App. 21"}
    page = _choose(office, id=building.pk, **written)
    assert _known(page) == ["Logement 21, étage 2"]
    assert _value(page, "location_id") == ""
    # L'étage seul : tous les logements de cet étage.
    page = _choose(office, id=building.pk, **EMPTY | {"floor": "2e"})
    assert _known(page) == ["Logement 21, étage 2", "Logement 22, étage 2"]


@pytest.mark.parametrize("written", [{}, {"floor": "7"}, {"designation": "Studio"}])
def test_without_a_match_every_known_place_is_listed_as_before(office, building, written):
    page = _choose(office, id=building.pk, **EMPTY | written)
    assert len(_known(page)) == 3


def test_the_nature_of_the_place_stays(office, building):
    written = EMPTY | {"location_kind": "partie_commune", "designation": "Cave"}
    page = _choose(office, id=building.pk, **written)
    assert 'value="partie_commune" checked' in page
    assert _value(page, "designation") == "Cave"
    page = _choose(office, id=building.pk, **EMPTY | {"location_kind": "<jardin>"})
    assert 'value="logement" checked' in page and "jardin" not in page


def test_changing_the_building_keeps_them_too(office, building):
    page = _choose(office, building_id=building.pk, **EMPTY | {"floor": "2e", "designation": "21"})
    assert _value(page, "building_id") == ""
    assert (_value(page, "floor"), _value(page, "designation")) == ("2e", "21")
    assert "suggest-location" not in page


def test_the_lodging_chosen_in_the_former_building_becomes_text(office, building):
    """Un lieu appartient à son immeuble : ce qu'on en sait reste écrit dans les champs."""
    chosen = building.locations.get(designation="21")
    params = {"building_id": building.pk, "location_id": chosen.pk}
    page = _choose(office, **params)
    assert _value(page, "location_id") == ""
    assert (_value(page, "floor"), _value(page, "designation")) == ("2", "21")
    other = factories.building(street="Rue des Essais", number="7")
    page = _choose(office, id=other.pk, **params)
    assert (_value(page, "floor"), _value(page, "designation")) == ("2", "21")


def test_what_is_written_is_escaped(office, building):
    page = _choose(office, id=building.pk, **EMPTY | {"floor": '"><script>'})
    assert "<script>" not in page and _value(page, "floor") == '"><script>'


def test_a_page_opened_before_the_update_still_works(office, building):
    """Elle n'envoie que l'immeuble choisi (D-071) : la réponse est celle d'avant."""
    page = _choose(office, id=building.pk)
    assert len(_known(page)) == 3 and _value(page, "floor") == ""
    assert 'id="picker-concierge" hx-swap-oob="true"' in page


# Le concierge ------------------------------------------------------------------------------------


@pytest.fixture
def concierge(building):
    building.concierge = factories.person(name="Paul Modèle", phone="000 222 22 22")
    building.save()
    return building.concierge


NOBODY = {"concierge_id": "", "concierge_name": "", "concierge_phone": ""}


def test_the_concierge_of_the_building_is_shown_when_nobody_is_written(office, building, concierge):
    page = _choose(office, id=building.pk, **NOBODY)
    assert _value(page, "concierge_id") == str(concierge.pk)


@pytest.mark.parametrize("chosen", [True, False])
def test_a_concierge_already_written_stays_while_the_building_has_none(office, building, chosen):
    written = {"concierge_name": "Jean Essai", "concierge_phone": "022 000 00 01"}
    params = {"id": building.pk} if chosen else {"building_id": building.pk}
    page = _choose(office, **NOBODY | written | params)
    assert {name: _value(page, name) for name in written} == written


def test_the_known_concierge_is_chosen_and_the_written_one_goes_to_its_picker(
    office, building, concierge
):
    """Constat R01-13 : celui de l'immeuble reste choisi ; le sélecteur connaît l'autre."""
    written = {"concierge_name": "Jean Essai", "concierge_phone": "022 000 00 01"}
    url = reverse("directory:choose", args=["immeubles"])
    response = office.get(url, NOBODY | written | {"id": building.pk})
    picker = next(p for p in response.context["pickers"] if p.prefix == "concierge")
    assert picker.selected == concierge
    assert picker.values == {"name": "Jean Essai", "phone": "022 000 00 01"}


def test_a_concierge_chosen_by_hand_stays_while_the_building_has_none(office, building):
    chosen = factories.person(name="Jean Essai")
    page = _choose(office, id=building.pk, **NOBODY | {"concierge_id": chosen.pk})
    assert _value(page, "concierge_id") == str(chosen.pk)


def test_the_concierge_of_the_former_building_leaves_with_it(office, building, concierge):
    params = NOBODY | {"concierge_id": concierge.pk, "building_id": building.pk}
    page = _choose(office, **params)
    assert _value(page, "concierge_id") == "" and "Paul Modèle" not in page
    page = _choose(office, id=factories.building().pk, **params)
    assert _value(page, "concierge_id") == "" and "Paul Modèle" not in page


# Le contact --------------------------------------------------------------------------------------


@pytest.fixture
def lodging(building, bureau):
    found = building.locations.get(designation="21")
    person = factories.person(name="Camille Exemple")
    services.record_occupant(
        location=found, person=person, start_date=date(2026, 1, 1), actor=bureau
    )
    return found


def test_the_occupant_is_the_contact_when_nobody_is_written(office, lodging):
    page = _choose(office, "lieux", id=lodging.pk, contact_name="", contact_phone="")
    assert 'id="picker-contact" hx-swap-oob="true"' in page and "Camille Exemple" in page


@pytest.mark.parametrize("written", [{"contact_name": "Sam Essai"}, {"contact_phone": "078"}])
def test_a_contact_already_written_stays(office, lodging, written):
    page = _choose(office, "lieux", id=lodging.pk, **written)
    assert _value(page, "location_id") == str(lodging.pk)
    assert "picker-contact" not in page.replace("#picker-contact", "")  # champs pas touchés


# La page -----------------------------------------------------------------------------------------


def test_the_page_sends_what_is_written_with_each_choice(office, building):
    """Les boutons d'un choix envoient aussi ce qui l'entoure : sans cela, rien ne resterait."""
    kept = "hx-include=\"[name='requester_id'], [name='requester_name'], [name='building_id'], "
    kept += '#picker-location, #picker-concierge"'
    url = reverse("directory:suggest", args=["immeubles"])
    proposed = office.get(url, {"street": "rue des essais"}).content.decode()
    assert proposed.count(kept) == 1
    chosen = _choose(office, id=building.pk, **EMPTY)
    change = re.search(r"<button[^>]*>Changer<span[^>]*> d'immeuble", chosen)[0]
    assert kept in change
    # Un lieu proposé, par la réponse ou pendant la frappe, envoie le contact déjà écrit.
    around = 'hx-include="#picker-location, #picker-contact"'
    assert chosen.count(around) == 3
    url = reverse("directory:suggest", args=["lieux"])
    listed = office.get(url, {"building_id": building.pk, "floor": "3"}).content.decode()
    assert listed.count(around) == 1
    owner = factories.requester(
        name="Mme Exemple", kind="particulier", address="Rue des Essais 5\n1200 Exempleville"
    )
    page = _choose(office, "demandeurs", prefixe="requester", id=owner.pk, adresse="1")
    assert kept in page.partition('id="own-address"')[2]
