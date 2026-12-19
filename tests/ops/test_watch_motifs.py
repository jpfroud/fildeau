"""Motifs d'alerte de la surveillance (spec 006, D-120 à D-122) : mesures simulées.

Disque, certificat, erreurs du serveur et contrôle de sécurité quotidien : avec un motif, le
signal de l'application devient un échec (/fail) dont le corps explique le motif en français ;
sans motif, c'est le signal habituel. Adresses fictives (RFC 6761) ; aucune ligne de journal
ni nom du serveur ne sort dans un signal.
"""

import pytest

from tests.ops.fakes import DAY, NOW, SCAN_RUN, fildeau, result_line, run, write_env
from tests.ops.test_watch import APP_URL, set_monitor

FAIL_URL = APP_URL + "/fail"
JOBS_URL = f"{fildeau.GITHUB_API}/actions/runs/101/jobs"
OLDER_RUN = {"id": 100, "created_at": "2026-12-16T07:10:00Z", "conclusion": "success"}


@pytest.fixture
def watched(server, server_root):
    set_monitor(server_root, MONITOR_APP_URL=APP_URL)
    return server


def watcher(server_root, server):
    """Une surveillance qui tourne : sa mémoire passe d'une minute à l'autre."""
    return fildeau.Ops(server_root, server)


def set_disk(server, server_root, percent):
    server.disks[str(server_root)] = (1, percent)
    server.disks["/var/lib/docker"] = (1, percent)
    server.disks["/"] = (1, percent)


def last_body(server) -> str:
    return server.bodies[-1] or ""


def test_nothing_wrong_sends_the_usual_signal(watched, capsys):
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert watched.bodies == [None]
    assert watched.certificate_hosts == ["fildeau.exemple.test"]
    assert watched.github_calls == [fildeau.SCAN_RUNS]
    assert result_line(capsys) == "RESULT watch ok"


# --- Disque --------------------------------------------------------------------------------


def test_disk_at_85_percent_sends_the_alert_with_its_motif(watched, server_root, capsys):
    watched.disks["/var/lib/docker"] = (2, 86.4)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [FAIL_URL]
    body = last_body(watched)
    assert "Disque de /var/lib/docker rempli à 86 % (alerte dès 85 %)." in body
    assert "runbook" in body
    # Ni nom du serveur, ni adresse dans le corps du signal.
    assert "exemple.test" not in body
    assert result_line(capsys) == "RESULT watch alert"
    assert any("alerte envoyée : disque" in message for message in watched.logs)


def test_disk_alert_stops_only_under_83_percent(watched, server_root):
    ops = watcher(server_root, watched)
    for percent, expected in [(84.9, "ok"), (85.0, "alert"), (83.5, "alert"), (82.9, "ok")]:
        set_disk(watched, server_root, percent)
        assert ops.watch_once() == expected, percent
    assert watched.notified == [APP_URL, FAIL_URL, FAIL_URL, APP_URL]


def test_same_disk_seen_through_several_paths_counts_once(watched, server_root):
    set_disk(watched, server_root, 90.0)
    assert run("watch", "--once", server=watched) == 0
    assert last_body(watched).count("Disque") == 1


# --- Certificat ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("days", "alert"), [(13.9, True), (14.0, False), (30, False)], ids=["13.9", "14", "30"]
)
def test_certificate_expiring_in_less_than_14_days(watched, days, alert):
    watched.certificate_end = NOW + days * DAY
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [FAIL_URL if alert else APP_URL]
    if alert:
        assert "Certificat du site valable encore 13 jours (alerte sous 14 jours)" in (
            last_body(watched)
        )


# --- Erreurs du serveur --------------------------------------------------------------------

ERROR_LINE = "2026-12-18 10:58:01,120 ERROR django.request Internal Server Error: /fiche/12/\n"
TIMEOUT_LINE = "[2026-12-18 10:58:30 +0000] [1] [CRITICAL] WORKER TIMEOUT (pid:8)\n"
NORMAL_LINE = "2026-12-18 10:58:02,000 INFO django.server ok\n"


