"""Page des mouvements du dépôt (spec 017, US4, T029 ; FR-020) : du plus récent au plus ancien,
pages de 50, filtres par type et par chantier, lectures fixes. Données fictives, aucun prix."""

import uuid
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.stock import queries, services

pytestmark = pytest.mark.django_db

URL = reverse("stock:movements")


def page(client, **params) -> str:
    response = client.get(URL, params)
    assert response.status_code == 200
    return response.content.decode()


def _take(actor, article, quantity="1", **target):
    return services.take(
        actor=actor,
        article=article,
        quantity=quantity,
        unit=article.unit,
        token=uuid.uuid4(),
        **target,
    ).movement


def test_the_latest_movement_comes_first_with_its_columns(office, technicien, bureau, item, job):
    _take(technicien, item, "2", intervention=job)
    services.entry(item, actor=bureau, quantity=Decimal("5"), unit="pce", note="Livraison")
    html = page(office)
    listed = html[html.index('class="stock-move-list"') :]
    order = [listed.index(f"{kind}</strong>") for kind in ("Entrée", "Prise", "Stock de départ")]
    assert order == sorted(order)
    assert "\u22122 pce" in html and "+5 pce" in html and "Livraison" in html
    assert "Stock après : 13 pce" in html and "Tom T." in html
    assert f"Intervention {job.number}" in html


@pytest.mark.parametrize(
    ("key", "shown", "hidden"),
    [
        ("prises", "Prise</strong>", "Entrée</strong>"),
        ("entrees", "Entrée</strong>", "Prise</strong>"),
        ("depart", "Stock de départ</strong>", "Prise</strong>"),
    ],
)
def test_the_type_filter(office, technicien, bureau, item, key, shown, hidden):
    _take(technicien, item)
    services.entry(item, actor=bureau, quantity=Decimal("5"), unit="pce")
    html = page(office, type=key)
    assert shown in html and hidden not in html


def test_the_worksite_filter_shows_only_its_takes(office, technicien, item, site, job):
    _take(technicien, item, "3", worksite=site)
    _take(technicien, item, "4", intervention=job)
    html = page(office, type="prises", chantier=site.number)
    assert f"du chantier {site.name}" in html
    assert "\u22123 pce" in html and "\u22124 pce" not in html


def test_an_unknown_worksite_or_type_shows_everything(office, technicien, item):
    _take(technicien, item)
    html = page(office, type="inconnu", chantier="CH-1999-999")
    assert "Prise</strong>" in html and "Stock de départ</strong>" in html


def test_fifty_movements_a_page(office, bureau, item):
    for _ in range(queries.LIST_SIZE):
        services.entry(item, actor=bureau, quantity=Decimal("1"), unit="pce")
    first = page(office)
    assert first.count('class="stock-move"') == queries.LIST_SIZE and "Page 1 sur 2" in first
    assert page(office, page="2").count('class="stock-move"') == 1


def test_the_page_reads_the_same_with_few_or_many_movements(
    office, technicien, bureau, item, job, site
):
    page(office)  # session et réglages déjà lus
    with CaptureQueriesContext(connection) as few:
        page(office)
    for number in range(30):
        target = [{"intervention": job}, {"worksite": site}, {}][number % 3]
        _take(technicien, item, **target)
    with CaptureQueriesContext(connection) as many:
        page(office)
    assert len(many) == len(few)


def test_the_top_search_gives_way(office):
    assert 'id="recherche-globale"' not in page(office)
