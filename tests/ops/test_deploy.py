"""Commandes fildeau deploy et rollback (T048) : docker simulé, aucun conteneur lancé."""

import fcntl
import signal

import pytest

from tests.ops.fakes import (
    DIGEST_A,
    DIGEST_B,
    DIGEST_C,
    MANIFEST,
    assert_in_order,
    changed,
    fildeau,
    result_line,
    run,
    state,
)

OLD = fildeau.image_ref(DIGEST_A)
NEW = fildeau.image_ref(DIGEST_B)


def test_deploy_runs_every_step_in_order(in_service, server_root, capsys):
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert_in_order(
        in_service.ops,
        [
            "pull",
            # Répétition : dump pris à l'instant, base temporaire, migrate de la nouvelle image.
            "up-services", "dump", "temp-db", "temp-restore", "temp-migrate", "temp-stop",
            # Maintenance, sauvegarde vérifiée (M1, dump contrôlé, instantané, M2, relecture).
            "stop-app", "fingerprint", "dump", "check-dump", "restic-backup", "fingerprint",
            "restic-ls", "restic-dump", "check-dump", "restic-forget",
            # Migration, empreinte « après », démarrage, santé.
            "up-services", "migrate", "fingerprint", "up-app", "health",
        ],
    )  # fmt: skip
    # Le service n'est arrêté qu'après une répétition réussie.
    assert in_service.ops.index("stop-app") > in_service.ops.index("temp-migrate")
    # Ancienne image pour la sauvegarde, nouvelle pour la migration et le démarrage.
    assert set(in_service.images_for("dump")) == {OLD}
    assert in_service.images_for("migrate") == [NEW]
    assert in_service.images_for("up-app") == [NEW]
    # Rien n'est recréé avant la sauvegarde.
    operations = zip(in_service.calls, in_service.ops, strict=True)
    first_up, second_up = (call for call, op in operations if op == "up-services")
    assert "--no-recreate" in first_up
    assert "--no-recreate" not in second_up
    line = result_line(capsys)
    assert line.startswith(f"RESULT deploy ok {DIGEST_B} backup=snap1 durations=")
    for step in ("pull", "rehearsal", "maintenance", "backup", "migrate", "start"):
        assert f"{step}=" in line
    assert state(server_root, "current") == DIGEST_B
    assert state(server_root, "previous") == DIGEST_A
    assert list((server_root / "restore-test").iterdir()) == []


def test_rehearsal_never_touches_the_real_database(in_service):
    assert run("deploy", DIGEST_B, server=in_service) == 0
    rehearsal = in_service.call_for("temp-migrate")
    network = rehearsal[rehearsal.index("--network") + 1]
    assert network.startswith("fildeau-temp-")
    assert rehearsal[-3:] == ["manage.py", "migrate", "--noinput"]
    assert NEW in rehearsal


def test_first_deploy_records_the_version(server, server_root, capsys):
    assert run("deploy", DIGEST_A, server=server) == 0
    assert state(server_root, "current") == DIGEST_A
    assert state(server_root, "previous") is None
    assert result_line(capsys).startswith(f"RESULT deploy ok {DIGEST_A}")


@pytest.mark.parametrize(
    "digest",
    [
        "latest",
        "sha256:" + "A" * 64,
        "sha256:" + "a" * 63,
        DIGEST_B + "0",
        f"ghcr.io/jpfroud/fildeau@{DIGEST_B}",
    ],
)
def test_invalid_digest_is_refused_before_anything(in_service, server_root, capsys, digest):
    assert run("deploy", digest, server=in_service) == 2
    assert in_service.ops == []
    assert "RESULT deploy failed" in capsys.readouterr().out
    assert state(server_root, "current") == DIGEST_A


@pytest.mark.parametrize("argv", [("deploy", DIGEST_B), ("rollback",), ("backup",)])
def test_unrecognised_environment_is_refused(in_service, server_root, argv):
    (server_root / "PROTECTED_DATA").unlink()
    assert run(*argv, server=in_service) == 2
    assert in_service.ops == []


TMP_VOLUME = {"Type": "volume", "Name": "fildeau_tmp", "Destination": "/tmp"}  # noqa: S108


@pytest.mark.parametrize(
    "volume",
    [
        {"Type": "volume", "Destination": "/data/media"},
        {"Type": "volume", "Name": "fildeau_media", "Destination": "/data/media"},
        # Un autre volume sur /tmp, ou le volume /tmp ailleurs : refusés aussi (D-067).
        {**TMP_VOLUME, "Name": "fildeau_autre"},
        {**TMP_VOLUME, "Destination": "/data/media"},
    ],
)
def test_docker_volume_is_refused(in_service, server_root, volume):
    """Lacune 8 : les données doivent être des montages de l'hôte."""
    in_service.containers = ["db1", "app1"]
    in_service.mounts = [
        [{"Type": "bind", "Destination": "/var/lib/postgresql"}],
        [volume],
    ]
    assert run("deploy", DIGEST_B, server=in_service) == 2
    assert in_service.ops == ["ps", "inspect"]
    assert state(server_root, "current") == DIGEST_A


def test_only_the_tmp_volume_of_the_application_is_accepted(in_service, server_root):
    """Le volume /tmp de l'application : sur le disque, sans donnée durable (revue de la PR 14,
    D-067)."""
    in_service.containers = ["db1", "app1"]
    in_service.mounts = [
        [{"Type": "bind", "Destination": "/var/lib/postgresql"}],
        [{"Type": "bind", "Destination": "/data/media"}, TMP_VOLUME],
    ]
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert state(server_root, "current") == DIGEST_B


