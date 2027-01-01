"""Fiches du répertoire : ce qu'un enregistrement ne doit ni perdre ni accepter (D-901, D-902)."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.directory.forms import BuildingForm, PersonForm, RequesterForm
from apps.directory.models import Occupancy
from tests import factories
from tests.seen import opened

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def test_the_agency_stays_when_its_type_changes(office):
    agency = factories.requester(kind="regie")
    building = factories.building(managing_agency=agency)
    agency.kind = "particulier"
    agency.save()
    url = reverse("directory:building_update", args=[building.pk])
    assert f'value="{agency.pk}" selected' in office.get(url).content.decode()
    office.post(url, opened(office, url) | {"city": "Autreville"})
    building.refresh_from_db()
    assert (building.city, building.managing_agency) == ("Autreville", agency)


def test_line_ends_of_the_browser_are_not_a_change(office):
    requester = factories.requester(address="Rue A 1\n1000 X")
    url = reverse("directory:requester_update", args=[requester.pk])
    office.post(url, opened(office, url) | {"address": "Rue A 1\r\n1000 X"})
    assert not AuditEntry.objects.filter(action="requester.update").exists()


def test_a_name_has_a_letter_or_a_digit():
    assert "name" in PersonForm({"name": "?"}, instance=factories.person()).errors
    form = RequesterForm({"name": "- -", "kind": "regie"}, instance=factories.requester())
    assert "name" in form.errors


def test_an_address_taken_at_the_same_moment_is_told(office, monkeypatch):
    """L'autre enregistrement arrive entre le contrôle du formulaire et l'écriture."""
    taken, mine = factories.building(number="8"), factories.building(number="9")
    url = reverse("directory:building_update", args=[mine.pk])
    data = opened(office, url) | {"number": "8"}
    monkeypatch.setattr(BuildingForm, "clean", lambda form: form.cleaned_data)
    response = office.post(url, data)
    assert response.status_code == 200
    assert "Une autre fiche vient de prendre cette adresse" in response.content.decode()
    mine.refresh_from_db()
    assert (mine.number, taken.number) == ("9", "8")


def _enter(office, home, person, day, **more):
    data = {"contact_id": person.pk, "start_date": day, **more}
    return office.post(reverse("directory:occupant", args=[home.pk]), data, follow=True)


def test_who_is_leaving_is_not_entered_again(office):
    home, person, today = factories.location(), factories.person(), timezone.localdate()
    there = Occupancy.objects.create(
        location=home,
        person=person,
        start_date=today - timedelta(100),
        end_date=today + timedelta(30),
    )
    page = _enter(office, home, person, today.isoformat()).content.decode()
    assert "Occupant enregistré" not in page and "avec un départ noté le" in page
    assert reverse("directory:occupancy_update", args=[there.pk]) in page


@pytest.mark.parametrize("day", ["0026-01-05", "2072-01-05", "9999-12-31"])
def test_a_far_date_is_asked_first(office, day):
    home, person = factories.location(), factories.person()
    page = _enter(office, home, person, day).content.decode()
    assert "Date très éloignée" in page and not home.occupancies.exists()
    # Un accord donné pour une autre date ne vaut rien.
    _enter(office, home, person, day, far_date="2071-01-05")
    assert not home.occupancies.exists()
    _enter(office, home, person, day, far_date=day)
    assert home.occupancies.get().start_date.isoformat() == day


def test_a_saved_far_date_is_not_asked_again(office):
    home, person = factories.location(), factories.person()
    _enter(office, home, person, "0026-01-05", far_date="0026-01-05")
    url = reverse("directory:occupancy_update", args=[home.occupancies.get().pk])
    today = timezone.localdate().isoformat()
    data = opened(office, url) | {"start_date": "0026-01-05", "end_date": today}
    assert office.post(url, data).status_code == 302
    page = office.post(url, opened(office, url) | {"end_date": "2072-01-01"}).content.decode()
    assert "Date très éloignée" in page
