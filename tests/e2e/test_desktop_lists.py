"""Bureau et tablette : listes et planning (passe bureau, D-361 et D-362).

Une rue très longue ne cache plus la fin des listes (D-361).

Pire cas fixe saisi par l'interface : une demande sur une rue de plus de soixante lettres, et un
bon reçu (photo) à rattacher. De la tablette en portrait (820 × 1180) au portable courant
(1366 × 768) : dans « À planifier » et « Rattacher à une intervention », la page ne
défile pas de côté et la dernière colonne de chaque rangée (bouton « Planifier », état, chevron)
reste dans le cadre du tableau, sans le faire défiler. « Suivi » et « À facturer » (sept et huit
colonnes) tiennent aussi, quelles que soient leurs rangées du moment ; de 1152 à 1279 px, la
barre d'« À planifier » (quatre onglets, recherche, bouton) ne fait plus défiler la page, ni les
sept onglets de « Tableaux » à 1024 px. Sous la rue, le logement et l'étage se lisent en entier.

Planning (D-362) : une barre étroite écrit la rue sans « Rue du » ; sous 90 px, plus d'icône,
sauf l'alerte d'une urgence ; dans le planning du jour, une pastille d'initiales reste entière
quand le nom passe sur deux lignes.

Boîtes lues dans le navigateur, avec les polices de la CI (plus larges que celles du poste).
Même serveur et mêmes comptes fictifs que tests/e2e/test_access.py ; le bon déposé est classé
sans suite à la fin.
"""

import re
import secrets
import string
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import menu, new_request
from tests.e2e.test_field import PHONE, TECHNICIAN, _field_url, _finish
from tests.e2e.test_planning import (
    BASE_URL,
    DEMO_PASSWORD,
    NUMBER,
    REQUIRED,
    _label,
    _login,
    _plan,
    _today,
)
from tests.intake import samples

pytestmark = pytest.mark.e2e

# Tablette en portrait et en paysage, plus petit écran du bureau, portables courants.
SIZES = [(820, 1180), (1024, 768), (1180, 820), (1280, 720), (1366, 768)]
STREET = "Chemin des Grands-Champs-de-la-Vieille-Ferme-du-Haut-Plateau"
ATTACH = re.compile(r"/bons/\d+/rattacher/$")

