"""Rapport PDF d'une intervention : contenu choisi en base, puis téléchargé (T160).

US6-2, FR-049, FR-052, D-055, D-056. Ce que voit le terrain : heures et matériel actifs,
compte rendu, photos visibles et non retirées ; jamais de prix, de facturation, de journal ni
de coordonnées. Données fictives seulement.
"""

import contextlib
import fcntl
import hashlib
import io
import json
import uuid
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone
from PIL import Image, ImageFilter
from pypdf import PdfReader

from apps.core import decoding, logo
from apps.core.models import AuditEntry, SiteSettings
from apps.directory.models import Occupancy
from apps.exports import pdf, report
from apps.interventions import corrections, fieldwork, photos, visits
from apps.interventions.models import (
    Assignment,
    Attachment,
    Intervention,
    MaterialLine,
    TimeEntry,
    Visit,
    VisitProof,
    VisitSignature,
)
from tests import factories, field_ends, files

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
MONDAY = date(2026, 12, 14)
TUESDAY = date(2026, 12, 15)
PRODUCED = datetime(2026, 12, 16, 10, 5, tzinfo=ZURICH)
NEVER = (
    "FA-555",
    "Facturée",
    "Gérance Payeuse",
    "Camille Contact",
    "079 000 00 01",
    "021 000 00 00",
    "regie@exemple.invalid",
    "Olga Occupante",
    "Motif secret de reprise",
    "7 h 13",
    "Robinet retiré",
    "Demande créée",
    "Journal",
    "CHF",
    "rix",  # « prix », « Prix »
)


