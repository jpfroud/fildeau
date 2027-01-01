"""Tableau de bord du bureau sur un écran de 1280 × 720 (D-138, D-207 ; spec 005, partie E) et
cases à cocher du formulaire de document d'un chantier au téléphone (D-208).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py. Le passage invente trois
demandes urgentes, dont une planifiée aujourd'hui, un chantier commencé avec une étape à finir et
un plan rangé sur ce chantier ; puis il remplit chaque bloc jusqu'à son nombre de lignes le plus
grand en copiant ses lignes dans la page (comme tests/e2e/test_exports.py). La page ne défile
pas et le planning montre six employés en entier ; avec plus d'employés, sa carte grandit et rien
n'est coupé (D-454). La colonne de droite garde la hauteur du planning et montre ses lignes en
entier ; le titre des urgentes tient sur une ligne avec son nombre, à côté du chevron « Voir tout ».
Imprimée, la page est en noir sur blanc, logo compris (D-459).

Barres du planning : la place comptée pour un libellé est celle qu'il prend vraiment (D-452) ; une
étape de chantier en retard reste verte, bordée de rouge (D-453, B-G2).
"""

import re
import secrets
import string
from datetime import timedelta

import pytest
from playwright.sync_api import Page, expect

from apps.interventions import planning as planning_module
from tests.e2e.shell import REAL_LETTERS, new_request
from tests.e2e.test_planning import (
    BASE_URL,
    NUMBER,
    _label,
    _login,
    _no_horizontal_scroll,
    _plan,
    _today,
)
from tests.e2e.test_worksites import _accessible, _add_step, _create, _document, _sideways
from tests.e2e.test_worksites import _today as _day

pytestmark = pytest.mark.e2e

