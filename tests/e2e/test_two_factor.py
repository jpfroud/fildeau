"""Double authentification dans un vrai navigateur, au téléphone et au bureau (lot T2).

Un compte du bureau neuf, créé par la Direction : rappel du délai, activation par la clé
affichée, connexion avec le code, code de secours, réinitialisation par la Direction. Les
comptes de démonstration ne sont jamais équipés : les autres tests E2E s'y connectent.
Accessibilité contrôlée par axe-core sur chaque nouvel écran (research.md R11).
"""

import os
import re
import secrets
import time
from pathlib import Path

import pyotp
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


def _login(page: Page, username: str, password: str) -> None:
    page.goto(f"{BASE_URL}/connexion/")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(password)
    page.get_by_role("button", name="Se connecter").click()


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core, aucun défilement horizontal."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()
    assert _no_horizontal_scroll(page)


def _create_office_account(page: Page, username: str, provisional: str) -> None:
    _login(page, "direction.demo", DEMO_PASSWORD)
    # Les comptes sont la rubrique « Employés » du menu (D-144, D-141).
    menu(page).get_by_role("link", name="Employés", exact=True).click()
    page.get_by_role("link", name="Ajouter un employé").click()
    role = page.get_by_label(_label("Rôle"))
    expect(role.locator("option")).to_have_count(3)  # plus de choix vide (D-168)
    expect(role).to_have_value("technicien")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Prénom")).fill("Essai")
    page.get_by_label(_label("Nom de famille")).fill("Bureau")
    role.select_option("bureau")
    page.get_by_label(_label("Mot de passe provisoire")).fill(provisional)
    page.get_by_label(_label("Confirmation du mot de passe provisoire")).fill(provisional)
    page.get_by_role("button", name="Ajouter l'employé").click()
    expect(page.get_by_text(f"Compte « {username} » créé.")).to_be_visible()
    logout(page)


def _change_provisional(page: Page, provisional: str, password: str) -> None:
    page.get_by_label(_label("Ancien mot de passe")).fill(provisional)
    page.get_by_label(_label("Nouveau mot de passe")).fill(password)
    page.get_by_label(_label("Confirmation du nouveau mot de passe")).fill(password)
    page.get_by_role("button", name="Enregistrer le mot de passe").click()
    # Accueil du bureau : le message est aussi sous « Bonjour » de l'accueil du téléphone, chaque
    # copie montrée à sa largeur (passage final du lot L2) ; seule la copie visible est lue.
    status = page.get_by_role("status")
    expect(status.filter(has_text="Votre mot de passe a été modifié.")).to_be_visible()


