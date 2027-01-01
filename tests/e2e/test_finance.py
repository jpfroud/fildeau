"""Le suivi financier d'un chantier de bout en bout (lot F7, spec 020, T030).

- Au téléphone, un intervenant de l'équipe note un travail supplémentaire avec deux photos, par la
  quatrième tuile de la fiche (s1-10), et ne voit ni son état ni aucun mot réservé au bureau.
- Au bureau : classement « À facturer », un acompte en saisie suisse, le budget d'heures.
- La Direction règle le coût horaire dans Paramètres et lit la rentabilité de la carte.
- Fin du chantier : « À facturer » compte le travail et mène au récapitulatif, dont « Imprimer »
  appelle l'impression du navigateur.
- Chaque écran du lot passe axe-core, au téléphone (390 × 844) et au bureau (1280 × 800) ; aucun
  défilement horizontal à 320 px avec le pire cas fixe (« W » puis 29 « m ») dans une
  description, une référence d'acompte et un nom, avec trois tuiles (terrain) et quatre (bureau).

Même serveur et mêmes comptes fictifs que tests/e2e/test_worksites.py : chaque passage invente
son propre chantier. Le coût horaire est un réglage unique : le parcours le règle à un montant
fictif, que la page relit ensuite.
"""

import re
import secrets
import string
from datetime import timedelta

import pytest
from playwright.sync_api import Page, Route, expect

from tests.e2e.shell import logout, section_tab
from tests.e2e.test_worksites import (
    BASE_URL,
    NARROW,
    VIEWPORTS,
    WIDE,
    _accessible,
    _add_step,
    _create,
    _invoice_box,
    _label,
    _login,
    _narrow,
    _no_horizontal_scroll,
    _screen_ok,
    _server_configured,  # noqa: F401 - fixture automatique du serveur des tests E2E
    _today,
)
from tests.files import image_bytes

pytestmark = pytest.mark.e2e

# Ce qu'un intervenant ne voit jamais (FR-020), cherché dans chacune de ses pages.
OFFICE_ONLY = (
    "À facturer",
    "Non facturable",
    "À classer",
    "À décider",
    "Noté après la facture",
    "ompris dans la facture",
    "Classer",
    "Acompte",
    "Budget",
    "Rentabilité",
    "Coût horaire",
    "Suivi financier",
    "Récapitulatif",
    "CHF",
)


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _photos(names: tuple[str, ...]) -> list[dict]:
    return [
        {"name": f"{name}.png", "mimeType": "image/png", "buffer": image_bytes()} for name in names
    ]


MICRO = "Le micro du clavier permet de la dicter."


def _touch_keeps(page: Page) -> None:
    """La même page sur un téléphone (écran tactile, sans souris) : la tuile « Prendre une photo »
    et l'aide du micro restent (C-F8, point 4 de D-581, revue GStack du lot f4)."""
    touch = page.context.browser.new_context(
        storage_state=page.context.storage_state(),
        has_touch=True,
        is_mobile=True,
        viewport={"width": 390, "height": 844},
    )
    try:
        phone = touch.new_page()
        phone.goto(page.url)
        expect(phone.locator(".file-pair > .touch-only")).to_be_visible()
        expect(phone.get_by_text(MICRO)).to_be_visible()
    finally:
        touch.close()


def _note_work(page: Page, sheet: str, text: str, step: str, photos: tuple[str, ...] = ()) -> None:
    """La tuile « Travaux supplémentaires » de la fiche, puis le formulaire (FR-001)."""
    page.goto(f"{BASE_URL}{sheet}")
    page.locator("a.ws-action--extra:visible").click()
    expect(
        page.get_by_role("heading", name="Ajouter un travail supplémentaire", exact=True)
    ).to_be_visible()  # C-F10, point 20 de f4
    # C-F8 (point 19 de f4) : avec une souris, ni « Prendre une photo » ni l'aide du micro ; elles
    # sont bien dans la page (revue GStack : `to_be_hidden` passe aussi quand rien n'est trouvé).
    for hidden in (page.get_by_text(MICRO), page.locator(".file-pair > .touch-only")):
        expect(hidden).to_have_count(1)
        expect(hidden).to_be_hidden()
    _touch_keeps(page)
    page.get_by_label(_label("Description du travail")).fill(text)
    page.get_by_label(_label("Étape")).select_option(label=step)
    if photos:
        page.get_by_label(_label("Choisir des photos")).set_input_files(files=_photos(photos))
    page.get_by_role("button", name="Enregistrer le travail").click()
    expect(page.get_by_text("Travail supplémentaire enregistré.")).to_be_visible()


