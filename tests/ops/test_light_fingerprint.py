"""Empreinte légère des fichiers pendant un déploiement (D19, D-124) : docker simulé.

Quand la dernière empreinte complète des pièces jointes a pris plus de 20 s, un déploiement,
un retour arrière ou une maintenance se contentent du chemin et de la taille de chaque
fichier, calculés sur le serveur. La sauvegarde de nuit reste complète et mesure sa durée.
"""

import json

from tests.ops.fakes import DIGEST_B, DIGEST_C, MANIFEST, fildeau, result_line, run, state
from tests.ops.test_deploy import INCOMPATIBLE, set_previous

SLOW = "25"


def slow_last_time(root, seconds=SLOW):
    (root / "state" / fildeau.FINGERPRINT_STATE).write_text(f"{seconds}\n", encoding="utf-8")


def snapshot_files(server, snapshot):
    return json.loads(server.backed_up[snapshot]["manifest"])["files"]


def test_nightly_backup_is_full_and_records_its_duration(in_service, server_root):
    in_service.fingerprint_delay = 24
    assert run("backup", server=in_service) == 0
    assert in_service.ops.count("fingerprint") == 2
    assert snapshot_files(in_service, "snap1") == MANIFEST["files"]
    assert int(state(server_root, fildeau.FINGERPRINT_STATE)) >= 24
    assert any("les déploiements prendront l'empreinte légère" in m for m in in_service.logs)


def test_nightly_backup_stays_full_even_after_a_slow_one(in_service, server_root):
    slow_last_time(server_root)
    assert run("backup", server=in_service) == 0
    assert in_service.ops.count("fingerprint") == 2
    assert "mode" not in snapshot_files(in_service, "snap1")
    # Plus rapide cette fois : le prochain déploiement reprend l'empreinte complète.
    assert int(state(server_root, fildeau.FINGERPRINT_STATE)) <= 20


def test_duration_not_written_does_not_fail_a_verified_backup(in_service, server_root, monkeypatch):
    """Disque plein au mauvais moment : la sauvegarde, déjà vérifiée, reste réussie."""
    write = fildeau.Ops.write_state_value

    def refuse_duration(self, name, value):
        if name == fildeau.FINGERPRINT_STATE:
            raise OSError(28, "No space left on device")
        write(self, name, value)

    monkeypatch.setattr(fildeau.Ops, "write_state_value", refuse_duration)
    in_service.fingerprint_delay = 24
    assert run("backup", server=in_service) == 0
    assert not (server_root / "state" / fildeau.FINGERPRINT_STATE).exists()
    assert any("durée de l'empreinte des fichiers non notée" in m for m in in_service.logs)


def test_deploy_takes_the_light_fingerprint_after_a_slow_one(in_service, server_root, capsys):
    slow_last_time(server_root)
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert "fingerprint" not in in_service.ops
    files = snapshot_files(in_service, "snap1")
    assert files["mode"] == "light"
    assert files["count"] == 1
    assert files == fildeau.light_files(server_root / "data" / "media")
    assert any("empreinte des fichiers légère" in message for message in in_service.logs)
    # La durée retenue reste celle de la dernière empreinte complète.
    assert state(server_root, fildeau.FINGERPRINT_STATE) == SLOW
    assert result_line(capsys).startswith(f"RESULT deploy ok {DIGEST_B} backup=snap1 durations=")


def test_deploy_keeps_the_full_fingerprint_when_it_is_quick(in_service, server_root):
    slow_last_time(server_root, "20")
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert in_service.ops.count("fingerprint") == 2
    assert "mode" not in snapshot_files(in_service, "snap1")


def test_unreadable_duration_keeps_the_full_fingerprint(in_service, server_root):
    slow_last_time(server_root, "lent")
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert in_service.ops.count("fingerprint") == 2


def test_light_fingerprint_still_sees_a_file_added_during_the_backup(in_service, server_root):
    slow_last_time(server_root)
    in_service.media_added_during_backup = True
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert in_service.ops.count("restic-backup") == 2
    assert any("fichiers modifiés pendant la sauvegarde" in m for m in in_service.logs)
    assert snapshot_files(in_service, "snap2")["count"] == 2


def test_rollback_takes_the_light_fingerprint_too(in_service, server_root):
    set_previous(in_service, server_root)
    slow_last_time(server_root)
    assert run("rollback", server=in_service) == 0
    assert "fingerprint" not in in_service.ops
    assert state(server_root, "current") == DIGEST_C


def test_maintenance_compares_light_fingerprints_after_the_migration(in_service, server_root):
    slow_last_time(server_root)
    in_service.pending_report = INCOMPATIBLE
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == 0
    # Tables de la vraie base comparées après la migration ; fichiers : empreinte légère.
    assert in_service.ops.count("fingerprint") == 1
    assert snapshot_files(in_service, "snap2")["mode"] == "light"


def test_restore_test_of_a_light_snapshot_compares_light_fingerprints(
    in_service, server_root, capsys
):
    slow_last_time(server_root)
    assert run("deploy", DIGEST_B, server=in_service) == 0
    capsys.readouterr()
    assert run("restore-test", server=in_service) == 0
    assert result_line(capsys).startswith(
        "RESULT restore-test ok snap1 source=local tables=2 files=1"
    )


def test_restore_test_sees_a_different_light_fingerprint(in_service, server_root, capsys):
    slow_last_time(server_root)
    assert run("deploy", DIGEST_B, server=in_service) == 0
    in_service.restored_extra_file = True
    assert run("restore-test", server=in_service) == fildeau.BACKUP_FAILED
    assert any("fichiers : nombre ou empreinte différents" in m for m in in_service.logs)


def test_light_fingerprint_reads_path_and_size_only(tmp_path):
    media = tmp_path / "media"
    (media / "2026" / "12").mkdir(parents=True)
    (media / "2026" / "12" / "photo.jpg").write_bytes(b"12345")
    first = fildeau.light_files(media)
    (media / "2026" / "12" / "photo.jpg").write_bytes(b"54321")  # même taille
    assert fildeau.light_files(media) == first
    (media / "2026" / "12" / "photo.jpg").write_bytes(b"123456")
    assert fildeau.light_files(media) != first
    assert fildeau.light_files(tmp_path / "absent") == {
        "count": 0,
        "sha256": fildeau.hashlib.sha256().hexdigest(),
        "mode": "light",
    }
