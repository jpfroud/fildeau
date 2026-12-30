"""Groupes de discussion dans un vrai navigateur (spec 012 ; T033).

Même serveur et mêmes comptes fictifs que tests/e2e/test_notifications.py ; chaque passage crée
son propre groupe, au nom unique : les tests partagent la même base. Deux navigateurs ouverts
côte à côte se voient écrire sans recharger la page (rafraîchissement d'environ 15 s, D-236).
Les images sont fabriquées par le code (aucun fichier binaire dans Git).
"""

import io
import os
import re
import secrets
import string
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from axe_playwright_python.sync_playwright import Axe
from PIL import Image
from playwright.sync_api import Browser, Page, expect

from tests import videos

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
PHONE = pytest.mark.browser_context_args(viewport={"width": 390, "height": 844})
DESK = {"width": 1280, "height": 800}
TECHNICIAN = "Démo Technicien · Technicien"  # case « Membres » de technicien.demo
WIDTHS = (320, 390, 768, 1024, 1280, 1440)
ARRIVAL_BUDGET_S = 20  # FR-011, SC-002 : chez les autres en 20 s au plus (environ 15 s, D-236)
PREPARED_BUDGET = 700 * 1024  # field.js, BUDGET : la photo réduite dans le téléphone
UPLOAD_BUDGET = PREPARED_BUDGET + 8192  # corps de l'envoi : la photo préparée et le formulaire
SESSION_ENDED = "Votre session est finie. Votre saisie est gardée sur cet appareil."
ARCHIVED = "Ce groupe est archivé"
ATTACH = "Joindre des photos, des documents (PDF) ou des vidéos, 10 au plus"
FILES = "/discussions/fichiers/"  # chat:file : rien avant « Lire » (D-515)
# Écarts à la politique de sécurité du contenu (CSP), notés dès l'ouverture de chaque page.
WATCH_CSP = """
window.cspViolations = [];
document.addEventListener("securitypolicyviolation", (event) => {
    window.cspViolations.push(event.violatedDirective + " " + (event.blockedURI || ""));
});
"""
# Trace de la préparation des photos (comme tests/e2e/test_stabilisation.py) : chaque fois que
# « Préparation des photos » paraît ou disparaît, l'état est noté avec celui du bouton d'envoi.
WATCH_PREPARATION = """() => {
    const status = document.querySelector("[data-preparing]");
    const send = status.closest("form").querySelector("button[type=submit]");
    window.preparation = [];
    new MutationObserver(() => {
        window.preparation.push([!status.hidden, send.disabled]);
    }).observe(status, {attributes: true, attributeFilter: ["hidden"]});
}"""

# Le champ d'écriture et les onglets du téléphone (I-7) : écart entre le bas du champ et le haut
# des onglets, défilement de la page, bas du dernier message et haut du champ.
GEOMETRY = """() => {
    const field = document.querySelector("[data-compose]").getBoundingClientRect();
    const tabs = document.querySelector(".tabbar").getBoundingClientRect();
    const newest = document.querySelector("[data-messages]").lastElementChild;
    return {
        gap: tabs.top - field.bottom,
        scroll: window.scrollY,
        newest: newest.getBoundingClientRect().bottom,
        field: field.top,
    };
}"""

# Champ d'écriture au bureau (TAB-G16, D-587) : écart entre le bas du champ et le bas de
# l'écran, celui attendu (0,75 rem), bas du dernier message et haut du champ.
DESK_FIELD = """() => {
    const field = document.querySelector("[data-compose]").getBoundingClientRect();
    const newest = document.querySelector("[data-messages]").lastElementChild;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    return {
        gap: window.innerHeight - field.bottom,
        expected: 0.75 * rem,
        overflow: document.documentElement.scrollHeight - window.innerHeight,
        scroll: window.scrollY,
        newest: newest.getBoundingClientRect().bottom,
        field: field.top,
    };
}"""

