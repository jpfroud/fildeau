"""Un chantier de bout en bout (lot F5, spec 011, T041, T059, T060).

Trois des cinq critères du lot : les étapes au planning de chaque intervenant de son équipe
(semaine, jour « Sur chantier », repère du mois, sa semaine « Étape n sur 3 ») et le chantier
dans son onglet « Chantiers » ; le rappel sans photo quand une étape se termine ; « À facturer »
jusqu'à la référence de la facture. Le retard et les prix ont leurs tests d'intégration (T017,
T029, T033) ; ici, l'intervenant ne voit en plus ni le client, ni le devis. Chaque écran du lot
passe axe-core, et sans défilement horizontal à 320 px au téléphone (SC-006).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py : chaque passage invente
son propre chantier, les deux formats d'écran partageant la même base. Les mots du parcours sont
tirés au hasard ; le pire cas (un mot de 30 lettres larges) a son propre parcours, à 320 px.
"""

import os
import re
import secrets
import string
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, menu, section_tab
from tests.files import PDF, image_bytes

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
NUMBER = re.compile(r"/chantiers/(CH-\d{4}-\d{3,})/$")
TEAM = ("Démo Technicien", "Démo Technicien 2")
PHONE = {"width": 390, "height": 844}
NARROW = {"width": 320, "height": 700}
WEEKS_SEARCHED = 4
# Un numéro en bouton, ajouté après le titre.
PHONE_LINK = """(title) => title.insertAdjacentHTML(
  "afterend", '<a class="button call" href="tel:+41220000000">Appeler</a>')"""
# Pire cas des mots longs : le 19.12.2026, un tirage de lettres larges débordait à 320 px en CI
# (polices du serveur de CI, plus larges qu'en local). Un seul mot de 30 lettres, sans coupure
# possible : la plus large des majuscules, puis la plus large des minuscules.
WIDE = "W" + "m" * 29
# Les éléments les plus profonds qui dépassent à droite (le texte masqué, comme celui des
# lecteurs d'écran, ne compte pas) : le message d'un échec.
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

VIEWPORTS = [
    pytest.param("telephone", marks=pytest.mark.browser_context_args(viewport=PHONE)),
    pytest.param(
        "bureau",
        marks=pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800}),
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


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _sideways(page: Page) -> list[str]:
    return page.evaluate(SIDEWAYS)


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core sur l'écran affiché (research.md R11)."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


def _finish_button(page: Page, rank: int):
    """« Terminer l'étape n » : sur sa ligne pour l'étape où l'on travaille, sinon dans « ⋯ »
    (D-803), ouvert ici."""
    button = page.get_by_role("button", name=f"Terminer l'étape {rank}")
    if not button.is_visible():
        page.locator(".ws-step").nth(rank - 1).locator(".ws-gestures > summary").click()
    return button


def _reopen_is_in_the_menu(page: Page, rank: int) -> None:
    """D-803 (s1-10) : une étape terminée n'a que « ⋯ », 44 px, sur la ligne de son rang ; il
    s'ouvre dans la carte, avec « Rouvrir »."""
    step = page.locator(".ws-step").nth(rank - 1)
    dots = step.locator(".ws-gestures > summary")
    title, box = step.locator(".ws-step-rank").bounding_box(), dots.bounding_box()
    assert min(box["width"], box["height"]) >= 44
    assert box["y"] <= title["y"] + title["height"] / 2 <= box["y"] + box["height"]
    button = step.get_by_role("button", name=f"Rouvrir l'étape {rank}")
    expect(button).to_have_count(0)
    dots.click()
    expect(button).to_be_visible()
    assert button.bounding_box()["height"] >= 44
    dots.click()


def _fits_narrow(page: Page) -> None:
    """Aucun défilement horizontal sur le plus petit téléphone (320 px), puis retour à 390."""
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page), _sideways(page)
    page.set_viewport_size(PHONE)


def _today() -> date:
    return datetime.now(ZoneInfo("Europe/Zurich")).date()


