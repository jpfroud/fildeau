"""Recherche des documents par ce qui les entoure (lot L5, rang 11, D-486 ; spec 016, FR-029).

Le texte cherché lit aussi l'immeuble lié (son adresse), le lieu, l'intervention (son numéro) ou
le chantier (son nom, son numéro), et, au bureau seulement, la régie : le client de
l'intervention ou du chantier et la gérance de l'immeuble. Le terrain ne trouve que ce qu'il
ouvre déjà : jamais un document « Contient des prix » ni « Bureau seulement », jamais par le
nom d'une régie. Le sous-traitant ne trouve rien dans la rubrique. Données fictives.
"""

from datetime import UTC, datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.documents import catalog
from apps.documents.search import DocumentSearch
from apps.interventions.attachments import add_attachment
from apps.interventions.models import AttachmentKind
from apps.worksites import files as worksite_files
from apps.worksites import services as worksite_services
from apps.worksites.models import DocumentKind
from tests import factories
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db

AGENCY = "Exemple Gérance SA"
CLIENT = "Régie Recherche Essai SA"
STREET = "Rue des Tilleuls"
CITY = "Ormeville"
SITE = "Résidence Les Ormeaux"
OFFICE_ONLY = {"Offre détaillée", "Note interne", "Devis signé"}


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    moment = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: moment)


def _titles(user, text: str = "") -> set[str]:
    filters = catalog.Filters.from_query({"vue": catalog.VIEW_ALL, "q": text})
    return {row.title for row in catalog.page(user, filters).rows}


@pytest.fixture
def world(bureau, technicien):
    """Un immeuble géré par une régie, une intervention du technicien et un chantier dont il
    est l'équipe, chacun avec ses fichiers ; un autre immeuble, sans lui."""
    agency = factories.requester(name=AGENCY)
    client = factories.requester(name=CLIENT)
    building = factories.building(
        street=STREET, number="7", postal_code="1201", city=CITY, managing_agency=agency
    )
    place = factories.location(building)
    mine = factories.planned(bureau, [technicien], make.today(), requester_=client, location_=place)
    site = worksite_services.create_worksite(
        actor=bureau, name=SITE, requester=client, building=building, team=[technicien]
    )
    factories.document(bureau, label="Notice robinetterie", building=building, team_visible=True)
    factories.document(bureau, label="Relevé du lieu", location=place, team_visible=True)
    factories.document(bureau, label="Bon de garantie", intervention=mine, team_visible=True)
    factories.document(bureau, label="Offre détaillée", building=building, has_prices=True)
    factories.document(bureau, label="Note interne", building=building)
    # Montré au technicien par le bureau (D-643).
    add_attachment(
        mine,
        test_files.pdf("schema-colonne.pdf"),
        kind=AttachmentKind.DOCUMENT,
        actor=bureau,
        shown=True,
    )
    worksite_files.add_document(
        site,
        test_files.pdf("plan-execution.pdf"),
        actor=bureau,
        kind=DocumentKind.PLAN,
        label="Plan d'exécution",
        has_prices=False,
        team_visible=True,
    )
    worksite_files.add_document(
        site,
        test_files.pdf("devis.pdf"),
        actor=bureau,
        kind=DocumentKind.DOCUMENT,
        label="Devis signé",
        has_prices=True,
        team_visible=False,
    )
    make.photo(site, bureau, name="dalle.png")
    elsewhere = factories.building(street="Chemin Lointain", city="Loinville")
    factories.document(bureau, label="Notice ailleurs", building=elsewhere, team_visible=True)
    return {"building": building, "intervention": mine, "site": site}


AROUND_THE_BUILDING = {
    "Notice robinetterie",
    "Relevé du lieu",
    "Bon de garantie",
    "Offre détaillée",
    "Note interne",
    "schema-colonne.pdf",
    "Plan d'exécution",
    "Devis signé",
    "Photo du chantier",
}
# La photo du chantier a un titre clair, jamais le nom de son fichier (R-7, D-538).
ON_THE_SITE = {"Plan d'exécution", "Devis signé", "Photo du chantier"}
ON_THE_INTERVENTION = {"Bon de garantie", "schema-colonne.pdf"}


def test_the_office_finds_files_by_the_address_of_their_building(bureau, world):
    assert _titles(bureau, "Tilleuls") == AROUND_THE_BUILDING
    assert _titles(bureau, "tilleuls 7") == AROUND_THE_BUILDING
    assert _titles(bureau, "1201 ormeville") == AROUND_THE_BUILDING
    assert _titles(bureau, "Lointain") == {"Notice ailleurs"}


