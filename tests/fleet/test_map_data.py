"""Données de la carte du jour (lot F12, spec 019, US1, contracts/routes.md, FR-004, FR-006,
FR-011, SC-001, TM-078). Faux transport seulement ; un lundi fixe ; données fictives."""

import json
from datetime import UTC, date, datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.fleet.geocoding import Reply
from tests import factories, pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
SWISS_HOST, FRENCH_HOST = "api3.geo.admin.ch", "data.geopf.fr"


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


def _swiss(request):
    """Le numéro et le NPA demandés, placés à une position qui en dépend."""
    words = request.params["searchText"].split()
    number, postal = words[-3], words[-2]
    attrs = {"origin": "address", "num": number, "lat": 46.2 + int(number) / 1000, "lon": 6.14}
    attrs["detail"] = f"rue des essais {number} {postal} exempleville"
    return Reply(200, json.dumps({"results": [{"attrs": attrs}]}).encode())


def _french(request):
    number = request.params["q"].split()[0]
    properties = {"type": "housenumber", "score": 0.9, "postcode": "74100", "housenumber": number}
    feature = {"geometry": {"coordinates": [6.23, 46.19]}, "properties": properties}
    return Reply(200, json.dumps({"features": [feature]}).encode())


@pytest.fixture
def providers(geocoder):
    geocoder.reply(SWISS_HOST, _swiss)
    geocoder.reply(FRENCH_HOST, _french)
    return geocoder


def _data(client):
    response = client.get(reverse("fleet:map_data"))
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    return response.json()


def _at(number, postal="1204"):
    return factories.location(factories.building(number=str(number), postal_code=postal))


def test_places_at_one_address_share_one_marker(
    login_client, bureau, technicien, technicien_b, providers
):
    shared = _at(5)
    first = factories.planned(bureau, [technicien], MONDAY, "matin", location_=shared)
    second = factories.planned(bureau, [technicien_b], MONDAY, "apres_midi", location_=shared)
    alone = factories.planned(bureau, [technicien], MONDAY, "apres_midi", location_=_at(7))
    data = _data(login_client(bureau))
    together = [f"lieu-i-{first.number}", f"lieu-i-{second.number}"]
    assert data == {
        "markers": [
            {"lat": 46.205, "lon": 6.14, "places": together},
            {"lat": 46.207, "lon": 6.14, "places": [f"lieu-i-{alone.number}"]},
        ],
        "unplaced": [],
        "waiting": 0,
    }
    assert len(providers.requests) == 2  # une demande par adresse


def test_a_day_of_20_places_is_placed_at_the_first_opening(
    login_client, bureau, technicien, providers
):
    """SC-001 : 20 lieux à 20 adresses, dont une en France voisine, tous placés dès la première
    ouverture ; aucune adresse laissée pour plus tard."""
    for number in range(1, 20):
        factories.planned(bureau, [technicien], MONDAY, "journee", location_=_at(number))
    factories.planned(bureau, [technicien], MONDAY, "journee", location_=_at(40, "74100"))
    data = _data(login_client(bureau))
    assert (len(data["markers"]), data["unplaced"], data["waiting"]) == (20, [], 0)
    assert len(providers.requests) == 20
    assert {request.host for request in providers.requests} == {SWISS_HOST, FRENCH_HOST}


def _slow_day(login_client, bureau, technicien, providers, monkeypatch, seconds):
    """20 lieux (dont un en France voisine) ; chaque conversion « prend » ``seconds`` sur une
    horloge simulée : l'horloge réelle, plus le temps des appels déjà faits."""
    import time

    real, spent = time.monotonic, [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: real() + spent[0])
    for host, answer in ((SWISS_HOST, _swiss), (FRENCH_HOST, _french)):

        def slow(request, answer=answer):
            spent[0] += seconds
            return answer(request)

        providers.reply(host, slow)
    for number in range(1, 20):
        factories.planned(bureau, [technicien], MONDAY, "journee", location_=_at(number))
    factories.planned(bureau, [technicien], MONDAY, "journee", location_=_at(40, "74100"))
    return _data(login_client(bureau))


def test_20_places_are_placed_when_each_call_takes_300_ms(
    login_client, bureau, technicien, providers, monkeypatch
):
    """SC-001 avec un fournisseur lent (T063) : environ 300 ms par conversion, les 20 lieux ont
    leur repère dès la première ouverture (6 s sur les 8 s d'une ouverture)."""
    data = _slow_day(login_client, bureau, technicien, providers, monkeypatch, 0.3)
    assert (len(data["markers"]), data["unplaced"], data["waiting"]) == (20, [], 0)


def test_the_simulated_clock_does_bound_an_opening(
    login_client, bureau, technicien, providers, monkeypatch
):
    """Contre-épreuve du test précédent : à 600 ms par conversion, la borne de 8 s par ouverture
    laisse des adresses pour l'ouverture suivante ; l'horloge simulée compte donc bien."""
    data = _slow_day(login_client, bureau, technicien, providers, monkeypatch, 0.6)
    assert data["waiting"] > 0 and len(data["markers"]) + data["waiting"] == 20
    assert len(providers.requests) < 20


