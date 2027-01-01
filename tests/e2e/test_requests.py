"""Saisie d'une demande et répertoire dans un vrai navigateur (US2, CA-1, CA-9, FR-051).

Même serveur et mêmes comptes fictifs que tests/e2e/test_access.py. Chaque passage invente
ses propres noms et adresses : les deux formats d'écran partagent la même base.
"""

import os
import re
import secrets
import string
from datetime import date

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests import files
from tests.e2e.shell import logout, menu, new_request, requests_list

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
# « Ajouter un contact » ouvre la page sur sa partie : le navigateur garde cette fin d'adresse.
NUMBER = re.compile(r"/interventions/(\d{4}-\d{4,})/(#contact-sur-place)?$")
TOP = "node => node.getBoundingClientRect().top + window.scrollY"

VIEWPORTS = [
    pytest.param(
        "telephone",
        marks=pytest.mark.browser_context_args(viewport={"width": 390, "height": 844}),
    ),
    pytest.param(
        "bureau",
        marks=pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800}),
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


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core sur l'écran affiché (research.md R11)."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


def _choose(page: Page, box: str, name: str) -> None:
    """Clique sur une proposition affichée pendant la frappe."""
    page.locator(f"#suggest-{box}").get_by_role("button", name=re.compile(re.escape(name))).click()