def test_three_server_errors_in_five_minutes_send_the_alert(watched, capsys):
    watched.compose_containers = "c1 app\nc2 app-next\nc3 db\n"
    watched.container_logs = {"c1": ERROR_LINE * 2 + NORMAL_LINE, "c2": TIMEOUT_LINE}
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [FAIL_URL]
    body = last_body(watched)
    assert "3 erreurs du serveur sur les 5 dernières minutes (alerte dès 3)." in body
    # Les lignes du journal ne sortent jamais : seulement leur nombre.
    assert "/fiche/12/" not in body
    assert not any("/fiche/12/" in message for message in watched.logs)
    logs = watched.calls_for("logs")
    assert [call[-1] for call in logs] == ["c1", "c2"]  # ni la base, ni Caddy
    assert logs[0][2:6] == ["--since", "300s", "--tail", "20000"]
    services = watched.call_for("ps-services")
    assert "label=com.docker.compose.project=fildeau" in services


def test_two_server_errors_are_no_alert(watched):
    watched.container_logs = {"c1": ERROR_LINE + TIMEOUT_LINE}
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]


def test_container_replaced_during_a_switch_is_skipped(watched):
    watched.compose_containers = "c1 app\nc9 app-next\n"
    watched.container_logs = {"c1": ERROR_LINE * 3}
    assert run("watch", "--once", server=watched) == 0
    assert "3 erreurs du serveur" in last_body(watched)


def test_a_requested_address_cannot_forge_server_errors(watched):
    """Une 404 journalisée par Django recopie l'adresse demandée : ses mots ne comptent pas."""
    forged = (
        "2026-12-18 10:58:03,000 WARNING django.request Not Found: "
        "/ ERROR django.request [1] [CRITICAL] WORKER TIMEOUT\n"
    )
    watched.container_logs = {"c1": forged * 5 + "  " + ERROR_LINE + "x" + TIMEOUT_LINE}
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]


# --- Contrôle de sécurité quotidien (CI planifiée de GitHub) --------------------------------


def set_runs(server, *runs):
    server.github[fildeau.SCAN_RUNS] = {"workflow_runs": list(runs)}


def test_missing_daily_scan_sends_the_alert(watched):
    """Rien hier ni aujourd'hui (jours UTC) : un jour manque."""
    set_runs(watched, OLDER_RUN)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [FAIL_URL]
    assert (
        "Dernier contrôle de sécurité quotidien réussi le 16.12.2026 à 08:10 "
        "(alerte s'il manque un jour)"
    ) in last_body(watched)


def test_scan_of_yesterday_evening_is_enough(watched):
    set_runs(watched, {**OLDER_RUN, "created_at": "2026-12-17T00:00:00Z"})
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]


def test_failed_run_whose_image_scan_passed_counts(watched):
    """Les tests de la CI planifiée peuvent échouer sans que le contrôle de l'image échoue."""
    set_runs(watched, {**SCAN_RUN, "conclusion": "failure"}, OLDER_RUN)
    watched.github[JOBS_URL] = {
        "jobs": [
            {"name": "unit-integration", "conclusion": "failure"},
            {"name": "build", "conclusion": "success"},
        ]
    }
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert watched.github_calls == [fildeau.SCAN_RUNS, JOBS_URL]


def test_failed_image_scan_counts_as_missing(watched):
    """Faille trouvée dans l'image en service : le contrôle a échoué, il ne compte pas."""
    set_runs(watched, {**SCAN_RUN, "conclusion": "failure"}, OLDER_RUN)
    watched.github[JOBS_URL] = {"jobs": [{"name": "build", "conclusion": "failure"}]}
    assert run("watch", "--once", server=watched) == 0
    assert "16.12.2026" in last_body(watched)


