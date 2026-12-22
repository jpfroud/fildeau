"""Grand écran : l'application grandit avec lui (D-726).

La taille de base va, en continu, de 100 % (1440 px de large ou 720 px de haut) à 120 %
(1920 × 950), jamais plus ; le plus petit des deux gagne, pour que le menu tienne toujours en
entier. Rien ne change sur un écran plus petit ni sur le papier.

Tailles lues dans le navigateur. Même serveur et mêmes comptes fictifs que
tests/e2e/test_access.py.
"""

import pytest
from playwright.sync_api import Page

from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, REQUIRED, _login

pytestmark = pytest.mark.e2e

# Écran, puis taille de base attendue, en pixels (16 : la taille ordinaire du navigateur).
SIZES = [
    (1024, 768, 16),
    (1280, 720, 16),
    (1440, 900, 16),
    (1920, 720, 16),
    (1680, 1050, 17.6),
    (1920, 950, 19.2),
    (2560, 1300, 19.2),
]
FULL_HD = {"width": 1920, "height": 950}  # 1920 × 1080, moins le haut du navigateur
PAGES = [
    "/",
    "/bons/",
    "/a-planifier/",
    "/suivi/",
    "/a-facturer/",
    "/interventions/nouvelle/",
    "/chantiers/",
    "/planning/",
    "/planning/mois/",
    "/planning/jour/",
    "/planning/absences/",
    "/employes/",
    "/documents/",
    "/depot/",
    "/geolocalisation/",
    "/discussions/",
    "/tableaux/",
    "/reglages/",
]

MEASURE = """() => {
  const page = document.documentElement;
  const menu = document.querySelector('.site-header');
  return {
    base: parseFloat(getComputedStyle(page).fontSize),
    menu: menu.scrollHeight - menu.clientHeight,
    sideways: page.scrollWidth - page.clientWidth,
  };
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def test_the_page_grows_with_a_large_screen_and_the_menu_still_fits(page: Page):
    _login(page, "direction.demo")  # le menu le plus long
    page.goto(f"{BASE_URL}/")
    for width, height, base in SIZES:
        page.set_viewport_size({"width": width, "height": height})
        found = page.evaluate(MEASURE)
        where = f"{width} × {height} : {found}"
        assert found["base"] == pytest.approx(base, abs=0.01), where
        assert found["menu"] <= 0, f"le menu défile — {where}"
    page.emulate_media(media="print")
    assert page.evaluate(MEASURE)["base"] == 16, "le papier garde sa taille"


def test_no_page_scrolls_sideways_on_a_large_screen(page: Page):
    _login(page, "direction.demo")
    page.set_viewport_size(FULL_HD)
    for path in PAGES:
        response = page.goto(f"{BASE_URL}{path}")
        assert response is not None and response.ok, path
        found = page.evaluate(MEASURE)
        assert found["base"] == pytest.approx(19.2, abs=0.01), f"{path} : {found}"
        assert found["menu"] <= 0, f"{path} : le menu défile — {found}"
        assert found["sideways"] <= 0, f"{path} défile de côté — {found}"