DESK_720 = {"width": 1280, "height": 720}
PHONE = {"width": 390, "height": 844}
NARROW = {"width": 320, "height": 700}
TECHNICIAN = "Démo Technicien"
# Lignes de chaque bloc au plus (URGENT_ROWS et TODAY_ROWS de interventions/planning.py,
# DEADLINE_ROWS et RUNNING_ROWS de worksites/provider.py, RECENT_SHOWN de documents/boxes.py) :
# la page doit tenir quand toutes sont là.
FULL = {
    ".dash-urgent ul.dash-rows": 2,
    "ul.ws-deadline-rows": 3,
    ".dash-today ul.dash-rows": 5,
    "ul.ws-running-rows": 3,
    ".doc-recent ul": 3,
}
# Sur un écran assez haut, deux lignes de plus par bloc (MORE_ROWS de interventions/extensions.py,
# décision 30, look-c n° 11), à droite d'abord : la page tient encore.
DESK_900 = {"width": 1440, "height": 900}
FULL_900 = FULL | {".dash-urgent ul.dash-rows": 4, "ul.ws-deadline-rows": 5}
DESK_TALL = {"width": 1440, "height": 1000}
FULL_TALL = {selector: count + 2 for selector, count in FULL.items()}
# 1920 × 1080, moins le haut du navigateur : les échéances d'abord, à côté du planning (D-726).
DESK_WIDE = {"width": 1920, "height": 950}
FULL_WIDE = FULL | {"ul.ws-deadline-rows": 5}
# Copie les lignes montrées d'une liste jusqu'à ``count`` (et le dit à la feuille de style) ; rend
# le nombre de lignes montrées (celles d'un écran plus haut restent cachées).
FILL = """(list, count) => {
  const shown = () => [...list.children].filter((row) => getComputedStyle(row).display !== 'none');
  const rows = shown();
  while (rows.length && shown().length < count) {
    list.append(rows[shown().length % rows.length].cloneNode(true));
  }
  list.className = list.className.replace(/lines-\\d+/, `lines-${list.children.length}`);
  return shown().length;
}"""
# Le planning de même : ``count`` lignes copiées ou retirées, un rendez-vous chacune.
PLANNING_ROWS = 6
FILL_PLANNING = """(body, count) => {
  while (body.rows.length > count) body.lastElementChild.remove();
  while (body.rows.length < count) body.append(body.rows[0].cloneNode(true));
  for (const row of body.rows) {
    for (const bar of [...row.querySelectorAll('.bar')].slice(1)) bar.remove();
  }
}"""
MEASURE = """() => {
  const box = (selector) => document.querySelector(selector).getBoundingClientRect();
  const title = document.querySelector('#urgentes');
  const count = document.createRange();
  count.selectNodeContents(title.lastChild);
  const deadlines = document.querySelector('.home-desk ul.ws-deadline-rows');
  const frame = document.querySelector('.dash-planning .table-wrap');
  return {
    base: parseFloat(getComputedStyle(document.documentElement).fontSize),
    page: [document.documentElement.scrollWidth, document.documentElement.scrollHeight],
    planning: [box('.dash-planning').top, box('.dash-planning').bottom],
    rows: box('.dash-planning tbody').bottom,
    hidden: frame.scrollHeight - frame.clientHeight,
    side: [box('.dash-side').top, box('.dash-side').bottom],
    deadlines: deadlines.lastElementChild.getBoundingClientRect().bottom,
    title: title.getBoundingClientRect().height,
    count: count.getBoundingClientRect().right,
    chevron: document.querySelector('.dash-urgent .dash-see-all').offsetParent
      ? box('.dash-urgent .dash-see-all').left
      : null,
    targets: [...document.querySelectorAll('.dash-side .see-all')]
      .filter((link) => link.offsetParent)
      .map((link) => {
      const r = link.getBoundingClientRect();
      return [r.width, r.height];
    }),
  };
}"""
# Le rappel de la double authentification reste à l'accueil jusqu'à l'activation (D-720) ; un compte
# du bureau l'active dans ses premiers jours : « un seul écran » (D-138) se mesure donc sans lui.
WITHOUT_REMINDER = """() => {
  const link = document.querySelector('ul.messages a[href="/profil/double-authentification/"]');
  if (link) link.closest('[role="status"]').remove();
}"""
# Les lignes que « core/dash_fill.js » ajoute selon la place (D-829) dépendent des données : la page
# pleine se mesure sans elles ; elles ont leur parcours.
WITHOUT_FILL = """() => {
  document.querySelector('.home-desk .dash-side').classList.remove('is-filled');
  document.querySelectorAll('.home-desk .dash-others').forEach((link) => { link.hidden = true; });
  document.querySelectorAll('.home-desk .dash-side .see-all').forEach((link) => {
    link.hidden = false;
  });
}"""
# La semaine du titre le plus long, à cheval sur deux années (29.12.2026 : 746 px au lieu de 720) :
# mesurée toute l'année, pas seulement à la fin de décembre.
LONGEST_WEEK = """() => {
  const title = document.querySelector('.dash-planning .week-title');
  title.classList.add('week-title--years');
  title.lastChild.data = '28 décembre 2026 au 3 janvier 2027';
}"""
MANY_ROWS = """(list) => {
  while (list.children.length < 60) list.append(list.lastElementChild.cloneNode(true));
  list.dataset.fill = '60';
}"""
# Ce que montre la colonne de droite : les lignes vues, le total, le compte écrit et les bas.
RIGHT_COLUMN = """() => {
  const seen = (row) => getComputedStyle(row).display !== 'none';
  const bottom = (name) =>
    document.querySelector('.home-desk ' + name).getBoundingClientRect().bottom;
  return {
    lists: [...document.querySelectorAll('.home-desk .dash-side ul[data-fill]')].map((list) => {
      const others = list.parentElement.querySelector('.dash-others');
      return [[...list.children].filter(seen).length, Number(list.dataset.fill),
              others.hidden ? '' : others.textContent];
    }),
    side: bottom('.dash-side'),
    planning: bottom('.dash-planning'),
  };
}"""
# Urgente envoyée, sans réponse : le rendez-vous le plus long à côté de la pastille la plus longue.
LONGEST_URGENT = """(list) => {
  for (const row of list.querySelectorAll('.dash-row--urgent')) {
    row.querySelector('.dash-row-sub').textContent = 'Mercredi 30.12 – après-midi';
    const badge = row.querySelector('.badge');
    badge.className = 'badge urg-badge urg-badge--late';
    badge.textContent = 'Sans réponse';
  }
}"""
# Sur papier : les éléments visibles dont le texte n'est pas noir, ou garde son ombre.
NOT_BLACK = """() => [...document.querySelectorAll('main *')].filter((el) => {
  const style = getComputedStyle(el);
  return el.checkVisibility() && (style.color !== 'rgb(0, 0, 0)' || style.textShadow !== 'none');
}).map((el) => el.outerHTML.slice(0, 80))"""
# Filtre du logo d'une entreprise, qu'elle en ait déposé un ou non.
LOGO_FILTER = """() => {
  const logo = document.createElement('img');
  logo.className = 'brand-logo';
  document.querySelector('.site-header .brand').append(logo);
  const filter = getComputedStyle(logo).filter;
  logo.remove();
  return filter;
}"""
# Libellés fictifs posés dans une vraie barre du planning : leur largeur, celle de l'habillage de la
# barre (marges, bord, icône et espace) et celle des jours.
LABELS = [
    "Dépannage – Rue du Test 14",
    "Dépannage – Rue de l'Exemple 40",
    "Entretien – Avenue des Mimosas 14",
    "Dépannage – Rue des Marronniers 142",
    "Entretien – Chemin des Hirondelles 14",
    "Dépannage – Boulevard du Vieux-Pont 118",
]
BAR_SIZES = """(labels) => {
  // Une barre d'une ligne : une barre étroite écrit sur deux lignes, plus petit (D-633).
  // Certaines semaines n'en ont pas : une autre, sans ce qui la rend étroite ou coupée.
  const bar = document.querySelector(
      'td.lane .bar:not(.ws-bar, .bar--before, .bar--after, .bar--tight)')
    || document.querySelector('td.lane .bar:not(.ws-bar, .meeting-bar)');
  bar.classList.remove('bar--before', 'bar--after', 'bar--tight');
  bar.style.gridColumn = '1 / -1';  // large : l'icône et le libellé entier se voient
  const link = bar.querySelector('a.bar-link');
  const place = bar.querySelector('.bar-place');
  const px = (style, ...names) => names.reduce((sum, name) => sum + parseFloat(style[name]), 0);
  return {
    lane: bar.closest('td.lane').getBoundingClientRect().width,
    chrome: px(getComputedStyle(bar), 'marginLeft', 'marginRight', 'borderLeftWidth',
        'borderRightWidth')
      + px(getComputedStyle(link), 'paddingLeft', 'paddingRight', 'columnGap')
      + px(getComputedStyle(link, '::before'), 'width'),
    labels: labels.map((label) => {
      const text = document.createElement('span');
      text.textContent = label;
      text.style.position = 'absolute';
      text.style.whiteSpace = 'nowrap';
      place.append(text);
      const width = text.getBoundingClientRect().width;
      text.remove();
      return width;
    }),
  };
}"""
# Plus de deux urgentes, un nombre de deux chiffres : le titre le plus long, avec son chevron.
MANY_URGENT = """() => {
  const head = document.querySelector('.dash-urgent .card-head');
  if (!head.querySelector('.dash-see-all'))
    head.insertAdjacentHTML('beforeend', '<a class="see-all dash-see-all" href="/"></a>');
  const words = head.querySelector('.dash-title-words').firstChild;
  words.data = words.data.replace(/[0-9]+/, '12');
}"""
# Titres de cartes : leurs lignes, et ceux dont un mot sort de sa place (coupé, ou sur le lien d'à
# côté) ; écart de hauteur entre les vues du planning et « Aujourd'hui ».
CARD_TITLES = """() => {
  const middle = (selector) => {
    const box = document.querySelector('.dash-planning ' + selector).getBoundingClientRect();
    return box.top + box.height / 2;
  };
  const text = (words) => {
    const range = document.createRange();
    range.selectNodeContents(words);
    return range;
  };
  const titles = [...document.querySelectorAll('.home-desk .dash-title-words')];
  return {
    lines: titles.map((words) =>
      new Set([...text(words).getClientRects()].map((line) => Math.round(line.top))).size),
    cut: titles.filter((words) => text(words).getBoundingClientRect().right
      > words.getBoundingClientRect().right + 1).map((words) => words.textContent),
    apart: Math.abs(middle('.segmented') - middle('.today-link')),
  };
}"""
# Couleurs d'une barre selon son genre : le verre (« core ») et le trait (« rim »).
BAR_COLOURS = """() => {
  const bar = document.querySelector('td.lane .bar');
  const look = (...kinds) => {
    bar.className = ['bar', ...kinds].join(' ');
    const style = getComputedStyle(bar);
    return [style.getPropertyValue('--bar-core'), style.getPropertyValue('--bar-rim')];
  };
  return {
    site: look('ws-bar'), late: look('ws-bar', 'ws-bar--late'), urgent: look('bar--urgent'),
  };
}"""


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _urgent_request(page: Page, token: str) -> str:
    """Une demande urgente, remplie comme ``_new_request`` de tests/e2e/test_planning.py."""
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Tableau {token}")
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"Rue {token}")
    page.get_by_label(_label("N°")).fill("7")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("1er")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill("App. 12")
    page.get_by_label(_label("Description de la demande")).fill(f"Fuite {token} au plafond.")
    page.get_by_label("Urgente").check()
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    return NUMBER.search(page.url).group(1)


