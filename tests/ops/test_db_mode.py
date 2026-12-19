"""Mode de la base dans chaque déploiement (spec 013, D-246, R6, T011).

single (défaut : la production d'aujourd'hui) : étapes et appels inchangés. runtime et
protected : l'application tourne sous le rôle d'exécution ; les migrations gardent le
propriétaire, ses identifiants passés par leur nom (-e NOM), jamais en argument ; l'étape roles
suit migrate et envoie à psql, dans le conteneur db de l'instance, le SQL de roles_sql, avec
l'empreinte SCRAM du mot de passe passée elle aussi par son nom. La répétition ne change pas.
"""

import base64

import pytest

from tests.ops.fakes import (
    DIGEST_A,
    DIGEST_B,
    PREPROD_SECRETS,
    fildeau,
    result_line,
    run,
    state,
    write_env,
)

OWNER_WORD = "proprietaire-fictif"
RUNTIME_WORD = "execution-fictive"
RUNTIME_SETTINGS = {
    "FILDEAU_DB_MODE": "runtime",
    "FILDEAU_DB_RUNTIME_USER": "fildeau_runtime",
    "FILDEAU_DB_RUNTIME_PASSWORD": RUNTIME_WORD,
    "FILDEAU_APP_DB_PASSWORD": OWNER_WORD,
}
MIGRATE = ["python", "manage.py", "migrate", "--noinput"]
PSQL = ["psql", "--no-psqlrc", "--quiet", "--set", "ON_ERROR_STOP=1"]
PSQL += ["--username", "postgres", "--dbname", "fildeau"]


def with_mode(root, mode: str) -> None:
    write_env(root, **{**RUNTIME_SETTINGS, "FILDEAU_DB_MODE": mode})


def tail(call: list[str]) -> list[str]:
    """Arguments après docker compose --project-name … --file … --env-file …."""
    return call[8:]


def matches(verifier: str, password: str) -> bool:
    """Empreinte recalculée avec son propre sel : même mot de passe ?"""
    salt = base64.b64decode(verifier.split("$")[1].split(":")[1])
    return fildeau.scram_verifier(password, salt=salt) == verifier


# --- single : la production d'aujourd'hui ---------------------------------------------------


def test_single_production_deploys_as_today(in_service, capsys):
    assert run("deploy", DIGEST_B, server=in_service) == 0
    line = result_line(capsys)
    durations = line.split("durations=")[1]
    assert [item.split("=")[0] for item in durations.split(",")] == [
        "pull",
        "services",
        "backup",
        "rehearsal",
        "migrate",
        "switch",
    ]
    assert "roles" not in in_service.ops
    assert (
        tail(in_service.call_for("migrate")) == ["run", "--rm", "--no-deps", "-T", "app"] + MIGRATE
    )
    assert in_service.roles_scripts == []


@pytest.mark.parametrize(
    "changes",
    [
        {"FILDEAU_DB_RUNTIME_USER": "fildeau_runtime"},
        {"FILDEAU_DB_RUNTIME_PASSWORD": RUNTIME_WORD},
        {"FILDEAU_DB_MODE": "protege"},
        {**RUNTIME_SETTINGS, "FILDEAU_DB_RUNTIME_PASSWORD": None},
        {**RUNTIME_SETTINGS, "FILDEAU_DB_RUNTIME_USER": "fildeau_app"},
        {**RUNTIME_SETTINGS, "FILDEAU_DB_RUNTIME_USER": None},
        {**RUNTIME_SETTINGS, "FILDEAU_DB_RUNTIME_PASSWORD": "avec espace"},
        {**RUNTIME_SETTINGS, "FILDEAU_APP_DB_PASSWORD": None},
        {**RUNTIME_SETTINGS, "FILDEAU_DB_MODE": "protected", "FILDEAU_APP_DB_PASSWORD": ""},
    ],
)
@pytest.mark.parametrize("argv", [("deploy", DIGEST_B), ("rollback",), ("backup",)])
def test_inconsistent_settings_are_refused_before_anything(
    in_service, server_root, changes, argv, capsys
):
    write_env(server_root, **changes)
    assert run(*argv, server=in_service) == fildeau.REFUSED
    assert result_line(capsys) == f"RESULT {argv[0]} failed step=environment durations="
    assert in_service.ops == []
    assert state(server_root, "current") == DIGEST_A
    assert RUNTIME_WORD not in "".join(in_service.logs)


def test_inconsistent_preprod_settings_are_refused(preprod_in_service, preprod_root, capsys):
    write_env(preprod_root, FILDEAU_DB_RUNTIME_PASSWORD=None)
    assert run("--preprod", "deploy", DIGEST_B, server=preprod_in_service) == fildeau.REFUSED
    assert result_line(capsys) == "RESULT deploy failed step=environment durations="
    assert preprod_in_service.ops == []


