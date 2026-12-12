"""Exports refusés aux techniciens, même par l'adresse directe (T161).

US6-3, FR-005, CA-4, D-056 : ni fichier, ni entrée de journal ; Bureau et Direction seulement.
"""

from datetime import date

import pytest
from django.urls import resolve

from apps.core.models import AuditEntry
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
ROUTES = ("/exports/liste.xlsx", "/exports/liste.csv", "/interventions/2026-0001/rapport.pdf")


@pytest.fixture
def assigned(bureau, technicien):
    """Intervention planifiée de ce technicien : il la voit sur le terrain."""
    return factories.planned(bureau, [technicien], MONDAY)


def _urls(intervention) -> list[str]:
    return [
        "/exports/liste.xlsx",
        "/exports/liste.csv?etat=toutes",
        f"/interventions/{intervention.number}/rapport.pdf",
    ]


def test_every_export_route_is_for_the_office_only():
    for url in ROUTES:
        assert resolve(url).func.access_policy == "office", url


@pytest.mark.parametrize("who", ["technicien", "technicien_b"])
@pytest.mark.parametrize("method", ["get", "post", "head"])
def test_a_technician_gets_no_file_even_by_direct_address(
    request, login_client, assigned, who, method
):
    client = login_client(request.getfixturevalue(who))
    for url in _urls(assigned):
        response = getattr(client, method)(url)
        assert response.status_code == 403, url
        assert "Content-Disposition" not in response
        assert not response["Content-Type"].startswith(("application/", "text/csv"))
    assert not AuditEntry.objects.filter(action__startswith="export.").exists()


def test_direction_exports_like_the_office(login_client, direction, assigned):
    client = login_client(direction)
    for url in _urls(assigned):
        response = client.get(url)
        assert response.status_code == 200, url
        assert response["Content-Disposition"].startswith("attachment; ")
    assert AuditEntry.objects.filter(action__startswith="export.").count() == 3


def test_a_field_worker_of_the_direction_still_exports(make_user, login_client, bureau):
    boss = make_user("direction.terrain", role="direction", is_field_worker=True)
    intervention = factories.planned(bureau, [boss], MONDAY)
    response = login_client(boss).get(f"/interventions/{intervention.number}/rapport.pdf")
    assert response.status_code == 200


def test_the_field_pages_never_offer_the_report(login_client, technicien, assigned):
    page = login_client(technicien).get(f"/mes-interventions/{assigned.number}/")
    assert page.status_code == 200
    assert "rapport.pdf" not in page.content.decode()
    assert "Rapport PDF" not in page.content.decode()
