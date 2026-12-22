"""Connexion et blocage (FR-006, FR-007, CA-12) ; adresse d'origine posée par Caddy."""

import html

import pytest
from django.test import Client

from tests.conftest import LOGIN_URL, PASSWORD, post_login


@pytest.mark.django_db
def test_login_page_is_public_and_in_french():
    response = Client().get(LOGIN_URL)
    assert response.status_code == 200
    content = response.content.decode()
    assert "Identifiant" in content
    assert "Mot de passe" in content


def test_successful_login_redirects_home(technicien):
    client = Client()
    response = post_login(client, "technicien.test", PASSWORD)
    assert response.status_code == 302
    assert response.url == "/"
    assert client.get("/").status_code == 200


def test_username_is_case_insensitive(technicien):
    response = post_login(Client(), "Technicien.TEST", PASSWORD)
    assert response.status_code == 302


def test_wrong_password_shows_generic_message(technicien):
    response = post_login(Client(), "technicien.test", "mauvais-mot-de-passe")
    assert response.status_code == 200
    assert "Identifiant ou mot de passe incorrect." in response.content.decode()


def test_deactivated_account_cannot_log_in(technicien):
    technicien.is_active = False
    technicien.save()
    response = post_login(Client(), "technicien.test", PASSWORD)
    assert response.status_code == 200
    assert "Identifiant ou mot de passe incorrect." in response.content.decode()


def test_five_failures_block_the_account_from_this_origin(technicien):
    client = Client()
    for _ in range(5):
        post_login(client, "technicien.test", "mauvais-mot-de-passe")
    response = post_login(client, "technicien.test", PASSWORD)
    assert response.status_code == 429
    content = html.unescape(response.content.decode())
    assert "15\u00a0minutes" in content
    assert "Connexion bloquée" in content


def test_block_ignores_values_sent_by_the_client(technicien):
    """Seule la dernière valeur de X-Forwarded-For (posée par Caddy) identifie l'origine."""
    client = Client()
    for attempt in range(5):
        post_login(client, "technicien.test", "mauvais", claimed=f"198.51.100.{attempt}")
    response = post_login(client, "technicien.test", PASSWORD, claimed="198.51.100.99")
    assert response.status_code == 429


def test_block_does_not_affect_another_origin(technicien):
    for _ in range(5):
        post_login(Client(), "technicien.test", "mauvais")
    response = post_login(Client(), "technicien.test", PASSWORD, origin="203.0.113.99")
    assert response.status_code == 302


def test_block_does_not_affect_another_account(technicien, bureau):
    for _ in range(5):
        post_login(Client(), "technicien.test", "mauvais")
    response = post_login(Client(), "bureau.test", PASSWORD)
    assert response.status_code == 302


def test_success_resets_the_failure_count(technicien):
    for _ in range(4):
        post_login(Client(), "technicien.test", "mauvais")
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 302
    for _ in range(4):
        post_login(Client(), "technicien.test", "mauvais")
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 302


def test_authenticated_user_visiting_login_is_sent_home(technicien, login_client):
    response = login_client(technicien).get(LOGIN_URL)
    assert response.status_code == 302
    assert response.url == "/"
