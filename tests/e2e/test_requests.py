"""Saisie d'une demande et répertoire dans un vrai navigateur (US2, CA-1, CA-9, FR-051).

Même serveur et mêmes comptes fictifs que tests/e2e/test_access.py. Chaque passage invente
ses propres noms et adresses : les deux formats d'écran partagent la même base.
"""

import os
import re
import secrets
import string

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
NUMBER = re.compile(r"/interventions/(\d{4}-\d{4,})/$")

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


def _choose(page: Page, box: str, name: str) -> None:
    """Clique sur une proposition affichée pendant la frappe."""
    page.locator(f"#suggest-{box}").get_by_role("button", name=re.compile(re.escape(name))).click()


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_phone_request_then_same_place_by_suggestions(page: Page, screen: str):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    requester, street, occupant = f"Régie Essai {token}", f"Rue {token}", f"Camille {token}"

    # Première demande : tout est inconnu, tout se saisit sur un seul écran (CA-1).
    _login(page, "bureau.demo")
    page.get_by_role("link", name="Nouvelle demande").first.click()
    create_url = page.url
    expect(page.get_by_role("heading", name="Nouvelle demande")).to_be_visible()
    _accessible(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(requester)
    expect(page.locator("#suggest-requester")).to_contain_text("il sera ajouté au répertoire")
    page.locator("#id_requester_kind").select_option("regie")
    page.locator("#id_requester_phone").fill("000 000 00 00")
    page.get_by_label(_label("Rue")).fill(street)
    page.get_by_label(_label("N°")).fill("5")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("2e")
    page.get_by_label(re.compile("^N° ou désignation du logement")).fill("App. 21")
    page.locator("#id_contact_name").fill(occupant)
    page.locator("#id_contact_phone").fill("000 111 11 11")
    page.get_by_label(_label("Description de la demande")).fill("Fuite d'essai sous l'évier.")
    page.get_by_label("Urgente").check()
    assert page.url == create_url  # aucun autre écran pendant la saisie
    assert _no_horizontal_scroll(page)
    page.get_by_role("button", name="Enregistrer la demande").click()

    expect(page).to_have_url(NUMBER)
    first = NUMBER.search(page.url).group(1)
    expect(page.get_by_text(f"Demande {first} enregistrée.")).to_be_visible()
    expect(page.locator(".badge.urgent")).to_be_visible()
    _accessible(page)

    # Seconde demande au même logement : tout se choisit dans les propositions (US2-2).
    page.get_by_role("link", name="Nouvelle demande").first.click()
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"essai {token[:4]}")
    _choose(page, "requester", requester)
    expect(page.locator("#picker-requester")).to_contain_text(requester)
    page.get_by_label(_label("Rue")).fill(f"rue {token[:5]}")
    _choose(page, "building", street)
    expect(page.locator("#picker-building")).to_contain_text(f"{street} 5, 1000 Exempleville")
    _choose(page, "location", "Logement App. 21, étage 2e")
    # Logement choisi : son occupant est proposé comme contact.
    expect(page.locator("#picker-contact")).to_contain_text(occupant)
    page.get_by_label(_label("Description de la demande")).fill("Robinet d'essai qui goutte.")
    assert _no_horizontal_scroll(page)
    _accessible(page)
    page.get_by_role("button", name="Enregistrer la demande").click()
    expect(page).to_have_url(NUMBER)
    second = NUMBER.search(page.url).group(1)
    assert second != first

    # Historique du logement : les deux demandes, la plus récente d'abord, et l'occupant.
    page.get_by_role("link", name="Logement App. 21, étage 2e").click()
    history = page.locator("section.history")
    expect(history).to_contain_text(first)
    expect(history).to_contain_text(second)
    assert history.inner_text().index(second) < history.inner_text().index(first)
    expect(page.get_by_role("link", name=occupant)).to_be_visible()
    assert _no_horizontal_scroll(page)
    _accessible(page)

    # Liste « Demandes » : la demande urgente porte son badge.
    page.get_by_role("link", name="Demandes", exact=True).first.click()
    row = page.get_by_role("row").filter(has_text=first)
    expect(row.locator(".badge.urgent")).to_have_text("Urgent")
    assert _no_horizontal_scroll(page)
    _accessible(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_technician_sees_neither_requests_nor_directory(page: Page, screen: str):
    _login(page, "technicien.demo")
    expect(page.get_by_role("link", name="Nouvelle demande")).to_have_count(0)
    for path in ("/interventions/", "/interventions/nouvelle/", "/repertoire/"):
        response = page.goto(f"{BASE_URL}{path}")
        assert response is not None and response.status == 403, path
