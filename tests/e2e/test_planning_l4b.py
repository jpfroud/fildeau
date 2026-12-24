"""Planning du lot L4b dans le navigateur, polices de la CI (T040 et T041 de la spécification 002).

- I-21 (FR-029, D-520) : au téléphone (440 et 320 px), la barre d'un rendez-vous du jour écrit
  l'adresse en entier, à la taille du texte, même au pire cas (un mot de 30 lettres larges), et
  aucun numéro n'est coupé ; au bureau, le mois écrit les noms entiers et ses initiales tiennent
  dans leur pastille.
- Rang 15 (D-483) : la tuile « Planning » de la fiche d'un employé ouvre son mois ; la semaine
  garde la personne, une seule ligne ; « Toute l'équipe » revient au planning de l'équipe.
- Rang 13 (D-482) : une absence saisie paraît à la semaine en barre « Congé », sans lien.
- Rang 3 (D-481) : une demi-journée vide de la semaine ouvre « Nouvelle intervention ».
- N-G1 (D-484) : « Envoyer en urgence » dit la journée de chacun sous son nom.
- Relecture sur le vrai iPad, 820 px (D-527) : la semaine en barres de 44 px, le lieu puis l'heure,
  la colonne des noms resserrée (R-111) ; l'accueil du bureau, urgences et interventions du jour
  côte à côte sous les chiffres, « Accès rapide » sans case vide (R-112) ; 16 px sous le mois
  (R-117) ; « Nouvelle intervention » sur la rangée de la date, « Ajouter une absence » à droite
  des onglets (R-118).
- Retouches 1 et 2 de look-c : au téléphone, une ligne de deux boutons sous la date et le planning
  avant 300 px à 390 × 844 ; au bureau, « Nouveau rendez-vous » à droite de la date.

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py (``seed_demo_planning``
remplit le mois en cours). Le rendez-vous au pire cas est écrit dans la base du serveur de test
par sa commande de gestion, comme tests/e2e/test_fleet.py ; l'absence saisie ici est retirée à la
fin.
"""

import os
import re
import secrets
import string
import subprocess  # nosec B404 : commande de gestion du dépôt, arguments fixes
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, REQUIRED, _label, _login

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parents[2]
WORKER = "Alix Arve"  # intervenant fictif de seed_demo_planning
WIDE = "W" + "m" * 29  # pire cas fixe des mots longs, dans les polices de la CI


def _size(width: int, height: int):
    viewport = {"width": width, "height": height}
    return pytest.param(width, marks=pytest.mark.browser_context_args(viewport=viewport))


PHONES = [_size(440, 956), _size(320, 568)]
SCREENS = [_size(390, 844), _size(1280, 800)]
DESK = pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})
IPAD = pytest.mark.browser_context_args(viewport={"width": 820, "height": 1180})

# Un rendez-vous d'aujourd'hui (heure suisse) au pire cas, par les services du dépôt, jamais du SQL.
SETUP = """
import os

from django.utils import timezone

from apps.accounts.models import User
from apps.directory.models import Building, Location, Requester
from apps.interventions import services
from apps.interventions.appointments import Appointment

office = User.objects.get(username="bureau.demo")
worker = User.objects.get(username="technicien.demo")
requester, _ = Requester.objects.get_or_create(name="Régie Planning Fictive", kind="regie")
building, _ = Building.objects.get_or_create(
    street=os.environ["E2E_STREET"], number="12", postal_code="1204", city="Exempleville"
)
location, _ = Location.objects.get_or_create(
    building=building, kind="logement", floor="1", designation="A"
)
item = services.create_intervention(
    actor=office, requester=requester, location=location, subject="Rendez-vous au pire cas",
    description="Rendez-vous fictif du planning du jour.",
)
day = timezone.localdate()
services.plan_intervention(
    item, appointment=Appointment(day, day, "matin", None, None), workers=[worker],
    version=item.version, actor=office,
)
print("JOUR " + item.number)
"""

LINES = """(node) => {
  const range = document.createRange();
  range.selectNodeContents(node);
  return new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size;
}"""