def _next_monday() -> date:
    """Lundi prochain (heure suisse) : l'étape commence après aujourd'hui, quel que soit le jour."""
    today = _today()
    return today + timedelta(days=7 - today.weekday())


def _worksites(page: Page) -> None:
    """« Chantiers » : onglet du bas du terrain au téléphone (lot F5), entrée du menu sinon."""
    tab = page.locator(".tabbar").get_by_role("link", name="Chantiers", exact=True)
    if tab.is_visible():
        tab.click()
    else:
        menu(page).get_by_role("link", name="Chantiers", exact=True).click()
    expect(page.get_by_role("heading", name="Chantiers", exact=True)).to_be_visible()


def _create(page: Page, token: str, name: str) -> str:
    _worksites(page)
    # Une liste vide a aussi « Nouveau chantier » dans sa carte (D-535) : celui de l'en-tête.
    page.locator("main").get_by_role("link", name="Nouveau chantier").first.click()
    expect(page.get_by_role("heading", name="Nouveau chantier")).to_be_visible()
    page.get_by_label(_label("Nom du chantier")).fill(name)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Famille {token}")
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"Chemin {token}")
    page.get_by_label(_label("N°")).fill("3")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Référence du devis (bexio) (facultatif)")).fill(f"DEV-{token}")
    page.get_by_label(_label("Montant du devis (CHF) (facultatif)")).fill("45000")
    for member in TEAM:
        page.get_by_label(member, exact=True).check()
    _accessible(page)
    page.get_by_role("button", name="Créer le chantier").click()
    expect(page).to_have_url(NUMBER)
    number = NUMBER.search(page.url).group(1)
    expect(page.get_by_text(f"Chantier {number} créé.")).to_be_visible()
    return number


def _add_step(page: Page, label: str, start: date, end: date) -> None:
    page.get_by_role("link", name="Ajouter une étape").click()
    expect(page.get_by_role("heading", name="Nouvelle étape")).to_be_visible()
    page.get_by_label(_label("Nom de l'étape")).fill(label)
    page.get_by_label(_label("Début")).fill(start.isoformat())
    page.get_by_label(_label("Fin")).fill(end.isoformat())
    for member in TEAM:
        page.get_by_label(member, exact=True).check()
    page.get_by_role("button", name="Ajouter l'étape").click()
    expect(page.get_by_text(f"Étape « {label} » ajoutée.")).to_be_visible()


def _bars_week(page: Page, first: date, bar: re.Pattern) -> None:
    """La semaine du bureau où l'étape occupe un jour : la première des semaines qu'elle couvre
    sans fermeture complète (une fermeture de l'entreprise n'est jamais « occupée », D-271)."""
    for week in range(WEEKS_SEARCHED):
        page.goto(f"{BASE_URL}/planning/?semaine={(first + timedelta(weeks=week)).isoformat()}")
        # La grille dès 768 px, la liste par jour au téléphone (R-135) : celle qui se voit.
        if page.locator(".planning, .plan-days").get_by_role("link", name=bar).count():
            return
    pytest.fail("Aucune barre verte de l'étape au planning du bureau.")


def _screen_ok(page: Page, path: str, screen: str) -> None:
    """Un écran du lot : axe-core sans violation grave, aucun défilement horizontal (320 px
    compris au téléphone)."""
    page.goto(f"{BASE_URL}{path}")
    expect(page.locator("main")).to_be_visible()
    assert _no_horizontal_scroll(page), (path, _sideways(page))
    _accessible(page)
    if screen == "telephone":
        _fits_narrow(page)


def _on_site_day(page: Page, first: date, line: str) -> date:
    """Le premier jour, dès le lundi, que le jour du planning dit « Sur chantier » pour l'étape
    (un jour fermé ne l'est jamais, D-271)."""
    for offset in range(WEEKS_SEARCHED * 7):
        day = first + timedelta(days=offset)
        page.goto(f"{BASE_URL}/planning/jour/?jour={day.isoformat()}")
        if page.get_by_text(line).count():
            return day
    pytest.fail("Aucun jour « Sur chantier » pour l'étape au planning du bureau.")


