"""Notifications sur le serveur (spec 004, contracts/routes.md) : clés des notifications web
(fildeau push-setup), passe de la minute (fildeau notifications-tick), motif « notifications »
de la surveillance et minuteur systemd. Serveur simulé ; clés fictives, jamais réelles.
"""

import stat
from pathlib import Path

import pytest

from tests.ops.fakes import (
    DIGEST_A,
    NOW,
    PUSH_PRIVATE,
    PUSH_PUBLIC,
    fildeau,
    result_line,
    run,
    state,
)
from tests.ops.test_watch import APP_URL, set_monitor

fcntl = pytest.importorskip("fcntl", reason="commande fildeau : serveur Linux seulement")

FAIL_URL = APP_URL + "/fail"
COMPOSE_BASE = 8  # docker compose --project-name … --file … --env-file …


def calls_of(server, operation: str) -> list[list[str]]:
    return [call for call, op in zip(server.calls, server.ops, strict=True) if op == operation]


def assert_keys_never_shown(server, capsys) -> None:
    """Ni dans la sortie, ni au journal, ni dans un argument, ni dans un environnement."""
    captured = capsys.readouterr()
    seen = [captured.out, captured.err, *server.logs, *(" ".join(call) for call in server.calls)]
    seen += [" ".join(env.values()) for env in server.envs if env]
    for text in seen:
        assert PUSH_PRIVATE not in text and PUSH_PUBLIC not in text


def hold_operation_lock(root: Path):
    handle = open(root / "state" / "lock", "a", encoding="utf-8")  # noqa: SIM115
    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return handle


# --- Clés des notifications web : push-setup -------------------------------------------------


def test_push_setup_creates_the_keys_and_shows_none(in_service, server_root, capsys):
    assert run("push-setup", server=in_service) == 0
    line = capsys.readouterr().out.strip().splitlines()[-1]
    assert line.startswith("RESULT push-setup created durations=keys=")
    (created,) = calls_of(in_service, "push-keys")
    (checked,) = calls_of(in_service, "push-check")
    # Créées par l'application en service (exec : rien au journal du conteneur, R10) ;
    # contrôlées par un nouveau conteneur, qui lit config/push.env lui-même (R16).
    assert created[COMPOSE_BASE:] == ["exec", "-T", "app", "python", "manage.py", "push_keys"]
    assert checked[COMPOSE_BASE:] == [
        "run", "--rm", "--no-deps", "-T", "app", "python", "manage.py", "push_keys", "--check",
    ]  # fmt: skip
    assert in_service.ops.index("push-keys") < in_service.ops.index("push-check")
    assert set(in_service.images_for("push-keys")) == {fildeau.image_ref(DIGEST_A)}
    saved = server_root / "config" / "push.env"
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    assert fildeau.read_env(saved) == {
        "FILDEAU_PUSH_PUBLIC_KEY": PUSH_PUBLIC,
        "FILDEAU_PUSH_PRIVATE_KEY": PUSH_PRIVATE,
    }
    assert any("servies à la prochaine mise en ligne" in log for log in in_service.logs)
    assert_keys_never_shown(in_service, capsys)


def test_push_setup_never_replaces_existing_keys(in_service, server_root, capsys):
    saved = server_root / "config" / "push.env"
    saved.write_text("FILDEAU_PUSH_PUBLIC_KEY=ancienne\n", encoding="utf-8")
    assert run("push-setup", server=in_service) == fildeau.REFUSED
    assert saved.read_text(encoding="utf-8") == "FILDEAU_PUSH_PUBLIC_KEY=ancienne\n"
    assert not calls_of(in_service, "push-keys")
    assert any("rendraient muets les appareils" in log for log in in_service.logs)


def test_push_setup_waits_for_a_running_operation(in_service, server_root, capsys):
    with hold_operation_lock(server_root):
        assert run("push-setup", server=in_service) == fildeau.REFUSED
    assert not calls_of(in_service, "push-keys")
    assert not (server_root / "config" / "push.env").exists()


def test_push_setup_needs_a_version_in_service(server, server_root):
    assert run("push-setup", server=server) == fildeau.REFUSED
    assert not calls_of(server, "push-keys")


