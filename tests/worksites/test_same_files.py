"""Un chantier accepte les mêmes fichiers que « Documents » (recette du 22.12.2026, R52-1, D-694).

La vidéo filmée sur le chantier et le devis Excel étaient refusés par la fiche du chantier, et la
rubrique « Documents » renvoyait à cette fiche. Mêmes types, mêmes tailles, mêmes refus des deux
côtés ; un tableur reste au bureau. L'équipe, elle, envoie toujours un PDF ou une image (D-488).
"""

from pathlib import PurePosixPath

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.core import office_files
from apps.core.spreadsheet import CSV, XLSX
from apps.core.video import MP4
from apps.worksites import files
from apps.worksites.models import Document, DocumentKind
from tests import files as test_files
from tests import videos
from tests.documents import spreadsheets as sheets
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


def _video(name="visite.mp4"):
    return videos.upload(videos.mp4(), name)


def _add(site, actor, *uploads, kind=DocumentKind.DOCUMENT, visible=False):
    return files.add_documents(
        site,
        list(uploads),
        actor=actor,
        kind=kind,
        label="",
        has_prices=False,
        team_visible=visible,
    )


def _url(name, site, *args):
    return reverse(f"worksites:{name}", args=[site.number, *args])


def test_the_office_adds_a_video_and_spreadsheets(office, site, media):
    uploads = [_video(), sheets.upload(sheets.workbook(), "devis.xlsx"), sheets.csv()]
    response = office.post(_url("document_add", site), {"uploads": uploads, "visibility": "bureau"})
    assert response.status_code == 302, response.context["form"].errors
    found = Document.objects.order_by("original_name")
    assert [(item.original_name, item.content_type) for item in found] == [
        ("articles.csv", CSV),
        ("devis.xlsx", XLSX),
        ("visite.mp4", MP4),
    ]
    # Rangés sous l'extension de leur type, jamais sous le nom envoyé.
    stored = sorted(PurePosixPath(name).suffix for name in test_files.stored_files(media))
    assert stored == [".csv", ".mp4", ".xlsx"]


def test_both_pages_say_the_same_limits_and_offer_the_same_files(office, site):
    on_site = office.get(_url("document_add", site)).content.decode()
    in_rubric = office.get(reverse("documents:add")).content.decode()
    for page in (on_site, in_rubric):
        assert office_files.HINT in page
        assert f'accept="{office_files.ACCEPT}"' in page


@pytest.mark.parametrize(
    ("upload", "data", "field", "message"),
    [
        (_video, {"is_plan": "on"}, "is_plan", office_files.VIDEO_NOT_PLAN),
        (sheets.csv, {"is_plan": "on"}, "is_plan", office_files.SPREADSHEET_NOT_PLAN),
        (
            sheets.csv,
            {"visibility": "equipe"},
            "visibility",
            office_files.SPREADSHEET_OFFICE_ONLY,
        ),
        (
            lambda: test_files.pdf("notes.txt", b"du texte"),
            {},
            "uploads",
            office_files.UNKNOWN.format(name="notes.txt"),
        ),
        (
            lambda: test_files.pdf("lettre.docx", b"PK\x03\x04 autre chose"),
            {},
            "uploads",
            "enregistrez-le en PDF, puis envoyez le PDF.",  # R52-3
        ),
    ],
    ids=["video-plan", "tableur-plan", "tableur-equipe", "autre", "lettre"],
)
def test_the_same_refusals_near_their_field(office, site, media, upload, data, field, message):
    response = office.post(
        _url("document_add", site), {"uploads": [upload()], "visibility": "bureau", **data}
    )
    assert response.status_code == 200
    assert message in " ".join(response.context["form"].errors[field])
    assert not Document.objects.exists() and test_files.stored_files(media) == []


def test_after_a_refusal_the_files_are_to_be_chosen_again(office, site, media):
    """R52-3 : le navigateur ne garde pas les fichiers, même quand c'est un autre champ qui est
    refusé ; la page le dit, et seulement alors."""
    again = "Choisissez à nouveau vos fichiers"
    prices = {"prix": "on", "visibilite": "equipe", "rattachement": "entreprise"}
    pages = (
        (_url("document_add", site), "uploads", {"has_prices": "on", "visibility": "equipe"}),
        (reverse("documents:add"), "fichiers", prices),
    )
    for url, field, refused in pages:
        assert again not in office.get(url).content.decode()
        said = office.post(url, {field: [test_files.pdf("bon.pdf")], **refused})
        assert said.status_code == 200 and said.context["form"].errors
        assert again in said.content.decode()
        assert again not in office.post(url, refused).content.decode()  # aucun fichier choisi
    assert not Document.objects.exists() and test_files.stored_files(media) == []


