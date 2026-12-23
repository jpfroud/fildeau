"""Le client signe au doigt sur « Rapport d'intervention » (F1, US1, T017 ; D-192, D-194).

Même serveur et mêmes comptes fictifs que tests/e2e/test_field.py ; chaque passage invente
ses propres demandes. Le doigt est simulé par des événements tactiles du navigateur (protocole
DevTools), comme sur un vrai téléphone de 390 × 844 : la zone trace, la page ne défile pas.
"""

import json
import os
import re

import pytest
from playwright.sync_api import Page, Route, expect

from tests.e2e.shell import REAL_LETTERS
from tests.e2e.test_field import PHONE, _field_url, _message, _posts, _send_error
from tests.e2e.test_planning import _accessible, _label, _login, _no_horizontal_scroll
from tests.e2e.test_stabilisation import _planned_today, _token

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
LANDSCAPE = {"width": PHONE["height"], "height": PHONE["width"]}
SIGNER = "Camille Exemple"
SEND = "Terminer et envoyer le rapport"
# Masqués dès « Le client signe » (TM-019, D-194).
SIGNING_HIDDEN = (".menu-button", ".tabbar", ".field-head .back", ".report-edit")


def _line(page: Page, start: str):
    """Ligne d'un passage sur la fiche du terrain : « <issue> · <preuve> … », le « · » dessiné et
    non écrit (D-407)."""
    words = r"\s".join(re.escape(word) for word in start.split(" "))  # espaces insécables (D-826)
    return page.get_by_text(re.compile(rf"^{words}"))


pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _touch_phone(new_context, **options) -> Page:
    phone = new_context(viewport=PHONE, has_touch=True, is_mobile=True, **options).new_page()
    _login(phone, "technicien.demo")
    return phone


def _sign(page: Page, *, shift: float = 0.0) -> float:
    """Un trait au doigt, en travers et vers le bas, dans la zone (touchStart, touchMove…).

    Rend de combien la zone a bougé à l'écran pendant le tracé, une fois à l'écran : 0 attendu,
    le doigt trace sans faire défiler la page et rien ne bouge sous lui (D-404). Doigt levé, la
    page se resserre sur ce que lit le client (recette R13-3) et défile d'autant, autant qu'elle
    le peut : la zone reste où elle était, ou la page est en haut, la zone à l'écran."""
    canvas = page.locator(".signature-canvas")
    canvas.scroll_into_view_if_needed()
    box = canvas.bounding_box()
    left, top = box["x"] + box["width"] * (0.1 + shift), box["y"] + box["height"] * 0.2
    points = [
        (left + step * box["width"] * 0.03, top + step * box["height"] * 0.03) for step in range(20)
    ]
    cdp = page.context.new_cdp_session(page)
    touch = lambda kind, point: cdp.send(  # noqa: E731
        "Input.dispatchTouchEvent",
        {"type": kind, "touchPoints": [{"x": point[0], "y": point[1]}] if point else []},
    )
    touch("touchStart", points[0])
    for point in points[1:]:
        touch("touchMove", point)
    during = canvas.bounding_box()["y"] - box["y"]
    touch("touchEnd", None)
    cdp.detach()
    after = canvas.bounding_box()["y"] - box["y"]
    assert abs(after) < 1 or page.evaluate("window.scrollY") == 0, after
    expect(canvas).to_be_in_viewport()
    return during


