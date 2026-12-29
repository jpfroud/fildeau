"""Carte du jour de bout en bout (spécification 019, T022 ; US1, FR-001 à FR-007, SC-010, R9).

Le parcours prépare sa journée sur le serveur de test, comme le passage quotidien des entretiens
(tests/e2e/test_maintenance.py) : une commande de gestion crée, pour aujourd'hui, cinq
interventions à cinq adresses fictives, dont une en France voisine, et les coordonnées de quatre
d'entre elles (lignes « adresse convertie »), car le serveur des E2E ne demande rien aux
fournisseurs de conversion (``FLEET_GEOCODING=off``, D-315). Les tuiles du fond de carte sont
servies par le test (``page.route``) : aucune demande ne part chez swisstopo, et aucune ne porte
de référent. Le bureau voit la liste et un repère par adresse convertie ; l'adresse non convertie
est dite « Pas placé sur la carte » ; toucher un lieu ouvre sa fenêtre. Fond de carte en erreur :
une phrase, la liste reste complète. Sans script, la liste seule. Aucune violation de la
politique de sécurité (CSP), aucun défilement de côté à 320 px avec le pire cas des mots longs
(polices de la CI), axe sans violation grave.

Véhicules (T027 ; US2, FR-013 à FR-018, SC-008) : le bureau ajoute un véhicule en moins d'une
minute (nom au pire cas des mots longs, plaque tapée en minuscules), lit son état, reporte
l'échéance, le retire du parc puis l'y remet, chaque fois après une confirmation.

Cibles et largeur (T045 ; FR-033, SC-009) : au téléphone, aucune cible de moins de 44 px sur
chaque écran du lot (mesurées comme dans tests/e2e/test_documents.py), et aucun défilement de côté
à 320 px, avec le pire cas des mots longs dans les noms, les adresses et l'identifiant du traceur
(la plaque la plus longue : deux lettres et six chiffres).

Positions des véhicules (T042 ; US4, FR-023 à FR-026, SC-005) : le serveur des E2E porte un
secret d'essai fictif (ci.yml, ``FLEET_TRACKER_SECRET``). La Direction active la réception
(date de l'information écrite, règlement) ; une position d'essai, envoyée comme un traceur (sans
session ni cookie), est gardée puis montrée sur la carte avec son heure ; après la coupure, le
même envoi reçoit 404 et la carte ne montre plus rien. Le temps du parcours, l'entreprise
travaille toute la journée, sept jours sur sept (heures de travail, D-317), puis ses horaires
reviennent tels qu'ils étaient.
"""

import io
import json
import os
import re
import secrets
import string
import subprocess  # nosec B404 : commande de gestion du dépôt, arguments fixes
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest
from axe_playwright_python.sync_playwright import Axe
from PIL import Image
from playwright.sync_api import Page, Playwright, Route, expect

