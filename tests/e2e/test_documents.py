"""Rubrique « Documents » et tableau de bord dans un vrai navigateur (lot F8, spec 016 : T022,
T028, T032, T041 et T043).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py : chaque passage invente
sa demande avec un mot tiré au hasard et y range ses fichiers. Le bureau ajoute deux PDF depuis
la fiche de l'immeuble, une vidéo sur l'intervention trouvée en tapant, et se voit refuser « prix »
avec « équipe » ; il retrouve ses fichiers dans la liste (vues, filtres, recherche, pages) et
ouvre une rangée de chaque sorte. Au téléphone, le technicien lit la vidéo depuis la carte
« Documents / Photos ». Le tableau de bord tient sur un écran de 1280 × 720 (D-138). Chaque
écran passe axe ; au téléphone, ses cibles font 44 px (FR-025) et il tient à 320 px. Le pire
cas (un mot de 30 lettres larges) a son propre parcours, à 320 px.
"""

import os
import pathlib
import re
import secrets
import string

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, menu
from tests.e2e.test_planning import (
    BASE_URL,
    DEMO_PASSWORD,
    VIEWPORTS,
    _accessible,
    _label,
    _login,
    _new_request,
    _no_horizontal_scroll,
    _plan,
    _today,
)
from tests.e2e.test_worksites import _add_step, _create, _document, _sideways
from tests.e2e.test_worksites import _today as _day
from tests.files import PDF, image_bytes

pytestmark = pytest.mark.e2e

PHONE = {"width": 390, "height": 844}
NARROW = {"width": 320, "height": 700}
DESKTOP = {"width": 1280, "height": 800}
DESK_720 = {"width": 1280, "height": 720}
# Sur 1280 × 720, la place de la rangée du bas du tableau de bord (D-138) : le planning garde
# 100vh − 30rem (site.css) ; titre et date 84 px, tuiles 67, deux écarts de 16, marge du bas 32,
# en-tête et bords du planning 50 : il reste 215 px, la hauteur des « Interventions du jour »
# à cinq rangées (201 px), comme la maquette s1-13.
BOTTOM_ROW = 215
TECHNICIAN = "Démo Technicien"
# Vidéo de test (research.md R12) : une seconde de VP9 dans un MP4, écrite une fois par
# l'enregistreur du navigateur ; le Chromium des tests ne lit pas le H.264.
VIDEO = pathlib.Path(__file__).parents[1] / "assets" / "une-seconde.mp4"
# Pire cas des mots longs (comme tests/e2e/test_worksites.py) : un seul mot de 30 lettres, sans
# coupure possible, la plus large des majuscules puis la plus large des minuscules.
WIDE = "W" + "m" * 29
# Cibles tactiles (FR-025) : boutons, rangées, onglets, pages, champs et choix (le libellé d'une
# case à cocher la coche) ; un lien pris dans une phrase en est exempté (WCAG 2.5.8, « en ligne »).
TARGETS = (
    "a.button, button, a.doc-row, a.doc-recent-row, a.back, a.media-tile, .tabs a, "
    ".pagination a, .list-search-clear, .doc-filters-clear, label:has(> input[type=radio]), "
    ".field.check label, select, textarea, "
    "input:not([type=hidden]):not([type=radio]):not([type=checkbox])"
)
# « Rattaché à » en tapant (recette du 22.12.2026, R52-2, D-692).
SEARCH = "Intervention, chantier ou immeuble"
TITLE_FOR_ONE = (
    "Un titre se donne à un seul fichier : videz le titre, ou envoyez les fichiers un à un."
)


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(10))


def _pdf(name: str) -> dict:
    return {"name": name, "mimeType": "application/pdf", "buffer": PDF}


def _video(name: str) -> dict:
    return {"name": name, "mimeType": "video/mp4", "buffer": VIDEO.read_bytes()}


def _message(page: Page, text: str) -> None:
    """Message affiché en haut de la page après un envoi."""
    expect(page.locator("ul.messages").get_by_text(text, exact=True)).to_be_visible()


def _beyond(page: Page, scope: str) -> list[str]:
    """Éléments de ``scope`` qui dépassent le bord droit de l'écran, avec leur bord."""
    return page.locator(scope).first.evaluate(
        """(scope) => [scope, ...scope.querySelectorAll("*")]
          .map((element) => [element, element.getBoundingClientRect()])
          .filter(([, box]) => box.width > 0 && box.right > document.documentElement.clientWidth)
          .map(([element, box]) => `${element.tagName} ${Math.round(box.right)} px`)"""
    )