def _fields_back(page: Page, box: str) -> None:
    """Les champs et les propositions d'un sélecteur sont là, et HTMX les écoute : il s'y branche un
    instant après les avoir posés (20 ms), et une frappe ou un clic plus rapide qu'une personne s'y
    perdait."""
    expect(page.locator(f"#picker-{box}:not(.chosen):not(.htmx-added)")).to_be_visible()


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_phone_request_then_same_place_by_suggestions(page: Page, screen: str):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    requester, street, occupant = f"Régie Essai {token}", f"Rue {token}", f"Camille {token}"

    # Première demande : tout est inconnu, tout se saisit sur un seul écran (CA-1).
    _login(page, "bureau.demo")
    new_request(page)
    create_url = page.url
    _accessible(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(requester)
    expect(page.locator("#suggest-requester")).to_contain_text("il sera ajouté au répertoire")
    page.locator("#id_requester_kind").select_option("regie")
    page.locator("#id_requester_phone").fill("000 000 00 00")
    postal_code = page.get_by_label(_label("NPA"))
    before = postal_code.evaluate(TOP)
    page.get_by_label(_label("Rue")).fill(street)
    page.get_by_label(_label("N°")).fill("5")
    # Adresse inconnue : une phrase à la place de l'aide, et les champs ne descendent pas (R04-9).
    expect(page.locator("#suggest-building")).to_have_text(
        "Adresse inconnue : l'immeuble sera ajouté au répertoire."
    )
    expect(page.locator("#hint-building")).to_be_hidden()
    assert abs(postal_code.evaluate(TOP) - before) <= 1
    postal_code.fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("2e")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill("App. 21")
    page.locator("#id_contact_name").fill(occupant)
    page.locator("#id_contact_phone").fill("000 111 11 11")
    page.get_by_label(_label("Description de la demande")).fill("Fuite d'essai sous l'évier.")
    page.get_by_label("Urgente").check()
    assert page.url == create_url  # aucun autre écran pendant la saisie
    assert _no_horizontal_scroll(page)
    page.get_by_role("button", name="Enregistrer l'intervention").click()

    expect(page).to_have_url(NUMBER)
    first = NUMBER.search(page.url).group(1)
    expect(page.get_by_text(f"Intervention {first} enregistrée.")).to_be_visible()
    expect(page.locator(".badge.urgent")).to_be_visible()
    _accessible(page)

    # Seconde demande au même logement : tout se choisit dans les propositions (US2-2).
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"essai {token[:4]}")
    _choose(page, "requester", requester)
    expect(page.locator("#picker-requester")).to_contain_text(requester)
    # L'étage déjà écrit reste quand l'immeuble est choisi, puis changé (R04-4).
    page.get_by_label(_label("Étage")).fill("2e")
    page.get_by_label(_label("Rue")).fill(f"rue {token[:5]}")
    _choose(page, "building", street)
    expect(page.locator("#picker-building")).to_contain_text(f"{street} 5, 1000 Exempleville")
    expect(page.get_by_label(_label("Étage"))).to_have_value("2e")
    page.locator("#picker-building").get_by_role("button", name=re.compile("^Changer")).click()
    _fields_back(page, "building")
    expect(page.locator("#suggest-location")).to_have_count(0)
    expect(page.get_by_label(_label("Étage"))).to_have_value("2e")
    page.get_by_label(_label("Rue")).fill(f"rue {token[:5]}")
    _choose(page, "building", street)
    _fields_back(page, "location")
    _choose(page, "location", "App. 21, étage 2")
    # Logement choisi : son occupant est proposé comme contact.
    expect(page.locator("#picker-contact")).to_contain_text(occupant)
    page.get_by_label(_label("Description de la demande")).fill("Robinet d'essai qui goutte.")
    assert _no_horizontal_scroll(page)
    _accessible(page)
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    second = NUMBER.search(page.url).group(1)
    assert second != first

    # Historique du logement : les deux demandes, la plus récente d'abord, et l'occupant.
    page.get_by_role("link", name="App. 21, étage 2").click()
    history = page.locator("section.history")
    expect(history).to_contain_text(first)
    expect(history).to_contain_text(second)
    assert history.inner_text().index(second) < history.inner_text().index(first)
    # Son nom seul : « Modifier les dates de … », à côté, le porte aussi (R09-4).
    expect(page.get_by_role("link", name=occupant, exact=True)).to_be_visible()
    # A-F10 (point 16 de f4) : au téléphone, ses deux boutons de la même largeur.
    if screen == "telephone":
        edit = page.get_by_role("link", name="Modifier l'étage ou la désignation")
        occupant_add = page.get_by_role("link", name="Nouvel occupant")
        widths = {round(edit.bounding_box()["width"]), round(occupant_add.bounding_box()["width"])}
        assert len(widths) == 1, widths
    assert _no_horizontal_scroll(page)
    _accessible(page)

    # Liste « Demandes » : la demande urgente porte son badge.
    requests_list(page)
    row = page.get_by_role("row").filter(has_text=first)
    expect(row.locator(".badge.urgent:visible")).to_have_text("Urgent")
    assert _no_horizontal_scroll(page)
    _accessible(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_address_of_a_private_client_is_proposed_above_the_street(page: Page, screen: str):
    """Constat R56-1 (D-731) : l'adresse de la fiche se choisit d'un geste, dans « Nouvelle
    intervention » ; elle remplit les champs, puis prend l'immeuble une fois connu."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    client, street = f"Mme Essai {token}", f"Chemin {token}"

    def choose_client() -> None:
        page.get_by_label(_label("Nom ou raison sociale")).fill(f"essai {token}")
        _choose(page, "requester", client)
        expect(page.locator("#picker-requester")).to_contain_text(client)

    # Un client privé, d'abord sans adresse sur sa fiche : rien n'est proposé.
    _login(page, "bureau.demo")
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(client)
    page.locator("#id_requester_kind").select_option("particulier")
    page.get_by_label(_label("Rue")).fill(f"Rue Ailleurs {token}")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("1er")
    page.get_by_label(_label("Description de la demande")).fill("Robinet d'essai qui goutte.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    new_request(page)
    choose_client()
    own = page.locator("#own-address")
    expect(own).to_be_empty()
    # « Annuler » : rien de cette demande ne revient à la prochaine ouverture (saisie gardée).
    page.locator("main").get_by_role("link", name="Annuler").click()

    # Son adresse écrite sur sa fiche, puis « Nouvelle intervention » depuis elle.
    page.goto(f"{BASE_URL}/repertoire/?q={token}")
    page.locator("main a[href*='/demandeurs/']").filter(has_text=client).click()
    page.locator("main").get_by_role("link", name="Modifier").click()
    page.locator("#id_address").fill(f"{street} 3\n1212 Exempleville")
    page.get_by_role("button", name="Enregistrer").click()
    page.locator("main").get_by_role("link", name="Nouvelle intervention").click()
    address = f"Son adresse : {street} 3, 1212 Exempleville"
    expect(own.get_by_role("button")).to_contain_text(address)
    # Avant les champs qu'elle remplit : on la voit avant de taper.
    first = page.get_by_label(_label("Rue"))
    assert own.bounding_box()["y"] < first.bounding_box()["y"]
    assert _no_horizontal_scroll(page)
    _accessible(page)
    expect(page.get_by_label(_label("Rue"))).to_have_value("")  # jamais remplie d'office
    own.get_by_role("button").click()
    expect(page.get_by_label(_label("Rue"))).to_have_value(street)
    expect(page.get_by_label(_label("N°"))).to_have_value("3")
    expect(page.get_by_label(_label("NPA"))).to_have_value("1212")
    expect(page.get_by_label(_label("Localité"))).to_have_value("Exempleville")
    expect(own).to_be_empty()
    page.get_by_label(_label("Étage")).fill("Rez")
    page.get_by_label(_label("Description de la demande")).fill("Fuite d'essai sous l'évier.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)

    # Annulée plus haut, la demande n'est pas revenue. Quittée sans « Annuler », elle revient avec
    # sa cliente (D-662) : « Effacer », puis la choisir de nouveau. L'immeuble est connu :
    # « Choisir » le prend, avec ses lieux ; « Changer » ramène la ligne.
    new_request(page)
    expect(page.get_by_label(_label("Nom ou raison sociale"))).to_have_value("")
    expect(page.locator(".send-kept")).to_have_count(0)
    choose_client()
    page.goto(f"{BASE_URL}/")
    new_request(page)
    expect(page.locator("#picker-requester")).to_contain_text(client)
    page.locator(".send-kept").get_by_role("button", name="Effacer").click()
    _fields_back(page, "requester")
    choose_client()
    expect(own.get_by_role("button")).to_contain_text(address)
    own.get_by_role("button").click()
    building = page.locator("#picker-building")
    expect(building).to_contain_text(f"{street} 3, 1212 Exempleville")
    expect(page.locator("#suggest-location")).to_contain_text(re.compile("rez", re.IGNORECASE))
    expect(own).to_be_empty()
    building.get_by_role("button", name=re.compile("^Changer")).click()
    expect(own.get_by_role("button")).to_contain_text(address)
    assert _no_horizontal_scroll(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_a_private_person_is_written_once_and_the_worker_can_call_her(page: Page, screen: str):
    """Constats R05-5 et R05-6 (D-735) : « C'est le demandeur » suit ce qui est écrit au-dessus,
    cochée d'avance pour un particulier ; l'ouvrier lit chez qui il va. Sans contact, la fiche le
    dit et mène au bon endroit."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    client, phone = f"Mme Essai {token}", "000 000 60 01"
    _login(page, "bureau.demo")
    new_request(page)
    box = page.get_by_role("checkbox", name=re.compile("^C'est le demandeur"))
    contact = page.locator("#id_contact_name")
    kind = page.locator("#id_requester_kind")
    expect(box).not_to_be_checked()
    expect(box).to_have_accessible_name("C'est le demandeur")
    page.get_by_label(_label("Nom ou raison sociale")).fill(client)
    page.locator("#id_requester_phone").fill(phone)
    expect(box).to_have_accessible_name(f"C'est le demandeur ({client}, {phone})")
    kind.select_option("regie")
    expect(box).not_to_be_checked()
    expect(contact).to_be_visible()
    # Un particulier : cochée d'avance, rien à écrire une seconde fois.
    kind.select_option("particulier")
    expect(box).to_be_checked()
    expect(contact).to_be_hidden()
    # Décochée à la main, elle le reste quand on corrige le téléphone ; puis recochée.
    box.uncheck()
    expect(contact).to_be_visible()
    page.locator("#id_requester_phone").fill("000 000 60 02")
    expect(box).to_have_accessible_name(f"C'est le demandeur ({client}, 000 000 60 02)")
    expect(box).not_to_be_checked()
    # Page rechargée : la saisie gardée (D-662) remet la case comme on l'avait laissée.
    page.reload()
    expect(page.locator(".send-kept")).to_be_visible()
    expect(box).to_have_accessible_name(f"C'est le demandeur ({client}, 000 000 60 02)")
    expect(kind).to_have_value("particulier")
    expect(box).not_to_be_checked()
    box.check()
    page.get_by_label(_label("Rue")).fill(f"Chemin {token}")
    page.get_by_label(_label("N°")).fill("7")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("1er")
    page.get_by_label(_label("Description de la demande")).fill("Robinet d'essai qui goutte.")
    today = date.today().isoformat()
    page.get_by_label(_label("Premier jour")).fill(today)
    page.get_by_label("Toute la journée", exact=True).check()
    worker = page.locator("#workers-day label").filter(has_text=re.compile("Démo Technicien(?! 2)"))
    expect(page.locator("#workers-day-hint")).to_contain_text(f"{date.today():%d.%m.%Y}")
    worker.first.locator("input").check()
    assert _no_horizontal_scroll(page)
    _accessible(page)
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    visited = NUMBER.search(page.url).group(1)
    expect(page.locator("dl.details").first).to_contain_text(client)
    expect(page.get_by_text("Le technicien ne verra ni nom ni téléphone.")).to_have_count(0)

    # Une seconde intervention pour elle : choisie dans la liste, la case se coche aussi.
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"essai {token}")
    _choose(page, "requester", client)
    expect(box).to_have_accessible_name(f"C'est le demandeur ({client}, 000 000 60 02)")
    expect(box).to_be_checked()
    page.locator("#picker-requester").get_by_role("button", name=re.compile("^Changer")).click()
    expect(box).to_have_accessible_name("C'est le demandeur")
    expect(box).not_to_be_checked()

    # Une régie sans contact : enregistrée, et la fiche dit ce que l'ouvrier ne verra pas.
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Essai {token}")
    kind.select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"Chemin {token}")
    page.get_by_label(_label("N°")).fill("9")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("2e")
    page.get_by_label(_label("Description de la demande")).fill("Fuite d'essai sous l'évier.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    warning = page.get_by_text("Le technicien ne verra ni nom ni téléphone.")
    expect(warning).to_be_in_viewport()
    assert _no_horizontal_scroll(page)
    _accessible(page)
    page.get_by_role("link", name="Ajouter un contact").click()
    expect(page.locator("#contact-sur-place")).to_be_in_viewport()
    contact.fill(f"Camille {token}")
    page.get_by_role("button", name="Enregistrer", exact=True).click()
    # Le navigateur garde l'endroit visé (« #contact-sur-place ») après l'enregistrement.
    expect(page).to_have_url(re.compile(r"/interventions/\d{4}-\d{4,}/(#contact-sur-place)?$"))
    expect(page.locator("dl.details").first).to_contain_text(f"Camille {token}")
    expect(warning).to_have_count(0)

    # Chez l'ouvrier : le nom, le téléphone et « Appeler » ; jamais « Demandeur ».
    logout(page)
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/mes-interventions/{visited}/")
    card = page.locator("section.info-card").filter(has_text=client)
    expect(card).to_contain_text("000 000 60 02")
    expect(card.get_by_role("link", name=f"Appeler {client}")).to_be_visible()
    expect(page.get_by_text("Demandeur")).to_have_count(0)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_technician_sees_neither_requests_nor_directory(page: Page, screen: str):
    _login(page, "technicien.demo")
    expect(page.get_by_role("link", name="Nouvelle intervention")).to_have_count(0)
    for path in ("/interventions/", "/interventions/nouvelle/", "/repertoire/"):
        response = page.goto(f"{BASE_URL}{path}")
        assert response is not None and response.status == 403, path


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_attachments_of_a_request(page: Page, screen: str, tmp_path):
    """Bon et document joints à la saisie, visibilité, refus expliqués, retrait (US2-5 à US2-7)."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    work_order = tmp_path / f"bon-{token}.pdf"
    work_order.write_bytes(files.PDF)
    plan = tmp_path / f"plan-{token}.png"
    plan.write_bytes(files.image_bytes("PNG"))
    heavy = tmp_path / "gros.pdf"
    heavy.write_bytes(files.PDF + b"0" * (21 * 1024 * 1024))
    notes = tmp_path / "notes.txt"
    notes.write_bytes(b"Simple texte d'essai.")

    _login(page, "bureau.demo")
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Propriétaire Essai {token}")
    page.locator("#id_requester_kind").select_option("proprietaire")
    page.get_by_label(_label("Rue")).fill(f"Chemin {token}")
    page.get_by_label(_label("N°")).fill("3")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("1er")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill("A")
    page.get_by_label(_label("Description de la demande")).fill("Contrôle d'essai du boiler.")
    page.get_by_label(_label("Bon de travail")).set_input_files(work_order)
    page.get_by_label(_label("Autres documents")).set_input_files(plan)
    assert _no_horizontal_scroll(page)
    page.get_by_role("button", name="Enregistrer l'intervention").click()

    expect(page).to_have_url(NUMBER)
    number = NUMBER.search(page.url).group(1)
    expect(
        page.get_by_text(f"Intervention {number} enregistrée, avec 2 pièces jointes.")
    ).to_be_visible()
    rows = page.locator("ul.attachments > li")
    bon_row, plan_row = rows.filter(has_text=work_order.name), rows.filter(has_text=plan.name)
    # Le bon et les autres documents restent au bureau d'avance (D-020, D-643).
    expect(bon_row).to_contain_text("Non visible par le technicien")
    expect(plan_row).to_contain_text("Non visible par le technicien")
    assert _no_horizontal_scroll(page)
    _accessible(page)

    # Le bon devient visible par le technicien (D-020).
    bon_row.get_by_role("button", name=re.compile("^Montrer au technicien")).click()
    expect(page.locator("ul.attachments > li").filter(has_text=work_order.name)).to_contain_text(
        "Visible par le technicien"
    )

    # Le fichier n'est servi qu'après contrôle des droits, tel qu'il a été envoyé.
    href = page.get_by_role("link", name=work_order.name, exact=True).get_attribute("href")
    served = page.request.get(f"{BASE_URL}{href}")
    assert served.status == 200
    assert served.headers["content-type"] == "application/pdf"
    assert served.body() == files.PDF

    # Refus expliqués, rien n'est ajouté ; le navigateur ne garde pas les fichiers.
    # Trop lourd : refusé dès le choix, avant tout envoi (D-845).
    page.get_by_label(_label("Bon de travail")).set_input_files(heavy)
    expect(page.get_by_role("alert").filter(has_text="dépasse 20 Mo")).to_be_visible()
    page.get_by_label(_label("Bon de travail")).set_input_files([])
    expect(page.get_by_text("dépasse 20 Mo")).to_have_count(0)
    page.get_by_label(_label("Autres documents")).set_input_files(notes)
    page.get_by_role("button", name="Ajouter").click()
    # Sous le champ, et dans le message du haut en lien vers lui (liste C2, R26-1).
    refusal = "ni un PDF ni une image"
    expect(page.locator(".errorlist").get_by_text(refusal)).to_be_visible()
    expect(page.get_by_role("alert").get_by_role("link", name=refusal)).to_be_visible()
    expect(page.get_by_text("Joignez à nouveau vos fichiers")).to_be_visible()
    expect(page.locator("ul.attachments > li")).to_have_count(2)
    _accessible(page)

    # Retrait du plan joint par erreur : confirmation, fichier effacé, trace gardée.
    page.goto(f"{BASE_URL}/interventions/{number}/")
    plan_href = page.get_by_role("link", name=plan.name, exact=True).get_attribute("href")
    page.get_by_role("link", name=re.compile(rf"^Retirer {re.escape(plan.name)}")).click()
    expect(page.get_by_role("heading", name=f"Retirer « {plan.name} » ?")).to_be_visible()
    _accessible(page)
    page.get_by_role("button", name="Retirer la pièce jointe").click()
    expect(page.get_by_text(f"Pièce jointe « {plan.name} » retirée.")).to_be_visible()
    expect(page.locator("ul.attachments > li.removed")).to_contain_text("Retirée le")
    assert page.request.get(f"{BASE_URL}{plan_href}").status == 404
    assert _no_horizontal_scroll(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_company_name_and_logo(page: Page, screen: str, tmp_path):
    """La Direction règle le nom et le logo ; ils s'affichent en tête, jamais avant la connexion."""
    name = f"Entreprise Essai {secrets.token_hex(3)}"
    logo = tmp_path / "logo.png"
    logo.write_bytes(files.image_bytes("PNG", size=(120, 40)))

    _login(page, "direction.demo")
    menu(page).get_by_role("link", name="Paramètres", exact=True).click()
    expect(page.get_by_role("heading", name="Paramètres", exact=True)).to_be_visible()
    _accessible(page)
    page.get_by_label(_label("Nom de l'entreprise")).fill(name)
    page.get_by_label(_label("Logo")).set_input_files(logo)
    page.get_by_role("button", name="Enregistrer").click()

    expect(page.get_by_text("Réglages enregistrés.")).to_be_visible()
    brand = page.locator("header .brand")
    expect(brand).to_contain_text(name)
    expect(brand.locator("img")).to_be_visible()
    assert brand.locator("img").evaluate("img => img.naturalWidth") == 120
    assert _no_horizontal_scroll(page)
    _accessible(page)

    logout(page)
    expect(page.get_by_text(name)).to_have_count(0)
    _login(page, "technicien.demo")
    expect(page.locator("header .brand")).to_contain_text(name)
