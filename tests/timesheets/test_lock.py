"""Verrou des semaines validées (lot F6, US2, SC-002, FR-012 à FR-017, D-261, D-266,
research.md R3).

Une semaine validée ne change plus : aucune heure de la personne ne s'y ajoute, ne s'y corrige
ni ne s'y retire, au terrain comme au bureau, tant que la Direction ne la rouvre pas. Absences,
jours fériés, horaires et jours de travail ne touchent pas le relevé : l'écart s'affiche.
"""

import html
import uuid
from datetime import time, timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.core.models import AuditEntry, WorkingDay
from apps.interventions import corrections, fieldwork
from apps.interventions.absences import add_absence
from apps.interventions.models import Absence, Assignment, Intervention, TimeEntry
from apps.notifications.models import Notification
from apps.staff.models import Employee
from apps.timesheets import days, guard, rules, weeks
from apps.timesheets.models import WeekValidation
from tests import factories
from tests.locks import race

from .conftest import (
    AFTER_WEEK,
    WEEK,
    at,
    entered,
    fictitious_week,
    hours_entry,
    set_company_hours,
)

MONDAY = WEEK
TUESDAY = WEEK + timedelta(days=1)
NEXT_MONDAY = WEEK + timedelta(days=7)
EVENING = {"start_time": time(17, 0), "end_time": time(18, 0)}


def _planned(clock, bureau, workers):
    """Intervention reçue avant la semaine (les heures ne vont pas avant la demande)."""
    clock(at(WEEK - timedelta(days=7)))
    found = factories.planned(bureau, workers, WEEK)
    clock(AFTER_WEEK)
    return found


@pytest.fixture
def job(clock, bureau, worker, worker_b):
    return _planned(clock, bureau, [worker, worker_b])


def _version(job) -> int:
    return Intervention.objects.get(pk=job.pk).version


def _field(job, actor, day, workers, **times):
    return fieldwork.record_hours(
        job, actor=actor, token=uuid.uuid4(), day=day, workers=workers, **(times or EVENING)
    )


def _office_add(job, actor, worker, day):
    return corrections.add_hours(
        job, actor=actor, version=_version(job), worker=worker, day=day, **EVENING
    )


def _office_correct(job, actor, entry, day, **times):
    return corrections.correct_hours(
        job, entry.pk, actor=actor, version=_version(job), day=day, **(times or EVENING)
    )


def _validate(people, actor):
    return weeks.validate([person.pk for person in people], WEEK, actor=actor)


def test_every_hours_path_is_refused_in_a_validated_week(job, direction, bureau, worker, worker_b):
    kept = hours_entry(job, worker, TUESDAY, time(10, 0), time(11, 30))
    elsewhere = hours_entry(job, worker, NEXT_MONDAY, time(8, 0), time(9, 0))
    (outcome,) = _validate([worker], direction)
    assert outcome.validated
    count = TimeEntry.objects.count()
    own = guard.locked_message(worker, WEEK, actor=worker)
    office = guard.locked_message(worker, WEEK, actor=bureau)
    assert own == (
        "La semaine du 21 au 27.12.2026 de Tom Terrain est validée : rien n'est enregistré. "
        "Demandez une correction depuis « Mes heures »."
    )
    assert office.endswith("La Direction doit d'abord la rouvrir.")
    attempts = [
        (lambda: _field(job, worker, MONDAY, [worker]), own),
        # À plusieurs, la saisie est refusée entière : rien pour le collègue non plus.
        (
            lambda: _field(job, worker_b, MONDAY, [worker_b, worker]),
            guard.locked_message(worker, WEEK, actor=worker_b),
        ),
        (lambda: fieldwork.remove_time_entry(job, kept.pk, actor=worker), own),
        (lambda: _office_add(job, bureau, worker, MONDAY), office),
        # Correction : l'ancien jour (sortir de la semaine) comme le nouveau (y entrer).
        (lambda: _office_correct(job, bureau, kept, NEXT_MONDAY), office),
        (lambda: _office_correct(job, bureau, elsewhere, MONDAY), office),
        (
            lambda: corrections.remove_hours(job, kept.pk, actor=bureau, version=_version(job)),
            office,
        ),
    ]
    for attempt, message in attempts:
        with pytest.raises(ValidationError) as refused:
            attempt()
        assert refused.value.messages == [message]
    assert TimeEntry.objects.count() == count
    assert not TimeEntry.objects.filter(removed_at__isnull=False).exists()
    # La semaine suivante, ouverte, reste modifiable.
    assert _office_correct(job, bureau, elsewhere, NEXT_MONDAY, **EVENING) is not None


