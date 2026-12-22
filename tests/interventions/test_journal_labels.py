"""Journal d'une intervention (bureau) : chaque action se lit en français.

Même défaut que l'historique d'un chantier (planche f7-6) : « assignment.stop » et
« intervention.counted » (lot F6) s'affichaient en clés brutes. L'essai relit toutes les actions
du code aux préfixes de ce journal : une action nouvelle sans libellé le fait échouer, sauf si
elle est écrite sur un autre objet qu'une intervention (liste ``OTHER_OBJECTS``).
"""

import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import corrections, views_billing
from apps.interventions.models import Intervention, Status
from tests import factories, pages

pytestmark = pytest.mark.django_db

APPS = Path(__file__).resolve().parents[2] / "apps"
# Actions à ces préfixes écrites sur un autre objet : jamais dans le journal d'une intervention.
OTHER_OBJECTS = {"export.hours": "user", "export.list": "export", "export.table": "export"}


def _literals() -> set[str]:
    prefixes = "|".join(sorted({key.split(".")[0] for key in views_billing.ACTIONS}))
    pattern = re.compile(r"[\"']((?:" + prefixes + r")\.[a-z_]+)[\"']")
    found: set[str] = set()
    for path in APPS.rglob("*.py"):
        if "migrations" not in path.parts:
            found.update(pattern.findall(path.read_text(encoding="utf-8")))
    return found


def _journal_actions() -> list[str]:
    return sorted(_literals() - set(OTHER_OBJECTS))


def test_the_scan_reads_the_actions_of_the_field_and_the_office():
    actions = _journal_actions()
    for known in (
        "intervention.create",
        "assignment.start",
        "assignment.stop",
        "intervention.counted",
        "urgence.send",
    ):
        assert known in actions


def test_the_actions_written_elsewhere_still_exist():
    """Les exceptions suivent le code : une action retirée du code sort aussi de la liste."""
    assert set(OTHER_OBJECTS) <= _literals()


@pytest.mark.parametrize("action", _journal_actions())
def test_each_action_of_an_intervention_journal_has_its_french_label(action):
    assert action in views_billing.ACTIONS


@pytest.fixture
def done(bureau, technicien):
    intervention = factories.planned(bureau, [technicien], date(2026, 12, 14))
    Intervention.objects.filter(pk=intervention.pk).update(status=Status.TERMINEE)
    intervention.refresh_from_db()
    return intervention


def test_the_journal_reads_a_counted_duration_in_french(login_client, bureau, done):
    corrections.set_counted(done, actor=bureau, version=done.version, minutes=150)
    page = login_client(bureau).get(reverse("interventions:journal", args=[done.number]))
    text = page.content.decode()
    assert "Durée comptée modifiée" in text
    assert "Durée comptée" in text.split("Durée comptée modifiée", 1)[1]  # le champ aussi
    pages.assert_absent(text, ("intervention.counted", "counted_minutes"), "journal")


def test_an_action_that_names_its_field_does_not_repeat_it():
    """Relecture de l'iPhone : ni « Rendez-vous · Rendez-vous », ni « Changement de statut ·
    État » ; « Changement d'état » seul, et les autres champs restent écrits."""

    def row(action, field):
        entry = SimpleNamespace(
            at=timezone.now(), actor=None, action=action, field=field, old_value="", new_value=""
        )
        return views_billing.journal_row(entry)

    status = row("intervention.status", "status")
    assert (status.action, status.field) == ("Changement d'état", "")
    assert row("intervention.appointment", "appointment").field == ""
    assert row("intervention.update", "report").field == "Compte rendu"
