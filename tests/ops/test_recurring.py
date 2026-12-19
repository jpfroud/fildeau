"""Passage quotidien des entretiens sur le serveur (lot F14, D-255 ; research.md R7 ; TM-051,
TM-054) : fildeau recurring-requests, motif « entretiens » de la surveillance et minuteur de
7 h. Serveur simulé, sorties fictives.
"""

from pathlib import Path

import pytest

from tests.ops.fakes import DIGEST_A, NOW, fildeau, result_line, run, state
from tests.ops.test_watch import APP_URL, set_monitor

fcntl = pytest.importorskip("fcntl", reason="commande fildeau : serveur Linux seulement")

FAIL_URL = APP_URL + "/fail"
COMPOSE_BASE = 8  # docker compose --project-name … --file … --env-file …
WITH_ERRORS = "RESULT maintenance created=2 deferred=0 errors=1\n"


def calls_of(server, operation: str) -> list[list[str]]:
    return [call for call, op in zip(server.calls, server.ops, strict=True) if op == operation]


# --- fildeau recurring-requests ---------------------------------------------------------------


def test_one_pass_in_a_container_of_the_version_in_service(in_service, server_root, capsys):
    assert run("recurring-requests", server=in_service) == 0
    assert result_line(capsys) == "RESULT recurring-requests ok created=0 deferred=0 errors=0"
    (call,) = calls_of(in_service, "recurring")
    assert call[COMPOSE_BASE:] == [
        "run", "--rm", "--no-deps", "-T", "app", "python", "manage.py",
        "create_maintenance_requests",
    ]  # fmt: skip
    assert in_service.images_for("recurring") == [fildeau.image_ref(DIGEST_A)]
    assert state(server_root, fildeau.RECURRING_STATE) == f"{NOW:.0f} 0"


def test_only_the_numbers_are_relayed(in_service, capsys):
    in_service.recurring_answers = [
        (0, "Avertissement quelconque\nRESULT maintenance created=3 deferred=1 errors=0\n", "")
    ]
    assert run("recurring-requests", server=in_service) == 0
    assert result_line(capsys) == "RESULT recurring-requests ok created=3 deferred=1 errors=0"
    assert not any("Avertissement" in log for log in in_service.logs)


def test_errors_are_noted_then_the_pass_fails(in_service, server_root, capsys):
    """Code 1 : un entretien en erreur, les autres traités ; l'erreur est notée pour le motif
    « entretiens » avant le code 13 (revue technique R4)."""
    in_service.recurring_answers = [(1, WITH_ERRORS, "CommandError: Entretien non traité")]
    assert run("recurring-requests", server=in_service) == fildeau.RECURRING_FAILED
    assert result_line(capsys).startswith("RESULT recurring-requests failed")
    assert state(server_root, fildeau.RECURRING_STATE) == f"{NOW:.0f} 1"
    assert any(
        "passage des entretiens avec erreurs : created=2 deferred=0 errors=1" in log
        for log in in_service.logs
    )


@pytest.mark.parametrize(
    "answer",
    [
        (1, "Traceback : texte secret\n", "erreur secrète"),
        (0, "rien de lisible\n", ""),
        (137, "RESULT maintenance created=0 deferred=0 errors=0\n", ""),
    ],
    ids=["plantage", "sans-ligne-result", "arrete"],
)
def test_a_crash_says_its_code_only_and_notes_nothing(in_service, server_root, capsys, answer):
    in_service.recurring_answers = [answer]
    assert run("recurring-requests", server=in_service) == fildeau.RECURRING_FAILED
    assert result_line(capsys).startswith("RESULT recurring-requests failed")
    assert any(
        f"passage des entretiens en échec : code={answer[0]}" in log for log in in_service.logs
    )
    assert not any("secr" in log or "lisible" in log for log in in_service.logs)
    assert state(server_root, fildeau.RECURRING_STATE) is None


def test_skipped_while_the_maintenance_page_is_up(in_service, server_root, capsys):
    (server_root / "state" / "switch" / fildeau.SWITCH_MAINTENANCE).write_text("", "utf-8")
    assert run("recurring-requests", server=in_service) == 0
    assert result_line(capsys) == "RESULT recurring-requests skipped"
    assert not calls_of(in_service, "recurring")
    assert state(server_root, fildeau.RECURRING_STATE) == f"{NOW:.0f} 0"


def test_an_older_version_in_service_has_no_pass(in_service, server_root, capsys):
    """Retour arrière avant le lot F14 : la commande n'existe pas, rien n'est en panne."""
    unknown = f"{fildeau.RECURRING_UNKNOWN}\nType 'manage.py help' for usage."
    in_service.recurring_answers = [(1, "", unknown)]
    assert run("recurring-requests", server=in_service) == 0
    assert result_line(capsys) == "RESULT recurring-requests absent"
    assert state(server_root, fildeau.RECURRING_STATE) == f"{NOW:.0f} 0"