def test_retirer_on_the_phone_in_a_validated_week_shows_the_refusal(
    login_client, job, direction, worker
):
    """« Retirer » une heure d'une semaine validée, au téléphone, sur une intervention encore
    ouverte : le refus et son message, jamais une erreur du serveur (revue GStack du lot F6)."""
    kept = hours_entry(job, worker, TUESDAY, time(10, 0), time(11, 30))
    (outcome,) = _validate([worker], direction)
    assert outcome.validated
    field = login_client(worker)
    response = field.post(reverse("field:hours_remove", args=[job.number, kept.pk]))
    assert response.status_code == 302
    page = html.unescape(field.get(response.url).content.decode())
    assert guard.locked_message(worker, WEEK, actor=worker) in page
    assert TimeEntry.objects.get(pk=kept.pk).removed_at is None


def test_the_same_writes_pass_after_reopening(job, direction, bureau, worker):
    kept = hours_entry(job, worker, TUESDAY, time(10, 0), time(11, 30))
    _validate([worker], direction)
    assert weeks.reopen(worker.pk, WEEK, actor=direction) is None
    added = _field(job, worker, MONDAY, [worker]).added[0]
    corrected = _office_correct(job, bureau, kept, TUESDAY, start_time=time(10), end_time=time(12))
    corrections.remove_hours(job, added.pk, actor=bureau, version=_version(job))
    assert corrected is not None
    (again,) = _validate([worker], direction)
    assert again.validated
    rows = list(WeekValidation.objects.filter(worker=worker, monday=WEEK).order_by("pk"))
    assert [row.reopened_by_id for row in rows] == [direction.pk, None]
    # Le nouveau relevé fige les nouveaux totaux : la correction, pas la saisie retirée.
    tuesday = rows[1].snapshot["days"][1]
    assert [item["text"] for item in tuesday["items"]] == ["10:00–12:00"]
    assert rows[1].snapshot["days"][0]["items"] == []


def test_later_changes_leave_the_record_and_show_the_gap(job, direction, worker):
    _validate([worker], direction)
    # Une absence et des horaires changés après la validation : la garde ne les refuse pas.
    add_absence(
        worker=worker,
        start_date=MONDAY,
        end_date=MONDAY,
        period="journee",
        reason="formation",
        actor=direction,
    )
    set_company_hours(weekdays=(0, 1, 2, 4))
    sheet = days.read([worker], WEEK, WEEK + timedelta(days=6), now=AFTER_WEEK)
    week = sheet.week(worker.pk, WEEK)
    assert [day.total for day in week] == [480, 480, 480, 480, 0, 0, 0]
    assert weeks.differing_days(week) == ["lundi", "jeudi"]
    assert [day.live.total for day in week[:4]] == [0, 480, 480, 0]


def test_an_old_absence_removed_from_the_sheet_leaves_the_record(
    login_client, clock, bureau, direction, worker
):
    """D-429 : une absence se retire de la fiche quel que soit son âge. Un an après, le relevé
    d'une semaine validée ne bouge pas pour autant : l'écart s'affiche (D-266)."""
    clock(AFTER_WEEK)
    fictitious_week(worker, bureau)
    _validate([worker], direction)
    record = WeekValidation.objects.get(worker=worker, monday=WEEK)

    def shown():
        sheet = days.read([worker], WEEK, WEEK + timedelta(days=6), now=AFTER_WEEK)
        week = sheet.week(worker.pk, WEEK)
        return [(day.kind, day.total) for day in week], weeks.differing_days(week)

    before, gaps = shown()
    assert before[3] == (rules.ABSENCE, 0) and gaps == []
    clock(at(WEEK + timedelta(days=365)))
    client = login_client(bureau)
    remove = reverse("planning:absence_remove", args=[Absence.objects.get().pk])
    fiche = reverse("staff:employee_absences", args=[worker.pk])
    assert f'action="{remove}"' in client.get(fiche).content.decode()
    assert client.post(remove, {"back": "employee"}).url == fiche
    assert Absence.objects.get().is_removed
    assert shown() == (before, ["jeudi"])
    record.refresh_from_db()
    assert record.snapshot["days"][3]["kind"] == rules.ABSENCE


