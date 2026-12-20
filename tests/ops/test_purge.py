"""Effacement de la nuit sur le serveur (revue de sécurité du lot F12, TM-079) : fildeau purge
(lancé avant la sauvegarde par fildeau-backup.service), heure du dernier effacement réussi et
motif « effacement » de la surveillance au-delà de 50 heures, avant l'activation des positions
des véhicules. Serveur simulé, sorties fictives.
"""

from pathlib import Path

import pytest

from tests.ops.fakes import DIGEST_A, NOW, fildeau, result_line, run, state
from tests.ops.test_watch import APP_URL, set_monitor

fcntl = pytest.importorskip("fcntl", reason="commande fildeau : serveur Linux seulement")

FAIL_URL = APP_URL + "/fail"
COMPOSE_BASE = 8  # docker compose --project-name … --file … --env-file …
# Sortie de purge_expired quand aucune position n'a jamais été reçue (réception coupée) : rien de
# la rubrique « Géolocalisation », la commande finit bien.
WITHOUT_POSITIONS = "Sessions expirées supprimées ; 0 trace(s) ancienne(s) supprimée(s).\n"
HOOK_FAILED = (
    3,
    WITHOUT_POSITIONS,
    "Traceback : texte secret\neffacement de la nuit en échec pour fleet (KeyError)\n"
    "CommandError: effacement de la nuit en échec pour fleet, staff\n",
)


def calls_of(server, operation: str) -> list[list[str]]:
    return [call for call, op in zip(server.calls, server.ops, strict=True) if op == operation]


def note_purge(server_root: Path, hours_ago: float) -> None:
    (server_root / "state").mkdir(exist_ok=True)
    (server_root / "state" / fildeau.PURGE_STATE).write_text(
        f"{NOW - hours_ago * 3600:.0f}\n", encoding="utf-8"
    )


@pytest.fixture
def watched(server, server_root):
    set_monitor(server_root, MONITOR_APP_URL=APP_URL)
    return server


# --- fildeau purge ---------------------------------------------------------------------------


def test_one_purge_in_a_container_of_the_version_in_service(in_service, server_root, capsys):
    assert run("purge", server=in_service) == 0
    assert result_line(capsys) == "RESULT purge ok"
    (call,) = calls_of(in_service, "purge")
    assert call[COMPOSE_BASE:] == [
        "run", "--rm", "--no-deps", "-T", "app", "python", "manage.py", "purge_expired",
    ]  # fmt: skip
    assert in_service.images_for("purge") == [fildeau.image_ref(DIGEST_A)]
    assert state(server_root, fildeau.PURGE_STATE) == f"{NOW:.0f}"
    assert (
        "effacement de la nuit : Sessions expirées supprimées ; 0 trace(s) ancienne(s) "
        "supprimée(s)."
    ) in in_service.logs


def test_a_purge_without_any_position_counts_as_done(watched, in_service, server_root, capsys):
    """Cas sans positions (avant l'activation par JP) : rien à effacer dans la rubrique, la
    commande finit bien ; l'heure est notée et la surveillance reste muette."""
    in_service.purge_answers = [(0, WITHOUT_POSITIONS, "")]
    assert run("purge", server=in_service) == 0
    assert state(server_root, fildeau.PURGE_STATE) == f"{NOW:.0f}"
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]


def test_a_failed_hook_says_its_code_and_keeps_the_last_success(in_service, server_root, capsys):
    note_purge(server_root, 30)
    in_service.purge_answers = [HOOK_FAILED]
    assert run("purge", server=in_service) == fildeau.PURGE_FAILED
    assert result_line(capsys).startswith("RESULT purge failed")
    assert any(
        "effacement de la nuit en échec : code=3 applications=fleet, staff" in log
        for log in in_service.logs
    )
    assert not any("secret" in log or "KeyError" in log for log in in_service.logs)
    assert state(server_root, fildeau.PURGE_STATE) == f"{NOW - 30 * 3600:.0f}"


def test_the_first_failure_starts_the_clock(in_service, server_root, capsys):
    """Sans effacement réussi noté, le premier échec note l'heure : le motif part aussi d'une
    panne dès le premier passage, 48 heures plus tard."""
    in_service.purge_answers = [HOOK_FAILED]
    assert run("purge", server=in_service) == fildeau.PURGE_FAILED
    assert state(server_root, fildeau.PURGE_STATE) == f"{NOW:.0f}"


