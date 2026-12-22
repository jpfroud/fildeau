"""Boutons de la fiche du bureau et « Facturer » de « À facturer » (relecture de la PR 77).

Au téléphone, la fiche ne garde en haut que « Statut et facturation » et « Modifier », côte à
côte et de même largeur (l'un sous l'autre s'ils ne tiennent pas) ; le journal, le rapport et son
envoi sont dans la carte « Rapport », après le compte rendu. Sur ordinateur, la rangée du haut
reste entière. Dans « À facturer », « Facturer » ne couvre plus « Aucune heure » : il passe à la
ligne quand la durée ne lui laisse pas la place. Chaque passage crée sa propre intervention,
terminée sans heure (« Travail déjà fait »).
"""

import re
from datetime import date

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import REAL_LETTERS, new_request
from tests.e2e.test_create_once import (
    BASE_URL,
    NUMBER,
    ONE_LINE,
    _appointment_open,
    _label,
    _login,
    _long_day,
    _no_side_scroll,
    _request,
    _token,
)

pytestmark = pytest.mark.e2e

SCREENS = [
    pytest.param(
        "390", marks=pytest.mark.browser_context_args(viewport={"width": 390, "height": 844})
    ),
    pytest.param(
        "320", marks=pytest.mark.browser_context_args(viewport={"width": 320, "height": 640})
    ),
    pytest.param(
        "1280", marks=pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})
    ),
]
# Les boutons affichés d'un groupe, dans l'ordre : texte, position, et s'il est coupé.
BOXES = """(elements) => elements.filter((el) => el.getClientRects().length).map((el) => {
  const box = el.getBoundingClientRect();
  return {text: el.textContent.trim(), top: box.top, bottom: box.bottom, width: box.width,
          cut: el.scrollWidth > el.clientWidth + 1};
})"""


def _boxes(page: Page, selector: str) -> list[dict]:
    return page.eval_on_selector_all(selector, BOXES)


def _done_without_hours(page: Page) -> str:
    """Travail déjà fait aujourd'hui, sans durée comptée ni heure : « Aucune heure » à facturer."""
    new_request(page)
    token = _token()
    _request(page, token, f"Robinet d'essai {token}, réparé ce matin.")
    _appointment_open(page)
    today = date.today()
    page.get_by_label(_label("Premier jour")).fill(today.isoformat())
    expect(page.locator("#workers-day-hint")).to_contain_text(_long_day(today))
    page.locator("#workers-day input[name='workers']").first.check()
    page.get_by_label("Toute la journée", exact=True).check()
    page.get_by_label("Travail déjà fait").check()
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    return NUMBER.search(page.url).group(1)


def _sheet(page: Page, screen: str) -> None:
    send = page.get_by_role("button", name="Envoyer le rapport")
    expect(send).to_be_visible()  # montré par son script
    top = _boxes(page, ".sheet-actions > .button")
    assert not any(box["cut"] for box in top), top
    if screen == "1280":
        names = [
            "Statut et facturation",
            "Modifier",
            "Journal",
            "Rapport PDF",
            "Envoyer le rapport",
        ]
        assert [box["text"] for box in top] == names
        expect(page.locator(".phone-report")).to_be_hidden()
        return
    assert [box["text"] for box in top] == ["Statut et facturation", "Modifier"]
    first, second = top
    if abs(first["top"] - second["top"]) < 1:  # une rangée, à largeur égale
        assert abs(first["width"] - second["width"]) <= 1, top
    else:  # l'un sous l'autre, chacun sur toute la largeur
        assert screen == "320", top
        row = page.locator(".sheet-actions").bounding_box()
        assert second["top"] >= first["bottom"]
        assert all(abs(box["width"] - row["width"]) <= 1 for box in top), top
    card = page.locator(".phone-report")
    expect(card.get_by_role("heading", name="Rapport", exact=True)).to_be_visible()
    assert card.bounding_box()["y"] > page.locator("#compte-rendu").bounding_box()["y"]
    report = _boxes(page, ".phone-report .actions > .button")
    assert [box["text"] for box in report] == ["Envoyer le rapport", "Rapport PDF", "Journal"]
    assert not any(box["cut"] for box in report), report
    whole, pdf, journal = report
    assert abs(whole["width"] - card.locator(".actions").bounding_box()["width"]) <= 1
    assert pdf["top"] >= whole["bottom"]
    assert abs(pdf["top"] - journal["top"]) < 1 and abs(pdf["width"] - journal["width"]) <= 1


def _invoice_row(page: Page, screen: str, number: str) -> None:
    page.goto(f"{BASE_URL}/a-facturer/?q={number}")
    row = page.locator("tbody tr", has=page.get_by_role("link", name=number, exact=True))
    expect(row).to_have_count(1)
    duration = row.locator("td.num .ts-overrun")
    expect(duration).to_have_text("Aucune heure")
    page.evaluate(REAL_LETTERS)
    text = duration.bounding_box()
    cell = row.locator("td.num").bounding_box()
    button = row.get_by_role("link", name=re.compile("^Facturer")).bounding_box()
    # « Facturer » à côté de la durée ou dessous, jamais dessus ; le texte reste dans sa case.
    beside = button["x"] >= text["x"] + text["width"] - 0.5
    below = button["y"] >= text["y"] + text["height"] - 0.5
    assert beside or below, (text, button)
    assert text["x"] + text["width"] <= cell["x"] + cell["width"] + 0.5, (text, cell)
    if screen != "1280":
        assert duration.evaluate(ONE_LINE) == 1
    if screen == "390":
        assert beside, (text, button)  # côte à côte : une rangée de moins par carte (lot L8)
    if screen == "320":
        # La durée ne laisse pas la place du bouton : il passe à la ligne, le texte reste entier.
        assert button["y"] >= cell["y"] + cell["height"] - 0.5, (cell, button)
    _no_side_scroll(page)


@pytest.mark.parametrize("screen", SCREENS)
def test_sheet_buttons_and_the_invoice_button_keep_their_place(page: Page, screen: str):
    _login(page, "bureau.demo")
    number = _done_without_hours(page)
    page.goto(f"{BASE_URL}/interventions/{number}/")
    _sheet(page, screen)
    _no_side_scroll(page)
    _invoice_row(page, screen, number)


def test_on_the_phone_planifier_takes_its_own_row(new_context):
    """Une intervention à planifier : « Planifier » sur toute la largeur, puis les deux autres
    côte à côte (choix de la session t1, à défaut de maquette de la fiche au téléphone)."""
    page = new_context(viewport={"width": 390, "height": 844}).new_page()
    _login(page, "bureau.demo")
    new_request(page)
    token = _token()
    _request(page, token, f"Joint d'essai {token} à changer.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    top = _boxes(page, ".sheet-actions > .button")
    assert [box["text"] for box in top] == ["Planifier", "Statut et facturation", "Modifier"]
    plan, status, edit = top
    row = page.locator(".sheet-actions").bounding_box()
    assert abs(plan["width"] - row["width"]) <= 1
    assert status["top"] >= plan["bottom"]
    assert abs(status["top"] - edit["top"]) < 1 and abs(status["width"] - edit["width"]) <= 1