def _invoice_box(page: Page) -> None:
    section_tab(page, "Interventions", "À facturer")
    expect(
        page.get_by_role("heading", name=re.compile(r"^Chantiers terminés \(\d+\)$"))
    ).to_be_visible()


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_a_worksite_from_its_steps_to_its_invoice(page: Page, screen: str):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    name = f"Villa {token}"
    step = f"Pose {token}"
    first = _next_monday()
    last = first + timedelta(weeks=WEEKS_SEARCHED - 1, days=4)
    bar = re.compile(re.escape(f"{name} – {step}"))

    # Le bureau crée le chantier, son équipe et trois étapes : deux couvrent quatre semaines.
    _login(page, "bureau.demo")
    number = _create(page, token, name)
    _add_step(page, step, first, last)
    _add_step(page, f"Colonnes {token}", first, last)
    _add_step(page, f"Finitions {token}", last, last)
    expect(page.locator(".ws-head")).to_contain_text("En préparation")
    assert _no_horizontal_scroll(page)
    _accessible(page)
    if screen == "telephone":
        _fits_narrow(page)
    sheet = f"/chantiers/{number}/"
    for path in (
        "/chantiers/",
        "/chantiers/?etat=tous",
        f"{sheet}?onglet=photos",
        f"{sheet}?onglet=plans",
        f"{sheet}?onglet=documents",
        f"{sheet}modifier/",
        f"{sheet}etapes/nouvelle/",
        f"{sheet}photos/ajouter/",
        f"{sheet}observations/nouvelle/",
        f"{sheet}documents/ajouter/",
        "/",
    ):
        _screen_ok(page, path, screen)

    # Une barre verte sur la ligne de chacun des deux intervenants (FR-020).
    _bars_week(page, first, bar)
    for member in TEAM:
        if screen == "telephone":
            # R-135 : au téléphone, la semaine se lit par jour ; l'étape y est une fois par jour,
            # avec toute son équipe.
            link = page.locator(".plan-days").get_by_role("link", name=bar).first
            expect(link).to_be_visible()
            expect(link).to_contain_text(member)
            continue
        row = page.locator(".planning tbody tr").filter(
            has=page.get_by_role("rowheader", name=member, exact=True)
        )
        expect(row.get_by_role("link", name=bar).first).to_be_visible()
    assert _no_horizontal_scroll(page)
    _accessible(page)

    # Au jour : « Sur chantier », jamais « Disponible » (FR-021) ; au mois : le repère au casque.
    day = _on_site_day(page, first, f"Sur chantier : {name} – {step}")
    _screen_ok(page, f"/planning/jour/?jour={day.isoformat()}", screen)
    _screen_ok(page, f"/planning/mois/?mois={day:%Y-%m}", screen)
    # D-521 : le repère du chantier se désigne par sa forme (un casque), plus par sa couleur.
    expect(page.get_by_text("Repère avec un casque : sur chantier.")).to_be_attached()
    # La phrase du jour, et non un repère vert visible : le planning de démonstration remplit
    # chaque jour du mois en cours (seed_demo_planning) et la case montre d'abord qui est en
    # intervention ; le vert passe alors dans « +n ». Le premier mois qui finit un dimanche
    # (janvier 2027, sans jour du mois suivant dans la grille) en était vide (D-375).
    cell = page.locator(f'a.day-link[href$="?jour={day.isoformat()}"]')
    expect(cell).to_contain_text("sur chantier :")
    logout(page)

    # Chacun le trouve dans son onglet « Chantiers », sans le client ni le devis (D-221).
    for username in ("technicien2.demo", "technicien.demo"):
        _login(page, username)
        _worksites(page)
        page.locator("main").get_by_role("link", name=re.compile(re.escape(name))).click()
        expect(page).to_have_url(re.compile(rf"/chantiers/{number}/$"))
        expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
        for hidden in (f"Famille {token}", f"DEV-{token}", "45 000", "45000", "CHF"):
            # Expression régulière : casse exacte (un jeton tiré au sort comme « chfbuvwx »
            # faisait trouver « CHF » dans le nom du chantier).
            expect(page.get_by_text(re.compile(re.escape(hidden)))).to_have_count(0)
        assert _no_horizontal_scroll(page)
        _accessible(page)
        # Sa semaine : les cartes vertes « Étape n sur 3 » (s1-07) ; son accueil.
        _screen_ok(page, f"/mes-interventions/semaine/?semaine={day.isoformat()}", screen)
        cards = page.locator(".ws-job").filter(has_text=name)
        expect(cards.filter(has_text="Étape 1 sur 3").first).to_be_visible()
        expect(cards.filter(has_text="Étape 2 sur 3").first).to_be_visible()
        _screen_ok(page, "/", screen)
        _screen_ok(page, "/chantiers/", screen)
        if username == "technicien2.demo":
            logout(page)
    page.goto(f"{BASE_URL}{sheet}")

    # Le premier les termine sans photo : rappel, sans blocage (FR-012) ; le chantier est terminé.
    for rank, label in enumerate((step, f"Colonnes {token}", f"Finitions {token}"), start=1):
        _finish_button(page, rank).click()
        expect(page.get_by_role("heading", name="Étape sans photo")).to_be_visible()
        if rank == 1:
            _accessible(page)
        page.get_by_role("button", name="Terminer quand même").click()
        expect(page.get_by_text(f"Étape « {label} » terminée.")).to_be_visible()
        if rank == 1 and screen == "telephone":
            _reopen_is_in_the_menu(page, 1)
    expect(page.locator(".ws-head")).to_contain_text("Terminé")
    if screen == "telephone":
        _fits_narrow(page)
    logout(page)

    # « À facturer » le montre au bureau jusqu'à la référence de sa facture (FR-060).
    _login(page, "bureau.demo")
    _invoice_box(page)
    box = page.locator(".ws-to-invoice")
    # La ligne du chantier, dont le nom commence par le sien (lot F7 : le lien « Récapitulatif »
    # qui la suit le nomme aussi, « Récapitulatif du chantier … »).
    box.get_by_role("link", name=re.compile("^" + re.escape(name))).click()
    expect(page).to_have_url(re.compile(rf"/chantiers/{number}/$"))
    page.get_by_label(_label("Référence de la facture (bexio)")).fill(f"FA-{token}")
    page.get_by_role("button", name="Enregistrer la référence").click()
    expect(page.get_by_text(f"Chantier {number} facturé (FA-{token}).")).to_be_visible()
    _invoice_box(page)
    expect(box.get_by_role("link", name=re.compile(re.escape(name)))).to_have_count(0)
    assert _no_horizontal_scroll(page)
    _accessible(page)
    logout(page)