def test_held_lock_means_another_operation_is_running(in_service, server_root):
    with open(server_root / "state" / "lock", "a", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert run("deploy", DIGEST_B, server=in_service) == 3
    assert "pull" not in in_service.ops


def test_unreadable_state_is_refused(in_service, server_root):
    (server_root / "state" / "current").write_text("latest\n", encoding="utf-8")
    assert run("deploy", DIGEST_B, server=in_service) == 2
    assert "pull" not in in_service.ops


def test_missing_image_changes_nothing(in_service, server_root):
    in_service.registry.discard(DIGEST_B)
    assert run("deploy", DIGEST_B, server=in_service) == 4
    assert "stop-app" not in in_service.ops
    assert state(server_root, "current") == DIGEST_A


def test_failed_rehearsal_leaves_the_service_running(in_service, server_root, capsys):
    in_service.fail["temp-migrate"] = 1
    assert run("deploy", DIGEST_B, server=in_service) == 5
    assert "stop-app" not in in_service.ops
    assert "migrate" not in in_service.ops
    # Base temporaire et dossier de travail nettoyés.
    assert "temp-stop" in in_service.ops
    assert "network-rm" in in_service.ops
    assert list((server_root / "restore-test").iterdir()) == []
    assert state(server_root, "current") == DIGEST_A
    assert "RESULT deploy failed step=rehearsal" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("operation", "code", "step"),
    [("restic-backup", 6, "backup"), ("migrate", 7, "migrate")],
)
def test_failure_restarts_the_version_in_service(
    in_service, server_root, capsys, operation, code, step
):
    in_service.fail[operation] = 1
    assert run("deploy", DIGEST_B, server=in_service) == code
    assert in_service.images_for("up-app")[-1] == OLD
    assert state(server_root, "current") == DIGEST_A
    assert state(server_root, "previous") is None
    assert f"RESULT deploy failed step={step}" in capsys.readouterr().out


def test_data_lost_by_the_migration_fails_the_deploy(in_service, server_root):
    in_service.manifests = [MANIFEST, MANIFEST, changed(MANIFEST, core_auditentry=4)]
    assert run("deploy", DIGEST_B, server=in_service) == 7
    assert in_service.images_for("up-app")[-1] == OLD
    assert state(server_root, "current") == DIGEST_A
    assert any("core_auditentry : 5 ligne(s) avant, 4 après" in log for log in in_service.logs)


def test_new_table_from_a_migration_is_accepted(in_service, server_root):
    in_service.manifests = [MANIFEST, MANIFEST, changed(MANIFEST, interventions_visit=0)]
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert state(server_root, "current") == DIGEST_B


def test_unhealthy_version_is_replaced_by_the_previous_one(in_service, server_root, capsys):
    in_service.unhealthy = True
    assert run("deploy", DIGEST_B, server=in_service) == 8
    assert in_service.images_for("up-app") == [NEW, OLD]
    assert state(server_root, "current") == DIGEST_A  # lacune 10
    assert state(server_root, "previous") is None
    assert "RESULT deploy failed step=start" in capsys.readouterr().out


def test_unhealthy_first_deploy_stays_in_maintenance(server, server_root):
    """Lacune 9 : sans version précédente, Caddy continue de servir la page de maintenance."""
    server.unhealthy = True
    assert run("deploy", DIGEST_A, server=server) == 8
    assert server.images_for("up-app") == [fildeau.image_ref(DIGEST_A)]
    assert server.ops[-1] == "stop-app"
    assert state(server_root, "current") is None


def test_stop_signal_during_the_migration_restores_the_service(in_service, server_root, capsys):
    in_service.raise_on["migrate"] = fildeau.Interrupted(fildeau.INTERRUPTED, "interrompu")
    assert run("deploy", DIGEST_B, server=in_service) == 143
    assert in_service.images_for("up-app")[-1] == OLD
    assert state(server_root, "current") == DIGEST_A
    assert "RESULT deploy failed step=migrate" in capsys.readouterr().out


def test_stop_signal_handler_interrupts_the_operation():
    with pytest.raises(fildeau.Interrupted):
        fildeau.interrupt(signal.SIGTERM, None)


def test_signal_handlers_are_restored_afterwards(in_service):
    before = (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP))
    run("deploy", DIGEST_B, server=in_service)
    assert (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP)) == before


def test_rollback_restarts_the_previous_version_without_migration(in_service, server_root, capsys):
    (server_root / "state" / "previous").write_text(DIGEST_C + "\n", encoding="utf-8")
    # Image encore présente sur le serveur : aucun accès au registre nécessaire.
    in_service.local_images.add(DIGEST_C)
    in_service.registry.discard(DIGEST_C)
    assert run("rollback", server=in_service) == 0
    assert "pull" not in in_service.ops
    assert "migrate" not in in_service.ops
    assert "temp-migrate" not in in_service.ops
    assert_in_order(
        in_service.ops, ["stop-app", "restic-backup", "restic-forget", "up-app", "health"]
    )
    assert in_service.images_for("up-app") == [fildeau.image_ref(DIGEST_C)]
    assert state(server_root, "current") == DIGEST_C
    assert state(server_root, "previous") == DIGEST_A
    assert result_line(capsys).startswith(f"RESULT rollback ok {DIGEST_C} backup=snap1 durations=")


def test_rollback_without_previous_version_is_refused(in_service):
    assert run("rollback", server=in_service) == 2
    assert "stop-app" not in in_service.ops


def test_unhealthy_rollback_puts_the_current_version_back(in_service, server_root):
    (server_root / "state" / "previous").write_text(DIGEST_C + "\n", encoding="utf-8")
    in_service.local_images.add(DIGEST_C)
    in_service.unhealthy = True
    assert run("rollback", server=in_service) == 8
    assert in_service.images_for("up-app")[-1] == OLD
    assert state(server_root, "current") == DIGEST_A
