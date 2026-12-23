"""Charge et lectures bornées (SC-007, FR-030 ; T042).

1 000 articles et 10 000 mouvements, dont 2 000 pour un même article, 2 000 prises pour un même
chantier et 40 prises du jour du technicien : la liste du bureau (avec une recherche et le filtre
« À racheter »), la fiche de l'article le plus chargé, les mouvements (tous, puis les prises du
chantier), la recherche du téléphone, la page de la prise (avec « Mes prises du jour », sans puis
avec un article choisi) et l'encadré de la fiche du chantier lisent la base autant de fois
qu'avec quelques lignes, et chacun répond en moins d'une seconde (après une première lecture),
que PostgreSQL ait ses statistiques ou non.
"""

import datetime
import itertools
import time
import uuid
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.interventions.models import Intervention
from apps.stock import services
from apps.stock.models import Article, Family, Kind, Movement
from apps.worksites.models import Step, Worksite
from tests import factories

pytestmark = pytest.mark.django_db

ARTICLES = 1_000
MOVEMENTS = 10_000
BUSY = 2_000  # mouvements de l'article le plus chargé
SITE_TAKES = 2_000  # prises pour le chantier
TODAY_TAKES = 40  # prises du jour du technicien
SECOND = 1.0
HTMX = {"HX-Request": "true", "HX-Target": "take-results"}
# Ce que PostgreSQL croit d'une table quand ses statistiques n'ont pas suivi : jamais relevées
# (base restaurée), ou relevées pendant qu'un envoi l'emplissait (des pages, aucune ligne vue).
# Un plan prévu pour une ligne relisait alors tout un index à chaque mouvement : 20 secondes.
NEVER, TOO_EARLY = "jamais relevées", "relevées trop tôt"
READ_TABLES = (Movement, Article, Family, Worksite, Step, Intervention, User)


def _take(actor, article, quantity="1", **target) -> Movement:
    return services.take(
        actor=actor,
        article=article,
        quantity=quantity,
        unit=article.unit,
        token=uuid.uuid4(),
        **target,
    ).movement


@pytest.fixture
def shelf(bureau, technicien, job, site):
    """Quelques lignes de chaque sorte : chaque écran a déjà de quoi afficher (une liste vide
    ne lit pas ce que lit une liste pleine)."""
    family = factories.family(bureau, name="Raccords d'essai")
    item = factories.article(
        bureau, family, name="Raccord d'essai 16 mm", quantity="30", threshold="5", location="A1"
    )
    factories.article(bureau, family, name="Joint d'essai 40 mm", quantity="3", threshold="5")
    negative = factories.article(bureau, name="Coude d'essai 15 mm", quantity="0")
    Article.objects.filter(pk=negative.pk).update(quantity=Decimal("-2"))
    services.entry(item, actor=bureau, quantity=Decimal("5"), unit="pce")
    services.count(item, actor=bureau, counted=Decimal("34"), unit="pce", seen=_last(item))
    _take(technicien, item, intervention=job)
    _take(technicien, item, worksite=site)
    services.cancel_take(_take(technicien, item).pk, actor=technicien)
    return item


def _last(item) -> int:
    return services.last_movement(Article.objects.get(pk=item.pk))


def _pages(item, site) -> dict:
    """Nom → (personne, adresse, paramètres, en-têtes)."""
    sheet = reverse("worksites:detail", args=[site.number])
    take = reverse("stock:take")
    return {
        "liste": ("office", reverse("stock:index"), {}, {}),
        "liste cherchée": ("office", reverse("stock:index"), {"q": "essai"}, {}),
        "à racheter": ("office", reverse("stock:index"), {"filtre": "a-racheter"}, {}),
        "fiche": ("office", reverse("stock:article", args=[item.pk]), {}, {}),
        "fiche, tous les mouvements": (
            "office",
            reverse("stock:article", args=[item.pk]),
            {"mouvements": "tout"},
            {},
        ),
        "mouvements": ("office", reverse("stock:movements"), {}, {}),
        "prises du chantier": (
            "office",
            reverse("stock:movements"),
            {"type": "prises", "chantier": site.number},
            {},
        ),
        "mouvements cherchés": ("office", reverse("stock:movements"), {"q": "essai"}, {}),
        "recherche du téléphone": ("field", take, {"q": "essai"}, HTMX),
        "famille au téléphone": ("field", take, {"famille": item.family_id}, {}),
        "prise et prises du jour": ("field", take, {}, {}),
        "prise d'un article": ("field", take, {"article": item.pk, "chantier": site.number}, {}),
        "encadré du chantier": ("field", sheet, {"onglet": "etapes"}, {}),
        "encadré du chantier au bureau": ("office", sheet, {"onglet": "etapes"}, {}),
    }


def _read(client, url, params, headers) -> tuple[int, float]:
    with CaptureQueriesContext(connection) as queries:
        started = time.monotonic()
        response = client.get(url, params, headers=headers)
        elapsed = time.monotonic() - started
    assert response.status_code == 200, url
    return len(queries), elapsed


