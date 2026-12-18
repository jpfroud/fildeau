"""Le journal d'un objet se lit par un index (T1, US4, D-155)."""

import pytest
from django.db import connection

from apps.core.models import AuditEntry

pytestmark = pytest.mark.django_db


def test_the_journal_of_an_intervention_reads_the_index():
    AuditEntry.objects.bulk_create(
        AuditEntry(action="intervention.update", object_type="intervention", object_id=str(i % 50))
        for i in range(500)
    )
    # La requête du journal de la fiche (views_billing.journal).
    query = (
        AuditEntry.objects.filter(object_type="intervention", object_id="7")
        .select_related("actor")
        .order_by("-at", "-id")
    )
    sql, params = query.query.sql_with_params()
    with connection.cursor() as cursor:
        # Petite table d'essai : on interdit la lecture complète pour voir si l'index sert.
        cursor.execute("SET LOCAL enable_seqscan = off")
        cursor.execute(f"EXPLAIN {sql}", params)
        plan = "\n".join(row[0] for row in cursor.fetchall())
    assert "core_audit_object_idx" in plan
    assert len(list(query)) == 10