@pytest.mark.parametrize(
    "answer",
    [
        (1, "", "Unknown command: 'push_keys'"),
        (0, f"FILDEAU_PUSH_PUBLIC_KEY={PUSH_PUBLIC}\n", ""),
        (0, f"FILDEAU_PUSH_PUBLIC_KEY={PUSH_PUBLIC}\nFILDEAU_PUSH_PRIVATE_KEY=court\n", ""),
        (0, f"AUTRE={PUSH_PUBLIC}\nFILDEAU_PUSH_PRIVATE_KEY={PUSH_PRIVATE}\n", ""),
    ],
    ids=["commande-absente", "une-ligne", "valeur-courte", "autre-nom"],
)
def test_unexpected_keys_are_not_saved_nor_shown(in_service, server_root, capsys, answer):
    in_service.push_answers = [answer]
    assert run("push-setup", server=in_service) == fildeau.NOTIFICATIONS_FAILED
    assert result_line(capsys) == "RESULT push-setup failed step=keys durations=keys=1"
    assert not (server_root / "config" / "push.env").exists()
    assert not calls_of(in_service, "push-check")
    assert any("clés non créées" in log for log in in_service.logs)
    assert_keys_never_shown(in_service, capsys)


def test_keys_a_new_container_cannot_read_are_not_kept(in_service, server_root, capsys):
    """Docker Compose trop ancien (env_file facultatif) : rien n'est gardé, push-setup se
    relance après la mise à jour (R16)."""
    in_service.check_answers = [(1, "RESULT push keys missing\n", "")]
    assert run("push-setup", server=in_service) == fildeau.NOTIFICATIONS_FAILED
    assert result_line(capsys).startswith("RESULT push-setup failed step=check")
    assert not (server_root / "config" / "push.env").exists()
    assert any("Docker Compose 2.24" in log for log in in_service.logs)
    assert_keys_never_shown(in_service, capsys)
    assert run("push-setup", server=in_service) == 0


def test_interrupted_check_keeps_no_key(in_service, server_root, capsys):
    in_service.raise_on["push-check"] = fildeau.Interrupted(fildeau.INTERRUPTED, "arrêt simulé")
    assert run("push-setup", server=in_service) == fildeau.INTERRUPTED
    assert not (server_root / "config" / "push.env").exists()


# --- Passe de la minute : notifications-tick ------------------------------------------------


def test_tick_runs_one_pass_and_notes_its_time(in_service, server_root, capsys):
    assert run("notifications-tick", server=in_service) == 0
    assert result_line(capsys) == "RESULT notifications-tick ok alerts=0 pushed=0 failed=0"
    (call,) = calls_of(in_service, "notifications")
    assert call[COMPOSE_BASE:] == [
        "run", "--rm", "--no-deps", "-T", "app", "python", "manage.py", "notifications_tick",
    ]  # fmt: skip
    assert in_service.images_for("notifications") == [fildeau.image_ref(DIGEST_A)]
    assert state(server_root, fildeau.TICK_STATE) == f"{NOW:.0f}"


def test_tick_relays_the_numbers_only(in_service, capsys):
    in_service.tick_answers = [
        (0, "Avertissement quelconque\nRESULT notifications alerts=2 pushed=3 failed=1\n", "")
    ]
    assert run("notifications-tick", server=in_service) == 0
    assert result_line(capsys) == "RESULT notifications-tick ok alerts=2 pushed=3 failed=1"
    assert not any("Avertissement" in log for log in in_service.logs)


def test_tick_also_runs_during_a_backup_or_a_deploy(in_service, server_root, capsys):
    """R13 : l'alerte au bureau n'attend pas la fin d'une sauvegarde ou d'une mise en ligne."""
    with hold_operation_lock(server_root):
        assert run("notifications-tick", server=in_service) == 0
    assert result_line(capsys).startswith("RESULT notifications-tick ok")