def _narrow(page: Page, path: str, wide: list) -> None:
    """Un écran à 320 px ; s'il défile de côté, il est noté avec ce qui dépasse (tous les écrans
    sont vus avant l'échec)."""
    if path:
        page.goto(f"{BASE_URL}{path}")
    expect(page.locator("main")).to_be_visible()
    if not _no_horizontal_scroll(page):
        wide.append((path or page.url, _sideways(page)))


def _links(page: Page, path: str, selector: str) -> list[str]:
    page.goto(f"{BASE_URL}{path}")
    found = page.locator(selector)
    return [found.nth(rank).get_attribute("href") for rank in range(found.count())]


def _observe(page: Page, sheet: str, text: str) -> None:
    page.goto(f"{BASE_URL}{sheet}observations/nouvelle/")
    page.get_by_label(_label("Votre observation")).fill(text)
    page.get_by_role("button", name="Enregistrer l'observation").click()
    expect(page.get_by_text("Observation enregistrée.")).to_be_visible()


def _photo(page: Page, sheet: str, step: str) -> None:
    page.goto(f"{BASE_URL}{sheet}photos/ajouter/")
    page.get_by_label(_label("Étape")).select_option(label=step)
    page.get_by_label(_label("Choisir des photos")).set_input_files(
        files=[{"name": f"{WIDE}.png", "mimeType": "image/png", "buffer": image_bytes()}]
    )
    page.get_by_role("button", name="Envoyer les photos").click()
    expect(page.get_by_text(f"1 photo ajoutée à l'étape « {step} ».")).to_be_visible()


