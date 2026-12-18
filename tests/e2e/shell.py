"""Gestes communs sur l'enveloppe de l'application (look « Noir Premium », D-082, D-083).

Au téléphone, le menu est un tiroir à ouvrir ; partout, la déconnexion est dans le menu du
compte (l'avatar, en haut à droite). Le mode se lit à la largeur de l'écran, jamais à ce qui
est déjà affiché : juste après une navigation, la page peut ne pas être encore construite.
"""

import re

from playwright.sync_api import Locator, Page, expect

DRAWER_BELOW_PX = 1024  # 64rem : en dessous, menu en tiroir et onglets en bas (site.css)


def _phone(page: Page) -> bool:
    size = page.viewport_size
    return size is not None and size["width"] < DRAWER_BELOW_PX


def menu(page: Page) -> Locator:
    """Menu principal, ouvert au besoin (tiroir du téléphone)."""
    nav = page.locator("#site-nav")
    if _phone(page) and not nav.is_visible():
        page.locator(".menu-button").click()
    expect(nav).to_be_visible()
    return nav


def new_request(page: Page) -> None:
    """« Nouvelle demande » : barre du haut au bureau ; au téléphone, par l'onglet « Demandes »."""
    if _phone(page):
        page.locator(".tabbar").get_by_role("link", name="Demandes", exact=True).click()
        page.locator("main").get_by_role("link", name="Nouvelle demande").click()
    else:
        page.locator(".topbar .new-request").click()
    expect(page.get_by_role("heading", name="Nouvelle demande")).to_be_visible()


def logout(page: Page) -> None:
    page.locator(".account-chip").click()
    page.locator(".account-panel").get_by_role("button", name="Se déconnecter").click()
    expect(page).to_have_url(re.compile(r"/connexion/$"))