@pytest.mark.parametrize(
    ("size", "full"),
    [(DESK_720, FULL), (DESK_900, FULL_900), (DESK_TALL, FULL_TALL), (DESK_WIDE, FULL_WIDE)],
)
def test_the_full_dashboard_fits_one_screen_and_checkboxes_fill_their_row(
    page: Page, size: dict, full: dict
):
    page.set_viewport_size(size)
    token = _token()
    _login(page, "bureau.demo")
    first = _urgent_request(page, token)
    _plan(page, first, slot="Matin", check=[TECHNICIAN], day=_today())
    for suffix in "bc":  # plus d'urgentes que de lignes : le chevron « Voir tout » paraît
        _urgent_request(page, token + suffix)
    number = _create(page, token, f"Villa {token}")
    _add_step(page, f"Pose {token}", _day(), _day() + timedelta(days=7))
    _document(page, f"/chantiers/{number}/", token)

    page.goto(f"{BASE_URL}/")
    page.evaluate(WITHOUT_REMINDER)
    # Celles du navigateur d'essai, plus larges, mettent le titre des urgentes sur deux lignes
    # (D-730) : la page ne tient dans 1280 × 720 qu'avec les lettres d'un vrai écran.
    page.evaluate(REAL_LETTERS)
    page.evaluate(WITHOUT_FILL)
    page.evaluate(LONGEST_WEEK)
    desk = page.locator(".home-desk")
    expect(desk.locator(".dash-urgent .dash-see-all")).to_be_attached()
    heading = re.compile(r"^Interventions urgentes \(\d+\)$")
    expect(desk.get_by_role("heading", name=heading)).to_be_visible()
    _accessible(page)
    for selector, count in full.items():
        assert desk.locator(selector).evaluate(FILL, count) == count, selector
    planning = desk.locator(".dash-planning table.planning tbody")
    planning.evaluate(FILL_PLANNING, PLANNING_ROWS)
    sizes = page.evaluate(MEASURE)
    # Rien ne défile sur 1280 × 720 (D-138), ni sur un écran haut avec ses deux lignes de plus par
    # bloc, ni sur un grand écran, et les six employés se voient en entier (D-454).
    assert sizes["page"][0] <= size["width"], sizes
    assert sizes["page"][1] <= size["height"], sizes
    assert sizes["rows"] <= sizes["planning"][1] and sizes["hidden"] <= 1, sizes
    # La colonne de droite a la hauteur du planning et montre ses échéances en entier.
    assert sizes["side"] == pytest.approx(sizes["planning"], abs=1), sizes
    assert sizes["deadlines"] <= sizes["side"][1], sizes
    # Le titre des urgentes tient sur une ligne, son nombre entier avant le chevron (D-207) ;
    # sur un écran haut, le chevron se cache quand toutes les urgentes sont montrées.
    assert sizes["title"] <= 1.75 * sizes["base"], sizes
    assert sizes["chevron"] is None or sizes["count"] <= sizes["chevron"] + 0.5, sizes
    assert size["width"] == 1440 or sizes["chevron"] is not None, sizes
    # Chevrons « Voir tout » de la colonne : au moins 24 × 24 px (WCAG 2.5.8).
    assert sizes["targets"], sizes
    for width, height in sizes["targets"]:
        assert width >= 24 and height >= 24, sizes
    # Le rendez-vous et l'état les plus longs prennent deux lignes : la colonne et la carte du
    # planning grandissent d'autant, aucune échéance n'est coupée (I-18, D-454).
    desk.locator(".dash-urgent ul.dash-rows").evaluate(LONGEST_URGENT)
    longer = page.evaluate(MEASURE)
    # Dès 1 440 px (décision 30 de look-c), la colonne de droite est assez large pour garder ces
    # textes sur une ligne : rien n'a à grandir, rien n'est coupé.
    assert size != DESK_720 or longer["side"][1] > sizes["side"][1], longer
    assert longer["deadlines"] <= longer["side"][1], longer
    assert longer["side"] == pytest.approx(longer["planning"], abs=1), longer
    # Plus d'employés : la carte grandit et la page défile, aucune ligne coupée ni cachée (D-454).
    planning.evaluate(FILL_PLANNING, 2 * PLANNING_ROWS)
    sizes = page.evaluate(MEASURE)
    assert sizes["rows"] <= sizes["planning"][1] and sizes["hidden"] <= 1, sizes
    assert sizes["side"] == pytest.approx(sizes["planning"], abs=1), sizes

    # Imprimé, le planning se lit : texte noir, sans menu ni rien à toucher (D-459).
    page.emulate_media(media="print")
    assert page.evaluate(NOT_BLACK) == []
    for screen_only in (".site-nav", ".home-desk .segmented", ".home-desk .today-link"):
        expect(page.locator(screen_only)).to_be_hidden()
    # Le logo, lettres claires pour un fond noir, s'inverse : il ne sort plus blanc sur blanc.
    assert page.evaluate(LOGO_FILTER).startswith("invert(1)")
    page.emulate_media(media="screen")
    assert page.evaluate(LOGO_FILTER) == "none"

    # Formulaire de document d'un chantier au téléphone (D-208) : chaque case à cocher (« C'est
    # un plan », « Contient des prix ») sur une rangée de 44 px, comme les autres commandes
    # tactiles (FR-025), que tout le libellé coche.
    page.set_viewport_size(PHONE)
    page.goto(f"{BASE_URL}/chantiers/{number}/documents/ajouter/")
    labels = page.locator(".field.check label")
    expect(labels).to_have_count(2)
    for height in labels.evaluate_all("(all) => all.map((l) => l.getBoundingClientRect().height)"):
        assert height >= 44, height
    plan = page.get_by_label("C'est un plan")
    before = plan.is_checked()
    labels.filter(has_text="C'est un plan").click()
    assert plan.is_checked() != before
    _accessible(page)
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page), _sideways(page)


