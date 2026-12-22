"""« Nouvelle intervention » pour un client privé dont la fiche a une adresse (R56-1, D-731).

La page la propose en tête de « Lieu », aussi en venant de sa fiche ; elle ne la remplit jamais
d'office, et ne la propose plus une fois un immeuble choisi, ou la même adresse écrite.
"""

import html
import re

import pytest
from django.urls import reverse

from apps.directory import history
from tests import factories

pytestmark = pytest.mark.django_db

URL = "/interventions/nouvelle/"
EMPTY = re.compile(r'<div id="own-address"[^>]*></div>')


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def owner():
    return factories.requester(
        name="Mme Exemple", kind="particulier", address="Chemin du Modèle 3\n1212 Exempleville"
    )


def _page(client, url) -> str:
    response = client.get(url)
    assert response.status_code == 200
    return html.unescape(response.content.decode())


def _own(page: str) -> str:
    return re.search(r'<div id="own-address".*?</div>', page, re.S)[0]


def test_from_the_sheet_his_address_is_proposed_above_the_fields_it_fills(office, owner):
    page = _page(office, history.new_link(requester=owner))
    assert "Son adresse : Chemin du Modèle 3, 1212 Exempleville" in _own(page)
    choose = reverse("directory:choose", args=["immeubles"])
    assert f'hx-get="{choose}?demandeur={owner.pk}" hx-target="#picker-building"' in _own(page)
    # Juste au-dessus de « Rue » : on la voit avant de taper ; les champs restent vides.
    assert (
        page.index("<legend>Lieu</legend>")
        < page.index('id="own-address"')
        < page.index('id="picker-building"')
        < page.index('for="id_street"')
    )
    assert 'name="street" value=""' in page and 'name="building_id" value=""' in page


def test_the_choices_of_the_page_ask_for_the_line(office):
    """Chaque choix de ce groupe envoie le client et l'immeuble choisis, et dit que la page montre
    « Son adresse » : sans client, la ligne est vide et ne prend aucune place."""
    page = _page(office, URL)
    group = re.search(r'<div class="request-who"[^>]*>', page)[0]
    assert """hx-vals='{"adresse": "1"}'""" in group
    assert """hx-include="[name='requester_id'], [name='building_id']\"""" in group
    assert EMPTY.fullmatch(_own(page)) and "hx-swap-oob" not in _own(page)


def test_an_agency_is_never_given_an_address(office):
    agency = factories.requester(address="Rue des Essais 1\n1200 Genève")
    assert EMPTY.fullmatch(_own(_page(office, history.new_link(requester=agency))))


def test_a_page_that_comes_back_with_an_error_keeps_what_was_chosen(office, owner):
    """Immeuble choisi, ou la même adresse écrite dans les champs : plus rien à proposer ; une autre
    adresse écrite : la ligne reste."""
    sent = {"requester_id": owner.pk, "building_id": "", "description": ""}
    other = {"street": "Rue Ailleurs", "number": "9", "postal_code": "1000", "city": "Ailleurs"}
    own = {
        "street": "ch. du modèle",
        "number": "3",
        "postal_code": "1212",
        "city": "Exempleville",
    }

    def back(**typed) -> str:
        response = office.post(URL, sent | typed)
        assert response.status_code == 200
        return _own(html.unescape(response.content.decode()))

    assert "Chemin du Modèle 3" in back(**other)
    assert EMPTY.fullmatch(back(**own))
    assert EMPTY.fullmatch(back(building_id=factories.building().pk))


def test_the_correction_of_an_intervention_proposes_nothing_at_first(office, bureau, owner):
    intervention = factories.intervention(bureau, requester_=owner)
    page = _page(office, reverse("interventions:update", kwargs={"number": intervention.number}))
    assert EMPTY.fullmatch(_own(page))