def _small_targets(page: Page, scope: str = "main") -> list[str]:
    """Cibles visibles de moins de 44 × 44 px dans ``scope``, avec leur taille. Un bouton caché à
    l'écran (« Filtrer » des filtres qui agissent au choix, D-399) n'est pas une cible : il ne
    reparaît qu'au clavier. Le changement de page du haut est plus petit avec une souris (D-606) ;
    au doigt, il a ses 44 px comme les autres (D-409), ce que ``_top_pages_by_finger`` mesure."""
    return page.locator(scope).first.evaluate(
        """(scope, selector) => [...scope.querySelectorAll(selector)]
          .filter((element) => element.getClientRects().length)
          .filter((element) => getComputedStyle(element).clipPath !== "inset(50%)")
          .filter((element) => matchMedia("(pointer: coarse)").matches
            || !element.matches(".pagination:has(~ .pagination) a"))
          .map((element) => [element, element.getBoundingClientRect()])
          .filter(([, box]) => box.width < 44 || box.height < 44)
          .map(([element, box]) => {
            const name = (element.innerText || element.name || element.tagName).trim();
            return `${name.slice(0, 40)} ${Math.round(box.width)}×${Math.round(box.height)}`;
          })""",
        TARGETS,
    )


def _top_pages_by_finger(page: Page) -> None:
    """La même page au doigt (D-409) : chaque lien du changement de page du haut a ses 44 px."""
    touch = page.context.browser.new_context(
        storage_state=page.context.storage_state(), has_touch=True, is_mobile=True, viewport=PHONE
    )
    try:
        finger = touch.new_page()
        finger.goto(page.url)
        links = finger.get_by_role("navigation", name="Pages, en haut de la liste").get_by_role(
            "link"
        )
        expect(links.first).to_be_visible()
        sizes = links.evaluate_all(
            "(links) => links.map((link) => link.getBoundingClientRect())"
            ".map((box) => [Math.round(box.width), Math.round(box.height)])"
        )
        assert all(width >= 44 and height >= 44 for width, height in sizes), sizes
    finally:
        touch.close()


def _screen_ok(page: Page, screen: str, scope: str = "main") -> None:
    """Un écran du lot : axe sans violation grave, aucun défilement de côté ; au téléphone, des
    cibles de 44 px dans ``scope`` et aucun défilement de côté à 320 px non plus."""
    assert _no_horizontal_scroll(page), _sideways(page)
    _accessible(page)
    if screen != "telephone":
        return
    small = _small_targets(page, scope)
    assert not small, small
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page), _sideways(page)
    page.set_viewport_size(PHONE)


def _add(page: Page, files: list, *, number="", label="", team=False, prices=False) -> None:
    """« Ajouter un document » depuis la rubrique : l'intervention par son numéro (l'entreprise
    sinon), les fichiers, le libellé et la visibilité."""
    page.goto(f"{BASE_URL}/documents/ajouter/")
    expect(page.get_by_role("heading", name="Ajouter un document")).to_be_visible()
    if number:
        page.get_by_label(SEARCH, exact=True).check()
        page.get_by_label(_label("Numéro, rue ou nom")).fill(number)
    page.get_by_label(_label("Choisir des fichiers")).set_input_files(files=files)
    if label:
        page.get_by_label(_label("Titre (facultatif)")).fill(label)
    if team:
        page.get_by_label("Montré à l'équipe", exact=True).check()
    if prices:
        page.get_by_label(_label("Contient des prix")).check()
    page.get_by_role("button", name="Ajouter", exact=True).click()
    _message(page, f"{len(files)} documents ajoutés." if len(files) > 1 else "Document ajouté.")


def _site_photo(page: Page, sheet: str, step: str, name: str) -> None:
    page.goto(f"{BASE_URL}{sheet}photos/ajouter/")
    page.get_by_label(_label("Étape")).select_option(label=step)
    page.get_by_label(_label("Choisir des photos")).set_input_files(
        files=[{"name": name, "mimeType": "image/png", "buffer": image_bytes()}]
    )
    page.get_by_role("button", name="Envoyer les photos").click()
    expect(page.get_by_text(f"1 photo ajoutée à l'étape « {step} ».")).to_be_visible()


def _open_field(page: Page, number: str) -> None:
    """Au téléphone du technicien, la fiche de son intervention du jour (D-146, D-148)."""
    page.goto(f"{BASE_URL}/")
    today = page.locator("ul.field-list").first
    today.get_by_role("link", name=re.compile(rf"intervention {re.escape(number)}\b")).click()
    heading = re.compile(rf"^Dépannage, intervention {re.escape(number)}$")
    expect(page.get_by_role("heading", name=heading)).to_be_visible()


