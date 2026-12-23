"""Fiches du répertoire en cartes (lot L5, relecture C-G7).

La fiche d'un client ou d'une régie : une carte d'en-tête (type), ses coordonnées (ou « Aucune
coordonnée »), « Modifier » vers une page à part, qui les ajoute, puis ses interventions, ses
chantiers et ses immeubles en rangées. La fiche d'un immeuble : sa régie
dans une carte, ses lieux en rangées. La fiche d'un lieu : ses occupants dans une carte. Le
répertoire reste au bureau. Données fictives, horloge figée.
"""

from datetime import UTC, datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.directory.models import Building, Occupancy
from apps.worksites.models import Worksite
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MOMENT = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: MOMENT)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


def _page(client, name, pk) -> str:
    return client.get(reverse(f"directory:{name}", args=[pk])).content.decode()


def test_the_requester_sheet_shows_its_kind_and_contact_details_in_cards(office):
    regie = factories.requester(
        name="Exemple Gérance SA",
        phone="022 000 00 00",
        email="contact@example.com",
        address="Rue de l'Exemple 1\n1200 Genève",
    )
    page = _page(office, "requester", regie.pk)
    # Le type en petite ligne sous le nom (R-61, D-539).
    assert '<p class="page-date requester-kind">Régie</p>' in page
    assert 'href="tel:0220000000"' in page and "022 000 00 00" in page
    assert 'href="mailto:contact@example.com"' in page
    assert "Rue de l&#x27;Exemple 1<br>1200 Genève" in page
    assert 'name="name"' not in page and 'name="phone"' not in page  # sa correction a sa page
    assert reverse("directory:requester_update", args=[regie.pk]) in page


def test_a_requester_without_contact_details_says_so(office):
    """Un seul lien pour les ajouter : « Modifier », juste dessous (D-615)."""
    regie = factories.requester(name="Exemple Gérance SA")
    page = _page(office, "requester", regie.pk)
    assert "<p>Aucune coordonnée.</p>" in page
    assert "Téléphone :" not in page
    assert page.count(f'href="{reverse("directory:requester_update", args=[regie.pk])}"') == 1


def test_the_requester_is_corrected_on_its_own_page(office):
    regie = factories.requester(name="Exemple Gérance SA")
    url = reverse("directory:requester_update", args=[regie.pk])
    page = office.get(url).content.decode()
    assert '<h1 class="i-clipboard">Modifier le client ou la régie</h1>' in page
    assert 'name="name"' in page
    response = office.post(
        url,
        {"kind": "regie", "name": "Exemple Gérance et Fils SA", "phone": "022 000 00 01"},
    )
    assert response.status_code == 302
    assert response["Location"] == reverse("directory:requester", args=[regie.pk])
    regie.refresh_from_db()
    assert regie.name == "Exemple Gérance et Fils SA"
    assert AuditEntry.objects.filter(action="requester.update", field="name").exists()


def test_the_requester_sheet_no_longer_takes_a_correction(office):
    regie = factories.requester(name="Exemple Gérance SA")
    response = office.post(
        reverse("directory:requester", args=[regie.pk]), {"kind": "regie", "name": "Autre"}
    )
    assert response.status_code == 405
    regie.refresh_from_db()
    assert regie.name == "Exemple Gérance SA"


def test_the_managed_buildings_are_rows_leading_to_their_sheet(office):
    regie = factories.requester(name="Exemple Gérance SA")
    building = factories.building(street="Chemin des Essais", number="8", managing_agency=regie)
    page = _page(office, "requester", regie.pk)
    block = page[page.index('id="requester-buildings"') :]
    assert "Immeubles gérés (1)" in block
    assert f'class="row-card" href="{reverse("directory:building", args=[building.pk])}"' in block


def test_the_worksites_of_a_client_are_on_its_sheet(office, bureau):
    regie = factories.requester(name="Exemple Gérance SA")
    mine = make.worksite(bureau, name="Villa des Essais")
    Worksite.objects.filter(pk=mine.pk).update(requester=regie)
    other = make.worksite(bureau, name="Villa Ailleurs")
    page = _page(office, "requester", regie.pk)
    block = page[page.index('id="requester-worksites-title"') :]
    assert "Chantiers (1)" in block and mine.number in block
    assert other.number not in page
    assert "CHF" not in block


def test_a_client_without_worksite_says_so(office):
    page = _page(office, "requester", factories.requester(name="Sacha Exemple").pk)
    assert "Aucun chantier pour ce client." in page


def test_the_field_never_opens_the_requester_pages(field):
    regie = factories.requester(name="Exemple Gérance SA")
    for name in ("requester", "requester_update"):
        assert field.get(reverse(f"directory:{name}", args=[regie.pk])).status_code == 403
    response = field.post(
        reverse("directory:requester_update", args=[regie.pk]), {"kind": "regie", "name": "X"}
    )
    assert response.status_code == 403
    regie.refresh_from_db()
    assert regie.name == "Exemple Gérance SA"


def test_the_building_sheet_shows_its_agency_in_a_card_and_its_places_as_rows(office):
    regie = factories.requester(name="Exemple Gérance SA")
    building = factories.building(managing_agency=regie)
    place = factories.location(building, floor="2", designation="B")
    page = _page(office, "building", building.pk)
    card = page[page.index('id="building-agency"') :]
    assert reverse("directory:requester", args=[regie.pk]) in card[: card.index("</section>")]
    block = page[page.index('id="building-places"') :]
    assert "Logements et parties communes (1)" in block
    assert f'class="row-card" href="{reverse("directory:location", args=[place.pk])}"' in block


def test_a_building_without_agency_says_so(office):
    building = factories.building()
    Building.objects.filter(pk=building.pk).update(managing_agency=None)
    assert "Aucune régie." in _page(office, "building", building.pk)


def test_the_location_sheet_shows_its_occupants_in_a_card(office, bureau):
    place = factories.location()
    person = factories.person(name="Noé Rivière")
    Occupancy.objects.create(location=place, person=person, start_date=MOMENT.date())
    page = _page(office, "location", place.pk)
    card = page[page.index('id="location-occupants"') :]
    card = card[: card.index("</section>")]
    assert "Noé Rivière" in card and "Occupant actuel" in card
    assert reverse("directory:building", args=[place.building.pk]) in page


def test_a_new_intervention_starts_from_the_sheet_of_an_agency_a_building_or_a_dwelling(office):
    """« Nouvelle intervention » sur la fiche ouverte pendant l'appel (C-G7, D-597) : la page de
    saisie reçoit la régie ou l'adresse."""
    regie = factories.requester()
    building = factories.building()
    dwelling = factories.location(building)
    create = reverse("interventions:create")
    for name, pk, query in (
        ("requester", regie.pk, f"demandeur={regie.pk}"),
        ("building", building.pk, f"immeuble={building.pk}"),
        ("location", dwelling.pk, f"logement={dwelling.pk}"),
    ):
        page = _page(office, name, pk)
        assert f'<a class="button i-plus" href="{create}?{query}">Nouvelle intervention</a>' in page
    # Une seule action principale sur la fiche d'un logement.
    page = _page(office, "location", dwelling.pk)
    occupant = reverse("directory:occupant", args=[dwelling.pk])
    assert f'<a class="button secondary i-user" href="{occupant}">Nouvel occupant</a>' in page