def test_every_refused_file_is_named_at_once(office, site, media):
    wrong = [test_files.pdf("a.pdf", b"faux"), test_files.pdf("b.pdf", b"faux"), _video()]
    response = office.post(_url("document_add", site), {"uploads": wrong, "visibility": "bureau"})
    text = " ".join(response.context["form"].errors["uploads"])
    assert "« a.pdf »" in text and "« b.pdf »" in text
    assert not Document.objects.exists() and test_files.stored_files(media) == []


def test_two_hundred_megabytes_at_most(bureau, site, media):
    uploads = [_video(f"{rank}.mp4") for rank in range(5)]
    for uploaded in uploads:
        uploaded.size = 45 * 1024 * 1024
    with pytest.raises(ValidationError, match="200 Mo au plus par envoi"):
        _add(site, bureau, *uploads)
    assert not Document.objects.exists() and test_files.stored_files(media) == []


def test_the_team_plays_the_video_by_parts(field, site, bureau, media):
    """L'iPhone ne lit une vidéo que servie par plages (réponse 206)."""
    (video,) = _add(site, bureau, _video(), visible=True)
    url = _url("document_file", site, video.pk)
    whole = field.get(url)
    assert whole.status_code == 200 and whole["Accept-Ranges"] == "bytes"
    assert whole["Content-Type"] == MP4 and whole["Cache-Control"].startswith("no-store")
    part = field.get(url, headers={"Range": "bytes=0-3"})
    assert part.status_code == 206 and len(b"".join(part.streaming_content)) == 4
    assert field.head(url).status_code == 200


def test_a_spreadsheet_is_downloaded_and_never_shown_to_the_team(
    office, field, site, bureau, media
):
    (sheet,) = _add(site, bureau, sheets.csv())
    url = _url("document_file", site, sheet.pk)
    assert office.get(url)["Content-Disposition"].startswith("attachment")
    assert field.get(url).status_code == 404
    with pytest.raises(ValidationError, match="reste au bureau"):
        files.update_document(sheet, actor=bureau, team_visible=True)
    with pytest.raises(ValidationError, match="jamais un plan"):
        files.update_document(sheet, actor=bureau, kind=DocumentKind.PLAN)
    with pytest.raises(IntegrityError), transaction.atomic():
        Document.objects.filter(pk=sheet.pk).update(team_visible=True)
    with pytest.raises(IntegrityError), transaction.atomic():
        Document.objects.filter(pk=sheet.pk).update(kind=DocumentKind.PLAN)


def test_a_correction_offers_only_what_the_file_can_be(office, site, bureau, media):
    """« Modifier » : une vidéo ou un tableur n'a pas la case « C'est un plan » ; un tableur n'a
    que « Bureau seulement », comme dans la rubrique."""
    video, sheet = _add(site, bureau, _video(), sheets.csv())
    page = office.get(_url("document_edit", site, video.pk)).content.decode()
    assert 'name="is_plan"' not in page and 'value="equipe"' in page
    page = office.get(_url("document_edit", site, sheet.pk)).content.decode()
    assert 'name="is_plan"' not in page and 'value="equipe"' not in page
    response = office.post(
        _url("document_edit", site, sheet.pk), {"label": "Prix d'achat", "visibility": "bureau"}
    )
    assert response.status_code == 302
    sheet.refresh_from_db()
    assert sheet.title == "Prix d'achat" and sheet.kind == DocumentKind.DOCUMENT


def test_each_kind_of_file_has_its_own_icon(office, site, bureau, media):
    """Un dessin et une couleur par sorte, partout (D-615) : la vidéo a les siens."""
    _add(site, bureau, _video(), sheets.csv())
    tab = office.get(_url("detail", site), {"onglet": "documents"}).content.decode()
    rubric = office.get(reverse("documents:list")).content.decode()
    icon = '<span class="doc-tile doc-tile--video i-video" aria-hidden="true"></span>'
    assert icon in tab and icon in rubric
    only = office.get(reverse("documents:list"), {"nature": "video"}).content.decode()
    assert "visite.mp4" in only and "articles.csv" not in only


def test_the_team_still_sends_a_pdf_or_an_image(field, site, bureau, technicien, media):
    step = make.step(site, bureau, team=[technicien])
    url = _url("document_send", site)
    assert "PDF ou image, 20 Mo au plus." in field.get(url).content.decode()
    for upload in (_video(), sheets.csv()):
        response = field.post(url, {"step": step.pk, "file": upload, "token": _token(field, url)})
        assert response.status_code == 200 and "file" in response.context["form"].errors
    assert not Document.objects.exists() and test_files.stored_files(media) == []


def _token(client, url) -> str:
    return client.get(url).context["form"]["token"].value()
