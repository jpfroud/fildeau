"""Fichiers fictifs pour les tests : PDF minimal et images produites par Pillow."""

import io
import struct
import zlib

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp", "GIF": "image/gif"}


def pdf(name="bon.pdf", content=PDF, declared="application/pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type=declared)


def image_bytes(fmt="PNG", size=(8, 8)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, format=fmt)
    return buffer.getvalue()


def image(name="photo.png", fmt="PNG", size=(8, 8), declared=None) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, image_bytes(fmt, size), content_type=declared or FORMATS[fmt])


def png_header(width: int, height: int) -> bytes:
    """PNG réduit à son en-tête : il annonce des dimensions sans contenir les points."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IEND", b"")


def jpeg_header(
    width: int, height: int, *, mode="RGB", progressive=False, interleaved=True
) -> bytes:
    """Petit JPEG dont l'en-tête (SOF) annonce d'autres dimensions : quelques centaines d'octets,
    jamais décodés en entier (revue de sécurité de L6, M1 ; aucun gros fichier dans Git).

    ``interleaved=False`` : le premier balayage (SOS) ne couvre plus que la première composante,
    comme dans un JPEG non entrelacé (revue de la PR 14)."""
    buffer = io.BytesIO()
    Image.new(mode, (16, 16)).save(buffer, format="JPEG", progressive=progressive)
    data = bytearray(buffer.getvalue())
    offset, patched = 2, False  # après SOI ; chaque segment : FF, marqueur, longueur sur 2 octets
    while offset + 4 <= len(data):
        marker = data[offset + 1]
        (length,) = struct.unpack_from(">H", data, offset + 2)
        if marker in (0xC0, 0xC1, 0xC2):
            struct.pack_into(">HH", data, offset + 5, height, width)
            patched = True
        elif marker == 0xDA:
            if not interleaved:
                # Ns, puis composante et tables de chacune, puis Ss, Se et Ah/Al : on garde la
                # première composante. Les données qui suivent ne sont jamais décodées.
                scan = data[offset + 4 : offset + 2 + length]
                kept = bytes([1]) + scan[1:3] + scan[-3:]
                data[offset + 2 : offset + 2 + length] = struct.pack(">H", 2 + len(kept)) + kept
            break
        offset += 2 + length
    assert patched, "en-tête SOF introuvable"
    return bytes(data)


def png_announcing(width: int, height: int, *, mode="RGB", transparency=None) -> bytes:
    """Vrai petit PNG (16 × 16) dont l'en-tête (IHDR) annonce d'autres dimensions : quelques
    centaines d'octets, jamais décodés (revue de la PR 14 ; aucun gros fichier dans Git)."""
    buffer = io.BytesIO()
    options = {} if transparency is None else {"transparency": transparency}
    Image.new(mode, (16, 16)).save(buffer, format="PNG", **options)
    data = bytearray(buffer.getvalue())
    # Signature (8 octets), puis le bloc IHDR : longueur, type, largeur, hauteur… et son CRC.
    struct.pack_into(">II", data, 16, width, height)
    struct.pack_into(">I", data, 29, zlib.crc32(data[12:29]))
    return bytes(data)


def webp_announcing(width: int, height: int, *, alpha=False) -> bytes:
    """Vrai petit WebP sans perte (16 × 16) dont l'en-tête (VP8L) annonce d'autres dimensions :
    quelques dizaines d'octets, jamais décodés (revue de la PR 14)."""
    buffer = io.BytesIO()
    Image.new("RGBA" if alpha else "RGB", (16, 16)).save(buffer, format="WEBP", lossless=True)
    data = bytearray(buffer.getvalue())
    assert b"VP8X" not in data, "WebP étendu : dimensions aussi dans VP8X"
    # Bloc VP8L : type et taille (8 octets), signature 0x2F, puis 32 bits : largeur - 1 et
    # hauteur - 1 sur 14 bits chacune, transparence et version.
    offset = data.index(b"VP8L") + 9
    (bits,) = struct.unpack_from("<I", data, offset)
    bits = (bits & 0xF000_0000) | (width - 1) | ((height - 1) << 14)
    struct.pack_into("<I", data, offset, bits)
    return bytes(data)


def big_pdf(megabytes=21) -> SimpleUploadedFile:
    return pdf("gros.pdf", PDF + b"0" * (megabytes * 1024 * 1024))


def stored_files(root) -> list:
    """Fichiers présents sous MEDIA_ROOT (chemins relatifs)."""
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
