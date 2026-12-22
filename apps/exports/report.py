"""Données du rapport PDF d'une intervention (US6-2, FR-049, FR-052, D-055).

Ce que le terrain voit, et rien d'autre : heures et matériel actifs, compte rendu, photos de
nature « photo » visibles par le technicien et non retirées. Jamais : prix, référence de facture,
statut ou motif de facturation, motif d'annulation ou de « À poursuivre », journal, coordonnées
des personnes, contact sur place, occupant, destinataire de la facture : ``pdf.Report`` n'a pas
de place pour eux. Les photos sont décodées une à une et réduites ; une photo ou un logo
illisible laisse une mention ou rien, jamais une erreur, et un avertissement dans les journaux
techniques. Le logo réduit est gardé en mémoire : décodé une fois par processus (D-057).

Passages signés (F1, FR-026) : date et heure, issue, image de la signature et nom, ou « Client
absent » / « Refus de signer », et la marque de correction ; jamais la remarque ni le motif.
Les lignes qu'aucun passage ne couvre portent « Ajouté après le dernier passage » (FR-016).
"""

import functools
import io
import logging
from collections import defaultdict

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.utils import timezone
from PIL import Image, ImageChops

from apps.core.site_settings import MAX_LOGO_PIXELS, current_settings
from apps.core.uploads import IMAGES
from apps.interventions import photos, visits
from apps.interventions.appointments import long_date
from apps.interventions.models import AttachmentKind, VisitProof, duration_label
from apps.interventions.planning import name_order
from apps.interventions.text import unit_text

from . import pdf

logger = logging.getLogger(__name__)

# Photos réduites pour un fichier léger à envoyer par e-mail ; logo assez fin pour l'impression.
PHOTO_LONGEST_SIDE = 1280
PHOTO_QUALITY = 80
LOGO_LONGEST_SIDE = 600
# Au-delà, une photo demanderait trop de mémoire au décodage (même limite que les photos, L3) ;
# le logo a sa propre limite, vérifiée dès l'envoi (MAX_LOGO_PIXELS, D-057).
MAX_PIXELS = 40_000_000


class ImageTooLarge(ValueError):
    """Image écartée avant tout décodage : trop de points pour la mémoire du serveur."""


UNREADABLE = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)


def _for_paper(logo: Image.Image) -> Image.Image:
    """Logo lisible sur une page blanche (D-459). Lettres claires sur fond transparent, il est fait
    pour le fond noir de l'application et sortait blanc sur blanc : ses clairs et ses sombres
    s'inversent, ses couleurs restent. Un logo sombre, ou qui a son propre fond, ne change pas."""
    if logo.mode != "RGBA":
        return logo
    red, green, blue, alpha = logo.split()
    own_ground = alpha.histogram()[0] * 4 < logo.width * logo.height
    shades = logo.convert("L").histogram(alpha)  # points visibles seulement, du noir au blanc
    if own_ground or sum(shades[200:]) <= sum(shades[:80]):
        return logo
    # Chaque couleur garde ses écarts entre rouge, vert et bleu ; sa clarté passe à l'opposé.
    lightest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    darkest = ImageChops.darker(ImageChops.darker(red, green), blue)
    room = ImageChops.invert(lightest)
    bands = [
        ImageChops.subtract(ImageChops.add(band, room), darkest) for band in (red, green, blue)
    ]
    return Image.merge("RGBA", (*bands, alpha))


def _reduced(stream, *, longest: int, transparent: bool, max_pixels: int) -> tuple[bytes, int, int]:
    """Image réduite (JPEG, ou PNG qui garde la transparence) et ses dimensions.

    Seuls JPEG, PNG et WebP sont essayés, comme à l'envoi : aucun autre décodeur de Pillow n'est
    exposé. Lève une erreur de ``UNREADABLE`` si l'image ne peut pas être lue.
    """
    with Image.open(stream, formats=list(IMAGES)) as image:
        if image.width * image.height > max_pixels:
            raise ImageTooLarge(f"{image.width} × {image.height} points")
        image.draft("RGB", (longest, longest))  # JPEG : décodé directement plus petit
        keeps_alpha = transparent and (
            image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
        )
        picture = image.convert("RGBA" if keeps_alpha else "RGB")
    picture.thumbnail((longest, longest))
    buffer = io.BytesIO()
    if transparent:
        _for_paper(picture).save(buffer, format="PNG")
    else:
        picture.save(buffer, format="JPEG", quality=PHOTO_QUALITY)
    return buffer.getvalue(), picture.width, picture.height


