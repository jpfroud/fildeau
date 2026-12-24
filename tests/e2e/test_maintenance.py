"""Entretiens périodiques de bout en bout (spécification 014, T038 ; SC-003, FR-013, FR-019, R15).

Le bureau enregistre un entretien depuis la fiche du lieu, en un seul formulaire, l'aperçu des
échéances sous les yeux avant l'enregistrement ; le passage quotidien crée la demande dans « À
planifier », marquée « Entretien » ; le bureau la planifie, l'intervenant habituel coché d'avance ;
le technicien la voit à l'accueil de son téléphone, sans prix, et la page des entretiens lui est
refusée. Suspendre, reprendre et arrêter ; envoi et suspension au clavier. Aucun écran ne défile
de côté à 320 px avec le pire cas des mots longs (polices de la CI), aucune erreur CSP.

Le passage quotidien est une tâche du serveur (minuteur systemd, « fildeau recurring-requests ») :
le parcours lance la même commande de gestion, sur la base du serveur de test (variables
d'environnement du job ou du kit), comme le minuteur le ferait.
"""

import os
import re
import secrets
import string
import subprocess  # nosec B404 : commande de gestion du dépôt, arguments fixes
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, new_request, section_tab

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
ROOT = Path(__file__).resolve().parents[2]
NUMBER = re.compile(r"/interventions/(\d{4}-\d{4,})/$")
RULE = re.compile(r"/entretiens/\d+/$")
WORKER = "Démo Technicien"
REQUESTS = "Bons régie / Demandes"
PHONE = {"width": 390, "height": 844}
NARROW = {"width": 320, "height": 700}
# Pire cas des mots longs (comme tests/e2e/test_worksites.py) : un mot de 30 lettres larges.
WIDE = "W" + "m" * 29
# Mots du prix et de la facturation, avec une majuscule ou un accent : un jeton de minuscules ne
# les forme jamais (le test reste stable).
PRICE = re.compile(r"CHF|Prix|À facturer|Facturation")
SIDEWAYS = """() => {
  const width = document.documentElement.clientWidth;
  // Aucune tolérance : le contrôle (scrollWidth <= innerWidth) échoue dès que le bord dépasse.
  const beyond = (box) => box.width > 0 && box.right > width + 0.01;
  const clipped = (element) => {
    for (let node = element; node && node !== document.body; node = node.parentElement) {
      if (getComputedStyle(node).overflowX !== "visible") return true;
    }
    return false;
  };
  const wide = new Map();
  for (const element of document.querySelectorAll("body *")) {
    const box = element.getBoundingClientRect();
    if (beyond(box)) wide.set(element, box.right);
  }
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  for (let node = texts.nextNode(); node; node = texts.nextNode()) {
    range.selectNodeContents(node);
    const box = range.getBoundingClientRect();
    const parent = node.parentElement;
    if (node.textContent.trim() && beyond(box) && !wide.has(parent) && !clipped(parent)) {
      wide.set(parent, box.right);
    }
  }
  const found = [...wide.keys()];
  return found
    .filter((element) => !found.some((other) => other !== element && element.contains(other)))
    .slice(0, 8)
    .map((element) => `${element.tagName.toLowerCase()}.${[...element.classList].join(".")} `
      + `(${Math.round(wide.get(element))} px)`);
}"""

OFFICE = [
    pytest.param(
        "bureau",
        marks=pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800}),
    ),
    pytest.param(
        "bureau-1024",
        marks=pytest.mark.browser_context_args(viewport={"width": 1024, "height": 768}),
    ),
]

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


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _today() -> date:
    """Jour du serveur (Europe/Zurich)."""
    return datetime.now(ZoneInfo("Europe/Zurich")).date()


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _sideways(page: Page) -> list[str]:
    return page.evaluate(SIDEWAYS)


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core sur l'écran affiché (research.md R11)."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


def _fits_narrow(page: Page, back: dict) -> None:
    """Aucun défilement de côté sur le plus petit téléphone (320 px), puis retour."""
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page), _sideways(page)
    page.set_viewport_size(back)


