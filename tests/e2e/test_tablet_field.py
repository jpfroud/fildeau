"""Pages du technicien sur tablette (lot L3, D-400 : deux colonnes dès 768 px).

Accueil (TAB-G2) : le travail du jour à gauche, « Pas encore terminées » à droite, côte à côte ;
« Accès rapide » dessous, ses tuiles sur une rangée (TAB-F2) ; les tuiles du jour vont jusqu'au
bord droit (TAB-F1). « Mon planning » : aujourd'hui à gauche, le reste à droite ; « Ma semaine » :
deux colonnes de jours (TAB-G5, D-401). Fiche : le lieu et les photos à gauche ; les tuiles,
trois par rangée, et la grande action à droite, qui ne cache plus rien (TAB-G1, G5, F2).
Rapport : le récapitulatif à gauche ; l'issue, une signature de 30rem au plus et le bouton à
droite, à l'écran ensemble (TAB-G15).
Tablette droite (820 × 1180) et couchée (1180 × 820, menu à gauche) ; au téléphone, une seule
colonne, la grande action collée en bas de l'écran dès l'arrivée.
"""

import os
import secrets
import string
from collections import Counter
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_field import TECHNICIAN
from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, _login, _new_request, _plan, _today
from tests.e2e.test_stock import _article, _family

pytestmark = pytest.mark.e2e

TABLETS = ((820, 1180), (1180, 820))

