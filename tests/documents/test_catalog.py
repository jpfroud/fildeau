"""Liste réunie de la rubrique (lot F8 ; research.md R2, R3, data-model.md « Rangée », D-281).

Une rangée par fichier, sans copie : documents de la rubrique, pièces jointes de la V1, plans
et documents des chantiers, photos des chantiers ; deux vues, des filtres, un tri stable, des
pages de 25 et le nombre total ; chaque personne n'y trouve que ce qu'elle peut ouvrir.
"""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.documents import catalog
from apps.documents.models import Document
from apps.interventions.attachments import add_attachment
from apps.interventions.models import Attachment, AttachmentKind
from apps.worksites import files as worksite_files
from apps.worksites.models import Document as WorksiteDocument
from apps.worksites.models import DocumentKind, Photo
from tests import factories
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db
ALL = catalog.Filters(view=catalog.VIEW_ALL)
FILED = catalog.Filters()


def _keys(user, filters=ALL, **options) -> list[tuple[str, int]]:
    return [(row.source, row.id) for row in catalog.page(user, filters, **options).rows]


def _key(item) -> tuple[str, int]:
    sources = {
        Document: catalog.DOC,
        Attachment: catalog.ATT,
        WorksiteDocument: catalog.WSDOC,
        Photo: catalog.WSPHOTO,
    }
    return sources[type(item)], item.pk


@pytest.fixture
def mine(bureau, technicien):
    return factories.planned(bureau, [technicien], make.today())


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


@pytest.fixture
def kinds(bureau, mine, site):
    """Un fichier de chaque sorte, tous montrés à l'équipe sauf le bon (réservé au bureau)."""
    location = mine.location
    return {
        "doc": factories.document(
            bureau,
            name="plan-sous-sol.pdf",
            label="Plan du sous-sol",
            is_plan=True,
            building=location.building,
            team_visible=True,
        ),
        # Montré au technicien par le bureau (D-643).
        "att": add_attachment(
            mine,
            test_files.pdf("schema-colonne.pdf"),
            kind=AttachmentKind.DOCUMENT,
            actor=bureau,
            shown=True,
        ),
        "bon": add_attachment(
            mine, test_files.pdf("bon-signe.pdf"), kind=AttachmentKind.BON, actor=bureau
        ),
        "att_photo": add_attachment(
            mine, test_files.image("fuite.png"), kind=AttachmentKind.PHOTO, actor=bureau
        ),
        "wsdoc": worksite_files.add_document(
            site,
            test_files.pdf("plan-execution.pdf"),
            actor=bureau,
            kind=DocumentKind.PLAN,
            label="Plan d'exécution",
            has_prices=False,
            team_visible=True,
        ),
        "wsphoto": make.photo(site, bureau, name="dalle.png"),
    }


def test_one_row_per_kind_with_its_fields(bureau, mine, site, kinds):
    rows = {(row.source, row.id): row for row in catalog.page(bureau, ALL).rows}
    assert set(rows) == {_key(item) for item in kinds.values()}

    doc = rows[_key(kinds["doc"])]
    assert (doc.title, doc.nature, doc.icon) == ("Plan du sous-sol", "plan", "i-plan")
    assert doc.target_label == f"Immeuble : {mine.location.building}"
    assert doc.url == reverse("documents:detail", args=[kinds["doc"].pk])
    assert doc.author == bureau.display_name
    assert doc.visibility == ("Montré à l'équipe", "ok")

    att = rows[_key(kinds["att"])]
    assert (att.title, att.nature) == ("schema-colonne.pdf", "document")
    assert (att.target_label, att.street) == (
        f"Intervention {mine.number}",
        mine.location.building.street_line,
    )
    assert att.url == reverse("documents:attachment", args=[kinds["att"].pk])
    bon = rows[_key(kinds["bon"])]
    assert (bon.nature, bon.nature_label, bon.visibility[0]) == (
        "bon",
        "Bon de travail",
        "Bureau seulement",
    )
    assert rows[_key(kinds["att_photo"])].nature == "photo"

    wsdoc = rows[_key(kinds["wsdoc"])]
    assert (wsdoc.title, wsdoc.nature) == ("Plan d'exécution", "plan")
    assert (wsdoc.target_label, wsdoc.street) == (
        f"Chantier {site.number} · {site.name}",
        site.building.street_line,
    )
    # Toucher un document l'ouvre (R52-5, D-696), lui et pas un onglet du chantier.
    assert wsdoc.url == reverse("documents:worksite_document", args=[kinds["wsdoc"].pk])
    wsphoto = rows[_key(kinds["wsphoto"])]
    # Relecture iOS du groupe 2, R-7 (D-538) : un titre clair, l'étape ou le chantier, jamais
    # le nom du fichier ; sa vignette ; la recherche trouve encore la photo par son nom.
    assert (wsphoto.title, wsphoto.nature) == ("Photo du chantier", "photo")
    assert wsphoto.thumb_url == reverse(
        "worksites:photo_thumb", args=[site.number, kinds["wsphoto"].pk]
    )
    assert rows[_key(kinds["att_photo"])].thumb_url == reverse(
        "attachments:thumb", args=[kinds["att_photo"].pk]
    )
    assert rows[_key(kinds["att"])].thumb_url == ""
    assert wsphoto.url == reverse("documents:worksite_photo", args=[kinds["wsphoto"].pk])


