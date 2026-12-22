"""Choix de l'instance de la commande fildeau (spec 013, contracts/ops-preprod.md, T006).

Production : sans option, /srv/fildeau, marque PROTECTED_DATA, projet fildeau, comme
aujourd'hui. Préproduction : option --preprod, /srv/fildeau-preprod, marque FICTITIOUS_DATA,
projet fildeau-preprod. Les fichiers d'exploitation (compose.yaml) restent une seule copie,
dans la production, pour les deux instances (revue R1).
"""

import argparse
import fcntl
import io
import urllib.request

import pytest

from tests.ops.fakes import (
    DIGEST_A,
    DIGEST_B,
    DIGEST_C,
    NEXT,
    PREPROD_PROJECT,
    WORKING_HOURS,
    fildeau,
    is_locked,
    result_line,
    run,
    state,
    write_env,
)


def preprod_run(*argv: str, server) -> int:
    return run("--preprod", *argv, server=server)


def files(root) -> dict[str, bytes]:
    return {
        str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()
    }


def subcommands(parser: argparse.ArgumentParser) -> set[str]:
    (action,) = [
        action for action in parser._actions if isinstance(action, argparse._SubParsersAction)
    ]
    return set(action.choices)


# --- Instance reconnue : projet, racine et protection suivent la marque ----------------------


def test_preprod_targets_its_own_project_root_and_files(
    preprod_in_service, preprod_root, server_root, capsys
):
    assert preprod_run("backup", server=preprod_in_service) == 0
    assert result_line(capsys).startswith("RESULT backup ok snap1 offsite=none")
    server = preprod_in_service
    assert server.compose_projects() == {PREPROD_PROJECT}
    assert server.docker_projects() == {PREPROD_PROJECT}
    assert server.compose_values("FILDEAU_ROOT") == {str(preprod_root)}
    assert server.compose_values("FILDEAU_DATA_PROTECTED") == {"0"}
    for call, _ in server.compose_calls():
        # Fichiers d'exploitation de la production (une seule copie), réglages de l'instance.
        assert call[call.index("--file") + 1] == str(server_root / "deploy" / "compose.yaml")
        assert call[call.index("--env-file") + 1] == str(preprod_root / "config" / ".env")
    # Dépôt restic et dossier de travail de la préproduction.
    for call in server.calls_for("restic-backup"):
        assert call[2] == str(preprod_root / "backups" / "restic")


def test_production_targets_its_project_as_today(in_service, server_root, capsys):
    assert run("backup", server=in_service) == 0
    assert result_line(capsys).startswith("RESULT backup ok snap1 offsite=none")
    assert in_service.compose_projects() == {"fildeau"}
    assert in_service.compose_values("FILDEAU_ROOT") == {str(server_root)}
    assert in_service.compose_values("FILDEAU_DATA_PROTECTED") == {"1"}


def test_imposed_values_are_never_read_from_the_settings(
    preprod_in_service, preprod_root, server_root, capsys
):
    """FILDEAU_ROOT et FILDEAU_DATA_PROTECTED viennent de la marque, jamais de config/.env."""
    write_env(preprod_root, FILDEAU_ROOT=str(server_root), FILDEAU_DATA_PROTECTED="1")
    assert preprod_run("backup", server=preprod_in_service) == 0
    assert preprod_in_service.compose_values("FILDEAU_ROOT") == {str(preprod_root)}
    assert preprod_in_service.compose_values("FILDEAU_DATA_PROTECTED") == {"0"}


def test_temporary_volume_follows_the_instance(preprod_in_service, capsys):
    """Seul volume admis : /tmp de l'application de l'instance (D-067)."""
    server = preprod_in_service
    server.containers = ["app1"]
    tmp = "/tmp"  # noqa: S108 — montage dans le conteneur
    server.mounts = [[{"Type": "volume", "Name": "fildeau-preprod_tmp", "Destination": tmp}]]
    assert preprod_run("backup", server=server) == 0
    capsys.readouterr()
    server.mounts = [[{"Type": "volume", "Name": "fildeau_tmp", "Destination": tmp}]]
    assert preprod_run("backup", server=server) == 2


