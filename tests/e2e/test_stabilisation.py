"""Stabilisation de la V1 au téléphone (T1, spec 007) : photos préparées avant l'envoi,
motifs « À poursuivre » précisés, ``HEAD`` sans contenu.

Même serveur et mêmes comptes fictifs que tests/e2e/test_field.py ; chaque passage invente
ses propres demandes. Les images sont fabriquées par le code (aucun fichier binaire dans Git).
"""

import io
import os
import re
import secrets
import socket
import string
import time
from datetime import date, timedelta
from urllib.parse import urljoin, urlsplit

import pytest
from PIL import Image
from playwright.sync_api import Page, expect

from tests import files
from tests.e2e.test_field import DESKTOP, PHONE, SLOW_4G, TECHNICIAN, _field_url, _message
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
PHOTO_BUDGET_S = 15  # SC-001 : 95 s avant T1 (D-061)
PREPARED_BUDGET = 700 * 1024  # field.js, BUDGET
UPLOAD_BUDGET = PREPARED_BUDGET + 4096  # corps de l'envoi : la photo préparée et le formulaire
# Trace de la préparation (D-150), posée avant le choix de la photo : chaque fois que « Préparation
# des photos » paraît ou disparaît, l'état est noté avec celui des boutons d'envoi du formulaire.
# L'observateur voit chaque changement, même bref : le test ne dépend plus de la durée de la
# préparation (finie avant la vérification du libellé, elle faisait échouer la CI de main).
WATCH_PREPARATION = """() => {
    const status = document.querySelector("[data-preparing]");
    const form = status.closest("form");
    const sends = [...form.querySelectorAll("button[type=submit], button:not([type])")];
    window.preparation = [];
    new MutationObserver(() => {
        window.preparation.push([!status.hidden, sends.every((button) => button.disabled)]);
    }).observe(status, {attributes: true, attributeFilter: ["hidden"]});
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


def _big_photo() -> bytes:
    """Photo de 12 Mpx (4000 × 3000) d'environ 9 Mo, le pire cas mesuré en L6 (D-061) : du
    grain sur un dégradé, que le JPEG compresse mal."""
    size = (4000, 3000)
    grain = Image.merge("RGB", [Image.effect_noise(size, 50) for _ in range(3)])
    gradient = Image.linear_gradient("L").resize(size)
    across = gradient.transpose(Image.Transpose.ROTATE_90).resize(size)
    picture = Image.blend(Image.merge("RGB", (gradient, across, gradient)), grain, 0.7)
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=93)
    return buffer.getvalue()


def _planned_today(new_context, token: str) -> str:
    office = new_context(viewport=DESKTOP).new_page()
    _login(office, "bureau.demo")
    number = _new_request(office, token)
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())
    _logout(office)
    return number


def _phone(new_context) -> Page:
    phone = new_context(viewport=PHONE).new_page()
    _login(phone, "technicien.demo")
    return phone


def _file_size(page: Page, link) -> tuple[int, int]:
    """Le lien d'une photo ouvre sa page (D-679) : le fichier gardé est celui qu'elle montre."""
    viewer = page.request.get(urljoin(f"{BASE_URL}/", link.get_attribute("href")))
    shown = re.search(r'<img class="viewer-photo" src="([^"]+)"', viewer.text())
    assert viewer.ok and shown, viewer.url
    response = page.request.get(urljoin(f"{BASE_URL}/", shown[1]))
    assert response.ok and response.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(response.body())) as stored:
        return stored.size


def _stored_size(page: Page) -> tuple[int, int]:
    """La seule photo de l'intervention : sa vignette ne dit pas le nom du fichier (D-819)."""
    return _file_size(page, page.get_by_role("link", name=re.compile("^Photo 1 sur 1, ")))


