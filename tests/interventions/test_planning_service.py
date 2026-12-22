"""Planifier une intervention : rendez-vous, intervenants, statut et journal (US3, T114).

FR-031, FR-034 (l'ancien rendez-vous reste dans le journal), FR-041 (À planifier ⇄ Planifiée),
FR-047 (aucune modification simultanée écrasée en silence), D-032, D-033.
"""

import threading
import uuid
from datetime import UTC, date, datetime, time

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection

from apps.core.models import AuditEntry
from apps.interventions import fieldwork, planning, services
from apps.interventions.models import Assignment, Intervention, Status
from apps.interventions.planning import Appointment
from tests import factories, field_ends

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
TUESDAY = date(2026, 12, 15)
MORNING = Appointment(MONDAY, MONDAY, "matin")


def _plan(intervention, actor, appointment=MORNING, workers=(), version=None):
    intervention.refresh_from_db()
    return services.plan_intervention(
        intervention,
        appointment=appointment,
        workers=list(workers),
        version=intervention.version if version is None else version,
        actor=actor,
    )


def _journal(intervention, action=None):
    entries = AuditEntry.objects.filter(object_type="intervention", object_id=str(intervention.pk))
    if action:
        entries = entries.filter(action=action)
    return list(entries.order_by("pk"))


def _workers(intervention):
    return set(intervention.assignments.values_list("worker", flat=True))


def test_date_slot_and_one_worker_make_it_planned(bureau, technicien):
    request_ = factories.intervention(bureau)
    result = _plan(request_, bureau, workers=[technicien])
    request_.refresh_from_db()
    assert result.changed
    assert request_.status == Status.PLANIFIEE
    assert Appointment.of(request_) == MORNING
    assignment = Assignment.objects.get(intervention=request_)
    assert (assignment.worker, assignment.assigned_by) == (technicien, bureau)
    assert assignment.assigned_at is not None
    assert request_.version == 2


def test_two_workers_share_the_intervention(bureau, technicien, technicien_b):
    request_ = factories.intervention(bureau)
    _plan(request_, bureau, workers=[technicien, technicien_b])
    assert _workers(request_) == {technicien.pk, technicien_b.pk}


def test_hours_over_several_days(bureau, technicien):
    request_ = factories.intervention(bureau)
    several = Appointment(MONDAY, date(2026, 12, 16), "heure", time(7, 30), time(12))
    _plan(request_, bureau, several, [technicien])
    request_.refresh_from_db()
    assert Appointment.of(request_) == several
    assert request_.status == Status.PLANIFIEE


@pytest.mark.parametrize("partial", ["date-sans-intervenant", "intervenant-sans-date"])
def test_partial_planning_stays_to_plan(bureau, technicien, partial):
    request_ = factories.intervention(bureau)
    if partial == "date-sans-intervenant":
        result = _plan(request_, bureau, MORNING, [])
    else:
        result = _plan(request_, bureau, Appointment(), [technicien])
    request_.refresh_from_db()
    assert result.changed
    assert request_.status == Status.A_PLANIFIER
    assert not _journal(request_, "intervention.status")


@pytest.mark.parametrize("removed", ["date", "intervenants"])
def test_removing_the_date_or_every_worker_goes_back_to_planning(bureau, technicien, removed):
    request_ = factories.planned(bureau, [technicien], MONDAY)
    if removed == "date":
        _plan(request_, bureau, Appointment(), [technicien])
    else:
        _plan(request_, bureau, MORNING, [])
    request_.refresh_from_db()
    assert request_.status == Status.A_PLANIFIER
    status = _journal(request_, "intervention.status")[-1]
    assert (status.old_value, status.new_value) == ("Planifiée", "À planifier")


