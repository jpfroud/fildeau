"""Urgences et cloche dans un vrai navigateur (spec 004, US1 à US3, US5, US6 ; T038).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py ; ``seed_demo`` crée
deux techniciens, ``seed_demo_planning`` huit intervenants de plus. Chaque passage invente sa
propre demande : les deux formats d'écran partagent la même base. Le serveur des tests n'a pas
de clés de notifications web : la page des appareils le dit, la cloche marche sans elles.
"""

import base64
import hashlib
import json
import os
import re
import secrets
import string
import time
from pathlib import Path

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, Playwright, expect

from tests.e2e.shell import logout, menu, new_request

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
NUMBER = re.compile(r"/interventions/(\d{4}-\d{4,})/$")
CLOCK = r"\d\d:\d\d"
# « Démo Technicien », et non « Démo Technicien 2 » ; « absent maintenant » s'il l'est.
FIRST_WORKER = re.compile(r"^Démo Technicien( \(absent maintenant\))?$")

VIEWPORTS = [
    pytest.param(
        "telephone",
        marks=pytest.mark.browser_context_args(viewport={"width": 390, "height": 844}),
    ),
    pytest.param(
        "bureau",
        marks=pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800}),
    ),
]
PHONE = pytest.mark.browser_context_args(viewport={"width": 390, "height": 844})
DESK = pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})
# « 4G lente » (D-042), comme tests/e2e/test_field.py : 1,6 Mbit/s descendant, 750 kbit/s
# montant, 150 ms d'aller-retour ; chaque écran en moins de 2 s (SC-008).
SLOW_4G = {
    "offline": False,
    "latency": 150,
    "downloadThroughput": 1638.4 * 1024 / 8,
    "uploadThroughput": 750 * 1024 / 8,
}
SCREEN_BUDGET_MS = 2000
SEND_BUDGET_S = 30  # SC-001 : depuis la fiche, l'urgence part en moins de 30 s
BELL = "/notifications/pastille/"

pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _label(text: str) -> re.Pattern:
    """Libellé exact ; Django ajoute « : » en français."""
    return re.compile(rf"^{re.escape(text)}\s*:?$")


def _login(page: Page, username: str) -> None:
    page.goto(f"{BASE_URL}/connexion/")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(DEMO_PASSWORD)
    page.get_by_role("button", name="Se connecter").click()
    home = page.get_by_role("heading", name=re.compile("^(Bonjour|Tableau de bord)"))
    expect(home).to_be_visible()


def _checked(page: Page) -> None:
    """Pas de défilement horizontal, aucune violation grave d'axe-core (research.md R11)."""
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


def _message(page: Page, text) -> None:
    """Message affiché en haut de la page après un envoi."""
    expect(page.locator("ul.messages").get_by_text(text)).to_be_visible()


