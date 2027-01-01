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
        tail(in_service.call_for("migrate"))
        == ["run", "--rm", "--no-deps", "-T", "-e", fildeau.MIGRATE_OPTIONS, "app"] + MIGRATE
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
        "-e", "FILDEAU_DB_USER", "-e", "FILDEAU_DB_PASSWORD", "-e", fildeau.MIGRATE_OPTIONS,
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


def test_failed_roles_never_copy_the_psql_output(in_service, server_root, capsys):
    """Une erreur de psql peut recopier la requête (LINE n: ... PASSWORD 'SCRAM-SHA-256$...') :
    message fixe, rien de sa sortie au journal (revue de sécurité du lot T4)."""
    with_mode(server_root, "protected")
    leak = "LINE 1: ALTER ROLE fildeau_runtime PASSWORD 'SCRAM-SHA-256$4096:c2VsZg==$abc'"
    in_service.do_roles = lambda args, **_: fildeau.Result(3, leak, leak)
    assert run("deploy", DIGEST_B, server=in_service) == fildeau.MIGRATION_FAILED
    out = capsys.readouterr()
    assert not any("SCRAM-SHA-256$" in text for text in [out.out, out.err, *in_service.logs])
    assert any("échec de psql (3), sortie non recopiée" in log for log in in_service.logs)
    assert state(server_root, "current") == DIGEST_A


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


# --- Premier déploiement sur une base neuve (correctif du lot T4, D-320) ----------------------
# Serveur, 19.12.2026 : préproduction installée en protected, base vide, rôle d'exécution pas
# encore créé (seule l'étape roles le crée, après migrate). Les empreintes de la sauvegarde se
# connectaient sous ce rôle : « password authentication failed », step=backup, code 6.


def fingerprint_indexes(server) -> list[int]:
    return [index for index, operation in enumerate(server.ops) if operation == "fingerprint"]


def test_first_protected_deploy_on_a_new_database(preprod, preprod_root, capsys):
    preprod.missing_roles = {fildeau.RUNTIME_ROLE}
    assert run("--preprod", "deploy", DIGEST_B, server=preprod) == 0
    assert result_line(capsys).startswith(f"RESULT deploy ok {DIGEST_B}")
    ops = preprod.ops
    # Empreintes avant migrate (deux sauvegardes) et après : toutes en propriétaire.
    assert len(fingerprint_indexes(preprod)) == 5
    for index in fingerprint_indexes(preprod):
        assert preprod.envs[index]["FILDEAU_DB_USER"] == fildeau.OWNER_ROLE
    assert ops.index("migrate") < ops.index("roles") < ops.index("up-app")
    assert preprod.roles_scripts == [fildeau.roles_sql("protected")]
    assert preprod.missing_roles == set()
    assert preprod.app_users["app"] == fildeau.RUNTIME_ROLE
    assert state(preprod_root, "current") == DIGEST_B


def test_without_the_fix_the_deploy_fails_like_the_server(preprod, monkeypatch, capsys):
    """Garde du test précédent : empreintes remises sous le rôle d'exécution (le code d'avant
    D-320), le serveur simulé refuse comme PostgreSQL et le déploiement s'arrête comme sur le
    serveur, avant toute migration."""
    preprod.missing_roles = {fildeau.RUNTIME_ROLE}
    monkeypatch.setattr(fildeau.Ops, "owner_credentials", lambda self: ([], {}))
    assert run("--preprod", "deploy", DIGEST_B, server=preprod) == fildeau.BACKUP_FAILED
    assert result_line(capsys).startswith("RESULT deploy failed step=backup durations=")
    assert any("password authentication failed" in line for line in preprod.logs)
    assert "migrate" not in preprod.ops


def test_single_fingerprints_are_unchanged(in_service):
    """Production d'aujourd'hui (single) : appel de toujours, sans identifiant ajouté (R9)."""
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert fingerprint_indexes(in_service)
    for index in fingerprint_indexes(in_service):
        assert tail(in_service.calls[index]) == [
            "run", "--rm", "--no-deps", "-T", "app", "python", "manage.py", "data_fingerprint",
        ]  # fmt: skip


@pytest.mark.parametrize("mode", ["runtime", "protected"])
def test_fingerprints_connect_as_the_owner_passed_by_name(in_service, server_root, mode):
    with_mode(server_root, mode)
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert fingerprint_indexes(in_service)
    for index in fingerprint_indexes(in_service):
        assert tail(in_service.calls[index]) == [
            "run", "--rm", "--no-deps", "-T",
            "-e", "FILDEAU_DB_USER", "-e", "FILDEAU_DB_PASSWORD",
            "app", "python", "manage.py", "data_fingerprint",
        ]  # fmt: skip
        assert in_service.envs[index]["FILDEAU_DB_USER"] == fildeau.OWNER_ROLE
        assert in_service.envs[index]["FILDEAU_DB_PASSWORD"] == OWNER_WORD
    every_argument = " ".join(" ".join(call) for call in in_service.calls)
    assert OWNER_WORD not in every_argument


