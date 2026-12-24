"""Page des mouvements du dépôt (spec 017, US4, T029 ; FR-020) : du plus récent au plus ancien,
pages de 50, filtres par type et par chantier, lectures fixes. Données fictives, aucun prix."""

import re
import uuid
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.stock import queries, services
from tests import factories, pages

pytestmark = pytest.mark.django_db

URL = reverse("stock:movements")


def page(client, **params) -> str:
    response = client.get(URL, params)
    assert response.status_code == 200
    return pages.as_read(response.content.decode())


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
    listed = html[html.index('class="stock-move-table"') :]
    order = [listed.index(f">{kind}</span>") for kind in ("Entrée", "Prise", "Stock de départ")]
    assert order == sorted(order)
    assert "\u22122 pce" in html and "+5 pce" in html and "Livraison" in html
    after = '<td class="stock-move-num stock-move-after" data-label="Stock après">13 pce</td>'
    assert after in html and "Tom T." in html
    assert f'Intervention <span class="stock-move-number">{job.number}</span>' in html
    # G14 : un tableau à titres de colonnes, le type en pastille de couleur.
    for title in ("Date", "Type", "Article", "Quantité", "Stock après", "Personne"):
        assert f">{title}</th>" in listed
    assert '<span class="status status--live">Prise</span>' in listed
    assert '<span class="status status--ok">Entrée</span>' in listed


