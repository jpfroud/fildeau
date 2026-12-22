"""Relecture du vrai Safari d'iPhone (22.12.2026) : au téléphone, une carte par ligne avec le titre
de chaque colonne devant sa valeur (R-16), filtres repliés derrière « Filtrer » (R-17), petits
textes (R-89). Le rendu se vérifie au look et dans les essais E2E ; ici, le balisage qui le
porte. Données fictives."""

import re

import pytest
from django.urls import reverse

from apps.tables import columns
from apps.tables.sources import hours, maintenance, no_order, to_invoice, worksites
from tests import factories
from tests.tables import make

pytestmark = pytest.mark.django_db


def test_lists_are_cards_and_the_hours_stay_a_table():
    """Relecture de l'iPad (décision 13, R-113) : une liste a une carte par ligne jusqu'à
    1023 px ; « Heures par mois », un tableau de chiffres, reste un tableau à toute taille."""
    lists = (worksites.TABLE, no_order.TABLE, to_invoice.TABLE, maintenance.TABLE)
    assert all(table.cards for table in lists)
    assert not hours.TABLE.cards


def test_each_cell_carries_the_title_of_its_column(office, team_hours):
    page = office.get(reverse("tables:hours"), {"mois": "2026-11"}).content.decode()
    assert '<table class="tbl">' in page  # « Heures par mois » : un tableau, pas des cartes
    heads = [
        re.sub(r"<abbr [^>]*>.*?</abbr>|<[^>]+>", "", head)
        for head in re.findall(r'<th scope="col"[^>]*>(.*?)</th>', page)
    ]
    labels = re.findall(r'<td class="[^"]*" data-label="([^"]*)">', page)
    assert heads and labels[: len(heads)] == heads
    # Décision 23 : « Heures supplémentaires », « Suppl. » au téléphone (le titre entier reste lu).
    assert "Heures supplémentaires" in heads and "Heures en plus" not in page
    assert (
        '<span class="tbl-head-long">Heures supplémentaires</span><abbr class="tbl-head-short" '
        'aria-hidden="true" title="Heures supplémentaires">Suppl.</abbr>'
    ) in page
    assert '<tr class="tbl-total"><td class="tbl-link" data-label="Personne">Total</td>' in page


def test_no_order_says_what_its_date_and_its_days_count(office, bureau):
    """D-586 : « Intervention » et « Reçue depuis » en tête de colonne ; dans la carte,
    « Demande reçue depuis », qui ne se lit pas comme un écart avec la date."""
    make.created_days_ago(factories.intervention(bureau), 15)
    page = office.get(reverse("tables:no_order")).content.decode()
    heads = re.findall(r'<th scope="col"[^>]*>\s*(?:<a [^>]*>)?\s*([^<]+)', page)
    assert [head.strip() for head in heads[1:3]] == ["Intervention", "Reçue depuis"]
    assert 'data-label="Demande reçue depuis">15 jours<' in page
    assert 'data-label="Intervention">—</td>' in page  # sans rendez-vous


def test_an_absent_value_is_marked_so_the_card_can_leave_it_out():
    column = columns.Column("place", "Lieu")
    shown = columns.display_rows([{"place": None}], [column])[0]
    assert shown[0].absent and shown[0].label == "Lieu"
    assert not columns.display_rows([{"place": "Rue 1"}], [column])[0][0].absent


def test_the_filters_fold_behind_filtrer_with_the_number_chosen(office, team_hours):
    page = office.get(reverse("tables:hours")).content.decode()
    assert '<details class="filters-fold">' in page
    assert (
        '<summary class="button secondary">Filtrer<span id="filters-active"></span></summary>'
        in page
    )
    assert 'hx-select-oob="#filters-active"' in page
    page = office.get(reverse("tables:hours"), {"mois": "2026-11", "q": "x"}).content.decode()
    assert '<span aria-hidden="true"> (2)</span>' in page
    assert " : 2 filtres choisis</span>" in page


def test_an_invalid_filter_is_replaced_and_not_counted(office, team_hours):
    page = office.get(reverse("tables:hours"), {"mois": "pas-un-mois"}).content.decode()
    assert (
        '<summary class="button secondary">Filtrer<span id="filters-active"></span></summary>'
        in page
    )


def test_small_texts_of_the_tables():
    assert dict(no_order.SINCE)[""] == "N'importe quand"
    assert columns.minutes_text(1964 * 60 + 19) == "1'964 h 19"
    assert columns.minutes_text(1000 * 60) == "1'000 h"
    assert columns.minutes_text(96 * 60 + 30) == "96 h 30"
    assert columns.minutes_text(45) == "45 min"
    assert columns.days_text(0) == "Aujourd'hui"
