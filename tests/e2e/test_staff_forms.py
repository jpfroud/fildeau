"""« Ajouter un employé », « Modifier la fiche », « Jours de travail » et « Compte et accès » dans
un vrai navigateur (E-G5, E-G10, E-G11, D-427).

Même serveur et mêmes comptes fictifs que tests/e2e/test_leave.py. La Direction ajoute une
personne : l'identifiant suit le prénom et le nom ; une erreur garde tout, sauf le mot de passe.
Elle complète sa fiche et sa photo d'un seul enregistrement, puis désactive le compte, après une
confirmation. Chaque écran passe axe et tient à 320 px avec un nom de 30 lettres larges.
"""

import os
import re
import secrets
import string

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, menu
from tests.e2e.test_chat import _create_group
from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, VIEWPORTS, _label, _login
from tests.e2e.test_staff_documents import WIDE, _checked
from tests.files import image_bytes

pytestmark = pytest.mark.e2e

PHOTO = {"name": "portrait.png", "mimeType": "image/png"}


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _choose_photo(page: Page) -> None:
    page.locator("#id_photo").set_input_files(
        files=[PHOTO | {"buffer": image_bytes("PNG", (300, 300))}]
    )


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_an_employee_is_added_completed_and_deactivated(page: Page, screen: str):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    first, provisional = token.capitalize(), f"Provisoire-{secrets.token_hex(6)}!"
    name = f"{first} {WIDE}"

    _login(page, "direction.demo")
    menu(page).get_by_role("link", name="Employés", exact=True).click()
    page.get_by_role("link", name="Ajouter un employé").click()

    # L'identifiant suit le prénom et le nom, puis reste celui que la Direction a écrit.
    username = page.get_by_label(_label("Identifiant"))
    page.get_by_label(_label("Prénom")).press_sequentially("Élodie")
    page.get_by_label(_label("Nom de famille")).press_sequentially("de l'Essai")
    expect(username).to_have_value("elodie.de-l-essai")
    username.fill(f"e2e.{token}")
    page.get_by_label(_label("Prénom")).fill(first)
    page.get_by_label(_label("Nom de famille")).fill(WIDE)
    expect(username).to_have_value(f"e2e.{token}")
    page.get_by_label(_label("Fonction (facultatif)")).fill("Monteuse")

    # Deux mots de passe différents : tout reste, sauf le mot de passe.
    page.get_by_label(_label("Mot de passe provisoire")).fill(provisional)
    page.get_by_label(_label("Confirmation du mot de passe provisoire")).fill("autre")
    page.get_by_role("button", name="Ajouter l'employé").click()
    expect(page.get_by_text("retapez le mot de passe provisoire.")).to_be_visible()
    differ = "Les deux mots de passe ne sont pas les mêmes."
    expect(page.locator(".errorlist").get_by_text(differ)).to_be_visible()
    expect(page.get_by_label(_label("Fonction (facultatif)"))).to_have_value("Monteuse")
    expect(username).to_have_value(f"e2e.{token}")
    _checked(page)
    page.get_by_label(_label("Mot de passe provisoire")).fill(provisional)
    page.get_by_label(_label("Confirmation du mot de passe provisoire")).fill(provisional)
    page.get_by_role("button", name="Ajouter l'employé").click()
    expect(page.get_by_text(f"Compte « e2e.{token} » créé.")).to_be_visible()
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
    expect(page.locator(".emp-job")).to_have_text(re.compile(r"^Monteuse\s+Jamais connecté$"))
    _checked(page)

    # Son nom tient aussi dans une liste où l'on choisit des personnes.
    card = page.url
    page.goto(f"{BASE_URL}/discussions/nouveau/")
    expect(page.locator(".chat-pick label", has_text=name)).to_be_visible()
    _checked(page)
    page.goto(card)

    # La fiche et la photo, d'un seul enregistrement : sans l'accord, rien n'est perdu.
    page.get_by_role("link", name="Modifier la fiche").click()
    page.get_by_label(_label("Fonction (facultatif)")).fill("Cheffe d'équipe")
    page.get_by_role("radio", name="Violet", exact=True).check()
    _choose_photo(page)
    page.get_by_role("button", name="Enregistrer la fiche").click()
    expect(page.locator(".errorlist").get_by_text("Cochez l'accord de la personne")).to_be_visible()
    expect(page.get_by_text("Choisissez à nouveau la photo")).to_be_visible()
    expect(page.get_by_label(_label("Fonction (facultatif)"))).to_have_value("Cheffe d'équipe")
    expect(page.get_by_role("radio", name="Violet", exact=True)).to_be_checked()
    _checked(page)
    _choose_photo(page)
    page.get_by_label("La personne a donné son accord pour cette photo").check()
    page.get_by_role("button", name="Enregistrer la fiche").click()
    expect(page.get_by_text("Fiche enregistrée.")).to_be_visible()
    expect(page.locator(".emp-job")).to_have_text("Cheffe d'équipe")
    expect(page.locator(".emp-portrait img")).to_be_visible()

    # Ses jours de travail : le jour et ses cases sur la même ligne (B-F10).
    page.get_by_role("link", name="Jours de travail").click()
    row = page.locator(".ts-halves-table tbody tr").first
    day, box = row.locator("th"), row.locator("input[type=checkbox]").first
    middles = [
        item.evaluate(
            "(el) => { const r = el.getBoundingClientRect(); return r.y + r.height / 2; }"
        )
        for item in (day, box)
    ]
    assert abs(middles[0] - middles[1]) <= 2, middles
    _checked(page)
    page.get_by_role("link", name="Annuler").click()

    # « Compte et accès » : une confirmation avant de désactiver.
    page.get_by_role("link", name="Compte et accès").click()
    _checked(page)
    # Elle montre ce qui est encore à son nom (D-540) : ici, sa première semaine d'heures.
    page.locator("summary", has_text="Désactiver le compte").click()
    expect(page.locator(".emp-open .row-label")).to_contain_text("1 semaine d'heures")
    _checked(page)
    page.get_by_role("button", name="Désactiver le compte").click()
    expect(page.get_by_text("ne peut plus se connecter et ne reçoit plus")).to_be_visible()
    expect(page.locator(".head-context .status")).to_have_text("Désactivé")
    page.locator(".emp-open-card .row-link").click()
    expect(page.get_by_role("heading", name="Encore à son nom")).to_be_visible()
    _checked(page)
    logout(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_an_account_that_leaves_the_office_leaves_a_group(page: Page, screen: str):
    """D-549 : le nouveau rôle enregistré, la Direction lit les groupes de ce compte et l'en
    retire sans quitter la liste. Le nom et le groupe : 30 lettres larges, sans espace."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    first, provisional = token.capitalize(), f"Provisoire-{secrets.token_hex(6)}!"
    name, group = f"{first} {WIDE}", f"{token} {WIDE}"

    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/comptes/nouveau/")
    page.get_by_label(_label("Prénom")).fill(first)
    page.get_by_label(_label("Nom de famille")).fill(WIDE)
    page.get_by_label(_label("Identifiant")).fill(f"e2e.{token}")
    page.get_by_label(_label("Rôle")).select_option(label="Bureau")
    page.get_by_label(_label("Mot de passe provisoire")).fill(provisional)
    page.get_by_label(_label("Confirmation du mot de passe provisoire")).fill(provisional)
    page.get_by_role("button", name="Ajouter l'employé").click()
    expect(page.get_by_text(f"Compte « e2e.{token} » créé.")).to_be_visible()
    sheet = page.url
    _create_group(page, group, f"{name} · Bureau")

    page.goto(sheet)
    page.get_by_role("link", name="Compte et accès").click()
    expect(page.get_by_role("link", name="1 groupe", exact=True)).to_be_visible()
    page.get_by_label(_label("Rôle")).select_option(label="Technicien")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_text("reste membre de ses groupes de discussion")).to_be_visible()
    row = page.locator(".emp-line", has_text=group)
    expect(row).to_contain_text("de la direction")
    _checked(page)
    row.locator("summary").click()
    _checked(page)
    row.get_by_role("button", name=re.compile("^Retirer")).click()
    expect(page.get_by_text(f"{name} ne fait plus partie du groupe « {group} ».")).to_be_visible()
    expect(row).to_have_count(0)
    _checked(page)
    logout(page)


# Marge à gauche et à droite d'une longue pastille d'initiales, écrite par l'essai lui-même.
MARK_ROOM = """(frame) => {
  const mark = document.createElement('small');
  mark.textContent = 'MDum';
  frame.replaceChildren(mark);
  const box = frame.getBoundingClientRect(), text = mark.getBoundingClientRect();
  return [text.left - box.left, box.right - text.right];
}"""


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_a_long_mark_stays_clear_of_its_round_frame(page: Page, screen: str):
    """D-547 : « MDum », quatre signes larges, ne touche pas le bord, dans la liste, dans les heures
    et sur la fiche, même dans la police de la CI, plus large que celles des appareils."""
    _login(page, "bureau.demo")
    for address in ("/employes/", "/heures/"):
        page.goto(f"{BASE_URL}{address}")
        room = page.locator(".person-avatar:not(:has(img))").first.evaluate(MARK_ROOM)
        assert min(room) >= 1.5, (address, room)
    page.goto(f"{BASE_URL}/employes/")
    page.locator(".staff-list a.person:not(:has(img))").first.click()
    room = page.locator(".emp-portrait").evaluate(MARK_ROOM)
    assert min(room) >= 1.5, room
    logout(page)


@pytest.mark.parametrize("screen", ["telephone"])
def test_the_four_tiles_come_first_on_a_phone(page: Page, screen: str):
    """B-G15, B-F4 : au téléphone, les tuiles avant la liste et la recherche sur toute la largeur ;
    pendant une recherche, les résultats d'abord."""
    page.set_viewport_size({"width": 440, "height": 956})
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/employes/")
    top = "(el) => el.getBoundingClientRect().top"
    tiles, people = page.locator(".staff-tiles"), page.locator(".staff-list")
    assert tiles.evaluate(top) < people.evaluate(top)
    widths = page.evaluate(
        "() => ['.list-search', '.staff-list'].map("
        "(selector) => document.querySelector(selector).getBoundingClientRect().width)"
    )
    assert abs(widths[0] - widths[1]) <= 1, widths
    page.get_by_role("searchbox", name="Rechercher un employé").fill("démo")
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile(r"/employes/\?q="))
    assert people.evaluate(top) < tiles.evaluate(top)
    logout(page)