def _new_request(page: Page, token: str) -> str:
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Urgence {token}")
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"Rue {token}")
    page.get_by_label(_label("N°")).fill("9")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("3e")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill("App. 31")
    page.get_by_label(_label("Description de la demande")).fill(f"Fuite d'essai {token}.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    return NUMBER.search(page.url).group(1)


def _send(page: Page, number: str, *, team: bool, message: str | None) -> None:
    """« Envoyer en urgence » depuis l'encadré « Urgence » de la fiche du bureau : trois gestes
    (le lien, l'intervenant ou l'équipe, « Envoyer l'urgence »), le message en plus s'il y en a
    un (SC-001)."""
    page.locator(".urg-box").get_by_role("link", name="Envoyer en urgence").click()
    expect(page.get_by_role("heading", name="Envoyer en urgence", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name=f"Retour à l'intervention {number}")).to_be_visible()
    if team:
        page.get_by_label("Proposer à l'équipe : le premier qui répond la prend").check()
    else:
        # Par le rôle : son nom accessible est sans le retour à la ligne du libellé, que
        # l'expression ancrée (^…$) ne passerait pas.
        page.get_by_role("radio", name=FIRST_WORKER).check()
    if message is not None:
        page.get_by_label(_label("Message (facultatif)")).fill(message)
    _checked(page)
    page.get_by_role("button", name="Envoyer l'urgence").click()
    expect(page).to_have_url(re.compile(rf"/interventions/{number}/$"))


def _open_from_bell(page: Page, text: str) -> None:
    """La cloche porte son point rouge ; sa liste mène à la page de la notification."""
    bell = page.locator("a.bell")
    expect(bell.locator(".bell-dot")).to_be_visible()
    bell.click()
    expect(page.get_by_role("heading", name="Notifications", exact=True)).to_be_visible()
    row = page.locator(".ntf-item", has_text=text).first
    expect(row).to_contain_text("Non lue")
    _checked(page)
    row.get_by_role("link").click()


def _load_time(page: Page, url: str) -> float:
    """Temps d'affichage d'un écran (ms), du début de la navigation à la fin du chargement."""
    page.goto(url)
    page.wait_for_function("() => performance.getEntriesByType('navigation')[0]?.loadEventEnd > 0")
    return page.evaluate("() => performance.getEntriesByType('navigation')[0].loadEventEnd")


def _refresh_bell(page: Page) -> int:
    """La page redevient visible : bell.js relit la pastille ; rend le code de la réponse."""
    with page.expect_response(lambda response: response.url.endswith(BELL)) as answer:
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    return answer.value.status


def _registration_id(page: Page, found: list, scope: str) -> str:
    """Numéro d'inscription du service worker, annoncé par le protocole de l'outil de
    développement après ``ServiceWorker.enable``."""
    for _ in range(50):
        for registration in found:
            if registration["scopeURL"] == scope and not registration["isDeleted"]:
                return registration["registrationId"]
        page.wait_for_timeout(100)  # laisse arriver les événements du protocole (5 s au plus)
    raise AssertionError(f"Aucun service worker inscrit pour {scope}")


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_urgent_sent_to_a_worker_then_acknowledged(page: Page, screen: str):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))

    # Le bureau envoie la demande en urgence à un intervenant choisi (US1).
    _login(page, "bureau.demo")
    number = _new_request(page, token)
    _send(page, number, team=False, message=f"Clé chez le concierge {token}")
    _message(page, re.compile(rf"^Urgence {number} envoyée à Démo Technicien, aujourd'hui à"))
    box = page.locator(".urg-box")
    # Le « · » entre deux informations est dessiné, pas écrit (D-407).
    expect(box.locator(".urg-state")).to_have_text(re.compile(rf"^Envoyée à Démo T\. {CLOCK}$"))
    expect(page.locator(".badge.urgent").first).to_be_visible()
    _checked(page)
    if screen == "bureau":
        # Tableau de bord : panneau « Interventions urgentes (n) », la pastille de chaque ligne
        # envoyée dit l'état de son urgence (s1-13). Envoyée et sans réponse, elle passe avant
        # les urgentes sans envoi (FR-024) : la première des deux lignes (D-207) a sa pastille.
        # Une fois prise en compte, elle vient après les autres, souvent hors de la carte.
        page.goto(f"{BASE_URL}/")
        panel = page.locator(".dash-urgent")
        heading = re.compile(r"^Interventions urgentes \(\d+\)$")
        expect(panel.get_by_role("heading", name=heading)).to_be_visible()
        expect(panel.locator(".dash-row--urgent").first.locator(".urg-badge")).to_be_visible()
        _checked(page)
    logout(page)

    # L'intervenant la voit à la cloche, ouvre sa fiche réduite et confirme (FR-019, FR-026).
    _login(page, "technicien.demo")
    if screen == "telephone":
        waiting = page.locator(".urg-waiting")
        expect(waiting).to_contain_text(f"À confirmer n° {number}")
    _open_from_bell(page, f"Urgence n° {number} : ")
    expect(page.get_by_role("heading", name="Urgence", exact=True)).to_be_visible()
    card = page.locator(".urg-card")
    expect(card).to_contain_text(f"Clé chez le concierge {token}")
    expect(card).to_contain_text(f"Fuite d'essai {token}.")
    expect(card).not_to_contain_text("Régie Urgence")  # ni régie ni prix (contact : D-203)
    _checked(page)
    page.get_by_role("button", name="J'ai pris connaissance").click()
    _message(page, "Merci : le bureau voit que vous avez pris connaissance de l'urgence.")
    expect(page.locator(".urg-answered")).to_have_text(
        re.compile(rf"^Vous avez pris connaissance de l'urgence à {CLOCK}\.$")
    )
    expect(page.get_by_role("button", name="J'ai pris connaissance")).to_have_count(0)
    logout(page)

    # Le bureau voit la réponse : à la cloche, puis sur la fiche.
    _login(page, "bureau.demo")
    _open_from_bell(page, f"Urgence n° {number} prise en compte par Démo T.")
    expect(page).to_have_url(re.compile(rf"/interventions/{number}/$"))
    expect(page.locator(".urg-box .urg-state")).to_have_text(
        re.compile(rf"^Prise en compte par Démo T\. à {CLOCK}$")
    )


