"""Un envoi refusé garde ce qui a été pris (recette du 22.12.2026, R33-1, R33-5, R33-7, R35-4 ;
D-682) : ce qui manque est dit sous son champ, une photo refusée est désignée par son rang, et la
page d'un chantier annulé entre-temps rend le texte. Comptes et données fictifs."""

import re
from html import unescape

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.worksites import extras, files, services
from apps.worksites.models import ExtraWork, Observation, Photo
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db

HTMX = {"HTTP_HX_REQUEST": "true"}
FORMS = ("photo_add", "observation_add", "extra_add")


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


def text_of(page: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", page)).split())


def _url(site, name: str) -> str:
    return reverse(f"worksites:{name}", args=[site.number])


def _form(response) -> str:
    """Le formulaire d'ajout de la page (le premier est celui de la recherche ou du compte)."""
    (form,) = re.findall(r"<form[^>]*data-photo-pick.*?</form>", response.content.decode(), re.S)
    return form


def _error(form: str, field: str) -> str:
    found = re.search(rf'<ul class="errorlist"[^>]*id="id_{field}_error">(.*?)</ul>', form, re.S)
    return text_of(found.group(1)) if found else ""


def _damaged(name: str):
    """Une vraie en-tête de photo, un contenu coupé : admise au contrôle, refusée au décodage."""
    whole = test_files.image_bytes(fmt="JPEG", size=(640, 480))
    return SimpleUploadedFile(name, whole[: len(whole) // 2], content_type="image/jpeg")


def test_what_is_missing_is_told_under_its_field(login_client, site, technicien):
    field = login_client(technicien)
    form = _form(field.post(_url(site, "photo_add"), {}, **HTMX))
    assert _error(form, "gallery") == "Choisissez au moins une photo."
    assert "Les photos ne sont pas enregistrées" in text_of(form)
    form = _form(field.post(_url(site, "observation_add"), {"text": " "}, **HTMX))
    assert _error(form, "text") == "Écrivez l'observation." and not _error(form, "gallery")
    form = _form(field.post(_url(site, "extra_add"), {"text": ""}, **HTMX))
    assert _error(form, "text") == "Décrivez le travail." and not _error(form, "gallery")
    too_many = [test_files.image(f"{rank}.png", size=(8, 8)) for rank in range(11)]
    form = _form(field.post(_url(site, "photo_add"), {"gallery": too_many}, **HTMX))
    assert _error(form, "gallery") == "Envoyez 10 photos au plus à la fois."
    assert not Photo.objects.exists()


def test_a_refused_photo_is_told_by_its_rank(login_client, site, technicien):
    """Une photo abîmée parmi d'autres : aucune n'est enregistrée, et la page dit laquelle."""
    field = login_client(technicien)
    fake = test_files.pdf("faux.png", declared="image/png")
    photos = [test_files.image("a.png"), fake, test_files.image("c.png")]
    form = _form(field.post(_url(site, "photo_add"), {"gallery": photos}, **HTMX))
    assert 'data-refused-photos="2"' in form and "faux.png" in _error(form, "gallery")
    # Abîmée plus loin dans le fichier : l'en-tête est bonne, le décodage la refuse.
    photos = [test_files.image("a.png"), test_files.image("b.png"), _damaged("coupee.jpg")]
    form = _form(field.post(_url(site, "photo_add"), {"gallery": photos}, **HTMX))
    assert 'data-refused-photos="3"' in form and "coupee.jpg" in _error(form, "gallery")
    # L'appareil photo compte avant la galerie, comme à l'enregistrement.
    data = {"text": "Vanne", "camera": _damaged("prise.jpg"), "gallery": [test_files.image()]}
    form = _form(field.post(_url(site, "observation_add"), data, **HTMX))
    assert 'data-refused-photos="1"' in form and "prise.jpg" in _error(form, "gallery")
    assert "Vanne" in form
    assert not Photo.objects.exists() and not Observation.objects.exists()


def test_the_chosen_photos_stay_in_the_page(login_client, site, technicien):
    """HTMX garde les deux champs et leur liste quand la page revient ; sans script, le navigateur
    ne le peut pas, et la page revenue le dit."""
    field = login_client(technicien)
    again = "Choisissez de nouveau vos photos"
    for name in FORMS:
        page = field.get(_url(site, name))
        form = _form(page)
        for kept in ("id_camera", "id_gallery", "photos-choisies"):
            (tag,) = re.findall(rf'<[^>]*\bid="{kept}"[^>]*>', form)
            assert 'hx-preserve="true"' in tag, (name, kept)
        assert "core/photo_pick.js" in page.content.decode()
        assert 'hx-disabled-elt="find button[type=submit]"' in form
        assert again not in form
        refused = _form(field.post(_url(site, name), {"text": ""}, **HTMX))
        (note,) = re.findall(r"<noscript>(.*?)</noscript>", refused, re.S)
        assert again in text_of(note)


@pytest.mark.parametrize("name", ["observation_add", "extra_add"])
def test_a_cancelled_worksite_gives_the_text_back(login_client, site, bureau, name):
    """R35-4 : annulé pendant qu'on écrit. Au bureau, la page revient avec le texte et dit quoi
    faire ; rien n'est enregistré."""
    office = login_client(bureau)
    services.cancel(site, actor=bureau)
    form = _form(office.post(_url(site, name), {"text": "Vanne à changer"}, **HTMX))
    assert files.CANCELLED in text_of(form) and "Vanne à changer" in form
    assert not Observation.objects.exists() and not ExtraWork.objects.exists()
    opened = office.get(_url(site, name), follow=True)
    assert opened.redirect_chain and files.CANCELLED in text_of(opened.content.decode())


def test_a_worker_reads_why_the_worksite_does_not_answer(
    login_client, site, bureau, technicien, technicien_b
):
    """Le serveur répond « introuvable », comme à qui n'y est jamais allé ; la phrase que montre
    alors la page parle d'un chantier, plus d'une intervention, et ne révèle rien."""
    field = login_client(technicien)
    for name in FORMS:
        form = _form(field.get(_url(site, name)))
        (said,) = re.findall(r'data-gone="([^"]*)"', form)
        assert unescape(said).startswith("Ce chantier n'est plus ouvert pour vous"), name
        assert "Demandez au bureau" in said and "intervention" not in said
    services.cancel(site, actor=bureau)
    data = {"text": "Vanne à changer"}
    refused = field.post(_url(site, "extra_add"), data, **HTMX)
    stranger = login_client(technicien_b).post(_url(site, "extra_add"), data, **HTMX)
    assert refused.status_code == stranger.status_code == 404
    assert not extras.ExtraWork.objects.exists()