def _client_page(page: Page) -> None:
    """« Le client signe » (recette R13-3, R13-4, D-761) : ni rappel destiné à l'ouvrier, ni
    carte vide, ni lien qui quitte la page, ni trou (le titre à gauche, sans la place du
    retour)."""
    for hidden in SIGNING_HIDDEN:
        expect(page.locator(hidden)).to_be_hidden()
    worker_only = page.locator("[data-worker-only]")  # rappels, liens, cartes vides
    expect(worker_only.filter(has_text="À compléter avant d'envoyer")).to_have_count(1)
    for index in range(worker_only.count()):
        expect(worker_only.nth(index)).to_be_hidden()
    expect(page.get_by_text("Pas encore de compte rendu.")).to_be_hidden()
    leaving = page.locator("main").evaluate(
        """main => [...main.querySelectorAll("a[href]:not([href^='#'])")]
          .filter(link => link.getClientRects().length)
          .filter(link => getComputedStyle(link).pointerEvents !== "none")
          .map(link => link.textContent.trim() || link.getAttribute("href"))"""
    )
    assert leaving == [], leaving
    head = page.locator(".field-head")
    title = head.get_by_role("heading", name="Rapport d'intervention")
    assert abs(title.bounding_box()["x"] - head.bounding_box()["x"]) < 1


# Cibles au toucher (FR-032) : liens, boutons, choix et champs visibles de l'écran.
TARGETS = (
    "a[href], button, label:has(> input[type=radio]), select, textarea, "
    "input:not([type=hidden]):not([type=radio])"
)


def _small_targets(page: Page, scope: str = "main") -> list[str]:
    """Cibles visibles de moins de 44 × 44 px dans ``scope`` (FR-032), avec leur taille."""
    return page.locator(scope).evaluate(
        """(scope, selector) => [...scope.querySelectorAll(selector)]
          .filter(element => element.getClientRects().length)
          .map(element => [element, element.getBoundingClientRect()])
          .filter(([, box]) => box.width < 44 || box.height < 44)
          .map(([element, box]) => {
            const name = element.innerText || element.name || element.tagName;
            return `${name.trim().slice(0, 40)} ${Math.round(box.width)}×${Math.round(box.height)}`;
          })""",
        TARGETS,
    )


def _gap_below(page: Page, card: str) -> str:
    """Marge sous la première carte de ce nom."""
    return page.locator(card).first.evaluate("card => getComputedStyle(card).marginBottom")


def _lose_response(route: Route) -> None:
    route.fetch()  # le serveur enregistre, mais la réponse n'arrive jamais
    route.abort()


def _strokes(page: Page) -> list:
    value = page.locator("input[name='strokes']").input_value()
    return json.loads(value) if value else []


def _ink(page: Page) -> int:
    """Points dessinés dans la zone : les traits sont bien à l'écran."""
    return page.locator(".signature-canvas").evaluate(
        """canvas => {
          const data = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data;
          let count = 0;
          for (let index = 3; index < data.length; index += 4) { if (data[index]) { count += 1; } }
          return count;
        }"""
    )


