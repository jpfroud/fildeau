"""Tuile et bloc « Documents récents » du tableau de bord (lot F8 ; T040, s1-13, D-282, T12).

La troisième tuile compte les documents rangés des sept derniers jours et mène à la vue
« Documents » ainsi filtrée (même nombre) ; le bloc montre les trois derniers documents rangés
avec le chantier ou la rue (N-F4 de la recette finale, à la place de l'heure d'ajout) ; les
photos des rapports ne sont pas des documents rangés ; deux lectures de plus au plus.
"""

import re
from datetime import datetime, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.documents import catalog
from apps.documents.models import Document
from apps.interventions import library, planning
from apps.interventions.attachments import add_attachment
from apps.interventions.models import AttachmentKind
from apps.worksites import files as worksite_files
from apps.worksites.models import DocumentKind
from tests import factories
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db


def _desk(page: str) -> str:
    return page[page.index('<div class="home-desk">') : page.index('<div class="home-phone">')]


def _box(page: str) -> str:
    return re.search(r'<section class="card doc-recent".*?</section>', page, re.S).group(0)


def _at(document, moment: datetime) -> None:
    Document.objects.filter(pk=document.pk).update(uploaded_at=moment)


def test_the_third_tile_counts_the_week_and_leads_to_the_same_list(office, bureau):
    now = timezone.now()
    for index in range(2):
        factories.document(bureau, label=f"Plan {index}")
    _at(factories.document(bureau, label="Ancien"), now - timedelta(days=9))
    page = _desk(office.get("/").content.decode())
    tile = re.search(r'<a class="tile docs-tile" href="([^"]+)"><span class="count">(\d+)', page)
    assert tile.group(2) == "2"
    url = tile.group(1).replace("&amp;", "&")
    assert url == f"{reverse('documents:list')}?periode=7j"
    listed = office.get(url).context["page"]
    assert listed.total == 2


def test_report_photos_are_not_filed_documents(office, bureau, technicien):
    job = factories.planned(bureau, [technicien], planning.today())
    add_attachment(
        job, test_files.image("rapport.png"), kind=AttachmentKind.PHOTO, actor=technicien
    )
    add_attachment(job, test_files.pdf("notice.pdf"), kind=AttachmentKind.DOCUMENT, actor=bureau)
    provided = library.provider().office(bureau, planning.today())
    assert provided.recent == 1
    assert [line["row"].title for line in provided.recent_box.context["lines"]] == ["notice.pdf"]


def test_the_block_shows_the_three_last_with_their_place(office, bureau):
    """Trois rangées, et deux de plus pour un écran de bureau assez haut (décision 30, look-c
    n° 11) : la quatrième est lue, marquée ``dash-more``."""
    today = timezone.localdate()
    morning = timezone.make_aware(datetime.combine(today, datetime.min.time())) + timedelta(
        hours=10, minutes=14
    )
    _at(factories.document(bureau, label="Plan des colonnes"), morning)
    _at(factories.document(bureau, label="Devis"), morning - timedelta(days=1, minutes=-378))
    _at(factories.document(bureau, label="Schéma"), morning - timedelta(days=5))
    _at(factories.document(bureau, label="Le plus ancien"), morning - timedelta(days=6))
    box = _box(office.get("/").content.decode())
    assert box.count("<li>") == 3
    assert box.count('<li class="dash-more">') == 1
    assert box.index('<li class="dash-more">') < box.index("Le plus ancien")
    assert "Plan des colonnes" in box
    assert box.count('<span class="doc-recent-place">Entreprise</span>') == 4
    # Et le moment de l'ajout (R23-3).
    added = '<span class="doc-recent-added">Ajouté </span>'
    assert added + "aujourd&#x27;hui – 10:14" in box and added + "hier – 16:32" in box
    assert f'href="{reverse("documents:list")}"' in box
    assert box.index("Plan des colonnes") < box.index("Devis") < box.index("Schéma")


def test_each_row_shows_the_icon_of_its_kind_of_file(office, bureau):
    """Comme s1-13 : un PDF (un plan compris) en document rouge marqué « PDF », une image en
    dessin bleu ; l'icône est muette (la nature est lue par le lecteur d'écran)."""
    factories.document(bureau, label="Plan des colonnes", is_plan=True)
    factories.document(
        bureau,
        name="chantier.jpg",
        content=test_files.image_bytes("JPEG"),
        content_type="image/jpeg",
        label="Photo du chantier",
    )
    box = _box(office.get("/").content.decode())
    rows = re.findall(r'<a class="doc-recent-row".*?</a>', box, re.S)
    image, pdf = rows  # la plus récente d'abord
    icon = '<span class="doc-recent-icon doc-recent-icon--{}" aria-hidden="true">'
    assert icon.format("image i-image") in image
    assert icon.format("pdf") + "PDF</span>" in pdf
    assert '<span class="visually-hidden">Plan : </span>Plan des colonnes' in pdf


