"""Fixtures des essais de bexio : le sous-traitant prêt vient des essais des sous-traitants.

Après chaque essai du dossier qui a servi le faux bexio, chaque demande reçue doit se tenir au
contrat écrit (contracts/bexio-api.md ; T010).
"""

import pytest

from tests.bexio.contract import breaches
from tests.subcontractors.conftest import firm, subcontractor  # noqa: F401


@pytest.fixture(autouse=True)
def keeps_to_the_contract(request):
    fake = request.getfixturevalue("bexio_fake") if "bexio_fake" in request.fixturenames else None
    yield
    if fake is not None:
        assert [text for seen in fake.requests for text in breaches(seen)] == []
