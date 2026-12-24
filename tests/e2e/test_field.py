"""Le technicien traite ses interventions au téléphone, le bureau voit le résultat (US4, T139).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py. Deux contextes de
navigateur : le bureau sur un écran de 1280×800, le technicien sur un téléphone de 390×844.
Chaque passage invente ses propres demandes ; les heures sont saisies en durée, pour qu'un
nouveau passage sur la même base ne se heurte pas aux heures du précédent (D-036).
"""

import json
import os
import re
import secrets
import string
from urllib.parse import urljoin

import pytest
from playwright.sync_api import Page, Route, expect

from tests import files
from tests.e2e.shell import duration_boxes, type_duration
from tests.e2e.test_planning import (
    _accessible,
    _label,
    _login,
    _logout,
    _new_request,
    _no_horizontal_scroll,
    _plan,
    _today,
)

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}
# « 4G lente » (D-042) : 1,6 Mbit/s descendant, 750 kbit/s montant, 150 ms d'aller-retour.
SLOW_4G = {
    "offline": False,
    "latency": 150,
    "downloadThroughput": 1638.4 * 1024 / 8,
    "uploadThroughput": 750 * 1024 / 8,
}
SCREEN_BUDGET_MS = 2000  # SC-008
TECHNICIAN = "Démo Technicien"

pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _field_url(number: str, step: str = "") -> str:
    return f"{BASE_URL}/mes-interventions/{number}/{step}"


def _open(page: Page, number: str) -> None:
    """Depuis l'accueil, la fiche de l'intervention du jour : sa carte la nomme « intervention
    <numéro> » (lu, pas affiché), le titre de la fiche aussi (D-146, D-148)."""
    page.goto(f"{BASE_URL}/")
    today = page.locator("ul.field-list").first
    today.get_by_role("link", name=re.compile(rf"intervention {re.escape(number)}\b")).click()
    heading = re.compile(rf"^Dépannage, intervention {re.escape(number)}$")
    expect(page.get_by_role("heading", name=heading)).to_be_visible()


def _menu(page: Page, name: str, heading: str) -> None:
    # Une tuile des saisies : depuis le constat R10-2 (D-621), « Rapport d'intervention » est aussi
    # la grande action d'une intervention commencée, sous le même nom.
    menu = page.get_by_role("navigation", name="Saisies de l'intervention")
    menu.get_by_role("link", name=name, exact=True).click()
    expect(page.get_by_role("heading", name=heading, exact=True)).to_be_visible()
    assert _no_horizontal_scroll(page)
    _accessible(page)


def _message(page: Page, text) -> None:
    """Message affiché en haut de la page après un envoi."""
    expect(page.locator("ul.messages").get_by_text(text, exact=True)).to_be_visible()


def _finish(page: Page, *, kind: str = "", reason: str = "", proof: str = "Client absent") -> None:
    """« Terminer et envoyer le rapport » (F1) sur « Rapport d'intervention » : « Intervention
    terminée », ou « À poursuivre » avec un motif ; preuve par une mention (la signature au
    doigt : test_signed_report.py)."""
    page.get_by_label("À poursuivre" if kind else "Intervention terminée", exact=True).check()
    if kind:
        page.get_by_label(kind, exact=True).check()
    if reason:
        page.get_by_label(_label("Précision")).fill(reason)
    page.get_by_label(proof, exact=True).check()
    # Le bouton dit ce que l'envoi fait (recette R12-5, D-811).
    send = "Envoyer le rapport" if kind else "Terminer et envoyer le rapport"
    page.get_by_role("button", name=send, exact=True).click()
    # Une seule bonne nouvelle (recette R10-14) : ce que devient l'intervention, sans avertissement.
    then = "L'intervention attend une nouvelle date." if kind else "L'intervention est terminée."
    _message(page, f"Rapport envoyé au bureau. {then}")
    expect(page.get_by_text("vous ne pouvez plus la modifier")).to_have_count(0)
    expect(page.get_by_text("ce qui doit changer")).to_have_count(0)


def _send_error(page: Page):
    return page.locator("[data-send-error]:visible")


def _posts(page: Page, path: str, handler) -> None:
    """Intercepte les envois (POST) vers ``path`` ; les pages (GET) passent."""

    def route(route: Route) -> None:
        if route.request.method == "POST":
            handler(route)
        else:
            route.continue_()

    page.route(re.compile(re.escape(path) + "$"), route)


def _load_time(page: Page, url: str) -> float:
    page.goto(url)
    page.wait_for_function("() => performance.getEntriesByType('navigation')[0]?.loadEventEnd > 0")
    return page.evaluate("() => performance.getEntriesByType('navigation')[0].loadEventEnd")


