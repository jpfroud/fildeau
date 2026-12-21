"""Liste fermée des pages du sous-traitant (spec 018, T015 ; FR-019, FR-020, SC-001, R3, R4,
D-306).

Refus par défaut : chaque route absente de ``OPEN_TO_SUBCONTRACTORS`` répond 403 au
sous-traitant connecté, en GET, HEAD et POST, routes des autres lots comprises ; adresses
inventées, numéros mal formés et objets absents → 403, la même page ; l'adresse sans barre
oblique finale garde sa redirection ; ``home`` mène à son accueil ; les vues publiques ne
changent pas ; le bureau et le technicien gardent leurs 404. Données fictives.
"""

import pytest
from django.urls import reverse

from apps.subcontractors.scope import OPEN_TO_SUBCONTRACTORS
from tests.test_access_inventory import EXPECTED_PUBLIC, ROUTES, _sample

pytestmark = pytest.mark.django_db

EMPTY_HOME = "Aucun chantier pour l'instant : le bureau vous ajoutera à une étape."
NAMES = {name for name, _ in ROUTES}
CLOSED = sorted(NAMES - OPEN_TO_SUBCONTRACTORS - EXPECTED_PUBLIC - {"home"})


def _url(name: str) -> str:
    pattern = dict(ROUTES)[name]
    kwargs = {key: _sample(conv) for key, conv in pattern.pattern.converters.items()}
    return reverse(name, kwargs=kwargs)


def _forbidden_page(response) -> bool:
    return response.status_code == 403 and "403.html" in [t.name for t in response.templates]


def test_every_name_of_the_closed_list_is_an_existing_route():
    assert OPEN_TO_SUBCONTRACTORS <= NAMES, OPEN_TO_SUBCONTRACTORS - NAMES


def test_the_closed_list_holds_no_public_view_and_no_office_page():
    assert not OPEN_TO_SUBCONTRACTORS & EXPECTED_PUBLIC
    assert "home" not in OPEN_TO_SUBCONTRACTORS
    refused = {"search", "documents:list", "staff:list", "chat:all", "worksites:create"}
    assert not OPEN_TO_SUBCONTRACTORS & refused


@pytest.mark.parametrize("name", CLOSED)
def test_every_route_outside_the_list_is_forbidden(subcontractor_client, name):
    url = _url(name)
    for method in ("get", "head", "post"):
        response = getattr(subcontractor_client, method)(url)
        assert _forbidden_page(response), (name, method, response.status_code)


ADDRESSES = [
    "/n-existe-pas/",
    "/chantiers/sous-traitant-inconnu/",
    "/chantiers/CH-2026-999/",  # chantier absent
    "/chantiers/CH-２０２６-001/",  # chiffres non ASCII
    "/discussions/999999/",  # groupe absent
    "/discussions/abc/",  # numéro mal formé
    "/notifications/999999/",  # notification absente (route ouverte, objet absent)
]


@pytest.mark.parametrize("address", ADDRESSES)
def test_unknown_malformed_or_absent_addresses_are_forbidden_with_the_same_page(
    subcontractor_client, address
):
    for method in ("get", "head"):
        response = getattr(subcontractor_client, method)(address)
        assert _forbidden_page(response), (address, method, response.status_code)
    # Une route ouverte en lecture seule refuse POST avant de chercher l'objet (405, le même
    # pour tout objet) ; sinon, la même page 403.
    posted = subcontractor_client.post(address)
    assert _forbidden_page(posted) or posted.status_code == 405, (address, posted.status_code)


@pytest.mark.parametrize("viewer", ["bureau", "technicien"])
def test_office_and_field_keep_their_404(request, login_client, viewer):
    client = login_client(request.getfixturevalue(viewer))
    for address in ("/n-existe-pas/", "/discussions/999999/", "/notifications/999999/"):
        assert client.get(address).status_code == 404, address


def test_the_address_without_its_final_slash_keeps_its_redirect(subcontractor_client):
    for address in ("/sous-traitant", "/recherche", "/profil"):
        response = subcontractor_client.get(address)
        assert (response.status_code, response["Location"]) == (301, f"{address}/"), address


def test_home_leads_to_the_subcontractor_home(subcontractor_client):
    response = subcontractor_client.get(reverse("home"))
    assert (response.status_code, response["Location"]) == (302, reverse("subcontractors:home"))
    page = subcontractor_client.get(reverse("subcontractors:home"))
    assert page.status_code == 200
    assert EMPTY_HOME in page.content.decode()


def test_the_subcontractor_home_is_his_alone(login_client, bureau, technicien):
    for user in (bureau, technicien):
        assert login_client(user).get(reverse("subcontractors:home")).status_code == 403


def test_public_views_are_unchanged(subcontractor_client):
    assert subcontractor_client.get(reverse("healthz")).status_code == 200
    assert subcontractor_client.get(reverse("notifications:service_worker")).status_code == 200
    login = subcontractor_client.get(reverse("accounts:login"))
    assert (login.status_code, login["Location"]) == (302, reverse("home"))


def test_open_pages_without_an_object_still_open(subcontractor_client):
    for name in ("accounts:profile", "accounts:two_factor", "notifications:list", "chat:groups"):
        assert subcontractor_client.get(reverse(name)).status_code == 200, name