DAY_PROBE = rf"""() => {{
  const lines = {LINES};
  return {{
    bars: [...document.querySelectorAll('ol.appointments .visit-bar')].map((bar) => {{
      const street = bar.querySelector('.bar-street');
      return {{
        text: street.textContent,
        size: parseFloat(getComputedStyle(street).fontSize),
        cut: street.scrollWidth > street.clientWidth + 1 || bar.scrollWidth > bar.clientWidth + 1,
        numberLines: lines(bar.querySelector('.visit-num')),
      }};
    }}),
    // R-32 : l'état et les intervenants d'un rendez-vous sur la même rangée.
    rows: [...document.querySelectorAll('ol.appointments > li')].map((row) => {{
      const state = row.querySelector('.visit-state').getBoundingClientRect();
      const people = row.querySelector('.people').getBoundingClientRect();
      return {{
        state: [Math.round(state.top), Math.round(state.bottom)],
        people: [Math.round(people.top), Math.round(people.bottom)],
      }};
    }}),
    // Les numéros seulement : le « + » d'une personne libre a son propre texte, caché.
    numbers: [...document.querySelectorAll('.availability li a')]
      .filter((link) => /\d{{4}}-\d{{3,}}/.test(link.textContent))
      .map((link) => {{
        const box = link.getBoundingClientRect();
        return {{
          text: link.textContent,
          lines: lines(link),
          height: Math.round(box.height * 10) / 10,
          box: [box.left, box.top, box.right, box.bottom],
        }};
      }}),
  }};
}}"""

# R-37 : le dernier mot d'un titre de semaine (l'année) jamais seul sur sa ligne.
YEAR_PROBE = r"""() => [...document.querySelectorAll('.week-title')].map((title) => {
  const nodes = [];
  const walker = document.createTreeWalker(title, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    if (walker.currentNode.textContent.trim()) nodes.push(walker.currentNode);
  }
  const node = nodes[nodes.length - 1];
  const words = [...node.textContent.matchAll(/\S+/g)];
  const top = (match) => {
    const range = document.createRange();
    range.setStart(node, match.index);
    range.setEnd(node, match.index + match[0].length);
    return Math.round(range.getBoundingClientRect().top);
  };
  return {
    text: title.innerText,
    words: words.length,
    alone: words.length > 1 && top(words[words.length - 1]) !== top(words[words.length - 2]),
  };
})"""

MONTH_PROBE = """() => [...document.querySelectorAll('table.month .chip')].map((chip) => {
  const initials = chip.querySelector('.chip-initials');
  return {
    text: chip.textContent,
    cut: chip.scrollWidth > chip.clientWidth + 1,
    initialsCut: initials.scrollWidth > initials.clientWidth + 1,
  };
})"""


# R-111 : sur tablette, chaque barre de la semaine fait 44 px ; l'heure, à l'écran, sous le lieu.
WEEK_TABLET_PROBE = r"""() => {
  const box = (el) => el.getBoundingClientRect();
  const bars = [...document.querySelectorAll('table.planning li.bar')].map((bar) => {
    const time = bar.querySelector('.bar-time');
    const place = bar.querySelector('.bar-place');
    const shown = time && getComputedStyle(time).display !== 'none';
    return {
      height: box(bar).height,
      time: shown ? time.textContent.trim() : null,
      below: shown ? box(time).top >= box(place).bottom - 1 : null,
      text: bar.textContent.trim().slice(0, 80),
    };
  });
  return {
    names: box(document.querySelector('table.planning thead th:first-child')).width,
    bars,
    wide: document.documentElement.scrollWidth > window.innerWidth,
  };
}"""

# R-112 : chaque rangée de l'« Accès rapide » va d'un bord à l'autre (aucune case vide).
QUICK_ROWS_PROBE = r"""() => {
  const grid = document.querySelector('.home-phone .quick-grid').getBoundingClientRect();
  const rows = new Map();
  for (const tile of document.querySelectorAll('.home-phone .quick-grid > li')) {
    const box = tile.getBoundingClientRect();
    const key = Math.round(box.top);
    const row = rows.get(key) || {left: Infinity, right: -Infinity, tiles: 0};
    row.left = Math.min(row.left, box.left);
    row.right = Math.max(row.right, box.right);
    row.tiles += 1;
    rows.set(key, row);
  }
  return [...rows.values()].map((row) => ({
    tiles: row.tiles, left: row.left - grid.left, right: grid.right - row.right,
  }));
}"""


def _same_row(first: dict, second: dict) -> bool:
    above = first["y"] < second["y"] + second["height"]
    return above and second["y"] < first["y"] + first["height"]