def test_rollback_needs_no_roles(in_service, server_root):
    with_mode(server_root, "protected")
    (server_root / "state" / "previous").write_text(DIGEST_B + "\n", encoding="utf-8")
    in_service.local_images.add(DIGEST_B)
    assert run("rollback", server=in_service) == 0
    assert "roles" not in in_service.ops
    assert "migrate" not in in_service.ops


# --- db-mode : un temps à la fois (contracts/ops-preprod.md, revue R5, T036) -----------------

NEXT = fildeau.NEXT_SERVICE
# (mode de départ, mode visé) admis : single ⇄ runtime ⇄ protected.
PASSAGES = [
    ("single", "runtime"),
    ("runtime", "protected"),
    ("protected", "runtime"),
    ("runtime", "single"),
]
NOT_NEIGHBOURS = [
    ("single", "protected"),
    ("protected", "single"),
    ("single", "single"),
    ("runtime", "runtime"),
    ("protected", "protected"),
]


@pytest.fixture(params=["production", "preprod"])
def instance(request):
    """Les deux instances : db-mode y est admise (la production avec l'accord de JP)."""
    if request.param == "production":
        return request.getfixturevalue("in_service"), request.getfixturevalue("server_root"), ()
    server = request.getfixturevalue("preprod_in_service")
    return server, request.getfixturevalue("preprod_root"), ("--preprod",)


def start_in(server, root, mode: str) -> None:
    """Instance en service dans ce mode : config/.env, rôle de connexion des copies en marche
    et protection du journal, comme si le mode avait été posé avant."""
    if mode == "single":
        write_env(
            root,
            FILDEAU_DB_MODE=None,
            FILDEAU_DB_RUNTIME_USER=None,
            FILDEAU_DB_RUNTIME_PASSWORD=None,
            FILDEAU_APP_DB_PASSWORD=OWNER_WORD,
        )
    else:
        with_mode(root, mode)
    server.app_users = dict.fromkeys(("app", NEXT), server.env_db_user())
    server.journal_protected = mode == "protected"


def db_mode(instance, target: str) -> int:
    server, _, prefix = instance
    return run(*prefix, "db-mode", target, server=server)


def env_bytes(root) -> bytes:
    return (root / "config" / ".env").read_bytes()


def others(values: dict[str, str]) -> dict[str, str]:
    """Réglages que db-mode ne touche jamais."""
    return {
        key: value
        for key, value in values.items()
        if key != "FILDEAU_DB_MODE" and not key.startswith("FILDEAU_DB_RUNTIME_")
    }


def result_and_output(capsys) -> tuple[str, str]:
    out = capsys.readouterr().out
    lines = [line for line in out.splitlines() if line.startswith("RESULT")]
    assert len(lines) == 1, lines
    return lines[0], out


@pytest.mark.parametrize(("start", "target"), PASSAGES)
def test_each_passage(instance, start, target, capsys):
    server, root, _ = instance
    start_in(server, root, start)
    before = fildeau.read_env(root / "config" / ".env")
    current = state(root, "current")
    assert db_mode(instance, target) == 0
    line, out = result_and_output(capsys)
    assert line.startswith(f"RESULT db-mode ok mode={target} backup=")
    rollout = "single" in (start, target)
    roles = target != "single"
    durations = line.split(" durations=")[1]
    assert [item.split("=")[0] for item in durations.split(",")] == [
        "backup",
        *(["roles"] if roles else []),
        "settings",
        *(["switch"] if rollout else []),
        "controls",
    ]
    after = fildeau.read_env(root / "config" / ".env")
    assert after["FILDEAU_DB_MODE"] == target
    assert others(after) == others(before)
    fildeau.check_db_mode(after)
    assert oct((root / "config" / ".env").stat().st_mode & 0o777) == "0o600"
    # Sauvegarde vérifiée d'abord, puis le SQL du mode visé (aucun pour single).
    assert server.ops.index("dump") < min(
        server.ops.index(op) for op in ("roles", "db-state") if op in server.ops
    )
    if roles:
        assert server.roles_scripts == [fildeau.roles_sql(target)]
        verifier = server.envs[server.ops.index("roles")][fildeau.RUNTIME_VERIFIER]
        assert matches(verifier, after["FILDEAU_DB_RUNTIME_PASSWORD"])
    else:
        assert server.roles_scripts == []
    # Remplacement progressif seulement si les identifiants de l'application changent.
    assert ("up-next" in server.ops) == rollout
    assert ("up-app" in server.ops) == rollout
    if rollout and roles:
        assert server.ops.index("roles") < server.ops.index("up-next")
    assert server.running[NEXT] is None
    assert server.app_users["app"] == ("fildeau_app" if target == "single" else "fildeau_runtime")
    assert server.journal_protected == (target == "protected")
    # Contrôles en postgres dans le conteneur db, après tout le reste.
    assert server.ops[-1] == "db-state"
    assert tail(server.call_for("db-state")) == [
        "exec", "-T", "db", "psql", "--no-psqlrc", "--quiet", "--set", "ON_ERROR_STOP=1",
        "--tuples-only", "--no-align", "--username", "postgres", "--dbname", "fildeau",
    ]  # fmt: skip
    assert server.db_state_scripts[-1] == fildeau.db_state_sql()
    assert state(root, "current") == current
    # Mot de passe du rôle d'exécution : tiré au premier passage, gardé ensuite, jamais montré.
    password = after.get("FILDEAU_DB_RUNTIME_PASSWORD")
    if start == "single":
        assert fildeau.valid_runtime_password(password)
        assert len(password) >= 32
    elif target != "single":
        assert password == before["FILDEAU_DB_RUNTIME_PASSWORD"]
    for secret in filter(None, [password, before.get("FILDEAU_DB_RUNTIME_PASSWORD")]):
        assert secret not in " ".join(" ".join(call) for call in server.calls)
        assert secret not in "\n".join(server.logs)
        assert secret not in out


