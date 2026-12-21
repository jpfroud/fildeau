"""Fixtures des tests des tableaux (lot F15, spec 021). Comptes et données fictifs.

Comme ceux du planning et des chantiers, ces tests tournent sans calendrier de l'entreprise
(aucun jour férié ni fermeture) sauf quand ils en posent un eux-mêmes (``closures.use``).
"""

import pytest

from apps.interventions import closures
from tests.tables.trial import trial  # noqa: F401  (tableau d.essai, tests/tables/trial.py)


@pytest.fixture(autouse=True)
def _no_company_calendar():
    with closures.use():
        yield


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def boss(login_client, direction):
    return login_client(direction)


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)