def _jpeg(size=(2048, 1536), color=(30, 90, 160)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def _stored(content: bytes, extension="jpg", folder="interventions") -> str:
    return default_storage.save(f"{folder}/{uuid.uuid4().hex}.{extension}", ContentFile(content))


def _attachment(intervention, user, *, kind="photo", visible=True, content=None, **extra):
    content = _jpeg() if content is None else content
    pdf_file = content.startswith(b"%PDF")
    return Attachment.objects.create(
        intervention=intervention,
        file=_stored(content, "pdf" if pdf_file else "jpg"),
        original_name="bon.pdf" if pdf_file else "IMG_0001.jpg",
        content_type="application/pdf" if pdf_file else "image/jpeg",
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        kind=kind,
        visible_to_field=visible,
        uploaded_by=user,
        **extra,
    )


def _hours(intervention, worker, day, start=None, end=None, minutes=None, **extra):
    return TimeEntry.objects.create(
        intervention=intervention,
        worker=worker,
        day=day,
        start_time=time.fromisoformat(start) if start else None,
        end_time=time.fromisoformat(end) if end else None,
        duration_minutes=minutes,
        entered_by=worker,
        **extra,
    )


@pytest.fixture
def company(media):
    logo = io.BytesIO()
    Image.new("RGBA", (400, 160), (20, 60, 120, 255)).save(logo, format="PNG")
    return SiteSettings.objects.create(
        pk=1,
        company_name="Sanitaires Fictifs Sàrl",
        logo=_stored(logo.getvalue(), "png", "reglages"),
    )


@pytest.fixture
def done(bureau, technicien, technicien_b):
    """Intervention facturée, avec tout ce qu'un rapport doit montrer ou taire."""
    requester = factories.requester(
        "Régie Zürich & Fils", phone="021 000 00 00", email="regie@exemple.invalid"
    )
    location = factories.location(
        factories.building(street="Rue de Neuchâtel", number="3"),
        floor="2e",
        designation="App. 21",
    )
    Occupancy.objects.create(
        location=location, person=factories.person("Olga Occupante"), start_date=date(2020, 1, 1)
    )
    intervention = factories.planned(
        bureau,
        [technicien, technicien_b],
        MONDAY,
        end=TUESDAY,
        requester_=requester,
        location_=location,
        onsite_contact=factories.person("Camille Contact", phone="079 000 00 01"),
        onsite_contact_role="concierge",
        invoice_recipient=factories.requester("Gérance Payeuse SA"),
        work_order_ref="BT-100",
        description="Fuite sous l’évier de la cuisine.",
    )
    _hours(intervention, technicien, MONDAY, "08:00", "10:30")
    _hours(intervention, technicien, MONDAY, "13:00", "14:00")
    _hours(intervention, technicien_b, MONDAY, minutes=90)
    _hours(intervention, technicien, TUESDAY, "08:00", "09:00")
    _hours(
        intervention,
        technicien_b,
        TUESDAY,
        minutes=433,
        removed_at=timezone.now(),
        removed_by=bureau,
    )
    MaterialLine.objects.create(
        intervention=intervention,
        quantity="1.5",
        unit="m",
        label="Tube cuivre ø 15 mm",
        added_by=technicien,
    )
    MaterialLine.objects.create(
        intervention=intervention,
        quantity="1",
        unit="pièce",
        label="Robinet retiré",
        added_by=technicien,
        removed_at=timezone.now(),
        removed_by=bureau,
    )
    added = datetime(2026, 12, 14, 9, 30, tzinfo=ZURICH)
    _attachment(intervention, technicien, uploaded_at=added)
    _attachment(intervention, technicien_b, visible=False, content=_jpeg(color=(200, 0, 0)))
    removed = _attachment(intervention, technicien, content=_jpeg(color=(0, 200, 0)))
    default_storage.delete(removed.file.name)
    Attachment.objects.filter(pk=removed.pk).update(
        removed_at=timezone.now(), removed_by=technicien
    )
    _attachment(intervention, bureau, kind="bon", visible=False, content=files.PDF)
    _attachment(intervention, bureau, kind="document", content=_jpeg(color=(0, 0, 0)))
    Intervention.objects.filter(pk=intervention.pk).update(
        report="Joint changé, essai d’étanchéité concluant.",
        status="facturee",
        invoice_ref="FA-555",
        continue_reason_kind="autre",
        continue_reason="Motif secret de reprise",
    )
    intervention.refresh_from_db()
    return intervention


def _url(intervention) -> str:
    return f"/interventions/{intervention.number}/rapport.pdf"


def _pdf(response) -> PdfReader:
    assert response.status_code == 200
    return PdfReader(io.BytesIO(response.content))


def _text(reader) -> str:
    return "\n".join(page.extract_text() for page in reader.pages)


def _images(reader) -> list:
    return [image for page in reader.pages for image in page.images]


# Contenu choisi --------------------------------------------------------------------------------


def test_the_report_holds_what_the_field_sees(done, company):
    data = report.build(done, produced_at=PRODUCED)
    assert (data.number, data.produced_on) == (done.number, "16.12.2026 à 10:05")
    assert (data.company, data.status) == ("Sanitaires Fictifs Sàrl", "Terminée")
    assert data.requester == "Régie Zürich & Fils"
    assert data.building == "Rue de Neuchâtel 3, 1000 Exempleville"
    assert data.place == "App. 21, étage 2"
    assert data.work_order_ref == "BT-100"
    assert data.appointment == ("du lundi 14.12.2026 au mardi 15.12.2026, le matin chaque jour")
    assert data.workers == ("Lou Lavabo", "Tom Terrain")
    assert data.description == "Fuite sous l’évier de la cuisine."
    assert data.report == "Joint changé, essai d’étanchéité concluant."


def test_the_unit_agrees_with_its_quantity(done, bureau):
    """R51-6, D-690 : « 3 boîtes », jamais « 3 boîte », sur le rapport du client."""
    corrections.add_material(
        done, version=done.version, quantity="3", unit="boîte", label="Colliers", actor=bureau
    )
    rows = report.build(done, produced_at=PRODUCED).material
    assert ("3", "boîtes", "Colliers") in {(row.quantity, row.unit, row.label) for row in rows}


def test_hours_are_active_lines_per_day_and_worker(done, company):
    data = report.build(done, produced_at=PRODUCED)
    assert data.hours == (
        pdf.HoursRow("lundi 14.12.2026", "Lou Lavabo", "—", "1 h 30"),
        pdf.HoursRow("lundi 14.12.2026", "Tom Terrain", "08:00–10:30, 13:00–14:00", "3 h 30"),
        pdf.HoursRow("mardi 15.12.2026", "Tom Terrain", "08:00–09:00", "1 h"),
    )
    assert data.hour_totals == (
        pdf.Total("Lou Lavabo", "1 h 30"),
        pdf.Total("Tom Terrain", "4 h 30"),
    )
    assert data.hours_total == "6 h"
    assert data.material == (pdf.MaterialRow("1,5", "m", "Tube cuivre ø 15 mm"),)


def test_hours_stay_with_a_worker_no_longer_assigned(done, company, technicien_b):
    Assignment.objects.filter(intervention=done, worker=technicien_b).delete()
    data = report.build(done, produced_at=PRODUCED)
    assert data.workers == ("Tom Terrain",)
    assert pdf.Total("Lou Lavabo", "1 h 30") in data.hour_totals


def test_a_counted_duration_is_the_only_duration_of_the_report(done, company):
    # Cahier de recette, V4 : la régie lit la durée de la facture, pas deux durées.
    Intervention.objects.filter(pk=done.pk).update(counted_minutes=150)
    done.refresh_from_db()
    data = report.build(done, produced_at=PRODUCED)
    assert (data.counted, data.counted_workers) == ("2 h 30", ("Lou Lavabo", "Tom Terrain"))
    text = _text(PdfReader(io.BytesIO(pdf.render(data))))
    assert "Intervenants : Lou Lavabo, Tom Terrain" in text
    assert "Durée : 2 h 30, trajet compris" in text
    assert "Total :" not in text
    assert "Total Tom Terrain" not in text


def test_without_a_counted_duration_the_hours_stay(done, company):
    data = report.build(done, produced_at=PRODUCED)
    assert data.counted == ""
    text = _text(PdfReader(io.BytesIO(pdf.render(data))))
    assert "Total : 6 h" in text
    assert "trajet compris" not in text


def test_only_photos_shown_to_the_field_are_in_the_report(done, company):
    data = report.build(done, produced_at=PRODUCED)
    assert [photo.caption for photo in data.photos] == [
        "Photo 1 · ajoutée le 14.12.2026 par Tom Terrain"
    ]
    (kept,) = data.photos
    assert (kept.width, kept.height) == (1280, 960)
    with Image.open(io.BytesIO(kept.image)) as image:
        assert image.format == "JPEG"
        assert image.size == (1280, 960)
        assert image.getpixel((640, 480))[2] > 120  # la photo bleue, pas la masquée (rouge)


def test_a_small_photo_keeps_its_size(done, company):
    Attachment.objects.filter(intervention=done, kind="photo").update(visible_to_field=False)
    _attachment(done, done.created_by, content=_jpeg((320, 240)))
    (kept,) = report.build(done, produced_at=PRODUCED).photos
    assert (kept.width, kept.height) == (320, 240)


def test_a_missing_photo_file_leaves_a_mention(done, company):
    visible = Attachment.objects.get(
        intervention=done, kind="photo", visible_to_field=True, removed_at__isnull=True
    )
    default_storage.delete(visible.file.name)
    (kept,) = report.build(done, produced_at=PRODUCED).photos
    assert kept.image is None
    assert kept.caption.startswith("Photo 1 · ")


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (_jpeg()[:400], "OSError"),
        # Seuls JPEG, PNG et WebP sont essayés, comme à l'envoi : un GIF n'est jamais décodé.
        (files.image_bytes("GIF", (40, 30)), "UnidentifiedImageError"),
        (files.png_header(8_000, 6_000), "ImageTooLarge"),  # 48 millions de points
    ],
)
def test_a_broken_photo_file_leaves_a_mention(done, company, content, reason, caplog):
    visible = Attachment.objects.get(
        intervention=done, kind="photo", visible_to_field=True, removed_at__isnull=True
    )
    with default_storage.open(visible.file.name, "wb") as stream:
        stream.write(content)
    (kept,) = report.build(done, produced_at=PRODUCED).photos
    assert kept.image is None
    assert f"laissée de côté (photo de la pièce jointe {visible.pk}, {reason})" in caplog.text