ROWS = """() => {
  const sideways = document.documentElement.scrollWidth - window.innerWidth;
  const out = {sideways, rows: [], cut: [], short: []};
  const cut = (el) =>
    el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1;
  for (const wrap of document.querySelectorAll('main .table-wrap')) {
    const table = wrap.querySelector(':scope > table.row-table');
    if (!table || !table.tBodies.length) continue;
    const frame = wrap.getBoundingClientRect();
    for (const row of table.tBodies[0].rows) {
      const num = row.querySelector('.iv-num');
      const name = num ? num.textContent.trim() : row.cells[0].innerText.trim().split('\\n')[0];
      out.rows.push(name);
      const last = row.cells[row.cells.length - 1].getBoundingClientRect();
      const over = Math.round(last.right - frame.right);
      if (over > 1) out.cut.push(`${name} (${over} px)`);
      const place = row.querySelector('.row-place .hint');
      if (place && cut(place)) out.short.push(name);
    }
  }
  return out;
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _request(page: Page, token: str, street: str = STREET) -> str:
    """Une demande à planifier sur une rue très longue : renvoie son numéro."""
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Essai {token}")
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"{street}-{token}")
    page.get_by_label(_label("N°")).fill("147bis")
    page.get_by_label(_label("NPA")).fill("1224")
    page.get_by_label(_label("Localité")).fill("Chêne-Bougeries")
    page.get_by_label(_label("Étage")).fill("2")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill("App. 21")
    page.get_by_label(_label("Description de la demande")).fill(f"Robinet {token} qui fuit.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    match = NUMBER.search(page.url)
    assert match is not None
    return match.group(1)


def _bon(page: Page, token: str) -> str:
    """Un bon reçu (photo), puis sa page « Rattacher à une intervention » : renvoie son adresse."""
    menu(page).get_by_role("link", name="Bons régie / Demandes").click()
    current = page.locator("nav.section-tabs a[aria-current='page']")
    expect(current).to_have_text(re.compile(r"^Bons reçus( \(\d+\))?$"))
    page.locator("main").get_by_role("link", name="Déposer un bon").click()
    page.locator("input[name=bons]").set_input_files(
        files=[{"name": f"bon-{token}.jpg", "mimeType": "image/jpeg", "buffer": samples.photo()}]
    )
    page.get_by_role("button", name="Déposer", exact=True).click()
    expect(page.get_by_text("Bon déposé : il est à traiter.")).to_be_visible()
    page.locator("main").get_by_role("link", name="Rattacher à une intervention").click()
    expect(page).to_have_url(ATTACH)
    return page.url


def _check(page: Page, url: str, where: str, expected: str | None) -> None:
    response = page.goto(url)
    status = response.status if response is not None else None
    assert response is not None and response.ok, f"{where} : réponse {status}"
    m = page.evaluate(ROWS)
    note = f"{where} : {m}"
    if expected is not None:
        assert expected in m["rows"], f"rangée {expected} absente — {note}"
        assert expected not in m["short"], f"logement ou étage coupé — {note}"
    assert m["sideways"] <= 0, f"la page défile de côté de {m['sideways']} px — {note}"
    assert not m["cut"], f"fin de rangée hors du cadre du tableau — {note}"


def test_a_long_street_never_hides_the_end_of_the_lists(page: Page):
    """G3 et G4 du relevé : la rue passe à la ligne, le cadre du choix ne dépasse plus la page."""
    token = _token()
    page.set_viewport_size({"width": 1280, "height": 800})
    _login(page, "direction.demo")
    number = _request(page, token)
    attach = _bon(page, token)
    pages = {
        "À planifier": (f"{BASE_URL}/interventions/?q={token}", number),
        "Rattacher à une intervention": (f"{attach}?q={token}", number),
        "Suivi": (f"{BASE_URL}/suivi/?q={token}", number),
        "À facturer": (f"{BASE_URL}/a-facturer/", None),
        "Tableaux": (f"{BASE_URL}/tableaux/heures/", None),
    }
    for width, height in SIZES:
        page.set_viewport_size({"width": width, "height": height})
        for where, (url, expected) in pages.items():
            _check(page, url, f"{where} à {width} × {height}", expected)

    page.goto(attach.removesuffix("rattacher/"))
    page.get_by_role("link", name="Classer sans suite").click()
    page.get_by_label(re.compile("^Motif")).fill("Essai des listes du bureau")
    page.get_by_role("button", name="Classer sans suite").click()
    expect(page.get_by_text(f"« bon-{token}.jpg » classé sans suite.")).to_be_visible()


def test_the_reschedule_button_stays_whole_with_two_names(page: Page, new_context):
    """D-910 : deux intervenants et une longue rue, « Reprogrammer » reste dans son cadre dès
    1024 px ; un mot sans espace dans l'objet ne pousse ni cette liste, ni le « Suivi »."""
    token = _token()
    page.set_viewport_size({"width": 1280, "height": 800})
    _login(page, "direction.demo")
    number = _request(page, token, "Avenue du Professeur-Maximilien-de-Modèle-et-de-l'Exemple")
    _plan(
        page, number, slot="Toute la journée", check=[TECHNICIAN, f"{TECHNICIAN} 2"], day=_today()
    )
    phone = new_context(viewport=PHONE).new_page()
    _login(phone, "technicien.demo")
    phone.goto(_field_url(number, "terminer/"))
    _finish(phone, kind="Pièce manquante", reason="Vanne à commander")
    page.goto(f"{BASE_URL}/interventions/{number}/modifier/")
    page.get_by_label(re.compile("^Objet")).fill("W" + "m" * 39)
    page.get_by_role("button", name=re.compile("^Enregistrer")).first.click()
    expect(page.get_by_text(f"Intervention {number} enregistrée.")).to_be_visible()
    for width in (1024, 1152, 1280, 1366, 1440):
        page.set_viewport_size({"width": width, "height": 800})
        for where in ("a-reprogrammer", "suivi"):
            _check(page, f"{BASE_URL}/{where}/?q={token}", f"{where} à {width}", number)


# Type de voie au début d'un libellé de barre : ce qu'une barre étroite n'écrit plus (G7).
ROAD = re.compile(
    r"^(rue|ruelle|route|chemin|avenue|boulevard|place|quai|ch\.|av\.)\s", re.IGNORECASE
)

