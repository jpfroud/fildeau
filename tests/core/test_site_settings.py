"""Réglages : nom et logo de l'entreprise en tête des pages (FR-052, D-006, D-014).

Réservés à la Direction ; une seule ligne, créée au premier enregistrement, jamais à la
lecture ; chaque modification est journalisée.
"""

import io
import re
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.accounts import two_factor
from apps.accounts.models import TwoFactor
from apps.core.models import AuditEntry, SiteSettings
from tests import files

pytestmark = pytest.mark.django_db

URL = "/reglages/"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def boss(login_client, direction):
    return login_client(direction)


def test_route_names():
    assert reverse("site_settings") == URL
    assert reverse("site_logo") == "/reglages/logo/"


@pytest.mark.parametrize("role", ["bureau", "technicien"])
def test_only_direction_opens_the_settings(login_client, request, role):
    client = login_client(request.getfixturevalue(role))
    assert client.get(URL).status_code == 403
    assert client.post(URL, {"company_name": "Pirate"}).status_code == 403
    assert not SiteSettings.objects.exists()


def test_settings_are_created_on_first_save_not_on_read(boss):
    assert boss.get(URL).status_code == 200
    assert not SiteSettings.objects.exists()
    response = boss.post(URL, {"company_name": "Entreprise Fictive SA"})
    assert response.status_code == 302
    assert SiteSettings.objects.get().pk == 1


def test_name_and_logo_appear_in_the_header(boss, login_client, technicien):
    boss.post(URL, {"company_name": "Entreprise Fictive SA", "logo": files.image("logo.png")})
    settings_ = SiteSettings.objects.get()
    page = login_client(technicien).get(reverse("home")).content.decode()
    assert "Entreprise Fictive SA" in page
    assert f'src="/reglages/logo/?v={settings_.logo_version}"' in page

    logo = login_client(technicien).get(reverse("site_logo"))
    assert logo.status_code == 200
    assert logo["Content-Type"] == "image/png"
    assert logo["X-Content-Type-Options"] == "nosniff"

    # « Réglages » montre le logo actuel et propose de le retirer (régression du look, T1).
    settings_page = boss.get(URL).content.decode()
    assert f'src="/reglages/logo/?v={settings_.logo_version}" alt="Logo actuel"' in settings_page
    # R-77 (D-548) : son libellé au-dessus de lui, comme celui des champs, et non collé à gauche.
    assert "<figcaption>Logo actuel</figcaption><img " in settings_page
    assert 'name="remove_logo"' in settings_page


def test_the_account_menu_gives_the_whole_company_name(boss, login_client, technicien):
    """Le bouton du compte coupe un nom de plus d'une trentaine de lettres ; le menu qu'il ouvre
    le donne en entier (R57-10, D-727). Pas encore de nom : pas de ligne vide."""
    line = '<p class="who who-org">'
    assert line not in boss.get(reverse("home")).content.decode()
    name = "Entreprise Fictive de Plomberie et de Chauffage SA"
    boss.post(URL, {"company_name": name})
    assert f"{line}{name}</p>" in login_client(technicien).get(reverse("home")).content.decode()


def test_the_header_keeps_its_logo_while_the_account_only_reaches_one_page(
    boss, login_client, make_user
):
    """Mot de passe provisoire (première page d'un nouvel employé) ou délai de la double
    authentification dépassé : la page imposée porte le même en-tête que les autres. Son logo
    était renvoyé vers elle, et l'image cassée ; toutes les autres adresses le sont toujours."""
    boss.post(URL, {"company_name": "Entreprise Fictive SA", "logo": files.image("logo.png")})
    newcomer = login_client(make_user("nouveau", role="technicien", must_change_password=True))
    user, deadline = make_user("retard"), timezone.now() - timedelta(minutes=1)
    TwoFactor.objects.create(user=user, deadline=deadline)
    late = login_client(user)
    session = late.session
    two_factor.mark_deadline(session, deadline)
    session.save()
    for client, only in ((newcomer, "password_change"), (late, "two_factor")):
        page = reverse(f"accounts:{only}")
        assert client.get(reverse("home")).url == page
        assert client.get(reverse("staff:list")).url == page
        assert 'src="/reglages/logo/?v=' in client.get(page).content.decode()
        logo = client.get(reverse("site_logo"))
        assert logo.status_code == 200 and logo["Content-Type"] == "image/png"


def test_login_page_shows_neither_name_nor_logo(boss, client):
    boss.post(URL, {"company_name": "Entreprise Fictive SA", "logo": files.image("logo.png")})
    page = client.get("/connexion/").content.decode()
    assert "Entreprise Fictive SA" not in page
    assert "/reglages/logo/" not in page


def test_no_logo_yet(login_client, bureau):
    assert login_client(bureau).get(reverse("site_logo")).status_code == 404


