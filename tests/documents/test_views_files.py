"""Fiche et fichier d'un document (lot F8 ; contracts/routes.md `documents:detail` et
`documents:file`, US4, FR-013, D-280, TM-060, TM-061).

Tests négatifs d'abord : un document « Bureau seulement », « Contient des prix », retiré ou
hors des rattachements du technicien lui répond 404 par chaque chemin (fiche, fichier,
téléchargement, HEAD, chaque plage) ; le droit se perd dès la requête suivante ; les en-têtes
du fichier ; un libellé ou un nom piégé reste du texte.
"""

import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.documents import services as document_services
from apps.interventions import services
from apps.interventions.planning import Appointment
from tests import factories
from tests.worksites import make

from . import videos

pytestmark = pytest.mark.django_db
CONTENT = b"%PDF-1.4\n% document fictif\n" + b"0123456789" * 10 + b"\n%%EOF\n"


@pytest.fixture
def mine(bureau, technicien):
    return factories.planned(bureau, [technicien], make.today())


def _paths(document) -> list[tuple[str, str, dict]]:
    """Chaque chemin vers un document : (méthode, adresse, en-têtes)."""
    detail = reverse("documents:detail", args=[document.pk])
    served = reverse("documents:file", args=[document.pk])
    return [
        ("get", detail, {}),
        ("get", served, {}),
        ("get", f"{served}?telecharger=1", {}),
        ("head", served, {}),
        ("get", served, {"HTTP_RANGE": "bytes=0-1"}),
        ("get", served, {"HTTP_RANGE": "bytes=10-"}),
        ("get", served, {"HTTP_RANGE": "bytes=-5"}),
        ("get", served, {"HTTP_RANGE": "bytes=9999-"}),
    ]


def _statuses(client, document) -> set[int]:
    return {
        getattr(client, method)(url, **headers).status_code
        for method, url, headers in _paths(document)
    }


@pytest.mark.parametrize(
    "hidden",
    ["office_only", "prices", "removed", "elsewhere", "other_worker"],
)
def test_the_worker_gets_404_by_every_path(field, bureau, technicien_b, mine, hidden):
    elsewhere = factories.planned(bureau, [technicien_b], make.today())
    documents = {
        "office_only": {"intervention": mine},
        "prices": {"intervention": mine, "has_prices": True},
        "removed": {
            "intervention": mine,
            "team_visible": True,
            "removed_at": timezone.now(),
            "removed_by": bureau,
        },
        "elsewhere": {"location": elsewhere.location, "team_visible": True},
        "other_worker": {"intervention": elsewhere, "team_visible": True},
    }
    document = factories.document(bureau, content=CONTENT, **documents[hidden])
    assert _statuses(field, document) == {404}


def test_the_shown_document_opens_by_every_path(field, bureau, mine):
    document = factories.document(bureau, content=CONTENT, intervention=mine, team_visible=True)
    statuses = _statuses(field, document)
    assert statuses == {200, 206, 416}


def test_the_right_is_lost_at_the_next_request(field, bureau, technicien_b, mine):
    document = factories.document(bureau, content=CONTENT, intervention=mine, team_visible=True)
    building_doc = factories.document(
        bureau, content=CONTENT, building=mine.location.building, team_visible=True
    )
    assert field.get(reverse("documents:file", args=[document.pk])).status_code == 200
    document_services.update(
        building_doc,
        actor=bureau,
        target=mine.location.building,
        team_visible=False,
    )
    assert field.get(reverse("documents:detail", args=[building_doc.pk])).status_code == 404
    services.plan_intervention(
        mine,
        appointment=Appointment.of(mine),
        workers=[technicien_b],
        version=mine.version,
        actor=bureau,
    )
    assert field.get(reverse("documents:file", args=[document.pk])).status_code == 404
    assert field.get(reverse("documents:detail", args=[document.pk])).status_code == 404


def test_the_office_opens_every_living_document_but_not_a_removed_one(office, bureau):
    prices = factories.document(bureau, content=CONTENT, has_prices=True)
    removed = factories.document(bureau, removed_at=timezone.now(), removed_by=bureau)
    assert office.get(reverse("documents:detail", args=[prices.pk])).status_code == 200
    assert office.get(reverse("documents:file", args=[prices.pk])).status_code == 200
    assert _statuses(office, removed) == {404}
    assert office.get(reverse("documents:detail", args=[999_999])).status_code == 404