def test_the_logo_is_given_as_png(done, company):
    data = report.build(done, produced_at=PRODUCED)
    with Image.open(io.BytesIO(data.logo)) as image:
        assert image.format == "PNG"
        assert image.size == (400, 160)


CLEAR, PAPER = (0, 0, 0, 0), (255, 255, 255, 255)
WHITE, INK, BLUE = (255, 255, 255, 255), (20, 24, 30, 255), (20, 130, 250, 255)


@pytest.mark.parametrize(
    ("ground", "marks", "printed"),
    [
        # Lettres blanches, goutte bleue, fond transparent : le blanc sort en noir, le bleu en bleu.
        (CLEAR, (WHITE, BLUE), ((0, 0, 0, 255), (5, 115, 235, 255))),
        # Une seule couleur, ou des lettres sombres : elles se lisent déjà sur du papier.
        (CLEAR, (BLUE, BLUE), (BLUE, BLUE)),
        (CLEAR, (INK, INK), (INK, INK)),
        # Un fond à lui, blanc comme la page : rien ne change.
        (PAPER, (INK, BLUE), (INK, BLUE)),
    ],
)
def test_a_logo_made_for_a_dark_screen_is_readable_on_paper(done, company, ground, marks, printed):
    """D-459 : le logo clair des écrans sortait blanc sur blanc dans le rapport."""
    logo, stored = Image.new("RGBA", (400, 160), ground), io.BytesIO()
    for top, colour in zip((20, 100), marks, strict=True):
        logo.paste(colour, (40, top, 360, top + 30))
    logo.save(stored, format="PNG")
    SiteSettings.objects.filter(pk=1).update(logo=_stored(stored.getvalue(), "png", "reglages"))
    data = report.build(done, produced_at=PRODUCED)
    with Image.open(io.BytesIO(data.logo)) as image:
        assert image.getpixel((5, 5))[3] == ground[3]  # la transparence reste
        assert tuple(image.getpixel((200, y)) for y in (35, 115)) == printed


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b"", "UnidentifiedImageError"),
        (b"pas une image", "UnidentifiedImageError"),
        (files.image_bytes("GIF", (40, 30)), "UnidentifiedImageError"),  # jamais décodé
        # Plus de 16 millions de points (D-057) : écarté avant tout décodage.
        (files.png_header(5_000, 4_000), "ImageTooLarge"),
        (files.png_header(50_000, 50_000), "DecompressionBombError"),  # refusé par Pillow
    ],
)
def test_a_broken_logo_is_left_out(done, company, content, reason, caplog):
    with default_storage.open(company.logo.name, "wb") as stream:
        stream.write(content)
    data = report.build(done, produced_at=PRODUCED)
    assert f"image illisible, laissée de côté (logo, {reason})" in caplog.text
    assert data.logo is None
    assert data.company == "Sanitaires Fictifs Sàrl"


