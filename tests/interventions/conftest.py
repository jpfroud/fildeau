"""Fixtures des tests du planning (spec 002).

Le lot F4 inscrit au démarrage le calendrier des jours fériés et des fermetures
(``apps.interventions.closures``). Ces tests vérifient les règles du planning d'avant ce lot :
sans lecteur, aucun jour n'est fermé et les jours fériés sont réputés connus (revue R7). Le
calendrier réel est couvert par ``tests/staff/test_planning_closures.py``.
"""

import pytest

from apps.interventions import closures


@pytest.fixture(autouse=True)
def _no_company_calendar():
    with closures.use():
        yield