BLOCKS = """() => {
  const box = (selector) => {
    const el = document.querySelector(selector);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom};
  };
  const tops = [...document.querySelectorAll('.quick-grid > li')]
    .map((el) => Math.round(el.getBoundingClientRect().top));
  return {
    main: box('.field-main'), late: box('.field-side'), quick: box('#acces-rapide'),
    tiles: box('.mini-tiles'), last: box('.mini-tiles > li:last-child'), quickTops: tops,
  };
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _home(page: Page, width: int, height: int, today: str, past: str) -> dict:
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{BASE_URL}/")
    assert page.locator(f'.field-main a[href="/mes-interventions/{today}/"]').count()
    assert page.locator(f'.field-side a[href="/mes-interventions/{past}/"]').count()
    return page.evaluate(BLOCKS)


def test_home_puts_today_and_not_finished_side_by_side_on_a_tablet(new_context):
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    today = _new_request(office, _token())
    _plan(office, today, slot="Matin", check=[TECHNICIAN], day=_today())
    past = _new_request(office, _token())
    week_ago = (date.fromisoformat(_today()) - timedelta(days=7)).isoformat()
    _plan(office, past, slot="Matin", check=[TECHNICIAN], day=week_ago)
    page = new_context(viewport={"width": 390, "height": 844}).new_page()
    _login(page, "technicien.demo")
    for width, height in TABLETS:
        found = _home(page, width, height, today, past)
        main, late, quick = found["main"], found["late"], found["quick"]
        assert late["left"] >= main["right"], (width, found)
        assert late["top"] < main["bottom"], (width, found)
        assert quick["top"] >= max(main["bottom"], late["bottom"]), (width, found)
        assert len(set(found["quickTops"])) == 1, (width, found)
        assert abs(found["last"]["right"] - found["tiles"]["right"]) < 2, (width, found)
    found = _home(page, 390, 844, today, past)
    assert found["late"]["top"] >= found["main"]["bottom"], found


COLUMNS = """() => {
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom};
  };
  return {
    main: box(document.querySelector('.field-main')),
    side: box(document.querySelector('.field-side')),
    days: [...document.querySelectorAll('.week-day')].map(box),
  };
}"""


def test_planning_and_week_use_two_columns_on_a_tablet(new_context):
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    today = _new_request(office, _token())
    _plan(office, today, slot="Matin", check=[TECHNICIAN], day=_today())
    page = new_context(viewport={"width": 390, "height": 844}).new_page()
    _login(page, "technicien.demo")
    for width, height in (*TABLETS, (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{BASE_URL}/mes-interventions/")
        assert page.locator(f'.field-main a[href="/mes-interventions/{today}/"]').count()
        found = page.evaluate(COLUMNS)
        main, side = found["main"], found["side"]
        page.goto(f"{BASE_URL}/mes-interventions/semaine/")
        first, second = page.evaluate(COLUMNS)["days"][:2]
        if width == 390:
            assert side["top"] >= main["bottom"], (width, main, side)
            assert second["top"] >= first["bottom"], (width, first, second)
            continue
        assert side["left"] >= main["right"] and side["top"] < main["bottom"], (width, main, side)
        assert second["left"] >= first["right"], (width, first, second)
        assert abs(second["top"] - first["top"]) < 2, (width, first, second)


SHEET = """() => {
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width};
  };
  const menu = document.querySelector('.field-menu');
  return {
    main: box(document.querySelector('.sheet-main')),
    side: box(document.querySelector('.sheet-side')),
    band: box(document.querySelector('.field-actions')),
    button: box(document.querySelector('.field-actions button')),
    columns: getComputedStyle(menu).gridTemplateColumns.split(' ').length,
    height: innerHeight,
  };
}"""


def test_sheet_puts_the_place_left_and_the_work_right_on_a_tablet(new_context):
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    number = _new_request(office, _token())
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())
    page = new_context(viewport={"width": 390, "height": 844}).new_page()
    _login(page, "technicien.demo")
    for width, height in TABLETS:
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{BASE_URL}/mes-interventions/{number}/")
        found = page.evaluate(SHEET)
        main, side, band, button = found["main"], found["side"], found["band"], found["button"]
        assert side["left"] >= main["right"] and abs(side["top"] - main["top"]) < 2, found
        # La bande de la grande action reste dans sa colonne, et le bouton est à l'écran.
        assert band["left"] >= side["left"] - 1 and band["right"] <= side["right"] + 1, found
        assert button["bottom"] <= found["height"], found
        assert found["columns"] == 3, found
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{BASE_URL}/mes-interventions/{number}/")
    found = page.evaluate(SHEET)
    # Au téléphone : collée en bas de l'écran, au-dessus des onglets, dès l'arrivée (D-087) ;
    # 52 px de haut (T-E14).
    assert found["height"] - 200 < found["button"]["bottom"] <= found["height"], found
    assert found["button"]["bottom"] - found["button"]["top"] >= 52, found
    assert found["columns"] == 3, found


REPORT = """() => {
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width};
  };
  const pad = document.querySelector('.signature-pad');
  pad.hidden = false;
  return {
    summary: box(document.querySelector('.visit-summary')),
    form: box(document.querySelector('.visit-form')),
    pad: box(pad),
    button: box(document.querySelector('.visit-form button[type=submit]')),
    height: innerHeight,
  };
}"""


def test_report_shows_the_summary_beside_the_signature_on_a_tablet(new_context):
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    number = _new_request(office, _token())
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())
    page = new_context(viewport={"width": 390, "height": 844}).new_page()
    _login(page, "technicien.demo")
    for width, height in TABLETS:
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{BASE_URL}/mes-interventions/{number}/terminer/")
        found = page.evaluate(REPORT)
        summary, form, pad = found["summary"], found["form"], found["pad"]
        assert form["left"] >= summary["right"] and abs(form["top"] - summary["top"]) < 2, found
        # Le cadre garde sa forme (D-192) sans dépasser 30rem ; le bouton est à l'écran avec lui.
        assert pad["width"] <= 481, found
        assert found["button"]["bottom"] <= found["height"], found
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{BASE_URL}/mes-interventions/{number}/terminer/")
    found = page.evaluate(REPORT)
    assert found["form"]["top"] >= found["summary"]["bottom"], found


def test_tabs_light_their_section_and_step_aside_while_typing(new_context):
    """T-A21 : « Profil » allumé sur la double authentification, « Accueil » sur « J'ai pris au
    dépôt ». T-A30 : plus d'onglets tant qu'un champ attend le clavier (sur l'iPhone, la barre
    fixée flotterait au-dessus du clavier), de retour ensuite."""
    page = new_context(viewport={"width": 390, "height": 844}, has_touch=True).new_page()
    _login(page, "technicien.demo")
    tabbar = page.locator(".tabbar")
    page.goto(f"{BASE_URL}/profil/double-authentification/")
    expect(tabbar.locator('[aria-current="page"]')).to_have_text("Profil")
    page.goto(f"{BASE_URL}/depot/pris/")
    expect(tabbar.locator('[aria-current="page"]')).to_have_text("Accueil")
    page.goto(f"{BASE_URL}/mot-de-passe/")
    # Le clavier ne s'ouvre plus tout seul (A-F23, D-608) : les onglets sont là à l'arrivée.
    expect(tabbar).to_be_visible()
    field = page.locator("main input[type=password]").first
    field.focus()
    expect(tabbar).to_be_hidden()
    field.blur()
    expect(tabbar).to_be_visible()


# Le cyan de la charte, plus vif au bureau (dès 1024 px).
CYAN = {390: "rgb(34, 211, 245)", 820: "rgb(34, 211, 245)", 1280: "rgb(8, 226, 250)"}
YELLOW, NOTHING = "rgb(255, 191, 71)", "rgba(0, 0, 0, 0)"
FOCUS = """() => {
  const style = getComputedStyle(document.activeElement);
  return {border: style.borderTopColor, outline: style.outlineColor, caret: style.caretColor};
}"""


def test_the_active_field_lights_cyan_and_a_button_keeps_the_keyboard_frame(new_context):
    """T-A29 (D-403), constat 46 (D-613) : le champ actif a son bord cyan à toutes les tailles,
    sans le cadre jaune du clavier, que l'on prenait pour une erreur ; un bouton ou un lien
    parcouru au clavier garde ce cadre. Curseur cyan, visible sur le noir."""
    for width, cyan in CYAN.items():
        page = new_context(viewport={"width": width, "height": 844}).new_page()
        _login(page, "technicien.demo")
        page.goto(f"{BASE_URL}/mot-de-passe/")
        page.locator("main input[type=password]").last.focus()
        found = page.evaluate(FOCUS)
        assert found == {"border": cyan, "outline": NOTHING, "caret": cyan}, width
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.matches('main :is(button, a)')"), width
        assert page.evaluate(FOCUS)["outline"] == YELLOW, width


UNCOVERED = """(el) => {
  const box = el.getBoundingClientRect();
  return el.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
}"""


def test_the_report_text_keeps_its_save_button_in_view(new_context):
    """T-A5 : au téléphone, « Enregistrer le compte rendu » se voit dès l'arrivée, entier et
    au-dessus des onglets, même sous les cinq phrases types ; « Dicter » met le curseur dans le
    texte (le clavier s'ouvre)."""
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    number = _new_request(office, _token())
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())
    page = new_context(viewport={"width": 390, "height": 844}).new_page()
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/mes-interventions/{number}/compte-rendu/")
    assert page.locator(".phrase-choice").count() >= 5
    save = page.get_by_role("button", name="Enregistrer le compte rendu")
    expect(save).to_be_in_viewport(ratio=1)
    assert save.evaluate(UNCOVERED)
    page.locator(".dictation .button").click()
    expect(page.locator("textarea[name=text]")).to_be_focused()


