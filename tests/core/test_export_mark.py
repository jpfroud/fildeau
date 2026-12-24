"""« Préparation du fichier… » (recette R22-10, D-822) : le témoin posé par la page est retiré par
la réponse qui apporte un fichier, et par elle seule."""

import pytest
from django.http import HttpResponse

from apps.core.middleware import ExportMarkMiddleware


@pytest.mark.parametrize(
    ("disposition", "cookie", "removed"),
    [
        ('attachment; filename="suivi.xlsx"', True, True),
        ('attachment; filename="suivi.xlsx"', False, False),
        ('inline; filename="photo.jpg"', True, False),
        ("", True, False),
    ],
)
def test_only_the_answer_with_the_file_removes_the_mark(rf, disposition, cookie, removed):
    request = rf.get("/exports/liste.xlsx")
    if cookie:
        request.COOKIES[ExportMarkMiddleware.COOKIE] = "1"
    answer = HttpResponse()
    if disposition:
        answer["Content-Disposition"] = disposition
    response = ExportMarkMiddleware(lambda _request: answer)(request)
    assert (ExportMarkMiddleware.COOKIE in response.cookies) is removed
    if removed:
        mark = response.cookies[ExportMarkMiddleware.COOKIE]
        assert (mark["max-age"], mark["path"]) == (0, "/")
