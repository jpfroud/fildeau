"""Plusieurs contacts sur place, et bexio depuis les chantiers, dans un vrai navigateur (demandes du
client du 30.12.2026, D-871, D-872). Chaque passage invente ses noms ; rien n'est planifié, rien ne
gêne les autres essais. 320 px avec le pire cas fixe (« W » puis 29 « m »).
"""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import new_request
from tests.e2e.test_create_once import (
    BASE_URL,
    _login,
    _request,
    _server_configured,  # noqa: F401 - fixture automatique du serveur des tests E2E
    _token,
)
from tests.e2e.test_worksites import WIDE, _accessible, _create, _no_horizontal_scroll

pytestmark = pytest.mark.e2e

SIZES = [
    pytest.param(
        size,
        marks=pytest.mark.browser_context_args(viewport={"width": size[0], "height": size[1]}),
    )
    for size in ((320, 700), (440, 956), (1920, 1080))
]
SHEET = re.compile(r"/interventions/\d{4}-\d{4,}/$")


def _add(page: Page, number: int, name: str, phone: str, role: str) -> None:
    contacts = page.locator("#contact-sur-place")
    contacts.locator("details.more-contact:not([open]) > summary:visible").click()
    field = page.locator(f"#id_contact{number}_name")
    expect(field).to_be_focused()
    field.fill(name)
    page.locator(f"#id_contact{number}_phone").fill(phone)
    group = contacts.get_by_role("group", name=f"Rôle du contact {number}")
    group.get_by_label(role, exact=True).check()


@pytest.mark.parametrize("size", SIZES)
def test_three_contacts_then_one_less(page: Page, size):
    token = _token()
    _login(page, "bureau.demo")
    new_request(page)
    _request(page, token, f"Essai de plusieurs contacts {token}.")
    box = page.locator("#id_contact_is_requester")
    box.uncheck()
    page.locator("#id_contact_name").fill(f"Premier {token}")
    expect(page.locator("#id_contact2_name")).to_be_hidden()
    _add(page, 2, f"{WIDE} {token}", "+41 79 000 72 02", "Occupant")
    _add(page, 3, f"Troisième {token}", "079 000 72 03", "Autre")
    assert _no_horizontal_scroll(page)
    _accessible(page)
    page.get_by_role("button", name=re.compile("^Enregistrer")).click()
    expect(page).to_have_url(SHEET)
    lines = page.locator(".contact-line")
    expect(lines).to_have_count(3)
    expect(lines.nth(1)).to_contain_text("Occupant")
    expect(lines.nth(2)).to_contain_text(f"Troisième {token}")
    assert _no_horizontal_scroll(page)
    _accessible(page)

    page.get_by_role("link", name="Modifier", exact=True).click()
    second = page.locator("#picker-contact2")
    expect(second).to_contain_text(token)
    page.get_by_label("Retirer le contact 2").check()
    expect(second).to_be_hidden()
    # Le troisième reste à l'écran, avec sa personne.
    expect(page.locator("#picker-contact3")).to_contain_text(f"Troisième {token}")
    assert _no_horizontal_scroll(page)
    page.get_by_role("button", name=re.compile("^Enregistrer")).click()
    expect(page).to_have_url(SHEET)
    expect(lines).to_have_count(2)


@pytest.mark.browser_context_args(java_script_enabled=False)
def test_without_script_a_contact_can_still_be_added(page: Page):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    name = page.locator("#id_contact2_name")
    expect(name).to_be_hidden()
    page.locator("details.more-contact > summary").first.click()
    expect(name).to_be_visible()
    page.get_by_label("Retirer le contact 2").check()
    expect(name).to_be_hidden()


@pytest.mark.parametrize("size", SIZES)
def test_bexio_opens_beside_a_deposit_being_written(page: Page, size):
    """Un autre onglet, et ce qui est écrit reste ; rien ne part vers bexio pendant l'essai."""
    page.context.route("https://office.bexio.com/**", lambda route: route.abort())
    _login(page, "bureau.demo")
    token = _token()
    _create(page, token, f"Villa {token}")
    link = page.locator("#suivi-financier").get_by_role("link", name=re.compile("^Facturer"))
    expect(link).to_have_attribute("target", "_blank")
    page.get_by_role("link", name="Ajouter un acompte").click()
    amount = page.locator("#id_amount")
    amount.fill("1250.50")
    aid = page.locator("aside.form-aid")
    with page.context.expect_page() as opened:
        aid.get_by_role("link", name=re.compile("^Facturer")).click()
    opened.value.close()
    expect(amount).to_have_value("1250.50")
    assert _no_horizontal_scroll(page)
    _accessible(page)
