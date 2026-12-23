"""Liste C2 (R25-12, R43-6) : réseau coupé ou session finie au moment d'enregistrer un formulaire
envoyé sans HTMX : la page reste, avec sa saisie et une phrase ; rien n'est perdu. Un champ plein le
dit (P44-1)."""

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


def test_the_phrase_is_above_the_buttons_at_the_desk_too(page: Page):
    """D-662 : sur les deux colonnes du bureau aussi, « Pas de réseau » se lit juste au-dessus des
    boutons, sans descendre dans la page."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    save = page.get_by_role("button", name="Enregistrer l'intervention")
    page.context.set_offline(True)
    save.click()
    phrase = page.get_by_role("alert").filter(has_text="Pas de réseau")
    expect(phrase).to_be_in_viewport()
    line, buttons = phrase.bounding_box(), save.bounding_box()
    assert line["y"] + line["height"] <= buttons["y"] + 1
    page.context.set_offline(False)


@PHONE
def test_an_open_session_sends_the_form_as_before(page: Page):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    with page.expect_response(lambda r: r.request.method == "POST" and "/nouvelle/" in r.url):
        page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page.locator(".send-check")).to_have_count(0)


@PHONE
def test_a_full_field_says_how_many_letters_it_takes(page: Page):
    """P44-1, D-667 : l'objet s'arrête à 80 lettres et le dit sous lui, au lieu de couper un mot en
    silence ; la phrase part dès qu'une place se libère et revient avec la personne ; un NPA, un
    téléphone ou une recherche ne disent rien."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    subject = page.locator("#id_subject")
    note = page.locator("#id_subject + .limit-note")
    subject.press_sequentially("a" * 79)
    expect(note).to_have_text("")
    help_top = page.locator("#id_subject_helptext").bounding_box()["y"]
    subject.press_sequentially("bc")
    expect(subject).to_have_value("a" * 79 + "b")
    expect(note).to_have_text("80 lettres au plus.")
    # Sous le champ, au-dessus de son aide ; vide, elle ne prenait aucune place.
    line = note.bounding_box()
    box = subject.bounding_box()
    assert line["y"] >= box["y"] + box["height"]
    assert page.locator("#id_subject_helptext").bounding_box()["y"] >= help_top + line["height"]
    subject.press("Backspace")
    expect(note).to_have_text("")
    subject.press("c")
    page.locator("#id_description").focus()
    expect(note).to_have_text("80 lettres au plus.")
    code = page.locator("#id_postal_code")
    code.press_sequentially("12345678901")
    expect(page.locator("#id_postal_code + .limit-note")).to_have_count(0)
    # Dans une rangée alignée, la phrase d'un champ ne couvre pas l'aide ni ne déborde.
    number = page.locator("#id_number")
    number.press_sequentially("1" * 21)
    expect(page.locator("#id_number + .limit-note")).to_have_text("20 lettres au plus.")
    sideways = "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    assert page.evaluate(sideways) <= 0