def _tiles(page: Page, sheet: str) -> int:
    page.goto(f"{BASE_URL}{sheet}")
    return page.locator(".ws-action:visible").count()


def _tiles_follow_the_width(page: Page, sheet: str) -> None:
    """Constat 1 des captures iPad (D-610, s1-10) : plus étroit que 1024 px, la fiche du bureau
    prend toute la largeur et sa rangée des ajouts vient sous les étapes, sur une seule ligne à la
    tablette ; dès 1024 px, en tête de la colonne de droite. Jamais les deux à la fois."""
    before = page.viewport_size
    page.goto(f"{BASE_URL}{sheet}")
    for width, place in (
        (440, ".ws-main"),
        (820, ".ws-main"),
        (1023, ".ws-main"),
        (1024, ".ws-side"),
    ):
        page.set_viewport_size({"width": width, "height": 1000})
        expect(page.locator(".ws-action:visible")).to_have_count(4)
        expect(page.locator(f"{place} .ws-action:visible")).to_have_count(4)
        card, sheet_box = (page.locator(s).bounding_box() for s in (".ws-card", ".ws-layout"))
        assert (abs(card["width"] - sheet_box["width"]) < 1) == (width < 1024), width
    page.set_viewport_size({"width": 820, "height": 1180})
    lines = page.locator(".ws-action:visible").evaluate_all(
        "tiles => new Set(tiles.map((tile) => Math.round(tile.getBoundingClientRect().top))).size"
    )
    assert lines == 1
    page.set_viewport_size(before)


def _field_safe(page: Page) -> None:
    text = page.locator("body").inner_text()
    for word in OFFICE_ONLY:
        assert word not in text, (word, page.url)
    assert "fin-" not in page.content(), page.url


def _classify(page: Page, sheet: str, text: str) -> None:
    page.goto(f"{BASE_URL}{sheet}?onglet=etapes")
    page.get_by_role(
        "button", name=re.compile(rf"^Classer à facturer\s: {re.escape(text)}")
    ).click()
    expect(page.get_by_text(re.compile(r"classé «\sÀ facturer\s»"))).to_be_visible()


def _deposit(page: Page, sheet: str, amount: str, reference: str) -> None:
    page.goto(f"{BASE_URL}{sheet}")
    page.get_by_role("link", name="Ajouter un acompte").click()
    expect(page.get_by_role("heading", name="Ajouter un acompte")).to_be_visible()
    page.get_by_label(_label("Montant (CHF)")).fill(amount)
    page.get_by_label(_label("Référence bexio (facultatif)")).fill(reference)
    page.get_by_role("button", name="Enregistrer l'acompte").click()
    expect(page.get_by_text(re.compile(r"^Acompte de CHF\s.+ enregistré\.$"))).to_be_visible()


def _budget(page: Page, sheet: str, hours: str) -> None:
    page.goto(f"{BASE_URL}{sheet}modifier/")
    page.get_by_label(_label("Budget d'heures (facultatif)")).fill(hours)
    page.get_by_role("button", name="Enregistrer le chantier").click()
    # Lot L5 (C-G16) : une seule ligne d'heures, « … sur 80 h (…) », dans la carte « Heures ».
    expect(page.locator(".ws-hours-line")).to_contain_text(f" sur {hours} h (")


def _set_rate(page: Page, amount: str) -> None:
    section_tab(page, "Paramètres", "Coût horaire", heading="Paramètres")
    page.get_by_label(_label("Coût horaire moyen (CHF de l'heure)")).fill(amount)
    page.get_by_role("button", name="Enregistrer").click()
    # La réponse, pas l'historique : il est déjà à l'écran quand ce coût était déjà réglé. Un autre
    # montant pose d'abord la question (R37-3).
    answer = page.get_by_text(re.compile(r"^(Coût horaire enregistré|Aucune modification)"))
    question = page.get_by_role("heading", name="Changer le coût horaire ?")
    expect(answer.or_(question)).to_be_visible()
    if question.is_visible():
        page.get_by_role("button", name="Enregistrer").click()
    expect(answer).to_be_visible()
    expect(page.locator(".fin-cost-changes")).to_contain_text("de l'heure")