def test_no_successful_scan_among_the_last_ones(watched):
    set_runs(watched, {**SCAN_RUN, "conclusion": "cancelled"})
    watched.github[JOBS_URL] = {"jobs": []}
    assert run("watch", "--once", server=watched) == 0
    assert "Aucun contrôle de sécurité quotidien réussi parmi les dix derniers" in (
        last_body(watched)
    )


@pytest.mark.parametrize(
    "answer",
    [None, {"message": "API rate limit exceeded"}, {"workflow_runs": "?"}],
    ids=["injoignable", "limite", "illisible"],
)
def test_unreadable_github_creates_no_motif(watched, answer):
    watched.github[fildeau.SCAN_RUNS] = answer
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert any("mesure impossible pour la surveillance : scan" in m for m in watched.logs)


def test_github_is_read_at_most_once_an_hour(watched, server_root):
    ops = watcher(server_root, watched)
    for _ in range(5):
        ops.watch_once()
        watched.clock += 60
    assert watched.github_calls == [fildeau.SCAN_RUNS]
    watched.clock += fildeau.SCAN_REFRESH
    ops.watch_once()
    assert watched.github_calls == [fildeau.SCAN_RUNS] * 2


def test_unreadable_github_keeps_the_known_state_and_retries_sooner(watched, server_root):
    ops = watcher(server_root, watched)
    set_runs(watched, OLDER_RUN)
    assert ops.watch_once() == "alert"
    watched.github[fildeau.SCAN_RUNS] = None
    watched.clock += fildeau.SCAN_REFRESH
    # GitHub muet : l'alerte connue reste (ni effacée, ni inventée).
    assert ops.watch_once() == "alert"
    watched.clock += fildeau.SCAN_RETRY
    set_runs(watched, SCAN_RUN)
    assert ops.watch_once() == "ok"
    assert len(watched.github_calls) == 3


def test_missing_scan_is_seen_at_midnight_utc(watched, server_root):
    """Dernier contrôle le 17 au matin : rien le 18 à 23 h 59, alerte le 19 à minuit (UTC)."""
    set_runs(watched, {**SCAN_RUN, "created_at": "2026-12-17T03:30:00Z"})
    ops = watcher(server_root, watched)
    watched.wall = NOW + 14 * 3600 - 60  # 18.12, 23:59 UTC
    assert ops.watch_once() == "ok"
    watched.wall = NOW + 14 * 3600  # 19.12, 00:00 UTC
    assert ops.watch_once() == "alert"


# --- Ensemble ------------------------------------------------------------------------------


def test_several_motifs_go_in_one_signal(watched, server_root):
    set_disk(watched, server_root, 91.0)
    watched.certificate_end = NOW + 3 * DAY
    assert run("watch", "--once", server=watched) == 0
    body = last_body(watched)
    assert body.startswith("Fildeau, surveillance du serveur :\n- Disque")
    assert "- Certificat du site valable encore 3 jours" in body


def test_unreachable_application_sends_nothing_even_with_motifs(watched, server_root, capsys):
    """Rien ne part : le service externe alerte après 5 minutes sans signal (V1)."""
    watched.app_up = False
    set_disk(watched, server_root, 95.0)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == []
    assert result_line(capsys) == "RESULT watch down"


def test_unreadable_measures_create_no_motif_and_are_logged_once(watched, server_root):
    watched.disks = {}
    watched.certificate_end = None
    watched.fail["ps-services"] = 1
    watched.github[fildeau.SCAN_RUNS] = None
    ops = watcher(server_root, watched)
    for _ in range(3):
        assert ops.watch_once() == "ok"
        watched.clock += fildeau.SCAN_RETRY
    assert watched.notified == [APP_URL] * 3
    impossible = [message for message in watched.logs if "mesure impossible" in message]
    assert impossible == [
        "mesure impossible pour la surveillance : certificat, disque, erreurs, scan"
    ]


def test_lasting_alert_is_logged_once(watched, server_root):
    watched.stop_after_sleeps = 3
    watched.disks["/"] = (3, 88.0)
    assert run("watch", server=watched) == 143
    assert watched.notified == [FAIL_URL] * 4
    assert [message for message in watched.logs if "alerte envoyée" in message] == [
        "alerte envoyée : disque"
    ]