def test_the_data_carry_coordinates_and_identifiers_only(
    login_client, bureau, direction, technicien, providers
):
    planned = factories.planned(
        bureau, [technicien], MONDAY, "matin", subject="Titre fictif", location_=_at(3)
    )
    site = make.worksite(bureau, name="Villa des Essais", team=[technicien])
    step = make.step(site, bureau, label="Pose", start=MONDAY, team=[technicien])
    for user in (bureau, direction):
        data = _data(login_client(user))
        assert set(data) == {"markers", "unplaced", "waiting"}  # aucun véhicule sans réception
        for marker in data["markers"]:
            assert set(marker) == {"lat", "lon", "places"}
        ids = [place for marker in data["markers"] for place in marker["places"]]
        assert sorted(ids + data["unplaced"]) == sorted(
            [f"lieu-i-{planned.number}", f"lieu-s-{step.pk}"]
        )
        text = json.dumps(data)
        for word in ("Essais", "Exempleville", "Titre", "Villa", "Pose", "Tom", "Terrain"):
            assert word not in text


def test_places_not_placed_are_listed_and_the_rest_waits(
    login_client, bureau, technicien, geocoder
):
    nameless = factories.planned(bureau, [technicien], MONDAY, "matin", location_=_at(""))
    busy = factories.planned(bureau, [technicien], MONDAY, "apres_midi", location_=_at(9))
    geocoder.reply(SWISS_HOST, Reply(429, b"", "60"))
    data = _data(login_client(bureau))
    assert data == {
        "markers": [],
        "unplaced": [f"lieu-i-{nameless.number}", f"lieu-i-{busy.number}"],
        "waiting": 1,
    }


def test_a_day_without_place_has_empty_data(login_client, bureau, geocoder):
    assert _data(login_client(bureau)) == {"markers": [], "unplaced": [], "waiting": 0}
    assert geocoder.requests == []


def test_the_data_run_outside_the_request_transaction():
    from apps.fleet import views

    assert "default" in getattr(views.map_data, "_non_atomic_requests", set())


# Positions du jour (US4, T041) : Direction seule, les deux clés réunies (FR-026, SC-005) --------


BEARER = "b" * 40  # secret d'essai fictif


@pytest.fixture
def armed(settings):
    from apps.fleet.models import FleetSettings

    settings.FLEET_TRACKER_SECRET = BEARER
    return FleetSettings.objects.create(
        pk=1, reception_on=True, informed_on=date(2026, 12, 1), rules_confirmed=True
    )


def _position(vehicle, day=MONDAY, hour=8):
    from decimal import Decimal

    from apps.fleet.models import Position

    moment = datetime(day.year, day.month, day.day, hour, 0, tzinfo=UTC)
    return Position.objects.create(
        vehicle=vehicle, day=day, measured_at=moment, received_at=moment,
        latitude=Decimal("46.204400"), longitude=Decimal("6.143200"),
    )  # fmt: skip


@pytest.fixture
def vans():
    from apps.fleet.models import Vehicle

    seen = Vehicle.objects.create(name="Fourgon 1", plate="GE 1", tracker_id="traceur-1")
    old = Vehicle.objects.create(name="Fourgon 2", plate="GE 2", tracker_id="traceur-2")
    gone = Vehicle.objects.create(
        name="Fourgon 3", plate="GE 3", tracker_id="traceur-3", retired_at=timezone.now()
    )
    _position(seen)
    _position(old, day=date(2026, 12, 11))  # vendredi : jamais montrée
    _position(gone)
    return seen


def test_the_direction_sees_the_positions_of_the_day(
    login_client, direction, armed, vans, geocoder
):
    client = login_client(direction)
    data = _data(client)
    expected = {"id": f"vehicule-{vans.pk}", "time": "09:00", "lat": 46.2044, "lon": 6.1432}
    assert data["vehicles"] == [expected]
    assert "Fourgon" not in json.dumps(data) and "GE 1" not in json.dumps(data)  # CHK018
    page = pages.as_read(client.get(reverse("fleet:map")).content.decode())
    assert "Véhicules (positions du jour)" in page
    row = page[page.index(f'<li class="day-vehicle" id="vehicule-{vans.pk}">') :]
    row = row[: row.index("</li>")]
    assert "Fourgon 1" in row
    assert '<span class="vehicle-plate">GE 1</span> · position de 09:00' in row
    assert "Fourgon 2" not in page and "Fourgon 3" not in page
    # Sans lieu prévu, la carte est là pour les véhicules ; la liste des lieux le dit.
    assert 'id="carte"' in page and "Aucun lieu prévu aujourd'hui" in page
    assert geocoder.requests == []


@pytest.mark.parametrize("cut", ["reception_off", "no_secret"])
def test_positions_are_hidden_at_once_when_a_key_is_removed(
    login_client, direction, armed, vans, settings, cut
):
    if cut == "reception_off":
        armed.reception_on = False
        armed.save()
    else:
        settings.FLEET_TRACKER_SECRET = ""
    client = login_client(direction)
    assert "vehicles" not in _data(client)
    page = client.get(reverse("fleet:map")).content.decode()
    assert "Véhicules (positions du jour)" not in page and "Fourgon 1" not in page


def test_the_direction_with_no_position_today_is_told_so(
    login_client, direction, armed, bureau, technicien, providers
):
    factories.planned(bureau, [technicien], MONDAY, "matin")
    client = login_client(direction)
    assert _data(client)["vehicles"] == []
    assert "Aucune position reçue aujourd'hui." in client.get(reverse("fleet:map")).content.decode()