@PHONE
def test_urgent_offered_to_the_team_first_one_takes_it(page: Page):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))

    # Le bureau la propose à l'équipe (US2).
    _login(page, "bureau.demo")
    number = _new_request(page, token)
    _send(page, number, team=True, message=f"Dégât d'eau {token}")
    _message(page, re.compile(rf"^Urgence {number} proposée à \d+ intervenants"))
    expect(page.locator(".urg-box .urg-state")).to_have_text(
        re.compile(rf"^Proposée à l'équipe {CLOCK}$")
    )
    logout(page)

    # Le second technicien la prend le premier : elle est planifiée pour lui (FR-018).
    _login(page, "technicien2.demo")
    expect(page.locator(".urg-waiting")).to_contain_text(f"À prendre n° {number}")
    _open_from_bell(page, f"Urgence à prendre n° {number}")
    expect(page.locator(".urg-card")).to_contain_text("Proposée à l'équipe")
    page.get_by_role("button", name="Je la prends").click()
    _message(page, re.compile(rf"^C'est noté\s: l'intervention {number} est à vous"))
    expect(page).to_have_url(re.compile(rf"/mes-interventions/{number}/$"))
    _checked(page)
    logout(page)

    # L'autre technicien arrive trop tard : rien à faire.
    _login(page, "technicien.demo")
    _open_from_bell(page, f"Urgence à prendre n° {number}")
    # « Démo T. 2 » : le nom court de chacun, quand deux comptes s'écriraient pareil.
    expect(page.locator(".urg-closed")).to_have_text("Déjà prise par Démo T. 2.")
    expect(page.get_by_role("button", name="Je la prends")).to_have_count(0)
    _checked(page)
    logout(page)

    # Le bureau voit qui l'a prise.
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/{number}/")
    expect(page.locator(".urg-box .urg-state")).to_have_text(
        re.compile(rf"^Prise par Démo T\. 2 à {CLOCK}$")
    )