def test_a_running_timer_of_the_week_blocks_its_validation(
    clock, bureau, direction, worker, worker_b
):
    solo = _planned(clock, bureau, [worker])
    Assignment.objects.filter(intervention=solo, worker=worker).update(
        started_at=at(WEEK + timedelta(days=2), 9, 15)
    )
    outcomes = {outcome.person.pk: outcome for outcome in _validate([worker, worker_b], direction)}
    # « Pour tous » saute la personne avec la raison et valide les autres.
    assert outcomes[worker_b.pk].validated
    refused = outcomes[worker.pk]
    assert not refused.validated and refused.refusal.code == weeks.TIMER
    assert refused.refusal.text == (
        "Un chronomètre démarré le 23.12.2026 à 09:15 tourne encore sur l'intervention "
        f"n° {solo.number} : terminez-le ou arrêtez-le d'abord."
    )
    assert refused.refusal.number == solo.number
    Assignment.objects.filter(intervention=solo).update(started_at=None)
    (outcome,) = _validate([worker], direction)
    assert outcome.validated


def test_a_colleague_s_timer_on_a_shared_job_blocks_both(job, direction, worker, worker_b):
    Assignment.objects.filter(intervention=job, worker=worker_b).update(
        started_at=at(WEEK + timedelta(days=4), 7)
    )
    outcomes = _validate([worker, worker_b], direction)
    assert [outcome.refusal.code for outcome in outcomes] == [weeks.TIMER, weeks.TIMER]


def test_a_timer_started_before_the_week_does_not_block_it(job, direction, worker):
    Assignment.objects.filter(intervention=job, worker=worker).update(
        started_at=at(WEEK - timedelta(days=1), 18)
    )
    (outcome,) = _validate([worker], direction)
    assert outcome.validated


def test_validation_refusals_give_their_reason(clock, direction, technicien, company_hours):
    person = entered(technicien)
    clock(at(WEEK + timedelta(days=2)))
    (ongoing,) = _validate([person], direction)
    assert ongoing.refusal.code == weeks.ONGOING
    assert ongoing.refusal.text == (
        "Seule une semaine terminée se valide : celle-ci finit le dimanche 27.12.2026."
    )
    clock(AFTER_WEEK)
    (no_canton,) = _validate([person], direction)
    assert no_canton.refusal.code == weeks.CANTON
    WorkingDay.objects.all().delete()
    (no_hours,) = _validate([person], direction)
    assert no_hours.refusal.code == weeks.HOURS
    assert not WeekValidation.objects.exists()


def test_an_office_account_is_not_validated_a_closed_one_is(clock, direction, worker):
    """Recette R48 (D-647) : un compte fermé qui intervenait se valide jusqu'à son dernier jour,
    sans le rouvrir ; un compte qui n'intervient plus sur le terrain, non."""
    worker.is_field_worker = False
    worker.save(update_fields=["is_field_worker"])
    (outcome,) = _validate([worker], direction)
    assert outcome.refusal.code == weeks.ACCOUNT
    assert outcome.refusal.text == (
        "Le compte de Tom Terrain est désactivé ou n'intervient plus sur le terrain : "
        "réactivez-le d'abord."
    )
    assert not WeekValidation.objects.exists()
    worker.is_active, worker.is_field_worker = False, True
    worker.save(update_fields=["is_active", "is_field_worker"])
    Employee.objects.filter(user=worker).update(inactive_since=WEEK + timedelta(days=3))
    (outcome,) = _validate([worker], direction)
    assert outcome.validated and WeekValidation.objects.filter(worker=worker).count() == 1
    assert weeks.reopen(worker.pk, WEEK, actor=direction) is None
    (outcome,) = _validate([worker], direction)
    assert outcome.validated
    # Après son dernier jour : rien à valider.
    (outcome,) = weeks.validate([worker.pk], NEXT_MONDAY, actor=direction)
    assert outcome.refusal.code == weeks.NOT_DUE


def test_the_last_week_validates_from_the_departure(clock, direction, worker):
    """Recette R48-6 (D-647) : parti un mardi, son compte fermé le jour même, sa dernière semaine se
    valide tout de suite, sans attendre le lundi ni rouvrir le compte ; une personne restée, non."""
    (outcome,) = weeks.validate([worker.pk], NEXT_MONDAY, actor=direction)
    assert outcome.refusal.code == weeks.ONGOING
    worker.is_active = False
    worker.save(update_fields=["is_active"])
    (outcome,) = weeks.validate([worker.pk], NEXT_MONDAY, actor=direction)
    assert outcome.validated


def test_reopening_is_refused_for_an_office_account(clock, direction, worker):
    _validate([worker], direction)
    worker.is_field_worker = False
    worker.save(update_fields=["is_field_worker"])
    assert weeks.reopen(worker.pk, WEEK, actor=direction).code == weeks.ACCOUNT
    assert WeekValidation.objects.get(worker=worker).reopened_at is None
    # Une semaine pas validée ne se rouvre pas.
    worker.is_field_worker = True
    worker.save(update_fields=["is_field_worker"])
    assert weeks.reopen(worker.pk, NEXT_MONDAY, actor=direction).code == weeks.NOT_VALIDATED


