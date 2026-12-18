"""Enveloppe au téléphone et au bureau (look « Noir Premium », D-081 à D-083).

Même serveur et mêmes comptes fictifs que tests/e2e/test_access.py : tiroir du menu, onglets,
recherche de la barre du haut, menu du compte et page « Profil ».
"""

import os
import re

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, menu

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"

VIEWPORTS = [
    pytest.param(
        "telephone",
        marks=pytest.mark.browser_context_args(viewport={"width": 390, "height": 844}),
    ),
    pytest.param(
        "bureau",
        marks=pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800}),
    ),
]

pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _label(text: str) -> re.Pattern:
    """Libellé exact ; Django ajoute « : » en français."""
    return re.compile(rf"^{re.escape(text)}\s*:?$")


def _login(page: Page, username: str) -> None:
    page.goto(f"{BASE_URL}/connexion/")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(DEMO_PASSWORD)
    page.get_by_role("button", name="Se connecter").click()
    expect(page.get_by_role("heading", name=re.compile("^Bonjour"))).to_be_visible()


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core sur l'écran affiché (research.md R11)."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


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
        expect(menu(page).get_by_role("link", name="À planifier")).to_be_visible()
        page.keyboard.press("Escape")
        expect(nav).to_be_hidden()
    else:
        # Menu toujours affiché ; la recherche cherche dans tous les états, dans le « Suivi ».
        expect(nav).to_be_visible()
        expect(page.get_by_role("button", name="Menu", exact=True)).to_be_hidden()
        expect(page.locator(".tabbar")).to_be_hidden()
        page.get_by_label("Rechercher une intervention").fill("2026")
        page.keyboard.press("Enter")
        expect(page).to_have_url(re.compile(r"/suivi/\?etat=toutes&q=2026$"))
        expect(page.get_by_role("heading", name="Suivi des interventions")).to_be_visible()
        expect(page.get_by_label(_label("État"))).to_have_value("toutes")

    # Menu du compte : Échap le ferme et rend le focus à son bouton ; un clic à côté le ferme.
    chip = page.locator(".account-chip")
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
    expect(links).to_have_count(2)
    expect(links.nth(0)).to_have_text("Accueil")
    expect(links.nth(1)).to_have_text("Mon planning")
    expect(page.locator(".top-search")).to_have_count(0)
    expect(page.locator(".new-request")).to_have_count(0)
    if screen == "telephone":
        page.keyboard.press("Escape")
        tabs = page.locator(".tabbar").get_by_role("link")
        expect(tabs).to_have_text(["Accueil", "Planning", "Profil"])
        tabs.nth(1).click()
        expect(page.get_by_role("heading", name="Mon planning")).to_be_visible()
        expect(tabs.nth(1)).to_have_attribute("aria-current", "page")
    assert _no_horizontal_scroll(page)
    _accessible(page)
    logout(page)
