"""Rôles de la base en deux temps, sur PostgreSQL 18 réel (spec 013, D-246, R6, T010).

Le SQL est celui que produit fildeau (roles_sql), envoyé à psql comme sur le serveur : en
superutilisateur, options PSQL_OPTIONS, mot de passe du rôle d'exécution en empreinte SCRAM
(scram_verifier) lue par \\getenv dans l'environnement, jamais en argument ni en clair. Une base
migrée sert de modèle ; chaque test en reçoit une copie et son propre rôle d'exécution, tirés au
hasard, retirés à la fin. Le code de l'application tourne dans des processus à part, avec les
identifiants du rôle d'exécution (ou du propriétaire en single), comme sur le serveur.

psql (15 ou plus) absent, ou serveur non joignable en superutilisateur : échec en CI, test sauté
sur le poste (l'image fildeau-dev n'a pas psql ; image locale dérivée, voir tasks.md T010).
"""

import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
import yaml
from psycopg import errors, sql

from tests.ops.fakes import fildeau

ROOT = Path(__file__).resolve().parents[2]
SERVER = {
    "host": os.environ.get("FILDEAU_DB_HOST", "localhost"),
    "port": os.environ.get("FILDEAU_DB_PORT", "5432"),
    "user": os.environ.get("FILDEAU_DB_USER", "postgres"),
    "password": os.environ.get("FILDEAU_DB_PASSWORD", ""),
}
PSQL = shutil.which("psql")
JOURNAL = fildeau.JOURNAL
TRIGGERS = set(fildeau.JOURNAL_TRIGGERS)
# Requêtes du journal, écrites en entier (table de fildeau.JOURNAL, vérifiée par un test).
ENTRY = (
    "INSERT INTO core_auditentry (at, action, object_type, object_id, field, old_value, new_value)"
    " VALUES (now(), 'essai', '', '', '', '', '') RETURNING id"
)
UPDATE_ENTRY = "UPDATE core_auditentry SET action = 'modifié' WHERE id = %s"
DELETE_ENTRY = "DELETE FROM core_auditentry WHERE id = %s"
TRUNCATE_JOURNAL = "TRUNCATE core_auditentry"


def unavailable(reason: str) -> None:
    if os.environ.get("CI"):
        pytest.fail(reason)
    pytest.skip(reason)


@dataclass(frozen=True)
class Base:
    database: str
    owner: str
    owner_password: str
    runtime: str
    runtime_password: str


def admin(database: str = "postgres") -> psycopg.Connection:
    return psycopg.connect(
        host=SERVER["host"],
        port=SERVER["port"],
        user=SERVER["user"],
        password=SERVER["password"],
        dbname=database,
        autocommit=True,
        connect_timeout=5,
    )


def connect(base: Base, *, owner: bool = False) -> psycopg.Connection:
    """Connexion par mot de passe, comme l'application, en propriétaire ou en exécution."""
    return psycopg.connect(
        host=SERVER["host"],
        port=SERVER["port"],
        user=base.owner if owner else base.runtime,
        password=base.owner_password if owner else base.runtime_password,
        dbname=base.database,
        autocommit=True,
        connect_timeout=5,
    )


def apply(base: Base, mode: str, *, verifier: str | None = "") -> subprocess.CompletedProcess:
    """SQL du mode envoyé à psql en superutilisateur, comme dans le conteneur de la base.

    verifier : empreinte passée à psql ; par défaut celle du mot de passe du test ; None : absente.
    """
    script = fildeau.roles_sql(mode, database=base.database, owner=base.owner, runtime=base.runtime)
    command = [PSQL, *fildeau.PSQL_OPTIONS, "--host", SERVER["host"], "--port", SERVER["port"]]
    command += ["--username", SERVER["user"], "--dbname", base.database]
    env = {**os.environ, "PGPASSWORD": SERVER["password"]}
    if verifier == "":
        verifier = fildeau.scram_verifier(base.runtime_password)
    if verifier is not None:
        env[fildeau.RUNTIME_VERIFIER] = verifier
    result = subprocess.run(  # noqa: S603 — psql, arguments fixes
        command, input=script, env=env, capture_output=True, text=True, timeout=60, check=False
    )
    assert base.runtime_password not in " ".join(command) + script
    return result