def _send_a_big_photo(new_context, tmp_path) -> float:
    """Le parcours entier, sur une intervention neuve ; les secondes, du choix de la photo à la
    confirmation. Tout est vérifié ici, poids de l'envoi compris, sauf la durée."""
    token = _token()
    photo = tmp_path / f"grande-{token}.jpg"
    photo.write_bytes(_big_photo())
    assert 8_000_000 < photo.stat().st_size < 10_500_000
    number = _planned_today(new_context, token)
    phone = _phone(new_context)
    phone.goto(_field_url(number, "photos/"))
    posts = []
    phone.on(
        "request",
        lambda request: (
            posts.append(request)
            if request.method == "POST" and request.url.endswith("/photos/")
            else None
        ),
    )
    cdp = phone.context.new_cdp_session(phone)
    cdp.send("Network.enable")
    cdp.send("Network.emulateNetworkConditions", SLOW_4G)
    gallery = phone.get_by_label(_label("Choisir des photos"))
    send = phone.get_by_role("button", name="Envoyer les photos")
    phone.evaluate(WATCH_PREPARATION)
    started = time.monotonic()
    gallery.set_input_files(photo)
    expect(send).to_be_enabled(timeout=PHOTO_BUDGET_S * 2000)
    prepared = time.monotonic() - started
    # Préparation vue de bout en bout, quelle que soit sa durée : « Préparation des photos »
    # montré avec l'envoi inactif (rien ne part), puis retiré avec l'envoi rendu.
    assert phone.evaluate("window.preparation") == [[True, True], [False, False]]
    preparing = phone.locator("[data-preparing]")  # le message que lit un lecteur d'écran
    expect(preparing).to_have_attribute("role", "status")
    expect(preparing).to_have_text("Préparation des photos…")
    (chosen,) = gallery.evaluate("input => [...input.files].map(f => [f.name, f.type, f.size])")
    send.click()
    expect(phone.locator("ul.messages").get_by_text("Photo ajoutée.", exact=True)).to_be_visible(
        timeout=PHOTO_BUDGET_S * 2000
    )
    elapsed = time.monotonic() - started
    cdp.detach()
    (post,) = posts
    body = int(post.header_value("content-length") or 0)
    print(
        f"Photo de 12 Mpx en 4G lente : préparée en {prepared:.1f} s, envoyée et confirmée en"
        f" {elapsed:.1f} s ; photo préparée de {chosen[2]} octets, requête de {body} octets"
    )
    assert chosen[:2] == [photo.name, "image/jpeg"]
    assert chosen[2] <= PREPARED_BUDGET
    assert 0 < body < UPLOAD_BUDGET
    phone.goto(_field_url(number, "photos/"))
    assert max(_stored_size(phone)) == 2048
    return elapsed


def test_a_12_mpx_photo_leaves_in_under_15_s_on_slow_4g(new_context, tmp_path):
    """SC-001 : préparée dans le téléphone, la photo part et est confirmée en moins de 15 s en
    « 4G lente », choix de la photo compris ; le serveur la garde à 2048 points au plus.

    Le temps dépend aussi de la charge de la machine d'essai : au-delà du budget, une seconde et
    dernière mesure, sur une autre intervention, décide (D-873)."""
    elapsed = _send_a_big_photo(new_context, tmp_path)
    if elapsed >= PHOTO_BUDGET_S:
        elapsed = _send_a_big_photo(new_context, tmp_path)
    # gstack-timing-ok: le budget de temps est le critère SC-001 lui-même (environ 7 s mesurés).
    assert elapsed < PHOTO_BUDGET_S, f"{elapsed:.1f} s, deux fois"


def test_a_choice_emptied_during_preparation_stays_empty(new_context, tmp_path):
    """Choix vidé pendant la préparation : la photo préparée n'y revient pas (revue de T1). Ici, la
    photo d'un rapport « À poursuivre », un champ sans vignettes."""
    token = _token()
    photo = tmp_path / f"videe-{token}.jpg"
    photo.write_bytes(_big_photo())
    number = _planned_today(new_context, token)
    phone = _phone(new_context)
    phone.goto(_field_url(number, "terminer/"))
    phone.get_by_label("À poursuivre", exact=True).check()
    cdp = phone.context.new_cdp_session(phone)
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})  # téléphone lent : préparation longue
    gallery = phone.locator("input[type=file][name=photo]")
    send = phone.locator("form.visit-form button.cta")
    gallery.set_input_files(photo)
    expect(send).to_be_disabled()  # préparation en cours
    gallery.set_input_files([])
    expect(send).to_be_enabled(timeout=PHOTO_BUDGET_S * 2000)
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
    cdp.detach()
    assert gallery.evaluate("input => input.files.length") == 0
    expect(phone.get_by_role("status").filter(has_text="Préparation des photos")).to_be_hidden()


