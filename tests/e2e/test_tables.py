"""Les tableaux, les statistiques et l'import de bout en bout (lot F15, spec 021, T041).

- La Direction ouvre les statistiques, puis importe le répertoire et les chantiers : un fichier
  avec une colonne inconnue, puis une erreur de ligne, corrigée, enfin l'import ; l'aperçu
  revient par HTMX, sans erreur dans la console.
- Le Bureau retrouve le chantier importé dans « Chantiers » (recherche, filtre « En retard »,
  tri, page, export), ouvre « Sans bon reçu », change de mois dans « Heures par mois », ouvre
  « À facturer » et « Entretiens à venir » ; ni les statistiques ni l'import.
- Un technicien n'a pas la rubrique : rien au menu, 403 sur chaque adresse.
- La Direction importe des interventions sans bon (scénario 5, lot L7), au bureau et au
  téléphone : une date à venir et un client absent nommés, puis corrigés ; 8 annoncées pour
  « À facturer » ; 12 closes, l'adresse seule, « Sans bon reçu » sans les facturées puis
  avec « Toutes » ; le même fichier renvoyé est tout déjà présent.
- Le résultat d'un fichier se montre seul (R56-8, R56-9, D-736) : pendant l'attente, une phrase et
  le bouton éteint ; puis l'écran au résultat, son titre sous le clavier, un seul bouton bleu ; un
  autre fichier l'efface.
- Chaque écran passe axe-core au bureau (1280 × 800) et au téléphone (375 px) ; au téléphone,
  le tableau défile dans son cadre, jamais la page ; aucun défilement horizontal à 320 px avec le
  pire cas fixe (« W » puis 29 « m ») dans un nom de chantier, un nom de client et une raison
  d'erreur de l'aperçu.

Même serveur et mêmes comptes fictifs que tests/e2e/test_worksites.py : chaque passage invente
ses propres noms.
"""

import csv
import io
import re
import secrets
import string
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, menu, section_tab
from tests.e2e.test_worksites import (
    BASE_URL,
    NARROW,
    WIDE,
    _accessible,
    _label,
    _login,
    _no_horizontal_scroll,
    _screen_ok,
    _server_configured,  # noqa: F401 - fixture automatique du serveur des tests E2E
)

pytestmark = pytest.mark.e2e

DESK = {"width": 1280, "height": 800}
VIEWPORTS = [
    pytest.param(
        "telephone", marks=pytest.mark.browser_context_args(viewport={"width": 375, "height": 812})
    ),
    pytest.param(
        "tablette", marks=pytest.mark.browser_context_args(viewport={"width": 820, "height": 1180})
    ),
    pytest.param("bureau", marks=pytest.mark.browser_context_args(viewport=DESK)),
]
OFFICE_TABS = ["Chantiers", "Sans bon reçu", "Heures par mois", "À facturer", "Entretiens à venir"]
OFFICE_PATHS = [
    "/tableaux/chantiers/",
    "/tableaux/sans-bon/",
    "/tableaux/heures/",
    "/tableaux/a-facturer/",
    "/tableaux/entretiens/",
]
DIRECTION_PATHS = ["/tableaux/statistiques/", "/tableaux/import/"]
# Haut du texte du numéro (un lien) et de la date d'une rangée : sur la même ligne (G6).
TEXT_TOPS = """row => [row.querySelector('td a'), row.querySelector('td:nth-child(2)')]
  .map((cell) => {
    const range = document.createRange();
    range.selectNodeContents(cell);
    return Math.round(range.getBoundingClientRect().top);
})"""
DIRECTORY = ("Type de client", "Nom du client", "Rue", "Numéro", "NPA", "Localité")
WORKSITES = (
    "Nom du chantier",
    "Type de client",
    "Nom du client",
    "Rue",
    "Numéro",
    "NPA",
    "Localité",
)
INTERVENTIONS = (*DIRECTORY, "Travail", "Date d'intervention", "N° de facture")
DONE = re.compile(r"créée?, 0 déjà présente?\b")
FRAME_SCROLLS = "(() => { const f = document.querySelector('.tbl-frame'); return !!f && "
FRAME_SCROLLS += "['auto', 'scroll'].includes(getComputedStyle(f).overflowX); })()"
# R-16 (vrai Safari d'iPhone) : au téléphone, une carte par ligne, le tableau ne défile plus de
# côté ; chaque valeur porte le titre de sa colonne. Au bureau, il défile dans son cadre (F10).
# Recette R55-7, suite (D-821) : à chaque pas du glissement, les titres des colonnes de chiffres
# coupées au bord droit sans que l'ombre les cache en entier.
CUT_FIGURES = """async () => {
  const frame = document.querySelector('.tbl-frame'), view = document.querySelector('.tbl-view');
  const figures = '.tbl-money, .tbl-profit, .tbl-int, .tbl-minutes, .tbl-days';
  const paint = () => new Promise((done) => requestAnimationFrame(() => setTimeout(done)));
  const bad = [];
  // À un pixel du bout, comme pour la page (frame.js), plus rien n'est caché.
  const end = frame.scrollWidth - frame.clientWidth - 1;
  for (let left = 0; left < end; left += 40) {
    frame.scrollLeft = left;
    await paint(); await paint();
    if (!view.classList.contains('tbl-view--more')) { bad.push(`ombre ${left}`); continue; }
    const edge = frame.getBoundingClientRect().left + frame.clientLeft + frame.clientWidth;
    const shade = edge - parseFloat(getComputedStyle(view, '::after').width);
    for (const head of frame.querySelectorAll('thead th')) {
      const box = head.getBoundingClientRect();
      if (head.matches(figures) && box.left < shade - 2 && box.right > shade + 2) {
        bad.push(`${head.innerText.trim()} ${left}`);
      }
    }
  }
  frame.scrollLeft = 0;
  return bad;
}"""
ROWS_ARE_CARDS = "(() => { const r = document.querySelector('.tbl-cards tbody tr'); return !!r "
ROWS_ARE_CARDS += "&& getComputedStyle(r).display === 'flex' "
ROWS_ARE_CARDS += "&& !!r.querySelector('td[data-label]'); })()"
ON_TOP = "e => { const r = e.getBoundingClientRect(); return e.contains("
ON_TOP += "document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }"
# « Heures par mois », un tableau de chiffres : sa première colonne reste en vue (R-113).
FIRST_COLUMN_FIXED = "(() => { const c = document.querySelector('.tbl tbody td'); return !!c "
FIRST_COLUMN_FIXED += "&& getComputedStyle(c).position === 'sticky'; })()"


