"""« Suivi » : l'unique recherche dans la barre de la liste, visible sans ouvrir « Filtrer »
(liste t1, V8) ; au bureau, la rangée des filtres sans chevauchement, chaque date entière (V7)."""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_planning import BASE_URL, _login

# Largeur de la date la plus longue dans la police du champ, et place pour l'icône du calendrier.
ROOM = """(el) => {
  const cs = getComputedStyle(el);
  const ctx = document.createElement("canvas").getContext("2d");
  ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  const dates = ["mm/dd/yyyy", "12/22/2026", "22.12.2026"];
  const text = Math.max(...dates.map((t) => ctx.measureText(t).width));
  const room = el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  return room - text;
}"""


@pytest.mark.browser_context_args(viewport={"width": 375, "height": 812})
def test_phone_search_is_in_the_bar_and_filters_the_list(page: Page):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/?etat=toutes")
    search = page.get_by_role("searchbox", name="Rechercher une intervention")
    expect(search).to_be_visible()
    expect(page.locator("form.filters")).to_be_hidden()
    assert page.locator('[name="q"]').count() == 1
    search.fill("Planning")
    search.press("Enter")
    expect(page).to_have_url(re.compile(r"[?&]q=Planning(&|$)"))
    toggle = page.locator("details.filters-fold > summary")
    expect(toggle).to_have_text("Filtrer (1)")  # l'état ; la recherche est écrite dans la barre
    clear = page.get_by_role("link", name="Effacer la recherche")
    expect(clear).to_be_visible()
    clear.click()
    expect(search).to_have_value("")
    expect(page).to_have_url(re.compile(r"etat=toutes"))
    expect(toggle).to_have_text("Filtrer (1)")


@pytest.mark.parametrize(
    "width",
    [
        pytest.param(
            w, marks=pytest.mark.browser_context_args(viewport={"width": w, "height": 800})
        )
        for w in (1024, 1280, 1440)
    ],
)
def test_desk_filter_row_has_no_overlap_and_whole_dates(page: Page, width: int):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/?etat=toutes&q=Planning&du=2026-12-01&au=2026-12-31")
    expect(page.get_by_role("searchbox", name="Rechercher une intervention")).to_have_value(
        "Planning"
    )
    row = ["#id_etat", "#id_du", "#id_au", ".filter-grid > .more-toggle", "#filters-clear > a"]
    boxes = []
    for selector in row:
        expect(page.locator(selector)).to_be_visible()
        boxes.append((selector, page.locator(selector).bounding_box()))
    for i, (one, a) in enumerate(boxes):
        for other, b in boxes[i + 1 :]:
            apart = (
                a["x"] + a["width"] <= b["x"] + 0.5
                or b["x"] + b["width"] <= a["x"] + 0.5
                or a["y"] + a["height"] <= b["y"] + 0.5
                or b["y"] + b["height"] <= a["y"] + 0.5
            )
            assert apart, f"{one} recouvre {other} à {width} px"
    for selector in ("#id_du", "#id_au"):
        spare = page.locator(selector).evaluate(ROOM)
        assert spare >= 24, f"{selector} : date coupée à {width} px ({spare:.0f} px de reste)"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    # « Effacer les filtres » vide aussi la recherche (V8).
    page.locator("#filters-clear > a").click()
    expect(page).to_have_url(f"{BASE_URL}/suivi/")
    expect(page.get_by_role("searchbox", name="Rechercher une intervention")).to_have_value("")
