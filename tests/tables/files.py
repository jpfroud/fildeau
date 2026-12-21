"""Fichiers fictifs d'import construits en mémoire (US6, T031) : .xlsx par openpyxl, CSV en
UTF-8 avec ou sans marque ou en Windows-1252, séparés par « ; » ou « , ». Aucun fichier
binaire dans Git ; la recette au kit écrit les mêmes fichiers dans .local/recette-look/."""

import csv
import io

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook


def xlsx(rows, *, title="Import") -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = title
    for row in rows:
        sheet.append(list(row))
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def csv_bytes(rows, *, encoding="utf-8-sig", separator=";") -> bytes:
    out = io.StringIO(newline="")
    writer = csv.writer(out, delimiter=separator, lineterminator="\r\n")
    for row in rows:
        writer.writerow(["" if value is None else value for value in row])
    return out.getvalue().encode(encoding)


def upload(content: bytes, name="import.xlsx") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type="application/octet-stream")