def _rows(page: Page, text: str):
    return page.locator("a.doc-row").filter(has_text=text)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_office_files_documents_where_they_belong(page: Page, screen: str):
    """T022 : deux PDF depuis la fiche de l'immeuble (déjà choisi), une vidéo sur l'intervention
    trouvée en tapant, et « prix » avec « équipe » refusé sans perdre la saisie."""
    token = _token()
    building = f"Rue {token} 7, 1000 Exempleville"
    _login(page, "bureau.demo")
    number = _new_request(page, token)

    # Depuis l'intervention, la fiche de son immeuble : son bloc « Documents », vide.
    page.locator("main").get_by_role("link", name=building, exact=True).click()
    box = page.locator("section.doc-box")
    expect(box.get_by_role("heading", name="Documents (0)")).to_be_visible()
    expect(box).to_contain_text("Aucun document rangé ici.")
    _screen_ok(page, screen, "section.doc-box")

    # « Ajouter un document » : l'immeuble est déjà choisi, « Bureau seulement » aussi.
    box.get_by_role("link", name="Ajouter un document").click()
    expect(page.get_by_role("heading", name="Ajouter un document")).to_be_visible()
    # Un seul lieu possible : une phrase à la place d'un seul rond coché (C-G13, point 17 de f4).
    expect(page.locator("p.doc-single-place")).to_have_text(f"Rattaché à : Immeuble : {building}")
    expect(page.get_by_label("Bureau seulement", exact=True)).to_be_checked()
    _screen_ok(page, screen)
    page.get_by_label(_label("Choisir des fichiers")).set_input_files(
        files=[_pdf(f"colonnes-{token}.pdf"), _pdf(f"schema-{token}.pdf")]
    )
    page.get_by_role("button", name="Ajouter", exact=True).click()
    _message(page, "2 documents ajoutés.")
    expect(box.get_by_role("heading", name="Documents (2)")).to_be_visible()
    for name in (f"colonnes-{token}.pdf", f"schema-{token}.pdf"):
        expect(box.locator("a.doc-row").filter(has_text=name)).to_contain_text("Bureau seulement")
    _screen_ok(page, screen, "section.doc-box")

    # Une vidéo sur l'intervention, trouvée par sa rue, depuis la rubrique du menu.
    menu(page).get_by_role("link", name="Documents", exact=True).click()
    expect(page.get_by_role("heading", name="Documents", exact=True)).to_be_visible()
    page.locator(".list-bar").get_by_role("link", name="Ajouter un document").click()
    field = page.get_by_label(_label("Numéro, rue ou nom"))
    expect(field).to_be_hidden()
    page.get_by_label(SEARCH, exact=True).check()
    field.press_sequentially(f"7 {token}", delay=20)
    lines = page.locator("#suggest-place .suggestion")
    expect(lines).to_have_count(2)
    expect(lines.first).to_contain_text(building)
    expect(lines.first).to_contain_text("Immeuble")
    _screen_ok(page, screen)
    lines.filter(has_text=number).click()
    chosen = page.locator("#picker-place")
    expect(chosen).to_contain_text(number)
    expect(chosen.get_by_role("button", name="Changer")).to_be_focused()
    page.get_by_label(_label("Choisir des fichiers")).set_input_files(
        files=[_video(f"visite-{token}.mp4")]
    )
    page.get_by_label("Montré à l'équipe", exact=True).check()
    page.get_by_role("button", name="Ajouter", exact=True).click()
    _message(page, "Document ajouté.")
    video = _rows(page, f"visite-{token}.mp4")
    expect(video).to_contain_text(f"Intervention {number}")
    expect(video).to_contain_text("Montré à l'équipe")

    # « Contient des prix » impose « Bureau seulement » tout de suite (C-G11) ; un refus (un
    # titre pour deux fichiers) garde la saisie.
    page.locator(".list-bar").get_by_role("link", name="Ajouter un document").click()
    page.get_by_label(SEARCH, exact=True).check()
    page.get_by_label(_label("Numéro, rue ou nom")).fill(number)
    page.get_by_label(_label("Choisir des fichiers")).set_input_files(
        files=[_pdf(f"devis-{token}.pdf"), _pdf(f"annexe-{token}.pdf")]
    )
    page.get_by_label(_label("Titre (facultatif)")).fill("Un seul titre")
    team = page.get_by_label("Montré à l'équipe", exact=True)
    team.check()
    page.get_by_label(_label("Contient des prix")).check()
    expect(page.get_by_label("Bureau seulement", exact=True)).to_be_checked()
    expect(team).to_be_disabled()
    page.get_by_role("button", name="Ajouter", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text(
        "Rien n'est rangé : corrigez les éléments signalés."
    )
    expect(page.get_by_text(TITLE_FOR_ONE, exact=True)).to_be_visible()
    expect(page.get_by_label(SEARCH, exact=True)).to_be_checked()
    expect(chosen).to_contain_text(number)
    expect(page.get_by_label(_label("Contient des prix"))).to_be_checked()
    expect(page.get_by_label("Bureau seulement", exact=True)).to_be_checked()
    expect(team).to_be_disabled()
    _screen_ok(page, screen)
    page.goto(f"{BASE_URL}/documents/?q={token}")
    expect(page.locator("#doc-count")).to_have_text("3 documents")
    logout(page)


def test_a_half_typed_place_never_loses_the_chosen_files(page: Page):
    """R52-2 : la rue tapée sans toucher la ligne. Un refus du serveur effacerait les fichiers
    choisis ; la page demande donc d'abord où ranger, montre les lignes, et garde les fichiers."""
    page.set_viewport_size(PHONE)
    token = _token()
    _login(page, "bureau.demo")
    _new_request(page, token)
    page.goto(f"{BASE_URL}/documents/ajouter/")
    files = page.get_by_label(_label("Choisir des fichiers"))
    files.set_input_files(files=[_pdf(f"bail-{token}.pdf")])
    page.get_by_label(SEARCH, exact=True).check()
    field = page.get_by_label(_label("Numéro, rue ou nom"))
    field.fill(token)
    page.get_by_role("button", name="Ajouter", exact=True).click()
    expect(page.get_by_text("Touchez la bonne ligne de la liste.")).to_be_visible()
    expect(field).to_have_value(token)
    expect(field).to_be_focused()
    assert files.evaluate("(input) => input.files.length") == 1
    _screen_ok(page, "telephone")
    page.locator("#suggest-place .suggestion").first.click()
    page.get_by_role("button", name="Ajouter", exact=True).click()
    _message(page, "Document ajouté.")
    row = _rows(page, f"bail-{token}.pdf")
    expect(row).to_contain_text(f"Rue {token} 7")
    # Un texte qui ne désigne rien : dit en rouge, les fichiers restent aussi.
    page.goto(f"{BASE_URL}/documents/ajouter/")
    files.set_input_files(files=[_pdf(f"perdu-{token}.pdf")])
    page.get_by_label(SEARCH, exact=True).check()
    field.fill("2099-9999")
    page.get_by_role("button", name="Ajouter", exact=True).click()
    expect(page.locator(".doc-place .errorlist")).to_contain_text("vérifiez ce que vous avez tapé")
    expect(field).to_be_focused()
    assert files.evaluate("(input) => input.files.length") == 1
    page.goto(f"{BASE_URL}/documents/")  # le champ a le clavier : barre d'onglets cachée
    logout(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_list_keeps_its_filters_and_opens_each_kind(page: Page, screen: str, tmp_path):
    """T028 : vues, filtres, recherche et pages sans perdre les filtres ; une rangée de chaque
    sorte (document rangé, pièce jointe, plan et photo de chantier) mène à sa place."""
    token = _token()
    notice = tmp_path / f"notice-{token}.pdf"
    notice.write_bytes(PDF)
    _login(page, "bureau.demo")
    number = _new_request(page, token, ("Autres documents", notice))
    # 26 relevés du même mot : deux pages de 25 (dix fichiers au plus par envoi).
    for first in (1, 11, 21):
        last = min(first + 10, 27)
        _add(page, [_pdf(f"releve-{token}-{rank:02d}.pdf") for rank in range(first, last)])
    _add(page, [_pdf(f"consigne-{token}.pdf")], number=number)
    site = _create(page, token, f"Villa {token}")
    sheet = f"/chantiers/{site}/"
    step = f"Pose {token}"
    _add_step(page, step, _day(), _day())
    _document(page, sheet, token)
    _site_photo(page, sheet, step, f"photo-{token}.png")

    # Chercher dans la liste : 26 relevés, la consigne, la pièce jointe et le plan du chantier.
    menu(page).get_by_role("link", name="Documents", exact=True).click()
    page.get_by_label("Rechercher un document").fill(token)
    page.get_by_label("Rechercher un document").press("Enter")
    expect(page.locator("#doc-count")).to_have_text("29 documents")
    expect(page.locator("a.doc-row")).to_have_count(25)
    # On suit le changement de page du bas ; celui du haut (décision 9, D-606) se lit en page 2,
    # que toutes les tailles d'écran lui donnent.
    bottom = page.get_by_role("navigation", name="Pages", exact=True)
    expect(bottom).to_contain_text("Page 1 sur 2")
    _screen_ok(page, screen)
    bottom.get_by_role("link", name="Suivante →").click()
    expect(page).to_have_url(re.compile(rf"[?&]q={token}\b"))
    expect(page.locator("a.doc-row")).to_have_count(4)
    expect(bottom.get_by_text("Page 2 sur 2")).to_be_visible()
    top = page.get_by_role("navigation", name="Pages, en haut de la liste")
    expect(top).to_contain_text("Page 2 sur 2")
    _screen_ok(page, screen)
    if screen == "telephone":
        _top_pages_by_finger(page)

    # Téléphone (passage final du lot L2) : les trois listes repliées derrière « Filtrer » ; le
    # premier document dans le premier écran. Au bureau, toujours affichées.
    fold = page.locator("details.doc-filters-fold > summary")
    if screen == "telephone":
        expect(page.locator("form.doc-filters")).to_be_hidden()
        assert page.locator("a.doc-row").first.bounding_box()["y"] < page.viewport_size["height"]
        # A-F17 (point 15 de f4) : le lieu en blanc sous le titre, comme au bureau.
        sub = page.locator("a.doc-row .doc-row-sub").first
        assert sub.evaluate("e => getComputedStyle(e).color") == "rgb(255, 255, 255)"
        fold.click()
        # … et les trois listes du pli de même largeur.
        boxes = [
            page.locator(f"#id_{name}").bounding_box()
            for name in ("nature", "rattachement", "periode")
        ]
        assert len({round(box["width"]) for box in boxes}) == 1, boxes
    else:
        expect(fold).to_be_hidden()
    # Le choix agit seul (D-399) et garde la recherche ; passer de page garde les deux.
    page.get_by_label("Nature").select_option(label="Documents")
    expect(fold).to_contain_text("(1)")
    expect(page).to_have_url(re.compile(rf"nature=document&q={token}|q={token}&nature=document"))
    expect(page.locator("#doc-count")).to_have_text("28 documents")
    # Revue GStack du passage final de L2 : les onglets et la recherche gardent ce choix fait sans
    # rechargement (la recherche le perdait).
    expect(page.locator(".doc-views a").nth(1)).to_have_attribute(
        "href", re.compile("nature=document")
    )
    page.get_by_label("Rechercher un document").press("Enter")
    expect(page).to_have_url(re.compile(r"nature=document"))
    expect(page.locator("#doc-count")).to_have_text("28 documents")
    page.get_by_role("navigation", name="Pages", exact=True).get_by_role(
        "link", name="Suivante →"
    ).click()
    expect(page).to_have_url(re.compile(r"page=2"))
    expect(page).to_have_url(re.compile(r"nature=document"))
    expect(page).to_have_url(re.compile(rf"q={token}"))
    expect(page.locator("a.doc-row")).to_have_count(3)
    expect(page.get_by_label("Nature")).to_have_value("document")
    expect(page.get_by_label("Rechercher un document")).to_have_value(token)

    # « Tous les fichiers » : la photo du chantier en plus ; la recherche reste. Au téléphone, la
    # page 2 s'ouvre pli fermé, « Filtrer (1) » dit le choix ; « Tout afficher » est dans le pli.
    if screen == "telephone":
        expect(fold).to_contain_text("(1)")
        fold.click()
    page.get_by_role("link", name="Tout afficher").click()
    page.get_by_label("Rechercher un document").fill(token)
    page.get_by_label("Rechercher un document").press("Enter")
    page.locator(".doc-views").get_by_role("link", name="Tous les fichiers").click()
    expect(page).to_have_url(re.compile(r"vue=tous"))
    expect(page.locator("#doc-count")).to_have_text("30 fichiers")
    _screen_ok(page, screen)

    # Une rangée de chaque sorte ouvre son fichier (R52-5, D-696).
    page.get_by_label("Rechercher un document").fill(f"photo-{token}")
    page.get_by_label("Rechercher un document").press("Enter")
    # Trouvée par le nom de son fichier, titrée par son étape (relecture iOS R-7, D-538).
    _rows(page, f"Photo de l'étape « {step} »").click()
    expect(page).to_have_url(re.compile(r"/documents/photos/\d+/$"))
    expect(page.locator(".doc-image")).to_be_visible()
    for text, place, target in (
        (f"Plan {token}", r"/documents/chantiers/\d+/$", rf"/chantiers/{site}/\?onglet=plans$"),
        (
            f"notice-{token}",
            r"/documents/pieces-jointes/\d+/$",
            rf"/interventions/{number}/#pieces-jointes$",
        ),
        (f"consigne-{token}", r"/documents/\d+/$", None),
    ):
        # Chacune par sa propre recherche : la pièce jointe, la plus ancienne, est en page 2.
        listed = f"{BASE_URL}/documents/?vue=tous&q={text}"
        page.goto(listed)
        _rows(page, text).click()
        expect(page).to_have_url(re.compile(place))
        _screen_ok(page, screen)
        if target is not None:
            # « ‹ » rend la liste avec sa recherche ; « Rattaché à » mène où il est gardé.
            page.locator("a.back").click()
            expect(page).to_have_url(listed.replace(" ", "%20"))
            _rows(page, text).click()
            page.locator(".doc-facts a").click()
            expect(page).to_have_url(re.compile(target))
    expect(page.get_by_role("heading", name=f"consigne-{token}.pdf")).to_be_visible()
    # La fiche en deux cartes (point 1 de f4) : « Rattaché à » est une ligne de ses faits, avec la
    # rue (R52-5).
    target = page.locator("xpath=//dt[normalize-space()='Rattaché à']/following-sibling::dd[1]")
    expect(target.get_by_role("link")).to_have_text(f"Intervention {number}")
    expect(target).to_contain_text("Rue ")
    _screen_ok(page, screen)
    logout(page)


def test_a_video_too_large_is_said_as_soon_as_it_is_chosen(page: Page, tmp_path):
    """Constat R52-1 : une vidéo de plus de 50 Mo est dite dès son choix, « Ajouter » inactif,
    sans rien envoyer ; un fichier qui tient rend le bouton."""
    big = tmp_path / "chantier.mp4"
    with big.open("wb") as file:
        file.seek(51 * 1024 * 1024)
        file.write(b"\0")
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/documents/ajouter/")
    files = page.get_by_label(_label("Choisir des fichiers"))
    total = page.locator("#upload-total")
    add = page.get_by_role("button", name="Ajouter", exact=True)
    files.set_input_files(big)
    # Les mots du serveur : quoi faire, dès le choix (constat R52-3).
    expect(total).to_contain_text(
        "La vidéo « chantier.mp4 » dépasse 50 Mo : raccourcissez-la, ou filmez en qualité plus "
        "basse."
    )
    expect(add).to_be_disabled()
    old = {"name": "ancien.xls", "mimeType": "application/vnd.ms-excel", "buffer": b"fictif"}
    files.set_input_files(files=[old])  # T2c-5
    expect(total).to_contain_text("« ancien.xls » est un ancien classeur Excel (.xls)")
    files.set_input_files(files=[_pdf("plan.pdf")])
    expect(total).not_to_contain_text("dépasse")
    expect(add).to_be_enabled()


def test_the_technician_plays_a_video_on_the_phone(new_context):
    """T032 : au téléphone, la carte « Documents / Photos » montre les documents montrés à
    l'équipe (jamais « bureau seulement » ni « contient des prix ») ; la vidéo se lit (réponse
    206, durée lue, aucune erreur) et se télécharge ; la rubrique du technicien n'ajoute rien."""
    token = _token()
    office = new_context(viewport=DESKTOP).new_page()
    phone = new_context(viewport=PHONE).new_page()
    _login(office, "bureau.demo")
    number = _new_request(office, token)
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())
    _add(office, [_video(f"visite-{token}.mp4")], number=number, team=True)
    _add(office, [_pdf(f"interne-{token}.pdf")], number=number)
    _add(office, [_pdf(f"devis-{token}.pdf")], number=number, prices=True)
    logout(office)

    _login(phone, "technicien.demo")
    _open_field(phone, number)
    card = phone.locator("section.media-card")
    expect(card.get_by_role("heading", name="Documents / Photos (1)")).to_be_visible()
    expect(card.get_by_role("link", name=f"visite-{token}.mp4")).to_be_visible()
    expect(card).not_to_contain_text(f"interne-{token}")
    expect(card).not_to_contain_text(f"devis-{token}")
    _screen_ok(phone, "telephone")

    # La vidéo : lue par morceaux (206), sa durée lue, aucune erreur ; « Télécharger la vidéo ».
    with phone.expect_response(
        lambda response: re.search(r"/documents/\d+/fichier/$", response.url) is not None
    ) as answer:
        card.get_by_role("link", name=f"visite-{token}.mp4").click()
    assert answer.value.status == 206
    assert answer.value.headers["content-type"] == "video/mp4"
    expect(phone.get_by_role("heading", name=f"visite-{token}.mp4")).to_be_visible()
    phone.wait_for_function(
        "() => { const v = document.querySelector('video.doc-video');"
        " return v && (v.readyState >= 1 || v.error); }"
    )
    state = phone.locator("video.doc-video").evaluate(
        "(video) => ({duration: video.duration, error: video.error && video.error.code})"
    )
    assert state["error"] is None and 0.9 <= state["duration"] <= 1.2, state
    download = phone.get_by_role("link", name="Télécharger la vidéo")
    expect(download).to_have_attribute("href", re.compile(r"/documents/\d+/fichier/\?"))
    expect(phone.get_by_role("link", name="Modifier")).to_have_count(0)
    expect(phone.get_by_role("link", name="Retirer")).to_have_count(0)
    _screen_ok(phone, "telephone")

    # Sa rubrique « Documents » : ce qu'on lui montre, sans « Ajouter un document ».
    menu(phone).get_by_role("link", name="Documents", exact=True).click()
    expect(phone.get_by_role("heading", name="Documents", exact=True)).to_be_visible()
    expect(phone.get_by_role("link", name="Ajouter un document")).to_have_count(0)
    phone.get_by_label("Rechercher un document").fill(token)
    phone.get_by_label("Rechercher un document").press("Enter")
    expect(phone.locator("#doc-count")).to_have_text("1 document")
    expect(_rows(phone, f"visite-{token}.mp4")).to_be_visible()
    _screen_ok(phone, "telephone")
    response = phone.goto(f"{BASE_URL}/documents/ajouter/")
    assert response is not None and response.status == 403
    phone.goto(f"{BASE_URL}/")
    logout(phone)


@pytest.mark.browser_context_args(viewport=DESK_720)
def test_the_dashboard_shows_recent_documents_on_one_screen(page: Page):
    """T041 : la troisième tuile et le bloc « Documents récents » (s1-13), l'entrée du menu,
    le champ de l'en-tête et la pastille « à planifier » ; le bloc tient dans la rangée du bas
    de 1280 × 720 (D-138) ; puis 320 px."""
    token = _token()
    _login(page, "bureau.demo")
    _new_request(page, token)  # une demande à planifier de plus : la pastille de « Planning »
    _add(page, [_pdf(f"plan-{token}.pdf")])
    page.goto(f"{BASE_URL}/")
    desk = page.locator(".home-desk")
    expect(desk.locator(".summary .tile .label")).to_have_text(
        ["Interventions du jour", "Chantiers en cours", "Documents récents", "À facturer"]
    )
    block = desk.locator("section.doc-recent")
    expect(block.get_by_role("heading", name="Documents récents")).to_be_visible()
    first = block.locator("a.doc-recent-row").first
    expect(first).to_contain_text(f"plan-{token}.pdf")
    # Le chantier ou la rue (N-F4) : rangé depuis la rubrique sans numéro, il est de l'entreprise.
    expect(first.locator(".doc-recent-place")).to_have_text("Entreprise")
    # Trois lignes à 1280 × 720 ; les deux de plus (décision 30, look-c n° 11) attendent un écran
    # haut, cachées ici.
    assert 1 <= block.locator("a.doc-recent-row:visible").count() <= 3
    nav = menu(page)
    expect(nav.get_by_role("link", name="Documents", exact=True)).to_be_visible()
    expect(nav.locator("#nav-a-planifier")).to_have_text(re.compile(r"^\d+ à planifier$"))
    expect(
        page.get_by_placeholder("Rechercher (intervention, chantier, document…)")
    ).to_be_visible()
    # Le bloc du lot ne grandit pas la rangée du bas (D-138) ; la page entière dépend aussi des
    # blocs des chantiers, mesurés par leur lot.
    height = block.evaluate(
        """(card) => card.lastElementChild.getBoundingClientRect().bottom
          - card.getBoundingClientRect().top + parseFloat(getComputedStyle(card).paddingBottom)"""
    )
    assert height <= BOTTOM_ROW, height
    _accessible(page)

    # La tuile mène à la vue « Documents » des sept derniers jours, au même nombre.
    count = desk.locator("a.docs-tile .count").inner_text()
    desk.locator("a.docs-tile").click()
    expect(page).to_have_url(re.compile(r"/documents/\?periode=7j$"))
    expect(page.locator("#doc-count")).to_have_text(re.compile(rf"^{count} documents?$"))
    page.goto(f"{BASE_URL}/")
    block.get_by_role("link", name=re.compile("^Voir tout")).click()
    expect(page).to_have_url(re.compile(r"/documents/$"))

    page.goto(f"{BASE_URL}/")
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page), _sideways(page)
    _accessible(page)
    logout(page)