ONE_LINE = """(selector) => [...document.querySelectorAll(selector)].map((el) => {
  const range = document.createRange();
  range.selectNodeContents(el);
  return new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size === 1;
})"""

BESIDE = """([left, right]) => {
  const a = document.querySelector(left).getBoundingClientRect();
  const b = document.querySelector(right).getBoundingClientRect();
  return {beside: b.left >= a.right, gap: Math.round(Math.abs(a.top - b.top))};
}"""

ROWS = """(buttons) => {
  const rows = {};
  for (const el of buttons) {
    const box = el.getBoundingClientRect();
    (rows[Math.round(box.top)] ||= new Set()).add(Math.round(box.height));
  }
  return Object.values(rows).map((heights) => heights.size);
}"""

# Largeur laissée au contenu de la page, sans ses marges.
ROOM = """(main) => {
  const style = getComputedStyle(main);
  return main.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
}"""


def test_entries_depot_and_profile_fit_the_tablet(new_context):
    """TAB-G7 : heures, matériel et photos d'une intervention en deux colonnes dès 768 px, saisir
    à gauche, déjà noté à droite. TAB-F4 : « J'ai pris au dépôt » aussi (chercher et choisir,
    « Mes prises du jour ») ; les familles d'une rangée, de noms courts ou longs, à la même
    hauteur. TAB-F6 : le profil à la largeur de lecture (46 rem) à l'ordinateur ; sur tablette, il
    va jusqu'au bord, comme l'en-tête (I-24)."""
    token = _token()
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    number = _new_request(office, token)
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())
    for family in (f"Tubes {token}", f"Robinetterie sanitaire et chauffage {token}"):
        _family(office, family)
        _article(office, family, f"Article {family}", start="5", threshold="1")
    # Un vrai écran tactile : à la souris, « Prendre une photo » se cache (D-819).
    tablet = {"viewport": {"width": 820, "height": 1180}, "has_touch": True, "is_mobile": True}
    page = new_context(**tablet).new_page()
    _login(page, "technicien.demo")
    for entry in ("heures", "materiel", "photos"):
        page.goto(f"{BASE_URL}/mes-interventions/{number}/{entry}/")
        found = page.evaluate(BESIDE, [".entry-main", ".entry-noted"])
        assert found == {"beside": True, "gap": 0}, (entry, found)
    # R-27 (vrai Safari d'iPad) : « Prendre une photo » et « Aucune photo choisie » sur une ligne,
    # debout comme couchée.
    for width, height in ((820, 1180), (1180, 820)):
        page.set_viewport_size({"width": width, "height": height})
        lines = page.evaluate(ONE_LINE, ".file-tile-label, .file-tile-status")
        assert lines == [True] * 4, (width, lines)
    page.set_viewport_size({"width": 820, "height": 1180})
    page.goto(f"{BASE_URL}/depot/pris/")
    found = page.evaluate(BESIDE, [".take-main", ".take-today"])
    assert found == {"beside": True, "gap": 0}, found
    assert set(page.locator(".take-family").evaluate_all(ROWS)) == {1}
    page.goto(f"{BASE_URL}/profil/")
    card = page.locator(".profile-card")
    room = page.locator("main").evaluate(ROOM)
    assert card.evaluate("(el) => el.offsetWidth") >= room - 1, room
    page.set_viewport_size({"width": 1280, "height": 800})
    assert card.evaluate("(el) => el.offsetWidth") <= 46 * 16