pytestmark = pytest.mark.e2e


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


@contextmanager
def _browser(browser: Browser, username: str, viewport=DESK) -> Iterator[Page]:
    """Un autre navigateur (sa propre session), connecté avec ce compte."""
    context = browser.new_context(viewport=viewport, locale="fr-CH", timezone_id="Europe/Zurich")
    context.add_init_script(WATCH_CSP)
    try:
        page = context.new_page()
        _login(page, username)
        yield page
    finally:
        context.close()


def _create_group(page: Page, name: str, *members: str) -> str:
    """« Nouveau groupe » : nom et membres ; la conversation s'ouvre. Rend son adresse."""
    page.goto(f"{BASE_URL}/discussions/")
    # En tête de la page ; une liste vide le propose aussi dans sa carte (D-606).
    page.locator("main").get_by_role("link", name="Nouveau groupe").first.click()
    page.get_by_label(_label("Nom du groupe")).fill(name)
    for member in members:
        page.get_by_label(member, exact=True).check()
    page.get_by_role("button", name="Créer le groupe").click()
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
    return page.url


def _compose(page: Page):
    return page.get_by_label(_label("Message"))


def _read_by_the_technician(browser: Browser, url: str, name: str) -> None:
    """Le technicien ouvre le groupe, qui ne lui laisse aucun non-lu : les essais E2E partagent
    la base de démonstration, et les suivants lisent son menu (« Groupes de discussion »)."""
    with _browser(browser, "technicien.demo") as reader:
        reader.goto(url)
        expect(reader.get_by_role("heading", name=name, exact=True)).to_be_visible()
        reader.goto(f"{BASE_URL}/discussions/")
        row = reader.locator("main a.chat-row", has_text=name)
        expect(row).to_be_visible()
        expect(row.locator(".chat-badge")).to_have_count(0)


def _send(page: Page, text: str) -> None:
    """Un message en deux gestes (SC-004) : l'écrire, puis « Envoyer »."""
    _compose(page).fill(text)
    page.get_by_role("button", name="Envoyer", exact=True).click()
    expect(page.locator(".chat-msg--mine", has_text=text)).to_be_visible()
    expect(_compose(page)).to_have_value("")


def _today_separators(page: Page) -> int:
    return page.locator(".chat-day", has_text="Aujourd'hui").count()


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core sur l'écran affiché."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


def _until(page: Page, condition, seconds: float = 5) -> None:
    """Attend qu'une demande retenue par ``page.route`` soit là (sans délai fixe)."""
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "demande attendue absente"
        page.wait_for_timeout(50)


def _no_csp_violation(page: Page) -> None:
    assert page.evaluate("window.cspViolations || []") == []


def _big_photo() -> bytes:
    """Photo de 12 Mpx (4000 × 3000), le pire cas du terrain (D-061) : du grain sur un
    dégradé, que le JPEG compresse mal."""
    size = (4000, 3000)
    grain = Image.merge("RGB", [Image.effect_noise(size, 50) for _ in range(3)])
    gradient = Image.linear_gradient("L").resize(size)
    across = gradient.transpose(Image.Transpose.ROTATE_90).resize(size)
    picture = Image.blend(Image.merge("RGB", (gradient, across, gradient)), grain, 0.7)
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=93)
    return buffer.getvalue()


