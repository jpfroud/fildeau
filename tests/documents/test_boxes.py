"""Documents de la rubrique sur les fiches des autres apps (lot F8 ; T021, T031, R4, D-289).

Fiches d'un immeuble et d'un lieu (répertoire, bureau) : bloc « Documents » et ajout
prérempli. Fiche d'une intervention : au téléphone, les documents de l'intervention, de son
lieu et de son immeuble que le technicien peut ouvrir, dans la carte « Documents / Photos » et
comptés avec les pièces jointes ; au bureau, la sous-liste « Documents rangés » et l'ajout.
"""

import pytest
from django.urls import reverse

from apps.interventions import extensions
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def mine(bureau, technicien):
    return factories.planned(bureau, [technicien], make.today())


def test_the_building_page_shows_its_documents_and_a_prefilled_add(office, bureau, mine):
    building = mine.location.building
    factories.document(bureau, building=building, label="Plan des colonnes")
    factories.document(bureau, location=mine.location, label="Notice du lieu")
    page = office.get(reverse("directory:building", args=[building.pk])).content.decode()
    assert "Documents (1)" in page
    assert "Plan des colonnes" in page and "Notice du lieu" not in page
    assert f"{reverse('documents:add')}?immeuble={building.pk}" in page


def test_the_place_page_shows_its_documents_and_a_prefilled_add(office, bureau, mine):
    location = mine.location
    factories.document(bureau, location=location, label="Notice du lieu")
    factories.document(
        bureau, location=location, label="Ancienne", removed_by=bureau, removed_at=mine.created_at
    )
    page = office.get(reverse("directory:location", args=[location.pk])).content.decode()
    assert "Documents (1)" in page
    assert "Notice du lieu" in page and "Ancienne" not in page
    assert f"{reverse('documents:add')}?lieu={location.pk}" in page


def test_a_place_without_documents_says_so(office, mine):
    page = office.get(reverse("directory:location", args=[mine.location.pk])).content.decode()
    assert "Aucun document rangé ici." in page


def test_the_worker_card_counts_and_shows_only_what_he_can_open(field, bureau, mine):
    location = mine.location
    shown = [
        factories.document(bureau, intervention=mine, label="Schéma", team_visible=True),
        factories.document(bureau, location=location, label="Notice", team_visible=True),
        factories.document(
            bureau, building=location.building, label="Plan de l'immeuble", team_visible=True
        ),
    ]
    factories.document(bureau, intervention=mine, label="Devis", has_prices=True)
    factories.document(bureau, location=location, label="Note du bureau")
    factories.document(bureau, label="Charte de l'entreprise", team_visible=True)
    page = field.get(reverse("field:detail", args=[mine.number])).content.decode()
    assert "Documents / Photos (3)" in page
    for document in shown:
        assert reverse("documents:detail", args=[document.pk]) in page
    assert "Devis" not in page and "Note du bureau" not in page
    assert "Charte de l&#x27;entreprise" not in page  # l'entreprise : dans la rubrique
    assert reverse("documents:add") not in page


def test_the_office_page_lists_the_filed_documents_and_the_add(office, bureau, mine):
    document = factories.document(bureau, intervention=mine, label="Schéma", has_prices=True)
    page = office.get(reverse("interventions:detail", args=[mine.number])).content.decode()
    assert "Documents rangés" in page
    assert reverse("documents:detail", args=[document.pk]) in page
    # Relecture du Safari d'iPhone (R-25) : une seule façon d'ajouter un fichier, qui demande ce
    # que c'est ; « Document à ranger » est une de ses tuiles, plus un bouton à part.
    add = page[page.index('<h3 id="ajouter-un-fichier">Ajouter un fichier</h3>') :]
    add_url = f"{reverse('documents:add')}?intervention={mine.number}"
    tile = f'<a class="file-tile i-folder" href="{add_url}">'
    assert tile in add and page.count(f"{reverse('documents:add')}?intervention=") == 1
    assert "Ajouter des pièces jointes" not in page
    assert add.index('name="work_order_file"') < add.index('name="documents"') < add.index(tile)


def test_without_the_rubric_the_intervention_pages_are_unchanged(office, field, bureau, mine):
    factories.document(bureau, intervention=mine, team_visible=True)
    with extensions.use():
        office_page = office.get(reverse("interventions:detail", args=[mine.number]))
        field_page = field.get(reverse("field:detail", args=[mine.number]))
    assert "Documents rangés" not in office_page.content.decode()
    assert "Documents / Photos (0)" in field_page.content.decode()


def test_the_worker_tiles_are_read_in_one_query(rf, technicien, bureau, mine):
    for index in range(5):
        factories.document(bureau, intervention=mine, team_visible=True, name=f"{index}.pdf")
    request = rf.get("/")
    request.user = technicien
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as queries:
        tiles = extensions.file_tiles(request, mine, for_field=True)
    assert len(tiles) == 5
    assert len(queries) == 1


# Fiche d'un chantier (T039, D-289) ---------------------------------------------------------------


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


def test_the_worksite_shows_its_building_documents_under_its_own(office, bureau, site):
    building = site.building
    factories.document(bureau, building=building, label="Plan des colonnes")
    factories.document(bureau, location=factories.location(building), label="Notice d'un lieu")
    url = reverse("worksites:detail", args=[site.number])
    page = office.get(url, {"onglet": "documents"}).content.decode()
    assert "Documents de l&#x27;immeuble (1)" in page
    assert "Plan des colonnes" in page and "Notice d" not in page
    assert f"{reverse('documents:add')}?chantier={site.number}" in page
    assert page.index("ws-docs-block") < page.index("doc-box")
    plans = office.get(url, {"onglet": "plans"}).content.decode()
    assert "Plan des colonnes" in plans
    assert "Plan des colonnes" not in office.get(url).content.decode()  # onglet « Étapes »


def test_a_team_worker_sees_only_shown_documents_without_prices(
    field, bureau, site, login_client, technicien_b
):
    building = site.building
    factories.document(bureau, building=building, label="Plan montré", team_visible=True)
    factories.document(bureau, building=building, label="Note du bureau")
    factories.document(bureau, building=building, label="Devis signé", has_prices=True)
    url = reverse("worksites:detail", args=[site.number])
    page = field.get(url, {"onglet": "documents"}).content.decode()
    assert "Documents de l&#x27;immeuble (1)" in page
    assert "Plan montré" in page
    assert "Note du bureau" not in page and "Devis signé" not in page
    assert reverse("documents:add") not in page
    # Un technicien hors de l'équipe n'ouvre pas la fiche du chantier.
    assert login_client(technicien_b).get(url, {"onglet": "documents"}).status_code == 404


def test_adding_from_a_worksite_files_on_its_building_and_comes_back(office, bureau, site):
    from tests import files as test_files

    url = reverse("documents:add")
    form = office.get(url, {"chantier": site.number}).context["form"]
    assert [key for key, _ in form.fields["rattachement"].choices] == [
        f"immeuble-{site.building_id}"
    ]
    response = office.post(
        f"{url}?chantier={site.number}",
        {
            "fichiers": [test_files.pdf("colonnes.pdf")],
            "rattachement": f"immeuble-{site.building_id}",
            "visibilite": "bureau",
        },
    )
    assert response["Location"] == (
        reverse("worksites:detail", args=[site.number]) + "?onglet=documents"
    )
