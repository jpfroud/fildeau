"""Sessions : 7 jours sans utilisation, plafond de 30 jours, fermeture à distance (FR-009)."""

from datetime import timedelta

import pytest
from django.conf import settings
from django.contrib.sessions.models import Session
from django.test import Client
from django.utils import timezone

from apps.accounts.middleware import LOGIN_AT_KEY

pytestmark = pytest.mark.django_db


def _redirected_to_login(response) -> bool:
    return response.status_code == 302 and response.url.startswith("/connexion/")


def test_session_settings_match_the_policy():
    assert settings.SESSION_COOKIE_AGE == 7 * 24 * 60 * 60
    assert settings.SESSION_SAVE_EVERY_REQUEST is True
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert settings.SESSION_COOKIE_SAMESITE == "Lax"
    assert settings.SESSION_COOKIE_SECURE is True


def test_each_request_extends_the_session_by_seven_days(technicien, login_client):
    client = login_client(technicien)
    assert client.get("/").status_code == 200
    session = Session.objects.get(session_key=client.session.session_key)
    remaining = session.expire_date - timezone.now()
    assert timedelta(days=6, hours=23) < remaining <= timedelta(days=7)


def test_session_unused_for_seven_days_is_refused(technicien, login_client):
    client = login_client(technicien)
    Session.objects.filter(session_key=client.session.session_key).update(
        expire_date=timezone.now() - timedelta(seconds=1)
    )
    assert _redirected_to_login(client.get("/"))


def test_session_older_than_thirty_days_is_refused(technicien, login_client):
    client = login_client(technicien)
    session = client.session
    session[LOGIN_AT_KEY] = (timezone.now() - timedelta(days=30, minutes=1)).timestamp()
    session.save()
    assert _redirected_to_login(client.get("/"))


def test_session_of_twenty_nine_days_is_still_accepted(technicien, login_client):
    client = login_client(technicien)
    session = client.session
    session[LOGIN_AT_KEY] = (timezone.now() - timedelta(days=29)).timestamp()
    session.save()
    assert client.get("/").status_code == 200


def test_session_without_login_time_is_refused(technicien, login_client):
    client = login_client(technicien)
    session = client.session
    del session[LOGIN_AT_KEY]
    session.save()
    assert _redirected_to_login(client.get("/"))


def test_session_opened_before_revocation_is_refused(technicien, login_client):
    client = login_client(technicien)
    technicien.sessions_revoked_at = timezone.now()
    technicien.save(update_fields=["sessions_revoked_at"])
    assert _redirected_to_login(client.get("/"))
    # Une nouvelle connexion, postérieure à la fermeture, est acceptée.
    assert login_client(technicien).get("/").status_code == 200


def test_deactivation_cuts_access_immediately(technicien, login_client):
    client = login_client(technicien)
    technicien.is_active = False
    technicien.save(update_fields=["is_active"])
    assert _redirected_to_login(client.get("/"))


def test_logout_requires_post_and_ends_the_session(technicien, login_client):
    client = login_client(technicien)
    assert client.get("/deconnexion/").status_code == 405
    response = client.post("/deconnexion/")
    assert response.status_code == 302
    assert response.url == "/connexion/"
    assert _redirected_to_login(client.get("/"))


def test_logout_button_is_on_every_page(technicien, login_client):
    content = login_client(technicien).get("/").content.decode()
    assert 'action="/deconnexion/"' in content
    assert "Se déconnecter" in content


def test_anonymous_user_is_redirected_to_login():
    response = Client().get("/")
    assert _redirected_to_login(response)


def test_session_with_unreadable_login_time_is_refused(technicien, login_client):
    client = login_client(technicien)
    session = client.session
    session[LOGIN_AT_KEY] = "pas-une-date"
    session.save()
    assert _redirected_to_login(client.get("/"))
