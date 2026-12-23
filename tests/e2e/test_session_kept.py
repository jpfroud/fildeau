"""Liste C2, R58-5 : la session finit pendant une saisie. La page reste et dit « Votre session est
finie. Votre saisie est gardée sur cet appareil. » ; « Se reconnecter » mène à la connexion, puis
la même page remet la saisie, au même compte seulement (sessionStorage, pas d'onglet à ouvrir)."""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_field import _field_url
from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, _label, _login
from tests.e2e.test_signed_report import _touch_phone
from tests.e2e.test_stabilisation import _planned_today, _token

pytestmark = pytest.mark.e2e

PHONE = {"width": 375, "height": 812}
ENDED = "Votre session est finie. Votre saisie est gardée sur cet appareil."
BACK = "Votre saisie a été gardée : relisez-la, puis enregistrez."
KEPT = "Votre saisie a été gardée."


def _sign_in(page: Page, username: str) -> None:
    expect(page).to_have_url(re.compile(r"/connexion/\?next="))
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(DEMO_PASSWORD)
    page.get_by_role("button", name="Se connecter").click()


def test_the_field_report_is_kept_and_given_back_after_signing_in(new_context):
    """Le compte rendu (HTMX) : la session finit pendant la frappe, rien ne se perd."""
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    phone.goto(_field_url(number, "compte-rendu/"))
    report = phone.get_by_label(_label("Compte rendu"))
    report.fill("Joint changé, plus de fuite.")
    address = phone.url

    phone.context.clear_cookies()  # la session finit ; la page reste ouverte
    phone.get_by_role("button", name="Enregistrer le compte rendu").click()
    expect(phone.get_by_role("alert").filter(has_text=ENDED)).to_be_visible()
    expect(report).to_have_value("Joint changé, plus de fuite.")
    expect(phone).to_have_url(address)

    phone.get_by_role("button", name="Se reconnecter").click()
    _sign_in(phone, "technicien.demo")
    expect(phone).to_have_url(address)
    expect(phone.get_by_role("status").filter(has_text=BACK)).to_be_visible()
    expect(phone.get_by_label(_label("Compte rendu"))).to_have_value("Joint changé, plus de fuite.")


def test_another_account_signing_in_sees_nothing_kept(new_context):
    context = new_context(viewport=PHONE)
    page = context.new_page()
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    description = page.get_by_label(_label("Description de la demande"))
    description.fill("Fuite gardée pour le même compte")

    context.clear_cookies()
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page.get_by_role("alert").filter(has_text=ENDED)).to_be_visible()
    page.get_by_role("button", name="Se reconnecter").click()
    _sign_in(page, "direction.demo")
    expect(page).to_have_url(f"{BASE_URL}/interventions/nouvelle/")
    expect(page.get_by_label(_label("Description de la demande"))).to_have_value("")
    expect(page.locator(".send-kept")).to_have_count(0)
    kept = page.evaluate(
        "Object.keys(sessionStorage).filter((key) => key.startsWith('fildeau-saisie:')).length"
    )
    assert kept == 0


def test_a_search_once_signed_out_opens_the_sign_in_page_and_comes_back(new_context):
    """R58-6, D-722 : les propositions se demandent pendant la frappe. Session finie, la page de
    connexion s'ouvre entière, jamais dans la liste des propositions ; puis la saisie revient."""
    context = new_context(viewport=PHONE)
    page = context.new_page()
    _login(page, "bureau.demo")
    address = f"{BASE_URL}/interventions/nouvelle/"
    page.goto(address)
    page.get_by_label(_label("Description de la demande")).fill("Fuite pendant la recherche")

    context.clear_cookies()
    page.get_by_label(_label("Rue")).press_sequentially("Rue", delay=60)
    _sign_in(page, "bureau.demo")
    expect(page).to_have_url(address)
    expect(page.get_by_role("status").filter(has_text=KEPT)).to_be_visible()
    expect(page.get_by_label(_label("Description de la demande"))).to_have_value(
        "Fuite pendant la recherche"
    )
    expect(page.get_by_label(_label("Rue"))).to_have_value(re.compile("^R"))


def test_input_kept_more_than_an_hour_ago_is_dropped(new_context):
    context = new_context(viewport=PHONE)
    page = context.new_page()
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    page.get_by_label(_label("Description de la demande")).fill("Fuite gardée trop longtemps")
    context.clear_cookies()
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    page.get_by_role("button", name="Se reconnecter").click()
    # Sur la page de connexion, la saisie gardée prend deux heures.
    aged = page.evaluate(
        """() => Object.keys(sessionStorage)
          .filter((key) => key.startsWith('fildeau-saisie:'))
          .map((key) => {
            const kept = JSON.parse(sessionStorage.getItem(key));
            kept.at -= 2 * 3600 * 1000;
            sessionStorage.setItem(key, JSON.stringify(kept));
            return key;
          }).length"""
    )
    assert aged == 1
    _sign_in(page, "bureau.demo")
    expect(page).to_have_url(f"{BASE_URL}/interventions/nouvelle/")
    expect(page.get_by_label(_label("Description de la demande"))).to_have_value("")
    expect(page.locator(".send-kept")).to_have_count(0)
