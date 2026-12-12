"""Données du rapport PDF d'une intervention (US6-2, FR-049, FR-052, D-055).

Ce que le terrain voit, et rien d'autre : heures et matériel actifs, compte rendu, photos de
nature « photo » visibles par le technicien et non retirées. Jamais : prix, référence de facture,
statut ou motif de facturation, motif d'annulation ou de « À poursuivre », journal, coordonnées
des personnes, contact sur place, occupant, destinataire de la facture : ``pdf.Report`` n'a pas
de place pour eux. Les photos sont décodées une à une et réduites ; une photo ou un logo
illisible laisse une mention ou rien, jamais une erreur.
"""

import io
import logging
from collections import defaultdict

from django.utils import timezone
from PIL import Image

from apps.core.site_settings import current_settings
from apps.interventions.appointments import long_date
from apps.interventions.models import AttachmentKind, duration_label
from apps.interventions.planning import name_order

from . import pdf

logger = logging.getLogger(__name__)

# Photos réduites pour un fichier léger à envoyer par e-mail ; logo assez fin pour l'impression.
PHOTO_LONGEST_SIDE = 1280
PHOTO_QUALITY = 80
LOGO_LONGEST_SIDE = 600
# Au-delà, une image demanderait trop de mémoire au décodage (même limite que les photos, L3).
MAX_PIXELS = 40_000_000
UNREADABLE = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)


def _reduced(fieldfile, *, longest: int, transparent: bool) -> tuple[bytes, int, int] | None:
    """Image réduite (JPEG, ou PNG qui garde la transparence) et ses dimensions ; ou None."""
    with fieldfile.open("rb") as stream, Image.open(stream) as image:
        if image.width * image.height > MAX_PIXELS:
            return None
        image.draft("RGB", (longest, longest))  # JPEG : décodé directement plus petit
        keeps_alpha = transparent and (
            image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
        )
        picture = image.convert("RGBA" if keeps_alpha else "RGB")
    picture.thumbnail((longest, longest))
    buffer = io.BytesIO()
    if transparent:
        picture.save(buffer, format="PNG")
    else:
        picture.save(buffer, format="JPEG", quality=PHOTO_QUALITY)
    return buffer.getvalue(), picture.width, picture.height


def _readable(attachment_or_settings, fieldfile, **options):
    try:
        return _reduced(fieldfile, **options)
    except UNREADABLE as error:
        logger.warning(
            "Rapport PDF : image illisible (%s %s, %s).",
            type(attachment_or_settings).__name__,
            attachment_or_settings.pk,
            type(error).__name__,
        )
        return None


def _company() -> tuple[str, bytes | None]:
    settings = current_settings()
    if settings is None:
        return "", None
    logo = None
    if settings.logo:
        reduced = _readable(settings, settings.logo, longest=LOGO_LONGEST_SIDE, transparent=True)
        logo = reduced[0] if reduced else None
    return settings.company_name, logo


def _hours(intervention):
    """Une ligne par jour et par intervenant (lignes actives), puis les totaux (D-055)."""
    entries = intervention.time_entries.filter(removed_at__isnull=True).select_related("worker")
    days: dict[tuple, list] = defaultdict(list)
    workers = {}
    for entry in entries:
        days[(entry.day, entry.worker_id)].append(entry)
        workers[entry.worker_id] = entry.worker
    rows = []
    totals: dict[int, int] = defaultdict(int)
    for day, worker_id in sorted(days, key=lambda key: (key[0], name_order(workers[key[1]]))):
        found = days[(day, worker_id)]
        timed = sorted((entry for entry in found if entry.start_time), key=lambda e: e.start_time)
        minutes = sum(entry.minutes for entry in found)
        totals[worker_id] += minutes
        spans = ", ".join(f"{e.start_time:%H:%M}–{e.end_time:%H:%M}" for e in timed)
        rows.append(
            pdf.HoursRow(
                long_date(day),
                workers[worker_id].display_name,
                spans or "—",
                duration_label(minutes),
            )
        )
    ordered = sorted(totals, key=lambda worker_id: name_order(workers[worker_id]))
    return (
        tuple(rows),
        tuple(pdf.Total(workers[w].display_name, duration_label(totals[w])) for w in ordered),
        duration_label(sum(totals.values())) if totals else "",
    )


def _photos(intervention) -> tuple[pdf.Photo, ...]:
    """Photos visibles par le technicien et non retirées, dans l'ordre d'ajout (D-020, D-055)."""
    shown = intervention.attachments.filter(
        kind=AttachmentKind.PHOTO, visible_to_field=True, removed_at__isnull=True
    ).select_related("uploaded_by")
    photos = []
    for number, attachment in enumerate(shown.order_by("uploaded_at", "pk"), start=1):
        added = timezone.localtime(attachment.uploaded_at)
        caption = (
            f"Photo {number} · ajoutée le {added:%d.%m.%Y} par "
            f"{attachment.uploaded_by.display_name}"
        )
        reduced = _readable(
            attachment, attachment.file, longest=PHOTO_LONGEST_SIDE, transparent=False
        )
        photos.append(pdf.Photo(caption, *(reduced or (None, 0, 0))))
    return tuple(photos)


def build(intervention, *, produced_at) -> pdf.Report:
    """Le rapport d'une intervention, établi à ``produced_at`` (heure de Zurich)."""
    company, logo = _company()
    hours, hour_totals, hours_total = _hours(intervention)
    location = intervention.location
    assignments = intervention.assignments.select_related("worker")
    return pdf.Report(
        number=intervention.number,
        produced_on=f"{timezone.localtime(produced_at):%d.%m.%Y à %H:%M}",
        company=company,
        logo=logo,
        status=intervention.field_status_display,
        requester=intervention.requester.name,
        building=str(location.building),
        place=location.place,
        work_order_ref=intervention.work_order_ref,
        appointment=intervention.appointment.label(),
        workers=tuple(
            worker.display_name
            for worker in sorted((a.worker for a in assignments), key=name_order)
        ),
        description=intervention.description,
        hours=hours,
        hour_totals=hour_totals,
        hours_total=hours_total,
        material=tuple(
            pdf.MaterialRow(line.quantity_display, line.unit, line.label)
            for line in intervention.material_lines.filter(removed_at__isnull=True)
        ),
        report=intervention.report,
        photos=_photos(intervention),
    )
