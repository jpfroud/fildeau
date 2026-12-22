"""Logo de l'entreprise lisible sur l'écran noir et sur le papier (recette R57-1, D-715).

Des lettres foncées sur fond transparent, le logo d'un papier à lettres, disparaissaient sur le
fond noir de l'application. Images inventées ici, jamais le logo d'une vraie entreprise.
"""

import contextlib
import fcntl
import hashlib
import html
import io

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.urls import reverse
from PIL import Image

from apps.core import decoding, logo
from apps.core.models import SiteSettings
from tests import files

CLEAR = (0, 0, 0, 0)
WHITE, BLACK = (255, 255, 255, 255), (0, 0, 0, 255)
INK, SNOW = (20, 24, 30, 255), (240, 244, 250, 255)
BLUE, GREEN = (20, 130, 250, 255), (90, 200, 20, 255)
SIZE = (400, 160)


def drawn(*marks, ground=CLEAR, size=SIZE) -> Image.Image:
    """Un logo de traits l'un sous l'autre, de ces couleurs, sur ce fond."""
    image = Image.new("RGBA", size, ground)
    height = size[1] // (2 * len(marks))
    for rank, colour in enumerate(marks):
        top = height // 2 + 2 * rank * height
        image.paste(colour, (size[0] // 10, top, size[0] - size[0] // 10, top + height))
    return image


def colours(image: Image.Image, count: int) -> list:
    """La couleur de chaque trait, lue en son milieu."""
    height = image.height // (2 * count)
    return [
        image.getpixel((image.width // 2, height // 2 + 2 * rank * height + height // 2))
        for rank in range(count)
    ]


def encoded(image: Image.Image, fmt="PNG", **options) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **options)
    return buffer.getvalue()


# Le calcul -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("marks", "on_screen", "on_paper"),
    [
        # Noir, et une goutte bleue : le noir devient blanc à l'écran, le bleu reste bleu.
        ((BLACK, BLUE), (WHITE, (5, 115, 235, 255)), (BLACK, BLUE)),
        ((INK, INK), ((225, 229, 235, 255),) * 2, (INK, INK)),
        # Le logo d'un écran sombre : l'inverse, comme dans le rapport PDF (D-459).
        ((WHITE, BLUE), (WHITE, BLUE), (BLACK, (5, 115, 235, 255))),
        ((SNOW, GREEN), (SNOW, GREEN), ((5, 9, 15, 255), (125, 235, 55, 255))),
        # Des couleurs vives seulement : elles se lisent des deux côtés.
        ((BLUE, GREEN), (BLUE, GREEN), (BLUE, GREEN)),
        # Une couleur presque noire s'éclaircit et garde sa teinte.
        (((0, 0, 90, 255),) * 2, ((165, 165, 255, 255),) * 2, ((0, 0, 90, 255),) * 2),
    ],
)
def test_the_letters_read_on_both_grounds_and_the_colours_stay(marks, on_screen, on_paper):
    image = drawn(*marks)
    assert colours(logo.readable(image, on_dark=True), 2) == list(on_screen)
    assert colours(logo.readable(image, on_dark=False), 2) == list(on_paper)
    assert logo.readable(image, on_dark=True).getpixel((2, 2))[3] == 0  # la transparence reste


@pytest.mark.parametrize(
    "image",
    [
        drawn(BLACK, BLUE).convert("RGB"),  # JPEG : jamais de transparence
        drawn(BLACK, BLUE, ground=WHITE),  # un fond blanc à lui
        drawn(WHITE, BLUE, ground=INK),  # un fond noir à lui
        drawn(BLACK, ground=CLEAR, size=(100, 100)).crop((10, 26, 90, 74)),  # tout est encre
        Image.new("RGBA", (1, 1), BLACK),
        Image.new("RGBA", (1, 1), CLEAR),
        Image.new("RGBA", (40, 20), CLEAR),  # rien à voir
    ],
)
def test_a_logo_with_its_own_ground_never_changes(image):
    assert logo.readable(image, on_dark=True) is image
    assert logo.readable(image, on_dark=False) is image


def test_a_wide_faint_shadow_does_not_count_as_dark_letters():
    """Lettres blanches et leur ombre, plus large qu'elles mais presque transparente."""
    image = Image.new("RGBA", SIZE, CLEAR)
    image.paste((0, 0, 0, 40), (20, 20, 380, 110))
    image.paste(WHITE, (40, 40, 360, 70))
    assert logo.readable(image, on_dark=True) is image
    printed = logo.readable(image, on_dark=False)
    assert printed.getpixel((200, 55)) == BLACK
    assert printed.getpixel((200, 90)) == (255, 255, 255, 40)  # l'ombre n'y salit rien


def test_half_transparent_edges_keep_their_opacity():
    image = drawn(BLACK, BLACK)
    image.paste((0, 0, 0, 128), (40, 0, 360, 10))
    shown = logo.readable(image, on_dark=True)
    assert shown.getpixel((200, 5)) == (255, 255, 255, 128)
    assert shown.getchannel("A").tobytes() == image.getchannel("A").tobytes()


@pytest.mark.parametrize("marks", [(BLACK, BLUE), (INK, GREEN), ((60, 20, 10, 255), INK)])
def test_the_paper_version_is_the_exact_opposite_of_the_screen_one(marks):
    """Une seule fonction pour les deux sens : ce qui est fait pour l'écran se défait sur papier."""
    image = drawn(*marks)
    shown = logo.readable(image, on_dark=True)
    assert shown is not image
    assert logo.readable(shown, on_dark=False).tobytes() == image.tobytes()


def test_a_new_calculation_changes_the_address_of_the_logo():
    """Le navigateur garde le logo un jour : si cette empreinte change, le calcul a changé, et
    ``logo.RENDERING`` augmente avec elle (l'adresse porte ce nombre)."""
    digest = hashlib.sha256()
    for marks in ((BLACK, BLUE), (WHITE, GREEN), (INK, (120, 40, 10, 255)), ((97, 97, 97, 255),)):
        for on_dark in (True, False):
            digest.update(logo.readable(drawn(*marks), on_dark=on_dark).tobytes())
    assert (logo.RENDERING, digest.hexdigest()[:16]) == (2, "e57a8de3a40dffaf")


# Le logo gardé et ses deux versions ------------------------------------------------------------


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    for version in (logo.for_screen, logo.for_paper):
        version.cache_clear()
    yield settings.MEDIA_ROOT
    for version in (logo.for_screen, logo.for_paper):
        version.cache_clear()


def kept(content: bytes, extension="png") -> str:
    name = f"reglages/2026/{hashlib.sha256(content).hexdigest()[:32]}.{extension}"
    return default_storage.save(name, ContentFile(content))


def _palette(*marks) -> Image.Image:
    """Le même logo en 256 couleurs, dont une transparente (PNG léger)."""
    return drawn(*marks).quantize()


@pytest.mark.parametrize(
    ("content", "extension"),
    [
        (encoded(drawn(BLACK, BLACK)), "png"),
        (encoded(drawn(BLACK, BLACK), "WEBP", lossless=True), "webp"),
        (encoded(drawn(BLACK, BLACK).convert("LA")), "png"),
        (encoded(_palette(BLACK, BLACK)), "png"),
        (encoded(drawn(BLACK, BLACK, size=(2_000, 800))), "png"),  # réduit
    ],
    ids=["png", "webp", "gris", "palette", "grand"],
)
def test_dark_letters_are_shown_light_whatever_the_file(content, extension):
    name = kept(content, extension)
    with Image.open(io.BytesIO(logo.for_screen(name))) as shown:
        assert (shown.format, shown.mode) == ("PNG", "RGBA")
        assert max(shown.size) <= logo.LONGEST_SIDE
        assert colours(shown, 2) == [WHITE, WHITE]
    with Image.open(io.BytesIO(logo.for_paper(name))) as printed:
        assert colours(printed, 2) == [BLACK, BLACK]
    with default_storage.open(name, "rb") as stream:
        assert stream.read() == content  # l'original n'est jamais réécrit


def test_a_logo_that_already_reads_is_shown_as_it_was_sent():
    for content, extension in (
        (encoded(drawn(WHITE, BLUE)), "png"),
        (encoded(drawn(BLACK, BLUE, ground=WHITE).convert("RGB"), "JPEG"), "jpg"),
    ):
        assert logo.for_screen(kept(content, extension)) is None


def test_the_logo_is_decoded_once_then_kept(monkeypatch):
    turns = []
    real = logo.decoding_turn

    @contextlib.contextmanager
    def watched(name, wait=None):
        with real(name, wait):
            turns.append(name)
            yield

    monkeypatch.setattr(logo, "decoding_turn", watched)
    name = kept(encoded(drawn(BLACK, BLACK)))
    assert logo.for_screen(name) == logo.for_screen(name)
    assert turns == ["logo"]
    assert logo.for_paper(name) == logo.for_paper(name)
    assert turns == ["logo"] * 2


# La page ---------------------------------------------------------------------------------------


@pytest.fixture
def shown(db, login_client, technicien):
    """Le logo de cette image, tel que l'en-tête le demande : (réponse, contenu)."""

    def open_header(content: bytes, extension="png"):
        name = kept(content, extension)
        SiteSettings.objects.update_or_create(
            pk=1, defaults={"company_name": "Entreprise Fictive SA", "logo": name}
        )
        version = SiteSettings.objects.get().logo_version
        response = login_client(technicien).get(reverse("site_logo"), {"v": version})
        return response, b"".join(response) if response.streaming else response.content

    return open_header


def test_the_header_shows_dark_letters_light(shown):
    response, content = shown(encoded(drawn(BLACK, BLUE)))
    assert (response.status_code, response["Content-Type"]) == (200, "image/png")
    assert response["Cache-Control"] == "private, max-age=86400"
    assert response["X-Content-Type-Options"] == "nosniff"
    with Image.open(io.BytesIO(content)) as image:
        assert colours(image, 2) == [WHITE, (5, 115, 235, 255)]


@pytest.mark.parametrize(
    ("content", "extension", "kind"),
    [
        (encoded(drawn(WHITE, BLUE)), "png", "image/png"),
        (encoded(drawn(BLACK, BLUE).convert("RGB"), "JPEG"), "jpg", "image/jpeg"),
        (encoded(drawn(WHITE, BLUE), "WEBP", lossless=True), "webp", "image/webp"),
    ],
)
def test_the_header_keeps_a_logo_that_reads_exactly_as_sent(shown, content, extension, kind):
    response, received = shown(content, extension)
    assert (response["Content-Type"], received) == (kind, content)
    assert response["Cache-Control"] == "private, max-age=86400"


@pytest.mark.parametrize("content", [b"pas une image", files.png_header(5_000, 4_000)])
def test_a_logo_that_cannot_be_read_is_sent_as_it_is_and_not_kept(shown, content):
    response, received = shown(content)
    assert (response.status_code, received) == (200, content)
    assert response["Cache-Control"] == "no-store"


def test_a_busy_server_shows_the_original_this_time(shown, monkeypatch, tmp_path):
    """D'autres photos se décodent : l'en-tête n'attend pas une demi-minute, et le navigateur ne
    garde pas cette réponse ; la suivante est lisible."""
    lock = tmp_path / "decodage.lock"
    monkeypatch.setattr(decoding, "DECODING_LOCK", lock)
    monkeypatch.setattr(logo, "SCREEN_WAIT", 0.1)
    original = encoded(drawn(BLACK, BLACK))
    with open(lock, "a", encoding="utf-8") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        response, received = shown(original)
    assert (received, response["Cache-Control"]) == (original, "no-store")
    with pytest.raises(ValidationError), open(lock, "a", encoding="utf-8") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        logo.for_screen(SiteSettings.objects.get().logo.name)
    assert logo.for_screen(SiteSettings.objects.get().logo.name) != original


def test_an_answer_for_another_version_is_never_kept(shown, login_client, technicien):
    """Mise en ligne progressive (D-071) : une page de la nouvelle version peut être servie par
    l'ancienne. Sous l'adresse d'une autre version, le navigateur ne garde rien."""
    shown(encoded(drawn(WHITE, BLUE)))
    client = login_client(technicien)
    for query in ({}, {"v": "autre"}):
        assert client.get(reverse("site_logo"), query)["Cache-Control"] == "no-store"
    version = SiteSettings.objects.get().logo_version
    assert version.endswith(f"-{logo.RENDERING}")


def test_the_paper_version_is_for_the_direction_only(
    shown, login_client, client, direction, bureau, technicien
):
    url = reverse("site_logo_paper")
    assert url == "/reglages/logo/papier/"
    boss = login_client(direction)
    assert boss.get(url).status_code == 404  # pas encore de logo
    shown(encoded(drawn(WHITE, BLUE)))
    response = boss.get(url)
    assert (response.status_code, response["Content-Type"]) == (200, "image/png")
    assert response["Cache-Control"] == "no-store"
    with Image.open(io.BytesIO(response.content)) as image:
        assert colours(image, 2) == [BLACK, (5, 115, 235, 255)]
    for person in (bureau, technicien):
        assert login_client(person).get(url).status_code == 403
    assert client.get(url).status_code == 302  # personne de connecté : la connexion


def test_the_settings_show_the_logo_on_both_grounds(shown, login_client, direction):
    shown(encoded(drawn(BLACK, BLUE)))
    page = html.unescape(login_client(direction).get(reverse("site_settings")).content.decode())
    version = SiteSettings.objects.get().logo_version
    assert f'src="/reglages/logo/?v={version}" alt="Logo actuel à l\'écran"' in page
    assert f'src="/reglages/logo/papier/?v={version}" alt="Logo actuel dans le PDF"' in page
    assert "Fond transparent ou non, il se lit à l'écran et dans le PDF." in page
