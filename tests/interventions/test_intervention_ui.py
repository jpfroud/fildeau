"""Pastilles d'état du look « Noir Premium » (docs/design/look-noir-premium.md, D-087).

Une teinte par statut ; au bureau, « À facturer » en jaune tant qu'une intervention terminée n'est
pas facturée (D-798) ; au terrain, un statut de facturation garde la teinte de « Terminée », comme
son libellé (D-031) : rien ne trahit la facturation, pas même la couleur.
"""

from types import SimpleNamespace

import pytest

from apps.interventions.models import BILLING_STATUSES, Intervention, Status
from apps.interventions.templatetags.intervention_ui import (
    TONES,
    field_status_class,
    status_class,
)


def _intervention(status):
    return SimpleNamespace(status=status)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (Status.A_PLANIFIER, "status status--warn"),
        (Status.PLANIFIEE, "status"),
        (Status.EN_COURS, "status status--live"),
        (Status.TERMINEE, "status status--due"),
        (Status.A_POURSUIVRE, "status status--warn"),
        (Status.FACTUREE, "status status--ok status--check"),
        (Status.NON_FACTURABLE, "status status--off"),
        (Status.ANNULEE, "status status--off"),
    ],
)
def test_each_status_has_its_tone_at_the_office(status, expected):
    assert status_class(_intervention(status)) == expected


def test_no_status_is_forgotten():
    assert set(TONES) == set(Status.values)


@pytest.mark.parametrize("status", [Status.TERMINEE, *BILLING_STATUSES])
def test_the_field_sees_a_billing_status_as_finished(status):
    """« Terminée » a sa coche (recette R10-14), la même avant et après la facturation."""
    assert field_status_class(_intervention(status)) == "status status--ok status--check"


@pytest.mark.parametrize(
    "status", [s for s in Status.values if s not in (Status.TERMINEE, *BILLING_STATUSES)]
)
def test_the_field_sees_other_statuses_as_the_office(status):
    assert field_status_class(_intervention(status)) == status_class(_intervention(status))


@pytest.mark.parametrize(
    ("status", "label", "classes"),
    [
        (Status.TERMINEE, "À facturer", "status status--due"),
        (Status.FACTUREE, "Facturée", "status status--ok status--check"),
        (Status.NON_FACTURABLE, "Non facturable", "status status--off"),
        (Status.A_PLANIFIER, "À planifier", "status status--warn"),
    ],
)
def test_the_office_reads_what_is_left_to_invoice(status, label, classes):
    """R22-6, D-798 (d'abord « Sa demande » d'un entretien, rang 21) : « À facturer » en jaune,
    « Facturée » en vert avec une coche."""
    intervention = Intervention(status=status)
    assert intervention.office_label == label
    assert status_class(intervention) == classes