def test_the_right_column_shows_all_that_fits_and_counts_the_rest(page: Page):
    """R23-7 (D-829) : toutes les urgentes et toutes les échéances tant qu'il y a la place à côté du
    planning ; ce qui manque se dit (« et 2 autres »)."""
    page.set_viewport_size({"width": 1440, "height": 760})
    token = _token()
    _login(page, "bureau.demo")
    for suffix in "abcd":
        _urgent_request(page, token + suffix)
    _create(page, token, f"Villa {token}")
    for days in range(4):
        _add_step(page, f"Pose {days} {token}", _day(), _day() + timedelta(days=days))
    page.goto(f"{BASE_URL}/")
    page.evaluate(WITHOUT_REMINDER)
    # Peu d'employés : la hauteur du planning suit celle de la fenêtre.
    page.locator(".home-desk .dash-planning table.planning tbody").evaluate(FILL_PLANNING, 3)
    # Plus d'échéances qu'aucun écran n'en montre.
    page.locator(".home-desk ul.ws-deadline-rows").evaluate(MANY_ROWS)
    seen = {}
    for height in (1600, 760):  # la page est ouverte à 760 : chaque taille recompte la colonne
        page.set_viewport_size({"width": 1440, "height": height})
        found = page.evaluate(RIGHT_COLUMN)
        assert found["side"] == pytest.approx(found["planning"], abs=1), (height, found)
        for shown, total, words in found["lists"]:
            left = total - shown
            assert left >= 0, found
            if words:
                assert words == f"et {left} autre{'s' if left > 1 else ''}", found
            else:
                assert left == 0 or height == 760, found
        seen[height] = sum(shown for shown, _, _ in found["lists"])
    assert seen[1600] > seen[760] >= 5, seen