def _document(page: Page, sheet: str, word: str) -> None:
    page.goto(f"{BASE_URL}{sheet}documents/ajouter/?nature=plan")
    # Plusieurs fichiers à la fois : « Choisir des fichiers », comme la rubrique (C-G11, D-409).
    page.get_by_label(_label("Choisir des fichiers")).set_input_files(
        files=[{"name": f"{word}.pdf", "mimeType": "application/pdf", "buffer": PDF}]
    )
    page.get_by_label(_label("Titre (facultatif)")).fill(f"Plan {word}")
    page.get_by_label("Montré à l'équipe").check()
    page.get_by_role("button", name="Ajouter", exact=True).click()
    expect(page.get_by_text(f"« Plan {word} » ajouté.")).to_be_visible()
    # Son fichier sur une seule ligne, sa fin lisible (« Wmm…mmmm.pdf »).
    page.goto(f"{BASE_URL}{sheet}?onglet=plans")
    name = page.locator(".ws-doc .file-name")
    expect(name.locator(".file-name-end")).to_be_visible()
    box, sheet_box = name.bounding_box(), page.locator(".ws-doc").bounding_box()
    assert box["x"] + box["width"] <= sheet_box["x"] + sheet_box["width"]
    lines = "(n) => n.getBoundingClientRect().height / parseFloat(getComputedStyle(n).lineHeight)"
    assert round(name.evaluate(lines)) == 1


@pytest.mark.browser_context_args(viewport=NARROW)
def test_long_words_never_scroll_sideways(page: Page):
    """Pire cas, toujours le même : un mot de 30 lettres larges dans le nom, le client, la rue, la
    référence du devis, deux étapes (l'une en retard, l'autre en cours), une photo, une
    observation, un plan et la référence de la facture. Aucun écran des chantiers ne défile de
    côté à 320 px, au bureau comme au terrain, du chantier en cours à « À facturer » (SC-006)."""
    today = _today()
    wide = []
    name = f"Villa {WIDE}"
    current = f"Pose {WIDE}"
    _login(page, "bureau.demo")
    number = _create(page, WIDE, name)
    sheet = f"/chantiers/{number}/"
    _add_step(page, WIDE, today - timedelta(days=9), today - timedelta(days=2))
    _add_step(page, current, today, today + timedelta(weeks=WEEKS_SEARCHED))
    _photo(page, sheet, current)
    _observe(page, sheet, f"Fuite {WIDE}")
    _document(page, sheet, WIDE)
    steps = _links(page, sheet, "main a[href*='/etapes/'][href$='/modifier/']")
    documents = _links(
        page, f"{sheet}?onglet=plans", "main a[href*='/documents/'][href$='/modifier/']"
    )
    assert len(steps) == 2 and len(documents) == 1
    for path in (
        "/chantiers/",
        "/chantiers/?etat=tous",
        f"/chantiers/?q={WIDE}",
        sheet,
        f"{sheet}?onglet=photos",
        f"{sheet}?onglet=plans",
        f"{sheet}?onglet=documents",
        f"{sheet}modifier/",
        f"{sheet}etapes/nouvelle/",
        f"{sheet}photos/ajouter/",
        f"{sheet}observations/nouvelle/",
        f"{sheet}documents/ajouter/",
        *steps,
        *documents,
        "/",
        f"/planning/?semaine={today.isoformat()}",
        f"/planning/mois/?mois={today:%Y-%m}",
    ):
        _narrow(page, path, wide)
    day = _on_site_day(page, today, f"Sur chantier : {name} – {current}")
    _narrow(page, f"/planning/jour/?jour={day.isoformat()}", wide)
    logout(page)

    # Au terrain : accueil, liste, fiche et formulaires, puis il termine les deux étapes.
    _login(page, "technicien.demo")
    for path in (
        "/",
        "/chantiers/",
        sheet,
        f"{sheet}?onglet=photos",
        f"{sheet}?onglet=plans",
        f"{sheet}?onglet=documents",
        f"{sheet}photos/ajouter/",
        f"{sheet}observations/nouvelle/",
        f"/mes-interventions/semaine/?semaine={day.isoformat()}",
    ):
        _narrow(page, path, wide)
    # La première étape, sans photo, passe par le rappel ; la seconde a la sienne.
    page.goto(f"{BASE_URL}{sheet}")
    _finish_button(page, 1).click()
    expect(page.get_by_role("heading", name="Étape sans photo")).to_be_visible()
    _narrow(page, "", wide)
    page.get_by_role("button", name="Terminer quand même").click()
    expect(page.get_by_text(f"Étape « {WIDE} » terminée.")).to_be_visible()
    _narrow(page, "", wide)
    _finish_button(page, 2).click()
    expect(page.get_by_text(f"Étape « {current} » terminée.")).to_be_visible()
    expect(page.locator(".ws-head")).to_contain_text("Terminé")
    _narrow(page, "", wide)
    logout(page)

    # Au bureau : « À facturer », puis la référence de la facture sur la fiche.
    _login(page, "bureau.demo")
    _invoice_box(page)
    _narrow(page, "", wide)
    page.goto(f"{BASE_URL}{sheet}")
    page.get_by_label(_label("Référence de la facture (bexio)")).fill(f"FA-{WIDE}")
    page.get_by_role("button", name="Enregistrer la référence").click()
    expect(page.get_by_text(f"Chantier {number} facturé (FA-{WIDE}).")).to_be_visible()
    _narrow(page, "", wide)
    logout(page)
    assert not wide, wide