def test_the_logo_is_decoded_once_per_process(done, company):
    """D-057 : le logo réduit est gardé en mémoire ; deux rapports, un seul décodage."""
    first = report.build(done, produced_at=PRODUCED).logo
    second = report.build(done, produced_at=PRODUCED).logo
    assert first is not None
    assert second == first
    info = logo.for_paper.cache_info()
    assert (info.misses, info.hits) == (1, 1)


def test_a_new_logo_is_used_by_the_next_report(done, company):
    """Un nouveau logo a un nouveau nom (D-029) : jamais l'ancien logo gardé en mémoire."""
    report.build(done, produced_at=PRODUCED)
    other = io.BytesIO()
    Image.new("RGBA", (300, 300), (200, 30, 30, 255)).save(other, format="PNG")
    SiteSettings.objects.filter(pk=1).update(logo=_stored(other.getvalue(), "png", "reglages"))
    data = report.build(done, produced_at=PRODUCED)
    with Image.open(io.BytesIO(data.logo)) as image:
        assert image.size == (300, 300)


def test_a_broken_logo_is_not_kept_in_memory(done, company):
    """Une erreur n'est pas gardée : le logo réparé sous le même nom revient au rapport suivant."""
    with default_storage.open(company.logo.name, "rb") as stream:
        good = stream.read()
    with default_storage.open(company.logo.name, "wb") as stream:
        stream.write(b"pas une image")
    assert report.build(done, produced_at=PRODUCED).logo is None
    default_storage.delete(company.logo.name)
    default_storage.save(company.logo.name, ContentFile(good))
    assert report.build(done, produced_at=PRODUCED).logo is not None