def test_a_chosen_photo_is_seen_and_taken_out_before_sending(new_context, tmp_path):
    """Page « Photos » d'une intervention (recette R10-11, R10-9 ; D-819) : les photos choisies se
    voient et se retirent ; après un refus, le message a toute la largeur, sous les deux tuiles, et
    les autres restent ; une photo envoyée se retire par la croix de sa vignette."""
    token = _token()
    good, other, bad = (tmp_path / f"{name}-{token}.jpg" for name in ("mur", "sol", "abimee"))
    good.write_bytes(files.image_bytes("JPEG", (400, 300)))
    other.write_bytes(files.image_bytes("JPEG", (300, 400)))
    bad.write_bytes(b"\xff\xd8\xff\xe0" + b"pas une photo" * 50)
    number = _planned_today(new_context, token)
    phone = _phone(new_context)
    phone.goto(_field_url(number, "photos/"))
    gallery = phone.get_by_label(_label("Choisir des photos"))
    gallery.set_input_files([good, bad, other])
    expect(phone.locator(".picked-item")).to_have_count(3)
    phone.get_by_role("button", name="Retirer la photo 3").click()
    expect(phone.get_by_text("2 photos choisies")).to_be_visible()
    phone.get_by_role("button", name="Envoyer les photos").click()
    expect(phone.locator(".picked-item--refused .picked-name")).to_have_text(bad.name)
    error, pair = phone.locator("#id_gallery_error"), phone.locator(".file-pair")
    assert abs(error.bounding_box()["width"] - pair.bounding_box()["width"]) < 2
    phone.get_by_role("button", name="Retirer la photo 2").click()
    expect(error).to_have_count(0)
    phone.get_by_role("button", name="Envoyer les photos").click()
    _message(phone, "Photo ajoutée.")
    phone.goto(_field_url(number, "photos/"))
    expect(phone.locator(".photo-grid > li")).to_have_count(1)
    expect(phone.get_by_text(good.name)).to_have_count(0)
    phone.locator(".photo-grid .picked-remove").click()
    phone.locator(".photo-grid button.danger").click()
    _message(phone, "Photo retirée.")


def test_a_photo_the_phone_reads_but_the_server_refuses_leaves_as_jpeg(new_context, tmp_path):
    """SC-002 : sur iPhone, une photo HEIC ; ici, une image BMP que Chromium lit et que le
    serveur refuse : préparée dans le téléphone, elle part en JPEG et elle est acceptée."""
    token = _token()
    picture = tmp_path / f"plan-{token}.bmp"
    picture.write_bytes(files.image_bytes("BMP", (1200, 900)))
    number = _planned_today(new_context, token)
    phone = _phone(new_context)
    phone.goto(_field_url(number, "photos/"))
    phone.get_by_label(_label("Choisir des photos")).set_input_files(picture)
    phone.get_by_role("button", name="Envoyer les photos").click()
    _message(phone, "Photo ajoutée.")
    phone.goto(_field_url(number, "photos/"))
    assert _stored_size(phone) == (1200, 900)


def test_a_photo_the_phone_cannot_read_leaves_as_it_is(new_context, tmp_path):
    """Le téléphone n'y arrive pas : l'original part, le serveur décide comme avant."""
    token = _token()
    broken = tmp_path / f"abimee-{token}.jpg"
    broken.write_bytes(b"\xff\xd8\xff\xe0" + b"pas une photo" * 50)
    number = _planned_today(new_context, token)
    phone = _phone(new_context)
    phone.goto(_field_url(number, "photos/"))
    phone.get_by_label(_label("Choisir des photos")).set_input_files(broken)
    phone.get_by_role("button", name="Envoyer les photos").click()
    # Le nom d'origine, en .jpg : la photo n'a pas été préparée.
    refused = f"« {broken.name} » n'est pas une image PNG, JPEG ou WebP."
    expect(phone.get_by_text(refused, exact=True)).to_be_visible()
    expect(phone.locator("ul.messages")).to_have_count(0)


def test_to_continue_with_an_access_reason_and_a_photo(new_context, tmp_path):
    """US2 : la raison d'accès n'apparaît qu'avec « Accès impossible » ; le serveur l'exige ;
    la photo jointe rejoint les photos et le bureau la voit avec le motif."""
    token = _token()
    door = tmp_path / f"porte-{token}.jpg"
    door.write_bytes(files.image_bytes("JPEG", (3000, 2000)))
    number = _planned_today(new_context, token)
    phone = _phone(new_context)
    phone.goto(_field_url(number, "terminer/"))
    phone.get_by_label("À poursuivre", exact=True).check()
    access = phone.locator(".continue-access")
    expect(access).to_be_hidden()
    phone.get_by_label("Accès impossible", exact=True).check()
    expect(access).to_be_visible()
    assert _no_horizontal_scroll(phone)
    _accessible(phone)
    phone.get_by_label("Client absent", exact=True).check()
    phone.get_by_role("button", name="Envoyer le rapport", exact=True).click()
    # Sous le titre du groupe refusé (D-609), et dans le bandeau en lien vers la carte (R-97).
    missing = "Choisissez pourquoi l'accès est impossible."
    reasons = phone.get_by_role("radiogroup", name="Pourquoi l'accès est impossible")
    expect(reasons.get_by_text(missing)).to_be_visible()
    link = phone.get_by_role("alert").get_by_role("link", name=missing)
    expect(link).to_have_attribute("href", "#resultat")
    phone.get_by_label("Clé non disponible", exact=True).check()
    phone.get_by_label(_label("Photo (facultatif)")).set_input_files(door)
    phone.get_by_role("button", name="Envoyer le rapport", exact=True).click()
    _message(phone, "Rapport envoyé au bureau. L'intervention attend une nouvelle date.")
    expect(phone.get_by_text("accès impossible (clé non disponible).")).to_be_visible()  # R12-1
    photo_link = phone.get_by_role("link", name="Voir la photo du motif")
    expect(photo_link).to_be_visible()
    _logout(phone)

    office = new_context(viewport=DESKTOP).new_page()
    _login(office, "bureau.demo")
    office.goto(f"{BASE_URL}/a-reprogrammer/")
    row = office.locator("tr").filter(has_text=number)
    expect(row).to_contain_text("Accès impossible (clé non disponible)")
    size = _file_size(office, row.get_by_role("link", name="Voir la photo du motif"))
    assert size == (2048, 1365)  # préparée dans le téléphone, gardée à 2048 points
    _accessible(office)
    _logout(office)


