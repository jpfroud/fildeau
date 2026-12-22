"""Documents et e-mail professionnel d'un employé dans un vrai navigateur (spec 010, US7 et US8,
T046).

Même serveur et mêmes comptes fictifs que tests/e2e/test_leave.py. La Direction écrit l'e-mail
professionnel d'un technicien, range un contrat dans l'onglet « Documents » de sa fiche ; le
Bureau voit l'e-mail, jamais l'onglet ; la personne trouve son contrat dans « Profil » et
l'ouvre ; la Direction le retire, après une confirmation. Chaque écran passe axe et tient à
320 px avec le pire cas (un mot de 30 lettres larges comme nom de fichier).
"""

import os
import re
import secrets
import string

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, menu
from tests.e2e.test_planning import (
    BASE_URL,
    DEMO_PASSWORD,
    VIEWPORTS,
    _accessible,
    _label,
    _login,
    _no_horizontal_scroll,
)
from tests.files import PDF

pytestmark = pytest.mark.e2e

WORKER = "Démo Technicien"  # technicien.demo de seed_demo
NARROW = {"width": 320, "height": 700}
# Un seul mot, sans coupure possible : la plus large des majuscules, puis des minuscules.
WIDE = "W" + "m" * 29
NO_HEALTH = "Pas de certificat médical ni de document de santé."


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _checked(page: Page) -> None:
    """Aucune violation grave d'axe ; rien ne dépasse, ni à cette taille ni à 320 px."""
    _accessible(page)
    assert _no_horizontal_scroll(page)
    size = page.viewport_size
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page)
    page.set_viewport_size(size)


def _employee(page: Page) -> None:
    """La fiche du technicien, depuis « Employés »."""
    menu(page).get_by_role("link", name="Employés", exact=True).click()
    row = page.locator(".staff-list a.person").filter(
        has=page.locator(".person-title", has_text=re.compile(rf"^{re.escape(WORKER)}$"))
    )
    row.click()
    expect(page.get_by_role("heading", name=WORKER, exact=True)).to_be_visible()


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_a_contract_is_filed_read_by_its_owner_and_removed(page: Page, screen: str):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    file_name = f"{WIDE}-{token}.pdf"
    address = f"{token}@exemple.test"

    # La Direction : e-mail professionnel, puis un contrat dans l'onglet « Documents ».
    _login(page, "direction.demo")
    _employee(page)
    page.get_by_role("link", name="Modifier la fiche").click()
    page.get_by_label(_label("E-mail professionnel (facultatif)")).fill(address)
    page.get_by_role("button", name="Enregistrer la fiche").click()
    write = page.locator("main").get_by_role("link", name=address)
    expect(write).to_have_attribute("href", f"mailto:{address}")
    _checked(page)
    tiles = page.get_by_role("navigation", name=f"Pages de {WORKER}")
    tiles.get_by_role("link", name="Documents", exact=True).click()
    expect(page.get_by_role("heading", name="Documents", exact=True)).to_be_visible()
    page.get_by_label("Contrat", exact=True).check()
    page.get_by_label(_label("Choisir un fichier")).set_input_files(
        files=[{"name": file_name, "mimeType": "application/pdf", "buffer": PDF}]
    )
    # La phrase est juste au-dessus du bouton : on la lit avant d'envoyer.
    add = page.get_by_role("button", name="Ajouter le document")
    warning, button = page.get_by_text(NO_HEALTH).bounding_box(), add.bounding_box()
    assert 0 <= button["y"] - (warning["y"] + warning["height"]) <= 40, (warning, button)
    _checked(page)
    add.click()
    expect(page.get_by_text("Document ajouté.")).to_be_visible()
    filed = page.locator(".emp-doc", has_text=file_name)
    expect(filed.locator(".doc-row-title")).to_have_text("Contrat")
    _checked(page)
    logout(page)

    # Le Bureau voit l'e-mail et peut écrire ; il n'apprend pas que l'onglet existe.
    _login(page, "bureau.demo")
    _employee(page)
    expect(page.locator("main").get_by_role("link", name=address)).to_be_visible()
    expect(page.locator(".staff-tiles").get_by_role("link", name="Documents")).to_have_count(0)
    logout(page)

    # La personne : « Profil », « Mes documents » ; elle ouvre son contrat, sans le retirer.
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/profil/")
    page.locator("main").get_by_role("link", name="Mes documents").click()
    expect(page.get_by_role("heading", name="Mes documents", exact=True)).to_be_visible()
    mine = page.locator(".emp-doc", has_text=file_name)
    link = mine.get_by_role("link", name=re.compile("^Contrat"))
    expect(mine.get_by_text("Retirer")).to_have_count(0)
    opened = page.request.get(f"{BASE_URL}{link.get_attribute('href')}")
    assert opened.status == 200 and opened.headers["content-type"] == "application/pdf"
    _checked(page)
    logout(page)

    # La Direction le retire : une confirmation d'abord, puis il n'est plus nulle part.
    _login(page, "direction.demo")
    _employee(page)
    tiles.get_by_role("link", name="Documents", exact=True).click()
    filed.get_by_role("link", name=re.compile("^Retirer")).click()
    expect(page.get_by_role("heading", name="Retirer ce document ?")).to_be_visible()
    _checked(page)
    page.get_by_role("button", name="Retirer le document").click()
    expect(page.get_by_text("Document retiré : son fichier est effacé.")).to_be_visible()
    expect(page.locator(".emp-doc", has_text=file_name)).to_have_count(0)
    logout(page)