def test_the_documents_view_keeps_only_filed_documents(bureau, kinds):
    """D-281 : les bons et les photos ne sont pas des documents rangés."""
    expected = [kinds[name] for name in ("doc", "att", "wsdoc")]
    assert set(_keys(bureau, FILED)) == {_key(item) for item in expected}
    assert catalog.count(bureau, FILED) == 3
    assert catalog.count(bureau, ALL) == 6


@pytest.mark.parametrize(
    ("nature", "names"),
    [
        ("document", {"att"}),
        ("plan", {"doc", "wsdoc"}),
        ("photo", {"att_photo", "wsphoto"}),
        ("video", set()),
        ("bon", {"bon"}),
    ],
)
def test_the_nature_filter(bureau, kinds, nature, names):
    filters = catalog.Filters(view=catalog.VIEW_ALL, nature=nature)
    assert set(_keys(bureau, filters)) == {_key(kinds[name]) for name in names}


def test_rubric_natures_follow_the_file(bureau):
    video = factories.document(bureau, name="essai.mp4", content_type="video/mp4")
    image = factories.document(bureau, name="photo.png", content_type="image/png")
    plan = factories.document(bureau, name="plan.png", content_type="image/png", is_plan=True)
    pdf = factories.document(bureau)
    natures = {row.id: row.nature for row in catalog.page(bureau, ALL).rows}
    assert natures == {video.pk: "video", image.pk: "photo", plan.pk: "plan", pdf.pk: "document"}


@pytest.mark.parametrize(
    ("target", "names"),
    [
        ("entreprise", {"company"}),
        ("immeubles", {"doc", "location"}),
        ("chantiers", {"wsdoc", "wsphoto"}),
        ("interventions", {"att", "bon", "att_photo", "on_intervention"}),
    ],
)
def test_the_target_filter(bureau, mine, kinds, target, names):
    kinds["company"] = factories.document(bureau)
    kinds["location"] = factories.document(bureau, location=mine.location)
    kinds["on_intervention"] = factories.document(bureau, intervention=mine)
    filters = catalog.Filters(view=catalog.VIEW_ALL, target=target)
    assert set(_keys(bureau, filters)) == {_key(kinds[name]) for name in names}


def test_the_period_filter(bureau, kinds):
    long_ago = timezone.now() - timedelta(days=40)
    weeks_ago = timezone.now() - timedelta(days=10)
    Document.objects.filter(pk=kinds["doc"].pk).update(uploaded_at=long_ago)
    Attachment.objects.filter(pk=kinds["att"].pk).update(uploaded_at=weeks_ago)
    Photo.objects.filter(pk=kinds["wsphoto"].pk).update(uploaded_at=long_ago)
    week = set(_keys(bureau, catalog.Filters(view=catalog.VIEW_ALL, period="7j")))
    month = set(_keys(bureau, catalog.Filters(view=catalog.VIEW_ALL, period="30j")))
    assert week == {_key(kinds[name]) for name in ("bon", "att_photo", "wsdoc")}
    assert month == week | {_key(kinds["att"])}


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("plan", {"doc", "wsdoc"}),  # début du libellé
        ("EXECUTION", {"wsdoc"}),  # sans accents ni majuscules
        ("sous plan", {"doc"}),  # chaque mot, dans le désordre
        ("colonne", {"att"}),  # un mot du nom du fichier
        ("olonne", set()),  # le début d'un mot seulement
        ("dalle", {"wsphoto"}),
        ("(.*", set()),  # jamais un motif
    ],
)
def test_the_text_filter(bureau, kinds, text, names):
    filters = catalog.Filters.from_query({"vue": "tous", "q": text})
    assert set(_keys(bureau, filters)) == {_key(kinds[name]) for name in names}


def test_unknown_filter_values_are_ignored():
    filters = catalog.Filters.from_query(
        {"vue": "autre", "nature": "gif", "rattachement": "x", "periode": "1an", "q": "a" * 300}
    )
    assert (filters.view, filters.nature, filters.target, filters.period) == (
        catalog.VIEW_DOCUMENTS,
        "",
        "",
        "",
    )
    assert len(filters.text) == 100
    # Les bons ne sont pas des documents rangés : leur filtre n'existe que dans « Tous ».
    assert catalog.Filters.from_query({"nature": "bon"}).nature == ""
    assert catalog.Filters.from_query({"vue": "tous", "nature": "bon"}).nature == "bon"


