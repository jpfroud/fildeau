"""Chronomètre commun d'une intervention (lot F6, spec 015, US3, FR-022 à FR-024, D-263).

Un seul chronomètre par intervention : le premier « Démarrer » le tient, les autres voient
« Démarrée par … à … » ; « Terminer » propose les mêmes heures à toute l'équipe active et
l'arrête ; chacun, et le bureau, peut l'arrêter sans heures. Les démarrages d'avant le lot se
terminent encore, un par un. L'heure du serveur est fixée par ``clock``.
"""

import html
import re
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry, WorkingDay
from apps.interventions import billing, fieldwork, services
from apps.interventions.models import Assignment, ContinueReason, Status, TimeEntry
from apps.interventions.planning import Appointment
from tests import factories, field_ends, locks

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
DAY = date(2026, 12, 21)  # un lundi
# Passage à l'heure d'été en 2027 : le dimanche 28 mars, de 2 h à 3 h.
DST_EVE = date(2027, 3, 27)


def _moment(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZURICH)


class Clock:
    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch

    def set(self, moment):
        self.monkeypatch.setattr(timezone, "now", lambda: moment)


@pytest.fixture
def clock(monkeypatch):
    """L'heure du serveur : le lundi 21.12.2026 à 10 h, sauf avis contraire."""
    clock = Clock(monkeypatch)
    clock.set(_moment(DAY, 10))
    return clock


def _planned(clock, bureau, workers, day, now):
    """Intervention planifiée une semaine plus tôt, puis l'horloge à ``now``."""
    clock.set(_moment(day - timedelta(days=7), 9))
    intervention = factories.planned(bureau, workers, day)
    clock.set(now)
    return intervention


@pytest.fixture
def planned(clock, bureau, technicien, technicien_b):
    return _planned(clock, bureau, [technicien, technicien_b], DAY, _moment(DAY, 10))


