"""« Facturée » d'après bexio (spec 022, FR-030, FR-031 ; revue RV2) : mêmes règles que la saisie
à la main, journal « Système », et rien d'autre ne change."""

import pytest
from django.core.exceptions import ValidationError

from apps.core.models import AuditEntry
from apps.interventions import billing
from apps.interventions.models import Intervention, Status
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def finished(bureau):
    item = factories.intervention(bureau)
    factories.force_status(item, Status.TERMINEE)
    return Intervention.objects.get(pk=item.pk)


def test_a_finished_intervention_becomes_invoiced_by_the_system(finished):
    outcome = billing.invoice_by_system(finished, "  RE-00012 ")
    finished.refresh_from_db()
    assert (finished.status, finished.invoice_ref) == (Status.FACTUREE, "RE-00012")
    assert outcome.changed and outcome.duplicates == ()
    status = AuditEntry.objects.get(action="bexio.invoiced")
    assert status.actor is None and status.new_value == Status.FACTUREE.label
    reference = AuditEntry.objects.get(action="intervention.update", field="invoice_ref")
    assert reference.actor is None and reference.new_value == "RE-00012"


def test_only_from_finished_and_nothing_changes_otherwise(bureau):
    for status in (Status.ANNULEE, Status.NON_FACTURABLE, Status.EN_COURS):
        item = factories.intervention(bureau)
        factories.force_status(item, status)
        outcome = billing.invoice_by_system(item, "RE-1")
        item.refresh_from_db()
        assert not outcome.changed and item.status == status and item.invoice_ref == ""
    assert not AuditEntry.objects.filter(action="bexio.invoiced").exists()


def test_a_reference_typed_by_hand_is_never_replaced(bureau):
    item = factories.intervention(bureau)
    factories.force_status(item, Status.FACTUREE, invoice_ref="RE-MAIN")
    outcome = billing.invoice_by_system(item, "RE-00099")
    item.refresh_from_db()
    assert not outcome.changed and item.invoice_ref == "RE-MAIN"


def test_duplicates_are_returned_like_the_manual_entry(bureau, finished):
    other = factories.intervention(bureau)
    factories.force_status(other, Status.FACTUREE, invoice_ref="re-00012")
    outcome = billing.invoice_by_system(finished, "RE-00012")
    assert outcome.duplicates == (other.number,)


def test_an_unreadable_number_is_refused(finished):
    with pytest.raises(ValidationError):
        billing.invoice_by_system(finished, "RE<12>")
    finished.refresh_from_db()
    assert finished.status == Status.TERMINEE