# R-135 (B-G2) : au téléphone, la semaine se lit jour par jour, la grille est cachée.
WEEK_DAYS_PROBE = r"""() => {
  const box = (el) => el.getBoundingClientRect();
  const wrap = document.querySelector('.planning-card .table-wrap');
  return {
    grid: wrap ? getComputedStyle(wrap).display : null,
    days: [...document.querySelectorAll('.plan-days > details.plan-day')].map((day) => ({
      open: day.open,
      today: day.classList.contains('plan-day--today'),
      title: day.querySelector('.plan-day-title').innerText.trim(),
      summary: box(day.querySelector('summary')).height,
      items: day.open ? [...day.querySelectorAll('a.day-item')].map((item) => ({
        height: box(item).height,
        cut: item.scrollWidth > item.clientWidth + 1,
        href: item.getAttribute('href'),
        text: item.innerText,
      })) : [],
    })),
    wide: document.documentElement.scrollWidth > window.innerWidth,
  };
}"""

# R-134 (B-G14) : « Envoyer l'urgence » se voit sans descendre, au-dessus des onglets du bas ;
# la ligne sous chaque nom (« (absent maintenant) » compris) n'est jamais coupée.
URGENT_SEND_PROBE = r"""() => {
  const send = document.querySelector('.urg-form .urg-send').getBoundingClientRect();
  const tabbar = document.querySelector('.tabbar');
  const shown = tabbar && tabbar.checkVisibility({visibilityProperty: true});
  return {
    top: send.top,
    bottom: send.bottom,
    limit: shown ? tabbar.getBoundingClientRect().top : window.innerHeight,
    cut: [...document.querySelectorAll('.urg-person .person-role')]
      .filter((role) => role.scrollWidth > role.clientWidth + 1)
      .map((role) => role.textContent.trim()),
  };
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


@pytest.fixture(scope="module")
def worst_case() -> dict:
    """Rue et numéro d'un rendez-vous d'aujourd'hui au pire cas, une seule fois pour le fichier."""
    # Préparée avant la garde de chaque test (portée du module) : même règle, un échec en CI.
    if not (BASE_URL and DEMO_PASSWORD):
        message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
        if REQUIRED:
            pytest.fail(message)
        pytest.skip(message)
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    street = f"Rue {WIDE} {token}"
    done = subprocess.run(  # noqa: S603  # nosec B603 : interpréteur et arguments fixes
        [sys.executable, str(ROOT / "manage.py"), "shell", "-c", SETUP],
        cwd=ROOT,
        env={**os.environ, "E2E_STREET": street},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-1000:] + done.stderr[-3000:]
    found = [line for line in done.stdout.splitlines() if line.startswith("JOUR ")]
    assert found, done.stdout[-1000:]
    return {"street": street, "number": found[0].removeprefix("JOUR ")}


def _today():
    return datetime.now(ZoneInfo("Europe/Zurich")).date()


@pytest.mark.parametrize("width", PHONES)
def test_the_day_bars_write_the_whole_address_at_text_size(
    page: Page, width: int, worst_case: dict
):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/planning/jour/")
    found = page.evaluate(DAY_PROBE)
    streets = [bar["text"] for bar in found["bars"]]
    assert any(worst_case["street"] in text for text in streets), streets[:5]
    for bar in found["bars"]:
        assert bar["size"] >= 16, f"adresse trop petite à {width} px : {bar}"
        assert not bar["cut"], f"adresse coupée à {width} px : {bar}"
        assert bar["numberLines"] == 1, f"numéro sur deux lignes à {width} px : {bar}"
    split = [link for link in found["numbers"] if link["lines"] != 1]
    assert not split, f"numéro coupé dans « Qui est disponible » à {width} px : {split[:3]}"
    # Au téléphone, chaque numéro se touche du doigt : 44 px de haut, sans chevaucher un autre.
    assert found["numbers"], "aucun numéro dans « Qui est disponible »"
    small = [link for link in found["numbers"] if link["height"] < 44]
    assert not small, f"numéro de moins de 44 px de haut à {width} px : {small[:3]}"
    boxes = [link["box"] for link in found["numbers"]]
    overlaps = [
        (one, other)
        for index, one in enumerate(boxes)
        for other in boxes[index + 1 :]
        if one[0] < other[2] - 0.5
        and other[0] < one[2] - 0.5
        and one[1] < other[3] - 0.5
        and other[1] < one[3] - 0.5
    ]
    assert not overlaps, f"numéros qui se chevauchent à {width} px : {overlaps[:2]}"
    assert found["rows"], "aucun rendez-vous dans le jour fictif"
    # Sur la même rangée : leurs hauteurs se recouvrent (la rangée les centre) ; jusqu'à 360 px,
    # l'un sous l'autre, dans cet ordre.
    apart = [
        row
        for row in found["rows"]
        if (
            row["people"][0] < row["state"][1]
            if width <= 360
            else not (row["state"][0] < row["people"][1] and row["people"][0] < row["state"][1])
        )
    ]
    assert not apart, f"état et intervenants mal rangés à {width} px : {apart[:3]}"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