def test_tick_waits_while_the_maintenance_page_is_up(in_service, server_root, capsys):
    """Migration incompatible : la comparaison des empreintes ne supporte aucune écriture."""
    (server_root / "state" / "switch" / fildeau.SWITCH_MAINTENANCE).write_text("", "utf-8")
    assert run("notifications-tick", server=in_service) == 0
    assert result_line(capsys) == "RESULT notifications-tick skipped"
    assert not calls_of(in_service, "notifications")
    assert state(server_root, fildeau.TICK_STATE) == f"{NOW:.0f}"


def test_an_older_version_in_service_has_no_pass(in_service, server_root, capsys):
    """Retour arrière avant le lot F2 : la commande n'existe pas, rien n'est en panne."""
    in_service.tick_answers = [(1, "", f"{fildeau.TICK_UNKNOWN}\nType 'manage.py help' for usage.")]
    assert run("notifications-tick", server=in_service) == 0
    assert result_line(capsys) == "RESULT notifications-tick absent"
    assert state(server_root, fildeau.TICK_STATE) == f"{NOW:.0f}"


@pytest.mark.parametrize(
    "answer",
    [(1, "Traceback : texte secret\n", "erreur secrète"), (0, "rien de lisible\n", "")],
    ids=["echec", "sans-ligne-result"],
)
def test_failed_tick_says_its_code_only_and_is_not_noted(in_service, server_root, capsys, answer):
    in_service.tick_answers = [answer]
    assert run("notifications-tick", server=in_service) == fildeau.NOTIFICATIONS_FAILED
    assert result_line(capsys).startswith("RESULT notifications-tick failed")
    assert any(
        f"passe des notifications en échec : code={answer[0]}" in log for log in in_service.logs
    )
    assert not any("secr" in log or "lisible" in log for log in in_service.logs)
    assert state(server_root, fildeau.TICK_STATE) is None


def test_tick_needs_a_version_in_service(server, server_root):
    assert run("notifications-tick", server=server) == fildeau.REFUSED
    assert state(server_root, fildeau.TICK_STATE) is None


def test_rehearsal_containers_never_get_the_keys(in_service, server_root, tmp_path):
    """Une répétition (base temporaire, docker run) ne lit pas config/push.env : rien n'en
    part vers les appareils (R16)."""
    (server_root / "config" / "push.env").write_text(
        f"FILDEAU_PUSH_PRIVATE_KEY={PUSH_PRIVATE}\n", encoding="utf-8"
    )
    ops = fildeau.Ops(server_root, in_service)
    options = ops.temporary_app_options(fildeau.TemporaryDatabase("base", "fictif"), tmp_path)
    env_file = Path(options[options.index("--env-file") + 1])
    assert not any(name.startswith("FILDEAU_PUSH") for name in fildeau.read_env(env_file))
    assert "push.env" not in " ".join(options)


# --- Motif « notifications » de la surveillance (R14) ----------------------------------------


@pytest.fixture
def watched(server, server_root):
    set_monitor(server_root, MONITOR_APP_URL=APP_URL)
    return server


def note_pass(server_root: Path, minutes_ago: float) -> None:
    (server_root / "state").mkdir(exist_ok=True)
    (server_root / "state" / fildeau.TICK_STATE).write_text(
        f"{NOW - minutes_ago * 60:.0f}\n", encoding="utf-8"
    )


def test_pass_older_than_ten_minutes_sends_the_alert(watched, server_root, capsys):
    note_pass(server_root, 11)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [FAIL_URL]
    assert (
        "Dernière passe des notifications il y a 11 minutes (alerte après 10 minutes) : "
        "l'alerte au bureau des urgences sans réponse ne part plus."
    ) in (watched.bodies[-1] or "")
    assert result_line(capsys) == "RESULT watch alert"
    assert any("alerte envoyée : notifications" in log for log in watched.logs)


def test_recent_pass_is_no_alert(watched, server_root, capsys):
    note_pass(server_root, 9)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert result_line(capsys) == "RESULT watch ok"


def test_timer_that_never_ran_is_no_alert_and_no_noise(watched, capsys):
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert not any("mesure impossible" in log for log in watched.logs)


def test_unreadable_time_is_no_alert_and_is_logged(watched, server_root):
    (server_root / "state").mkdir(exist_ok=True)
    (server_root / "state" / fildeau.TICK_STATE).write_text("illisible\n", encoding="utf-8")
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert "mesure impossible pour la surveillance : notifications" in watched.logs