def test_compose_passthrough_targets_the_preprod(preprod_in_service, preprod_root, server_root):
    assert preprod_run("compose", "ps", server=preprod_in_service) == 0
    ((command, image),) = preprod_in_service.passthrough_calls
    assert command == [
        "docker", "compose", "--project-name", PREPROD_PROJECT,
        "--file", str(server_root / "deploy" / "compose.yaml"),
        "--env-file", str(preprod_root / "config" / ".env"), "ps",
    ]  # fmt: skip
    assert image == fildeau.image_ref(DIGEST_A)
    (env,) = preprod_in_service.passthrough_envs
    assert (env["FILDEAU_ROOT"], env["FILDEAU_DATA_PROTECTED"]) == (str(preprod_root), "0")


def test_production_passthrough_imposes_its_values(in_service, server_root):
    assert run("compose", "ps", server=in_service) == 0
    (env,) = in_service.passthrough_envs
    assert (env["FILDEAU_ROOT"], env["FILDEAU_DATA_PROTECTED"]) == (str(server_root), "1")


# --- Marques et réglages : refus avant toute action (D-242, R11) ------------------------------

COMMANDS = [
    ("deploy", DIGEST_B), ("rollback",), ("backup",), ("compose", "ps"), ("db-mode", "runtime"),
]  # fmt: skip
PREPROD_ONLY_COMMANDS = [("check",), ("reset",)]


@pytest.mark.parametrize("argv", COMMANDS + PREPROD_ONLY_COMMANDS)
@pytest.mark.parametrize(
    "markers", [set(), {"PROTECTED_DATA"}, {"PROTECTED_DATA", "FICTITIOUS_DATA"}]
)
def test_preprod_requires_its_marker_alone(preprod_in_service, preprod_root, argv, markers, capsys):
    (preprod_root / "FICTITIOUS_DATA").unlink()
    for marker in markers:
        (preprod_root / marker).write_text("?\n", encoding="utf-8")
    before = files(preprod_root)
    assert preprod_run(*argv, server=preprod_in_service) == 2
    assert result_line(capsys) == f"RESULT {argv[0]} failed step=environment durations="
    assert preprod_in_service.ops == []
    assert preprod_in_service.passthrough_calls == []
    assert files(preprod_root) == before


@pytest.mark.parametrize("argv", COMMANDS)
@pytest.mark.parametrize("markers", [{"FICTITIOUS_DATA"}, {"PROTECTED_DATA", "FICTITIOUS_DATA"}])
def test_production_requires_its_marker_alone(in_service, server_root, argv, markers, capsys):
    (server_root / "PROTECTED_DATA").unlink()
    for marker in markers:
        (server_root / marker).write_text("?\n", encoding="utf-8")
    assert run(*argv, server=in_service) == 2
    assert result_line(capsys) == f"RESULT {argv[0]} failed step=environment durations="
    assert in_service.ops == []
    assert in_service.passthrough_calls == []
    assert state(server_root, "current") == DIGEST_A


@pytest.mark.parametrize("project", [None, "fildeau", "autre"])
def test_preprod_settings_name_their_project(preprod_in_service, preprod_root, project, capsys):
    """R11 : un docker compose lancé à la main avec ce config/.env vise la préproduction."""
    write_env(preprod_root, COMPOSE_PROJECT_NAME=project)
    assert preprod_run("backup", server=preprod_in_service) == 2
    assert result_line(capsys) == "RESULT backup failed step=environment durations="
    assert preprod_in_service.ops == []


@pytest.mark.parametrize(
    "changes", [{"COMPOSE_PROJECT_NAME": "fildeau"}, {"FILDEAU_DATA_PROTECTED": "1"}]
)
def test_production_settings_stay_as_today(in_service, server_root, changes, capsys):
    """Ni projet nommé ni protection dans le config/.env de la production : imposés ailleurs."""
    write_env(server_root, **changes)
    assert run("backup", server=in_service) == 2
    assert result_line(capsys) == "RESULT backup failed step=environment durations="
    assert in_service.ops == []


# --- Commandes : liste fermée ---------------------------------------------------------------

