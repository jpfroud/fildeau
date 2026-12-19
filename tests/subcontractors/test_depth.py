"""Défense en profondeur (spec 018, T049 ; R10) : interventions, documents et recherche globale
ne rendent rien à un sous-traitant, même si une route s'ouvrait par erreur. La liste fermée
protège les pages ; ces filtres protègent les données. Données fictives.
"""

import pytest

from apps.core import search
from apps.documents import catalog
from apps.documents.access import documents_visible_to
from apps.interventions.access import interventions_assigned_to, interventions_visible_to
from apps.interventions.models import Assignment
from apps.worksites import files as worksite_files
from apps.worksites.models import DocumentKind
from tests import factories
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db

WORD = "Essai"


@pytest.fixture
def day(geneva):
    geneva.set(2026, 12, 21, 10)
    return make.today()


@pytest.fixture
def world(day, bureau, technicien, subcontractor):
    """Son chantier (étape, plan montré à l'équipe sans prix, photo), une intervention du même
    immeuble où il serait affecté (ligne posée en base : impossible par les pages), un document
    de l'immeuble montré à l'équipe et un groupe : tout porte le mot cherché."""
    site = make.worksite(bureau, name=f"Villa {WORD}")
    make.step(site, bureau, label="Carrelage", start=day, team=[technicien, subcontractor])
    worksite_files.add_document(
        site,
        test_files.pdf(f"plan-{WORD.lower()}.pdf"),
        actor=bureau,
        kind=DocumentKind.PLAN,
        label=f"Plan {WORD}",
        has_prices=False,
        team_visible=True,
    )
    make.photo(site, bureau, name=f"{WORD.lower()}.png")
    location = factories.location(site.building)
    job = factories.planned(
        bureau, [technicien], day, location_=location, description=f"Fuite {WORD} sous l'évier."
    )
    Assignment.objects.create(intervention=job, worker=subcontractor, assigned_by=bureau)
    factories.document(
        bureau, name=f"{WORD}-immeuble.pdf", building=site.building, team_visible=True
    )
    factories.chat_group(bureau, technicien, name=f"Groupe {WORD}")
    return site


def test_no_intervention_even_with_an_assignment_row(world, technicien, subcontractor):
    assert interventions_visible_to(subcontractor).count() == 0
    assert interventions_assigned_to(subcontractor).count() == 0
    assert interventions_visible_to(technicien).count() == 1


def test_no_document_and_no_file_of_the_catalog(world, technicien, subcontractor):
    assert documents_visible_to(subcontractor).count() == 0
    for view in (catalog.VIEW_ALL, catalog.VIEW_DOCUMENTS):
        filters = catalog.Filters(view=view)
        assert catalog.count(subcontractor, filters) == 0
        assert catalog.page(subcontractor, filters).rows == []
        assert catalog.latest(subcontractor, filters, 3) == []
    assert catalog.count(technicien, catalog.Filters(view=catalog.VIEW_ALL)) >= 3


def test_every_search_group_is_empty_for_him(world, bureau, subcontractor):
    keys = [key for key, _ in search.providers()]
    assert {"interventions", "chantiers", "documents", "groupes"} <= set(keys)
    for key, provider in search.providers():
        assert provider.search(subcontractor, WORD) is None, key
    found = {key for key, provider in search.providers() if provider.search(bureau, WORD)}
    assert {"interventions", "chantiers", "documents", "groupes"} <= found