def test_a_pass_then_a_stopped_timer(watched, in_service, server_root, capsys):
    assert run("notifications-tick", server=in_service) == 0
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified[-1] == APP_URL
    watched.wall = NOW + 11 * 60
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified[-1] == FAIL_URL


def test_trial_of_the_notifications_motif(watched, server_root, capsys):
    note_pass(server_root, 1)
    assert run("watch", "--essai", "notifications", server=watched) == 0
    body = watched.bodies[-1] or ""
    assert body.startswith("ESSAI (aucune panne)")
    assert "Dernière passe des notifications il y a 1 minute (seuil d'essai : toujours)." in body
    assert result_line(capsys) == "RESULT watch essai notifications accepted"


def test_trial_before_any_pass_is_impossible(watched, capsys):
    assert run("watch", "--essai", "notifications", server=watched) == fildeau.UNHEALTHY
    assert watched.notified == []


# --- Contrôle des retards des chantiers dans la passe (lot F5, D-273) ------------------------

URGENTS = "RESULT notifications alerts=1 pushed=1 failed=0\n"
LATE_ERROR = "CommandError: contrôle des retards des chantiers en échec"


def note_check(server_root: Path, minutes_ago: float) -> None:
    (server_root / "state").mkdir(exist_ok=True)
    (server_root / "state" / fildeau.WORKSITES_STATE).write_text(
        f"{NOW - minutes_ago * 60:.0f}\n", encoding="utf-8"
    )


@pytest.mark.parametrize(
    "out",
    [URGENTS, URGENTS + "RESULT worksites late=2 pushed=2 failed=0\n"],
    ids=["version-sans-chantiers", "avec-chantiers"],
)
def test_each_pass_in_code_0_notes_the_late_check(in_service, server_root, capsys, out):
    in_service.tick_answers = [(0, out, "")]
    assert run("notifications-tick", server=in_service) == 0
    assert result_line(capsys) == "RESULT notifications-tick ok alerts=1 pushed=1 failed=0"
    assert state(server_root, fildeau.TICK_STATE) == f"{NOW:.0f}"
    assert state(server_root, fildeau.WORKSITES_STATE) == f"{NOW:.0f}"


def test_a_failed_late_check_keeps_the_urgent_pass(in_service, server_root, capsys):
    """Code 3 avec la ligne des urgences : passe des urgences notée, contrôle des retards non."""
    note_check(server_root, 3)
    in_service.tick_answers = [(3, URGENTS, LATE_ERROR)]
    assert run("notifications-tick", server=in_service) == 0
    assert result_line(capsys) == (
        "RESULT notifications-tick ok alerts=1 pushed=1 failed=0 late=failed"
    )
    assert state(server_root, fildeau.TICK_STATE) == f"{NOW:.0f}"
    assert state(server_root, fildeau.WORKSITES_STATE) == f"{NOW - 180:.0f}"
    assert "contrôle des retards en échec : code=3" in in_service.logs
    assert not any("CommandError" in log for log in in_service.logs)


def test_a_late_check_failing_from_the_start_is_still_watched(in_service, server_root, capsys):
    """Sans heure notée (premier passage en code 3) : créée, pour que l'alerte parte."""
    in_service.tick_answers = [(3, URGENTS, LATE_ERROR)]
    assert run("notifications-tick", server=in_service) == 0
    assert state(server_root, fildeau.WORKSITES_STATE) == f"{NOW:.0f}"


@pytest.mark.parametrize(
    "answer", [(3, "rien de lisible\n", LATE_ERROR), (4, URGENTS, "")], ids=["3-sans-ligne", "4"]
)
def test_any_other_failure_is_a_failed_pass(in_service, server_root, capsys, answer):
    in_service.tick_answers = [answer]
    assert run("notifications-tick", server=in_service) == fildeau.NOTIFICATIONS_FAILED
    assert state(server_root, fildeau.TICK_STATE) is None
    assert state(server_root, fildeau.WORKSITES_STATE) is None


