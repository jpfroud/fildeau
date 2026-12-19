"""Fixtures des groupes de discussion (spec 012). Comptes, groupes et messages fictifs."""

import pytest

from apps.notifications import push
from tests import factories


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    """Fichiers des messages dans un dossier jetable, jamais dans celui du dépôt."""
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture(autouse=True)
def _push_inline():
    """Envois aux appareils dans le fil du test (aucun ne part : pas de clés en test)."""
    with push.inline():
        yield


@pytest.fixture
def outsider(make_user):
    """Technicien qui n'est membre d'aucun groupe."""
    return make_user("technicien.c.test", role="technicien", first_name="Sami", last_name="Évier")


@pytest.fixture
def group(bureau, technicien, technicien_b):
    """Groupe actif : le bureau (créateur) et deux techniciens."""
    return factories.chat_group(bureau, technicien, technicien_b, name="Secrétariat")