def test_a_logo_missing_from_disk_gives_way_to_the_name(boss, login_client, technicien, media):
    """Fichier disparu (restauration partielle, disque changé) : le nom de l'entreprise à la
    place d'une image cassée ; « Réglages » le dit (T1, D-153)."""
    boss.post(URL, {"company_name": "Entreprise Fictive SA", "logo": files.image("logo.png")})
    settings_ = SiteSettings.objects.get()
    (media / settings_.logo.name).unlink()
    page = login_client(technicien).get(reverse("home")).content.decode()
    assert "/reglages/logo/" not in page
    assert '<span class="brand-name">Entreprise Fictive SA</span>' in page
    assert login_client(technicien).get(reverse("site_logo")).status_code == 404
    settings_page = boss.get(URL).content.decode()
    assert "Le fichier du logo est introuvable : envoyez-le de nouveau." in settings_page
    assert 'class="logo-preview"' not in settings_page
    assert 'name="remove_logo"' in settings_page  # la référence peut être retirée


def test_every_page_has_the_fildeau_tab_icon(boss, client):
    """Icône d'onglet : la goutte de Fildeau, connexion comprise, jamais le logo (D-029, D-154)."""
    boss.post(URL, {"company_name": "Entreprise Fictive SA", "logo": files.image("logo.png")})
    for page in (client.get("/connexion/"), boss.get(reverse("home"))):
        html = page.content.decode()
        assert re.search(r'<link rel="icon" href="[^"]*favicon-32\.png" sizes="32x32"', html)
        assert re.search(r'<link rel="icon" href="[^"]*favicon\.svg" type="image/svg\+xml"', html)
        assert not re.search(r'rel="icon"[^>]*reglages/logo', html)


def test_the_tab_icon_files_exist():
    from django.contrib.staticfiles import finders

    with Image.open(finders.find("core/icons/favicon-32.png")) as icon:
        assert (icon.format, icon.size) == ("PNG", (32, 32))
    with open(finders.find("core/icons/favicon.svg"), encoding="utf-8") as svg:
        drawing = svg.read()
    assert drawing.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    assert "<script" not in drawing and "href" not in drawing  # image seule, rien de chargé


@pytest.mark.parametrize(
    ("upload", "message"),
    [
        (lambda: files.pdf("logo.pdf"), "image PNG, JPEG ou WebP"),
        (lambda: files.image("logo.png", size=(1400, 1400), fmt="PNG"), None),
        (lambda: files.pdf("logo.png", files.PDF + b"0" * (3 * 1024 * 1024)), "2 Mo"),
    ],
)
def test_logo_must_be_a_small_image(boss, upload, message):
    response = boss.post(URL, {"company_name": "Entreprise Fictive SA", "logo": upload()})
    if message is None:  # une grande image légère est acceptée
        assert response.status_code == 302
        return
    assert response.status_code == 200
    assert message in response.content.decode()
    assert not SiteSettings.objects.exists()


def _light_png(size) -> SimpleUploadedFile:
    """PNG noir et blanc : beaucoup de points, quelques kilo-octets."""
    buffer = io.BytesIO()
    Image.new("1", size).save(buffer, format="PNG")
    return SimpleUploadedFile("logo.png", buffer.getvalue(), content_type="image/png")


@pytest.mark.parametrize(("size", "accepted"), [((4_000, 4_000), True), ((5_000, 4_000), False)])
def test_a_logo_has_at_most_16_million_points(boss, size, accepted):
    """D-057 : un logo plus grand est refusé dès l'envoi (le rapport PDF le décode)."""
    response = boss.post(URL, {"company_name": "Entreprise Fictive SA", "logo": _light_png(size)})
    if accepted:
        assert response.status_code == 302
        assert SiteSettings.objects.get().logo
        return
    assert response.status_code == 200
    assert "Logo trop grand : 16 millions de points au plus" in response.content.decode()
    assert not SiteSettings.objects.exists()


def test_changes_are_journaled_and_old_logo_erased(
    boss, direction, media, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        boss.post(URL, {"company_name": "Entreprise Fictive SA", "logo": files.image("a.png")})
    first = SiteSettings.objects.get().logo.name
    with django_capture_on_commit_callbacks(execute=True):
        boss.post(URL, {"company_name": "Nouvelle Raison SA", "logo": files.image("b.png")})
    with django_capture_on_commit_callbacks(execute=True):
        boss.post(URL, {"company_name": "Nouvelle Raison SA", "remove_logo": "on"})

    assert files.stored_files(media) == []
    assert SiteSettings.objects.get().logo.name in ("", None)
    entries = AuditEntry.objects.filter(action="settings.update").order_by("id")
    assert [(e.field, e.old_value, e.new_value) for e in entries] == [
        ("company_name", "", "Entreprise Fictive SA"),
        ("logo", "", "ajouté"),
        ("company_name", "Entreprise Fictive SA", "Nouvelle Raison SA"),
        ("logo", "", "remplacé"),
        ("logo", "", "retiré"),
    ]
    assert all(e.actor == direction for e in entries)
    assert first not in files.stored_files(media)


def test_a_single_row(boss):
    boss.post(URL, {"company_name": "Entreprise Fictive SA"})
    with pytest.raises(IntegrityError):
        SiteSettings.objects.create(pk=2, company_name="Autre")
