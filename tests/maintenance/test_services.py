"""Services des entretiens (US1, US3 ; data-model.md §Transitions) : enregistrer, modifier sans
écraser, double clic sans effet, entretien arrêté figé."""

import datetime

import pytest

from apps.core.models import AuditEntry
from apps.maintenance import services
from apps.maintenance.models import MaintenanceRule, State
from tests import factories

pytestmark = pytest.mark.django_db

D = datetime.date


def _journal(rule) -> list[str]:
    return list(
        AuditEntry.objects.filter(object_type=services.OBJECT_TYPE, object_id=str(rule.pk))
        .order_by("pk")
        .values_list("action", flat=True)
    )


def _same(rule, **changes):
    values = {
        "location": rule.location,
        "requester": rule.requester,
        "subject": rule.subject,
        "description": rule.description,
        "every": rule.every,
        "unit": rule.unit,
        "next_due": services.next_due(rule),
        "ends_on": rule.ends_on,
        "lead_days": rule.lead_days,
        "usual_workers": list(rule.usual_workers.all()),
    }
    values.update(changes)
    return values


def test_create_rule_starts_the_series_and_the_count(bureau, technicien):
    rule = services.create_rule(
        actor=bureau,
        location=factories.location(),
        requester=factories.requester(),
        subject="  Contrôle   annuel  ",
        description="  Vérifier la pompe.  ",
        every=1,
        unit="year",
        next_due=D(2027, 9, 15),
        ends_on=None,
        lead_days=30,
        usual_workers=[technicien],
        today=D(2027, 7, 1),
    )
    assert (rule.subject, rule.description) == ("Contrôle annuel", "Vérifier la pompe.")
    assert (rule.first_due, rule.counts_from, rule.created_by) == (
        D(2027, 9, 15),
        D(2027, 7, 1),
        bureau,
    )
    assert (rule.state, rule.version, list(rule.usual_workers.all())) == (
        State.ACTIVE,
        1,
        [technicien],
    )
    entry = AuditEntry.objects.get(object_type=services.OBJECT_TYPE, object_id=str(rule.pk))
    assert (entry.action, entry.actor) == ("maintenance.create", bureau)


def test_saving_without_change_writes_nothing(bureau, rule):
    assert services.update_rule(rule.pk, actor=bureau, version=1, **_same(rule)) == []
    rule.refresh_from_db()
    assert rule.version == 1 and _journal(rule) == []


def test_a_stale_version_changes_nothing(bureau, rule):
    MaintenanceRule.objects.filter(pk=rule.pk).update(version=2)
    with pytest.raises(services.StaleRuleError):
        services.update_rule(rule.pk, actor=bureau, version=1, **_same(rule, subject="Écrasé"))
    with pytest.raises(services.StaleRuleError):
        services.suspend(rule.pk, actor=bureau, version=1)
    rule.refresh_from_db()
    assert (rule.subject, rule.state, rule.version) == (
        "Détartrage du chauffe-eau",
        State.ACTIVE,
        2,
    )


def test_a_stopped_rule_is_frozen(bureau, rule):
    services.stop(rule.pk, actor=bureau, version=1)
    with pytest.raises(services.StoppedRuleError):
        services.update_rule(rule.pk, actor=bureau, version=2, **_same(rule, subject="Après"))
    with pytest.raises(services.StoppedRuleError):
        services.suspend(rule.pk, actor=bureau, version=2)
    # Un second arrêt (double clic) ne fait rien de plus.
    services.stop(rule.pk, actor=bureau, version=1)
    assert _journal(rule) == ["maintenance.stop"]