@DESK
def test_the_state_of_each_worker_is_read_whole_before_sending(page: Page):
    """P43-14 (vu dans le vrai Safari d'un iPad) : « Envoyer en urgence », la pastille d'état de
    chaque personne tient sur deux lignes au plus, sans jamais couper un mot, du petit téléphone à
    l'ordinateur, et un nom long se lit en entier. L'état le plus long est écrit dans la page :
    celui du jour change avec l'heure de l'essai."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    _login(page, "bureau.demo")
    number = _new_request(page, token)
    longest = """() => document.querySelectorAll('.urg-person .status').forEach((state) => {
      state.className = 'status status--live status--moment';
      state.innerHTML = '<span class="status-moment">Rendez-vous '
        + '<small>aujourd\u2019hui, après-midi</small></span>';
    })"""
    # Une ligne de texte par rectangle : deux au plus dans la pastille, chaque mot sur une seule.
    lines = """() => [...document.querySelectorAll('.urg-person .status-moment')].map((state) => {
      const walker = document.createTreeWalker(state, NodeFilter.SHOW_TEXT);
      const range = document.createRange();
      const tops = new Set();
      let cut = '';
      while (walker.nextNode()) {
        const node = walker.currentNode;
        for (const word of node.data.matchAll(/\\S+/g)) {
          range.setStart(node, word.index);
          range.setEnd(node, word.index + word[0].length);
          const boxes = [...range.getClientRects()].filter((box) => box.width);
          boxes.forEach((box) => tops.add(Math.round(box.top)));
          if (new Set(boxes.map((box) => Math.round(box.top))).size > 1) cut += word[0] + ' ';
        }
      }
      return { lines: tops.size, cut: cut };
    })"""
    names = """() => [...document.querySelectorAll('.urg-person .person-title')]
      .filter((name) => name.scrollWidth > name.clientWidth + 1).map((name) => name.textContent)"""
    # Le texte de la carte s'arrête avant le rond du choix, avec un peu d'air (R15-2, D-812).
    air = """() => Math.min(...[...document.querySelectorAll('.person--pick')].map((row) => {
      const ring = getComputedStyle(row, '::after');
      const text = row.querySelector('.person-name');
      const end = text.getBoundingClientRect().right
        - parseFloat(getComputedStyle(text).paddingRight);
      return row.getBoundingClientRect().right - parseFloat(ring.right)
        - parseFloat(ring.width) - end;
    }))"""
    page.goto(f"{BASE_URL}/urgences/{number}/envoyer/")
    page.evaluate(longest)
    for width in (320, 360, 440, 768, 820, 1024, 1280, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        found = page.evaluate(lines)
        assert found, width
        assert all(one["lines"] <= 2 and not one["cut"] for one in found), (width, found[:3])
        assert not page.evaluate(names), width
        assert page.evaluate(air) >= 8, width
        _checked(page)
    logout(page)


@DESK
def test_alert_delay_and_devices_page(page: Page):
    # La Direction règle le délai de l'alerte au bureau (FR-021), dans Paramètres.
    _login(page, "direction.demo")
    menu(page).get_by_role("link", name="Paramètres", exact=True).click()
    page.locator("nav.section-tabs").get_by_role("link", name="Notifications").click()
    expect(page.get_by_role("heading", name="Urgences sans réponse")).to_be_visible()
    delay = page.get_by_label(_label("Délai avant l'alerte au bureau (minutes)"))
    delay.fill("61")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.locator(".errors")).to_contain_text("Choisissez au plus 60 minutes.")
    _checked(page)
    delay = page.get_by_label(_label("Délai avant l'alerte au bureau (minutes)"))
    for minutes in ("12", "10"):  # puis comme au départ
        delay.fill(minutes)
        with page.expect_navigation():
            page.get_by_role("button", name="Enregistrer").click()
        _message(page, "Délai d'alerte enregistré.")
        expect(delay).to_have_value(minutes)

    # Page des appareils : sans clés sur ce serveur, elle le dit ; la cloche reste (FR-005).
    page.locator(".account-chip").click()
    page.locator(".account-panel").get_by_role("link", name="Profil", exact=True).click()
    page.get_by_role("link", name="Notifications sur mes appareils").click()
    expect(page.get_by_role("heading", name="Notifications sur mes appareils")).to_be_visible()
    expect(page.get_by_text("ne sont pas encore en service")).to_be_visible()
    _checked(page)
    logout(page)

    # Le technicien n'a ni le réglage ni l'envoi d'urgence (403).
    _login(page, "technicien.demo")
    for path in ("/reglages/notifications/", "/urgences/2026-0001/envoyer/"):
        response = page.goto(f"{BASE_URL}{path}")
        assert response is not None and response.status == 403, path


@PHONE
def test_the_bell_changes_in_place_and_urgent_screens_stay_quick(page: Page):
    """La pastille change sans recharger la page et garde sa valeur quand la session est
    terminée (T010, R7) ; depuis la fiche, l'urgence part en moins de 30 s (SC-001) ; ses écrans
    s'affichent en moins de 2 s en « 4G lente » (SC-008)."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    office_context = page.context.browser.new_context(viewport={"width": 1280, "height": 800})
    try:
        office = office_context.new_page()
        _login(office, "bureau.demo")
        number = _new_request(office, token)

        # L'intervenant a son accueil ouvert, tout lu : pas de point rouge.
        _login(page, "technicien.demo")
        page.goto(f"{BASE_URL}/notifications/")
        read_all = page.get_by_role("button", name="Tout marquer comme lu")
        if read_all.count():
            with page.expect_navigation():  # l'envoi vérifie d'abord la session (D-662)
                read_all.click()
        page.goto(f"{BASE_URL}/")
        dot = page.locator("a.bell .bell-dot")
        expect(dot).to_be_hidden()
        page.evaluate("window.sameDocument = true")

        # Le bureau l'envoie depuis la fiche, sans message : trois gestes.
        started = time.monotonic()
        _send(office, number, team=False, message=None)
        took = time.monotonic() - started
        assert took < SEND_BUDGET_S, f"Envoi en {took:.1f} s"

        # La page redevient visible : la pastille dit 1, sans nouvelle page.
        assert _refresh_bell(page) == 200
        expect(dot).to_have_text("1")
        assert page.evaluate("window.sameDocument === true")

        # Écrans de l'urgence en « 4G lente » : accueil, cloche, fiche réduite, fiche.
        _open_from_bell(page, f"Urgence n° {number} : ")
        expect(page).to_have_url(re.compile(r"/urgences/\d+/$"))
        screens = [
            f"{BASE_URL}/",
            f"{BASE_URL}/notifications/",
            page.url,
            f"{BASE_URL}/mes-interventions/{number}/",
        ]
        cdp = page.context.new_cdp_session(page)
        cdp.send("Network.enable")
        cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
        cdp.send("Network.emulateNetworkConditions", SLOW_4G)
        times = {url: _load_time(page, url) for url in screens}
        cdp.detach()
        shown = {url[len(BASE_URL) :]: round(ms) for url, ms in times.items()}
        print("4G lente, ms par écran :", shown)
        slow = {url: round(ms) for url, ms in times.items() if ms >= SCREEN_BUDGET_MS}
        assert not slow, f"Écrans trop lents en 4G lente (ms) : {slow}"

        # Session terminée : même avec une nouvelle notification qui attend, la pastille garde
        # sa valeur et l'en-tête ne reçoit jamais la page de connexion.
        page.goto(f"{BASE_URL}/")
        expect(dot).to_be_hidden()
        office.goto(f"{BASE_URL}/interventions/{number}/")
        office.locator(".urg-box").get_by_role("button", name="Renvoyer").click()
        _message(office, f"Urgence {number} renvoyée.")
        page.context.clear_cookies()
        assert _refresh_bell(page) == 302
        expect(dot).to_be_hidden()
        expect(page.get_by_label(_label("Mot de passe"))).to_have_count(0)
    finally:
        office_context.close()


