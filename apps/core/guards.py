"""Garde-fous contre toute remise à zéro d'un environnement qui contient des données réelles.

FILDEAU_DATA_PROTECTED=1 est fixé dans deploy/compose.yaml (FR-018, FR-019).
"""

import os

from django.core.management.base import CommandError
from django.db.migrations.exceptions import AmbiguityError
from django.db.migrations.executor import MigrationExecutor

PROTECTED_ENV = "FILDEAU_DATA_PROTECTED"


def data_protected() -> bool:
    """Vrai sauf si la variable est absente, vide ou vaut 0 : une valeur inattendue protège.

    Les réglages refusent déjà de démarrer avec une valeur inattendue (config/settings.py).
    """
    return os.environ.get(PROTECTED_ENV, "").strip() not in {"", "0"}


def refuse_if_protected(action: str) -> None:
    if data_protected():
        raise CommandError(
            f"Refusé : {action} est interdit sur un environnement qui contient des données "
            f"réelles ({PROTECTED_ENV}=1)."
        )


def backwards_steps(connection, app_label: str, migration_name: str) -> list[str]:
    """Migrations qu'un ``migrate <app> <migration>`` déferait (liste vide si aucune)."""
    executor = MigrationExecutor(connection)
    if migration_name == "zero":
        targets = [(app_label, None)]
    else:
        try:
            migration = executor.loader.get_migration_by_prefix(app_label, migration_name)
        except AmbiguityError, KeyError:
            return []  # la commande migrate signale elle-même l'erreur
        targets = [(app_label, migration.name)]
    plan = executor.migration_plan(targets)
    return [f"{migration.app_label}.{migration.name}" for migration, backwards in plan if backwards]
