"""Fixtures des tests du dépôt (spec 017). Comptes, articles et chantiers fictifs.

Comme ceux des chantiers, ces tests tournent sans calendrier de l'entreprise (aucun jour férié
ni fermeture), avec des fichiers dans un dossier temporaire.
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
