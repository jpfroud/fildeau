"""Données du rapport PDF d'une intervention (US6-2, FR-049, FR-052, D-055).

Ce que le terrain voit, et rien d'autre : heures et matériel actifs, compte rendu, photos de
nature « photo » visibles par le technicien et non retirées. Jamais : prix, référence de facture,
statut ou motif de facturation, motif d'annulation ou de « À poursuivre », journal, coordonnées
des personnes, contact sur place, occupant, destinataire de la facture : ``pdf.Report`` n'a pas
de place pour eux. Les photos sont décodées une à une et réduites ; une photo ou un logo
illisible laisse une mention ou rien, jamais une erreur, et un avertissement dans les journaux
techniques. Le logo, dans sa version pour le papier, vient de ``apps.core.logo`` (D-057, D-459).

Passages signés (F1, FR-026) : date et heure, issue, image de la signature et nom, ou « Client
absent » / « Refus de signer », et la marque de correction ; jamais la remarque ni le motif.
Les lignes et les photos qu'aucun passage ne couvre portent « Ajouté après la signature », avec
leur auteur et leur heure, ou « après le dernier passage » s'il n'est pas signé (FR-016, D-809).
"""

import io
import logging
from collections import defaultdict

from django.core.exceptions import ValidationError
from django.utils import timezone
from PIL import Image

from apps.core import logo as company_logo
from apps.core.decoding import BUSY, UNREADABLE, reduced
from apps.core.site_settings import current_settings
from apps.interventions import visits
from apps.interventions.appointments import long_date
from apps.interventions.models import AttachmentKind, VisitProof, duration_label
from apps.interventions.planning import name_order
from apps.interventions.text import unit_text

from . import pdf

logger = logging.getLogger(__name__)

# Photos réduites pour un fichier léger à envoyer par e-mail.
PHOTO_LONGEST_SIDE = 1280
PHOTO_QUALITY = 80
# Au-delà, une photo demanderait trop de mémoire au décodage (même limite que les photos, L3).
MAX_PIXELS = 40_000_000


def _unreadable(what: str, error: Exception) -> None:
    logger.warning(
        "Rapport PDF : image illisible, laissée de côté (%s, %s).", what, type(error).__name__
    )


def _photo(attachment) -> tuple[bytes, int, int] | None:
    """Photo réduite, en JPEG, et ses dimensions ; None si elle ne peut pas être lue."""
    try:
        with attachment.file.open("rb") as stream:
            picture = reduced(
                stream, longest=PHOTO_LONGEST_SIDE, transparent=False, max_pixels=MAX_PIXELS
            )
        buffer = io.BytesIO()
        picture.save(buffer, format="JPEG", quality=PHOTO_QUALITY)
    except UNREADABLE as error:
        _unreadable(f"photo de la pièce jointe {attachment.pk}", error)
        return None
    return buffer.getvalue(), picture.width, picture.height


def _company() -> tuple[str, bytes | None]:
    settings = current_settings()
    if settings is None:
        return "", None
    logo = None
    if settings.logo:
        try:
            logo = company_logo.for_paper(settings.logo.name)
        except UNREADABLE as error:
            _unreadable("logo", error)
        except ValidationError as error:
            if error.code != BUSY:
                raise
            # Serveur occupé : le rapport sort sans logo ; le suivant réessaiera.
            logger.warning("Rapport PDF : serveur occupé, logo laissé de côté cette fois.")
    return settings.company_name, logo


def _by(user, at) -> str:
    """« par Camille Exemple, le 23.12.2026 à 17:20 » ; un compte du bureau seul : « par le
    bureau », comme la marque d'une correction (D-047)."""
    name = user.display_name if user.is_field_worker or not user.is_office else "le bureau"
    return f"par {name}, le {timezone.localtime(at):%d.%m.%Y à %H:%M}"


def _hours(intervention, after: str):
    """Une ligne par jour et par intervenant (lignes actives), puis les totaux (D-055) ; les
    lignes ajoutées après le dernier passage ont leur propre ligne, marquée (F1, FR-016)."""
    entries = intervention.time_entries.filter(removed_at__isnull=True).select_related("worker")
    days: dict[tuple, list] = defaultdict(list)
    workers = {}
    for entry in entries:
        late = visits.added_after_last_visit(entry, bool(after))
        days[(entry.day, entry.worker_id, late)].append(entry)
        workers[entry.worker_id] = entry.worker
    rows = []
    totals: dict[int, int] = defaultdict(int)
    for day, worker_id, late in sorted(
        days, key=lambda key: (key[0], name_order(workers[key[1]]), key[2])
    ):
        found = days[(day, worker_id, late)]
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
                added_after=f"Ajouté {after}" if late else "",
            )
        )
    ordered = sorted(totals, key=lambda worker_id: name_order(workers[worker_id]))
    return (
        tuple(rows),
        tuple(pdf.Total(workers[w].display_name, duration_label(totals[w])) for w in ordered),
        duration_label(sum(totals.values())) if totals else "",
    )


def _shown_photos(intervention):
    """Photos visibles par le technicien et non retirées (D-020, D-055)."""
    return intervention.attachments.filter(
        kind=AttachmentKind.PHOTO, visible_to_field=True, removed_at__isnull=True
    )


