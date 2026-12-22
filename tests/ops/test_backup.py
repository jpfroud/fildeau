"""Commandes fildeau backup et restore-test (T049) : docker et restic simulés.

Sauvegarde application en marche (D-071, ADR-0004) : manifeste des tables tiré du dump, sur
une base temporaire ; fichiers comparés avant le dump et après l'instantané.
"""

import json

import pytest

from tests.ops.fakes import (
    MANIFEST,
    assert_in_order,
    changed,
    fildeau,
    files_changed,
    result_line,
    run,
)

MONITOR = "https://surveillance.exemple.test/ping/fildeau"


def set_monitor(root, url):
    env = root / "config" / ".env"
    content = env.read_text(encoding="utf-8") + f"MONITOR_BACKUP_URL={url}\n"
    env.write_text(content, encoding="utf-8")


def test_backup_is_one_verified_snapshot_with_retention(in_service, server_root, capsys):
    assert run("backup", server=in_service) == 0
    assert in_service.ops.count("restic-backup") == 1
    assert_in_order(
        in_service.ops,
        [
            # Empreinte des fichiers, dump contrôlé, base temporaire et manifeste de ses tables.
            "fingerprint", "dump", "check-dump", "temp-db", "temp-restore", "temp-fingerprint",
            # Instantané, fichiers inchangés, relecture, rétention ; base temporaire arrêtée.
            "restic-backup", "fingerprint", "restic-ls", "restic-dump", "check-dump",
            "restic-forget", "temp-stop", "network-rm",
        ],
    )  # fmt: skip
    # L'application n'est jamais arrêtée pour sauvegarder.
    assert {"stop-app", "stop-both"}.isdisjoint(in_service.ops)
    assert list((server_root / "restore-test").iterdir()) == []
    staging = server_root / "backups" / "staging"
    backup = in_service.call_for("restic-backup")
    for path in (
        staging / "fildeau.dump",
        staging / "manifest.json",
        server_root / "data" / "media",
        server_root / "config",
    ):
        assert str(path) in backup
    # Le manifeste M1 est dans l'instantané.
    assert json.loads(in_service.backed_up["snap1"]["manifest"]) == MANIFEST
    # FR-012 : rétention 7 quotidiennes, 4 hebdomadaires, 12 mensuelles.
    retention = in_service.call_for("restic-forget")
    assert retention[-7:] == [
        "--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "12", "--prune",
    ]  # fmt: skip
    assert list(staging.iterdir()) == []
    assert result_line(capsys).startswith("RESULT backup ok snap1 offsite=none durations=backup=")


def test_files_changed_during_the_backup_are_saved_again(in_service):
    """Pièce jointe ajoutée ou supprimée pendant la sauvegarde : instantané écarté, nouvel essai."""
    in_service.manifests = [MANIFEST] + [files_changed(MANIFEST)] * 3
    assert run("backup", server=in_service) == 0
    assert in_service.ops.count("restic-backup") == 2
    discarded, retention = in_service.calls_for("restic-forget")
    assert discarded[-2:] == ["forget", "snap1"]
    assert "--prune" in retention
    # Une base temporaire par essai, chacune arrêtée.
    assert in_service.ops.count("temp-db") == in_service.ops.count("temp-stop") == 2
    manifest = json.loads(in_service.backed_up["snap2"]["manifest"])
    assert manifest["files"] == files_changed(MANIFEST)["files"]


def test_database_writes_during_the_backup_need_no_new_attempt(in_service):
    """Application en marche : le manifeste des tables vient du dump lui-même, pas de la base
    vivante qui continue de changer."""
    in_service.manifests = [MANIFEST, changed(MANIFEST, accounts_user=3)]
    in_service.temp_manifests = [changed(MANIFEST, accounts_user=7)]
    assert run("backup", server=in_service) == 0
    assert in_service.ops.count("restic-backup") == 1
    manifest = json.loads(in_service.backed_up["snap1"]["manifest"])
    assert manifest["tables"]["accounts_user"] == 7
    assert manifest["files"] == MANIFEST["files"]