def test_first_planning_is_journaled_in_order(bureau, technicien):
    request_ = factories.intervention(bureau)
    _plan(request_, bureau, workers=[technicien])
    entries = [
        (e.action, e.field, e.old_value, e.new_value, e.actor)
        for e in _journal(request_)
        if e.action != "intervention.create"
    ]
    assert entries == [
        ("intervention.appointment", "appointment", "", "lundi 14.12.2026, le matin", bureau),
        ("assignment.add", "worker", "", "Tom Terrain", bureau),
        ("intervention.status", "status", "À planifier", "Planifiée", bureau),
    ]


def test_moving_and_removing_a_worker_keep_the_old_appointment_in_the_journal(
    bureau, technicien, technicien_b
):
    request_ = factories.planned(bureau, [technicien, technicien_b], MONDAY)
    _plan(request_, bureau, Appointment(TUESDAY, TUESDAY, "apres_midi"), [technicien])
    request_.refresh_from_db()
    assert request_.status == Status.PLANIFIEE
    moved = _journal(request_, "intervention.appointment")[-1]
    assert moved.old_value == "lundi 14.12.2026, le matin"
    assert moved.new_value == "mardi 15.12.2026, l'après-midi"
    removed = _journal(request_, "assignment.remove")
    assert [(e.field, e.old_value, e.new_value) for e in removed] == [("worker", "Lou Lavabo", "")]
    assert _workers(request_) == {technicien.pk}
    # Le lien est supprimé, rien d'autre (D-033).
    assert Assignment.objects.count() == 1


def test_saving_without_change_writes_nothing(bureau, technicien):
    request_ = factories.planned(bureau, [technicien], MONDAY)
    entries = AuditEntry.objects.count()
    result = _plan(request_, bureau, MORNING, [technicien])
    request_.refresh_from_db()
    assert not result.changed
    assert AuditEntry.objects.count() == entries
    assert request_.version == 2


def test_simultaneous_change_is_refused_without_overwriting(
    bureau, direction, technicien, technicien_b
):
    request_ = factories.intervention(bureau)
    seen = request_.version
    _plan(request_, direction, workers=[technicien])
    with pytest.raises(services.StaleVersionError):
        _plan(
            request_,
            bureau,
            Appointment(TUESDAY, TUESDAY, "journee"),
            [technicien_b],
            version=seen,
        )
    request_.refresh_from_db()
    assert Appointment.of(request_) == MORNING
    assert _workers(request_) == {technicien.pk}


@pytest.mark.parametrize("status", ["terminee", "facturee", "non_facturable", "annulee"])
def test_finished_or_cancelled_interventions_are_not_planned(bureau, technicien, status):
    """« En cours » se replanifie depuis L3 (D-043), « À poursuivre » depuis L4 (D-044)."""
    request_ = factories.planned(bureau, [technicien], MONDAY)
    factories.force_status(request_, status)
    with pytest.raises(services.NotPlannableError, match="ne se planifie plus"):
        _plan(request_, bureau, Appointment(), [])
    request_.refresh_from_db()
    assert request_.status == status
    assert Appointment.of(request_) == MORNING


def test_a_new_worker_must_be_an_active_field_worker(bureau, make_user):
    request_ = factories.intervention(bureau)
    office_only = make_user("bureau.seul", role="bureau")
    inactive = make_user("ancien.tech", role="technicien", is_active=False)
    for worker in (office_only, inactive):
        with pytest.raises(ValidationError, match="ne peut pas être affecté"):
            _plan(request_, bureau, workers=[worker])
    assert not request_.assignments.exists()
    request_.refresh_from_db()
    assert request_.version == 1


def test_direction_who_works_on_site_can_be_assigned(bureau, make_user):
    request_ = factories.intervention(bureau)
    boss = make_user("patron.terrain", role="direction", is_field_worker=True)
    _plan(request_, bureau, workers=[boss])
    assert _workers(request_) == {boss.pk}