LABEL_CHOICES = """() => [...document.querySelectorAll('div.choice-row label')].map((label) => {
  const box = label.getBoundingClientRect();
  const range = document.createRange();
  range.selectNodeContents(label);
  const inner = range.getBoundingClientRect();
  return {top: Math.round(box.top), height: box.height,
          fits: inner.left >= box.left - 0.5 && inner.right <= box.right + 0.5};
})"""


def test_photo_labels_sit_two_or_four_to_a_row_and_fit_their_buttons(new_context):
    """I-9 (vrai Safari d'iPhone) : les étiquettes Aucune, Avant, Pendant et Après d'une photo font
    44 px au moins, deux par ligne, ou quatre quand le champ leur laisse la place : jamais trois et
    un, jamais un mot qui sort de son bouton, du téléphone le plus étroit au bureau."""
    token = _token()
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    number = _new_request(office, token)
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())
    page = new_context(viewport={"width": 320, "height": 640}).new_page()
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/mes-interventions/{number}/photos/")
    for width, height in (
        (320, 640),
        (390, 844),
        (440, 956),
        (820, 1180),
        (1180, 820),
        (1440, 900),
    ):
        page.set_viewport_size({"width": width, "height": height})
        choices = page.evaluate(LABEL_CHOICES)
        assert len(choices) == 4, (width, choices)
        rows = sorted(Counter(choice["top"] for choice in choices).values())
        assert rows in ([2, 2], [4]), (width, rows)
        assert all(choice["fits"] for choice in choices), (width, choices)
        assert min(choice["height"] for choice in choices) >= 44, (width, choices)


