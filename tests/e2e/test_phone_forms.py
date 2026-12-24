"""Aides, dates, choix et filtres des formulaires au téléphone (D-353, D-354, D-429).

Défauts vus par JP sur son iPhone (440 × 956 px), le 21.12.2026 : aides collées au champ qui
suit, « Dernier jour » plus bas que « Premier jour », « Type » collé au paragraphe du dessus,
« Après-midi » seul sur une deuxième ligne ; au Suivi, les filtres ouverts prenaient tout l'écran
avant la première intervention. Mesures dans la page, à la taille de son téléphone et à celle du
plus petit, et au bureau pour ce qui n'y change pas.
"""

import os
import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, _login

pytestmark = pytest.mark.e2e

PHONES = [
    pytest.param(
        "440",
        marks=pytest.mark.browser_context_args(viewport={"width": 440, "height": 956}),
    ),
    pytest.param(
        "320",
        marks=pytest.mark.browser_context_args(viewport={"width": 320, "height": 568}),
    ),
]
COMMON_PHONE = pytest.param(
    "390",
    marks=pytest.mark.browser_context_args(viewport={"width": 390, "height": 844}),
)
SMALL_ANDROID = pytest.param(
    "360",
    marks=pytest.mark.browser_context_args(viewport={"width": 360, "height": 780}),
)
DESK = pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})

# Les quatre formulaires à deux dates des congés, absences et fermetures (D-429).
TWO_DATES = [
    pytest.param("technicien.demo", "/profil/conges/nouvelle/", id="demande"),
    pytest.param("direction.demo", "/conges/ajouter/", id="conge"),
    pytest.param("direction.demo", "/planning/absences/", id="absence"),
    pytest.param("direction.demo", "/reglages/jours-feries/", id="fermeture"),
]

# Boîtes de deux champs de même rang : libellé, champ, aide et erreur de chacun.
PAIR = """(names) => {
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {top: r.top, bottom: r.bottom, left: r.left, right: r.right};
  };
  return names.map((name) => ({
    label: box(document.querySelector('label[for="id_' + name + '"]')),
    input: box(document.getElementById('id_' + name)),
    help: box(document.getElementById('id_' + name + '_helptext')),
    error: box(document.getElementById('id_' + name + '_error')),
  }));
}"""

# Espace entre le paragraphe d'introduction d'une page et ce qui le suit.
INTRO_GAP = """() => {
  const intro = document.querySelector('form.set-split > .set-help');
  const next = intro.nextElementSibling;
  return next.getBoundingClientRect().top - intro.getBoundingClientRect().bottom;
}"""

# Choix courts à la suite : aucun ne passe à la ligne tant qu'il tient sur la rangée en cours.
FLOW = """(selector) => {
  const group = document.querySelector(selector);
  const gap = parseFloat(getComputedStyle(group).columnGap) || 0;
  const end = group.getBoundingClientRect().right;
  const kids = [...group.children].map((el) => el.getBoundingClientRect());
  return kids.slice(1).map((kid, i) => {
    const before = kids[i];
    const below = kid.top >= before.bottom - 1;
    const fits = before.right + gap + kid.width <= end + 0.5;
    return {below, fits, inside: kid.right <= end + 0.5};
  });
}"""

