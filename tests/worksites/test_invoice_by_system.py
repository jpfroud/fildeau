"""Chantier « facturé » d'après bexio (spec 022, FR-030 ; revue RV2, tâche T2).

Mêmes règles que la saisie à la main ; ``invoiced_by`` = la personne qui a préparé le brouillon ;
journal « Système »."""

from datetime import date

import pytest
from django.core.exceptions import ValidationError

from apps.core.models import AuditEntry
from apps.worksites import services
from apps.worksites.models import Worksite
from tests.worksites import make

pytestmark = pytest.mark.django_db
STEP_DAY = date(2026, 12, 14)  # date fixe : l'essai ne dépend pas du jour où il tourne


@pytest.fixture
def finished(bureau):
    site = make.worksite(bureau, name="Villa Terminée")
    make.finish(make.step(site, bureau, start=STEP_DAY), bureau)
    return site


def test_a_finished_worksite_is_invoiced_for_the_preparer(finished, direction):
    assert services.invoice_by_system(finished, " RE-00031 ", prepared_by=direction)
    site = Worksite.objects.get(pk=finished.pk)
    assert site.invoice_reference == "RE-00031" and site.invoiced_by == direction
    assert site.invoiced_at is not None
    entry = AuditEntry.objects.get(action="bexio.invoiced")
    assert entry.actor is None and entry.new_value == "RE-00031"


def test_cancelled_or_unfinished_worksites_are_refused(bureau, direction):
    unfinished = make.worksite(bureau)
    with pytest.raises(ValidationError):
        services.invoice_by_system(unfinished, "RE-1", prepared_by=direction)
    cancelled = make.worksite(bureau, name="Villa Annulée")
    make.finish(make.step(cancelled, bureau, start=STEP_DAY), bureau)
    services.cancel(cancelled, actor=bureau)
    with pytest.raises(ValidationError):
        services.invoice_by_system(cancelled, "RE-1", prepared_by=direction)
    assert not AuditEntry.objects.filter(action="bexio.invoiced").exists()


def test_a_reference_typed_by_hand_is_kept(finished, bureau, direction):
    services.set_invoice(finished, "FA-MAIN", actor=bureau)
    assert not services.invoice_by_system(finished, "RE-00031", prepared_by=direction)
    site = Worksite.objects.get(pk=finished.pk)
    assert site.invoice_reference == "FA-MAIN" and site.invoiced_by == bureau


def test_set_invoice_is_unchanged(finished, bureau):
    assert services.set_invoice(finished, "FA-2", actor=bureau)
    assert AuditEntry.objects.get(action="worksite.invoice").actor == bureau