@DESK
def test_the_service_worker_always_shows_what_it_receives(playwright: Playwright):
    """Service worker (T011, R9) : chaque message reçu s'affiche, avec son texte s'il est
    lisible, sinon « Nouvelle notification » ; son lien reste sur ce site. Les messages sont
    remis par le protocole de l'outil de développement de Chromium, sans service de
    notification ni clés. Chromium complet : sa version allégée refuse les notifications."""
    browser = playwright.chromium.launch(channel="chromium")
    try:
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        context.grant_permissions(["notifications"], origin=BASE_URL)
        page = context.new_page()
        _login(page, "technicien.demo")
        scope = page.evaluate(
            "navigator.serviceWorker.register('/sw.js', {scope: '/'})"
            ".then(() => navigator.serviceWorker.ready).then((registration) => registration.scope)"
        )
        assert scope == f"{BASE_URL}/"
        cdp = context.new_cdp_session(page)
        found = []
        cdp.on(
            "ServiceWorker.workerRegistrationUpdated",
            lambda event: found.extend(event["registrations"]),
        )
        cdp.send("ServiceWorker.enable")
        registration = _registration_id(page, found, scope)
        received = (
            json.dumps({"body": "Urgence n° 2026-0001", "tag": "urgent-1", "url": "/urgences/1/"}),
            "illisible",
            json.dumps(
                {"body": "Lien d'ailleurs", "tag": "ailleurs", "url": "https://exemple.net/"}
            ),
        )
        listed = "(await (await navigator.serviceWorker.ready).getNotifications())"
        shown = f"async () => {listed}.map((n) => [n.title, n.body, n.tag, n.data.url])"

        def deliver(data: str) -> None:
            cdp.send(
                "ServiceWorker.deliverPushMessage",
                {"origin": BASE_URL, "registrationId": registration, "data": data},
            )

        for data in received:
            deliver(data)
        page.wait_for_function(f"async () => {listed}.length === {len(received)}")
        fallback = ["Fildeau", "Nouvelle notification", "fildeau", f"{BASE_URL}/notifications/"]
        assert sorted(page.evaluate(shown)) == sorted(
            [
                ["Fildeau", "Urgence n° 2026-0001", "urgent-1", f"{BASE_URL}/urgences/1/"],
                fallback,
                ["Fildeau", "Lien d'ailleurs", "ailleurs", f"{BASE_URL}/notifications/"],
            ]
        )
        # Du JSON qui n'est pas un objet (« null ») s'affiche aussi, sans texte lisible.
        page.evaluate(f"async () => {listed}.forEach((n) => n.close())")
        page.wait_for_function(f"async () => {listed}.length === 0")
        deliver("null")
        page.wait_for_function(f"async () => {listed}.length === 1")
        assert page.evaluate(shown) == [fallback]
        cdp.detach()
    finally:
        browser.close()


