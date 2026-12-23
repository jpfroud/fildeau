"""Formulaire refusé (liste C2 : R26-1, R28-15, R49-1, P43-5, R06-9) : la page va au premier champ
refusé, même en bas de la page ; le message du haut dit combien d'éléments sont à corriger, chacun
en lien vers son champ."""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_billing import TECHNICIAN, _detail, _plan, _today
from tests.e2e.test_desktop_lists import _bon
from tests.e2e.test_field import PHONE, _field_url
from tests.e2e.test_planning import BASE_URL, _login, _new_request
from tests.e2e.test_stabilisation import _planned_today, _token
from tests.e2e.test_worksite_photos import _png, _site
from tests.e2e.test_worksites import _label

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


@pytest.mark.browser_context_args(viewport={"width": 375, "height": 740})
def test_a_refused_addition_goes_to_its_message(page: Page):
    """P43-5 : « Corriger les heures » et « Corriger le matériel » au téléphone : un ajout refusé
    amène à son premier champ refusé, en lien dans le message du haut."""
    _login(page, "bureau.demo")
    number = _new_request(page, _token())
    # Planifiée avec un technicien : les heures s'ajoutent pour une personne prévue.
    _plan(page, number, slot="Matin", check=[TECHNICIAN], day=_today())
    for link, button in (
        ("Ajouter des heures", "Ajouter les heures"),
        ("Ajouter du matériel", "Ajouter le matériel"),
    ):
        _detail(page, number)
        page.get_by_role("link", name=link, exact=True).click()
        if link == "Ajouter des heures":
            page.get_by_label(_label("Jour")).fill("")  # proposé d'avance (D-841)
        page.get_by_role("button", name=button).click()
        focused = page.locator(":focus")
        expect(focused).to_be_in_viewport()
        assert focused.evaluate("e => Boolean(e.closest('[aria-invalid=\"true\"]'))")
        expect(page.get_by_role("alert").get_by_role("link").first).to_be_attached()


@pytest.mark.browser_context_args(viewport={"width": 1440, "height": 900})
def test_a_choice_in_a_table_clears_both_red_messages(page: Page):
    """R06-9 : « Rattacher à une intervention » envoyé sans choix, puis une intervention choisie :
    les deux messages rouges partent."""
    _login(page, "bureau.demo")
    _bon(page, _token())
    page.get_by_role("button", name="Rattacher le bon").click()
    form = page.locator("form.intake-form")
    alert = form.get_by_role("alert")
    expect(alert).to_contain_text("Le bon n'est pas rattaché")
    group = form.locator("fieldset.intake-pick")
    expect(group.locator("#demande-error")).to_have_text("Choisissez l'intervention.")
    expect(alert.get_by_role("link")).to_have_count(1)
    group.get_by_role("radio").first.check()
    expect(alert).to_have_count(0)
    expect(group.locator("#demande-error")).to_have_count(0)
    expect(group).not_to_have_attribute("aria-invalid", "true")


def test_a_new_photo_leaves_the_refused_one_signalled(page: Page):
    """Une photo de plus ne fait pas partir le message d'une photo refusée encore dans la liste
    (règle de ``photo_pick.js``) ; la retirer, si."""
    sheet = _site(page)
    page.goto(f"{sheet}observations/nouvelle/")
    gallery = page.get_by_label(_label("Choisir des photos"))
    fake = {"name": "abimee.png", "mimeType": "image/png", "buffer": b"%PDF-1.4 rien d'une photo"}
    gallery.set_input_files(files=[_png("mur", 40), fake])
    expect(page.get_by_text("2 photos choisies")).to_be_visible()
    page.get_by_label(_label("Votre observation")).fill("Mur humide derrière la colonne")
    page.get_by_role("button", name="Enregistrer l'observation").click()
    error = page.locator("#id_gallery_error")
    expect(error).to_contain_text("abimee.png")
    gallery.set_input_files(files=[_png("sol", 24)])
    expect(page.get_by_text("3 photos choisies")).to_be_visible()
    expect(error).to_contain_text("abimee.png")
    expect(page.locator("#id_gallery")).to_have_attribute("aria-invalid", "true")
    page.get_by_role("button", name="Retirer la photo 2").click()
    expect(error).to_have_count(0)


def test_the_end_page_drops_each_message_once_corrected(new_context):
    """R60-6, R13-2 : la preuve choisie autrement, plus rien de rouge ne reste, ni en haut ni sous
    le choix."""
    number = _planned_today(new_context, _token())
    page = new_context(viewport=PHONE).new_page()
    _login(page, "technicien.demo")
    page.goto(_field_url(number, "terminer/"))
    page.get_by_role("button", name="Terminer et envoyer le rapport").click()
    links = page.locator("a.error-link")
    expect(links).to_have_count(2)
    page.get_by_label("Intervention terminée", exact=True).check()
    expect(links).to_have_count(1)
    page.get_by_label("Client absent", exact=True).check()
    expect(links).to_have_count(0)
    expect(page.locator(INVALID)).to_have_count(0)
    expect(page.locator(".errorlist:visible")).to_have_count(0)
