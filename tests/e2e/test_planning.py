"""Planifier une demande, puis la retrouver chez l'intervenant (US3, CA-3, FR-051, T125).

Même serveur et mêmes comptes fictifs que tests/e2e/test_access.py ; ``seed_demo`` crée deux
techniciens. Chaque passage invente sa propre demande : les deux formats d'écran partagent la
même base.
"""

import os
import re
import secrets
import string
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests import files
from tests.e2e.shell import logout, new_request, section_tab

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
    home = page.get_by_role("heading", name=re.compile("^(Bonjour|Tableau de bord)"))
    expect(home).to_be_visible()


def _logout(page: Page) -> None:
    logout(page)


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core sur l'écran affiché (research.md R11)."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


def _today() -> str:
    """Jour du serveur (Europe/Zurich) : l'accueil de l'intervenant montre sa semaine."""
    return datetime.now(ZoneInfo("Europe/Zurich")).date().isoformat()


def _new_request(page: Page, token: str, *attachments) -> str:
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Planning {token}")
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"Rue {token}")
    page.get_by_label(_label("N°")).fill("7")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("1er")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill("App. 12")
    page.get_by_label(_label("Description de la demande")).fill(f"Robinet {token} qui fuit.")
    for label, path in attachments:
        page.get_by_label(_label(label)).set_input_files(path)
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    return NUMBER.search(page.url).group(1)


PLAN_LINK = re.compile(r"^(Planifier|Changer le rendez-vous)$")


