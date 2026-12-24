"""« Envoyer le rapport » dans le navigateur (rang 9 du plan des manques, D-469).

Sans partage de fichiers (navigateur d'ordinateur sans partage), le rapport est téléchargé et le
message prérempli s'ouvre ; avec le partage, le PDF lui est donné. Dans les deux cas, l'envoi est
noté au journal de l'intervention, et la fiche en garde la date (R20-1). Le partage du système est
simulé : l'essai ne l'ouvre pas. Chaque passage crée un travail déjà fait, avec son compte rendu :
l'envoi ne se propose qu'alors (R20-2).
"""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_billing import _detail
from tests.e2e.test_field import DESKTOP, PHONE
from tests.e2e.test_planning import BASE_URL, _login
from tests.e2e.test_sheet_buttons import done_with_a_report

pytestmark = pytest.mark.e2e
DOWNLOADED = "Rapport téléchargé : joignez-le au message qui s'ouvre."
WITHOUT_SHARE = "delete Navigator.prototype.canShare; delete Navigator.prototype.share;"
WITH_SHARE = """
Navigator.prototype.canShare = function (data) {
  return Boolean(data && data.files && data.files.length);
};
Navigator.prototype.share = function (data) {
  var file = data.files[0];
  window.sharedReport = {name: file.name, type: file.type, size: file.size, title: data.title};
  return Promise.resolve();
};
"""


def _kept(page: Page, number: str) -> None:
    """La fiche garde l'envoi : tout de suite, puis page rechargée."""
    line = page.locator("[data-report-sent]:visible")
    expect(line).to_contain_text("Rapport envoyé le ")
    _detail(page, number)
    expect(line).to_contain_text("Rapport envoyé le ")


def _journal(page: Page, number: str, noted: str) -> None:
    page.goto(f"{BASE_URL}/interventions/{number}/journal/")
    expect(page.get_by_text("Rapport envoyé").first).to_be_visible()
    expect(page.get_by_text(noted).first).to_be_visible()


@pytest.mark.parametrize("viewport", [PHONE, DESKTOP], ids=["390", "1280"])
def test_without_sharing_the_report_is_downloaded_for_a_message(new_context, viewport):
    context = new_context(viewport=viewport, accept_downloads=True)
    context.add_init_script(WITHOUT_SHARE)
    page = context.new_page()
    _login(page, "bureau.demo")
    number = done_with_a_report(page)
    _detail(page, number)
    with page.expect_download() as started:
        page.get_by_role("button", name="Envoyer le rapport").click()
    assert started.value.suggested_filename == f"rapport-{number}.pdf"
    expect(page.locator("[data-send-report-status]:visible")).to_have_text(
        f"{DOWNLOADED} Ouvrir le message"
    )
    _kept(page, number)
    _journal(page, number, "par un message")


def test_with_sharing_the_pdf_is_given_to_the_share(new_context):
    context = new_context(viewport=PHONE)
    context.add_init_script(WITH_SHARE)
    page = context.new_page()
    _login(page, "bureau.demo")
    number = done_with_a_report(page)
    _detail(page, number)
    page.get_by_role("button", name="Envoyer le rapport").click()
    expect(page.locator("[data-send-report-status]:visible")).to_have_text("Rapport partagé.")
    shared = page.evaluate("window.sharedReport")
    assert shared["name"] == f"rapport-{number}.pdf"
    assert shared["type"] == "application/pdf"
    assert shared["size"] > 1000
    assert shared["title"].startswith("Rapport d'intervention, ")
    _kept(page, number)
    _journal(page, number, "par le partage")


def test_a_signed_out_page_never_shares_the_login_page(new_context):
    """Revue GStack (I1) : la session terminée dans un autre onglet, le PDF demandé devient la page
    de connexion ; rien n'est partagé ni noté, la page dit de la recharger."""
    context = new_context(viewport=PHONE)
    context.add_init_script(WITH_SHARE)
    page = context.new_page()
    _login(page, "bureau.demo")
    number = done_with_a_report(page)
    _detail(page, number)
    context.clear_cookies()
    page.get_by_role("button", name="Envoyer le rapport").click()
    expect(page.locator("[data-send-report-status]:visible")).to_have_text(
        "Le rapport n'a pas pu être préparé. Ouvrir la dernière version"
    )
    assert page.evaluate("window.sharedReport") is None


def test_a_cut_journal_request_is_not_called_a_failure(new_context):
    """R20-4 : sans partage, la note part avant le message ; coupée en chemin, aucun faux avis."""
    context = new_context(viewport=PHONE)
    context.add_init_script(WITHOUT_SHARE)
    page = context.new_page()
    _login(page, "bureau.demo")
    number = done_with_a_report(page)
    _detail(page, number)
    page.route("**/rapport/envoye/", lambda route: route.abort())
    with page.expect_request("**/rapport/envoye/") as noted:
        page.get_by_role("button", name="Envoyer le rapport").click()
    assert noted.value.method == "POST"
    expect(page.locator("[data-send-report-status]:visible")).to_have_text(
        f"{DOWNLOADED} Ouvrir le message"
    )


def test_a_send_the_journal_did_not_note_is_said(new_context):
    """Revue GStack (I1) : le partage fait, la note au journal refusée ; la page le dit."""
    context = new_context(viewport=PHONE)
    context.add_init_script(WITH_SHARE)
    page = context.new_page()
    _login(page, "bureau.demo")
    number = done_with_a_report(page)
    _detail(page, number)
    page.route("**/rapport/envoye/", lambda route: route.fulfill(status=500, body=""))
    page.get_by_role("button", name="Envoyer le rapport").click()
    expect(page.locator("[data-send-report-status]:visible")).to_have_text(
        "Rapport partagé. L'envoi n'a pas pu être noté au journal."
    )


NEVER = "() => new Promise(() => {})"


def test_a_journal_that_never_answers_never_blocks_the_page(new_context):
    """R20-T1 : l'état est dit tout de suite, le message se rouvre d'un geste, le bouton revient."""
    context = new_context(viewport=PHONE)
    context.add_init_script(WITHOUT_SHARE)
    page = context.new_page()
    _login(page, "bureau.demo")
    number = done_with_a_report(page)
    _detail(page, number)
    page.route("**/rapport/envoye/", lambda route: None)
    button = page.get_by_role("button", name="Envoyer le rapport")
    button.click()
    status = page.locator("[data-send-report-status]:visible")
    expect(status).to_contain_text(DOWNLOADED)
    expect(status.get_by_role("link", name="Ouvrir le message")).to_have_attribute(
        "href", re.compile("^mailto:")
    )
    expect(button).to_be_enabled(timeout=10_000)


def test_a_share_that_never_ends_gives_the_button_back(new_context):
    """R20-T1 : la feuille de partage ne rend pas la main ; la page, si."""
    context = new_context(viewport=PHONE)
    context.add_init_script(WITH_SHARE + f"Navigator.prototype.share = {NEVER};")
    page = context.new_page()
    _login(page, "bureau.demo")
    number = done_with_a_report(page)
    _detail(page, number)
    button = page.get_by_role("button", name="Envoyer le rapport")
    button.click()
    expect(button).to_be_disabled()
    expect(button).to_be_enabled(timeout=25_000)
    expect(page.locator("[data-send-report-status]")).to_have_text(["", ""])