def test_the_chosen_lists_are_counted_without_the_search_or_the_view():
    # « Filtrer (n) » au téléphone (passage final du lot L2) : les trois listes seulement.
    assert catalog.Filters().active == 0
    assert catalog.Filters.from_query({"vue": "tous", "q": "plan"}).active == 0
    chosen = {"nature": "plan", "rattachement": "chantiers", "periode": "7j", "q": "plan"}
    assert catalog.Filters.from_query(chosen).active == 3
    assert catalog.Filters.from_query({"nature": "gif", "periode": "7j"}).active == 1


def test_filters_write_their_address():
    filters = catalog.Filters.from_query({"vue": "tous", "nature": "plan", "q": "sous sol"})
    assert filters.query() == "?vue=tous&nature=plan&q=sous+sol"
    assert filters.query(page=2) == "?vue=tous&nature=plan&q=sous+sol&page=2"
    assert catalog.Filters().query() == "?"


def test_sorted_by_date_then_kind_then_id(bureau, kinds):
    same = timezone.now() - timedelta(hours=1)
    second = factories.document(bureau)
    Document.objects.update(uploaded_at=same)
    Attachment.objects.update(uploaded_at=same)
    WorksiteDocument.objects.update(uploaded_at=same)
    Photo.objects.update(uploaded_at=same)
    newest = factories.document(bureau)
    keys = _keys(bureau)
    assert keys[0] == _key(newest)
    attachments = sorted(
        (kinds[name] for name in ("att", "bon", "att_photo")), key=lambda item: -item.pk
    )
    assert keys[1:] == [
        _key(kinds["wsphoto"]),
        _key(kinds["wsdoc"]),
        _key(second),
        _key(kinds["doc"]),
        *(_key(item) for item in attachments),
    ]


def test_pages_of_25_and_the_total_is_the_sum(bureau, kinds):
    for index in range(24):
        factories.document(bureau, name=f"note-{index:02d}.pdf")
    first = catalog.page(bureau, ALL, 1)
    second = catalog.page(bureau, ALL, 2)
    assert (first.total, first.pages, len(first.rows), len(second.rows)) == (30, 2, 25, 5)
    assert not first.has_previous and first.has_next
    assert second.has_previous and not second.has_next
    assert {row.id for row in first.rows}.isdisjoint(
        {row.id for row in second.rows if row.source == catalog.DOC}
    )
    # Une page au-delà de la dernière montre la dernière.
    assert catalog.page(bureau, ALL, 99).number == 2
    assert catalog.page(bureau, catalog.Filters(view="tous", nature="video")).rows == []


def test_reads_per_page_do_not_grow_with_the_rows(bureau, mine, site, kinds):
    """T12 : les objets liés sont lus une fois par sorte présente, pas une fois par rangée."""

    def reads() -> int:
        with CaptureQueriesContext(connection) as queries:
            catalog.page(bureau, ALL)
        return len(queries)

    factories.document(bureau, location=mine.location, name="lieu.pdf")  # chaque sorte liée
    before = reads()
    for index in range(4):
        factories.document(bureau, intervention=mine, name=f"a-{index}.pdf")
        factories.document(bureau, location=mine.location, name=f"b-{index}.pdf")
        add_attachment(mine, test_files.pdf(f"c-{index}.pdf"), kind="document", actor=bureau)
        make.photo(site, bureau, name=f"d-{index}.png")
    assert reads() == before


def test_the_worker_sees_per_kind_only_what_is_shown_to_him(bureau, technicien, mine, kinds):
    other_site = make.worksite(bureau, name="Autre chantier")
    hidden = [
        factories.document(bureau, intervention=mine),
        factories.document(bureau, intervention=mine, has_prices=True),
        factories.document(bureau, team_visible=True, removed_at=timezone.now(), removed_by=bureau),
        worksite_files.add_document(
            make.worksite(bureau, team=[technicien], name="Chantier aux prix"),
            test_files.pdf("devis.pdf"),
            actor=bureau,
            kind=DocumentKind.DOCUMENT,
            label="",
            has_prices=True,
            team_visible=False,
        ),
        make.photo(other_site, bureau),
    ]
    seen = set(_keys(technicien))
    expected = {_key(kinds[name]) for name in ("doc", "att", "att_photo", "wsdoc", "wsphoto")}
    assert seen == expected
    assert seen.isdisjoint({_key(item) for item in hidden})
    assert _key(kinds["bon"]) not in seen
    assert catalog.count(technicien, ALL) == len(expected)
    # La fiche n'ouvre que ce que montre la liste (``catalog.one``), pour chaque sorte.
    for item in kinds.values():
        assert (catalog.one(technicien, *_key(item)) is not None) == (_key(item) in seen)
    assert not any(catalog.one(technicien, *_key(item)) for item in hidden)


def test_a_worker_with_nothing_shown_sees_an_empty_list(technicien_b, kinds):
    page = catalog.page(technicien_b, ALL)
    assert (page.rows, page.total, page.pages) == ([], 0, 1)


def test_the_office_and_the_direction_see_every_living_file(bureau, direction, kinds):
    assert set(_keys(direction)) == set(_keys(bureau)) == {_key(i) for i in kinds.values()}
