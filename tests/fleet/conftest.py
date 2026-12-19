"""Fixtures des tests de la géolocalisation (lot F12, spec 019)."""

import pytest

from apps.fleet import geocoding


@pytest.fixture(autouse=True)
def _no_provider_pause():
    """Les pauses des fournisseurs vivent dans la mémoire du processus (cache locmem) : chaque
    test commence et finit sans pause."""
    geocoding.resume_all()
    yield
    geocoding.resume_all()
