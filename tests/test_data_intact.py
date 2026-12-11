"""Harnais « données intactes après migration » (CA-10).

LAST_DEPLOYED est l'état des migrations de la dernière version déployée sur le dev partagé :
le mettre à jour à chaque livraison, après le déploiement. Le test ramène la base de test à
cet état, y crée des données fictives avec les modèles de l'époque, migre jusqu'à la tête et
vérifie que les comptages sont identiques. Données fictives seulement.
"""

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.core.fingerprint import compare, manifest

LAST_DEPLOYED = [("accounts", "0001_initial"), ("core", "0001_initial")]


def _create_fictitious_data(historical_apps) -> None:
    user_model = historical_apps.get_model("accounts", "User")
    audit_model = historical_apps.get_model("core", "AuditEntry")
    for index, role in enumerate(["direction", "bureau", "technicien"]):
        user = user_model.objects.create(
            username=f"fictif.{index}", role=role, password="!", is_field_worker=index == 2
        )
        audit_model.objects.create(at=timezone.now(), actor=user, action="test.fictif")


@pytest.mark.django_db(transaction=True)
def test_fictitious_data_is_intact_after_migrating_to_head(tmp_path):
    head = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        executor = MigrationExecutor(connection)
        executor.migrate(LAST_DEPLOYED)
        executor.loader.build_graph()
        _create_fictitious_data(executor.loader.project_state(LAST_DEPLOYED).apps)
        before = manifest(media_root=tmp_path)
        assert before["tables"]["accounts_user"] == 3

        MigrationExecutor(connection).migrate(head)

        assert compare(before, manifest(media_root=tmp_path)) == []
    finally:
        MigrationExecutor(connection).migrate(head)
