"""Liste du dépôt au bureau (spec 017, US2, T019) : familles, recherche, filtres et leurs
nombres en une lecture, pages de 50, recherche du haut cachée (D-140). Données fictives."""

import re
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import escape

from apps.stock import queries, services
from apps.stock.models import Article
from tests import factories
from tests.seen import opened, second_one_is_told

pytestmark = pytest.mark.django_db

URL = reverse("stock:index")


def page(client, **params) -> str:
    response = client.get(URL, params)
    assert response.status_code == 200
    return response.content.decode()


@pytest.fixture
def shelf(bureau):
    """Raccords : Coude (3, seuil 5 : à racheter) ; Joints : Bouchon (−2, sans seuil : négatif),
    Joint (10), Manchon (−1, seuil 2 : négatif et à racheter) ; Joints : Vieux joint, archivé."""
    raccords = factories.family(bureau, name="Raccords d'essai")
    joints = factories.family(bureau, name="Joints d'essai")
    found = {
        "coude": factories.article(
            bureau, raccords, name="Coude 90°", quantity="3", threshold="5", location="Étagère B"
        ),
        "bouchon": factories.article(bureau, joints, name="Bouchon", quantity="0"),
        "joint": factories.article(bureau, joints, name="Joint 40 mm", quantity="10"),
        "manchon": factories.article(bureau, joints, name="Manchon", quantity="0", threshold="2"),
        "vieux": factories.article(bureau, joints, name="Vieux joint", quantity="1"),
    }
    Article.objects.filter(pk=found["bouchon"].pk).update(quantity=Decimal("-2"))
    Article.objects.filter(pk=found["manchon"].pk).update(quantity=Decimal("-1"))
    services.archive(found["vieux"], actor=bureau)
    return found


def test_the_list_groups_articles_by_family_then_name(office, shelf):
    html = page(office)
    order = [html.index(text) for text in ("Joints d", "Bouchon", "Joint 40 mm", "Manchon")]
    assert order == sorted(order) and html.index("Raccords d") > order[-1]
    assert "Vieux joint" not in html
    assert "Tous (4)" in html and "À racheter (3)" in html  # G3 : tout stock négatif compris
    assert "Négatif (2)" in html and "Archivés (1)" in html


def test_each_row_shows_stock_place_and_state(office, shelf):
    html = page(office)
    assert "3 pce" in html and "Étagère B" in html and "\u22122 pce" in html
    assert 'status--warn">À racheter<' in html and 'status--late">Stock négatif<' in html
    assert '<span class="stock-threshold">seuil 5 pce</span>' in html  # G3 : sous la quantité
    assert html.count('class="stock-threshold"') == 2  # Coude et Manchon ; pas sans seuil


def test_the_shopping_list_prints(office, shelf):
    """G3 : « À racheter » est la liste des achats, avec son bouton « Imprimer la liste »."""
    assert "Imprimer la liste" in page(office, filtre="a-racheter")
    assert "Imprimer la liste" not in page(office)
    assert "Imprimer la liste" not in page(office, filtre="a-racheter", q="robinet")


@pytest.mark.parametrize(
    ("key", "shown", "hidden"),
    [
        ("a-racheter", ["Coude 90°", "Manchon", "Bouchon"], ["Joint 40 mm", "Vieux joint"]),
        ("negatif", ["Bouchon", "Manchon"], ["Coude 90°", "Joint 40 mm", "Vieux joint"]),
        ("archives", ["Vieux joint"], ["Coude 90°", "Bouchon", "Manchon"]),
    ],
)
def test_each_filter_shows_only_its_articles(office, shelf, key, shown, hidden):
    html = page(office, filtre=key)
    assert all(escape(name) in html for name in shown), shown
    assert not any(escape(name) in html for name in hidden), hidden


def test_an_unknown_filter_shows_all(office, shelf):
    assert "Joint 40 mm" in page(office, filtre="inconnu")


def test_the_search_finds_pieces_of_words_and_counts_follow_it(office, shelf):
    html = page(office, q="ETAGERE")
    assert "Coude 90°" in html and "Joint 40 mm" not in html
    assert "Tous (1)" in html and "À racheter (1)" in html and "Archivés (0)" in html
    html = page(office, q="joint")
    assert "Joint 40 mm" in html and "Tous (3)" in html and "Archivés (1)" in html


def test_a_search_with_no_result_says_so(office, shelf):
    assert escape("Aucun article ne correspond à « robinet ».") in page(office, q="robinet")


def test_the_filter_links_keep_the_search(office, shelf):
    html = page(office, q="joint")
    assert 'href="/depot/?q=joint&amp;filtre=archives"' in html


