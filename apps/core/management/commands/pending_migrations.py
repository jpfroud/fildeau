import json

from django.core.management.base import BaseCommand
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.migrations.executor import MigrationExecutor

from apps.core.migration_safety import migration_problems, project_apps


class Command(BaseCommand):
    help = (
        "Migrations que migrate appliquerait sur cette base, et celles qui ne sont pas "
        "compatibles avec la version encore en service (JSON, aucune donnée lue). Lancée par "
        "le déploiement sur la copie de la base (D-071, ADR-0004)."
    )

    def handle(self, *args, **options):
        executor = MigrationExecutor(connections[DEFAULT_DB_ALIAS])
        plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
        apps = project_apps()
        pending, incompatible = [], []
        for migration, backwards in plan:
            pending.append(f"{migration.app_label}.{migration.name}")
            if backwards or migration.app_label not in apps:
                continue
            state_before = executor.loader.project_state(
                (migration.app_label, migration.name), at_end=False
            )
            incompatible += migration_problems(migration.app_label, migration, state_before)
        self.stdout.write(json.dumps({"pending": pending, "incompatible": incompatible}))
