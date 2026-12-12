"""Fixtures des exports : un compte du bureau connecté et des fichiers dans un dossier jetable."""

import pytest

from apps.exports import report


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture(autouse=True)
def fresh_logo():
    """Le logo réduit est gardé en mémoire par nom (D-057) : chaque test part sans lui."""
    report._logo.cache_clear()
    yield
    report._logo.cache_clear()


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)
