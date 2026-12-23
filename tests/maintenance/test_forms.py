"""Formulaire d'un entretien (US1-2, FR-019 ; revue technique R13) : chaque erreur en français
simple, liée à son champ, jamais une erreur de la base. Les erreurs de saisie courantes sont
aussi vérifiées par les écrans (tests/maintenance/test_views.py)."""

import datetime

import pytest

from apps.maintenance import services
from apps.maintenance.forms import RuleForm

pytestmark = pytest.mark.django_db

D = datetime.date
TODAY = D(2027, 7, 1)


def _data(rule, **changes):
    data = {
        "location": rule.location.pk,
        "requester_id": rule.requester.pk,
        "subject": rule.subject,
        "description": rule.description,
        "every": str(rule.every),
        "unit": rule.unit,
        "next_due": "2027-08-31",
        "ends_on": "",
        "lead_days": str(rule.lead_days),
        "version": str(rule.version),
    }
    data.update(changes)
    return data


def test_an_edit_moving_the_next_due_after_the_end_is_a_field_error(rule):
    """R13 : la fin est comparée à la nouvelle prochaine échéance, pas à l'ancienne."""
    form = RuleForm(
        _data(rule, next_due="2028-03-31", ends_on="2028-02-29"), rule=rule, today=TODAY
    )
    assert not form.is_valid()
    assert form.errors["ends_on"] == ["La fin est le 31.03.2028 ou plus tard (prochaine échéance)."]


def test_an_unchanged_next_due_in_the_past_is_accepted_on_edit(rule):
    """Entretien en retard (passage pas encore fait) : sa prochaine échéance montrée est passée ;
    la réenregistrer telle quelle n'est pas une erreur, seule une nouvelle date l'est."""
    initial = RuleForm.initial_for(rule, next_due=services.next_due(rule))  # comme la vue
    assert initial["next_due"] == D(2027, 8, 31)
    late = D(2027, 9, 2)
    form = RuleForm(_data(rule), rule=rule, initial=initial, today=late)
    assert form.is_valid(), form.errors
    changed = RuleForm(_data(rule, next_due="2027-09-01"), rule=rule, initial=initial, today=late)
    assert "mettez aujourd'hui pour une visite en retard" in changed.errors["next_due"][0]


def test_office_and_inactive_accounts_are_never_usual_workers(rule, bureau, direction, make_user):
    gone = make_user("tech.parti", role="technicien", is_active=False)
    for account in (bureau, direction, gone):
        form = RuleForm(_data(rule, usual_workers=[account.pk]), rule=rule, today=TODAY)
        assert "usual_workers" in form.errors, account


def test_the_workers_are_listed_by_name(bureau, make_user):
    late = make_user("tech.zoe", role="technicien", first_name="Zoé", last_name="Zinc")
    early = make_user("tech.abel", role="technicien", first_name="Abel", last_name="Acier")
    assert list(RuleForm(today=TODAY).fields["usual_workers"].queryset) == [early, late]


def test_the_usual_workers_come_in_first_name_order(rule, make_user):
    """F9 : on lit le prénom d'abord, comme les membres d'un groupe."""
    make_user("tech.zoe", role="technicien", first_name="Zoé", last_name="Abel")
    make_user("tech.alix", role="technicien", first_name="Alix", last_name="Zed")
    form = RuleForm(rule=rule, today=TODAY)
    names = [worker.first_name for worker in form.fields["usual_workers"].queryset]
    assert names.index("Alix") < names.index("Zoé")


def test_the_lead_days_are_asked_in_plain_words():
    """Relecture du vrai Safari d'iPhone (R-94) : une question, pas « Délai d'avance (jours) »."""
    field = RuleForm.base_fields["lead_days"]
    assert field.label == "Créer la demande combien de jours avant ?"
    assert field.error_messages["required"] == (
        "Indiquez combien de jours avant l'échéance créer la demande."
    )