@PHONE
def test_a_message_reaches_the_other_browser_and_the_draft_stays(page: Page):
    """US1 et US2 : le bureau crée un groupe et écrit ; le technicien voit la pastille, ouvre
    le groupe, commence un brouillon ; le message suivant du bureau arrive chez lui sans
    recharger la page, en 20 s au plus, brouillon intact et sans second « Aujourd'hui » ; sa
    réponse arrive au bureau de la même façon ; ce qu'il écrit pendant un envoi reste
    (FR-007, FR-011, FR-018, SC-002, SC-004)."""
    token = _token()
    name = f"Chantier {token}"
    page.context.add_init_script(WATCH_CSP)
    with _browser(page.context.browser, "bureau.demo") as office:
        _create_group(office, name, TECHNICIAN)
        _send(office, f"Premier message {token}")

        # Pastille rouge sur la tuile de l'accueil et au menu, puis sur la rangée du groupe.
        _login(page, "technicien.demo")
        tile = page.locator(".quick-grid a", has_text="Groupes")
        expect(tile.locator(".quick-badge")).to_be_visible()
        page.goto(f"{BASE_URL}/discussions/")
        row = page.locator("a.chat-row", has_text=name)
        expect(row.locator(".chat-badge")).to_have_text("(1 non lu)")  # lu ainsi à l'écran
        row.click()
        expect(page.get_by_text(f"Premier message {token}")).to_be_visible()

        # Un brouillon en cours ; le bureau écrit : le message arrive sur la même page.
        page.evaluate("window.sameDocument = true")
        _compose(page).fill("Brouillon en cours")
        started = time.monotonic()
        _send(office, f"Deuxième message {token}")
        arrived = page.get_by_text(f"Deuxième message {token}")
        expect(arrived).to_be_visible(timeout=ARRIVAL_BUDGET_S * 1000)
        took = time.monotonic() - started
        # gstack-timing-ok: le délai est le critère lui-même (SC-002, environ 15 s attendues).
        assert took < ARRIVAL_BUDGET_S, f"{took:.1f} s"
        assert page.evaluate("window.sameDocument === true")
        expect(_compose(page)).to_have_value("Brouillon en cours")
        assert _today_separators(page) == 1

        # La réponse, en deux gestes ; elle arrive au bureau sans qu'il recharge.
        _send(page, f"Réponse {token}")
        expect(office.get_by_text(f"Réponse {token}")).to_be_visible(
            timeout=ARRIVAL_BUDGET_S * 1000
        )
        assert _today_separators(office) == 1

        # Texte écrit et fichier choisi pendant un envoi (photo lente au téléphone) : ils
        # restent une fois l'envoi abouti ; seul ce qui est parti est vidé (revue GStack).
        page.evaluate(
            """([sent, typed]) => {
                const form = document.querySelector("form.chat-compose");
                const field = form.querySelector("textarea");
                field.value = sent;
                form.requestSubmit();
                field.value = typed;
                const picked = new DataTransfer();
                picked.items.add(new File(["%PDF-1.4"], "plan.pdf", {type: "application/pdf"}));
                form.querySelector("input[type=file]").files = picked.files;
            }""",
            [f"Envoi lent {token}", "Écrit pendant l'envoi"],
        )
        expect(page.locator(".chat-msg--mine", has_text=f"Envoi lent {token}")).to_be_visible()
        expect(_compose(page)).to_have_value("Écrit pendant l'envoi")
        chosen = "document.querySelector('form.chat-compose input[type=file]').files.length"
        assert page.evaluate(chosen) == 1
        _no_csp_violation(page)
        _no_csp_violation(office)