def _photos(intervention, last_visit) -> tuple[pdf.Photo, ...]:
    """Les photos du rapport, dans l'ordre d'ajout ; celles d'après le rapport le disent (D-809)."""
    shown = _shown_photos(intervention).select_related("uploaded_by")
    photos = []
    for number, attachment in enumerate(shown.order_by("uploaded_at", "pk"), start=1):
        added = timezone.localtime(attachment.uploaded_at)
        label = f"{attachment.get_label_display()} · " if attachment.label else ""
        how = f"ajoutée le {added:%d.%m.%Y} par {attachment.uploaded_by.display_name}"
        if visits.photo_added_after(attachment, last_visit):
            by = _by(attachment.uploaded_by, attachment.uploaded_at)
            how = f"ajoutée {visits.after(last_visit)} {by}"
        caption = f"Photo {number} · {label}{how}"
        photos.append(pdf.Photo(caption, *(_photo(attachment) or (None, 0, 0))))
    return tuple(photos)


SIGNATURE_UNREADABLE = "Signature illisible."
CORRECTED = "Corrigé par le bureau après la signature, le {at:%d.%m.%Y}."


def _signature(visit) -> tuple[bytes, int, int] | None:
    """PNG de la signature, vérifié avant la mise en page : une image abîmée laisse une mention."""
    data = bytes(visit.signature.image)
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
            if image.format != "PNG":
                raise ValueError(image.format)
            width, height = image.size
    except UNREADABLE as error:
        _unreadable(f"signature du passage {visit.pk}", error)
        return None
    return data, width, height


def _visits(intervention) -> tuple[tuple[pdf.Visit, ...], bool, object]:
    """Passages dans l'ordre (FR-026) ; images lues avec les passages, en une requête. Et si
    le compte rendu a changé depuis le dernier passage (FR-016), et ce dernier passage."""
    found = list(intervention.visits.select_related("signature"))
    marks = visits.corrections(intervention) if found else {}
    blocks = []
    for visit in found:
        recorded = f"{timezone.localtime(visit.recorded_at):%d.%m.%Y à %H:%M}"
        outcome = visits.OUTCOME_LINES[visit.outcome]
        mark = marks.get(visit.pk)
        correction = CORRECTED.format(at=timezone.localtime(mark.at)) if mark else ""
        if visit.proof != VisitProof.SIGNATURE:
            mention = visit.get_proof_display()
            blocks.append(pdf.Visit(recorded, outcome, mention=mention, correction=correction))
            continue
        signature = _signature(visit)
        if signature is None:
            blocks.append(
                pdf.Visit(
                    recorded,
                    outcome,
                    signer=visit.signer_name,
                    mention=f"{SIGNATURE_UNREADABLE} Nom : {visit.signer_name}.",
                    correction=correction,
                )
            )
            continue
        data, width, height = signature
        blocks.append(
            pdf.Visit(
                recorded,
                outcome,
                signer=visit.signer_name,
                signature=data,
                width=width,
                height=height,
                correction=correction,
            )
        )
    last = found[-1] if found else None
    return tuple(blocks), visits.report_changed_after(last, intervention.report), last


def is_filled(intervention) -> bool:
    """Le rapport dit quelque chose du travail fait (R20-2, D-699) : un compte rendu, une durée, un
    passage signé, des heures, du matériel ou une photo ; sinon le PDF n'a que la demande."""
    return bool(
        intervention.report.strip()
        or intervention.counted_minutes
        or intervention.visits.exists()
        or intervention.time_entries.filter(removed_at__isnull=True).exists()
        or intervention.material_lines.filter(removed_at__isnull=True).exists()
        or _shown_photos(intervention).exists()
    )


def build(intervention, *, produced_at) -> pdf.Report:
    """Le rapport d'une intervention, établi à ``produced_at`` (heure de Zurich)."""
    company, logo = _company()
    passages, report_changed, last_visit = _visits(intervention)
    after = visits.after(last_visit)
    hours, hour_totals, hours_total = _hours(intervention, after)
    location = intervention.location
    assignments = intervention.assignments.select_related("worker")
    workers = tuple(
        worker.display_name for worker in sorted((a.worker for a in assignments), key=name_order)
    )
    counted = intervention.counted_minutes
    return pdf.Report(
        number=intervention.number,
        produced_on=f"{timezone.localtime(produced_at):%d.%m.%Y à %H:%M}",
        title=intervention.title,
        company=company,
        logo=logo,
        status=intervention.field_status_display,
        requester=intervention.requester.name,
        building=str(location.building),
        place=location.place,
        work_order_ref=intervention.work_order_ref,
        appointment=intervention.appointment.label(),
        workers=workers,
        description=intervention.description,
        hours=hours,
        hour_totals=hour_totals,
        hours_total=hours_total,
        # Une durée comptée, trajet compris, est la seule durée du rapport : celle de la facture
        # (cahier de recette, V4). Ses intervenants : ceux des heures, sinon ceux prévus.
        counted=duration_label(counted) if counted is not None else "",
        counted_workers=tuple(total.worker for total in hour_totals) or workers,
        material=tuple(
            pdf.MaterialRow(
                line.quantity_display,
                unit_text(line.quantity, line.unit),
                line.label,
                added_after=f"Ajouté {after} {_by(line.added_by, line.created_at)}"
                if visits.added_after_last_visit(line, bool(after))
                else "",
            )
            for line in intervention.material_lines.filter(removed_at__isnull=True).select_related(
                "added_by"
            )
        ),
        report=intervention.report,
        photos=_photos(intervention, last_visit),
        visits=passages,
        report_changed=report_changed,
    )
