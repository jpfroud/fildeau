"""Une seule carte d'intervention dans les listes (relecture de l'iPhone, R-131, R-132 ; décisions
7, 13 et 27) : au téléphone, l'objet en titre, l'état en haut à droite, puis le rendez-vous (sinon
la réception), l'adresse, et en petit le numéro et le demandeur ; de 768 à 1023 px, deux lignes ;
dès 1024 px, la carte s'efface et la rangée garde ses colonnes. Mesures dans la page, aux tailles
de la relecture (iPhone, iPad du bureau, bureau).
"""

import secrets
import string

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_planning import BASE_URL, _login, _new_request

pytestmark = pytest.mark.e2e

LISTS = ["/interventions/", "/suivi/"]

# Boîtes de la première carte d'une liste, et la cellule du numéro de sa rangée.
CARD = """() => {
  const card = document.querySelector('table.row-table tbody td.iv-cell .iv-card');
  if (!card) return null;
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {top: r.top, bottom: r.bottom, left: r.left, right: r.right, height: r.height};
  };
  const part = (selector) => box(card.querySelector(selector));
  return {
    card: box(card),
    title: part('.iv-title'),
    state: part('.iv-state'),
    when: part('.iv-when'),
    where: part('.iv-where'),
    num: part('.iv-num'),
    who: part('.iv-who'),
    extra: part('.iv-extra'),
    number: box(card.closest('tr').querySelector('td.number')),
  };
}"""


def _first_card(page: Page, path: str) -> dict:
    _login(page, "bureau.demo")
    if path == "/interventions/":
        # « À planifier » : ce qui n'est pas encore planifié (décision 27) ; une demande d'essai.
        _new_request(page, "".join(secrets.choice(string.ascii_lowercase) for _ in range(8)))
    page.goto(f"{BASE_URL}{path}")
    boxes = page.evaluate(CARD)
    assert boxes, f"aucune carte sur {path}"
    return boxes


@pytest.mark.browser_context_args(viewport={"width": 390, "height": 844})
@pytest.mark.parametrize("path", LISTS)
def test_phone_card_reads_from_the_work_down(page: Page, path: str):
    """L'objet à gauche et l'état à droite sur la première ligne ; puis la date, l'adresse, et le
    numéro avec le demandeur ; la cellule du numéro, faite pour le bureau, est cachée."""
    boxes = _first_card(page, path)
    title, state = boxes["title"], boxes["state"]
    assert state["left"] >= title["right"] - 1 and state["top"] < title["bottom"], boxes
    assert title["bottom"] <= boxes["when"]["top"] + 1, boxes
    assert boxes["when"]["bottom"] <= boxes["where"]["top"] + 1, boxes
    assert boxes["where"]["bottom"] <= boxes["num"]["top"] + 1, boxes
    assert boxes["who"]["top"] >= boxes["num"]["top"] - 1, boxes
    assert boxes["number"]["height"] == 0, boxes
    assert title["height"] >= 44, boxes  # cible au doigt (D-357)


@pytest.mark.browser_context_args(viewport={"width": 820, "height": 1180})
@pytest.mark.parametrize("path", LISTS)
def test_tablet_card_holds_on_two_lines(page: Page, path: str):
    """iPad du bureau (R-132) : l'objet, le numéro et l'état sur une ligne ; l'adresse, la date et
    le demandeur sur la suivante ; une carte de deux lignes, pas de sept."""
    boxes = _first_card(page, path)
    first, second = boxes["title"], boxes["where"]

    def on(line, part):
        return boxes[part]["top"] < line["bottom"] and boxes[part]["bottom"] > line["top"]

    assert on(first, "num") and on(first, "state"), boxes
    assert on(second, "when") and on(second, "who"), boxes
    assert second["top"] >= first["bottom"] - 1, boxes
    # Deux lignes ; dans « À planifier », le contact et son téléphone en plus, dessous (N-G14).
    end = boxes["extra"]["top"] if boxes["extra"] else boxes["card"]["bottom"]
    assert end - boxes["card"]["top"] < 100, boxes
    if boxes["extra"]:
        assert boxes["extra"]["top"] >= second["bottom"] - 1, boxes


JUST_ABOVE_THE_PHONE = [
    pytest.param(
        width,
        marks=pytest.mark.browser_context_args(viewport={"width": width, "height": 1024}),
        id=str(width),
    )
    for width in (769, 800)
]


@pytest.mark.parametrize("width", JUST_ABOVE_THE_PHONE)
@pytest.mark.parametrize("path", ["/a-facturer/", "/suivi/"])
def test_lists_stay_in_the_screen_just_above_the_phone(page: Page, path: str, width: int):
    """R-113 : de 769 à 800 px, « À facturer » et le « Suivi » sont des cartes dans la largeur de
    l'écran ; rien ne fait glisser la page de côté."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}{path}")
    cards = page.locator("table.row-table tbody td.iv-cell .iv-card")
    if cards.count():
        box = cards.first.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width, box
    assert page.evaluate("document.documentElement.scrollWidth") <= width


@pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})
@pytest.mark.parametrize("path", LISTS)
def test_desk_rows_keep_their_columns(page: Page, path: str):
    """Dès 1024 px, la carte s'efface : le numéro, en tête de rangée, ouvre la fiche."""
    boxes = _first_card(page, path)
    assert boxes["card"]["height"] == 0, boxes
    assert boxes["number"]["height"] > 0, boxes
    expect(page.locator("table.row-table thead")).to_be_visible()
