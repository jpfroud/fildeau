"""Points d'extension du planning pour les notifications (spec 004, T022, T023 ; D-214).

Le planning ne connaît pas l'app des notifications : ces tests passent par de faux auditeurs,
lecteurs et encadrés (``extensions.use``). Sans inscription, le planning garde ses règles.
"""

from datetime import date, time, timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import RequestFactory
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.interventions import billing, extensions, planning, services
from apps.interventions.appointments import Appointment, AppointmentSlot
from apps.interventions.models import ContinueReason, Intervention, Priority, Status
from apps.interventions.services import NotPlannableError, StaleVersionError
from apps.interventions.templatetags.intervention_ui import urgent_of
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


class Recorder:
    """Faux auditeur : garde chaque appel et vérifie qu'il a lieu dans la transaction."""

    def __init__(self):
        self.calls = []

    def __call__(self, intervention, before, after, actor, cause=""):
        assert connection.in_atomic_block
        self.calls.append((intervention.pk, before, after, actor, cause))


def _reader(states: dict):
    """Faux lecteur : l'état donné à chaque intervention connue, une fois par page."""
    calls = []

    def read(interventions):
        calls.append([item.pk for item in interventions])
        return {item.pk: states[item.pk] for item in interventions if item.pk in states}

    read.calls = calls
    return read


def _state(text, rank, short="", tone="wait"):
    return extensions.UrgentState(text, tone, rank, 1, short or text)


# Sans inscription : le planning seul (R11) ----------------------------------------------------


def test_without_registrations_the_planning_keeps_its_rules(bureau, technicien):
    with extensions.use():
        job = factories.planned(bureau, [technicien], MONDAY)
        assert extensions.urgent_states([job]) == {}
        assert extensions.detail_boxes(RequestFactory().get("/"), job) == []
    assert job.status == Status.PLANIFIEE


def test_listeners_see_before_and_after_in_the_transaction(bureau, technicien, technicien_b):
    recorder = Recorder()
    with extensions.use(listeners=[recorder]):
        job = factories.planned(bureau, [technicien], MONDAY)
        factories.planned(bureau, [technicien_b], MONDAY, intervention_=job)
        factories.planned(bureau, [technicien_b], MONDAY, intervention_=job)  # rien ne change
    assert len(recorder.calls) == 2
    _, before, after, actor, cause = recorder.calls[1]
    assert (before.workers, after.workers) == ({technicien.pk}, {technicien_b.pk})
    assert before.status == after.status == Status.PLANIFIEE
    assert (actor, cause) == (bureau, "")


def test_status_changes_of_the_billing_reach_the_listeners(bureau, technicien):
    recorder = Recorder()
    job = factories.planned(bureau, [technicien], MONDAY)
    with extensions.use(listeners=[recorder]):
        billing.apply(job, billing.CANCEL, actor=bureau, version=job.version, reason="Plus utile")
    (_, before, after, _, _) = recorder.calls[0]
    assert (before.status, after.status) == (Status.PLANIFIEE, Status.ANNULEE)
    assert before.workers == after.workers == {technicien.pk}


def test_a_listener_that_refuses_cancels_the_save(bureau, technicien):
    def refuse(*args):
        raise RuntimeError("refusé")

    job = factories.intervention(bureau)
    with extensions.use(listeners=[refuse]), pytest.raises(RuntimeError):
        factories.planned(bureau, [technicien], MONDAY, intervention_=job)
    job.refresh_from_db()
    assert (job.status, job.appointment_start_date) == (Status.A_PLANIFIER, None)


# Urgence : priorité et planification (R2, R15) ---------------------------------------------------


def test_mark_urgent_checks_version_and_status_and_moves_the_version(bureau, technicien):
    job = factories.intervention(bureau)
    statuses = (Status.A_PLANIFIER,)
    current = services.mark_urgent(job, version=job.version, actor=bureau, statuses=statuses)
    assert current.priority == Priority.URGENT
    assert current.version == job.version + 1
    again = services.mark_urgent(job, version=current.version, actor=bureau, statuses=statuses)
    assert again.version == current.version + 1  # un formulaire ouvert avant reçoit « modifiée »
    assert AuditEntry.objects.filter(action="intervention.update", field="priority").count() == 1
    with pytest.raises(StaleVersionError):
        services.mark_urgent(job, version=current.version, actor=bureau, statuses=statuses)
    with pytest.raises(NotPlannableError, match="ne s'envoie plus en urgence"):
        services.mark_urgent(job, version=again.version, actor=bureau, statuses=(Status.EN_COURS,))
    with pytest.raises(PermissionDenied):
        services.mark_urgent(job, version=again.version, actor=technicien, statuses=statuses)