BARS = """() => [...document.querySelectorAll('main .bar')].map((bar) => {
  const shown = [];
  const walk = (node) => {
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) { shown.push(child.textContent); continue; }
      if (child.nodeType !== Node.ELEMENT_NODE) continue;
      const style = getComputedStyle(child);
      if (style.display === 'none' || style.clipPath === 'inset(50%)') continue;
      walk(child);
    }
  };
  const place = bar.querySelector('.bar-place');
  if (place) walk(place);
  const link = bar.querySelector('a.bar-link');
  return {
    width: Math.round(bar.getBoundingClientRect().width),
    text: shown.join('').trim(),
    icon: link !== null && getComputedStyle(link, '::before').display !== 'none',
    urgent: bar.matches('.bar--urgent, .ws-bar--late'),
    long: bar.querySelector('.bar-street--long') !== null,
    cut: place !== null && place.scrollWidth > place.clientWidth + 1,
  };
})"""

CHIPS = """() => [...document.querySelectorAll('main .people li')].map((item) => {
  const chip = item.querySelector('.chip');
  return {
    text: item.innerText.trim(),
    cut: chip.scrollWidth > chip.clientWidth + 1,
    wraps: item.getBoundingClientRect().height > 1.6 * chip.getBoundingClientRect().height,
  };
})"""


@pytest.mark.parametrize("size", [(1024, 768), (1280, 800)])
def test_narrow_planning_bars_show_the_street_name(page: Page, size):
    """G7 du relevé (D-362, D-452) : dans la semaine et au tableau de bord, une barre trop courte
    pour la rue entière écrit « Planning Fictif 1 », plus « Rue du Planning Fic… » : sous 9,75 rem,
    ou sous 14 rem si la rue a plus de 20 caractères ; dès 156 px, cette adresse n'est jamais
    coupée. Sous 90 px, plus d'icône, la couleur dit le type, sauf l'alerte d'une urgence."""
    width, height = size
    page.set_viewport_size({"width": width, "height": height})
    _login(page, "direction.demo")
    for where, url in (("semaine", f"{BASE_URL}/planning/"), ("tableau de bord", f"{BASE_URL}/")):
        page.goto(url)
        bars = page.evaluate(BARS)
        narrow = [bar for bar in bars if bar["width"] < (224 if bar["long"] else 156)]
        note = f"{where} à {width} × {height}"
        assert narrow, f"aucune barre étroite — {note}"
        cut = [b for b in bars if b["cut"] and b["width"] >= 156 and "Planning Fictif" in b["text"]]
        assert not cut, f"adresse coupée — {note} : {cut[:3]}"
        empty = [bar["width"] for bar in narrow if not bar["text"]]
        assert not empty, f"barre étroite sans texte visible — {note} : {empty[:5]} px"
        roads = [bar["text"] for bar in narrow if ROAD.match(bar["text"])]
        assert not roads, f"type de voie écrit dans une barre étroite — {note} : {roads[:3]}"
        icons = [b["text"] for b in narrow if b["width"] < 90 and b["icon"] and not b["urgent"]]
        assert not icons, f"icône dans une barre de moins de 90 px — {note} : {icons[:3]}"


@pytest.mark.browser_context_args(viewport={"width": 1024, "height": 768})
def test_day_planning_chips_keep_their_initials(page: Page):
    """F3 du relevé (D-362) : dans le planning du jour à 1024 px, un nom sur deux lignes
    (« Félix Fontaine ») laisse ses initiales entières dans la pastille, jamais « F… »."""
    _login(page, "direction.demo")
    # Jours 1 à 7 du mois du serveur (heure suisse), lu dans le lien « Jour suivant » de la page du
    # jour : le planning fictif remplit ce mois, chaque intervenant au moins un de ces sept jours,
    # et la date du conteneur des essais est en UTC.
    page.goto(f"{BASE_URL}/planning/jour/")
    following = page.get_by_role("link", name="Jour suivant").get_attribute("href")
    first = (date.fromisoformat(following.rsplit("=", 1)[1]) - timedelta(days=1)).replace(day=1)
    wrapped = []
    for offset in range(7):
        day = first + timedelta(days=offset)
        page.goto(f"{BASE_URL}/planning/jour/?jour={day.isoformat()}")
        for item in page.evaluate(CHIPS):
            assert not item["cut"], f"initiales coupées le {day:%d.%m.%Y} : {item['text']}"
            if item["wraps"]:
                wrapped.append(item["text"])
    assert wrapped, "aucun nom sur deux lignes à 1024 px : l'essai ne vérifierait rien"
