"""Plus petit téléphone (320 px) : un mot reste entier (D-914).

Un nom d'employé à côté de son état, le jour d'un horaire et le nom d'une tuile du terrain se
coupaient au milieu d'un mot. Même serveur et mêmes comptes fictifs que les autres parcours ; les
demandes de congé, qui dépendent des données, prennent la forme de leur gabarit.
"""

import re

import pytest
from playwright.sync_api import Page

from tests.e2e.test_field import _field_url
from tests.e2e.test_planning import (
    BASE_URL,
    _login,
    _no_horizontal_scroll,
    _server_configured,  # noqa: F401 - fixture automatique du serveur des tests E2E
)
from tests.e2e.test_stabilisation import _planned_today, _token

pytestmark = pytest.mark.e2e

# Mots écrits sur plus d'une ligne (coupés ailleurs qu'à un tiret).
BROKEN = """(nodes) => nodes.flatMap((node) => {
  const broken = [];
  const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const text = walker.currentNode;
    for (const word of text.data.matchAll(/[^\\s-]+/g)) {
      const range = document.createRange();
      range.setStart(text, word.index);
      range.setEnd(text, word.index + word[0].length);
      const lines = new Set([...range.getClientRects()].map((box) => Math.round(box.top)));
      if (lines.size > 1) broken.push(word[0]);
    }
  }
  return broken;
})"""
LEAVES = """(main) => {
  const list = document.createElement('ul');
  list.className = 'emp-leaves';
  for (const name of ['Maximilienne Schwarzenberger-Montmollin', 'Démo Technicien']) {
    list.insertAdjacentHTML('beforeend', `<li class="emp-leave"><p class="emp-leave-head">
      <span class="emp-leave-name">${name}</span>
      <span class="status status--waiting">En attente</span></p></li>`);
  }
  main.prepend(list);
}"""


@pytest.mark.browser_context_args(viewport={"width": 320, "height": 568})
def test_names_and_days_stay_whole(page: Page):
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/employes/")
    links = page.eval_on_selector_all("main a[href]", "els => els.map((a) => a.pathname)")
    sheet = next(link for link in links if re.fullmatch(r"/employes/\d+/", link))
    page.goto(f"{BASE_URL}{sheet}jours-de-travail/")
    days = page.locator(".ts-halves-table th")
    assert days.count() == 10
    assert days.evaluate_all(BROKEN) == []
    page.locator("main").evaluate(LEAVES)
    assert page.locator(".emp-leave-head").evaluate_all(BROKEN) == []
    assert _no_horizontal_scroll(page)


@pytest.mark.parametrize("width", [320, 360])
def test_the_field_tiles_keep_their_words(new_context, width: int):
    number = _planned_today(new_context, _token())
    phone = new_context(viewport={"width": width, "height": 640}).new_page()
    _login(phone, "technicien.demo")
    phone.goto(_field_url(number))
    tiles = phone.locator(".field-menu .button")
    assert tiles.count() >= 5
    assert tiles.evaluate_all(BROKEN) == []
    assert _no_horizontal_scroll(phone)