PRODUCTION_COMMANDS = {
    "offsite-setup": [
        "--endpoint", "https://s3.exemple.test", "--region", "r1", "--bucket", "sauvegardes",
    ],
    "monitor-setup": [],
    "watch": ["--once"],
    "intake-setup": ["--address", "bons@exemple.test", "--server", "imap.exemple.test"],
    "intake-fetch": [],
    "intake-off": [],
    "push-setup": [],
    "notifications-tick": [],
    "recurring-requests": [],
    "purge": [],
    "bexio-sync": [],
    "restore-test": [],
}  # fmt: skip


def test_every_command_is_classified():
    """Une commande ajoutée par un autre lot doit être classée : admise en préproduction ou
    propre à la production ; sinon ce test échoue (liste fermée, analyse du 19.12.2026)."""
    commands = subcommands(fildeau.build_parser())
    assert commands == fildeau.PREPROD_COMMANDS | fildeau.PRODUCTION_ONLY
    assert not fildeau.PREPROD_COMMANDS & fildeau.PRODUCTION_ONLY
    assert set(PRODUCTION_COMMANDS) == fildeau.PRODUCTION_ONLY


@pytest.mark.parametrize("command", sorted(PRODUCTION_COMMANDS))
def test_production_commands_are_refused_in_preprod(
    preprod_in_service, preprod_root, command, capsys
):
    before = files(preprod_root)
    assert preprod_run(command, *PRODUCTION_COMMANDS[command], server=preprod_in_service) == 2
    assert result_line(capsys).startswith(f"RESULT {command} failed")
    server = preprod_in_service
    assert (server.ops, server.prompts, server.notified, server.probes) == ([], [], [], [])
    assert files(preprod_root) == before


def test_an_unclassified_command_is_refused_in_preprod(preprod_in_service, monkeypatch, capsys):
    """Liste fermée : ce qui n'est pas admis en préproduction y est refusé."""
    monkeypatch.setattr(fildeau, "PREPROD_COMMANDS", fildeau.PREPROD_COMMANDS - {"backup"})
    assert preprod_run("backup", server=preprod_in_service) == 2
    assert preprod_in_service.ops == []


def test_option_comes_before_the_command(preprod_in_service):
    """fildeau [--preprod] <commande> : l'option ne se glisse pas après la commande."""
    with pytest.raises(SystemExit):
        run("backup", "--preprod", server=preprod_in_service)
    assert preprod_in_service.ops == []


def test_production_is_unchanged_when_the_preprod_exists(
    in_service, preprod_in_service, server_root, capsys
):
    """Une opération de la préproduction ne touche ni l'état ni l'aiguillage de la production."""
    before = files(server_root)
    assert preprod_run("backup", server=preprod_in_service) == 0
    assert in_service.ops == []
    assert files(server_root) == before
    assert state(server_root, "current") == DIGEST_A


# --- Verrou de l'hôte (revue R4, FR-007) ------------------------------------------------------


