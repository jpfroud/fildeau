"""Dépôt de bout en bout (spécification 017, T040 ; SC-002, SC-006, FR-008, FR-015, FR-028, FR-032).

Bureau, à 1280 et 1024 px : une famille, un article, une entrée, la liste et son filtre « À
racheter » ; un inventaire saisi pendant qu'une prise arrive est refusé sans rien écraser, puis
recommencé ; la prise est dans les mouvements. La Direction coupe puis rétablit les
notifications de prise. Téléphone, à 390 px : depuis la fiche d'une intervention, la prise en
quatre gestes (ouvrir, choisir l'article, écrire la quantité, enregistrer) ; un double appui ne
fait qu'une prise ; une prise au clavier seul ; « Annuler la prise », le même jour. À 320 px,
avec le pire cas des mots longs (polices de la CI) : aucun écran du dépôt ne défile de côté, de
la liste du bureau à l'encadré de la fiche d'un chantier. Aucun prix au terrain, axe sans
violation grave, aucune erreur CSP.
"""

import os
import re
import secrets
import string

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, menu, section_tab
from tests.e2e.test_planning import _new_request, _plan, _today
from tests.e2e.test_worksites import SIDEWAYS
from tests.e2e.test_worksites import _create as _create_worksite

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
ARTICLE = re.compile(r"/depot/articles/\d+/$")
TECHNICIAN = "Démo Technicien"
DESKTOP = {"width": 1280, "height": 800}
PHONE = {"width": 390, "height": 844}
NARROW = {"width": 320, "height": 700}
# Pire cas des mots longs (comme tests/e2e/test_worksites.py) : un mot de 30 lettres larges.
WIDE = "W" + "m" * 29
# Mots du prix et de la facturation, avec une majuscule ou un accent : un jeton de minuscules ne
# les forme jamais (le test reste stable).
PRICE = re.compile(r"CHF|Prix|À facturer|Facturation")
OFFICE = [
    pytest.param("bureau", marks=pytest.mark.browser_context_args(viewport=DESKTOP)),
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


def _other(new_context, viewport: dict) -> Page:
    """Une autre personne dans un second navigateur. Sa taille d'écran se règle sur sa page :
    le marqueur du test donne déjà la sienne à chaque contexte."""
    page = new_context().new_page()
    page.set_viewport_size(viewport)
    return page


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _sideways(page: Page) -> list[str]:
    """Éléments et textes qui dépassent à droite, pour le message d'échec (comme les chantiers)."""
    return page.evaluate(SIDEWAYS)


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core sur l'écran affiché (FR-032)."""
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


def _family(page: Page, name: str) -> None:
    """Onglet « Familles » de la rubrique « Dépôt » : la famille est ajoutée sur la même page."""
    page.goto(f"{BASE_URL}/depot/familles/")
    expect(page.get_by_role("heading", name="Dépôt", exact=True)).to_be_visible()
    page.get_by_label(_label("Nom de la famille")).fill(name)
    page.get_by_role("button", name="Ajouter la famille").click()
    expect(page.get_by_text(f"Famille « {name} » ajoutée.")).to_be_visible()


def _article(page: Page, family: str, name: str, *, start: str, threshold: str, place="") -> str:
    """« Nouvel article » en tête de la liste ; renvoie l'adresse de sa fiche."""
    page.goto(f"{BASE_URL}/depot/")
    # Le bouton de la barre de la liste : la carte d'une liste vide le répète (B-F13).
    page.locator(".list-bar").get_by_role("link", name="Nouvel article").click()
    expect(page.get_by_role("heading", name="Nouvel article")).to_be_visible()
    page.get_by_label(_label("Famille")).select_option(label=family)
    page.get_by_label(_label("Nom")).fill(name)
    page.get_by_label(_label("Unité")).select_option("pce")
    page.get_by_label(_label("Stock de départ")).fill(start)
    page.get_by_label(_label("Seuil d'alerte (facultatif)")).fill(threshold)
    page.get_by_label(_label("Emplacement (facultatif)")).fill(place)
    page.get_by_role("button", name="Enregistrer l'article").click()
    expect(page).to_have_url(ARTICLE)
    expect(page.get_by_text("Article enregistré.")).to_be_visible()
    return ARTICLE.search(page.url).group(0)


def _stock(page: Page, article: str) -> str:
    page.goto(f"{BASE_URL}{article}")
    return page.locator(".stock-card-number").inner_text()


def _choose(page: Page, token: str, name: str) -> None:
    """Chercher pendant la frappe, puis toucher l'article : le formulaire de la prise s'ouvre."""
    page.get_by_label("Chercher un article").fill(token)
    found = page.locator("#take-results").get_by_role("link", name=re.compile(re.escape(name)))
    found.click()
    expect(page.get_by_role("heading", name=name)).to_be_visible()


@pytest.mark.parametrize("screen", OFFICE)
def test_the_office_keeps_the_depot(page: Page, new_context, screen: str):
    """Bureau : famille, article, entrée, liste filtrée, inventaire refusé pendant une prise
    puis recommencé, mouvements (US2, US4, US6)."""
    csp = _csp_errors(page)
    token = _token()
    family, name = f"Raccords {token}", f"Coude {token}"
    _login(page, "bureau.demo")
    menu(page).get_by_role("link", name="Dépôt", exact=True).click()
    expect(page.get_by_role("heading", name="Dépôt", exact=True)).to_be_visible()
    tabs = page.locator("nav.section-tabs")
    expect(tabs.get_by_role("link", name="Articles")).to_have_attribute("aria-current", "page")
    _accessible(page)

    _family(page, family)
    _accessible(page)
    article = _article(page, family, name, start="10", threshold="8", place="Étagère A2")
    expect(page.locator(".stock-card-number")).to_have_text("10")
    _accessible(page)

    page.get_by_role("link", name="Ajouter du stock", exact=True).click()
    # Décision 14 (D-368) : le stock actuel à droite du formulaire dès 1024 px, au-dessus sinon.
    aid = page.locator(".form-aid").bounding_box()
    form = page.locator("form.stock-form").bounding_box()
    assert aid and form
    if page.viewport_size["width"] >= 1024:
        assert aid["x"] >= form["x"] + form["width"], (aid, form)
    else:
        assert aid["y"] + aid["height"] <= form["y"], (aid, form)
    page.get_by_label(_label("Quantité livrée (pce)")).fill("5")
    # F8 : le nouveau stock se lit avant d'enregistrer.
    expect(page.locator(".stock-form-after")).to_have_text("Stock après cet ajout : 15 pce.")
    _accessible(page)
    page.get_by_role("button", name="Ajouter au stock").click()
    expect(page.get_by_text("Stock ajouté.")).to_be_visible()
    expect(page.locator(".stock-card-number")).to_have_text("15")

    # L'inventaire est ouvert ; pendant la saisie, le technicien prend 9 pièces (15 → 6).
    page.goto(f"{BASE_URL}{article}inventaire/")
    expect(page.get_by_role("heading", name=f"Corriger le stock : {name}")).to_be_visible()
    phone = _other(new_context, PHONE)
    _login(phone, "technicien.demo")
    phone.goto(f"{BASE_URL}/depot/pris/")
    _choose(phone, token, name)
    phone.get_by_label("Quantité (pce)").fill("9")
    phone.get_by_label("Rien de précis").check()
    phone.get_by_role("button", name="Enregistrer la prise").click()
    expect(phone.get_by_text(f"C'est noté : 9 pce {name}.")).to_be_visible()
    phone.context.close()

    page.get_by_label(_label("Quantité comptée (pce)")).fill("15")
    page.get_by_role("button", name="Corriger le stock").click()
    changed = "Le stock a changé pendant votre saisie : il est maintenant de 6 pce."
    words = r"\s".join(re.escape(word) for word in changed.split(" "))  # espaces insécables (D-826)
    expect(page.get_by_text(re.compile(rf"^{words}"))).to_be_visible()
    page.get_by_label(_label("Quantité comptée (pce)")).fill("7")
    after = "Stock après cette correction : 7 pce (1 pce de plus)."
    expect(page.locator(".stock-form-after")).to_have_text(after)
    page.get_by_role("button", name="Corriger le stock").click()
    expect(page.get_by_text("Stock corrigé.")).to_be_visible()
    expect(page.locator(".stock-card-number")).to_have_text("7")

    # Sous son seuil : dans le filtre « À racheter », état écrit en toutes lettres.
    page.goto(f"{BASE_URL}/depot/?q={token}&filtre=a-racheter")
    row = page.locator("main .stock-row", has_text=name)
    expect(row).to_contain_text("À racheter")
    expect(row).to_contain_text("7 pce")
    _accessible(page)

    # Mouvements : la prise du technicien, du plus récent au plus ancien.
    tabs.get_by_role("link", name="Mouvements").click()
    # Chaque filtre dit son nombre (décision 16).
    takes = re.compile(r"^Prises \(\d+\)$")
    page.locator("nav.stock-filters").get_by_role("link", name=takes).click()
    move = page.locator("main .stock-move", has_text=name).first
    expect(move).to_contain_text("Prise")
    expect(move).to_contain_text("9 pce")
    _accessible(page)
    assert _no_horizontal_scroll(page)
    assert not csp, csp


@pytest.mark.browser_context_args(viewport=DESKTOP)
def test_the_direction_turns_take_notifications_off_and_on(page: Page):
    """Paramètres › Dépôt : la Direction coupe puis rétablit « Prévenir la Direction à chaque
    prise » (US3, FR-023) ; la page reste accessible au clavier et sans erreur CSP."""
    csp = _csp_errors(page)
    _login(page, "direction.demo")
    section_tab(page, "Paramètres", "Dépôt", heading="Paramètres")
    each = page.get_by_label("Prévenir la Direction à chaque prise")
    for wanted in (False, True):
        each.set_checked(wanted)
        # La page rechargée, pas le message de la fois d'avant.
        with page.expect_navigation():
            page.get_by_role("button", name="Enregistrer", exact=True).click()
        expect(
            page.get_by_text(re.compile("^(Réglage enregistré|Aucune modification)"))
        ).to_be_visible()
        if wanted:
            expect(each).to_be_checked()
        else:
            expect(each).not_to_be_checked()
        _accessible(page)
    assert not csp, csp


def test_the_shopping_list_is_a_sheet_of_paper(page: Page):
    """« Imprimer la liste » (R51-1, D-691) : sur le papier, le titre « À racheter », la date et une
    ligne par article, le nom entier ; ni recherche, ni bouton, ni la liste de l'écran. À l'écran,
    la feuille ne se voit pas."""
    token = _token()
    family = f"Famille {token}"
    _login(page, "bureau.demo")
    _family(page, family)
    name = f"Siphon évier {token} 40 mm"
    _article(page, family, name, start="2", threshold="6")
    page.goto(f"{BASE_URL}/depot/?filtre=a-racheter&q={token}")
    sheet = page.locator(".stock-sheet")
    expect(page.get_by_role("button", name="Imprimer la liste")).to_be_visible()
    expect(sheet).to_be_hidden()
    page.set_viewport_size({"width": 718, "height": 1000})  # la largeur utile d'une feuille A4
    page.emulate_media(media="print")
    expect(sheet.get_by_role("heading", name="À racheter")).to_be_visible()
    row = sheet.locator("tr.stock-sheet-item")
    expect(row).to_have_count(1)
    expect(row).to_contain_text(f"{name}2 pce6 pceau moins 5 pce")
    box = row.bounding_box()
    assert box and box["height"] < 2.5 * 16, box  # le nom sur une ligne, pas dans un filet
    for screen_only in (".list-bar", ".stock-list", ".stock-filters", ".stock-print", "h1"):
        expect(page.locator(f"main {screen_only}").first).to_be_hidden()
    assert _no_horizontal_scroll(page), _sideways(page)


@pytest.mark.browser_context_args(viewport=PHONE)
def test_another_unit_asks_for_the_stock_again(page: Page):
    """R51-5, D-693 : des pièces deviennent des rouleaux ; la page redemande aussitôt le stock et le
    seuil, sans perdre le nom tapé, et l'historique garde « au lieu de 40 pce »."""
    csp = _csp_errors(page)
    token = _token()
    family, name = f"Tuyaux {token}", f"Tuyau {token}"
    _login(page, "bureau.demo")
    _family(page, family)
    article = _article(page, family, name, start="40", threshold="10")
    page.goto(f"{BASE_URL}{article}modifier/")
    page.get_by_label(_label("Nom")).fill(f"{name} gris")
    page.get_by_label(_label("Unité")).select_option("rouleau")
    stock = page.get_by_label(_label("Stock en rouleaux"))
    expect(stock).to_have_value("")
    expect(page.get_by_text("Avant : 40 pce. Comptez le stock en rouleaux.")).to_be_visible()
    _accessible(page)
    _fits_narrow(page, PHONE)
    stock.fill("2")
    page.get_by_label(re.compile("^Seuil d'alerte en rouleaux")).fill("1")
    page.get_by_role("button", name="Enregistrer", exact=True).click()
    expect(page.get_by_text("Article modifié.")).to_be_visible()
    expect(page.get_by_role("heading", name=f"{name} gris")).to_be_visible()
    expect(page.locator(".stock-card-number")).to_have_text("2")
    move = page.locator("main tr.stock-move").first
    expect(move).to_contain_text("Unité changée")
    expect(move).to_contain_text("au lieu de 40 pce")
    assert not csp, csp


@pytest.mark.browser_context_args(viewport=PHONE)
def test_a_take_from_the_intervention_sheet(page: Page, new_context):
    """Téléphone : la prise en quatre gestes depuis la fiche d'une intervention (SC-002), un
    double appui qui ne fait qu'une prise, une prise au clavier seul, « Annuler la prise » (US1,
    US5)."""
    csp = _csp_errors(page)
    token = _token()
    family, name = f"Joints {token}", f"Joint {token}"
    office = _other(new_context, DESKTOP)
    _login(office, "bureau.demo")
    _family(office, family)
    article = _article(office, family, name, start="20", threshold="2")
    number = _new_request(office, token)
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())

    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/mes-interventions/{number}/")
    # 1. Ouvrir « J'ai pris au dépôt » ; 2. choisir l'article ; 3. écrire la quantité (« Pour »
    # est déjà l'intervention) ; 4. enregistrer.
    page.get_by_role("link", name="J'ai pris au dépôt").click()
    expect(page.get_by_role("heading", name="J'ai pris au dépôt")).to_be_visible()
    _accessible(page)
    # Une famille est une page à elle, où la recherche couvre tout le dépôt ; « ‹ » revient aux
    # familles, pour le même travail (R56-4, D-695).
    page.get_by_role("link", name=family).click()
    expect(page.get_by_role("heading", name=family)).to_be_visible()
    count = page.locator("#take-count")
    expect(count).to_have_text("1 article")
    _accessible(page)
    page.get_by_label("Chercher dans tout le dépôt").fill("zzzz")
    expect(count).to_contain_text("aucun article trouvé")
    page.get_by_label("Chercher dans tout le dépôt").fill("")
    expect(count).to_have_text("1 article")
    page.get_by_role("link", name="Retour aux familles").click()
    expect(page).to_have_url(re.compile(rf"/depot/pris/\?intervention={number}$"))
    _choose(page, token, name)
    expect(page.locator(f"input[name='pour'][value='intervention-{number}']")).to_be_checked()
    expect(page.locator("main")).not_to_contain_text(PRICE)
    # « Pour » tient sur une ligne : « Enregistrer la prise » se voit sans défiler (D-688).
    save = page.get_by_role("button", name="Enregistrer la prise")
    choices = page.locator(".take-choice")
    expect(choices.first).to_be_hidden()
    expect(save).to_be_in_viewport(ratio=1)
    _accessible(page)
    # « Changer » ouvre la liste ; un travail touché la referme et s'écrit sur la ligne.
    target = page.locator("details.take-for")
    target.locator("summary").click()
    expect(choices.last).to_be_visible()
    _accessible(page)
    page.get_by_label("Rien de précis").click()
    expect(choices.last).to_be_hidden()
    expect(target.locator("summary")).to_contain_text("Rien de précis")
    expect(save).to_be_in_viewport(ratio=1)
    # Au clavier, elle reste ouverte tant que l'on passe d'un choix à l'autre.
    target.locator("summary").press("Enter")
    page.get_by_label("Rien de précis").press("ArrowUp")
    expect(choices.last).to_be_visible()
    # Le travail déjà choisi, touché, la referme aussi.
    chosen = page.locator(".take-choice", has_text=number)
    chosen.click()
    target.locator("summary").click()
    chosen.click()
    expect(chosen).to_be_hidden()
    expect(page.locator(f"input[name='pour'][value='intervention-{number}']")).to_be_checked()
    # Refusée, la prise se dit en rouge, comme partout ; « Pour » reste sur sa ligne.
    page.get_by_label("Quantité (pce)").fill("deux")
    save.click()
    expect(page.get_by_role("alert")).to_contain_text("Rien n'est enregistré")
    expect(page.locator(".field.has-error .errorlist")).to_be_visible()
    expect(choices.first).to_be_hidden()
    _accessible(page)
    page.get_by_label("Quantité (pce)").fill("2")
    save.click()
    expect(
        page.get_by_text(f"C'est noté : 2 pce {name}, pour l'intervention {number}.")
    ).to_be_visible()
    today = page.locator(".take-today")
    expect(today.locator(".take-done", has_text=f"2 pce {name}")).to_have_count(1)
    _accessible(page)
    _fits_narrow(page, PHONE)

    # Double appui : une seule prise.
    _choose(page, token, name)
    page.get_by_label("Quantité (pce)").fill("1")
    page.get_by_role("button", name="Enregistrer la prise").dblclick()
    expect(
        page.get_by_text(f"C'est noté : 1 pce {name}, pour l'intervention {number}.")
    ).to_be_visible()
    expect(today.locator(".take-done", has_text=f"1 pce {name}")).to_have_count(1)

    # Au clavier seul : la recherche, le lien de l'article, la quantité validée par Entrée.
    page.get_by_label("Chercher un article").fill(token)
    found = page.locator("#take-results").get_by_role("link", name=re.compile(re.escape(name)))
    found.focus()
    page.keyboard.press("Enter")
    quantity = page.get_by_label("Quantité (pce)")
    quantity.fill("3")
    quantity.press("Enter")
    expect(
        page.get_by_text(f"C'est noté : 3 pce {name}, pour l'intervention {number}.")
    ).to_be_visible()

    # « Annuler la prise » demande d'abord, dit ce qui se passe, et laisse la page sur le même
    # travail : la prise revient au dépôt et sa ligne quitte l'intervention (D-688).
    row = today.locator(".take-done", has_text=f"3 pce {name}")
    confirm = row.get_by_role("button", name=f"Annuler la prise de 3 pce {name}")
    row.locator("summary").click()
    expect(row).to_contain_text(f"Le matériel revient au dépôt et quitte l'intervention {number}.")
    _accessible(page)
    _fits_narrow(page, PHONE)
    row.get_by_role("link", name="Garder la prise").click()
    expect(confirm).to_be_hidden()
    row.locator("summary").click()
    confirm.click()
    expect(page.get_by_text(f"Prise annulée : 3 pce {name}, de retour au dépôt.")).to_be_visible()
    expect(page).to_have_url(re.compile(rf"/depot/pris/\?intervention={number}$"))
    expect(row).to_have_count(0)
    # La fiche compte les lignes dans sa tuile ; la page « Matériel » les montre (D-402).
    page.goto(f"{BASE_URL}/mes-interventions/{number}/")
    expect(page.get_by_role("link", name="Matériel", exact=True)).to_contain_text("2 lignes")
    page.goto(f"{BASE_URL}/mes-interventions/{number}/materiel/")
    main = page.locator("main")
    # Le « · » entre la quantité et l'article est dessiné, pas écrit (D-407).
    expect(main).to_contain_text(f"2 pce {name}")
    expect(main).to_contain_text(f"1 pce {name}")
    expect(main).not_to_contain_text(f"3 pce {name}")
    expect(main).not_to_contain_text(PRICE)
    assert _stock(office, article) == "17"
    assert not csp, csp