def _narrow(
    page: Page, path: str, wide: list, small: list, scope: str = "main", *, whole: bool = True
) -> None:
    """Un écran à 320 px : s'il défile de côté ou si une cible fait moins de 44 px, il est noté
    (tous les écrans sont vus avant l'échec). ``whole=False`` : seule la partie du lot (``scope``)
    est jugée, sur une page d'un autre lot."""
    if path:
        page.goto(f"{BASE_URL}{path}")
    expect(page.locator("main")).to_be_visible()
    if whole and not _no_horizontal_scroll(page):
        wide.append((path or page.url, _sideways(page)))
    elif not whole and (beyond := _beyond(page, scope)):
        wide.append((path or page.url, beyond))
    if found := _small_targets(page, scope):
        small.append((path or page.url, found))


def test_the_rows_are_even_on_a_tablet_and_at_the_desk(page: Page):
    """R52-6, D-698 : « Bureau seulement » et « Prix » côte à côte, dans la même colonne, et des
    rangées de même hauteur ; sur la tablette, les onglets, la recherche et « Ajouter un document »
    tiennent sur une rangée."""
    token = _token()
    _login(page, "bureau.demo")
    _add(page, [_pdf(f"tarif-{token}.pdf")], prices=True)
    _add(page, [_pdf(f"consigne-{token}.pdf")], team=True)
    for width in (820, 1280):
        page.set_viewport_size({"width": width, "height": 1000})
        page.goto(f"{BASE_URL}/documents/?q={token}")
        expect(page.locator("a.doc-row")).to_have_count(2)
        rows = [row.bounding_box() for row in page.locator("a.doc-row").all()]
        flags = [pill.bounding_box() for pill in page.locator("a.doc-row .doc-row-flags").all()]
        assert abs(rows[0]["height"] - rows[1]["height"]) <= 1, (width, rows)
        assert abs(flags[0]["x"] - flags[1]["x"]) <= 1, (width, flags)
        price = page.locator("a.doc-row .doc-price-mark").bounding_box()
        assert abs(price["y"] - flags[1]["y"]) <= 4, (width, price, flags)
        bar = [
            page.locator(selector).bounding_box()
            for selector in (".doc-views", ".doc-list-bar .list-search--bar", ".doc-list-bar > a")
        ]
        middles = [box["y"] + box["height"] / 2 for box in bar]
        assert max(middles) - min(middles) <= 2, (width, bar)
    logout(page)


