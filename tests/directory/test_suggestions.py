"""Suggestions pendant la frappe et sélecteurs du répertoire (US2-2, FR-024, research.md R4)."""

import re
from datetime import date
from pathlib import Path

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


@pytest.fixture
def one_street():
    """Une rue, des numéros, et un NPA qui commence par 12 comme à Genève (constat R04-9)."""
    for number in ("1", "12", "12a", "16", "37", ""):
        factories.building(
            street="Rue de l'Exemple", number=number, postal_code="1205", city="Exempleville"
        )
    factories.building(
        street="Rue du 12 Septembre", number="8", postal_code="1212", city="Exempleville"
    )


def _numbers(page: str) -> list[str]:
    return sorted(re.findall(r"Rue (?:de l&#x27;Exemple|du 12 Septembre)( ?\w*), 12", page))


def test_the_typed_number_is_compared_to_the_house_number(office, one_street):
    """« 12 » gardait toute la rue : c'est aussi le début de 1205."""
    for street, number in (("Rue de l'Exemple", "12"), ("Rue de l'Exemple 12", "")):
        page = _suggest(office, "immeubles", street=street, number=number)
        assert _numbers(page) == [" 12", " 12a"], street
    page = _suggest(office, "immeubles", street="Rue de l'Exemple", number="1")
    assert _numbers(page) == [" 1", " 12", " 12a", " 16"]
    page = _suggest(office, "immeubles", street="Rue de l'Exemple", number="12 A")
    assert _numbers(page) == [" 12a"]
    # Un nombre qui fait partie du nom de la rue se trouve encore, comme un NPA entier.
    page = _suggest(office, "immeubles", street="Rue du 12", number="")
    assert "Rue du 12 Septembre 8, 1212 Exempleville" in page
    page = _suggest(office, "immeubles", street="exemple 16, 1205 Exempleville", number="")
    assert _numbers(page) == [" 16"]


def test_the_list_closes_on_a_complete_unknown_address(office, one_street):
    """L'adresse entière ne correspond à aucun immeuble : plus de liste, une phrase."""
    unknown = "Adresse inconnue : l&#x27;immeuble sera ajouté au répertoire."
    address = {"street": "Rue de l'Exemple", "number": "14"}
    page = _suggest(office, "immeubles", **address)
    assert unknown in page and "<li" not in page
    # La même rue et le même numéro dans une autre localité : le NPA tranche.
    address = {"street": "Rue de l'Exemple", "number": "16", "postal_code": "1212"}
    page = _suggest(office, "immeubles", **address)
    assert unknown in page and "<li" not in page
    # Un NPA commencé, ou le bon : l'immeuble reste proposé, sa localité écrite autrement ou non.
    for typed in ("12", "1205", "CH-1205"):
        page = _suggest(office, "immeubles", **address | {"postal_code": typed, "city": "Exemple"})
        assert _numbers(page) == [" 16"], typed


def test_the_street_the_number_and_the_postal_code_ask_for_the_list(office):
    page = office.get(reverse("interventions:create")).content.decode()
    picker = page.partition('id="picker-building"')[2].partition('id="picker-location"')[0]
    url = reverse("directory:suggest", args=["immeubles"])
    for name in ("street", "number", "postal_code"):
        field = re.search(rf'<input[^>]*name="{name}"[^>]*>', picker)[0]
        assert f'hx-get="{url}"' in field and 'hx-target="#suggest-building"' in field, name
        # Une seule demande à la fois pour l'adresse : la plus récente l'emporte.
        assert 'hx-sync="closest .picker:replace"' in field, name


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


@pytest.mark.parametrize("route", ["interventions:create", "worksites:create", "directory:index"])
def test_the_keyboard_of_the_lists_is_on_every_office_page(office, route):
    """Constat P43-3 : un seul script pour tous les champs à propositions (D-740)."""
    assert office.get(reverse(route)).content.decode().count("core/suggestions.js") == 1


def test_a_worker_has_no_list_and_no_script_for_it(login_client, technicien):
    page = login_client(technicien).get(reverse("field:planning")).content.decode()
    assert "core/field.js" in page and "core/suggestions.js" not in page


def test_every_field_with_suggestions_follows_the_same_shape():
    """Ce que lit ``core/suggestions.js`` : le champ vise une liste « suggestions », et chaque
    ligne est une « suggestion ». Un champ écrit autrement perdrait le clavier sans un mot."""
    pages = {path: path.read_text(encoding="utf-8") for path in Path("apps").rglob("*.html")}
    written = "\n".join(pages.values())
    # Les contacts sur place partagent un gabarit, qui reçoit leur préfixe (D-872).
    written = written.replace("{{ picker.prefix }}", "contact")
    fields = set(re.findall(r'<input[^>]*hx-target="#(suggest-[^"]+)"', written))
    assert {"suggest-building", "suggest-contact", "suggest-location"} <= fields
    for name in fields:
        assert f'id="{name}" class="suggestions" aria-live="polite"' in written, name
    for path, page in pages.items():
        for lines in re.findall(r'<ul class="suggestion-list">(.*?)</ul>', page, re.S):
            assert re.search(r'<(button|a)[^>]*class="suggestion[ "]', lines), path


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
