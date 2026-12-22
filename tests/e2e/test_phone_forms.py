"""Aides, choix et filtres des formulaires au téléphone (passe d'affichage, D-353, D-354).

Défauts vus par JP sur son iPhone (440 × 956 px), le 21.12.2026 : aides collées au champ qui
suit, « Dernier jour » plus bas que « Premier jour », « Type » collé au paragraphe du dessus,
« Après-midi » seul sur une deuxième ligne ; au Suivi, les filtres ouverts prenaient tout l'écran
avant la première intervention. Mesures dans la page, à la taille de son téléphone et à celle du
plus petit, et au bureau pour ce qui n'y change pas.
"""

import os
import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, _login

pytestmark = pytest.mark.e2e

PHONES = [
    pytest.param(
        "440",
        marks=pytest.mark.browser_context_args(viewport={"width": 440, "height": 956}),
    ),
    pytest.param(
        "320",
        marks=pytest.mark.browser_context_args(viewport={"width": 320, "height": 568}),
    ),
]
DESK = pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})

# Boîtes d'un formulaire de congé : libellés, aides et champs des deux dates, paragraphe
# d'introduction et premier libellé qui le suit.
LEAVE = """() => {
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return {top: r.top, bottom: r.bottom, left: r.left, right: r.right};
  };
  const field = (name) => {
    const input = document.getElementById('id_' + name);
    const help = document.getElementById('id_' + name + '_helptext');
    const label = document.querySelector('label[for="id_' + name + '"]');
    return {input: box(input), help: help ? box(help) : null, label: box(label)};
  };
  const intro = document.querySelector('main > p.hint');
  const first = document.querySelector('main form .field label, main form legend');
  return {start: field('start_date'), end: field('end_date'),
          intro: box(intro), first: box(first)};
}"""

# Rangées d'un groupe : sommets distincts des enfants, et taille de la dernière rangée.
ROWS = """(selector) => {
  const kids = [...document.querySelector(selector).children]
    .filter((el) => el.getClientRects().length);
  const tops = kids.map((el) => Math.round(el.getBoundingClientRect().top));
  const rows = [...new Set(tops)];
  const last = tops.filter((top) => top === rows[rows.length - 1]).length;
  const lefts = new Set(kids.map((el) => Math.round(el.getBoundingClientRect().left)));
  return {count: kids.length, rows: rows.length, last, lefts: lefts.size};
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


@pytest.mark.parametrize("screen", PHONES)
def test_hint_below_its_field_and_dates_aligned(page: Page, screen: str):
    """D-353 : l'aide sous son champ ; « Premier jour » et « Dernier jour » alignés côte à côte ;
    le premier libellé s'écarte du paragraphe d'introduction."""
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/profil/conges/nouvelle/")
    leave = page.evaluate(LEAVE)
    end = leave["end"]
    assert end["help"], leave
    assert end["help"]["top"] >= end["input"]["bottom"] - 0.5, leave
    start = leave["start"]
    if start["input"]["right"] <= end["input"]["left"]:  # côte à côte
        assert abs(start["label"]["top"] - end["label"]["top"]) <= 1, leave
        assert abs(start["input"]["top"] - end["input"]["top"]) <= 1, leave
    assert leave["first"]["top"] - leave["intro"]["bottom"] >= 8, leave


@pytest.mark.parametrize("screen", PHONES)
def test_three_choices_one_per_line(page: Page, screen: str):
    """D-353 : « Toute la journée », « Matin », « Après-midi » : un choix par ligne, alignés."""
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/profil/conges/nouvelle/")
    period = page.evaluate(ROWS, "#id_period")
    assert period["count"] == 3, period
    assert period["rows"] == 3 and period["lefts"] == 1, period


@pytest.mark.parametrize("screen", PHONES)
def test_week_days_never_leave_one_alone(page: Page, screen: str):
    """D-353 : les sept jours sur une rangée, ou quatre et trois ; jamais un jour seul."""
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/reglages/horaires/")
    days = page.evaluate(ROWS, ".day-chips")
    assert days["count"] == 7, days
    assert days["rows"] in (1, 2) and days["last"] >= 3, days


@pytest.mark.parametrize("screen", PHONES)
def test_tracking_filters_folded_behind_a_button(page: Page, screen: str):
    """D-354 : filtres repliés derrière « Filtrer (n) », n filtres choisis ; la première
    intervention dans le premier écran ; ouverts si un filtre est invalide."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    toggle = page.locator("details.filters-fold > summary")
    expect(toggle).to_have_text("Filtrer")
    assert toggle.bounding_box()["height"] >= 44
    expect(page.locator("form.filters")).to_be_hidden()
    if screen == "440":  # téléphone de JP : la première intervention dans le premier écran
        first = page.locator("table.row-table tbody tr").first
        assert first.bounding_box()["y"] < page.viewport_size["height"]
    # Décision 27 : une seule ligne entre les onglets et la première carte, le nombre à gauche et
    # « Filtrer » à droite ; les phrases d'aide sont sous la liste.
    count = page.locator("#tracking-count")
    expect(count).to_have_text(re.compile(r"^\d+ interventions?$"))
    number, button = count.bounding_box(), toggle.bounding_box()
    assert abs(number["y"] + number["height"] / 2 - button["y"] - button["height"] / 2) < 3
    assert number["x"] + number["width"] <= button["x"]
    card = page.locator("table.row-table tbody tr").first.bounding_box()
    assert card["y"] - (button["y"] + button["height"]) < 30
    # Les pages du haut sont pour le bureau (liste t1 n° 12) : ici, seulement sous la liste.
    expect(page.get_by_role("navigation", name="Pages, en haut de la liste")).to_be_hidden()
    toggle.click()
    expect(page.get_by_label("État")).to_be_visible()

    page.goto(f"{BASE_URL}/suivi/?etat=toutes&adresse=Exemple")
    expect(toggle).to_contain_text("Filtrer (2)")
    expect(page.locator("form.filters")).to_be_hidden()
    # Relecture du Safari d'iPhone (R-20) : les deux filtres écrits hors du pli, chacun avec
    # « Retirer » (44 px au moins), qui garde l'autre.
    shown = page.locator("ul.shown-filters > li")
    expect(shown).to_have_text([re.compile("^État : Toutes"), re.compile("^Adresse : Exemple")])
    for button in shown.get_by_role("link", name=re.compile("^Retirer")).all():
        assert button.bounding_box()["height"] >= 44
    shown.nth(1).get_by_role("link", name=re.compile("^Retirer")).click()
    expect(page).to_have_url(f"{BASE_URL}/suivi/?etat=toutes")
    expect(toggle).to_contain_text("Filtrer (1)")

    page.goto(f"{BASE_URL}/suivi/?priorite=inconnue")
    expect(page.locator("form.filters")).to_be_visible()
    expect(page.get_by_role("alert").first).to_contain_text("corrigez le filtre signalé")


