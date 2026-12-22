"""Droits de bexio (research.md R2, R5 ; tâche T013) : toutes les adresses énumérées.

Chaque adresse ``bexio:*`` est lue dans le résolveur : une nouvelle adresse est couverte
d'office. Technicien et sous-traitant reçoivent 403 partout, bexio activé ou non ; sans
activation, le bureau et la Direction reçoivent 404 (après le contrôle du rôle).
"""

import re
from datetime import date, time
from decimal import Decimal

import pytest
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from django.utils import timezone

from apps.bexio import sync
from apps.bexio.connection import set_article
from apps.bexio.models import Connection, ContactLink, Draft
from apps.interventions.models import Status, TimeEntry
from apps.worksites.models import Deposit
from tests import factories
from tests.bexio.helpers import connect
from tests.worksites import make

pytestmark = pytest.mark.django_db
DIRECTION_ONLY = {
    "bexio:settings",
    "bexio:connect",
    "bexio:callback",
    "bexio:disconnect",
    "bexio:articles",
    "bexio:article",
}


SAMPLES = {"numero": "2026-0001", "chantier": "CH-2026-001"}


def _sample(match) -> str:
    """Une valeur que le convertisseur accepte : le contrôle du rôle répond, pas un 404."""
    converter = match.group(0)[1:-1].split(":")[0]
    return SAMPLES.get(converter, "1")


def _routes():
    for pattern in get_resolver().url_patterns:
        if isinstance(pattern, URLResolver) and pattern.namespace == "bexio":
            prefix = str(pattern.pattern)
            for inner in pattern.url_patterns:
                if isinstance(inner, URLPattern):
                    path = "/" + prefix + str(inner.pattern)
                    yield f"bexio:{inner.name}", re.sub(r"<[^>]+>", _sample, path), inner.callback


ROUTES = sorted(_routes())


def test_every_route_declares_office_or_direction():
    assert len(ROUTES) >= 6
    for name, _path, view in ROUTES:
        expected = "direction" if name in DIRECTION_ONLY else "office"
        assert view.access_policy == expected, name


def test_every_route_runs_outside_the_request_transaction():
    """Un jeton renouvelé est gardé même si la suite du geste échoue : bexio a pu retirer
    l'ancien jeton de rafraîchissement (research.md R5 ; revue GStack du lot F13)."""
    for name, _path, view in ROUTES:
        assert "default" in getattr(view, "_non_atomic_requests", set()), name


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize(("name", "path"), [(name, path) for name, path, _v in ROUTES])
def test_field_and_subcontractor_get_403_everywhere(
    settings, login_client, technicien, subcontractor, enabled, name, path
):
    settings.BEXIO_ENABLED = enabled
    for user in (technicien, subcontractor):
        client = login_client(user)
        assert client.get(path).status_code == 403, (name, user.role)
        assert client.post(path).status_code == 403, (name, user.role)


@pytest.mark.parametrize(("name", "path"), [(name, path) for name, path, _v in ROUTES])
def test_office_gets_404_without_activation(settings, login_client, bureau, direction, name, path):
    settings.BEXIO_ENABLED = False
    user = direction if name in DIRECTION_ONLY else bureau
    assert login_client(user).get(path).status_code in (404, 405), name


@pytest.mark.parametrize("name", sorted(DIRECTION_ONLY))
def test_office_staff_never_open_the_direction_tab(bexio_on, login_client, bureau, name):
    path = next(path for route, path, _v in ROUTES if route == name)
    client = login_client(bureau)
    assert client.get(path).status_code == 403
    assert client.post(path).status_code == 403


FIELD_TRACES = (
    "bexio",
    "brouillon n°",
    "préparer dans bexio",
    "payée",
    "en attente de paiement",
    "aucune facture de ce numéro",
    "montant différent",
)


def test_field_pages_keep_no_trace_of_bexio(
    bexio_on, bexio_fake, login_client, direction, bureau, technicien
):
    """T047 : brouillon préparé, facture relue, acompte rapproché ; rien n'en paraît au terrain."""
    monday = date(2026, 12, 14)  # dates fixes : l'essai ne dépend pas du jour où il tourne
    connection = connect(bexio_fake, direction)
    set_article(direction, connection, bexio_fake.articles[501])
    item = factories.planned(bureau, [technicien], monday)
    TimeEntry.objects.create(
        intervention=item,
        worker=technicien,
        entered_by=technicien,
        day=monday,
        start_time=time(8),
        end_time=time(10),
    )
    factories.force_status(item, Status.TERMINEE)
    contact = next(iter(bexio_fake.contacts.values()))
    ContactLink.objects.create(
        requester=item.bill_to,
        company_id=connection.company_id,
        contact_id=contact["id"],
        contact_nr=contact["nr"],
        contact_name=contact["name_1"],
        linked_by=bureau,
        linked_at=timezone.now(),
    )
    login_client(bureau).post(reverse("bexio:intervention_draft", args=[item.number]))
    number = Draft.objects.get().document_nr
    site = make.worksite(bureau, team=[technicien])
    make.finish(make.step(site, bureau, start=monday, team=[technicien]), bureau)
    paid = bexio_fake.add_invoice(status=9, total="900.00")
    bexio_fake.add_payment(paid["id"], "2026-12-15")
    Deposit.objects.create(
        worksite=site,
        amount=Decimal("1000.00"),
        date=monday,
        reference=paid["document_nr"],
        created_by=bureau,
        created_at=timezone.now(),
    )
    sync.run(sync.NIGHT)
    assert Connection.objects.get().last_sync_at is not None
    field = login_client(technicien)
    pages = [
        reverse("home"),
        reverse("field:planning"),
        reverse("field:week") + "?semaine=2026-12-14",
        reverse("field:detail", args=[item.number]),
        reverse("worksites:list"),
        reverse("worksites:detail", args=[site.number]),
    ]
    for url in pages:
        response = field.get(url, follow=True)
        assert response.status_code == 200, url
        page = response.content.decode().lower()
        for trace in (*FIELD_TRACES, number.lower()):
            assert trace not in page, (url, trace)