def _narrow(page: Page, path: str, wide: list) -> None:
    """Un écran à 320 px ; s'il défile de côté, il est noté avec ce qui dépasse (tous les écrans
    sont vus avant l'échec)."""
    if path:
        page.goto(f"{BASE_URL}{path}")
    expect(page.locator("main")).to_be_visible()
    if not _no_horizontal_scroll(page):
        wide.append((path or page.url, _sideways(page)))


@pytest.mark.parametrize(
    "size",
    [
        pytest.param(
            size, id=str(size["width"]), marks=pytest.mark.browser_context_args(viewport=size)
        )
        for size in ({"width": 390, "height": 844}, {"width": 820, "height": 1180}, DESKTOP)
    ],
)
def test_movements_are_cards_on_a_phone_and_a_table_from_768_px(
    page: Page, new_context, size: dict
):
    """R51-9 : au téléphone, une carte par mouvement, l'article en titre et en entier, puis la sorte
    et la quantité, puis la date et la personne ; les six filtres dans une liste, qui agit au choix
    et garde la recherche. Dès 768 px, la tablette du dépôt a le tableau et les liens, sans défiler
    de côté : la personne sous la date, le stock après sous la quantité."""
    token = _token()
    family, name = f"Famille {token}", f"Raccord {token} {WIDE}"
    office = _other(new_context, DESKTOP)
    _login(office, "bureau.demo")
    _family(office, family)
    _article(office, family, name, start="5", threshold="1")
    office.context.close()

    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/depot/mouvements/?q={token}")
    move = page.locator("main tr.stock-move").first
    expect(move).to_contain_text("Stock de départ")
    if size["width"] >= 768:
        expect(page.locator(".stock-move-table thead")).to_be_visible()
        expect(page.locator("nav.stock-move-filters")).to_be_visible()
        expect(page.locator("form.stock-move-type")).to_be_hidden()
        assert _no_horizontal_scroll(page), _sideways(page)
        frame = page.locator(".stock-move-frame")
        assert frame.evaluate("frame => frame.scrollWidth <= frame.clientWidth + 1")
        places = {
            name: move.locator(f".stock-move-{name}").bounding_box()
            for name in ("when", "who", "qty", "after")
        }
        under = size["width"] < 1024
        for above, below in (("when", "who"), ("qty", "after")):
            assert (places[below]["y"] >= places[above]["y"] + 10) is under, places
        _accessible(page)
        return
    expect(page.locator("nav.stock-move-filters")).to_be_hidden()
    title = move.locator(".stock-move-article > a")
    kind = move.locator(".stock-move-kind").bounding_box()
    when = move.locator(".stock-move-when").bounding_box()
    box = move.locator(".stock-move-article").bounding_box()
    assert box and kind and when
    assert box["y"] + box["height"] <= kind["y"] + 1, (box, kind)  # l'article en titre
    assert kind["y"] + kind["height"] <= when["y"] + 1, (kind, when)  # puis la date
    expect(move.locator(".stock-move-target")).to_be_hidden()  # sans cible : pas de ligne « — »
    after = move.locator(".stock-move-after").bounding_box()
    assert after and after["height"] < 1.8 * 16, after  # « Stock après : 2 pce » sur une ligne
    # Le nom entier, jamais coupé ni sorti de la carte.
    assert title.evaluate(
        "a => a.scrollHeight <= a.clientHeight + 1 && a.innerText.includes(a.title)"
    )
    assert _no_horizontal_scroll(page), _sideways(page)
    _accessible(page)
    # « Afficher » ne prend aucune place quand les scripts tournent (« filter-submit »).
    shown = page.get_by_role("button", name="Afficher").bounding_box()
    assert shown and shown["height"] <= 1, shown
    page.get_by_role("combobox", name="Type de mouvement").select_option(
        label="Stock de départ (1)"
    )
    expect(page).to_have_url(re.compile(rf"\?q={token}&type=depart$"))
    expect(page.locator("main tr.stock-move")).to_have_count(1)


