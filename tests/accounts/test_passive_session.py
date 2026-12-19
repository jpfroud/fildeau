"""Requêtes passives (spec 004, revue technique R17, TM-022) : la relecture de la pastille,
toutes les 60 s, ne prolonge pas la session ; les autres règles des sessions restent.
"""

from datetime import timedelta

import pytest
from django.conf import settings
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.accounts import sessions
from apps.accounts.middleware import LOGIN_AT_KEY, SessionMiddleware
from apps.accounts.models import TwoFactor

pytestmark = pytest.mark.django_db
COOKIE = settings.SESSION_COOKIE_NAME


def _expiry(key):
    return Session.objects.get(session_key=key).expire_date


def _session(**values) -> str:
    store = SessionStore()
    store.update(values or {"seen": 1})
    store.save()
    Session.objects.filter(session_key=store.session_key).update(
        expire_date=timezone.now() + timedelta(days=2)
    )
    return store.session_key


def _through_middleware(key, view):
    request = RequestFactory().get("/")
    request.COOKIES[COOKIE] = key
    return SessionMiddleware(view)(request)


def _passive(change=None):
    def view(request):
        sessions.passive(request)
        request.session.get("seen")
        if change:
            change(request.session)
        return HttpResponse()

    return view


def test_a_passive_request_neither_saves_nor_sends_the_session():
    key = _session()
    before = _expiry(key)
    response = _through_middleware(key, _passive())
    assert COOKIE not in response.cookies
    assert _expiry(key) == before
    assert "Cookie" in response["Vary"]


def test_an_ordinary_request_extends_the_session():
    key = _session()
    before = _expiry(key)

    def view(request):
        request.session.get("seen")
        return HttpResponse()

    response = _through_middleware(key, view)
    assert response.cookies[COOKIE].value == key
    assert _expiry(key) > before


def test_a_passive_request_that_changes_the_session_saves_it():
    key = _session()
    response = _through_middleware(key, _passive(lambda session: session.update({"seen": 2})))
    assert response.cookies[COOKIE].value == key
    assert SessionStore(session_key=key)["seen"] == 2


def test_a_passive_request_that_empties_the_session_deletes_the_cookie():
    key = _session()
    response = _through_middleware(key, _passive(lambda session: session.flush()))
    assert response.cookies[COOKIE].value == ""
    assert response.cookies[COOKIE]["max-age"] == 0
    assert not Session.objects.filter(session_key=key).exists()


def test_the_bell_does_not_extend_the_session_but_a_page_does(login_client, technicien):
    client = login_client(technicien)
    key = client.session.session_key
    Session.objects.filter(session_key=key).update(expire_date=timezone.now() + timedelta(days=2))
    before = _expiry(key)
    response = client.get(reverse("notifications:bell"))
    assert response.status_code == 200
    assert COOKIE not in response.cookies
    assert _expiry(key) == before
    response = client.get(reverse("notifications:list"))
    assert response.cookies[COOKIE].value == key
    assert _expiry(key) > before


def test_the_bell_leaves_the_two_factor_reminder_to_the_next_page(login_client, bureau):
    """Compte du bureau dans le délai de la double authentification (D-162) : la pastille ne
    fait pas le rappel du jour, qui écrirait dans la session et la prolongerait ; la page
    suivante le fait."""
    client = login_client(bureau)
    deadline = timezone.now() + timedelta(days=5)
    TwoFactor.objects.update_or_create(user=bureau, defaults={"deadline": deadline})
    session = client.session
    session["fildeau_2fa_deadline"] = {"deadline": deadline.timestamp(), "reminded": "2000-01-01"}
    session.save()
    key = session.session_key
    Session.objects.filter(session_key=key).update(expire_date=timezone.now() + timedelta(days=2))
    before = _expiry(key)
    response = client.get(reverse("notifications:bell"))
    assert response.status_code == 200
    assert COOKIE not in response.cookies
    assert _expiry(key) == before
    assert SessionStore(session_key=key)["fildeau_2fa_deadline"]["reminded"] == "2000-01-01"
    response = client.get(reverse("notifications:list"))
    assert response.cookies[COOKIE].value == key
    assert _expiry(key) > before
    today = timezone.localdate().isoformat()
    assert SessionStore(session_key=key)["fildeau_2fa_deadline"]["reminded"] == today


def test_the_bell_of_a_session_past_thirty_days_closes_it(login_client, technicien):
    client = login_client(technicien)
    session = client.session
    session[LOGIN_AT_KEY] = (timezone.now() - timedelta(days=30, minutes=1)).timestamp()
    session.save()
    key = session.session_key
    response = client.get(reverse("notifications:bell"))
    assert response.status_code == 302
    assert response["Location"].startswith("/connexion/")
    assert not Session.objects.filter(session_key=key).exists()
