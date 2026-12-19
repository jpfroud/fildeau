"""Vidéos de la rubrique « Documents » (lot F8 ; R4, D-104) : structure vérifiée, rien n'est
décodé.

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

from apps.core.uploads import CheckedFile, safe_name

from .files import CONTENT_TYPES, MOV, MP4, VIDEO_MAX_SIZE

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


def _sha256(uploaded) -> str:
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
        raise ValidationError(f"La vidéo « {name} » dépasse 50 Mo.")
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
    if PurePosixPath(name.lower()).suffix not in CONTENT_TYPES[kind].extensions:
        expected = "MP4" if kind == MP4 else "MOV"
        raise ValidationError(
            f"Le nom du fichier « {name} » ne correspond pas à son contenu (vidéo {expected}) : "
            "vérifiez le fichier choisi."
        )
    return CheckedFile(kind, size, _sha256(uploaded), name)