def test_the_logo_takes_the_decoding_turn_of_the_photos(done, company, monkeypatch):
    """Un décodage à la fois dans le conteneur, logo du rapport compris (D-065, T1 D-157)."""
    turns = []
    real = logo.decoding_turn

    @contextlib.contextmanager
    def watched(name, wait=None):
        with real(name, wait):
            turns.append(name)
            yield

    monkeypatch.setattr(logo, "decoding_turn", watched)
    assert report.build(done, produced_at=PRODUCED).logo is not None
    assert turns == ["logo"]


def test_a_busy_server_gives_the_report_without_logo_this_time(
    done, company, monkeypatch, tmp_path, caplog
):
    """Tour pas venu en DECODING_WAIT secondes : le rapport sort sans logo, rien n'est gardé ;
    le rapport suivant a son logo."""
    lock = tmp_path / "decodage.lock"
    monkeypatch.setattr(decoding, "DECODING_LOCK", lock)
    monkeypatch.setattr(decoding, "DECODING_WAIT", 0.1)
    with open(lock, "a", encoding="utf-8") as other:
        fcntl.flock(other, fcntl.LOCK_EX)  # un autre processus de l'application décode
        data = report.build(done, produced_at=PRODUCED)
    assert (data.company, data.logo) == ("Sanitaires Fictifs Sàrl", None)
    assert "serveur occupé, logo laissé de côté" in caplog.text
    assert logo.for_paper.cache_info().currsize == 0
    assert report.build(done, produced_at=PRODUCED).logo is not None


def test_a_company_without_logo_has_its_name_only(done, company):
    SiteSettings.objects.filter(pk=1).update(logo="")
    data = report.build(done, produced_at=PRODUCED)
    assert (data.company, data.logo) == ("Sanitaires Fictifs Sàrl", None)


def test_without_settings_the_report_has_no_company(done):
    data = report.build(done, produced_at=PRODUCED)
    assert (data.company, data.logo) == ("", None)


@pytest.mark.parametrize(
    ("status", "shown"),
    [
        ("a_planifier", "À planifier"),
        ("planifiee", "Planifiée"),
        ("en_cours", "En cours"),
        ("a_poursuivre", "À poursuivre"),
        ("terminee", "Terminée"),
        ("facturee", "Terminée"),
        ("non_facturable", "Terminée"),
        ("annulee", "Annulée"),
    ],
)
def test_every_status_has_its_report_never_a_billing_one(office, bureau, technicien, status, shown):
    intervention = factories.planned(bureau, [technicien], MONDAY)
    factories.force_status(intervention, status)
    intervention.refresh_from_db()
    assert report.build(intervention, produced_at=PRODUCED).status == shown
    content = _text(_pdf(office.get(_url(intervention))))
    assert shown in content
    for hidden in (
        "Facturée",
        "Non facturable",
        factories.CLOSING_REASON,
        factories.INVOICE_REF,
        factories.REASON["continue_reason"],
    ):
        assert hidden not in content


def test_a_request_not_yet_planned_has_an_empty_report(bureau):
    data = report.build(factories.intervention(bureau), produced_at=PRODUCED)
    assert (data.appointment, data.workers, data.hours, data.hour_totals) == ("", (), (), ())
    assert (data.material, data.report, data.photos, data.hours_total) == ((), "", (), "")


# Téléchargement --------------------------------------------------------------------------------