@PHONE
def test_a_photo_from_the_phone_is_prepared_then_sent(page: Page, tmp_path):
    """US1 : une photo de 12 Mpx part du téléphone en trois gestes au plus (trombone, choix,
    « Envoyer ») ; elle est réduite dans le téléphone avant l'envoi, « Préparation des
    photos… » montré pendant ce temps avec l'envoi inactif (FR-008, SC-004 ; revue, constat
    de qualité n° 4)."""
    token = _token()
    photo = tmp_path / f"vanne-{token}.jpg"
    photo.write_bytes(_big_photo())
    assert photo.stat().st_size > 5_000_000
    page.context.add_init_script(WATCH_CSP)
    with _browser(page.context.browser, "bureau.demo") as office:
        _create_group(office, f"Photos {token}", TECHNICIAN)
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/discussions/")
    page.locator("a.chat-row", has_text=f"Photos {token}").click()
    posts = []
    page.on(
        "request",
        lambda request: (
            posts.append(request)
            if request.method == "POST" and request.url.endswith("/envoyer/")
            else None
        ),
    )
    page.evaluate(WATCH_PREPARATION)
    send = page.get_by_role("button", name="Envoyer", exact=True)
    page.get_by_label(_label(ATTACH)).set_input_files(photo)
    expect(page.locator("[data-chosen]")).to_contain_text(photo.name)
    expect(send).to_be_enabled(timeout=15_000)
    assert [True, True] in page.evaluate("window.preparation")
    send.click()
    sent = page.locator(".chat-msg--mine .chat-photo img")
    expect(sent).to_be_visible()
    expect(sent).to_have_attribute("alt", re.compile(r"^Photo 1"))
    (post,) = posts
    body = int(post.header_value("content-length") or 0)
    assert 0 < body < UPLOAD_BUDGET, f"envoi de {body} octets"
    _no_csp_violation(page)


def test_a_file_too_large_is_said_as_soon_as_it_is_chosen(page: Page, tmp_path):
    """Constat R52-1 : dans un groupe, un fichier de plus de 20 Mo est dit dès son choix, et
    « Envoyer » ne l'envoie pas : il reste choisi, rien n'est parti."""
    token = _token()
    name = f"devis-{token}.pdf"
    big = tmp_path / name
    with big.open("wb") as file:
        file.write(b"%PDF-1.4\n")
        file.seek(21 * 1024 * 1024)
        file.write(b"\0")
    with _browser(page.context.browser, "bureau.demo") as office:
        _create_group(office, f"Lourd {token}", TECHNICIAN)
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/discussions/")
    page.locator("a.chat-row", has_text=f"Lourd {token}").click()
    posts = []
    page.on(
        "request",
        lambda request: (
            posts.append(request)
            if request.method == "POST" and request.url.endswith("/envoyer/")
            else None
        ),
    )
    page.get_by_label(_label(ATTACH)).set_input_files(big)
    errors = page.locator("[data-errors]")
    refusal = (
        f"Le fichier « {name} » dépasse 20 Mo : réduisez-le, ou envoyez un PDF en plusieurs "
        "parties."
    )
    expect(errors).to_have_text(refusal)
    send = page.get_by_role("button", name="Envoyer", exact=True)
    expect(send).to_be_enabled(timeout=15_000)
    send.click()
    expect(errors).to_have_text(refusal)
    expect(page.locator("[data-chosen]")).to_contain_text(name)
    assert posts == []


