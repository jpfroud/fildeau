"""Passages et écrans en même temps (US2 ; research.md R3 ; revue technique R9 et R11).

Vraies transactions, deux fils (tests/locks.py) : la première opération garde sa transaction
ouverte jusqu'à ce que la seconde attende le verrou de l'entretien. Jamais deux demandes pour une
échéance, jamais une demande sur un état déjà remplacé.
"""

import datetime

import pytest

from apps.core.models import AuditEntry
from apps.interventions.models import Intervention, Kind
from apps.maintenance import generate, services
from apps.maintenance.models import MaintenanceRule, Occurrence, State
from apps.notifications.models import Kind as NotificationKind
from apps.notifications.models import Notification
from tests.locks import race

pytestmark = pytest.mark.django_db(transaction=True)

D = datetime.date
AUG_1 = D(2027, 8, 1)  # jour de création de l'échéance du 31.08.2027 (30 jours d'avance)


def _requests() -> int:
    return Intervention.objects.filter(kind=Kind.ENTRETIEN).count()


def _notes(kind) -> int:
    return Notification.objects.filter(kind=kind).count()


def _edit(bureau, rule, **changes):
    values = {
        "location": rule.location,
        "requester": rule.requester,
        "subject": rule.subject,
        "description": rule.description,
        "every": rule.every,
        "unit": rule.unit,
        "next_due": D(2027, 8, 31),
        "ends_on": None,
        "lead_days": rule.lead_days,
    }
    values.update(changes)
    return services.update_rule(rule.pk, actor=bureau, version=rule.version, today=AUG_1, **values)


def test_two_passes_at_once_create_one_request(rule):
    outcomes = race(lambda: generate.run(AUG_1), lambda: generate.run(AUG_1))
    assert (len(outcomes["first"].created), outcomes["second"].created) == (1, [])
    assert (Occurrence.objects.count(), _requests()) == (1, 1)
    assert _notes(NotificationKind.MAINTENANCE_DUE) == 1


@pytest.mark.parametrize("change", ["stop", "suspend", "rhythm"])
def test_a_change_committed_after_the_search_wins(bureau, rule, change):
    """Le passage a lu l'entretien actif avant l'arrêt, la suspension ou le nouveau rythme (il
    attend le verrou : il a donc trouvé une échéance due) ; sous le verrou, il relit l'entretien
    et ne crée rien sur l'ancien état (R9)."""
    actions = {
        "stop": lambda: services.stop(rule.pk, actor=bureau, version=rule.version),
        "suspend": lambda: services.suspend(rule.pk, actor=bureau, version=rule.version),
        # Tous les ans depuis le 31.08.2028 : plus rien de dû le 01.08.2027.
        "rhythm": lambda: _edit(bureau, rule, every=1, unit="year", next_due=D(2028, 8, 31)),
    }
    outcomes = race(actions[change], lambda: generate.run(AUG_1))
    assert outcomes["second"].created == []
    assert _requests() == 0 and not Occurrence.objects.exists()


@pytest.mark.parametrize("screen", ["suspend", "edit"])
def test_a_screen_waiting_for_a_pass_is_stale(bureau, rule, screen):
    """Le passage passe le premier et crée la demande : la suspension ou la modification envoyée
    depuis un écran ouvert avant lui est refusée (version changée), rien n'est écrasé."""
    actions = {
        "suspend": lambda: services.suspend(rule.pk, actor=bureau, version=rule.version),
        "edit": lambda: _edit(bureau, rule, subject="Écrasé ?"),
    }
    outcomes = race(lambda: generate.run(AUG_1), actions[screen])
    assert len(outcomes["first"].created) == 1
    assert outcomes["second"] == [services.STALE]
    fresh = MaintenanceRule.objects.get()
    assert (fresh.state, fresh.subject, _requests()) == (
        State.ACTIVE,
        "Détartrage du chauffe-eau",
        1,
    )


def test_two_failing_passes_note_the_failure_once(rule, monkeypatch):
    """Deux passages en échec en même temps : une ligne « maintenance.failed » et une seule
    notification « Entretien non traité » (R11)."""

    def broken(rule, due):
        raise RuntimeError("panne simulée")

    monkeypatch.setattr(generate, "_create", broken)
    outcomes = race(lambda: generate.run(AUG_1), lambda: generate.run(AUG_1))
    assert outcomes["first"].errors == outcomes["second"].errors == 1
    failed = AuditEntry.objects.filter(action="maintenance.failed")
    assert list(failed.values_list("new_value", flat=True)) == ["2027-08-31"]
    assert _notes(NotificationKind.MAINTENANCE_FAILED) == 1
    assert _requests() == 0
