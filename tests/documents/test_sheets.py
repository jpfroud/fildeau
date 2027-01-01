"""Toucher un document l'ouvre, de quelque sorte qu'il soit (recette finale, R52-5, D-696).

Une rangée de « Documents » mène à la fiche du fichier lui-même : pièce jointe d'une intervention,
document ou photo d'un chantier, comme un document de la rubrique. La fiche n'en ouvre pas un de
plus que la liste ; la rangée dit la rue par laquelle on l'a trouvé ; « ‹ » ramène d'où l'on vient.
"""

import html
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.documents import catalog
from apps.documents.search import DocumentSearch
from apps.interventions.attachments import add_attachment
from apps.interventions.models import AttachmentKind
from apps.worksites import files as worksite_files
from apps.worksites import services as worksites
from apps.worksites.models import DocumentKind
from tests import factories, videos
from tests import files as test_files
from tests.subcontractors.conftest import activate_two_factor
from tests.worksites import make

pytestmark = pytest.mark.django_db
ALL = catalog.Filters(view=catalog.VIEW_ALL)
LIST = reverse("documents:list")


@pytest.fixture
def mine(bureau, technicien):
    return factories.planned(bureau, [technicien], make.today())


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


def _paper(site, bureau, name="plan.pdf", *, content=None, kind=DocumentKind.PLAN, **options):
    uploaded = test_files.pdf(name) if content is None else videos.upload(content, name)
    values = {"label": "", "has_prices": False, "team_visible": True} | options
    return worksite_files.add_document(site, uploaded, actor=bureau, kind=kind, **values)


def _piece(intervention, bureau, name="schema.pdf", kind=AttachmentKind.DOCUMENT):
    """Une pièce montrée au technicien par le bureau (D-643) ; un bon, lui, reste au bureau."""
    shown = kind != AttachmentKind.BON
    return add_attachment(intervention, test_files.pdf(name), kind=kind, actor=bureau, shown=shown)


def _row(user, source, item) -> catalog.Row:
    rows = catalog.page(user, ALL).rows
    return next(row for row in rows if (row.source, row.id) == (source, item.pk))


def _page(client, url) -> str:
    response = client.get(url)
    assert response.status_code == 200, url
    return html.unescape(response.content.decode())


def _bytes(response) -> bytes:
    assert response.status_code == 200
    return b"".join(response.streaming_content)


@pytest.fixture
def shown(bureau, mine, site):
    """Un fichier de chaque sorte montré à l'équipe : (sorte, objet, nature, nom de la fiche)."""
    return {
        "piece": (catalog.ATT, _piece(mine, bureau), "Document", "schema.pdf"),
        "photo jointe": (
            catalog.ATT,
            add_attachment(
                mine, test_files.image("fuite.png"), kind=AttachmentKind.PHOTO, actor=bureau
            ),
            "Photo",
            "fuite.png",
        ),
        "plan": (
            catalog.WSDOC,
            _paper(site, bureau, label="Plan des étages"),
            "Plan",
            "Plan des étages",
        ),
        "film": (
            catalog.WSDOC,
            _paper(site, bureau, "essai.mp4", content=videos.mp4(), kind=DocumentKind.DOCUMENT),
            "Vidéo",
            "essai.mp4",
        ),
        "photo du chantier": (
            catalog.WSPHOTO,
            make.photo(site, bureau, name="dalle.png"),
            "Photo",
            "Photo du chantier",
        ),
    }


KINDS = ("piece", "photo jointe", "plan", "film", "photo du chantier")


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("who", ["office", "field"])
def test_a_row_opens_its_own_file(request, shown, bureau, technicien, who, kind):
    client, user = request.getfixturevalue(who), {"office": bureau, "field": technicien}[who]
    source, item, nature, title = shown[kind]
    row = _row(user, source, item)
    assert reverse("documents:list") in row.url and row.url != LIST
    assert f'href="{row.url}"' in _page(client, f"{LIST}?vue=tous")
    page = _page(client, row.url)
    assert f'<h1 class="i-folder">{nature}</h1>' in page
    assert f'<h2 id="doc-title">{title}</h2>' in page
    # « Télécharger » donne ce fichier-là, sous son nom.
    link = re.search(r'href="([^"]*\?telecharger=1)">Télécharger', page)[1]
    response = client.get(link)
    with item.file.open("rb") as stored:
        assert _bytes(response) == stored.read()
    assert response["Content-Disposition"].startswith("attachment")
    if nature in ("Photo", "Vidéo"):
        assert "Aperçu" in page and f'src="{link.removesuffix("?telecharger=1")}"' in page
    else:
        assert "Ouvrir le PDF" in page


def test_ten_plans_of_the_same_name_open_the_chosen_one(office, bureau, site):
    """R52-5 : « avec dix plans du même nom, on ne sait plus lequel on avait choisi »."""
    plans = [_paper(site, bureau, label="Plan des étages") for _ in range(3)]
    for plan in plans:
        page = _page(office, _row(bureau, catalog.WSDOC, plan).url)
        assert reverse("worksites:document_file", args=[site.number, plan.pk]) in page