def hold(path):
    """Verrou pris « par l'autre instance » : un autre descripteur du même fichier."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a", encoding="utf-8")  # noqa: SIM115 — fermé par le test
    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return handle


def test_host_locked_commands():
    expected = {"deploy", "rollback", "reset", "db-mode", "check", "restore-test"}
    assert expected == fildeau.HOST_LOCKED


@pytest.mark.parametrize("argv", [("deploy", DIGEST_B), ("rollback",)])
def test_preprod_waits_for_nothing_when_the_host_lock_is_taken(
    preprod_in_service, server_root, argv, capsys
):
    with hold(server_root / "state" / "host-lock"):
        assert preprod_run(*argv, server=preprod_in_service) == 3
    assert result_line(capsys).startswith(f"RESULT {argv[0]} failed")
    assert preprod_in_service.ops == []


@pytest.mark.parametrize("argv", [("deploy", DIGEST_B), ("rollback",)])
def test_production_waits_for_nothing_when_the_host_lock_is_taken(in_service, server_root, argv):
    """Code 3 tout de suite, rien n'est fait (la restauration d'essai de la nuit, elle, attend :
    test_restore_test_waits_for_the_host_lock_then_alerts)."""
    with hold(server_root / "state" / "host-lock"):
        assert run(*argv, server=in_service) == 3
    assert in_service.ops == []
    assert in_service.sleeps == []
    assert in_service.notified == []
    assert state(server_root, "current") == DIGEST_A


def test_both_locks_are_held_during_a_preprod_deploy(preprod_in_service, preprod_root, server_root):
    server = preprod_in_service
    server.watched_locks = [server_root / "state" / "host-lock", preprod_root / "state" / "lock"]
    assert preprod_run("deploy", DIGEST_B, server=server) == 0
    # Hôte : dès le début ; instance : dès la première lecture de l'image (après les contrôles).
    assert all(host for host, _ in server.locks_held)
    first = server.ops.index("image-inspect")
    assert all(instance for _, instance in server.locks_held[first:])
    # Libérés après la réussite.
    assert not is_locked(server_root / "state" / "host-lock")


def test_production_deploy_holds_the_host_lock(in_service, server_root):
    in_service.watched_locks = [server_root / "state" / "host-lock"]
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert set(in_service.locks_held) == {(True,)}


@pytest.mark.parametrize(
    "failure",
    [
        ("fail", "pull", 1),
        ("raise_on", "migrate", fildeau.Interrupted(fildeau.INTERRUPTED, "interrompu")),
    ],
)
def test_host_lock_is_released_after_a_failure(preprod_in_service, server_root, failure):
    kind, operation, value = failure
    getattr(preprod_in_service, kind)[operation] = value
    assert preprod_run("deploy", DIGEST_B, server=preprod_in_service) != 0
    assert not is_locked(server_root / "state" / "host-lock")


@pytest.mark.parametrize("argv", [("backup",), ("compose", "ps")])
def test_other_commands_do_not_take_the_host_lock(
    in_service, preprod_in_service, server_root, argv
):
    with hold(server_root / "state" / "host-lock"):
        assert run(*argv, server=in_service) == 0
        assert preprod_run(*argv, server=preprod_in_service) == 0


def test_instance_locks_are_separate(in_service, preprod_in_service, preprod_root):
    """Le verrou de la préproduction ne retient pas la production (sauvegarde de nuit)."""
    with hold(preprod_root / "state" / "lock"):
        assert preprod_run("backup", server=preprod_in_service) == 3
        assert run("backup", server=in_service) == 0


# --- Hôte du contrôle de santé (revue R2) ------------------------------------------------------


def health_host(monkeypatch, allowed: str | None) -> str:
    """Hôte envoyé par HEALTH_SCRIPT, lancé comme dans le conteneur, urlopen remplacé."""
    seen = []

    def urlopen(request, timeout):
        seen.append(request.get_header("Host"))
        return io.BytesIO(b'{"status": "ok"}')

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    if allowed is None:
        monkeypatch.delenv("DJANGO_ALLOWED_HOSTS", raising=False)
    else:
        monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", allowed)
    exec(compile(fildeau.HEALTH_SCRIPT, "healthz", "exec"), {"__name__": "__main__"})  # noqa: S102
    (host,) = seen
    return host


@pytest.mark.parametrize(
    ("allowed", "host"),
    [
        ("localhost", "localhost"),
        ("fildeau.exemple.test", "fildeau.exemple.test"),
        ("a.exemple.test, b.exemple.test", "a.exemple.test"),
        ("a.exemple.test,b.exemple.test", "a.exemple.test"),
        (".exemple.test", "exemple.test"),
        ("*", "localhost"),
        (None, "localhost"),
    ],
)
def test_health_check_uses_the_first_host_the_app_admits(monkeypatch, allowed, host, capsys):
    """Préproduction : localhost, jamais le site :80 de Caddy, que Django refuse."""
    assert health_host(monkeypatch, allowed) == host


def test_health_check_no_longer_reads_the_domain(preprod_in_service, capsys):
    assert preprod_run("deploy", DIGEST_B, server=preprod_in_service) == 0
    for operation in ("health", "health-next"):
        for call in preprod_in_service.calls_for(operation):
            assert call[-1] == fildeau.HEALTH_SCRIPT
            assert ":80" not in call


# --- Déploiement et retour arrière de la préproduction (T013, contrat §deploy) ---------------

INCOMPATIBLE = {
    "pending": ["interventions.0042_remove_note"],
    "incompatible": ["interventions.0042_remove_note : supprime interventions.note"],
}


def steps_of(line: str) -> list[str]:
    return [item.split("=")[0] for item in line.split("durations=")[1].split(",")]


def test_preprod_deploy_follows_its_steps(preprod_in_service, preprod_root, capsys):
    assert preprod_run("deploy", DIGEST_B, server=preprod_in_service) == 0
    line = result_line(capsys)
    assert line.startswith(f"RESULT deploy ok {DIGEST_B} backup=snap")
    assert steps_of(line) == [
        "pull",
        "services",
        "fictitious",
        "backup",
        "rehearsal",
        "migrate",
        "roles",
        "switch",
    ]
    assert state(preprod_root, "current") == DIGEST_B
    assert state(preprod_root, "previous") == DIGEST_A
    assert preprod_in_service.running["app"] == fildeau.image_ref(DIGEST_B)


def test_preprod_maintenance_at_any_time(preprod_in_service, in_service, capsys):
    """Préproduction : données fictives, personne au travail ; la production attend le soir."""
    preprod_in_service.local_now = WORKING_HOURS
    assert preprod_run("deploy", DIGEST_B, "--maintenance", server=preprod_in_service) == 0
    assert "up-app" in preprod_in_service.ops
    capsys.readouterr()
    in_service.local_now = WORKING_HOURS
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == fildeau.REFUSED
    assert "pull" not in in_service.ops


def test_preprod_backup_never_leaves_the_server(preprod_in_service, preprod_root, capsys):
    """Aucune copie hors du serveur, même avec un fichier offsite.env déposé par erreur."""
    values = dict.fromkeys(fildeau.OFFSITE_KEYS, "fictif")
    values["OFFSITE_REPOSITORY"] = "s3:stockage.exemple.test/fildeau-preprod"
    (preprod_root / "config" / "offsite.env").write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8"
    )
    assert preprod_run("backup", server=preprod_in_service) == 0
    line = result_line(capsys)
    assert line.startswith("RESULT backup ok snap")
    assert " offsite=none" in line
    assert not any(op.startswith("offsite-") for op in preprod_in_service.ops)
    assert any("aucune copie hors du serveur" in log for log in preprod_in_service.logs)


def test_preprod_refuses_an_incompatible_migration(preprod_in_service, preprod_root, capsys):
    preprod_in_service.pending_report = INCOMPATIBLE
    assert preprod_run("deploy", DIGEST_B, server=preprod_in_service) == fildeau.INCOMPATIBLE
    assert result_line(capsys).startswith("RESULT deploy failed step=rehearsal")
    assert "migrate" not in preprod_in_service.ops
    assert state(preprod_root, "current") == DIGEST_A


def test_preprod_failed_switch_keeps_the_running_version(preprod_in_service, preprod_root, capsys):
    preprod_in_service.unhealthy_digests = {DIGEST_B}
    assert preprod_run("deploy", DIGEST_B, server=preprod_in_service) == fildeau.UNHEALTHY
    assert result_line(capsys).startswith("RESULT deploy failed step=switch")
    assert preprod_in_service.running == {"app": fildeau.image_ref(DIGEST_A), NEXT: None}
    assert state(preprod_root, "current") == DIGEST_A


def test_preprod_rollback(preprod_in_service, preprod_root, capsys):
    (preprod_root / "state" / "previous").write_text(DIGEST_C + "\n", encoding="utf-8")
    preprod_in_service.local_images.add(DIGEST_C)
    assert preprod_run("rollback", server=preprod_in_service) == 0
    line = result_line(capsys)
    assert line.startswith(f"RESULT rollback ok {DIGEST_C} backup=snap")
    assert steps_of(line) == ["pull", "services", "backup", "switch"]
    assert state(preprod_root, "current") == DIGEST_C
    assert preprod_in_service.running["app"] == fildeau.image_ref(DIGEST_C)


# --- Retour arrière exercé en préproduction (US3, T034) ---------------------------------------


def rollback_ready(server, root):
    (root / "state" / "previous").write_text(DIGEST_C + "\n", encoding="utf-8")
    server.local_images.add(DIGEST_C)


def test_preprod_rollback_leaves_the_production_alone(
    in_service, preprod_in_service, preprod_root, server_root, capsys
):
    """Sauvegarde vérifiée de la préproduction d'abord ; état, aiguillage et sauvegardes de la
    production intacts (seul le verrou commun de l'hôte est pris, puis rendu)."""
    rollback_ready(preprod_in_service, preprod_root)
    (server_root / "state").mkdir(exist_ok=True)
    (server_root / "state" / "host-lock").touch()
    before = files(server_root)
    assert preprod_run("rollback", server=preprod_in_service) == 0
    line = result_line(capsys)
    assert line.startswith(f"RESULT rollback ok {DIGEST_C} backup=snap")
    assert steps_of(line).index("backup") < steps_of(line).index("switch")
    assert in_service.ops == []
    assert files(server_root) == before
    assert not is_locked(server_root / "state" / "host-lock")


def test_preprod_rollback_after_an_incompatible_migration_is_refused(
    preprod_in_service, preprod_root, capsys
):
    """Comme en production : la version remplacée par une migration incompatible ne revient pas
    par un retour arrière (D-071)."""
    rollback_ready(preprod_in_service, preprod_root)
    (preprod_root / "state" / "rollback-blocked").write_text(DIGEST_C + "\n", encoding="utf-8")
    assert preprod_run("rollback", server=preprod_in_service) == fildeau.REFUSED
    assert result_line(capsys).startswith("RESULT rollback failed")
    assert "up-app" not in preprod_in_service.ops
    assert state(preprod_root, "current") == DIGEST_A


def test_preprod_rollback_without_previous_version_is_refused(preprod_in_service, preprod_root):
    assert not (preprod_root / "state" / "previous").exists()
    assert preprod_run("rollback", server=preprod_in_service) == fildeau.REFUSED
    assert state(preprod_root, "current") == DIGEST_A


# --- Comptes fictifs avant la sauvegarde (T029, R8, FR-016) ---------------------------------


def test_preprod_deploy_checks_accounts_in_the_running_version(preprod_in_service):
    assert preprod_run("deploy", DIGEST_B, server=preprod_in_service) == 0
    ops = preprod_in_service.ops
    assert ops.index("fictitious") < ops.index("dump")
    call = preprod_in_service.call_for("fictitious")
    assert call[8:] == [
        "run", "--rm", "--no-deps", "-T", "app", "python", "manage.py", "fictitious_check",
    ]  # fmt: skip
    index = ops.index("fictitious")
    assert preprod_in_service.images[index] == fildeau.image_ref(DIGEST_A)
    assert any("comptes fictifs seulement (12)" in log for log in preprod_in_service.logs)


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ((2, "comptes=12 non_fictifs=1\n"), "1 compte(s) non fictif(s) sur 12"),
        ((1, ""), "contrôle impossible (code 1)"),
        ((0, "bureau.demo jean\n"), "contrôle impossible (code 0)"),
        ((2, "comptes=12 non_fictifs=0\n"), "contrôle impossible (code 2)"),
        ((0, "comptes=12 non_fictifs=3\n"), "contrôle impossible (code 0)"),
    ],
)
def test_non_fictitious_account_stops_the_preprod_deploy(
    preprod_in_service, preprod_root, answer, message, capsys
):
    preprod_in_service.fictitious_answer = answer
    assert preprod_run("deploy", DIGEST_B, server=preprod_in_service) == fildeau.REFUSED
    out = capsys.readouterr().out
    assert "RESULT deploy failed step=fictitious durations=" in out
    assert any(message in log for log in preprod_in_service.logs)
    assert not any("jean" in text for text in [out, *preprod_in_service.logs])
    ops = preprod_in_service.ops
    assert ops[-1] == "fictitious"
    assert not {"dump", "restic-backup", "migrate", "up-next"} & set(ops)
    assert state(preprod_root, "current") == DIGEST_A
    assert preprod_in_service.running["app"] == fildeau.image_ref(DIGEST_A)