# Boîte du champ d'un filtre du Suivi, par son identifiant.
BOX = """(id) => {
  const r = document.getElementById(id).getBoundingClientRect();
  return {top: Math.round(r.top), left: Math.round(r.left), right: Math.round(r.right)};
}"""


def _boxes(page: Page, *names: str) -> dict:
    return {name: page.evaluate(BOX, f"id_{name}") for name in names}


@pytest.mark.parametrize("screen", PHONES)
def test_tracking_filters_pair_their_fields_on_the_phone(page: Page, screen: str):
    """Liste t1 n° 11 : sous « Filtrer », la recherche, puis « État » avec « Priorité », « Du »
    avec « Au », le demandeur et l'adresse ; pas de second pli ; rien ne dépasse l'écran."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    page.locator("details.filters-fold > summary").click()
    expect(page.get_by_label("Priorité")).to_be_visible()
    expect(page.get_by_role("button", name="Plus de filtres")).to_be_hidden()
    box = _boxes(page, "q", "etat", "priorite", "du", "au", "demandeur", "adresse")
    assert box["etat"]["top"] == box["priorite"]["top"], box
    assert box["etat"]["right"] < box["priorite"]["left"], box
    assert box["du"]["top"] == box["au"]["top"] and box["du"]["right"] < box["au"]["left"], box
    tops = [box[name]["top"] for name in ("q", "etat", "du", "demandeur", "adresse")]
    assert tops == sorted(set(tops)), box
    width = page.viewport_size["width"]
    assert max(field["right"] for field in box.values()) <= width, box
    assert page.evaluate("document.documentElement.scrollWidth") <= width


@DESK
def test_tracking_filters_hold_on_one_line_at_the_desk(page: Page):
    """N-G11 (liste t1 n° 5) : la recherche, l'état et la période sur une ligne ; la priorité,
    le demandeur et l'adresse sous « Plus de filtres », sous les champs de la première ligne
    (N-F10) ; un choix agit seul et le pli reste ouvert, le bouton dit combien de ses filtres."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    # Plus d'une page : les pages aussi au-dessus du tableau, avant sa première ligne (n° 12).
    top = page.get_by_role("navigation", name="Pages, en haut de la liste")
    expect(top).to_be_visible()
    head = page.locator("table.row-table thead").bounding_box()
    assert top.bounding_box()["y"] + top.bounding_box()["height"] <= head["y"]
    more = page.get_by_role("button", name="Plus de filtres")
    expect(more).to_have_attribute("aria-expanded", "false")
    expect(page.get_by_label("Priorité")).to_be_hidden()
    first = _boxes(page, "q", "etat", "du", "au")
    assert len({field["top"] for field in first.values()}) == 1, first
    more.click()
    expect(more).to_have_attribute("aria-expanded", "true")
    expect(page.get_by_label("Priorité")).to_be_visible()
    second = _boxes(page, "demandeur", "priorite", "adresse")
    assert len({field["top"] for field in second.values()}) == 1, second
    assert second["demandeur"]["left"] == first["q"]["left"], (first, second)
    assert second["priorite"]["left"] == first["etat"]["left"], (first, second)
    assert second["adresse"]["left"] == first["du"]["left"], (first, second)
    assert second["adresse"]["right"] == first["au"]["right"], (first, second)
    page.get_by_label("Priorité").select_option("urgent")
    expect(page).to_have_url(re.compile("priorite=urgent"))
    expect(more).to_contain_text("(1)")
    expect(page.get_by_label("Priorité")).to_be_visible()


@DESK
def test_tracking_filters_always_open_at_the_desk(page: Page):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    expect(page.locator("details.filters-fold > summary")).to_be_hidden()
    expect(page.get_by_label("État")).to_be_visible()
    # Décision 16 (D-399) : les filtres agissent au choix, sans bouton « Filtrer » à l'écran.
    assert page.get_by_role("button", name="Filtrer").bounding_box()["width"] <= 1
    page.get_by_label("État").select_option("toutes")
    expect(page).to_have_url(re.compile("etat=toutes"))
    expect(page.get_by_role("status")).to_contain_text("intervention")
    # R-20 : au bureau, les champs ouverts disent déjà les filtres ; leur liste ne les redit pas.
    expect(page.locator("ul.shown-filters")).to_be_hidden()