def test_skipped_while_the_maintenance_page_is_up(in_service, server_root, capsys):
    (server_root / "state" / "switch" / fildeau.SWITCH_MAINTENANCE).write_text("", "utf-8")
    assert run("purge", server=in_service) == 0
    assert result_line(capsys) == "RESULT purge skipped"
    assert not calls_of(in_service, "purge")
    assert state(server_root, fildeau.PURGE_STATE) is None


def test_the_purge_also_runs_during_a_backup_or_a_deploy(in_service, server_root, capsys):
    handle = open(server_root / "state" / "lock", "a", encoding="utf-8")  # noqa: SIM115
    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert run("purge", server=in_service) == 0
    finally:
        handle.close()
    assert result_line(capsys) == "RESULT purge ok"


def test_the_purge_needs_a_version_in_service(server, server_root):
    assert run("purge", server=server) == fildeau.REFUSED
    assert state(server_root, fildeau.PURGE_STATE) is None


def test_the_backup_unit_runs_the_purge_first_without_blocking_the_backup():
    from tests.ops.test_compose_contract import text

    backup = text("systemd", "fildeau-backup.service")
    assert "ExecStartPre=-/srv/fildeau/bin/fildeau purge\n" in backup
    assert backup.index("ExecStartPre=-/srv/fildeau/bin/fildeau purge") < backup.index(
        "ExecStart=/srv/fildeau/bin/fildeau backup"
    )


# --- Motif « effacement » de la surveillance -------------------------------------------------


def test_a_purge_older_than_50_hours_sends_the_alert(watched, server_root, capsys):
    note_purge(server_root, 51)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [FAIL_URL]
    assert (
        "Dernier effacement de la nuit réussi il y a 51 heures (alerte après 50 heures) : des "
        "données dont la durée de conservation est écoulée (entre autres les positions des "
        "véhicules de plus de 30 jours, les adresses converties et les traces de connexion) ne "
        "sont plus effacées (journal du serveur : journalctl -t fildeau)."
    ) in (watched.bodies[-1] or "")
    assert any("alerte envoyée : effacement" in log for log in watched.logs)


def test_one_missed_night_is_no_alert(watched, server_root, capsys):
    """Une nuit manquée, puis la suivante finie plus tard que la précédente (minuteur à la minute
    près, durée variable) : 48 heures et des poussières, pas d'alerte (revue GStack)."""
    note_purge(server_root, 49)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert result_line(capsys) == "RESULT watch ok"


def test_a_purge_that_never_ran_is_no_alert_and_no_noise(watched, capsys):
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert not any("mesure impossible" in log for log in watched.logs)


@pytest.mark.parametrize("text", ["", "hier", "12 13"])
def test_an_unreadable_state_is_no_alert_and_is_logged(watched, server_root, text):
    (server_root / "state").mkdir(exist_ok=True)
    (server_root / "state" / fildeau.PURGE_STATE).write_text(text + "\n", encoding="utf-8")
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert "mesure impossible pour la surveillance : effacement" in watched.logs


def test_the_next_purge_ends_the_alert(watched, in_service, server_root, capsys):
    note_purge(server_root, 52)
    in_service.purge_answers = [HOOK_FAILED]
    assert run("purge", server=in_service) == fildeau.PURGE_FAILED
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified[-1] == FAIL_URL
    assert run("purge", server=in_service) == 0
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified[-1] == APP_URL


def test_trial_of_the_purge_motif(watched, server_root, capsys):
    note_purge(server_root, 1)
    assert run("watch", "--essai", "effacement", server=watched) == 0
    body = watched.bodies[-1] or ""
    assert body.startswith("ESSAI (aucune panne)")
    assert "Dernier effacement de la nuit réussi il y a 1 heure (seuil d'essai : toujours)." in body
    assert result_line(capsys) == "RESULT watch essai effacement accepted"


def test_trial_before_any_purge_is_impossible(watched, capsys):
    assert run("watch", "--essai", "effacement", server=watched) == fildeau.UNHEALTHY
    assert watched.notified == []