def test_the_office_downloads_the_report(office, done, company):
    response = office.get(_url(done))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response["Content-Disposition"] == f'attachment; filename="rapport-{done.number}.pdf"'
    assert response["Cache-Control"] == "no-store"
    assert response["X-Content-Type-Options"] == "nosniff"
    content = _text(_pdf(response))
    for expected in (
        "Sanitaires Fictifs Sàrl",
        f"Rapport d'intervention {done.number}",
        "Régie Zürich & Fils",
        "Rue de Neuchâtel 3, 1000 Exempleville",
        "Fuite sous l’évier de la cuisine.",
        "08:00–10:30, 13:00–14:00",
        "Total : 6 h",
        "Tube cuivre ø 15 mm",
        "Joint changé, essai d’étanchéité concluant.",
        "Photo 1 · ajoutée le 14.12.2026 par Tom Terrain",
    ):
        assert expected in content, expected


def test_many_time_ranges_on_one_day_still_give_the_report(office, bureau, technicien):
    """Revue de sécurité de L6, B1 : 140 plages d'une minute d'un intervenant le même jour
    (vers 120, le rapport répondait 500)."""
    intervention = factories.planned(bureau, [technicien], MONDAY)
    for minute in range(8 * 60, 8 * 60 + 140):
        start, end = (f"{m // 60:02d}:{m % 60:02d}" for m in (minute, minute + 1))
        _hours(intervention, technicien, MONDAY, start, end)
    content = _text(_pdf(office.get(_url(intervention))))
    for expected in ("08:00–08:01", "10:19–10:20", "Total : 2 h 20"):
        assert expected in content, expected


def test_a_counted_duration_replaces_the_entered_hours_in_the_report(office, done, company):
    """Lot F6 (FR-019), précisé par le cahier de recette (V4, 22.12.2026) : une durée comptée
    est la seule durée du rapport, trajet compris ; les heures facturables et le dépassement
    restent au bureau."""
    Intervention.objects.filter(pk=done.pk).update(counted_minutes=150)
    content = _text(_pdf(office.get(_url(done))))
    assert "Durée : 2 h 30, trajet compris" in content
    assert "Total : 6 h" not in content
    for hidden in ("Durée comptée", "facturable", "Dépassement", "Durée à facturer"):
        assert hidden not in content, hidden


def test_the_report_never_shows_billing_contacts_or_the_journal(office, done, company):
    content = _text(_pdf(office.get(_url(done))))
    for hidden in NEVER:
        assert hidden not in content, hidden


def test_the_pdf_holds_the_logo_and_the_visible_photo_only(office, done, company):
    reader = _pdf(office.get(_url(done)))
    embedded = _images(reader)
    assert len(embedded) == 2
    assert max(max(image.image.size) for image in embedded) <= 1280


def test_the_report_is_journalised_on_the_intervention(office, bureau, done, company):
    office.get(_url(done))
    entry = AuditEntry.objects.get(action="export.report_pdf")
    assert entry.actor == bureau
    assert (entry.object_type, entry.object_id) == ("intervention", str(done.pk))
    journal = office.get(f"/interventions/{done.number}/journal/").content.decode()
    assert "Rapport PDF produit" in journal


def test_an_unknown_number_is_not_found(office, done):
    assert office.get("/interventions/2099-9999/rapport.pdf").status_code == 404
    assert not AuditEntry.objects.filter(action="export.report_pdf").exists()


def test_the_report_does_not_query_row_by_row(office, done, company, django_assert_max_num_queries):
    for shade in range(4):  # des photos différentes : un PDF n'embarque qu'une fois la même
        _attachment(done, done.created_by, content=_jpeg(color=(shade * 60, 90, 160)))
    with django_assert_max_num_queries(16):
        reader = _pdf(office.get(_url(done)))
    assert len(_images(reader)) == 6


def test_the_detail_page_offers_the_report(office, done):
    page = office.get(f"/interventions/{done.number}/").content.decode()
    # Un lien ordinaire : le serveur demande le téléchargement (Content-Disposition) ; si la
    # session a pris fin, le navigateur affiche la connexion au lieu d'en faire un fichier.
    assert (
        f'<a class="button secondary" href="/interventions/{done.number}/rapport.pdf" data-export>'
        in page
    )
    assert "Rapport PDF" in page
    assert "seules les photos visibles par le technicien" in page


