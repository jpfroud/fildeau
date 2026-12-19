"""Groupe « Véhicules » de la recherche de l'en-tête (lot F12, spec 019, US2, FR-019, FR-013,
revue T10). Données fictives seulement."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import search
from apps.fleet.models import Vehicle

pytestmark = pytest.mark.django_db


def _group(user, text):
    return dict(search.providers())["vehicules"].search(user, text)


@pytest.fixture
def fleet():
    create = Vehicle.objects.create
    return {
        "van": create(name="Fourgon Équipé", plate="GE 123456", tracker_id="trk-77"),
        "car": create(name="Voiture de service", plate="VD 4521"),
        "gone": create(name="Fourgon ancien", plate="GE 9", retired_at=timezone.now()),
    }


def test_the_vehicles_come_last_in_the_page():
    assert search.ORDER[-1] == "vehicules"
    assert "vehicules" in search.registered()


@pytest.mark.parametrize(
    "typed", ["fourgon", "EQUIPE", "équipé fourg", "ge 123", "ge123", "123456"]
)
def test_a_vehicle_is_found_by_its_name_or_its_plate(bureau, direction, fleet, typed):
    for user in (bureau, direction):
        group = _group(user, typed)
        assert group.title == "Véhicules" and group.total == 1
        (hit,) = group.hits
        assert (hit.title, hit.detail) == ("Fourgon Équipé", "GE 123456")
        assert hit.url == reverse("fleet:vehicle", args=[fleet["van"].pk])
        assert hit.icon == "i-van" and group.more_url == ""


def test_a_tracker_id_or_a_retired_vehicle_finds_nothing(direction, fleet):
    assert _group(direction, "trk-77") is None
    assert _group(direction, "ancien") is None
    assert _group(direction, "ge 9") is None


def test_a_technician_never_sees_the_group(technicien, fleet):
    assert _group(technicien, "fourgon") is None


def test_the_group_counts_every_vehicle_found(bureau):
    for number in range(1, 13):
        Vehicle.objects.create(name=f"Camion {number}", plate=f"GE {number}")
    group = _group(bureau, "camion")
    assert group.total == 12 and len(group.hits) == search.SHOWN


def test_the_header_search_page_shows_the_group(login_client, bureau, technicien, fleet):
    page = login_client(bureau).get(reverse("search"), {"q": "fourgon"}).content.decode()
    assert "Véhicules" in page and "Fourgon Équipé" in page
    page = login_client(technicien).get(reverse("search"), {"q": "fourgon"}).content.decode()
    assert "Fourgon Équipé" not in page