def test_a_worker_already_assigned_can_stay_after_deactivation(bureau, technicien):
    request_ = factories.planned(bureau, [technicien], MONDAY)
    technicien.is_active = False
    technicien.save()
    _plan(request_, bureau, Appointment(TUESDAY, TUESDAY, "matin"), [technicien])
    request_.refresh_from_db()
    assert request_.status == Status.PLANIFIEE
    assert _workers(request_) == {technicien.pk}


# Reprogrammer une « À poursuivre » (T146 ; US5-5, D-044) -------------------------------------


def _to_continue(bureau, technicien):
    """Intervention du lundi que le terrain a mise « À poursuivre », avec des heures."""
    request_ = factories.planned(bureau, [technicien], MONDAY)
    Intervention.objects.filter(pk=request_.pk).update(
        created_at=datetime(2026, 12, 10, 9, tzinfo=UTC)
    )
    fieldwork.record_hours(
        request_,
        actor=technicien,
        token=uuid.uuid4(),
        day=MONDAY,
        workers=[technicien],
        duration_minutes=60,
    )
    field_ends.to_continue(
        request_, actor=technicien, token=uuid.uuid4(), kind="piece_manquante", reason="Vanne"
    )
    request_.refresh_from_db()
    return request_


@pytest.mark.parametrize("account", ["technicien", "bureau inactif"])
def test_planning_is_refused_to_an_account_outside_the_office(
    account, bureau, technicien, make_user, monkeypatch
):
    """Le service refuse lui-même un compte hors du bureau (D-044 ; revue GStack de L4)."""
    monkeypatch.setattr(fieldwork, "today", lambda: date(2026, 12, 16))
    actor = technicien
    if account == "bureau inactif":
        actor = make_user("bureau.inactif", role="bureau", is_active=False)
    request_ = _to_continue(bureau, technicien)
    before = (request_.status, request_.version, request_.appointment_start_date)
    with pytest.raises(PermissionDenied):
        _plan(request_, actor, Appointment(TUESDAY, TUESDAY, "matin"), [technicien])
    request_.refresh_from_db()
    assert (request_.status, request_.version, request_.appointment_start_date) == before
    fresh = factories.intervention(bureau)
    with pytest.raises(PermissionDenied):
        _plan(fresh, actor, MORNING, [technicien])
    fresh.refresh_from_db()
    assert fresh.status == Status.A_PLANIFIER and not fresh.assignments.exists()


def test_rescheduling_to_continue_makes_it_planned_again(bureau, technicien, monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: date(2026, 12, 16))
    request_ = _to_continue(bureau, technicien)
    next_week = Appointment(date(2026, 12, 21), date(2026, 12, 21), "matin")
    result = _plan(request_, bureau, next_week, [technicien])
    request_.refresh_from_db()
    assert result.changed
    assert request_.status == Status.PLANIFIEE
    assert Appointment.of(request_) == next_week
    # Le motif et les heures restent (D-035).
    assert (request_.continue_reason_kind, request_.continue_reason) == ("piece_manquante", "Vanne")
    assert request_.time_entries.filter(removed_at__isnull=True).count() == 1
    status = _journal(request_, "intervention.status")[-1]
    assert (status.old_value, status.new_value) == ("À poursuivre", "Planifiée")
    # Le terrain peut de nouveau saisir.
    fieldwork.record_hours(
        request_,
        actor=technicien,
        token=uuid.uuid4(),
        day=date(2026, 12, 16),
        workers=[technicien],
        duration_minutes=30,
    )


def test_same_appointment_and_workers_still_reschedule(bureau, technicien, monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: date(2026, 12, 16))
    request_ = _to_continue(bureau, technicien)
    _plan(request_, bureau, Appointment.of(request_), [technicien])
    request_.refresh_from_db()
    assert request_.status == Status.PLANIFIEE


