"""Requêtes des tableaux en nombre fixe (lot F15, research.md R2, plan « Performance ») : la
même chose pour 3 et pour 30 lignes, à chaque rôle du bureau. Données fictives seulement."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from tests import factories
from tests.tables import make
from tests.worksites import make as worksite_make

pytestmark = pytest.mark.django_db


def _worksites(bureau, team, count, start=0):
    today = worksite_make.today()
    for index in range(start, start + count):
        site = worksite_make.worksite(bureau, name=f"Chantier Exemple {index}", manager=team[0])
        make.dated_step(site, bureau, start=today - timedelta(days=5), end=today, team=team)
        make.deposit(site, bureau, "1000.00")
        make.extra_work(site, bureau, "billable")


def _reads(client, url) -> int:
    with CaptureQueriesContext(connection) as captured:
        assert client.get(url).status_code == 200
    return len(captured)


@pytest.mark.parametrize("role", ["office", "boss"])
def test_the_worksites_table_reads_the_same_for_3_and_30(request, role, bureau, technicien):
    make.hourly_rate(bureau)
    client = request.getfixturevalue(role)
    _worksites(bureau, [technicien], 3)
    few = _reads(client, "/tableaux/chantiers/")
    _worksites(bureau, [technicien], 27, start=3)
    assert _reads(client, "/tableaux/chantiers/") == few
    assert _reads(client, "/tableaux/chantiers/export/xlsx/") == _reads(
        client, "/tableaux/chantiers/export/csv/"
    )


def _without_order(bureau, workers, count):
    for _ in range(count):
        factories.planned(bureau, workers, worksite_make.today())


def test_the_no_order_table_reads_the_same_for_3_and_30(office, bureau, technicien, technicien_b):
    _without_order(bureau, [technicien, technicien_b], 3)
    few = _reads(office, "/tableaux/sans-bon/")
    _without_order(bureau, [technicien, technicien_b], 27)
    assert _reads(office, "/tableaux/sans-bon/") == few


def test_the_hours_table_reads_the_same_for_3_and_30(office, make_user, team_hours):
    make_user("tech.essai.0", role="technicien", first_name="Ali", last_name="Essai")
    few = _reads(office, "/tableaux/heures/")
    for index in range(1, 28):
        make_user(f"tech.essai.{index}", role="technicien", first_name="Ali", last_name="Essai")
    assert _reads(office, "/tableaux/heures/") == few


def _finished(bureau, count):
    for _ in range(count):
        factories.force_status(factories.intervention(bureau), "terminee")


def test_the_to_invoice_table_reads_the_same_for_3_and_30(office, bureau):
    _finished(bureau, 3)
    few = _reads(office, "/tableaux/a-facturer/")
    _finished(bureau, 27)
    assert _reads(office, "/tableaux/a-facturer/") == few


def _rules(bureau, count):
    for index in range(count):
        factories.maintenance_rule(bureau, first_due=worksite_make.today() + timedelta(days=index))


def test_the_maintenance_table_reads_the_same_for_3_and_30(office, bureau):
    _rules(bureau, 3)
    few = _reads(office, "/tableaux/entretiens/")
    _rules(bureau, 27)
    assert _reads(office, "/tableaux/entretiens/") == few
