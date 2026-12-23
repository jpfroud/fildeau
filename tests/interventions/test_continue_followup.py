"""Après « À poursuivre » (recette R12-4, R12-1, D-758, D-759).

R12-4 : sans nouvelle date, le travail reste dans « Pas encore terminées » de l'ouvrier (liste et
tuile), avec « En attente d'une date » et rien à terminer, jusqu'à la nouvelle date du bureau.
R12-1 : la fiche de l'ouvrier dit en tête pourquoi il faut y retourner, même replanifiée, pour
qui y retourne, jusqu'à ce que le travail soit fini. L'heure du serveur est fixée par ``clock``.
"""

import html
import re
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import planning, services
from apps.interventions.models import ContinueReason, Status
from apps.interventions.planning import Appointment
from tests import factories, field_ends

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
MONDAY = date(2027, 1, 4)
TUESDAY = date(2027, 1, 5)
THURSDAY = date(2027, 1, 7)
NOTE = "À poursuivre depuis le 04.01 : pièce manquante, Thermostat 200 litres à commander."


def _moment(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZURICH)


class Clock:
    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch

    def set(self, moment):
        self.monkeypatch.setattr(timezone, "now", lambda: moment)


@pytest.fixture
def clock(monkeypatch):
    clock = Clock(monkeypatch)
    clock.set(_moment(MONDAY, 8))
    return clock


@pytest.fixture
def tom(clock, login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def waiting(clock, bureau, technicien):
    """Planifiée une semaine plus tôt pour lundi matin ; lundi 16:20, « À poursuivre », pièce
    manquante ; puis mardi 8 h, avant que le bureau donne une nouvelle date."""
    clock.set(_moment(MONDAY, 9) - timedelta(days=7))
    job = factories.planned(bureau, [technicien], MONDAY, "matin")
    clock.set(_moment(MONDAY, 16, 20))
    field_ends.to_continue_from(
        job,
        lambda: None,
        actor=technicien,
        token=uuid.uuid4(),
        kind=ContinueReason.PIECE_MANQUANTE,
        reason="Thermostat 200 litres à commander.",
    )
    job.refresh_from_db()
    assert job.status == Status.A_POURSUIVRE
    clock.set(_moment(TUESDAY, 8))
    return job


def _page(response) -> str:
    return html.unescape(response.content.decode())


def _replan(job, bureau, workers, day):
    job.refresh_from_db()
    services.plan_intervention(
        job,
        appointment=Appointment(day, day, "matin", None, None),
        workers=list(workers),
        version=job.version,
        actor=bureau,
    )
    job.refresh_from_db()


def _late_card(page, job) -> str:
    rest = page[page.index('id="pas-terminees"') :]
    found = re.search(rf'<li class="job[^"]*">(?:(?!</li>).)*?{job.number}.*?</li>', rest, re.S)
    assert found, "carte absente de « Pas encore terminées »"
    return found.group(0)


def test_a_job_to_continue_stays_in_not_finished_until_its_new_date(
    clock, tom, waiting, technicien, bureau
):
    """R12-4 : le lendemain, dans « Pas encore terminées » et sur la tuile, « En attente d'une
    date », sans « Terminer » ; une fois la nouvelle date donnée, dans « À venir »."""
    monday = planning.worker_lists(technicien, today=MONDAY)  # le jour même : dans sa journée
    assert [e.intervention.pk for e in monday.today] == [waiting.pk] and monday.late == []
    lists = planning.worker_lists(technicien, today=TUESDAY)
    assert [entry.intervention.pk for entry in lists.late] == [waiting.pk]
    assert lists.late_count == 1
    page = _page(tom.get(reverse("home")))
    assert 'href="/#pas-terminees"' in page or f'href="{reverse("home")}#pas-terminees"' in page
    card = _late_card(page, waiting)
    assert "En attente d'une date" in card
    assert ">Terminer<" not in card and "has-action" not in card
    planning_page = _page(tom.get(reverse("field:planning")))
    assert "En attente d'une date" in _late_card(planning_page, waiting)

    _replan(waiting, bureau, [technicien], THURSDAY)
    lists = planning.worker_lists(technicien, today=TUESDAY)
    assert lists.late == []
    assert [entry.intervention.pk for entry in lists.upcoming] == [waiting.pk]


def test_the_sheet_says_why_to_go_back_until_the_work_is_done(
    clock, tom, waiting, technicien, technicien_b, bureau, login_client
):
    """R12-1 : en tête de la fiche, avec la date du passage, avant et après la nouvelle date,
    pour le collègue qui y retourne aussi ; plus rien une fois le travail fini."""
    url = reverse("field:detail", args=[waiting.number])
    assert NOTE in _page(tom.get(url))
    _replan(waiting, bureau, [technicien, technicien_b], THURSDAY)
    assert waiting.status == Status.PLANIFIEE
    assert NOTE in _page(tom.get(url))
    lou = login_client(technicien_b)
    assert NOTE in _page(lou.get(url))

    clock.set(_moment(THURSDAY, 11))
    field_ends.finish(waiting, actor=technicien, token=uuid.uuid4())
    waiting.refresh_from_db()
    assert waiting.status == Status.TERMINEE
    assert "À poursuivre depuis" not in _page(tom.get(url))


def test_reschedule_starts_with_empty_days_and_refuses_a_past_one(
    clock, waiting, bureau, technicien, login_client
):
    """R12-2 : « Reprogrammer » montre les jours vides et l'ancien rendez-vous au-dessus ; un
    jour passé est refusé (« Cette date est passée. ») et l'intervention reste « À poursuivre »
    dans « À reprogrammer » ; un jour à venir la replanifie."""
    office = login_client(bureau)
    url = reverse("interventions:plan", args=[waiting.number])
    page = _page(office.get(url))
    assert "Était prévu lundi 04.01, " in page
    for name in ("start_date", "end_date"):
        field = re.search(rf'<input[^>]*name="{name}"[^>]*>', page).group(0)
        assert "value=" not in field, name
    data = {
        "version": waiting.version,
        "start_date": MONDAY.isoformat(),
        "end_date": "",
        "slot": "matin",
        "start_time": "",
        "end_time": "",
        "workers": [technicien.pk],
    }
    refused = office.post(url, data)
    assert refused.status_code == 200
    assert "Cette date est passée." in _page(refused)
    waiting.refresh_from_db()
    assert waiting.status == Status.A_POURSUIVRE
    assert waiting.number in _page(office.get(reverse("billing:to_reschedule")))

    data["start_date"] = THURSDAY.isoformat()
    assert office.post(url, data).status_code == 302
    waiting.refresh_from_db()
    assert (waiting.status, waiting.appointment_start_date) == (Status.PLANIFIEE, THURSDAY)