@PHONE
def test_retract_then_archive_reach_the_open_conversation(page: Page):
    """US3 et US4 : l'auteur retire son message, qui devient « Message retiré » chez les
    autres sans recharger ; la Direction archive le groupe : la page ouverte du technicien
    passe en lecture seule, sans zone d'écriture, et le texte qu'il écrivait reste, à copier
    (FR-004, FR-013, FR-014, FR-016 ; cas limite de la spec)."""
    token = _token()
    name = f"Archive {token}"
    browser = page.context.browser
    page.context.add_init_script(WATCH_CSP)
    with _browser(browser, "bureau.demo") as office:
        url = _create_group(office, name, TECHNICIAN)
        _login(page, "technicien.demo")
        page.goto(url)
        _send(page, f"À retirer {token}")
        expect(office.get_by_text(f"À retirer {token}")).to_be_visible(
            timeout=ARRIVAL_BUDGET_S * 1000
        )

        mine = page.locator(".chat-msg--mine", has_text=f"À retirer {token}")
        mine.locator("summary", has_text="Actions du message").click()
        mine.get_by_role("button", name="Retirer").click()
        expect(page.locator(".chat-msg--mine .chat-text--retracted")).to_have_text("Message retiré")
        expect(page.get_by_text(f"À retirer {token}")).to_have_count(0)
        expect(office.get_by_text(f"À retirer {token}")).to_have_count(
            0, timeout=ARRIVAL_BUDGET_S * 1000
        )
        expect(office.locator(".chat-text--retracted")).to_have_text("Message retiré")

    # Cas limite de la spec : le technicien écrit encore quand le groupe est archivé ; son texte
    # reste à l'écran, à copier (revue GStack).
    draft = f"Brouillon {token}\nà garder"
    page.locator("form.chat-compose textarea").fill(draft)
    with _browser(browser, "direction.demo") as direction:
        direction.goto(f"{BASE_URL}/discussions/tous/")
        item = direction.locator(".chat-all .chat-row", has_text=name)
        expect(item).not_to_contain_text("À retirer")  # jamais un message (FR-002a)
        item.click()  # pas membre : la rangée mène aux réglages du groupe (F11, D-439)
        expect(direction.get_by_role("heading", name="Réglages du groupe")).to_be_visible()
        direction.get_by_role("button", name="Archiver le groupe").click()
        # Non membre, la Direction revient à « Tous les groupes », où le groupe est marqué.
        expect(
            direction.get_by_text("Groupe archivé : il reste lisible par ses membres.")
        ).to_be_visible()
        expect(direction.locator(".chat-all .chat-row", has_text=name)).to_contain_text("Archivé")

    expect(page.locator(".chat-notice", has_text=ARCHIVED)).to_be_visible(
        timeout=ARRIVAL_BUDGET_S * 1000
    )
    expect(page.locator("form.chat-compose")).to_have_count(0)
    expect(page.locator(".chat-kept-text")).to_have_value(draft)
    page.goto(f"{BASE_URL}/discussions/")
    archived = page.locator(".chat-archived")
    archived.locator("summary").click()
    expect(archived.locator("a.chat-row", has_text=name)).to_be_visible()
    _no_csp_violation(page)


@PHONE
def test_an_ended_session_stops_the_refresh_and_says_so(page: Page):
    """FR-011 : la session terminée, le rafraîchissement s'arrête et le dit ; la page ne
    reçoit jamais la page de connexion et la saisie reste (revue R7)."""
    token = _token()
    with _browser(page.context.browser, "bureau.demo") as office:
        url = _create_group(office, f"Session {token}", TECHNICIAN)
    _login(page, "technicien.demo")
    page.goto(url)
    _compose(page).fill("Texte à garder")
    page.context.clear_cookies()
    # La page redevient visible : un rafraîchissement part tout de suite.
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    ended = page.locator("form.chat-compose [role=alert]", has_text=SESSION_ENDED)
    expect(ended).to_be_visible(timeout=ARRIVAL_BUDGET_S * 1000)
    expect(_compose(page)).to_have_value("Texte à garder")
    expect(_compose(page)).to_be_disabled()
    expect(page.get_by_label(_label("Mot de passe"))).to_have_count(0)
    # R58-5 : « Se reconnecter », puis la conversation remet le texte, sans autre onglet.
    page.get_by_role("button", name="Se reconnecter").click()
    page.get_by_label(_label("Identifiant")).fill("technicien.demo")
    page.get_by_label(_label("Mot de passe")).fill(DEMO_PASSWORD)
    page.get_by_role("button", name="Se connecter").click()
    expect(page).to_have_url(url)
    expect(_compose(page)).to_have_value("Texte à garder")
    expect(page.get_by_role("status").filter(has_text="Votre saisie a été gardée")).to_be_visible()