@pytest.fixture
def tom(clock, login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def lou(clock, login_client, technicien_b):
    return login_client(technicien_b)


def _token():
    return str(uuid.uuid4())


def _url(name, intervention):
    return reverse(f"field:{name}", args=[intervention.number])


def _page(response) -> str:
    return html.unescape(response.content.decode())


def _after(client, response) -> str:
    """La page où mène la redirection, avec ses messages."""
    assert response.status_code == 302, response.status_code
    return _page(client.get(response.url))


def _started(intervention, worker):
    return Assignment.objects.get(intervention=intervention, worker=worker).started_at


def _start(client, intervention):
    return client.post(_url("start", intervention), {"token": _token()})


def _finish_page(client, intervention) -> str:
    response = client.get(_url("hours", intervention), {"terminer": "1"})
    assert response.status_code == 200
    return _page(response)


def _finish(client, intervention, timer, workers, **times):
    data = {
        "token": _token(),
        "day": times.pop("day", DAY).isoformat(),
        "from_timer": "1",
        "timer": timer,
        "workers": [worker.pk for worker in workers],
        **times,
    }
    return client.post(_url("hours", intervention), data)


def _checked(page, user) -> bool:
    return re.search(rf'name="workers" value="{user.pk}"[^>]*checked', page) is not None


def _journal(intervention, action):
    return list(
        AuditEntry.objects.filter(
            object_type="intervention", object_id=str(intervention.pk), action=action
        ).order_by("pk")
    )


# Un seul chronomètre ------------------------------------------------------------------------


def test_the_first_start_holds_the_timer_for_the_team(tom, lou, planned, technicien, technicien_b):
    _start(tom, planned)
    assert _started(planned, technicien) == _moment(DAY, 10)
    page = _after(lou, _start(lou, planned))
    assert (
        "L'intervention a déjà été démarrée par Tom Terrain à 10:00 : rien n'est noté, "
        "« Terminer » vaut pour toute l'équipe." in page
    )
    assert _started(planned, technicien_b) is None
    assert len(_journal(planned, "assignment.start")) == 1
    # Chez Lou : qui l'a démarrée et quand, « Terminer », jamais « Démarrer ».
    assert "Démarrée par Tom Terrain à 10:00." in page
    assert "Terminer</a>" in page
    assert "Démarrer l'intervention" not in page
    # Chez Tom : « Démarrée à », sans son nom.
    mine = _page(tom.get(_url("detail", planned)))
    assert "Démarrée à 10:00." in mine
    assert "Démarrée par" not in mine


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_starts_note_one_timer(clock, bureau, technicien, technicien_b):
    planned = _planned(clock, bureau, [technicien, technicien_b], DAY, _moment(DAY, 10))
    outcomes = locks.race(
        lambda: fieldwork.start(planned, actor=technicien, token=_token()),
        lambda: fieldwork.start(planned, actor=technicien_b, token=_token()),
    )
    assert outcomes["first"].changed
    assert not outcomes["second"].changed
    assert outcomes["second"].started_by == "Tom Terrain"
    assert Assignment.objects.filter(intervention=planned, started_at__isnull=False).count() == 1


# « Terminer » pour l'équipe -----------------------------------------------------------------


def test_finish_offers_the_same_hours_to_the_whole_active_team(
    clock, tom, lou, planned, technicien, technicien_b
):
    _start(tom, planned)
    clock.set(_moment(DAY, 11, 30))
    page = _finish_page(lou, planned)
    timer = fieldwork.running_timer(planned)
    assert f'name="timer" value="{timer.reference}"' in page
    assert 'name="start_time" value="10:00"' in page
    assert 'name="end_time" value="11:30"' in page
    assert _checked(page, technicien) and _checked(page, technicien_b)
    assert "(Tom Terrain), fin à l'heure actuelle" in page
    response = _finish(
        lou,
        planned,
        timer.reference,
        [technicien, technicien_b],
        start_time="10:00",
        end_time="11:30",
    )
    assert response.status_code == 302
    entries = TimeEntry.objects.filter(intervention=planned).order_by("worker__last_name")
    assert [(entry.worker, entry.minutes) for entry in entries] == [
        (technicien_b, 90),
        (technicien, 90),
    ]
    assert fieldwork.running_timer(planned) is None
    # Temps arrêté, rapport pas encore envoyé : la grande action est la fin du travail et la
    # signature, « Reprendre le travail » vient en second (constats R10-1, R10-2) ; « Ajouter
    # des heures » reste à chacun (FR-023).
    page = _page(tom.get(_url("detail", planned)))
    actions = page[page.index('class="field-actions"') :]
    assert 'class="button cta i-report"' in actions
    assert actions.index("Terminer et faire signer") < actions.index("Reprendre le travail")
    assert "Démarrer l'intervention" not in page


def test_finish_then_save_leads_to_the_report(clock, tom, planned, technicien):
    """Recette R10-1 : « Terminer » puis « Enregistrer les heures » mène au rapport, avec « Heures
    enregistrées. Il reste le rapport à envoyer. » ; sans « Terminer », la fiche comme avant."""
    _start(tom, planned)
    clock.set(_moment(DAY, 11, 30))
    timer = fieldwork.running_timer(planned)
    data = {
        "token": _token(),
        "day": DAY.isoformat(),
        "from_timer": "1",
        "timer": timer.reference,
        "workers": [technicien.pk],
        "start_time": "10:00",
        "end_time": "11:30",
    }
    response = tom.post(f"{_url('hours', planned)}?terminer=1", data, follow=True)
    assert response.redirect_chain[-1][0] == _url("visit", planned)
    assert "Heures enregistrées. Il reste le rapport à envoyer." in _page(response)


def test_the_next_visit_starts_before_it_can_be_signed(clock, tom, planned, bureau, technicien):
    """Recette R10-1, cas de la deuxième visite : les heures d'un passage déjà signé « À
    poursuivre » ne comptent pas ; à la nouvelle date, la fiche dit « Démarrer l'intervention »,
    puis « Terminer et faire signer » dès que de nouvelles heures sont saisies."""
    _start(tom, planned)
    clock.set(_moment(DAY, 11, 30))
    timer = fieldwork.running_timer(planned).reference
    _finish(tom, planned, timer, [technicien], start_time="10:00", end_time="11:30")
    field_ends.to_continue_from(
        planned,
        lambda: None,
        actor=technicien,
        token=uuid.uuid4(),
        kind=ContinueReason.PIECE_MANQUANTE,
        reason="Thermostat à commander.",
    )
    later = DAY + timedelta(days=2)
    planned.refresh_from_db()
    services.plan_intervention(
        planned,
        appointment=Appointment(later, later, "matin", None, None),
        workers=[technicien],
        version=planned.version,
        actor=bureau,
    )
    clock.set(_moment(later, 8))
    page = _page(tom.get(_url("detail", planned)))
    actions = page[page.index('class="field-actions"') :]
    assert "Démarrer l'intervention" in actions
    assert "Terminer et faire signer" not in actions
    fieldwork.record_hours(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        day=later,
        workers=[technicien],
        start_time=time(7),
        end_time=time(8),
    )
    page = _page(tom.get(_url("detail", planned)))
    actions = page[page.index('class="field-actions"') :]
    assert actions.index("Terminer et faire signer") < actions.index("Reprendre le travail")


def _report(intervention, **data):
    return {
        "token": _token(),
        "shown": field_ends.shown(intervention),
        "outcome": "terminee",
        "proof": "absent",
        **data,
    }


def test_the_report_fills_the_running_hours_and_sends_them(
    clock, tom, planned, technicien, technicien_b
):
    """Recette R10-5 : rapport ouvert pendant que le travail tourne ; le début et la fin sont
    déjà remplis à la place du rappel jaune ; corrigés, ils partent avec le rapport, pour toute
    l'équipe active (comme « Terminer », D-263), dans la même opération."""
    _start(tom, planned)
    clock.set(_moment(DAY, 11, 30))
    page = _page(tom.get(_url("visit", planned)))
    assert 'name="hours_start" value="10:00"' in page
    assert 'name="hours_end" value="11:30"' in page
    assert "Démarré à 10:00 : ces heures partent avec le rapport, pour " in page
    assert "sans saisir vos heures" not in page
    assert "Aucune heure saisie" not in page
    reference = fieldwork.running_timer(planned).reference
    data = _report(planned, hours_timer=reference, hours_start="10:00", hours_end="11:15")
    assert tom.post(_url("visit", planned), data).status_code == 302
    planned.refresh_from_db()
    assert planned.status == Status.TERMINEE
    entries = TimeEntry.objects.filter(intervention=planned)
    assert {(entry.worker_id, entry.start_time, entry.end_time) for entry in entries} == {
        (technicien.pk, time(10), time(11, 15)),
        (technicien_b.pk, time(10), time(11, 15)),
    }
    assert all(entry.visit_id is not None for entry in entries)
    assert fieldwork.running_timer(planned) is None


def test_a_report_with_its_hours_sent_again_is_already_saved(clock, tom, planned):
    """La réponse s'est perdue, le même rapport repart : son démarrage est arrêté par le premier
    envoi, et la page dit « Déjà enregistré »."""
    _start(tom, planned)
    clock.set(_moment(DAY, 11, 30))
    reference = fieldwork.running_timer(planned).reference
    data = _report(planned, hours_timer=reference, hours_start="10:00", hours_end="11:15")
    first = tom.post(_url("visit", planned), data)
    assert "Rapport envoyé au bureau." in _after(tom, first)
    again = _after(tom, tom.post(_url("visit", planned), data))
    assert "Déjà enregistré" in again and "Le récapitulatif a changé" not in again
    assert planned.visits.count() == 1
    assert TimeEntry.objects.filter(intervention=planned).count() == 2


def test_a_report_with_its_hours_after_a_colleague_finished(clock, tom, lou, planned):
    """Un collègue a fini l'intervention, démarrage compris : la page dit qu'elle est fermée et ce
    qui n'est pas gardé, sans proposer de l'envoyer encore."""
    _start(tom, planned)
    clock.set(_moment(DAY, 11, 30))
    reference = fieldwork.running_timer(planned).reference
    times = {"hours_timer": reference, "hours_start": "10:00", "hours_end": "11:15"}
    late = _report(planned, **times)
    assert lou.post(_url("visit", planned), _report(planned, **times)).status_code == 302
    page = _after(tom, tom.post(_url("visit", planned), late))
    assert "Le récapitulatif a changé" not in page and "gardé" in page
    assert planned.visits.count() == 1


def test_a_report_sent_after_midnight_keeps_the_hours_of_the_start_day(
    clock, tom, planned, technicien, technicien_b
):
    """Relecture de R10-5 : rapport ouvert à 23:55 et envoyé après minuit ; les heures montrées
    partent au jour du démarrage, jamais « Choisissez au moins un intervenant. »."""
    _start(tom, planned)
    clock.set(_moment(DAY, 23, 55))
    assert 'name="hours_end" value="23:55"' in _page(tom.get(_url("visit", planned)))
    reference = fieldwork.running_timer(planned).reference
    clock.set(_moment(DAY + timedelta(days=1), 0, 5))
    data = _report(planned, hours_timer=reference, hours_start="10:00", hours_end="23:55")
    response = tom.post(_url("visit", planned), data)
    assert response.status_code == 302, _page(response)
    entries = TimeEntry.objects.filter(intervention=planned)
    assert {(e.worker_id, e.day, e.start_time, e.end_time) for e in entries} == {
        (technicien.pk, DAY, time(10), time(23, 55)),
        (technicien_b.pk, DAY, time(10), time(23, 55)),
    }
    assert fieldwork.running_timer(planned) is None


def test_a_report_showing_a_stopped_start_comes_back_unsaved(clock, tom, lou, planned):
    """Relecture de R10-5 : le démarrage montré par le rapport a été arrêté par un collègue ;
    rien n'est enregistré, la page revient avec le rappel, sans « Choisissez au moins un
    intervenant. »."""
    _start(tom, planned)
    clock.set(_moment(DAY, 11, 30))
    reference = fieldwork.running_timer(planned).reference
    assert lou.post(_url("stop", planned), {"timer": reference}).status_code == 302
    data = _report(planned, hours_timer=reference, hours_start="10:00", hours_end="11:30")
    response = tom.post(_url("visit", planned), data)
    page = _page(response)
    assert response.status_code == 200
    assert "Choisissez au moins un intervenant" not in page
    assert "Le récapitulatif a changé" in page
    assert 'name="hours_timer" value=""' in page or 'name="hours_timer"' not in page
    planned.refresh_from_db()
    assert planned.status == Status.EN_COURS
    assert not planned.visits.exists() and not TimeEntry.objects.filter(intervention=planned)


def test_the_report_removes_the_lunch_break_when_ticked(clock, tom, planned, technicien):
    """Recette R10-6 sur le rapport : la plage contient toute la pause de midi de l'entreprise ;
    « Retirer la pause » cochée, deux lignes d'heures pour chacun."""
    WorkingDay.objects.update_or_create(
        weekday=DAY.weekday(),
        defaults={
            "morning_start": time(7, 30),
            "morning_end": time(12),
            "afternoon_start": time(13),
            "afternoon_end": time(17),
        },
    )
    _start(tom, planned)
    clock.set(_moment(DAY, 14, 30))
    reference = fieldwork.running_timer(planned).reference
    data = _report(
        planned, hours_timer=reference, hours_start="10:00", hours_end="14:30", hours_break="on"
    )
    assert tom.post(_url("visit", planned), data).status_code == 302
    mine = TimeEntry.objects.filter(intervention=planned, worker=technicien).order_by("start_time")
    assert [(e.start_time, e.end_time) for e in mine] == [
        (time(10), time(12)),
        (time(13), time(14, 30)),
    ]


def test_the_report_keeps_a_noon_to_one_job_whole(clock, tom, planned, technicien):
    """Relecture de R10-6 sur le rapport : une urgence de 12:00 à 13:00 pile garde son heure,
    même « Retirer la pause » envoyée cochée."""
    WorkingDay.objects.update_or_create(
        weekday=DAY.weekday(),
        defaults={
            "morning_start": time(7, 30),
            "morning_end": time(12),
            "afternoon_start": time(13),
            "afternoon_end": time(17),
        },
    )
    clock.set(_moment(DAY, 12))
    _start(tom, planned)
    clock.set(_moment(DAY, 13))
    reference = fieldwork.running_timer(planned).reference
    data = _report(
        planned, hours_timer=reference, hours_start="12:00", hours_end="13:00", hours_break="on"
    )
    assert tom.post(_url("visit", planned), data).status_code == 302
    mine = TimeEntry.objects.filter(intervention=planned, worker=technicien)
    assert [(e.start_time, e.end_time) for e in mine] == [(time(12), time(13))]


@pytest.mark.parametrize(
    "times", [{"hours_start": "11:00", "hours_end": "10:00"}, {"hours_start": "", "hours_end": ""}]
)
def test_refused_report_hours_send_nothing(clock, tom, planned, times):
    """Recette R10-5 : des heures fausses ou effacées refusent tout l'envoi ; rien n'est
    enregistré et le travail tourne encore."""
    _start(tom, planned)
    clock.set(_moment(DAY, 11, 30))
    reference = fieldwork.running_timer(planned).reference
    response = tom.post(_url("visit", planned), _report(planned, hours_timer=reference, **times))
    assert response.status_code == 200
    assert not planned.visits.exists()
    assert not TimeEntry.objects.filter(intervention=planned).exists()
    assert fieldwork.running_timer(planned) is not None


def test_a_start_from_another_day_keeps_the_reminder(clock, tom, planned):
    """Recette R10-5 : démarré un autre jour, la durée se règle par « Terminer » (lot F6, R4) ;
    le rapport garde le rappel et son lien."""
    _start(tom, planned)
    clock.set(_moment(DAY + timedelta(days=1), 9))
    page = _page(tom.get(_url("visit", planned)))
    assert 'name="hours_start"' not in page
    assert "sans saisir vos heures" in page


def test_a_second_finish_is_refused_and_records_nothing(
    clock, tom, lou, planned, technicien, technicien_b
):
    _start(tom, planned)
    clock.set(_moment(DAY, 11))
    timer = fieldwork.running_timer(planned).reference
    _finish(tom, planned, timer, [technicien], start_time="10:00", end_time="11:00")
    response = _finish(lou, planned, timer, [technicien_b], start_time="10:00", end_time="11:00")
    assert response.status_code == 200
    assert fieldwork.TIMER_GONE in _page(response)
    assert list(TimeEntry.objects.values_list("worker", flat=True)) == [technicien.pk]


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_finishes_record_once(clock, bureau, technicien, technicien_b):
    planned = _planned(clock, bureau, [technicien, technicien_b], DAY, _moment(DAY, 10))
    fieldwork.start(planned, actor=technicien, token=_token())
    clock.set(_moment(DAY, 11))
    timer = fieldwork.running_timer(planned).reference

    def finish(worker):
        return lambda: fieldwork.record_hours(
            planned,
            actor=worker,
            token=_token(),
            day=DAY,
            start_time=_moment(DAY, 10).time(),
            end_time=_moment(DAY, 11).time(),
            duration_minutes=None,
            workers=[worker],
            from_timer=True,
            timer=timer,
        )

    outcomes = locks.race(finish(technicien), finish(technicien_b))
    assert outcomes["second"] == [fieldwork.TIMER_GONE]
    assert TimeEntry.objects.count() == 1
    assert fieldwork.running_timer(planned) is None


def test_past_midnight_offers_the_elapsed_duration_on_the_start_day(
    clock, tom, planned, technicien
):
    clock.set(_moment(DAY, 22))
    _start(tom, planned)
    clock.set(_moment(DAY + timedelta(days=1), 1, 30))
    page = _finish_page(tom, planned)
    assert f'name="day" value="{DAY.isoformat()}"' in page
    assert 'name="duration_h" value="3"' in page and 'name="duration_min" value="30"' in page
    assert re.search(r'name="outside_hours"[^>]*checked', page)
    assert 'name="start_time" value=' not in page
    assert "la durée écoulée est proposée, au jour du démarrage" in page
    timer = fieldwork.running_timer(planned).reference
    response = _finish(tom, planned, timer, [technicien], duration="3:30", outside_hours="on")
    assert response.status_code == 302
    entry = TimeEntry.objects.get()
    assert (entry.day, entry.minutes, entry.outside_hours) == (DAY, 210, True)
    assert fieldwork.running_timer(planned) is None


def test_beyond_24_hours_nothing_is_offered_and_the_entry_stops_the_timer(
    clock, tom, planned, technicien
):
    clock.set(_moment(DAY, 8))
    _start(tom, planned)
    clock.set(_moment(DAY + timedelta(days=1), 9))
    page = _finish_page(tom, planned)
    assert "Le chronomètre tourne depuis plus de 24 heures" in page
    assert 'name="duration_h" value=' not in page and 'name="duration_min" value=' not in page
    assert 'name="start_time" value=' not in page
    timer = fieldwork.running_timer(planned).reference
    response = _finish(tom, planned, timer, [technicien], start_time="08:00", end_time="17:00")
    assert response.status_code == 302
    assert TimeEntry.objects.get().minutes == 540
    assert fieldwork.running_timer(planned) is None


def test_on_the_clock_change_day_the_real_elapsed_time_is_offered(
    clock, bureau, login_client, technicien
):
    """De 22 h le samedi à 6 h le dimanche du passage à l'heure d'été : 7 h, pas 8 h."""
    planned = _planned(clock, bureau, [technicien], DST_EVE, _moment(DST_EVE, 22))
    client = login_client(technicien)
    _start(client, planned)
    clock.set(_moment(DST_EVE + timedelta(days=1), 6))
    page = _finish_page(client, planned)
    assert f'name="day" value="{DST_EVE.isoformat()}"' in page
    assert 'name="duration_h" value="7"' in page and 'name="duration_min" value="00"' in page


# Arrêter sans enregistrer -------------------------------------------------------------------


def test_any_assigned_worker_can_stop_the_timer_without_hours(tom, lou, planned):
    _start(tom, planned)
    page = _finish_page(lou, planned)
    timer = fieldwork.running_timer(planned).reference
    assert "Arrêter sans enregistrer" in page
    assert f'name="timer" value="{timer}"' in page
    page = _after(lou, lou.post(_url("stop", planned), {"timer": timer}))
    assert "Chronomètre arrêté : aucune heure n'est enregistrée." in page
    assert fieldwork.running_timer(planned) is None
    assert not TimeEntry.objects.exists()
    (entry,) = _journal(planned, "assignment.stop")
    assert (entry.actor.last_name, entry.field, entry.old_value) == (
        "Lavabo",
        "Tom Terrain",
        "21.12.2026 10:00",
    )
    # Le même arrêt, renvoyé : rien ne change.
    page = _after(lou, lou.post(_url("stop", planned), {"timer": timer}))
    assert fieldwork.TIMER_NOT_RUNNING in page
    assert len(_journal(planned, "assignment.stop")) == 1


def test_a_refused_finish_keeps_the_timer_notice_and_its_stop(tom, planned, technicien):
    """« Terminer » envoyé dans la minute du démarrage : fin égale au début, refusé. La page
    revenue reste celle de la fin (formulaire vers « ?terminer=1 ») : la phrase du démarrage et
    « Arrêter sans enregistrer » y restent (QA du lot F6)."""
    _start(tom, planned)
    page = _finish_page(tom, planned)
    finish = f'action="{_url("hours", planned)}?terminer=1"'
    assert finish in page
    timer = fieldwork.running_timer(planned).reference
    data = {
        "token": _token(),
        "day": DAY.isoformat(),
        "from_timer": "1",
        "timer": timer,
        "workers": [technicien.pk],
        "start_time": "10:00",
        "end_time": "10:00",
    }
    response = tom.post(f"{_url('hours', planned)}?terminer=1", data)
    assert response.status_code == 200
    page = _page(response)
    assert "La fin doit suivre le début." in page
    assert finish in page
    assert "Début repris de « Démarrer », fin à l'heure actuelle" in page
    assert "Arrêter sans enregistrer" in page
    assert f'name="timer" value="{timer}"' in page
    assert fieldwork.running_timer(planned).reference == timer
    assert not TimeEntry.objects.exists()


def test_the_office_sees_and_stops_the_timer(clock, login_client, tom, bureau, planned):
    _start(tom, planned)
    office = login_client(bureau)
    detail = reverse("interventions:detail", args=[planned.number])
    page = _page(office.get(detail))
    assert "Chronomètre démarré par Tom Terrain à 10:00." in page
    timer = fieldwork.running_timer(planned).reference
    stop = reverse("interventions:timer_stop", args=[planned.number])
    response = office.post(stop, {"timer": timer})
    assert response.url == detail
    page = _after(office, response)
    assert "Chronomètre arrêté : aucune heure n'est enregistrée." in page
    assert "Chronomètre démarré" not in page
    (entry,) = _journal(planned, "assignment.stop")
    assert entry.actor == bureau
    # Un démarrage d'un autre jour se lit avec sa date.
    clock.set(_moment(DAY, 23))
    _start(tom, planned)
    clock.set(_moment(DAY + timedelta(days=1), 7))
    assert "Chronomètre démarré par Tom Terrain le 21.12.2026 à 23:00." in _page(office.get(detail))


def test_a_technician_cannot_use_the_office_stop(tom, planned):
    _start(tom, planned)
    timer = fieldwork.running_timer(planned).reference
    stop = reverse("interventions:timer_stop", args=[planned.number])
    assert tom.post(stop, {"timer": timer}).status_code == 403
    assert fieldwork.running_timer(planned) is not None


def test_a_worker_not_assigned_cannot_stop(clock, bureau, tom, technicien_b):
    theirs = _planned(clock, bureau, [technicien_b], DAY, _moment(DAY, 10))
    fieldwork.start(theirs, actor=technicien_b, token=_token())
    timer = fieldwork.running_timer(theirs).reference
    assert tom.post(_url("stop", theirs), {"timer": timer}).status_code == 404
    assert fieldwork.running_timer(theirs) is not None


@pytest.mark.parametrize("timer", ["", "abc", "1|pas-une-date", "999999|2026-12-21T10:00:00+01:00"])
def test_a_wrong_reference_changes_nothing(tom, planned, timer):
    _start(tom, planned)
    page = _after(tom, tom.post(_url("stop", planned), {"timer": timer}))
    assert fieldwork.TIMER_NOT_RUNNING in page
    assert fieldwork.running_timer(planned) is not None


# Démarrages d'avant le lot, intervenant retiré ou désactivé ---------------------------------


def test_starts_from_before_the_lot_finish_one_by_one(
    clock, tom, lou, planned, technicien, technicien_b
):
    Assignment.objects.filter(intervention=planned, worker=technicien).update(
        started_at=_moment(DAY, 8)
    )
    Assignment.objects.filter(intervention=planned, worker=technicien_b).update(
        started_at=_moment(DAY, 8, 10)
    )
    clock.set(_moment(DAY, 9))
    assert 'name="start_time" value="08:00"' in _finish_page(tom, planned)
    assert 'name="start_time" value="08:10"' in _finish_page(lou, planned)
    own = fieldwork.running_timer(planned, technicien).reference
    _finish(tom, planned, own, [technicien], start_time="08:00", end_time="09:00")
    assert _started(planned, technicien) is None
    assert _started(planned, technicien_b) == _moment(DAY, 8, 10)
    # Il en reste un : Tom le voit, et son « Démarrer » ne note rien.
    page = _after(tom, _start(tom, planned))
    assert "L'intervention a déjà été démarrée par Lou Lavabo à 08:10" in page
    assert _started(planned, technicien) is None


def test_a_removed_starter_leaves_the_timer_to_the_team(clock, bureau, tom, lou, planned):
    _start(tom, planned)
    planned.refresh_from_db()
    began = fieldwork.running_timer(planned).started_at
    change = {
        "appointment": Appointment(DAY, DAY, "matin", None, None),
        "workers": [planned.assignments.get(worker__last_name="Lavabo").worker],
        "version": planned.version,
        "actor": bureau,
    }
    # Rien ne se perd sans l'accord du bureau (D-900) ; puis le temps continue avec qui reste.
    with pytest.raises(services.RunningTimerError) as asked:
        services.plan_intervention(planned, **change)
    assert fieldwork.running_timer(planned).started_at == began
    services.plan_intervention(planned, **change, timer_agreed=asked.value.subject)
    assert fieldwork.running_timer(planned).started_at == began
    page = _page(lou.get(_url("detail", planned)))
    assert "Terminer" in page and "Reprendre le travail" not in page


def test_a_deactivated_starter_is_not_offered_but_the_timer_finishes(
    clock, tom, lou, planned, technicien, technicien_b
):
    _start(tom, planned)
    technicien.is_active = False
    technicien.save(update_fields=["is_active"])
    clock.set(_moment(DAY, 11))
    page = _finish_page(lou, planned)
    assert f'name="workers" value="{technicien.pk}"' not in page
    assert _checked(page, technicien_b)
    timer = fieldwork.running_timer(planned).reference
    _finish(lou, planned, timer, [technicien_b], start_time="10:00", end_time="11:00")
    assert list(TimeEntry.objects.values_list("worker", flat=True)) == [technicien_b.pk]
    assert fieldwork.running_timer(planned) is None


# Clôture pendant qu'un « Terminer » est ouvert (revue technique, constat 1.5) ---------------


def _close_in_the_field(planned, technicien_b, bureau):
    field_ends.finish(planned, actor=technicien_b, token=_token())


def _complete_at_the_office(planned, technicien_b, bureau):
    planned.refresh_from_db()
    billing.apply(planned, billing.COMPLETE, actor=bureau, version=planned.version)


def _cancel_at_the_office(planned, technicien_b, bureau):
    planned.refresh_from_db()
    billing.apply(planned, billing.CANCEL, actor=bureau, version=planned.version, reason="Erreur")


@pytest.mark.parametrize(
    ("close", "status", "code"),
    [
        (_close_in_the_field, Status.TERMINEE, 302),
        (_complete_at_the_office, Status.TERMINEE, 302),
        (_cancel_at_the_office, Status.ANNULEE, 404),
    ],
    ids=["fin-au-terrain", "terminee-au-bureau", "annulee-au-bureau"],
)
def test_a_finish_left_open_after_closing_records_nothing(
    clock, tom, planned, technicien, technicien_b, bureau, close, status, code
):
    _start(tom, planned)
    clock.set(_moment(DAY, 11))
    _finish_page(tom, planned)
    timer = fieldwork.running_timer(planned).reference
    close(planned, technicien_b, bureau)
    planned.refresh_from_db()
    assert planned.status == status
    assert fieldwork.running_timer(planned) is None
    response = _finish(tom, planned, timer, [technicien], start_time="10:00", end_time="11:00")
    assert response.status_code == code
    assert not TimeEntry.objects.exists()


def _entry(intervention, worker, bureau, **times):
    return TimeEntry.objects.create(
        intervention=intervention, worker=worker, day=DAY, entered_by=bureau, **times
    )


def test_a_forgotten_timer_never_doubles_a_day_already_noted(
    clock, tom, bureau, planned, technicien, technicien_b
):
    """Constat T2c-1 (D-846) : le bureau a noté la journée, le chronomètre oublié tourne encore.
    Le lendemain, « Terminer » ne coche pas qui a déjà ses heures, et le dit ; toute l'équipe les
    a : aucune heure n'est proposée, « Arrêter sans enregistrer » vient avant le formulaire."""
    _start(tom, planned)
    clock.set(_moment(DAY + timedelta(days=1), 7))
    assert _checked(_finish_page(tom, planned), technicien)
    _entry(planned, technicien, bureau, duration_minutes=480)
    page = _finish_page(tom, planned)
    assert not _checked(page, technicien) and _checked(page, technicien_b)
    assert "déjà notées le 21.12.2026 pour vous : pas de coche" in page
    _entry(factories.intervention(bureau), technicien_b, bureau, duration_minutes=60)
    page = _finish_page(tom, planned)
    assert not _checked(page, technicien) and not _checked(page, technicien_b)
    assert "rien n'est proposé, pour ne pas les compter deux fois" in page
    assert "la durée écoulée est proposée" not in page and "21 h" not in page
    assert page.count("Arrêter le chronomètre sans enregistrer ?") == 1
    assert page.index("Arrêter le chronomètre sans enregistrer ?") < page.index('name="day"')


def test_a_page_left_open_never_doubles_hours_noted_meanwhile(
    clock, tom, bureau, planned, technicien, technicien_b
):
    """T2c-1, D-854 : « Terminer » ouverte, puis le bureau note la journée : la page revient une
    fois, sans la coche ; cochée de nouveau, la personne a ces heures en plus."""
    _start(tom, planned)
    clock.set(_moment(DAY + timedelta(days=1), 7))
    page = _finish_page(tom, planned)
    timer = re.search(r'name="timer" value="([^"]+)"', page).group(1)
    _entry(planned, technicien, bureau, duration_minutes=480)
    url = f"{_url('hours', planned)}?terminer=1"
    data = {
        "token": _token(),
        "day": DAY.isoformat(),
        "from_timer": "1",
        "timer": timer,
        "told": "",
        "workers": [technicien.pk, technicien_b.pk],
        "duration_h": "2",
        "duration_min": "0",
        "outside_hours": "on",
    }
    page = _page(tom.post(url, data))
    assert "depuis que cette page est ouverte" in page
    assert not _checked(page, technicien) and _checked(page, technicien_b)
    assert TimeEntry.objects.count() == 1
    told = re.search(r'name="told" value="([^"]*)"', page).group(1)
    assert told == str(technicien.pk)
    response = tom.post(url, data | {"token": _token(), "told": told})
    assert response.status_code == 302
    assert TimeEntry.objects.count() == 3


def test_the_same_day_only_hours_noted_since_the_start_count(
    clock, tom, bureau, planned, technicien
):
    """La matinée ailleurs n'empêche rien ; la journée notée par le bureau pendant que le
    chronomètre tourne ne se compte pas deux fois."""
    _entry(factories.intervention(bureau), technicien, bureau, duration_minutes=60)
    _start(tom, planned)
    clock.set(_moment(DAY, 17))
    _entry(planned, technicien, bureau, start_time=time(8), end_time=time(9))
    page = _finish_page(tom, planned)
    assert _checked(page, technicien) and "déjà notées" not in page
    _entry(planned, technicien, bureau, duration_minutes=480)
    assert not _checked(_finish_page(tom, planned), technicien)


def test_already_started_yesterday_says_the_day(login_client, bureau, technicien):
    """D-901 : « à 07:40 » sans dire que c'était la veille."""
    yesterday = timezone.localdate() - timedelta(1)
    job = factories.planned(bureau, [technicien], yesterday, "journee", end=timezone.localdate())
    began = timezone.now() - timedelta(days=1)
    job.status = Status.EN_COURS
    job.save(update_fields=["status"])
    Assignment.objects.filter(intervention=job).update(started_at=began)
    page = _after(client := login_client(technicien), _start(client, job))
    assert f"déjà démarrée le {timezone.localtime(began):%d.%m.%Y à %H:%M}" in page
