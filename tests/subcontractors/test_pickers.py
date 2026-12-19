"""Choix des personnes des formulaires des chantiers (spec 018, T032 ; FR-026, revue R2).

Équipe d'une étape : les techniciens actifs, puis les sous-traitants dont l'accès court, sous
« Prénom Nom — Entreprise » ; un membre déjà choisi reste proposé (et gardé), même après la fin
de son accès. Responsable et équipe par défaut : jamais un sous-traitant, et un envoi forgé qui
en met un est refusé par le formulaire. Données fictives.
"""

from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.worksites.forms import StepForm, WorksiteForm
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db


def labels(field) -> list[str]:
    return [label for _, label in field.choices if label != field.empty_label]


def step_data(*team) -> dict:
    day = make.today().isoformat()
    return {"label": "Carrelage", "start_date": day, "end_date": day, "team": [p.pk for p in team]}


@pytest.fixture
def ended(firm):
    return factories.subcontractor(
        firm,
        first_name="Noa",
        last_name="Termine",
        ends_on=timezone.localdate() - timedelta(days=1),
    )


def test_a_step_offers_technicians_then_subcontractors(technicien, subcontractor, ended, firm):
    shown = labels(StepForm().fields["team"])
    assert technicien.display_name in shown
    assert f"Sam Exemple — {firm.name}" in shown
    assert shown.index(technicien.display_name) < shown.index(f"Sam Exemple — {firm.name}")
    assert not any("Termine" in label for label in shown)
    assert StepForm(data=step_data(subcontractor)).is_valid()


def test_an_ended_access_is_kept_but_no_longer_offered(ended):
    assert not StepForm(data=step_data(ended)).is_valid()
    kept = StepForm(data=step_data(ended), keep=[ended])
    assert kept.is_valid(), kept.errors
    assert list(kept.cleaned_data["team"]) == [ended]


def test_manager_and_default_team_never_offer_a_subcontractor(bureau, subcontractor):
    site = make.worksite(bureau, name="Villa Une")
    for form in (WorksiteForm(), WorksiteForm(worksite=site)):
        for name in ("manager", "team"):
            assert subcontractor not in form.fields[name].queryset, name
            assert not any(
                subcontractor.display_name in label for label in labels(form.fields[name])
            ), name


def test_a_forged_manager_or_team_member_is_refused(subcontractor):
    form = WorksiteForm()
    with pytest.raises(ValidationError):
        form.fields["manager"].clean(str(subcontractor.pk))
    with pytest.raises(ValidationError):
        form.fields["team"].clean([str(subcontractor.pk)])