# Rangées d'un groupe : sommets distincts des enfants, et taille de la dernière rangée.
ROWS = """(selector) => {
  const kids = [...document.querySelector(selector).children]
    .filter((el) => el.getClientRects().length);
  const tops = kids.map((el) => Math.round(el.getBoundingClientRect().top));
  const rows = [...new Set(tops)];
  const last = tops.filter((top) => top === rows[rows.length - 1]).length;
  const lefts = new Set(kids.map((el) => Math.round(el.getBoundingClientRect().left)));
  return {count: kids.length, rows: rows.length, last, lefts: lefts.size};
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _paired(page: Page, *names: str, beside: bool) -> list[dict]:
    """Deux champs : côte à côte et au même niveau (``beside``), sinon l'un sous l'autre ; l'aide et
    l'erreur sous leur champ ; rien ne dépasse l'écran."""
    first, second = found = page.evaluate(PAIR, list(names))
    if beside:
        assert first["input"]["right"] < second["input"]["left"], found
        assert abs(first["input"]["top"] - second["input"]["top"]) <= 1, found
        assert abs(first["label"]["bottom"] - second["label"]["bottom"]) <= 1, found
    else:
        assert second["label"]["top"] >= first["input"]["bottom"], found
    for field in found:
        for below in filter(None, (field["help"], field["error"])):
            assert below["top"] >= field["input"]["bottom"] - 0.5, found
            assert below["left"] >= field["label"]["left"] - 0.5, found
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    return found


@pytest.mark.parametrize("screen", [*PHONES, COMMON_PHONE, SMALL_ANDROID])
@pytest.mark.parametrize("username, address", TWO_DATES)
def test_the_two_dates_share_a_line(page: Page, username: str, address: str, screen: str):
    """D-353, D-429 : « Premier jour » et « Dernier jour » sur une ligne au téléphone, vides,
    remplis et en erreur ; l'un sous l'autre à 320 et à 360 px, où l'icône d'Android couvrait la fin
    de l'année (R46-12)."""
    _login(page, username)
    page.goto(f"{BASE_URL}{address}")
    beside = screen not in ("320", "360")
    _, last = _paired(page, "start_date", "end_date", beside=beside)
    assert last["help"], last
    page.locator("#id_start_date").fill("2027-09-24")
    page.locator("#id_end_date").fill("2027-09-20")
    _paired(page, "start_date", "end_date", beside=beside)
    page.locator("form:has(#id_start_date) button[type=submit]").click()
    expect(page.locator("#id_end_date_error")).to_contain_text("précéder")
    assert _paired(page, "start_date", "end_date", beside=beside)[1]["error"]


@pytest.mark.parametrize("screen", [*PHONES, COMMON_PHONE])
def test_the_yearly_right_and_the_carryover_share_a_line(page: Page, screen: str):
    """D-429 : « Droit annuel » et « Report » côte à côte, à toutes les tailles (deux nombres)."""
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/employes/")
    page.locator(".staff-list a", has_text="Démo Technicien").first.click()
    page.locator(".staff-tiles").get_by_role("link", name="Congés / Vacances").click()
    _paired(page, "days", "carryover", beside=True)
    page.locator("#id_days").fill("25.3")
    page.locator("#id_carryover").fill("")
    page.get_by_role("button", name=re.compile("^Enregistrer le droit")).click()
    expect(page.locator("#id_days_error")).to_be_visible()
    first, second = _paired(page, "days", "carryover", beside=True)
    assert first["error"] and second["error"] and second["help"]


@pytest.mark.parametrize("screen", PHONES)
def test_introduction_stands_clear_of_the_form(page: Page, screen: str):
    """D-353 : les champs s'écartent du texte qui les présente. Mesuré sur « Phrases types », dont
    l'aide est dans la carte, au-dessus des champs au téléphone (D-718)."""
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/reglages/phrases-types/")
    assert page.evaluate(INTRO_GAP) >= 8


@pytest.mark.parametrize("screen", [*PHONES, COMMON_PHONE])
def test_short_choices_follow_each_other(page: Page, screen: str):
    """D-429 : « Toute la journée », « Matin », « Après-midi » à la suite, et de même pour le motif
    d'une absence ; un choix ne passe à la ligne que s'il ne tient pas."""
    _login(page, "direction.demo")
    for address, groups in (
        ("/conges/ajouter/", ("#id_period",)),
        ("/planning/absences/", ("#id_period", "#id_reason")),
    ):
        page.goto(f"{BASE_URL}{address}")
        for group in groups:
            steps = page.evaluate(FLOW, group)
            assert len(steps) == 2, (address, group, steps)
            for step in steps:
                assert step["below"] != step["fits"] and step["inside"], (address, group, steps)


