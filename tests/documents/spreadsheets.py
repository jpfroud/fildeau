"""Tableurs fictifs pour les essais (lot L5, rang 18) : un classeur .xlsx fait par openpyxl,
puis transformé (macros, types déclarés, éléments), et des CSV. Aucun fichier réel."""

import io
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHEET_MAIN = b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
MACRO_MAIN = b"application/vnd.ms-excel.sheet.macroEnabled.main+xml"
WORD_MAIN = b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
# Début d'un fichier Office 97-2003 (conteneur OLE), comme un vieux .xls.
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504
# Entités XML en cascade : defusedxml les refuse avant de les déplier.
ENTITIES = (
    b'<?xml version="1.0"?><!DOCTYPE Types [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
    b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">&b;</Types>'
)


def workbook() -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.append(["Article", "Quantité"])
    sheet.append(["Raccord fictif", 3])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def rebuilt(
    content: bytes, *, add=None, drop=(), types=None, compression=zipfile.ZIP_DEFLATED
) -> bytes:
    """Le même classeur, avec des éléments ajoutés ou retirés, d'autres types déclarés ou une
    autre méthode de compression."""
    source = zipfile.ZipFile(io.BytesIO(content))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression) as target:
        for info in source.infolist():
            if info.filename in drop:
                continue
            data = source.read(info.filename)
            if info.filename == "[Content_Types].xml" and types is not None:
                data = types(data)
            target.writestr(info.filename, data)
        for name, data in (add or {}).items():
            target.writestr(name, data)
    return out.getvalue()


def declared(old: bytes, new: bytes):
    return lambda data: data.replace(old, new)


def upload(content: bytes, name="tarifs.xlsx", declared_type=XLSX) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type=declared_type)


def csv(text: str = "Article;Quantité\nRaccord fictif;3\n", name="articles.csv", encoding="utf-8"):
    return SimpleUploadedFile(name, text.encode(encoding), content_type="text/csv")
