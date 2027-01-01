"""bexio de bout en bout (lot F13, spec 022, T023, T049), contre le faux bexio du dépôt.

Une seconde application, reliée au faux (tests/bexio_fake.py servi en HTTP), tourne à côté de
celle des autres parcours, qui reste sans bexio (ci.yml, job e2e : E2E_BEXIO_URL et
E2E_BEXIO_FAKE_URL). Même base et mêmes comptes fictifs.

- La Direction relie le compte : la page d'autorisation du faux s'ouvre sans aucun refus de la
  politique de contenu, puis l'onglet dit « Relié » ; elle choisit l'article de main-d'œuvre.
- Le bureau relie le destinataire d'une intervention terminée à un contact bexio, prépare le
  brouillon et lit son numéro dans « À facturer ».
- Chaque écran passe axe-core au bureau (1280 × 800) et au téléphone (375 × 812) ; aucun
  défilement de côté à 320 px, avec un contact au nom de 30 lettres (pire cas fixe).
- Pour finir, la Direction déconnecte : rien ne reste relié pour un autre passage.
"""

import os
import re
from urllib.parse import quote

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_worksites import (
    DEMO_PASSWORD,
    NARROW,
    WIDE,
    _accessible,
    _label,
    _no_horizontal_scroll,
    _sideways,
)

pytestmark = pytest.mark.e2e
BEXIO_URL = os.environ.get("E2E_BEXIO_URL", "").rstrip("/")
FAKE_URL = os.environ.get("E2E_BEXIO_FAKE_URL", "").rstrip("/")
DESK = {"width": 1280, "height": 800}
PHONE = {"width": 375, "height": 812}
TAB = "/reglages/bexio/"
REFUSED = ("Content Security Policy", "Refused to")


@pytest.fixture(autouse=True)
def _bexio_servers():
    """Les deux serveurs viennent de la CI (ci.yml) ou du kit ; sans eux, le parcours est sauté
    sur un poste, jamais en CI."""
    if BEXIO_URL and FAKE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BEXIO_URL, E2E_BEXIO_FAKE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires."
    if os.environ.get("CI") == "true":
        pytest.fail(message)
    pytest.skip(message)


def _login(page: Page, username: str) -> None:
    page.context.clear_cookies()
    page.goto(f"{BEXIO_URL}/connexion/")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(DEMO_PASSWORD)
    page.get_by_role("button", name="Se connecter").click()
    home = page.get_by_role("heading", name=re.compile("^(Bonjour|Tableau de bord)"))
    expect(home).to_be_visible()


def _screen(page: Page, path: str = "") -> None:
    """L'écran au bureau puis au téléphone : axe-core sans violation grave, rien qui dépasse ;
    puis à 320 px, rien qui dépasse."""
    if path:
        page.goto(f"{BEXIO_URL}{path}")
    expect(page.locator("main")).to_be_visible()
    for size in (DESK, PHONE):
        page.set_viewport_size(size)
        assert _no_horizontal_scroll(page), (page.url, size, _sideways(page))
        _accessible(page)
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page), (page.url, NARROW, _sideways(page))
    page.set_viewport_size(DESK)


def _disconnect(page: Page) -> None:
    page.goto(f"{BEXIO_URL}{TAB}")
    if page.get_by_text("Relié à", exact=False).count():
        page.get_by_text("Déconnecter…").click()
        page.get_by_role("button", name="Confirmer la déconnexion").click()
    expect(page.get_by_role("button", name="Relier bexio")).to_be_visible()


def _link_account(page: Page) -> list[str]:
    """La Direction relie le compte fictif ; rend les refus de la politique de contenu vus."""
    refusals: list[str] = []
    page.on(
        "console",
        lambda message: (
            refusals.append(message.text) if any(word in message.text for word in REFUSED) else None
        ),
    )
    _login(page, "direction.demo")
    _disconnect(page)
    page.get_by_role("button", name="Relier bexio").click()
    expect(page).to_have_url(re.compile(rf"^{re.escape(FAKE_URL)}/realms/bexio/"))
    page.get_by_role("link", name="Autoriser").click()
    expect(page.get_by_text("Relié à Exemple Sanitaire SA")).to_be_visible()
    # Constat R57-12 : la liste suit la frappe, sans la touche Entrée ; sans résultat, elle le dit.
    search = page.get_by_label("Chercher un article de bexio")
    search.press_sequentially("introuvable", delay=20)
    expect(page.get_by_text("Aucun article bexio ne correspond à « introuvable »")).to_be_visible()
    search.fill("Main")
    page.get_by_label(re.compile("MO-01")).check()
    with page.expect_navigation():  # « MO-01 » se lit déjà dans la liste, avant l'envoi (D-662)
        page.get_by_role("button", name="Choisir cet article").click()
    expect(page.locator(".bx-article").get_by_text("MO-01", exact=False).first).to_be_visible()
    return refusals


