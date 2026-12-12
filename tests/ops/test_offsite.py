"""Copie des sauvegardes hors du serveur (D-009, FR-013) : restic vers un stockage S3, simulé.

Adresses et clés fictives : domaine réservé aux tests (RFC 6761), aucune valeur réelle.
"""

import stat

import pytest

from tests.ops.fakes import MANIFEST, assert_in_order, result_line, run

ENDPOINT = "https://s3.exemple.test"
BUCKET = "sauvegardes-fictives"
REPOSITORY = f"s3:{ENDPOINT}/{BUCKET}/fildeau"
ACCESS_KEY = "acces-fictif-acces-fictif"
SECRET_KEY = "secret-fictif-secret-fictif"
MONITOR = "https://surveillance.exemple.test/ping/sauvegarde"


def set_offsite(root):
    (root / "config" / "offsite.env").write_text(
        f"OFFSITE_REPOSITORY={REPOSITORY}\nAWS_DEFAULT_REGION=fictive\n"
        f"AWS_ACCESS_KEY_ID={ACCESS_KEY}\nAWS_SECRET_ACCESS_KEY={SECRET_KEY}\n",
        encoding="utf-8",
    )


def set_monitor(root):
    (root / "config" / "monitor.env").write_text(
        f"MONITOR_BACKUP_URL={MONITOR}\n", encoding="utf-8"
    )


def setup(server, *args):
    return run(
        "offsite-setup", "--endpoint", ENDPOINT, "--region", "fictive", "--bucket", BUCKET,
        *args, server=server,
    )  # fmt: skip


def assert_secrets_never_in_arguments(server):
    for call in server.calls:
        assert ACCESS_KEY not in " ".join(call)
        assert SECRET_KEY not in " ".join(call)


# --- Copie chaque nuit, après la sauvegarde locale vérifiée -------------------------------


def test_without_offsite_storage_the_backup_stays_local(in_service, capsys):
    assert run("backup", server=in_service) == 0
    assert not any(op.startswith("offsite-") for op in in_service.ops)
    assert result_line(capsys).startswith("RESULT backup ok snap1 offsite=none durations=")
    assert any("D-009" in message for message in in_service.logs)


def test_backup_is_copied_offsite_after_the_local_snapshot_is_verified(
    in_service, server_root, capsys
):
    set_offsite(server_root)
    in_service.offsite_ready = True
    assert run("backup", server=in_service) == 0
    assert_in_order(
        in_service.ops,
        [
            "restic-backup", "restic-ls", "restic-dump", "check-dump", "restic-forget",
            "offsite-copy", "offsite-forget", "offsite-snapshots", "offsite-check",
        ],
    )  # fmt: skip
    copy = in_service.call_for("offsite-copy")
    assert copy[:3] == ["restic", "--repo", REPOSITORY]
    assert str(server_root / "backups" / "restic") in copy
    assert copy[copy.index("--from-password-file") + 1] == str(
        server_root / "config" / "restic-password"
    )
    assert copy[copy.index("--tag") + 1] == "fildeau"
    # Même rétention que le dépôt local (FR-012).
    assert in_service.call_for("offsite-forget")[-7:] == [
        "--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "12", "--prune",
    ]  # fmt: skip
    assert in_service.offsite[0]["original"] == "snap1"
    line = result_line(capsys)
    assert line.startswith("RESULT backup ok snap1 offsite=ok durations=backup=")
    assert ",offsite=" in line


def test_offsite_keys_go_through_the_environment_only(in_service, server_root):
    set_offsite(server_root)
    in_service.offsite_ready = True
    assert run("backup", server=in_service) == 0
    assert_secrets_never_in_arguments(in_service)
    env = in_service.envs[in_service.ops.index("offsite-copy")]
    assert env["AWS_ACCESS_KEY_ID"] == ACCESS_KEY
    assert env["AWS_SECRET_ACCESS_KEY"] == SECRET_KEY
    assert env["AWS_DEFAULT_REGION"] == "fictive"
    # Le dépôt local, lui, ne reçoit jamais les clés.
    local = in_service.envs[in_service.ops.index("restic-backup")]
    assert local is None or "AWS_SECRET_ACCESS_KEY" not in local


