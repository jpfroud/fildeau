"""Fichiers servis par plages (lot F8 ; R5) : les fichiers de « Documents » et ceux des
groupes de discussion (lot L7, spec 012, D-510).

Safari et Chrome lisent une vidéo et y avancent en demandant des plages d'octets ; sans réponse
206, l'iPhone refuse de lire une vidéo. Une seule plage (`bytes=a-b`, `bytes=a-`, `bytes=-n`)
reçoit 206 ; une plage ouverte est servie par morceaux de 4 Mio au plus (le navigateur demande
la suite) ; une plage explicite est servie telle quelle, lue par blocs, jamais en entier en
mémoire ; une plage hors du fichier reçoit 416. Un en-tête mal formé, à plusieurs plages, aux
nombres de plus de 19 chiffres ou accompagné de `If-Range` est ignoré : le fichier entier (200).
Les droits sont contrôlés avant, par la vue, à chaque requête.
"""

import re

from django.http import Http404, HttpResponse, StreamingHttpResponse
from django.utils.http import content_disposition_header

OPEN_RANGE_LIMIT = 4 * 1024 * 1024
BLOCK = 64 * 1024
_RANGE = re.compile(r"bytes=(\d{0,19})-(\d{0,19})")


class Unsatisfiable(Exception):
    """Plage hors du fichier : 416."""


def requested_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Plage demandée (premier et dernier octet, compris), ou None pour le fichier entier."""
    match = _RANGE.fullmatch(header or "")
    if match is None:
        return None
    first, last = match.groups()
    if not first and not last:
        return None
    if size == 0:
        raise Unsatisfiable
    if not first:
        length = int(last)
        if length == 0:
            raise Unsatisfiable
        return max(0, size - length), size - 1
    start = int(first)
    if start >= size:
        raise Unsatisfiable
    if not last:
        return start, min(size - 1, start + OPEN_RANGE_LIMIT - 1)
    end = int(last)
    if end < start:
        return None
    return start, min(end, size - 1)


class _Blocks:
    """Octets ``start`` à ``start + length`` du fichier, par blocs de 64 Kio. Django appelle
    ``close`` à la fin de la réponse, même si elle n'a jamais commencé (client parti)."""

    def __init__(self, handle, start: int, length: int):
        self.handle = handle
        self.start = start
        self.length = length

    def __iter__(self):
        self.handle.seek(self.start)
        remaining = self.length
        while remaining > 0:
            chunk = self.handle.read(min(BLOCK, remaining))
            if not chunk:
                return
            remaining -= len(chunk)
            yield chunk

    def close(self):
        self.handle.close()


def response(request, stored, *, content_type: str, filename: str, download: bool = False):
    """Réponse 200, 206 ou 416 pour un fichier enregistré (``stored`` : un ``FieldFile``) ;
    404 s'il manque. ``HEAD`` : les mêmes en-têtes, sans corps."""
    try:
        size = stored.storage.size(stored.name)
    except FileNotFoundError, NotADirectoryError:
        raise Http404 from None
    header = None if request.headers.get("If-Range") else request.headers.get("Range")
    try:
        wanted = requested_range(header, size)
    except Unsatisfiable:
        answer = HttpResponse(status=416, content_type=content_type)
        answer["Content-Range"] = f"bytes */{size}"
        return _with_headers(answer, filename, download)
    start, end = wanted or (0, size - 1)
    length = max(0, end - start + 1)
    status = 206 if wanted else 200
    if request.method == "HEAD":
        answer = HttpResponse(status=status, content_type=content_type)
    else:
        try:
            handle = stored.storage.open(stored.name, "rb")
        except FileNotFoundError:
            raise Http404 from None
        answer = StreamingHttpResponse(
            _Blocks(handle, start, length), status=status, content_type=content_type
        )
    answer["Content-Length"] = str(length)
    if wanted:
        answer["Content-Range"] = f"bytes {start}-{end}/{size}"
    return _with_headers(answer, filename, download)


def _with_headers(answer, filename: str, download: bool):
    answer["Accept-Ranges"] = "bytes"
    # Jamais gardé en cache ni transformé (compressé) par un intermédiaire : les octets d'une
    # plage restent justes (revue technique).
    answer["Cache-Control"] = "no-store, no-transform"
    answer["X-Content-Type-Options"] = "nosniff"
    answer["Content-Disposition"] = content_disposition_header(
        as_attachment=download, filename=filename
    )
    return answer
