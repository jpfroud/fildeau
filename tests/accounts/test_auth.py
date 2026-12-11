"""Identifiant compté par django-axes : normalisé comme à la connexion."""

from django.test import RequestFactory

from apps.accounts.auth import axes_username


def test_username_from_credentials_is_normalized():
    assert axes_username(None, {"username": "  Jean.DUPONT "}) == "jean.dupont"


def test_username_falls_back_to_the_form():
    request = RequestFactory().post("/connexion/", {"username": "Marie"})
    assert axes_username(request, None) == "marie"


def test_username_is_empty_without_form():
    request = RequestFactory().get("/connexion/")
    request.POST = None
    assert axes_username(request, {}) == ""