from tests.e2e.shell import menu

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
ROOT = Path(__file__).resolve().parents[2]
PHONE = {"width": 390, "height": 844}
OFFICE = {"width": 1280, "height": 800}
NARROW = {"width": 320, "height": 700}
# Pire cas des mots longs (comme tests/e2e/test_worksites.py) : un mot de 30 lettres larges.
WIDE = "W" + "m" * 29
# Les mêmes 30 lettres larges dans un autre ordre, pour les lieux du jour (rue, localité, objet) :
# les tests des autres lots cherchent les immeubles dont un mot commence par WIDE et n'en
# montrent que 8 ; ceux de ce lot ne doivent jamais les en chasser (E2E de la PR 57 : la
# recherche d'adresse des entretiens ne montrait plus son immeuble).
WIDE_PLACE = "m" * 29 + "W"
TILES = re.compile(r"^https://wmts\.geo\.admin\.ch/")
# Cibles mesurées comme dans tests/e2e/test_documents.py (FR-033) : boutons, liens-boutons, onglets,
# rangées des listes (toute la rangée d'un lieu ou d'un véhicule ouvre sa fiche), liens de retour et
# sous la liste, champs, commandes de la carte. Les repères ont leur équivalent dans la liste.
TARGETS = (
    "a.button, button, .tabs a, a.back, .vehicle-retired-link a, a.vehicle-row, "
    "li.day-place, li.day-vehicle, summary, select, textarea, .field.check label, "
    ".leaflet-control-zoom a, a.leaflet-popup-close-button, "
    "input:not([type=hidden]):not([type=radio]):not([type=checkbox])"
)
FAILED = "La carte ne s'affiche pas ; la liste reste complète."
UNPLACED = "Pas placé sur la carte"
WATCH_CSP = """
window.cspViolations = [];
document.addEventListener("securitypolicyviolation", (event) => {
    window.cspViolations.push(event.violatedDirective + " " + (event.blockedURI || ""));
});
"""
# La journée du parcours, écrite dans la base du serveur de test par sa propre commande de
# gestion (mêmes variables d'environnement) : services du dépôt, jamais du SQL. Les lieux
# arrivent par une variable d'environnement, la sortie est une ligne « CARTE <json> ».
SETUP = """
import json
import os
from decimal import Decimal

from django.utils import timezone

from apps.accounts.models import User
from apps.directory.models import Building, Location, Requester
from apps.fleet.models import Country, GeocodedAddress, Outcome
from apps.interventions import services
from apps.interventions.appointments import Appointment

office = User.objects.get(username="bureau.demo")
worker = User.objects.get(username="technicien.demo")
requester, _ = Requester.objects.get_or_create(name="Régie Carte Fictive", kind="regie")
day = timezone.localdate()
found = []
for street, number, postal, city, slot, subject, point in json.loads(os.environ["E2E_PLACES"]):
    building, _ = Building.objects.get_or_create(
        street=street, number=number, postal_code=postal, city=city
    )
    location, _ = Location.objects.get_or_create(
        building=building, kind="logement", floor="1", designation="A"
    )
    item = services.create_intervention(
        actor=office, requester=requester, location=location, subject=subject,
        description="Rendez-vous fictif de la carte du jour.",
    )
    services.plan_intervention(
        item, appointment=Appointment(day, day, slot, None, None), workers=[worker],
        version=item.version, actor=office,
    )
    if point:
        GeocodedAddress.objects.update_or_create(
            key=building.normalized_key,
            defaults={
                "country": Country.FRANCE if len(postal) == 5 else Country.SWITZERLAND,
                "outcome": Outcome.PLACED, "retry_after": None,
                "latitude": Decimal(point[0]), "longitude": Decimal(point[1]),
            },
        )
    found.append({"id": f"lieu-i-{item.number}", "address": str(building), "subject": subject})
print("CARTE " + json.dumps(found))
"""

# Réception des positions (T042) : « open » ouvre l'entreprise toute la journée et ajoute un
# véhicule équipé d'un traceur fictif ; « close » coupe la réception et remet les horaires tels
# qu'ils étaient (lignes créées effacées, lignes changées remises).
TRACKING = """
import json
import os
from datetime import time

from apps.accounts.models import User
from apps.core.models import WorkingDay
from apps.fleet import services

FIELDS = ("morning_start", "morning_end", "afternoon_start", "afternoon_end")
if os.environ["E2E_TRACKING"] == "open":
    saved = {
        str(day.weekday): {field: str(getattr(day, field) or "") for field in FIELDS}
        for day in WorkingDay.objects.all()
    }
    created = []
    for weekday in range(7):
        day, made = WorkingDay.objects.get_or_create(weekday=weekday)
        day.morning_start, day.morning_end = time(0, 0), time(23, 59)
        day.afternoon_start = day.afternoon_end = None
        day.save()
        if made:
            created.append(day.pk)
    vehicle = services.create(
        {"name": os.environ["E2E_NAME"], "plate": os.environ["E2E_PLATE"],
         "tracker_id": os.environ["E2E_TRACKER"]},
        actor=User.objects.get(username="bureau.demo"),
    )
    print("SUIVI " + json.dumps({"saved": saved, "created": created, "vehicle": vehicle.pk}))
else:
    state = json.loads(os.environ["E2E_STATE"])
    services.reception_off(actor=User.objects.get(username="direction.demo"))
    WorkingDay.objects.filter(pk__in=state["created"]).delete()
    for weekday, values in state["saved"].items():
        WorkingDay.objects.filter(weekday=int(weekday)).update(
            **{field: time.fromisoformat(text) if text else None for field, text in values.items()}
        )
    print("SUIVI {}")
"""
BEARER = "e" * 40  # secret d'essai fictif du serveur des E2E (ci.yml) : jamais un vrai
GENEVA = ZoneInfo("Europe/Zurich")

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
    # L'accueil chargé, feuille de style comprise : avant elle, ses deux titres (téléphone et
    # grand écran) sont visibles ensemble (essais au PC chargé, D-375).
    page.wait_for_url(lambda url: "/connexion/" not in url)
    home = page.get_by_role("heading", name=re.compile("^(Bonjour|Tableau de bord)"))
    expect(home).to_be_visible()


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _day(token: str) -> list[dict]:
    """Cinq interventions d'aujourd'hui à cinq adresses fictives : quatre converties (dont une
    en France voisine), une non ; un objet, une rue et une localité au pire cas des mots longs."""
    places = [
        [f"Rue {WIDE_PLACE} {token}", "3", "1204", "Exempleville", "matin",
         f"Contrôle {WIDE_PLACE}", ["46.2044", "6.1432"]],
        [f"Avenue des Repères {token}", "8", "1205", WIDE_PLACE, "apres_midi",
         f"Fuite {token}", ["46.1983", "6.1422"]],
        [f"Chemin du Plan {token}", "21", "1207", "Exempleville", "journee",
         f"Chauffe-eau {token}", ["46.2100", "6.1580"]],
        [f"Route des Essais {token}", "12", "74100", "Exempleville", "matin",
         f"Robinet {token}", ["46.1934", "6.2346"]],
        [f"Impasse Perdue {token}", "5", "1208", "Exempleville", "apres_midi",
         f"Siphon {token}", None],
    ]  # fmt: skip
    done = subprocess.run(  # noqa: S603  # nosec B603 : interpréteur et arguments fixes
        [sys.executable, str(ROOT / "manage.py"), "shell", "-c", SETUP],
        cwd=ROOT,
        env={**os.environ, "E2E_PLACES": json.dumps(places)},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-1000:] + done.stderr[-3000:]
    line = next(line for line in done.stdout.splitlines() if line.startswith("CARTE "))
    return json.loads(line.removeprefix("CARTE "))