def test_without_documents_the_block_says_so(office):
    box = _box(office.get("/").content.decode())
    assert "Aucun document pour l'instant." in box
    # D'où viendront les lignes (cahier de recette, partie 5.3 ; D-535).
    assert "ajoutés aux interventions, aux chantiers ou dans « Documents »" in box
    assert "<li>" not in box


def test_a_trapped_label_is_text(office, bureau):
    factories.document(bureau, label='<img src=x onerror="alert(1)">')
    box = _box(office.get("/").content.decode())
    assert "<img" not in box
    assert "&lt;img src=x" in box


def test_the_dashboard_reads_at_most_two_more_times(office, bureau, technicien):
    job = factories.planned(bureau, [technicien], planning.today())
    for index in range(4):
        factories.document(bureau, label=f"Plan {index}", intervention=job)
        add_attachment(
            job, test_files.pdf(f"notice-{index}.pdf"), kind=AttachmentKind.DOCUMENT, actor=bureau
        )
    office.get("/")  # premières lectures (session, réglages) hors de la mesure
    with library.use(), CaptureQueriesContext(connection) as without:
        office.get("/")
    with CaptureQueriesContext(connection) as with_documents:
        office.get("/")
    assert len(with_documents) - len(without) <= 2


def test_rows_open_their_file(bureau, technicien):
    job = factories.planned(bureau, [technicien], planning.today())
    filed = factories.document(bureau, label="Rangé")
    piece = add_attachment(
        job, test_files.pdf("piece.pdf"), kind=AttachmentKind.DOCUMENT, actor=bureau
    )
    rows = catalog.latest(bureau, catalog.Filters(), 3)
    urls = {row.title: row.url for row in rows}
    assert urls["Rangé"] == reverse("documents:detail", args=[filed.pk])
    assert urls["piece.pdf"] == reverse("documents:attachment", args=[piece.pk])


def test_the_block_says_the_worksite_or_the_street(office, bureau, technicien):
    """N-F4 (recette finale, décision 30) : de quel chantier ou de quelle rue vient le document,
    plus l'heure d'ajout ; « Chantier » est lu, pas écrit ; deux lectures, toujours."""
    job = factories.planned(bureau, [technicien], planning.today())
    street = job.location.building.street_line
    site = make.worksite(bureau, name="Villa des Essais")
    _at(factories.document(bureau, label="De l'entreprise"), timezone.now() - timedelta(hours=3))
    add_attachment(job, test_files.pdf("notice.pdf"), kind=AttachmentKind.DOCUMENT, actor=bureau)
    worksite_files.add_document(
        site,
        test_files.pdf("plan-execution.pdf"),
        actor=bureau,
        kind=DocumentKind.PLAN,
        label="Plan d'exécution",
        has_prices=False,
        team_visible=False,
    )
    box = _box(office.get("/").content.decode())
    assert (
        '<span class="doc-recent-place"><span class="visually-hidden">Chantier </span>'
        "Villa des Essais</span>"
    ) in box
    assert f'<span class="doc-recent-place">{street}</span>' in box
    assert '<span class="doc-recent-place">Entreprise</span>' in box


def test_latest_reads_the_place_of_each_kind(bureau, technicien):
    job = factories.planned(bureau, [technicien], planning.today())
    building = job.location.building
    site = make.worksite(bureau, name="Villa des Essais")
    factories.document(bureau, label="Sur l'immeuble", building=building)
    factories.document(bureau, label="Sur le lieu", location=job.location)
    factories.document(bureau, label="Sur l'intervention", intervention=job)
    factories.document(bureau, label="De l'entreprise")
    add_attachment(job, test_files.pdf("piece.pdf"), kind=AttachmentKind.DOCUMENT, actor=bureau)
    photo = make.photo(site, bureau, name="dalle.png")
    rows = catalog.latest(bureau, catalog.Filters(view=catalog.VIEW_ALL), 10)
    places = {row.title: (row.place, row.on_worksite) for row in rows}
    street = building.street_line
    assert street and places["Sur l'immeuble"] == (street, False)
    assert places["Sur le lieu"] == (street, False)
    assert places["Sur l'intervention"] == (street, False)
    assert places["De l'entreprise"] == ("Entreprise", False)
    assert places["piece.pdf"] == (street, False)
    # Une photo de chantier s'appelle par son étape, sinon « Photo du chantier », jamais par le nom
    # de son fichier (spec 024, R-7, D-538).
    assert photo.original_name not in places
    assert places["Photo du chantier"] == ("Villa des Essais", True)
    # La liste ne lit pas le lieu : aucune jointure de plus pour ses 25 rangées.
    listed = catalog.page(bureau, catalog.Filters(view=catalog.VIEW_ALL)).rows
    assert len(listed) == 6 and all(row.place == "" for row in listed)