DEVICES_JS = Path(__file__).resolve().parents[2] / "apps/notifications/static/notifications"
DEVICES_JS /= "devices.js"
# Zone d'activation de notifications/devices.html, réduite à ce que lit devices.js.
ACTIVATION_PAGE = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>Activation</title></head><body>
<section id="ntf-activate" data-key="{point}" data-subscribe="/abonnement/" data-worker="/sw.js">
<input type="hidden" name="csrfmiddlewaretoken" value="essai">
<p data-state="unsupported">Navigateur sans notifications</p>
<p data-state="error" role="alert" hidden></p>
<div data-state="ready" hidden><button type="button" data-activate>Activer</button></div>
<p data-state="busy" hidden>Activation en cours</p>
</section>
<script>{script}</script>
</body></html>"""
# Navigateur simulé : autorisation accordée, service worker et abonnement factices ; ``step``
# dit ce qui échoue : l'abonnement du navigateur, ou la réponse du serveur.
FAKE_BROWSER = """(() => {
  const step = %s;
  const registration = {
    pushManager: {
      getSubscription: () => Promise.resolve(null),
      subscribe: () => step.refused
        ? Promise.reject(new DOMException(step.refused, "AbortError"))
        : Promise.resolve({
            endpoint: "https://fcm.googleapis.com/fcm/send/essai",
            toJSON: () => ({keys: {p256dh: "essai", auth: "essai"}}),
          }),
    },
  };
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: {register: () => Promise.resolve(registration), ready: Promise.resolve(registration)},
  });
  window.PushManager = window.PushManager || function PushManager() {};
  window.Notification = {
    permission: "default",
    requestPermission: () => Promise.resolve("granted"),
  };
  window.fetch = () => Promise.resolve(
    new Response(step.body, {status: step.status, headers: {"Content-Type": step.type}}),
  );
})();"""
# Appareil déjà inscrit qu'on tient (constat R58-4) : autorisation accordée et abonnement
# existant ; la page réunit la zone d'activation, la liste des appareils et le lien de la cloche,
# réduits à ce que lisent devices.js et site.css.
HELD_BROWSER = """(() => {
  const registration = {pushManager: {getSubscription: () => Promise.resolve(
    {endpoint: "https://fcm.googleapis.com/fcm/send/tenu"})}};
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: {
      getRegistration: () => Promise.resolve(registration),
      ready: Promise.resolve(registration),
    },
  });
  window.PushManager = window.PushManager || function PushManager() {};
  window.Notification = {
    permission: "granted",
    requestPermission: () => Promise.resolve("granted"),
  };
})();"""
HELD_PAGE = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>Appareils</title><style>{css}</style></head>
<body><section id="ntf-activate" data-key="{point}" data-endpoints="{other} {mine}">
<p data-state="unsupported">Navigateur sans notifications</p>
<div data-state="ready" hidden><button type="button" data-activate>Activer</button></div>
<p data-state="active" hidden>Cet appareil reçoit les notifications</p></section>
<ul class="ntf-devices">
<li class="card ntf-device" data-endpoint="{other}"><div class="ntf-device-text">
<p class="ntf-device-name">Chrome sur Android<span class="ntf-this"
data-this hidden><span class="dot"> </span>Cet appareil</span></p></div>
</li><li class="card ntf-device" data-endpoint="{mine}"><div class="ntf-device-text">
<p class="ntf-device-name">Safari sur iPhone<span class="ntf-this"
data-this hidden><span class="dot"> </span>Cet appareil</span></p></div>
<div class="ntf-device-actions"><form><button type="submit" class="button secondary">Essayer
</button></form><details class="remove"><summary class="button secondary">Retirer</summary>
</details></div></li></ul>
<p class="hint ntf-devices-hint" data-endpoints="{mine}"><a href="#">Recevoir aussi</a></p>
<script>{script}</script>
</body></html>"""
# Rappel de l'accueil (notifications/boxes/reminder.html), réduit à ce que lit devices.js.
REMINDER_PAGE = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>Accueil</title></head><body>
<div id="ntf-reminder" data-endpoints="{known}" hidden>
<p>Les alertes n'arrivent pas sur ce téléphone.</p>
<a href="/profil/notifications/">Activer</a>
<button type="button" data-close>Fermer</button>
</div>
<script>{script}</script>
</body></html>"""
# Appareil simulé : au doigt ou à la souris, autorisation, abonnement présent ou non.
FAKE_PHONE = """(() => {
  const phone = %s;
  const subscription = phone.endpoint ? { endpoint: phone.endpoint } : null;
  const registration = { pushManager: { getSubscription: () => Promise.resolve(subscription) } };
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: { getRegistration: () => Promise.resolve(registration) },
  });
  window.PushManager = function PushManager() {};
  window.Notification = { permission: phone.permission };
  const real = window.matchMedia.bind(window);
  window.matchMedia = (query) =>
    query === "(pointer: coarse)" ? { matches: phone.touch, media: query } : real(query);
})();"""
ENDPOINT = "https://fcm.googleapis.com/fcm/send/essai"
SITE_CSS = Path(__file__).resolve().parents[2] / "apps/core/static/core/site.css"
GENERAL_FAILURE = "L'activation n'a pas abouti. Réessayez dans un moment."
SERVER_REFUSAL = "Ce navigateur n'a pas pu être activé : essayez avec un navigateur à jour."


@DESK
@pytest.mark.parametrize(
    ("step", "shown"),
    [
        pytest.param(
            {"refused": "Registration failed - push service error"},
            GENERAL_FAILURE,
            id="navigateur",
        ),
        pytest.param(
            {
                "status": 400,
                "type": "application/json",
                "body": json.dumps({"ok": False, "message": SERVER_REFUSAL}),
            },
            SERVER_REFUSAL,
            id="refus-du-serveur",
        ),
        pytest.param(
            {"status": 403, "type": "text/html", "body": "<!DOCTYPE html><title>Refus</title>"},
            GENERAL_FAILURE,
            id="page-du-serveur",
        ),
    ],
)
def test_device_activation_errors_stay_in_plain_french(page: Page, step: dict, shown: str):
    """Activation d'un appareil (US6, FR-004) : une erreur du navigateur (un texte technique,
    souvent en anglais) ou une page d'erreur du serveur laisse place au message général ; le
    refus du serveur s'affiche tel quel. Navigateur simulé, sans serveur ni service de
    notification : seul devices.js est en jeu."""
    point = base64.urlsafe_b64encode(b"\x04" + bytes(64)).rstrip(b"=").decode()
    html = ACTIVATION_PAGE.format(point=point, script=DEVICES_JS.read_text(encoding="utf-8"))
    page.route(
        "https://fildeau.test/**",
        lambda route: route.fulfill(status=200, content_type="text/html", body=html),
    )
    page.add_init_script(FAKE_BROWSER % json.dumps(step))
    page.goto("https://fildeau.test/appareils/")
    page.get_by_role("button", name="Activer").click()
    error = page.get_by_role("alert")
    expect(error).to_have_text(shown)
    expect(error).to_be_visible()


# Abonné avec une clé ; ``state`` note ce que la page lui demande.
OLD_KEY_BROWSER = """(() => {
  const used = %s;
  window.asked = [];
  const made = {
    endpoint: "https://fcm.googleapis.com/fcm/send/neuf",
    toJSON: () => ({keys: {p256dh: "essai", auth: "essai"}}),
  };
  const existing = {
    ...made,
    options: {applicationServerKey: Uint8Array.from(used).buffer},
    unsubscribe: () => { window.asked.push("unsubscribe"); return Promise.resolve(true); },
  };
  const registration = {pushManager: {
    getSubscription: () => Promise.resolve(existing),
    subscribe: () => { window.asked.push("subscribe"); return Promise.resolve(made); },
  }};
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: {register: () => Promise.resolve(registration), ready: Promise.resolve(registration)},
  });
  window.PushManager = window.PushManager || function PushManager() {};
  window.Notification = {
    permission: "default", requestPermission: () => Promise.resolve("granted"),
  };
  window.fetch = () => Promise.resolve(new Response(
    JSON.stringify({ok: false, message: "Reçu par le serveur."}),
    {status: 400, headers: {"Content-Type": "application/json"}},
  ));
})();"""


@DESK
@pytest.mark.parametrize(
    ("used", "asked"),
    [
        pytest.param(b"\x04" + bytes(64), [], id="meme-cle"),
        pytest.param(b"\x04" + b"\x01" * 64, ["unsubscribe", "subscribe"], id="ancienne-cle"),
    ],
)
def test_a_device_kept_on_an_old_server_key_subscribes_again(page: Page, used: bytes, asked: list):
    """D-903 : abonné avec une ancienne clé du serveur, un appareil ne recevrait plus rien."""
    point = base64.urlsafe_b64encode(b"\x04" + bytes(64)).rstrip(b"=").decode()
    html = ACTIVATION_PAGE.format(point=point, script=DEVICES_JS.read_text(encoding="utf-8"))
    page.route(
        "https://fildeau.test/**",
        lambda route: route.fulfill(status=200, content_type="text/html", body=html),
    )
    page.add_init_script(OLD_KEY_BROWSER % json.dumps(list(used)))
    page.goto("https://fildeau.test/appareils/")
    page.get_by_role("button", name="Activer").click()
    expect(page.get_by_role("alert")).to_have_text("Reçu par le serveur.")
    assert page.evaluate("window.asked") == asked


def _reminder(page: Page, phone: dict, known: str = ""):
    """L'accueil d'un appareil simulé ; rend la ligne une fois la décision prise."""
    html = REMINDER_PAGE.format(known=known, script=DEVICES_JS.read_text(encoding="utf-8"))
    page.route(
        "https://fildeau.test/**",
        lambda route: route.fulfill(status=200, content_type="text/html", body=html),
    )
    page.add_init_script(FAKE_PHONE % json.dumps(phone))
    page.goto("https://fildeau.test/")
    line = page.locator("#ntf-reminder")
    expect(line).to_have_attribute("data-checked", "1")
    return line


@DESK
@pytest.mark.parametrize(
    ("phone", "known", "shown"),
    [
        pytest.param({"touch": True, "permission": "default"}, False, True, id="jamais-activees"),
        pytest.param({"touch": True, "permission": "denied"}, False, True, id="refusees"),
        pytest.param(
            {"touch": True, "permission": "granted", "endpoint": ENDPOINT},
            False,
            True,
            id="appareil-retire",
        ),
        pytest.param(
            {"touch": True, "permission": "granted", "endpoint": ENDPOINT},
            True,
            False,
            id="activees",
        ),
        pytest.param({"touch": False, "permission": "default"}, False, False, id="ordinateur"),
    ],
)
def test_the_home_reminder_shows_when_this_phone_gets_no_alerts(
    page: Page, phone: dict, known: bool, shown: bool
):
    """Constat R48-5 (D-644) : la ligne de l'accueil se montre quand ce téléphone ne reçoit pas
    les alertes (jamais activées, refusées, ou appareil retiré par la Direction) ; jamais sur un
    ordinateur ni quand l'appareil est inscrit. Navigateur simulé : seul devices.js est en jeu."""
    digest = hashlib.sha256(ENDPOINT.encode()).hexdigest() if known else ""
    line = _reminder(page, phone, digest)
    expect(line).to_be_visible(visible=shown)


