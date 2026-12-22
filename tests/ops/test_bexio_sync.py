"""Relecture de nuit de bexio sur le serveur (lot F13, spec 022, R9 ; revue RV5, A3) :
fildeau bexio-sync, commande « production seulement », et minuteur de 05:30. Serveur simulé,
sorties fictives.
"""

import pytest

from tests.ops.fakes import DIGEST_A, fildeau, result_line, run

fcntl = pytest.importorskip("fcntl", reason="commande fildeau : serveur Linux seulement")

COMPOSE_BASE = 8  # docker compose --project-name … --file … --env-file …


def calls_of(server, operation: str) -> list[list[str]]:
    return [call for call, op in zip(server.calls, server.ops, strict=True) if op == operation]


def test_one_pass_in_a_container_of_the_version_in_service(in_service, capsys):
    in_service.bexio_answers = [(0, "RESULT bexio read=4 invoiced=1 problems=0\n", "")]
    assert run("bexio-sync", server=in_service) == 0
    assert result_line(capsys) == "RESULT bexio-sync ok read=4 invoiced=1 problems=0"
    (call,) = calls_of(in_service, "bexio")
    assert call[COMPOSE_BASE:] == [
        "run", "--rm", "--no-deps", "-T", "app", "python", "manage.py", "bexio_sync",
    ]  # fmt: skip
    assert in_service.images_for("bexio") == [fildeau.image_ref(DIGEST_A)]


@pytest.mark.parametrize("word", ["off", "renew", "paused"])
def test_off_renew_and_paused_are_no_failure(in_service, capsys, word):
    in_service.bexio_answers = [(0, f"Avertissement\nRESULT bexio {word}\n", "")]
    assert run("bexio-sync", server=in_service) == 0
    assert result_line(capsys) == f"RESULT bexio-sync ok {word}"
    assert not any("Avertissement" in log for log in in_service.logs)


@pytest.mark.parametrize(
    "answer",
    [
        (1, "Traceback : jeton secret\n", "erreur secrète"),
        (0, "rien de lisible\n", ""),
        (137, "RESULT bexio read=1 invoiced=0 problems=0\n", ""),
    ],
    ids=["plantage", "sans-ligne-result", "arrete"],
)
def test_a_crash_says_its_code_only(in_service, capsys, answer):
    in_service.bexio_answers = [answer]
    assert run("bexio-sync", server=in_service) == fildeau.BEXIO_FAILED
    assert result_line(capsys).startswith("RESULT bexio-sync failed")
    assert any(f"relecture de bexio en échec : code={answer[0]}" in log for log in in_service.logs)
    assert not any("secr" in log or "lisible" in log for log in in_service.logs)


def test_skipped_while_the_maintenance_page_is_up(in_service, server_root, capsys):
    (server_root / "state" / "switch" / fildeau.SWITCH_MAINTENANCE).write_text("", "utf-8")
    assert run("bexio-sync", server=in_service) == 0
    assert result_line(capsys) == "RESULT bexio-sync skipped"
    assert not calls_of(in_service, "bexio")


def test_an_older_version_in_service_has_no_pass(in_service, capsys):
    """Retour arrière avant le lot F13 : la commande n'existe pas, rien n'est en panne."""
    in_service.bexio_answers = [(1, "", f"{fildeau.BEXIO_UNKNOWN}\nType 'manage.py help'.")]
    assert run("bexio-sync", server=in_service) == 0
    assert result_line(capsys) == "RESULT bexio-sync absent"


def test_the_pass_needs_a_version_in_service(server):
    assert run("bexio-sync", server=server) == fildeau.REFUSED


def test_the_pass_is_for_production_only():
    assert "bexio-sync" in fildeau.PRODUCTION_ONLY
    assert "bexio-sync" not in fildeau.PREPROD_COMMANDS


def test_timer_runs_the_pass_each_morning_under_deploy():
    from tests.ops.test_compose_contract import text

    timer = text("systemd", "fildeau-bexio.timer")
    assert "OnCalendar=*-*-* 05:30:00" in timer and "Persistent=true" in timer
    assert "WantedBy=timers.target" in timer
    unit = text("systemd", "fildeau-bexio.service")
    assert "ExecStart=/srv/fildeau/bin/fildeau bexio-sync\n" in unit
    assert "Type=oneshot" in unit and "User=deploy" in unit and "TimeoutStartSec=20min" in unit
    assert "SyslogIdentifier=fildeau" in unit
    assert "fildeau-bexio.timer" in text("server", "bootstrap.sh")