def _check_manifest(page: Page) -> None:
    """L'écran d'accueil du téléphone (FR-050, D-041) : manifeste et icônes lisibles."""
    href = page.locator('link[rel="manifest"]').get_attribute("href")
    manifest_url = urljoin(f"{BASE_URL}/", href)
    response = page.request.get(manifest_url)
    assert response.ok
    manifest = json.loads(response.text())
    assert manifest["name"] == "Fildeau" and manifest["display"] == "standalone"
    sizes = {icon["sizes"] for icon in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    for icon in manifest["icons"]:
        image = page.request.get(urljoin(manifest_url, icon["src"]))
        assert image.ok and image.headers["content-type"] == "image/png"
    touch = page.locator('link[rel="apple-touch-icon"]').get_attribute("href")
    assert page.request.get(urljoin(f"{BASE_URL}/", touch)).ok


def test_the_technician_works_on_the_phone_and_the_office_sees_it(new_context, tmp_path):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    material = f"Joint {token}"
    report = f"Joint {token} changé, plus de fuite."
    photo = tmp_path / f"chantier-{token}.jpg"
    photo.write_bytes(files.image_bytes("JPEG", (1600, 1200)))
    office = new_context(viewport=DESKTOP).new_page()
    phone = new_context(viewport=PHONE).new_page()

    # Le bureau planifie deux demandes pour aujourd'hui, le matin et l'après-midi.
    _login(office, "bureau.demo")
    first = _new_request(office, token)
    _plan(office, first, slot="Matin", check=[TECHNICIAN], day=_today())
    second = _new_request(office, f"{token}b")
    _plan(office, second, slot="Après-midi", check=[TECHNICIAN], day=_today())

    # Au téléphone, l'accueil les montre dans « Mes interventions du jour » (D-146).
    _login(phone, "technicien.demo")
    expect(phone.get_by_role("heading", name="Mes interventions du jour")).to_be_visible()
    today = phone.locator("ul.field-list").first
    for slot, number in (("Matin", first), ("Après-midi", second)):
        card = re.compile(rf"^Dépannage {slot} .*, intervention {re.escape(number)}\b")
        expect(today.get_by_role("link", name=card)).to_be_visible()
    assert _no_horizontal_scroll(phone)
    _accessible(phone)
    _check_manifest(phone)

    # Première : démarrer, puis « Terminer » prépare les heures, remplacées par une durée.
    _open(phone, first)
    expect(phone.get_by_role("link", name="Itinéraire")).to_have_attribute(
        "href", re.compile(r"^https://www\.google\.com/maps/dir/\?api=1&destination=")
    )
    assert _no_horizontal_scroll(phone)
    _accessible(phone)
    phone.get_by_role("button", name="Démarrer").click()
    _message(phone, re.compile(rf"^Intervention {first} démarrée à \d\d:\d\d\.$"))
    expect(phone.get_by_text("En cours", exact=True)).to_be_visible()
    phone.get_by_role("link", name="Terminer", exact=True).click()
    expect(phone.get_by_role("heading", name="Saisir des heures")).to_be_visible()
    expect(phone.get_by_label(_label("Début"))).not_to_have_value("")
    assert _no_horizontal_scroll(phone)
    _accessible(phone)
    # Un envoi refusé garde la saisie, l'adresse (« ?terminer=1 ») et l'historique (QA de L3).
    history = phone.evaluate("history.length")
    type_duration(phone, "Ou une durée", "1", "30")
    phone.get_by_role("button", name="Enregistrer les heures").click()
    expect(phone.get_by_text("ou une durée, pas les deux.")).to_be_visible()
    assert phone.url.endswith("/heures/?terminer=1")
    assert phone.evaluate("history.length") == history
    phone.get_by_label(_label("Début")).fill("")
    phone.get_by_label(_label("Fin")).fill("")
    hours, minutes = duration_boxes(phone, "Ou une durée")
    expect(hours).to_have_value("1")
    expect(minutes).to_have_value("30")
    expect(phone.get_by_label(f"{TECHNICIAN} (vous)")).to_be_checked()
    phone.get_by_role("button", name="Enregistrer les heures").click()
    # « Terminer » mène au rapport, la suite du travail (recette R10-1).
    _message(phone, "Heures enregistrées. Il reste le rapport à envoyer.")
    expect(phone.get_by_role("heading", name="Rapport d'intervention", exact=True)).to_be_visible()
    _open(phone, first)
    expect(phone.locator("#etat-heures")).to_have_text("1 h 30")  # dans la tuile (T-E3)

    # Matériel, puis une photo choisie dans la galerie, puis le compte rendu.
    _menu(phone, "Matériel", "Matériel")
    phone.get_by_label(_label("Quantité")).fill("2")
    expect(phone.get_by_label(_label("Unité"))).to_have_value("pce")
    phone.get_by_label(_label("Article")).fill(material)
    phone.get_by_role("button", name="Ajouter le matériel").click()
    _message(phone, "Matériel ajouté.")
    expect(phone.locator("#etat-materiel")).to_have_text("1 ligne")  # dans la tuile (T-E3)

    _menu(phone, "Photos", "Photos")
    expect(phone.get_by_label(_label("Prendre une photo"))).to_have_attribute(
        "capture", "environment"
    )
    phone.get_by_label(_label("Choisir des photos")).set_input_files(photo)
    phone.get_by_role("button", name="Envoyer les photos").click()
    _message(phone, "Photo ajoutée.")
    # La vignette de la fiche porte le nom du fichier (D-147).
    expect(phone.get_by_role("link", name=f"Photo {photo.name}", exact=True)).to_be_visible()

    _menu(phone, "Compte rendu", "Compte rendu")
    phone.get_by_label(_label("Compte rendu")).fill(report)
    phone.get_by_role("button", name="Enregistrer le compte rendu").click()
    _message(phone, "Compte rendu enregistré.")
    expect(phone.locator("#etat-compte-rendu")).to_have_text("Écrit")

    # Fin : récapitulatif sans avertissement, puis « Terminée » ; plus rien ne se modifie.
    _menu(phone, "Rapport d'intervention", "Rapport d'intervention")
    expect(phone.locator(".duration")).to_contain_text("1 h 30")
    expect(phone.get_by_role("note")).to_have_count(0)
    _finish(phone)
    expect(phone.get_by_text("Terminée", exact=True)).to_be_visible()
    for action in ("Démarrer", "Terminer", "Saisir des heures", "Matériel", "Photos"):
        expect(phone.get_by_role("link", name=action, exact=True)).to_have_count(0)
    expect(phone.get_by_role("button", name="Démarrer")).to_have_count(0)
    _accessible(phone)
    phone.goto(_field_url(first, "heures/"))
    expect(phone).to_have_url(_field_url(first))
    _message(
        phone, f"L'intervention {first} est « Terminée » : dites au bureau ce qui doit changer."
    )

    # Seconde : sa propre suggestion de matériel ; réseau coupé, puis réponse perdue.
    _open(phone, second)
    _menu(phone, "Matériel", "Matériel")
    expect(phone.locator(f'#libelles option[value="{material}"]')).to_have_count(1)

    def lose_response(route: Route) -> None:
        route.fetch()  # le serveur enregistre, mais la réponse n'arrive jamais
        route.abort()

    _posts(phone, "/materiel/", lose_response)
    phone.get_by_label(_label("Quantité")).fill("1")
    phone.get_by_label(_label("Article")).fill(f"Vanne {token}")
    phone.get_by_role("button", name="Ajouter le matériel").click()
    expect(_send_error(phone)).to_contain_text("l'enregistrement n'est pas confirmé")
    expect(phone.get_by_label(_label("Article"))).to_have_value(f"Vanne {token}")
    phone.unroute_all()
    phone.get_by_role("button", name="Ajouter le matériel").click()
    _message(
        phone,
        "Déjà enregistré : votre premier envoi était bien arrivé. Si vous avez changé quelque "
        "chose depuis, ouvrez « Matériel », vérifiez et ajoutez ce qui manque.",
    )
    expect(phone.locator("#etat-materiel")).to_have_text("1 ligne")

    _menu(phone, "Compte rendu", "Compte rendu")
    _posts(phone, "/compte-rendu/", lambda route: route.abort())
    phone.get_by_label(_label("Compte rendu")).fill(f"Vanne {token} à commander.")
    phone.get_by_role("button", name="Enregistrer le compte rendu").click()
    expect(_send_error(phone)).to_contain_text("Pas de réseau")
    expect(phone.get_by_label(_label("Compte rendu"))).to_have_value(f"Vanne {token} à commander.")
    phone.unroute_all()
    saved = phone.request.get(_field_url(second, "compte-rendu/")).text()
    assert f"Vanne {token} à commander." not in saved  # rien d'enregistré pendant la coupure

    # « 4G lente » : chaque écran du terrain s'affiche en moins de 2 secondes (SC-008).
    cdp = phone.context.new_cdp_session(phone)
    cdp.send("Network.enable")
    cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
    cdp.send("Network.emulateNetworkConditions", SLOW_4G)
    screens = [
        f"{BASE_URL}/",
        f"{BASE_URL}/mes-interventions/",
        f"{BASE_URL}/mes-interventions/semaine/",
        _field_url(second),
        *(_field_url(second, step) for step in ("heures/", "materiel/", "photos/")),
        *(_field_url(second, step) for step in ("compte-rendu/", "terminer/")),
    ]
    times = {url: _load_time(phone, url) for url in screens}
    cdp.detach()
    shown = {url[len(BASE_URL) :]: round(ms) for url, ms in times.items()}
    print("4G lente, ms par écran :", shown)
    slow = {url: round(ms) for url, ms in times.items() if ms >= SCREEN_BUDGET_MS}
    assert not slow, f"Écrans trop lents en 4G lente (ms) : {slow}"

    # « À poursuivre » : le motif est demandé ; ensuite, plus aucune action.
    phone.goto(_field_url(second, "fin/"))  # l'adresse de la V1 mène au nouvel écran (R11)
    expect(phone).to_have_url(_field_url(second, "terminer/"))
    expect(phone.get_by_role("note")).to_contain_text("Aucune heure n'est saisie.")
    _accessible(phone)
    phone.get_by_label("À poursuivre", exact=True).check()
    phone.get_by_label("Client absent", exact=True).check()
    phone.get_by_role("button", name="Envoyer le rapport", exact=True).click()
    # Sous le titre du groupe refusé (D-609), et dans le bandeau en lien vers la carte (R-97).
    expect(
        phone.get_by_role("radiogroup", name="Motif").get_by_text("Choisissez le motif.")
    ).to_be_visible()
    link = phone.get_by_role("alert").get_by_role("link", name="Choisissez le motif.")
    expect(link).to_have_attribute("href", "#resultat")
    _finish(phone, kind="Pièce manquante", reason=f"Vanne {token} à commander")
    # En tête de la fiche, avec la date du passage (recette R12-1).
    expect(
        phone.get_by_text(
            re.compile(rf"À poursuivre depuis le\s\d\d\.\d\d\s: pièce manquante, Vanne {token} à")
        )
    ).to_be_visible()
    expect(phone.get_by_role("link", name="Rapport d'intervention")).to_have_count(0)
    _logout(phone)

    # Le bureau voit les heures, le matériel, la photo, le compte rendu et le motif.
    office.goto(f"{BASE_URL}/interventions/{first}/")
    expect(office.locator("section[aria-labelledby=heures] table").first).to_contain_text(
        TECHNICIAN
    )
    expect(office.locator("table.totals")).to_contain_text("1 h 30")
    # Chaque saisie dans sa section : le récapitulatif signé du passage les reprend (F1).
    materials = office.locator("section[aria-labelledby=materiel]")
    # Le « · » entre deux informations est dessiné, pas écrit (D-407).
    expect(materials.get_by_text(f"2 pce {material}")).to_be_visible()
    reports = office.locator("section[aria-labelledby=compte-rendu]")
    expect(reports.get_by_text(report, exact=True)).to_be_visible()
    expect(office.get_by_role("link", name=photo.name, exact=True)).to_be_visible()
    expect(office.get_by_text(f"ajoutée par {TECHNICIAN}")).to_be_visible()
    assert _no_horizontal_scroll(office)
    _accessible(office)
    office.goto(f"{BASE_URL}/interventions/{second}/")
    motive = f"Pièce manquante : Vanne {token} à commander"
    expect(office.get_by_role("definition").filter(has_text=motive)).to_be_visible()
    expect(office.locator("section[aria-labelledby=passages]")).to_contain_text(
        f"Motif de « À poursuivre » : {motive}"
    )
    materials = office.locator("section[aria-labelledby=materiel]")
    expect(materials.get_by_text(f"1 pce Vanne {token}")).to_be_visible()
    _accessible(office)
    office.goto(f"{BASE_URL}/")
    tile = office.locator(".summary .tile").filter(has_text="À facturer")
    expect(tile.locator(".count")).not_to_have_text("0")
    # « À reprogrammer » : pastille rouge du lien « Interventions » du menu (D-220, lot F5).
    to_reschedule = re.compile(r"^Interventions \(\d+ à reprogrammer\)$")
    expect(office.locator(".site-nav").get_by_role("link", name=to_reschedule)).to_be_visible()
    _logout(office)


@pytest.mark.parametrize("width", [320, 440, 1280])
def test_my_week_leaves_12_px_under_each_day_name(page: Page, width: int):
    """T-A17 (look-c n° 17) : 12 px entre le nom du jour et sa carte, plus 4 px."""
    page.set_viewport_size({"width": width, "height": 900})
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/mes-interventions/semaine/")
    gaps = page.evaluate(
        """() => [...document.querySelectorAll('h3.day')].map(h => {
          const next = h.nextElementSibling;
          const gap = next.getBoundingClientRect().top - h.getBoundingClientRect().bottom;
          return [next.tagName, Math.round(gap)];
        })"""
    )
    assert len(gaps) >= 5, gaps  # les jours ouverts de l'entreprise
    assert all(gap >= 12 for _, gap in gaps), gaps
    assert all(gap == 12 for tag, gap in gaps if tag == "UL"), gaps
