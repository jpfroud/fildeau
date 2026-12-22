"""Types de fichiers de la rubrique « Documents » (lot F8 ; D-286, R4).

Une seule table pour la contrainte de la base, le formulaire, le contrôle et le nom généré :
PDF et images comme les pièces jointes de la V1 (20 Mo), vidéos MP4 et MOV (50 Mo, D-104),
tableurs .xlsx et CSV (20 Mo, lot L5, rang 18, D-489 : au bureau seulement, contrôlés par
``spreadsheet``).
``core.uploads.EXTENSIONS`` ne change pas : il fixe aussi les contraintes des pièces jointes et
des documents des chantiers (revue technique, R3).
"""

import uuid
from dataclasses import dataclass

from django.utils import timezone

from apps.core.uploads import MEGABYTE, PDF
from apps.core.video import EXTENSIONS as VIDEO_TYPES
from apps.core.video import MAX_TOTAL_SIZE as MAX_TOTAL_SIZE  # règle partagée, réexportée
from apps.core.video import MOV, MP4, VIDEO_MAX_SIZE

FOLDER = "documents"
JPEG = "image/jpeg"
PNG = "image/png"
WEBP = "image/webp"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV = "text/csv"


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
    MP4: FileType(VIDEO_TYPES[MP4], VIDEO_MAX_SIZE, "vidéo"),
    MOV: FileType(VIDEO_TYPES[MOV], VIDEO_MAX_SIZE, "vidéo"),
    XLSX: FileType((".xlsx",), 20 * MEGABYTE, "tableur"),
    CSV: FileType((".csv",), 20 * MEGABYTE, "tableur"),
}
VIDEOS = frozenset({MP4, MOV})
IMAGES = frozenset({JPEG, PNG, WEBP})
# Tableurs (D-489) : au bureau seulement, jamais un plan, toujours téléchargés (jamais affichés).
SPREADSHEETS = frozenset({XLSX, CSV})
DOCUMENT_MAX_SIZE = CONTENT_TYPES[PDF].max_size
# Envoi de plusieurs fichiers : 10 au plus (comme la V1) ; 200 Mo en tout, règle du socle
# partagée avec les groupes (``core.video.MAX_TOTAL_SIZE``, lot L7, D-518).
MAX_FILES = 10
# Choix proposés par le sélecteur de fichiers (types et extensions) ; le contenu décide.
ACCEPT = ",".join(
    [*CONTENT_TYPES, *(ext for kind in CONTENT_TYPES.values() for ext in kind.extensions)]
)


def generated_name(content_type: str) -> str:
    """Chemin sous MEDIA_ROOT : ``documents/<année>/<aléatoire><extension du type reconnu>``,
    jamais le nom envoyé."""
    extension = CONTENT_TYPES[content_type].extensions[0]
    return f"{FOLDER}/{timezone.localdate():%Y}/{uuid.uuid4().hex}{extension}"