def applied(base: Base, mode: str) -> None:
    result = apply(base, mode)
    assert result.returncode == 0, result.stderr


def django(base: Base, *argv: str, owner: bool = False) -> subprocess.CompletedProcess:
    """manage.py dans un processus à part, avec les identifiants du rôle choisi."""
    env = {
        **os.environ,
        "FILDEAU_DB_HOST": SERVER["host"],
        "FILDEAU_DB_PORT": SERVER["port"],
        "FILDEAU_DB_NAME": base.database,
        "FILDEAU_DB_USER": base.owner if owner else base.runtime,
        "FILDEAU_DB_PASSWORD": base.owner_password if owner else base.runtime_password,
        "FILDEAU_DATA_PROTECTED": "0",
        "FILDEAU_DEMO_PASSWORD": secrets.token_urlsafe(12),
        "PYTHONUTF8": "1",
    }
    return subprocess.run(  # noqa: S603 — l'interpréteur des tests, arguments fixes
        [sys.executable, "manage.py", *argv],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def succeeded(result: subprocess.CompletedProcess) -> str:
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def triggers(base: Base) -> dict[str, tuple[int, str]]:
    with admin(base.database) as connection:
        rows = connection.execute(
            "SELECT tgname, oid, tgenabled FROM pg_trigger "
            "WHERE tgrelid = %s::regclass AND NOT tgisinternal",
            (f"public.{JOURNAL}",),
        ).fetchall()
    return {name: (oid, enabled) for name, oid, enabled in rows}


def privileges(base: Base) -> dict[str, bool]:
    with admin(base.database) as connection:
        return {
            privilege: connection.execute(
                "SELECT has_table_privilege(%s, %s, %s)", (base.runtime, JOURNAL, privilege)
            ).fetchone()[0]
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
        }


def refused(connection: psycopg.Connection, statement, params: tuple = ()) -> str:
    with pytest.raises(errors.InsufficientPrivilege) as caught:
        connection.execute(statement, params or None)
    return str(caught.value)


@pytest.fixture(scope="module")
def template():
    """Base migrée par son propriétaire (rôle comme deploy/db-init), modèle des tests."""
    if not PSQL:
        unavailable("psql absent : tests des rôles de la base impossibles")
    version = subprocess.run(  # noqa: S603 — psql, arguments fixes
        [PSQL, "--version"], capture_output=True, text=True, check=True
    ).stdout
    major = int(re.search(r"(\d+)(?:\.\d+)+", version).group(1))
    if major < 15:
        unavailable(f"psql {major} : \\getenv demande psql 15 ou plus")
    try:
        connection = admin()
    except psycopg.OperationalError as error:
        unavailable(f"serveur PostgreSQL non joignable : {error}")
    with connection:
        number, superuser = connection.execute(
            "SELECT current_setting('server_version_num')::int, rolsuper "
            "FROM pg_roles WHERE rolname = current_user"
        ).fetchone()
        if number < 180000 or not superuser:
            unavailable("PostgreSQL 18 en superutilisateur attendu")
        suffix = secrets.token_hex(4)
        owner, owner_password = f"owner_{suffix}", secrets.token_urlsafe(16)
        database = f"roles_model_{suffix}"
        connection.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION"
            ).format(sql.Identifier(owner), sql.Literal(owner_password))
        )
        connection.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(
                sql.Identifier(database), sql.Identifier(owner)
            )
        )
        model = Base(database, owner, owner_password, "", "")
        try:
            succeeded(django(model, "migrate", "--noinput", owner=True))
            yield model
        finally:
            connection.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database))
            )
            connection.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(owner)))