def test_plan_urgent_says_the_cause(bureau, technicien):
    recorder = Recorder()
    job = factories.intervention(bureau)
    with extensions.use(listeners=[recorder]):
        current = Intervention.objects.get(pk=job.pk)
        appointment = Appointment(MONDAY, MONDAY, AppointmentSlot.HEURE, time(9), time(10))
        services.plan_urgent(current, appointment=appointment, workers=[technicien], actor=bureau)
    assert recorder.calls[0][4] == extensions.URGENT


# États des urgences sur les pages du planning (FR-023, FR-024) ------------------------------------


def test_the_dashboard_puts_unanswered_first_and_taken_last(bureau, technicien, monkeypatch):
    # L'ordre entier ; la carte n'en montre que les deux premières (D-207).
    monkeypatch.setattr(planning, "URGENT_ROWS", 4)
    waiting = factories.intervention(bureau, priority=Priority.URGENT)
    plain = factories.intervention(bureau, priority=Priority.URGENT)
    taken = factories.intervention(bureau, priority=Priority.URGENT)
    late = factories.planned(bureau, [technicien], MONDAY, priority=Priority.URGENT)
    reader = _reader(
        {
            waiting.pk: _state("Envoyée à Tom T. · 09:00", 1),
            taken.pk: _state("Prise par Tom T. à 09:04", 3, tone="ok"),
            late.pk: _state("Sans réponse depuis 09:10", 0, tone="late"),
        }
    )
    with extensions.use(readers=[reader]):
        lines = planning.urgent_open(Intervention.objects.all(), today=MONDAY)
    assert [line.intervention for line in lines] == [late, waiting, plain, taken]
    assert lines[0].urgent_state.text == "Sans réponse depuis 09:10"
    assert lines[2].urgent_state is None
    assert len(reader.calls) == 1


def test_the_dashboard_shows_the_state_in_words(office, bureau):
    """En bref dans la pastille de la ligne (maquette s1-13), en entier pour les lecteurs d'écran
    et dans l'infobulle ; sans envoi, la pastille reste « Urgent »."""
    job = factories.intervention(bureau, priority=Priority.URGENT)
    factories.intervention(bureau, priority=Priority.URGENT)
    state = _state("Sans réponse depuis 09:10", 0, "Sans réponse", "late")
    with extensions.use(readers=[_reader({job.pk: state})]):
        page = office.get(reverse("home")).content.decode()
    assert (
        '<span class="badge urg-badge urg-badge--late"><span aria-hidden="true">Sans réponse'
        '</span><span class="visually-hidden">Urgence : Sans réponse depuis 09:10</span></span>'
    ) in page
    assert "· Sans réponse depuis 09:10" in page  # infobulle de la ligne
    # Les urgences sont dessinées deux fois depuis R-112 (D-527) : le tableau de bord, puis le bloc
    # de l'accueil de la tablette ; dans chacun, la seconde urgence, sans envoi, garde « Urgent ».
    desk, tablet = page.split('aria-labelledby="urgentes-tablette"')
    assert tablet.count('<span class="badge urgent">Urgent</span>') == 1
    assert desk.count('<span class="badge urgent">Urgent</span>') == 1


def test_week_bars_say_the_short_state_and_the_full_one(office, bureau, technicien):
    job = factories.planned(bureau, [technicien], MONDAY, priority=Priority.URGENT)
    state = _state("Sans réponse depuis 09:10", 0, "Sans réponse", "late")
    with extensions.use(readers=[_reader({job.pk: state})]):
        page = office.get(reverse("planning:week"), {"semaine": "2026-12-14"}).content.decode()
    assert '<strong class="bar-urgent">Sans réponse</strong>' in page
    assert '<span class="visually-hidden"> (Sans réponse depuis 09:10)</span>' in page


