"""Travail prévu sur plusieurs jours (recette R14-1, D-756).

Un travail prévu du lundi 04.01 au mercredi 06.01 : le premier soir, « Terminer » puis
« Enregistrer les heures » ramène à la fiche (« Ce travail continue mardi 05.01 »), sans le
rapport ; le rapport ouvert quand même propose d'abord « Continue mardi 05.01, comme prévu »,
coché, sans motif, et l'intervention reste planifiée aux jours restants, chez l'ouvrier comme
au bureau. Le dernier jour, rien ne change (R10-1). L'heure du serveur est fixée par ``clock``.
"""

import html
import re
import uuid
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.exports import report
from apps.interventions import fieldwork, planning
from apps.interventions.models import Status, Visit, VisitOutcome, VisitProof
from tests import factories, field_ends

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
MONDAY = date(2027, 1, 4)
TUESDAY = date(2027, 1, 5)
WEDNESDAY = date(2027, 1, 6)
CONTINUES = "Heures enregistrées. Ce travail continue mardi 05.01 : rien d'autre à faire ce soir."


def _moment(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZURICH)


class Clock:
    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch

    def set(self, moment):
        self.monkeypatch.setattr(timezone, "now", lambda: moment)


@pytest.fixture
def clock(monkeypatch):
    """L'heure du serveur : le lundi 04.01.2027 à 8 h, sauf avis contraire."""
    clock = Clock(monkeypatch)
    clock.set(_moment(MONDAY, 8))
    return clock


@pytest.fixture
def job(clock, bureau, technicien):
    """Planifié une semaine plus tôt, du lundi au mercredi, toute la journée ; lundi 8 h."""
    clock.set(_moment(MONDAY, 9) - timedelta(days=7))
    intervention = factories.planned(bureau, [technicien], MONDAY, "journee", end=WEDNESDAY)
    clock.set(_moment(MONDAY, 8))
    return intervention


@pytest.fixture
def tom(clock, login_client, technicien):
    return login_client(technicien)


def _url(name, intervention):
    return reverse(f"field:{name}", args=[intervention.number])


def _page(response) -> str:
    return html.unescape(response.content.decode())


def _after(client, response) -> str:
    assert response.status_code == 302, response.status_code
    return _page(client.get(response.url))


def _start(client, intervention):
    client.post(_url("start", intervention), {"token": uuid.uuid4()})
    assert fieldwork.running_timer(intervention) is not None


def _finish(client, intervention, day, start, end):
    """« Terminer » puis « Enregistrer les heures », pour soi."""
    timer = fieldwork.running_timer(intervention)
    data = {
        "token": uuid.uuid4(),
        "day": day.isoformat(),
        "from_timer": "1",
        "timer": timer.reference,
        "workers": [timer.worker.pk],
        "start_time": start,
        "end_time": end,
    }
    return client.post(f"{_url('hours', intervention)}?terminer=1", data, follow=True)


def _report(intervention, **data):
    return {
        "token": uuid.uuid4(),
        "shown": field_ends.shown(intervention),
        "proof": "absent",
        **data,
    }


def _radio(page, value) -> str:
    found = re.search(rf'<input[^>]*name="outcome"[^>]*value="{value}"[^>]*>', page)
    return found.group(0) if found else ""


def test_the_next_planned_day_is_the_next_open_day_of_the_appointment():
    days = SimpleNamespace(appointment_start_date=MONDAY, appointment_end_date=WEDNESDAY)
    assert planning.next_planned_day(days, MONDAY) == TUESDAY
    assert planning.next_planned_day(days, TUESDAY) == WEDNESDAY
    assert planning.next_planned_day(days, WEDNESDAY) is None
    # Avant le premier jour : le lendemain, pas un jour d'avant le rendez-vous.
    assert planning.next_planned_day(days, date(2027, 1, 1)) == MONDAY
    # Du vendredi au lundi : le week-end ne compte pas ; un seul jour : rien ; sans rendez-vous.
    weekend = SimpleNamespace(
        appointment_start_date=date(2027, 1, 8), appointment_end_date=date(2027, 1, 11)
    )
    assert planning.next_planned_day(weekend, date(2027, 1, 8)) == date(2027, 1, 11)
    one = SimpleNamespace(appointment_start_date=MONDAY, appointment_end_date=MONDAY)
    assert planning.next_planned_day(one, MONDAY) is None
    none = SimpleNamespace(appointment_start_date=None, appointment_end_date=None)
    assert planning.next_planned_day(none, MONDAY) is None


