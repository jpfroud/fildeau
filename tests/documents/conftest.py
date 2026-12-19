"""Fixtures des tests de la rubrique « Documents » (lot F8, spec 016). Données fictives.

Les fichiers sont écrits dans un MEDIA_ROOT temporaire ; aucun calendrier de l'entreprise
(comme les tests du planning et des chantiers).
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