def _finish(page: Page, sheet: str, rank: int) -> None:
    """« Terminer l'étape n » ; le rappel sans photo, s'il vient, est confirmé (FR-012)."""
    page.goto(f"{BASE_URL}{sheet}")
    finish = page.get_by_role("button", name=f"Terminer l'étape {rank}")
    if not finish.is_visible():  # une étape à venir : dans « ⋯ » (D-803)
        page.locator(".ws-step").nth(rank - 1).locator(".ws-gestures > summary").click()
    finish.click()
    reminder = page.get_by_role("button", name="Terminer quand même")
    finished = page.get_by_text(re.compile(r"^Étape «\s.+\s» terminée\.$"))
    expect(reminder.or_(finished)).to_be_visible()
    if reminder.is_visible():
        reminder.click()
    expect(finished).to_be_visible()


def _printed(page: Page) -> int:
    """« Imprimer » appelle window.print, remplacé ici par un compteur (rien n'est imprimé)."""
    # « ; 0 » à la fin : evaluate appelle une expression qui vaut une fonction (le compteur
    # partirait à 1 avant le clic).
    page.evaluate("window.__printed = 0; window.print = () => { window.__printed += 1; }; 0")
    page.get_by_role("button", name="Imprimer").click()
    return page.evaluate("window.__printed")


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_extra_works_deposits_and_profitability_of_a_worksite(page: Page, screen: str):
    token = _token()
    name = f"Villa {token}"
    step = f"Pose {token}"
    work = f"Vanne {token}"
    today = _today()

    # Le bureau crée le chantier et son étape en cours.
    _login(page, "bureau.demo")
    number = _create(page, token, name)
    sheet = f"/chantiers/{number}/"
    _add_step(page, step, today, today + timedelta(days=7))
    logout(page)

    # Au terrain : quatre tuiles (s1-10 ; « Ajouter un document » pour l'équipe de l'étape
    # depuis le lot L5, rang 17), le travail noté avec deux photos, sans état ni mot du bureau.
    _login(page, "technicien.demo")
    assert _tiles(page, sheet) == 4
    _note_work(page, sheet, work, step, photos=(f"vanne-{token}", f"raccord-{token}"))
    extras = page.locator(".ws-extras")
    expect(extras).to_contain_text(work)
    expect(extras.locator("img")).to_have_count(2)
    _field_safe(page)
    _accessible(page)
    for path in (sheet, f"{sheet}?onglet=etapes", f"{sheet}travaux-supplementaires/nouveau/"):
        _screen_ok(page, path, screen)
        _field_safe(page)
    logout(page)

    # Au bureau : quatre tuiles, classement, acompte en saisie suisse, budget d'heures.
    _login(page, "bureau.demo")
    assert _tiles(page, sheet) == 4
    _tiles_follow_the_width(page, sheet)
    _classify(page, sheet, work)
    _deposit(page, sheet, "3'000.50", f"AC-{token}")
    card = page.locator("#suivi-financier")
    expect(card).to_contain_text(f"réf. AC-{token}")
    expect(card).to_contain_text(re.compile(r"Acomptes\s*CHF\s3'000\.50"))
    expect(card).to_contain_text(re.compile(r"Reste à facturer\s*CHF\s41'999\.50"))
    expect(card).to_contain_text("En plus du devis : 1 travail supplémentaire à facturer")
    expect(card).not_to_contain_text("Rentabilité")
    _budget(page, sheet, "80")
    for path in (sheet, f"{sheet}?onglet=etapes", f"{sheet}acomptes/nouveau/", f"{sheet}modifier/"):
        _screen_ok(page, path, screen)
    assert page.request.get(f"{BASE_URL}/reglages/cout-horaire/").status == 403
    logout(page)

    # La Direction règle le coût horaire et lit la rentabilité dans la carte.
    _login(page, "direction.demo")
    _set_rate(page, "65")
    _screen_ok(page, "/reglages/cout-horaire/", screen)
    page.goto(f"{BASE_URL}{sheet}")
    profit = page.locator(".fin-profit")
    expect(profit).to_contain_text("Rentabilité")
    expect(profit).to_contain_text("Main-d'œuvre CHF 65.00 de l'heure")
    # Décision 20 (lot L5, C-B2) : chantier en cours, la réserve avant le montant.
    expect(profit).to_contain_text("Rentabilité à ce jour")
    expect(profit).to_contain_text("Sans le matériel ni les heures à venir.")
    expect(profit).not_to_contain_text("% du devis")
    _screen_ok(page, sheet, screen)
    logout(page)

    # Fin du chantier : « À facturer » compte le travail et mène au récapitulatif imprimable.
    _login(page, "technicien.demo")
    _finish(page, sheet, 1)
    logout(page)
    _login(page, "bureau.demo")
    _invoice_box(page)
    line = page.locator(".fin-line").filter(has_text=name)
    expect(line).to_contain_text("1 travail supplémentaire à facturer")
    assert _no_horizontal_scroll(page)
    _accessible(page)
    line.get_by_role("link", name="Récapitulatif").click()
    expect(page.get_by_role("heading", name="Récapitulatif du chantier")).to_be_visible()
    expect(page.locator("#fin-recap-billable")).to_have_text(
        "Travaux supplémentaires à facturer (1)"
    )
    expect(page.locator("main")).to_contain_text(work)
    expect(page.locator("main")).to_contain_text(f"réf. AC-{token}")
    expect(page.locator("main")).not_to_contain_text("Rentabilité")
    assert _printed(page) == 1
    _screen_ok(page, f"{sheet}recapitulatif/", screen)
    logout(page)