def test_first_preprod_deploy_has_no_running_version_to_check(preprod):
    assert preprod_run("deploy", DIGEST_B, server=preprod) == 0
    assert "fictitious" not in preprod.ops


def test_preprod_rollback_does_not_check_accounts(preprod_in_service, preprod_root):
    (preprod_root / "state" / "previous").write_text(DIGEST_C + "\n", encoding="utf-8")
    preprod_in_service.local_images.add(DIGEST_C)
    assert preprod_run("rollback", server=preprod_in_service) == 0
    assert "fictitious" not in preprod_in_service.ops


# --- Revue de sécurité du lot T4 : montages, ports, verrou de l'hôte --------------------------


def binds(root, *names):
    """Montages de l'hôte d'un conteneur, comme docker inspect les donne (Source absolue)."""
    return [
        {"Type": "bind", "Source": str(root / name), "Destination": f"/{name.replace('/', '-')}"}
        for name in names
    ]


INSTANCE_COMMANDS = [
    ("deploy", DIGEST_B),
    ("check",),
    ("reset",),
    ("backup",),
    ("db-mode", "single"),
]


@pytest.mark.parametrize("argv", INSTANCE_COMMANDS)
def test_preprod_container_on_production_data_is_refused(
    preprod_in_service, preprod_root, server_root, argv, capsys
):
    """Un db du projet fildeau-preprod monté sur /srv/fildeau/data/postgres (Compose lancé à
    la main avec les réglages de la production) : ni démarré, ni sa base vidée par reset."""
    server = preprod_in_service
    server.containers = ["db1"]
    server.mounts = [binds(server_root, "data/postgres", "deploy/db-init")]
    assert preprod_run(*argv, server=server) == fildeau.REFUSED
    assert server.ops == ["ps", "inspect"]
    assert any("hors de" in log for log in server.logs)
    assert state(preprod_root, "current") == DIGEST_A


