"""Image gardée telle quelle, sans ce que l'appareil y a noté (D-026, D-554).

Un document photographié reste lisible au point près : rien n'est décodé ni recompressé, des
blocs entiers du fichier sont retirés. Restent ceux qui servent à l'afficher (points, palette,
transparence, profil de couleur, animation) et l'orientation, seule dans un bloc neuf. Partent la
position, la date, le modèle du téléphone, les textes, les vignettes, et ce que certains
téléphones rangent après l'image : une seconde image (contraste étendu) ou une courte vidéo.

Une photo de chantier ou d'intervention n'en a pas besoin : elle est réenregistrée sans ces
informations (``apps.interventions.photos``, D-038).
"""

import re
import struct
import zlib

ORIENTATION = 0x0112
SHORT = 3
EXIF = b"Exif\0\0"
# Début d'un bloc EXIF : l'orientation est dans la première table, juste après l'en-tête.
EXIF_READ = 64 * 1024
PIECE = 1024 * 1024
# Une image ordinaire de 20 Mo compte au plus quelques milliers de blocs.
MAX_BLOCKS = 100_000

# JPEG : marqueurs APP0 à APP15 et commentaire (COM). Gardés : l'en-tête JFIF, le profil de
# couleur et la transformation de couleur d'Adobe ; tout autre bloc de ces marqueurs part.
START_OF_IMAGE, END_OF_IMAGE, START_OF_SCAN, COMMENT = 0xD8, 0xD9, 0xDA, 0xFE
APP0, APP1, APP15 = 0xE0, 0xE1, 0xEF
KEPT_APPS = {0xE0: b"JFIF\0", 0xE2: b"ICC_PROFILE\0", 0xEE: b"Adobe"}
WITHOUT_LENGTH = frozenset({0x01, *range(0xD0, 0xD8)})
# Marqueur suivant ; dans les points, FF 00 et les reprises (FF D0 à FF D7) n'en sont pas un.
NEXT_MARKER = re.compile(rb"\xff[\x01-\xfe]")
END_OF_POINTS = re.compile(rb"\xff[\x01-\xcf\xd8-\xfe]")

# PNG : blocs facultatifs qui changent l'affichage ; ceux dont le nom commence par une majuscule
# sont nécessaires au décodage. Les autres partent (textes, date, blocs propres à un appareil).
KEPT_CHUNKS = frozenset(
    b"tRNS cHRM gAMA iCCP sBIT sRGB cICP mDCV mDCv cLLI cLLi bKGD hIST pHYs sPLT".split()
    + b"acTL fcTL fdAT".split()
)

# WebP : blocs de l'image ; EXIF, XMP et tout autre partent. VP8X annonce ce que contient le
# fichier : deux de ses bits disent s'il y a un bloc EXIF ou XMP.
KEPT_WEBP = frozenset({b"ICCP", b"ANIM", b"ANMF", b"ALPH", b"VP8 ", b"VP8L"})
HAS_EXIF, HAS_XMP = 0x08, 0x04


class Damaged(Exception):
    """Fichier dont la suite des blocs ne se lit pas."""


def strip(uploaded, content_type: str) -> None:
    """Remplace le contenu de l'envoi, une image déjà reconnue, par le même sans ces
    informations ; ``Damaged`` si ses blocs ne se lisent pas."""
    size = uploaded.size
    try:
        kept = READERS[content_type](uploaded, size)
    except struct.error as error:  # fichier coupé au milieu d'un en-tête de bloc
        raise Damaged from error
    uploaded.size = _rewrite(uploaded, kept)


class _Kept(list):
    """Ce qui reste du fichier, dans l'ordre : morceaux de l'envoi (``range``) et octets neufs.
    Un morceau neuf n'est jamais plus long que celui qu'il remplace : le fichier se réécrit sur
    place."""

    def __init__(self):
        super().__init__()
        self.blocks = 0

    def keep(self, start: int, stop: int) -> None:
        self.blocks += 1
        if self and isinstance(self[-1], range) and self[-1].stop == start:
            start = self.pop().start
        self.append(range(start, stop))

    def drop(self) -> None:
        self.blocks += 1

    def orientation(self, start: int, stop: int, block: bytes) -> None:
        """Bloc neuf à la place de l'ancien ; un bloc aussi court ne contient rien d'autre."""
        if len(block) < stop - start:
            self.blocks += 1
            self.append(block)
        else:
            self.keep(start, stop)

    def check(self) -> None:
        if self.blocks > MAX_BLOCKS:
            raise Damaged


def _rewrite(file, kept: _Kept) -> int:
    at = 0
    for part in kept:
        if isinstance(part, bytes):
            file.seek(at)
            file.write(part)
            at += len(part)
            continue
        if part.start == at:  # déjà à sa place
            at = part.stop
            continue
        for start in range(part.start, part.stop, PIECE):
            file.seek(start)
            piece = file.read(min(PIECE, part.stop - start))
            file.seek(at)
            file.write(piece)
            at += len(piece)
    file.seek(at)
    file.truncate()
    file.flush()
    file.seek(0)
    return at


def _orientation(exif: bytes) -> int:
    """Orientation notée dans un bloc EXIF ; 1 (image droite) si elle manque ou ne se lit pas."""
    body = exif.removeprefix(EXIF)
    order = {b"II*\0": "<", b"MM\0*": ">"}.get(body[:4])
    if order is None:
        return 1
    try:
        (table,) = struct.unpack_from(order + "I", body, 4)
        (count,) = struct.unpack_from(order + "H", body, table)
        for entry in range(table + 2, table + 2 + 12 * count, 12):
            tag, kind, _number, value = struct.unpack_from(order + "HHIH", body, entry)
            if tag == ORIENTATION:
                return value if kind == SHORT and 1 <= value <= 8 else 1
    except struct.error:
        pass
    return 1


