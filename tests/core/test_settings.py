"""Réglages refusés sur un environnement aux données réelles (FR-018).

Chaque test charge une copie isolée de config/settings.py : les réglages utilisés par
les autres tests ne changent pas.
"""

import importlib.util
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

SETTINGS_FILE = Path(__file__).resolve().parents[2] / "config" / "settings.py"
SECRET = "cle-de-test-seulement-" + "x" * 40


def load_settings(monkeypatch, **env):
    for name in ("FILDEAU_DATA_PROTECTED", "DJANGO_DEBUG", "DJANGO_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    spec = importlib.util.spec_from_file_location("fildeau_settings_copy", SETTINGS_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_protected_environment_with_a_secret_key(monkeypatch):
    settings = load_settings(monkeypatch, FILDEAU_DATA_PROTECTED="1", DJANGO_SECRET_KEY=SECRET)
    assert settings.DATA_PROTECTED is True
    assert settings.DEBUG is False
    assert settings.SESSION_COOKIE_SECURE is True


def test_protected_environment_requires_a_secret_key(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        load_settings(monkeypatch, FILDEAU_DATA_PROTECTED="1")


def test_debug_is_refused_on_a_protected_environment(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="DJANGO_DEBUG"):
        load_settings(
            monkeypatch,
            FILDEAU_DATA_PROTECTED="1",
            DJANGO_SECRET_KEY=SECRET,
            DJANGO_DEBUG="1",
        )


@pytest.mark.parametrize("value", ["true", "oui", "2", "1;"])
def test_unexpected_protection_value_is_refused(monkeypatch, value):
    with pytest.raises(ImproperlyConfigured, match="FILDEAU_DATA_PROTECTED"):
        load_settings(monkeypatch, FILDEAU_DATA_PROTECTED=value, DJANGO_SECRET_KEY=SECRET)


@pytest.mark.parametrize("value", ["", "0"])
def test_local_environment_is_not_protected(monkeypatch, value):
    settings = load_settings(monkeypatch, FILDEAU_DATA_PROTECTED=value)
    assert settings.DATA_PROTECTED is False
    assert settings.SECRET_KEY.startswith("django-insecure-")
