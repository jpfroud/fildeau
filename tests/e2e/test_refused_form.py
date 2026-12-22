"""Formulaire refusé (liste C2 : R26-1, R28-15, R49-1) : la page va au premier champ refusé, même
en bas de la page ; le message du haut dit combien d'éléments sont à corriger, chacun en lien vers
son champ."""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_planning import BASE_URL, _login

pytestmark = pytest.mark.e2e

INVALID = '[aria-invalid="true"]'


@pytest.mark.browser_context_args(viewport={"width": 440, "height": 956})
def test_a_refused_form_at_the_bottom_stops_on_its_first_field(page: Page):
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/reglages/jours-feries/")
    page.get_by_role("button", name="Ajouter la fermeture").click()
    form = page.locator("form.emp-short-form")
    refused = form.locator(f"input{INVALID}, select{INVALID}, textarea{INVALID}")
    expect(refused.first).to_be_focused()
    expect(refused.first).to_be_in_viewport()
    alert = form.get_by_role("alert")
    count = refused.count()
    word = "élément" if count == 1 else "éléments"
    expect(alert).to_contain_text(re.compile(rf"{count}\s{word} à corriger"))
    links = alert.get_by_role("link")
    expect(links).to_have_count(count)
    links.last.click()
    expect(refused.last).to_be_focused()
    expect(refused.last).to_be_in_viewport()
    # R13-2 : corrigé, le champ perd son message, son cadre et son lien.
    corrected = refused.last.get_attribute("id")
    page.keyboard.type("1")
    expect(form.locator(f"#{corrected}")).not_to_have_attribute("aria-invalid", "true")
    expect(form.locator(f"#{corrected}_error")).to_have_count(0)
    expect(links).to_have_count(count - 1)


@pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})
def test_an_empty_request_says_everything_and_reads_each_error(page: Page):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    kind = page.locator("#id_requester_kind")
    expect(kind).to_have_attribute("aria-invalid", "true")
    expect(kind).to_have_accessible_description("Choisissez le type de demandeur.")
    focused = page.locator(":focus")
    expect(focused).to_have_attribute("aria-invalid", "true")
    expect(focused).to_be_in_viewport()
    alert = page.get_by_role("alert").filter(has_text="L'intervention n'est pas enregistrée")
    expect(
        alert.get_by_role("link", name=re.compile("Choisissez le type de demandeur"))
    ).to_be_visible()