def _reads(clients, pages) -> dict:
    """Une première lecture (session, réglages, gabarits), puis la lecture mesurée."""
    found = {}
    for name, (who, url, params, headers) in pages.items():
        _read(clients[who], url, params, headers)
        found[name] = _read(clients[who], url, params, headers)
    return found


def _load(bureau, technicien, technicien_b, item, site) -> None:
    """Complète jusqu'à 1 000 articles et 10 000 mouvements, en masse : stock de départ de
    chaque article, mouvements de l'article chargé, prises du chantier, prises du jour du
    technicien, puis des entrées pour arriver au compte."""
    families = Family.objects.bulk_create(
        Family(name=f"Famille d'essai {number:02d}", created_by=bureau) for number in range(10)
    )
    missing = ARTICLES - Article.objects.count()
    articles = Article.objects.bulk_create(
        Article(
            family=families[number % len(families)],
            name=f"Article d'essai {number:04d}",
            unit="pce",
            quantity=Decimal("100"),
            threshold=Decimal("10") if number % 3 else None,
            location=f"Bac {number % 50}",
            created_by=bureau,
        )
        for number in range(missing)
    )
    now = timezone.now()
    past = itertools.cycle(range(1, 300))
    start, _ = services.day_bounds()
    rows = [
        Movement(
            article=article,
            kind=Kind.START,
            quantity=Decimal("100"),
            unit="pce",
            balance=Decimal("100"),
            actor=bureau,
            created_at=now - datetime.timedelta(days=300),
        )
        for article in articles
    ]

    def take(article, actor, when, **target) -> Movement:
        return Movement(
            article=article,
            kind=Kind.TAKE,
            quantity=Decimal("-1"),
            unit=article.unit,
            balance=Decimal("0"),
            actor=actor,
            created_at=when,
            token=uuid.uuid4(),
            **target,
        )

    def entry(article, when) -> Movement:
        return Movement(
            article=article,
            kind=Kind.ENTRY,
            quantity=Decimal("1"),
            unit=article.unit,
            balance=Decimal("1"),
            actor=bureau,
            created_at=when,
        )

    for number in range(BUSY):
        when = now - datetime.timedelta(days=next(past), minutes=number)
        rows.append(take(item, technicien_b, when) if number % 2 else entry(item, when))
    for number in range(SITE_TAKES):
        when = now - datetime.timedelta(days=next(past), minutes=number)
        rows.append(take(articles[number % len(articles)], technicien_b, when, worksite=site))
    for number in range(TODAY_TAKES):
        when = start + (now - start) * number / TODAY_TAKES
        target = {"worksite": site} if number % 2 else {}
        rows.append(take(articles[number], technicien, when, **target))
    remaining = MOVEMENTS - Movement.objects.count() - len(rows)
    for number in range(remaining):
        when = now - datetime.timedelta(days=next(past), minutes=number)
        rows.append(entry(articles[number % len(articles)], when))
    Movement.objects.bulk_create(rows, batch_size=2_000)


def _believe(state: str) -> None:
    """Met les statistiques des tables lues par le dépôt dans cet état, le temps de l'essai."""
    with connection.cursor() as cursor:
        for table in (model._meta.db_table for model in READ_TABLES):
            cursor.execute("SELECT pg_clear_relation_stats('public', %s)", [table])
            cursor.execute(
                "SELECT pg_clear_attribute_stats('public', %s, attname::text, false)"
                " FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0"
                " AND NOT attisdropped",
                [table, table],
            )
            if state == TOO_EARLY:
                cursor.execute(
                    "SELECT pg_restore_relation_stats('schemaname', 'public', 'relname', %s::text,"
                    " 'relpages', (pg_relation_size(%s::regclass) / 8192)::integer,"
                    " 'reltuples', 0::real)",
                    [table, table],
                )


def test_every_depot_screen_reads_the_same_and_answers_within_a_second(
    login_client, bureau, technicien, technicien_b, shelf, site
):
    clients = {"office": login_client(bureau), "field": login_client(technicien)}
    pages = _pages(shelf, site)
    few = _reads(clients, pages)
    _load(bureau, technicien, technicien_b, shelf, site)
    assert (Article.objects.count(), Movement.objects.count()) == (ARTICLES, MOVEMENTS)
    many = _reads(clients, pages)
    slow = {name: round(seconds, 3) for name, (_, seconds) in many.items() if seconds >= SECOND}
    more = {
        name: (few[name][0], reads) for name, (reads, _) in many.items() if reads != few[name][0]
    }
    assert not more, f"lectures en plus (peu, beaucoup) : {more}"
    for state in (NEVER, TOO_EARLY):
        _believe(state)
        for name, (_, seconds) in _reads(clients, pages).items():
            if seconds >= SECOND:
                slow[f"{name} (statistiques {state})"] = round(seconds, 3)
    assert not slow, f"plus d'une seconde : {slow}"