def test_skipped_or_absent_passes_note_both_times(in_service, server_root, capsys):
    (server_root / "state" / "switch" / fildeau.SWITCH_MAINTENANCE).write_text("", "utf-8")
    assert run("notifications-tick", server=in_service) == 0
    assert state(server_root, fildeau.WORKSITES_STATE) == f"{NOW:.0f}"


def test_late_check_older_than_ten_minutes_sends_the_alert(watched, server_root, capsys):
    note_pass(server_root, 1)
    note_check(server_root, 11)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [FAIL_URL]
    body = watched.bodies[-1] or ""
    assert (
        "Dernier contrôle des retards des chantiers il y a 11 minutes (alerte après 10 minutes) "
        ": le contrôle des retards des chantiers ne tourne plus ; les alertes d'urgence partent."
    ) in body
    assert "Dernière passe des notifications" not in body
    assert any("alerte envoyée : chantiers" in log for log in watched.logs)


def test_recent_late_check_is_no_alert(watched, server_root, capsys):
    note_pass(server_root, 1)
    note_check(server_root, 9)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]


def test_late_check_that_never_ran_is_no_alert_and_no_noise(watched, server_root, capsys):
    note_pass(server_root, 1)
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert not any("mesure impossible" in log for log in watched.logs)


def test_a_stopped_timer_is_the_notifications_motif_only(watched, server_root, capsys):
    """Minuteur arrêté : rien ne tourne ; le motif « notifications » le dit, sans une phrase
    « les alertes d'urgence partent » qui serait fausse."""
    note_pass(server_root, 11)
    note_check(server_root, 11)
    assert run("watch", "--once", server=watched) == 0
    body = watched.bodies[-1] or ""
    assert "Dernière passe des notifications il y a 11 minutes" in body
    assert "contrôle des retards" not in body


def test_unreadable_late_check_time_is_no_alert_and_is_logged(watched, server_root):
    note_pass(server_root, 1)
    (server_root / "state" / fildeau.WORKSITES_STATE).write_text("illisible\n", encoding="utf-8")
    assert run("watch", "--once", server=watched) == 0
    assert watched.notified == [APP_URL]
    assert "mesure impossible pour la surveillance : chantiers" in watched.logs


def test_trial_of_the_worksites_motif(watched, server_root, capsys):
    note_pass(server_root, 1)
    note_check(server_root, 1)
    assert run("watch", "--essai", "chantiers", server=watched) == 0
    body = watched.bodies[-1] or ""
    assert body.startswith("ESSAI (aucune panne)")
    assert (
        "Dernier contrôle des retards des chantiers il y a 1 minute (seuil d'essai : toujours)."
    ) in body
    assert result_line(capsys) == "RESULT watch essai chantiers accepted"


def test_trial_before_any_late_check_is_impossible(watched, capsys):
    assert run("watch", "--essai", "chantiers", server=watched) == fildeau.UNHEALTHY
    assert watched.notified == []


# --- Minuteur et étape files ----------------------------------------------------------------


def test_timer_runs_the_pass_every_minute_under_deploy():
    from tests.ops.test_compose_contract import text

    timer = text("systemd", "fildeau-notifications.timer")
    assert "OnCalendar=*-*-* *:*:00" in timer and "WantedBy=timers.target" in timer
    assert "Persistent=false" in timer
    unit = text("systemd", "fildeau-notifications.service")
    assert "ExecStart=/srv/fildeau/bin/fildeau notifications-tick\n" in unit
    assert "Type=oneshot" in unit and "User=deploy" in unit and "TimeoutStartSec=50s" in unit
    assert "SyslogIdentifier=fildeau" in unit
    bootstrap = text("server", "bootstrap.sh")
    assert "fildeau-intake.timer fildeau-notifications.timer" in bootstrap
    # Lot F14 : le passage des entretiens est activé avec les autres minuteurs (R8).
    assert "fildeau-notifications.timer fildeau-recurring.timer" in bootstrap
    # Étape files refusée avant toute copie si Docker Compose ne sait pas lire un env_file
    # facultatif (compose.yaml, R16).
    check = bootstrap.index("compose_supports_optional_env_file \\")
    assert check < bootstrap.index('copy_file 0640 "root:$DEPLOY_USER" "$src/compose.yaml"')