@PHONE
def test_a_short_conversation_rests_the_field_on_the_tabs_without_scrolling(page: Page):
    """I-7 (Safari d'iPhone, sous-traitant) : dans une conversation courte, le champ d'écriture
    se pose sur les onglets et l'ouverture ne fait rien défiler, l'en-tête reste à l'écran ; une
    conversation plus haute que l'écran s'ouvre toujours sur son dernier message."""
    page.add_init_script(WATCH_CSP)
    _login(page, "bureau.demo")
    name = f"Court {_token()}"
    url = _create_group(page, name, TECHNICIAN)
    _send(page, "Un seul message.")
    page.goto(url)
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_in_viewport()
    geometry = page.evaluate(GEOMETRY)
    assert geometry["scroll"] == 0, geometry
    assert abs(geometry["gap"]) <= 1, geometry
    for index in range(1, 6):
        _send(page, f"Message {index} d'une conversation plus haute que l'écran.")
    page.set_viewport_size({"width": 390, "height": 520})
    page.goto(url)
    geometry = page.evaluate(GEOMETRY)
    assert geometry["scroll"] > 0, geometry
    assert geometry["newest"] <= geometry["field"] + 1, geometry
    assert abs(geometry["gap"]) <= 1, geometry
    _no_csp_violation(page)
    _read_by_the_technician(page.context.browser, url, name)


def test_the_group_name_stays_on_screen_while_reading(browser: Browser):
    """G2 et G16 (D-433) : au bureau, l'en-tête du groupe reste en haut quand on lit les
    messages, le champ dit à quel groupe part le message, et les notifications du groupe se
    coupent par un bouton écrit."""
    with _browser(browser, "bureau.demo", viewport={"width": 1280, "height": 600}) as page:
        name = f"Lecture {_token()}"
        url = _create_group(page, name, TECHNICIAN)
        for index in range(1, 9):
            _send(page, f"Message {index} pour remplir la page.")
        page.goto(url)
        expect(_compose(page)).to_have_attribute("placeholder", f"Écrire à {name}")
        assert page.evaluate("window.scrollY") > 0
        # TAB-G16 (D-587) : ouverte sur son dernier message, le champ collé à 0,75 rem du bas.
        seen = page.evaluate(DESK_FIELD)
        assert abs(seen["gap"] - seen["expected"]) <= 1, seen
        assert seen["newest"] <= seen["field"] + 1, seen
        expect(page.get_by_role("heading", name=name, exact=True)).to_be_in_viewport()
        page.get_by_role("button", name="Couper les notifications de ce groupe").click()
        # La ligne affichée : l'annonce au lecteur d'écran (role=status) dit la même phrase.
        muted = page.locator("[data-mute-line]")
        expect(muted).to_be_visible()
        expect(muted).to_contain_text("Notifications coupées pour ce groupe")
        page.get_by_role("button", name="Rétablir les notifications de ce groupe").click()
        mute = page.get_by_role("button", name="Couper les notifications de ce groupe")
        expect(mute).to_be_visible()
        # Au doigt (décision 17, I-23) : 44 px de haut (tests/e2e/test_chat_phone.py, D-701).
        page.set_viewport_size({"width": 390, "height": 844})
        box = mute.bounding_box()
        assert box and box["height"] >= 44 - 0.5, box
        _no_csp_violation(page)
    _read_by_the_technician(browser, url, name)


def test_group_screens_fit_from_320_to_1440_px_and_pass_axe(browser: Browser):
    """Listes, conversation, membres et création : aucun défilement de côté de 320 à 1440 px,
    aucune violation grave d'axe au téléphone et au bureau, aucun écart à la CSP."""
    token = _token()
    with _browser(browser, "bureau.demo") as office:
        url = _create_group(
            office, f"Largeurs {token} avec un nom de groupe assez long", TECHNICIAN
        )
        _send(office, f"Une adresse https://exemple.ch/{token}/{'tres-long-' * 6}fin")
        pages = [
            f"{BASE_URL}/discussions/",
            url,
            f"{url}membres/",
            f"{BASE_URL}/discussions/nouveau/",
        ]
        for width in WIDTHS:
            office.set_viewport_size({"width": width, "height": 800})
            for address in pages:
                office.goto(address)
                assert _no_horizontal_scroll(office), f"{address} à {width} px"
                if width in (390, 1280):
                    _accessible(office)
                _no_csp_violation(office)
    with _browser(browser, "technicien.demo", viewport={"width": 320, "height": 640}) as phone:
        for address in (f"{BASE_URL}/discussions/", url, f"{url}membres/"):
            phone.goto(address)
            assert _no_horizontal_scroll(phone), f"{address} à 320 px"
            _accessible(phone)
            _no_csp_violation(phone)