def test_fifty_rows_a_page_with_neighbours(office, bureau):
    family = factories.family(bureau, name="Pièces d'essai")
    for number in range(queries.LIST_SIZE + 1):
        factories.article(bureau, family, name=f"Pièce d'essai {number:03d}")
    first = page(office, q="piece")
    assert first.count('class="person stock-row') == queries.LIST_SIZE
    assert "Page 1 sur 2" in first and 'href="?q=piece&amp;page=2"' in first
    # Décision 9 : le même changement de page aussi au-dessus de la liste ; en page 1, caché au
    # téléphone et à la tablette (classes du gabarit commun, D-606).
    top = first.index(
        '<nav class="pagination pagination--top pagination--first" '
        'aria-label="Pages, en haut de la liste">'
    )
    assert top < first.index('class="person stock-row') < first.index('aria-label="Pages">')
    second = page(office, q="piece", page="2")
    assert '<nav class="pagination pagination--top" aria-label="Pages, en haut' in second
    assert second.count('class="person stock-row') == 1 and "Pièce d&#x27;essai 050" in second
    assert "Page 2 sur 2" in page(office, q="piece", page="99")


def test_the_top_search_gives_way_to_the_list_search(office, shelf):
    html = page(office)
    assert 'id="recherche-globale"' not in html and 'id="id_q"' in html


def test_the_list_reads_the_same_with_few_or_many_articles(office, bureau, shelf):
    page(office)  # session et réglages déjà lus
    with CaptureQueriesContext(connection) as few:
        page(office)
    family = factories.family(bureau, name="Autres d'essai")
    for number in range(60):
        factories.article(bureau, family, name=f"Article d'essai {number:02d}")
    with CaptureQueriesContext(connection) as many:
        page(office)
    assert len(many) == len(few)


CARD = '<div class="card empty-state"><span class="row-icon i-box" aria-hidden="true"></span>'


def test_an_empty_shelf_invites_to_add_the_first_article(office):
    """B-F13 : une carte, l'icône du dépôt, une phrase, puis l'action suivante."""
    html = page(office)
    new = reverse("stock:article_new")
    assert (
        f'{CARD}<p>Aucun article pour l\'instant.</p><a class="button secondary" '
        f'href="{new}">Nouvel article</a></div>'
    ) in html
    assert 'class="pagination' not in html


@pytest.mark.parametrize(
    ("key", "said"),
    [
        ("a-racheter", "Aucun article à racheter."),
        ("negatif", "Aucun article en stock négatif."),
        ("archives", "Aucun article archivé."),
    ],
)
def test_an_empty_filter_says_what_and_shows_all(office, item, key, said):
    html = page(office, filtre=key)
    assert f'{CARD}<p>{said}</p><a class="button secondary" href="/depot/">' in html
    assert "Voir tous les articles</a></div>" in html


def test_an_empty_search_offers_to_clear_it_and_keeps_the_filter(office, shelf):
    html = page(office, q="robinet", filtre="archives")
    assert '<a class="button secondary" href="/depot/?filtre=archives">Effacer la recherche' in html


def test_an_empty_family_says_so(office, bureau, item):
    family = factories.family(bureau, name="Famille vide")
    html = page(office, famille=str(family.pk))
    assert f"{CARD}<p>Aucun article dans la famille « Famille vide ».</p>" in html


def test_the_take_button_is_for_an_office_person_who_goes_to_the_field(
    login_client, office, office_field, shelf
):
    take = f'href="{reverse("stock:take")}"'
    assert take not in page(office)
    assert take in page(login_client(office_field))


def test_the_family_is_written_once_and_the_place_under_the_name(office, shelf):
    """F7 : la famille est le titre du groupe, plus répétée sous chaque article."""
    html = page(office)
    assert html.count(escape("Joints d'essai")) == 1
    assert '<span class="person-role">Étagère B</span>' in html


def test_a_family_link_shows_that_family_exactly(office, shelf, bureau):
    """F7 : le lien d'une famille montre cette famille seule, pas une recherche de son nom."""
    raccords = shelf["coude"].family
    longer = factories.family(bureau, name="Raccords d'essai, manchons et réductions")
    factories.article(bureau, longer, name="Réduction 3/4", quantity="4")
    html = page(office, famille=raccords.pk)
    assert "Coude 90°" in html and "Réduction 3/4" not in html and "Joint 40 mm" not in html
    assert escape("Famille « Raccords d'essai »") in html and "Toutes les familles" in html
    assert "Tous (1)" in html and "À racheter (1)" in html
    assert f'href="/depot/?famille={raccords.pk}&amp;filtre=a-racheter"' in html
    assert "Réduction 3/4" in page(office, famille="999999")  # famille inconnue : toute la liste
    families = office.get(reverse("stock:families")).content.decode()
    assert f'href="/depot/?famille={raccords.pk}"' in families


def test_a_new_depot_says_to_create_a_family_first(office):
    """R-18 : sans aucune famille, « Nouvel article » dit d'en créer une, avec le lien."""
    html = office.get(reverse("stock:article_new")).content.decode()
    assert "il n'y en a encore aucune" in html
    assert f'<a href="{reverse("stock:families")}">Créer une famille</a>' in html


