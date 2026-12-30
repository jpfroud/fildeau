"""Bons reçus dans un vrai navigateur (spec 009, critères du backlog F3, SC-001).

Même serveur et mêmes comptes fictifs que tests/e2e/test_access.py. Bons, régies et adresses
inventés à chaque passage ; les PDF et photos sont produits par le test, jamais gardés.
"""

import os
import re
import secrets
import string
import time

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.e2e.shell import menu
from tests.intake import samples

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
NUMBER = re.compile(r"/interventions/(\d{4}-\d{4,})/$")
DETAIL = re.compile(r"/bons/\d+/$")
# Onglet « Bons reçus » ouvert, avec son nombre s'il y en a un (spec 009, D-175).
INBOX_TAB = re.compile(r"^Bons reçus( \(\d+\))?$")
# Téléphone et ordinateur (spéc. 026, T016).
SCREENS = [
    pytest.param(
        "390", marks=pytest.mark.browser_context_args(viewport={"width": 390, "height": 844})
    ),
    pytest.param(
        "1280", marks=pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})
    ),
]

# Le nom d'un fichier et la suite de sa phrase s'écrivent l'un sur l'autre.
COVERED_BY_THE_REST = """name => [...name.getClientRects()].some(a =>
  [...name.parentElement.querySelector(".hint").getClientRects()].some(b =>
    a.left < b.right && b.left < a.right && a.top + 2 < b.bottom && b.top + 2 < a.bottom))"""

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


def _accessible(page: Page) -> None:
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


def _inbox(page: Page) -> None:
    """« Bons régie / Demandes » du menu : la liste des bons reçus (spec 009, D-144)."""
    menu(page).get_by_role("link", name="Bons régie / Demandes").click()
    expect(page.get_by_role("heading", name="Bons régie / Demandes", exact=True)).to_be_visible()
    expect(page.locator("nav.section-tabs a[aria-current='page']")).to_have_text(INBOX_TAB)


def _deposit(page: Page, name: str, mime: str, content: bytes) -> None:
    page.locator("main").get_by_role("link", name="Déposer un bon").click()
    expect(page.get_by_role("heading", name="Déposer un bon")).to_be_visible()
    page.locator("input[name=bons]").set_input_files(
        files=[{"name": name, "mimeType": mime, "buffer": content}]
    )
    page.get_by_role("button", name="Déposer", exact=True).click()
    expect(page).to_have_url(DETAIL)
    expect(page.get_by_text("Bon déposé : il est à traiter.")).to_be_visible()


@pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})
def test_pdf_bon_becomes_a_prefilled_request_in_under_a_minute(page: Page):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    reference = f"BT-{secrets.randbelow(10**6):06d}"
    street = f"Rue {token.capitalize()}"
    pdf = samples.text_pdf(
        "Régie Fictive SA",
        "Chemin de la Gérance 1, 1001 Exempleville",
        f"Bon de travail n° {reference}",
        f"Immeuble : {street} 7, 1000 Exempleville",
        "Travaux : fuite sous l'évier de la cuisine.",
    )
    _login(page, "bureau.demo")
    _inbox(page)
    _accessible(page)

    started = time.monotonic()
    _deposit(page, f"bon-{token}.pdf", "application/pdf", pdf)
    proposals = page.locator("dl.details")
    expect(proposals).to_contain_text(reference)
    expect(proposals).to_contain_text(f"{street} 7, 1000 Exempleville")
    assert _no_horizontal_scroll(page)
    _accessible(page)

    page.get_by_role("link", name="Créer l'intervention").click()
    expect(page.get_by_role("heading", name="Créer l'intervention")).to_be_visible()
    expect(page.locator("#id_street")).to_have_value(street)
    expect(page.locator("#id_number")).to_have_value("7")
    expect(page.locator("#id_postal_code")).to_have_value("1000")
    expect(page.locator("#id_work_order_ref")).to_have_value(reference)
    _accessible(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Essai {token}")
    page.locator("#id_requester_kind").select_option("regie")
    page.locator("#id_requester_phone").fill("000 000 00 00")
    page.get_by_label(_label("Étage")).fill("3e")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill("App. 31")
    page.locator("#id_contact_name").fill(f"Camille {token}")
    page.locator("#id_contact_phone").fill("000 111 11 11")
    page.get_by_label(_label("Description de la demande")).fill("Fuite sous l'évier (bon reçu).")
    page.get_by_role("button", name="Enregistrer l'intervention").click()

    expect(page).to_have_url(NUMBER)
    number = NUMBER.search(page.url).group(1)
    expect(
        page.get_by_text(f"Intervention {number} enregistrée, avec le bon en pièce jointe.")
    ).to_be_visible()
    assert time.monotonic() - started < 60  # SC-001 : moins d'une minute
    expect(page.get_by_text(f"bon-{token}.pdf").first).to_be_visible()

    # Le bon traité n'est plus « à traiter » ; il mène à sa demande.
    _inbox(page)
    expect(page.locator("main table").get_by_text(f"bon-{token}.pdf")).to_have_count(0)
    page.get_by_role("link", name=re.compile(r"^Traités")).click()
    row = page.get_by_role("row").filter(has_text=f"bon-{token}.pdf")
    expect(row.get_by_role("link", name=f"Intervention {number}")).to_be_visible()


@pytest.mark.parametrize("screen", SCREENS)
def test_pdf_bon_proposes_the_contact_the_phone_the_floor_and_the_problem(page: Page, screen):
    """Spéc. 026 (US1) : un bon PDF avec texte propose le contact sur place, son téléphone,
    l'étage et le problème, « lu dans le PDF » ; « Créer l'intervention » les reprend."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    tenant = f"Mme Anne {token.capitalize()}"
    problem = f"Fuite sous l'évier de la cuisine ({token})."
    pdf = samples.text_pdf(
        "Régie Fictive SA",
        "Chemin de la Gérance 1, 1001 Exempleville",
        f"Bon de travail n° BT-{secrets.randbelow(10**6):06d}",
        f"Immeuble : Rue {token.capitalize()} 7, 1000 Exempleville",
        f"Locataire : {tenant}, tél. 079 000 00 01",
        "Étage : 3e",
        f"Travaux : {problem}",
    )
    _login(page, "bureau.demo")
    _inbox(page)
    _deposit(page, f"bon-{token}.pdf", "application/pdf", pdf)
    proposals = page.locator("dl.details")
    expect(proposals).to_contain_text(tenant)
    expect(proposals).to_contain_text("079 000 00 01")
    expect(proposals.locator(".hint", has_text="lu dans le PDF")).to_have_count(4)
    assert _no_horizontal_scroll(page)
    _accessible(page)
    # Le bon à droite de sa fiche dès 1280 px, rien sur une lecture réussie (liste t1 n° 13).
    expect(page.get_by_text("Lecture du PDF")).to_have_count(0)
    if screen == "1280":
        expect(page.locator(".document-pane > iframe")).to_be_visible()
        main = page.locator(".document-main").bounding_box()
        pane = page.locator(".document-pane").bounding_box()
        assert pane["x"] >= main["x"] + main["width"], (main, pane)
    else:
        expect(page.locator(".document-pane > iframe")).to_have_count(0)

    page.get_by_role("link", name="Créer l'intervention").click()
    expect(page.get_by_role("heading", name="Créer l'intervention")).to_be_visible()
    expect(page.locator("#id_contact_name")).to_have_value(tenant)
    expect(page.locator("#id_contact_phone")).to_have_value("079 000 00 01")
    expect(page.locator("#id_floor")).to_have_value("3e")
    expect(page.locator("#id_description")).to_have_value(problem)
    expect(page.locator("input[name=contact_role][value=occupant]")).to_be_checked()
    assert _no_horizontal_scroll(page)
    # Le PDF à droite des champs dès 1280 px (N-G8, liste t1 n° 7, D-594) ; rien n'est chargé au
    # téléphone, où « Ouvrir le bon » suffit. Le fichier accepte d'être montré par Fildeau.
    frame = page.locator(".document-pane > iframe")
    if screen == "1280":
        expect(frame).to_be_visible()
        # Sur toute la largeur du cadre, sans barre d'outils (R01-9).
        view = re.compile(r"^/bons/\d+/fichier/#toolbar=0&navpanes=0&view=FitH$")
        expect(frame).to_have_attribute("src", view)
        form, pane = page.locator("form.request-form").bounding_box(), frame.bounding_box()
        assert pane["x"] >= form["x"] + form["width"], (form, pane)
        assert pane["height"] >= 600, pane
        headers = page.request.get(frame.evaluate("(frame) => frame.src")).headers
        assert "frame-ancestors 'self'" in headers["content-security-policy"]
    else:
        expect(frame).to_have_count(0)
        expect(page.locator(".document-pane")).to_be_hidden()


@pytest.mark.parametrize("screen", SCREENS)
def test_a_bon_for_a_new_tenant_keeps_his_name_and_the_directory_follows(page: Page, screen):
    """R09-1 : choisir le logement connu remettait l'ancienne occupante à la place du locataire
    écrit sur le bon, sans un mot ; l'ouvrier appelait quelqu'un qui a déménagé."""
    word = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8)).capitalize()
    former, newcomer = f"Mme Ancienne {word}", f"M. Nouveau {word}"
    name, phone = page.locator("#id_contact_name"), page.locator("#id_contact_phone")
    save = page.get_by_role("button", name="Enregistrer l'intervention")

    def receive(tenant: str, number: str, problem: str) -> None:
        pdf = samples.text_pdf(
            f"Régie {word}",
            "Quai de la Gérance 1, 1001 Exempleville",
            "Tél. gérance 022 000 00 10",
            f"Bon de travail n° BT-{secrets.randbelow(10**6):06d}",
            f"Immeuble : Rue {word} 14, 1000 Exempleville",
            "Étage : 3e",
            "Logement : 31",
            f"Locataire : {tenant}",
            f"Téléphone : {number}",
            "Problème :",
            problem,
        )
        _inbox(page)
        _deposit(page, f"bon-{secrets.token_hex(4)}.pdf", "application/pdf", pdf)
        page.get_by_role("link", name="Créer l'intervention").click()
        expect(name).to_have_value(tenant)
        expect(phone).to_have_value(number)

    _login(page, "bureau.demo")
    receive(former, "078 000 91 01", "Évier bouché.")
    save.click()
    expect(page).to_have_url(NUMBER)

    receive(newcomer, "078 000 91 02", "Robinet de la baignoire à changer.")
    known = page.locator("#suggest-location button", has_text="Logement 31, étage 3")
    expect(known).to_contain_text(former)
    known.click()
    expect(page.locator("#picker-location.chosen")).to_contain_text("Logement 31, étage 3")
    expect(name).to_have_value(newcomer)
    expect(phone).to_have_value("078 000 91 02")
    if screen == "1280":  # repliées au téléphone : le nom du bon joint, sans la suite par-dessus
        assert not page.locator(".file-pair > p.field > strong").evaluate(COVERED_BY_THE_REST)
    save.click()
    expect(page).to_have_url(NUMBER)

    # Le répertoire ne change jamais tout seul : une question, puis un toucher (D-782).
    question = page.get_by_role("region", name="Occupant du logement")
    expect(question).to_contain_text(f"Le répertoire note encore {former}")
    assert _no_horizontal_scroll(page)
    _accessible(page)
    question.get_by_role("button", name=f"{newcomer} y habite maintenant").click()
    expect(question).to_have_count(0)
    page.get_by_role("link", name="Logement 31, étage 3").first.click()
    now = page.get_by_role("listitem").filter(has_text="Occupant actuel")
    expect(now).to_contain_text(newcomer)
    before = page.get_by_role("listitem").filter(has_text=former)
    expect(before).to_be_visible()
    expect(before).not_to_contain_text("Occupant actuel")


# Corbeille d'un bon (D-867) : au moins 44 px au doigt, dans la page, sans toucher la flèche ni les
# mots de sa ligne ; les textes de la ligne gardent leur place.
TRASH = """row => {
  const box = (item) => item.getBoundingClientRect();
  const trash = box(row.querySelector('.row-trash'));
  const go = box(row.querySelector('.row-go'));
  const cut = (a, b) =>
    a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const words = [...row.querySelectorAll('td')].flatMap((cell) => {
    const walk = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
    const found = [];
    while (walk.nextNode()) {
      const node = walk.currentNode;
      if (!node.data.trim() || node.parentElement.closest('.visually-hidden')) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const hit = [...range.getClientRects()].some((part) => cut(part, trash));
      if (hit) found.push(node.data.trim());
    }
    return found;
  });
  return {width: trash.width, height: trash.height, arrow: cut(trash, go), words,
          inside: trash.right <= innerWidth && trash.left >= 0};
}"""


@pytest.mark.parametrize(
    "size",
    [
        pytest.param(
            size,
            id=str(size[0]),
            marks=pytest.mark.browser_context_args(viewport={"width": size[0], "height": size[1]}),
        )
        for size in ((320, 700), (390, 844), (768, 1024), (1024, 768), (1280, 800))
    ],
)
def test_a_bon_added_by_mistake_goes_to_the_trash(page: Page, size):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    name = f"erreur-{token}.pdf"
    _login(page, "bureau.demo")
    _inbox(page)
    _deposit(page, name, "application/pdf", samples.text_pdf(f"Dépôt par erreur {token}"))
    _inbox(page)
    row = page.locator("main tbody tr").filter(has_text=token)
    trash = row.get_by_role("link", name=re.compile(rf"^Supprimer le bon .*{token}"))
    seen = row.evaluate(TRASH)
    assert not seen["arrow"] and not seen["words"] and seen["inside"], seen
    touch = 44 if size[0] < 1280 else 36
    assert seen["width"] >= touch and seen["height"] >= touch, seen
    assert _no_horizontal_scroll(page)

    trash.click()
    expect(page.get_by_role("heading", name="Supprimer ce bon ?")).to_be_visible()
    assert _no_horizontal_scroll(page)
    _accessible(page)
    page.locator("main").get_by_role("link", name="Annuler").click()
    trash.click()
    page.get_by_role("button", name="Supprimer définitivement").click()
    expect(page.get_by_text("est supprimé.")).to_be_visible()
    expect(page.locator("main tbody tr").filter(has_text=token)).to_have_count(0)


@pytest.mark.browser_context_args(viewport={"width": 390, "height": 844})
def test_phone_photo_arrives_without_extraction(page: Page):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    _login(page, "direction.demo")
    _inbox(page)
    assert _no_horizontal_scroll(page)
    _accessible(page)

    _deposit(page, f"photo-{token}.jpg", "image/jpeg", samples.photo())
    expect(page.locator("img.intake-photo")).to_be_visible()
    expect(page.get_by_text("Lecture du PDF")).to_have_count(0)
    assert _no_horizontal_scroll(page)
    _accessible(page)

    # Rien n'est lu dans une photo : elle reste en haut de l'écran pendant la saisie, et se replie
    # (R02-1) ; « Enregistrer » est entier au-dessus du menu dès l'ouverture (R04-11).
    page.get_by_role("link", name="Créer l'intervention").click()
    expect(page.get_by_text("Une photo n'est pas lue : recopiez le bon.")).to_be_visible()
    shown = page.locator(".bon-view img")
    expect(shown).to_be_in_viewport()
    save = page.get_by_role("button", name="Enregistrer l'intervention").bounding_box()
    assert save["y"] + save["height"] <= page.locator(".tabbar").bounding_box()["y"], save
    page.locator("#id_work_order_ref").scroll_into_view_if_needed()
    expect(shown).to_be_in_viewport()
    assert _no_horizontal_scroll(page)
    _accessible(page)
    # Le champ où l'on écrit n'est jamais sous la photo, même quand le clavier déplace la page.
    page.locator("#id_street").focus()
    page.evaluate(
        """() => {
          window.scrollBy(0, document.activeElement.getBoundingClientRect().top - 100);
          window.visualViewport.dispatchEvent(new Event('resize'));
        }"""
    )
    page.wait_for_function(
        """() => document.activeElement.getBoundingClientRect().top
          > document.querySelector('.bon-view').getBoundingClientRect().bottom"""
    )
    page.get_by_text("Voir le bon", exact=True).click()
    expect(shown).to_be_hidden()
    page.go_back()

    page.get_by_role("link", name="Classer sans suite").click()
    page.get_by_label(re.compile("^Motif")).fill("Essai du passage au téléphone")
    page.get_by_role("button", name="Classer sans suite").click()
    expect(page.locator("nav.section-tabs a[aria-current='page']")).to_have_text(INBOX_TAB)
    expect(page.get_by_text(f"« photo-{token}.jpg » classé sans suite.")).to_be_visible()
    expect(page.locator("main table").get_by_text(f"photo-{token}.jpg")).to_have_count(0)
    assert _no_horizontal_scroll(page)


WIDE = "W" + 29 * "m"


@pytest.mark.parametrize(
    "size",
    [
        pytest.param(
            size,
            id=str(size[0]),
            marks=pytest.mark.browser_context_args(viewport={"width": size[0], "height": size[1]}),
        )
        for size in ((320, 700), (440, 956), (1920, 1080))
    ],
)
def test_the_contact_with_the_client_is_noted_and_followed(page: Page, size):
    """« Contact avec le client » (D-870) : cocher propose le jour même, sans script ; la liste le
    dit ; la fiche de l'intervention le montre et mène au bon pour le modifier."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    note = f"{WIDE} {token}"
    _login(page, "bureau.demo")
    _inbox(page)
    _deposit(page, f"contact-{token}.pdf", "application/pdf", samples.text_pdf(f"Bon {token}"))
    card = page.locator("#contact-client")
    day = card.get_by_label("Date du contact sans réponse")
    expect(day).to_be_hidden()
    card.get_by_label("Contact sans réponse le", exact=True).check()
    expect(day).to_be_visible()
    expect(day).to_have_value(re.compile(r"^\d{4}-\d\d-\d\d$"))
    card.get_by_label("Message laissé le", exact=True).check()
    card.get_by_label(re.compile("^Note")).fill(note)
    assert _no_horizontal_scroll(page)
    _accessible(page)
    card.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_text("Contact avec le client enregistré.")).to_be_visible()
    expect(day).to_be_visible()

    _inbox(page)
    row = page.locator("main tbody tr").filter(has_text=token)
    expect(row).to_contain_text(re.compile(r"Sans réponse le\s\d\d\.\d\d"))
    expect(row).to_contain_text(re.compile(r"Message laissé le\s\d\d\.\d\d"))
    assert _no_horizontal_scroll(page)

    row.get_by_role("link", name=re.compile(token)).first.click()
    page.get_by_role("link", name="Rattacher à une intervention").click()
    page.locator('input[name="demande"]').first.check()
    page.get_by_role("button", name=re.compile("^Rattacher")).click()
    expect(page).to_have_url(NUMBER)
    box = page.locator("section.order-box").filter(has_text="Contact avec le client")
    expect(box).to_contain_text(note)
    assert _no_horizontal_scroll(page)
    _accessible(page)
    box.get_by_role("link", name=re.compile("^Modifier")).filter(has_text=token).click()
    expect(page.locator("#contact-client").get_by_label(re.compile("^Note"))).to_have_value(note)
