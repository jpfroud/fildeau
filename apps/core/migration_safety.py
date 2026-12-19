"""Compatibilité des migrations avec la version encore en service (FR-019, D-071, ADR-0004).

Pendant un déploiement, l'ancienne et la nouvelle version tournent un moment sur la même base ;
un retour arrière redémarre l'ancienne version sans migration arrière. Une migration doit donc
laisser l'ancien code fonctionner sur la base migrée et ne jamais détruire ni réécrire de
données. Règle unique, partagée par le contrôle de la CI (tests/test_migration_safety.py) et
par la commande pending_migrations, lancée par le déploiement sur la copie de la base.

Une opération qui ne vient pas de Django est refusée tant que ce contrôle ne la connaît pas
(lot F4, revue R4) ; la seule admise, ``CreateRowsForEach``, ne remplit qu'une table créée par
la même migration.
"""

from django.apps import apps as django_apps
from django.db import migrations
from django.db.models.fields import NOT_PROVIDED

from .migration_operations import CreateRowsForEach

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


# Changements de type qui acceptent tout ce que l'ancienne colonne acceptait.
WIDENINGS = {
    ("CharField", "TextField"),
    ("SmallIntegerField", "IntegerField"),
    ("SmallIntegerField", "BigIntegerField"),
    ("IntegerField", "BigIntegerField"),
    ("PositiveSmallIntegerField", "PositiveIntegerField"),
    ("PositiveSmallIntegerField", "PositiveBigIntegerField"),
    ("PositiveIntegerField", "PositiveBigIntegerField"),
}


def project_apps() -> set[str]:
    """Applications du projet (apps.*) : les migrations de Django et des bibliothèques sont
    hors de ce contrôle."""
    return {cfg.label for cfg in django_apps.get_app_configs() if cfg.name.startswith("apps.")}


def database_operations(operations):
    """Opérations qui touchent la base, y compris celles d'un SeparateDatabaseAndState (ses
    opérations sur l'état seul ne changent pas la base)."""
    for operation in operations:
        if isinstance(operation, migrations.SeparateDatabaseAndState):
            yield from database_operations(operation.database_operations)
        else:
            yield operation


def narrowing(before, after) -> str | None:
    """Raison pour laquelle la colonne modifiée refuserait une écriture de l'ancien code."""
    if before.null and not after.null:
        return "champ facultatif devenu obligatoire"
    old_type, new_type = before.get_internal_type(), after.get_internal_type()
    if old_type != new_type and (old_type, new_type) not in WIDENINGS:
        return f"type de colonne changé ({old_type} → {new_type})"
    if (
        old_type == new_type
        and after.max_length is not None
        and (before.max_length is None or after.max_length < before.max_length)
    ):
        return "longueur maximale réduite"
    if old_type == new_type == "DecimalField" and (
        after.decimal_places < before.decimal_places
        or after.max_digits - after.decimal_places < before.max_digits - before.decimal_places
    ):
        return "précision réduite"
    if after.unique and not before.unique and not after.primary_key:
        return "valeur unique imposée"
    return None


def migration_problems(app_label: str, migration, state_before) -> list[str]:
    """Raisons pour lesquelles la migration n'est pas compatible avec l'ancien code (vide :
    compatible). state_before : état des modèles juste avant cette migration."""
    operations = list(database_operations(migration.operations))
    created_here = {op.name_lower for op in operations if isinstance(op, migrations.CreateModel)}
    problems = []
    for operation in operations:
        where = f"{app_label}.{migration.name} : {operation.describe()}"
        if isinstance(operation, CreateRowsForEach):
            if operation.model_name_lower not in created_here:
                problems.append(f"{where} (remplit une table que cette migration ne crée pas)")
        elif not type(operation).__module__.startswith("django."):
            problems.append(f"{where} (opération inconnue de ce contrôle)")
        elif isinstance(operation, DESTRUCTIVE):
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
            reason = narrowing(model_state.fields[operation.name], operation.field)
            if reason:
                problems.append(f"{where} ({reason})")
    # Contraintes ajoutées (AddConstraint) : admises. Elles portent ici sur des valeurs que
    # seule la nouvelle version écrit (statuts, champs nouveaux) ; la répétition vérifie que
    # les données existantes les respectent.
    return problems