def _tile() -> bytes:
    """Une tuile grise de 256 px, servie à la place de celles de swisstopo."""
    buffer = io.BytesIO()
    Image.new("RGB", (256, 256), (160, 160, 160)).save(buffer, format="JPEG")
    return buffer.getvalue()


def _serve_tiles(page: Page, *, broken: bool = False) -> list[str | None]:
    """Tuiles servies par le test (ou refusées) ; renvoie le référent de chaque demande."""
    body = _tile()
    referrers: list[str | None] = []

    def serve(route: Route) -> None:
        referrers.append(route.request.header_value("referer"))
        if broken:
            route.abort()
        else:
            route.fulfill(status=200, content_type="image/jpeg", body=body)

    page.route(TILES, serve)
    return referrers


def _open_section(page: Page, section: str) -> None:
    """La rubrique du menu et sa page, du même nom."""
    menu(page).get_by_role("link", name=section, exact=True).click()
    expect(page.get_by_role("heading", name=section, exact=True)).to_be_visible()


def _open_map(page: Page) -> None:
    """Rubrique « Géolocalisation » du menu, onglet « Carte du jour »."""
    _open_section(page, "Géolocalisation")


def _marker(page: Page, address: str):
    """Repère d'une adresse : Leaflet le nomme par son titre (l'adresse écrite dans la liste)."""
    return page.locator(f'.leaflet-marker-icon[title="{address}"]')


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _small_targets(page: Page) -> list[str]:
    """Cibles visibles de moins de 44 × 44 px dans la page, avec leur taille."""
    return page.locator("main").first.evaluate(
        """(scope, selector) => [...scope.querySelectorAll(selector)]
          .filter((element) => element.getClientRects().length)
          .map((element) => [element, element.getBoundingClientRect()])
          .filter(([, box]) => box.width < 44 || box.height < 44)
          .map(([element, box]) => {
            const name = (element.innerText || element.title || element.tagName).trim();
            return `${name.slice(0, 40)} ${Math.round(box.width)}×${Math.round(box.height)}`;
          })""",
        TARGETS,
    )


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core sur l'écran affiché (research.md R11)."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


