"""Droits vérifiés côté serveur : le technicien n'a ni demandes, ni répertoire, ni planning.

FR-004, FR-005, CA-4, SC-004. Les visiteurs non connectés sont couverts par
tests/test_access_inventory.py ; les écrans de l'intervenant par test_field_views.py.
"""

from datetime import date

import pytest
from django.contrib.auth.models import AnonymousUser
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.directory import services as directory_services
from apps.interventions.absences import add_absence
from apps.interventions.access import interventions_visible_to
from apps.interventions.models import Absence
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def sample(bureau, technicien_b):
    logement = factories.location(floor="1", designation="11")
    occupant = factories.person(name="Occupant Fictif")
    directory_services.record_occupant(
        location=logement, person=occupant, start_date=date(2026, 1, 1), actor=bureau
    )
    intervention = factories.intervention(bureau, location_=logement)
    absence = add_absence(
        worker=technicien_b,
        start_date=date(2026, 12, 14),
        end_date=date(2026, 12, 14),
        period="journee",
        reason="conge",
        actor=bureau,
    ).absence
    return {
        "intervention": intervention,
        "absence": absence,
        "requester": intervention.requester,
        "building": logement.building,
        "location": logement,
        "person": occupant,
    }


def _get_routes(sample):
    number = sample["intervention"].number
    return [
        reverse("interventions:list"),
        reverse("interventions:create"),
        reverse("interventions:detail", args=[number]),
        reverse("interventions:update", args=[number]),
        reverse("interventions:plan", args=[number]),
        reverse("planning:week"),
        reverse("planning:month"),
        reverse("planning:day"),
        reverse("planning:absences"),
        reverse("directory:building", args=[sample["building"].pk]),
        reverse("directory:location", args=[sample["location"].pk]),
        reverse("directory:index"),
        reverse("directory:requester", args=[sample["requester"].pk]),
        reverse("directory:requester_update", args=[sample["requester"].pk]),
        reverse("directory:building_update", args=[sample["building"].pk]),
        reverse("directory:location_update", args=[sample["location"].pk]),
        reverse("directory:occupant", args=[sample["location"].pk]),
        reverse("directory:occupancy_update", args=[sample["location"].occupancies.get().pk]),
        reverse("directory:person", args=[sample["person"].pk]),
        reverse("directory:person_update", args=[sample["person"].pk]),
        reverse("directory:suggest", args=["demandeurs"]) + "?prefixe=requester&requester_name=reg",
        reverse("directory:choose", args=["demandeurs"]) + "?prefixe=requester",
    ]


def _post_routes(sample):
    number = sample["intervention"].number
    return [
        reverse("interventions:create"),
        reverse("interventions:update", args=[number]),
        reverse("interventions:plan", args=[number]),
        reverse("planning:absences"),
        reverse("planning:absence_remove", args=[sample["absence"].pk]),
        reverse("directory:requester_update", args=[sample["requester"].pk]),
        reverse("directory:building_update", args=[sample["building"].pk]),
        reverse("directory:location_update", args=[sample["location"].pk]),
        reverse("directory:occupant", args=[sample["location"].pk]),
        reverse("directory:occupancy_update", args=[sample["location"].occupancies.get().pk]),
        reverse("directory:occupancy_remove", args=[sample["location"].occupancies.get().pk]),
        reverse("directory:person", args=[sample["person"].pk]),
        reverse("directory:person_update", args=[sample["person"].pk]),
        reverse("directory:person_erase", args=[sample["person"].pk]),
    ]


def test_technician_is_refused_everywhere(login_client, technicien, sample):
    client = login_client(technicien)
    for url in _get_routes(sample):
        assert client.get(url).status_code == 403, url
    for url in _post_routes(sample):
        assert client.post(url, {"name": "Intrus", "description": "Intrus"}).status_code == 403, url
    sample["person"].refresh_from_db()
    assert sample["person"].phone == "000 000 00 00"
    assert sample["person"].name == "Occupant Fictif"
    sample["intervention"].refresh_from_db()
    assert sample["intervention"].version == 1
    assert not sample["intervention"].assignments.exists()
    # Ni absence ajoutée, ni absence retirée (FR-021, SC-005).
    assert list(Absence.objects.values_list("pk", "removed_at")) == [(sample["absence"].pk, None)]


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_office_and_direction_are_allowed(request, login_client, sample, role):
    client = login_client(request.getfixturevalue(role))
    for url in _get_routes(sample):
        assert client.get(url).status_code == 200, url


def test_unknown_objects_are_not_found(login_client, bureau):
    client = login_client(bureau)
    for url in (
        reverse("interventions:detail", args=["2099-9999"]),
        reverse("interventions:update", args=["2099-9999"]),
        reverse("interventions:plan", args=["2099-9999"]),
        reverse("directory:building", args=[999999]),
        reverse("directory:location", args=[999999]),
        reverse("directory:requester", args=[999999]),
        reverse("directory:person", args=[999999]),
    ):
        assert client.get(url).status_code == 404, url
    assert client.post(reverse("planning:absence_remove", args=[999999])).status_code == 404


def _namespace_routes(namespace):
    for entry in get_resolver().url_patterns:
        if isinstance(entry, URLResolver) and entry.namespace == namespace:
            for pattern in entry.url_patterns:
                if isinstance(pattern, URLPattern):
                    yield pattern


@pytest.mark.parametrize(
    ("namespace", "policy"),
    [
        ("interventions", "office"),
        ("directory", "office"),
        ("planning", "office"),
        ("field", "field"),
    ],
)
def test_every_route_of_a_screen_family_has_its_policy(namespace, policy):
    routes = list(_namespace_routes(namespace))
    assert routes
    # La fiche d'un rendez-vous simple s'ouvre aussi à ses personnes (spécification 025, D-524,
    # R10) : connexion exigée, puis le droit par objet dans la vue (403 sinon, même pour un
    # numéro inconnu) ; toutes les autres adresses du planning restent au bureau.
    exceptions = {"meeting": "authenticated"} if namespace == "planning" else {}
    assert {pattern.name: pattern.callback.access_policy for pattern in routes} == {
        pattern.name: exceptions.get(pattern.name, policy) for pattern in routes
    }


def test_object_rights_go_through_a_filtered_query(
    bureau, direction, technicien, technicien_b, sample
):
    assert list(interventions_visible_to(bureau)) == [sample["intervention"]]
    assert list(interventions_visible_to(direction)) == [sample["intervention"]]
    # Sans affectation, un technicien ne voit aucune intervention ; avec, seulement la sienne.
    assert list(interventions_visible_to(technicien)) == []
    planned = factories.planned(bureau, [technicien], date(2026, 12, 14))
    assert list(interventions_visible_to(technicien)) == [planned]
    assert list(interventions_visible_to(technicien_b)) == []
    technicien.is_field_worker = False
    technicien.save()
    assert list(interventions_visible_to(technicien)) == []
    assert list(interventions_visible_to(AnonymousUser())) == []


def test_office_menu_is_hidden_from_technicians(login_client, bureau, technicien):
    office = login_client(bureau)
    # D-144 : « Nouvelle intervention » et l'onglet « Répertoire » sont dans la page des demandes.
    requests_page = office.get(reverse("interventions:list")).content.decode()
    office_pages = office.get("/").content.decode() + requests_page
    field_home = login_client(technicien).get("/").content.decode()
    for link in ("Nouvelle intervention", "Demandes", "Répertoire"):
        assert link in office_pages
        assert link not in field_home