@pytest.fixture
def base(template):
    """Copie de la base modèle et rôle d'exécution du test (le SQL le crée)."""
    suffix = secrets.token_hex(4)
    created = Base(
        database=f"roles_{suffix}",
        owner=template.owner,
        owner_password=template.owner_password,
        runtime=f"runtime_{suffix}",
        runtime_password=secrets.token_urlsafe(16),
    )
    name = sql.Identifier(created.database)
    with admin() as connection:
        connection.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE {} OWNER {}").format(
                name, sql.Identifier(template.database), sql.Identifier(template.owner)
            )
        )
        connection.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(name))
        try:
            yield created
        finally:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
            connection.execute(
                sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(created.runtime))
            )


# --- SQL produit (sans base) ----------------------------------------------------------------


def test_single_needs_no_sql():
    assert fildeau.roles_sql("single") == ""


@pytest.mark.parametrize(
    "names",
    [
        {"runtime": 'fildeau"; DROP TABLE x; --'},
        {"database": "Fildeau"},
        {"owner": "a" * 64},
        {"table": "core_auditentry; --"},
    ],
)
def test_roles_sql_refuses_unexpected_names(names):
    with pytest.raises(ValueError, match="nom SQL non admis"):
        fildeau.roles_sql("runtime", **names)


def test_ci_runs_these_tests_with_psql():
    """Le job unit-integration a psql avant les tests : sans lui, ces tests y échouent."""
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    names = [step.get("name", "") for step in workflow["jobs"]["unit-integration"]["steps"]]
    client = names.index("Client psql (rôles de la base)")
    assert client < next(i for i, name in enumerate(names) if name.startswith("Tests unitaires"))


def test_statements_target_the_journal_of_fildeau():
    assert JOURNAL == "core_auditentry"


def test_roles_sql_refuses_an_unknown_mode():
    with pytest.raises(ValueError, match="mode de la base inconnu"):
        fildeau.roles_sql("protege")


@pytest.mark.parametrize("mode", ["runtime", "protected"])
def test_password_is_read_by_getenv_only(mode):
    script = fildeau.roles_sql(mode)
    assert f"\\getenv runtime_verifier {fildeau.RUNTIME_VERIFIER}\n" in script
    assert "PASSWORD :'runtime_verifier'" in script
    assert script.count("PASSWORD") == 1


def test_verifier_has_the_postgresql_format():
    verifier = fildeau.scram_verifier("mot-de-passe-fictif", salt=bytes(16))
    assert re.fullmatch(
        r"SCRAM-SHA-256\$4096:[A-Za-z0-9+/=]{24}\$[A-Za-z0-9+/=]{44}:[A-Za-z0-9+/=]{44}", verifier
    )
    assert verifier == fildeau.scram_verifier("mot-de-passe-fictif", salt=bytes(16))
    assert verifier != fildeau.scram_verifier("mot-de-passe-fictif")


@pytest.mark.parametrize("password", ["", "avec espace", "accentué", "tab\tulation"])
def test_verifier_refuses_unexpected_passwords(password):
    with pytest.raises(ValueError, match="vide ou non admis"):
        fildeau.scram_verifier(password)


# --- PostgreSQL 18 réel ---------------------------------------------------------------------


@pytest.mark.parametrize("verifier", [None, "un-mot-de-passe-en-clair", "SCRAM-SHA-256$"])
def test_missing_or_clear_password_changes_nothing(base, verifier):
    result = apply(base, "runtime", verifier=verifier)
    assert result.returncode != 0
    assert f"{fildeau.RUNTIME_VERIFIER} absente ou invalide" in result.stderr
    with admin(base.database) as connection:
        assert not connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (base.runtime,)
        ).fetchone()


