"""Liste C2, R10-3, R13-1, R01-16 (avec R58-5) : la saisie d'un formulaire revient quand la page
est rechargée ou rouverte, avec « Votre saisie a été gardée. » et « Effacer » ; la signature aussi,
tant que l'onglet vit ; tout s'efface dès que le serveur a enregistré."""

import re
from datetime import date

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import new_request
from tests.e2e.test_create_once import _appointment_open, _long_day
from tests.e2e.test_field import _field_url, _message
from tests.e2e.test_planning import BASE_URL, _label, _login, _new_request
from tests.e2e.test_requests import _choose
from tests.e2e.test_signed_report import _sign, _strokes, _touch_phone
from tests.e2e.test_stabilisation import _planned_today, _token

pytestmark = pytest.mark.e2e

KEPT = "Votre saisie a été gardée."
SIGNER = "Nom de la personne qui signe"


def _kept(page: Page):
    return page.get_by_role("status").filter(has_text=KEPT)


class _Stored(int):
    """Nombre de saisies gardées ; leurs clés et leur état « envoyé » en cas d'échec."""

    def __new__(cls, page: Page):
        kept = page.evaluate(
            """() => Object.keys(sessionStorage).filter((key) => key.startsWith('fildeau-saisie:'))
                .map((key) => key.split('#').slice(-2).join('#') + ' sent='
                    + JSON.parse(sessionStorage.getItem(key)).sent)"""
        )
        made = super().__new__(cls, len(kept))
        made.kept = kept
        return made

    def __repr__(self) -> str:
        return f"{int(self)} {self.kept}"


def _stored(page: Page) -> _Stored:
    return _Stored(page)


def test_the_report_comes_back_and_goes_once_saved(new_context):
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    phone.goto(_field_url(number, "compte-rendu/"))
    report = phone.get_by_label(_label("Compte rendu"))
    report.fill("Joint changé, plus de fuite.")

    # Page rechargée (comme par l'iPhone après un appel) : le texte revient, et le dit.
    phone.reload()
    expect(_kept(phone)).to_be_visible()
    expect(report).to_have_value("Joint changé, plus de fuite.")
    # « Effacer » : la page redevient celle que le serveur a donnée.
    _kept(phone).get_by_role("button", name="Effacer").click()
    expect(report).to_have_value("")
    expect(_kept(phone)).to_have_count(0)
    assert _stored(phone) == 0

    # Un lien suivi (le logo, « ‹ »), puis retour : la saisie revient.
    report.fill("Vanne à commander.")
    phone.goto(f"{BASE_URL}/")
    phone.goto(_field_url(number, "compte-rendu/"))
    expect(_kept(phone)).to_be_visible()
    expect(report).to_have_value("Vanne à commander.")

    # Enregistré par le serveur (retour à la fiche) : plus rien de gardé, la page rouverte montre ce
    # que le serveur a enregistré.
    phone.get_by_role("button", name="Enregistrer le compte rendu").click()
    _message(phone, "Compte rendu enregistré.")
    assert _stored(phone) == 0
    phone.goto(_field_url(number, "compte-rendu/"))
    expect(phone.locator("main")).to_contain_text("Vanne à commander.")
    expect(phone.locator(".send-kept")).to_have_count(0)
    assert _stored(phone) == 0


def test_the_signature_and_the_choices_stay_while_the_tab_lives(new_context):
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    phone.goto(_field_url(number, "terminer/"))
    phone.get_by_label("Intervention terminée", exact=True).check()
    _sign(phone)
    phone.get_by_label(_label(SIGNER)).fill("Client Exemple")
    signed = _strokes(phone)
    assert signed

    phone.reload()
    expect(_kept(phone)).to_be_visible()
    expect(phone.get_by_label("Intervention terminée", exact=True)).to_be_checked()
    expect(phone.get_by_label("Le client signe", exact=True)).to_be_checked()
    expect(phone.get_by_label(_label(SIGNER))).to_have_value("Client Exemple")
    pad = phone.locator("[data-signature]")
    expect(pad).to_have_attribute("data-signature-ready", "")
    expect(pad).to_have_class(re.compile(r"\bis-signed\b"))
    assert _strokes(phone) == signed

    _kept(phone).get_by_role("button", name="Effacer").click()
    expect(phone.get_by_label(_label(SIGNER))).to_have_value("")
    expect(phone.get_by_label("Intervention terminée", exact=True)).not_to_be_checked()
    assert _strokes(phone) == []
    assert _stored(phone) == 0