def _unreadable(what: str, error: Exception) -> None:
    logger.warning(
        "Rapport PDF : image illisible, laissée de côté (%s, %s).", what, type(error).__name__
    )


def _photo(attachment) -> tuple[bytes, int, int] | None:
    try:
        with attachment.file.open("rb") as stream:
            return _reduced(
                stream, longest=PHOTO_LONGEST_SIDE, transparent=False, max_pixels=MAX_PIXELS
            )
    except UNREADABLE as error:
        _unreadable(f"photo de la pièce jointe {attachment.pk}", error)
        return None


@functools.lru_cache(maxsize=2)
def _logo(name: str) -> bytes:
    """Logo réduit, gardé en mémoire par nom de fichier : décodé une fois par processus, pas à
    chaque rapport. Un nouveau logo a toujours un nouveau nom (nom généré, D-029) ; une erreur
    n'est jamais gardée (``lru_cache`` ne retient que les résultats). Décodé dans le tour des
    photos (un décodage à la fois dans le conteneur, D-065, T1 D-157) : 16 millions de points
    au plus, il coûte autant qu'une grande photo."""
    with default_storage.open(name, "rb") as stream, photos.decoding_turn("logo"):
        logo, _, _ = _reduced(
            stream, longest=LOGO_LONGEST_SIDE, transparent=True, max_pixels=MAX_LOGO_PIXELS
        )
    return logo


def _company() -> tuple[str, bytes | None]:
    settings = current_settings()
    if settings is None:
        return "", None
    logo = None
    if settings.logo:
        try:
            logo = _logo(settings.logo.name)
        except UNREADABLE as error:
            _unreadable("logo", error)
        except ValidationError as error:
            if error.code != photos.BUSY:
                raise
            # Serveur occupé : le rapport sort sans logo ; le suivant réessaiera.
            logger.warning("Rapport PDF : serveur occupé, logo laissé de côté cette fois.")
    return settings.company_name, logo


def _hours(intervention, has_visits: bool):
    """Une ligne par jour et par intervenant (lignes actives), puis les totaux (D-055) ; les
    lignes ajoutées après le dernier passage ont leur propre ligne, marquée (F1, FR-016)."""
    entries = intervention.time_entries.filter(removed_at__isnull=True).select_related("worker")
    days: dict[tuple, list] = defaultdict(list)
    workers = {}
    for entry in entries:
        after = visits.added_after_last_visit(entry, has_visits)
        days[(entry.day, entry.worker_id, after)].append(entry)
        workers[entry.worker_id] = entry.worker
    rows = []
    totals: dict[int, int] = defaultdict(int)
    for day, worker_id, after in sorted(
        days, key=lambda key: (key[0], name_order(workers[key[1]]), key[2])
    ):
        found = days[(day, worker_id, after)]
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
                added_after=after,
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
        label = f"{attachment.get_label_display()} · " if attachment.label else ""
        caption = (
            f"Photo {number} · {label}ajoutée le {added:%d.%m.%Y} par "
            f"{attachment.uploaded_by.display_name}"
        )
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


def _visits(intervention) -> tuple[tuple[pdf.Visit, ...], bool]:
    """Passages dans l'ordre (FR-026) ; images lues avec les passages, en une requête. Et si
    le compte rendu a changé depuis le dernier passage (FR-016)."""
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
    return tuple(blocks), visits.report_changed_after(last, intervention.report)


def build(intervention, *, produced_at) -> pdf.Report:
    """Le rapport d'une intervention, établi à ``produced_at`` (heure de Zurich)."""
    company, logo = _company()
    passages, report_changed = _visits(intervention)
    has_visits = bool(passages)
    hours, hour_totals, hours_total = _hours(intervention, has_visits)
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
                added_after=visits.added_after_last_visit(line, has_visits),
            )
            for line in intervention.material_lines.filter(removed_at__isnull=True)
        ),
        report=intervention.report,
        photos=_photos(intervention),
        visits=passages,
        report_changed=report_changed,
    )
