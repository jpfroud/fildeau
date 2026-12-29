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


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_office_deposits_a_payslip_read_by_its_owner(page: Page, screen: str):
    """US11 (D-864) : le Bureau dépose, la personne lit, le Bureau retire."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    file_name = f"{WIDE}-{token}.pdf"
    _login(page, "bureau.demo")
    _employee(page)
    _checked(page)
    tiles = page.locator(".staff-tiles")
    expect(tiles.get_by_role("link", name="Documents")).to_have_count(0)
    tiles.get_by_role("link", name="Fiches de salaire").click()
    page.get_by_label("Choisir un fichier").set_input_files(
        {"name": file_name, "mimeType": "application/pdf", "buffer": PDF}
    )
    page.get_by_role("button", name="Déposer la fiche").click()
    expect(page.get_by_text("Fiche de salaire ajoutée")).to_be_visible()
    filed = page.locator(".emp-doc", has_text=file_name)
    expect(filed).to_have_count(1)
    _checked(page)
    address = page.url
    logout(page)

    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/profil/")
    _checked(page)
    page.get_by_role("link", name="Mes fiches de salaire").click()
    mine = page.locator(".emp-doc", has_text=file_name)
    expect(mine).to_have_count(1)
    expect(page.get_by_role("link", name=re.compile("^Retirer"))).to_have_count(0)
    _checked(page)
    assert page.request.get(address).status == 403
    logout(page)

    _login(page, "bureau.demo")
    page.goto(address)
    filed.get_by_role("link", name=re.compile("^Retirer")).click()
    _checked(page)
    page.get_by_role("button", name="Retirer la fiche").click()
    expect(page.get_by_text("Fiche de salaire retirée : son fichier est effacé.")).to_be_visible()
    expect(filed).to_have_count(0)
    logout(page)


def test_a_heavy_file_is_refused_at_once_and_a_photo_made_lighter(page: Page):
    """Constats R49-5 et R49-6 (D-845) : un PDF de plus de 20 Mo est refusé dès son choix et rien ne
    part ; une photo de 12 millions de points est allégée avant l'envoi."""
    page.set_viewport_size({"width": 440, "height": 956})
    _login(page, "direction.demo")
    _employee(page)
    page.locator(".staff-tiles").get_by_role("link", name="Documents").click()
    sent = []
    page.on("request", lambda request: sent.append(request) if request.method == "POST" else None)
    field = page.get_by_label("Choisir un fichier")
    heavy = {
        "name": "plan.pdf",
        "mimeType": "application/pdf",
        "buffer": b"%PDF-" + b"0" * (21 * 1024 * 1024),
    }
    field.set_input_files(heavy)
    refusal = page.get_by_text("Le fichier « plan.pdf » dépasse 20 Mo : réduisez-le")
    expect(refusal).to_be_visible()
    _accessible(page)
    page.get_by_role("button", name="Ajouter le document").click()
    expect(field).to_be_focused()
    assert sent == [] and page.url.endswith("/documents/")
    # Une photo de 4000 × 3000 points, dessinée par le navigateur, à la place du PDF.
    page.evaluate(
        """async () => {
          const canvas = document.createElement('canvas');
          canvas.width = 4000; canvas.height = 3000;
          const context = canvas.getContext('2d');
          for (let i = 0; i < 4000; i += 8) {
            context.fillStyle = `hsl(${i % 360} 80% 50%)`;
            context.fillRect(i, (i * 7) % 3000, 900, 60);
          }
          const blob = await new Promise((done) => canvas.toBlob(done, 'image/jpeg', 1));
          window.weight = blob.size;
          const transfer = new DataTransfer();
          transfer.items.add(new File([blob], 'permis.jpg', { type: 'image/jpeg' }));
          const input = document.querySelector('input[type=file][name=file]');
          input.files = transfer.files;
          input.dispatchEvent(new Event('change', { bubbles: true }));
        }"""
    )
    button = page.get_by_role("button", name="Ajouter le document")
    expect(button).to_be_enabled()
    expect(refusal).to_have_count(0)
    size = field.evaluate("(input) => input.files[0].size")
    assert size <= 700 * 1024 and size < page.evaluate("window.weight")
