"""Préproduction : chaque page le dit, et la production n'en montre rien (D-862)."""

import pytest
from django.template.loader import render_to_string
from django.test import override_settings
from django.urls import reverse

MARKS = ("preprod-band", "preprod-frame", "<title>PRÉPRODUCTION")


@pytest.mark.django_db
def test_the_login_page_says_it_is_the_preprod(client):
    with override_settings(PREPROD=True):
        page = client.get(reverse("accounts:login")).content.decode()
    for mark in MARKS:
        assert mark in page, mark
    assert "données fictives" in page
    # Sur l'écran d'accueil d'un téléphone, un autre nom, et pas le manifeste de la vraie.
    assert 'content="TEST Fildeau"' in page
    assert "manifest.webmanifest" not in page


@pytest.mark.django_db
def test_the_production_shows_no_mark(client):
    page = client.get(reverse("accounts:login")).content.decode()
    for mark in MARKS:
        assert mark not in page, mark
    assert 'content="Fildeau"' in page
    assert "manifest.webmanifest" in page


def test_the_error_page_is_marked_without_any_context():
    with override_settings(PREPROD=True):
        page = render_to_string("500.html")
    for mark in MARKS:
        assert mark in page, mark
    assert "preprod" not in render_to_string("500.html")


def test_the_photo_page_is_marked():
    """Elle n'hérite pas de base.html."""
    context = {"slide": {"title": "Photo"}, "total": 1, "rank": 1, "close": "/"}
    with override_settings(PREPROD=True):
        page = render_to_string("core/photo_viewer.html", context)
    for mark in MARKS:
        assert mark in page, mark
    assert "manifest.webmanifest" not in page
