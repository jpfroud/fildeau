"""Fiche d'une personne : ses interventions, et « Nouvelle intervention » chez elle (R09-6).

Un locataire appelle : « où en est mon robinet ? ». Sa fiche ne montrait que son téléphone. Elle
montre maintenant celles où il est le contact sur place, et celles du logement qu'il habite,
dites comme telles ; « Nouvelle intervention » part avec lui et son logement. Données fictives,
horloge figée.
"""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.directory.models import Occupancy
from apps.interventions import history
from apps.interventions.models import Intervention
from tests import factories

pytestmark = pytest.mark.django_db

MOMENT = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 15)
AT_HOME = "Dans son logement"


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: MOMENT)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def camille():
    return factories.person("Mme Camille Modèle", phone="078 000 12 34")


def _lives(person, location, start=date(2026, 1, 1), end=None):
    return Occupancy.objects.create(
        person=person, location=location, start_date=start, end_date=end
    )


def _sheet(client, person) -> str:
    return client.get(reverse("directory:person", args=[person.pk])).content.decode()


def _block(page: str) -> str:
    start = page.index('id="history-title"')
    return page[start : page.index("</section>", start)]


def test_the_sheet_lists_what_concerns_the_person_newest_first(office, bureau, camille):
    home = factories.location(factories.building(street="Chemin du Modèle", number="8"))
    _lives(camille, home)
    older = factories.intervention(bureau, location_=home, subject="Boiler fictif à détartrer")
    newer = factories.intervention(bureau, onsite_contact=camille, subject="Robinet qui goutte")
    Intervention.objects.filter(pk=older.pk).update(created_at=MOMENT - timedelta(days=9))
    factories.intervention(bureau, subject="Chez quelqu'un d'autre")
    block = _block(_sheet(office, camille))
    assert "Interventions (2)" in block and "Chez quelqu'un d'autre" not in block
    assert block.index(newer.number) < block.index(older.number)
    assert "Chemin du Modèle 8" in block  # l'adresse, comme sur la fiche d'une régie
    # Une seule n'est pas à son nom : la ligne du tableau et la carte du téléphone le disent.
    assert block.count(AT_HOME) == 2
    assert block.index(AT_HOME) > block.index(newer.number)


def test_a_contact_at_home_is_counted_once_without_the_mention(office, bureau, camille):
    home = factories.location()
    _lives(camille, home)
    factories.intervention(bureau, location_=home, onsite_contact=camille)
    block = _block(_sheet(office, camille))
    assert "Interventions (1)" in block and AT_HOME not in block


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2026, 1, 1), TODAY),  # parti
        (TODAY + timedelta(days=1), None),  # pas encore arrivé (D-777)
    ],
)
def test_a_dwelling_left_or_awaited_is_not_theirs(office, bureau, camille, start, end):
    place = factories.location()
    _lives(camille, place, start, end)
    factories.intervention(bureau, location_=place)
    page = _sheet(office, camille)
    assert "Interventions (0)" in page and "Aucune intervention pour cette personne." in page


def test_see_all_opens_exactly_these(office, bureau, camille, monkeypatch):
    monkeypatch.setattr(history, "LATEST", 1)
    home = factories.location()
    _lives(camille, home)
    mine = [
        factories.intervention(bureau, location_=home),
        factories.intervention(bureau, onsite_contact=camille),
    ]
    homonym = factories.person("Mme Camille Modèle", phone="079 111 22 33")
    other = factories.intervention(bureau, onsite_contact=homonym)
    block = _block(_sheet(office, camille))
    url = f"{reverse('billing:tracking')}?etat=toutes&amp;personne={camille.pk}"
    assert f'href="{url}"' in block and "Voir toutes" in block
    page = office.get(url.replace("&amp;", "&")).content.decode()
    assert all(intervention.number in page for intervention in mine)
    assert other.number not in page
    assert "Personne : <strong>Mme Camille Modèle</strong>" in page


def test_a_person_gone_is_said_in_the_list(office):
    page = office.get(f"{reverse('billing:tracking')}?personne=999999").content.decode()
    assert escape("Cette personne n'est plus au répertoire") in page


def _new_page(office, person) -> str:
    page = _sheet(office, person)
    url = f"{reverse('interventions:create')}?contact={person.pk}"
    assert f'href="{url}">Nouvelle intervention</a>' in page
    return office.get(url).content.decode()


def test_a_new_intervention_starts_with_the_person_at_home(office, camille):
    home = factories.location(factories.building(street="Chemin du Modèle", number="8"))
    _lives(camille, home)
    _lives(camille, factories.location(), date(2020, 1, 1), date(2025, 12, 31))
    page = _new_page(office, camille)
    assert f'name="contact_id" value="{camille.pk}"' in page
    assert f'name="location_id" value="{home.pk}"' in page
    assert f'name="building_id" value="{home.building_id}"' in page


def test_a_concierge_starts_in_their_building(office):
    concierge = factories.person("M. Gardien Modèle")
    building = factories.building(concierge=concierge)
    page = _new_page(office, concierge)
    assert f'name="contact_id" value="{concierge.pk}"' in page
    assert f'name="building_id" value="{building.pk}"' in page
    assert re.search(r'name="contact_role" value="concierge"[^>]* checked', page)


def test_a_person_without_address_starts_alone(office, camille):
    page = _new_page(office, camille)
    assert f'name="contact_id" value="{camille.pk}"' in page
    assert not re.search(r'name="(location|building)_id" value="[0-9]', page)


def test_the_worker_chosen_on_the_planning_is_never_the_contact(office, technicien):
    """« personne » est l'intervenant choisi au planning : son numéro de compte peut être aussi
    celui d'une fiche du répertoire."""
    factories.person("Mme Même Numéro", pk=technicien.pk)
    url = f"{reverse('interventions:create')}?jour=2026-12-28&personne={technicien.pk}"
    page = office.get(url).content.decode()
    assert "Mme Même Numéro" not in page
    assert re.search(rf'name="workers" value="{technicien.pk}"[^>]* checked', page)


def test_the_field_sees_neither_the_sheet_nor_the_list(login_client, bureau, technicien, camille):
    factories.intervention(bureau, onsite_contact=camille)
    client = login_client(technicien)
    for url in (
        reverse("directory:person", args=[camille.pk]),
        f"{reverse('billing:tracking')}?personne={camille.pk}",
        f"{reverse('interventions:create')}?contact={camille.pk}",
    ):
        response = client.get(url)
        assert response.status_code == 403 and b"Camille" not in response.content, url


def test_ten_interventions_cost_no_more_reads_than_one(office, bureau, camille):
    home = factories.location()
    _lives(camille, home)
    factories.intervention(bureau, location_=home)
    _sheet(office, camille)
    with CaptureQueriesContext(connection) as for_one:
        assert "Interventions (1)" in _sheet(office, camille)
    for _ in range(9):
        factories.intervention(bureau, location_=home)
    with CaptureQueriesContext(connection) as for_ten:
        assert "Interventions (10)" in _sheet(office, camille)
    assert len(for_ten) == len(for_one)