def test_finishing_before_the_last_day_goes_back_to_the_sheet(clock, tom, job):
    """(a) Le premier soir, « Enregistrer les heures » ne mène plus au rapport : la fiche, avec
    « Ce travail continue mardi 05.01 » ; « Reprendre le travail » en grand, « Terminer et faire
    signer » en second."""
    _start(tom, job)
    clock.set(_moment(MONDAY, 17))
    response = _finish(tom, job, MONDAY, "08:00", "17:00")
    assert response.redirect_chain[-1][0] == _url("detail", job)
    page = _page(response)
    assert CONTINUES in page
    assert "Il reste le rapport à envoyer." not in page
    actions = page[page.index('class="field-actions"') :]
    assert actions.index("Reprendre le travail") < actions.index("Terminer et faire signer")
    assert 'class="cta i-play">Reprendre le travail' in actions
    assert 'class="button secondary i-report"' in actions
    assert job.time_entries.filter(visit__isnull=True).count() == 1


def test_finishing_on_the_last_day_still_leads_to_the_report(clock, tom, job):
    """Le dernier jour prévu, la suite reste le rapport (R10-1)."""
    clock.set(_moment(WEDNESDAY, 8))
    _start(tom, job)
    clock.set(_moment(WEDNESDAY, 12))
    response = _finish(tom, job, WEDNESDAY, "08:00", "12:00")
    assert response.redirect_chain[-1][0] == _url("visit", job)
    page = _page(response)
    assert "Heures enregistrées. Il reste le rapport à envoyer." in page
    assert _radio(page, "continue") == ""
    sheet = _page(tom.get(_url("detail", job)))
    actions = sheet[sheet.index('class="field-actions"') :]
    assert 'class="button cta i-report"' in actions  # « Terminer et faire signer » en grand


def test_the_report_offers_to_continue_first_and_ticked(clock, tom, job):
    """(b) Premier choix, coché d'avance : « Continue mardi 05.01, comme prévu », sans motif."""
    page = _page(tom.get(_url("visit", job)))
    values = re.findall(r'<input[^>]*name="outcome"[^>]*value="([a-z_]+)"', page)
    assert values == ["continue", "terminee", "a_poursuivre"]
    assert "Continue mardi 05.01, comme prévu" in page
    assert " checked" in _radio(page, "continue")
    assert "Travaux à continuer 05.01, comme prévu" in page  # ligne du récapitulatif


