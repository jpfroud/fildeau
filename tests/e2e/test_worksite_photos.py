"""Les photos d'un chantier au téléphone (recette du 22.12.2026, D-679 à D-682) : ce qu'on va
envoyer se voit et se retire, un envoi refusé garde tout, et une photo s'ouvre en grand dans
l'application. Mêmes comptes et données fictifs que tests/e2e/test_worksites.py."""

import re
import secrets
import string
from datetime import timedelta

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout
from tests.e2e.test_chat import _create_group
from tests.e2e.test_worksites import (
    BASE_URL,
    DEMO_PASSWORD,
    PHONE,
    REQUIRED,
    _accessible,
    _add_step,
    _create,
    _label,
    _login,
    _no_horizontal_scroll,
    _today,
)
from tests.files import image_bytes

TOUCH = {"viewport": PHONE, "has_touch": True, "is_mobile": True}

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


def _png(name: str, side: int = 8) -> dict:
    return {
        "name": f"{name}.png",
        "mimeType": "image/png",
        "buffer": image_bytes(size=(side, side)),
    }


def _site(page: Page) -> str:
    """Un chantier et son étape en cours, vus par l'ouvrier de l'équipe ; l'adresse de sa fiche."""
    token = _token()
    _login(page, "bureau.demo")
    number = _create(page, token, f"Villa {token}")
    today = _today()
    _add_step(page, "Pose des colonnes", today, today + timedelta(days=5))
    logout(page)
    _login(page, "technicien.demo")
    return f"{BASE_URL}/chantiers/{number}/"


def _names(page: Page) -> list[str]:
    """Les fichiers qui partiraient, dans l'ordre, sans leur extension : une photo réduite par le
    téléphone devient un JPEG."""
    return page.locator("#id_gallery").evaluate(
        "(input) => [...input.files].map((file) => file.name.replace(/\\.[a-z]+$/, ''))"
    )


@pytest.mark.browser_context_args(**TOUCH)
def test_a_refused_send_keeps_the_photos(page: Page):
    """R33-1, R33-5, R33-7 : choisir, voir, retirer ; ce qui manque est dit avant l'envoi ; une
    photo que le serveur refuse est montrée, les autres et le texte restent, et un deuxième envoi
    les enregistre une seule fois."""
    sheet = _site(page)
    page.goto(f"{sheet}observations/nouvelle/")
    # L'étape en cours de la personne est déjà choisie (R33-11).
    expect(page.locator("#id_step option:checked")).to_have_text("Pose des colonnes")
    gallery = page.get_by_label(_label("Choisir des photos"))
    fake = {"name": "abimee.png", "mimeType": "image/png", "buffer": b"%PDF-1.4 rien d'une photo"}
    gallery.set_input_files(files=[_png("mur", 40), fake, _png("sol", 24)])
    expect(page.get_by_text("3 photos choisies")).to_be_visible()
    page.get_by_label(_label("Prendre une photo")).set_input_files(files=[_png("vanne", 32)])
    expect(page.get_by_text("4 photos choisies")).to_be_visible()
    page.get_by_role("button", name="Retirer la photo 3").click()
    expect(page.get_by_text("3 photos choisies")).to_be_visible()
    assert _names(page) == ["mur", "abimee", "vanne"]
    remove = page.get_by_role("button", name="Retirer la photo 1").bounding_box()
    assert min(remove["width"], remove["height"]) >= 44
    # Avant l'envoi : rien ne part, le message est sous le champ, le champ est prêt à recevoir.
    sent = []
    page.on("request", lambda request: sent.append(request) if request.method == "POST" else None)
    save = page.get_by_role("button", name="Enregistrer l'observation")
    save.click()
    text = page.get_by_label(_label("Votre observation"))
    expect(page.get_by_text("Écrivez l'observation.")).to_be_visible()
    expect(text).to_be_focused()
    assert sent == []
    text.fill("Mur humide derrière la colonne")
    expect(page.get_by_text("Écrivez l'observation.")).to_have_count(0)
    # Refusée par le serveur : la page revient avec tout, et montre laquelle.
    save.click()
    error = page.locator("#id_gallery_error")
    expect(error).to_contain_text("abimee.png")
    assert len(sent) == 1
    expect(text).to_have_value("Mur humide derrière la colonne")
    expect(page.locator(".picked-item--refused .picked-name")).to_have_text("abimee.png")
    assert _names(page) == ["mur", "abimee", "vanne"]
    expect(page.locator("#id_gallery")).to_have_attribute("aria-invalid", "true")
    _accessible(page)
    assert _no_horizontal_scroll(page)
    page.get_by_role("button", name="Retirer la photo 2").click()
    expect(error).to_have_count(0)
    expect(page.get_by_text("corrigez les éléments signalés")).to_have_count(0)
    save.click()
    expect(page.get_by_text("Observation enregistrée.")).to_be_visible()
    page.goto(f"{sheet}?onglet=photos")
    expect(page.locator(".ws-gallery img")).to_have_count(2)