@pytest.mark.parametrize(
    "screen",
    [
        pytest.param("bureau", marks=pytest.mark.browser_context_args(viewport=OFFICE)),
        pytest.param("telephone", marks=pytest.mark.browser_context_args(viewport=PHONE)),
    ],
)
def test_the_day_map_shows_each_place_and_its_marker(page: Page, screen: str):
    """Liste complète dans la page, un repère par adresse convertie (dont la France voisine),
    l'adresse non convertie dite dans la liste, toucher un lieu ouvre sa fenêtre (US1)."""
    page.context.add_init_script(WATCH_CSP)
    referrers = _serve_tiles(page)
    day = _day(_token())
    _login(page, "bureau.demo")
    _open_map(page)
    expect(page.get_by_role("region", name="Carte des lieux du jour")).to_be_visible()
    for place in day:
        row = page.locator(f"#{place['id']}")
        expect(row).to_contain_text(place["subject"])
        expect(row).to_contain_text(place["address"])
        expect(row).to_contain_text("Démo T.")
    placed, lost = day[:4], day[4]
    for place in placed:
        expect(_marker(page, place["address"])).to_have_count(1)
        expect(page.locator(f"#{place['id']} .day-place-unplaced")).to_be_hidden()
    expect(_marker(page, lost["address"])).to_have_count(0)
    expect(page.locator(f"#{lost['id']}").get_by_text(UNPLACED)).to_be_visible()
    # G5 : repère bleu d'une intervention, et la légende compte les lieux placés ou non.
    expect(_marker(page, placed[0]["address"]).locator(".day-map-pin--job")).to_have_count(1)
    counted = page.locator("[data-map-count]")
    expect(counted).to_contain_text("sur la carte")
    expect(counted).to_contain_text("sans position")
    expect(page.get_by_text(FAILED)).to_be_hidden()
    # A-F15 : la flèche des autres listes sur chaque lieu, à droite, sans rien recouvrir.
    for place in day:
        arrow = page.locator(f"#{place['id']}").evaluate(
            """(row) => {
              const after = getComputedStyle(row, '::after');
              const side = row.querySelector('.day-place-side').getBoundingClientRect();
              const box = row.getBoundingClientRect();
              const width = parseFloat(after.width);
              const right = box.right - parseFloat(after.right);
              return {image: after.backgroundImage, clear: side.right <= right - width + 1};
            }"""
        )
        assert arrow["image"].startswith("url(") and arrow["clear"], (place["id"], arrow)

    page.locator(f"#{placed[1]['id']}").get_by_role("button", name="Sur la carte").click()
    popup = page.locator(".leaflet-popup-content")
    expect(popup).to_contain_text(placed[1]["subject"])
    expect(popup).to_contain_text(placed[1]["address"])
    close = page.locator(".leaflet-popup").get_by_role("button", name="Fermer", exact=True)
    expect(close).to_be_visible()

    assert referrers, "aucune tuile demandée"
    assert set(referrers) == {None}, referrers  # tuiles sans référent (no-referrer)
    assert page.evaluate("window.cspViolations") == []
    _accessible(page)
    back = page.viewport_size
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page)
    page.set_viewport_size(back)


IPAD = {"width": 820, "height": 1180}


def _tiles_reach_the_bottom(page: Page) -> bool:
    """Les tuiles chargées couvrent le cadre de la carte jusqu'en bas."""
    return page.evaluate(
        """() => {
          const frame = document.getElementById("carte").getBoundingClientRect();
          const tiles = [...document.querySelectorAll("#carte img.leaflet-tile-loaded")];
          const bottom = Math.max(0, ...tiles.map((tile) => tile.getBoundingClientRect().bottom));
          return frame.height > 200 && bottom >= frame.bottom - 1;
        }"""
    )


@pytest.mark.browser_context_args(viewport=IPAD)
def test_the_day_map_fills_its_frame_when_its_styles_come_late(page: Page):
    """R-110 (vrai iPad : 52 px dessinés sur 432) : la feuille de style de la rubrique arrive
    après la carte ; la carte recalcule sa taille et se dessine dans tout son cadre."""
    _serve_tiles(page)
    _day(_token())
    late = "**/fleet/fleet*.css"
    page.route(late, lambda route: route.fulfill(status=200, content_type="text/css", body=""))
    _login(page, "bureau.demo")
    _open_map(page)
    expect(page.locator("#carte.leaflet-container")).to_have_count(1)
    href = page.locator('link[rel="stylesheet"][href*="fleet/fleet"]').get_attribute("href")
    page.unroute(late)
    page.add_style_tag(url=f"{href}?tard=1")
    # Pas de wait_for_function avec une chaîne : la CSP de la page refuse « eval ».
    deadline = time.monotonic() + 5
    while not _tiles_reach_the_bottom(page) and time.monotonic() < deadline:
        page.wait_for_timeout(100)
    assert _tiles_reach_the_bottom(page)


