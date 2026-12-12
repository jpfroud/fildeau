"""Surveillance (FR-054) : application injoignable plus de 5 minutes, adresses de signal.

Le service de surveillance externe alerte par e-mail quand le signal de l'application
manque plus de 5 minutes (période 1 minute, délai de grâce 5 minutes). Ici : la commande
fildeau watch ne signale que ce qu'elle a constaté. Adresses fictives (RFC 6761).
"""

import http.client
import stat

import pytest

from tests.ops.fakes import result_line, run

BACKUP_URL = "https://surveillance.exemple.test/ping/sauvegarde"
APP_URL = "https://surveillance.exemple.test/ping/application"


def set_monitor(root, **values):
    (root / "config" / "monitor.env").write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8"
    )


def test_reachable_application_is_signalled(server, server_root, capsys):
    set_monitor(server_root, MONITOR_APP_URL=APP_URL)
    assert run("watch", "--once", server=server) == 0
    # Vue de l'extérieur : HTTPS, Caddy et certificat compris.
    assert server.probes == ["https://fildeau.exemple.test/healthz"]
    assert server.notified == [APP_URL]
    assert result_line(capsys) == "RESULT watch ok"


def test_unreachable_application_sends_no_signal(server, server_root, capsys):
    """Aucun signal : le service externe alerte après 5 minutes sans signal, pas au premier raté."""
    set_monitor(server_root, MONITOR_APP_URL=APP_URL)
    server.app_up = False
    assert run("watch", "--once", server=server) == 0
    assert server.notified == []
    assert result_line(capsys) == "RESULT watch down"
    assert any("injoignable" in message for message in server.logs)


def test_watch_without_address_does_nothing(server, capsys):
    assert run("watch", "--once", server=server) == 0
    assert server.probes == []
    assert result_line(capsys) == "RESULT watch off"


@pytest.mark.parametrize(
    "error", [OSError("réseau indisponible"), http.client.BadStatusLine("réponse mal formée")]
)
def test_unreachable_monitor_does_not_stop_the_watch(server, server_root, error):
    set_monitor(server_root, MONITOR_APP_URL=APP_URL)
    server.notify_error = error
    assert run("watch", "--once", server=server) == 0
    assert server.notified == [APP_URL]


def test_watch_loops_every_minute_quietly(server, server_root, capsys):
    set_monitor(server_root, MONITOR_APP_URL=APP_URL)
    server.stop_after_sleeps = 2
    assert run("watch", server=server) == 143
    assert server.notified == [APP_URL] * 3
    assert server.clock >= 3 * 60
    # Pas une ligne par minute dans le journal quand tout va bien.
    assert not any("étape" in message for message in server.logs)


def test_backup_signal_also_reads_monitor_env(in_service, server_root):
    set_monitor(server_root, MONITOR_BACKUP_URL=BACKUP_URL)
    assert run("backup", server=in_service) == 0
    assert in_service.notified == [BACKUP_URL]


# --- Mise en place par JP : adresses saisies sans écho ------------------------------------


def test_monitor_setup_writes_both_addresses_privately(server, server_root, capsys):
    server.answers = [BACKUP_URL, APP_URL]
    assert run("monitor-setup", server=server) == 0
    settings = server_root / "config" / "monitor.env"
    assert stat.S_IMODE(settings.stat().st_mode) == 0o600
    assert settings.read_text(encoding="utf-8") == (
        f"MONITOR_BACKUP_URL={BACKUP_URL}\nMONITOR_APP_URL={APP_URL}\n"
    )
    assert len(server.prompts) == 2
    # Premier signal de l'application tout de suite ; celui des sauvegardes la nuit suivante.
    assert server.notified == [APP_URL]
    assert result_line(capsys) == "RESULT monitor-setup ok app=ok"


@pytest.mark.parametrize(
    "answers",
    [
        ["http://surveillance.exemple.test/ping/a", APP_URL],
        [BACKUP_URL, "https://surveillance.exemple.test/ping/avec espace"],
        [BACKUP_URL, ""],
        [BACKUP_URL, BACKUP_URL],
    ],
)
def test_monitor_setup_refuses_bad_addresses(server, server_root, answers):
    server.answers = answers
    assert run("monitor-setup", server=server) == 2
    assert not (server_root / "config" / "monitor.env").exists()
    assert server.notified == []