def _raw_head(path: str) -> tuple[bytes, bytes]:
    """Réponse brute du serveur à HEAD : en-têtes et ce qui suit, jusqu'à la fermeture."""
    address = urlsplit(BASE_URL)
    with socket.create_connection((address.hostname, address.port or 80), timeout=10) as sock:
        request = f"HEAD {path} HTTP/1.1\r\nHost: {address.netloc}\r\nConnection: close\r\n\r\n"
        sock.sendall(request.encode("ascii"))
        received = b""
        while chunk := sock.recv(65536):
            received += chunk
    head, _, rest = received.partition(b"\r\n\r\n")
    return head, rest


@pytest.mark.parametrize("path", ["/connexion/", "/healthz"])
def test_head_answers_200_without_content_on_public_pages(path):
    """SC-004, sur le vrai serveur (gunicorn) : aucun octet après les en-têtes."""
    head, rest = _raw_head(path)
    assert head.startswith(b"HTTP/1.1 200"), head[:40]
    assert rest == b""


def test_the_tab_icon_is_served(page: Page):
    page.goto(f"{BASE_URL}/connexion/")
    for selector, kind in (
        ('link[rel="icon"][type="image/svg+xml"]', "image/svg+xml"),
        ('link[rel="icon"][type="image/png"]', "image/png"),
    ):
        href = page.locator(selector).get_attribute("href")
        response = page.request.get(urljoin(f"{BASE_URL}/", href))
        assert response.ok and response.headers["content-type"].startswith(kind)
    assert re.search(r"/static/core/icons/favicon", page.content())


def test_a_closed_door_takes_three_taps(new_context):
    """« Personne sur place ? », « Occupant absent », envoyer : rien à signer (R13-5, D-810)."""
    number = _planned_today(new_context, _token())
    phone = _phone(new_context)
    phone.goto(_field_url(number))
    phone.get_by_role("link", name="Personne sur place ?").click()
    expect(phone.get_by_label("Accès impossible", exact=True)).to_be_checked()
    expect(phone.locator(".visit-proof")).to_be_visible()
    phone.get_by_label("Occupant absent", exact=True).check()
    expect(phone.locator(".visit-proof")).to_be_hidden()
    assert _no_horizontal_scroll(phone)
    _accessible(phone)
    phone.get_by_role("button", name="Envoyer le rapport", exact=True).click()
    _message(phone, "Rapport envoyé au bureau. L'intervention attend une nouvelle date.")
    expect(phone.get_by_text("accès impossible (occupant absent).")).to_be_visible()


def test_the_report_of_a_job_that_continues_tomorrow_never_says_finish(new_context):
    """« Continue … comme prévu », coché d'avance avant le dernier jour : le bouton dit « Envoyer
    le rapport », et « Terminer » seulement quand le travail est fini (R12-5, D-811)."""
    office = new_context(viewport=DESKTOP).new_page()
    _login(office, "bureau.demo")
    number = _new_request(office, _token())
    # Dix jours : il reste un jour ouvré, même la veille d'un long week-end.
    last = (date.fromisoformat(_today()) + timedelta(days=10)).isoformat()
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today(), last=last)
    _logout(office)
    phone = _phone(new_context)
    phone.goto(_field_url(number, "terminer/"))
    continues = phone.get_by_role("radio", name=re.compile(r"^Continue .+, comme prévu$"))
    send = phone.get_by_role("button", name="Envoyer le rapport", exact=True)
    finish = phone.get_by_role("button", name="Terminer et envoyer le rapport", exact=True)
    expect(continues).to_be_checked()
    expect(send).to_be_visible()
    expect(finish).to_have_count(0)
    phone.get_by_label("Intervention terminée", exact=True).check()
    expect(finish).to_be_visible()
    expect(send).to_have_count(0)
    continues.check()
    expect(send).to_be_visible()
    assert _no_horizontal_scroll(phone)
    _accessible(phone)