def test_one_message_at_a_time(new_context):
    """R10-10 : « Pas de réseau » fait partir la confirmation d'avant."""
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    phone.goto(_field_url(number, "compte-rendu/"))
    phone.locator("button.phrase-choice").first.click()
    _message(phone, "Phrase ajoutée au compte rendu.")
    phone.context.set_offline(True)
    try:
        phone.locator("button.phrase-choice").first.click()
        expect(phone.get_by_text(re.compile(r"^Pas de réseau"))).to_be_visible()
        expect(phone.locator("ul.messages li.success")).to_have_count(0)
    finally:
        phone.context.set_offline(False)


def test_a_new_intervention_comes_back_whole_after_the_menu_and_back(page: Page):
    """R05-1 : le demandeur, l'immeuble et le lieu choisis reviennent, comme le texte."""
    token = _token()
    _login(page, "bureau.demo")
    _new_request(page, token)  # répertoire : la régie, l'immeuble et le logement existent
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Planning {token}")
    _choose(page, "requester", f"Régie Planning {token}")
    page.get_by_label(_label("Rue")).fill(f"Rue {token}")
    _choose(page, "building", f"Rue {token}")
    _choose(page, "location", "App. 12")
    expect(page.locator("#picker-location.chosen")).to_be_visible()
    page.get_by_label(_label("Description de la demande")).fill("Fuite sous l'évier.")
    _appointment_open(page)
    today = date.today()
    page.get_by_label(_label("Premier jour")).fill(today.isoformat())
    expect(page.locator("#workers-day-hint")).to_contain_text(_long_day(today))
    page.locator("#workers-day input[name='workers']").first.check()
    address = page.url

    page.goto(f"{BASE_URL}/")  # quittée, puis « Retour »
    page.go_back()
    expect(page).to_have_url(address)
    expect(_kept(page)).to_be_visible()
    expect(page.get_by_label(_label("Description de la demande"))).to_have_value(
        "Fuite sous l'évier."
    )
    expect(page.locator("#picker-requester.chosen")).to_contain_text(f"Régie Planning {token}")
    # Le choix revient sans ouvrir de liste de propositions (core/suggestions.js, D-740).
    expect(page.locator("#suggest-requester li:visible")).to_have_count(0)
    expect(page.locator("#picker-building.chosen")).to_contain_text(f"Rue {token}")
    expect(page.locator("#picker-location.chosen")).to_contain_text("App. 12")
    # La journée des intervenants revient avec son premier jour (chargée à part).
    expect(page.get_by_label(_label("Premier jour"))).to_have_value(today.isoformat())
    expect(page.locator("#workers-day-hint")).to_contain_text(_long_day(today))
    expect(page.locator("#workers-day input[name='workers']").first).to_be_checked()

    # « Effacer » : la page redevient celle que le serveur a donnée.
    _kept(page).get_by_role("button", name="Effacer").click()
    expect(page.get_by_label(_label("Description de la demande"))).to_have_value("")
    expect(page.locator("#picker-building.chosen")).to_have_count(0)
    expect(page.get_by_label(_label("Premier jour"))).to_have_value("")
    assert _stored(page) == 0


def test_a_late_list_never_brings_back_what_was_saved(page: Page):
    """Une liste de propositions qui arrive pendant l'envoi ne garde pas de nouveau ce qui part :
    « Nouvelle intervention » se rouvre vide."""
    token = _token()
    _login(page, "bureau.demo")
    _new_request(page, token)  # répertoire : la régie est connue, la liste a une ligne
    new_request(page)
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"Rue {token}")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Description de la demande")).fill("Fuite sous l'évier.")
    # La page note elle-même que la liste est arrivée avant son départ : une fois l'envoi parti,
    # Playwright ne lit plus un élément avant la page suivante.
    page.evaluate(
        """document.addEventListener("htmx:load", (event) => {
          if (event.target.closest("#suggest-requester")) sessionStorage.setItem("essai", "liste");
        })"""
    )
    lists, sent = [], []
    page.route(re.compile("/suggestions/demandeurs/"), lists.append)
    page.route(
        re.compile("/interventions/nouvelle/$"),
        lambda route: sent.append(route) if route.request.method == "POST" else route.continue_(),
    )
    with page.expect_request(re.compile("/suggestions/demandeurs/")):
        page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Planning {token}")
    with page.expect_request(lambda request: request.method == "POST"):
        page.get_by_role("button", name="Enregistrer l'intervention").click()
    with page.expect_response(re.compile("/suggestions/demandeurs/")) as answer:
        lists[0].continue_()
    answer.value.finished()
    sent[0].continue_()
    expect(page).to_have_url(re.compile(r"/interventions/\d{4}-\d{4,}/$"))
    assert page.evaluate("sessionStorage.getItem('essai')") == "liste"
    assert _stored(page) == 0
    new_request(page)
    expect(page.locator(".send-kept")).to_have_count(0)
    expect(page.get_by_label(_label("Description de la demande"))).to_have_value("")