def _keep_the_codes(page: Page, codes: list[str], username: str) -> None:
    """Les dix codes se gardent d'un geste (R58-9), puis la case, puis « J'ai noté mes codes »."""
    with page.expect_download() as download:
        page.get_by_role("button", name="Enregistrer dans un fichier").click()
    assert download.value.suggested_filename == "codes-de-secours.txt"
    text = Path(download.value.path()).read_text(encoding="utf-8-sig")
    assert text.split("\n\n")[1].split("\n") == codes
    assert username not in text
    expect(page.get_by_role("status").filter(has_text="Fichier téléchargé")).to_be_visible()
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.get_by_role("button", name="Copier les codes").click()
    expect(page.get_by_role("status").filter(has_text="Codes copiés")).to_be_visible()
    assert page.evaluate("navigator.clipboard.readText()").split() == codes
    done = page.get_by_role("button", name="J'ai noté mes codes")
    done.click()
    expect(page.get_by_role("heading", name="Vos codes de secours")).to_be_visible()
    page.get_by_label("Je les ai gardés dans un endroit sûr").check()
    done.click()
    expect(page.get_by_role("heading", name="Vos codes de secours")).to_have_count(0)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_office_account_sets_up_and_uses_two_factor(page: Page, screen: str):
    username = f"e2e.2fa.{screen}.{secrets.token_hex(3)}"
    provisional = f"Provisoire-{secrets.token_hex(6)}!"
    password = f"Definitif-{secrets.token_hex(6)}!"
    _create_office_account(page, username, provisional)

    # Première connexion : le mot de passe provisoire se change d'abord ; le délai de 7 jours est
    # rappelé ensuite, avec le lien vers l'activation (spécification 008, cas limites).
    _login(page, username, provisional)
    expect(page.get_by_text("Votre mot de passe est provisoire")).to_be_visible()
    reminder = page.get_by_role("status").filter(
        has_text="Activez la double authentification avant le"
    )
    expect(reminder).to_have_count(0)
    _change_provisional(page, provisional, password)
    expect(reminder).to_be_visible()

    # Activation : clé affichée (comme une application qui ne scanne pas), code, codes de secours.
    page.goto(f"{BASE_URL}/profil/")
    expect(page.get_by_role("link", name=re.compile("^Double authentification"))).to_contain_text(
        "À activer avant le"
    )
    if screen == "telephone":
        # Le plus petit téléphone, 320 px (D-206) : l'état passe sous le libellé, aucune ligne
        # ne dépasse de la carte ni de l'écran.
        page.set_viewport_size({"width": 320, "height": 700})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert page.evaluate(
            "() => [...document.querySelectorAll('.profile-card .rows > li')].every(li =>"
            " li.getBoundingClientRect().right"
            " <= li.closest('.profile-card').getBoundingClientRect().right)"
        )
        page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("link", name=re.compile("^Double authentification")).click()
    expect(page.get_by_role("heading", name="Double authentification")).to_be_visible()
    expect(page.get_by_role("img", name=re.compile("Code QR"))).to_be_visible()
    _accessible(page)
    key = page.locator(".secret-key").inner_text().replace(" ", "")
    totp = pyotp.TOTP(key)
    near = {totp.at(time.time() + delta) for delta in (-30, 0, 30)}  # codes acceptés
    wrong = next(code for code in ("000000", "111111", "222222", "333333") if code not in near)
    page.get_by_label(_label("Code à 6 chiffres")).fill(wrong)
    page.get_by_role("button", name="Activer").click()
    expect(page.get_by_text("Code incorrect")).to_be_visible()
    page.get_by_label(_label("Code à 6 chiffres")).fill(totp.now())
    page.get_by_role("button", name="Activer").click()
    expect(page.get_by_role("heading", name="Vos codes de secours")).to_be_visible()
    _accessible(page)
    codes = page.locator(".recovery-codes code").all_inner_texts()
    assert len(codes) == 10
    _keep_the_codes(page, codes, username)
    logout(page)

    # Connexion suivante : le code de l'application est demandé après le mot de passe.
    _login(page, username, password)
    expect(page.get_by_role("heading", name="Code de vérification")).to_be_visible()
    expect(page.get_by_label(_label("Code à 6 chiffres"))).to_be_focused()  # R58-8
    _accessible(page)
    page.keyboard.type(totp.at(time.time() + 30))
    page.get_by_role("button", name="Valider").click()
    home = page.get_by_role("heading", name=re.compile("^(Bonjour|Tableau de bord)"))
    expect(home).to_be_visible()
    logout(page)

    # Sans le téléphone : un code de secours, une seule fois.
    _login(page, username, password)
    page.get_by_role("link", name="utiliser un code de secours").click()
    expect(page.get_by_role("heading", name="Code de secours")).to_be_visible()
    expect(page.get_by_label(_label("Code de secours"))).to_be_focused()
    _accessible(page)
    page.keyboard.type(codes[0].lower())
    page.get_by_role("button", name="Valider").click()
    expect(page.get_by_role("status").filter(has_text="il vous en reste 9")).to_be_visible()
    logout(page)

    # La Direction réinitialise : le compte se connecte sans code, avec un nouveau délai.
    _login(page, "direction.demo", DEMO_PASSWORD)
    menu(page).get_by_role("link", name="Employés", exact=True).click()
    # La rangée ne montre plus l'identifiant (maquette s1-16, D-201) : la Direction le cherche.
    page.get_by_role("searchbox", name="Rechercher un employé").fill(username)
    page.get_by_role("searchbox", name="Rechercher un employé").press("Enter")
    expect(page.locator("a.person")).to_have_count(1)
    page.locator("a.person").click()
    # La fiche de l'employé (lot F4) mène à son compte et à ses accès.
    page.get_by_role("link", name="Compte et accès").click()
    expect(page.get_by_text("Activée", exact=True)).to_be_visible()
    page.get_by_role("link", name="Réinitialiser la double authentification").click()
    _accessible(page)
    page.get_by_role("button", name="Réinitialiser").click()
    expect(page.get_by_text("Double authentification réinitialisée")).to_be_visible()
    expect(page.get_by_text("Dernière réinitialisation")).to_be_visible()
    logout(page)
    _login(page, username, password)
    reminder = page.get_by_role("status").filter(
        has_text="Activez la double authentification avant le"
    )
    expect(reminder).to_be_visible()
    logout(page)