# --- Essai des motifs (D-122) --------------------------------------------------------------


def test_trial_sends_every_motif_marked_as_a_trial(watched, capsys):
    argv = ["watch", "--essai", "scan", "disque", "erreurs", "certificat"]
    assert run(*argv, server=watched) == 0
    assert watched.notified == [FAIL_URL]
    body = last_body(watched)
    assert body.startswith("ESSAI (aucune panne)")
    for text in (
        "Disque de ",
        "Certificat du site valable encore 60 jours (seuil d'essai : toujours).",
        "0 erreur du serveur sur les 5 dernières minutes (seuil d'essai : 0).",
        "Dernier contrôle de sécurité quotidien réussi le 18.12.2026 à 10:50",
    ):
        assert text in body
    assert result_line(capsys) == "RESULT watch essai disque,certificat,erreurs,scan accepted"


def test_trial_also_reports_a_real_alert(watched, server_root):
    watched.certificate_end = NOW + 2 * DAY
    assert run("watch", "--essai", "disque", server=watched) == 0
    body = last_body(watched)
    assert "seuil d'essai : 0 %" in body
    assert "valable encore 2 jours (alerte sous 14 jours)" in body


def test_refused_trial_fails(watched, capsys):
    watched.accepts = False
    assert run("watch", "--essai", "disque", server=watched) == fildeau.UNHEALTHY
    assert "RESULT watch failed step=watch" in capsys.readouterr().out
    assert any("signal d'essai refusé" in message for message in watched.logs)


def test_trial_with_an_unreadable_measure_sends_nothing(watched, capsys):
    watched.certificate_end = None
    assert run("watch", "--essai", "certificat", server=watched) == fildeau.UNHEALTHY
    assert watched.notified == []
    assert any("mesure indisponible : certificat" in message for message in watched.logs)


def test_trial_without_monitor_is_refused(server, capsys):
    assert run("watch", "--essai", "disque", server=server) == fildeau.REFUSED
    assert server.notified == []


@pytest.mark.parametrize(
    "argv", [["--essai"], ["--essai", "memoire"], ["--once", "--essai", "disque"]]
)
def test_trial_needs_known_motifs_alone(watched, argv):
    with pytest.raises(SystemExit):
        run("watch", *argv, server=watched)
    assert watched.notified == []


def test_unreadable_jobs_of_a_failed_run_make_the_scan_unknown(watched):
    set_runs(watched, {**SCAN_RUN, "conclusion": "failure"})
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert watched.github_calls == [fildeau.SCAN_RUNS, JOBS_URL]


def test_malformed_runs_are_ignored(watched):
    set_runs(
        watched,
        "?",
        {"id": "102", "created_at": "2026-12-18T09:00:00Z", "conclusion": "success"},
        {"id": 103, "created_at": "hier", "conclusion": "success"},
        {"id": 104, "created_at": "2026-12-18T09:00:00", "conclusion": "success"},
        {"id": 105, "created_at": None, "conclusion": "success"},
        OLDER_RUN,
    )
    assert run("watch", "--once", server=watched) == 0
    assert "16.12.2026" in last_body(watched)


def test_trial_of_the_scan_needs_github(watched):
    watched.github[fildeau.SCAN_RUNS] = None
    assert run("watch", "--essai", "scan", server=watched) == fildeau.UNHEALTHY
    assert watched.notified == []


def test_measures_readable_again_are_logged(watched, server_root):
    ops = watcher(server_root, watched)
    watched.certificate_end = None
    ops.watch_once()
    watched.certificate_end = NOW + 60 * DAY
    ops.watch_once()
    assert [message for message in watched.logs if "mesure" in message] == [
        "mesure impossible pour la surveillance : certificat",
        "mesures de la surveillance de nouveau lisibles",
    ]