def test_failed_offsite_copy_fails_the_backup_and_alerts(in_service, server_root, capsys):
    """FR-054 : une copie hors du serveur en échec est une sauvegarde en échec."""
    set_offsite(server_root)
    set_monitor(server_root)
    in_service.offsite_ready = True
    in_service.fail["offsite-copy"] = 1
    assert run("backup", server=in_service) == 9
    assert "RESULT backup failed step=offsite" in capsys.readouterr().out
    assert in_service.notified == [MONITOR + "/fail"]
    # L'instantané local reste, vérifié, et le journal le dit.
    assert in_service.snapshots[0]["id"] == "snap1"
    assert any("snap1" in message and "vérifié" in message for message in in_service.logs)


def test_snapshot_missing_from_the_offsite_copy_fails(in_service, server_root):
    set_offsite(server_root)
    in_service.offsite_ready = True
    in_service.offsite_drops_copies = True
    assert run("backup", server=in_service) == 9
    assert "offsite-check" not in in_service.ops


def test_incomplete_offsite_settings_fail_without_guessing(in_service, server_root):
    (server_root / "config" / "offsite.env").write_text(
        f"OFFSITE_REPOSITORY={REPOSITORY}\n", encoding="utf-8"
    )
    assert run("backup", server=in_service) == 9
    assert not any(op.startswith("offsite-") for op in in_service.ops)


def test_monitor_success_waits_for_the_offsite_copy(in_service, server_root):
    set_offsite(server_root)
    set_monitor(server_root)
    in_service.offsite_ready = True
    assert run("backup", server=in_service) == 0
    assert in_service.notified == [MONITOR]


# --- Mise en place par JP : clés saisies au clavier, jamais en argument --------------------


def test_setup_creates_the_offsite_repository_and_copies(in_service, server_root, capsys):
    assert run("backup", server=in_service) == 0
    capsys.readouterr()
    in_service.answers = [ACCESS_KEY, SECRET_KEY]
    assert setup(in_service) == 0
    assert len(in_service.prompts) == 2
    assert_in_order(
        in_service.ops, ["offsite-cat", "offsite-init", "offsite-copy", "offsite-check"]
    )
    init = in_service.call_for("offsite-init")
    assert "--copy-chunker-params" in init
    assert str(server_root / "backups" / "restic") in init
    settings = server_root / "config" / "offsite.env"
    assert stat.S_IMODE(settings.stat().st_mode) == 0o600
    content = settings.read_text(encoding="utf-8")
    assert f"OFFSITE_REPOSITORY={REPOSITORY}\n" in content
    assert f"AWS_SECRET_ACCESS_KEY={SECRET_KEY}\n" in content
    assert_secrets_never_in_arguments(in_service)
    assert result_line(capsys).startswith("RESULT offsite-setup ok snapshots=1 ")


def test_setup_accepts_an_address_ending_with_a_slash(in_service, server_root):
    """Adresse copiée telle quelle depuis la console du stockage."""
    assert run("backup", server=in_service) == 0
    in_service.answers = [ACCESS_KEY, SECRET_KEY]
    assert run(
        "offsite-setup", "--endpoint", ENDPOINT + "/", "--region", "fictive", "--bucket", BUCKET,
        server=in_service,
    ) == 0  # fmt: skip
    content = (server_root / "config" / "offsite.env").read_text(encoding="utf-8")
    assert f"OFFSITE_REPOSITORY={REPOSITORY}\n" in content


@pytest.mark.parametrize("command", [["offsite-setup", "--endpoint", ENDPOINT, "--region",
                                      "fictive", "--bucket", BUCKET], ["monitor-setup"],
                                     ["backup"], ["compose", "ps"]])  # fmt: skip
def test_commands_refuse_to_run_as_root(in_service, server_root, capsys, command):
    """sudo sans -iu deploy : des fichiers de root que les services de deploy ne liraient pas."""
    in_service.root_user = True
    in_service.answers = [ACCESS_KEY, SECRET_KEY]
    assert run(*command, server=in_service) == 2
    assert in_service.prompts == []
    assert in_service.ops == []
    assert in_service.passthrough_calls == []
    assert not (server_root / "config" / "offsite.env").exists()
    assert result_line(capsys) == f"RESULT {command[0]} failed step=user durations="


def test_setup_reuses_an_existing_repository(in_service):
    assert run("backup", server=in_service) == 0
    in_service.offsite_ready = True
    in_service.answers = [ACCESS_KEY, SECRET_KEY]
    assert setup(in_service) == 0
    assert "offsite-init" not in in_service.ops


