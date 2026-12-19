"""Fixtures des tests des chantiers (spec 011). Comptes et données fictifs.

Comme ceux du planning, ces tests tournent sans calendrier de l'entreprise (aucun jour férié
ni fermeture) sauf quand ils en posent un eux-mêmes (``closures.use``).
"""

import pytest

from apps.interventions import closures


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
def field(login_client, technicien):
    return login_client(technicien)