@pytest.mark.parametrize("width", PHONES)
def test_the_month_counts_people_on_the_phone(page: Page, width: int):
    # R-13 (D-521) : un chiffre plein (personnes prises) et un en pointillé (absents) au lieu de
    # quatre repères et « +N » ; les noms sont sur la page du jour.
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/planning/mois/")
    expect(page.locator("table.month .count-taken").first).to_be_visible()
    expect(page.locator("table.month .chips--counted").first).to_be_hidden()
    expect(page.locator(".legend-counts")).to_be_visible()
    # Les noms avec leur couleur : elle lit les points sous le nombre (recette R24-3, D-832).
    expect(page.locator(".legend ul")).to_be_visible()
    expect(page.locator("table.month .day-dot").first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


@pytest.mark.parametrize("width", PHONES)
def test_the_year_of_a_week_title_is_never_alone(page: Page, width: int):
    _login(page, "bureau.demo")
    monday = _today() - timedelta(days=_today().weekday())
    for path in (f"/planning/?semaine={monday.isoformat()}", "/heures/"):
        page.goto(f"{BASE_URL}{path}")
        titles = page.evaluate(YEAR_PROBE)
        assert titles, f"aucun titre de semaine sur {path}"
        for title in titles:
            assert title["words"] > 1, f"titre inattendu sur {path} : {title}"
            assert not title["alone"], f"année seule sur sa ligne à {width} px, {path} : {title}"
        # « Semaine du » reste lu par les lecteurs d'écran ; au téléphone, il s'efface (1 px).
        box = page.locator(".week-title-lead").first.bounding_box()
        assert box and box["width"] <= 1, f"« Semaine du » encore écrit sur {path} : {box}"


@DESK
def test_the_month_writes_whole_names_and_whole_initials(page: Page):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/planning/mois/")
    chips = page.evaluate(MONTH_PROBE)
    assert chips, "aucun repère dans le mois fictif"
    cut = [chip["text"] for chip in chips if chip["cut"] or chip["initialsCut"]]
    assert not cut, f"repère coupé dans le mois : {cut[:5]}"
    short = [chip["text"] for chip in chips if re.search(r"\s\w\.$", chip["text"].strip())]
    assert not short, f"nom réduit à une initiale (« M. ») : {short[:5]}"
    expect(page.locator("table.month .chip-name", has_text=WORKER).first).to_be_visible()
    # Au bureau, les repères restent ; les chiffres du téléphone ne se montrent pas (D-521).
    expect(page.locator("table.month .day-count").first).to_be_hidden()


MONTH_CELLS_PROBE = """() => [...document.querySelectorAll('table.month .chips')].map(cell => {
  const chips = [...cell.querySelectorAll('.chip')];
  const shown = chips.filter(chip => getComputedStyle(chip).display !== 'none').length;
  const eight = cell.querySelector('.more--eight');
  const total = chips.length + (eight ? parseInt(eight.textContent.trim().slice(1), 10) : 0);
  const more = [...cell.querySelectorAll('.more')]
    .filter(item => getComputedStyle(item).display !== 'none')
    .map(item => item.textContent.trim());
  return [shown, total, more];
})"""


@pytest.mark.parametrize(("width", "room"), [(820, 8), (1280, 4)])
def test_the_month_shows_more_markers_where_the_cell_has_room(page: Page, width: int, room: int):
    """TAB-F12 (look-c n° 10) : jusqu'à huit repères à la tablette (initiales), quatre au bureau
    (un nom par ligne), puis « +N » pour les autres."""
    page.set_viewport_size({"width": width, "height": 1000})
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/planning/mois/")
    cells = page.evaluate(MONTH_CELLS_PROBE)
    assert cells, "aucun repère dans le mois fictif"
    for shown, total, more in cells:
        assert shown == min(total, room), (shown, total, more)
        assert more == ([f"+{total - room}"] if total > room else []), (shown, total, more)


@pytest.mark.parametrize("width", SCREENS)
def test_the_employee_tile_opens_their_own_planning(page: Page, width: int):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/employes/")
    page.locator("main a.person", has_text=WORKER).first.click()
    page.get_by_role("navigation", name=re.compile("^Pages")).get_by_role(
        "link", name="Planning"
    ).click()
    person = page.locator("p.planning-person")
    expect(person).to_contain_text(f"Planning de {WORKER}")
    assert "personne=" in page.url
    page.get_by_role("navigation", name="Vues du planning").get_by_role(
        "link", name="Semaine"
    ).click()
    expect(person).to_contain_text(WORKER)
    rows = page.locator("table.planning tbody th[scope='row']")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text(WORKER)
    team = person.get_by_role("link", name="Toute l'équipe")
    box = team.bounding_box()
    assert box and box["height"] >= 43.95, f"« Toute l'équipe » sous 44 px : {box}"
    team.click()
    expect(person).to_have_count(0)
    assert "personne=" not in page.url
    assert page.locator("table.planning tbody th[scope='row']").count() > 1


@DESK
def test_an_absence_shows_in_the_week_as_a_leave_without_link(page: Page):
    _login(page, "bureau.demo")
    # Un mercredi dans trois semaines : rien d'autre que cette absence ne change.
    day = _today() + timedelta(weeks=3)
    day += timedelta(days=(2 - day.weekday()) % 7)
    page.goto(f"{BASE_URL}/planning/absences/?jour={day.isoformat()}")
    page.get_by_label(_label("Intervenant")).select_option(label=WORKER)
    # Motifs en mots courts depuis la réunion des lots ; l'aide dit qu'un congé n'est pas déduit.
    page.get_by_label("Congé", exact=True).check()
    page.get_by_role("button", name="Enregistrer l'absence").click()
    expect(page.get_by_text("Absence enregistrée.")).to_be_visible()
    try:
        # R-33 : au bureau, la liste des absences garde une colonne ; seul le jour a les quatre.
        # Ses lignes sont celles du lot L6 (E-G6, D-429), une sous l'autre.
        page.goto(f"{BASE_URL}/planning/absences/")
        tracks = page.locator("ul.emp-lines > li.emp-line").evaluate_all(
            "(items) => new Set(items.map((li) => Math.round(li.offsetLeft))).size"
        )
        assert tracks == 1, f"liste des absences en {tracks} colonnes"
        page.goto(f"{BASE_URL}/planning/?semaine={day.isoformat()}")
        row = page.locator("table.planning tbody tr", has=page.locator("th", has_text=WORKER))
        away = row.locator("li.away-bar")
        expect(away).to_have_count(1)
        expect(away).to_contain_text("Congé")
        expect(away.locator("a")).to_have_count(0)
        # Rang 3 : une demi-journée vide de la même ligne ouvre « Nouvelle intervention ».
        href = row.locator("ol.slots a").first.get_attribute("href")
        assert href and "jour=" in href and "personne=" in href, href
        page.goto(BASE_URL + href)
        expect(page.get_by_role("heading", name="Nouvelle intervention")).to_be_visible()
    finally:
        page.goto(f"{BASE_URL}/planning/absences/")
        page.locator("summary", has_text=f"l'absence d'{WORKER}").first.click()
        page.get_by_role("button", name=re.compile(rf"^Retirer l'absence d'{WORKER}")).first.click()
        expect(page.get_by_text("Absence retirée.")).to_be_visible()


@pytest.mark.browser_context_args(viewport={"width": 440, "height": 956})
def test_sending_an_urgency_tells_each_persons_day(page: Page, worst_case: dict):
    _login(page, "bureau.demo")
    # Une intervention planifiée peut encore être envoyée à quelqu'un d'autre (DESIGNATED_STATUSES).
    page.goto(f"{BASE_URL}/urgences/{worst_case['number']}/envoyer/")
    rows = page.locator(".urg-person")
    assert rows.count() >= 2
    for index in range(rows.count()):
        text = rows.nth(index).inner_text()
        assert rows.nth(index).locator(".urg-day-line").count() >= 1, text
        assert "Disponible" not in text, text
    # Toucher la journée choisit encore la personne : le bouton radio invisible couvre la rangée.
    # La rangée d'abord à l'écran, comme au doigt : sinon le clic tombe sur la barre « Envoyer »
    # collée en bas de l'écran du téléphone, qui envoie le formulaire.
    rows.nth(1).evaluate("(row) => row.scrollIntoView({block: 'center'})")
    day = rows.nth(1).locator(".urg-day").bounding_box()
    assert day
    page.mouse.click(day["x"] + day["width"] / 2, day["y"] + day["height"] / 2)
    expect(rows.nth(1).locator("input[type=radio]")).to_be_checked()
    calls = page.locator(".urg-tel a")
    for index in range(calls.count()):
        box = calls.nth(index).bounding_box()
        assert box and box["height"] >= 43.95, box
        on_top = page.evaluate(
            "([x, y]) => document.elementFromPoint(x, y).closest('a') !== null",
            [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2],
        )
        assert on_top, "le lien d'appel est sous le bouton radio de la rangée"


@IPAD
def test_the_week_on_a_tablet_writes_place_then_time_on_44_px_bars(page: Page, worst_case: dict):
    # R-111 (D-527) : la colonne des noms resserrée, chaque barre à 44 px, le lieu puis l'heure ;
    # le rendez-vous au pire cas (un mot de 30 lettres larges) aussi.
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/planning/")
    probe = page.evaluate(WEEK_TABLET_PROBE)
    assert probe["names"] <= 5.5 * 16 + 0.5, f"colonne des noms de {probe['names']} px"
    assert probe["bars"], "aucune barre dans la semaine fictive"
    tall = [bar for bar in probe["bars"] if abs(bar["height"] - 44) > 0.5]
    assert not tall, f"barre qui n'a pas 44 px : {tall[:3]}"
    timed = [bar for bar in probe["bars"] if bar["time"]]
    assert timed, "aucune barre n'écrit son heure"
    moment = re.compile(r"^(\d\d:\d\d–\d\d:\d\d|matin|après-midi|journée)$")
    odd = [bar for bar in timed if not moment.match(bar["time"]) or not bar["below"]]
    assert not odd, f"heure absente ou à côté du lieu : {odd[:3]}"
    assert not probe["wide"], "la semaine défile de côté"


@IPAD
def test_the_office_home_on_a_tablet_puts_urgent_and_today_side_by_side(
    page: Page, worst_case: dict
):
    # R-112 (D-527) : sous les chiffres, deux colonnes ; « Accès rapide » ensuite, sans case vide ;
    # le rendez-vous au pire cas est parmi les interventions du jour.
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/")
    expect(page.locator(".home-desk")).to_be_hidden()
    urgent = page.locator(".home-urgent")
    today = page.locator(".home-today")
    expect(urgent).to_be_visible()
    expect(today).to_be_visible()
    tiles = page.locator(".home-phone .mini-tiles").bounding_box()
    left, right = urgent.bounding_box(), today.bounding_box()
    assert tiles and left and right
    assert abs(left["y"] - right["y"]) < 1 and left["x"] + left["width"] <= right["x"]
    assert left["y"] >= tiles["y"] + tiles["height"]
    quick = page.locator(".home-phone .quick-grid").bounding_box()
    assert quick and quick["y"] >= max(left["y"] + left["height"], right["y"] + right["height"])
    for row in page.evaluate(QUICK_ROWS_PROBE):
        assert row["left"] < 1 and row["right"] < 1, f"case vide dans « Accès rapide » : {row}"
    # Les lignes de plus du tableau de bord (décision 30, look-c n° 11) restent cachées sur la
    # tablette : seules les cibles qui se voient comptent.
    for target in page.locator(".home-columns a:visible").all():
        box = target.bounding_box()
        assert box and box["height"] >= 43.95, f"cible sous 44 px : {box}"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


@IPAD
def test_the_month_legend_leaves_16_px_under_the_calendar(page: Page):
    # R-117 : la légende ne touche plus le calendrier.
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/planning/mois/")
    table = page.locator("table.month").bounding_box()
    legend = page.locator(".legend").bounding_box()
    assert table and legend
    assert legend["y"] - (table["y"] + table["height"]) >= 15.5


@IPAD
def test_the_add_buttons_share_a_row_on_a_tablet(page: Page):
    # R-118 (D-527) : « Nouvelle intervention » sur la rangée de la date, plus seul sous les
    # onglets ; « Ajouter une absence » à droite des onglets.
    _login(page, "bureau.demo")
    for path in ("/planning/", "/planning/mois/", "/planning/jour/"):
        page.goto(f"{BASE_URL}{path}")
        expect(page.locator(".planning-bar .bar-add")).to_be_hidden()
        add = page.locator(".week-head").get_by_role("link", name="Nouvelle intervention")
        expect(add).to_be_visible()
        nav = page.locator(".week-head .week-nav").first.bounding_box()
        box = add.bounding_box()
        assert nav and box and _same_row(nav, box), f"bouton sous la date sur {path}"
        assert box["height"] >= 43.95
        # Retouche 1 de look-c : « Nouveau rendez-vous » à côté, en mot court, le nom entier lu.
        meet = page.locator(".week-head").get_by_role("link", name="Nouveau rendez-vous")
        expect(meet.locator(".add-short")).to_have_text("Rendez-vous")
        expect(meet.locator(".add-short")).to_be_visible()
        other = meet.bounding_box()
        assert other and _same_row(nav, other), f"rendez-vous sous la date sur {path}"
    page.goto(f"{BASE_URL}/planning/absences/")
    tabs = page.locator(".planning-bar .tabs").bounding_box()
    add = page.locator(".planning-bar").get_by_role("link", name="Ajouter une absence")
    box = add.bounding_box()
    assert tabs and box and _same_row(tabs, box) and box["x"] > tabs["x"] + tabs["width"]
    add.click()
    expect(page.locator("section.add-absence > h2")).to_have_text("Ajouter une absence")


# Retouches 1 et 2 de look-c : les deux gestes sur la rangée de la date. Le message des jours
# fériés pas encore connus (canton vide sur le serveur de test) est retiré avant la mesure : la
# hauteur mesurée est celle du planning d'une entreprise réglée.
VIEWS = ("/planning/", "/planning/mois/", "/planning/jour/")
HEAD_PROBE = r"""() => {
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return {x: r.x, y: r.y, width: r.width, height: r.height};
  };
  const shown = (el) => el && getComputedStyle(el).display !== 'none'
    && el.getBoundingClientRect().height > 0;
  const head = document.querySelector('main .week-head');
  for (const notice of document.querySelectorAll('main .notice')) {
    const above = notice.compareDocumentPosition(head) & Node.DOCUMENT_POSITION_FOLLOWING;
    if (above) notice.style.display = 'none';
  }
  let next = head.nextElementSibling;
  while (next && !shown(next)) next = next.nextElementSibling;
  const bar = [...document.querySelectorAll('main .planning-bar > *')].filter(shown);
  return {
    nav: box(head.querySelector('.week-nav')),
    tabs: box(document.querySelector('main .planning-bar .tabs')),
    bar: bar.map((item) => box(item)),
    toPlan: shown(document.querySelector('main .planning-bar .to-plan')),
    // Le mot écrit sur le bouton : le nom entier, lu, est hors du flux (position absolue).
    buttons: [...head.querySelectorAll('.planning-adds .button')].filter(shown).map((button) => ({
      ...box(button), cut: button.scrollWidth > button.clientWidth + 0.5,
      name: [...button.children].filter((word) => shown(word)
        && getComputedStyle(word).position !== 'absolute').map((word) => word.textContent).join(''),
    })),
    content: next ? next.getBoundingClientRect().top : null,
    wide: document.documentElement.scrollWidth > innerWidth,
  };
}"""


@pytest.mark.parametrize("width", [_size(390, 844), _size(320, 568)])
def test_the_phone_planning_starts_high_with_two_buttons(page: Page, width: int):
    # Sous 1024 px : les onglets, la rangée de la date, puis une ligne de deux boutons de même
    # largeur (« Intervention », « Rendez-vous ») ; « À planifier » s'efface (« Demandes » de la
    # barre du bas) ; le planning commence avant 300 px à 390 × 844. À 320 px, les deux mots ne
    # tiennent pas côte à côte : l'un sous l'autre, jamais coupés.
    _login(page, "bureau.demo")
    for path in VIEWS:
        page.goto(f"{BASE_URL}{path}")
        found = page.evaluate(HEAD_PROBE)
        assert not found["wide"] and not found["toPlan"], (path, found)
        first, second = found["buttons"]
        assert (first["name"], second["name"]) == ("Intervention", "Rendez-vous"), found
        assert abs(first["width"] - second["width"]) <= 1 and not first["cut"], (path, found)
        assert found["tabs"]["y"] + found["tabs"]["height"] <= found["nav"]["y"], found
        assert found["nav"]["y"] + found["nav"]["height"] <= first["y"], (path, found)
        if width >= 390:
            assert _same_row(first, second), (path, found)
            assert found["content"] < 300, (path, found)
        else:
            assert second["y"] >= first["y"] + first["height"], (path, found)
        expect(page.get_by_role("link", name="Nouvelle intervention", exact=True)).to_be_visible()
        expect(page.get_by_role("link", name="Nouveau rendez-vous", exact=True)).to_be_visible()
        expect(page.get_by_role("heading", level=1, name="Planning")).to_have_count(1)


@pytest.mark.parametrize("width", [_size(1024, 768), _size(1280, 800), _size(1440, 900)])
def test_the_desk_puts_the_new_meeting_beside_the_period(page: Page, width: int):
    # De 1024 à 1279 px, « Nouveau rendez-vous » est à droite de la rangée de la date (mot court
    # jusqu'à 1119) ; dès 1280 px, à côté de « Nouvelle intervention », dans la barre des vues qui
    # tient sur une ligne (recette R25-16).
    _login(page, "bureau.demo")
    for path in VIEWS:
        page.goto(f"{BASE_URL}{path}")
        found = page.evaluate(HEAD_PROBE)
        assert not found["wide"] and found["toPlan"], (path, found)
        assert all(_same_row(found["tabs"], item) for item in found["bar"]), (path, found)
        if width >= 1280:
            assert found["buttons"] == [], (path, found)
            meeting = page.locator(".planning-bar .bar-meeting")
            expect(meeting).to_be_visible()
            assert _same_row(found["tabs"], meeting.bounding_box()), (path, found)
            continue
        [meet] = found["buttons"]
        word = "Rendez-vous" if width < 1120 else "Nouveau rendez-vous"
        assert meet["name"] == word and _same_row(found["nav"], meet), found
        assert meet["x"] > found["nav"]["x"] + found["nav"]["width"], (path, found)
        new = page.locator(".planning-bar").get_by_role("link", name="Nouvelle intervention")
        expect(new).to_be_visible()


@pytest.mark.parametrize("width", PHONES)
def test_the_week_reads_day_by_day_on_the_phone(page: Page, width: int, worst_case: dict):
    # R-135 (B-G2) : un titre par jour, « Aujourd'hui » ouvert, les jours passés de la semaine en
    # cours repliés ; le rendez-vous au pire cas (un mot de 30 lettres larges) dans aujourd'hui.
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/planning/")
    probe = page.evaluate(WEEK_DAYS_PROBE)
    assert probe["grid"] == "none", "la grille de la semaine reste au téléphone"
    days = probe["days"]
    [today] = [index for index, day in enumerate(days) if day["today"]]
    assert days[today]["open"] and days[today]["title"].startswith("Aujourd'hui"), days[today]
    assert not any(day["open"] for day in days[:today]), "un jour passé n'est pas replié"
    assert all(day["open"] for day in days[today:]), "un jour à venir est replié"
    low = [day["title"] for day in days if day["summary"] < 43.95]
    assert not low, f"titre de jour sous 44 px à {width} px : {low}"
    items = [item for day in days for item in day["items"]]
    small = [item["text"][:60] for item in items if item["height"] < 43.95 or item["cut"]]
    assert not small, f"rangée sous 44 px ou coupée à {width} px : {small[:3]}"
    mine = [
        item
        for item in days[today]["items"]
        if item["href"] == f"/interventions/{worst_case['number']}/"
    ]
    assert mine and worst_case["street"] in " ".join(mine[0]["text"].split()), mine
    assert not probe["wide"], f"la semaine défile de côté à {width} px"
    # Un jour passé s'ouvre d'un toucher.
    if today:
        page.locator(".plan-days summary").first.click()
        expect(page.locator(".plan-days > details.plan-day").first).to_have_attribute("open", "")


@pytest.mark.parametrize("width", [_size(768, 1024), _size(1280, 800)])
def test_the_tablet_and_the_desk_keep_the_week_grid(page: Page, width: int):
    # R-135 : la liste par jour est celle du téléphone ; dès 768 px, la grille (R-111).
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/planning/")
    expect(page.locator("table.planning")).to_be_visible()
    expect(page.locator(".plan-days")).to_be_hidden()
    expect(page.locator("table.planning thead")).to_be_visible()


@pytest.mark.parametrize("width", PHONES)
def test_the_urgency_button_shows_without_scrolling(page: Page, width: int, worst_case: dict):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/urgences/{worst_case['number']}/envoyer/")
    probe = page.evaluate(URGENT_SEND_PROBE)
    assert probe["top"] >= 0 and probe["bottom"] <= probe["limit"] + 0.5, probe
    rows = page.locator(".urg-person")
    assert rows.count() >= 2
    # Le bouton radio, invisible, couvre la rangée : le toucher choisit la personne.
    last = rows.nth(rows.count() - 1).locator("input[type=radio]")
    last.click()
    expect(last).to_be_checked()
    probe = page.evaluate(URGENT_SEND_PROBE)
    assert probe["top"] >= 0 and probe["bottom"] <= probe["limit"] + 0.5, probe
    assert not probe["cut"], f"ligne coupée sous un nom à {width} px : {probe['cut'][:3]}"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