def test_the_month_marks_the_days_of_an_urgency(office, bureau, technicien):
    job = factories.planned(bureau, [technicien], MONDAY, "journee", end=MONDAY + timedelta(days=1))
    Intervention.objects.filter(pk=job.pk).update(priority=Priority.URGENT)
    state = _state("Envoyée à Tom T. · 09:00", 1, "En attente")
    with extensions.use(readers=[_reader({job.pk: state})]):
        page = office.get(reverse("planning:month"), {"mois": "2026-12"}).content.decode()
        days = planning.urgent_days(date(2026, 11, 30), date(2027, 1, 3))
    assert page.count('class="month-urgent i-alert"') == 2
    assert "Urgence : </span>En attente" in page
    assert sorted(days) == [MONDAY, MONDAY + timedelta(days=1)]


def test_urgent_days_keep_the_most_pressing_first_and_stay_in_the_month(bureau, technicien):
    first = factories.planned(bureau, [technicien], MONDAY, priority=Priority.URGENT)
    second = factories.planned(bureau, [technicien], MONDAY, "apres_midi", priority=Priority.URGENT)
    reader = _reader({first.pk: _state("Prise", 3), second.pk: _state("Sans réponse", 0)})
    with extensions.use(readers=[reader]):
        days = planning.urgent_days(MONDAY, MONDAY)
        assert planning.urgent_days(MONDAY + timedelta(days=1), MONDAY + timedelta(days=6)) == {}
    assert [state.text for state in days[MONDAY]] == ["Sans réponse", "Prise"]


def test_the_day_page_shows_the_state_of_each_visit(office, bureau, technicien):
    job = factories.planned(bureau, [technicien], MONDAY, priority=Priority.URGENT)
    state = _state("Prise par Tom T. à 09:04", 3, "Prise", "ok")
    with extensions.use(readers=[_reader({job.pk: state})]):
        page = office.get(reverse("planning:day"), {"jour": "2026-12-14"}).content.decode()
    assert (
        '<span class="urg-state urg-state--ok" title="Prise par Tom T. à 09:04"><span '
        'aria-hidden="true">Prise</span><span class="visually-hidden">Prise par Tom T. à 09:04'
        "</span></span>"
    ) in page


def test_shown_interventions_are_read_once_each(bureau, technicien):
    job = factories.planned(bureau, [technicien], MONDAY)
    found = planning.shown_interventions(
        week=planning.office_week(MONDAY),
        worker_week=planning.worker_week(technicien, MONDAY),
        visits=[job, job],
    )
    assert [item.pk for item in found] == [job.pk]


def test_urgent_of_reads_a_state_by_intervention_or_by_day(bureau):
    job = factories.intervention(bureau)
    state = _state("Proposée à l'équipe · 09:00", 1)
    assert urgent_of({job.pk: state}, job) is state
    assert urgent_of({MONDAY: [state]}, MONDAY) == [state]
    assert urgent_of({}, job) is None
    assert urgent_of(None, job) is None


# Urgence ouverte dans les listes (N-G10, liste t1 n° 4) ------------------------------------


def test_every_list_says_the_open_urgency_next_to_the_state(office, bureau, technicien):
    """« Sans réponse » à côté de l'état dans « À planifier », « Suivi », « À reprogrammer » et
    la recherche, en bref, en entier pour le lecteur d'écran ; une lecture des urgences par
    page."""
    to_plan = factories.intervention(bureau, priority=Priority.URGENT, subject="Fuite urgente")
    planned = factories.planned(bureau, [technicien], MONDAY, priority=Priority.URGENT)
    to_continue = factories.intervention(bureau, priority=Priority.URGENT)
    Intervention.objects.filter(pk=to_continue.pk).update(
        status=Status.A_POURSUIVRE, continue_reason_kind=ContinueReason.ACCES_IMPOSSIBLE
    )
    late = _state("Sans réponse depuis 09:10", 0, "Sans réponse", "late")
    reader = _reader({job.pk: late for job in (to_plan, planned, to_continue)})
    shown = (
        '<span class="urg-state urg-state--late" title="Sans réponse depuis 09:10">'
        '<span aria-hidden="true">Sans réponse</span>'
        '<span class="visually-hidden">Sans réponse depuis 09:10</span></span>'
    )
    pages = {
        reverse("interventions:list"): {},
        reverse("billing:tracking"): {"etat": "toutes"},
        reverse("billing:to_reschedule"): {},
        reverse("search"): {"q": to_plan.number[:4]},
    }
    with extensions.use(readers=[reader]):
        for url, params in pages.items():
            page = office.get(url, params).content.decode()
            assert shown in page, url
    assert len(reader.calls) == len(pages)  # une lecture par page
