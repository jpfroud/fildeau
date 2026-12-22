"""Recette R28-7 et R46-1 (D-648) : l'avertissement d'une absence ou d'un congé cite les étapes
de chantier de la personne, comme ses interventions ; pas celles d'un autre ni hors des jours."""

from datetime import timedelta

import pytest

from apps.interventions import planned
from apps.interventions.absences import add_absence
from tests.worksites import make

pytestmark = pytest.mark.django_db


def test_the_absence_warning_cites_the_worksite_steps(direction, technicien, technicien_b):
    site = make.worksite(direction, team=(technicien, technicien_b))
    start = make.workday(10)
    step = make.step(
        site, direction, start=start, end=start + timedelta(days=1), team=(technicien,)
    )
    make.step(site, direction, label="Finitions", start=start, end=start, team=(technicien_b,))
    later = make.step(
        site, direction, label="Toiture", start=start + timedelta(days=30), team=(technicien,)
    )
    added = add_absence(
        worker=technicien,
        start_date=start,
        end_date=start + timedelta(days=3),
        period="journee",
        reason="conge",
        actor=direction,
    )
    steps = [alert for alert in added.alerts if "est dans l'équipe de" in alert]
    assert len(steps) == 1 and f"« {step.label} » du chantier {site.number}" in steps[0]
    assert later.label not in " ".join(added.alerts)
    (work,) = planned.site_steps(technicien, start, start + timedelta(days=3))
    assert work.days == (start, start + timedelta(days=1)) and str(site.pk) in work.url
