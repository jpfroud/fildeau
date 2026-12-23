"""Compteur « Heures du jour » de l'accueil du téléphone (lot F6, T015 ; FR-007, revue
technique constat 4.1), et carte « Heures – <mois> » de la fiche d'un employé (T022, s1-14,
FR-036).

Mardi 22.12.2026, horaires 07:30–12:00 et 13:00–16:30 : à 10:00, 2 h 30 sont comptées.
"""

import re
from datetime import time, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.interventions import timekeeping
from apps.staff.hours import MonthHours
from apps.timesheets import home
from apps.timesheets.models import Overtime
from tests import factories
from tests.timesheets.conftest import AFTER_WEEK, WEEK, at, entered, fictitious_week, hours_entry
from tests.worksites import make

pytestmark = pytest.mark.django_db

TUESDAY = WEEK + timedelta(days=1)
TILE = re.compile(
    r'(?:<a class="mini-tile i-clock" href="(?P<url>[^"]*)">|<li class="mini-tile i-clock">)'
    r'<span class="count">(?P<count>[^<]+)</span> <span class="label">Heures du jour</span>'
)


def _tile(client) -> tuple[str, str]:
    found = TILE.search(client.get("/").content.decode())
    return found.group("count"), found.group("url") or ""


def test_at_ten_the_counter_shows_the_hours_so_far_and_leads_to_my_hours(
    clock, worker, login_client
):
    clock(at(TUESDAY, 10, 0))
    assert _tile(login_client(worker)) == ("2 h 30", "/profil/heures/")


def test_entered_hours_outside_the_ranges_and_noted_overtime_add_up(
    clock, worker, bureau, login_client
):
    clock(at(TUESDAY, 10, 0))
    job = factories.intervention(bureau)
    hours_entry(job, worker, TUESDAY, minutes=60, outside=True)
    hours_entry(job, worker, TUESDAY, time(8, 0), time(9, 0))
    Overtime.objects.create(worker=worker, day=TUESDAY, minutes=30, entered_by=bureau)
    # 2 h 30 de base, 1 h marquée, 30 min notées ; 08:00–09:00 est dans les plages.
    assert _tile(login_client(worker)) == ("4 h", "/profil/heures/")


def test_without_company_hours_the_entered_and_noted_hours(clock, technicien, bureau, login_client):
    entered(technicien)
    clock(at(TUESDAY, 10, 0))
    job = factories.intervention(bureau)
    hours_entry(job, technicien, TUESDAY, time(8, 0), time(9, 0))
    Overtime.objects.create(worker=technicien, day=TUESDAY, minutes=30, entered_by=bureau)
    assert _tile(login_client(technicien)) == ("1 h 30", "/profil/heures/")


def test_a_day_off_counts_nothing(clock, worker, login_client):
    clock(at(WEEK + timedelta(days=5), 10, 0))
    assert _tile(login_client(worker)) == ("0 h", "/profil/heures/")


def _queries(client) -> int:
    with CaptureQueriesContext(connection) as captured:
        assert client.get("/").status_code == 200
    return len(captured)


@pytest.mark.parametrize("with_step", [False, True])
def test_the_counter_costs_a_fixed_number_of_queries(
    clock, worker, bureau, login_client, with_step
):
    """Le compteur lit la journée en onze requêtes, au lieu d'une : dix de plus, avec ou sans
    étape de chantier à l'accueil (dont deux pour le premier jour des heures, recette P50-1)."""
    clock(at(TUESDAY, 10, 0))
    if with_step:
        site = make.worksite(bureau, team=[worker])
        make.step(site, bureau, start=TUESDAY, team=[worker])
        make.step(site, bureau, label="Finitions", start=TUESDAY + timedelta(days=1), team=[worker])
    client = login_client(worker)
    _queries(client)
    counted = _queries(client)
    with timekeeping.use():
        before = _queries(client)
    assert counted - before == 10


# Carte « Heures – <mois> » de la fiche d'un employé (T022) -----------------------------------


def test_the_month_card_of_an_employee(clock, worker, bureau):
    """Même calcul que « Mes heures » : décembre 2026 jusqu'au mardi 29 à 08:00."""
    fictitious_week(worker, bureau)
    assert home.month_card(worker, AFTER_WEEK) == MonthHours(
        title="Heures – décembre 2026",
        worked="147 h 30",
        extra="+ 3 h",
        url=f"/heures/{worker.pk}/",
    )


def test_no_card_for_a_person_without_hours(clock, bureau, technicien):
    assert home.month_card(bureau, AFTER_WEEK) is None
    # Une personne qui n'intervient plus mais a des heures garde sa carte, sans journée de base.
    technicien.is_field_worker = False
    technicien.save(update_fields=["is_field_worker"])
    assert home.month_card(technicien, AFTER_WEEK) is None
    hours_entry(factories.intervention(bureau), technicien, WEEK, time(18), time(19))
    card = home.month_card(technicien, AFTER_WEEK)
    assert (card.worked, card.extra) == ("1 h", "+ 1 h")


def test_the_employee_page_shows_the_card_and_its_tile(clock, worker, direction, login_client):
    page = login_client(direction).get(f"/employes/{worker.pk}/").content.decode()
    assert "Heures – décembre 2026" in page
    # Aucune heure supplémentaire : pas de vert, ce n'est pas une nouvelle (E-F3).
    assert "<dt>Heures supplémentaires</dt><dd>0 h</dd>" in page
    assert f'<a class="staff-tile i-clock" href="/heures/{worker.pk}/">Heures</a>' in page
    # La tuile suffit : plus de « Voir tout » vers la même page (E-G4, D-424).
    assert "Voir tout" not in page
