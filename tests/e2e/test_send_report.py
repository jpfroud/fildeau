"""« Envoyer le rapport » dans le navigateur (rang 9 du plan des manques, D-469).

Sans partage de fichiers (navigateur d'ordinateur sans partage), le rapport est téléchargé et le
message prérempli s'ouvre ; avec le partage, le PDF lui est donné. Dans les deux cas, l'envoi est
noté au journal de l'intervention. Le partage du système est simulé : l'essai ne l'ouvre pas.
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_billing import _detail, _token
from tests.e2e.test_field import DESKTOP, PHONE
from tests.e2e.test_planning import BASE_URL, _login, _new_request

pytestmark = pytest.mark.e2e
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
    number = _new_request(page, _token())
    _detail(page, number)
    with page.expect_download() as started:
        page.get_by_role("button", name="Envoyer le rapport").click()
    assert started.value.suggested_filename == f"rapport-{number}.pdf"
    expect(page.locator("[data-send-report-status]:visible")).to_have_text(
        "Rapport téléchargé : joignez-le au message qui s'ouvre."
    )
    _journal(page, number, "par un message")


def test_with_sharing_the_pdf_is_given_to_the_share(new_context):
    context = new_context(viewport=PHONE)
    context.add_init_script(WITH_SHARE)
    page = context.new_page()
    _login(page, "bureau.demo")
    number = _new_request(page, _token())
    _detail(page, number)
    page.get_by_role("button", name="Envoyer le rapport").click()
    expect(page.locator("[data-send-report-status]:visible")).to_have_text("Rapport partagé.")
    shared = page.evaluate("window.sharedReport")
    assert shared["name"] == f"rapport-{number}.pdf"
    assert shared["type"] == "application/pdf"
    assert shared["size"] > 1000
    assert shared["title"] == f"Rapport de l'intervention {number}"
    _journal(page, number, "par le partage")


def test_a_signed_out_page_never_shares_the_login_page(new_context):
    """Revue GStack (I1) : la session terminée dans un autre onglet, le PDF demandé devient la page
    de connexion ; rien n'est partagé ni noté, la page dit de la recharger."""
    context = new_context(viewport=PHONE)
    context.add_init_script(WITH_SHARE)
    page = context.new_page()
    _login(page, "bureau.demo")
    number = _new_request(page, _token())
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
    number = _new_request(page, _token())
    _detail(page, number)
    page.route("**/rapport/envoye/", lambda route: route.abort())
    with page.expect_request("**/rapport/envoye/") as noted:
        page.get_by_role("button", name="Envoyer le rapport").click()
    assert noted.value.method == "POST"
    expect(page.locator("[data-send-report-status]:visible")).to_have_text(
        "Rapport téléchargé : joignez-le au message qui s'ouvre."
    )


def test_a_send_the_journal_did_not_note_is_said(new_context):
    """Revue GStack (I1) : le partage fait, la note au journal refusée ; la page le dit."""
    context = new_context(viewport=PHONE)
    context.add_init_script(WITH_SHARE)
    page = context.new_page()
    _login(page, "bureau.demo")
    number = _new_request(page, _token())
    _detail(page, number)
    page.route("**/rapport/envoye/", lambda route: route.fulfill(status=500, body=""))
    page.get_by_role("button", name="Envoyer le rapport").click()
    expect(page.locator("[data-send-report-status]:visible")).to_have_text(
        "Rapport partagé. L'envoi n'a pas pu être noté au journal."
    )
