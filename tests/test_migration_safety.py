"""Sécurité des migrations (FR-019, revue D5, lacune 7, D-071).

Pendant un déploiement, l'ancienne version tourne encore sur la base migrée ; en cas d'échec
ou de retour arrière, elle redémarre dessus (jamais de migration arrière). Une migration doit
donc rester compatible avec l'ancien code et ne jamais détruire ni réécrire de données, sauf
approbation explicite de JP inscrite dans ``deploy/approved-destructive-migrations.txt``
(migration destructive en deux temps, déployée avec la maintenance : ADR-0004). La règle est
dans ``apps/core/migration_safety.py``, partagée avec le déploiement (pending_migrations).
"""

import io
import json
from pathlib import Path

import pytest
from django.core.management import call_command
from django.db import migrations, models
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader

from apps.core.migration_operations import CreateRowsForEach
from apps.core.migration_safety import migration_problems, narrowing, project_apps

ROOT = Path(__file__).resolve().parent.parent
APPROVALS = ROOT / "deploy" / "approved-destructive-migrations.txt"

HELP = (
    "\nMigration à rendre compatible : champ facultatif ou avec db_default, suppression en deux "
    "temps. Sinon, accord explicite de JP inscrit dans deploy/approved-destructive-migrations.txt."
)


def approved_migrations(text: str) -> set[str]:
    entries = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return {entry for entry in entries if entry}


def test_project_migrations_are_safe():
    loader = MigrationLoader(None, ignore_no_migrations=True)
    approved = approved_migrations(APPROVALS.read_text(encoding="utf-8"))
    project = project_apps()
    problems = []
    for (app_label, name), migration in sorted(loader.disk_migrations.items()):
        if app_label not in project or f"{app_label}.{name}" in approved:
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
        # Colonne plus étroite ou contrainte nouvelle : une écriture de l'ancien code échouerait.
        (
            migrations.AlterField("user", "first_name", models.CharField(max_length=20)),
            "longueur maximale réduite",
        ),
        (
            migrations.AlterField("user", "first_name", models.IntegerField(default=0)),
            "type de colonne changé",
        ),
        (
            migrations.AlterField(
                "user", "first_name", models.CharField(max_length=150, blank=True, unique=True)
            ),
            "valeur unique imposée",
        ),
        # Opération sur la base cachée dans un SeparateDatabaseAndState.
        (
            migrations.SeparateDatabaseAndState(
                database_operations=[migrations.RemoveField("user", "first_name")]
            ),
            "supprime",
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
        # Colonne élargie : accepte tout ce que l'ancien code écrit.
        migrations.AlterField("user", "first_name", models.CharField(max_length=200, blank=True)),
        migrations.AlterField("user", "first_name", models.TextField(blank=True)),
        # État seul : la base ne change pas.
        migrations.SeparateDatabaseAndState(
            state_operations=[migrations.RemoveField("user", "first_name")]
        ),
    ],
)
def test_compatible_operations_are_accepted(operation):
    assert _check(operation) == []


def decimal(digits: int, places: int) -> models.DecimalField:
    return models.DecimalField(max_digits=digits, decimal_places=places)


@pytest.mark.parametrize(
    ("before", "after", "reason"),
    [
        (decimal(10, 2), decimal(10, 4), "précision réduite"),  # partie entière plus courte
        (decimal(10, 2), decimal(10, 1), "précision réduite"),  # centimes arrondis
        (decimal(10, 2), decimal(12, 3), None),
        (models.IntegerField(), models.BigIntegerField(), None),
        (models.BigIntegerField(), models.IntegerField(), "type de colonne changé"),
        (models.CharField(), models.CharField(max_length=50), "longueur maximale réduite"),
    ],
)
def test_column_changes_that_old_code_could_break(before, after, reason):
    result = narrowing(before, after)
    if reason is None:
        assert result is None
    else:
        assert result.startswith(reason)


def test_fields_of_a_model_created_in_the_same_migration_are_accepted():
    assert (
        _check(
            migrations.CreateModel("Note", [("id", models.BigAutoField(primary_key=True))]),
            migrations.AddField("note", "text", models.TextField()),
        )
        == []
    )


class _HomeMadeOperation(migrations.operations.base.Operation):
    """Opération écrite pour un projet : le contrôle ne sait pas ce qu'elle fait à la base."""

    def state_forwards(self, app_label, state):
        pass

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        pass

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        pass

    def describe(self):
        return "Opération maison"


def _card():
    return migrations.CreateModel(
        "Card",
        [("user", models.OneToOneField("accounts.user", models.CASCADE, primary_key=True))],
    )


def test_rows_may_fill_a_table_created_in_the_same_migration():
    """Lot F4 : une fiche par compte existant, dans la table neuve de la même migration."""
    operation = CreateRowsForEach(model_name="Card", source="accounts.User", link="user")
    assert _check(_card(), operation) == []


def test_rows_may_not_fill_a_table_the_old_code_already_uses():
    problems = _check(CreateRowsForEach(model_name="User", source="accounts.User", link="id"))
    assert len(problems) == 1
    assert "remplit une table que cette migration ne crée pas" in problems[0]


def test_an_operation_unknown_to_the_check_is_refused():
    problems = _check(_card(), _HomeMadeOperation())
    assert len(problems) == 1
    assert "Opération maison (opération inconnue de ce contrôle)" in problems[0]


def test_approval_file_format():
    text = "# commentaire\n\naccounts.0007_retrait  # 2027-01-10, accord de JP\n"
    assert approved_migrations(text) == {"accounts.0007_retrait"}


# --- Au déploiement : migrations restant à appliquer sur la copie de la base (D-071). ---


def pending_report() -> dict:
    out = io.StringIO()
    call_command("pending_migrations", stdout=out)
    return json.loads(out.getvalue())


@pytest.mark.django_db
def test_up_to_date_database_has_nothing_pending():
    assert pending_report() == {"pending": [], "incompatible": []}


def last_project_migration(app_label: str = "accounts") -> tuple[str, str]:
    loader = MigrationLoader(None, ignore_no_migrations=True)
    return max(key for key in loader.disk_migrations if key[0] == app_label)


def plan_with(monkeypatch, operations) -> tuple[str, str]:
    """Plan de migrate simulé : la dernière migration d'accounts, avec ces opérations."""
    key = last_project_migration()

    def fake_plan(executor, targets, clean_start=False):
        migration = executor.loader.graph.nodes[key]
        monkeypatch.setattr(migration, "operations", operations)
        return [(migration, False)]

    monkeypatch.setattr(MigrationExecutor, "migration_plan", fake_plan)
    return key


@pytest.mark.django_db
def test_pending_compatible_migration_is_listed_without_problem(monkeypatch):
    key = plan_with(
        monkeypatch,
        [migrations.AddField("user", "nickname", models.CharField(max_length=20, null=True))],
    )
    assert pending_report() == {"pending": [".".join(key)], "incompatible": []}


@pytest.mark.django_db
def test_pending_incompatible_migration_is_reported(monkeypatch):
    key = plan_with(monkeypatch, [migrations.RemoveField("user", "first_name")])
    report = pending_report()
    assert report["pending"] == [".".join(key)]
    assert len(report["incompatible"]) == 1
    assert "supprime" in report["incompatible"][0]
