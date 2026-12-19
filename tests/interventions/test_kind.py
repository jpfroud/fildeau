"""Nature et échéance d'une demande (spécification 014, lot F14, research.md R5).

« Dépannage » par défaut, posé aussi dans la base : la version d'avant, encore en service pendant
une mise en ligne (D-071), insère des demandes sans connaître la colonne. « Entretien » pour une
demande créée par un entretien périodique, avec son échéance.
"""

import datetime

import pytest
from django.db import IntegrityError, connection, transaction

from apps.interventions.models import Intervention, Kind
from tests import factories

pytestmark = pytest.mark.django_db


def test_a_request_is_a_repair_by_default(bureau):
    intervention = factories.intervention(bureau)
    intervention.refresh_from_db()
    assert intervention.kind == Kind.DEPANNAGE
    assert intervention.due_date is None
    assert intervention.kind_label == "Dépannage"
    assert intervention.is_maintenance is False


def test_the_service_creates_a_maintenance_request_with_its_due_date(bureau):
    intervention = factories.intervention(
        bureau, kind=Kind.ENTRETIEN, due_date=datetime.date(2027, 8, 31)
    )
    intervention.refresh_from_db()
    assert intervention.kind == Kind.ENTRETIEN
    assert intervention.due_date == datetime.date(2027, 8, 31)
    assert intervention.kind_label == "Entretien"
    assert intervention.is_maintenance is True


def test_labels_follow_the_kind():
    assert Intervention().kind_label == "Dépannage"
    assert Intervention(kind=Kind.ENTRETIEN).kind_label == "Entretien"


def test_a_row_inserted_by_the_previous_version_is_a_repair(bureau):
    """La version d'avant ignore ``kind`` et ``due_date`` : la base pose « depannage » et vide."""
    model = factories.intervention(bureau)
    table = Intervention._meta.db_table
    skipped = {"id", "number", "kind", "due_date"}
    columns = [
        field.column for field in Intervention._meta.concrete_fields if field.column not in skipped
    ]
    names = ", ".join(connection.ops.quote_name(column) for column in columns)
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {table} (number, {names}) "  # noqa: S608 (noms tirés du modèle)
            f"SELECT %s, {names} FROM {table} WHERE id = %s RETURNING id",
            ["2099-9999", model.pk],
        )
        (new_id,) = cursor.fetchone()
    inserted = Intervention.objects.get(pk=new_id)
    assert inserted.kind == Kind.DEPANNAGE
    assert inserted.due_date is None
    assert inserted.kind_label == "Dépannage"


def test_the_database_refuses_an_unknown_kind(bureau):
    intervention = factories.intervention(bureau)
    with pytest.raises(IntegrityError), transaction.atomic():
        Intervention.objects.filter(pk=intervention.pk).update(kind="autre")
