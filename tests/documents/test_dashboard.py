"""Tuile et bloc « Documents récents » du tableau de bord (lot F8 ; T040, s1-13, D-282, T12).

La troisième tuile compte les documents rangés des sept derniers jours et mène à la vue
« Documents » ainsi filtrée (même nombre) ; le bloc montre les trois derniers documents rangés
avec « Ajouté aujourd'hui – 10:14 », « hier » ou la date ; les photos des rapports ne sont pas
des documents rangés ; deux lectures de plus au plus.
"""

import re
from datetime import datetime, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.documents import boxes, catalog
from apps.documents.models import Document
from apps.interventions import library, planning
from apps.interventions.attachments import add_attachment
from apps.interventions.models import AttachmentKind
from tests import factories
from tests import files as test_files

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


def test_the_block_shows_the_three_last_with_when_they_were_added(office, bureau):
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
    assert "Le plus ancien" not in box
    assert "Plan des colonnes" in box and "Ajouté aujourd&#x27;hui – 10:14" in box
    assert "Ajouté hier – 16:32" in box
    assert f"Ajouté le {(morning - timedelta(days=5)):%d.%m.%Y}" in box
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


def test_rows_lead_to_their_place(bureau, technicien):
    job = factories.planned(bureau, [technicien], planning.today())
    filed = factories.document(bureau, label="Rangé")
    add_attachment(job, test_files.pdf("piece.pdf"), kind=AttachmentKind.DOCUMENT, actor=bureau)
    rows = catalog.latest(bureau, catalog.Filters(), 3)
    urls = {row.title: row.url for row in rows}
    assert urls["Rangé"] == reverse("documents:detail", args=[filed.pk])
    assert (
        urls["piece.pdf"] == reverse("interventions:detail", args=[job.number]) + "#pieces-jointes"
    )


def test_added_says_today_yesterday_or_the_date():
    today = timezone.localdate()
    at = timezone.make_aware(datetime.combine(today, datetime.min.time())) + timedelta(hours=9)
    assert boxes.added(at, today) == "Ajouté aujourd'hui – 09:00"
    assert boxes.added(at - timedelta(days=1), today) == "Ajouté hier – 09:00"
    assert boxes.added(at - timedelta(days=2), today) == (
        f"Ajouté le {(at - timedelta(days=2)):%d.%m.%Y}"
    )