def test_the_office_finds_worksite_files_by_its_name_or_number(bureau, world):
    assert _titles(bureau, "Ormeaux") == ON_THE_SITE
    assert _titles(bureau, world["site"].number) == ON_THE_SITE


def test_the_office_finds_intervention_files_by_its_number(bureau, world):
    assert _titles(bureau, world["intervention"].number) == ON_THE_INTERVENTION


def test_the_office_finds_files_by_the_name_of_the_regie(bureau, world):
    """Client de l'intervention et du chantier ; gérance de l'immeuble (et donc de ce qui y
    est rattaché)."""
    assert _titles(bureau, "Recherche Essai") == ON_THE_INTERVENTION | ON_THE_SITE
    assert _titles(bureau, "Exemple Gérance") == AROUND_THE_BUILDING


def test_a_far_page_and_the_first_ones_are_the_same_list(bureau, world, monkeypatch):
    """Recette R22-5 (D-800) : une page lue par ses clés ou en deux fois, la même liste."""
    filters = catalog.Filters(view=catalog.VIEW_ALL, text="e")
    near = [catalog.page(bureau, filters, number, size=2) for number in (1, 2, 99)]
    monkeypatch.setattr(catalog, "FIRST", 0)
    far = [catalog.page(bureau, filters, number, size=2) for number in (1, 2, 99)]
    assert near == far and near[0].total > 2 and near[0].rows


def test_the_label_and_the_name_still_count(bureau, world):
    assert _titles(bureau, "robinetterie") == {"Notice robinetterie"}
    assert _titles(bureau, "schema colonne") == {"schema-colonne.pdf"}
    # Les mots peuvent venir du fichier et de ce qui l'entoure à la fois.
    assert _titles(bureau, "plan ormeaux") == {"Plan d'exécution"}


def test_the_worker_finds_only_what_he_already_opens(technicien, world):
    """Par l'adresse ou le chantier : exactement ce que la rubrique lui montre sans texte,
    jamais un document aux prix ni réservé au bureau."""
    visible = _titles(technicien)
    assert visible and not visible & OFFICE_ONLY
    assert _titles(technicien, "Tilleuls") == visible
    assert _titles(technicien, "Ormeaux") == ON_THE_SITE - OFFICE_ONLY
    assert _titles(technicien, world["intervention"].number) == ON_THE_INTERVENTION


def test_the_worker_never_finds_by_the_name_of_a_regie(field, technicien, world):
    assert _titles(technicien, "Recherche Essai") == set()
    assert _titles(technicien, "Exemple Gérance") == set()
    assert DocumentSearch().search(technicien, "Gérance") is None
    response = field.get(reverse("documents:list"), {"vue": "tous", "q": "Gérance"})
    assert response.status_code == 200
    assert response.context["page"].total == 0
    # La liste sans texte ne montre jamais une régie au terrain.
    page = field.get(reverse("documents:list"), {"vue": "tous"}).content.decode()
    assert CLIENT not in page and AGENCY not in page


def test_another_worker_finds_nothing_there(technicien_b, world):
    assert _titles(technicien_b, "Tilleuls") == set()
    assert _titles(technicien_b, "Ormeaux") == set()


def test_a_subcontractor_finds_nothing_in_the_section(login_client, bureau, world):
    """Même dans l'équipe d'une étape du chantier : la rubrique lui est fermée (lot F11), et la
    liste réunie ne lui donnerait rien si une route s'ouvrait par erreur (R10)."""
    person = factories.subcontractor(factories.company(bureau))
    make.step(world["site"], bureau, team=[person])
    assert _titles(person, "Ormeaux") == set()
    assert _titles(person, "Recherche Essai") == set()
    client = login_client(person)
    response = client.get(reverse("documents:list"), {"vue": "tous", "q": "Ormeaux"})
    assert response.status_code == 403
    page = response.content.decode()
    assert CLIENT not in page and AGENCY not in page


def test_the_global_search_of_the_office_reads_the_links_too(bureau, world):
    group = DocumentSearch().search(bureau, "Ormeville")
    assert group.total == len(AROUND_THE_BUILDING)
    assert DocumentSearch().search(bureau, "Gérance").total == len(AROUND_THE_BUILDING)