def test_runtime_role_logs_in_with_its_password_only(base):
    """L'empreinte reçue par PostgreSQL ouvre la connexion avec le mot de passe de config/.env."""
    applied(base, "runtime")
    with admin(base.database) as connection:
        stored = connection.execute(
            "SELECT rolpassword FROM pg_authid WHERE rolname = %s", (base.runtime,)
        ).fetchone()[0]
    assert stored.startswith("SCRAM-SHA-256$4096:")
    with connect(base) as runtime:
        assert runtime.execute("SELECT current_user").fetchone() == (base.runtime,)
    wrong = Base(base.database, base.owner, base.owner_password, base.runtime, "faux-mot-de-passe")
    with pytest.raises(psycopg.OperationalError):
        connect(wrong)
    # Rejoué avec un autre mot de passe : changé (rotation).
    rotated = Base(base.database, base.owner, base.owner_password, base.runtime, "nouveau-fictif")
    applied(rotated, "runtime")
    with connect(rotated) as runtime:
        assert runtime.execute("SELECT 1").fetchone() == (1,)


def test_runtime_role_writes_but_owns_nothing(base):
    applied(base, "runtime")
    with admin(base.database) as connection:
        attributes = connection.execute(
            "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication, "
            "rolbypassrls, rolinherit FROM pg_roles WHERE rolname = %s",
            (base.runtime,),
        ).fetchone()
        owned = connection.execute(
            "SELECT count(*) FROM pg_class WHERE relowner = %s::regrole", (base.runtime,)
        ).fetchone()[0]
        members = connection.execute(
            "SELECT count(*) FROM pg_auth_members WHERE member = %s::regrole", (base.runtime,)
        ).fetchone()[0]
    assert attributes == (True, False, False, False, False, False, True)
    assert owned == 0
    assert members == 0
    assert triggers(base) == {}
    with connect(base) as runtime:
        (entry,) = runtime.execute(ENTRY).fetchone()
        runtime.execute(UPDATE_ENTRY, (entry,))
        runtime.execute(DELETE_ENTRY, (entry,))
        refused(runtime, TRUNCATE_JOURNAL)
        refused(runtime, "CREATE TABLE public.essai (id int)")
        refused(runtime, "ALTER TABLE core_auditentry DISABLE TRIGGER ALL")
        refused(runtime, sql.SQL("SET ROLE {}").format(sql.Identifier(base.owner)))


def test_protected_journal_refuses_changes_to_every_role(base):
    applied(base, "runtime")
    applied(base, "protected")
    assert triggers(base).keys() == TRIGGERS
    assert {enabled for _, enabled in triggers(base).values()} == {"O"}
    assert privileges(base) == {
        "SELECT": True,
        "INSERT": True,
        "UPDATE": False,
        "DELETE": False,
        "TRUNCATE": False,
    }
    with connect(base) as runtime:
        (entry,) = runtime.execute(ENTRY).fetchone()
        refused(runtime, UPDATE_ENTRY, (entry,))
        refused(runtime, DELETE_ENTRY, (entry,))
        refused(runtime, TRUNCATE_JOURNAL)
        refused(runtime, "DROP TRIGGER fildeau_journal_no_update ON core_auditentry")
        refused(runtime, "ALTER TABLE core_auditentry DISABLE TRIGGER fildeau_journal_no_update")
        # Mode réplique (déclencheurs ordinaires muets) : réservé au superutilisateur.
        refused(runtime, "SET session_replication_role = replica")
        # Un GRANT sans droit n'accorde rien (simple avertissement de PostgreSQL).
        runtime.execute(
            sql.SQL("GRANT UPDATE ON core_auditentry TO {}").format(sql.Identifier(base.runtime))
        )
        refused(runtime, UPDATE_ENTRY, (entry,))
        # Les autres tables restent modifiables.
        runtime.execute("UPDATE django_session SET expire_date = expire_date")
    with connect(base, owner=True) as owner:
        for statement, params in (
            (UPDATE_ENTRY, (entry,)),
            (DELETE_ENTRY, (entry,)),
            (TRUNCATE_JOURNAL, ()),
        ):
            assert "journal protégé (D-070)" in refused(owner, statement, params)
        refused(owner, "SET session_replication_role = replica")
    with admin(base.database) as connection:
        assert connection.execute(
            "SELECT action FROM core_auditentry WHERE id = %s", (entry,)
        ).fetchone() == ("essai",)