def test_production_container_on_preprod_data_is_refused(in_service, server_root, preprod_root):
    """Même contrôle dans l'autre sens ; /srv/fildeau-preprod n'est pas sous /srv/fildeau
    (comparaison dossier par dossier, pas par préfixe de texte)."""
    in_service.containers = ["db1"]
    in_service.mounts = [binds(preprod_root, "data/postgres")]
    assert str(preprod_root).startswith(str(server_root))
    assert run("deploy", DIGEST_B, server=in_service) == fildeau.REFUSED
    assert in_service.ops == ["ps", "inspect"]
    assert state(server_root, "current") == DIGEST_A


@pytest.mark.parametrize(
    "mount",
    [
        {"Type": "bind", "Destination": "/var/lib/postgresql"},  # source absente
        {"Type": "bind", "Source": "data/postgres", "Destination": "/var/lib/postgresql"},
        {"Type": "bind", "Source": "/srv/fildeau/../etc", "Destination": "/data"},
    ],
)
def test_unreadable_or_outside_host_mounts_are_refused(in_service, server_root, mount):
    in_service.containers = ["db1"]
    in_service.mounts = [[mount]]
    assert run("deploy", DIGEST_B, server=in_service) == fildeau.REFUSED
    assert state(server_root, "current") == DIGEST_A


