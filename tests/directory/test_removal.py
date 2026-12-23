"""« Supprimer cette fiche » : seulement si rien ne s'y rattache (constat R09-13, D-784).

« Chemin du Modèle 8, 1205 Genève. Merci de passer », né d'un e-mail, restait dans les listes et
dans chaque saisie, même vide. Données fictives.
"""

import re
from datetime import date

import pytest
from django.db.models import PROTECT
from django.urls import reverse
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.directory import removal, services
from apps.directory.models import Building, Location, Person, Requester
from apps.interventions.models import Intervention
from tests import factories

pytestmark = pytest.mark.django_db

BUTTON = "Supprimer définitivement"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _sheet(client, kind, record) -> str:
    return client.get(reverse(f"directory:{kind}", args=[record.pk])).content.decode()


def _edit(client, kind, record) -> str:
    return client.get(reverse(f"directory:{kind}_update", args=[record.pk])).content.decode()


def _remove(client, kind, record):
    return client.post(reverse(f"directory:{kind}_remove", args=[record.pk]))


@pytest.fixture
def empty():
    """Une fiche de chaque sorte, à laquelle rien ne se rattache."""
    other = factories.building(street="Rue des Vides", number="2")
    return {
        "building": factories.building(street="Rue des Vides", number="1"),
        "location": factories.location(other, floor="3", designation="31"),
        "person": factories.person("Mme Double Modèle", phone="078 000 91 09"),
        "requester": factories.requester(name="Régie en Double"),
    }


@pytest.mark.parametrize("kind", ["building", "location", "person", "requester"])
def test_an_empty_record_goes_with_a_line_in_the_journal(office, bureau, empty, kind):
    record, name = empty[kind], str(empty[kind])
    for page in (_sheet(office, kind, record), _edit(office, kind, record)):
        assert BUTTON in page and f"Supprimer {escape(name)} du répertoire ?" in page
    response = _remove(office, kind, record)
    after = "directory:index"
    if kind == "location":
        after = "directory:building"
        assert response.url == reverse(after, args=[record.building_id])
    else:
        assert response.url == reverse(after)
    assert not type(record).objects.filter(pk=record.pk).exists()
    assert f"Fiche supprimée : {escape(name)}." in office.get(response.url).content.decode()
    entry = AuditEntry.objects.get(action=f"{kind}.remove")
    assert (entry.actor, entry.object_id, entry.old_value) == (bureau, str(record.pk), name)
    # D-027 : jamais un téléphone au journal.
    assert not AuditEntry.objects.filter(old_value__contains="078 000 91 09").exists()
    assert _remove(office, kind, record).status_code == 404  # second appui


def test_a_building_goes_with_its_empty_places(office, bureau, empty):
    building = empty["building"]
    places = [
        factories.location(building, floor="2", designation="21"),
        factories.location(building, kind="partie_commune", floor="", designation="Cave"),
    ]
    alone, _ = services.find_or_create_location(
        building=building, kind="logement", floor="", designation="", actor=bureau
    )
    assert alone.is_unspecified
    page = _sheet(office, "building", building)
    assert "Avec Logement 21, étage 2 et Partie commune : Cave." in page
    _remove(office, "building", building)
    gone = [place.pk for place in [*places, alone]]
    assert not Building.objects.filter(pk=building.pk).exists()
    assert not Location.objects.filter(pk__in=gone).exists()
    lines = AuditEntry.objects.filter(action="location.remove")
    assert sorted(lines.values_list("object_id", flat=True)) == sorted(map(str, gone))


def test_a_record_in_use_says_what_keeps_it(office, bureau):
    agency = factories.requester()
    building = factories.building()
    building.managing_agency = agency
    building.save()
    home = factories.location(building)
    person = factories.person("Mme Camille Modèle")
    services.record_occupant(
        location=home, person=person, start_date=date(2026, 1, 1), actor=bureau
    )
    for _ in range(2):
        job = factories.intervention(bureau, location_=home)
        Intervention.objects.filter(pk=job.pk).update(
            requester=agency, invoice_recipient=agency, onsite_contact=person
        )
    kept = {
        "building": (building, "1 occupant et 2 interventions"),
        "location": (home, "1 occupant et 2 interventions"),
        "person": (person, "1 logement et 2 interventions"),
        "requester": (agency, "1 immeuble et 2 interventions"),
    }
    for kind, (record, words) in kept.items():
        assert "Supprimer cette fiche" not in _sheet(office, kind, record)
        page = _edit(office, kind, record)
        assert f"Cette fiche reste : {words} s'y rattachent." in page, kind
        assert BUTTON not in page
        assert ("se retire avec « Modifier »" in page) == (kind in ("building", "location"))
        response = _remove(office, kind, record)
        assert response.url == reverse(f"directory:{kind}", args=[record.pk])
        assert type(record).objects.filter(pk=record.pk).exists()
        said = escape(f"Rien n'est supprimé : {words} s'y rattachent.")
        assert said in office.get(response.url).content.decode()
    assert not AuditEntry.objects.filter(action__endswith=".remove").exists()


