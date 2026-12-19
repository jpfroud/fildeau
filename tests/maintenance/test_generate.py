"""Passage quotidien (US2 ; FR-005, FR-006, FR-017, FR-018 ; TM-051) : la demande de chaque
échéance, une seule fois, au bon jour ; une erreur sur un entretien n'arrête pas les autres."""

import datetime
import logging

import pytest
from django.db import IntegrityError

from apps.core.models import AuditEntry
from apps.interventions.models import (
    Intervention,
    InterventionCounter,
    Kind,
    Priority,
    Status,
)
from apps.maintenance import generate, notify
from apps.maintenance.models import MaintenanceRule, Occurrence, State
from tests import factories

pytestmark = pytest.mark.django_db

AUG_1 = datetime.date(2027, 8, 1)
AUG_31 = datetime.date(2027, 8, 31)


@pytest.fixture
def announced():
    """Ce que le passage annonce aux notifications, sans les notifications elles-mêmes."""
    found = {"requests_created": [], "requests_failed": []}
    saved = {event: list(listeners) for event, listeners in notify._listeners.items()}
    for event, listeners in notify._listeners.items():
        listeners[:] = [found[event].append]
    yield found
    for event, listeners in saved.items():
        notify._listeners[event][:] = listeners


def _journal(intervention):
    return list(
        AuditEntry.objects.filter(object_type="intervention", object_id=str(intervention.pk))
        .order_by("at", "id")
        .values_list("action", flat=True)
    )


def test_the_request_is_created_on_its_creation_day(rule, bureau, announced):
    assert generate.run(datetime.date(2027, 7, 31)).created == []
    summary = generate.run(AUG_1)
    [job] = summary.created
    job.refresh_from_db()
    assert job.status == Status.A_PLANIFIER
    assert job.priority == Priority.NORMAL
    assert job.kind == Kind.ENTRETIEN
    assert job.due_date == AUG_31
    assert (job.subject, job.description) == (rule.subject, rule.description)
    assert (job.location_id, job.requester_id) == (rule.location_id, rule.requester_id)
    assert job.created_by == bureau
    assert _journal(job) == ["intervention.create", "intervention.maintenance"]
    assert Occurrence.objects.get(rule=rule).intervention == job
    assert summary.line() == "RESULT maintenance created=1 deferred=0 errors=0"
    assert announced["requests_created"] == [[job]]


def test_a_second_pass_creates_nothing(rule, announced):
    generate.run(AUG_1)
    second = generate.run(AUG_1)
    assert second.created == []
    assert second.line() == "RESULT maintenance created=0 deferred=0 errors=0"
    assert Occurrence.objects.filter(rule=rule).count() == 1
    # Rien à annoncer : une notification par passage qui crée au moins une demande.
    assert len(announced["requests_created"]) == 1


def test_the_author_is_kept_even_when_deactivated(rule, bureau):
    bureau.is_active = False
    bureau.save(update_fields=["is_active"])
    [job] = generate.run(AUG_1).created
    assert job.created_by == bureau


def test_after_an_outage_every_missed_due_date_is_created(bureau):
    rule = factories.maintenance_rule(
        bureau, every=1, unit="week", first_due=datetime.date(2027, 3, 1), lead_days=0
    )
    summary = generate.run(datetime.date(2027, 3, 22))
    assert [job.due_date for job in summary.created] == [
        datetime.date(2027, 3, 1),
        datetime.date(2027, 3, 8),
        datetime.date(2027, 3, 15),
        datetime.date(2027, 3, 22),
    ]
    assert Occurrence.objects.filter(rule=rule).count() == 4


def test_nothing_before_the_counting_day_nor_after_the_end(bureau):
    rule = factories.maintenance_rule(
        bureau,
        every=1,
        first_due=datetime.date(2027, 1, 31),
        counts_from=datetime.date(2027, 3, 1),
        ends_on=datetime.date(2027, 4, 30),
        lead_days=0,
    )
    summary = generate.run(datetime.date(2027, 12, 31))
    assert [job.due_date for job in summary.created] == [
        datetime.date(2027, 3, 31),
        datetime.date(2027, 4, 30),
    ]
    assert generate.run(datetime.date(2028, 6, 1)).created == []
    assert rule.occurrences.count() == 2


def test_the_guard_creates_fifty_and_defers_the_rest(bureau, caplog):
    factories.maintenance_rule(
        bureau, every=1, unit="day", first_due=datetime.date(2027, 1, 1), lead_days=0
    )
    with caplog.at_level(logging.WARNING, logger="apps.maintenance.generate"):
        summary = generate.run(datetime.date(2027, 3, 1))
    assert len(summary.created) == 50
    # Du 01.01 au 01.03.2027 : 60 échéances, 50 créées, 10 au passage suivant.
    assert summary.deferred == 10
    assert summary.line() == "RESULT maintenance created=50 deferred=10 errors=0"
    assert "10 échéances au passage suivant" in caplog.text
    following = generate.run(datetime.date(2027, 3, 1))
    assert (len(following.created), following.deferred) == (10, 0)