def test_the_family_hint_goes_once_a_family_exists(office, item):
    html = office.get(reverse("stock:article_new")).content.decode()
    assert "il n'y en a encore aucune" not in html


def test_a_family_row_counts_in_french_and_keeps_rename_at_the_end(office, bureau, shelf):
    """R51-3 : « 0 article », « 1 article », « 2 articles » ; « Retirer », seulement sur une famille
    vide, vient avant « Renommer », qui reste ainsi au bout de chaque rangée."""
    factories.family(bureau, name="Vide")
    factories.article(bureau, shelf["coude"].family, name="Té 90°", quantity="1")
    seuls = factories.family(bureau, name="Un seul")
    factories.article(bureau, seuls, name="Filasse", quantity="1")
    html = office.get(reverse("stock:families")).content.decode()
    rows = html.split('<li class="person stock-family-row">')[1:]
    found = {}
    for row in rows:
        name = re.search(r'\?famille=\d+">([^<]+)</a>', row)
        role = re.search(r'<span class="person-role">([^<]+)</span>', row)
        found[name[1]] = role[1]
        assert row.count(">Renommer<") == 1
        if name[1] == "Vide":
            assert row.index(">Retirer<") < row.index(">Renommer<")
        else:
            assert ">Retirer<" not in row
    joints, raccords = escape("Joints d'essai"), escape("Raccords d'essai")
    assert found == {
        joints: "3 articles, et 4 au total avec les archivés",
        raccords: "2 articles",
        "Un seul": "1 article",
        "Vide": "0 article",
    }


def test_two_people_rename_the_same_family(login_client, bureau, direction, shelf):
    """D-661 : la deuxième, page ouverte avant l'autre, est avertie ; le premier nom reste."""
    family = shelf["coude"].family
    second_one_is_told(
        login_client(bureau),
        login_client(direction),
        reverse("stock:family_rename", args=[family.pk]),
        change={"name": "Raccords laiton"},
        other={"name": "Raccords et coudes"},
        label="Nom de la famille",
    )
    family.refresh_from_db()
    assert family.name == "Raccords laiton"


@pytest.mark.parametrize("page_name", ["family_rename", "article_edit"])
def test_saving_without_a_change_says_so(office, shelf, page_name):
    """Les mots de toute l'application, en information, pas en vert."""
    item = shelf["coude"]
    pk = item.family_id if page_name == "family_rename" else item.pk
    url = reverse(f"stock:{page_name}", args=[pk])
    response = office.post(url, opened(office, url), follow=True)
    assert '<li class="message info">Aucune modification.</li>' in response.content.decode()


# D'une liste au formulaire et à la fiche, puis retour (R51-8) ------------------------------------

BACK = '<a class="back" href="{}"><span class="visually-hidden">{}</span></a>'


def test_a_new_article_starts_in_the_family_on_screen(office, bureau, shelf):
    """La famille qu'on regarde est déjà choisie dans « Nouvel article » ; aussi quand elle est
    encore vide, par les deux boutons."""
    new, raccords = reverse("stock:article_new"), shelf["coude"].family
    link = f"{new}?famille={raccords.pk}"
    assert f'<a class="button i-plus" href="{link}">Nouvel article</a>' in page(
        office, famille=raccords.pk
    )
    assert f'<a class="button i-plus" href="{new}">Nouvel article</a>' in page(office)
    empty = factories.family(bureau, name="Famille vide")
    html = page(office, famille=empty.pk)
    assert html.count(f'href="{new}?famille={empty.pk}">Nouvel article</a>') == 2
    assert f'<option value="{raccords.pk}" selected>' in office.get(link).content.decode()


def test_the_way_back_is_the_list_one_comes_from(office, shelf):
    """« ‹ » de la fiche d'un article, « ‹ » et « Annuler » de « Nouvel article » : la liste telle
    qu'on l'a laissée, famille, filtre et recherche compris ; sans liste, le dépôt."""
    sheet = reverse("stock:article", args=[shelf["coude"].pk])
    new, raccords = reverse("stock:article_new"), shelf["coude"].family
    for url in (sheet, new):
        assert BACK.format(URL, "Retour au dépôt") in office.get(url).content.decode()

    page(office, famille=raccords.pk, filtre="a-racheter", q="coude")
    left = f"/depot/?famille={raccords.pk}&amp;filtre=a-racheter&amp;q=coude"
    back = BACK.format(left, escape(f"Retour à la famille « {raccords.name} »"))
    assert back in office.get(sheet).content.decode()
    for html in (office.get(new).content.decode(), office.post(new, {}).content.decode()):
        assert back in html
        assert f'<a class="button secondary" href="{left}">Annuler</a>' in html

    office.get(reverse("stock:movements"), {"type": "depart"})
    back = BACK.format("/depot/mouvements/?type=depart", "Retour aux mouvements")
    assert back in office.get(sheet).content.decode()