# Échéances vues dont le texte sort de sa rangée, et combien se voient.
TOO_LOW = """(list) => {
  const seen = [...list.children].filter((row) => getComputedStyle(row).display !== 'none');
  const low = seen.filter((row) => {
    const text = document.createRange();
    text.selectNodeContents(row);
    return text.getBoundingClientRect().bottom > row.getBoundingClientRect().bottom + 1;
  });
  return [low.length, seen.length];
}"""


@pytest.mark.parametrize("width", [1024, 1280, 1366, 1440, 1920])
def test_a_long_worksite_name_never_covers_the_next_deadline(page: Page, width: int):
    """D-910 : sur deux ou trois lignes, chaque échéance garde sa hauteur ; il s'en montre moins."""
    page.set_viewport_size({"width": width, "height": 900})
    _login(page, "bureau.demo")
    token = _token()
    _create(page, token, f"Résidence {token} – rénovation des salles de bains et des colonnes")
    for days in range(4):
        _add_step(page, f"Pose des appareils {days}", _day(), _day() + timedelta(days=days))
    page.goto(f"{BASE_URL}/")
    page.evaluate(WITHOUT_REMINDER)
    deadlines = page.locator(".home-desk ul.ws-deadline-rows")
    deadlines.evaluate(MANY_ROWS)
    page.set_viewport_size({"width": width, "height": 901})  # la colonne se recompte
    low, seen = deadlines.evaluate(TOO_LOW)
    assert seen and not low, (low, seen)
    found = page.evaluate(RIGHT_COLUMN)
    assert found["side"] == pytest.approx(found["planning"], abs=1), found


