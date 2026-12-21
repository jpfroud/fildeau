"""Activation de bexio par les secrets du serveur seulement (lot F13, research.md R2 et R11)."""

import pytest
from django.core.exceptions import ImproperlyConfigured

from tests.core.test_settings import SECRET, load_settings

# Identifiants visiblement factices, propres aux essais.
CLIENT_ID = "identifiant-factice"
CLIENT_SECRET = "secret-factice-" + "z" * 20
NAMES = ("BEXIO_CLIENT_ID", "BEXIO_CLIENT_SECRET", "BEXIO_KIT_ORIGIN", "BEXIO_KIT_BROWSER_ORIGIN")


@pytest.fixture
def load(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    return lambda **env: load_settings(monkeypatch, **env)


def test_off_without_any_secret(load):
    settings = load()
    assert settings.BEXIO_ENABLED is False
    assert settings.BEXIO_CLIENT_ID == settings.BEXIO_CLIENT_SECRET == ""
    assert "apps.bexio" in settings.INSTALLED_APPS


@pytest.mark.parametrize(
    "env",
    [
        {"BEXIO_CLIENT_ID": CLIENT_ID},
        {"BEXIO_CLIENT_SECRET": CLIENT_SECRET},
        {"BEXIO_CLIENT_ID": CLIENT_ID, "BEXIO_CLIENT_SECRET": "   "},
        {"BEXIO_CLIENT_ID": " ", "BEXIO_CLIENT_SECRET": CLIENT_SECRET},
    ],
)
def test_off_when_one_secret_is_missing_or_empty(load, env):
    """Checklist CHK002 : un seul secret, ou un secret vide, laisse bexio désactivé."""
    assert load(**env).BEXIO_ENABLED is False


def test_on_with_both_secrets(load):
    settings = load(BEXIO_CLIENT_ID=CLIENT_ID, BEXIO_CLIENT_SECRET=CLIENT_SECRET)
    assert settings.BEXIO_ENABLED is True
    assert settings.BEXIO_CLIENT_ID == CLIENT_ID
    assert settings.BEXIO_KIT_ORIGIN == settings.BEXIO_KIT_BROWSER_ORIGIN == ""


def test_kit_origins_are_read_on_a_local_environment(load):
    settings = load(
        BEXIO_KIT_ORIGIN="http://faux-bexio:8080",
        BEXIO_KIT_BROWSER_ORIGIN="http://localhost:8817",
    )
    assert settings.BEXIO_KIT_ORIGIN == "http://faux-bexio:8080"
    assert settings.BEXIO_KIT_BROWSER_ORIGIN == "http://localhost:8817"


@pytest.mark.parametrize("name", ["BEXIO_KIT_ORIGIN", "BEXIO_KIT_BROWSER_ORIGIN"])
def test_kit_origins_are_refused_on_a_protected_environment(load, name):
    with pytest.raises(ImproperlyConfigured, match=name):
        load(
            FILDEAU_DATA_PROTECTED="1",
            DJANGO_SECRET_KEY=SECRET,
            **{name: "http://faux-bexio:8080"},
        )


def test_protected_environment_without_kit_origins_starts(load):
    settings = load(
        FILDEAU_DATA_PROTECTED="1",
        DJANGO_SECRET_KEY=SECRET,
        BEXIO_CLIENT_ID=CLIENT_ID,
        BEXIO_CLIENT_SECRET=CLIENT_SECRET,
    )
    assert settings.BEXIO_ENABLED is True