@pytest.mark.browser_context_args(viewport=OFFICE)
def test_a_broken_base_map_leaves_the_list_complete(page: Page):
    """Tuiles refusées : une phrase le dit, la liste et les repères restent (FR-005)."""
    page.context.add_init_script(WATCH_CSP)
    _serve_tiles(page, broken=True)
    day = _day(_token())
    _login(page, "bureau.demo")
    _open_map(page)
    expect(page.get_by_text(FAILED)).to_be_visible()
    for place in day:
        expect(page.locator(f"#{place['id']}")).to_contain_text(place["subject"])
    expect(_marker(page, day[0]["address"])).to_have_count(1)
    assert page.evaluate("window.cspViolations") == []


@pytest.mark.browser_context_args(viewport=PHONE, java_script_enabled=False)
def test_without_script_the_list_is_complete(page: Page):
    """Sans script : aucune carte, la liste entière, rendue par le serveur (SC-010)."""
    day = _day(_token())
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/geolocalisation/")
    expect(page.get_by_role("heading", name="Géolocalisation", exact=True)).to_be_visible()
    for place in day:
        row = page.locator(f"#{place['id']}")
        expect(row).to_contain_text(place["subject"])
        expect(row).to_contain_text(place["address"])
    expect(page.locator(".leaflet-container")).to_have_count(0)
    expect(page.get_by_role("button", name="Sur la carte")).to_have_count(0)
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page)


def _open_vehicles(page: Page) -> None:
    """Rubrique « Véhicules » du menu (D-866)."""
    _open_section(page, "Véhicules")


def _in_days(days: int) -> date:
    # Marges larges (10 et 400 jours) : le fuseau du conteneur des tests ne change rien à l'état.
    return date.today() + timedelta(days=days)


@pytest.mark.parametrize(
    "screen",
    [
        pytest.param("bureau", marks=pytest.mark.browser_context_args(viewport=OFFICE)),
        pytest.param("telephone", marks=pytest.mark.browser_context_args(viewport=PHONE)),
    ],
)
def test_a_vehicle_is_added_postponed_retired_and_restored(page: Page, screen: str):
    """Ajout en moins d'une minute, état en mots, échéance reportée, retrait puis remise au
    parc après une confirmation (US2, SC-008)."""
    digits = str(100000 + secrets.randbelow(900000))
    name = f"Fourgon {digits} {WIDE}"  # un nom par passage : les deux écrans partagent le serveur
    soon, later = _in_days(10), _in_days(400)
    _login(page, "bureau.demo")
    _open_vehicles(page)
    expect(page.locator("#site-nav a[aria-current='page']")).to_have_text("Véhicules")
    _accessible(page)

    started = time.monotonic()
    page.locator(".list-bar").get_by_role("link", name="Ajouter un véhicule").click()
    page.get_by_label(_label("Nom")).fill(name)
    page.get_by_label(_label("Plaque")).fill(f"ge {digits}")
    page.get_by_label(_label("Conducteur habituel (facultatif)")).select_option(
        label="Démo Technicien"
    )
    page.get_by_label(_label("Prochaine expertise (facultatif)")).fill(soon.isoformat())
    page.get_by_role("button", name="Ajouter le véhicule").click()
    expect(page.get_by_text("Véhicule ajouté.")).to_be_visible()
    assert time.monotonic() - started < 60  # SC-008
    expect(page.get_by_role("heading", name=name)).to_be_visible()
    expect(page.locator(".vehicle-details")).to_contain_text(f"GE {digits}")
    expect(page.locator(".vehicle-details")).to_contain_text("Démo Technicien")
    status = page.locator(".detail-status")
    expect(status).to_contain_text("Échéance proche")
    expect(status).to_contain_text(f"Expertise le {soon:%d.%m.%Y}")
    expect(page.get_by_text("Identifiant du traceur")).to_have_count(0)
    _accessible(page)
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page)
    page.set_viewport_size(OFFICE if screen == "bureau" else PHONE)

    page.get_by_role("link", name="Modifier").click()
    page.get_by_label(_label("Prochaine expertise (facultatif)")).fill(later.isoformat())
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_text("Véhicule enregistré.")).to_be_visible()
    expect(status).to_contain_text("À jour")
    expect(status).to_contain_text(f"Expertise le {later:%d.%m.%Y}")

    page.get_by_text("Retirer du parc", exact=True).click()
    page.get_by_role("button", name="Confirmer le retrait du parc").click()
    expect(page.get_by_text("Véhicule retiré du parc.")).to_be_visible()
    expect(status).to_contain_text("Retiré du parc")

    _open_vehicles(page)
    expect(page.get_by_role("link", name=re.compile(re.escape(name)))).to_have_count(0)
    page.get_by_role("link", name=re.compile(r"^Véhicules retirés \(\d+\)$")).click()
    page.get_by_role("link", name=re.compile(re.escape(name))).click()
    page.get_by_text("Remettre au parc", exact=True).click()
    page.get_by_role("button", name="Confirmer la remise au parc").click()
    expect(page.get_by_text("Véhicule remis au parc.")).to_be_visible()
    expect(status).to_contain_text("À jour")

    _open_vehicles(page)
    row = page.get_by_role("link", name=re.compile(re.escape(name)))
    # Le « · » entre deux informations est dessiné, pas écrit (D-407).
    expect(row).to_contain_text(f"GE {digits} Démo Technicien")
    expect(row).to_contain_text("À jour")
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page)


