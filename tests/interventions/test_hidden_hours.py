"""Heures cachées par le moment d'un rendez-vous (recette R25-6, D-627).

« Toute la journée », « Matin » ou « Après-midi » cachent les heures : l'écran les vide et les
désactive, et le serveur ignore celles qui arrivent encore (page sans script, ancienne page),
au lieu de refuser des heures que la personne ne voit pas. Données fictives seulement.
"""

from datetime import date, time

import pytest

from apps.interventions.appointments import Appointment
from apps.interventions.forms_planning import AppointmentFields

MONDAY = date(2026, 12, 14)


@pytest.mark.parametrize("slot", ["journee", "matin", "apres_midi"])
def test_hours_hidden_by_the_moment_are_ignored(slot):
    form = AppointmentFields(
        data={
            "start_date": "2026-12-14",
            "end_date": "2026-12-14",
            "slot": slot,
            "start_time": "07:30",
            "end_time": "12:00",
        }
    )
    assert form.is_valid(), form.errors
    assert form.cleaned_data["appointment"] == Appointment(MONDAY, MONDAY, slot)
    assert (form.cleaned_data["start_time"], form.cleaned_data["end_time"]) == (None, None)


def test_precise_hours_are_kept():
    form = AppointmentFields(
        data={
            "start_date": "2026-12-14",
            "end_date": "2026-12-14",
            "slot": "heure",
            "start_time": "07:30",
            "end_time": "12:00",
        }
    )
    assert form.is_valid(), form.errors
    assert form.cleaned_data["appointment"] == Appointment(
        MONDAY, MONDAY, "heure", time(7, 30), time(12)
    )


def test_the_page_script_clears_and_disables_hidden_hours():
    """Le script commun (shell.js) vide et désactive les heures dès qu'un autre moment est
    choisi : elles ne partent plus avec le formulaire."""
    from pathlib import Path

    script = Path("apps/core/static/core/shell.js").read_text(encoding="utf-8")
    assert 'chosen.value === "heure"' in script
    assert "field.disabled = !precise" in script