@pytest.mark.browser_context_args(viewport=DESK_720)
@pytest.mark.parametrize(
    ("path", "lane"),
    [
        ("/", planning_module.DASHBOARD_LANE_PX),
        ("/planning/", planning_module.WEEK_LANE_PX),
    ],
)
def test_the_planning_counts_the_true_width_of_a_label(page: Page, path: str, lane: int):
    """D-452 : la place d'un libellé et la largeur des jours, comptées par le serveur, sont celles
    de l'écran de 1280 px avec la police de l'application. Comptée trop petite, le numéro de la rue
    se perd derrière « … » ; trop grande, la barre s'allonge pour rien."""
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}{path}")
    page.evaluate("document.fonts.ready")
    page.evaluate(REAL_LETTERS)
    sizes = page.evaluate(BAR_SIZES, LABELS)
    assert 0.97 * sizes["lane"] <= lane <= sizes["lane"], sizes
    for label, width in zip(LABELS, sizes["labels"], strict=True):
        counted = planning_module.BAR_CHROME_PX + planning_module.BAR_CHAR_PX * len(label)
        assert counted >= sizes["chrome"] + width, (label, counted, sizes)
    widest = max(width / len(label) for label, width in zip(LABELS, sizes["labels"], strict=True))
    assert 1.15 * widest >= planning_module.BAR_CHAR_PX, (widest, sizes)


@pytest.mark.browser_context_args(viewport=DESK_720)
def test_card_titles_are_whole_on_a_landscape_tablet(page: Page):
    """D-452 et D-730 (P43-1) : de 1024 à 1280 px, aucun titre de carte n'est coupé, même au-delà
    de deux urgentes. Avec les lettres d'un vrai écran, ils tiennent sur une ligne, sauf celui des
    urgentes à côté de son chevron ; plus larges, sur deux au plus. Les vues du planning et
    « Aujourd'hui » passent à la ligne ensemble."""
    _login(page, "direction.demo")
    for letters in (None, REAL_LETTERS):
        page.goto(f"{BASE_URL}/")
        page.evaluate("document.fonts.ready")
        if letters:
            page.evaluate(letters)
        for many in (False, True):
            if many:
                page.evaluate(MANY_URGENT)
            for width in (1024, 1080, 1133, 1180, 1263, 1264, 1280):
                page.set_viewport_size({"width": width, "height": 810})
                titles = page.evaluate(CARD_TITLES)
                where = (width, bool(letters), many, titles)
                assert titles["cut"] == [] and titles["apart"] <= 1, where
                urgent, *others = titles["lines"]
                assert urgent <= 2 and max(others) <= (1 if letters else 2), where


@pytest.mark.browser_context_args(viewport=DESK_720)
def test_a_late_step_stays_green_and_only_an_emergency_is_solid_red(page: Page):
    """B-G2 (D-453) : une étape de chantier en retard n'est pas une urgence. Sa barre garde le vert
    du chantier et prend le trait rouge ; le verre rouge est réservé aux urgences."""
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/planning/")
    colours = page.evaluate(BAR_COLOURS)
    (glass, _), (late_glass, late_rim), (urgent_glass, _) = (
        colours[kind] for kind in ("site", "late", "urgent")
    )
    assert late_glass == glass and glass != urgent_glass, colours
    assert late_rim != colours["site"][1] and "#ff3a46" in late_rim, colours