# Une équipe de « count » personnes au nom court (des copies de la première rangée, aucun compte
# créé), quels que soient les comptes des autres parcours, puis ce qui s'en voit : rangées entières,
# rangées coupées, tuiles.
TEAM = """(count) => {
  const box = (el) => el.getBoundingClientRect();
  const list = document.querySelector('.staff-list'), one = list.firstElementChild;
  one.querySelector('.person-title').textContent = 'Camille Exemple';
  one.querySelector('.person-role').textContent = 'Secrétariat';
  list.replaceChildren(...Array.from({ length: count }, () => one.cloneNode(true)));
  const rows = [...list.children].map(box), end = box(list).bottom + 1;
  const tiles = box(document.querySelector('.staff-tiles')), page = document.documentElement;
  return {
    whole: rows.filter((row) => row.bottom <= end).length,
    cut: rows.filter((row) => row.top < end - 2 && row.bottom > end).length,
    tilesEnd: Math.round(tiles.bottom),
    sides: [rows[0].left - tiles.left, rows[0].right - tiles.right].map(Math.round),
    down: page.scrollHeight - innerHeight,
    sideways: page.scrollWidth - innerWidth,
  };
}"""


def test_the_four_tiles_stay_in_view_on_a_desktop(new_context):
    """D-608 (s1-16) : à la souris, une équipe plus haute que l'écran défile dans son cadre, par
    rangées entières, cinq au moins ; les tuiles restent à l'écran, aussi larges que les rangées,
    même pendant une recherche. Au doigt (iPad couché), la page défile comme les autres."""
    page = new_context(viewport={"width": 1280, "height": 720}).new_page()
    _login(page, "bureau.demo")
    for width, height, rows in ((1280, 720, 8), (1024, 576, 5), (1366, 650, 6)):
        page.set_viewport_size({"width": width, "height": height})
        for address in ("/employes/", "/employes/?q=demo"):
            page.goto(f"{BASE_URL}{address}")
            seen = page.evaluate(TEAM, 14)
            assert (seen["whole"], seen["cut"]) == (rows, 0), (width, address, seen)
            assert seen["tilesEnd"] <= height, (width, address, seen)
            assert seen["sides"] == [0, 0], (width, address, seen)
            assert max(seen["down"], seen["sideways"]) <= 0, (width, address, seen)
    tablet = new_context(viewport={"width": 1180, "height": 820}, has_touch=True).new_page()
    _login(tablet, "bureau.demo")
    tablet.goto(f"{BASE_URL}/employes/")
    seen = tablet.evaluate(TEAM, 14)
    assert (seen["whole"], seen["cut"]) == (14, 0), seen
    assert seen["down"] > 0, seen