def test_three_changing_backups_fail(in_service, capsys):
    in_service.manifests = [files_changed(MANIFEST, count) for count in range(1, 7)]
    assert run("backup", server=in_service) == 6
    assert in_service.ops.count("restic-backup") == 3
    assert all("--prune" not in call for call in in_service.calls_for("restic-forget"))
    assert in_service.ops.count("temp-stop") == 3
    assert "RESULT backup failed step=backup" in capsys.readouterr().out


@pytest.mark.parametrize("problem", ["dump-fails", "empty-dump"])
def test_bad_dump_makes_no_snapshot(in_service, problem):
    if problem == "dump-fails":
        in_service.fail["dump"] = 1
    else:
        in_service.empty_dump = True
    assert run("backup", server=in_service) == 6
    assert "restic-backup" not in in_service.ops


def test_restic_failure_deletes_nothing_else(in_service, server_root):
    """Disque plein ou restic en échec : code 6, rien d'autre n'est supprimé."""
    in_service.fail["restic-backup"] = 1
    assert run("backup", server=in_service) == 6
    assert "restic-forget" not in in_service.ops
    assert (server_root / "data" / "media" / "devis.pdf").exists()
    assert (server_root / "config" / ".env").exists()
    assert list((server_root / "backups" / "staging").iterdir()) == []
    # Base temporaire et dossier de travail nettoyés.
    assert "temp-stop" in in_service.ops
    assert list((server_root / "restore-test").iterdir()) == []


def test_snapshot_without_manifest_is_not_verified(in_service):
    in_service.hide_manifest = True
    assert run("backup", server=in_service) == 6
    assert "restic-forget" not in in_service.ops


def test_backup_needs_a_version_in_service(server):
    assert run("backup", server=server) == 2
    assert "restic-backup" not in server.ops


def test_extra_tag_is_kept_and_checked(in_service):
    assert run("backup", "--tag", "avant-l1", server=in_service) == 0
    assert "avant-l1" in in_service.call_for("restic-backup")
    assert run("backup", "--tag", "avant migration", server=in_service) == 2


def test_monitor_is_told_about_success(in_service, server_root):
    set_monitor(server_root, MONITOR)
    assert run("backup", server=in_service) == 0
    assert in_service.notified == [MONITOR]


def test_monitor_is_told_about_failure(in_service, server_root):
    set_monitor(server_root, MONITOR)
    in_service.fail["restic-backup"] = 1
    assert run("backup", server=in_service) == 6
    assert in_service.notified == [MONITOR + "/fail"]


def test_unreachable_monitor_does_not_fail_the_backup(in_service, server_root):
    """FR-054 : un signal impossible à envoyer ne fait pas échouer la sauvegarde."""
    set_monitor(server_root, MONITOR)
    in_service.notify_error = OSError("réseau indisponible")
    assert run("backup", server=in_service) == 0
    assert in_service.notified == [MONITOR]


@pytest.mark.parametrize("url", [None, "http://surveillance.exemple.test/ping"])
def test_monitor_needs_an_https_address(in_service, server_root, url):
    if url:
        set_monitor(server_root, url)
    assert run("backup", server=in_service) == 0
    assert in_service.notified == []


def test_restore_test_compares_the_restored_data_with_the_manifest(in_service, server_root, capsys):
    assert run("backup", server=in_service) == 0
    capsys.readouterr()
    assert run("restore-test", server=in_service) == 0
    line = result_line(capsys)
    assert line.startswith("RESULT restore-test ok snap1 source=local tables=2 files=1 durations=")
    # SC-006 : chaque étape chronométrée, puis la durée totale.
    for step in ("restore=", "database=", "app=", "check=", "restore-test="):
        assert step in line
    check = in_service.calls_for("temp-fingerprint")[-1]
    assert check[check.index("--network") + 1].startswith("fildeau-temp-")
    assert any(arg.endswith(":/data/media:ro") for arg in check)
    # Restauration à part : ni arrêt, ni migration, ni dump de la vraie base.
    after_backup = in_service.ops[in_service.ops.index("restic-forget") + 1 :]
    assert {"stop-app", "migrate", "dump", "up-app"}.isdisjoint(after_backup)
    # Nettoyage limité à restore-test/ ; base et réseau temporaires supprimés.
    assert list((server_root / "restore-test").iterdir()) == []
    assert (server_root / "data" / "media" / "devis.pdf").exists()
    assert {"temp-stop", "network-rm"} <= set(after_backup)


