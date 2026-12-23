"""Documents de la rubrique sur les fiches des autres apps (lot F8 ; T021, T031, R4, D-289).

Fiches d'un immeuble et d'un lieu (répertoire, bureau) : bloc « Documents » et ajout
prérempli. Fiche d'une intervention : au téléphone, les documents de l'intervention, de son
lieu et de son immeuble que le technicien peut ouvrir, dans la carte « Documents / Photos » et
comptés avec les pièces jointes ; au bureau, la sous-liste « Documents rangés » et l'ajout.
"""

import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.spreadsheet import XLSX
from apps.interventions import extensions
from apps.worksites import files
from apps.worksites.models import DocumentKind
from tests import factories
from tests import files as test_files
from tests.pages import as_read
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


def _listed(page: str) -> list[str]:
    """Les titres de la liste de l'onglet, dans l'ordre où la page les écrit."""
    found = re.findall(r'<span class="ws-doc-title">(?:<span[^>]*title="([^"]*)"|([^<]*))', page)
    return [name or title for name, title in found]


def test_the_worksite_lists_its_building_documents_with_its_own(office, bureau, site, media):
    """R52-4 : une seule liste, comptée dans l'onglet, avec « Immeuble » sur la ligne ; un plan de
    l'immeuble sous « Plans » ; le document d'un lieu de l'immeuble reste sur la fiche du lieu."""
    building = site.building
    plan = factories.document(bureau, building=building, label="Plan des colonnes", is_plan=True)
    note = factories.document(bureau, building=building, label="Notice de la chaudière")
    factories.document(bureau, location=factories.location(building), label="Notice d'un lieu")
    own = files.add_document(
        site,
        test_files.pdf("schema.pdf"),
        actor=bureau,
        kind=DocumentKind.DOCUMENT,
        label="",
        has_prices=False,
        team_visible=False,
    )
    url = reverse("worksites:detail", args=[site.number])
    steps = office.get(url).content.decode()  # l'onglet qui s'ouvre annonce déjà les nombres
    assert "Plans (1)" in steps and "Documents (2)" in steps
    page = office.get(url, {"onglet": "documents"}).content.decode()
    assert _listed(page) == ["schema.pdf", "Notice de la chaudière"]  # le plus récent d'abord
    assert page.count('<span class="hint">Immeuble') == 1
    who = f"{timezone.localdate():%d.%m.%Y} · {bureau.display_name}"
    assert f"Immeuble · {who}" in as_read(page) and as_read(page).count(who) == 2  # R34-3
    # Il s'ouvre sur sa fiche, où il se corrige ; jamais par les adresses du chantier.
    assert f"{reverse('documents:detail', args=[note.pk])}?chantier={site.number}" in page
    edits = re.findall(r'href="([^"]*)">Modifier<', page)
    assert edits == [reverse("worksites:document_edit", args=[site.number, own.pk])]
    assert f"{reverse('documents:add')}?chantier={site.number}" in page
    plans = office.get(url, {"onglet": "plans"}).content.decode()
    assert _listed(plans) == ["Plan des colonnes"]
    assert f"{reverse('documents:detail', args=[plan.pk])}?chantier={site.number}" in plans


def test_a_team_worker_counts_and_sees_only_what_he_may_open(
    field, bureau, site, login_client, technicien_b
):
    """R52-4, refus : ni compté, ni nommé, ni ouvert, un document du bureau, avec des prix, retiré,
    en tableur, ou d'un immeuble où il ne travaille pas."""
    building = site.building
    shown = factories.document(bureau, building=building, label="Vidéo montrée", team_visible=True)
    elsewhere = make.worksite(bureau, name="Villa Ailleurs").building
    assert elsewhere != building
    hidden = [
        factories.document(bureau, building=building, label="Note du bureau"),
        factories.document(bureau, building=building, label="Devis signé", has_prices=True),
        factories.document(bureau, building=building, label="Plan du bureau", is_plan=True),
        factories.document(
            bureau, building=building, label="Heures", content_type=XLSX, name="heures.xlsx"
        ),
        factories.document(
            bureau,
            building=building,
            label="Ancienne notice",
            team_visible=True,
            removed_by=bureau,
            removed_at=timezone.now(),
        ),
        factories.document(bureau, building=elsewhere, label="Autre rue", team_visible=True),
    ]
    url = reverse("worksites:detail", args=[site.number])
    for tab in ("etapes", "photos", "plans", "documents"):
        page = field.get(url, {"onglet": tab}).content.decode()
        assert "Documents (1)" in page and "Plans (0)" in page, tab
        for document in hidden:
            assert document.label not in page, (tab, document.label)
        assert _listed(page) == (["Vidéo montrée"] if tab == "documents" else []), tab
    assert "Bureau seulement" not in page and "Modifier" not in page
    assert reverse("documents:add") not in page
    detail = reverse("documents:detail", args=[shown.pk])
    assert field.get(detail, {"chantier": site.number}).status_code == 200
    for document in hidden:
        assert field.get(reverse("documents:detail", args=[document.pk])).status_code == 404
    # Un technicien hors de l'équipe n'ouvre pas la fiche du chantier.
    assert login_client(technicien_b).get(url, {"onglet": "documents"}).status_code == 404


def test_adding_from_a_worksite_files_on_its_building_and_comes_back(office, bureau, site):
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