def test_replay_changes_nothing_and_takes_no_lock_on_the_journal(base):
    applied(base, "protected")
    before = (triggers(base), privileges(base))
    # Un ajout au journal en cours (verrou ROW EXCLUSIVE) : le SQL rejoué ne l'attend pas.
    with connect(base) as writer:
        writer.autocommit = False
        writer.execute(ENTRY)
        started = time.monotonic()
        applied(base, "protected")
        elapsed = time.monotonic() - started
        writer.commit()
    assert elapsed < 5
    assert (triggers(base), privileges(base)) == before
    applied(base, "runtime")
    applied(base, "runtime")
    assert triggers(base) == {}


def test_disabled_trigger_is_enabled_again(base):
    applied(base, "protected")
    with admin(base.database) as connection:
        connection.execute("ALTER TABLE core_auditentry DISABLE TRIGGER fildeau_journal_no_update")
    applied(base, "protected")
    assert {enabled for _, enabled in triggers(base).values()} == {"O"}


def test_future_tables_are_open_to_the_runtime_role(base):
    """Une table créée ensuite par une migration (propriétaire) : droits par défaut."""
    applied(base, "runtime")
    with connect(base, owner=True) as owner:
        owner.execute(
            "CREATE TABLE public.essai_futur "
            "(id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, n serial, label text)"
        )
    with connect(base) as runtime:
        (row,) = runtime.execute(
            "INSERT INTO public.essai_futur (label) VALUES ('a') RETURNING id"
        ).fetchone()
        runtime.execute("UPDATE public.essai_futur SET label = 'b' WHERE id = %s", (row,))
        assert runtime.execute("SELECT label FROM public.essai_futur").fetchone() == ("b",)
        runtime.execute("DELETE FROM public.essai_futur WHERE id = %s", (row,))


def test_return_from_protected_to_runtime_then_single(base):
    applied(base, "runtime")
    applied(base, "protected")
    applied(base, "runtime")
    assert triggers(base) == {}
    assert privileges(base)["UPDATE"] and privileges(base)["DELETE"]
    with connect(base) as runtime:
        (entry,) = runtime.execute(ENTRY).fetchone()
        runtime.execute(DELETE_ENTRY, (entry,))
    assert apply(base, "single").stdout == ""
    with connect(base, owner=True) as owner:
        (entry,) = owner.execute(ENTRY).fetchone()
        owner.execute(UPDATE_ENTRY, (entry,))


# --- Contrôles de db-mode (db_state_sql, contracts/ops-preprod.md, T036) ---------------------


def db_state(base: Base) -> fildeau.DbState:
    """Contrôles de db-mode envoyés à psql en superutilisateur, comme dans le conteneur db."""
    script = fildeau.db_state_sql(database=base.database, owner=base.owner, runtime=base.runtime)
    command = [PSQL, *fildeau.PSQL_OPTIONS, "--tuples-only", "--no-align"]
    command += ["--host", SERVER["host"], "--port", SERVER["port"]]
    command += ["--username", SERVER["user"], "--dbname", base.database]
    result = subprocess.run(  # noqa: S603 — psql, arguments fixes
        command,
        input=script,
        env={**os.environ, "PGPASSWORD": SERVER["password"]},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    found = fildeau.parse_db_state(result.stdout, owner=base.owner, runtime=base.runtime)
    assert found is not None, result.stdout
    return found


def test_db_state_reads_the_journal_protection_of_each_mode(base):
    applied(base, "runtime")
    state = db_state(base)
    assert (state.journal, state.triggers) == (fildeau.SQLSTATE_OK, {})
    applied(base, "protected")
    state = db_state(base)
    assert state.journal == fildeau.SQLSTATE_REFUSED
    assert state.triggers == dict.fromkeys(TRIGGERS, "O")
    applied(base, "runtime")
    state = db_state(base)
    assert (state.journal, state.triggers) == (fildeau.SQLSTATE_OK, {})


def test_db_state_changes_nothing(base):
    applied(base, "runtime")
    with connect(base) as runtime:
        (entry,) = runtime.execute(ENTRY).fetchone()
    before = (triggers(base), privileges(base))
    db_state(base)
    assert (triggers(base), privileges(base)) == before
    with admin(base.database) as connection:
        assert connection.execute(
            "SELECT action FROM core_auditentry WHERE id = %s", (entry,)
        ).fetchone() == ("essai",)
        assert connection.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = 'fildeau_journal_check'"
        ).fetchone() == (0,)


