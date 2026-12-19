"""Fichiers servis par plages (lot F8 ; research.md R5, contracts/routes.md `documents:file`).

L'iPhone lit une vidéo par plages d'octets ; sans 206, il refuse de la lire.
"""

from types import SimpleNamespace

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import Http404
from django.test import RequestFactory

from apps.documents import ranges

CONTENT = bytes(range(256)) * 40  # 10 240 octets fictifs
SIZE = len(CONTENT)


@pytest.fixture
def stored():
    name = default_storage.save("documents/2026/essai.mp4", ContentFile(CONTENT))
    return SimpleNamespace(storage=default_storage, name=name)


def _get(stored, header=None, *, method="get", if_range=None, download=False):
    extra = {}
    if header is not None:
        extra["HTTP_RANGE"] = header
    if if_range is not None:
        extra["HTTP_IF_RANGE"] = if_range
    request = getattr(RequestFactory(), method)("/documents/1/fichier/", **extra)
    return ranges.response(
        request, stored, content_type="video/mp4", filename="Visite été.mp4", download=download
    )


def _body(response) -> bytes:
    return b"".join(response.streaming_content)


def test_without_range_the_whole_file_with_its_headers(stored):
    response = _get(stored)
    assert response.status_code == 200
    assert _body(response) == CONTENT
    assert response["Content-Length"] == str(SIZE)
    assert response["Content-Type"] == "video/mp4"
    assert response["Accept-Ranges"] == "bytes"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Cache-Control"] == "no-store, no-transform"
    assert response["Content-Disposition"].startswith("inline;")
    assert "Visite" in response["Content-Disposition"]
    assert not response.has_header("Content-Range")


def test_the_safari_probe_gets_two_bytes(stored):
    response = _get(stored, "bytes=0-1")
    assert response.status_code == 206
    assert _body(response) == CONTENT[:2]
    assert response["Content-Range"] == f"bytes 0-1/{SIZE}"
    assert response["Content-Length"] == "2"


@pytest.mark.parametrize(
    ("header", "start", "end"),
    [
        ("bytes=100-199", 100, 199),
        ("bytes=10000-99999", 10000, SIZE - 1),
        ("bytes=-50", SIZE - 50, SIZE - 1),
        ("bytes=-999999", 0, SIZE - 1),
        (f"bytes={SIZE - 1}-{SIZE - 1}", SIZE - 1, SIZE - 1),
    ],
)
def test_an_explicit_range_is_served_as_asked(stored, header, start, end):
    response = _get(stored, header)
    assert response.status_code == 206
    assert _body(response) == CONTENT[start : end + 1]
    assert response["Content-Range"] == f"bytes {start}-{end}/{SIZE}"
    assert response["Content-Length"] == str(end - start + 1)


def test_an_open_range_is_cut_at_four_megabytes(monkeypatch, stored):
    monkeypatch.setattr(ranges, "OPEN_RANGE_LIMIT", 1000)
    response = _get(stored, "bytes=200-")
    assert response.status_code == 206
    assert _body(response) == CONTENT[200:1200]
    assert response["Content-Range"] == f"bytes 200-1199/{SIZE}"
    # La fin du fichier, plus courte que le morceau, est servie entière.
    response = _get(stored, f"bytes={SIZE - 10}-")
    assert _body(response) == CONTENT[-10:]


def test_the_open_range_limit_is_four_megabytes():
    assert ranges.OPEN_RANGE_LIMIT == 4 * 1024 * 1024


def test_a_long_range_is_read_by_blocks_never_whole(monkeypatch, stored):
    monkeypatch.setattr(ranges, "BLOCK", 1000)
    chunks = list(_get(stored, "bytes=0-9999").streaming_content)
    assert len(chunks) == 10
    assert max(len(chunk) for chunk in chunks) == 1000


@pytest.mark.parametrize("header", [f"bytes={SIZE}-", f"bytes={SIZE + 5}-{SIZE + 9}", "bytes=-0"])
def test_a_range_outside_the_file_gets_416(stored, header):
    response = _get(stored, header)
    assert response.status_code == 416
    assert response["Content-Range"] == f"bytes */{SIZE}"
    assert response["Cache-Control"] == "no-store, no-transform"


@pytest.mark.parametrize(
    "header",
    [
        "bytes=abc",
        "octets=0-1",
        "bytes=0-1,4-5",
        "bytes=5-2",
        "bytes=-",
        "bytes=--1",
        "bytes=-1-2",
        "bytes= 0-1",
        f"bytes={'9' * 25}-",
        f"bytes=0-{'9' * 25}",
    ],
)
def test_a_malformed_range_is_ignored(stored, header):
    response = _get(stored, header)
    assert response.status_code == 200
    assert _body(response) == CONTENT


def test_if_range_gets_the_whole_file(stored):
    response = _get(stored, "bytes=0-1", if_range='"une-version"')
    assert response.status_code == 200
    assert _body(response) == CONTENT


def test_head_gives_the_headers_without_the_body(stored):
    response = _get(stored, method="head")
    assert response.status_code == 200
    assert response.content == b""
    assert response["Content-Length"] == str(SIZE)
    response = _get(stored, "bytes=0-1", method="head")
    assert response.status_code == 206
    assert response.content == b""
    assert response["Content-Range"] == f"bytes 0-1/{SIZE}"


def test_download_asks_to_save_under_the_original_name(stored):
    response = _get(stored, download=True)
    assert response["Content-Disposition"].startswith("attachment;")
    assert "filename" in response["Content-Disposition"]


def test_a_missing_file_is_404():
    missing = SimpleNamespace(storage=default_storage, name="documents/2026/absent.mp4")
    with pytest.raises(Http404):
        _get(missing)


class _Tracking:
    """Stockage qui garde les fichiers ouverts, pour vérifier qu'ils sont refermés."""

    def __init__(self):
        self.opened = []

    def size(self, name):
        return default_storage.size(name)

    def open(self, name, mode="rb"):
        handle = default_storage.open(name, mode)
        self.opened.append(handle)
        return handle


@pytest.mark.django_db  # la fin d'une réponse envoie request_finished (connexions)
def test_the_file_is_closed_even_if_the_response_never_starts(stored):
    """Client parti avant le premier octet : Django ferme la réponse, le fichier se ferme."""
    tracking = _Tracking()
    response = _get(SimpleNamespace(storage=tracking, name=stored.name), "bytes=0-1")
    response.close()
    assert len(tracking.opened) == 1
    assert tracking.opened[0].closed


def test_head_and_416_open_no_file(stored):
    tracking = _Tracking()
    _get(SimpleNamespace(storage=tracking, name=stored.name), method="head")
    _get(SimpleNamespace(storage=tracking, name=stored.name), f"bytes={SIZE}-")
    assert tracking.opened == []