@pytest.mark.browser_context_args(viewport=NARROW)
def test_long_words_never_scroll_sideways(page: Page, new_context):
    """T043, pire cas : un mot de 30 lettres larges dans la demande, son immeuble, les noms et
    libellés des documents et les lignes de « Rattaché à » ; aucun écran du lot ne défile de
    côté à 320 px et leurs cibles font 44 px, au bureau comme au téléphone du technicien."""
    wide: list = []
    small: list = []
    _login(page, "bureau.demo")
    number = _new_request(page, WIDE)
    _plan(page, number, slot="Matin", check=[TECHNICIAN], day=_today())
    _add(page, [_pdf(f"{WIDE}.pdf")], number=number, label=f"Plan {WIDE}", team=True)
    _add(page, [_video(f"{WIDE}.mp4")], number=number, team=True)
    page.goto(f"{BASE_URL}/documents/?q={WIDE}")
    rows = page.locator("a.doc-row")
    hrefs = [rows.nth(rank).get_attribute("href") for rank in range(rows.count())]
    details = [href for href in hrefs if re.fullmatch(r"/documents/\d+/", href or "")]
    assert len(details) >= 2
    page.goto(f"{BASE_URL}/interventions/{number}/")
    building = page.locator("main").get_by_role("link", name=re.compile(rf"^Rue {WIDE} 7"))
    building_path = building.first.get_attribute("href")
    for path, scope in (
        ("/documents/", "main"),
        (f"/documents/?q={WIDE}", "main"),
        (f"/documents/?vue=tous&q={WIDE}", "main"),
        *((detail, "main") for detail in details[:2]),
        (f"{details[0]}modifier/", "main"),
        (f"{details[0]}retirer/", "main"),
        (f"/documents/ajouter/?intervention={number}", "main"),
        (building_path, "section.doc-box"),
        (f"/recherche/?q={WIDE}", "main"),
        ("/", "main"),
    ):
        _narrow(page, path, wide, small, scope)
    # Fiche de l'intervention au bureau : seule la sous-liste « Documents rangés » est du lot.
    _narrow(page, f"/interventions/{number}/", wide, small, ".filed-documents", whole=False)

    # « Rattaché à » en tapant : ses lignes, puis celle qu'on touche, sans défilement de côté.
    page.goto(f"{BASE_URL}/documents/ajouter/")
    page.get_by_label(SEARCH, exact=True).check()
    page.get_by_label(_label("Numéro, rue ou nom")).fill(WIDE)
    page.get_by_label(_label("Titre (facultatif)")).fill(f"Plan {WIDE}")
    page.get_by_label(_label("Choisir des fichiers")).set_input_files(files=[_pdf(f"{WIDE}.pdf")])
    page.get_by_role("button", name="Ajouter", exact=True).click()
    expect(page.get_by_text("Touchez la bonne ligne de la liste.")).to_be_visible()
    _narrow(page, "", wide, small)
    page.locator("#suggest-place .suggestion").first.click()
    expect(page.locator("#picker-place").get_by_role("button", name="Changer")).to_be_visible()
    _narrow(page, "", wide, small)
    logout(page)

    # Au téléphone du technicien : la carte, la fiche de la vidéo et sa rubrique.
    phone = new_context().new_page()  # 320 px, comme ce test (browser_context_args)
    _login(phone, "technicien.demo")
    _open_field(phone, number)
    expect(phone.locator("section.media-card")).to_contain_text(f"Plan {WIDE}")
    _narrow(phone, "", wide, small, "section.media-card")
    phone.locator("section.media-card").get_by_role("link", name=f"{WIDE}.mp4").click()
    expect(phone.get_by_role("heading", name=f"{WIDE}.mp4")).to_be_visible()
    _narrow(phone, "", wide, small)
    _narrow(phone, f"/documents/?q={WIDE}", wide, small)
    phone.goto(f"{BASE_URL}/")
    logout(phone)
    assert not wide, wide
    assert not small, small
