"""Contrôle des fichiers envoyés : type reconnu sur le contenu, taille, nom (FR-026, D-026).

Le type annoncé par le navigateur et l'extension ne sont jamais crus : un PDF commence par
« %PDF- », une image est reconnue par Pillow. L'extension du nom doit correspondre au
contenu (une image nommée « bon.pdf » est refusée). Le fichier est enregistré sous un nom
généré ; le nom d'origine, assaini, ne sert qu'à l'affichage et au téléchargement.
"""

import hashlib
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import PurePosixPath

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404
from django.utils import timezone
from PIL import Image

from . import image_details

MEGABYTE = 1024 * 1024
PDF = "application/pdf"
IMAGES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
# Extensions admises pour chaque type, et celle des fichiers enregistrés.
EXTENSIONS = {
    PDF: (".pdf",),
    "image/jpeg": (".jpg", ".jpeg", ".jfif"),  # « .jfif » : photo enregistrée par Windows
    "image/png": (".png",),
    "image/webp": (".webp",),
}
NAME_LENGTH = 100
_FORBIDDEN_IN_NAMES = set('"<>:|?*')
# Code de l'erreur d'un type inconnu : une rubrique qui accepte d'autres types (vidéos) la
# remplace par son propre message sans chercher le texte (lot L7, revue R7, D-518).
UNKNOWN_TYPE = "unknown_type"
# Fichier trop lourd ; la page d'envoi d'un groupe le montre avant l'envoi (lot L7, D-516).
# Chaque refus dit quoi faire (R52-3, D-694).
TOO_LARGE_FILE = (
    "Le fichier « {name} » dépasse {limit} : réduisez-le, ou envoyez un PDF en plusieurs parties."
)
TOO_LARGE_IMAGE = "L'image « {name} » dépasse {limit} : choisissez-en une plus légère."


def size_attrs(max_size: int, *, images_only: bool = False) -> dict[str, str]:
    """La limite d'un champ de fichier et sa phrase, écrites dans le champ : la page refuse un
    fichier trop lourd dès le choix, avec les mots du serveur, qui refait le contrôle
    (core/field.js ; constats R49-5 et R49-6, D-845)."""
    text = TOO_LARGE_IMAGE if images_only else TOO_LARGE_FILE
    return {
        "data-max-file": str(max_size),
        "data-too-large-file": text.format(name="{name}", limit=f"{max_size // MEGABYTE} Mo"),
    }