def test_own_mounts_and_operation_files_are_accepted(preprod_in_service, preprod_root, server_root):
    """Préproduction : ses données, et caddy/ et db-init/ des fichiers d'exploitation, lus dans
    la production (une seule copie de deploy/)."""
    preprod_in_service.containers = ["db1", "caddy1"]
    preprod_in_service.mounts = [
        binds(preprod_root, "data/postgres") + binds(server_root, "deploy/db-init"),
        binds(preprod_root, "state/switch", "data/caddy/data") + binds(server_root, "deploy/caddy"),
    ]
    assert preprod_run("deploy", DIGEST_B, server=preprod_in_service) == 0
    assert state(preprod_root, "current") == DIGEST_B


@pytest.mark.parametrize("value", [None, "8798", "0.0.0.0:8798", "127.0.0.1", "localhost:8798"])
@pytest.mark.parametrize("key", fildeau.PREPROD_PUBLISH_KEYS)
def test_preprod_ports_stay_on_the_local_interface(
    preprod_in_service, preprod_root, key, value, capsys
):
    """D-241, TM-043 : sans 127.0.0.1:<port>, Caddy publierait sur toutes les interfaces."""
    write_env(preprod_root, **{key: value})
    assert preprod_run("backup", server=preprod_in_service) == fildeau.REFUSED
    assert result_line(capsys) == "RESULT backup failed step=environment durations="
    assert preprod_in_service.ops == []


