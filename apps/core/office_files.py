"""Fichiers que range le bureau (D-286, D-489, D-694) : ceux de « Documents », et les plans et
documents d'un chantier. Mêmes types, mêmes tailles, mêmes refus : ce qu'une page accepte, l'autre
l'accepte aussi (recette du 22.12.2026, R52-1).

Une seule table pour les contraintes des deux tables, les formulaires et le contrôle : PDF et
images comme les pièces jointes de la V1 (20 Mo), vidéos MP4 et MOV (50 Mo, D-104), tableurs .xlsx
et CSV (20 Mo ; au bureau seulement, contrôlés par ``spreadsheet``). ``uploads.EXTENSIONS`` ne
change pas : il fixe aussi les contraintes des pièces jointes (revue technique du lot F8, R3).
"""

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db.models import Q

from . import spreadsheet, video
from .spreadsheet import CSV, XLSX
from .uploads import MEGABYTE, PDF, CheckedFile, safe_name
from .video import MOV, MP4, VIDEO_MAX_SIZE

JPEG = "image/jpeg"
PNG = "image/png"
WEBP = "image/webp"


@dataclass(frozen=True)
class FileType:
    """Extensions admises (la première est celle du fichier enregistré), taille maximale, et
    le mot qui le nomme dans un message."""

    extensions: tuple[str, ...]
    max_size: int
    label: str


CONTENT_TYPES = {
    PDF: FileType((".pdf",), 20 * MEGABYTE, "PDF"),
    JPEG: FileType((".jpg", ".jpeg"), 20 * MEGABYTE, "image"),
    PNG: FileType((".png",), 20 * MEGABYTE, "image"),
    WEBP: FileType((".webp",), 20 * MEGABYTE, "image"),
    MP4: FileType(video.EXTENSIONS[MP4], VIDEO_MAX_SIZE, "vidéo"),
    MOV: FileType(video.EXTENSIONS[MOV], VIDEO_MAX_SIZE, "vidéo"),
    XLSX: FileType((".xlsx",), spreadsheet.MAX_SIZE, "tableur"),
    CSV: FileType((".csv",), spreadsheet.MAX_SIZE, "tableur"),
}
VIDEOS = frozenset({MP4, MOV})
IMAGES = frozenset({JPEG, PNG, WEBP})
# Tableurs (D-489) : au bureau seulement, jamais un plan, toujours téléchargés (jamais affichés).
SPREADSHEETS = frozenset({XLSX, CSV})
DOCUMENT_MAX_SIZE = CONTENT_TYPES[PDF].max_size
# Envoi de plusieurs fichiers : 10 au plus (comme la V1) ; 200 Mo en tout, règle du socle
# partagée avec les groupes (``video.check_total``, lot L7, D-518).
MAX_FILES = 10
# Choix proposés par le sélecteur de fichiers (types et extensions) ; le contenu décide.
ACCEPT = ",".join(
    [*CONTENT_TYPES, *(ext for kind in CONTENT_TYPES.values() for ext in kind.extensions)]
)
# Une ligne, même au téléphone (R-63, D-409) : ce qui se choisit et la limite qu'on dépasse le plus
# souvent. Les autres limites sont dites par le message de refus.
HINT = "PDF, photo, tableur, ou vidéo de 50 Mo au plus."
# Un type inconnu nomme aussi les tableurs (lot L5, rang 18, D-489).
UNKNOWN = (
    "Le fichier « {name} » n'est ni un PDF, ni une image JPEG, PNG ou WebP, ni une "
    "vidéo MP4 ou MOV, ni un tableur .xlsx ou CSV."
)
VIDEO_NOT_PLAN = "Une vidéo n'est jamais un plan : décochez « C'est un plan »."
SPREADSHEET_NOT_PLAN = "Un tableur n'est jamais un plan : décochez « C'est un plan »."
SPREADSHEET_OFFICE_ONLY = (
    "Un tableur (Excel ou CSV) reste au bureau : choisissez « Bureau seulement »."
)


def size_valid() -> Q:
    """Taille selon le type, pour la contrainte de la base (D-286) : 20 Mo pour un PDF, une image
    ou un tableur, 50 Mo pour une vidéo."""
    allowed = Q()
    for content_type, kind in CONTENT_TYPES.items():
        allowed |= Q(content_type=content_type, size__lte=kind.max_size)
    return Q(size__gt=0) & allowed


def extension(content_type: str) -> str:
    """Extension du nom enregistré, d'après le type reconnu (jamais le nom envoyé)."""
    return CONTENT_TYPES[content_type].extensions[0]


def check(uploaded) -> CheckedFile:
    """Fichier accepté, ou ValidationError : un tableur par son nom (.xlsx, .csv et les formats
    refusés, ``spreadsheet``), sinon la règle du socle (vidéo par sa structure, sinon PDF ou image ;
    ``video.check_upload``), une image rangée sans le lieu ni les détails du téléphone (D-554)."""
    if spreadsheet.is_spreadsheet_name(safe_name(uploaded.name)):
        return spreadsheet.check(uploaded)
    return video.check_upload(
        uploaded, max_size=DOCUMENT_MAX_SIZE, unknown=UNKNOWN, strip_details=True
    )


def check_all(uploads) -> list[CheckedFile]:
    """Chaque fichier d'un envoi ; tous les refus à la fois, pour les corriger d'un coup. 200 Mo
    au plus en tout, avant de lire le moindre contenu."""
    video.check_total(uploads)
    checked, errors = [], []
    for uploaded in uploads:
        try:
            checked.append(check(uploaded))
        except ValidationError as error:
            errors.extend(error.messages)
    if errors:
        raise ValidationError(errors)
    return checked


def check_use(content_type: str, *, is_plan: bool, team_visible: bool) -> None:
    """Une vidéo ou un tableur n'est jamais un plan ; un tableur reste au bureau (D-489)."""
    if is_plan and content_type in VIDEOS:
        raise ValidationError(VIDEO_NOT_PLAN)
    if content_type in SPREADSHEETS:
        if team_visible:
            raise ValidationError(SPREADSHEET_OFFICE_ONLY)
        if is_plan:
            raise ValidationError(SPREADSHEET_NOT_PLAN)