def test_refused_keys_write_nothing(in_service, server_root):
    """Clés refusées ou stockage injoignable : rien n'est enregistré, la sauvegarde reste locale."""
    assert run("backup", server=in_service) == 0
    in_service.fail["offsite-cat"] = 1
    in_service.answers = [ACCESS_KEY, SECRET_KEY]
    assert setup(in_service) == 9
    assert not (server_root / "config" / "offsite.env").exists()
    assert "offsite-init" not in in_service.ops


@pytest.mark.parametrize(
    "arguments",
    [
        ["--endpoint", "http://s3.exemple.test", "--region", "fictive", "--bucket", BUCKET],
        ["--endpoint", "https://s3.exemple.test/chemin", "--region", "fictive", "--bucket", BUCKET],
        ["--endpoint", ENDPOINT, "--region", "Fictive Région", "--bucket", BUCKET],
        ["--endpoint", ENDPOINT, "--region", "fictive", "--bucket", "Majuscules_Interdites"],
        ["--endpoint", ENDPOINT, "--region", "fictive", "--bucket", "a"],
    ],
)
def test_setup_refuses_bad_addresses(in_service, server_root, arguments):
    in_service.answers = [ACCESS_KEY, SECRET_KEY]
    assert run("offsite-setup", *arguments, server=in_service) == 2
    assert not (server_root / "config" / "offsite.env").exists()
    assert in_service.prompts == []


@pytest.mark.parametrize("answers", [["", SECRET_KEY], [ACCESS_KEY, "avec espace dedans 0123"]])
def test_setup_refuses_bad_keys(in_service, server_root, answers):
    in_service.answers = answers
    assert setup(in_service) == 2
    assert not (server_root / "config" / "offsite.env").exists()
    assert not any(op.startswith("offsite-") for op in in_service.ops)


def test_setup_needs_a_local_snapshot(in_service, server_root):
    in_service.answers = [ACCESS_KEY, SECRET_KEY]
    assert setup(in_service) == 6
    assert "offsite-copy" not in in_service.ops


# --- Test de restauration depuis le stockage hors du serveur --------------------------------


def test_restore_test_uses_the_offsite_copy_when_configured(in_service, server_root, capsys):
    set_offsite(server_root)
    in_service.offsite_ready = True
    assert run("backup", server=in_service) == 0
    capsys.readouterr()
    assert run("restore-test", server=in_service) == 0
    assert in_service.call_for("offsite-restore")[6] == "copie-snap1"
    assert "restic-restore" not in in_service.ops
    assert result_line(capsys).startswith(
        "RESULT restore-test ok copie-snap1 source=offsite tables=2 files=1 "
    )
    assert_secrets_never_in_arguments(in_service)


def test_restore_test_can_still_check_the_local_repository(in_service, server_root, capsys):
    set_offsite(server_root)
    in_service.offsite_ready = True
    assert run("backup", server=in_service) == 0
    capsys.readouterr()
    assert run("restore-test", "--source", "local", server=in_service) == 0
    assert "offsite-restore" not in in_service.ops
    assert " source=local " in result_line(capsys)


def test_local_restore_test_ignores_broken_offsite_settings(in_service, server_root, capsys):
    """Copie mal configurée : le dépôt local reste vérifiable."""
    assert run("backup", server=in_service) == 0
    (server_root / "config" / "offsite.env").write_text(
        f"OFFSITE_REPOSITORY={REPOSITORY}\n", encoding="utf-8"
    )
    capsys.readouterr()
    assert run("restore-test", "--source", "local", server=in_service) == 0
    assert " source=local " in result_line(capsys)


def test_offsite_restore_test_needs_the_offsite_settings(in_service):
    assert run("backup", server=in_service) == 0
    assert run("restore-test", "--source", "offsite", server=in_service) == 2
    assert "restic-restore" not in in_service.ops


def test_offsite_restore_compares_with_the_manifest(in_service, server_root):
    set_offsite(server_root)
    in_service.offsite_ready = True
    assert run("backup", server=in_service) == 0
    in_service.restored_manifest = {**MANIFEST, "tables": {"accounts_user": 1}}
    assert run("restore-test", server=in_service) == 6
    assert list((server_root / "restore-test").iterdir()) == []
