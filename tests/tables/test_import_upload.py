"""Réception du fichier d'import en mémoire seulement (US6, D-346, revue R1, TM-089) : un
fichier de 4,9 Mo reste en mémoire, aucun fichier temporaire n'est créé ; 5,1 Mo est arrêté
pendant la réception ; le jeton CSRF reste exigé."""

from django.core.files import uploadedfile
from django.http import HttpResponse
from django.test import RequestFactory

from apps.tables.imports import uploads
from tests.tables import files

MB = 1024 * 1024


def _received(request):
    found = request.FILES.get("fichier")
    size = found.size if found else 0
    return HttpResponse(f"{type(found).__name__}:{size}:{uploads.too_big(request)}")


VIEW = uploads.memory_upload(_received)


def _post(size: int, *, checked=True):
    request = RequestFactory().post(
        "/tableaux/import/essai/", {"fichier": files.upload(b"x" * size, "articles.csv")}
    )
    request._dont_enforce_csrf_checks = checked  # le client de test fait de même
    return VIEW(request)


def _no_temporary_file(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("fichier temporaire créé")

    monkeypatch.setattr(uploadedfile.TemporaryUploadedFile, "__init__", refuse)


def test_a_file_under_5_mb_stays_in_memory(monkeypatch):
    _no_temporary_file(monkeypatch)
    size = int(4.9 * MB)
    assert _post(size).content.decode() == f"InMemoryUploadedFile:{size}:False"


def test_a_file_over_5_mb_is_stopped_during_reception(monkeypatch):
    _no_temporary_file(monkeypatch)
    assert _post(int(5.1 * MB)).content.decode() == "NoneType:0:True"
    assert "5 Mo" in uploads.TOO_BIG


def test_the_csrf_token_is_still_required():
    assert _post(10, checked=False).status_code == 403
    assert VIEW.csrf_exempt is True  # seulement pour poser le gestionnaire avant la lecture
