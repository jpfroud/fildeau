"""Vie d'un entretien avec le passage quotidien (US3, FR-008 à FR-011, D-252).

Suspendu : aucune demande ; repris : le décompte repart du jour, sans rattrapage ; arrêté :
plus rien, pour toujours ; un écran ouvert avant un passage qui a créé une demande est périmé.
"""

import datetime

import pytest

from apps.interventions.models import Intervention, Kind
from apps.maintenance import generate, services
from apps.maintenance.models import Occurrence, State
from tests import factories

pytestmark = pytest.mark.django_db

D = datetime.date


@pytest.fixture
def monthly(bureau):
    """Tous les mois depuis le 31.01.2027, demande 30 jours avant."""
    return factories.maintenance_rule(
        bureau, every=1, unit="month", first_due=D(2027, 1, 31), counts_from=D(2027, 1, 1)
    )


def _dues(rule) -> list[datetime.date]:
    return sorted(Occurrence.objects.filter(rule=rule).values_list("due_date", flat=True))


def test_a_suspended_rule_creates_nothing_and_resumes_without_catching_up(bureau, monthly):
    generate.run(D(2027, 1, 1))  # demande du 31.01 (créée le 01.01)
    monthly.refresh_from_db()
    services.suspend(monthly.pk, actor=bureau, version=monthly.version)
    for day in (D(2027, 2, 1), D(2027, 3, 1), D(2027, 4, 1)):
        generate.run(day)
    assert _dues(monthly) == [D(2027, 1, 31)]
    monthly.refresh_from_db()
    services.resume(monthly.pk, actor=bureau, version=monthly.version, today=D(2027, 4, 20))
    generate.run(D(2027, 4, 20))
    monthly.refresh_from_db()
    # Les échéances de février, mars et avril (passées ou dans la pause) ne sont pas rattrapées ;
    # la suivante, le 31.05, a sa demande le 01.05, toujours au dernier jour du mois.
    assert monthly.counts_from == D(2027, 4, 20)
    assert _dues(monthly) == [D(2027, 1, 31), D(2027, 4, 30)]
    generate.run(D(2027, 5, 1))
    assert _dues(monthly)[-1] == D(2027, 5, 31)


def test_a_stopped_rule_never_creates_again(bureau, monthly):
    services.stop(monthly.pk, actor=bureau, version=monthly.version)
    for day in (D(2027, 1, 1), D(2027, 6, 1), D(2028, 1, 1)):
        generate.run(day)
    assert not Occurrence.objects.filter(rule=monthly).exists()
    with pytest.raises(services.StoppedRuleError):
        services.resume(monthly.pk, actor=bureau, version=monthly.version + 1)


def test_requests_already_created_never_change(bureau, monthly):
    generate.run(D(2027, 1, 1))
    job = Intervention.objects.get(kind=Kind.ENTRETIEN)
    monthly.refresh_from_db()
    services.update_rule(
        monthly.pk,
        actor=bureau,
        version=monthly.version,
        location=monthly.location,
        requester=monthly.requester,
        subject="Objet changé",
        description="Description changée.",
        every=2,
        unit="month",
        next_due=D(2027, 3, 15),
        ends_on=None,
        lead_days=10,
        today=D(2027, 2, 1),
    )
    services.stop(monthly.pk, actor=bureau, version=monthly.version + 1)
    job.refresh_from_db()
    assert (job.subject, job.description, job.due_date) == (
        "Détartrage du chauffe-eau",
        "Entretien fictif du chauffe-eau.",
        D(2027, 1, 31),
    )


def test_an_edit_screen_opened_before_a_pass_is_stale(bureau, monthly):
    """Le passage change la version : réenregistrer une échéance ramenée au dernier jour du mois
    avec une page ouverte avant lui ferait repartir la série du 28 (R1)."""
    opened = monthly.version
    generate.run(D(2027, 1, 1))
    with pytest.raises(services.StaleRuleError):
        services.update_rule(
            monthly.pk,
            actor=bureau,
            version=opened,
            location=monthly.location,
            requester=monthly.requester,
            subject="Après le passage",
            description=monthly.description,
            every=1,
            unit="month",
            next_due=D(2027, 2, 28),
            ends_on=None,
            lead_days=30,
            today=D(2027, 1, 2),
        )
    monthly.refresh_from_db()
    assert (monthly.subject, monthly.first_due) == ("Détartrage du chauffe-eau", D(2027, 1, 31))


def test_each_change_is_journaled_by_element(bureau, monthly):
    from apps.core.models import AuditEntry

    services.update_rule(
        monthly.pk,
        actor=bureau,
        version=monthly.version,
        location=monthly.location,
        requester=monthly.requester,
        subject="Nouvel objet",
        description="Nouvelle description.",
        every=1,
        unit="month",
        next_due=services.next_due(monthly),
        ends_on=D(2028, 12, 31),
        lead_days=15,
        today=D(2027, 1, 1),
    )
    entries = {
        entry.field: (entry.old_value, entry.new_value)
        for entry in AuditEntry.objects.filter(
            action="maintenance.update", object_id=str(monthly.pk)
        )
    }
    assert entries == {
        "subject": ("Détartrage du chauffe-eau", "Nouvel objet"),
        "description": ("", "modifiée"),
        "ends_on": ("aucune", "31.12.2028"),
        "lead_days": ("30 jours", "15 jours"),
    }


def test_the_state_changes_are_journaled(bureau, monthly):
    from apps.core.models import AuditEntry

    services.suspend(monthly.pk, actor=bureau, version=1)
    services.resume(monthly.pk, actor=bureau, version=2, today=D(2027, 3, 1))
    services.stop(monthly.pk, actor=bureau, version=3)
    actions = list(
        AuditEntry.objects.filter(object_id=str(monthly.pk), object_type=services.OBJECT_TYPE)
        .order_by("pk")
        .values_list("action", flat=True)
    )
    assert actions == ["maintenance.suspend", "maintenance.resume", "maintenance.stop"]
    monthly.refresh_from_db()
    assert monthly.state == State.STOPPED