PHONES = ({"width": 440, "height": 956}, {"width": 390, "height": 844})
PERIODS_ON_ONE_LINE = """[...document.querySelectorAll('.ws-step .stp-period')].every(period => {
    const rects = period.getClientRects();
    const line = period.closest('.ws-line').getBoundingClientRect();
    return rects.length === 1 && rects[0].right <= line.right + 0.5;
})"""


def test_the_current_step_shows_on_arrival_on_a_phone(page: Page):
    """Haut de la fiche au téléphone, rapproché de s1-10 : à 440 × 956 (le plus grand iPhone),
    trois étapes et les quatre tuiles se voient en entier à l'arrivée (R31-5, R33-9, D-803) ; à
    390 × 844, le titre, les dates et la pastille de l'étape en cours, la deuxième. Deux photos
    sur les deux premières étapes, comme la maquette ; onglets sur une ligne ; rien ne défile de
    côté."""
    today = _today()
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    done, current = f"Dépose {token}", f"Colonnes {token}"
    _login(page, "bureau.demo")
    number = _create(page, token, f"Rénovation {token}")
    sheet = f"/chantiers/{number}/"
    _add_step(page, done, today - timedelta(days=6), today - timedelta(days=2))
    _add_step(page, current, today - timedelta(days=1), today + timedelta(days=5))
    _add_step(page, f"Appareillage {token}", today + timedelta(days=6), today + timedelta(days=9))
    for step in (done, done, current, current):
        _photo(page, sheet, step)
    page.goto(f"{BASE_URL}{sheet}")
    _finish_button(page, 1).click()
    expect(page.get_by_text(f"Étape « {done} » terminée.")).to_be_visible()
    logout(page)

    _login(page, "technicien.demo")
    for size in PHONES:
        page.set_viewport_size(size)
        page.goto(f"{BASE_URL}{sheet}")
        bar = page.locator(".tabbar").bounding_box()["y"]
        step = page.locator(".ws-step--current")
        expect(step).to_contain_text(current)
        if size["width"] == 440:
            tiles = page.locator(".ws-main .ws-actions")
            expect(tiles.locator(".ws-action")).to_have_count(4)
            box = tiles.bounding_box()
            assert box["y"] + box["height"] <= bar
        else:
            for part in (".ws-step-title", ".ws-step-body > .ws-line", ".ws-step-state .status"):
                box = step.locator(part).first.bounding_box()
                assert box["y"] + box["height"] <= bar, part
            _accessible(page)
        assert page.evaluate(
            "[...document.querySelectorAll('.ws-tab')].every(t => t.scrollWidth <= t.clientWidth)"
        )
        # La période d'une étape tient sur une ligne (détail de s1-10) : un seul morceau de texte,
        # qui ne dépasse pas de sa ligne, pour chacune des trois étapes.
        expect(page.locator(".ws-step .stp-period")).to_have_count(3)
        assert page.evaluate(PERIODS_ON_ONE_LINE), size
        assert _no_horizontal_scroll(page)


