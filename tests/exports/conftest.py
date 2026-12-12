"""Fixtures des exports : un compte du bureau connecté et des fichiers dans un dossier jetable."""

import pytest


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)
