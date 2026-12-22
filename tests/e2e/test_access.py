"""Parcours d'accès dans un vrai navigateur, au téléphone et au bureau (US1, FR-051).

Lancés contre un serveur démarré comme en production (gunicorn, statiques collectés) désigné
par E2E_BASE_URL, avec les comptes fictifs de ``seed_demo`` (FILDEAU_DEMO_PASSWORD).
En CI, E2E_REQUIRED=1 : une configuration absente fait échouer au lieu d'ignorer.
"""

import os
import re
import secrets

import pytest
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


def _login(page: Page, username: str, password: str) -> None:
    page.goto(f"{BASE_URL}/connexion/")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(password)
    page.get_by_role("button", name="Se connecter").click()


def _logout(page: Page) -> None:
    logout(page)


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _new_technician(page: Page, screen: str) -> tuple[str, str]:
    """Un compte créé par la Direction, déjà connectée : identifiant et mot de passe provisoire.
    La fiche du nouvel employé est ouverte."""
    # Les comptes sont la rubrique « Employés » du menu (D-144, D-141).
    menu(page).get_by_role("link", name="Employés", exact=True).click()
    page.get_by_role("link", name="Ajouter un employé").click()
    username = f"e2e.{screen}.{secrets.token_hex(3)}"
    provisional = f"Provisoire-{secrets.token_hex(6)}!"
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Prénom")).fill("Essai")
    page.get_by_label(_label("Nom de famille")).fill("Terrain")
    page.get_by_label(_label("Rôle")).select_option("technicien")
    page.get_by_label(_label("Mot de passe provisoire")).fill(provisional)
    page.get_by_label(_label("Confirmation du mot de passe provisoire")).fill(provisional)
    page.get_by_role("button", name="Ajouter l'employé").click()
    expect(page.get_by_text(f"Compte « {username} » créé.")).to_be_visible()
    return username, provisional


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_account_lifecycle(page: Page, screen: str):
    page.goto(f"{BASE_URL}/")
    expect(page).to_have_url(re.compile(r"/connexion/\?next=/$"))
    expect(page.get_by_role("heading", name="Connexion")).to_be_visible()
    assert _no_horizontal_scroll(page)

    # La Direction crée un compte technicien avec un mot de passe provisoire.
    _login(page, "direction.demo", DEMO_PASSWORD)
    home = page.get_by_role("heading", name=re.compile("^(Bonjour|Tableau de bord)"))
    expect(home).to_be_visible()
    username, provisional = _new_technician(page, screen)
    assert _no_horizontal_scroll(page)
    _logout(page)

    # Première connexion : le mot de passe provisoire doit être changé.
    _login(page, username, provisional)
    expect(page).to_have_url(re.compile(r"/mot-de-passe/$"))
    expect(page.get_by_text("Votre mot de passe est provisoire")).to_be_visible()
    new_password = f"Definitif-{secrets.token_hex(6)}!"
    page.get_by_label(_label("Ancien mot de passe")).fill(provisional)
    page.get_by_label(_label("Nouveau mot de passe")).fill(new_password)
    page.get_by_label(_label("Confirmation du nouveau mot de passe")).fill(new_password)
    page.get_by_role("button", name="Enregistrer le mot de passe").click()
    expect(page.get_by_text("Votre mot de passe a été modifié.")).to_be_visible()

    # Un technicien n'a pas accès à la gestion des comptes.
    expect(page.locator('a[href="/comptes/"]')).to_have_count(0)
    response = page.goto(f"{BASE_URL}/comptes/")
    assert response is not None and response.status == 403
    expect(page.get_by_role("heading", name="Accès refusé")).to_be_visible()
    _logout(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_lockout_after_five_failures(page: Page, screen: str):
    unknown = f"inconnu.{screen}.{secrets.token_hex(4)}"
    for _ in range(5):
        _login(page, unknown, "mauvais-mot-de-passe")
    _login(page, unknown, "mauvais-mot-de-passe")
    expect(page.get_by_role("heading", name="Connexion bloquée")).to_be_visible()
    expect(page.get_by_text(re.compile(r"15.minutes, jusqu'à.\d\d:\d\d\."))).to_be_visible()
    # Dans l'application installée, il n'y a ni adresse ni flèche : le bouton est la seule sortie.
    page.get_by_role("link", name="Revenir à la connexion").click()
    expect(page.get_by_label("Identifiant")).to_be_visible()


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_direction_unlocks_a_blocked_account(page: Page, screen: str):
    """Recette R58-1 et R58-2 (D-712, D-713) : bloquée après cinq mots de passe faux, la personne
    entre dès que la Direction touche « Débloquer »."""
    _login(page, "direction.demo", DEMO_PASSWORD)
    username, provisional = _new_technician(page, screen)
    account = re.search(r"/employes/(\d+)/", page.url)[1]
    _logout(page)
    for _ in range(5):
        _login(page, username, "mauvais-mot-de-passe")
    _login(page, username, provisional)
    expect(page.get_by_role("heading", name="Connexion bloquée")).to_be_visible()

    _login(page, "direction.demo", DEMO_PASSWORD)
    page.goto(f"{BASE_URL}/comptes/{account}/")
    expect(page.get_by_text(re.compile(r"Connexion bloquée jusqu'à.\d\d:\d\d"))).to_be_visible()
    assert _no_horizontal_scroll(page)
    page.get_by_role("button", name="Débloquer").click()
    expect(page.get_by_text("Connexion débloquée")).to_be_visible()
    expect(page.get_by_role("button", name="Débloquer")).to_have_count(0)
    _logout(page)

    _login(page, username, provisional)
    expect(page.get_by_text("Votre mot de passe est provisoire")).to_be_visible()
