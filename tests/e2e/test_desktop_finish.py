"""Bureau et tablette : finitions (passe bureau, troisième correction, D-363 et suivantes).

Discussion (G5) : au bureau, la barre du haut (recherche, cloche, compte) flotte à droite.
Seul l'en-tête de la conversation reste à côté d'elle ; les messages et la zone d'écriture
reprennent toute la colonne (56 rem au plus).

Boîtes lues dans le navigateur, avec les polices de la CI (plus larges que celles du poste).
Même serveur et mêmes comptes fictifs que tests/e2e/test_access.py.
"""

import pytest
from playwright.sync_api import Browser, expect

from tests.e2e.test_chat import (
    DESK_FIELD,
    TECHNICIAN,
    _browser,
    _create_group,
    _no_csp_violation,
    _read_by_the_technician,
    _send,
    _token,
)

pytestmark = pytest.mark.e2e

# Largeurs de la conversation : celle qu'elle doit avoir (la colonne, 56 rem au plus), celles de
# la liste des messages et de la zone d'écriture, et la place de l'en-tête et de la barre du haut.
CHAT = """() => {
  const box = (selector) => document.querySelector(selector).getBoundingClientRect();
  const main = document.querySelector('main.content');
  const style = getComputedStyle(main);
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
  const room = main.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  return {
    expected: Math.min(56 * rem, room),
    thread: box('.chat-thread').width,
    compose: box('.chat-compose').width,
    head: box('.chat-head').top,
    topbar: box('.topbar').bottom,
  };
}"""


def test_a_conversation_uses_the_whole_column_beside_the_top_bar(browser: Browser):
    """G5 du relevé (D-363) : de 1024 à 1440 px, les messages et la zone d'écriture prennent
    toute la colonne au lieu de se ranger à côté de la barre du haut (404 px pour écrire à
    1024 px), avant et après un premier message ; l'en-tête reste à côté de la barre."""
    token = _token()
    with _browser(browser, "bureau.demo", viewport={"width": 1024, "height": 768}) as office:
        url = _create_group(office, f"Colonne {token}", TECHNICIAN)
        for message in ("", f"Premier message {token}"):
            if message:
                _send(office, message)
            for width, height in ((1024, 768), (1280, 800), (1440, 900)):
                office.set_viewport_size({"width": width, "height": height})
                office.goto(url)
                boxes = office.evaluate(CHAT)
                note = f"{width} × {height} : {boxes}"
                assert boxes["thread"] >= boxes["expected"] - 1, f"messages rétrécis — {note}"
                assert boxes["compose"] >= boxes["expected"] - 1, f"saisie rétrécie — {note}"
                assert boxes["head"] < boxes["topbar"], f"en-tête sous la barre du haut — {note}"

    # Le technicien lit le message : aucun « non lu » ne reste aux essais suivants (son menu et son
    # accueil, test_shell et test_home_phone).
    with _browser(browser, "technicien.demo") as phone:
        phone.goto(url)
        expect(phone.get_by_text(f"Premier message {token}")).to_be_visible()
        phone.reload()
        menu = phone.locator("#site-nav")
        expect(menu.get_by_role("link", name="Groupes de discussion", exact=True)).to_be_visible()


# Place de l'en-tête de la conversation et de la barre du haut (TAB-G16, D-587).
HEAD = """() => {
  const head = document.querySelector('.chat-head').getBoundingClientRect();
  const topbar = document.querySelector('.topbar').getBoundingClientRect();
  return {top: head.top, right: head.right, barLeft: topbar.left, barBottom: topbar.bottom};
}"""


def test_a_short_conversation_rests_the_field_at_the_bottom_of_the_screen(browser: Browser):
    """TAB-G16 (D-587) : de 1024 à 1440 px, tablette couchée comprise (1180 px), le champ d'une
    conversation courte se pose en bas de l'écran, à 0,75 rem comme quand il reste collé en
    lisant, sans faire défiler la page ; l'en-tête reste à côté de la barre du haut, sans passer
    dessous."""
    token = _token()
    name = f"Champ {token}"
    with _browser(browser, "bureau.demo", viewport={"width": 1024, "height": 768}) as office:
        url = _create_group(office, name, TECHNICIAN)
        _send(office, f"Un seul message {token}")
        for width, height in ((1024, 768), (1180, 820), (1280, 800), (1440, 900)):
            office.set_viewport_size({"width": width, "height": height})
            office.goto(url)
            seen, head = office.evaluate(DESK_FIELD), office.evaluate(HEAD)
            note = f"{width} × {height} : {seen} {head}"
            assert abs(seen["gap"] - seen["expected"]) <= 1, f"champ loin du bas — {note}"
            assert seen["overflow"] <= 0 and seen["scroll"] == 0, f"la page défile — {note}"
            assert head["top"] < head["barBottom"], f"en-tête sous la barre — {note}"
            assert head["right"] <= head["barLeft"], f"en-tête sous la barre — {note}"
        _no_csp_violation(office)
    _read_by_the_technician(browser, url, name)
