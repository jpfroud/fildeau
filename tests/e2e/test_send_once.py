"""Une page de formulaire qui revient à l'écran après un retour en arrière (D-566).

Le navigateur peut rendre une page telle qu'il l'a gardée, sans la redemander au serveur :
l'événement ``pageshow`` dit alors ``persisted``. Déjà envoyée, elle porte un jeton qui a servi :
elle se recharge et en prend un neuf, et une nouvelle saisie s'enregistre. Jamais envoyée, ou quand
la réponse s'est perdue, elle garde la saisie et son jeton.

Chromium ne garde pas nos pages (« no-store »), et Playwright coupe ce cache. L'essai laisse donc la
page de l'envoi à l'écran (le serveur enregistre, la réponse ne mène nulle part), puis déclenche
l'événement comme le ferait le navigateur. Le retour en arrière ordinaire, où la page est
redemandée, est essayé tel quel.

Même serveur et mêmes comptes fictifs que tests/e2e/test_field.py ; chaque passage invente ses
propres saisies.
"""

import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import Page, Route, expect

from tests.e2e.shell import type_duration
from tests.e2e.test_chat import _compose, _create_group, _send
from tests.e2e.test_field import _field_url, _menu, _message, _posts, _send_error
from tests.e2e.test_planning import _label, _login
from tests.e2e.test_signed_report import _lose_response
from tests.e2e.test_stabilisation import _phone, _planned_today, _token

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
# Rend la page à l'écran et dit aussitôt si elle part se recharger : l'interface « navigation » de
# Chromium signale un départ au moment même où il est demandé, sans rien attendre.
SHOW_AGAIN = """(persisted) => {
  let reloads = false;
  navigation.addEventListener("navigate", () => { reloads = true; }, { once: true });
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted }));
  return reloads;
}"""

pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _send_token(page: Page):
    return page.locator("input[name=token]")


def _keep_page(route: Route) -> None:
    """Le serveur enregistre ; la page de l'envoi reste à l'écran, dans l'état où le navigateur
    la garderait : HTMX a reçu où aller, ou l'envoi ordinaire est parti."""
    answer = route.fetch(max_redirects=0)
    if "hx-redirect" in answer.headers:
        route.fulfill(response=answer, headers={**answer.headers, "hx-redirect": "#"})
    else:
        assert answer.status == 302
        route.fulfill(status=204)


def test_a_field_form_sent_comes_back_with_a_fresh_token(new_context):
    """Au terrain, les formulaires partent par HTMX (D-040)."""
    word = _token()
    number = _planned_today(new_context, word)
    phone = _phone(new_context)
    phone.goto(_field_url(number, "materiel/"))
    article = phone.get_by_label(_label("Article"))
    send = phone.get_by_role("button", name="Ajouter le matériel")
    lines = phone.locator(".entry-noted li")

    def fill(name: str) -> str:
        phone.get_by_label(_label("Quantité")).fill("1")
        article.fill(f"{name} {word}")
        return _send_token(phone).input_value()

    def kept(name: str, token: str) -> None:
        expect(article).to_have_value(f"{name} {word}")
        expect(_send_token(phone)).to_have_value(token)

    # Jamais envoyée : ni l'ouverture normale, ni le retour en arrière ne la rechargent.
    token = fill("Joint")
    for persisted in (False, True):
        assert not phone.evaluate(SHOW_AGAIN, persisted)
    kept("Joint", token)

    # Réponse perdue : la saisie reste aussi. Changée puis renvoyée, elle n'est pas enregistrée ;
    # le message le dit, et la page qu'il nomme montre la première.
    _posts(phone, "/materiel/", _lose_response)
    send.click()
    expect(_send_error(phone)).to_contain_text("l'enregistrement n'est pas confirmé")
    assert not phone.evaluate(SHOW_AGAIN, True)
    kept("Joint", token)
    phone.unroute_all()
    assert fill("Vanne") == token
    send.click()
    _message(
        phone,
        "Déjà enregistré : votre premier envoi était bien arrivé. Si vous avez changé quelque "
        "chose depuis, ouvrez « Matériel », vérifiez et ajoutez ce qui manque.",
    )
    _menu(phone, "Matériel", "Matériel")
    expect(lines).to_have_count(1)
    expect(lines).to_contain_text(f"Joint {word}")

    # Envoyée, puis rendue par le navigateur : elle se recharge, vide, avec un jeton neuf.
    token = fill("Vanne")
    _posts(phone, "/materiel/", _keep_page)
    send.click()
    expect(phone).to_have_url(re.compile("#$"))
    assert not phone.evaluate(SHOW_AGAIN, False)
    assert phone.evaluate(SHOW_AGAIN, True)
    expect(_send_token(phone)).not_to_have_value(token)
    expect(article).to_have_value("")
    expect(send).to_be_enabled()
    expect(lines).to_have_count(2)
    phone.unroute_all()
    fill("Siphon")
    send.click()
    _message(phone, "Matériel ajouté.")
    expect(phone.locator("#etat-materiel")).to_have_text("3 lignes")

    # Retour en arrière ordinaire : la page est redemandée, la nouvelle saisie s'enregistre.
    phone.go_back()
    expect(phone.get_by_role("heading", name="Matériel", exact=True)).to_be_visible()
    fill("Collier")
    send.click()
    _message(phone, "Matériel ajouté.")
    expect(phone.locator("#etat-materiel")).to_have_text("4 lignes")