# Place du robinet dans la carte, sur son dessin (core/art/faucet.svg, 84 × 74) : le bec part à 8
# de la gauche, la poignée à 29, le corps finit à 69 ; le chevron est le trait du milieu d'un carré
# de 24 px posé contre le bord. Avec des textes trop longs, où s'arrêtent les lignes ?
CARD = """() => {
  const card = document.querySelector('.field-list > li.job:not(.has-action, .ws-job)');
  const long = 'Remplacement de la vanne principale et recherche de fuite sous la dalle ';
  for (const line of card.querySelectorAll('.job-subject, .job-addr')) line.textContent = long;
  const box = card.getBoundingClientRect();
  const art = getComputedStyle(card, '::before');
  const pixels = (value) => parseFloat(/([\\d.]+)px/.exec(value)[1]);
  const scale = pixels(art.backgroundSize) / 74;
  const left = box.right - pixels(art.backgroundPosition) - 84 * scale;
  const end = (selector) => card.querySelector(selector).getBoundingClientRect().right;
  return {
    spout: left + 8 * scale, handle: left + 29 * scale, body: left + 69 * scale,
    chevron: box.right - 16, time: end('.job-time'), subject: end('.job-subject'),
    address: end('.job-addr'),
  };
}"""
# Une journée de quatre cartes ordinaires, la première avec son bouton, comme s1-07 ; sans l'urgence
# qu'un autre parcours a pu laisser en haut de la page.
DAY = """() => {
  document.querySelector('.field-boxes')?.remove();
  const list = document.querySelector('.field-main .field-list');
  const first = list.querySelector('li.has-action');
  const plain = list.querySelector('li.job:not(.has-action, .ws-job)');
  list.replaceChildren(first, plain, plain.cloneNode(true), plain.cloneNode(true));
  // La carte de tête comme sur s1-07 : un seul bouton, même si un autre essai a laissé un
  // travail en cours (« En cours depuis », « Ajouter des photos »).
  const extras = '.job-tags, .job-running-since, .job-photo';
  list.querySelectorAll(extras).forEach((line) => line.remove());
  const write = (selector, text) => {
    for (const line of list.querySelectorAll(selector)) line.textContent = text;
  };
  write('.job-time', '08:00 – 09:30');
  write('.job-subject', 'Recherche de fuite');
  write('.job-addr', "Rue de l'Exemple 40, Exempleville");
  return {
    last: list.lastElementChild.getBoundingClientRect().bottom,
    bar: document.querySelector('.tabbar').getBoundingClientRect().top,
  };
}"""


def test_cards_keep_a_column_for_the_chevron_and_a_touch_leaves_no_light(new_context):
    """T-E10, D-457 (s1-07) : le robinet s'arrête avant le chevron, et aucune ligne ne s'écrit sur
    lui, même trop longue ; une journée de quatre cartes se voit en entier à l'arrivée, au-dessus
    de la barre du bas. I-F4 (pieges-ios.md 7) : sur un écran tactile, une carte touchée ne reste
    pas allumée comme survolée ; à la souris, le survol l'allume toujours."""
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    # Deux aujourd'hui : la première porte « Démarrer » (sans chevron), la seconde le chevron.
    for slot in ("Matin", "Après-midi"):
        _plan(office, _new_request(office, _token()), slot=slot, check=[TECHNICIAN], day=_today())
    lit = "rgba(34, 211, 245, 0.5)"
    for touch in (False, True):
        page = new_context(viewport={"width": 390, "height": 844}, has_touch=touch).new_page()
        _login(page, "technicien.demo")
        if not touch:
            page.goto(f"{BASE_URL}/")
            found = page.evaluate(DAY)
            assert found["last"] <= found["bar"], found
        page.goto(f"{BASE_URL}/mes-interventions/")
        if not touch:
            found = page.evaluate(CARD)
            assert found["body"] <= found["chevron"], found
            assert found["time"] <= found["handle"], found
            assert max(found["subject"], found["address"]) <= found["spout"], found
        card = page.locator(".field-list > li.job:not(.has-action)").first
        card.hover()
        if touch:
            assert card.evaluate("(el) => getComputedStyle(el).borderTopColor") != lit
        else:
            expect(card).to_have_css("border-top-color", lit)
