"""Groupe « Dépôt » de la recherche globale (spec 017, US2, T019 ; FR-031) : même règle et
même nombre que la liste du bureau, archivés exclus, « Voir tout », bureau seulement, une
lecture. Données fictives."""

import pytest
from django.urls import reverse

from apps.stock import queries, services
from apps.stock.search import ArticleSearch
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def articles(bureau):
    family = factories.family(bureau, name="Raccords d'essai")
    found = [
        factories.article(bureau, family, name=f"Coude d'essai {n:02d}", location="Étagère B")
        for n in range(12)
    ]
    services.archive(factories.article(bureau, family, name="Coude archivé"), actor=bureau)
    return found


def test_the_group_counts_like_the_list_and_shows_ten(bureau, articles):
    group = ArticleSearch().search(bureau, "etagere coude")
    assert (group.title, group.total, len(group.hits)) == ("Dépôt", 12, 10)
    assert group.total == queries.office_list("etagere coude").counts["tous"]
    assert group.hits[0].title == "Coude d'essai 00"
    assert group.hits[0].detail == "Raccords d'essai · 10 pce"
    assert group.hits[0].url == reverse("stock:article", args=[articles[0].pk])
    assert group.more_url == f"{reverse('stock:index')}?q=etagere+coude"


def test_archived_articles_are_never_found(bureau, articles):
    assert ArticleSearch().search(bureau, "archive") is None


def test_only_the_office_has_the_group(technicien, direction, articles):
    assert ArticleSearch().search(technicien, "coude") is None
    assert ArticleSearch().search(direction, "coude").total == 12


def test_the_group_is_one_read(bureau, articles, django_assert_num_queries):
    with django_assert_num_queries(1):
        ArticleSearch().search(bureau, "coude")


def test_the_search_page_shows_the_group_after_the_employees(login_client, bureau, articles):
    html = login_client(bureau).get(reverse("search"), {"q": "coude"}).content.decode()
    assert 'class="search-group-name">Dépôt<' in html
    assert "Coude d&#x27;essai 00" in html