# --- runtime et protected -------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["runtime", "protected"])
def test_migrations_keep_the_owner_passed_by_name(in_service, server_root, mode):
    with_mode(server_root, mode)
    assert run("deploy", DIGEST_B, server=in_service) == 0
    call = in_service.call_for("migrate")
    assert tail(call) == [
        "run", "--rm", "--no-deps", "-T",
        "-e", "FILDEAU_DB_USER", "-e", "FILDEAU_DB_PASSWORD",
        "app", *MIGRATE,
    ]  # fmt: skip
    env = in_service.envs[in_service.ops.index("migrate")]
    assert env["FILDEAU_DB_USER"] == "fildeau_app"
    assert env["FILDEAU_DB_PASSWORD"] == OWNER_WORD
    every_argument = " ".join(" ".join(call) for call in in_service.calls)
    assert OWNER_WORD not in every_argument
    assert RUNTIME_WORD not in every_argument


@pytest.mark.parametrize("mode", ["runtime", "protected"])
def test_roles_follow_migrate(in_service, server_root, mode, capsys):
    with_mode(server_root, mode)
    assert run("deploy", DIGEST_B, server=in_service) == 0
    ops = in_service.ops
    assert ops.index("migrate") < ops.index("roles") < ops.index("up-next")
    assert ops.count("roles") == 1
    durations = result_line(capsys).split("durations=")[1]
    assert [item.split("=")[0] for item in durations.split(",")][-3:] == [
        "migrate",
        "roles",
        "switch",
    ]
    assert tail(in_service.call_for("roles")) == [
        "exec", "-T", "-e", fildeau.RUNTIME_VERIFIER, "db", *PSQL,
    ]  # fmt: skip
    env = in_service.envs[ops.index("roles")]
    assert matches(env[fildeau.RUNTIME_VERIFIER], RUNTIME_WORD)
    assert in_service.roles_scripts == [fildeau.roles_sql(mode)]
    assert RUNTIME_WORD not in in_service.roles_scripts[0]


def test_preprod_deploy_protects_its_journal(preprod_in_service):
    """La préproduction est en protected dès son installation (data-model.md)."""
    assert run("--preprod", "deploy", DIGEST_B, server=preprod_in_service) == 0
    assert preprod_in_service.roles_scripts == [fildeau.roles_sql("protected")]
    env = preprod_in_service.envs[preprod_in_service.ops.index("migrate")]
    assert env["FILDEAU_DB_USER"] == "fildeau_app"
    assert env["FILDEAU_DB_PASSWORD"] == PREPROD_SECRETS["FILDEAU_APP_DB_PASSWORD"]
    verifier = preprod_in_service.envs[preprod_in_service.ops.index("roles")][
        fildeau.RUNTIME_VERIFIER
    ]
    assert matches(verifier, PREPROD_SECRETS["FILDEAU_DB_RUNTIME_PASSWORD"])


@pytest.mark.parametrize("mode", ["single", "runtime", "protected"])
def test_rehearsal_is_unchanged(in_service, server_root, mode):
    """La répétition tourne en postgres sur la copie, avec les déclencheurs restaurés (R6)."""
    if mode != "single":
        with_mode(server_root, mode)
    assert run("deploy", DIGEST_B, server=in_service) == 0
    for call in in_service.calls_for("temp-migrate"):
        assert "-e" not in call
        assert call[-len(MIGRATE) :] == MIGRATE


def test_failed_roles_keep_the_running_version(in_service, server_root, capsys):
    with_mode(server_root, "protected")
    in_service.fail["roles"] = 3
    assert run("deploy", DIGEST_B, server=in_service) == fildeau.MIGRATION_FAILED
    assert result_line(capsys).startswith("RESULT deploy failed step=roles durations=")
    assert "up-next" not in in_service.ops
    assert state(server_root, "current") == DIGEST_A
    assert in_service.running["app"] == fildeau.image_ref(DIGEST_A)


@pytest.mark.parametrize("mode", ["runtime", "protected"])
def test_maintenance_deploy_applies_roles_before_starting(in_service, server_root, mode):
    with_mode(server_root, mode)
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == 0
    ops = in_service.ops
    assert ops.index("migrate") < ops.index("roles") < ops.index("up-app")
    assert in_service.roles_scripts == [fildeau.roles_sql(mode)]


def test_first_deploy_creates_the_roles_before_the_app_starts(server, server_root):
    """Première installation (préproduction) : base vide, migrate, rôles, puis application."""
    with_mode(server_root, "protected")
    assert run("deploy", DIGEST_B, server=server) == 0
    ops = server.ops
    assert ops.index("migrate") < ops.index("roles") < ops.index("up-app")


def test_rollback_needs_no_roles(in_service, server_root):
    with_mode(server_root, "protected")
    (server_root / "state" / "previous").write_text(DIGEST_B + "\n", encoding="utf-8")
    in_service.local_images.add(DIGEST_B)
    assert run("rollback", server=in_service) == 0
    assert "roles" not in in_service.ops
    assert "migrate" not in in_service.ops
