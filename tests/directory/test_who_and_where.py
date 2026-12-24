"""Les propositions disent qui et où (constats R09-12, R09-14 et R09-22, D-740).

« Contact sur place » et « Concierge » : chaque personne a sa rue, puis son logement ; un ancien
occupant ou un futur le dit. « Lieux connus de cet immeuble » : l'occupant du jour à côté de chaque
logement. Noms et adresses fictifs.
"""

import html
import re
from datetime import UTC, date, datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.directory import pickers, services
from tests import factories
from tests.pages import as_read

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    now = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def lives(bureau):
    """Une personne entre dans un logement ce jour-là ; celle qui y habitait en sort."""

    def record(person, place, start):
        services.record_occupant(location=place, person=person, start_date=start, actor=bureau)

    return record


def _lines(client, kind, route="suggest", **params) -> list[str]:
    """Les lignes proposées, comme on les lit."""
    page = client.get(reverse(f"directory:{route}", args=[kind]), params).content.decode()
    found = re.findall(r'class="suggestion"[^>]*>(.*?)</button>', as_read(page), re.S)
    return [" ".join(html.unescape(re.sub(r"<[^>]+>", "", line)).split()) for line in found]


def _home(street, number, floor="3", designation=""):
    building = factories.building(street=street, number=number)
    return factories.location(building, floor=floor, designation=designation)


# Les personnes ----------------------------------------------------------------------------------


@pytest.mark.parametrize("prefix", ["contact", "concierge"])
def test_the_street_comes_before_the_lodging(office, lives, prefix):
    """Deux « Mme Camille Modèle » à l'étage 3 de deux immeubles : deux lignes différentes."""
    since = date(2026, 1, 1)
    lives(factories.person(name="Mme Camille Modèle"), _home("Chemin du Modèle", "8"), since)
    lives(
        factories.person(name="Mme Camille Modèle"),
        _home("Rue des Essais", "14", designation="31"),
        since,
    )
    found = _lines(office, "personnes", prefixe=prefix, **{f"{prefix}_name": "modele"})
    assert found == [
        "Mme Camille Modèle · Chemin du Modèle 8, étage 3",
        "Mme Camille Modèle · Rue des Essais 14, Logement 31, étage 3",
    ]


def test_without_a_known_lodging_the_phone_tells_two_people_apart(office):
    factories.person(name="Sam Exemple", phone="079 000 00 01")
    factories.person(name="Sam Exemple", phone="")
    assert _lines(office, "personnes", contact_name="sam") == [
        "Sam Exemple · 079 000 00 01",
        "Sam Exemple",
    ]


@pytest.fixture
def home(lives):
    """Mme Ancienne est partie, M. Présent habite là, Mme Future est annoncée."""
    home = _home("Rue de l'Escalier", "14", designation="31")
    home.gone, home.now, home.later = (
        factories.person(name=f"{who} Modèle") for who in ("Mme Ancienne", "M. Présent", "Mme Zoé")
    )
    lives(home.gone, home, date(2020, 1, 1))
    lives(home.now, home, date(2026, 3, 1))
    lives(home.later, home, date(2027, 3, 1))
    return home


def test_for_a_chosen_lodging_who_left_and_who_comes_is_told(office, home):
    assert _lines(office, "personnes", contact_name="mod", location_id=home.pk) == [
        "M. Présent Modèle · Rue de l'Escalier 14, Logement 31, étage 3",
        "Mme Ancienne Modèle · ancien occupant, parti le 01.03.2026",
        "Mme Zoé Modèle · à partir du 01.03.2027",
    ]


def test_without_a_chosen_lodging_the_address_goes_with_it(office, home):
    where = "Rue de l'Escalier 14, Logement 31, étage 3"
    # Sans logement choisi, l'ordre est celui des noms.
    assert set(_lines(office, "personnes", contact_name="mod")) == {
        f"Mme Ancienne Modèle · {where} · ancien occupant, parti le 01.03.2026",
        f"M. Présent Modèle · {where}",
        f"Mme Zoé Modèle · {where} · à partir du 01.03.2027",
    }


def test_someone_who_moved_has_the_address_of_today(office, home, lives):
    lives(home.gone, _home("Chemin du Modèle", "8"), date(2026, 3, 1))
    [line] = _lines(office, "personnes", contact_name="ancienne")
    assert line == "Mme Ancienne Modèle · Chemin du Modèle 8, étage 3"
    # Pour le logement qu'elle a quitté, c'est son départ qui compte.
    [line] = _lines(office, "personnes", contact_name="ancienne", location_id=home.pk)
    assert line == "Mme Ancienne Modèle · ancien occupant, parti le 01.03.2026"


def test_the_homes_are_read_once(office, lives):
    read = []
    for number in range(1, 9):
        person = factories.person(name=f"Personne Modèle {number}")
        lives(person, _home("Chemin du Modèle", str(number)), date(2026, 1, 1))
        with CaptureQueriesContext(connection) as queries:
            assert len(_lines(office, "personnes", contact_name="modele")) == number
        read.append(len(queries))
    assert read[-1] == read[0]


# Les lieux --------------------------------------------------------------------------------------


def test_the_known_places_name_who_lives_there_today(office, home):
    factories.location(home.building, floor="1", designation="11")
    factories.location(home.building, kind="partie_commune", floor="", designation="Cave")
    expected = [
        "Logement 11, étage 1",
        "Logement 31, étage 3 · M. Présent Modèle",
        "Partie commune : Cave",
    ]
    # À l'ouverture, en choisissant l'immeuble, puis en tapant l'étage.
    assert _lines(office, "immeubles", "choose", id=home.building_id) == expected
    assert _lines(office, "lieux", building_id=home.building_id) == expected
    page = reverse("interventions:create") + f"?immeuble={home.building_id}"
    known = office.get(page).content.decode().partition('id="suggest-location"')[2]
    assert "M. Présent Modèle" in known[: known.index("</div>")]
    assert _lines(office, "lieux", building_id=home.building_id, floor="3") == expected[1:2]


def test_the_matching_place_of_a_received_order_names_them_too(office, home):
    typed = {"location_kind": "logement", "floor": "3e", "designation": "31"}
    assert _lines(office, "immeubles", "choose", id=home.building_id, **typed) == [
        "Logement 31, étage 3 · M. Présent Modèle"
    ]


def test_the_occupants_of_the_places_are_read_once(office, lives):
    building, read = factories.building(), []
    for number in range(1, 9):
        place = factories.location(building, floor=str(number), designation=str(number))
        lives(factories.person(name=f"Personne {number}"), place, date(2026, 1, 1))
        with CaptureQueriesContext(connection) as queries:
            assert len(_lines(office, "lieux", building_id=building.pk)) == number
        read.append(len(queries))
    assert read[-1] == read[0]


@pytest.mark.parametrize("kind", ["personnes", "lieux", "immeubles", "demandeurs"])
@pytest.mark.parametrize("route", ["suggest", "choose"])
def test_a_worker_reads_none_of_it(login_client, technicien, kind, route):
    url = reverse(f"directory:{route}", args=[kind])
    assert login_client(technicien).get(url, {"contact_name": "mod"}).status_code == 403


def test_a_place_already_written_only_shows_the_places_like_it(home):
    """R05-T3 : la page refusée ne remontre pas tous les lieux sous celui qu'on vient d'écrire."""
    factories.location(home.building, floor="1", designation="11")
    values = {"designation": "99"}
    written = pickers.location_picker(building=home.building, values=values, written=True)
    assert (written.options, written.no_place) == ([], "")
    assert len(pickers.location_picker(building=home.building).options) == 2