@pytest.mark.browser_context_args(viewport=DESK)
def test_the_direction_links_bexio_without_any_policy_refusal(page: Page):
    refusals = _link_account(page)
    assert refusals == []
    _screen(page, TAB)
    _disconnect(page)
    expect(page.get_by_text("Relié à", exact=False)).to_have_count(0)


def _cancelled_after_invoice(page: Page, number: str) -> None:
    """Facture émise puis annulée dans bexio : à vérifier, jusqu'à « C'est vu » (D-888)."""
    invoices = page.request.get(f"{FAKE_URL}/_kit/invoices").json()
    invoice = next(one["id"] for one in invoices if one["document_nr"] == number)
    for status in (9, 19):
        page.request.get(f"{FAKE_URL}/_kit/status?id={invoice}&value={status}")
        page.get_by_role("button", name="Relire bexio maintenant").click()
        expect(page.get_by_text("Relecture de bexio faite")).to_be_visible()
    problem = page.locator(".bx-problems li").filter(has_text=number)
    expect(problem).to_contain_text("Facture annulée dans bexio")
    _screen(page)
    if folder := os.environ.get("E2E_SHOTS"):
        for size in (DESK, NARROW):
            page.set_viewport_size(size)
            problem.scroll_into_view_if_needed()
            page.screenshot(path=f"{folder}/bexio-vu-{size['width']}.png")
        page.set_viewport_size(DESK)
    problem.get_by_role("button", name="C'est vu").click()
    expect(page.get_by_text("C'est noté")).to_be_visible()
    expect(problem).to_have_count(0)


@pytest.mark.browser_context_args(viewport=DESK)
def test_the_office_prepares_a_draft_and_reads_its_number(page: Page):
    _link_account(page)
    page.request.get(f"{FAKE_URL}/_kit/contact?name={quote(WIDE)}")
    _login(page, "bureau.demo")
    page.goto(f"{BEXIO_URL}/a-facturer/")
    _screen(page)
    page.get_by_role("link", name="Préparer dans bexio").first.click()
    expect(page.get_by_role("heading", name="Préparer la facture dans bexio")).to_be_visible()
    draft_page = page.url
    if page.get_by_role("heading", name="Contact à relier d'abord").count():
        page.get_by_role("link", name="Relier à un contact bexio").click()
        # Constat R21-6 : la liste suit la frappe ; « Chercher » reste, pour qui l'attend.
        search = page.get_by_label("Nom du contact dans bexio")
        search.fill(WIDE)
        expect(page.locator("#bx-found").get_by_text(WIDE).first).to_be_visible()
        _screen(page)
        search.fill("Camille")
        with page.expect_navigation():
            page.get_by_role("button", name="Chercher", exact=True).click()
        page.get_by_label(re.compile("Camille Exemple")).check()
        page.get_by_role("button", name="Relier à ce contact").click()
        # Constat R21-2 : la liaison finie, on revient à la facture à préparer.
        expect(page).to_have_url(draft_page)
        expect(page.get_by_role("button", name="Préparer dans bexio")).to_be_visible()
    _screen(page)
    page.get_by_role("button", name="Préparer dans bexio").click()
    done = page.get_by_text(re.compile(r"Brouillon n° RE-[0-9]+ préparé dans bexio"))
    expect(done).to_be_visible()
    drafted = re.search(r"RE-[0-9]+", done.inner_text()).group()
    expect(page.locator(".bx-draft").get_by_text(drafted, exact=False)).to_be_visible()
    _screen(page)
    _cancelled_after_invoice(page, drafted)
    page.goto(f"{BEXIO_URL}/chantiers/nouveau/")
    expect(page.get_by_role("heading", name="Devis acceptés dans bexio")).to_be_visible()
    _screen(page)
    _login(page, "direction.demo")
    _disconnect(page)
