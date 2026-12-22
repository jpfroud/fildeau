"""Page commune des tableaux (lot F15, FR-009, FR-010, FR-028, data-model.md « Colonnes d'un
tableau ») : filtres dans l'adresse, valeur inconnue ignorée, tri par les titres, pages de 50
lignes, nombre de lignes filtrées, phrase du tableau vide, tableau lisible au lecteur d'écran.
"""

import re

import pytest
from django.urls import reverse
from django.utils.html import escape

from apps.worksites import finance

pytestmark = pytest.mark.django_db

URL = "/tableaux/chantiers/"


def _numbers(page: str) -> list[str]:
    return re.findall(r'<a href="/essai/\d+/">(E-\d{5})</a>', page)


def test_the_table_reads_as_a_table(office, trial):
    page = office.get(URL).content.decode()
    assert '<div class="table-wrap tbl-frame" role="region" aria-labelledby="tbl-titre"' in page
    assert 'tabindex="0"' in page
    assert (
        '<caption id="tbl-titre" class="visually-hidden">Essai, 4 lignes, page 1 sur 1</caption>'
        in page
    )
    for label in ("Numéro", "Client", "Montant"):
        assert f">{label}</a></th>" in page
    assert page.count('<th scope="col"') == 3
    assert 'aria-sort="ascending"' in page
    assert _numbers(page) == ["E-00001", "E-00002", "E-00003", "E-00004"]
    assert "<strong>4 lignes</strong>" in page


def test_sort_and_filters_stay_in_the_address(office, trial):
    page = office.get(URL, {"tri": "amount", "ordre": "desc", "etat": "ouvert"}).content.decode()
    assert _numbers(page) == ["E-00003", "E-00001"]
    assert "<strong>2 lignes</strong>" in page
    assert 'aria-sort="descending"' in page
    # Recette R55-1 (D-786) : le lien ramène au titre de la colonne triée.
    assert 'href="?tri=amount&amp;ordre=asc&amp;etat=ouvert#col-amount"' in page
    # Le tri reste quand on filtre : « Trier par » et « Ordre » partent avec les filtres (R55-8).
    assert '<option value="amount" selected>' in page
    assert '<option value="desc" selected>Décroissant</option>' in page
    export = reverse("tables:export", args=["chantiers", "xlsx"])
    assert f'href="{export}?tri=amount&amp;ordre=desc&amp;etat=ouvert"' in page


def test_an_unknown_filter_value_is_ignored_without_error(office, trial):
    response = office.get(URL, {"etat": "n'importe", "tri": "inconnue", "page": "zéro"})
    assert response.status_code == 200
    page = response.content.decode()
    assert _numbers(page) == ["E-00001", "E-00002", "E-00003", "E-00004"]
    assert "errorlist" not in page


def test_search_keeps_the_matching_rows(office, trial):
    page = office.get(URL, {"q": "  sacha  "}).content.decode()
    assert _numbers(page) == ["E-00001"]
    assert 'value="sacha"' in page


def test_pages_hold_fifty_rows_and_keep_the_query(office, trial):
    trial(120)
    page = office.get(URL, {"etat": "", "page": "2"}).content.decode()
    assert len(_numbers(page)) == 50
    assert _numbers(page)[0] == "E-00051"
    assert "<strong>120 lignes</strong>" in page
    assert "Page 2 sur 3" in page
    assert 'href="?etat=&amp;page=3"' in page
    assert "Le fichier contient toute la liste filtrée (120 lignes)" in page
    # Décision 9 : le même changement de page aussi au-dessus de la liste.
    assert page.count('<nav class="pagination') == 2
    # En page 2, les pages du haut se montrent à toutes les largeurs (D-606).
    top = page.index(
        '<nav class="pagination pagination--top" aria-label="Pages, en haut de la liste">'
    )
    assert top < page.index("<table") < page.index('<nav class="pagination" aria-label="Pages">')


def test_one_page_has_no_page_links_and_no_general_search(office, boss, trial):
    """Décision 9 : rien au-dessus d'une seule page ; décision 15 (D-140) : la page a sa
    recherche, pas celle de l'en-tête."""
    trial(10)
    page = office.get(URL).content.decode()
    assert 'class="pagination"' not in page
    assert 'id="recherche-globale"' not in page
    assert 'id="recherche-globale"' in boss.get(reverse("tables:stats")).content.decode()


def test_an_empty_table_says_so_without_export(office, trial):
    trial(0)
    page = office.get(URL).content.decode()
    # F12 : une seule phrase, sans « 0 ligne » ; D-606 : dans la carte commune des listes vides.
    assert (
        '<div class="card empty-state" role="status"><span class="row-icon i-chart" '
        'aria-hidden="true"></span><p>Aucune ligne ne correspond à ces filtres (essai).</p>'
    ) in page
    assert "0 ligne" not in page
    assert "Exporter" not in page
    assert "<table" not in page


def test_office_never_gets_the_direction_column_even_by_its_sort_key(office, boss, trial):
    page = office.get(URL, {"tri": "profit", "ordre": "desc"}).content.decode()
    assert "Rentabilité" not in page
    assert 'aria-sort="ascending"' in page  # tri par défaut, comme sans clé
    assert _numbers(page) == ["E-00001", "E-00002", "E-00003", "E-00004"]
    direction = boss.get(URL).content.decode()
    assert ">Rentabilité</a></th>" in direction


def test_the_profit_note_follows_the_profit_column(office, boss, sites):
    """Réserve sous le tableau (décision 20, D-430 et D-411) : celle de la fiche du chantier, pour
    la Direction, jamais pour le Bureau."""
    note = escape(finance.PROFIT_RESERVE)
    assert note in boss.get("/tableaux/chantiers/").content.decode()
    assert note not in office.get("/tableaux/chantiers/").content.decode()
