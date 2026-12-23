"""Tableau vide (cahier de recette de la recette finale, 22.12.2026) : « rien encore » quand il
n'y a rien du tout, « rien pour ces filtres » quand des lignes existent mais que les filtres les
cachent. « Sans bon reçu » ne dit plus que tout a son bon quand il n'y a rien. Données fictives.
"""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils.html import escape

from apps.interventions.models import Status
from apps.tables import listings
from apps.tables.sources import hours, maintenance, no_order, to_invoice, worksites
from apps.worksites import services
from tests import factories
from tests.tables import make
from tests.worksites import make as sites

pytestmark = pytest.mark.django_db

NONE = "zzz-introuvable"


def _page(client, table, **params):
    return client.get(reverse(listings.LISTINGS[table.slug].view), params).content.decode()


@pytest.mark.parametrize("slug", list(listings.LISTINGS))
def test_with_nothing_at_all_each_table_says_nothing_yet(boss, slug):
    table = listings.LISTINGS[slug].table
    assert table.nothing and table.nothing != table.empty
    for params in ({}, {"q": NONE}):
        page = _page(boss, table, **params)
        assert escape(table.nothing) in page
        assert escape(table.empty) not in page
    # La carte des listes vides mène à la première saisie (recette, P50-9).
    route, label = table.start
    start = f'</p><a class="button secondary" href="{reverse(route)}">{label}</a>'
    assert start in _page(boss, table)


def test_no_order_never_says_that_everything_has_its_work_order(boss, bureau):
    factories.intervention(bureau)
    page = _page(boss, no_order.TABLE, q=NONE)
    assert escape(no_order.TABLE.empty) in page
    assert "ont leur bon" not in page and escape(no_order.TABLE.nothing) not in page


def test_lines_hidden_by_the_filters_are_said_so(boss, bureau, team_hours):
    """Des lignes existent dans chaque tableau ; une recherche qui ne trouve rien le dit."""
    sites.worksite(bureau, name="Villa Une")
    done = factories.intervention(bureau)
    factories.force_status(done, Status.TERMINEE)
    factories.maintenance_rule(bureau, first_due=make.worksite_make.today() + timedelta(days=10))
    for table in (
        worksites.TABLE,
        no_order.TABLE,
        to_invoice.TABLE,
        hours.TABLE,
        maintenance.TABLE,
    ):
        page = _page(boss, table, q=NONE)
        assert escape(table.empty) in page, table.slug
        assert escape(table.nothing) not in page, table.slug
        assert table.start[1] not in page.partition('<div class="card empty-state"')[2], table.slug


def test_a_search_in_the_active_ones_leads_to_the_worksite_found_elsewhere(boss, bureau):
    """Recette R38-11, suite : le tableau s'ouvre sur « Actifs » ; un chantier facturé, cherché par
    son devis ou sa facture, n'y est pas : la page le dit et y mène, les autres filtres gardés."""
    site = sites.worksite(bureau, name="Villa Une", quote_reference="DE-2026-0147")
    sites.worksite(bureau, name="Villa Deux")
    sites.finish(sites.step(site, bureau), bureau)
    services.set_invoice(site, "RE-2027-0031", actor=bureau)
    for typed in ("DE-2026-0147", "RE-2027-0031"):
        page = _page(boss, worksites.TABLE, q=typed, page="2")
        said = f"Aucun chantier ne correspond à «&nbsp;{typed}&nbsp;» dans «&nbsp;Actifs&nbsp;»."
        assert said in page and escape(worksites.TABLE.empty) not in page
        assert f'href="?q={typed}&amp;etat=tous"><span>Voir dans «&nbsp;Tous&nbsp;»' in page
        assert ">1 chantier</span></a>" in page.replace('<span class="dot"> </span>', ">")
    # Dans « Tous », il est là ; et une recherche qui ne trouve rien nulle part ne promet rien.
    assert site.number in _page(boss, worksites.TABLE, q="RE-2027-0031", etat="tous")
    for params in ({"q": "RE-2027-9999"}, {"q": "RE-2027-0031", "reste": "on"}):
        page = _page(boss, worksites.TABLE, **params)
        assert "Voir dans" not in page and escape(worksites.TABLE.empty) in page


def test_a_table_with_lines_reads_nothing_more(boss, bureau, django_assert_max_num_queries):
    """La question « quoi que ce soit ? » n'est posée que pour une page vide."""
    sites.worksite(bureau, name="Villa Une")
    url = reverse(listings.LISTINGS[worksites.TABLE.slug].view)
    boss.get(url)
    with django_assert_max_num_queries(40) as captured:
        boss.get(url)
    assert not any(
        "LIMIT 1" in query["sql"] and "worksites_worksite" in query["sql"]
        for query in captured.captured_queries
    )


@pytest.mark.parametrize("source", [worksites, no_order, hours, maintenance])
def test_the_question_costs_one_query(bureau, source, django_assert_num_queries):
    with django_assert_num_queries(1):
        assert source.anything(bureau, make.worksite_make.today()) is False
