"""Fixtures des entretiens périodiques (spec 014). Comptes, lieux et entretiens fictifs."""

import pytest

from apps.notifications import push
from tests import factories


@pytest.fixture(autouse=True)
def _push_inline():
    """Envois aux appareils dans le fil du test (aucun ne part : pas de clés en test)."""
    with push.inline():
        yield


@pytest.fixture
def rule(bureau):
    """« Détartrage du chauffe-eau », tous les 6 mois depuis le 31.08.2027, 30 jours d'avance."""
    return factories.maintenance_rule(bureau)