@pytest.mark.parametrize(
    ("key", "shown", "hidden"),
    [
        ("prises", ">Prise</span>", ">Entrée</span>"),
        ("entrees", ">Entrée</span>", ">Prise</span>"),
        ("depart", ">Stock de départ</span>", ">Prise</span>"),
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
    # G14 : le retour vers le chantier, et son nom n'est pas répété à chaque ligne ; décision 3 :
    # le bouton carré « ‹ » à gauche du titre, aucun lien « ← … ».
    back = reverse("worksites:detail", args=[site.number])
    assert (
        f'<a class="back" href="{back}"><span class="visually-hidden">Retour au chantier '
        f"{site.number}</span></a>"
    ) in html
    assert f"Mouvements du chantier {site.number} · " in html and "←" not in html
    assert "Chantier ou intervention</th>" not in html
    assert "\u22123 pce" in html and "\u22124 pce" not in html


def test_an_unknown_worksite_or_type_shows_everything(office, technicien, item):
    _take(technicien, item)
    html = page(office, type="inconnu", chantier="CH-1999-999")
    assert ">Prise</span>" in html and ">Stock de départ</span>" in html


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


def test_the_article_search_keeps_the_type_and_the_worksite(office, technicien, bureau, item):
    """G14 : une recherche d'article (nom, famille ou emplacement) ; les filtres la gardent et
    elle les garde."""
    other = factories.article(bureau, name="Siphon de démonstration", quantity="4")
    _take(technicien, item)
    _take(technicien, other)
    html = page(office, type="prises", q="siphon")
    listed = html[html.index('class="stock-move-table"') :]
    assert "Siphon de démonstration" in listed and "Joint d'essai 40 mm" not in listed
    assert 'name="type" value="prises"' in html  # la recherche garde le type choisi
    assert "?type=prises&amp;q=siphon" in html and "?q=siphon" in html  # les filtres la gardent
    assert 'class="list-search-clear" href="/depot/mouvements/?type=prises"' in html
    assert "Aucun mouvement pour « rien »." in page(office, q="rien")


def test_an_empty_list_is_a_card_with_its_next_step(office, technicien, item, site):
    """B-F13 : une carte, l'icône du dépôt, une phrase, puis l'action suivante."""
    card = '<div class="card empty-state"><span class="row-icon i-box" aria-hidden="true"></span>'
    searched = page(office, type="prises", q="rien")
    assert card + "<p>Aucun mouvement pour « rien ».</p>" in searched
    assert '<a class="button secondary" href="/depot/mouvements/?type=prises">' in searched
    _take(technicien, item, "1")
    typed = page(office, type="entrees", chantier=site.number)
    assert card + "<p>Aucun mouvement de ce type pour ce chantier.</p>" in typed
    all_types = f'href="/depot/mouvements/?chantier={site.number}">Voir tous les mouvements</a>'
    assert all_types in typed
    assert card + "<p>Aucun mouvement pour ce chantier.</p></div>" in page(
        office, chantier=site.number
    )


def test_more_than_one_page_has_its_page_links_above_too(office, bureau, item):
    """Décision 9 : le même changement de page au-dessus de la liste ; seul sur une page."""
    for _ in range(queries.LIST_SIZE):
        services.entry(item, actor=bureau, quantity=Decimal("1"), unit="pce")
    html = page(office)
    top = html.index(
        '<nav class="pagination pagination--top pagination--first" '
        'aria-label="Pages, en haut de la liste">'
    )
    assert top < html.index('class="stock-move-table"') < html.index('aria-label="Pages">')
    assert 'class="pagination' not in page(office, type="prises")


def test_an_inventory_shows_its_gap_and_the_counted_stock_after(office, bureau, item):
    """G14 : la quantité d'un inventaire est son écart ; le compté est le « Stock après »."""
    seen = services.last_movement(item)
    services.count(item, actor=bureau, counted=Decimal("7"), unit="pce", seen=seen)
    html = page(office, type="inventaires")
    assert '<td class="stock-move-num stock-move-qty">écart \u22123 pce</td>' in html
    assert '<td class="stock-move-num stock-move-after" data-label="Stock après">7 pce</td>' in html


def test_the_types_also_come_as_a_list_that_keeps_the_search(office, technicien, item):
    """R51-9 : au téléphone (site.css), les six filtres dans une liste ; chaque type y dit son
    nombre, et la liste garde la recherche. Elle agit au choix ; « Afficher » ne se montre que sans
    script."""
    _take(technicien, item)
    html = page(office, type="prises", q="joint")
    form = html[html.index('class="stock-move-type"') :]
    form = form[: form.index("</form>")]
    assert '<input type="hidden" name="q" value="joint">' in form
    assert '<select id="stock-move-type" name="type">' in form
    assert '<option value="">Tous (2)</option>' in form
    assert '<option value="prises" selected>Prises (1)</option>' in form
    assert '<option value="depart">Stock de départ (1)</option>' in form
    assert 'name="chantier"' not in form
    assert 'hx-trigger="change, submit"' in form
    assert 'class="button secondary filter-submit">Afficher</button>' in form


def test_a_movement_date_reads_like_every_other(office, technicien, item):
    """Décision 8 (D-393) : « 22.12.2026 à 14:05 », comme partout ailleurs."""
    _take(technicien, item, "1")
    assert re.search(r'class="stock-move-when">\d\d\.\d\d\.\d{4} à \d\d:\d\d<', page(office))


def test_the_list_of_types_keeps_the_worksite(office, technicien, item, site):
    """Revue GStack : venue de la fiche d'un chantier, la liste des types garde le chantier."""
    _take(technicien, item, "3", worksite=site)
    html = page(office, type="prises", chantier=site.number)
    form = html[html.index('class="stock-move-type"') :]
    form = form[: form.index("</form>")]
    assert f'<input type="hidden" name="chantier" value="{site.number}">' in form
    assert '<option value="prises" selected>Prises (1)</option>' in form


def test_a_card_without_a_target_has_no_empty_line(office, technicien, item, job):
    """Relecture du 22.12.2026 : sans chantier ni intervention, la cellule est marquée pour que la
    carte n'ait pas de ligne « — » (site.css) ; le tableau du bureau garde son « — »."""
    _take(technicien, item, "3", intervention=job)
    html = page(office, type="depart")
    assert '<td class="stock-move-target stock-move-target--none">—</td>' in html
    html = page(office, type="prises")
    assert '<td class="stock-move-target">' in html and "stock-move-target--none" not in html


# Fiche d'un article (décision 9) ------------------------------------------------------------


def test_the_sheet_shows_the_ten_latest_movements_then_see_all(office, bureau, item):
    for number in range(1, 12):
        note = f"Livraison {number:02d}"
        services.entry(item, actor=bureau, quantity=Decimal(number), unit="pce", note=note)
    url = reverse("stock:article", args=[item.pk])
    html = office.get(url).content.decode()
    assert "Mouvements (12)" in html  # le stock de départ compris
    assert html.count('<tr class="stock-move">') == queries.LATEST
    assert "Livraison 11" in html and "Livraison 02" in html and "Livraison 01" not in html
    assert 'class="pagination' not in html
    see_all = f'<a class="see-all" href="{url}?mouvements=tout#stock-moves-title">Voir tout'
    assert see_all in html
    everything = office.get(url, {"mouvements": "tout"}).content.decode()
    assert everything.count('<tr class="stock-move">') == 12
    assert "Livraison 01" in everything and "Voir tout" not in everything


def test_ten_movements_or_fewer_need_no_see_all(office, bureau, item):
    for _ in range(queries.LATEST - 1):
        services.entry(item, actor=bureau, quantity=Decimal("1"), unit="pce")
    html = office.get(reverse("stock:article", args=[item.pk])).content.decode()
    assert html.count('<tr class="stock-move">') == queries.LATEST and "Voir tout" not in html


def test_see_all_pages_by_fifty_with_page_links_above_and_below(office, bureau, item):
    for _ in range(queries.LIST_SIZE):
        services.entry(item, actor=bureau, quantity=Decimal("1"), unit="pce")
    url = reverse("stock:article", args=[item.pk])
    first = office.get(url, {"mouvements": "tout"}).content.decode()
    assert first.count('<tr class="stock-move">') == queries.LIST_SIZE
    top = first.index(
        '<nav class="pagination pagination--top pagination--first" '
        'aria-label="Pages, en haut de la liste">'
    )
    assert top < first.index('class="stock-move-table"') < first.index('aria-label="Pages">')
    assert 'href="?mouvements=tout&amp;page=2"' in first
    second = office.get(url, {"mouvements": "tout", "page": "2"}).content.decode()
    assert second.count('<tr class="stock-move">') == 1 and "Page 2 sur 2" in second
    assert '<nav class="pagination pagination--top" aria-label="Pages, en haut' in second