# Une lettre Word ou semblable, reconnue à son nom : l'erreur la plus courante (R52-3, D-694).
TEXTS = frozenset({".doc", ".docx", ".docm", ".odt", ".rtf", ".pages"})
TEXT_ADVICE = (
    "« {name} » est un texte à modifier (Word ou semblable) : enregistrez-le en PDF, puis "
    "envoyez le PDF."
)
# Photos HEIC/HEIF de l'iPhone : reconnues pour expliquer quoi faire, jamais décodées (D-038).
# Les guillemets restent avec leur mot (R10-9).
HEIF_BRANDS = frozenset({b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"})
HEIF_ADVICE = (
    "«\u00a0{name}\u00a0» est une photo HEIC (format de l'iPhone), que Fildeau ne lit pas. "
    "Envoyez-la depuis le téléphone avec «\u00a0Choisir des photos\u00a0» : l'iPhone la convertit "
    "alors en JPEG. Ou réglez l'iPhone sur «\u00a0Le plus compatible\u00a0» "
    "(Réglages > Appareil photo > Formats)."
)


@dataclass(frozen=True)
class CheckedFile:
    content_type: str
    size: int
    sha256: str
    original_name: str

    @property
    def extension(self) -> str:
        return EXTENSIONS[self.content_type][0]


def image_type(image: Image.Image) -> str | None:
    """Type admis d'une image ouverte par Pillow, ou None. « MPO » : le JPEG d'un téléphone qui
    y range une seconde image (contraste étendu) ; la première est la photo (D-554)."""
    return IMAGES.get("JPEG" if image.format == "MPO" else image.format)


def _sniff(uploaded, name: str, *, images_only: bool) -> str | None:
    """Type reconnu sur le contenu ; les images ne sont jamais décodées (en-têtes seulement)."""
    uploaded.seek(0)
    if not images_only and uploaded.read(5) == b"%PDF-":
        return PDF
    uploaded.seek(0)
    too_large = ValidationError(f"L'image « {name} » est trop grande (dimensions).")
    try:
        # Seuls ces trois formats sont essayés : aucun autre décodeur de Pillow n'est exposé.
        with Image.open(uploaded, formats=list(IMAGES)) as image:
            # Au-delà de la limite de Pillow (environ 89 millions de points) : refusée. Pillow
            # le signale seulement par un avertissement ; ici, c'est un refus explicite.
            if image.width * image.height > Image.MAX_IMAGE_PIXELS:
                raise too_large
            found = image_type(image)
            image.verify()
    except Image.DecompressionBombError:
        raise too_large from None
    except ValidationError:
        raise
    except Exception:  # noqa: BLE001 — tout défaut de lecture : ce n'est pas une image admise.
        return None
    finally:
        uploaded.seek(0)
    return found


def _is_heif(uploaded) -> bool:
    """Boîte « ftyp » d'un fichier HEIF (octets 4 à 12), sans rien décoder."""
    uploaded.seek(0)
    head = uploaded.read(12)
    uploaded.seek(0)
    return head[4:8] == b"ftyp" and head[8:12] in HEIF_BRANDS


def _digest(uploaded) -> str:
    uploaded.seek(0)
    digest = hashlib.sha256()
    for chunk in uploaded.chunks():
        digest.update(chunk)
    uploaded.seek(0)
    return digest.hexdigest()


def safe_name(name: str) -> str:
    """Nom d'affichage sans chemin, caractères de contrôle ni guillemets, 100 caractères au plus."""
    base = str(name or "").replace("\\", "/").rsplit("/", 1)[-1]
    kept = "".join(
        char
        for char in base
        if not unicodedata.category(char).startswith("C") and char not in _FORBIDDEN_IN_NAMES
    )
    kept = " ".join(kept.split())
    stem, dot, extension = kept.rpartition(".")
    if not dot or not _looks_like_extension(extension):
        # Ce qui suit le dernier point n'est pas une extension (« 12.03 », long texte) : il
        # reste dans le nom, coupé comme lui, jamais plus long que NAME_LENGTH (revue F3).
        stem, extension = kept, ""
    stem = stem.strip(" .")[:NAME_LENGTH] or "document"
    return f"{stem}.{extension.lower()}" if extension else stem


def _looks_like_extension(text: str) -> bool:
    """1 à 5 lettres ou chiffres ASCII, dont une lettre au moins (« pdf », « jpeg », « mp4 ») ;
    « 03 » (une date) ou « version-2 » n'en sont pas."""
    return 1 <= len(text) <= 5 and text.isascii() and text.isalnum() and not text.isdigit()


def _with_extension(name: str, content_type: str) -> str:
    """Nom affiché avec l'extension du contenu : une extension fausse est remplacée, une
    extension absente (ou un nom qui n'en a pas l'air : « Bon du 12.03 ») est ajoutée."""
    stem, dot, extension = name.rpartition(".")
    if not dot or not _looks_like_extension(extension):
        stem = name
    return f"{stem[:NAME_LENGTH]}{EXTENSIONS[content_type][0]}"


def check_file(
    uploaded,
    *,
    max_size: int,
    images_only: bool = False,
    fix_extension: bool = False,
    strip_details: bool = False,
) -> CheckedFile:
    """Fichier accepté, ou ValidationError en français simple.

    ``fix_extension`` : pièce jointe d'un e-mail (spec 009) ; une extension absente ou fausse
    est remplacée dans le nom affiché par celle du contenu reconnu, au lieu d'un refus. Un
    envoi depuis l'application garde le refus : la personne a choisi un mauvais fichier.

    ``strip_details`` : à demander pour toute image qui sera enregistrée telle quelle ; la
    position et les informations du téléphone sont retirées de l'envoi, sans toucher à l'image
    (``image_details``, D-554 ; liste tenue par tests/test_stored_images.py).
    """
    name = safe_name(uploaded.name)
    size = uploaded.size or 0
    limit = f"{max_size // MEGABYTE} Mo"
    if size == 0:
        raise ValidationError(f"Le fichier « {name} » est vide.")
    if size > max_size:
        text = TOO_LARGE_IMAGE if images_only else TOO_LARGE_FILE
        raise ValidationError(text.format(name=name, limit=limit))
    content_type = _sniff(uploaded, name, images_only=images_only)
    if content_type is None:
        if _is_heif(uploaded):
            raise ValidationError(HEIF_ADVICE.format(name=name))
        if images_only:
            raise ValidationError(f"« {name} » n'est pas une image PNG, JPEG ou WebP.")
        if PurePosixPath(name.lower()).suffix in TEXTS:
            raise ValidationError(TEXT_ADVICE.format(name=name))
        raise ValidationError(
            f"Le fichier « {name} » n'est ni un PDF ni une image JPEG, PNG ou WebP.",
            code=UNKNOWN_TYPE,
        )
    if PurePosixPath(name.lower()).suffix not in EXTENSIONS[content_type]:
        if not fix_extension:
            raise ValidationError(
                f"Le nom du fichier « {name} » ne correspond pas à son contenu "
                f"({'PDF' if content_type == PDF else 'image'}) : vérifiez le fichier choisi."
            )
        name = _with_extension(name, content_type)
    if strip_details and content_type != PDF:
        try:
            image_details.strip(uploaded, content_type)
        except image_details.Damaged:
            raise ValidationError(
                f"L'image « {name} » est abîmée ou incomplète : reprenez-la ou choisissez-en "
                "une autre."
            ) from None
        size = uploaded.size
    return CheckedFile(content_type, size, _digest(uploaded), name)


def content_type_for(stored_name: str) -> str:
    """Type d'un fichier enregistré : son extension vient du contenu reconnu à l'envoi."""
    suffix = PurePosixPath(stored_name).suffix.lower()
    found = (kind for kind, suffixes in EXTENSIONS.items() if suffixes[0] == suffix)
    return next(found, "application/octet-stream")


def generated_name(folder: str, checked: CheckedFile, *, extension: str = "") -> str:
    """Chemin sous MEDIA_ROOT : dossier, année, nom aléatoire et extension du type reconnu
    (``extension`` : celle d'un type que la V1 ne connaît pas, une vidéo des groupes)."""
    suffix = extension or checked.extension
    return f"{folder}/{timezone.localdate():%Y}/{uuid.uuid4().hex}{suffix}"


def save_upload(name: str, uploaded) -> str:
    """Écrit le fichier sous ce nom généré ; un fichier à moitié écrit (disque plein) est effacé.

    Django n'efface pas un fichier dont l'écriture échoue en cours de route.
    """
    uploaded.seek(0)
    try:
        return default_storage.save(name, uploaded)
    except Exception:
        default_storage.delete(name)
        raise


def private_file(
    stored, *, content_type: str, filename: str, download: bool = False
) -> FileResponse:
    """Fichier servi après le contrôle des droits (pièces jointes, photos et documents des
    chantiers ; revue du plan F5, R5) : type reconnu à l'envoi, jamais deviné par le
    navigateur (``nosniff``), jamais gardé en cache (``no-store``) ; 404 s'il manque.
    ``download`` : enregistré sous son nom au lieu d'être affiché (« Télécharger »)."""
    try:
        handle = stored.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    response = FileResponse(
        handle, content_type=content_type, filename=filename, as_attachment=download
    )
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
