"""Droits de la rubrique « Géolocalisation » (lot F12, spec 019, US5, T030 et T031 ; FR-012,
FR-029, FR-030, SC-006, contracts/routes.md), contrôlés par le serveur.

Chaque adresse et chaque méthode : 403 pour un technicien et rien de changé ; la page de
connexion pour une personne non connectée ; le Bureau ouvre les pages de la carte et des
véhicules, jamais celles de la réception des positions (403) ; la réception des traceurs répond
404 à qui n'a pas le bon secret, quel que soit son compte. HEAD comme GET, 405 pour un GET sur
une action qui modifie. Aucune page du lot ne permet la localisation du navigateur.
"""

import json
from datetime import date
from decimal import Decimal

import pytest
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.fleet.models import FleetSettings, Position, Vehicle

pytestmark = pytest.mark.django_db

# (route, a-t-elle un numéro de véhicule, méthodes acceptées, politique)
ROUTES = [
    ("fleet:map", False, ("get",), "office"),
    ("fleet:map_data", False, ("get",), "office"),
    ("fleet:vehicles", False, ("get",), "office"),
    ("fleet:vehicle_add", False, ("get", "post"), "office"),
    ("fleet:vehicle", True, ("get",), "office"),
    ("fleet:vehicle_edit", True, ("get", "post"), "office"),
    ("fleet:service_done", True, ("get", "post"), "office"),
    ("fleet:inspection_done", True, ("get", "post"), "office"),
    ("fleet:vehicle_retire", True, ("post",), "office"),
    ("fleet:vehicle_restore", True, ("post",), "office"),
    ("fleet:reception", False, ("get",), "direction"),
    ("fleet:reception_on", False, ("post",), "direction"),
    ("fleet:reception_off", False, ("post",), "direction"),
]
CASES = [(name, pk, method) for name, pk, methods, _ in ROUTES for method in methods]
OFFICE_PAGES = [
    (name, pk) for name, pk, methods, policy in ROUTES if "get" in methods and policy == "office"
]
RECEPTION = [
    (name, method)
    for name, _, methods, policy in ROUTES
    if policy == "direction"
    for method in methods
]
POST_ONLY = [(name, pk) for name, pk, methods, _ in ROUTES if methods == ("post",)]
DATA = {"name": "Changé", "plate": "GE 999", "driver": "", "tracker_id": "traceur-change"}


@pytest.fixture
def vehicle():
    return Vehicle.objects.create(name="Fourgon 1", plate="GE 1", tracker_id="traceur-1")


def _url(name, has_pk, vehicle):
    return reverse(name, args=[vehicle.pk] if has_pk else [])


def _snapshot():
    return (
        list(Vehicle.objects.order_by("pk").values()),
        list(FleetSettings.objects.order_by("pk").values()),
        AuditEntry.objects.count(),
    )


@pytest.mark.parametrize(("name", "has_pk", "method"), CASES)
def test_a_technician_gets_403_everywhere(login_client, technicien, vehicle, name, has_pk, method):
    client = login_client(technicien)  # la connexion passe au journal ; le refus, non
    before = _snapshot()
    response = getattr(client, method)(_url(name, has_pk, vehicle), DATA)
    assert response.status_code == 403
    assert _snapshot() == before


@pytest.mark.parametrize(("name", "has_pk", "method"), CASES)
def test_a_visitor_is_sent_to_the_login_page(client, vehicle, name, has_pk, method):
    before = _snapshot()
    response = getattr(client, method)(_url(name, has_pk, vehicle), DATA)
    assert response.status_code == 302
    assert response["Location"].startswith(reverse(settings.LOGIN_URL))
    assert _snapshot() == before


@pytest.mark.parametrize("who", ["bureau", "direction"])
@pytest.mark.parametrize(("name", "has_pk"), OFFICE_PAGES)
def test_the_office_opens_every_page_of_the_map_and_the_vehicles(
    request, login_client, vehicle, who, name, has_pk
):
    client = login_client(request.getfixturevalue(who))
    response = client.get(_url(name, has_pk, vehicle))
    assert response.status_code == 200
    # Aucune page du lot ne permet la localisation du navigateur, carte comprise (FR-012).
    assert "geolocation=()" in response["Permissions-Policy"]
    assert client.head(_url(name, has_pk, vehicle)).status_code == 200  # HEAD comme GET


@pytest.mark.parametrize(("name", "method"), RECEPTION)
def test_the_office_never_opens_the_reception(login_client, bureau, name, method):
    client = login_client(bureau)
    before = _snapshot()
    response = getattr(client, method)(reverse(name), {"informed_on": "2026-12-14"})
    assert response.status_code == 403
    assert _snapshot() == before


@pytest.mark.parametrize(("name", "method"), RECEPTION)
def test_the_direction_opens_the_reception(login_client, direction, name, method):
    response = getattr(login_client(direction), method)(reverse(name))
    assert response.status_code in (200, 302)
    if response.status_code == 302:  # un geste revient à la page de la réception
        assert response["Location"] == reverse("fleet:reception")


@pytest.mark.parametrize("who", [None, "technicien", "bureau", "direction"])
def test_the_tracker_reception_is_404_without_the_secret(request, client, login_client, who):
    caller = client if who is None else login_client(request.getfixturevalue(who))
    before = _snapshot()
    response = caller.post(
        reverse("fleet:tracker"), "id=traceur-1&lat=46.2&lon=6.14", content_type="text/plain"
    )
    assert response.status_code == 404
    assert _snapshot() == before


@pytest.mark.parametrize(("name", "has_pk"), POST_ONLY)
def test_an_action_refuses_get(login_client, direction, vehicle, name, has_pk):
    client = login_client(direction)
    before = _snapshot()
    assert client.get(_url(name, has_pk, vehicle)).status_code == 405
    assert _snapshot() == before


def test_the_office_never_receives_a_position(login_client, bureau, vehicle, settings):
    """Même les deux clés réunies et une position du jour gardée (SC-005)."""
    settings.FLEET_TRACKER_SECRET = "b" * 40  # secret d'essai fictif
    FleetSettings.objects.create(
        pk=1, reception_on=True, informed_on=date(2026, 12, 1), rules_confirmed=True
    )
    now = timezone.now()
    Position.objects.create(
        vehicle=vehicle, day=timezone.localdate(), measured_at=now, received_at=now,
        latitude=Decimal("46.2"), longitude=Decimal("6.14"),
    )  # fmt: skip
    client = login_client(bureau)
    data = json.loads(client.get(reverse("fleet:map_data")).content)
    assert "vehicles" not in data
    page = client.get(reverse("fleet:map")).content.decode()
    assert "Véhicules (positions du jour)" not in page and "position de" not in page


@pytest.mark.parametrize("phone", [False, True])
def test_the_technician_has_no_way_into_the_section(login_client, technicien, phone):
    """Menu et « Accès rapide » sans la rubrique, au poste comme au téléphone (T031) : la page
    d'accueil du technicien ne porte aucun lien vers une page du lot."""
    agent = "Mozilla/5.0 (Linux; Android 14) Mobile" if phone else "Mozilla/5.0 (X11; Linux)"
    page = login_client(technicien).get(reverse("home"), HTTP_USER_AGENT=agent)
    assert page.status_code == 200
    text = page.content.decode()
    assert 'href="/geolocalisation/' not in text
    assert "Géolocalisation" not in text and "Géo\u00adlocalisation" not in text


def test_an_inactive_office_account_is_refused(login_client, make_user):
    former = make_user("bureau.inactif", role="bureau", is_active=False)
    assert login_client(former).get(reverse("fleet:vehicles")).status_code in (302, 403)
