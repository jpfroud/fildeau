"""Vidéos (lot F8 ; R4, D-104) : structure vérifiée, rien n'est décodé. Partagé par
« Documents » et les groupes de discussion (lot L7, spec 012, D-510).

Le MP4 et le MOV sont des suites de boîtes (format ISO de base) : une taille sur 4 octets (1 :
sur 8 octets à la suite ; 0 : jusqu'à la fin du fichier), un type de 4 caractères, puis le
contenu. Le contrôle lit seulement les en-têtes des boîtes de premier niveau, par sauts : la
première est « ftyp », avec une marque principale connue ; les tailles s'enchaînent exactement
jusqu'à la fin du fichier ; une description (« moov ») et des données (« mdat », ou des
fragments « moof ») existent. L'extension doit correspondre au format. Les photos HEIC de
l'iPhone (même structure, marques d'image) ne sont pas des vidéos : la V1 explique quoi en faire.
"""

import hashlib
import struct
from pathlib import PurePosixPath

from django.core.exceptions import ValidationError

from . import uploads
from .uploads import MEGABYTE, UNKNOWN_TYPE, CheckedFile, check_file, safe_name

MP4 = "video/mp4"
MOV = "video/quicktime"
# Extensions admises par type (la première est celle du fichier enregistré) et taille maximale
# (50 Mo, D-104) : les mêmes pour « Documents » et les groupes.
EXTENSIONS = {MP4: (".mp4", ".m4v"), MOV: (".mov",)}
VIDEO_EXTENSIONS = frozenset(EXTENSIONS[MP4] + EXTENSIONS[MOV])
VIDEO_MAX_SIZE = 50 * MEGABYTE
# Un envoi de plusieurs fichiers : 200 Mo en tout (sous les 220 Mo que le serveur web accepte
# par requête) ; même plafond et même message dans « Documents » et les groupes.
MAX_TOTAL_SIZE = 200 * MEGABYTE
TOO_LARGE = "200 Mo au plus par envoi : envoyez les fichiers en plusieurs fois."
UNKNOWN = (
    "Le fichier « {name} » n'est ni un PDF, ni une image JPEG, PNG ou WebP, ni une "
    "vidéo MP4 ou MOV."
)
TOO_LARGE_VIDEO = (
    "La vidéo « {name} » dépasse 50 Mo : raccourcissez-la, ou filmez en qualité plus basse."
)

MP4_BRANDS = frozenset(
    {b"isom", b"iso2", b"iso3", b"iso4", b"iso5", b"iso6", b"mp41", b"mp42", b"avc1", b"M4V "}
    | {b"dash", b"mmp4"}
)
MOV_BRANDS = frozenset({b"qt  "})
# Une vidéo courte a quelques boîtes (moins d'une dizaine ; quelques centaines si elle est
# découpée en fragments) : au-delà, le fichier est refusé plutôt que parcouru sans fin.
MAX_BOXES = 10_000
DATA_BOXES = frozenset({"mdat", "moof"})


def sniff(uploaded) -> str | None:
    """MP4 ou MOV d'après la première boîte (« ftyp » et sa marque), sinon None."""
    uploaded.seek(0)
    head = uploaded.read(12)
    uploaded.seek(0)
    if head[4:8] != b"ftyp":
        return None
    if head[8:12] in MP4_BRANDS:
        return MP4
    if head[8:12] in MOV_BRANDS:
        return MOV
    return None


def box_types(uploaded, size: int) -> set[str]:
    """Types des boîtes de premier niveau ; ValidationError si la suite des boîtes ne
    correspond pas exactement au fichier. Lit 8 ou 16 octets par boîte, jamais le contenu."""
    broken = ValidationError("broken")
    found: set[str] = set()
    offset = 0
    count = 0
    try:
        while offset < size:
            count += 1
            if count > MAX_BOXES:
                raise broken
            uploaded.seek(offset)
            header = uploaded.read(8)
            if len(header) < 8:
                raise broken
            length, kind = struct.unpack(">I4s", header)
            if not all(0x20 <= byte <= 0x7E for byte in kind):
                raise broken
            if length == 1:
                extended = uploaded.read(8)
                if len(extended) < 8:
                    raise broken
                (length,) = struct.unpack(">Q", extended)
                if length < 16:
                    raise broken
            elif length == 0:
                length = size - offset
            elif length < 8:
                raise broken
            if offset + length > size:
                raise broken
            if count == 1 and (kind != b"ftyp" or length < 16):
                raise broken
            found.add(kind.decode("ascii"))
            offset += length
    finally:
        uploaded.seek(0)
    return found