@pytest.mark.parametrize(("start", "target"), NOT_NEIGHBOURS)
def test_only_neighbouring_passages(instance, start, target, capsys):
    server, root, _ = instance
    start_in(server, root, start)
    before = env_bytes(root)
    assert db_mode(instance, target) == fildeau.REFUSED
    assert result_line(capsys) == "RESULT db-mode failed step=db-mode durations=-"
    assert set(server.ops) <= {"ps"}  # seulement la recherche de volumes Docker
    assert env_bytes(root) == before
    expected = f"déjà en mode {target}" if start == target else f"passage {start} → {target}"
    assert any(expected in message for message in server.logs)


def test_unknown_mode_is_refused(in_service):
    with pytest.raises(SystemExit):
        run("db-mode", "protege", server=in_service)
    assert in_service.ops == []


def test_needs_a_running_version(server, server_root, capsys):
    start_in(server, server_root, "single")
    before = env_bytes(server_root)
    assert run("db-mode", "runtime", server=server) == fildeau.REFUSED
    assert result_line(capsys) == "RESULT db-mode failed step=db-mode durations=-"
    assert set(server.ops) <= {"ps"}
    assert env_bytes(server_root) == before


def test_runtime_needs_the_owner_password(in_service, server_root, capsys):
    """Réglages visés incohérents : refus avant toute action (check_db_mode)."""
    before = env_bytes(server_root)
    assert run("db-mode", "runtime", server=in_service) == fildeau.REFUSED
    assert result_line(capsys) == "RESULT db-mode failed step=db-mode durations=-"
    assert set(in_service.ops) <= {"ps"}
    assert env_bytes(server_root) == before


@pytest.mark.parametrize("lock", ["lock", "host-lock"])
def test_waits_for_nothing_when_a_lock_is_taken(in_service, server_root, lock, capsys):
    from tests.ops.test_preprod_instance import hold

    start_in(in_service, server_root, "single")
    before = env_bytes(server_root)
    with hold(server_root / "state" / lock):
        assert run("db-mode", "runtime", server=in_service) == fildeau.LOCKED
    assert result_line(capsys).startswith("RESULT db-mode failed")
    assert set(in_service.ops) <= {"ps"}
    assert env_bytes(server_root) == before


def test_failed_backup_changes_nothing(instance, capsys):
    server, root, _ = instance
    start_in(server, root, "runtime")
    before = env_bytes(root)
    server.fail["dump"] = 1
    assert db_mode(instance, "protected") == fildeau.BACKUP_FAILED
    assert result_line(capsys).startswith("RESULT db-mode failed step=backup durations=")
    assert server.roles_scripts == []
    assert env_bytes(root) == before
    assert not server.journal_protected


def test_failed_roles_change_nothing(instance, capsys):
    """Le SQL d'un temps tient en une transaction : en échec, rien n'est posé."""
    server, root, _ = instance
    start_in(server, root, "single")
    before = env_bytes(root)
    server.fail["roles"] = 3
    assert db_mode(instance, "runtime") == fildeau.MIGRATION_FAILED
    assert result_line(capsys).startswith("RESULT db-mode failed step=roles durations=")
    assert env_bytes(root) == before
    assert "up-next" not in server.ops
    assert server.app_users["app"] == "fildeau_app"


