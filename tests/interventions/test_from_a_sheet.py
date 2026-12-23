"""« Nouvelle intervention » ouverte depuis une fiche du répertoire donne le même résultat que par
l'adresse (constat R09-7, D-740) : le logement avec son occupant du jour et son téléphone, et la
régie de l'immeuble proposée tant que « Demandeur » est vide. Noms et adresses fictifs.
"""

import html
import re
from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.directory import history, services
from tests import factories
from tests.pages import as_read

pytestmark = pytest.mark.django_db

URL = "/interventions/nouvelle/"
LINE = "Régie Exemple, régie de cet immeuble · Choisir"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def agency():
    return factories.requester(name="Régie Exemple")


@pytest.fixture
def home(agency, bureau):
    """Un logement géré par une régie ; M. Ancien l'a quitté, Mme Suivante est annoncée."""
    building = factories.building(managing_agency=agency)
    home = factories.location(building, floor="3", designation="31")
    today = timezone.localdate()
    for name, phone, days in (
        ("M. Ancien Modèle", "078 000 91 01", -400),
        ("Mme Actuelle Modèle", "078 000 91 02", -30),
        ("Mme Suivante Modèle", "078 000 91 03", 60),
    ):
        services.record_occupant(
            location=home,
            person=factories.person(name=name, phone=phone),
            start_date=today + timedelta(days=days),
            actor=bureau,
        )
    return home


def _page(client, url) -> str:
    response = client.get(url)
    assert response.status_code == 200
    return response.content.decode()


def _choose(client, kind, **params) -> str:
    return _page(client, reverse("directory:choose", args=[kind], query=params))


def _block(page: str, identifier: str) -> str:
    """Un sélecteur ou une ligne proposée, comme on le lit."""
    page = as_read(page)
    start = page.index(f'id="{identifier}"')
    ends = [page.find(mark, start + 1) for mark in ('id="picker-', "</fieldset>", 'id="own-')]
    end = min((place for place in ends if place > 0), default=len(page))
    text = re.sub(r"<[^>]+>", " ", page[page.index(">", start) + 1 : end])
    return re.sub(r" ,", ",", " ".join(html.unescape(text).split("<")[0].split()))


def _agency(page: str) -> str:
    found = re.search(r'<div id="building-agency"[^>]*>(.*?)</div>', as_read(page), re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", found[1])).split())


def _value(page: str, name: str) -> str:
    return re.search(rf'name="{name}" value="([^"]*)"', page)[1]


# Le lieu et son occupant ------------------------------------------------------------------------


def test_from_a_lodging_the_occupant_of_the_day_is_the_contact(office, home):
    page = _page(office, history.new_link(location=home))
    assert _value(page, "location_id") == str(home.pk)
    assert _value(page, "building_id") == str(home.building_id)
    contact = _block(page, "picker-contact")
    assert contact.startswith("Mme Actuelle Modèle · 078 000 91 02")
    # Le même résultat que par l'adresse, jusqu'au bouton « Changer ».
    chosen = _block(_choose(office, "lieux", id=home.pk), "picker-contact")
    assert "Changer" in chosen and contact.startswith(chosen)
    assert re.search(r'name="contact_role" value="occupant"[^>]* checked', page)


def test_from_an_empty_lodging_nobody_is_written(office):
    page = _page(office, history.new_link(location=factories.location()))
    assert _value(page, "contact_id") == ""


def test_from_a_building_its_places_name_who_lives_there(office, home):
    page = _page(office, history.new_link(building=home.building))
    assert _value(page, "building_id") == str(home.building_id)
    assert (_value(page, "location_id"), _value(page, "contact_id")) == ("", "")
    assert "Mme Actuelle Modèle" in page and "M. Ancien Modèle" not in page


# La régie de l'immeuble -------------------------------------------------------------------------


def test_the_agency_of_the_building_is_proposed_under_an_empty_requester(office, home, agency):
    for link in (history.new_link(location=home), history.new_link(building=home.building)):
        page = _page(office, link)
        assert _agency(page) == LINE
        assert _value(page, "requester_id") == ""  # proposée, jamais choisie d'office
    assert f"/suggestions/demandeurs/choix/?prefixe=requester&amp;id={agency.pk}" in page


def test_choosing_it_fills_the_requester_and_takes_the_line_away(office, home, agency):
    page = _choose(
        office,
        "demandeurs",
        prefixe="requester",
        id=agency.pk,
        adresse="1",
        building_id=home.building_id,
    )
    assert _value(page, "requester_id") == str(agency.pk)
    assert 'id="building-agency" class="suggestions" hx-swap-oob="innerHTML"' in page
    assert _agency(page) == ""


def test_it_follows_the_building_and_the_requester(office, home, agency):
    place = home.building_id
    # L'immeuble choisi par l'adresse, « Demandeur » vide, puis écrit, puis choisi.
    asked = {"id": place, "adresse": "1"}
    assert _agency(_choose(office, "immeubles", **asked)) == LINE
    assert _agency(_choose(office, "immeubles", requester_name=" ", **asked)) == LINE
    assert _agency(_choose(office, "immeubles", requester_name="Mme Essai", **asked)) == ""
    assert _agency(_choose(office, "immeubles", requester_id=agency.pk, **asked)) == ""
    # « Changer » d'immeuble l'enlève, « Changer » de demandeur la ramène.
    assert _agency(_choose(office, "immeubles", adresse="1", building_id=place)) == ""
    changed = {"prefixe": "requester", "adresse": "1", "building_id": place}
    assert _agency(_choose(office, "demandeurs", **changed)) == LINE


def test_a_building_without_an_agency_proposes_nobody(office):
    building = factories.building()
    assert _agency(_page(office, history.new_link(building=building))) == ""
    assert _agency(_choose(office, "immeubles", id=building.pk, adresse="1")) == ""


def test_a_page_that_does_not_show_it_never_receives_it(office, home):
    """« Nouvel entretien » a les mêmes sélecteurs, pas cette ligne."""
    assert "building-agency" not in _choose(office, "immeubles", id=home.building_id)
    invoice = _choose(office, "demandeurs", prefixe="invoice", adresse="1")
    assert "building-agency" not in invoice


def test_a_refused_page_without_a_requester_proposes_it_again(office, home):
    data = {"building_id": home.building_id, "location_id": home.pk, "description": "Fuite."}
    page = office.post(URL, data).content.decode()
    assert "Indiquez le nom" in page or 'id="id_requester_name_error"' in page
    assert _agency(page) == LINE
    page = office.post(URL, data | {"requester_name": "Mme Essai"}).content.decode()
    assert _agency(page) == ""


def test_the_name_of_the_agency_is_escaped(office):
    agency = factories.requester(name="Régie <b>Exemple</b>")
    building = factories.building(managing_agency=agency)
    page = _page(office, history.new_link(building=building))
    assert "Régie &lt;b&gt;Exemple&lt;/b&gt;, régie de cet immeuble" in page


def test_a_worker_never_opens_it(login_client, technicien, home):
    assert login_client(technicien).get(history.new_link(location=home)).status_code == 403


def test_the_day_is_the_swiss_one(office, home, monkeypatch):
    """Le jour de l'entrée annoncée, le contact proposé change de lui-même (D-777)."""
    monkeypatch.setattr(timezone, "localdate", lambda *a, **k: date.today() + timedelta(days=61))
    page = _page(office, history.new_link(location=home))
    assert _block(page, "picker-contact").startswith("Mme Suivante Modèle · 078 000 91 03")