@pytest.mark.parametrize("missing", ["date", "intervenants"])
def test_rescheduling_needs_a_day_and_a_worker(bureau, technicien, monkeypatch, missing):
    monkeypatch.setattr(fieldwork, "today", lambda: date(2026, 12, 16))
    request_ = _to_continue(bureau, technicien)
    version, journal = request_.version, len(_journal(request_))
    appointment = Appointment() if missing == "date" else MORNING
    workers = [] if missing == "intervenants" else [technicien]
    with pytest.raises(ValidationError, match="reste « À poursuivre »"):
        _plan(request_, bureau, appointment, workers)
    request_.refresh_from_db()
    assert (request_.status, request_.version) == (Status.A_POURSUIVRE, version)
    assert len(_journal(request_)) == journal
    assert _workers(request_) == {technicien.pk}


@pytest.mark.parametrize(
    "appointment",
    [
        Appointment(MONDAY, MONDAY, "heure", time(10), time(9)),
        Appointment(MONDAY, date(2026, 12, 13), "matin"),
        Appointment(MONDAY, MONDAY, ""),
        Appointment(MONDAY, date(2027, 1, 30), "journee"),
        Appointment(MONDAY, None, "matin"),
        Appointment(None, None, "matin"),
    ],
    ids=[
        "heures-inversees",
        "fin-avant-debut",
        "sans-creneau",
        "plus-de-31-jours",
        "sans-dernier-jour",
        "creneau-sans-date",
    ],
)
def test_invalid_appointment_is_refused_before_any_change(bureau, technicien, appointment):
    request_ = factories.intervention(bureau)
    with pytest.raises(ValidationError):
        _plan(request_, bureau, appointment, [technicien])
    request_.refresh_from_db()
    assert request_.status == Status.A_PLANIFIER
    assert not request_.assignments.exists()


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_plannings_do_not_mix(bureau, direction, technicien, technicien_b):
    request_ = factories.intervention(bureau)
    seen = request_.version
    barrier = threading.Barrier(2)
    outcomes, errors = [], []

    def plan(actor, worker, slot):
        try:
            barrier.wait(timeout=10)
            services.plan_intervention(
                Intervention.objects.get(pk=request_.pk),
                appointment=Appointment(MONDAY, MONDAY, slot),
                workers=[worker],
                version=seen,
                actor=actor,
            )
            outcomes.append(slot)
        except services.StaleVersionError:
            outcomes.append("refusé")
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    threads = [
        threading.Thread(target=plan, args=(bureau, technicien, "matin")),
        threading.Thread(target=plan, args=(direction, technicien_b, "apres_midi")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert len(outcomes) == 2
    assert outcomes.count("refusé") == 1
    request_.refresh_from_db()
    winner = next(slot for slot in outcomes if slot != "refusé")
    assert request_.appointment_slot == winner
    expected = technicien if winner == "matin" else technicien_b
    assert _workers(request_) == {expected.pk}
    assert request_.version == 2


# Créneau de la fiche du terrain (look « Noir Premium », M1) ---------------------------------


def test_slot_label_shows_the_hours_alone_on_the_day(bureau, technicien):
    hours = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(8, 0), end_time=time(10, 0)
    )
    # Espaces autour du tiret, comme s1-08 et les cartes du téléphone (T-E13).
    assert planning.slot_label(hours, today=MONDAY) == "08:00 – 10:00"
    assert planning.slot_label(hours, today=TUESDAY) == "lundi 14.12 · 08:00 – 10:00"


def test_slot_label_keeps_the_days_of_a_longer_appointment(bureau, technicien):
    two_days = factories.planned(bureau, [technicien], MONDAY, "matin", end=TUESDAY)
    assert planning.slot_label(two_days, today=MONDAY) == "du lundi 14.12 au mardi 15.12 · matin"


def test_slot_label_of_an_intervention_without_appointment(bureau):
    assert planning.slot_label(factories.intervention(bureau), today=MONDAY) == ""


# Contrat de non-régression du lot F12 (revue R8) : le jour ouvré et la semaine du bureau, tels
# qu'avant le lot ; la carte du jour s'appuie sur eux sans les changer.


# Semaine du bureau relevée avant toute modification du lot F12 : lundi 14.12.2026, jeudi fermé.
OFFICE_WEEK = {
    "shown": ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"],
    "holidays": {"2026-12-17": "Fermeture"},
    "today_column": 1,
    "rows": [
        (
            "technicien.b.test",
            [[("A", "matin"), ("C", "journée")], [("C", "journée")], [], [], [], [], []],
            [
                (1, 4, False, False, "Dépannage – Rue des Essais 11"),
                (1, 4, False, False, "Dépannage – Rue des Essais 13"),
            ],
        ),
        (
            "technicien.test",
            [[("A", "matin")], [("B", "après-midi")], [], [], [], [], []],
            [
                (1, 6, False, False, "Chantier Villa des Essais – Dépose"),
                (1, 3, False, False, "Dépannage – Rue des Essais 11"),
                (4, 4, False, False, "Dépannage – Rue des Essais 12"),
            ],
        ),
    ],
}


def test_working_day_is_unchanged():
    from datetime import timedelta

    from apps.core.models import WorkingDay
    from apps.interventions import closures
    from apps.notifications.worksites import working_day  # même nom avant et après le lot F12

    week = [MONDAY + timedelta(days=n) for n in range(7)]
    assert [working_day(day) for day in week] == [True] * 5 + [False] * 2
    WorkingDay.objects.bulk_create(
        WorkingDay(weekday=weekday)
        if weekday in (0, 6)  # fermé le lundi et le dimanche, ouvert le samedi matin
        else WorkingDay(weekday=weekday, morning_start=time(8), morning_end=time(12))
        for weekday in range(7)
    )
    assert [working_day(day) for day in week] == [False] + [True] * 5 + [False]
    closed = closures.ClosedDays({week[2]: "Fermeture"})
    with closures.use(lambda start, end: closed):
        assert [working_day(day) for day in week] == [False, True, False, True, True, True, False]


def test_working_day_lives_in_the_planning():
    from apps.notifications import worksites

    assert worksites.working_day is planning.working_day


def test_office_week_is_unchanged(bureau, technicien, technicien_b):
    from datetime import timedelta

    from apps.interventions import closures
    from tests.worksites import make

    wednesday, thursday = MONDAY + timedelta(days=2), MONDAY + timedelta(days=3)

    def at(number):  # adresse fixe : le compteur des fabriques dépend de l'ordre des tests
        return {"location_": factories.location(factories.building(number=number))}

    shared = factories.planned(bureau, [technicien, technicien_b], MONDAY, "matin", **at("11"))
    later = factories.planned(bureau, [technicien], TUESDAY, "apres_midi", **at("12"))
    long_one = factories.planned(bureau, [technicien_b], MONDAY, "journee", end=TUESDAY, **at("13"))
    site = make.worksite(bureau, name="Villa des Essais", team=[technicien])
    make.step(site, bureau, label="Dépose", start=MONDAY, end=wednesday, team=[technicien])
    names = {shared.pk: "A", later.pk: "B", long_one.pk: "C"}
    closed = closures.ClosedDays({thursday: "Fermeture"})
    with closures.use(lambda start, end: closed):
        week = planning.office_week(MONDAY, today=MONDAY)
    found = {
        "shown": [day.isoformat() for day in week.shown],
        "holidays": {day.isoformat(): name for day, name in week.holidays.items()},
        "today_column": week.today_column,
        "rows": [
            (
                row.worker.username,
                [
                    [(names[entry.intervention.pk], entry.when) for entry in cell]
                    for cell in row.cells
                ],
                [(bar.start, bar.span, bar.before, bar.after, bar.label) for bar in row.bars],
            )
            for row in week.rows
        ],
    }
    assert found == OFFICE_WEEK