def _csp_errors(page: Page) -> list[str]:
    """Messages de la console qui signalent un blocage par la politique de sécurité (CSP)."""
    found: list[str] = []

    def note(message) -> None:
        if message.type == "error" and "Content Security Policy" in message.text:
            found.append(message.text)

    page.on("console", note)
    return found


def _new_request(page: Page, token: str, *, street: str, lodging: str, requester: str) -> str:
    """Une demande de la V1 sur un nouveau lieu : le lieu entre au répertoire, sa régie aussi."""
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(requester)
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(street)
    page.get_by_label(_label("N°")).fill("7")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("1er")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill(lodging)
    page.get_by_label(_label("Description de la demande")).fill(f"Robinet {token} qui fuit.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    return NUMBER.search(page.url).group(1)


def _place(page: Page) -> str:
    """Adresse de la fiche du lieu, lue sur la fiche de la demande affichée."""
    return page.locator("main a[href*='/repertoire/lieux/']").first.get_attribute("href")


def _add_rule(page: Page, place: str, *, subject: str, description: str, due: date) -> str:
    """« Ajouter un entretien » depuis la fiche du lieu : lieu choisi d'avance, régie proposée
    comme demandeur, aperçu des échéances avant l'enregistrement, un seul formulaire (SC-003).
    L'adresse de l'aperçu ne porte ni l'objet, ni la description, ni le jeton (R15). Renvoie
    l'adresse de la fiche de l'entretien."""
    page.goto(f"{BASE_URL}{place}")
    page.locator("main").get_by_role("link", name="Ajouter un entretien").click()
    expect(page.get_by_role("heading", name="Nouvel entretien")).to_be_visible()
    page.get_by_label(_label("Objet")).fill(subject)
    page.get_by_label(_label("Description")).fill(description)
    page.get_by_label(_label("Tous les")).fill("6")
    page.get_by_label(_label("Unité")).select_option("month")
    with page.expect_request(re.compile(r"/entretiens/apercu/")) as asked:
        page.get_by_label(_label("Prochaine échéance")).fill(due.isoformat())
    query = asked.value.url
    for hidden in ("subject", "description", "csrf", subject.split()[-1]):
        assert hidden not in query, query
    preview = page.locator("#rhythm-preview")
    expect(preview).to_contain_text("Tous les 6 mois")
    expect(preview).to_contain_text(f"Échéance le {due:%d.%m.%Y}")
    page.get_by_label(WORKER, exact=True).check()
    page.get_by_label(_label("Objet")).press("Enter")  # envoi au clavier (FR-019)
    expect(page).to_have_url(RULE)
    expect(page.get_by_text("Entretien enregistré.")).to_be_visible()
    expect(page.get_by_role("heading", name=subject)).to_be_visible()
    return RULE.search(page.url).group(0)


def _daily_pass() -> None:
    """Le passage quotidien, comme le minuteur du serveur : la commande de gestion, sur la même
    base que le serveur de test. Rien ne doit échouer (« errors=0 »)."""
    done = subprocess.run(  # noqa: S603  # nosec B603 : interpréteur et arguments fixes
        [sys.executable, str(ROOT / "manage.py"), "create_maintenance_requests"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-1000:] + done.stderr[-3000:]
    assert re.search(
        r"^RESULT maintenance created=\d+ deferred=\d+ errors=0$", done.stdout, re.M
    ), done.stdout


def _created(page: Page, rule: str) -> str:
    """Numéro de la seule demande créée par l'entretien (section « Demandes créées »)."""
    page.goto(f"{BASE_URL}{rule}")
    links = page.locator("main .rule-requests a")
    expect(links).to_have_count(1)
    return links.first.inner_text().removeprefix("Intervention ").strip()


def _plan_today(page: Page, number: str) -> None:
    """« Planifier » ce matin : l'échéance est sous les yeux, et la page dit si le jour choisi est
    après (R08-9) ; l'intervenant habituel de l'entretien est coché d'avance."""
    page.goto(f"{BASE_URL}/interventions/{number}/")
    page.get_by_role("link", name="Planifier", exact=True).click()
    expect(page.get_by_role("heading", name=f"Planifier l'intervention {number}")).to_be_visible()
    due = page.locator("#plan-due")
    expect(due).to_contain_text("Échéance le")
    after = "Le jour choisi est après l'échéance."
    page.get_by_label(_label("Premier jour")).fill((_today() + timedelta(days=60)).isoformat())
    expect(due).to_contain_text(after)
    # Le bloc des intervenants vient d'être remplacé : il écoute de nouveau le jour 20 ms après.
    expect(page.locator("#workers-day:not(.htmx-added)")).to_be_visible()
    page.get_by_label(_label("Premier jour")).fill(_today().isoformat())
    expect(due).not_to_contain_text(after)
    page.get_by_label("Matin", exact=True).check()
    expect(page.get_by_label(WORKER, exact=True)).to_be_checked()
    page.get_by_role("button", name="Enregistrer le rendez-vous").click()
    expect(page.get_by_text(f"Intervention {number} planifiée.")).to_be_visible()


def _rule_link(page: Page, subject: str):
    """Rangée d'un entretien : un lien dont le nom commence par l'objet (lieu, rythme, état)."""
    return page.locator("main").get_by_role("link", name=re.compile(rf"^{re.escape(subject)}\b"))


@pytest.mark.parametrize("screen", OFFICE)
def test_a_rule_from_the_place_to_the_planning(page: Page, screen: str):
    """Bureau à 1280 et 1024 px : du lieu à l'entretien, de la demande créée au planning, puis
    suspendre, reprendre et arrêter (US1, US2, US3, US5, US6)."""
    csp = _csp_errors(page)
    token = _token()
    due = _today() + timedelta(days=10)
    subject = f"Contrôle {token}"
    _login(page, "bureau.demo")
    _new_request(page, token, street=f"Rue {token}", lodging="App. 12", requester=f"Régie {token}")
    place = _place(page)
    page.goto(f"{BASE_URL}{place}")
    expect(page.locator("main .rule-block")).to_contain_text(
        "Aucun entretien périodique pour ce lieu."
    )

    rule = _add_rule(page, place, subject=subject, description="Vérifier la pompe.", due=due)
    expect(page.locator("main")).to_contain_text(f"Régie {token}")
    expect(page.locator(".detail-status")).to_contain_text("Actif")
    _accessible(page)
    page.goto(f"{BASE_URL}{place}")
    expect(page.locator("main .rule-block")).to_contain_text(subject)

    # Onglet « Entretiens » de la rubrique des demandes : les actifs d'abord.
    section_tab(page, REQUESTS, "Entretiens")
    expect(_rule_link(page, subject)).to_be_visible()
    _accessible(page)

    # Passage quotidien, rejoué : une seule demande, dans « À planifier », marquée « Entretien ».
    _daily_pass()
    _daily_pass()
    number = _created(page, rule)
    page.goto(f"{BASE_URL}/interventions/?page=9999")  # la plus récente : dernière page
    row = page.locator("main tr").filter(has=page.get_by_role("link", name=number, exact=True))
    expect(row).to_contain_text("Entretien")
    expect(row).to_contain_text(f"Échéance le {due:%d.%m.%Y}")
    page.goto(f"{BASE_URL}/interventions/{number}/")
    expect(page.locator("h1 .job-kind--maintenance")).to_have_text("Entretien")
    expect(page.locator("main")).to_contain_text(f"Échéance le {due:%d.%m.%Y}.")
    expect(page.locator(f"main a[href='{rule}']").first).to_be_visible()
    _accessible(page)

    _plan_today(page, number)
    page.goto(f"{BASE_URL}/planning/?semaine={_today().isoformat()}")
    bar = page.locator(f".planning li.bar--maintenance a[href='/interventions/{number}/']")
    expect(bar.first).to_be_visible()

    # Suspendre au clavier, retrouver dans « Suspendus », reprendre, puis arrêter (définitif).
    page.goto(f"{BASE_URL}{rule}")
    page.get_by_role("button", name="Suspendre").focus()
    page.keyboard.press("Enter")
    expect(page.get_by_text("Entretien suspendu : aucune demande.")).to_be_visible()
    expect(page.locator(".detail-status")).to_contain_text("Suspendu")
    page.goto(f"{BASE_URL}/entretiens/?etat=suspendus")
    expect(_rule_link(page, subject)).to_be_visible()
    page.goto(f"{BASE_URL}{rule}")
    page.get_by_role("button", name="Reprendre").click()
    expect(page.get_by_text(re.compile("^Entretien repris"))).to_be_visible()
    page.get_by_role("link", name="Arrêter définitivement", exact=True).click()
    expect(page.get_by_role("heading", name="Arrêter l'entretien")).to_be_visible()
    _accessible(page)
    page.get_by_role("button", name="Arrêter définitivement").click()
    expect(page.get_by_text("Entretien arrêté.")).to_be_visible()
    expect(page.locator(".detail-status")).to_contain_text("Arrêté")
    expect(page.locator("main").get_by_role("link", name="Modifier", exact=True)).to_have_count(0)
    page.goto(f"{BASE_URL}/entretiens/?etat=arretes")
    expect(_rule_link(page, subject)).to_be_visible()
    assert _no_horizontal_scroll(page)
    assert not csp, csp


def test_the_new_address_of_a_rule_can_be_read(page: Page):
    """R08-1 : « Rue » et « N° » faisaient 29 px de large, hors de leur cadre. À toutes les
    largeurs, chaque champ de l'adresse se lit, dans son cadre, sans défilement de côté."""
    _login(page, "bureau.demo")
    for width in (1440, 1280, 820, 440, 320):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(f"{BASE_URL}/entretiens/nouveau/?nouvelle=1&adresse=Rue%20de%20l%27Essai%2012")
        expect(page.get_by_label(_label("Rue"))).to_have_value("Rue de l'Essai")
        card = page.locator("fieldset.section").first.bounding_box()
        for name, least in (("Rue", 120), ("N°", 60), ("NPA", 60), ("Localité", 100)):
            box = page.get_by_label(_label(name)).bounding_box()
            assert box["width"] >= least, (width, name, box)
            assert box["x"] + box["width"] <= card["x"] + card["width"], (width, name, box)
        assert _no_horizontal_scroll(page), (width, _sideways(page))


@pytest.mark.browser_context_args(viewport=PHONE)
def test_the_technician_sees_the_entretien_and_never_the_rules(page: Page):
    """Téléphone à 390 et 320 px : la carte « Entretien » à l'accueil du technicien, sa fiche sans
    prix, et la page des entretiens refusée (403) (US5, FR-013, FR-015)."""
    csp = _csp_errors(page)
    token = _token()
    subject = f"Contrôle {token}"
    _login(page, "bureau.demo")
    _new_request(page, token, street=f"Rue {token}", lodging="App. 3", requester=f"Régie {token}")
    rule = _add_rule(
        page, _place(page), subject=subject, description="Vérifier.", due=_today() + timedelta(5)
    )
    _daily_pass()
    number = _created(page, rule)
    _plan_today(page, number)
    logout(page)

    _login(page, "technicien.demo")
    expect(page.get_by_role("heading", name="Mes interventions du jour")).to_be_visible()
    card = page.get_by_role("link", name=re.compile(rf"intervention {re.escape(number)}\b")).first
    expect(card).to_be_visible()
    expect(card.locator(".job-kind--maintenance")).to_have_text("Entretien")
    expect(page.locator("main")).not_to_contain_text(PRICE)
    _accessible(page)
    _fits_narrow(page, PHONE)

    card.click()
    expect(page.locator("h1")).to_contain_text("Entretien")
    expect(page.locator("main")).not_to_contain_text(PRICE)
    expect(page.locator("main")).not_to_contain_text("Entretien périodique")  # encadré du bureau
    _accessible(page)
    _fits_narrow(page, PHONE)

    response = page.goto(f"{BASE_URL}/entretiens/")
    assert response is not None and response.status == 403
    expect(page.get_by_role("heading", name="Accès refusé")).to_be_visible()
    assert not csp, csp


def _narrow(page: Page, path: str, wide: list) -> None:
    """Un écran à 320 px ; s'il défile de côté, il est noté avec ce qui dépasse (tous les écrans
    sont vus avant l'échec)."""
    if path:
        page.goto(f"{BASE_URL}{path}")
    expect(page.locator("main")).to_be_visible()
    if not _no_horizontal_scroll(page):
        wide.append((path or page.url, _sideways(page)))


@pytest.mark.browser_context_args(viewport=NARROW)
def test_long_words_never_scroll_sideways(page: Page):
    """Pire cas, toujours le même : un mot de 30 lettres larges dans la rue, le logement, la régie,
    l'objet et la description. Aucun écran des entretiens ne défile de côté à 320 px, au bureau
    comme au terrain, de la saisie à l'arrêt (SC-006 de la V1, look du lot)."""
    wide = []
    subject = f"Contrôle {WIDE}"
    today = _today()
    _login(page, "bureau.demo")
    _new_request(page, WIDE, street=WIDE, lodging=f"App. {WIDE}", requester=f"Régie {WIDE}")
    place = _place(page)
    _narrow(page, f"/entretiens/nouveau/?adresse={WIDE}", wide)
    expect(page.locator("main").get_by_role("link", name=re.compile(WIDE)).first).to_be_visible()
    _narrow(page, f"/entretiens/nouveau/?lieu={place.rstrip('/').rsplit('/', 1)[-1]}", wide)
    rule = _add_rule(page, place, subject=subject, description=f"Vérifier {WIDE}.", due=today)
    _daily_pass()
    number = _created(page, rule)
    _plan_today(page, number)
    for path in (
        "/entretiens/",
        "/entretiens/nouveau/",
        rule,
        f"{rule}modifier/",
        f"{rule}modifier/?changer=1",
        f"{rule}arreter/",
        place,
        f"/interventions/{number}/",
        f"/interventions/{number}/journal/",
        "/interventions/",
        "/",
        f"/planning/?semaine={today.isoformat()}",
        f"/planning/jour/?jour={today.isoformat()}",
    ):
        _narrow(page, path, wide)
    page.goto(f"{BASE_URL}{rule}")
    page.get_by_role("button", name="Suspendre").click()
    expect(page.get_by_text("Entretien suspendu : aucune demande.")).to_be_visible()
    _narrow(page, "", wide)
    _narrow(page, "/entretiens/?etat=suspendus", wide)
    page.goto(f"{BASE_URL}{rule}arreter/")
    page.get_by_role("button", name="Arrêter définitivement").click()
    expect(page.get_by_text("Entretien arrêté.")).to_be_visible()
    _narrow(page, "", wide)
    _narrow(page, "/entretiens/?etat=arretes", wide)
    logout(page)

    _login(page, "technicien.demo")
    _narrow(page, "/", wide)
    page.get_by_role("link", name=re.compile(rf"intervention {re.escape(number)}\b")).first.click()
    expect(page.locator("h1")).to_contain_text("Entretien")
    _narrow(page, "", wide)
    assert not wide, wide


def test_the_places_show_while_typing_the_address(page: Page):
    """Constat R08-1 : « Nouvel entretien » propose les lieux connus pendant la frappe de
    l'adresse, sans Entrée ni bouton ; la page ne change pas d'adresse."""
    token = _token()
    _login(page, "bureau.demo")
    _new_request(page, token, street=f"Rue {token}", lodging="App. 4", requester=f"Régie {token}")
    page.goto(f"{BASE_URL}/entretiens/nouveau/")
    page.get_by_label("Adresse de l'immeuble").press_sequentially(f"Rue {token}")
    expect(page.locator("#lieux a.suggestion").first).to_be_visible()
    assert "adresse=" not in page.url