@pytest.mark.browser_context_args(viewport=NARROW)
def test_long_words_never_scroll_sideways(page: Page, new_context):
    """Pire cas, toujours le même : un mot de 30 lettres larges dans la famille, l'article,
    l'emplacement et le chantier. Aucun écran du dépôt ne défile de côté à 320 px, au bureau
    comme au terrain, jusqu'à l'encadré de la fiche du chantier (FR-032, R9)."""
    wide = []
    token = _token()
    family, name = f"Famille {token} {WIDE}", f"Article {token} {WIDE}"
    office = _other(new_context, DESKTOP)
    _login(office, "bureau.demo")
    _family(office, family)
    article = _article(office, family, name, start="5", threshold="8", place=f"Étagère {WIDE}")
    site = _create_worksite(office, token, f"Chantier {WIDE}")
    office.context.close()

    _login(page, "bureau.demo")
    for path in (
        "/depot/",
        f"/depot/?q={token}",
        "/depot/?filtre=a-racheter",
        "/depot/familles/",
        "/depot/articles/nouveau/",
        article,
        f"{article}modifier/",
        f"{article}entree/",
        f"{article}inventaire/",
        "/depot/mouvements/",
    ):
        _narrow(page, path, wide)
    logout(page)

    _login(page, "technicien.demo")
    _narrow(page, "/depot/pris/", wide)
    page.get_by_role("link", name=family).click()
    expect(page.get_by_role("heading", name=family)).to_be_visible()
    _narrow(page, "", wide)
    _narrow(page, f"/depot/pris/?q={token}", wide)
    page.goto(f"{BASE_URL}/chantiers/{site}/")
    page.locator(".stock-box").get_by_role("link", name="J'ai pris au dépôt").click()
    _choose(page, token, name)
    _narrow(page, "", wide)
    page.get_by_label("Quantité (pce)").fill("1")
    page.get_by_role("button", name="Enregistrer la prise").click()
    expect(
        page.get_by_text(f"C'est noté : 1 pce {name}, pour le chantier Chantier {WIDE}.")
    ).to_be_visible()
    _narrow(page, "", wide)
    _narrow(page, f"/chantiers/{site}/", wide)
    expect(page.locator(".stock-box")).to_contain_text(name)
    logout(page)

    _login(page, "bureau.demo")
    _narrow(page, f"/chantiers/{site}/", wide)
    _narrow(page, f"/depot/mouvements/?type=prises&chantier={site}", wide)
    assert not wide, wide