GESTURES_ABOVE_THE_TABS = """() => {
  const list = document.querySelector('.ws-gestures[open] > .ws-gestures-list');
  const bar = document.querySelector('.tabbar').getBoundingClientRect();
  return list && list.getBoundingClientRect().bottom <= bar.top;
}"""
JUST_ABOVE_THE_TABS = """(dots) => window.scrollBy(0, dots.getBoundingClientRect().bottom + 8
  - document.querySelector('.tabbar').getBoundingClientRect().top)"""


def test_the_gestures_come_into_view_and_the_notes_stay_folded(page: Page):
    """D-803, au téléphone : « ⋯ » ouvert tout en bas de l'écran amène ses gestes au-dessus des
    onglets, sans perdre « ⋯ » de vue ; de retour sur « Étapes » par un onglet (échange HTMX), les
    observations sont encore repliées. À l'ordinateur, elles restent ouvertes."""
    today = _today()
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    _login(page, "bureau.demo")
    number = _create(page, token, f"Cuisine {token}")
    sheet = f"/chantiers/{number}/"
    for rank in range(4):
        _add_step(page, f"Pose {rank} {token}", today, today + timedelta(days=rank))
    _observe(page, sheet, f"Vanne à revoir {token}")

    page.set_viewport_size(PHONES[0])
    page.goto(f"{BASE_URL}{sheet}")
    dots = page.locator(".ws-step").last.locator(".ws-gestures > summary")
    dots.evaluate(JUST_ABOVE_THE_TABS)
    dots.click()
    page.wait_for_function(GESTURES_ABOVE_THE_TABS, timeout=5000)
    assert dots.bounding_box()["y"] >= 0

    notes = page.locator(".ws-step-notes")
    for width, folded in ((PHONES[0], True), ({"width": 1280, "height": 800}, False)):
        page.set_viewport_size(width)
        page.goto(f"{BASE_URL}{sheet}")
        for _ in range(2):  # à l'arrivée, puis de retour par les onglets
            expect(page.locator(".ws-step-notes:not([open])")).to_have_count(1 if folded else 0)
            expect(notes).to_have_count(1)
            page.locator(".ws-tab", has_text="Photos").click()
            expect(notes).to_have_count(0)
            page.locator(".ws-tab", has_text="Étapes").click()
            expect(notes).to_have_count(1)
        expect(page.locator(".ws-step-notes:not([open])")).to_have_count(1 if folded else 0)
    logout(page)


