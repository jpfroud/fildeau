"""Suggestions pendant la frappe et sélecteurs du répertoire (US2-2, FR-024, research.md R4)."""

import re
from datetime import date

import pytest
from django.urls import reverse

from apps.directory import services
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _suggest(client, kind, **params):
    response = client.get(reverse("directory:suggest", args=[kind]), params)
    assert response.status_code == 200
    return response.content.decode()


def _choose(client, kind, **params):
    response = client.get(reverse("directory:choose", args=[kind]), params)
    assert response.status_code == 200
    return response.content.decode()


def test_requesters_are_proposed_from_the_first_letters(office):
    factories.requester(name="Régie du Léman Fictive SA")
    factories.requester(name="Gérance Autre", kind="regie")

    for typed in ("lem", "LÉMAN", "fictive leman"):
        page = _suggest(office, "demandeurs", prefixe="requester", requester_name=typed)
        assert "Régie du Léman Fictive SA" in page, typed
        assert "Gérance Autre" not in page, typed


def test_at_most_eight_suggestions(office):
    for index in range(10):
        factories.requester(name=f"Régie Essai {index}")
    page = _suggest(office, "demandeurs", prefixe="requester", requester_name="essai")
    assert page.count("<li") == 8


def test_nothing_is_proposed_before_two_letters(office):
    factories.requester(name="Régie Fictive SA")
    page = _suggest(office, "demandeurs", prefixe="requester", requester_name="r")
    assert "Régie Fictive SA" not in page


def test_invoice_recipient_uses_the_same_suggestions(office):
    factories.requester(name="Propriétaire Fictif", kind="proprietaire")
    page = _suggest(office, "demandeurs", prefixe="invoice", invoice_name="fictif")
    assert "Propriétaire Fictif" in page


def test_unknown_prefix_or_kind_is_refused(office):
    response = office.get(reverse("directory:suggest", args=["demandeurs"]), {"prefixe": "x"})
    assert response.status_code == 404
    assert office.get(reverse("directory:suggest", args=["inconnu"])).status_code == 404


def test_buildings_are_proposed_by_address_words(office):
    factories.building(street="Avenue des Essais", number="12", city="Exempleville")
    page = _suggest(office, "immeubles", street="av. essais", number="12")
    assert "Avenue des Essais 12" in page


def test_locations_of_the_chosen_building_only(office):
    building = factories.building()
    factories.location(building, floor="2", designation="Nord")
    factories.location(factories.building(), floor="2", designation="Sud")
    page = _suggest(office, "lieux", building_id=building.pk)
    assert "Nord" in page and "Sud" not in page


def test_choosing_a_requester_fills_the_picker(office):
    requester = factories.requester(name="Régie Fictive SA")
    page = _choose(office, "demandeurs", prefixe="requester", id=requester.pk)
    assert f'name="requester_id" value="{requester.pk}"' in page
    assert "Régie Fictive SA" in page
    assert "Changer" in page


def test_an_unknown_id_gives_an_empty_picker(office):
    page = _choose(office, "demandeurs", prefixe="requester", id=999999)
    assert re.search(r'name="requester_id" value=""', page)
    assert 'name="requester_name"' in page


def test_choosing_a_building_lists_its_locations_out_of_band(office):
    building = factories.building(street="Rue des Essais", number="5")
    factories.location(building, floor="3", designation="31")
    page = _choose(office, "immeubles", id=building.pk)
    assert f'name="building_id" value="{building.pk}"' in page
    assert 'id="picker-location" hx-swap-oob="true"' in page
    assert "31" in page


def test_choosing_a_logement_proposes_its_current_occupant_as_contact(office, bureau):
    logement = factories.location()
    occupant = factories.person(name="Camille Exemple")
    services.record_occupant(
        location=logement, person=occupant, start_date=date(2026, 1, 1), actor=bureau
    )

    page = _choose(office, "lieux", id=logement.pk)

    assert f'name="location_id" value="{logement.pk}"' in page
    assert 'id="picker-contact" hx-swap-oob="true"' in page
    assert f'name="contact_id" value="{occupant.pk}"' in page


def test_persons_suggested_for_a_place_list_its_occupants_first(office, bureau):
    logement = factories.location()
    factories.person(name="Camille Ailleurs")
    occupant = factories.person(name="Camille Exemple")
    services.record_occupant(
        location=logement, person=occupant, start_date=date(2026, 1, 1), actor=bureau
    )
    page = _suggest(office, "personnes", contact_name="camille", location_id=logement.pk)
    assert page.index("Camille Exemple") < page.index("Camille Ailleurs")


def test_pages_load_htmx_from_the_site_without_inline_script(office):
    page = office.get(reverse("interventions:create")).content.decode()
    scripts = re.findall(r"<script[^>]*>", page)
    assert scripts, "HTMX doit être chargé"
    # Seulement des fichiers servis par le site (HTMX, et core/field.js depuis L3).
    assert all('src="/static/' in tag for tag in scripts), scripts
    assert any('src="/static/django_htmx/htmx-2' in tag for tag in scripts), scripts
    assert '"allowEval":false' in page.replace(" ", "")
    assert "<style" not in page


def test_choosing_a_contact_fills_the_picker(office):
    person = factories.person(name="Contact Choisi")
    page = _choose(office, "personnes", id=person.pk)
    assert f'name="contact_id" value="{person.pk}"' in page
    assert "Contact Choisi" in page


# Identifiants qui ne sont pas des nombres ordinaires : exposant, chiffres hors ASCII, très
# long nombre. Ils sont ignorés, jamais une erreur serveur.
ODD_IDS = ["²", "٣", "1" * 30, "9" * 5000, "-1", " 1"]


@pytest.mark.parametrize("odd", ODD_IDS)
def test_odd_identifiers_are_ignored(office, odd):
    page = _choose(office, "immeubles", id=odd)
    assert 'name="building_id" value=""' in page
    _suggest(office, "lieux", building_id=odd, designation="A")
    _suggest(office, "personnes", location_id=odd, contact_name="Camille")