def test_the_client_signs_with_a_finger(new_context):
    """Tracé au doigt sans défilement ; envoi refusé (nom manquant) : traits gardés, redessinés,
    zone encore utilisable ; autre taille d'écran : mêmes traits ; puis « Signé par »."""
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    # Phrases types au compte rendu (données fictives) : des cibles de 44 px (FR-032).
    phone.goto(_field_url(number, "compte-rendu/"))
    expect(phone.locator("button.phrase-choice").first).to_be_visible()
    assert not _small_targets(phone, ".phrase-choices"), _small_targets(phone, ".phrase-choices")
    phone.goto(_field_url(number))
    gap = _gap_below(phone, ".job-card")
    phone.goto(_field_url(number, "terminer/"))
    expect(phone.get_by_role("heading", name="Rapport d'intervention")).to_be_visible()
    assert _no_horizontal_scroll(phone)
    _accessible(phone)
    # Cartes aussi rapprochées que sur la fiche, les deux issues sur une rangée (s1-09, D-455) :
    # la signature et le bouton remontent.
    for card in (".recap-card", ".report-card", ".visit-hours", ".visit-outcome"):
        assert _gap_below(phone, card) == gap, card
    phone.evaluate(REAL_LETTERS)
    rows = phone.locator(".visit-outcome .radios > div")
    assert rows.nth(0).bounding_box()["y"] == rows.nth(1).bounding_box()["y"]
    # Aucune ligne d'issue tant qu'aucune n'est choisie (D-404).
    expect(phone.locator(".outcome-line")).to_be_hidden()
    phone.get_by_label("Intervention terminée", exact=True).check()
    expect(phone.locator(".outcome-line")).to_have_text("Travaux terminés", use_inner_text=True)

    for shown in SIGNING_HIDDEN:  # là avant la signature
        expect(phone.locator(shown)).to_be_visible()
    # Grand bouton de 52 px (T-E14) ; « Signer ici » sans corbeille avant le premier trait (T-E16).
    assert phone.get_by_role("button", name=SEND).bounding_box()["height"] >= 52
    clear = phone.get_by_role("button", name="Effacer la signature")
    expect(phone.locator(".signature-placeholder")).to_be_visible()
    expect(clear).to_be_hidden()
    assert abs(_sign(phone)) < 1  # le doigt trace, la zone ne bouge pas sous lui
    expect(phone.locator(".signature-placeholder")).to_be_hidden()
    expect(clear).to_be_visible()
    expect(phone.get_by_label("Le client signe", exact=True)).to_be_checked()
    # Téléphone tendu au client (TM-019, D-194) : ni menu, ni onglets, ni retour, ni modification.
    for hidden in SIGNING_HIDDEN:
        expect(phone.locator(hidden)).to_be_hidden()
    inert = phone.locator("a.brand").evaluate("link => getComputedStyle(link).pointerEvents")
    assert inert == "none"  # le logo ne mène plus à l'accueil
    _client_page(phone)  # ni la durée « À saisir » (T-E16), ni rien pour l'ouvrier
    # Une autre preuve rend tout ; « Le client signe » touché resserre de nouveau la page, le
    # choix toujours à l'écran (la page défile d'autant, autant qu'elle le peut).
    phone.get_by_label("Client absent", exact=True).check()
    for shown in SIGNING_HIDDEN:
        expect(phone.locator(shown)).to_be_visible()
    choice = phone.get_by_label("Le client signe", exact=True)
    choice.check()
    expect(choice).to_be_in_viewport()
    _client_page(phone)
    assert len(_strokes(phone)) == 1 and len(_strokes(phone)[0]) >= 10
    assert _ink(phone) > 0

    phone.get_by_role("button", name=SEND).click()
    # Sous le champ, et dans le bandeau en lien vers la carte de la signature (relecture du
    # Safari d'iPhone, R-97).
    missing = "Écrivez le nom de la personne qui signe."
    proof = phone.get_by_role("group", name="Signature du client")
    expect(proof.get_by_text(missing)).to_be_visible()
    link = phone.get_by_role("alert").get_by_role("link", name=missing)
    expect(link).to_have_attribute("href", "#signature")
    # La zone revenue redémarre sur « htmx:load », que HTMX déclenche après son délai de
    # stabilisation (20 ms) : attendre qu'elle soit prête, puis regarder les traits redessinés.
    expect(phone.locator("[data-signature]")).to_have_attribute("data-signature-ready", "")
    assert len(_strokes(phone)) == 1 and _ink(phone) > 0  # page revenue : traits redessinés
    _sign(phone, shift=0.4)
    assert len(_strokes(phone)) == 2

    kept = _strokes(phone)
    phone.set_viewport_size(LANDSCAPE)
    expect(phone.locator(".signature-canvas")).to_be_visible()
    assert _strokes(phone) == kept and _ink(phone) > 0
    phone.set_viewport_size(PHONE)

    phone.get_by_role("button", name="Effacer la signature").click()
    assert _strokes(phone) == [] and _ink(phone) == 0
    expect(phone.locator(".signature-placeholder")).to_be_visible()
    expect(clear).to_be_hidden()
    _sign(phone)
    phone.get_by_label(_label("Nom de la personne qui signe")).fill(SIGNER)
    assert not _small_targets(phone), _small_targets(phone)

    # Réponse perdue, puis renvoi du même envoi : un seul passage (D-040, revue T12).
    _posts(phone, "/terminer/", _lose_response)
    phone.get_by_role("button", name=SEND).click()
    expect(_send_error(phone)).to_contain_text("l'enregistrement n'est pas confirmé")
    assert len(_strokes(phone)) == 1  # saisies et traits restent pour le renvoi
    phone.unroute_all()
    phone.get_by_role("button", name=SEND).click()
    _message(
        phone,
        "Déjà enregistré : votre premier envoi était bien arrivé. Si vous avez changé quelque "
        "chose depuis, vérifiez ici et dites au bureau ce qui manque.",
    )
    expect(_line(phone, f"Intervention terminée Signé par {SIGNER} le ")).to_have_count(1)
    _accessible(phone)