def test_the_pass_also_runs_during_a_backup_or_a_deploy(in_service, server_root, capsys):
    handle = open(server_root / "state" / "lock", "a", encoding="utf-8")  # noqa: SIM115
    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert run("recurring-requests", server=in_service) == 0
    finally:
        handle.close()
    assert result_line(capsys).startswith("RESULT recurring-requests ok")


def test_the_pass_needs_a_version_in_service(server, server_root):
    assert run("recurring-requests", server=server) == fildeau.REFUSED
    assert state(server_root, fildeau.RECURRING_STATE) is None


# --- Motif « entretiens » de la surveillance ---------------------------------------------------


@pytest.fixture
def watched(server, server_root):
    set_monitor(server_root, MONITOR_APP_URL=APP_URL)
    return server


def note_pass(server_root: Path, hours_ago: float, errors: int = 0) -> None:
    (server_root / "state").mkdir(exist_ok=True)
    (server_root / "state" / fildeau.RECURRING_STATE).write_text(
        f"{NOW - hours_ago * 3600:.0f} {errors}\n", encoding="utf-8"
    )


def test_a_pass_with_errors_sends_the_alert(watched, server_root, capsys):
    note_pass(server_root, 2, errors=1)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [FAIL_URL]
    assert (
        "Dernière passe des entretiens il y a 2 heures, avec 1 entretien en erreur : leurs "
        "demandes ne sont pas créées (journal du serveur : journalctl -t fildeau)."
    ) in (watched.bodies[-1] or "")
    assert any("alerte envoyée : entretiens" in log for log in watched.logs)


def test_a_pass_older_than_26_hours_sends_the_alert(watched, server_root, capsys):
    note_pass(server_root, 27)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [FAIL_URL]
    assert (
        "Dernière passe des entretiens il y a 27 heures (alerte après 26 heures) : les demandes "
        "des entretiens périodiques ne sont plus créées."
    ) in (watched.bodies[-1] or "")


def test_a_recent_pass_without_error_is_no_alert(watched, server_root, capsys):
    note_pass(server_root, 25)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert result_line(capsys) == "RESULT watch ok"


def test_a_timer_that_never_ran_is_no_alert_and_no_noise(watched, capsys):
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert not any("mesure impossible" in log for log in watched.logs)


@pytest.mark.parametrize("text", ["illisible", "1797000000", "1797000000 deux"])
def test_an_unreadable_state_is_no_alert_and_is_logged(watched, server_root, text):
    (server_root / "state").mkdir(exist_ok=True)
    (server_root / "state" / fildeau.RECURRING_STATE).write_text(text + "\n", encoding="utf-8")
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert "mesure impossible pour la surveillance : entretiens" in watched.logs


def test_the_next_clean_pass_ends_the_alert(watched, in_service, server_root, capsys):
    in_service.recurring_answers = [(1, WITH_ERRORS, "")]
    assert run("recurring-requests", server=in_service) == fildeau.RECURRING_FAILED
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified[-1] == FAIL_URL
    assert run("recurring-requests", server=in_service) == 0
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified[-1] == APP_URL


def test_trial_of_the_recurring_motif(watched, server_root, capsys):
    note_pass(server_root, 1)
    assert run("watch", "--essai", "entretiens", server=watched) == 0
    body = watched.bodies[-1] or ""
    assert body.startswith("ESSAI (aucune panne)")
    assert "Dernière passe des entretiens il y a 1 heure (seuil d'essai : toujours)." in body
    assert result_line(capsys) == "RESULT watch essai entretiens accepted"


def test_trial_before_any_pass_is_impossible(watched, capsys):
    assert run("watch", "--essai", "entretiens", server=watched) == fildeau.UNHEALTHY
    assert watched.notified == []


# --- Minuteur et étape files -------------------------------------------------------------------


def test_timer_runs_the_pass_each_morning_under_deploy():
    from tests.ops.test_compose_contract import text

    timer = text("systemd", "fildeau-recurring.timer")
    assert "OnCalendar=*-*-* 07:00:00" in timer and "Persistent=true" in timer
    assert "WantedBy=timers.target" in timer
    unit = text("systemd", "fildeau-recurring.service")
    assert "ExecStart=/srv/fildeau/bin/fildeau recurring-requests\n" in unit
    assert "Type=oneshot" in unit and "User=deploy" in unit and "TimeoutStartSec=10min" in unit
    assert "SyslogIdentifier=fildeau" in unit
    assert "fildeau-recurring.timer" in text("server", "bootstrap.sh")
