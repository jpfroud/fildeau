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


def big_pdf(megabytes=21) -> SimpleUploadedFile:
    return pdf("gros.pdf", PDF + b"0" * (megabytes * 1024 * 1024))


def stored_files(root) -> list:
    """Fichiers présents sous MEDIA_ROOT (chemins relatifs)."""
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
