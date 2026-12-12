"""Facturation et clôture dans le modèle (T143 ; data-model.md, D-044 à D-046).

La base refuse une référence de facture sans « Facturée », et « Facturée » sans référence ; de
même un motif de clôture sans « Non facturable » ni « Annulée », et l'inverse. Les deux champs
sont vides par défaut en base : la version précédente, qui ne les connaît pas, écrit encore
(FR-019, déploiement sans arrêt).
"""

from datetime import date

import pytest
from django.db import IntegrityError, connection, transaction

from apps.interventions.models import Intervention, Status
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
CLOSED = ("non_facturable", "annulee")


@pytest.fixture
def planned(bureau, technicien):
    return factories.planned(bureau, [technicien], MONDAY)


def _set(intervention, **fields):
    with transaction.atomic():
        Intervention.objects.filter(pk=intervention.pk).update(**fields)


def test_new_interventions_have_neither_reference_nor_reason(bureau):
    created = factories.intervention(bureau)
    created.refresh_from_db()
    assert (created.invoice_ref, created.closing_reason) == ("", "")


def test_both_fields_are_empty_by_default_in_the_database():
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT column_name, column_default, is_nullable FROM information_schema.columns "
            "WHERE table_name = 'interventions_intervention' "
            "AND column_name IN ('invoice_ref', 'closing_reason') ORDER BY column_name"
        )
        rows = cursor.fetchall()
    assert [(name, default.split("::")[0], nullable) for name, default, nullable in rows] == [
        ("closing_reason", "''", "NO"),
        ("invoice_ref", "''", "NO"),
    ]


def test_reference_is_forty_characters_at_most():
    assert Intervention._meta.get_field("invoice_ref").max_length == 40


def test_invoiced_needs_a_reference(planned):
    with pytest.raises(IntegrityError):
        _set(planned, status=Status.FACTUREE)
    _set(planned, status=Status.FACTUREE, invoice_ref="FA-1")
    with pytest.raises(IntegrityError):
        _set(planned, invoice_ref="")


@pytest.mark.parametrize("status", [s for s in Status.values if s != "facturee"])
def test_a_reference_only_goes_with_invoiced(planned, status):
    factories.force_status(planned, status)
    with pytest.raises(IntegrityError):
        _set(planned, invoice_ref="FA-1")


@pytest.mark.parametrize("status", CLOSED)
def test_not_billable_and_cancelled_need_a_reason(planned, status):
    with pytest.raises(IntegrityError):
        _set(planned, status=status)
    _set(planned, status=status, closing_reason="Garantie")
    with pytest.raises(IntegrityError):
        _set(planned, closing_reason="")


@pytest.mark.parametrize("status", [s for s in Status.values if s not in CLOSED])
def test_a_reason_only_goes_with_not_billable_or_cancelled(planned, status):
    factories.force_status(planned, status)
    with pytest.raises(IntegrityError):
        _set(planned, closing_reason="Garantie")


def test_each_status_is_reachable_with_what_it_needs(planned):
    """Les fabriques posent la référence ou le motif exigés (T151)."""
    for status in Status.values:
        factories.force_status(planned, status)
        planned.refresh_from_db()
        assert planned.status == status
        assert bool(planned.invoice_ref) == (status == "facturee")
        assert bool(planned.closing_reason) == (status in CLOSED)