def test_db_state_counts_the_connections_of_each_role(base):
    applied(base, "runtime")
    with connect(base) as runtime, connect(base, owner=True) as owner:
        runtime.execute("SELECT 1")
        owner.execute("SELECT 1")
        assert db_state(base).connections == {base.owner: 1, base.runtime: 1}
    deadline = time.monotonic() + 10
    while (connections := db_state(base).connections) and time.monotonic() < deadline:
        time.sleep(0.2)
    assert connections == {}


def test_db_state_without_runtime_role_gives_another_code(base):
    """Rôle d'exécution jamais créé (single) : ni 00000 ni 42501, contrôle en échec."""
    state = db_state(base)
    assert state.journal not in (fildeau.SQLSTATE_OK, fildeau.SQLSTATE_REFUSED)
    assert state.triggers == {}


SEEDS = fildeau.DEMO_SEEDS  # comme fildeau --preprod reset (heures du lot F6 comprises)
# Contrôle des comptes fictifs (préproduction), lancé par fildeau dans la version en service.
CHECKS = ("fictitious_check",)
# Code de l'application lancé dans un seul processus par temps : commandes, puis journal.
APPLICATION = """
from django.core.management import call_command
from django.db import DatabaseError, transaction
from apps.core.audit import record
from apps.core.models import AuditEntry
for command in COMMANDS:
    call_command(command, verbosity=0)
entry = record("essai.roles")
for name, change in (
    ("update", lambda: AuditEntry.objects.filter(pk=entry.pk).update(action="x")),
    ("delete", lambda: AuditEntry.objects.filter(pk=entry.pk).delete()),
):
    try:
        with transaction.atomic():
            change()
        print("journal", name, "admis")
    except DatabaseError:
        print("journal", name, "refusé")
"""
MIGRATIONS = """
from django.core.management import call_command
call_command("migrate", "core", "0003", interactive=False, verbosity=0)
call_command("migrate", interactive=False, verbosity=0)
"""


def application(base: Base, commands: tuple[str, ...], *, owner: bool = False) -> list[str]:
    """Commandes de l'application, puis ajout au journal et essais de modification."""
    code = f"COMMANDS = {commands!r}\n" + APPLICATION
    output = succeeded(django(base, "shell", "--no-imports", "-c", code, owner=owner))
    return [line for line in output.splitlines() if line.startswith("journal ")]


def test_application_runs_under_the_runtime_role_in_each_mode(base):
    """FR-018, US4 scénario 1 : le code de l'application, avec les identifiants de chaque temps."""
    applied(base, "runtime")
    assert application(base, (*SEEDS, *CHECKS)) == [
        "journal update admis",
        "journal delete admis",
    ]
    applied(base, "protected")
    # Toutes les données fictives, comme fildeau --preprod reset (préproduction en protected).
    assert application(base, (*SEEDS, *CHECKS)) == [
        "journal update refusé",
        "journal delete refusé",
    ]
    # Les migrations restent au propriétaire, journal compris (index de core 0004).
    succeeded(django(base, "shell", "--no-imports", "-c", MIGRATIONS, owner=True))
    # Retour au premier temps : l'application se connecte de nouveau en propriétaire.
    applied(base, "runtime")
    assert apply(base, "single").stdout == ""
    assert application(base, ("seed_demo",), owner=True) == [
        "journal update admis",
        "journal delete admis",
    ]
