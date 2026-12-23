"""Ce qui s'ouvre vient à l'écran, sans rien déplacer (recette du 22.12.2026, D-766, D-767).

R02-3 : au téléphone, tant qu'on écrit, la barre « Enregistrer » prend la place des onglets, au bas
de l'écran ; elle ne cache jamais la première proposition, et le premier toucher sur son bouton
compte. R32-5, R39-10 : la question d'un bouton s'ouvre sous sa rangée, sur toute la largeur, et ses
deux réponses se voient ; ni ce bouton ni son voisin ne bougent. L'écran est bas exprès : la place
qui reste au-dessus du clavier, ou un bouton tout en bas de la page.
"""

import os
import secrets
import string

import pytest
from playwright.sync_api import expect

from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, _label, _login, _new_request
from tests.e2e.test_stock import _family

pytestmark = pytest.mark.e2e

# Chaque élément trouvé répond au doigt en son milieu : ni sous une barre, ni hors de l'écran.
IN_REACH = """(selector) => {
  const found = [...document.querySelectorAll(selector)].filter((el) => el.getClientRects().length);
  return found.length > 0 && found.every((el) => {
    const box = el.getBoundingClientRect();
    const top = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    return el.contains(top);
  });
}"""
# Les deux boutons de la rangée, puis la question, par rapport à la rangée.
ROW = """(row) => {
  const from = row.getBoundingClientRect();
  const place = (el) => {
    const box = el.getBoundingClientRect();
    return [box.left - from.left, box.top - from.top, box.width].map(Math.round);
  };
  const form = row.querySelector('details[open] > form');
  const sides = (el, name) => {
    const style = getComputedStyle(el);
    return parseFloat(style[`${name}Left`]) + parseFloat(style[`${name}Right`]);
  };
  return {
    buttons: [...row.querySelectorAll('.stock-family-actions > a, summary')].map(place),
    question: form && form.getBoundingClientRect().width + sides(form, 'margin'),
    inside: row.clientWidth - sides(row, 'padding'),
  };
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def test_while_typing_the_save_bar_is_at_the_bottom_and_hides_no_proposal(new_context):
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    token = _token()
    _new_request(office, token)
    phone = new_context(viewport={"width": 375, "height": 460}, has_touch=True).new_page()
    _login(phone, "bureau.demo")
    phone.goto(f"{BASE_URL}/interventions/nouvelle/")
    name = phone.get_by_label(_label("Nom ou raison sociale"))
    name.tap()
    name.press_sequentially(token)
    expect(phone.locator(".suggestion").first).to_be_visible()
    phone.wait_for_function(IN_REACH, arg=".suggestion:first-child, li:first-child > .suggestion")
    expect(phone.locator(".tabbar")).to_be_hidden()
    gap = "innerHeight - document.querySelector('.request-actions').getBoundingClientRect().bottom"
    assert abs(phone.evaluate(gap)) <= 1
    # Le doigt quitte le champ : la barre ne part pas sous lui, l'envoi a lieu au premier toucher.
    phone.get_by_role("button", name="Enregistrer l'intervention").tap()
    expect(phone.locator(".has-error").first).to_be_attached()


@pytest.mark.parametrize(("width", "height"), [(1280, 480), (820, 480), (440, 560)])
def test_a_question_opens_under_its_row_and_moves_no_button(new_context, width, height):
    page = new_context(viewport={"width": width, "height": height}).new_page()
    _login(page, "bureau.demo")
    family = f"Famille {_token()}"
    _family(page, family)
    row = page.locator(".stock-family-row", has_text=family)
    # Le bouton juste au-dessus du bas de l'écran (et des onglets du téléphone).
    row.locator("summary").evaluate(
        """(button) => {
          document.body.style.paddingBottom = '100vh';
          const place = button.getBoundingClientRect().bottom - window.innerHeight + 90;
          window.scrollBy({top: place, behavior: 'instant'});
        }"""
    )
    before = row.evaluate(ROW)
    row.locator("summary").click()
    page.wait_for_function(IN_REACH, arg=".stock-family-row details[open] .actions > *")
    after = row.evaluate(ROW)
    # À 3 px près : fermé, un bouton est posé sur une ligne de texte, avec sa petite marge.
    for old, new in zip(before["buttons"], after["buttons"], strict=True):
        assert new == pytest.approx(old, abs=3), (before, after)
    assert after["question"] == pytest.approx(after["inside"], abs=2)
