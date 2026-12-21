"""Sortes d'import (US6, T035, D-343, D-344 ; data-model.md « Import ») : chaque colonne
obligatoire, chaque longueur, chaque refus avec sa raison en français, l'existence lue par lots
et la création par les fonctions des apps."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.stock import services as stock
from apps.stock.models import Article, Family, Kind, Movement
from apps.tables.imports import articles
from apps.tables.imports.base import NEW, PRESENT, REQUIRED, Line, too_long

ARTICLE = {
    "Famille": "Robinetterie",
    "Article": "Mitigeur d'évier",
    "Unité": "pièce",
    "Stock de départ": "12",
    "Seuil d'alerte": "3",
    "Emplacement": "Étagère A2",
}


def _line(kind, cells, number=2):
    line = Line(number, dict(cells))
    kind.check(line)
    return line


def _reasons(line):
    return {(problem.column, problem.reason) for problem in line.problems}


def test_an_article_line_is_read():
    line = _line(articles.KIND, ARTICLE)
    assert line.problems == []
    assert line.values == {
        "family": "Robinetterie",
        "name": "Mitigeur d'évier",
        "unit": "pièce",
        "quantity": Decimal("12"),
        "threshold": Decimal("3"),
        "location": "Étagère A2",
    }


@pytest.mark.parametrize("title", ["Famille", "Article", "Unité", "Stock de départ"])
def test_each_required_article_column(title):
    assert _reasons(_line(articles.KIND, {**ARTICLE, title: " "})) == {(title, REQUIRED)}


@pytest.mark.parametrize(
    ("title", "limit"), [("Famille", 60), ("Article", 120), ("Unité", 20), ("Emplacement", 100)]
)
def test_each_article_length(title, limit):
    assert _line(articles.KIND, {**ARTICLE, title: "x" * limit}).problems == []
    too_much = _line(articles.KIND, {**ARTICLE, title: "x" * (limit + 1)})
    assert _reasons(too_much) == {(title, too_long(limit))}


def test_article_refusals_say_why():
    line = _line(
        articles.KIND,
        {**ARTICLE, "Article": "Mitigeur CHF 45", "Stock de départ": "-1", "Seuil d'alerte": "0"},
    )
    assert _reasons(line) == {
        ("Article", stock.MONEY),
        ("Stock de départ", "La quantité doit être 0 ou plus."),
        ("Seuil d'alerte", "La quantité doit être plus grande que 0."),
    }


@pytest.mark.django_db
def test_articles_already_present_are_found_in_one_query(direction, django_assert_num_queries):
    joints = stock.create_family(actor=direction, name="Joints")
    stock.create_article(
        actor=direction, family=joints, name="Joint ½", unit="pièce", quantity=Decimal("4")
    )
    lines = [
        _line(articles.KIND, {**ARTICLE, "Famille": "JOINTS", "Article": "joint ½"}),
        _line(articles.KIND, ARTICLE),
    ]
    with django_assert_num_queries(1):
        assert articles.KIND.look_up(lines) == [PRESENT, NEW]
    assert articles.KIND.announce(lines) == ["Familles à créer : 1 (Robinetterie)"]


@pytest.mark.django_db
def test_articles_are_created_by_the_depot_with_their_starting_stock(direction):
    first = _line(articles.KIND, ARTICLE)
    second = _line(
        articles.KIND,
        {**ARTICLE, "Famille": "robinetterie", "Article": "Robinet", "Seuil d'alerte": ""},
    )
    for line in (first, second):
        articles.KIND.create(line.values, actor=direction)
    assert list(Family.objects.values_list("name", flat=True)) == ["Robinetterie"]
    made = Article.objects.get(name="Mitigeur d'évier")
    assert (made.quantity, made.threshold, made.location) == (12, 3, "Étagère A2")
    start = Movement.objects.get(article=made)
    assert (start.kind, start.quantity) == (Kind.START, made.quantity)
    assert Article.objects.get(name="Robinet").threshold is None
    with pytest.raises(ValidationError) as refused:
        articles.KIND.create(first.values, actor=direction)
    assert [problem.column for problem in articles.KIND.problems(refused.value)] == ["Article"]
