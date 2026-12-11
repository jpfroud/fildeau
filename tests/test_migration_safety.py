"""Sécurité des migrations (FR-019, revue D5, lacune 7).

En cas d'échec d'un déploiement, la version précédente redémarre sur la base déjà migrée
(jamais de migration arrière). Une migration doit donc rester compatible avec l'ancien code
et ne jamais détruire ni réécrire de données, sauf approbation explicite de JP inscrite dans
``deploy/approved-destructive-migrations.txt`` (migration destructive en deux temps).
"""

import io
from pathlib import Path

import pytest
from django.apps import apps as django_apps
from django.core.management import call_command
from django.db import migrations, models
from django.db.migrations.loader import MigrationLoader
from django.db.models.fields import NOT_PROVIDED

ROOT = Path(__file__).resolve().parent.parent
APPROVALS = ROOT / "deploy" / "approved-destructive-migrations.txt"
PROJECT_APPS = {cfg.label for cfg in django_apps.get_app_configs() if cfg.name.startswith("apps.")}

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

HELP = (
    "\nMigration à rendre compatible : champ facultatif ou avec db_default, suppression en deux "
    "temps. Sinon, accord explicite de JP inscrit dans deploy/approved-destructive-migrations.txt."
)


def approved_migrations(text: str) -> set[str]:
    entries = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return {entry for entry in entries if entry}


def migration_problems(app_label: str, migration, state_before) -> list[str]:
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


def test_project_migrations_are_safe():
    loader = MigrationLoader(None, ignore_no_migrations=True)
    approved = approved_migrations(APPROVALS.read_text(encoding="utf-8"))
    problems = []
    for (app_label, name), migration in sorted(loader.disk_migrations.items()):
        if app_label not in PROJECT_APPS or f"{app_label}.{name}" in approved:
            continue
        state_before = loader.project_state((app_label, name), at_end=False)
        problems += migration_problems(app_label, migration, state_before)
    assert problems == [], "\n".join(problems) + HELP


@pytest.mark.django_db
def test_models_and_migrations_are_in_sync():
    call_command("makemigrations", "--check", "--dry-run", stdout=io.StringIO())


# --- Le contrôle lui-même : chaque règle détecte bien ce qu'elle doit refuser. ---


def _check(*operations):
    loader = MigrationLoader(None, ignore_no_migrations=True)
    migration = type("Migration", (migrations.Migration,), {"operations": list(operations)})(
        "9999_essai", "accounts"
    )
    return migration_problems("accounts", migration, loader.project_state())


@pytest.mark.parametrize(
    ("operation", "reason"),
    [
        (migrations.RemoveField("user", "first_name"), "supprime"),
        (migrations.DeleteModel("user"), "supprime"),
        (migrations.RenameField("user", "first_name", "given_name"), "renomme"),
        (migrations.RunPython(migrations.RunPython.noop), "réécrit"),
        (migrations.RunSQL("SELECT 1"), "réécrit"),
        (
            migrations.AddField("user", "nickname", models.CharField(max_length=20)),
            "sans db_default",
        ),
        (
            migrations.AlterField("user", "sessions_revoked_at", models.DateTimeField()),
            "devenu obligatoire",
        ),
    ],
)
def test_unsafe_operations_are_detected(operation, reason):
    problems = _check(operation)
    assert len(problems) == 1
    assert reason in problems[0]


@pytest.mark.parametrize(
    "operation",
    [
        migrations.AddField("user", "nickname", models.CharField(max_length=20, null=True)),
        migrations.AddField("user", "nickname", models.CharField(max_length=20, db_default="")),
        migrations.AddField("user", "friends", models.ManyToManyField("accounts.user")),
        migrations.AlterField(
            "user", "sessions_revoked_at", models.DateTimeField(null=True, blank=True)
        ),
    ],
)
def test_compatible_operations_are_accepted(operation):
    assert _check(operation) == []


def test_fields_of_a_model_created_in_the_same_migration_are_accepted():
    assert (
        _check(
            migrations.CreateModel("Note", [("id", models.BigAutoField(primary_key=True))]),
            migrations.AddField("note", "text", models.TextField()),
        )
        == []
    )


def test_approval_file_format():
    text = "# commentaire\n\naccounts.0007_retrait  # 2027-01-10, accord de JP\n"
    assert approved_migrations(text) == {"accounts.0007_retrait"}