@pytest.mark.browser_context_args(**TOUCH)
def test_a_light_photo_never_goes_before_the_heavy_ones_chosen_first(page: Page):
    """Une photo prise pendant que les précédentes se préparent garde sa place."""
    page.goto(f"{_site(page)}observations/nouvelle/")
    page.get_by_label(_label("Choisir des photos")).set_input_files(files=[_png("lourde", 3000)])
    page.get_by_label(_label("Prendre une photo")).set_input_files(files=[_png("legere")])
    expect(page.locator(".picked-item")).to_have_count(2)
    assert _names(page) == ["lourde", "legere"]


@pytest.mark.browser_context_args(**TOUCH)
def test_no_more_than_ten_photos_and_never_none(page: Page):
    sheet = _site(page)
    page.goto(f"{sheet}photos/ajouter/")
    send = page.get_by_role("button", name="Envoyer les photos")
    send.click()
    expect(page.get_by_text("Choisissez au moins une photo.")).to_be_visible()
    gallery = page.get_by_label(_label("Choisir des photos"))
    gallery.set_input_files(files=[_png(f"photo-{rank}") for rank in range(12)])
    expect(page.get_by_text("les 2 dernières ne sont pas prises")).to_be_visible()
    # Le message d'avant est parti avec les photos (R33-5).
    expect(page.get_by_text("Choisissez au moins une photo.")).to_have_count(0)
    # Les mêmes, choisies une deuxième fois, ne comptent pas deux fois.
    for rank in range(10, 0, -1):
        page.get_by_role("button", name=f"Retirer la photo {rank}", exact=True).click()
    gallery.set_input_files(files=[_png("a"), _png("b", 16)])
    expect(page.get_by_text("2 photos choisies")).to_be_visible()
    assert _names(page) == ["a", "b"]
    send.click()
    expect(page.get_by_text("2 photos ajoutées à l'étape « Pose des colonnes ».")).to_be_visible()


@pytest.mark.browser_context_args(**TOUCH)
def test_a_photo_opens_large_and_closes_where_it_was(page: Page):
    """R33-2, R33-3 : depuis la fiche, la photo en grand, la suivante, puis « Fermer »."""
    sheet = _site(page)
    page.goto(f"{sheet}photos/ajouter/")
    page.get_by_label(_label("Choisir des photos")).set_input_files(
        files=[_png("un", 40), _png("deux", 32), _png("trois", 24)]
    )
    expect(page.get_by_text("3 photos choisies")).to_be_visible()
    page.get_by_role("button", name="Envoyer les photos").click()
    expect(page.get_by_text("3 photos ajoutées")).to_be_visible()
    page.goto(sheet)
    # « +1 » sur la deuxième : elle s'ouvre, et les autres se suivent.
    page.locator(".ws-more").first.click()
    expect(page.locator(".viewer-rank")).to_have_text("2 sur 3")
    expect(page.get_by_role("heading", name="Pose des colonnes")).to_be_visible()
    _accessible(page)
    assert _no_horizontal_scroll(page)
    page.get_by_role("link", name="Suivante").click()
    expect(page.locator(".viewer-rank")).to_have_text("3 sur 3")
    expect(page.get_by_role("link", name="Suivante")).to_have_count(0)
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".viewer-rank")).to_have_text("2 sur 3")
    page.get_by_role("link", name="Précédente").click()
    expect(page.locator(".viewer-rank")).to_have_text("1 sur 3")
    expect(page.get_by_role("link", name="Précédente")).to_have_count(0)
    page.get_by_role("link", name="Fermer").click()
    expect(page).to_have_url(re.compile(re.escape(sheet)))
    expect(page.get_by_role("heading", name="Pose des colonnes")).to_be_visible()


@pytest.mark.browser_context_args(**TOUCH)
def test_a_message_started_waits_while_a_photo_is_open(page: Page):
    """D-679 : dans une conversation, ce qu'on écrivait est encore là en fermant la photo."""
    _login(page, "bureau.demo")
    token = _token()
    _create_group(page, f"Groupe {token}")
    compose = page.locator("[data-compose] textarea")
    page.locator("[data-compose] input[type=file]").set_input_files(files=[_png(token, 48)])
    compose.fill(f"Photo {token}")
    page.locator("[data-compose] button[type=submit]").click()
    photo = page.locator(".chat-msg--mine .chat-photo").last
    expect(photo).to_be_visible()
    expect(compose).to_have_value("")
    compose.fill(f"La suite {token}")
    photo.click()
    expect(page.locator(".viewer-photo")).to_be_visible()
    page.get_by_role("link", name="Fermer").click()
    expect(page.locator("[data-compose] textarea")).to_have_value(f"La suite {token}")
    expect(page.locator(".chat-msg--mine .chat-photo").last).to_be_visible()