@pytest.mark.browser_context_args(viewport=PHONE)
def test_each_screen_has_44_px_targets_and_holds_at_320_px(page: Page):
    """T045 : la Direction (qui voit aussi la réception et l'identifiant du traceur) passe par
    chaque écran du lot au téléphone ; tous sont vus avant l'échec. Une fenêtre de la carte est
    ouverte pour mesurer sa fermeture."""
    _serve_tiles(page)
    day = _day(_token())
    digits = str(100000 + secrets.randbelow(900000))
    name = f"Utilitaire {digits} {WIDE}"
    small: list = []
    wide: list = []

    def screen(label: str) -> None:
        expect(page.locator("main")).to_be_visible()
        if found := _small_targets(page):
            small.append((label, found))
        _accessible(page)
        page.set_viewport_size(NARROW)
        if not _no_horizontal_scroll(page):
            wide.append(label)
        page.set_viewport_size(PHONE)

    _login(page, "direction.demo")
    _open_vehicles(page)
    page.locator(".list-bar").get_by_role("link", name="Ajouter un véhicule").click()
    page.get_by_label(_label("Nom")).fill(name)
    page.get_by_label(_label("Plaque")).fill(f"GE {digits}")
    page.get_by_label(_label("Identifiant du traceur (facultatif)")).fill(f"{WIDE}{digits}")
    screen("ajout d'un véhicule")
    page.get_by_role("button", name="Ajouter le véhicule").click()
    expect(page.get_by_text("Véhicule ajouté.")).to_be_visible()
    expect(page.locator(".vehicle-details")).to_contain_text(f"{WIDE}{digits}")
    screen("fiche du véhicule")
    page.get_by_role("link", name="Modifier").click()
    screen("modification du véhicule")
    page.get_by_role("link", name="Annuler").click()
    page.get_by_text("Retirer du parc", exact=True).click()
    screen("retrait du parc ouvert")
    page.get_by_role("button", name="Confirmer le retrait du parc").click()
    expect(page.get_by_text("Véhicule retiré du parc.")).to_be_visible()
    page.get_by_text("Remettre au parc", exact=True).click()
    screen("fiche d'un véhicule retiré")
    _open_vehicles(page)
    screen("liste des véhicules")
    page.get_by_role("link", name=re.compile(r"^Véhicules retirés \(\d+\)$")).click()
    expect(page.get_by_role("link", name=re.compile(re.escape(name)))).to_be_visible()
    screen("véhicules retirés")
    _open_vehicles(page)
    page.get_by_role("link", name="Positions des véhicules").click()
    screen("positions des véhicules")
    _open_map(page)
    page.locator(f"#{day[0]['id']}").get_by_role("button", name="Sur la carte").click()
    expect(page.locator(".leaflet-popup-content")).to_contain_text(day[0]["subject"])
    expect(page.locator(".leaflet-zoom-anim")).to_have_count(0)  # tailles mesurées hors du zoom
    screen("carte du jour")
    assert not small, small
    assert not wide, wide


