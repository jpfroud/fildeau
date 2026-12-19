"""Fixtures des entretiens périodiques (spec 014). Comptes, lieux et entretiens fictifs."""

import datetime

import pytest
from django.utils import timezone

from apps.notifications import push
from tests import factories

# Jour suisse fixe des écrans : deux mois avant la première échéance de ``rule``.
TODAY = datetime.date(2027, 7, 1)


@pytest.fixture(autouse=True)
def _push_inline():
    """Envois aux appareils dans le fil du test (aucun ne part : pas de clés en test)."""
    with push.inline():
        yield


@pytest.fixture
def rule(bureau):
    """« Détartrage du chauffe-eau », tous les 6 mois depuis le 31.08.2027, 30 jours d'avance."""
    return factories.maintenance_rule(bureau)


@pytest.fixture
def today(monkeypatch):
    """Les écrans et le formulaire lisent ce jour comme le jour suisse courant."""
    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: TODAY)
    return TODAY
