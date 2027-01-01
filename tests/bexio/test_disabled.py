"""bexio désactivé d'office (FR-001, SC-007 ; revue RV7, N1) : sans les secrets, aucune adresse,
aucun élément à l'écran, aucune requête de plus, même avec une connexion gardée en base."""

import re
from datetime import date
from decimal import Decimal

import pytest
from django.db import connection as db
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.bexio.models import Connection
from apps.directory import history
from apps.interventions import extensions
from apps.interventions.models import Status
from apps.worksites import boxes, finance
from tests import factories
from tests.bexio.test_access import ROUTES
from tests.worksites import make

pytestmark = pytest.mark.django_db
# Les deux jetons d'une page changent à chaque ouverture : sécurité, et envoi (D-906).
TOKENS = re.compile(r'name="(?:csrfmiddlewaretoken|token)" value="[^"]+"')
REGISTRIES = (
    (extensions, "_invoice_notes"),
    (extensions, "_invoice_headers"),
    (boxes, "_invoice_notes"),
    (boxes, "_deposit_notes"),
    (boxes, "_creation_blocks"),
    (history, "_requester_providers"),
)


def stored_connection(actor):
    return Connection.objects.create(
        state="connected",
        company_id=7,
        bexio_user_id=3,
        connected_by=actor,
        connected_at=timezone.now(),
    )


@pytest.fixture
def pages(bureau, direction):
    """Les pages qui reçoivent un élément bexio, avec de quoi s'y montrer."""
    item = factories.intervention(bureau)
    factories.force_status(item, Status.TERMINEE)
    site = make.worksite(bureau)
    finance.add_deposit(
        site, actor=bureau, amount=Decimal("1000.00"), day=date(2026, 12, 1), reference="A-1"
    )
    stored_connection(direction)
    return [
        (bureau, reverse("billing:to_invoice")),
        (bureau, reverse("directory:requester", args=[item.requester_id])),
        (bureau, reverse("worksites:create")),
        (bureau, reverse("worksites:detail", args=[site.number])),
        (direction, reverse("site_settings")),
    ]


def render(login_client, pages):
    found = []
    with CaptureQueriesContext(db) as queries:
        for user, path in pages:
            response = login_client(user).get(path)
            assert response.status_code == 200, path
            found.append(" ".join(TOKENS.sub("", response.content.decode()).split()))
    return found, len(queries)


def without_bexio(makers) -> list:
    """Le registre sans les inscriptions de bexio ; celles des autres apps restent (lot L5 : les
    interventions et les chantiers de la fiche d'un demandeur)."""
    kept = [maker for maker in makers if maker.__module__ != "apps.bexio.notes"]
    assert len(kept) < len(makers)
    return kept


def test_pages_are_identical_and_cost_no_query_without_activation(
    settings, monkeypatch, login_client, pages
):
    settings.BEXIO_ENABLED = False
    with_bexio, queries_with = render(login_client, pages)
    for module, name in REGISTRIES:
        monkeypatch.setattr(module, name, without_bexio(getattr(module, name)))
    without, queries_without = render(login_client, pages)
    assert with_bexio == without
    assert queries_with == queries_without
    # Le mot « bexio » existe déjà (référence saisie à la main, D-045) : aucune adresse du lot.
    assert all("Préparer" not in page for page in with_bexio)
    assert all("/reglages/bexio/" not in page and "/bexio/" not in page for page in with_bexio)


def test_every_route_is_404_without_secrets_even_with_a_stored_connection(
    settings, login_client, bureau, direction
):
    stored_connection(direction)
    settings.BEXIO_ENABLED = False
    for name, path, _view in ROUTES:
        user = direction if name.startswith("bexio:") and "reglages" in path else bureau
        assert login_client(user).get(path).status_code in (404, 405), name
