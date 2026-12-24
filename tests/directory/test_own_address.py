"""« Son adresse » : l'adresse d'un client privé, proposée en tête de « Lieu » (R56-1, D-731).

Écrite toujours de la même façon sur la fiche, relue en trois morceaux quand elle se lit sûrement,
proposée jamais remplie d'office ; une régie n'a jamais cette proposition.
"""

import html
import re

import pytest
from django.urls import reverse

from apps.directory import addresses
from tests import factories

WRITTEN = "Chemin du Modèle 3\n1212 Exempleville"
PARTS = {
    "street": "Chemin du Modèle",
    "number": "3",
    "postal_code": "1212",
    "city": "Exempleville",
}


# Écrire et relire une adresse ------------------------------------------------------------------


def test_an_address_is_written_on_two_lines():
    assert addresses.written(**PARTS) == WRITTEN
    assert addresses.written(**PARTS | {"number": ""}) == "Chemin du Modèle\n1212 Exempleville"


@pytest.mark.parametrize(
    ("text", "street", "number"),
    [
        ("Chemin du Modèle 3", "Chemin du Modèle", "3"),
        ("Chemin du Modèle 3b", "Chemin du Modèle", "3b"),
        ("Chemin du Modèle 3 B", "Chemin du Modèle", "3 B"),
        ("Chemin du Modèle 3 bis", "Chemin du Modèle", "3 bis"),
        ("Chemin du Modèle 12-14", "Chemin du Modèle", "12-14"),
        ("Chemin du Modèle, 3", "Chemin du Modèle", "3"),
        ("Chemin du Modèle", "Chemin du Modèle", ""),
        # Un nombre qui fait partie du nom de la rue n'est pas un numéro.
        ("Rue du 31-Décembre", "Rue du 31-Décembre", ""),
        ("Rue du 31-Décembre 8", "Rue du 31-Décembre", "8"),
        ("Place du 1er Août", "Place du 1er Août", ""),
        ("12", "12", ""),
    ],
)
def test_the_number_at_the_end_of_a_street_is_read(text, street, number):
    assert addresses.split_street(text) == (street, number)


@pytest.mark.parametrize(
    "text",
    [
        WRITTEN,
        "Chemin du Modèle 3, 1212 Exempleville",
        "  Chemin du Modèle  3 \r\n\r\n CH-1212  Exempleville ",
    ],
)
def test_an_address_in_three_parts_is_read_back(text):
    assert addresses.parts(text) == PARTS


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Chemin du Modèle 3",
        "1212 Exempleville",
        "Chemin du Modèle 3 1212 Exempleville",
        "c/o Mme Exemple\nChemin du Modèle 3\n1212 Exempleville",
        "Case postale 12\n1211 Exempleville",
        "Chemin du Modèle 3\nExempleville",
        "Chemin du Modèle 3\n12O2 Exempleville",
    ],
)
def test_an_address_that_is_not_surely_read_is_not_guessed(text):
    assert addresses.parts(text) is None


# La proposition en tête de « Lieu » --------------------------------------------------------------

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def owner():
    return factories.requester(name="Mme Exemple", kind="particulier", address=WRITTEN)


def _choose(client, kind, **params) -> str:
    response = client.get(reverse("directory:choose", args=[kind]), params)
    assert response.status_code == 200
    return html.unescape(response.content.decode())


def _own(page: str) -> str | None:
    """Le fragment « Son adresse » de la réponse, ou None s'il n'y est pas."""
    found = re.search(r'<div id="own-address".*?</div>', page, re.S)
    return found[0] if found else None


def _choose_url(owner) -> str:
    return f"{reverse('directory:choose', args=['immeubles'])}?demandeur={owner.pk}"


def test_choosing_a_private_client_proposes_his_address(office, owner):
    page = _choose(office, "demandeurs", prefixe="requester", id=owner.pk, adresse="1")
    own = _own(page)
    assert "Son adresse : Chemin du Modèle 3, 1212 Exempleville" in own and "Choisir" in own
    assert f'hx-get="{_choose_url(owner)}"' in own and "hx-swap-oob" in own
    # Proposée, jamais remplie d'office : la réponse ne touche pas à l'immeuble.
    assert 'id="picker-building"' not in page


@pytest.mark.parametrize(
    ("kind", "address"), [("regie", WRITTEN), ("particulier", ""), ("proprietaire", "  \n ")]
)
def test_an_agency_or_a_client_without_an_address_proposes_nothing(office, kind, address):
    client = factories.requester(name="Exemple", kind=kind, address=address)
    page = _choose(office, "demandeurs", prefixe="requester", id=client.pk, adresse="1")
    # Le fragment vide efface la proposition du client d'avant.
    assert re.fullmatch(r'<div id="own-address"[^>]*></div>', _own(page))


