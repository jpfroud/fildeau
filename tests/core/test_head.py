"""``HEAD`` répond comme ``GET``, sans contenu ; les exports le refusent (T1, US3, D-152)."""

import pytest
from django.http import FileResponse, HttpResponse
from django.test import Client, RequestFactory
from django.urls import reverse

from apps.core.middleware import HeadAsGetMiddleware
from apps.core.models import AuditEntry
from tests import factories
from tests.test_access_inventory import ROUTES, _sample

EXPORTS = {"exports:list_xlsx", "exports:list_csv", "exports:report_pdf"}
# Export des tableaux et modèles de l'import (lot F15) : même refus de HEAD, éprouvé par
# tests/tables/test_exports.py et tests/tables/test_import_views.py.
REFUSING_HEAD = EXPORTS | {"tables:export", "tables:import_template"}


def _seen(request):
    """Vue d'essai : note ce qu'elle voit de la requête."""
    _seen.method = request.method
    _seen.meta = request.META["REQUEST_METHOD"]
    response = HttpResponse("contenu de la page")
    response["Content-Length"] = "18"
    response["X-Essai"] = "gardé"
    return response


def test_the_view_sees_a_get_and_the_answer_has_no_content():
    request = RequestFactory().head("/page/")
    response = HeadAsGetMiddleware(_seen)(request)
    assert (_seen.method, _seen.meta) == ("GET", "HEAD")
    assert request.method == "HEAD"  # rendue telle quelle après la vue
    assert response.content == b""
    assert (response["Content-Length"], response["X-Essai"]) == ("18", "gardé")


def test_a_get_keeps_its_content():
    response = HeadAsGetMiddleware(_seen)(RequestFactory().get("/page/"))
    assert response.content == b"contenu de la page"


@pytest.mark.django_db  # close() envoie request_finished, qui relit la connexion à la base
def test_a_file_is_neither_read_nor_left_open(tmp_path):
    path = tmp_path / "fichier.pdf"
    path.write_bytes(b"%PDF-" + b"x" * 1000)
    handle = path.open("rb")
    response = HeadAsGetMiddleware(lambda request: FileResponse(handle))(
        RequestFactory().head("/fichier/")
    )
    assert response["Content-Length"] == "1005"
    assert b"".join(response) == b""
    assert handle.tell() == 0  # jamais lu
    response.close()  # appelé par le serveur à la fin de la réponse
    assert handle.closed


def test_the_view_error_still_restores_the_method():
    def broken(request):
        raise RuntimeError("simulée")

    request = RequestFactory().head("/page/")
    with pytest.raises(RuntimeError):
        HeadAsGetMiddleware(broken)(request)
    assert request.method == "HEAD"


@pytest.mark.django_db
@pytest.mark.parametrize("url", ["/connexion/", "/healthz"])
def test_public_pages_answer_head_like_get(url):
    client = Client()
    got, head = client.get(url), client.head(url)
    assert (got.status_code, head.status_code) == (200, 200)
    assert head.content == b""
    for header in ("Content-Type", "Content-Security-Policy", "Cache-Control"):
        assert head[header] == got[header], header


def _url(name):
    pattern = dict(ROUTES)[name]
    kwargs = {key: _sample(converter) for key, converter in pattern.pattern.converters.items()}
    return reverse(name, kwargs=kwargs)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name", [name for name, _ in ROUTES if name not in REFUSING_HEAD], ids=lambda name: name
)
def test_every_route_answers_head_with_the_status_of_get(name, login_client, direction):
    client = login_client(direction)
    url = _url(name)
    got, head = client.get(url), client.head(url)
    assert head.status_code == got.status_code, name
    assert head.status_code != 405 or got.status_code == 405, name
    assert head.content == b""


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(EXPORTS))
def test_exports_refuse_head_and_produce_nothing(name, login_client, bureau):
    intervention = factories.intervention(bureau)
    client = login_client(bureau)
    url = (
        reverse(name, args=[intervention.number]) if name == "exports:report_pdf" else reverse(name)
    )
    before = AuditEntry.objects.count()
    response = client.head(url)
    assert response.status_code == 405
    assert response["Allow"] == "GET"
    assert AuditEntry.objects.count() == before
    assert client.get(url).status_code == 200  # GET inchangé