def _exif_with(orientation: int) -> bytes:
    """Bloc EXIF (sans son préfixe) qui ne dit que l'orientation."""
    return b"MM\0*" + struct.pack(">IHHHIHHI", 8, 1, ORIENTATION, SHORT, 1, orientation, 0, 0)


def _search(file, pattern: re.Pattern, at: int) -> int | None:
    """Position du marqueur suivant à partir de ``at``, ou None s'il n'y en a plus."""
    while True:
        file.seek(at)
        piece = file.read(PIECE)
        if found := pattern.search(piece):
            return at + found.start()
        if len(piece) < 2:
            return None
        at += len(piece) - 1  # un marqueur à cheval sur deux morceaux


def _jpeg(file, size: int) -> _Kept:
    kept = _Kept()
    kept.keep(0, 2)
    turned = False
    at = 2
    while True:
        kept.check()
        file.seek(at)
        head = file.read(4)
        if NEXT_MARKER.match(head) is None:  # remplissage, ou octets sans rôle : ils partent
            at = _search(file, NEXT_MARKER, at)
            if at is None:
                return kept  # image coupée après ses points : elle s'affiche en partie
            continue
        marker = head[1]
        if marker == END_OF_IMAGE:
            kept.keep(at, at + 2)
            return kept
        if marker in WITHOUT_LENGTH:
            kept.keep(at, at + 2)
            at += 2
            continue
        (length,) = struct.unpack_from(">H", head, 2)
        stop = at + 2 + length
        if marker == START_OF_IMAGE or length < 2 or stop > size:
            raise Damaged
        if marker == START_OF_SCAN:
            end = _search(file, END_OF_POINTS, stop)
            kept.keep(at, size if end is None else end)
            if end is None:
                return kept
            at = end
            continue
        if marker == COMMENT or APP0 <= marker <= APP15:
            body = file.read(min(length - 2, EXIF_READ))
            if marker in KEPT_APPS and body.startswith(KEPT_APPS[marker]):
                kept.keep(at, stop)
            elif marker == APP1 and body.startswith(EXIF) and not turned:
                orientation = _orientation(body)
                turned = orientation != 1
                if turned:
                    block = EXIF + _exif_with(orientation)
                    block = struct.pack(">BBH", 0xFF, APP1, len(block) + 2) + block
                    kept.orientation(at, stop, block)
                else:
                    kept.drop()
            else:
                kept.drop()
        else:
            kept.keep(at, stop)
        at = stop


def _png(file, size: int) -> _Kept:
    kept = _Kept()
    kept.keep(0, 8)
    at = 8
    kind = b""
    while kind != b"IEND":
        kept.check()
        file.seek(at)
        length, kind = struct.unpack(">I4s", file.read(8))
        stop = at + 12 + length  # longueur, nom, contenu, somme de contrôle
        if stop > size:
            raise Damaged
        if kind == b"eXIf":
            orientation = _orientation(file.read(min(length, EXIF_READ)))
            if orientation != 1:
                block = kind + _exif_with(orientation)
                block = struct.pack(">I", len(block) - 4) + block
                block += struct.pack(">I", zlib.crc32(block[4:]))
                kept.orientation(at, stop, block)
            else:
                kept.drop()
        elif kind in KEPT_CHUNKS or kind[:1].isupper():
            kept.keep(at, stop)
        else:
            kept.drop()
        at = stop
    return kept


def _webp(file, size: int) -> _Kept:
    file.seek(0)
    head = file.read(12)
    # Ce qui suit la taille annoncée n'est pas l'image.
    size = min(size, 8 + struct.unpack_from("<I", head, 4)[0])
    kept = _Kept()
    kept.append(head)
    announced = None  # rang et contenu du bloc VP8X, réécrit à la fin
    turned = False
    at = 12
    while at + 8 <= size:
        kept.check()
        file.seek(at)
        kind, length = struct.unpack("<4sI", file.read(8))
        if at + 8 + length > size:
            raise Damaged
        stop = min(at + 8 + length + length % 2, size)
        if kind == b"VP8X" and announced is None and length >= 1:
            announced = len(kept), file.read(length)
            kept.append(b"")
        elif kind == b"EXIF" and not turned:
            orientation = _orientation(file.read(min(length, EXIF_READ)))
            turned = orientation != 1
            if turned:
                block = _exif_with(orientation)
                block = struct.pack("<4sI", kind, len(block)) + block
                kept.orientation(at, stop, block)
            else:
                kept.drop()
        elif kind in KEPT_WEBP:
            kept.keep(at, stop)
        else:
            kept.drop()
        at = stop
    if announced is not None:
        index, body = announced
        flags = body[0] & ~(HAS_EXIF | HAS_XMP) | (HAS_EXIF if turned else 0)
        body = bytes([flags]) + body[1:]
        kept[index] = struct.pack("<4sI", b"VP8X", len(body)) + body + b"\0" * (len(body) % 2)
    total = sum(len(part) for part in kept)
    kept[0] = b"RIFF" + struct.pack("<I", total - 8) + b"WEBP"
    return kept


READERS = {"image/jpeg": _jpeg, "image/png": _png, "image/webp": _webp}