def _tab(page: Page, name: str):
    """Onglet de la rubrique ; la page en cours porte aria-current (le titre reste « Tableaux »)."""
    return page.locator("nav.section-tabs").get_by_role("link", name=name, exact=True)


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _csv(*rows) -> bytes:
    out = io.StringIO()
    csv.writer(out, delimiter=";").writerows(rows)
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def _check(page: Page, kind: str, content: bytes) -> None:
    """« Vérifier » : la sorte, le fichier, puis l'aperçu dans sa zone (HTMX)."""
    page.get_by_label(_label("Sorte de fichier")).select_option(kind)
    files = page.get_by_label(_label("Fichier (Excel ou CSV)"))
    files.set_input_files({"name": f"{kind}.csv", "mimeType": "text/csv", "buffer": content})
    with page.expect_response(re.compile(r"/tableaux/import/verifier/$")):
        page.get_by_role("button", name="Vérifier").click()


def _fits(page: Page, back: dict) -> None:
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page), page.url
    page.set_viewport_size(back)


def _import(page: Page, kind: str, content: bytes) -> None:
    _check(page, kind, content)
    expect(page.locator(".tbl-import-errors")).to_have_count(0)
    page.get_by_role("button", name="Importer").click()
    # V13 : après des chantiers, la page dit combien attendent leurs étapes (?importe=chantiers).
    expect(page).to_have_url(re.compile(r"/tableaux/import/(\?importe=chantiers)?$"))
    expect(page.get_by_text(DONE)).to_be_visible()


