"""Enveloppe au téléphone et au bureau (look « Noir Premium », D-081 à D-083).

Même serveur et mêmes comptes fictifs que tests/e2e/test_access.py : tiroir du menu, onglets,
recherche de la barre du haut, menu du compte et page « Profil ».
"""

import os
import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import chat_link, logout, menu
from tests.e2e.test_planning import (
    BASE_URL,
    DEMO_PASSWORD,
    VIEWPORTS,
    _accessible,
    _login,
    _no_horizontal_scroll,
)

pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_menu_search_and_account(page: Page, screen: str):
    _login(page, "bureau.demo")
    nav = page.locator("#site-nav")
    if screen == "telephone":
        # Tiroir : fermé au départ ; ouvert par ☰, fermé par la croix, par Échap.
        expect(nav).to_be_hidden()
        expect(page.locator(".tabbar")).to_be_visible()
        expect(page.locator(".top-search")).to_be_hidden()
        page.get_by_role("button", name="Menu", exact=True).click()
        expect(nav).to_be_visible()
        _accessible(page)
        page.get_by_role("button", name="Fermer le menu").click()
        expect(nav).to_be_hidden()
        expect(menu(page).get_by_role("link", name="Bons régie / Demandes")).to_be_visible()
        page.keyboard.press("Escape")
        expect(nav).to_be_hidden()
    else:
        # Menu toujours affiché ; le champ de l'en-tête ouvre la recherche globale (lot F8).
        expect(nav).to_be_visible()
        expect(page.get_by_role("button", name="Menu", exact=True)).to_be_hidden()
        expect(page.locator(".tabbar")).to_be_hidden()
        page.get_by_label("Rechercher dans Fildeau").fill("2026")
        page.keyboard.press("Enter")
        expect(page).to_have_url(re.compile(r"/recherche/\?q=2026$"))
        expect(page.get_by_role("heading", name="Recherche", exact=True)).to_be_visible()

    chip = page.locator(".account-chip")
    if screen == "telephone":
        # En-tête des maquettes s1-08 et s1-09 : la cloche seule ; le compte est sous l'onglet
        # « Profil » (D-145).
        expect(chip).to_be_hidden()
        expect(page.locator(".bell")).to_be_visible()
        page.locator(".tabbar").get_by_role("link", name="Profil", exact=True).click()
    else:
        # Menu du compte : Échap le ferme et rend le focus à son bouton ; un clic à côté le ferme.
        panel = page.locator(".account-panel")
        chip.click()
        expect(panel).to_be_visible()
        _accessible(page)
        page.keyboard.press("Escape")
        expect(panel).to_be_hidden()
        expect(chip).to_be_focused()
        chip.click()
        page.locator("main").click(position={"x": 4, "y": 4})  # à gauche, hors du menu ouvert
        expect(panel).to_be_hidden()
        chip.click()
        panel.get_by_role("link", name="Profil", exact=True).click()
    expect(page.get_by_role("heading", name="Profil", exact=True)).to_be_visible()
    expect(page.locator("main")).to_contain_text("Changer mon mot de passe")
    assert _no_horizontal_scroll(page)
    _accessible(page)
    logout(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_technician_menu_and_tabs(page: Page, screen: str):
    _login(page, "technicien.demo")
    links = menu(page).get_by_role("link")
    expect(links).to_have_text(
        [
            "Accueil",
            "Planning",
            "Chantiers",
            "Documents",
            "Dépôt",
            chat_link("Groupes de discussion"),
        ]
    )
    expect(page.locator(".top-search")).to_have_count(0)
    expect(page.locator(".new-request")).to_have_count(0)
    if screen == "telephone":
        page.keyboard.press("Escape")
        tabs = page.locator(".tabbar").get_by_role("link")
        expect(tabs).to_have_text(["Accueil", "Planning", "Chantiers", "Profil"])
        tabs.nth(1).click()
        expect(page.get_by_role("heading", name="Mon planning")).to_be_visible()
        expect(tabs.nth(1)).to_have_attribute("aria-current", "page")
    assert _no_horizontal_scroll(page)
    _accessible(page)
    logout(page)
