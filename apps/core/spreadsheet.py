"""Tableurs de « Documents » et des chantiers (lot L5, rang 18, D-489, TM-103 ; D-694) : contrôlés
sans être ouverts comme classeurs.

.xlsx : une archive ZIP bornée d'après son répertoire (2 000 éléments, 300 Mo une fois ouverte),
dont « [Content_Types].xml » (1 Mo au plus, lu par defusedxml : ni DTD ni entités) déclare un
classeur Excel ordinaire ; refusée si elle porte des macros ou du contenu actif (projet VBA,
feuille de macros, type « macro », ActiveX, objet OLE intégré) ou un classeur binaire.
.xlsm, .xltm, .xlam et .xlsb : refusés. .xls (Excel 97-2003) : refusé, aucune bibliothèque du
projet ne sait y chercher des macros sans risque (question à JP, D-489). .csv : du texte en
UTF-8 (avec ou sans marque) ou en Windows-1252, sans caractère nul ni de contrôle.
Rien n'est extrait ni gardé en dehors du fichier envoyé.
"""

import codecs
import re
import zipfile
import zlib
from pathlib import PurePosixPath

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from django.core.exceptions import ValidationError

from .uploads import MEGABYTE, CheckedFile, safe_name
from .video import content_sha256

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV = "text/csv"
MAX_SIZE = 20 * MEGABYTE
MAX_MEMBERS = 2_000
MAX_UNZIPPED = 300 * MEGABYTE
MAX_TYPES = MEGABYTE
# Seules méthodes de compression qu'Excel et LibreOffice écrivent (stocké, deflate).
PLAIN_METHODS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
SUFFIXES = frozenset({".xlsx", ".csv", ".xls", ".xlsm", ".xltm", ".xlam", ".xlsb"})
WITH_MACROS = frozenset({".xlsm", ".xltm", ".xlam", ".xlsb"})
TYPES = "[Content_Types].xml"
SHEET_MAIN = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
# Types déclarés et éléments qui portent des macros ou du contenu actif.
ACTIVE_TYPES = ("macro", "vbaproject", "activex", "oleobject")
ACTIVE_PARTS = ("xl/macrosheets/", "xl/activex/", "xl/embeddings/")
# Caractères de contrôle refusés dans un CSV (tabulation et fins de ligne admises).
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
OLD_EXCEL = (
    "« {name} » est un ancien classeur Excel (.xls), que Fildeau ne sait pas contrôler. "
    "Dans Excel, enregistrez-le en « Classeur Excel (.xlsx) » ou en CSV, puis "
    "envoyez-le de nouveau."
)
SAVE_AS_XLSX = (
    "Dans Excel, enregistrez-le en « Classeur Excel (.xlsx) », puis envoyez-le de nouveau."
)


def _broken(name: str) -> ValidationError:
    return ValidationError(
        f"« {name} » ne s'ouvre pas comme un classeur Excel (.xlsx) : il est peut-être abîmé "
        f"ou protégé par un mot de passe. {SAVE_AS_XLSX}"
    )


def _active(name: str) -> ValidationError:
    return ValidationError(
        f"« {name} » contient des macros ou du contenu actif : Fildeau ne garde que les "
        f"classeurs ordinaires. {SAVE_AS_XLSX}"
    )


def is_spreadsheet_name(name: str) -> bool:
    return PurePosixPath(safe_name(name).lower()).suffix in SUFFIXES


def _declared_types(raw: bytes, name: str) -> set[str]:
    try:
        root = ElementTree.fromstring(raw, forbid_dtd=True)
    except DefusedXmlException, ElementTree.ParseError:
        raise _broken(name) from None
    return {
        (element.get("ContentType") or "").strip().lower()
        for element in root.iter()
        if element.tag.endswith(("}Default", "}Override"))
    }


def _check_xlsx(uploaded, name: str) -> None:
    uploaded.seek(0)
    if uploaded.read(4) != b"PK\x03\x04":
        raise _broken(name)
    uploaded.seek(0)
    try:
        with zipfile.ZipFile(uploaded) as archive:
            members = archive.infolist()
            if len(members) > MAX_MEMBERS or sum(m.file_size for m in members) > MAX_UNZIPPED:
                raise ValidationError(
                    f"« {name} » est trop gros une fois ouvert : gardez moins de lignes ou de "
                    "feuilles, ou partagez-le en plusieurs fichiers."
                )
            parts = [member.filename.lower() for member in members]
            if (
                any("vbaproject" in part or part.startswith(ACTIVE_PARTS) for part in parts)
                or "xl/workbook.bin" in parts
            ):
                raise _active(name)
            if any(member.compress_type not in PLAIN_METHODS for member in members):
                # LZMA, bzip2 ou zstd : Excel n'en écrit pas, et leurs erreurs ne sont pas celles
                # de zlib (revue GStack du lot L5, TM-103) ; refus avant toute lecture.
                raise _broken(name)
            info = archive.getinfo(TYPES)
            if info.file_size > MAX_TYPES:
                raise _broken(name)
            with archive.open(info) as handle:
                raw = handle.read(MAX_TYPES + 1)
    except (
        zipfile.BadZipFile,
        zlib.error,
        KeyError,
        OSError,
        EOFError,
        ValueError,
        RuntimeError,  # élément chiffré
        NotImplementedError,  # méthode de compression inconnue
    ):
        raise _broken(name) from None
    finally:
        uploaded.seek(0)
    if len(raw) > MAX_TYPES:
        raise _broken(name)
    declared = _declared_types(raw, name)
    if any(marker in kind for kind in declared for marker in ACTIVE_TYPES):
        raise _active(name)
    if SHEET_MAIN not in declared:
        raise _broken(name)


def _is_text(uploaded, encoding: str) -> bool:
    decoder = codecs.getincrementaldecoder(encoding)()
    try:
        for chunk in uploaded.chunks():
            if CONTROL.search(decoder.decode(chunk)):
                return False
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    return True


def _check_csv(uploaded, name: str) -> None:
    if not (_is_text(uploaded, "utf-8-sig") or _is_text(uploaded, "cp1252")):
        raise ValidationError(
            f"« {name} » n'est pas un fichier CSV lisible : dans Excel, enregistrez-le en "
            "« CSV UTF-8 » ou en « Classeur Excel (.xlsx) », puis envoyez-le de nouveau."
        )
    uploaded.seek(0)


def check(uploaded) -> CheckedFile:
    """Tableur accepté (.xlsx ou CSV), ou ValidationError en français simple."""
    name = safe_name(uploaded.name)
    suffix = PurePosixPath(name.lower()).suffix
    if suffix in WITH_MACROS:
        raise ValidationError(
            f"« {name} » est un classeur Excel avec macros ou en binaire. {SAVE_AS_XLSX}"
        )
    if suffix == ".xls":
        raise ValidationError(OLD_EXCEL.format(name=name))
    kind = CSV if suffix == ".csv" else XLSX
    size = uploaded.size or 0
    if size == 0:
        raise ValidationError(f"Le fichier « {name} » est vide.")
    if size > MAX_SIZE:
        raise ValidationError(
            f"Le tableur « {name} » dépasse 20 Mo : séparez-le en plusieurs fichiers."
        )
    if kind == CSV:
        _check_csv(uploaded, name)
    else:
        _check_xlsx(uploaded, name)
    return CheckedFile(kind, size, content_sha256(uploaded), name)
