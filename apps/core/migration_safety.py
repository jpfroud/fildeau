"""Compatibilité des migrations avec la version encore en service (FR-019, D-071, ADR-0004).

Pendant un déploiement, l'ancienne et la nouvelle version tournent un moment sur la même base ;
un retour arrière redémarre l'ancienne version sans migration arrière. Une migration doit donc
laisser l'ancien code fonctionner sur la base migrée et ne jamais détruire ni réécrire de
données. Règle unique, partagée par le contrôle de la CI (tests/test_migration_safety.py) et
par la commande pending_migrations, lancée par le déploiement sur la copie de la base.
"""

from django.apps import apps as django_apps
from django.db import migrations
from django.db.models.fields import NOT_PROVIDED

# Opérations qui suppriment, renomment ou réécrivent des données réelles.
DESTRUCTIVE = (
    migrations.RemoveField,
    migrations.DeleteModel,
    migrations.RenameField,
    migrations.RenameModel,
    migrations.AlterModelTable,
    migrations.RunSQL,
    migrations.RunPython,
)


def project_apps() -> set[str]:
    """Applications du projet (apps.*) : les migrations de Django et des bibliothèques sont
    hors de ce contrôle."""
    return {cfg.label for cfg in django_apps.get_app_configs() if cfg.name.startswith("apps.")}


def migration_problems(app_label: str, migration, state_before) -> list[str]:
    """Raisons pour lesquelles la migration n'est pas compatible avec l'ancien code (vide :
    compatible). state_before : état des modèles juste avant cette migration."""
    created_here = {
        op.name_lower for op in migration.operations if isinstance(op, migrations.CreateModel)
    }
    problems = []
    for operation in migration.operations:
        where = f"{app_label}.{migration.name} : {operation.describe()}"
        if isinstance(operation, DESTRUCTIVE):
            problems.append(f"{where} (supprime, renomme ou réécrit des données)")
        elif isinstance(operation, migrations.AddField):
            field = operation.field
            if operation.model_name_lower in created_here or field.many_to_many:
                continue
            if not field.null and field.db_default is NOT_PROVIDED:
                problems.append(f"{where} (champ obligatoire sans db_default)")
        elif isinstance(operation, migrations.AlterField):
            if operation.model_name_lower in created_here:
                continue
            model_state = state_before.models[app_label, operation.model_name_lower]
            if model_state.fields[operation.name].null and not operation.field.null:
                problems.append(f"{where} (champ facultatif devenu obligatoire)")
    return problems