@pytest.mark.browser_context_args(viewport=DESK)
def test_direction_imports_then_the_office_reads_the_tables(page: Page):
    errors: list[str] = []
    page.on("console", lambda message: message.type == "error" and errors.append(message.text))
    token = _token()
    client, site = f"Exemple {token} {WIDE}", f"Chantier {token} {WIDE}"
    _login(page, "direction.demo")
    section_tab(page, "Tableaux", "Statistiques", heading="Tableaux")
    expect(_tab(page, "Statistiques")).to_have_attribute("aria-current", "page")
    expect(page.locator("figure.tbl-chart svg").first).to_be_visible()
    # Recette R55-10 : les chiffres repliés à toutes les tailles.
    expect(page.locator("table.tbl-figures").first).to_be_hidden()
    page.locator(".tbl-figures-fold > summary").first.click()
    expect(page.locator("table.tbl-figures").first).to_be_visible()
    _tab(page, "Import").click()
    expect(_tab(page, "Import")).to_have_attribute("aria-current", "page")

    _check(
        page,
        "repertoire",
        _csv((*DIRECTORY, WIDE), ("Régie", client, "Rue", "1", "1200", "Genève", "x")),
    )
    # Une colonne que l'import ne reprend pas ne bloque plus : elle est nommée (R56-12).
    expect(page.locator(".tbl-import-left")).to_have_text(f"Colonne non reprise : « {WIDE} ».")
    _fits(page, DESK)
    _check(
        page,
        "repertoire",
        _csv(DIRECTORY, ("Inconnu", client, "Rue des Essais", "7", "1200", "Genève")),
    )
    found = page.locator(".tbl-import-errors")
    expect(found).to_contain_text("Type de client")
    expect(page.get_by_role("button", name="Importer")).to_have_count(0)
    _fits(page, DESK)
    _import(
        page,
        "repertoire",
        _csv(DIRECTORY, ("Régie", client, "Rue des Essais", "7", "1200", "Genève")),
    )
    _import(
        page,
        "chantiers",
        _csv(WORKSITES, (site, "Régie", client, "Rue des Essais", "7", "1200", "Genève")),
    )
    assert errors == []
    logout(page)

    _login(page, "bureau.demo")
    section_tab(page, "Tableaux", "Chantiers", heading="Tableaux")
    assert page.locator("nav.section-tabs").get_by_role("link").all_inner_texts() == OFFICE_TABS
    page.get_by_label(_label("Rechercher")).fill(token)
    page.get_by_label(_label("Rechercher")).press("Enter")  # le choix agit seul (D-399)
    row = page.locator(".tbl tbody tr", has_text=token)
    expect(row).to_contain_text(client)
    assert page.evaluate(FRAME_SCROLLS)  # au bureau, le tableau défile dans son cadre (F10)
    page.set_viewport_size({"width": 375, "height": 812})
    assert page.evaluate(ROWS_ARE_CARDS)  # au téléphone, une carte par ligne (R-16)
    _fits(page, DESK)
    page.get_by_label(_label("En retard")).check()
    expect(page).to_have_url(re.compile("retard=on"))
    expect(page.locator(".tbl tbody tr", has_text=token)).to_have_count(0)
    page.get_by_role("link", name="Effacer les filtres").click()
    page.locator("a.tbl-sort").first.click()
    expect(page).to_have_url(re.compile("tri="))
    expect(page.locator("th[aria-sort]")).to_have_count(1)
    # Le tri mène au tableau (« #… ») : l'adresse sans son ancre, sinon la page ne se recharge pas.
    assert page.goto(f"{page.url.partition('#')[0]}&page=2").status == 200
    with page.expect_download() as download:
        page.get_by_role("link", name="Exporter vers Excel").click()
    assert download.value.suggested_filename.endswith(".xlsx")

    for tab in OFFICE_TABS[1:]:
        _tab(page, tab).click()
        expect(_tab(page, tab)).to_have_attribute("aria-current", "page")
        if tab == "Heures par mois":
            months = page.get_by_label(_label("Mois")).locator("option")
            other = months.nth(1).get_attribute("value")
            page.get_by_label(_label("Mois")).select_option(other)
            expect(page).to_have_url(re.compile(f"mois={other}"))
    for path in DIRECTION_PATHS:
        assert page.goto(f"{BASE_URL}{path}").status == 403, path


def test_a_technician_has_no_tables(page: Page):
    _login(page, "technicien.demo")
    expect(menu(page).get_by_role("link", name="Tableaux")).to_have_count(0)
    for path in [*OFFICE_PATHS, *DIRECTION_PATHS]:
        response = page.goto(f"{BASE_URL}{path}")
        assert response.status == 403, path
        expect(page.locator(".tbl")).to_have_count(0)


