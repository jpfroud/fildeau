"""Fixtures des tests du dépôt (spec 017). Comptes, articles et chantiers fictifs.

Comme ceux des chantiers, ces tests tournent sans calendrier de l'entreprise (aucun jour férié
ni fermeture), avec des fichiers dans un dossier temporaire.
"""

import pytest
from django.utils import timezone

from apps.interventions import closures
from tests import factories
from tests.worksites import make


@pytest.fixture(autouse=True)
def _no_company_calendar():
    with closures.use():
        yield


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def office_field(make_user):
    """Personne du bureau qui va sur le terrain (FR-008) : la prise lui est ouverte."""
    return make_user(
        "bureau.terrain.test",
        role="bureau",
        first_name="Noé",
        last_name="Nouveau",
        is_field_worker=True,
    )


@pytest.fixture
def job(bureau, technicien):
    """Intervention « Planifiée » aujourd'hui, affectée au technicien."""
    return factories.planned(bureau, [technicien], timezone.localdate())


@pytest.fixture
def site(bureau, technicien):
    """Chantier « En cours » (une étape a commencé aujourd'hui), le technicien dans l'équipe."""
    worksite = make.worksite(bureau, team=[technicien])
    make.step(worksite, bureau, start=make.today())
    return worksite


@pytest.fixture
def item(bureau):
    """Article « Joint d'essai 40 mm », 10 pce en stock."""
    return factories.article(bureau, name="Joint d'essai 40 mm", quantity="10")


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)