def test_failed_controls_put_the_settings_and_the_app_back(instance, capsys):
    """single → runtime : la copie remplacée tourne encore en fildeau_app."""
    server, root, _ = instance
    start_in(server, root, "single")
    before = env_bytes(root)
    server.db_state_answer = "connexions fildeau_app 1\nconnexions fildeau_runtime 1\n"
    server.db_state_answer += "journal 00000\n"
    assert db_mode(instance, "runtime") == fildeau.CHECK_FAILED
    line = result_line(capsys)
    assert line.startswith("RESULT db-mode failed step=controls durations=")
    assert env_bytes(root) == before
    # Remplacement progressif, puis remplacement de retour avec l'ancien config/.env.
    assert server.ops.count("up-next") == 2
    assert server.app_users["app"] == "fildeau_app"
    assert server.running[NEXT] is None
    assert any("1 connexion(s) de fildeau_app" in message for message in server.logs)
    assert any("mode single remis" in message for message in server.logs)


@pytest.mark.parametrize(("start", "target"), [("runtime", "protected"), ("protected", "runtime")])
def test_failed_controls_undo_the_sql(instance, start, target, capsys):
    server, root, _ = instance
    start_in(server, root, start)
    before = env_bytes(root)
    wrong = "journal 00000\n" if target == "protected" else "journal 42501\n"
    server.db_state_answer = wrong
    assert db_mode(instance, target) == fildeau.CHECK_FAILED
    assert result_line(capsys).startswith("RESULT db-mode failed step=controls durations=")
    assert env_bytes(root) == before
    assert server.roles_scripts == [fildeau.roles_sql(target), fildeau.roles_sql(start)]
    assert server.journal_protected == (start == "protected")
    password = fildeau.read_env(root / "config" / ".env")["FILDEAU_DB_RUNTIME_PASSWORD"]
    for index, op in enumerate(server.ops):
        if op == "roles":
            assert matches(server.envs[index][fildeau.RUNTIME_VERIFIER], password)
    assert "up-next" not in server.ops
    assert any(f"mode {start} remis" in message for message in server.logs)


def test_failed_switch_puts_the_settings_back(instance, capsys):
    """runtime → single : la nouvelle copie ne démarre pas ; l'application reste en runtime."""
    server, root, _ = instance
    start_in(server, root, "runtime")
    before = env_bytes(root)
    server.fail_calls["up-next"] = [3]
    assert db_mode(instance, "single") == fildeau.UNHEALTHY
    assert result_line(capsys).startswith("RESULT db-mode failed step=switch durations=")
    assert env_bytes(root) == before
    assert server.app_users["app"] == "fildeau_runtime"
    assert server.roles_scripts == []
    assert server.running[NEXT] is None


def test_unexpected_controls_output_is_never_echoed(instance, capsys):
    server, root, _ = instance
    start_in(server, root, "runtime")
    server.db_state_answer = "ERREUR inattendue contenu-de-page\n"
    assert db_mode(instance, "protected") == fildeau.CHECK_FAILED
    line, out = result_and_output(capsys)
    assert line.startswith("RESULT db-mode failed step=controls durations=")
    assert "contenu-de-page" not in out
    assert "contenu-de-page" not in "\n".join(server.logs)
    assert any("contrôles de la base impossibles" in message for message in server.logs)


def test_a_failed_undo_is_reported(instance, capsys):
    """Échec du retour lui-même : l'erreur d'origine reste, le runbook prend le relais."""
    server, root, _ = instance
    start_in(server, root, "runtime")
    before = env_bytes(root)
    server.db_state_answer = "journal 00000\n"
    server.fail_calls["roles"] = [0, 3]
    assert db_mode(instance, "protected") == fildeau.CHECK_FAILED
    assert result_line(capsys).startswith("RESULT db-mode failed step=controls durations=")
    assert env_bytes(root) == before
    assert any("ÉCHEC de la remise du mode runtime" in message for message in server.logs)


def test_controls_wait_for_the_old_connections_to_close(instance, capsys):
    """Connexions de la copie arrêtée encore ouvertes un instant : contrôles repris."""
    server, root, _ = instance
    start_in(server, root, "single")
    answers = iter(["connexions fildeau_app 1\nconnexions fildeau_runtime 1\njournal 00000\n"])
    original = server.do_db_state

    def lingering(args, **kwargs):
        answer = next(answers, None)
        if answer is None:
            server.db_state_answer = None
            return original(args, **kwargs)
        server.db_state_answer = answer
        return original(args, **kwargs)

    server.do_db_state = lingering
    assert db_mode(instance, "runtime") == 0
    assert server.ops.count("db-state") == 2