def _day(days: int) -> str:
    return (date.today() + timedelta(days=days)).strftime("%d.%m.%Y")


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_direction_imports_interventions_without_an_order(page: Page, screen):
    """Scénario 5 (lot L7, D-472 à D-479) : deux lignes nommées, corrigées, puis 12
    interventions closes, 4 facturées avec leur numéro et 8 dans « Sans bon reçu »."""
    errors: list[str] = []
    page.on("console", lambda message: message.type == "error" and errors.append(message.text))
    token, back = _token(), page.viewport_size
    client, street = f"Régie {token} {WIDE}", f"Rue {token}"
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/tableaux/import/")
    _import(page, "repertoire", _csv(DIRECTORY, ("Régie", client, street, "1", "1200", "Genève")))
    rows = [
        (
            "Régie",
            client,
            street,
            str(1 + n % 3),
            "1200",
            "Genève",
            f"Travail {n} {token}",
            _day(-30 - n),
            f"F-{token}-{n}" if n < 4 else "",
        )
        for n in range(12)
    ]
    wrong = list(rows)
    wrong[2] = (*rows[2][:7], _day(30), rows[2][8])  # ligne 4 : date à venir
    wrong[7] = (rows[7][0], f"Inconnue {token}", *rows[7][2:])  # ligne 9 : client absent
    _check(page, "interventions", _csv(INTERVENTIONS, *wrong))
    # Chaque erreur dit la ligne, la personne et la valeur lue (R56-7).
    found = page.locator(".tbl-import-errors li")
    expect(found).to_have_count(2)
    expect(found.nth(0)).to_contain_text(re.compile(r"^Ligne 4\b"))
    expect(found.nth(0)).to_contain_text(f"Date d'intervention « {_day(30)} » : ")
    expect(found.nth(1)).to_contain_text(re.compile(r"^Ligne 9\b"))
    expect(found.nth(1)).to_contain_text(f"Nom du client « Inconnue {token} » : ")
    expect(page.get_by_role("button", name="Importer")).to_have_count(0)
    _fits(page, back)
    content = _csv(INTERVENTIONS, *rows)
    _check(page, "interventions", content)
    expect(page.locator("#apercu")).to_contain_text(
        "8 interventions sans numéro de facture entreront dans « À facturer »."
    )
    page.get_by_role("button", name="Importer").click()
    expect(page).to_have_url(re.compile(r"/tableaux/import/$"))
    expect(page.get_by_text("12 interventions créées, 0 déjà présente")).to_be_visible()
    _check(page, "interventions", content)
    counts = page.locator(".tbl-import-counts li")
    expect(counts).to_have_text(["0 À créer", "12 Déjà présentes", "0 Erreurs"])
    expect(page.get_by_role("button", name="Importer")).to_have_count(0)  # rien à créer

    page.goto(f"{BASE_URL}/tableaux/sans-bon/?q={token}")
    found = page.locator(".tbl tbody tr", has_text=token)
    expect(found).to_have_count(8)
    expect(found.filter(has_text="À facturer")).to_have_count(8)
    # G10 : l'état dans sa pastille, de la couleur de la fiche (jaune, D-798).
    expect(found.first.locator(".status.status--due")).to_have_text("À facturer")
    expect(found.first).to_contain_text(street)
    expect(page.get_by_text("Lieu non précisé")).to_have_count(0)
    if screen == "bureau":  # un tableau dès 1024 px ; en dessous, des cartes (R-113)
        # G6 : au bureau, le numéro (un lien) est sur la ligne du reste de la rangée.
        tops = found.first.evaluate(TEXT_TOPS)
        assert abs(tops[0] - tops[1]) <= 4, tops
    page.goto(f"{BASE_URL}/tableaux/sans-bon/?q={token}&etat=toutes")
    expect(found).to_have_count(12)
    billed = found.filter(has_text="Facturée")
    expect(billed).to_have_count(4)
    for n in range(4):
        expect(billed.filter(has_text=f"F-{token}-{n}")).to_have_count(1)
    if screen == "telephone":
        assert page.evaluate(ROWS_ARE_CARDS)
        expect(found.first.locator('td[data-label="État"]')).to_have_text("À facturer")
    _fits(page, back)
    assert errors == []


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_result_of_a_file_shows_itself(page: Page, screen):
    """R56-8, R56-9, R56-11 (D-736) : au petit téléphone, « Vérifier » semblait ne rien faire."""
    errors: list[str] = []
    page.on("console", lambda message: message.type == "error" and errors.append(message.text))
    back, name = page.viewport_size, f"Exemple {_token()} {WIDE}"
    kind = page.get_by_label(_label("Sorte de fichier"))
    files = page.get_by_label(_label("Fichier (Excel ou CSV)"))
    verify = page.get_by_role("button", name="Vérifier", exact=True)
    title, zone = page.locator("#apercu-titre"), page.locator("#apercu")
    blue = page.locator("main .cta:visible")
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/tableaux/import/?sorte=repertoire")
    expect(kind).to_have_value("repertoire")

    def choose(postal_code: str) -> None:
        rows = (DIRECTORY, ("Régie", name, "Rue des Essais", "7", postal_code, "Genève"))
        files.set_input_files(
            {"name": "clients.csv", "mimeType": "text/csv", "buffer": _csv(*rows)}
        )

    def shown(text: str) -> None:
        """Le titre du résultat : écrit, sous le clavier et en haut de l'écran."""
        expect(title).to_have_text(text)
        expect(title).to_be_focused()
        expect(title).to_be_in_viewport(ratio=0.95)  # au demi-pixel près

    # Pendant l'attente : une phrase, tout est éteint ; un second toucher n'envoie rien.
    held: list = []
    page.route(re.compile(r"/import/verifier/$"), lambda route: held.append(route))
    choose("12O5")
    verify.click()
    waiting = "Vérification en cours… Jusqu'à une minute pour 5\u202f000 lignes."
    expect(page.locator("[data-sending]")).to_have_text(waiting)
    # À l'écran, et pas sous la barre du bas du téléphone : c'est elle qu'on touche en son milieu.
    assert page.locator("[data-sending]").evaluate(ON_TOP)
    for off in (verify, kind, files):
        expect(off).to_be_disabled()
    held[0].continue_()
    page.unroute(re.compile(r"/import/verifier/$"))
    shown("À corriger : 1 erreur")
    assert len(held) == 1
    expect(zone.locator(".tbl-import-errors li")).to_contain_text("NPA « 12O5 »")
    expect(blue).to_have_count(0)
    expect(page.locator("[data-sending]")).to_be_hidden()
    _accessible(page)
    _fits(page, back)

    # Le même fichier, corrigé : l'ancien résultat s'efface, « Vérifier » revient.
    choose("1205")
    expect(title).to_have_count(0)
    expect(blue).to_have_text(["Vérifier"])
    expect(kind).to_be_enabled()
    verify.click()
    shown("Prêt à importer : 1 ligne")
    expect(blue).to_have_text(["Importer 1 ligne"])
    expect(zone.locator(".tbl-tile--ready")).to_have_text("1 À créer")
    # Le titre des premières lignes s'écrit en largeur, même quand le tableau est en cartes.
    first = zone.locator(".tbl-import-first caption").bounding_box()
    assert first and first["width"] > 200 > first["height"]
    _accessible(page)
    _fits(page, back)

    # Une autre sorte l'efface aussi ; « Vérifier un autre fichier » repart de zéro, même sorte.
    kind.select_option("articles")
    expect(title).to_have_count(0)
    kind.select_option("repertoire")
    verify.click()
    shown("Prêt à importer : 1 ligne")
    page.get_by_role("link", name="Vérifier un autre fichier").click()
    expect(title).to_have_count(0)
    expect(kind).to_have_value("repertoire")
    expect(files).to_have_value("")
    expect(files).to_be_focused()
    expect(files).to_be_in_viewport()
    # Sans fichier : la faute est dans la tuile, l'écran y reste (P43-4).
    verify.click()
    expect(page.get_by_text("Choisissez un fichier.", exact=True)).to_be_visible()
    expect(files).to_be_focused()
    assert errors == []


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_tables_screens_are_accessible_and_fit(page: Page, screen):
    _login(page, "bureau.demo")
    for path in OFFICE_PATHS:
        _screen_ok(page, path, screen)
        # Décision 13 et R-113 : jusqu'à 1023 px, une liste en cartes, les filtres derrière
        # « Filtrer » ; dès 1024 px, le tableau et les filtres ouverts. Les exports sous la liste.
        folded = screen != "bureau"
        expect(page.locator(".filters-fold > summary")).to_be_visible(visible=folded)
        expect(page.locator("form.tbl-filters")).to_be_visible(visible=not folded)
        if not page.locator(".tbl tbody tr").count():
            continue
        if path == "/tableaux/heures/":
            assert not page.locator(".tbl-cards").count(), path
            assert page.evaluate(FIRST_COLUMN_FIXED), path
        elif folded:
            assert page.evaluate(ROWS_ARE_CARDS), path
        else:
            assert page.evaluate(CUT_FIGURES) == [], path
        table = page.locator(".tbl-frame").bounding_box()
        exports = page.locator(".list-exports").bounding_box()
        assert table and exports and exports["y"] >= table["y"] + table["height"], path
    logout(page)
    _login(page, "direction.demo")
    for path in DIRECTION_PATHS:
        _screen_ok(page, path, screen)
        if path == "/tableaux/statistiques/":
            # Quatre tuiles : deux par rangée, ou quatre sur une, jamais trois puis une (820 px).
            tops = page.locator(".tbl-tiles > li").evaluate_all(
                "items => items.map(i => Math.round(i.getBoundingClientRect().top))"
            )
            assert len(tops) == 4 and len(set(tops)) == (1 if screen == "bureau" else 2), tops