@pytest.mark.parametrize("screen", PHONES)
def test_other_groups_keep_one_choice_per_line(page: Page, screen: str):
    """D-353 : sans la classe « inline », trois choix ou plus restent un par ligne, alignés."""
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/profil/conges/nouvelle/")
    page.evaluate("document.querySelector('#id_period').classList.remove('inline')")
    period = page.evaluate(ROWS, "#id_period")
    assert period["count"] == 3, period
    assert period["rows"] == 3 and period["lefts"] == 1, period


@pytest.mark.parametrize("screen", PHONES)
def test_week_days_never_leave_one_alone(page: Page, screen: str):
    """D-353 : les sept jours sur une rangée, ou quatre et trois ; jamais un jour seul."""
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/reglages/horaires/")
    days = page.evaluate(ROWS, ".day-chips")
    assert days["count"] == 7, days
    assert days["rows"] in (1, 2) and days["last"] >= 3, days


@pytest.mark.parametrize("screen", [*PHONES, COMMON_PHONE])
def test_a_wrong_hour_is_explained_below_both_hours(page: Page, screen: str):
    """R-84 (D-548) : l'erreur d'un horaire prend la largeur des deux heures de sa demi-journée ; à
    moitié moins, elle tenait sur quatre lignes sous « Début du matin ». Rien n'est enregistré."""
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/reglages/horaires/")
    page.locator("#id_morning_start").fill("12:00")
    page.locator("#id_morning_end").fill("07:30")
    page.locator("main form button[type=submit]").click()
    expect(page.locator("#id_morning_end_error")).to_be_visible()
    start, end = page.evaluate(PAIR, ["morning_start", "morning_end"])
    error = end["error"]
    assert abs(start["input"]["top"] - end["input"]["top"]) <= 1, (start, end)
    assert error["top"] >= end["input"]["bottom"], (start, end)
    assert abs(error["left"] - start["input"]["left"]) <= 1, (start, end)
    assert error["right"] >= end["input"]["right"] - 1, (start, end)
    after, _ = _paired(page, "afternoon_start", "afternoon_end", beside=True)
    assert after["label"]["top"] >= error["bottom"] + 12, (error, after)


@pytest.mark.parametrize("screen", [*PHONES, COMMON_PHONE])
def test_the_missing_yearly_right_is_a_button_clear_of_the_rest(page: Page, screen: str):
    """R-78 (D-548) : « Saisir le droit annuel … » à 16 px de ce qui l'entoure, assez haut pour le
    doigt, et non plus un petit lien collé au bouton suivant."""
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/employes/")
    page.locator(".staff-list a", has_text="Démo Technicien").first.click()
    page.locator(".staff-tiles").get_by_role("link", name="Congés / Vacances").click()
    page.goto(f"{page.url.split('?')[0]}?annee=2031")  # une année sans droit saisi
    button = page.get_by_role("link", name="Saisir le droit annuel 2031", exact=True)
    gaps = button.evaluate(
        """(el) => {
          const r = el.getBoundingClientRect();
          return [
            r.top - el.previousElementSibling.getBoundingClientRect().bottom,
            el.nextElementSibling.getBoundingClientRect().top - r.bottom,
            r.height,
          ];
        }"""
    )
    assert gaps[0] >= 15.5 and gaps[1] >= 15.5 and gaps[2] >= 44, gaps
    button.click()
    expect(page).to_have_url(re.compile(r"annee=2031#droit$"))