def test_a_direction_member_who_intervenes_validates_their_own_week(
    clock, direction, company_hours, canton
):
    direction.is_field_worker = True
    direction.save(update_fields=["is_field_worker"])
    (outcome,) = _validate([entered(direction)], direction)
    assert outcome.validated


def test_validation_and_reopening_go_to_the_journal_and_notify_nobody(clock, direction, worker):
    fictitious_week(worker, direction)
    before = Notification.objects.count()
    _validate([worker], direction)
    weeks.reopen(worker.pk, WEEK, actor=direction)
    assert Notification.objects.count() == before
    summary = "Tom Terrain, semaine du 21.12.2026 : 27 h, dont 3 h en plus"
    entries = AuditEntry.objects.filter(action__startswith="timesheet.").order_by("pk")
    assert list(entries.values_list("action", "object_id", "field", "old_value", "new_value")) == [
        ("timesheet.validate", str(worker.pk), "2026-12-21", "", summary),
        ("timesheet.reopen", str(worker.pk), "2026-12-21", summary, ""),
    ]
    assert {entry.actor_id for entry in entries} == {direction.pk}


def test_only_the_direction_validates_or_reopens(clock, bureau, technicien, worker):
    for actor in (bureau, technicien):
        with pytest.raises(PermissionDenied):
            _validate([worker], actor)
        with pytest.raises(PermissionDenied):
            weeks.reopen(worker.pk, WEEK, actor=actor)
    assert not WeekValidation.objects.exists()


# Concurrence (revue technique, constat 1.3) ---------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_an_entry_before_a_validation_is_in_the_record(job, direction, worker):
    outcomes = race(
        lambda: _field(job, worker, MONDAY, [worker]).added[0].pk,
        lambda: [outcome.validated for outcome in _validate([worker], direction)],
    )
    assert outcomes["second"] == [True]
    monday = WeekValidation.objects.get(worker=worker).snapshot["days"][0]
    assert monday["total"] == 540 and len(monday["items"]) == 1


@pytest.mark.django_db(transaction=True)
def test_an_entry_after_a_validation_is_refused(job, direction, worker):
    outcomes = race(
        lambda: [outcome.validated for outcome in _validate([worker], direction)],
        lambda: _field(job, worker, MONDAY, [worker]),
    )
    assert outcomes == {
        "first": [True],
        "second": [guard.locked_message(worker, WEEK, actor=worker)],
    }
    assert not TimeEntry.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_two_validations_at_once_record_one(clock, direction, worker):
    outcomes = race(
        lambda: [outcome.validated for outcome in _validate([worker], direction)],
        lambda: [outcome.refusal.code for outcome in _validate([worker], direction)],
    )
    assert outcomes == {"first": [True], "second": [weeks.ALREADY]}
    assert WeekValidation.objects.count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("entry_first", [True, False], ids=["saisie-d-abord", "validation-d-abord"])
def test_everyone_and_an_entry_for_two_never_deadlock(
    clock, make_user, bureau, direction, company_hours, canton, entry_first
):
    """Les noms (Aubert avant Zeller) contredisent l'ordre des clés : les deux gestes
    verrouillent les comptes par clé croissante, sans erreur ni blocage."""
    zoe = entered(make_user("zoe.zeller", role="technicien", first_name="Zoé", last_name="Zeller"))
    alice = entered(
        make_user("alice.aubert", role="technicien", first_name="Alice", last_name="Aubert")
    )
    assert zoe.pk < alice.pk
    job = _planned(clock, bureau, [zoe, alice])

    def entry():
        return sorted(line.worker_id for line in _field(job, zoe, MONDAY, [alice, zoe]).added)

    def everyone():
        outcomes = weeks.validate([alice.pk, zoe.pk], WEEK, actor=direction)
        return [outcome.person.last_name for outcome in outcomes if outcome.validated]

    outcomes = race(entry, everyone) if entry_first else race(everyone, entry)
    snapshots = {row.worker_id: row.snapshot for row in WeekValidation.objects.all()}
    assert set(snapshots) == {zoe.pk, alice.pk}
    added = TimeEntry.objects.filter(day=MONDAY)
    if entry_first:
        assert outcomes["second"] == ["Aubert", "Zeller"]
        assert added.count() == 2
        assert {pk: s["days"][0]["total"] for pk, s in snapshots.items()} == {
            zoe.pk: 540,
            alice.pk: 540,
        }
    else:
        assert outcomes["second"] == [guard.locked_message(zoe, WEEK, actor=zoe)]
        assert not added.exists()
