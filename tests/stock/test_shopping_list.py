"""« Imprimer la liste » (recette du 22.12.2026, R51-1, D-691) : la feuille à emporter chez le
fournisseur, « À racheter », la date, une ligne par article avec son nom entier, ce qu'il en reste,
le seuil et ce qu'il faut acheter au moins. Données fictives."""

import re
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.templatetags.texts import long_date
from apps.stock import queries
from apps.stock.models import Article
from tests import factories
from tests.pages import as_read, assert_absent

pytestmark = pytest.mark.django_db

URL = reverse("stock:index")
LOW = {"filtre": "a-racheter"}


def page(client, **params) -> str:
    response = client.get(URL, params)
    assert response.status_code == 200
    return as_read(response.content.decode())


def sheet(html: str) -> str:
    """La feuille imprimée : cachée à l'écran, seule sur le papier."""
    begin = html.index('<section class="stock-sheet"')
    return html[begin : html.index("</section>", begin)]


def lines(html: str) -> list[list[str]]:
    """Une ligne par article : les textes de ses cases."""
    rows = re.findall(r'<tr class="stock-sheet-item">(.*?)</tr>', sheet(html), re.S)
    cells = [re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S) for row in rows]
    return [[re.sub(r"<[^>]+>", "", cell).strip() for cell in row] for row in cells]


@pytest.fixture
def shelf(bureau):
    """Trois articles à racheter, dont un en stock négatif, et un qui ne l'est pas."""
    evacuation = factories.family(bureau, name="Évacuation d'essai")
    tubes = factories.family(bureau, name="Tubes d'essai")
    factories.article(bureau, evacuation, name="Siphon évier 40 mm", quantity="8", threshold="8")
    negative = factories.article(bureau, evacuation, name="Bonde d'essai", quantity="0")
    Article.objects.filter(pk=negative.pk).update(quantity=Decimal("-3"))
    factories.article(bureau, tubes, name="Tube 16 mm", unit="m", quantity="1.5", threshold="10")
    factories.article(bureau, tubes, name="Tube 20 mm", unit="m", quantity="40", threshold="10")
    return evacuation


def test_the_sheet_has_a_title_the_day_and_one_line_per_article(office, shelf):
    html = page(office, **LOW)
    paper = sheet(html)
    assert ">À racheter</h2>" in paper
    assert long_date(timezone.localdate()).capitalize() in paper
    assert re.findall(r'<th scope="col"[^>]*>([^<]+)</th>', paper) == [
        "Article",
        "Il en reste",
        "Seuil",
        "À racheter",
    ]
    assert lines(html) == [
        [escape("Bonde d'essai"), "−3 pce", "—", "au moins 3 pce"],
        ["Siphon évier 40 mm", "8 pce", "8 pce", "au moins 1 pce"],
        ["Tube 16 mm", "1,5 m", "10 m", "au moins 9 m"],
    ]
    # Rien à toucher sur la feuille : ni recherche, ni bouton, ni lien ; jamais un prix.
    assert not re.search(r"<(a|button|input|form)\b", paper)
    assert_absent(paper, ["CHF", "prix"])


def test_the_sheet_has_every_article_even_past_the_first_page(office, bureau):
    family = factories.family(bureau, name="Raccords d'essai")
    names = [f"Raccord d'essai {number:02}" for number in range(queries.LIST_SIZE + 3)]
    for name in names:
        factories.article(bureau, family, name=name, quantity="1", threshold="2")
    first, second = page(office, **LOW), page(office, **LOW, page="2")
    assert first.count('class="person stock-row') == queries.LIST_SIZE
    for html in (first, second):
        assert [line[0] for line in lines(html)] == [escape(name) for name in names]


def test_a_part_of_the_list_says_so(office, shelf):
    html = page(office, **LOW, famille=shelf.pk)
    assert len(lines(html)) == 2 and escape("Famille « Évacuation d'essai »") in sheet(html)
    html = page(office, **LOW, q="siphon")
    assert len(lines(html)) == 1 and "Recherche « siphon »" in sheet(html)
    assert "Famille «" not in sheet(html)


@pytest.mark.parametrize("params", [{}, {"filtre": "negatif"}, {**LOW, "q": "introuvable"}])
def test_no_sheet_elsewhere_nor_when_nothing_is_to_buy(office, shelf, params):
    html = page(office, **params)
    assert "stock-sheet" not in html and "data-print" not in html


@pytest.mark.parametrize(
    ("quantity", "threshold", "least"),
    [
        ("8", "8", "1"),  # au seuil : un de plus le quitte
        ("0", "5", "6"),
        ("-3", "8", "12"),
        ("1.5", "10", "9"),
        ("9.5", "10", "1"),
        ("-3", None, "3"),  # sans seuil, un stock négatif : revenir à zéro
        ("-0.5", None, "1"),
    ],
)
def test_the_least_to_buy_leaves_the_list(bureau, quantity, threshold, least):
    """Acheté, l'article n'est plus « À racheter » ; avec un de moins, il y reste."""
    item = factories.article(bureau, quantity="0", threshold=threshold)

    def listed(stock) -> bool:
        Article.objects.filter(pk=item.pk).update(quantity=stock)
        low = Article.objects.filter(queries.list_filter("a-racheter"))
        return low.filter(pk=item.pk).exists()

    assert listed(Decimal(quantity))
    item.refresh_from_db()
    assert item.to_buy == Decimal(least)
    assert not listed(Decimal(quantity) + item.to_buy)
    assert listed(Decimal(quantity) + item.to_buy - 1)


def test_the_sheet_reads_once_whatever_its_length(office, bureau, shelf):
    def reads() -> int:
        with CaptureQueriesContext(connection) as queries_:
            page(office, **LOW)
        return len(queries_)

    few = reads()
    for number in range(30):
        factories.article(bureau, shelf, name=f"Joint {number}", quantity="1", threshold="2")
    assert reads() == few
