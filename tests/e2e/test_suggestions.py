"""Champs à propositions au clavier, et fermeture de leurs listes (P43-3, R05-7, R05-8, D-740).

Avant : la flèche ne faisait rien, et Entrée enregistrait l'intervention avec « Régie Pl » et « Rue
du Pl » ajoutés au répertoire ; une liste restait ouverte sous le champ d'avant. Même serveur et
mêmes comptes fictifs que tests/e2e/test_requests.py ; chaque passage invente ses noms.
"""

import re
import secrets
import string

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import new_request
from tests.e2e.test_requests import (
    BASE_URL,
    NUMBER,
    VIEWPORTS,
    _accessible,
    _label,
    _login,
    _no_horizontal_scroll,
    _server_configured,  # noqa: F401 - fixture automatique du serveur des tests E2E
)

pytestmark = pytest.mark.e2e
ACTIVE = re.compile(r"\bactive\b")
DESK = pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})
NAME = "Nom ou raison sociale"
TOP = "node => Math.round(node.getBoundingClientRect().top)"


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _known(page: Page, token: str, number: str) -> None:
    """Une régie, un immeuble, un logement et son occupant, par une première intervention."""
    new_request(page)
    page.get_by_label(_label(NAME)).fill(f"Régie Essai {token}")
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"Chemin {token}")
    page.get_by_label(_label("N°")).fill(number)
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("2e")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill("App. 21")
    page.locator("#id_contact_name").fill(f"Camille {token}{number}")
    page.get_by_label(_label("Description de la demande")).fill("Robinet d'essai qui goutte.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)


def _stays(page: Page) -> None:
    """La page n'est pas partie : ni intervention, ni bandeau rouge."""
    expect(page).to_have_url(re.compile(r"/interventions/nouvelle/$"))
    expect(page.locator("div.errors")).to_have_count(0)


@DESK
def test_a_line_is_taken_with_the_keyboard_and_enter_never_sends_the_page(page: Page):
    token = _token()
    _login(page, "bureau.demo")
    for number in ("3", "5"):
        _known(page, token, number)
    new_request(page)

    # Demandeur : Entrée sans ligne choisie ne fait rien, Échap ferme, la flèche rouvre et choisit.
    name = page.get_by_label(_label(NAME))
    name.fill(f"essai {token}")
    line = page.locator("#suggest-requester .suggestion")
    expect(line).to_have_count(1)
    name.press("Enter")
    expect(name).to_be_focused()
    _stays(page)
    name.press("Escape")
    expect(line).to_be_hidden()
    name.press("ArrowDown")
    expect(line).to_have_class(ACTIVE)
    expect(line).to_have_id(name.get_attribute("aria-activedescendant"))
    expect(name).to_be_focused()
    _accessible(page)
    name.press("Enter")
    picker = page.locator("#picker-requester")
    expect(picker).to_contain_text(f"Régie Essai {token}")
    expect(picker.get_by_role("button", name=re.compile("^Changer"))).to_be_focused()
    _stays(page)

    # Adresse : deux immeubles ; les flèches font le tour, dans les deux sens.
    street = page.get_by_label(_label("Rue"))
    street.fill(f"chemin {token}")
    lines = page.locator("#suggest-building .suggestion")
    expect(lines).to_have_count(2)
    for key, chosen in (("ArrowDown", 0), ("ArrowDown", 1), ("ArrowDown", 0), ("ArrowUp", 1)):
        street.press(key)
        expect(lines.nth(chosen)).to_have_class(ACTIVE)
        expect(page.locator("#suggest-building .suggestion.active")).to_have_count(1)
    street.press("Enter")
    building = page.locator("#picker-building")
    expect(building).to_contain_text(f"Chemin {token} 5")

    # Le lieu connu s'atteint aussi avec Tab ; depuis « Étage », la flèche, et son occupant suit.
    expect(building.get_by_role("button", name=re.compile("^Changer"))).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.locator("#suggest-location .suggestion")).to_be_focused()
    floor = page.get_by_label(_label("Étage"))
    floor.fill("2")
    floor.press("ArrowDown")
    floor.press("Enter")
    expect(page.locator("#picker-location")).to_contain_text("App. 21, étage 2")
    expect(page.locator("#picker-contact")).to_contain_text(f"Camille {token}5")
    _stays(page)

    # Client d'un chantier : le même script.
    page.goto(f"{BASE_URL}/chantiers/nouveau/")
    client = page.get_by_label(_label(NAME))
    client.fill(f"essai {token}")
    expect(line).to_have_count(1)
    client.press("ArrowDown")
    client.press("Enter")
    expect(picker).to_contain_text(f"Régie Essai {token}")
    expect(page).to_have_url(re.compile(r"/chantiers/nouveau/$"))


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_a_list_closes_when_the_next_field_is_reached(page: Page, screen: str):
    token = _token()
    _login(page, "bureau.demo")
    _known(page, token, "7")
    new_request(page)
    contact, phone = page.locator("#id_contact_name"), page.locator("#id_contact_phone")
    people = page.locator("#suggest-contact .suggestion")
    contact.fill(f"camille {token}")
    expect(people).to_have_count(1)
    phone.click()
    expect(people).to_be_hidden()
    # De retour dans son champ, la liste revient ; un clic plus bas n'est pas perdu quand elle part.
    contact.click()
    expect(people).to_be_visible()
    role = page.get_by_role("radio", name="Concierge", exact=True)
    role.click()
    expect(role).to_be_checked()
    expect(people).to_be_hidden()

    # Réponse lente, arrivée après le départ : la liste ne s'ouvre pas sous le champ suivant.
    held = []
    slow = re.compile("/suggestions/personnes/")
    page.route(slow, held.append)
    with page.expect_request(slow):
        contact.fill(token)
    phone.focus()
    with page.expect_response(slow):
        held[0].continue_()
    expect(people).to_have_count(1)
    expect(people).to_be_hidden()
    page.unroute(slow)

    # Une liste repliée au-dessus du champ ne le déplace pas sous le doigt.
    name, call = page.get_by_label(_label(NAME)), page.locator("#id_requester_phone")
    known = page.locator("#suggest-requester .suggestion")
    name.fill(f"essai {token}")
    expect(known).to_have_count(1)
    page.evaluate("window.scrollTo(0, 120)")
    before = call.evaluate(TOP)
    call.evaluate("node => node.focus({ preventScroll: true })")
    expect(known).to_be_hidden()
    assert abs(call.evaluate(TOP) - before) <= 2

    # « Lieux connus de cet immeuble… » part avec sa liste (R05-8).
    page.get_by_label(_label("Rue")).fill(f"chemin {token}")
    page.locator("#suggest-building .suggestion").click()
    sentence = page.get_by_text("Lieux connus de cet immeuble")
    expect(sentence).to_be_visible()
    page.get_by_role("radio", name="Partie commune").check()
    expect(sentence).to_be_visible()
    page.get_by_label("Emplacement", exact=True).fill("Local à skis")
    expect(page.locator("#suggest-location .suggestion")).to_have_count(0)
    expect(sentence).to_be_hidden()
    assert _no_horizontal_scroll(page)