def test_the_row_says_the_street_that_found_it(office, bureau, technicien, mine, site):
    """R52-5 : cherché par la rue, un document de chantier ou d'intervention la montre."""
    plan, piece = _paper(site, bureau, label="Plan des étages"), _piece(mine, bureau)
    street = site.building.street_line
    assert _row(technicien, catalog.WSDOC, plan).street == street
    other = mine.location.building.street_line
    assert _row(technicien, catalog.ATT, piece).street == other
    found = office.get(LIST, {"vue": "tous", "q": street}).content.decode()
    text = html.unescape(re.sub(r'<span class="dot"> </span>', " · ", found))
    assert f"Chantier {site.number} · {site.name} · {street} · " in text
    hits = DocumentSearch().search(bureau, street).hits
    assert any(f"Chantier {site.number} · {site.name} · {street} · " in hit.detail for hit in hits)
    # Un immeuble et un lieu s'appellent déjà par leur rue : elle n'est pas écrite deux fois.
    filed = factories.document(bureau, building=site.building)
    assert _row(bureau, catalog.DOC, filed).street == ""
    # La fiche la dit aussi, dans « Rattaché à ».
    page = _page(office, _row(bureau, catalog.WSDOC, plan).url)
    target = re.search(r"<dt>Rattaché à</dt><dd>(.*?)</dd>", page)[1]
    assert street in target and f"/chantiers/{site.number}/?onglet=plans" in target


def test_the_sheet_leads_to_where_the_file_is_kept(office, field, bureau, mine, site):
    piece = reverse("documents:attachment", args=[_piece(mine, bureau).pk])
    paper = _paper(site, bureau, kind=DocumentKind.DOCUMENT)
    photo = make.photo(site, bureau)
    places = {
        (office, piece): reverse("interventions:detail", args=[mine.number]) + "#pieces-jointes",
        (field, piece): reverse("field:detail", args=[mine.number]) + "#documents",
    }
    detail = reverse("worksites:detail", args=[site.number])
    for client in (office, field):
        for name, item, tab in (
            ("documents:worksite_document", paper, "documents"),
            ("documents:worksite_photo", photo, "photos"),
        ):
            places[client, reverse(name, args=[item.pk])] = f"{detail}?onglet={tab}"
    for (client, url), place in places.items():
        target = re.search(r"<dt>Rattaché à</dt><dd>(.*?)</dd>", _page(client, url))[1]
        assert f'href="{place}"' in target, url
        assert target.startswith(f'<a href="{place}"><span>'), url  # un seul bloc (D-914)
    # Jamais la page du bureau au terrain.
    assert reverse("interventions:detail", args=[mine.number]) not in _page(field, piece)


def test_the_office_gestures_are_those_of_the_place(office, field, bureau, mine, site):
    """« Modifier » et « Retirer » : les pages du chantier, « Retirer » celle des pièces jointes ;
    rien au terrain, ni sur un chantier annulé (le bureau le réactive d'abord)."""
    piece, plan = _piece(mine, bureau), _paper(site, bureau)
    sheets = {
        reverse("documents:attachment", args=[piece.pk]): [
            reverse("attachments:remove", args=[piece.pk])
        ],
        reverse("documents:worksite_document", args=[plan.pk]): [
            reverse("worksites:document_edit", args=[site.number, plan.pk]),
            reverse("worksites:document_remove", args=[site.number, plan.pk]),
        ],
    }
    for url, gestures in sheets.items():
        office_page, field_page = _page(office, url), _page(field, url)
        for gesture in gestures:
            assert f'href="{gesture}"' in office_page and gesture not in field_page
        assert "Montré à l'équipe" in office_page and "Montré à l'équipe" not in field_page
        assert ">Modifier</a>" not in field_page and ">Retirer</a>" not in field_page
    worksites.cancel(site, actor=bureau)
    page = _page(office, reverse("documents:worksite_document", args=[plan.pk]))
    assert ">Modifier</a>" not in page and ">Retirer</a>" not in page
    assert field.get(reverse("documents:worksite_document", args=[plan.pk])).status_code == 404


def test_the_worker_opens_nothing_the_list_hides(field, office, bureau, technicien, mine, site):
    """Tests négatifs : bon de travail, prix, « Bureau seulement », retiré, chantier ou
    intervention d'un autre, numéro inconnu : 404, comme s'il n'existait pas (D-280)."""
    elsewhere = make.worksite(bureau, name="Chantier d'un autre")
    other_job = factories.planned(bureau, [], make.today())
    removed_paper, removed_photo = _paper(site, bureau), make.photo(site, bureau)
    worksite_files.remove_document(removed_paper, actor=bureau)
    worksite_files.remove_photo(removed_photo, actor=bureau)
    removed_piece = _piece(mine, bureau)
    type(removed_piece).objects.filter(pk=removed_piece.pk).update(
        removed_at=timezone.now(), removed_by=bureau
    )
    office_only = {
        "documents:attachment": [
            _piece(mine, bureau, "bon.pdf", AttachmentKind.BON),
            _piece(other_job, bureau),
        ],
        "documents:worksite_document": [
            _paper(site, bureau, has_prices=True, team_visible=False),
            _paper(site, bureau, team_visible=False),
            _paper(elsewhere, bureau),
        ],
        "documents:worksite_photo": [make.photo(elsewhere, bureau)],
    }
    for name, items in office_only.items():
        for item in items:
            url = reverse(name, args=[item.pk])
            assert field.get(url).status_code == 404, url
            assert office.get(url).status_code == 200, url
    gone = {
        "documents:attachment": removed_piece,
        "documents:worksite_document": removed_paper,
        "documents:worksite_photo": removed_photo,
    }
    for name, item in gone.items():
        for client in (field, office):
            assert client.get(reverse(name, args=[item.pk])).status_code == 404
            assert client.get(reverse(name, args=[999_999])).status_code == 404


