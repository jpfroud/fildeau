"""Migration du lot F4 : une fiche par compte existant, sans rien changer d'autre (D-071).

Données fictives seulement. La migration est additive : tables neuves, puis une fiche par
compte (``CreateRowsForEach``) ; l'ancienne version continue de fonctionner sans elles.
"""

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.core.migration_operations import CreateRowsForEach
from apps.staff.models import Employee

BEFORE_STAFF = [("staff", None)]


@pytest.mark.django_db(transaction=True)
def test_each_existing_account_gets_a_card_with_the_defaults():
    head = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        executor = MigrationExecutor(connection)
        executor.migrate(BEFORE_STAFF)
        executor.loader.build_graph()
        # Toutes les autres apps à jour, sans celle des employés : l'état de l'ancienne version.
        others = [node for node in executor.loader.graph.leaf_nodes() if node[0] != "staff"]
        old_user = executor.loader.project_state(others).apps.get_model("accounts", "User")
        for index, role in enumerate(("direction", "bureau", "technicien")):
            old_user.objects.create(username=f"ancien.{index}", role=role, password="!")

        MigrationExecutor(connection).migrate(head)

        users = get_user_model().objects.order_by("pk")
        assert [card.user_id for card in Employee.objects.order_by("pk")] == [
            user.pk for user in users
        ]
        card = Employee.objects.get(user__username="ancien.2")
        assert (card.job_title, card.work_phone, card.start_date, card.photo) == ("", "", None, "")
        assert card.activity_rate == 100
    finally:
        MigrationExecutor(connection).migrate(head)


def test_the_operation_describes_itself_and_survives_a_rebuild():
    operation = CreateRowsForEach(model_name="Employee", source="accounts.User", link="user")
    name, args, kwargs = operation.deconstruct()
    assert name == "CreateRowsForEach"
    assert CreateRowsForEach(*args, **kwargs).deconstruct() == (name, args, kwargs)
    assert operation.model_name_lower == "employee"
    assert "accounts.User" in operation.describe()
    assert operation.reversible is True and operation.reduces_to_sql is False
