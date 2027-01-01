"""Accueil du téléphone (D-119 ; spec 007, US5 ; lot F1, T027).

Au téléphone (390×844), le bureau voit l'accueil du téléphone : ses chiffres, « Nouvelle
intervention », l'« Accès rapide » de ses rubriques et les dernières activités ; le technicien
voit le sien, sans aucun bloc du bureau. Sur un écran de 1280×800, le bureau garde le tableau
de bord de la maquette de référence (FR-043). Mêmes serveur et comptes fictifs que
tests/e2e/test_planning.py.
"""

import os
import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import chat_link
from tests.e2e.test_planning import _accessible, _login, _logout, _no_horizontal_scroll

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}

pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _checked(page: Page) -> None:
    assert _no_horizontal_scroll(page)
    _accessible(page)


def test_each_role_has_its_phone_home_and_the_office_keeps_its_dashboard(new_context):
    phone = new_context(viewport=PHONE).new_page()
    _login(phone, "bureau.demo")
    expect(phone.get_by_role("heading", name=re.compile("^Bonjour"))).to_be_visible()
    expect(phone.get_by_role("heading", name="Tableau de bord")).to_have_count(0)
    expect(phone.get_by_role("list", name="Chiffres du bureau")).to_be_visible()
    quick = phone.get_by_role("region", name="Accès rapide")
    expect(quick.get_by_role("link", name="Employés", exact=True)).to_be_visible()
    # R-138 (décision 10) : « Carte » sur la tuile ; « Géo-localisation » s'y coupait en deux.
    expect(quick.get_by_role("link", name="Carte", exact=True)).to_be_visible()
    activities = phone.get_by_role("region", name="Dernières activités")
    expect(activities).to_be_visible()
    # A-F15 (look-c n° 15) : chaque ligne qui s'ouvre a sa flèche, comme les autres rangées.
    first = activities.locator("a.activity").first
    expect(first).to_be_visible()
    arrow = first.evaluate("row => getComputedStyle(row).backgroundImage")
    assert "svg" in arrow, arrow
    _checked(phone)
    phone.get_by_role("link", name="Nouvelle intervention").click()
    expect(phone).to_have_url(re.compile(r"/interventions/nouvelle/$"))
    _logout(phone)

    # Le technicien : ses chiffres, ses interventions, ses rubriques ; rien du bureau (SC-005).
    _login(phone, "technicien.demo")
    expect(phone.get_by_role("list", name="Mes chiffres du jour")).to_be_visible()
    expect(phone.get_by_role("heading", name="Mes interventions du jour")).to_be_visible()
    quick = phone.get_by_role("region", name="Accès rapide")
    expect(quick.get_by_role("link")).to_have_text(
        ["Chantiers", "Mon planning", "Documents", "Dépôt", chat_link("Groupes")]
    )
    # Cinq tuiles, une seule rangée, leurs icônes à la même hauteur (R-104, D-409).
    assert len({round(tile.bounding_box()["y"]) for tile in quick.get_by_role("link").all()}) == 1
    expect(phone.get_by_role("link", name="Nouvelle intervention")).to_have_count(0)
    expect(phone.get_by_role("region", name="Dernières activités")).to_have_count(0)
    _checked(phone)
    _logout(phone)

    # Grand écran : le tableau de bord, sans les blocs de l'accueil du téléphone (FR-043).
    desk = new_context(viewport=DESKTOP).new_page()
    _login(desk, "bureau.demo")
    expect(desk.get_by_role("heading", name="Tableau de bord")).to_be_visible()
    expect(desk.locator(".summary")).to_be_visible()
    expect(desk.get_by_role("region", name="Accès rapide")).to_have_count(0)
    expect(desk.get_by_role("link", name="Nouvelle intervention")).to_have_count(0)
    _checked(desk)
    _logout(desk)