def test_what_is_attached_meanwhile_keeps_the_record(office, bureau, empty):
    """La page ouverte montre le bouton ; une demande arrive à cette adresse avant l'envoi."""
    building = empty["building"]
    home = factories.location(building, floor="2", designation="21")
    assert BUTTON in _sheet(office, "building", building)
    factories.intervention(bureau, location_=home)
    response = _remove(office, "building", building)
    page = office.get(response.url).content.decode()
    assert escape("Rien n'est supprimé : 1 intervention s'y rattache.") in page
    assert Location.objects.filter(pk=home.pk).exists()
    assert not AuditEntry.objects.filter(action__endswith=".remove").exists()


def test_every_link_that_protects_a_record_is_counted():
    """Une application ajoutée plus tard garde ses fiches sans rien écrire ici."""
    for model in removal.KINDS.values():
        links = {
            link.related_model
            for link in model._meta.get_fields(include_hidden=True)
            if link.auto_created and not link.concrete and link.on_delete is PROTECT
        }
        assert links - {Location}, model
    kept = {link.__name__ for link in _protecting(Building) | _protecting(Location)}
    assert {"Intervention", "Worksite", "Document", "MaintenanceRule", "Occupancy"} <= kept


def _protecting(model) -> set:
    return {
        link.related_model
        for link in model._meta.get_fields(include_hidden=True)
        if link.auto_created and not link.concrete and link.on_delete is PROTECT
    }


@pytest.mark.parametrize("kind", ["building", "location", "person", "requester"])
def test_only_the_office_and_the_direction_delete(
    login_client, bureau, technicien, direction, empty, kind
):
    record = empty[kind]
    outsider = factories.subcontractor(factories.company(bureau))
    for user in (technicien, outsider):
        assert _remove(login_client(user), kind, record).status_code == 403
        assert type(record).objects.filter(pk=record.pk).exists()
    url = reverse(f"directory:{kind}_remove", args=[record.pk])
    client = login_client(direction)
    assert client.get(url).status_code == 405
    assert client.post(url).status_code == 302
    assert not type(record).objects.filter(pk=record.pk).exists()


# L'adresse qui existe déjà ----------------------------------------------------------------------


def test_a_known_address_is_a_link_to_its_sheet(office):
    known = factories.building(street="Rue des Essais", number="4")
    typo = factories.building(street="Rue des Esais", number="4")
    data = {"street": "rue des essais", "number": "4", "postal_code": "1000"}
    url = reverse("directory:building_update", args=[typo.pk])
    page = office.post(url, data | {"city": "Exempleville"}).content.decode()
    sheet = reverse("directory:building", args=[known.pk])
    assert f'dans le répertoire : <a href="{sheet}">{known}</a>.' in page
    # Et l'autre se supprime sur la même page, sous son nom enregistré.
    assert re.search(r"Supprimer Rue des Esais 4, 1000 Exempleville\s+du répertoire", page)


def test_a_known_place_is_a_link_to_its_sheet(office):
    building = factories.building()
    known = factories.location(building, floor="2", designation="21")
    other = factories.location(building, floor="2", designation="22")
    url = reverse("directory:location_update", args=[other.pk])
    page = office.post(url, {"floor": "2e", "designation": "21"}).content.decode()
    sheet = reverse("directory:location", args=[known.pk])
    assert f'existe déjà dans cet immeuble : <a href="{sheet}">{known.place}</a>.' in page


def test_no_name_of_a_removed_client_stays_in_the_lists(office, empty):
    office.get(_remove(office, "requester", empty["requester"]).url)  # le message, lu une fois
    page = office.get(reverse("directory:index") + "?q=double").content.decode()
    assert "Régie en Double" not in page
    assert not Requester.objects.filter(name="Régie en Double").exists()
    assert Person.objects.filter(name="Mme Double Modèle").exists()