def test_restore_test_uses_the_latest_snapshot(in_service):
    assert run("backup", server=in_service) == 0
    assert run("backup", server=in_service) == 0
    assert run("restore-test", server=in_service) == 0
    assert in_service.call_for("restic-restore")[6] == "snap2"


def test_restore_different_from_the_manifest_fails(in_service, server_root, capsys):
    assert run("backup", server=in_service) == 0
    in_service.restored_manifest = changed(MANIFEST, accounts_user=1)
    assert run("restore-test", server=in_service) == 6
    assert "RESULT restore-test failed" in capsys.readouterr().out
    assert list((server_root / "restore-test").iterdir()) == []


def test_restore_test_without_snapshot_fails(in_service):
    assert run("restore-test", server=in_service) == 6
    assert "restic-restore" not in in_service.ops


def test_restore_test_serves_the_restored_application(in_service, server_root):
    """SC-006 : restauration complète à part : l'application démarre sur les données restaurées."""
    assert run("backup", server=in_service) == 0
    assert run("restore-test", server=in_service) == 0
    serve = in_service.call_for("temp-app")
    network = serve[serve.index("--network") + 1]
    assert network.startswith("fildeau-temp-")
    assert any(arg.endswith(":/data/media:ro") for arg in serve)
    assert "--publish" not in serve and "-p" not in serve
    assert serve[-1].startswith("ghcr.io/jpfroud/fildeau@sha256:")
    assert_in_order(
        in_service.ops,
        ["restic-restore", "temp-db", "temp-restore", "temp-app", "temp-health",
         "temp-fingerprint", "temp-stop", "temp-stop", "network-rm"],
    )  # fmt: skip


def test_restored_application_that_never_answers_fails(in_service, server_root):
    assert run("backup", server=in_service) == 0
    in_service.unhealthy = True
    assert run("restore-test", server=in_service) == 6
    assert in_service.ops[in_service.index("restic-restore") :].count("temp-stop") == 2
    assert list((server_root / "restore-test").iterdir()) == []


def test_failed_restore_test_alerts_the_monitor(in_service, server_root):
    """FR-054 : une restauration en échec prévient, comme une sauvegarde en échec."""
    assert run("backup", server=in_service) == 0
    set_monitor(server_root, MONITOR)
    in_service.restored_manifest = changed(MANIFEST, accounts_user=1)
    assert run("restore-test", server=in_service) == 6
    assert in_service.notified == [MONITOR + "/fail"]


def test_successful_restore_test_sends_no_backup_signal(in_service, server_root):
    """Seule une sauvegarde réussie prouve qu'une sauvegarde a eu lieu (absence > 26 h)."""
    assert run("backup", server=in_service) == 0
    set_monitor(server_root, MONITOR)
    assert run("restore-test", server=in_service) == 0
    assert in_service.notified == []


def test_the_bexio_secret_never_goes_into_a_backup(in_service, server_root):
    """config/ est sauvegardé sauf le secret du client bexio : une copie volée (base et clé
    Django, TM-013) ne suffit pas à renouveler un jeton (revue de sécurité du lot F13, C1)."""
    assert run("backup", server=in_service) == 0
    backup = in_service.call_for("restic-backup")
    assert f"--exclude={server_root / 'config' / 'bexio.env'}" in backup
    assert str(server_root / "config") in backup


@pytest.mark.parametrize("name", ["bexio.env", "trackers.env", "push.env"])
def test_an_unreadable_secret_file_is_refused_clearly(in_service, server_root, monkeypatch, name):
    """Fichier de secrets posé illisible pour deploy (root:root) : refus clair avant tout geste,
    au lieu d'une erreur de Compose peu claire (revue de sécurité du lot F13, C3)."""
    (server_root / "config" / name).write_text("SECRET_FACTICE=1\n", encoding="utf-8")
    monkeypatch.setattr(fildeau, "readable", lambda path: path.name != name)
    assert run("backup", server=in_service) == 2
    assert "restic-backup" not in in_service.ops
    assert any(f"config/{name} est illisible pour deploy" in line for line in in_service.logs)


def test_a_readable_secret_file_changes_nothing(in_service, server_root):
    (server_root / "config" / "bexio.env").write_text("SECRET_FACTICE=1\n", encoding="utf-8")
    assert run("backup", server=in_service) == 0