def test_dates_are_shown_in_swiss_time_or_utc(monkeypatch):
    assert fildeau.swiss_text(NOW) == "18.12.2026 à 11:00"

    def missing(_name):
        raise fildeau.zoneinfo.ZoneInfoNotFoundError("absent")

    monkeypatch.setattr(fildeau.zoneinfo, "ZoneInfo", missing)
    assert fildeau.swiss_text(NOW) == "18.12.2026 à 10:00"


def test_unreadable_application_log_creates_no_motif(watched):
    watched.container_logs = {}
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert any("mesure impossible pour la surveillance : erreurs" in m for m in watched.logs)


# --- Domaine à plusieurs noms (revue R10, T038) ----------------------------------------------

# Nouveau nom d'abord, ancien gardé ensuite (runbook, « Domaine du client ») ; noms fictifs.
NEW_NAME, OLD_NAME = "nouveau.exemple.test", "fildeau.exemple.test"


@pytest.fixture
def two_names(watched, server_root):
    write_env(server_root, FILDEAU_DOMAIN=f"{NEW_NAME}, {OLD_NAME}")
    return watched


@pytest.mark.parametrize("value", [f"{NEW_NAME}, {OLD_NAME}", f"{NEW_NAME},{OLD_NAME}",
                                   f"{NEW_NAME} {OLD_NAME}"])  # fmt: skip
def test_two_names_probe_the_first_and_check_each_certificate(watched, server_root, value, capsys):
    """Noms séparés par des virgules ou des espaces, comme les adresses d'un site Caddy."""
    write_env(server_root, FILDEAU_DOMAIN=value)
    assert run("watch", "--once", server=watched) == 0
    assert watched.probes == [f"https://{NEW_NAME}/healthz"]
    assert watched.certificate_hosts == [NEW_NAME, OLD_NAME]
    assert watched.notified == [APP_URL]
    assert result_line(capsys) == "RESULT watch ok"


@pytest.mark.parametrize(("failing", "rank"), [(NEW_NAME, 1), (OLD_NAME, 2)])
def test_alert_names_the_failing_name_by_its_rank(two_names, failing, rank, capsys):
    """Le signal part chez le service d'alerte : le rang dans FILDEAU_DOMAIN, jamais le nom."""
    two_names.certificate_ends[failing] = NOW + 3 * DAY
    assert run("watch", "--once", server=two_names) == 0
    assert two_names.notified == [FAIL_URL]
    body = last_body(two_names)
    assert (
        f"Certificat du nom {rank} du site (FILDEAU_DOMAIN) valable encore 3 jours "
        "(alerte sous 14 jours) : le renouvellement automatique ne se fait plus."
    ) in body
    assert f"nom {3 - rank} " not in body
    assert NEW_NAME not in body
    assert OLD_NAME not in body


def test_unreadable_certificate_of_one_name_is_an_alert(two_names):
    """La sonde ne vise que le premier nom : un autre nom sans HTTPS ne se verrait pas."""
    two_names.certificate_ends[OLD_NAME] = None
    assert run("watch", "--once", server=two_names) == 0
    assert two_names.notified == [FAIL_URL]
    assert (
        "Certificat du nom 2 du site (FILDEAU_DOMAIN) illisible : ce nom ne répond pas en HTTPS."
    ) in last_body(two_names)


def test_no_readable_certificate_is_an_unreadable_measure(two_names):
    two_names.certificate_end = None
    assert run("watch", "--once", server=two_names) == 0
    assert two_names.notified == [APP_URL]
    assert any(
        "mesure impossible" in message and "certificat" in message for message in two_names.logs
    )


def test_trial_with_two_names_measures_each(two_names):
    assert run("watch", "--essai", "certificat", server=two_names) == 0
    body = last_body(two_names)
    assert (
        "Certificats du site (FILDEAU_DOMAIN) : nom 1 valable encore 60 jours, nom 2 valable "
        "encore 60 jours (seuil d'essai : toujours)."
    ) in body
    assert NEW_NAME not in body