def test_the_pages_that_do_not_ask_receive_nothing(office, owner):
    """Chantier et entretien ont le même choix du client, sans cette ligne ; ni la facture."""
    assert _own(_choose(office, "demandeurs", prefixe="requester", id=owner.pk)) is None
    invoice = _choose(office, "demandeurs", prefixe="invoice", id=owner.pk, adresse="1")
    assert _own(invoice) is None
    assert _own(_choose(office, "immeubles")) is None


def test_an_address_not_in_three_parts_is_shown_without_a_choice(office):
    client = factories.requester(
        name="M. Modèle", kind="proprietaire", address="Case postale 12\n1211 <Exempleville>"
    )
    response = office.get(
        reverse("directory:choose", args=["demandeurs"]),
        {"prefixe": "requester", "id": client.pk, "adresse": "1"},
    )
    own = _own(response.content.decode())
    assert "Son adresse : Case postale 12, 1211 &lt;Exempleville&gt;" in own
    assert "Choisir" not in own and "hx-get" not in own


def test_choosing_it_takes_the_known_building(office, owner):
    building = factories.building(
        street="ch. du Modèle", number="3", postal_code="1212", city="Exempleville"
    )
    factories.location(building, floor="2", designation="Nord")
    page = _choose(office, "immeubles", demandeur=owner.pk, adresse="1")
    assert f'name="building_id" value="{building.pk}"' in page
    # Comme un immeuble choisi dans les propositions : ses lieux et son concierge suivent.
    assert 'id="picker-location" hx-swap-oob="true"' in page and "Nord" in page
    assert 'id="picker-concierge" hx-swap-oob="true"' in page
    assert re.fullmatch(r'<div id="own-address"[^>]*></div>', _own(page))


def test_choosing_it_fills_the_fields_of_an_unknown_building(office, owner):
    page = _choose(office, "immeubles", demandeur=owner.pk, adresse="1")
    assert 'name="building_id" value=""' in page
    for name, value in PARTS.items():
        assert re.search(rf'name="{name}" value="{value}"', page), name
    assert re.fullmatch(r'<div id="own-address"[^>]*></div>', _own(page))


def test_the_address_of_an_agency_is_never_taken(office):
    agency = factories.requester(name="Exemple Gérance SA", address=WRITTEN)
    page = _choose(office, "immeubles", demandeur=agency.pk, adresse="1")
    assert 'name="street" value=""' in page and "Chemin du Modèle" not in page


@pytest.mark.parametrize("odd", ["", "²", "999999", "-1"])
def test_an_unknown_client_gives_empty_fields(office, odd):
    page = _choose(office, "immeubles", demandeur=odd, adresse="1")
    assert 'name="building_id" value=""' in page and 'name="street" value=""' in page


def test_changing_the_client_after_the_building_proposes_the_new_address(office, owner):
    """L'immeuble choisi reste ; la ligne dit l'adresse du nouveau client, sauf si c'est lui."""
    other = factories.building()
    params = {"prefixe": "requester", "id": owner.pk, "adresse": "1"}
    page = _choose(office, "demandeurs", building_id=other.pk, **params)
    assert "Chemin du Modèle 3" in _own(page) and 'id="picker-building"' not in page
    home = factories.building(
        street="Chemin du Modèle", number="3", postal_code="1212", city="Exempleville"
    )
    page = _choose(office, "demandeurs", building_id=home.pk, **params)
    assert re.fullmatch(r'<div id="own-address"[^>]*></div>', _own(page))


def test_a_chosen_building_hides_the_line_and_change_brings_it_back(office, owner):
    home = factories.building(
        street="Chemin du Modèle", number="3", postal_code="1212", city="Exempleville"
    )
    # Les deux choix de la page partent avec chaque demande de ce groupe (hx-include).
    page = {"requester_id": owner.pk, "building_id": "", "adresse": "1"}
    chosen = _choose(office, "immeubles", id=factories.building().pk, **page)
    assert re.fullmatch(r'<div id="own-address"[^>]*></div>', _own(chosen))
    for before in (factories.building(), home):
        changed = _choose(office, "immeubles", **page | {"building_id": before.pk})
        assert "Chemin du Modèle 3" in _own(changed)
        assert 'name="street" value=""' in changed


def test_the_field_team_never_reads_an_address(login_client, technicien, owner):
    client = login_client(technicien)
    url = reverse("directory:choose", args=["immeubles"])
    assert client.get(url, {"demandeur": owner.pk, "adresse": "1"}).status_code == 403