def _plan(page: Page, number: str, *, slot: str, check=(), uncheck=(), day=None, last=None) -> None:
    page.goto(f"{BASE_URL}/interventions/{number}/")
    # « Changer le rendez-vous » quand elle en a déjà un (relecture de l'iPhone, R-133).
    page.get_by_role("link", name=PLAN_LINK).click()
    expect(page.get_by_role("heading", name=f"Planifier l'intervention {number}")).to_be_visible()
    if day:
        page.get_by_label(_label("Premier jour")).fill(day)
    if last:
        page.get_by_label(_label("Dernier jour")).fill(last)
    page.get_by_label(slot, exact=True).check()
    for name in check:
        page.get_by_label(name, exact=True).check()
    for name in uncheck:
        page.get_by_label(name, exact=True).uncheck()
    assert _no_horizontal_scroll(page)
    page.get_by_role("button", name="Enregistrer le rendez-vous").click()
    expect(page).to_have_url(re.compile(rf"/interventions/{number}/$"))
    expect(page.get_by_text(f"Intervention {number} planifiée.")).to_be_visible()


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_plan_for_two_workers_then_open_it_on_the_field(page: Page, screen: str, tmp_path):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    work_order = tmp_path / f"bon-{token}.pdf"
    work_order.write_bytes(files.PDF)
    drawing = tmp_path / f"plan-{token}.png"
    drawing.write_bytes(files.image_bytes("PNG"))
    both = ("Démo Technicien", "Démo Technicien 2")

    # Le bureau voit son résumé ; la demande arrive avec un bon (masqué) et un plan (visible).
    _login(page, "bureau.demo")
    # Au téléphone, les chiffres de l'accueil du téléphone ; sur grand écran, ceux du tableau de
    # bord (D-119, FR-043).
    figures = page.get_by_role("list", name="Chiffres du bureau")
    expect(figures if screen == "telephone" else page.locator(".summary")).to_be_visible()
    assert _no_horizontal_scroll(page)
    _accessible(page)
    first = _new_request(page, token, ("Bon de travail", work_order), ("Autres documents", drawing))
    # Le plan est montré au technicien en un toucher ; le bon reste au bureau (D-020, D-643).
    shown = re.compile(rf"^Montrer au technicien\s: {re.escape(drawing.name)}$")
    page.get_by_role("button", name=shown).click()
    rows = page.locator("ul.attachments > li")
    expect(rows.filter(has_text=drawing.name)).to_contain_text("Visible par le technicien")
    section_tab(page, "Bons régie / Demandes", "À planifier")
    assert _no_horizontal_scroll(page)
    _accessible(page)

    # Planifiée aujourd'hui, le matin, sur les deux techniciens (CA-3) : elle quitte la liste.
    _plan(page, first, slot="Matin", check=both, day=_today())
    expect(page.locator(".details")).to_contain_text("le matin")
    _accessible(page)
    section_tab(page, "Bons régie / Demandes", "À planifier")
    expect(page.locator("main").get_by_role("link", name=first, exact=True)).to_have_count(0)

    # Un second rendez-vous qui chevauche : averti, mais l'affectation est gardée (US3-4).
    second = _new_request(page, f"{token}b")
    _plan(page, second, slot="Toute la journée", check=["Démo Technicien"], day=_today())
    expect(
        page.get_by_text(f"Attention : Démo Technicien a déjà l'intervention {first}")
    ).to_be_visible()
    expect(page.locator(".details")).to_contain_text("Démo Technicien")

    # « Planning » ouvre le mois (002, R9) ; l'onglet « Semaine » montre la première sur la ligne
    # de chacun des deux.
    page.get_by_role("link", name="Planning", exact=True).first.click()
    expect(page.locator("table.month")).to_be_visible()
    page.get_by_role("navigation", name="Vues du planning").get_by_role(
        "link", name="Semaine", exact=True
    ).click()
    # Toute la barre est le lien (D-130) : la rue, puis le numéro et le créneau. Au téléphone, la
    # semaine se lit jour par jour (R-135) : une seule ligne, avec le repère de chacun des deux.
    if screen == "telephone":
        item = page.locator(".plan-days").get_by_role("link", name=re.compile(re.escape(first)))
        expect(item).to_have_count(1)
        expect(item.locator(".day-person")).to_have_count(2)
    else:
        bars = page.locator(".planning").get_by_role("link", name=re.compile(re.escape(first)))
        expect(bars).to_have_count(2)
    assert _no_horizontal_scroll(page)
    _accessible(page)
    _logout(page)

    # Le second technicien la trouve dans « Mon planning », avec le plan mais sans le bon.
    _login(page, "technicien2.demo")
    expect(page.get_by_role("heading", name="Mes interventions du jour")).to_be_visible()
    page.get_by_role("link", name=re.compile(re.escape(first))).first.click()
    heading = re.compile(rf"^Dépannage, intervention {re.escape(first)}$")
    expect(page.get_by_role("heading", name=heading)).to_be_visible()
    detail_url = page.url
    expect(page.get_by_role("link", name=drawing.name)).to_be_visible()
    expect(page.get_by_text(work_order.name)).to_have_count(0)
    expect(page.get_by_text(f"Régie Planning {token}")).to_have_count(0)
    assert _no_horizontal_scroll(page)
    _accessible(page)
    _logout(page)

    # Le bureau la déplace à l'après-midi et retire le second technicien (US3-7).
    _login(page, "bureau.demo")
    _plan(page, first, slot="Après-midi", uncheck=["Démo Technicien 2"])
    _logout(page)

    # Le second technicien n'y a plus accès ; le premier voit le nouveau créneau.
    _login(page, "technicien2.demo")
    expect(page.get_by_role("link", name=re.compile(re.escape(first)))).to_have_count(0)
    response = page.goto(detail_url)
    assert response is not None and response.status == 404
    _logout(page)
    _login(page, "technicien.demo")
    card = re.compile(rf"^Dépannage Après-midi .*, intervention {re.escape(first)}\b")
    page.get_by_role("link", name=card).click()
    # Créneau court à l'écran, rendez-vous complet pour les lecteurs d'écran (D-087).
    expect(page.locator(".slot")).to_contain_text("l'après-midi")
    expect(page.get_by_text(f"Robinet {token} qui fuit.")).to_be_visible()
    expect(page.get_by_text(work_order.name)).to_have_count(0)
    assert _no_horizontal_scroll(page)
    _accessible(page)

    # Les écrans du bureau lui restent fermés.
    response = page.goto(f"{BASE_URL}/planning/")
    assert response is not None and response.status == 403
    _logout(page)
