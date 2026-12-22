"""Liste C2 (R25-12, R43-6) : réseau coupé ou session finie au moment d'enregistrer un formulaire
envoyé sans HTMX : la page reste, avec sa saisie et une phrase ; rien n'est perdu."""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_planning import BASE_URL, _login

pytestmark = pytest.mark.e2e

TEXT = "Fuite essai réseau coupé"
PHONE = pytest.mark.browser_context_args(viewport={"width": 375, "height": 812})


@PHONE
def test_the_form_stays_with_its_input_offline_or_signed_out(page: Page):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    description = page.get_by_label(re.compile(r"^Description de la demande\s*:?$"))
    description.fill(TEXT)
    save = page.get_by_role("button", name="Enregistrer l'intervention")

    page.context.set_offline(True)
    save.click()
    expect(page.get_by_role("alert").filter(has_text="Pas de réseau")).to_be_visible()
    expect(description).to_have_value(TEXT)
    expect(page).to_have_url(f"{BASE_URL}/interventions/nouvelle/")

    page.context.set_offline(False)
    page.context.clear_cookies()
    save.click()
    expect(page.get_by_role("alert").filter(has_text="Votre session est finie")).to_be_visible()
    expect(page.get_by_role("alert").filter(has_text="Pas de réseau")).to_have_count(0)
    expect(description).to_have_value(TEXT)
    expect(page).to_have_url(f"{BASE_URL}/interventions/nouvelle/")


@PHONE
def test_an_open_session_sends_the_form_as_before(page: Page):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    with page.expect_response(lambda r: r.request.method == "POST" and "/nouvelle/" in r.url):
        page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page.locator(".send-check")).to_have_count(0)
