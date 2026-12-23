"""Même nom et même numéro : la même fiche (constat R09-5, D-782).

« Nouvel occupant » n'avait pas de propositions : « M. Nouveau Modèle, 078 000 91 02 », déjà au
répertoire avec son intervention, y entrait une deuxième fois ; l'une portait l'intervention,
l'autre le logement. Données fictives.
"""

import pytest
from django.urls import reverse

from apps.directory import services
from apps.directory.models import Person
from tests import factories

pytestmark = pytest.mark.django_db

NAME, NUMBER = "M. Nouveau Modèle", "078 000 91 02"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def known():
    return factories.person(NAME, phone=NUMBER)


def _url(home) -> str:
    return reverse("directory:occupant", args=[home.pk])


def _lives_there(home) -> Person:
    return services.current_occupancy(home).person


def test_the_page_proposes_people_like_an_intervention(office, known):
    home = factories.location()
    page = office.get(_url(home)).content.decode()
    assert f'hx-get="{reverse("directory:suggest", args=["personnes"])}"' in page
    assert f'<input type="hidden" name="location_id" value="{home.pk}">' in page
    assert 'type="tel"' in page
    found = office.get(
        reverse("directory:suggest", args=["personnes"]),
        {"contact_name": "M. Nouv", "location_id": home.pk},
    ).content.decode()
    assert NAME in found


def test_the_person_chosen_is_attached_not_copied(office, known):
    home = factories.location()
    data = {"contact_id": known.pk, "start_date": "2026-11-01"}
    assert office.post(_url(home), data).status_code == 302
    assert _lives_there(home) == known
    assert Person.objects.filter(name=NAME).count() == 1


@pytest.mark.parametrize("written", [NUMBER, "0780009102", "+41 78 000 91 02"])
def test_the_same_name_and_number_is_the_same_record(office, known, written):
    home = factories.location()
    data = {"contact_name": "m. nouveau modèle", "contact_phone": written}
    office.post(_url(home), data | {"start_date": "2026-11-01"})
    assert _lives_there(home) == known
    assert Person.objects.count() == 1


@pytest.mark.parametrize("written", ["079 111 22 33", ""])
def test_a_namesake_stays_somebody_else(office, known, written):
    home = factories.location()
    data = {"contact_name": NAME, "contact_phone": written}
    office.post(_url(home), data | {"start_date": "2026-11-01"})
    assert _lives_there(home) != known
    assert Person.objects.filter(name=NAME).count() == 2


def test_a_refused_page_keeps_what_was_typed(office, known):
    home = factories.location()
    page = office.post(_url(home), {"contact_name": NAME, "start_date": ""}).content.decode()
    assert f'value="{NAME}"' in page and "Indiquez la date d" in page
    page = office.post(_url(home), {"start_date": "2026-11-01"}).content.decode()
    assert "Indiquez le nom du nouvel occupant." in page
    page = office.post(
        _url(home), {"contact_id": known.pk, "contact_phone": "", "start_date": ""}
    ).content.decode()
    assert f'name="contact_id" value="{known.pk}"' in page
    gone = {"contact_id": 999999, "start_date": "2026-11-01"}
    assert "plus dans le répertoire" in office.post(_url(home), gone).content.decode()
    assert not home.occupancies.exists()


def test_a_page_open_before_the_update_still_records(office, known):
    """D-071 : ses champs s'appelaient ``person``, ``name`` et ``phone``."""
    home = factories.location()
    data = {"person": known.pk, "name": "", "phone": "", "start_date": "2026-11-01"}
    assert office.post(_url(home), data).status_code == 302
    assert _lives_there(home) == known
    second = factories.location()
    data = {"name": "Mme Autre Modèle", "phone": "079 111 22 33", "start_date": "2026-11-01"}
    assert office.post(_url(second), data).status_code == 302
    assert _lives_there(second).phone == "079 111 22 33"


def test_the_same_rule_for_the_contact_and_the_concierge(bureau, known):
    home = factories.location()
    contact, created = services.find_or_create_person(
        name=NAME, phone="+41780009102", location=home, actor=bureau
    )
    assert (contact, created) == (known, False)
    services.set_concierge(home.building, name=NAME, phone=NUMBER, actor=bureau)
    assert home.building.concierge == known