def test_a_deposit_that_fails_to_leave_says_what_to_check(page: Page):
    """D-911 : réseau coupé, réponse perdue ou serveur en panne, la page le dit et garde la saisie ;
    l'acompte peut être déjà enregistré, elle dit donc où le vérifier."""
    token = _token()
    _login(page, "bureau.demo")
    number = _create(page, token, f"Villa {token}")
    page.goto(f"{BASE_URL}/chantiers/{number}/")
    page.get_by_role("link", name="Ajouter un acompte").click()
    amount = page.get_by_label(_label("Montant (CHF)"))
    amount.fill("2500")
    error = page.locator("[data-send-error]")
    expect(error).to_be_hidden()
    address = re.compile(r"/acomptes/nouveau/$")

    def lost(route: Route) -> None:
        route.fetch(max_redirects=0)  # enregistré, mais la réponse n'arrive jamais
        route.abort()

    for answer, why in (
        (lambda route: route.abort(), "Pas de réseau"),
        (lambda route: route.fulfill(status=500, body=""), "Le serveur a un problème"),
        (lost, "Pas de réseau"),
    ):
        page.route(address, answer)
        page.get_by_role("button", name="Enregistrer l'acompte").click()
        expect(error).to_be_visible()
        expect(error).to_contain_text(f"{why}")
        expect(error).to_contain_text("L'acompte est peut-être déjà enregistré")
        expect(error).not_to_contain_text("Rien ne sera enregistré deux fois")
        expect(amount).to_have_value("2500")
        page.unroute(address)
    page.goto(f"{BASE_URL}/chantiers/{number}/")  # ce que le message dit de regarder
    expect(page.get_by_role("heading", name="Acomptes (1)")).to_be_visible()


@pytest.mark.browser_context_args(viewport=NARROW)
def test_finance_long_words_never_scroll_sideways(page: Page):
    """Pire cas, toujours le même : un mot de 30 lettres larges dans le nom du chantier, deux
    descriptions (bureau et terrain), une photo et la référence d'un acompte. Aucun écran du lot
    ne défile de côté à 320 px, au bureau (quatre tuiles) comme au terrain (trois tuiles)."""
    today = _today()
    wide = []
    name = f"Villa {WIDE}"
    step = f"Pose {WIDE}"
    _login(page, "bureau.demo")
    number = _create(page, WIDE, name)
    sheet = f"/chantiers/{number}/"
    _add_step(page, step, today, today + timedelta(days=7))
    _note_work(page, sheet, f"Fuite {WIDE}", step, photos=(WIDE,))
    _classify(page, sheet, f"Fuite {WIDE}")
    _deposit(page, sheet, "12'500.50", WIDE)
    _budget(page, sheet, "1")
    for path in (
        sheet,
        f"{sheet}?onglet=etapes",
        f"{sheet}travaux-supplementaires/nouveau/",
        f"{sheet}acomptes/nouveau/",
        f"{sheet}modifier/",
    ):
        _narrow(page, path, wide)
    logout(page)

    _login(page, "technicien.demo")
    _note_work(page, sheet, f"Raccord {WIDE}", step)
    for path in (sheet, f"{sheet}?onglet=etapes", f"{sheet}travaux-supplementaires/nouveau/"):
        _narrow(page, path, wide)
    _finish(page, sheet, 1)
    _narrow(page, "", wide)
    logout(page)

    _login(page, "direction.demo")
    _set_rate(page, "65")
    for path in ("/reglages/cout-horaire/", sheet, f"{sheet}recapitulatif/"):
        _narrow(page, path, wide)
    logout(page)

    _login(page, "bureau.demo")
    _invoice_box(page)
    _narrow(page, "", wide)
    _narrow(page, f"{sheet}recapitulatif/", wide)
    logout(page)
    assert not wide, wide