def test_an_ordinary_form_sent_comes_back_with_a_fresh_token(new_context):
    """Les heures supplémentaires et l'entrée au dépôt partent par un envoi ordinaire. Ici, la page
    à l'écran répond à un envoi refusé : elle est redemandée, cet envoi n'est pas répété."""
    today = datetime.now(ZoneInfo("Europe/Zurich")).date()
    notes = [f"Colonne {_token()}", f"Vanne {_token()}"]
    phone = _phone(new_context)
    phone.goto(f"{BASE_URL}/profil/heures/supplementaires/")
    remark = phone.get_by_label(_label("Remarque (facultatif)"))
    send = phone.get_by_role("button", name="Noter les heures")

    def fill(note: str, minutes: str = "15") -> str:
        phone.get_by_label(_label("Jour")).fill(today.isoformat())
        type_duration(phone, "Durée", "", minutes)
        remark.fill(note)
        return _send_token(phone).input_value()

    token = fill(notes[0], "1")
    send.click()
    expect(phone.locator(".errors")).to_contain_text("Rien n'est enregistré")
    assert not phone.evaluate(SHOW_AGAIN, True)  # refusée : la saisie est à corriger
    expect(remark).to_have_value(notes[0])
    assert fill(notes[0]) == token
    _posts(phone, "/supplementaires/", _keep_page)
    with phone.expect_response(lambda answer: answer.request.method == "POST"):
        send.click()
    assert phone.evaluate(SHOW_AGAIN, True)
    expect(_send_token(phone)).not_to_have_value(token)
    expect(remark).to_have_value("")

    phone.unroute_all()
    fill(notes[1])
    send.click()
    _message(phone, f"Heures supplémentaires notées : 15 min le {today:%d.%m.%Y}.")
    for note in notes:  # les deux sont notées ; rien ne reste de ce passage
        entry = phone.locator(".ts-overtime-list > li", has_text=note)
        entry.locator("summary").click()
        entry.get_by_role("button", name=re.compile("^Confirmer le retrait")).click()
        _message(phone, "Heures supplémentaires retirées.")
        expect(entry).to_have_class("is-removed")  # lisibles, barrées (D-841)


def test_a_form_without_a_token_comes_back_as_it_was(new_context):
    """Rien à renouveler : une demande de congé garde sa saisie."""
    phone = _phone(new_context)
    phone.goto(f"{BASE_URL}/profil/conges/nouvelle/")
    remark = phone.get_by_label(_label("Remarque (facultatif)"))
    remark.fill("Voyage")
    _posts(phone, "/nouvelle/", lambda route: route.fulfill(status=204))  # rien n'est enregistré
    with phone.expect_response(lambda answer: answer.request.method == "POST"):
        phone.get_by_role("button", name="Envoyer la demande").click()
    assert not phone.evaluate(SHOW_AGAIN, True)
    expect(remark).to_have_value("Voyage")


def test_a_discussion_keeps_the_message_being_written(page: Page):
    """Elle envoie sans quitter la page et reçoit un jeton neuf à chaque message (spec 012) : le
    retour en arrière ne la recharge pas."""
    _login(page, "bureau.demo")
    # Un groupe sans autre membre : aucun message non lu ne reste dans le menu d'un compte que les
    # autres parcours regardent.
    _create_group(page, f"Brouillon {_token()}")
    token = _send_token(page).input_value()
    _send(page, "Premier message")
    expect(_send_token(page)).not_to_have_value(token)
    _compose(page).fill("Message commencé")
    assert not page.evaluate(SHOW_AGAIN, True)
    expect(_compose(page)).to_have_value("Message commencé")