def test_the_right_is_lost_at_the_next_request(field, bureau, technicien, site):
    plan = _paper(site, bureau)
    url = reverse("documents:worksite_document", args=[plan.pk])
    assert field.get(url).status_code == 200
    site.team.remove(technicien)
    assert field.get(url).status_code == 404


def test_a_subcontractor_opens_none_of_them(login_client, bureau, technicien, shown, site):
    """Lot F11, R10 : il ouvre les fichiers de son chantier sur son chantier ; rien par
    « Documents », même un plan montré à l'équipe dont il fait partie."""
    outsider = factories.subcontractor(factories.company(bureau))
    activate_two_factor(outsider)
    make.step(site, bureau, team=[outsider])
    client = login_client(outsider)
    plan = shown["plan"][1]
    on_site = reverse("worksites:document_file", args=[site.number, plan.pk])
    assert client.get(on_site).status_code == 200
    for source, item, *_ in shown.values():
        # Refusé avant la page (``subcontractors.scope``), et la liste ne lui donnerait rien.
        assert client.get(_row(bureau, source, item).url).status_code == 403
        assert catalog.one(outsider, source, item.pk) is None


def test_the_team_reads_no_office_word(field, bureau, site, mine):
    plan = _paper(site, bureau, label="Plan des étages")
    for url in (
        reverse("documents:worksite_document", args=[plan.pk]),
        reverse("documents:attachment", args=[_piece(mine, bureau).pk]),
    ):
        page = _page(field, url).lower()
        for word in ("prix", "bureau seulement", "factur", str(site.requester).lower()):
            assert word not in page, (url, word)


def _back(page: str) -> str:
    return re.search(r'<a class="back" href="([^"]+)"', page)[1]


def test_back_returns_to_the_list_with_its_filters(office, field, bureau, site):
    """« ‹ » rend la liste telle qu'on l'a laissée : vue, filtres, recherche et page."""
    plan = _paper(site, bureau)
    url = reverse("documents:worksite_document", args=[plan.pk])
    for client in (office, field):
        assert _back(_page(client, url)) == LIST
        _page(client, f"{LIST}?vue=tous&nature=plan&page=1")
        assert _back(_page(client, url)) == f"{LIST}?vue=tous&nature=plan&page=1"
    office.get(reverse("search"), {"q": "plan"})
    assert _back(_page(office, url)) == f"{reverse('search')}?q=plan"


def test_back_returns_to_the_sheet_that_showed_the_document(
    office, field, bureau, technicien, mine, site
):
    """Ouvert depuis une intervention ou un chantier, un document y ramène ; un numéro qu'on ne
    peut pas ouvrir est ignoré."""
    filed = factories.document(
        bureau, building=mine.location.building, team_visible=True, label="Coupe"
    )
    job = {
        office: reverse("interventions:detail", args=[mine.number]),
        field: reverse("field:detail", args=[mine.number]),
    }
    for client, back in job.items():
        link = re.search(
            rf'href="({reverse("documents:detail", args=[filed.pk])}[^"]*)"', _page(client, back)
        )[1]
        assert _back(_page(client, link)) == back
    building_doc = factories.document(bureau, building=site.building, team_visible=True)
    detail = reverse("worksites:detail", args=[site.number]) + "?onglet=documents"
    for client in (office, field):
        found = re.search(
            rf'href="({reverse("documents:detail", args=[building_doc.pk])}[^"]*)"',
            _page(client, detail),
        )
        assert _back(_page(client, found[1])) == detail
    other_job = factories.planned(bureau, [], make.today())
    elsewhere = make.worksite(bureau, name="Chantier d'un autre")
    url = reverse("documents:detail", args=[building_doc.pk])
    for query in (
        f"intervention={other_job.number}",
        f"chantier={elsewhere.number}",
        "chantier=//exemple.test",
        "intervention=2026-99999",
    ):
        page = _page(field, f"{url}?{query}")
        assert other_job.number not in _back(page) and elsewhere.number not in _back(page)
        assert "exemple.test" not in page


def test_none_of_them_opens_without_an_account(client, shown, bureau):
    for source, item, *_ in shown.values():
        response = client.get(_row(bureau, source, item).url)
        assert response.status_code == 302 and "connexion" in response["Location"]


def test_only_reading_is_allowed(office, bureau, site):
    url = reverse("documents:worksite_document", args=[_paper(site, bureau).pk])
    assert office.post(url).status_code == 405