def test_a_priced_document_says_why_the_team_cannot_see_it(page: Page):
    """Recette R34-1 : « Contient des prix » coché, « Montré à l'équipe » est grisé et la raison
    est écrite avec les deux choix ; décochée, l'aide du groupe revient."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    _login(page, "bureau.demo")
    number = _create(page, token, f"Atelier {token}")
    page.goto(f"{BASE_URL}/chantiers/{number}/documents/ajouter/")
    choices = page.get_by_role("group", name="Visibilité")
    prices = page.get_by_label(_label("Contient des prix"))
    office, team = (
        choices.get_by_label(name, exact=True) for name in ("Bureau seulement", "Montré à l'équipe")
    )
    usual = "Montré à l'équipe : l'équipe du chantier le voit au téléphone."
    why = "Montré à l'équipe : impossible avec des prix."
    colour = "(input) => getComputedStyle(input.closest('label')).color"
    expect(choices).to_contain_text(usual)
    assert team.evaluate(colour) == office.evaluate(colour)
    prices.check()
    expect(team).to_be_disabled()
    expect(choices).to_contain_text(why)
    expect(choices).not_to_contain_text(usual)
    assert team.evaluate(colour) != office.evaluate(colour)
    _accessible(page)
    prices.uncheck()
    expect(team).to_be_enabled()
    expect(choices).to_contain_text(usual)
    expect(choices).not_to_contain_text(why)
    logout(page)


def test_the_usual_steps_open_apart_and_keep_the_new_worksite(page: Page):
    """Relecture iOS R-127 (D-539) : « Modifier la liste des étapes habituelles », dans « Nouveau
    chantier », s'ouvre dans un nouvel onglet ; ce qui est déjà tapé reste dans le premier. La
    page des étapes a son titre et sa flèche de retour, sans onglet seul au Bureau."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    _login(page, "bureau.demo")
    _worksites(page)
    # Une liste vide a aussi « Nouveau chantier » dans sa carte (D-535) : celui de l'en-tête.
    page.locator("main").get_by_role("link", name="Nouveau chantier").first.click()
    name = page.get_by_label(_label("Nom du chantier"))
    name.fill(f"Villa {token}")
    with page.expect_popup() as opened:
        page.get_by_role(
            "link", name=re.compile("Modifier la liste des étapes habituelles")
        ).click()
    usual = opened.value
    heading = usual.get_by_role("heading", name="Étapes habituelles des chantiers", level=1)
    expect(heading).to_be_visible()
    expect(usual.locator("nav.section-tabs")).to_have_count(0)
    expect(usual.locator(".page-head a.back")).to_have_count(1)
    usual.close()
    expect(page.get_by_role("heading", name="Nouveau chantier")).to_be_visible()
    expect(name).to_have_value(f"Villa {token}")
    logout(page)


def test_the_paper_has_nothing_to_touch(page: Page):
    """Imprimés, les chantiers, une fiche, le planning et le dépôt n'ont ni bouton, ni lien en
    bouton, ni champ de recherche (recette du 22.12.2026) ; des filtres, seul celui qui est choisi
    reste. Un numéro à appeler se lit encore."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    _login(page, "bureau.demo")
    number = _create(page, token, f"Villa {token}")
    touch = "main :is(button, .button, .link-button, input[type=search], .ws-actions a)"
    for path in ("/chantiers/", f"/chantiers/{number}/", "/planning/", "/depot/"):
        page.goto(f"{BASE_URL}{path}")
        expect(page.locator(touch).filter(visible=True).first).to_be_visible()
        page.emulate_media(media="print")
        expect(page.locator(touch).filter(visible=True)).to_have_count(0)
        page.emulate_media(media="screen")
    page.goto(f"{BASE_URL}/chantiers/")
    page.emulate_media(media="print")
    chosen = page.locator(".filter-links a").filter(visible=True)
    expect(chosen).to_have_text([re.compile("Actifs")])
    page.locator("main h1").evaluate(PHONE_LINK)
    expect(page.locator("main a.call")).to_be_visible()
    # La semaine sur une feuille couchée : « Démo / Technicien », jamais « Technicie / n ».
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto(f"{BASE_URL}/planning/")
    name = page.locator("table.planning th .worker-name", has_text=TEAM[0]).first
    expect(name).to_be_visible()
    lines = "(n) => n.getBoundingClientRect().height / parseFloat(getComputedStyle(n).lineHeight)"
    assert round(name.evaluate(lines)) <= 2