def test_the_file_headers(office, bureau):
    document = factories.document(bureau, content=CONTENT, name="plan étage 2.pdf")
    url = reverse("documents:file", args=[document.pk])
    response = office.get(url)
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == CONTENT
    assert response["Content-Type"] == "application/pdf"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Cache-Control"] == "no-store, no-transform"
    assert response["Accept-Ranges"] == "bytes"
    assert response["Content-Length"] == str(len(CONTENT))
    assert response["Content-Disposition"].startswith("inline")
    download = office.get(f"{url}?telecharger=1")
    assert download["Content-Disposition"].startswith("attachment")
    part = office.get(url, HTTP_RANGE="bytes=0-1")
    assert (part.status_code, part["Content-Range"]) == (206, f"bytes 0-1/{len(CONTENT)}")
    assert b"".join(part.streaming_content) == CONTENT[:2]
    outside = office.get(url, HTTP_RANGE=f"bytes={len(CONTENT)}-")
    assert (outside.status_code, outside["Content-Range"]) == (416, f"bytes */{len(CONTENT)}")


def test_a_trapped_name_is_sanitized_in_the_download(office, bureau):
    document = factories.document(bureau, content=CONTENT, name='a"b\r\nX-Piege: 1.pdf')
    response = office.get(reverse("documents:file", args=[document.pk]), {"telecharger": "1"})
    disposition = response["Content-Disposition"]
    assert "\r" not in disposition and "\n" not in disposition
    assert "X-Piege" not in response.headers


def test_a_trapped_label_stays_text_on_the_page(office, bureau):
    document = factories.document(
        bureau, label="<img src=x onerror=alert(1)>", name="<svg onload=x>.pdf"
    )
    page = office.get(reverse("documents:detail", args=[document.pk])).content.decode()
    assert "<img src=x" not in page and "<svg onload" not in page
    assert "&lt;img src=x onerror=alert(1)&gt;" in page


def test_the_page_is_titled_by_the_nature_and_the_card_by_the_name(office, bureau):
    """Comme la fiche s1-08 (« Dépannage » en titre, le sujet dans la grande carte)."""
    document = factories.document(
        bureau, name="essai.mp4", content=videos.mp4(), content_type="video/mp4"
    )
    page = office.get(reverse("documents:detail", args=[document.pk])).content.decode()
    assert '<h1 class="i-folder">Vidéo</h1>' in page
    assert '<h2 id="doc-title">essai.mp4</h2>' in page
    assert "<title>essai.mp4" in page


def test_the_office_page_shows_its_gestures_and_the_worker_page_does_not(
    office, field, bureau, mine
):
    document = factories.document(bureau, intervention=mine, team_visible=True)
    url = reverse("documents:detail", args=[document.pk])
    office_page = office.get(url).content.decode()
    field_page = field.get(url).content.decode()
    for gesture in ("documents:edit", "documents:remove"):
        link = reverse(gesture, args=[document.pk])
        assert link in office_page and link not in field_page
    assert "Montré à l&#x27;équipe" in office_page and "Montré à l&#x27;équipe" not in field_page
    assert reverse("interventions:detail", args=[mine.number]) in office_page
    assert reverse("field:detail", args=[mine.number]) in field_page
    assert reverse("interventions:detail", args=[mine.number]) not in field_page


def test_the_sheet_has_its_gestures_on_top_and_its_facts_in_one_card(office, bureau):
    """C-G13, point 1 de f4 dans « décidé contre fait » : les gestes (ouvrir, télécharger,
    modifier, retirer) dans la grande carte du haut ; rattachement, ajout et fichier dans une
    seule carte à trois colonnes ; « Aperçu » seulement pour une image ou une vidéo."""
    pdf = factories.document(bureau)
    sheet = office.get(reverse("documents:detail", args=[pdf.pk])).content.decode()
    facts = sheet.index('<dl class="ws-facts">')
    for gesture in ("Ouvrir le PDF", ">Télécharger</a>", ">Modifier</a>", ">Retirer</a>"):
        assert sheet.index(gesture) < facts, gesture
    labels = re.findall(r"<dt>([^<]+)</dt>", sheet[facts:])
    assert labels == ["Rattaché à", "Ajouté", "Fichier"]
    assert "info-card" not in sheet and "Aperçu" not in sheet
    image = factories.document(bureau, name="photo.png", content_type="image/png")
    assert "Aperçu" in office.get(reverse("documents:detail", args=[image.pk])).content.decode()


def test_the_preview_follows_the_nature(office, bureau):
    clip = factories.document(
        bureau, name="essai.mp4", content=videos.mp4(), content_type="video/mp4"
    )
    image = factories.document(bureau, name="photo.png", content_type="image/png")
    pdf = factories.document(bureau)

    def page(document) -> str:
        return office.get(reverse("documents:detail", args=[document.pk])).content.decode()

    video_page = page(clip)
    assert '<video class="doc-video" controls preload="metadata" playsinline' in video_page
    assert "Télécharger la vidéo" in video_page
    assert 'loading="lazy"' in page(image)
    assert "Ouvrir le PDF" in page(pdf)