@DESK
def test_the_home_reminder_closes_for_this_phone_until_alerts_arrive(page: Page):
    """« Fermer » cache la ligne sur ce téléphone, aux visites suivantes aussi ; une fois les
    alertes activées puis l'appareil retiré, elle revient."""
    line = _reminder(page, {"touch": True, "permission": "granted", "endpoint": ENDPOINT})
    line.get_by_role("button", name="Fermer").click()
    expect(line).to_be_hidden()
    page.reload()
    expect(line).to_have_attribute("data-checked", "1")
    expect(line).to_be_hidden()

    page.unroute_all()
    digest = hashlib.sha256(ENDPOINT.encode()).hexdigest()
    expect(
        _reminder(page, {"touch": True, "permission": "granted", "endpoint": ENDPOINT}, digest)
    ).to_be_hidden()
    page.unroute_all()
    expect(
        _reminder(page, {"touch": True, "permission": "granted", "endpoint": ENDPOINT})
    ).to_be_visible()


@DESK
def test_the_device_in_hand_is_named_and_the_bell_stops_offering_it(page: Page):
    """Constat R58-4 : l'appareil qu'on tient, déjà inscrit, est « Cet appareil » dans la liste,
    et lui seul ; le lien de la cloche ne le propose plus ; « Essayer » et « Retirer », côte à
    côte, ont la même hauteur. Navigateur simulé : seuls devices.js et site.css sont en jeu."""
    point = base64.urlsafe_b64encode(b"\x04" + bytes(64)).rstrip(b"=").decode()
    mine = hashlib.sha256(b"https://fcm.googleapis.com/fcm/send/tenu").hexdigest()
    other = hashlib.sha256(b"https://fcm.googleapis.com/fcm/send/autre").hexdigest()
    html = HELD_PAGE.format(
        point=point,
        mine=mine,
        other=other,
        css=SITE_CSS.read_text(encoding="utf-8"),
        script=DEVICES_JS.read_text(encoding="utf-8"),
    )
    page.route(
        "https://fildeau.test/**",
        lambda route: route.fulfill(status=200, content_type="text/html", body=html),
    )
    page.add_init_script(HELD_BROWSER)
    page.goto("https://fildeau.test/appareils/")
    expect(page.get_by_text("Cet appareil reçoit les notifications")).to_be_visible()
    marks = page.locator("[data-this]")
    expect(marks.nth(1)).to_be_visible()
    expect(marks.nth(0)).to_be_hidden()
    expect(page.locator(".ntf-devices-hint")).to_be_hidden()
    tried = page.get_by_role("button", name="Essayer").bounding_box()
    removed = page.locator("summary", has_text="Retirer").bounding_box()
    assert tried and removed and tried["height"] == removed["height"], (tried, removed)