def _tracking(action: str, **env: str) -> dict:
    done = subprocess.run(  # noqa: S603  # nosec B603 : interpréteur et arguments fixes
        [sys.executable, str(ROOT / "manage.py"), "shell", "-c", TRACKING],
        cwd=ROOT,
        env={**os.environ, "E2E_TRACKING": action, **env},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-1000:] + done.stderr[-3000:]
    line = next(line for line in done.stdout.splitlines() if line.startswith("SUIVI "))
    return json.loads(line.removeprefix("SUIVI "))


def _send_position(playwright: Playwright, tracker: str, measured: datetime) -> tuple[int, str]:
    """Un envoi comme celui d'un traceur (protocole OsmAnd) : sans session ni cookie."""
    context = playwright.request.new_context(base_url=BASE_URL)
    try:
        stamp = int(measured.timestamp())
        # Loin des lieux du jour des autres parcours : son repère ne cache aucune goutte.
        body = urlencode({"id": tracker, "lat": "46.2300", "lon": "6.1000", "timestamp": stamp})
        response = context.post(
            "/geolocalisation/traceurs/",
            data=body,
            headers={
                "Authorization": f"Bearer {BEARER}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        return response.status, response.text()
    finally:
        context.dispose()


@pytest.mark.browser_context_args(viewport=OFFICE)
def test_a_test_position_is_received_shown_then_refused_after_the_cut(
    page: Page, playwright: Playwright
):
    """Les deux clés, une position d'essai gardée et montrée avec son heure, la coupure."""
    digits = str(100000 + secrets.randbelow(900000))
    name, tracker = f"Fourgon {digits} {WIDE}", f"e2e-{digits}"
    state = _tracking("open", E2E_NAME=name, E2E_PLATE=f"GE {digits}", E2E_TRACKER=tracker)
    try:
        _serve_tiles(page)
        _login(page, "direction.demo")
        _open_vehicles(page)
        page.get_by_role("link", name="Positions des véhicules").click()
        expect(page.get_by_role("heading", name="Positions des véhicules")).to_be_visible()
        expect(page.locator(".reception-details dd").first).to_have_text("Branché")
        expect(page.locator(".detail-status")).to_contain_text("Réception coupée")
        _accessible(page)
        page.get_by_label(_label("Employés informés par écrit le")).fill(date.today().isoformat())
        page.get_by_label(_label("Le règlement d'utilisation des traceurs est en vigueur.")).check()
        page.get_by_role("button", name="Activer la réception").click()
        expect(page.get_by_text("Réception des positions activée.")).to_be_visible()
        expect(page.locator(".detail-status")).to_contain_text("Réception activée")

        measured = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=1)
        assert _send_position(playwright, tracker, measured) == (200, "ok")

        _open_map(page)
        row = page.locator(f"#vehicule-{state['vehicle']}")
        expect(page.get_by_role("heading", name="Véhicules (positions du jour)")).to_be_visible()
        expect(row).to_contain_text(name)
        # Le « · » est dessiné, pas écrit (D-407) : il ne fait pas partie du texte.
        expect(row).to_contain_text(f"GE {digits} position de {measured.astimezone(GENEVA):%H:%M}")
        marker = page.locator(f'.leaflet-marker-icon[title="{name}"]')
        expect(marker).to_be_visible()
        marker.click()
        expect(page.locator(".leaflet-popup")).to_contain_text(name)
        _accessible(page)
        page.set_viewport_size(PHONE)
        expect(page.locator(".leaflet-zoom-anim")).to_have_count(0)
        assert not _small_targets(page)  # T045 : la rangée du véhicule, au téléphone
        page.set_viewport_size(NARROW)
        assert _no_horizontal_scroll(page)
        page.set_viewport_size(OFFICE)

        _open_vehicles(page)
        page.get_by_role("link", name="Positions des véhicules").click()
        expect(page.locator(".reception-details")).to_contain_text(name)
        page.get_by_role("button", name="Couper la réception").click()
        expect(page.get_by_text("les envois des traceurs sont refusés")).to_be_visible()
        expect(page.locator(".detail-status")).to_contain_text("Réception coupée")
        page.set_viewport_size(NARROW)
        assert _no_horizontal_scroll(page)
        page.set_viewport_size(OFFICE)

        later = datetime.now(UTC).replace(microsecond=0)
        assert _send_position(playwright, tracker, later)[0] == 404
        _open_map(page)
        expect(page.get_by_text("Véhicules (positions du jour)")).to_have_count(0)
        expect(page.locator(f"#vehicule-{state['vehicle']}")).to_have_count(0)
    finally:
        _tracking("close", E2E_STATE=json.dumps(state))
