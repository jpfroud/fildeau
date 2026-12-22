"""Octets de vidéos MP4 et MOV fictives pour les tests (research.md R4).

Une vidéo est une suite de boîtes : taille sur 4 octets, type sur 4 caractères, contenu.
Ces octets ont la structure d'un fichier réel (``ftyp``, ``moov``, ``mdat``) sans image : le
contrôle ne décode rien. La vraie vidéo lue par le navigateur est dans ``tests/files/``.
"""

import struct

from django.core.files.uploadedfile import SimpleUploadedFile


def box(kind: bytes, content: bytes = b"", *, size: int | None = None) -> bytes:
    """Boîte de premier niveau ; ``size`` force la taille annoncée (1 : sur 8 octets)."""
    if size == 1:
        return struct.pack(">I4sQ", 1, kind, 16 + len(content)) + content
    declared = 8 + len(content) if size is None else size
    return struct.pack(">I4s", declared, kind) + content


def ftyp(brand: bytes = b"isom") -> bytes:
    return box(b"ftyp", brand + b"\x00\x00\x02\x00" + brand + b"mp41")


def mp4(brand: bytes = b"isom", *, moov_last=False, data=b"\x00" * 64) -> bytes:
    """MP4 minimal : ``ftyp``, ``moov`` (au début ou à la fin) et ``mdat``."""
    moov = box(b"moov", box(b"mvhd", b"\x00" * 100))
    mdat = box(b"mdat", data)
    return ftyp(brand) + (mdat + moov if moov_last else moov + mdat)


def mov() -> bytes:
    return mp4(b"qt  ")


def fragmented() -> bytes:
    """MP4 découpé en fragments (``moof`` puis ``mdat``), comme un enregistrement en direct."""
    moov = box(b"moov", box(b"mvex", b"\x00" * 32))
    fragment = box(b"moof", box(b"mfhd", b"\x00" * 8)) + box(b"mdat", b"\x00" * 32)
    return ftyp(b"iso6") + moov + fragment + fragment


def upload(content: bytes, name: str = "visite.mp4", declared="video/mp4") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type=declared)