def test_production_ports_are_not_required(in_service, server_root):
    """Production : ports 80 et 443 par défaut, comme aujourd'hui (aucune ligne à ajouter)."""
    assert "FILDEAU_HTTP_PUBLISH" not in fildeau.read_env(server_root / "config" / ".env")
    assert run("backup", server=in_service) == 0


MONITOR = "https://surveillance.exemple.test/ping/fildeau"


def test_restore_test_waits_for_the_host_lock_then_alerts(in_service, server_root, capsys):
    """Minuterie du dimanche : attend la fin d'une opération de la préproduction, au plus
    30 minutes ; encore pris, code 3 et alerte (sinon rien avant la semaine suivante)."""
    write_env(server_root, MONITOR_BACKUP_URL=MONITOR)
    with hold(server_root / "state" / "host-lock"):
        assert run("restore-test", server=in_service) == fildeau.LOCKED
    assert result_line(capsys) == "RESULT restore-test failed step=restore-test durations=-"
    assert sum(seconds for _, seconds in in_service.sleeps) == 1800
    assert in_service.ops == []
    assert in_service.notified == [MONITOR + "/fail"]


def test_restore_test_goes_on_once_the_host_lock_is_free(in_service, server_root):
    assert run("backup", server=in_service) == 0
    holder = hold(server_root / "state" / "host-lock")
    sleep = in_service.sleep

    def sleep_then_release(seconds):
        sleep(seconds)
        holder.close()

    in_service.sleep = sleep_then_release
    before = len(in_service.ops)
    assert run("restore-test", server=in_service) == 0
    assert in_service.sleeps.count((before, 30)) == 1  # une attente, puis le verrou est pris
    assert "restic-restore" in in_service.ops[before:]


def test_host_lock_names_its_holder(in_service, server_root, preprod_in_service, capsys):
    """Le détenteur (instance, commande, heure) est noté dans le fichier du verrou, puis
    repris dans le motif du refus : au journal seulement, jamais dans la ligne RESULT."""
    lock = server_root / "state" / "host-lock"
    seen = []
    original = preprod_in_service.run

    def run_and_read(args, **kwargs):
        seen.append(lock.read_text(encoding="utf-8"))
        return original(args, **kwargs)

    preprod_in_service.run = run_and_read
    assert preprod_run("check", server=preprod_in_service) == 0
    assert seen and all(fildeau.HOLDER.fullmatch(text.strip()) for text in seen)
    assert seen[0].startswith("préproduction check depuis ")
    assert lock.read_text(encoding="utf-8") == ""  # rendu : fichier vide
    capsys.readouterr()
    with hold(lock) as handle:
        handle.truncate(0)
        handle.write("préproduction check depuis 19.12 03:29\n")
        handle.flush()
        assert run("rollback", server=in_service) == fildeau.LOCKED
    assert any("(préproduction check depuis 19.12 03:29)" in log for log in in_service.logs)
    assert "préproduction" not in result_line(capsys)


def test_unexpected_holder_text_is_not_repeated(in_service, server_root):
    with hold(server_root / "state" / "host-lock") as handle:
        handle.write("$(id) texte libre\n")
        handle.flush()
        assert run("deploy", DIGEST_B, server=in_service) == fildeau.LOCKED
    assert not any("texte libre" in log for log in in_service.logs)
    assert any("verrou de l'hôte pris" in log for log in in_service.logs)