@pytest.mark.parametrize("screen", PHONES)
def test_tracking_filters_folded_behind_a_button(page: Page, screen: str):
    """D-354 : filtres repliés derrière « Filtrer (n) », n filtres choisis ; la première
    intervention dans le premier écran ; ouverts si un filtre est invalide."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    toggle = page.locator("details.filters-fold > summary")
    expect(toggle).to_have_text("Filtrer")
    assert toggle.bounding_box()["height"] >= 44
    expect(page.locator("form.filters")).to_be_hidden()
    if screen == "440":  # téléphone de JP : la première intervention dans le premier écran
        first = page.locator("table.row-table tbody tr").first
        assert first.bounding_box()["y"] < page.viewport_size["height"]
    # Décision 27 : une seule ligne entre les onglets et la première carte, le nombre à gauche et
    # « Filtrer » à droite ; les phrases d'aide sont sous la liste.
    count = page.locator("#tracking-count")
    expect(count).to_have_text(re.compile(r"^\d+ interventions?$"))
    number, button = count.bounding_box(), toggle.bounding_box()
    assert abs(number["y"] + number["height"] / 2 - button["y"] - button["height"] / 2) < 3
    assert number["x"] + number["width"] <= button["x"]
    card = page.locator("table.row-table tbody tr").first.bounding_box()
    assert card["y"] - (button["y"] + button["height"]) < 30
    # Page 1 au téléphone : les pages seulement sous la liste (D-606, liste t1 n° 12).
    expect(page.get_by_role("navigation", name="Pages, en haut de la liste")).to_be_hidden()
    toggle.click()
    expect(page.get_by_label("État")).to_be_visible()

    page.goto(f"{BASE_URL}/suivi/?etat=toutes&adresse=Exemple")
    expect(toggle).to_contain_text("Filtrer (2)")
    expect(page.locator("form.filters")).to_be_hidden()
    # Relecture du Safari d'iPhone (R-20) ; recette, R22-11 : les deux filtres écrits hors du pli,
    # en étiquettes, sur une seule ligne à 440 px (44 px au moins) ; en toucher une garde l'autre.
    shown = page.locator("ul.shown-filters").get_by_role(
        "link", name=re.compile("^Retirer le filtre")
    )
    expect(shown).to_have_text([re.compile(r"État\s: Toutes$"), re.compile(r"Adresse\s: Exemple$")])
    first, second = shown.nth(0).bounding_box(), shown.nth(1).bounding_box()
    assert first["height"] >= 44 and second["height"] >= 44
    assert screen != "440" or first["y"] == second["y"]
    toggle.click()  # ouverts, les champs les disent déjà
    expect(shown.first).to_be_hidden()
    toggle.click()
    shown.nth(1).click()
    expect(page).to_have_url(f"{BASE_URL}/suivi/?etat=toutes")
    expect(toggle).to_contain_text("Filtrer (1)")

    page.goto(f"{BASE_URL}/suivi/?priorite=inconnue")
    expect(page.locator("form.filters")).to_be_visible()
    expect(page.get_by_role("alert").first).to_contain_text("corrigez le filtre signalé")


@pytest.mark.parametrize("screen", PHONES)
def test_from_page_two_the_pages_are_also_above_the_list(page: Page, screen: str):
    """D-606, liste t1 n° 12 : au téléphone, la page 1 garde sa première carte sous les onglets ;
    à partir de la page 2, les pages aussi au-dessus de la liste, avant la première carte, sans
    faire défiler la page de côté."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/?page=2")
    top = page.get_by_role("navigation", name="Pages, en haut de la liste")
    expect(top).to_be_visible()
    expect(top.get_by_role("link", name="← Précédente")).to_be_visible()
    box = top.bounding_box()
    card = page.locator("table.row-table tbody tr").first.bounding_box()
    assert box["y"] + box["height"] <= card["y"], (box, card)
    expect(page.get_by_role("navigation", name="Pages", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= page.viewport_size["width"]


# Boîte du champ d'un filtre du Suivi, par son identifiant.
BOX = """(id) => {
  const r = document.getElementById(id).getBoundingClientRect();
  return {top: Math.round(r.top), left: Math.round(r.left), right: Math.round(r.right)};
}"""


def _boxes(page: Page, *names: str) -> dict:
    return {name: page.evaluate(BOX, f"id_{name}") for name in names}


@pytest.mark.parametrize("screen", PHONES)
def test_tracking_filters_pair_their_fields_on_the_phone(page: Page, screen: str):
    """Liste t1 n° 11 : sous « Filtrer », la recherche, puis « État » avec « Priorité », « Du »
    avec « Au » (l'un sous l'autre à 320 px, où le calendrier couvrait l'année, R46-12),
    l'intervenant (R22-1), le demandeur et l'adresse ; pas de second pli ; rien ne dépasse
    l'écran."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    page.locator("details.filters-fold > summary").click()
    expect(page.get_by_label("Priorité")).to_be_visible()
    expect(page.get_by_role("button", name="Plus de filtres")).to_be_hidden()
    rows = ("q", "etat", "du", "intervenant", "demandeur", "adresse")
    box = _boxes(page, *rows, "priorite", "au")
    assert box["etat"]["top"] == box["priorite"]["top"], box
    assert box["etat"]["right"] < box["priorite"]["left"], box
    if screen == "320":
        assert box["du"]["left"] == box["au"]["left"], box
        assert box["du"]["top"] < box["au"]["top"] < box["intervenant"]["top"], box
    else:
        assert box["du"]["top"] == box["au"]["top"] and box["du"]["right"] < box["au"]["left"], box
    tops = [box[name]["top"] for name in rows]
    assert tops == sorted(set(tops)), box
    width = page.viewport_size["width"]
    assert max(field["right"] for field in box.values()) <= width, box
    assert page.evaluate("document.documentElement.scrollWidth") <= width


@DESK
def test_tracking_filters_hold_on_one_line_at_the_desk(page: Page):
    """N-G11 (liste t1 n° 5) : la recherche dans la barre de la liste (V8), l'état et la période
    sur une ligne ; l'intervenant (R22-1), le demandeur, l'adresse et la priorité sous « Plus de
    filtres », sous les champs de la première ligne (N-F10) ; un choix agit seul et le pli reste
    ouvert, le bouton dit combien de ses filtres."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    # Plus d'une page : les pages aussi au-dessus du tableau, avant sa première ligne (n° 12).
    top = page.get_by_role("navigation", name="Pages, en haut de la liste")
    expect(top).to_be_visible()
    head = page.locator("table.row-table thead").bounding_box()
    assert top.bounding_box()["y"] + top.bounding_box()["height"] <= head["y"]
    more = page.get_by_role("button", name="Plus de filtres")
    expect(more).to_have_attribute("aria-expanded", "false")
    expect(page.get_by_label("Priorité")).to_be_hidden()
    expect(page.locator(".list-bar").get_by_role("searchbox")).to_be_visible()
    first = _boxes(page, "etat", "du", "au")
    assert len({field["top"] for field in first.values()}) == 1, first
    more.click()
    expect(more).to_have_attribute("aria-expanded", "true")
    expect(page.get_by_label("Priorité")).to_be_visible()
    second = _boxes(page, "intervenant", "demandeur", "adresse", "priorite")
    assert len({field["top"] for field in second.values()}) == 1, second
    for under, above in (("intervenant", "etat"), ("demandeur", "du"), ("adresse", "au")):
        assert second[under]["left"] == first[above]["left"], (first, second)
        assert second[under]["right"] == first[above]["right"], (first, second)
    assert second["priorite"]["left"] == round(more.bounding_box()["x"]), (first, second)
    page.get_by_label("Intervenant").select_option(label="Démo Technicien")
    expect(page).to_have_url(re.compile(r"intervenant=\d+"))
    expect(more).to_contain_text("(1)")
    page.get_by_label("Intervenant").select_option("")
    page.get_by_label("Priorité").select_option("urgent")
    expect(page).to_have_url(re.compile("priorite=urgent"))
    expect(more).to_contain_text("(1)")
    expect(page.get_by_label("Priorité")).to_be_visible()


@DESK
def test_tracking_filters_always_open_at_the_desk(page: Page):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    expect(page.locator("details.filters-fold > summary")).to_be_hidden()
    expect(page.get_by_label("État")).to_be_visible()
    # Décision 16 (D-399) : les filtres agissent au choix, sans bouton « Filtrer » à l'écran.
    assert page.get_by_role("button", name="Filtrer").bounding_box()["width"] <= 1
    page.get_by_label("État").select_option("toutes")
    expect(page).to_have_url(re.compile("etat=toutes"))
    expect(page.get_by_role("status")).to_contain_text("intervention")
    # R-20 : au bureau, les champs ouverts disent déjà les filtres ; leur liste ne les redit pas.
    expect(page.locator("ul.shown-filters")).to_be_hidden()
