"""Recherche globale au bureau et au téléphone (lot F8, spec 016, T016 ; FR-016 à FR-021).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py : chaque passage invente
sa propre demande avec un mot tiré au hasard, puis la retrouve par le champ de l'en-tête au
bureau, par la loupe au téléphone ; « Voir tout » mène au suivi filtré. Le technicien n'a ni
champ ni loupe, et la page lui est refusée. Le pire cas (un mot de 30 lettres larges) a son
propre parcours, à 320 px.
"""

import os
import re
import secrets
import string

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout
from tests.e2e.test_planning import (
    BASE_URL,
    DEMO_PASSWORD,
    VIEWPORTS,
    _accessible,
    _login,
    _new_request,
    _no_horizontal_scroll,
)

pytestmark = pytest.mark.e2e

FIELD = "Rechercher dans Fildeau"
NARROW = {"width": 320, "height": 700}
# Pire cas des mots longs (comme tests/e2e/test_worksites.py) : un seul mot de 30 lettres, sans
# coupure possible, la plus large des majuscules puis la plus large des minuscules.
WIDE = "W" + "m" * 29


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(10))


def _group(page: Page, title: str):
    heading = page.get_by_role("heading", name=re.compile(rf"^{re.escape(title)} \d+ résultats?$"))
    return page.locator("section.search-group").filter(has=heading)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_find_a_new_request_then_see_all(page: Page, screen: str):
    token = _token()
    _login(page, "bureau.demo")
    number = _new_request(page, token)
    if screen == "telephone":
        # Pas de champ dans l'en-tête du téléphone : la loupe, à côté de la cloche (FR-016).
        expect(page.locator(".top-search")).to_be_hidden()
        loupe = page.locator(".topbar").get_by_role("link", name="Rechercher", exact=True)
        box = loupe.bounding_box()
        assert box and box["width"] >= 44 and box["height"] >= 44  # FR-051
        loupe.click()
        expect(page).to_have_url(re.compile(r"/recherche/$"))
        page.get_by_label(FIELD).fill(token)
        # « Rechercher » à côté du champ, sur la même ligne (B-F20, liste t1 n° 16).
        button = page.get_by_role("button", name="Rechercher", exact=True)
        field, push = page.get_by_label(FIELD).bounding_box(), button.bounding_box()
        assert push["height"] >= 44 and abs(field["y"] - push["y"]) < 2, (field, push)
        button.click()
    else:
        # Pas de recherche générale sur une page qui a son bouton « ‹ » (D-143, D-365) : celle
        # de l'accueil.
        page.goto(f"{BASE_URL}/")
        page.locator(".top-search").get_by_label(FIELD).fill(token)
        page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile(rf"/recherche/\?q={token}$"))
    expect(page.get_by_role("heading", name="Recherche", exact=True)).to_be_visible()
    # La demande, son demandeur et son immeuble, chacun dans son groupe, dans l'ordre fixe.
    interventions = _group(page, "Interventions")
    card = interventions.get_by_role("link", name=re.compile(rf"^Robinet {token} qui fuit"))
    expect(card).to_have_attribute("href", f"/interventions/{number}/")
    expect(interventions).to_contain_text(number)
    expect(_group(page, "Immeubles")).to_contain_text(f"Rue {token} 7")
    expect(_group(page, "Clients et régies")).to_contain_text(f"Régie Planning {token}")
    titles = page.locator(".search-group-name").all_inner_texts()
    assert (
        titles.index("Interventions")
        < titles.index("Immeubles")
        < titles.index("Clients et régies")
    )
    assert _no_horizontal_scroll(page)
    _accessible(page)
    # « Voir tout » : le suivi dans tous les états, filtré par le même texte.
    interventions.get_by_role("link", name="Voir tout : interventions").click()
    expect(page).to_have_url(re.compile(rf"/suivi/\?etat=toutes&q={token}$"))
    expect(page.locator(f'main a[href="/interventions/{number}/"]:visible').first).to_be_visible()
    logout(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_technician_has_no_search(page: Page, screen: str):
    _login(page, "technicien.demo")
    expect(page.locator(".top-search")).to_have_count(0)
    expect(page.locator(".search-link")).to_have_count(0)
    response = page.goto(f"{BASE_URL}/recherche/?q=2026")
    assert response is not None and response.status == 403
    page.goto(f"{BASE_URL}/")
    logout(page)


@pytest.mark.browser_context_args(viewport=NARROW)
def test_long_words_never_scroll_sideways(page: Page):
    """Pire cas : un mot de 30 lettres larges dans la demande, son demandeur et sa rue, cherché
    à 320 px ; puis le même mot sans résultat, que le message répète."""
    _login(page, "bureau.demo")
    number = _new_request(page, WIDE)
    page.goto(f"{BASE_URL}/recherche/?q={WIDE}")
    expect(_group(page, "Interventions")).to_contain_text(number)
    expect(_group(page, "Clients et régies")).to_contain_text(f"Régie Planning {WIDE}")
    assert _no_horizontal_scroll(page)
    page.goto(f"{BASE_URL}/recherche/?q={WIDE}x")
    expect(page.get_by_role("status")).to_contain_text(f"Aucun résultat pour « {WIDE}x »")
    assert _no_horizontal_scroll(page)
    logout(page)
