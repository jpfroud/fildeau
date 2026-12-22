"""Envoi sans compte (D-550) : décidé d'après l'adresse et la session, refusé sans être lu.

La personne dont la session vient de finir arrive sur la page de connexion, qui la ramène à sa
page ; les pages de connexion et la réception des traceurs lisent un envoi court. L'inventaire
(tests/test_access_inventory.py) vérifie la même règle sur toutes les routes.
"""

from datetime import timedelta

import pytest
from django.contrib.auth import SESSION_KEY
from django.contrib.sessions.models import Session
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.core.unread_body import ANONYMOUS_FORM
from apps.worksites.models import Photo
from tests import files
from tests.conftest import LOGIN_URL, PASSWORD, post_login
from tests.unread import browser, send_unread
from tests.worksites import make

pytestmark = pytest.mark.django_db

PRIVATE = "/interventions/nouvelle/"
HTMX = {"HX-Request": "true"}


def test_a_submission_without_account_goes_to_the_login_page_unread():
    response = send_unread(browser(), PRIVATE)
    assert response.status_code == 302
    assert response.url == f"{LOGIN_URL}?next={PRIVATE}"


def test_an_htmx_submission_goes_to_the_login_page_by_its_own_header():
    """HTMX suivrait une redirection dans la page : il lui faut HX-Redirect (D-040)."""
    response = send_unread(browser(), PRIVATE, headers=HTMX)
    assert response.status_code == 200
    assert response["HX-Redirect"] == f"{LOGIN_URL}?next={PRIVATE}"


@pytest.mark.parametrize(
    ("headers", "back"),
    [
        ({"Referer": "http://testserver/chantiers/CH-2026-001/?onglet=photos"}, True),
        ({"HX-Current-URL": "http://testserver/chantiers/CH-2026-001/?onglet=photos"}, True),
        ({"Referer": "https://ailleurs.example/chantiers/"}, False),
        ({"Referer": "javascript:alert(1)"}, False),
        ({"Referer": "http://["}, False),
        ({}, False),
    ],
    ids=["page du formulaire", "HTMX", "autre site", "script", "illisible", "rien"],
)
def test_the_login_page_leads_back_to_the_page_of_the_form(headers, back):
    """Beaucoup de formulaires partent vers une adresse qui ne s'ouvre pas : on revient à la
    page d'où ils partent, jamais à celle d'un autre site."""
    path = "/chantiers/CH-2026-001/photos/ajouter/"
    response = send_unread(browser(), path, headers=headers)
    expected = "/chantiers/CH-2026-001/%3Fonglet%3Dphotos" if back else path
    assert response.url == f"{LOGIN_URL}?next={expected}"


@pytest.mark.parametrize("ending", ["fermée par la direction", "expirée", "plafond de 30 jours"])
def test_photos_sent_just_after_the_session_ended(ending, bureau, technicien, login_client):
    """Rien n'est enregistré, et la personne revient à sa page une fois reconnectée."""
    site = make.worksite(bureau, team=[technicien])
    page = reverse("worksites:photo_add", args=[site.number])
    client = login_client(technicien)
    assert client.get(page).status_code == 200
    if ending == "expirée":
        Session.objects.all().update(expire_date=timezone.now() - timedelta(seconds=1))
    elif ending == "fermée par la direction":
        User.objects.filter(pk=technicien.pk).update(sessions_revoked_at=timezone.now())
    else:
        session = client.session
        session["fildeau_login_at"] = (timezone.now() - timedelta(days=31)).timestamp()
        session.save()
    photos = {"gallery": [files.image(name="chantier.png", size=(32, 24))]}
    response = client.post(page, photos, headers={"Referer": f"http://testserver{page}"})
    assert response.status_code == 302
    assert response.url == f"{LOGIN_URL}?next={page}"
    assert not Photo.objects.exists() and SESSION_KEY not in client.session

    back = client.post(response.url, {"username": technicien.username, "password": PASSWORD})
    assert back.status_code == 302 and back.url == page


@pytest.mark.parametrize("name", ["healthz", "notifications:service_worker"])
def test_a_public_page_without_form_is_read_only(name):
    response = send_unread(browser(), reverse(name))
    assert response.status_code == 405
    assert response["Allow"] == "GET"
    assert Client().get(reverse(name)).status_code == 200


@pytest.mark.parametrize("path", [LOGIN_URL, "/connexion/code/", "/connexion/code-de-secours/"])
def test_a_login_form_is_short(path):
    response = send_unread(browser(), path, length=ANONYMOUS_FORM + 1)
    assert response.status_code == 413
    assert response.content == b""


def test_the_login_still_works_with_the_form_token(technicien):
    client = browser()
    page = client.get(LOGIN_URL)
    data = {"username": technicien.username, "password": PASSWORD, "next": "/profil/"}
    refused = client.post(LOGIN_URL, data)
    assert refused.status_code == 403  # sans jeton
    data["csrfmiddlewaretoken"] = str(page.context["csrf_token"])
    response = client.post(LOGIN_URL, data)
    assert response.status_code == 302 and response.url == "/profil/"


def test_a_long_submission_of_a_signed_in_person_is_read(technicien):
    """La limite ne vaut que sans compte."""
    client = Client()
    assert post_login(client, technicien.username, PASSWORD).status_code == 302
    response = client.post(
        "/mot-de-passe/", {"old_password": PASSWORD, "suite": "x" * (ANONYMOUS_FORM * 2)}
    )
    assert response.status_code == 200
    assert response.context["form"].has_error("new_password1")
