"""Une prise annulée se lit comme annulée (recette R50-6 et R51-4, D-686) : barrée, « annulée le …
par … », hors de « Prises (n) » et de tout total ; son annulation dit de quelle prise elle parle et
garde son chantier ou son intervention. Les données du stock étaient justes, leur lecture trompait.
Données fictives, aucun prix.
"""

import re
import uuid
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.stock import queries, services
from apps.stock.models import Kind
from tests import factories, pages

pytestmark = pytest.mark.django_db

URL = reverse("stock:movements")
UNDONE = '<tr class="stock-move stock-move--undone">'


def _take(actor, article, quantity="1", **target):
    return services.take(
        actor=actor,
        article=article,
        quantity=quantity,
        unit=article.unit,
        token=uuid.uuid4(),
        **target,
    ).movement


def _cancelled(actor, article, quantity="1", **target):
    take = _take(actor, article, quantity, **target)
    return take, services.cancel_take(take.pk, actor=actor)


def _page(client, url=URL, **params) -> str:
    response = client.get(url, params)
    assert response.status_code == 200
    return pages.as_read(response.content.decode())


def _rows(html: str) -> list[str]:
    """Les lignes du tableau, de la plus récente à la plus ancienne."""
    return re.findall(r'<tr class="stock-move[^"]*">.*?</tr>', html, re.DOTALL)


def _moment(movement) -> str:
    return timezone.localtime(movement.created_at).strftime("%d.%m.%Y à %H:%M")


def test_a_cancelled_take_is_struck_and_says_when_and_by_whom(office, technicien, item, job):
    take, cancel = _cancelled(technicien, item, "3", intervention=job)
    (row,) = _rows(_page(office, type="prises"))
    assert row.startswith(UNDONE)
    assert '<span class="status status--off">Prise annulée</span>' in row
    assert "<s>\u22123 pce</s>" in row and "<s>Joint d&#x27;essai 40 mm</s>" in row
    assert f"annulée le {_moment(cancel)} par Tom T." in row
    assert _moment(take) in row


def test_a_standing_take_is_never_struck(office, technicien, item, job):
    _cancelled(technicien, item, "3", intervention=job)
    _take(technicien, item, "2", intervention=job)
    kept, undone = _rows(_page(office, type="prises"))
    assert kept.startswith('<tr class="stock-move">') and "<s>" not in kept
    assert '<span class="status status--live">Prise</span>' in kept and "annulée" not in kept
    assert undone.startswith(UNDONE)


def test_a_cancelled_take_counts_in_no_total(office, technicien, item, site):
    """Constat R50-6 : la fiche disait « (2) » et la page « Prises (3) », « Annulations (0) »."""
    _take(technicien, item, "2", worksite=site)
    _take(technicien, item, "2", worksite=site)
    _cancelled(technicien, item, "3", worksite=site)
    html = _page(office, type="prises", chantier=site.number)
    for label in ("Tous (3)", "Prises (2)", "Annulations (1)"):
        assert f">{label}</a>" in html and f">{label}</option>" in html
    assert len(_rows(html)) == 3  # la prise annulée reste lisible, barrée
    sheet = _page(office, reverse("worksites:detail", args=[site.number]))
    assert "Matériel pris au dépôt (2)" in sheet


def test_a_cancellation_keeps_the_worksite_of_its_take(office, technicien, bureau, item, site):
    take, _ = _cancelled(technicien, item, "3", worksite=site)
    other = factories.article(bureau, name="Siphon de démonstration", quantity="9")
    _cancelled(technicien, other, "1")  # rien à voir avec ce chantier
    (row,) = _rows(_page(office, type="annulations", chantier=site.number))
    assert '<span class="status status--off">Annulation</span>' in row
    assert "+3 pce" in row and "Joint d&#x27;essai 40 mm" in row and "<s>" not in row
    assert f"de la prise du {_moment(take)}" in row


def test_a_cancellation_shows_the_intervention_or_the_worksite_of_its_take(
    office, technicien, item, job, site
):
    _cancelled(technicien, item, "1", intervention=job)
    _cancelled(technicien, item, "2", worksite=site)
    _cancelled(technicien, item, "3")
    alone, on_site, on_job = _rows(_page(office, type="annulations"))
    job_url = reverse("interventions:detail", args=[job.number])
    assert f'<a href="{job_url}">Intervention' in on_job and job.number in on_job
    site_url = reverse("worksites:detail", args=[site.number])
    assert f'<a href="{site_url}"' in on_site and site.name in on_site
    assert "stock-move-target--none" in alone
    assert "stock-move-target--none" not in on_job and "stock-move-target--none" not in on_site


def test_the_sheet_of_an_article_tells_it_too(office, technicien, item, job):
    """Constat R51-4 : 8 prises dont 3 annulées paraissaient toutes gardées."""
    _cancelled(technicien, item, "3", intervention=job)
    _take(technicien, item, "2", intervention=job)
    url = reverse("stock:article", args=[item.pk])
    for params in ({}, {"mouvements": "tout"}):
        html = _page(office, url, **params)
        kept, cancel, undone, start = _rows(html)
        assert "Mouvements (3)" in html  # le départ, la prise gardée et l'annulation
        assert undone.startswith(UNDONE) and "par Tom T." in undone
        assert "de la prise du" in cancel and job.number in cancel
        assert "Stock de départ" in start and "<s>" not in kept


def test_see_all_counts_the_rows_even_the_struck_one(office, technicien, bureau, item):
    """« Voir tout » compte les lignes, pas le total du titre : une ligne barrée en est une."""
    _cancelled(technicien, item)
    for _ in range(queries.LATEST - 2):
        services.entry(item, actor=bureau, quantity=Decimal("1"), unit="pce")
    html = _page(office, reverse("stock:article", args=[item.pk]))
    assert len(_rows(html)) == queries.LATEST and "Mouvements (10)" in html
    assert "Voir tout" in html  # onze lignes : le départ est la onzième


def test_the_pages_follow_every_row(office, technicien, item, monkeypatch):
    """Les pages suivent les lignes : une prise annulée, hors du total, garde la sienne."""
    monkeypatch.setattr(queries, "LIST_SIZE", 2)
    for _ in range(3):
        _cancelled(technicien, item)
    html = _page(office, type="prises")
    assert ">Prises (0)</a>" in html
    assert "Page 1 sur 2" in html and len(_rows(html)) == 2
    assert len(_rows(_page(office, type="prises", page="2"))) == 1


def test_who_cancelled_costs_one_read_whatever_the_number(office, technicien, item, site):
    _take(technicien, item, worksite=site)
    _page(office)  # session et réglages déjà lus
    with CaptureQueriesContext(connection) as none:
        _page(office)
    for _ in range(6):
        _cancelled(technicien, item, worksite=site)
    with CaptureQueriesContext(connection) as six:
        html = _page(office)
    assert html.count(UNDONE) == 6
    assert len(six) == len(none)


def test_the_stock_itself_does_not_move(technicien, item, job):
    """La lecture change, pas la donnée : la somme des mouvements reste le stock."""
    _cancelled(technicien, item, "3", intervention=job)
    item.refresh_from_db()
    kinds = [move.kind for move in item.movements.order_by("pk")]
    assert item.quantity == Decimal("10")
    assert kinds == [Kind.START, Kind.TAKE, Kind.CANCEL]