def test_continue_keeps_the_job_planned_for_the_remaining_days(
    clock, tom, job, technicien, bureau, login_client
):
    """Le passage est enregistré avec les heures du jour ; l'intervention reste planifiée du
    lundi au mercredi, sans motif ; mardi, elle est dans « Aujourd'hui » de l'ouvrier, qui la
    démarre ; au bureau, planifiée, et le passage se lit dans le rapport PDF."""
    _start(tom, job)
    clock.set(_moment(MONDAY, 17))
    reference = fieldwork.running_timer(job).reference
    data = _report(
        job, outcome="continue", hours_timer=reference, hours_start="08:00", hours_end="17:00"
    )
    page = _after(tom, tom.post(_url("visit", job), data))
    assert "Rapport envoyé au bureau. Ce travail continue mardi 05.01." in page
    # Le même envoi, sa réponse perdue : l'intervention est encore ouverte, rien ne s'ajoute.
    assert "Déjà enregistré" in _after(tom, tom.post(_url("visit", job), data))
    job.refresh_from_db()
    assert job.status == Status.PLANIFIEE
    assert (job.appointment_start_date, job.appointment_end_date) == (MONDAY, WEDNESDAY)
    visit = Visit.objects.get(intervention=job)
    assert (visit.outcome, visit.continue_reason_kind, visit.continue_reason) == (
        VisitOutcome.CONTINUE,
        "",
        "",
    )
    assert job.time_entries.filter(visit=visit).count() == 1
    assert not job.time_entries.filter(visit__isnull=True).exists()

    clock.set(_moment(TUESDAY, 7, 30))
    lists = planning.worker_lists(technicien, today=TUESDAY)
    assert [entry.intervention.pk for entry in lists.today] == [job.pk]
    assert lists.late == []
    sheet = _page(tom.get(_url("detail", job)))
    assert "Démarrer l'intervention" in sheet
    assert "Continue comme prévu" in sheet  # le passage du lundi

    office = _page(login_client(bureau).get(reverse("interventions:detail", args=[job.number])))
    assert "Continue comme prévu" in office
    assert "À poursuivre" not in office
    data = report.build(job, produced_at=_moment(TUESDAY, 8))
    assert [v.outcome for v in data.visits] == ["Travaux à continuer, comme prévu"]


def test_continue_is_refused_on_the_last_day(clock, tom, job, technicien):
    """Le dernier jour, le choix n'est pas proposé ; envoyé quand même, il est refusé, par le
    formulaire comme par le service (date changée entre l'ouverture et l'envoi)."""
    clock.set(_moment(WEDNESDAY, 9))
    page = _page(tom.get(_url("visit", job)))
    assert _radio(page, "continue") == ""
    response = tom.post(_url("visit", job), _report(job, outcome="continue"))
    assert response.status_code == 200
    assert fieldwork.OUTCOME_REQUIRED in _page(response)
    with pytest.raises(ValidationError) as refused:
        fieldwork.record_visit(
            job,
            lambda: None,
            actor=technicien,
            token=uuid.uuid4(),
            shown=field_ends.shown(job),
            outcome=VisitOutcome.CONTINUE,
            proof=VisitProof.ABSENT,
        )
    assert refused.value.message_dict == {"outcome": [fieldwork.NO_NEXT_DAY]}
    job.refresh_from_db()
    assert job.status == Status.PLANIFIEE
    assert not Visit.objects.filter(intervention=job).exists()


def _card(client, intervention) -> str:
    """La carte de l'intervention sur l'accueil du téléphone."""
    page = _page(client.get(reverse("home")))
    found = re.search(
        rf'<li class="job[^"]*">(?:(?!</li>).)*?{intervention.number}.*?</li>', page, re.S
    )
    assert found, "carte absente de l'accueil"
    return found.group(0)


def test_the_home_card_of_the_second_day_resumes_then_shows_the_running_time(
    clock, tom, job, technicien_b, login_client, bureau
):
    """Recette R14-2 : le deuxième matin, rien ne tourne : le bouton vert « Reprendre le
    travail » sur la carte ; une fois reparti, « En cours depuis 07:40 » et « Terminer » ; le
    temps lancé par un collègue dit son nom."""
    _start(tom, job)
    clock.set(_moment(MONDAY, 17))
    _finish(tom, job, MONDAY, "08:00", "17:00")

    clock.set(_moment(TUESDAY, 7, 30))
    card = _card(tom, job)
    assert 'class="go i-play">Reprendre le travail' in card
    assert "En cours depuis" not in card
    assert card.index("Reprendre le travail") < card.index("Ajouter des photos")  # FR-040

    clock.set(_moment(TUESDAY, 7, 40))
    _start(tom, job)
    card = _card(tom, job)
    assert "En cours depuis 07:40" in card
    assert f'href="{_url("hours", job)}?terminer=1"' in card
    assert "Reprendre le travail" not in card

    clock.set(_moment(TUESDAY, 9))
    job.assignments.create(worker=technicien_b, assigned_by=bureau)
    lou = login_client(technicien_b)
    assert "En cours depuis 07:40 (Tom Terrain)" in _card(lou, job)
