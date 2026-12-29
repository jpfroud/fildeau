"""Départ d'un employé dans un vrai navigateur (spec 010, US12, D-868).

Même serveur et mêmes comptes fictifs que tests/e2e/test_leave.py. La Direction crée une personne
fictive, puis l'archive ; elle passe sous « Anciens employés » et ne peut plus se connecter ; le
Bureau lit sa fiche et y dépose sa dernière fiche de salaire, sans voir ses autres documents ; la
Direction la réintègre et elle se connecte de nouveau. Chaque écran passe axe et tient à 320 px
avec un nom de 30 lettres larges.
"""

import os
import secrets
import string
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout
from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, VIEWPORTS, _label, _login
from tests.e2e.test_staff_documents import WIDE, _checked
from tests.files import PDF

pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _try_login(page: Page, username: str, password: str) -> None:
    page.goto(f"{BASE_URL}/connexion/")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(password)
    page.get_by_role("button", name="Se connecter").click()


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_an_employee_leaves_and_comes_back(page: Page, screen: str):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    first, provisional = token.capitalize(), f"Provisoire-{secrets.token_hex(6)}!"
    name, username = f"{first} {WIDE}", f"e2e.{token}"
    # Deux jours : passé pour le serveur aussi, quel que soit le fuseau de ce poste.
    left = date.today() - timedelta(days=2)

    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/comptes/nouveau/")
    page.get_by_label(_label("Prénom")).fill(first)
    page.get_by_label(_label("Nom de famille")).fill(WIDE)
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Entrée en fonction (facultatif)")).fill("2020-01-01")
    page.get_by_label(_label("Mot de passe provisoire")).fill(provisional)
    page.get_by_label(_label("Confirmation du mot de passe provisoire")).fill(provisional)
    page.get_by_role("button", name="Ajouter l'employé").click()
    expect(page.get_by_text(f"Compte « {username} » créé.")).to_be_visible()
    sheet = page.url

    # Ouvrir la page puis « Annuler » ne change rien ; l'envoi archive.
    archive = page.get_by_role("link", name="Archiver l'employé", exact=True)
    archive.click()
    expect(page.get_by_role("heading", name="Archiver l'employé", exact=True)).to_be_visible()
    _checked(page)
    page.get_by_role("link", name="Annuler", exact=True).click()
    archive.click()
    page.get_by_label(_label("Date de sortie")).fill(left.isoformat())
    page.get_by_role("button", name="Archiver l'employé").click()
    expect(page.get_by_text(f"Départ noté au {left:%d.%m.%Y}")).to_be_visible()
    expect(page.locator(".emp-state")).to_contain_text("Inactif")
    expect(page.locator(".emp-facts")).to_contain_text(f"{left:%d.%m.%Y}")
    _checked(page)
    page.goto(f"{BASE_URL}/employes/")
    former = page.get_by_role("region", name="Anciens employés")
    expect(former.locator("a.person", has_text=name)).to_contain_text(f"{left:%d.%m.%Y}")
    expect(page.locator(".staff-list a.person", has_text=name)).to_have_count(1)
    _checked(page)
    logout(page)

    # Son accès est fermé.
    _try_login(page, username, provisional)
    ended = f"Votre dernier jour était le {left:%d.%m.%Y}"
    expect(page.get_by_role("alert")).to_contain_text(ended)
    expect(page.get_by_role("button", name="Se connecter")).to_be_visible()

    # Le Bureau : la fiche en lecture, la dernière fiche de salaire, rien d'autre.
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/employes/")
    former.locator("a.person", has_text=name).click()
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
    tiles = page.locator(".staff-tiles")
    expect(tiles.get_by_role("link", name="Documents")).to_have_count(0)
    expect(page.get_by_role("link", name="Réintégrer")).to_have_count(0)
    _checked(page)
    assert page.request.get(f"{sheet}documents/").status == 403
    tiles.get_by_role("link", name="Fiches de salaire").click()
    page.get_by_label("Choisir un fichier").set_input_files(
        {"name": f"{token}.pdf", "mimeType": "application/pdf", "buffer": PDF}
    )
    page.get_by_role("button", name="Déposer la fiche").click()
    expect(page.get_by_text("Fiche de salaire ajoutée")).to_be_visible()
    expect(page.locator(".emp-doc", has_text=f"{token}.pdf")).to_have_count(1)
    _checked(page)
    logout(page)

    # La Direction la réintègre, après une confirmation : elle entre de nouveau.
    _login(page, "direction.demo")
    page.goto(sheet)
    page.get_by_role("link", name="Réintégrer", exact=True).click()
    expect(page.get_by_role("heading", name="Réintégrer cet employé ?")).to_be_visible()
    _checked(page)
    page.get_by_role("button", name="Réintégrer", exact=True).click()
    expect(page.get_by_text(f"Départ annulé : {name}")).to_be_visible()
    expect(archive).to_be_visible()
    logout(page)
    _try_login(page, username, provisional)
    # Mot de passe provisoire : l'application demande d'abord d'en choisir un.
    expect(page.get_by_label(_label("Nouveau mot de passe"))).to_be_visible()