@PHONE
def test_a_video_and_a_thumb_reach_the_other_browser(page: Page, tmp_path):
    """US6 et US7 (lot L7, rang 19) : une vidéo trop lourde est refusée par la page avant
    l'envoi (D-516) ; une vidéo MP4 part avec « Envoi en cours… », dans un lecteur qui ne demande
    rien avant « Lire » (D-515), et elle est servie par plages (206) ; le pouce d'un autre membre
    arrive chez l'auteur sans recharger, avec son nom lisible à 320 px, puis s'enlève."""
    token = _token()
    clip = tmp_path / f"fuite-{token}.mp4"
    clip.write_bytes(videos.mp4())
    page.context.add_init_script(WATCH_CSP)
    with _browser(page.context.browser, "bureau.demo") as office:
        url = _create_group(office, f"Vidéo {token}", TECHNICIAN)
        files_asked = []
        office.on(
            "request",
            lambda request: files_asked.append(request.url) if FILES in request.url else None,
        )
        heavy = office.evaluate(
            """() => {
              const input = document.querySelector("input[type=file][data-max-video]");
              const transfer = new DataTransfer();
              const body = new Uint8Array(60 * 1024 * 1024);
              transfer.items.add(new File([body], "longue.mp4", {type: "video/mp4"}));
              input.files = transfer.files;
              input.dispatchEvent(new Event("change", {bubbles: true}));
              return input.files.length;
            }"""
        )
        assert heavy == 1
        _compose(office).fill("Avec la vidéo")
        posts = []
        office.on(
            "request",
            lambda request: posts.append(request.url) if "/envoyer/" in request.url else None,
        )
        office.get_by_role("button", name="Envoyer", exact=True).click()
        expect(office.locator("[data-errors]")).to_have_text(
            "La vidéo « longue.mp4 » dépasse 50 Mo : raccourcissez-la, ou filmez en qualité plus "
            "basse."
        )
        assert posts == []  # refusée par la page : rien n'est parti
        expect(_compose(office)).to_have_value("Avec la vidéo")

        held = []
        office.route("**/envoyer/", lambda route: held.append(route))
        office.get_by_label(_label(ATTACH)).set_input_files(clip)
        expect(office.locator("[data-chosen]")).to_contain_text(clip.name)
        office.get_by_role("button", name="Envoyer", exact=True).click()
        expect(office.locator("[data-sending]")).to_be_visible()
        _until(office, lambda: held)
        held[0].continue_()
        expect(office.locator("[data-sending]")).to_be_hidden()
        office.unroute("**/envoyer/")
        sent = office.locator(".chat-msg--mine .chat-video")
        expect(sent.locator("video")).to_have_attribute("preload", "none")
        expect(sent).to_contain_text(clip.name)
        expect(sent).to_contain_text("Vidéo")

        _login(page, "technicien.demo")
        page.goto(url)
        theirs = page.locator(".chat-msg", has=page.locator(".chat-video"))
        thumb = theirs.get_by_role("button", name=re.compile("^Pouce"))
        expect(thumb).to_have_attribute("aria-pressed", "false")
        thumb.click()
        expect(thumb).to_have_attribute("aria-pressed", "true")
        expect(theirs.locator(".chat-thumb-count")).to_have_text("1")
        expect(theirs.locator(".chat-thumb-names")).to_contain_text("Vous")

        mine = office.locator(".chat-msg--mine", has=office.locator(".chat-video"))
        expect(mine.locator(".chat-thumbs")).to_be_visible(timeout=ARRIVAL_BUDGET_S * 1000)
        expect(mine.locator(".chat-thumb-count")).to_have_text("1")
        office.set_viewport_size({"width": 320, "height": 700})
        expect(mine.locator(".chat-thumb-names")).to_be_visible()
        expect(mine.locator(".chat-thumb-names")).to_contain_text("Démo T.")
        assert _no_horizontal_scroll(office)
        assert files_asked == []  # aucune demande du fichier avant « Lire »

        source = sent.locator("video").get_attribute("src")
        status = office.evaluate(
            "async (url) => (await fetch(url, {headers: {Range: 'bytes=0-9'}})).status", source
        )
        assert status == 206
        thumb.click()
        expect(thumb).to_have_attribute("aria-pressed", "false")
        expect(mine.locator(".chat-thumbs")).to_be_hidden(timeout=ARRIVAL_BUDGET_S * 1000)
        _no_csp_violation(office)
    _no_csp_violation(page)