def test_a_close_due_date_is_created_at_the_next_pass(bureau):
    """Enregistré le 20.08 pour le 31.08 avec 30 jours d'avance : créée au passage suivant."""
    rule = factories.maintenance_rule(bureau, counts_from=datetime.date(2027, 8, 20))
    [job] = generate.run(datetime.date(2027, 8, 21)).created
    assert job.due_date == AUG_31
    assert rule.occurrences.count() == 1


@pytest.mark.parametrize("status", ["annulee", "terminee"])
def test_a_cancelled_or_finished_request_still_serves_its_due_date(rule, status):
    [job] = generate.run(AUG_1).created
    factories.force_status(job, status)
    assert generate.run(datetime.date(2027, 8, 31)).created == []


@pytest.mark.parametrize("state", [State.SUSPENDED, State.STOPPED])
def test_suspended_and_stopped_rules_create_nothing(rule, state):
    MaintenanceRule.objects.filter(pk=rule.pk).update(state=state)
    assert generate.run(AUG_1).created == []


def test_the_pass_makes_an_open_screen_stale(rule):
    before = rule.version
    generate.run(AUG_1)
    rule.refresh_from_db()
    assert rule.version == before + 1


def _broken_create(monkeypatch, failing_rule):
    original = generate.create_intervention

    def create(**kwargs):
        if kwargs["subject"] == failing_rule.subject:
            raise IntegrityError("Rue des Essais 1 : ligne refusée, objet confidentiel")
        return original(**kwargs)

    monkeypatch.setattr(generate, "create_intervention", create)


def test_an_error_on_one_rule_leaves_the_others(bureau, monkeypatch, caplog, announced):
    broken = factories.maintenance_rule(bureau, subject="Objet confidentiel")
    fine = factories.maintenance_rule(bureau)
    _broken_create(monkeypatch, broken)
    with caplog.at_level(logging.ERROR, logger="apps.maintenance.generate"):
        summary = generate.run(AUG_1)
    assert [job.due_date for job in summary.created] == [AUG_31]
    assert summary.created[0].subject == fine.subject
    assert summary.errors == 1
    assert summary.line() == "RESULT maintenance created=1 deferred=0 errors=1"
    assert not broken.occurrences.exists()
    assert f"entretien n° {broken.pk} : échéance 2027-08-31 non servie (IntegrityError)" in (
        caplog.text
    )
    assert "confidentiel" not in caplog.text
    assert "Rue des Essais" not in caplog.text
    assert announced["requests_failed"] == [[broken]]


def test_a_failure_is_noted_once_per_due_date(bureau, monkeypatch, announced):
    broken = factories.maintenance_rule(bureau, subject="Objet confidentiel")
    _broken_create(monkeypatch, broken)
    generate.run(AUG_1)
    generate.run(datetime.date(2027, 8, 2))
    entries = AuditEntry.objects.filter(action="maintenance.failed", object_id=str(broken.pk))
    assert list(entries.values_list("actor", "field", "new_value")) == [
        (None, "due_date", "2027-08-31")
    ]
    # Signalé au bureau la première fois seulement ; la passe réessaie chaque jour.
    assert announced["requests_failed"] == [[broken]]
    monkeypatch.undo()
    [job] = generate.run(datetime.date(2027, 8, 3)).created
    assert job.due_date == AUG_31


def test_a_forced_violation_leaves_no_request_and_no_number(rule, monkeypatch):
    """Revue technique R10 : la contrainte refuse l'échéance servie ; la transaction de
    l'entretien est annulée, demande et numéro compris."""
    original = Occurrence.objects.create

    def twice(**kwargs):
        original(**kwargs)
        return original(**kwargs)  # la même échéance une seconde fois : refusée par la base

    monkeypatch.setattr(Occurrence.objects, "create", twice)
    counters = list(InterventionCounter.objects.values_list("year", "last_number"))
    summary = generate.run(AUG_1)
    assert (summary.errors, summary.created) == (1, [])
    assert not Occurrence.objects.exists()
    assert not Intervention.objects.filter(kind=Kind.ENTRETIEN).exists()
    assert list(InterventionCounter.objects.values_list("year", "last_number")) == counters


def test_dry_run_writes_nothing(rule):
    summary = generate.run(AUG_1, dry_run=True)
    assert summary.planned == [(rule.pk, AUG_31, AUG_1)]
    assert summary.line() == "RESULT maintenance created=1 deferred=0 errors=0"
    assert not Occurrence.objects.exists()
    assert generate.run(AUG_1).created