def content_sha256(uploaded) -> str:
    uploaded.seek(0)
    digest = hashlib.sha256()
    for chunk in uploaded.chunks():
        digest.update(chunk)
    uploaded.seek(0)
    return digest.hexdigest()


def check(uploaded) -> CheckedFile:
    """Vidéo acceptée, ou ValidationError en français simple."""
    name = safe_name(uploaded.name)
    size = uploaded.size or 0
    if size == 0:
        raise ValidationError(f"Le fichier « {name} » est vide.")
    if size > VIDEO_MAX_SIZE:
        raise ValidationError(TOO_LARGE_VIDEO.format(name=name))
    kind = sniff(uploaded)
    unreadable = ValidationError(
        f"« {name} » n'est pas une vidéo MP4 ou MOV que Fildeau sait lire : vérifiez le fichier."
    )
    if kind is None:
        raise unreadable
    try:
        found = box_types(uploaded, size)
    except ValidationError:
        raise unreadable from None
    if "moov" not in found or not found & DATA_BOXES:
        raise unreadable
    if PurePosixPath(name.lower()).suffix not in EXTENSIONS[kind]:
        expected = "MP4" if kind == MP4 else "MOV"
        raise ValidationError(
            f"Le nom du fichier « {name} » ne correspond pas à son contenu (vidéo {expected}) : "
            "vérifiez le fichier choisi."
        )
    return CheckedFile(kind, size, content_sha256(uploaded), name)


def is_video(uploaded) -> bool:
    """Aiguillage : une vidéo par son contenu, ou par un nom de vidéo (son contrôle explique
    alors pourquoi elle est refusée)."""
    name = safe_name(uploaded.name)
    return sniff(uploaded) is not None or PurePosixPath(name.lower()).suffix in VIDEO_EXTENSIONS


def check_upload(
    uploaded, *, max_size: int, unknown: str = UNKNOWN, strip_details: bool = False
) -> CheckedFile:
    """Fichier accepté : une vidéo par sa structure, sinon un PDF ou une image par la règle de
    la V1 (``max_size`` : sa taille maximale) ; un type inconnu reçoit le message ``unknown``
    (par défaut celui qui nomme les vidéos ; « Documents » nomme aussi les tableurs) ;
    ``strip_details`` : comme ``check_file``, une image rangée telle quelle perd le lieu et les
    détails du téléphone (D-554)."""
    if is_video(uploaded):
        return check(uploaded)
    try:
        return check_file(uploaded, max_size=max_size, strip_details=strip_details)
    except ValidationError as error:
        if error.code == UNKNOWN_TYPE:
            raise ValidationError(unknown.format(name=safe_name(uploaded.name))) from None
        raise


def size_attrs(max_size: int) -> dict[str, str]:
    """``uploads.size_attrs`` pour un champ qui prend aussi des vidéos et plusieurs fichiers."""
    choices = [*EXTENSIONS, *(ext for kind in EXTENSIONS.values() for ext in kind)]
    return {
        **uploads.size_attrs(max_size),
        "data-max-video": str(VIDEO_MAX_SIZE),
        "data-max-total": str(MAX_TOTAL_SIZE),
        "data-video-types": ",".join(choices),
        "data-too-large-video": TOO_LARGE_VIDEO,
        "data-too-large-total": TOO_LARGE,
    }


def check_total(sent) -> None:
    """200 Mo au plus pour tout l'envoi, avant de lire le moindre contenu."""
    if sum(uploaded.size or 0 for uploaded in sent) > MAX_TOTAL_SIZE:
        raise ValidationError(TOO_LARGE)


def extension(content_type: str) -> str:
    """Extension du nom enregistré d'une vidéo, d'après le type reconnu (jamais le nom envoyé)."""
    return EXTENSIONS[content_type][0]
