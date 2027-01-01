"""Disque plein (D-875) : un échec ordinaire, signalé, et jamais un état faux."""

import errno
from pathlib import Path

import psycopg
import pytest
from django.conf import settings

from tests.ops.fakes import (
    DIGEST_A,
    DIGEST_B,
    DIGEST_C,
    assert_in_order,
    fildeau,
    result_line,
    run,
    state,
)

URL = "https://surveillance.exemple.test/ping"


def full(*_args, **_kwargs):
    raise OSError(errno.ENOSPC, "No space left on device")


@pytest.mark.parametrize("command", ["backup", "restore-test"])
def test_a_full_disk_alerts_at_once(in_service, server_root, monkeypatch, capsys, command):
    assert run("backup", server=in_service) == 0
    (server_root / "config" / "monitor.env").write_text(f"MONITOR_BACKUP_URL={URL}\n")
    monkeypatch.setattr(fildeau.tempfile, "mkdtemp", full)
    capsys.readouterr()
    assert run(command, server=in_service) == fildeau.SYSTEM_FAILED
    assert in_service.notified == [URL + "/fail"]
    assert result_line(capsys).startswith(f"RESULT {command} failed step=")


@pytest.mark.parametrize("command", [("deploy", DIGEST_C), ("rollback",)])
@pytest.mark.parametrize("name", ["previous", "current"])
def test_the_state_is_ready_before_the_switch(in_service, server_root, monkeypatch, command, name):
    """A puis B en service : l'état ne peut pas s'écrire, rien ne bascule, rien n'est migré."""
    assert run("deploy", DIGEST_B, server=in_service) == 0
    before = len(in_service.ops)
    write_text = Path.write_text

    def write(path, *args, **kwargs):
        if path.name.startswith(f".{name}."):
            full()
        return write_text(path, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "write_text", write)
        assert run(*command, server=in_service) == fildeau.SYSTEM_FAILED
    assert not {"migrate", "up-next", "stop-app"} & set(in_service.ops[before:])
    assert in_service.running["app"] == fildeau.image_ref(DIGEST_B)
    assert state(server_root, "current") == DIGEST_B
    assert state(server_root, "previous") == DIGEST_A
    assert run("rollback", server=in_service) == 0
    assert in_service.running["app"] == fildeau.image_ref(DIGEST_A)


@pytest.mark.parametrize("failing", [1, 2])
def test_a_switch_cut_by_a_full_disk_is_undone(in_service, server_root, monkeypatch, failing):
    real = fildeau.Ops.set_switch
    calls = []

    def set_switch(self, name, on):
        calls.append(name)
        if len(calls) == failing:
            full()
        return real(self, name, on)

    monkeypatch.setattr(fildeau.Ops, "set_switch", set_switch)
    assert run("deploy", DIGEST_B, server=in_service) == fildeau.SYSTEM_FAILED
    assert in_service.running["app"] == fildeau.image_ref(DIGEST_A)
    assert not in_service.switch_files()
    assert state(server_root, "current") == DIGEST_A


def test_a_deploy_does_not_start_on_a_full_disk(in_service, capsys):
    in_service.disks["/var/lib/docker"] = (2, 95.0)
    assert run("deploy", DIGEST_B, server=in_service) == fildeau.REFUSED
    assert not {"pull", "dump", "migrate"} & set(in_service.ops)
    assert any("rempli à 95 %" in line for line in in_service.logs)
    in_service.disks["/var/lib/docker"] = (2, 94.0)
    assert run("deploy", DIGEST_B, server=in_service) == 0


def test_an_abandoned_lock_is_removed_before_the_backup(in_service):
    assert run("backup", server=in_service) == 0
    assert_in_order(in_service.ops, ["restic-unlock", "restic-backup", "restic-forget"])


@pytest.mark.django_db
def test_a_migration_never_waits_long_for_a_lock(in_service, monkeypatch):
    """L'option passée au conteneur est comprise par PostgreSQL, par la bibliothèque du projet."""
    assert run("deploy", DIGEST_B, server=in_service) == 0
    call = in_service.call_for("migrate")
    option = call[call.index("-e", call.index("run")) + 1]
    name, value = option.split("=", 1)
    assert name == "PGOPTIONS"
    monkeypatch.setenv(name, value)
    database = settings.DATABASES["default"]
    with psycopg.connect(
        host=database["HOST"],
        port=database["PORT"] or None,
        user=database["USER"],
        password=database["PASSWORD"],
        dbname=database["NAME"],
    ) as connection:
        assert connection.execute("SHOW lock_timeout").fetchone() == ("10s",)
