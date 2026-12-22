"""Fichiers des messages (D-234, research.md R5, TM-036) : les contrôles des pièces jointes de la
V1, puis la chaîne des photos du terrain ; les vidéos avec les règles de « Documents » (lot L7,
D-510 : règle partagée ``core.video``, D-518).

1. ``check_all`` : 200 Mo au plus par envoi ; chaque fichier reconnu sur son contenu (PDF, ou
   image JPEG, PNG, WebP dont l'en-tête est lu sans rien décoder ; vidéo MP4 ou MOV dont la
   structure est vérifiée), extension cohérente, 20 Mo au plus (50 Mo pour une vidéo), conseil
   pour le HEIC.
2. ``prepare`` : une photo est réduite (tournée, 2048 px, JPEG sans métadonnées, un décodage à
   la fois) ; un PDF ou une vidéo est gardé tel quel. Appelé seulement après les contrôles
   (D-065).
3. ``write`` : écriture sous ``discussions/<année>/<nom aléatoire>`` ; un échec efface les
   fichiers de cet envoi déjà écrits. ``delete_after_commit`` : effacement d'un message retiré,
   seulement si sa transaction aboutit.
"""

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction

from apps.core import video
from apps.core.uploads import PDF, CheckedFile, generated_name, save_upload
from apps.interventions import photos
from apps.interventions.models import MAX_ATTACHMENT_SIZE

from .models import MAX_FILES, VIDEOS

FOLDER = "discussions"
TOO_MANY = f"Joignez {MAX_FILES} fichiers au plus par message."


@dataclass(frozen=True)
class Prepared:
    """Fichier prêt à écrire : la photo réduite ou le PDF reçu, et sa description contrôlée."""

    content: object
    checked: CheckedFile


def check(uploaded) -> CheckedFile:
    """Contrôle d'une vidéo (structure, 50 Mo) ou d'une pièce jointe de la V1 ; pour une image,
    son en-tête aussi."""
    checked = video.check_upload(uploaded, max_size=MAX_ATTACHMENT_SIZE)
    if checked.content_type != PDF and checked.content_type not in VIDEOS:
        checked = photos.check(uploaded)  # dimensions annoncées, rien n'est décodé
    return checked


def check_all(uploads) -> list[CheckedFile]:
    """Chaque fichier contrôlé ; tous les refus d'un coup, dans l'ordre des fichiers."""
    if len(uploads) > MAX_FILES:
        raise ValidationError(TOO_MANY)
    video.check_total(uploads)  # 200 Mo en tout, avant de lire le moindre contenu
    checked, errors = [], []
    for uploaded in uploads:
        try:
            checked.append(check(uploaded))
        except ValidationError as error:
            errors.extend(error.messages)
    if errors:
        raise ValidationError(errors)
    return checked


def prepare(uploads, checked: list[CheckedFile]) -> list[Prepared]:
    """Photos réduites, PDF et vidéos tels quels ; serveur occupé : les photos suivantes
    n'attendent pas."""
    prepared = []
    for uploaded, found in zip(uploads, checked, strict=True):
        if found.content_type == PDF or found.content_type in VIDEOS:
            prepared.append(Prepared(uploaded, found))
        else:
            reduced = photos.reduce(uploaded)
            prepared.append(Prepared(reduced.as_file(), reduced.checked))
    return prepared


def write(prepared: list[Prepared]) -> list[tuple[str, CheckedFile]]:
    """Fichiers écrits sous un nom tiré au hasard ; un échec efface ceux déjà écrits."""
    written: list[tuple[str, CheckedFile]] = []
    try:
        for item in prepared:
            name = save_upload(_stored_name(item.checked), item.content)
            written.append((name, item.checked))
    except Exception:
        delete([name for name, _ in written])
        raise
    return written


def _stored_name(checked: CheckedFile) -> str:
    """Nom tiré au hasard ; l'extension d'une vidéo vient de son type reconnu (revue Q1)."""
    kind = checked.content_type
    return generated_name(
        FOLDER, checked, extension=video.extension(kind) if kind in VIDEOS else ""
    )


def delete(names) -> None:
    for name in names:
        default_storage.delete(name)


def delete_after_commit(names) -> None:
    """Effacés une fois la transaction validée ; rien n'est effacé si elle échoue."""
    names = list(names)
    if names:
        transaction.on_commit(lambda: delete(names))