@PHONE
def test_a_thumb_never_closes_the_conversation(page: Page):
    """Revue R4 et R9 (D-517) : un échec du pouce laisse la conversation ouverte avec un message ;
    un rafraîchissement parti avant l'appui ne le défait pas ; un message retiré entre-temps est
    retiré de l'écran, sans erreur."""
    token = _token()
    page.context.add_init_script(WATCH_CSP)
    with _browser(page.context.browser, "bureau.demo") as office:
        url = _create_group(office, f"Pouce {token}", TECHNICIAN)
        _send(office, f"Premier {token}")
        _login(page, "technicien.demo")
        page.goto(url)
        first = page.locator(".chat-msg", has_text=f"Premier {token}")
        thumb = first.get_by_role("button", name=re.compile("^Pouce"))

        page.route("**/pouce/", lambda route: route.fulfill(status=500, body="panne"))
        thumb.click()
        expect(page.locator("[data-errors]")).to_have_text("Le pouce n'a pas abouti : réessayez.")
        expect(thumb).to_have_attribute("aria-pressed", "false")
        expect(_compose(page)).to_be_editable()
        page.unroute("**/pouce/")

        polls = []
        page.route("**/nouveaux/**", lambda route: polls.append(route))
        _until(page, lambda: polls, seconds=ARRIVAL_BUDGET_S)
        _send(office, f"Repère {token}")
        stale = polls[0].fetch()  # réponse calculée avant l'appui
        thumb.click()
        expect(thumb).to_have_attribute("aria-pressed", "true")
        polls[0].fulfill(response=stale)
        expect(page.locator(".chat-msg", has_text=f"Repère {token}")).to_be_visible()
        expect(thumb).to_have_attribute("aria-pressed", "true")
        expect(first.locator(".chat-thumb-count")).to_have_text("1")
        page.unroute("**/nouveaux/**")

        page.route("**/nouveaux/**", lambda route: route.abort())
        _send(office, f"Second {token}")
        page.reload()
        # Repérés par leur identifiant : le texte disparaît avec le retrait.
        sent = office.locator(".chat-msg--mine", has_text=f"Second {token}")
        expect(sent).to_be_visible()
        anchor = f"#{sent.get_attribute('id')}"
        mine, second = office.locator(anchor), page.locator(anchor)
        expect(second).to_contain_text(f"Second {token}")
        mine.locator("summary", has_text="Actions du message").click()
        mine.get_by_role("button", name="Retirer").click()
        expect(mine).to_contain_text("Message retiré")
        second.get_by_role("button", name=re.compile("^Pouce")).click()
        expect(second).to_contain_text("Message retiré")
        expect(page.locator("[data-errors]")).to_be_hidden()
        expect(_compose(page)).to_be_editable()
        page.unroute("**/nouveaux/**")
        _no_csp_violation(office)
    _no_csp_violation(page)
