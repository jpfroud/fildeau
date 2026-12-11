"""Contrôle de santé (contracts/health.md, lacune 5)."""

from unittest import mock

import pytest
from django.db import OperationalError, connections
from django.test import Client


@pytest.mark.django_db
def test_healthz_reports_ok_with_version(settings):
    settings.FILDEAU_VERSION = "abc1234"
    response = Client().get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "abc1234"}
    assert response["Cache-Control"] == "no-store"
    assert settings.SESSION_COOKIE_NAME not in response.cookies


@pytest.mark.django_db
def test_healthz_reports_unavailable_without_database():
    with mock.patch.object(connections["default"], "cursor", side_effect=OperationalError):
        response = Client().get("/healthz")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert response["Cache-Control"] == "no-store"


@pytest.mark.django_db
def test_healthz_accepts_only_get():
    assert Client().post("/healthz").status_code == 405