def test_absent_refusal_and_a_signed_continuation(new_context):
    """« Client absent » avec une remarque, « Refus de signer », « À poursuivre » signé."""
    token = _token()
    absent, refusal, later = (_planned_today(new_context, f"{token}{n}") for n in "abc")
    phone = _touch_phone(new_context)

    phone.goto(_field_url(absent, "terminer/"))
    phone.get_by_label("Intervention terminée", exact=True).check()
    phone.get_by_label("Client absent", exact=True).check()
    expect(phone.locator(".signature-pad")).to_be_hidden()
    expect(phone.locator(".tabbar")).to_be_visible()  # menu masqué pour la seule signature
    phone.get_by_label(_label("Remarque (facultatif)")).fill("Avis laissé dans la boîte")
    phone.get_by_role("button", name=SEND).click()
    _message(phone, "Rapport envoyé au bureau. L'intervention est terminée.")
    expect(_line(phone, "Intervention terminée Client absent, le ")).to_be_visible()

    phone.goto(_field_url(refusal, "terminer/"))
    phone.get_by_label("Intervention terminée", exact=True).check()
    phone.get_by_label("Refus de signer", exact=True).check()
    phone.get_by_role("button", name=SEND).click()
    _message(phone, "Rapport envoyé au bureau. L'intervention est terminée.")
    expect(_line(phone, "Intervention terminée Refus de signer, le ")).to_be_visible()

    phone.goto(_field_url(later, "terminer/"))
    phone.get_by_label("À poursuivre", exact=True).check()
    expect(phone.locator(".outcome-line")).to_have_text("Travaux à poursuivre", use_inner_text=True)
    phone.get_by_label("Autre", exact=True).check()
    phone.get_by_label(_label("Précision")).fill(f"Pièce {token} à commander")
    _sign(phone)
    phone.get_by_label(_label("Nom de la personne qui signe")).fill(SIGNER)
    expect(phone.get_by_role("button", name=SEND)).to_have_count(0)  # rien n'est terminé (R12-5)
    phone.get_by_role("button", name="Envoyer le rapport", exact=True).click()
    _message(phone, "Rapport envoyé au bureau. L'intervention attend une nouvelle date.")
    expect(_line(phone, f"À poursuivre Signé par {SIGNER} le ")).to_be_visible()


def test_without_javascript_the_two_mentions_remain(new_context):
    """Sans script, la zone reste cachée ; « Client absent » suffit (FR-032).

    Chromium sans script (émulation de Playwright) n'affiche pas le contenu de ``<noscript>`` :
    la phrase qui le dit est vérifiée dans le HTML (tests/interventions/test_visit_views.py).
    """
    number = _planned_today(new_context, _token())
    phone = new_context(viewport=PHONE, java_script_enabled=False).new_page()
    _login(phone, "technicien.demo")
    phone.goto(_field_url(number, "terminer/"))
    expect(phone.locator(".signature-pad")).to_be_hidden()
    phone.get_by_label("Intervention terminée", exact=True).check()
    phone.get_by_label("Client absent", exact=True).check()
    phone.get_by_role("button", name=SEND).click()
    _message(phone, "Rapport envoyé au bureau. L'intervention est terminée.")
