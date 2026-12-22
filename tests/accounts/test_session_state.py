"""Liste C2 (R25-12, R43-6, R42-6, R33-12) : avant l'envoi d'un formulaire sans HTMX, la page
demande si le serveur répond et si la session est ouverte ; la demande ne prolonge pas la session
et n'écrit rien."""

import re

import pytest
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.models import Session
from django.test import Client
from django.urls import reverse

from apps.core.templatetags.shell import account_mark

pytestmark = pytest.mark.django_db

URL = "/session/etat/"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def test_the_address_is_the_one_the_page_asks():
    assert reverse("accounts:session_state") == URL


def test_an_open_session_says_open_without_being_extended(office):
    key = office.session.session_key
    before = Session.objects.get(session_key=key).expire_date
    response = office.get(URL)
    assert response.status_code == 200
    assert response.content.decode() == "ouvert"
    assert response["Cache-Control"] == "no-store"
    assert settings.SESSION_COOKIE_NAME not in response.cookies
    assert Session.objects.get(session_key=key).expire_date == before


def test_no_session_says_ended_and_writes_nothing():
    sessions = Session.objects.count()
    response = Client().get(URL)
    assert response.status_code == 200
    assert response.content.decode() == "session finie"
    assert not response.cookies
    assert Session.objects.count() == sessions


def test_only_reading_is_allowed(office):
    assert office.post(URL).status_code == 405


def test_pages_of_a_signed_in_account_carry_the_check(office):
    page = office.get(reverse("billing:tracking")).content.decode()
    assert f'core/send_check.js" data-session-state="{URL}" data-login="/connexion/"' in page
    assert re.search(r'data-account="[0-9a-f]{16}" defer>', page)
    assert "send_check.js" not in Client().get(reverse("accounts:login")).content.decode()


def test_the_account_mark_is_opaque_stable_and_per_account(bureau, technicien):
    """R58-5 : la saisie gardée ne revient qu'au même compte ; la marque ne dit rien de lui."""
    assert re.fullmatch(r"[0-9a-f]{16}", account_mark(bureau))
    assert account_mark(bureau) == account_mark(bureau)
    assert account_mark(bureau) != account_mark(technicien)
    assert account_mark(AnonymousUser()) == ""
