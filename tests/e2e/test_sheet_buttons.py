"""Boutons de la fiche du bureau et « Facturer » de « À facturer » (relecture de la PR 77).

Au téléphone, la fiche montre d'abord le rendez-vous, le lieu et le contact, puis ses boutons :
« Facturer » (ou « Annuler l'intervention ») et « Modifier », côte à côte et de même largeur (l'un
sous l'autre s'ils ne tiennent pas), « Planifier » au-dessus quand il y est ; « Urgence » vient
après (R-133). Le journal, le rapport et son envoi sont dans la carte « Rapport », après le compte
rendu. Sur ordinateur, la rangée reste entière ; dès 1280 px, au-dessus de deux colonnes
(décision 29). Dans « À facturer », « Facturer » ne couvre plus « Aucune heure » : dans le tableau,
il passe à la ligne quand la durée ne lui laisse pas la place ; au téléphone, il reste à côté de la
carte commune des listes (R-131) ou dessous. Chaque passage crée sa propre intervention,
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
        "440", marks=pytest.mark.browser_context_args(viewport={"width": 440, "height": 956})
    ),
    pytest.param(
        "1280", marks=pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})
    ),
]
# Les boutons affichés d'un groupe, dans l'ordre : texte, position, et s'il est coupé.
BOXES = """(elements) => elements.filter((el) => el.getClientRects().length).map((el) => {
  const box = el.getBoundingClientRect();
  return {text: el.textContent.trim().replace(/\\s+/g, " "), top: box.top, bottom: box.bottom,
          left: box.left, right: box.right, width: box.width,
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


def done_with_a_report(page: Page) -> str:
    """Le même, avec un compte rendu : son rapport peut partir (R20-2, D-699)."""
    number = _done_without_hours(page)
    page.goto(f"{BASE_URL}/interventions/{number}/compte-rendu/")
    page.get_by_label("Compte rendu").fill("Robinet d'essai réparé, joint neuf.")
    page.get_by_role("button", name="Enregistrer le compte rendu").click()
    expect(page).to_have_url(NUMBER)
    return number


def _sheet(page: Page, screen: str) -> None:
    send = page.get_by_role("button", name="Envoyer le rapport")
    expect(send).to_be_visible()  # montré par son script
    top = _boxes(page, ".sheet-actions > .button")
    assert not any(box["cut"] for box in top), top
    if screen == "1280":
        assert [box["text"] for box in top] == ["Facturer", "Modifier"]
        _after_the_main_buttons(page, top, ["Rapport PDF", "Envoyer le rapport", "Journal"])
        expect(page.locator(".phone-report")).to_be_hidden()
        return
    assert [box["text"] for box in top] == ["Facturer", "Modifier"]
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


def _after_the_main_buttons(page: Page, main: list[dict], names: list[str]) -> list[dict]:
    """Relecture du 22.12.2026 : « Rapport PDF », « Envoyer le rapport » et « Journal », plus
    discrets, d'un bloc sur une rangée, après les boutons principaux (à côté ou dessous)."""
    tools = _boxes(page, ".sheet-tools > .button")
    assert [box["text"] for box in tools] == names
    assert not any(box["cut"] for box in tools), tools
    assert len({round(box["top"]) for box in tools}) == 1, tools
    last = main[-1]
    beside = abs(tools[0]["top"] - last["top"]) < 1 and tools[0]["left"] > last["right"]
    assert beside or tools[0]["top"] >= last["bottom"], (main, tools)
    return tools


def _invoice_card(page: Page, number: str) -> None:
    """Au téléphone, la carte commune des listes (R-131) : « Durée à facturer : aucune heure »
    dans la carte, « Facturer » à côté ou dessous, jamais dessus."""
    card = page.locator("td.iv-cell", has=page.locator(f"a[href$='/interventions/{number}/']"))
    expect(card).to_have_count(1)
    duration = card.locator(".ts-overrun")
    expect(duration).to_have_text("aucune heure")
    assert duration.evaluate(ONE_LINE) == 1
    text = duration.bounding_box()
    row = page.locator("tbody", has=card)  # une intervention par groupe (recette, R21-8)
    button = row.get_by_role("link", name=re.compile("^Facturer")).bounding_box()
    beside = button["x"] >= text["x"] + text["width"] - 0.5
    below = button["y"] >= text["y"] + text["height"] - 0.5
    assert beside or below, (text, button)
    # La carte prend toute la largeur de la rangée, comme dans les autres listes (t1 n° 22) :
    # l'état et la flèche au bord droit, même avec une adresse courte ; « Facturer » dessous, à
    # droite. Sur un petit téléphone (moins de 384 px), l'objet prend toute la largeur et l'état
    # passe dessous (recette, R22-12).
    box = card.bounding_box()
    frame = row.bounding_box()
    assert box["width"] >= frame["width"] - 3, (box, frame)
    assert button["y"] >= box["y"] + box["height"] - 0.5, (box, button)
    assert button["x"] + button["width"] >= frame["x"] + frame["width"] - 24, (button, frame)
    state = card.locator(".iv-state").bounding_box()
    if page.viewport_size["width"] < 384:
        title = card.locator(".iv-title").bounding_box()
        assert state["y"] >= title["y"] + title["height"] - 0.5, (state, title)
    else:
        assert state["x"] + state["width"] >= frame["x"] + frame["width"] - 64, (state, frame)
    _no_side_scroll(page)


def _invoice_row(page: Page, screen: str, number: str) -> None:
    page.goto(f"{BASE_URL}/a-facturer/?q={number}")
    if screen != "1280":
        _invoice_card(page, number)
        return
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
    _no_side_scroll(page)


@pytest.mark.parametrize("screen", SCREENS)
def test_sheet_buttons_and_the_invoice_button_keep_their_place(page: Page, screen: str):
    _login(page, "bureau.demo")
    number = done_with_a_report(page)
    page.goto(f"{BASE_URL}/interventions/{number}/")
    _sheet(page, screen)
    _no_side_scroll(page)
    _invoice_row(page, screen, number)


def test_on_the_phone_planifier_takes_its_own_row(new_context):
    """Une intervention à planifier : « Planifier » puis « Modifier », chacun sur toute la
    largeur, puis « Annuler l'intervention », plus discret, sur sa propre ligne (choix de la
    session t1 ; décision 29)."""
    page = new_context(viewport={"width": 390, "height": 844}).new_page()
    _login(page, "bureau.demo")
    new_request(page)
    token = _token()
    _request(page, token, f"Joint d'essai {token} à changer.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    top = _boxes(page, ".sheet-actions > .button")
    assert [box["text"] for box in top] == ["Planifier", "Modifier"]
    row = page.locator(".sheet-actions").bounding_box()
    assert all(abs(box["width"] - row["width"]) <= 1 for box in top), top
    cancel = page.locator(".sheet-actions > .sheet-cancel")
    expect(cancel).to_have_text("Annuler l'intervention")
    box = cancel.bounding_box()
    assert box["y"] >= top[-1]["bottom"] and box["height"] >= 44, (top, box)


def _top(page: Page, selector: str) -> float:
    return page.locator(selector).first.bounding_box()["y"]


def test_on_the_phone_the_facts_come_first_then_the_buttons_then_the_urgency(new_context):
    """Relecture de l'iPhone (R-133) : le rendez-vous, le lieu et le contact d'abord, puis les
    boutons, puis « Urgence », au bouton rouge seulement pour une urgence ; une carte vide tient
    en une ligne avec « Ajouter » (décision 29)."""
    page = new_context(viewport={"width": 390, "height": 844}).new_page()
    _login(page, "bureau.demo")
    new_request(page)
    token = _token()
    _request(page, token, f"Siphon d'essai {token} bouché.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    expect(page.get_by_role("heading", level=1)).to_contain_text(f"Siphon d'essai {token} bouché")
    facts = [_top(page, f"dt:text-is('{name}')") for name in ("Rendez-vous", "Lieu")]
    buttons = _top(page, ".sheet-actions")
    urgency = _top(page, ".urg-box")
    assert facts == sorted(facts) and facts[-1] < buttons < urgency
    expect(page.locator(".urg-box .urg-send")).to_have_count(0)
    for card in page.locator(".sheet-empty").all():
        text = card.locator("p").bounding_box()
        add = card.get_by_role("link").bounding_box()
        # Sur une ligne : le texte et « Ajouter » à la même hauteur.
        assert abs((text["y"] + text["height"] / 2) - (add["y"] + add["height"] / 2)) < 4
    _no_side_scroll(page)


@pytest.mark.parametrize("width", [1024, 1280, 1440])
def test_two_columns_from_1280(new_context, width: int):
    """Décision 29 (G7) : dès 1280 px, les faits et l'urgence à gauche, le travail fait et les
    pièces jointes à droite, sous la rangée des boutons ; une seule colonne avant."""
    page = new_context(viewport={"width": width, "height": 900}).new_page()
    _login(page, "bureau.demo")
    new_request(page)
    token = _token()
    _request(page, token, f"Vanne d'essai {token} grippée.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    facts = page.locator(".sheet-facts").bounding_box()
    work = page.locator(".sheet-work").bounding_box()
    buttons = page.locator(".sheet-buttons").bounding_box()
    if width < 1280:
        assert work["y"] >= facts["y"] + facts["height"]
    else:
        assert abs(work["y"] - facts["y"]) < 1 and work["x"] >= facts["x"] + facts["width"]
        assert buttons["y"] + buttons["height"] <= facts["y"]
    _no_side_scroll(page)


def _planned(page: Page, subject: str = "") -> str:
    """Intervention planifiée aujourd'hui, toute la journée, avec un intervenant."""
    new_request(page)
    token = _token()
    _request(page, token, f"Vanne d'essai {token} à changer.")
    if subject:
        page.locator("#id_subject").fill(subject.format(token=token))
    _appointment_open(page)
    today = date.today()
    page.get_by_label(_label("Premier jour")).fill(today.isoformat())
    expect(page.locator("#workers-day-hint")).to_contain_text(_long_day(today))
    page.locator("#workers-day input[name='workers']").first.check()
    page.get_by_label("Toute la journée", exact=True).check()
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    return NUMBER.search(page.url).group(1)


@pytest.mark.parametrize("width", [1280, 1440])
def test_at_the_desk_the_main_buttons_come_first_then_the_report_then_cancel(new_context, width):
    """Relecture du 22.12.2026 : « Changer le rendez-vous », « Marquer « Terminée » »,
    « Modifier » ; puis, plus discrets, « Rapport PDF » et « Journal » (« Envoyer le rapport »
    attend un passage fini, R20-2) ; « Annuler l'intervention » en dernier, à part, au bout à
    droite."""
    page = new_context(viewport={"width": width, "height": 800}).new_page()
    _login(page, "bureau.demo")
    _planned(page)
    expect(page.get_by_role("button", name="Envoyer le rapport")).to_have_count(0)
    main = _boxes(page, ".sheet-actions > .button")
    names = ["Changer le rendez-vous", "Marquer « Terminée »", "Modifier"]
    assert [box["text"] for box in main] == names
    assert len({round(box["top"]) for box in main}) == 1, main
    tools = _after_the_main_buttons(page, main, ["Rapport PDF", "Journal"])
    cancel = page.locator(".sheet-actions > .sheet-cancel")
    expect(cancel).to_have_text("Annuler l'intervention")
    box = cancel.bounding_box()
    row = page.locator(".sheet-actions").bounding_box()
    assert box["y"] >= tools[0]["top"] - 1, (tools, box)  # en dernier
    assert abs(box["x"] + box["width"] - (row["x"] + row["width"])) <= 1, (row, box)  # à droite
    _no_side_scroll(page)


# Un titre de 60 signes (relecture du 22.12.2026).
LONG_TITLE = "Robinet d'arrêt grippé sous l'évier de la cuisine : {token}"
HEAD = """() => {
  const box = (el) => el.getBoundingClientRect();
  const text = (el) => { const r = document.createRange(); r.selectNodeContents(el);
                         return r.getClientRects()[0]; };
  const title = document.querySelector('.page-head > .sheet-title');
  return {back: box(document.querySelector('.page-head > .back')), title: box(title),
          words: text(title.querySelector('span')),
          number: text(document.querySelector('.page-head > .head-number')),
          size: title.querySelector('span').textContent.length};
}"""


@pytest.mark.parametrize("width", [320, 440, 1280])
def test_a_long_title_stays_beside_the_back_button(new_context, width):
    """« ‹ », l'icône et le titre sur une même rangée, le titre sur plusieurs lignes ; au
    téléphone, le numéro dessous, aligné sur le début du titre ; au bureau, à sa droite."""
    page = new_context(viewport={"width": width, "height": 900}).new_page()
    _login(page, "bureau.demo")
    _planned(page, LONG_TITLE)
    head = page.evaluate(HEAD)
    back, title, words, number = head["back"], head["title"], head["words"], head["number"]
    assert head["size"] == 60, head
    # Le haut de « ‹ » et celui du titre se recouvrent : une même rangée.
    assert back["top"] < title["bottom"] and title["top"] < back["bottom"], head
    assert title["left"] >= back["right"], head
    if width < 768:
        assert number["top"] >= title["bottom"] - 1, head
        assert abs(number["left"] - words["left"]) <= 2, head
    else:
        assert number["left"] >= title["right"] - 1, head
        assert number["top"] < title["bottom"] and title["top"] < number["bottom"], head
    _no_side_scroll(page)