# Bon de travail signé (F1, FR-016, FR-026 à FR-028, SC-004) ---------------------------------

SIGNER = "Camille Exemple"


def _strokes(height=200) -> str:
    """Un trait du doigt ; une hauteur par passage : un PDF n'embarque qu'une fois une image."""
    return json.dumps([[[x, height] for x in range(100, 400, 20)]])


def _signed_continue(intervention, worker, reason="Motif secret de reprise", height=200):
    return field_ends.to_continue(
        intervention,
        actor=worker,
        token=uuid.uuid4(),
        kind="autre",
        reason=reason,
        proof=VisitProof.SIGNATURE,
        signer_name=SIGNER,
        strokes=_strokes(height),
    )


def _replan(intervention, bureau, worker, day):
    intervention.refresh_from_db()
    return factories.planned(bureau, [worker], day, intervention_=intervention)


def test_the_report_shows_the_visits_never_their_remarks_or_reasons(office, bureau, technicien):
    planned = factories.planned(
        bureau, [technicien], MONDAY, description="Fuite sous l’évier. Deuxième phrase."
    )
    entry = _hours(planned, technicien, MONDAY, "08:00", "10:00")
    _signed_continue(planned, technicien)
    _replan(planned, bureau, technicien, TUESDAY)
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4(), remark="Remarque secrète")
    planned.refresh_from_db()
    corrections.remove_hours(planned, entry.pk, actor=bureau, version=planned.version)
    planned.refresh_from_db()
    corrections.add_material(
        planned, actor=bureau, version=planned.version, quantity="1", unit="pce", label="Vanne"
    )
    planned.refresh_from_db()

    data = report.build(planned, produced_at=PRODUCED)

    assert data.title == "Fuite sous l’évier"
    assert [visit.outcome for visit in data.visits] == [
        "Travaux à poursuivre",
        "Travaux terminés",
    ]
    signed, absent = data.visits
    assert signed.signer == SIGNER and signed.signature.startswith(b"\x89PNG")
    assert (signed.width, signed.height) == visits.IMAGE_SIZE
    assert signed.correction.startswith("Corrigé par le bureau après la signature, le ")
    assert (absent.mention, absent.signature, absent.correction) == ("Client absent", None, "")
    (mark,) = (row.added_after for row in data.material)
    assert mark.startswith("Ajouté après le dernier passage par le bureau, le ")
    assert "Remarque secrète" not in repr(data) and "Motif secret" not in repr(data)
    content = _text(_pdf(office.get(_url(planned))))
    assert "Passages et signatures" in content and f"Signé par {SIGNER}" in content
    assert "Ajouté après le dernier passage" in content
    assert "Remarque secrète" not in content and "Motif secret" not in content
    assert not data.report_changed


def test_a_report_changed_after_the_last_visit_is_marked(office, bureau, technicien):
    planned = factories.planned(bureau, [technicien], MONDAY)
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4())
    planned.refresh_from_db()
    assert not report.build(planned, produced_at=PRODUCED).report_changed
    corrections.save_report(
        planned, actor=bureau, version=planned.version, text="Corrigé au bureau."
    )
    planned.refresh_from_db()
    assert report.build(planned, produced_at=PRODUCED).report_changed
    assert "Modifié après le dernier passage." in _text(_pdf(office.get(_url(planned))))


def test_hours_added_after_the_last_visit_get_their_own_row(bureau, technicien):
    planned = factories.planned(bureau, [technicien], MONDAY)
    _hours(planned, technicien, MONDAY, "08:00", "09:00")
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4())
    _hours(planned, technicien, MONDAY, "13:00", "14:00")
    data = report.build(planned, produced_at=PRODUCED)
    assert [(row.spans, row.added_after) for row in data.hours] == [
        ("08:00–09:00", ""),
        ("13:00–14:00", "Ajouté après le dernier passage"),
    ]
    assert data.hours_total == "2 h"


