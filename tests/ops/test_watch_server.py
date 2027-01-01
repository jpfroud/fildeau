"""Motifs « restauration », « redemarrages » et « isolement » de la surveillance (D-876)."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.ops.fakes import DAY, NOW, fildeau, run

ROOT = Path(__file__).resolve().parents[2]
URL = "https://surveillance.exemple.test/app"
STATE = Path("state") / "restore-test"


@pytest.fixture
def watched(server, server_root):
    (server_root / "config" / "monitor.env").write_text(f"MONITOR_APP_URL={URL}\n")
    return server


def alerted(server, text: str) -> bool:
    """Un passage de la surveillance : vrai si l'alerte part, avec ce texte."""
    assert run("watch", "--once", server=server) == 0
    if server.notified[-1] == URL:
        return False
    assert server.notified[-1] == URL + "/fail"
    assert text in server.bodies[-1]
    return True


def test_a_restore_test_notes_its_success_only(in_service, server_root):
    assert run("restore-test", server=in_service) != 0  # aucune sauvegarde à relire
    assert not (server_root / STATE).exists()
    assert run("backup", server=in_service) == 0
    assert run("restore-test", server=in_service) == 0
    assert (server_root / STATE).read_text() == f"{NOW:.0f}\n"


def test_no_restore_test_for_more_than_eight_days_alerts(watched, server_root):
    (server_root / "state").mkdir(exist_ok=True)
    (server_root / STATE).write_text(f"{NOW - 7.9 * DAY}\n")
    assert not alerted(watched, "")
    (server_root / STATE).write_text(f"{NOW - 8.1 * DAY}\n")
    assert alerted(watched, "Dernier test de restauration réussi il y a 8 jours")


def test_a_timer_that_never_ran_alerts_too(watched):
    assert not alerted(watched, "")
    watched.wall += 9 * DAY
    watched.certificate_end += 9 * DAY
    assert alerted(watched, "Dernier test de restauration réussi il y a 9 jours")


def test_a_service_restarted_by_docker_alerts_for_a_quarter_of_an_hour(watched):
    watched.restarts = {
        "c1": "2 2026-12-18T09:50:00.123456789Z app",
        "c2": "0 2026-12-18T09:59:00Z db",
    }
    assert alerted(watched, "relancés par Docker depuis 15 minutes : app (")
    watched.restarts["c1"] = "2 2026-12-18T09:40:00.123456789Z app"
    assert not alerted(watched, "")


def test_a_reachable_preprod_alerts(watched, preprod_root):
    assert not alerted(watched, "")
    watched.open_ports = {("fildeau.exemple.test", 8798)}
    assert alerted(watched, "Ports de la préproduction ouverts à l'extérieur : 8798")


def test_without_a_preprod_nothing_is_tried(watched):
    watched.reaches = lambda *_: pytest.fail("aucune préproduction sur ce serveur")
    assert not alerted(watched, "")


def test_the_three_motifs_have_a_trial(watched, preprod_root, server_root):
    (server_root / "state").mkdir(exist_ok=True)
    (server_root / STATE).write_text(f"{NOW}\n")
    motifs = ["restauration", "redemarrages", "isolement"]
    assert run("watch", "--essai", *motifs, server=watched) == 0
    assert watched.bodies[-1].count("seuil d'essai") == 3


@pytest.mark.skipif(shutil.which("sh") is None, reason="sh absent")
@pytest.mark.parametrize(("day", "runs"), [("01", 1), ("07", 1), ("08", 0), ("28", 0)])
def test_the_local_backups_are_tried_on_the_first_sunday(tmp_path, day, runs):
    """Le premier dimanche du mois seulement ; le dépôt du serveur, nommé."""
    unit = (ROOT / "deploy/systemd/fildeau-restore-test.service").read_text(encoding="utf-8")
    first, second = re.findall(r"^ExecStart=(.+)$", unit, re.MULTILINE)
    assert first == "/srv/fildeau/bin/fildeau restore-test"
    script = re.fullmatch(r"/bin/sh -c '(.+)'", second)[1].replace("%%", "%")
    command = tmp_path / "fildeau"
    command.write_text('#!/bin/sh\necho "$@"\n')
    command.chmod(0o755)
    (tmp_path / "date").write_text(f"#!/bin/sh\necho {day}\n")
    (tmp_path / "date").chmod(0o755)
    done = subprocess.run(  # noqa: S603 : commande du service, lue dans le dépôt
        [shutil.which("sh"), "-c", script.replace("/srv/fildeau/bin/fildeau", str(command))],
        env={"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.splitlines() == ["restore-test --source local"] * runs


def test_the_runbook_restores_a_base_whatever_its_mode():
    """Serveur neuf : le rôle d'exécution des modes runtime et protected n'existe pas encore."""
    runbook = (ROOT / "docs" / "operations" / "runbook.md").read_text(encoding="utf-8")
    (command,) = re.findall(r"pg_restore --username postgres --dbname fildeau [^`]*", runbook)
    assert "--no-privileges" in command
    assert "--exit-on-error" in command


def test_the_night_never_starts_in_the_missing_hour():
    """Aucune minuterie entre 2 h et 3 h : cette heure manque au passage à l'heure d'été."""
    for timer in (ROOT / "deploy" / "systemd").glob("*.timer"):
        assert not re.search(r"^OnCalendar=.* 02:", timer.read_text("utf-8"), re.MULTILINE), timer
    backup = (ROOT / "deploy/systemd/fildeau-backup.timer").read_text(encoding="utf-8")
    from apps.staff.purge import NIGHT

    assert f"OnCalendar=*-*-* {NIGHT:%H:%M:%S}\n" in backup
    assert fildeau.TIMEZONE == "Europe/Zurich"