def test_material_and_photos_forgotten_at_the_signature_say_it(office, bureau, technicien):
    """Recette R60-1 (D-809) : la ligne et la photo d'après la signature, avec leur auteur et leur
    heure ; celles que le client a signées ne changent pas."""
    planned = factories.planned(bureau, [technicien], MONDAY)
    for label in ("Joint", "Siphon"):
        if label == "Siphon":
            planned.refresh_from_db()
            field_ends.finish(
                planned,
                actor=technicien,
                token=uuid.uuid4(),
                proof=VisitProof.SIGNATURE,
                signer_name=SIGNER,
                strokes=_strokes(200),
            )
        fieldwork.add_material(
            planned, actor=technicien, token=uuid.uuid4(), quantity="1", unit="pce", label=label
        )
        photo = photos.reduce(files.image(f"{label}.jpg", "JPEG", (64, 48)))
        fieldwork.add_photos(planned, [photo], actor=technicien, token=uuid.uuid4())
    line = planned.material_lines.get(label="Siphon")
    late = planned.attachments.order_by("pk").last()
    by = f"après la signature par {technicien.display_name}, le"

    data = report.build(planned, produced_at=PRODUCED)

    at = f"{timezone.localtime(line.created_at):%d.%m.%Y à %H:%M}"
    assert [row.added_after for row in data.material] == ["", f"Ajouté {by} {at}"]
    first, second = (photo.caption for photo in data.photos)
    assert "après la signature" not in first
    at = f"{timezone.localtime(late.uploaded_at):%d.%m.%Y à %H:%M}"
    assert second == f"Photo 2 · ajoutée {by} {at}"
    assert "Ajouté après la signature par" in _text(_pdf(office.get(_url(planned))))


def test_without_visits_nothing_is_marked(done):
    data = report.build(done, produced_at=PRODUCED)
    assert data.visits == ()
    assert not any(row.added_after for row in (*data.hours, *data.material))


def test_an_unreadable_signature_leaves_a_mention(office, bureau, technicien, caplog):
    planned = factories.planned(bureau, [technicien], MONDAY)
    summary, _ = visits.build_summary(planned)
    visit = Visit.objects.create(
        intervention=planned,
        recorded_by=technicien,
        outcome="terminee",
        proof=VisitProof.SIGNATURE,
        signer_name=SIGNER,
        summary=summary.recorded_with("terminee", timezone.now()).to_json(),
    )
    VisitSignature.objects.create(visit=visit, image=b"pas une image")

    data = report.build(planned, produced_at=PRODUCED)

    assert data.visits[0].signature is None
    assert data.visits[0].mention == f"Signature illisible. Nom : {SIGNER}."
    assert f"signature du passage {visit.pk}" in caplog.text
    assert "Signature illisible." in _text(_pdf(office.get(_url(planned))))


def _photo_like(seed: int) -> bytes:
    """Photo d'essai à grain, plus proche d'une vraie photo qu'un aplat (SC-004)."""
    noise = Image.effect_noise((1600, 1200), 48).filter(ImageFilter.GaussianBlur(2))
    shifted = noise.point(lambda value: (value + seed * 37) % 256)
    buffer = io.BytesIO()
    Image.merge("RGB", (noise, shifted, noise)).save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def test_ten_photos_and_three_visits_stay_under_three_megabytes(office, bureau, technicien):
    planned = factories.planned(bureau, [technicien], MONDAY)
    for seed in range(10):
        _attachment(planned, technicien, content=_photo_like(seed))
    for day, height in ((TUESDAY, 120), (date(2026, 12, 16), 200)):
        _signed_continue(planned, technicien, height=height)
        _replan(planned, bureau, technicien, day)
    field_ends.finish(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        proof=VisitProof.SIGNATURE,
        signer_name=SIGNER,
        strokes=_strokes(280),
    )
    response = office.get(_url(planned))
    reader = _pdf(response)
    assert len(_images(reader)) == 13
    assert len(response.content) < 3_000_000
