"""Commandes fildeau deploy et rollback (T048, D-071) : docker simulé, aucun conteneur lancé.

Sans interruption (ADR-0004) : sauvegarde vérifiée application en marche, répétition sur la
copie de la base, migration compatible pendant que l'ancienne version sert, puis remplacement
progressif par la copie app-next. Migration incompatible : --maintenance, hors des heures de
travail.
"""

import fcntl
import os
import signal
from datetime import datetime
from itertools import pairwise

import pytest

from tests.ops.fakes import (
    DIGEST_A,
    DIGEST_B,
    DIGEST_C,
    MANIFEST,
    NEXT,
    OFF_HOURS,
    SWISS,
    WORKING_HOURS,
    assert_in_order,
    changed,
    fildeau,
    result_line,
    run,
    state,
)

OLD = fildeau.image_ref(DIGEST_A)
NEW = fildeau.image_ref(DIGEST_B)
PREVIOUS = fildeau.image_ref(DIGEST_C)
INCOMPATIBLE = {
    "pending": ["interventions.0042_remove_note"],
    "incompatible": ["interventions.0042_remove_note : supprime interventions.note"],
}


def switch(root, name):
    return root / "state" / "switch" / name


def set_previous(server, root, digest=DIGEST_C):
    (root / "state" / "previous").write_text(digest + "\n", encoding="utf-8")
    server.local_images.add(digest)


# --- Déploiement sans interruption ---------------------------------------------------------


def test_deploy_replaces_the_version_without_interruption(in_service, server_root, capsys):
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert_in_order(
        in_service.ops,
        [
            "pull", "up-services", "ps-caddy", "inspect-caddy",
            # Sauvegarde vérifiée, application en marche : empreinte des fichiers, dump, base
            # temporaire et manifeste de ses tables, instantané, fichiers inchangés, relecture.
            "fingerprint", "dump", "check-dump", "temp-db", "temp-restore", "temp-fingerprint",
            "restic-backup", "fingerprint", "restic-ls", "restic-dump", "check-dump",
            "restic-forget",
            # Répétition sur cette copie : compatibilité, empreintes autour de migrate.
            "temp-pending", "temp-fingerprint", "temp-migrate", "temp-fingerprint", "temp-stop",
            # Vraie base migrée pendant que l'ancienne version sert, puis bascule.
            "migrate", "up-next", "health-next", "stop-app", "up-app", "health", "stop-next",
        ],
    )  # fmt: skip
    # Jamais de maintenance : ni arrêt des deux versions, ni page de maintenance.
    assert "stop-both" not in in_service.ops
    assert all("maintenance" not in switches for switches in in_service.switches)
    # L'ancienne version ne s'arrête qu'une fois la nouvelle saine dans app-next.
    assert in_service.index("stop-app") > in_service.index("health-next")
    # Une seule copie de la base, fermée avant de toucher la vraie base.
    assert in_service.ops.count("temp-db") == 1
    assert in_service.index("temp-stop") < in_service.index("migrate")
    # Ancienne image pour la sauvegarde ; nouvelle pour la répétition, la migration, la bascule.
    assert set(in_service.images_for("dump")) == {OLD}
    assert NEW in in_service.call_for("temp-pending")
    assert NEW in in_service.call_for("temp-migrate")
    assert in_service.images_for("migrate") == [NEW]
    assert in_service.images_for("up-next") == [NEW]
    assert in_service.images_for("up-app") == [NEW]
    # Base et Caddy jamais recréés par un déploiement.
    (services,) = in_service.calls_for("up-services")
    assert "--no-recreate" in services
    assert in_service.running == {"app": NEW, NEXT: None}
    assert not list((server_root / "state" / "switch").iterdir())
    line = result_line(capsys)
    assert line.startswith(f"RESULT deploy ok {DIGEST_B} backup=snap1 files=inconnue durations=")
    for step in ("pull", "services", "backup", "rehearsal", "migrate", "switch"):
        assert f"{step}=" in line
    assert state(server_root, "current") == DIGEST_B
    assert state(server_root, "previous") == DIGEST_A
    assert state(server_root, "rollback-blocked") is None
    assert list((server_root / "restore-test").iterdir()) == []


def test_requests_move_to_app_next_only_once_it_is_healthy(in_service):
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert in_service.switches_at("health-next") == [frozenset()]
    assert in_service.switches_at("stop-app") == [frozenset({"next"})]
    assert in_service.switches_at("up-app") == [frozenset({"next"})]
    assert in_service.switches_at("health") == [frozenset({"next"})]
    assert in_service.switches_at("stop-next") == [frozenset()]
    # Délai avant chaque arrêt : les requêtes déjà aiguillées partent d'abord.
    ops, drain = in_service.ops, fildeau.DRAIN_DELAY
    assert in_service.slept_between(ops.index("health-next"), ops.index("stop-app")) >= drain
    assert in_service.slept_between(ops.index("health"), ops.index("stop-next")) >= drain


def test_rehearsal_runs_on_the_copy_restored_from_the_backup(in_service):
    assert run("deploy", DIGEST_B, server=in_service) == 0
    rehearsal = in_service.call_for("temp-migrate")
    network = rehearsal[rehearsal.index("--network") + 1]
    assert network.startswith("fildeau-temp-")
    assert rehearsal[-3:] == ["manage.py", "migrate", "--noinput"]
    # Même base temporaire que celle dont la sauvegarde a tiré son manifeste.
    backup_check = in_service.call_for("temp-fingerprint")
    assert backup_check[backup_check.index("--network") + 1] == network


def test_compatible_pending_migrations_are_applied_while_the_old_version_serves(in_service):
    in_service.pending_report = {"pending": ["interventions.0042_add_note"], "incompatible": []}
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert "migrations en attente : 1" in in_service.logs
    migrate = in_service.index("migrate")
    assert migrate < in_service.index("up-next") < in_service.index("stop-app")


def test_deploy_without_maintenance_runs_at_any_time(in_service, server_root):
    in_service.local_now = WORKING_HOURS
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert state(server_root, "current") == DIGEST_B


def test_first_deploy_records_the_version(server, server_root, capsys):
    # Rien en service : aucune heure de travail à respecter.
    server.local_now = WORKING_HOURS
    assert run("deploy", DIGEST_A, server=server) == 0
    assert server.running["app"] == fildeau.image_ref(DIGEST_A)
    assert not switch(server_root, "maintenance").exists()
    assert state(server_root, "current") == DIGEST_A
    assert state(server_root, "previous") is None
    assert result_line(capsys).startswith(f"RESULT deploy ok {DIGEST_A}")


def test_redeploying_the_version_in_service_keeps_the_previous_one(in_service, server_root):
    set_previous(in_service, server_root)
    assert run("deploy", DIGEST_A, server=in_service) == 0
    assert state(server_root, "current") == DIGEST_A
    assert state(server_root, "previous") == DIGEST_C


# --- Refus avant tout changement -----------------------------------------------------------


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


def bind(root, name: str, destination: str) -> dict:
    """Montage de l'hôte comme docker inspect le donne : source absolue sous la racine."""
    return {"Type": "bind", "Source": f"{root}/{name}", "Destination": destination}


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
        [bind(server_root, "data/postgres", "/var/lib/postgresql")],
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
        [bind(server_root, "data/postgres", "/var/lib/postgresql")],
        [bind(server_root, "data/media", "/data/media"), TMP_VOLUME],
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
    assert {"up-next", "stop-app"}.isdisjoint(in_service.ops)
    assert in_service.running == {"app": OLD, NEXT: None}
    assert state(server_root, "current") == DIGEST_A


@pytest.mark.parametrize("mounts", [["/etc/caddy/Caddyfile", "/data", "/config"], None])
def test_caddy_that_cannot_switch_is_refused(in_service, server_root, capsys, mounts):
    """Caddy pas encore recréé avec l'aiguillage (étape files seule) : refus, rien ne bouge."""
    in_service.caddy_mounts = mounts
    assert run("deploy", DIGEST_B, server=in_service) == 2
    assert "fingerprint" not in in_service.ops
    assert in_service.running == {"app": OLD, NEXT: None}
    assert "RESULT deploy failed step=services" in capsys.readouterr().out
    assert any("fildeau compose up --detach caddy" in message for message in in_service.logs)


@pytest.mark.parametrize("argv", [("deploy", DIGEST_B), ("rollback",)])
def test_maintenance_page_left_on_refuses_operations_without_the_option(
    in_service, server_root, argv
):
    set_previous(in_service, server_root)
    switch(server_root, "maintenance").write_text("", encoding="utf-8")
    assert run(*argv, server=in_service) == 2
    assert "fingerprint" not in in_service.ops
    assert switch(server_root, "maintenance").exists()


def test_unfinished_switch_is_undone_before_deploying(in_service, server_root):
    """Arrêt brutal pendant une bascule : la version en service reprend seule d'abord."""
    switch(server_root, "next").write_text("", encoding="utf-8")
    in_service.running[NEXT] = OLD
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert any("bascule précédente inachevée" in message for message in in_service.logs)
    assert in_service.index("stop-next") < in_service.index("fingerprint")
    assert in_service.running == {"app": NEW, NEXT: None}


# --- Échecs : la version en service continue de servir -------------------------------------


def test_failed_rehearsal_leaves_the_service_running(in_service, server_root, capsys):
    in_service.fail["temp-migrate"] = 1
    assert run("deploy", DIGEST_B, server=in_service) == 5
    assert {"migrate", "up-next", "stop-app", "up-app"}.isdisjoint(in_service.ops)
    # Base temporaire et dossier de travail nettoyés.
    assert "temp-stop" in in_service.ops
    assert "network-rm" in in_service.ops
    assert list((server_root / "restore-test").iterdir()) == []
    assert in_service.running == {"app": OLD, NEXT: None}
    assert state(server_root, "current") == DIGEST_A
    assert "RESULT deploy failed step=rehearsal" in capsys.readouterr().out


@pytest.mark.parametrize("report", [INCOMPATIBLE, None])
def test_incompatible_migration_needs_the_maintenance_option(
    in_service, server_root, capsys, report
):
    """D-071 : migration incompatible, ou image qui ne sait pas le dire : --maintenance."""
    in_service.pending_report = report
    assert run("deploy", DIGEST_B, server=in_service) == 10
    assert {"temp-migrate", "migrate", "up-next", "stop-app"}.isdisjoint(in_service.ops)
    assert in_service.running == {"app": OLD, NEXT: None}
    assert state(server_root, "current") == DIGEST_A
    assert "RESULT deploy failed step=rehearsal" in capsys.readouterr().out
    assert any("--maintenance" in message for message in in_service.logs)


def test_data_lost_in_the_rehearsal_stops_before_the_real_migration(
    in_service, server_root, capsys
):
    in_service.temp_manifests = [MANIFEST, MANIFEST, changed(MANIFEST, core_auditentry=4)]
    assert run("deploy", DIGEST_B, server=in_service) == 7
    assert "migrate" not in in_service.ops
    assert in_service.running == {"app": OLD, NEXT: None}
    assert state(server_root, "current") == DIGEST_A
    assert any("core_auditentry : 5 ligne(s) avant, 4 après" in log for log in in_service.logs)
    assert "RESULT deploy failed step=rehearsal" in capsys.readouterr().out


def test_new_table_from_a_migration_is_accepted(in_service, server_root):
    in_service.temp_manifests = [MANIFEST, MANIFEST, changed(MANIFEST, interventions_visit=0)]
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert state(server_root, "current") == DIGEST_B


@pytest.mark.parametrize(
    ("operation", "code", "step"),
    [("up-services", 8, "services"), ("restic-backup", 6, "backup"), ("migrate", 7, "migrate")],
)
def test_failure_before_the_switch_leaves_the_version_in_service(
    in_service, server_root, capsys, operation, code, step
):
    in_service.fail[operation] = 1
    assert run("deploy", DIGEST_B, server=in_service) == code
    assert {"up-next", "stop-app", "up-app"}.isdisjoint(in_service.ops)
    assert in_service.running == {"app": OLD, NEXT: None}
    assert state(server_root, "current") == DIGEST_A
    assert state(server_root, "previous") is None
    assert f"RESULT deploy failed step={step}" in capsys.readouterr().out


def test_unhealthy_new_version_never_receives_requests(in_service, server_root, capsys):
    in_service.unhealthy_digests = {DIGEST_B}
    assert run("deploy", DIGEST_B, server=in_service) == 8
    assert {"stop-app", "up-app"}.isdisjoint(in_service.ops)
    assert all("next" not in switches for switches in in_service.switches)
    assert in_service.running == {"app": OLD, NEXT: None}
    assert state(server_root, "current") == DIGEST_A  # lacune 10
    assert state(server_root, "previous") is None
    assert "RESULT deploy failed step=switch" in capsys.readouterr().out


def test_failure_after_the_old_version_stopped_puts_it_back(in_service, server_root, capsys):
    in_service.fail_calls["up-app"] = [1]
    assert run("deploy", DIGEST_B, server=in_service) == 8
    # app recréée avec la nouvelle version : échec ; ancienne version remise, puis aiguillage
    # retiré et app-next arrêtée.
    assert in_service.images_for("up-app") == [NEW, OLD]
    assert in_service.running == {"app": OLD, NEXT: None}
    assert in_service.switches_at("stop-next")[-1] == frozenset()
    assert not switch(server_root, "next").exists()
    assert state(server_root, "current") == DIGEST_A
    assert "RESULT deploy failed step=switch" in capsys.readouterr().out


def test_unhealthy_first_deploy_stays_in_maintenance(server, server_root):
    """Lacune 9 : sans version précédente, Caddy sert la page de maintenance."""
    server.unhealthy = True
    assert run("deploy", DIGEST_A, server=server) == 8
    assert switch(server_root, "maintenance").exists()
    assert state(server_root, "current") is None


def test_stop_signal_during_the_migration_leaves_the_version_in_service(
    in_service, server_root, capsys
):
    in_service.raise_on["migrate"] = fildeau.Interrupted(fildeau.INTERRUPTED, "interrompu")
    assert run("deploy", DIGEST_B, server=in_service) == 143
    assert in_service.running == {"app": OLD, NEXT: None}
    assert state(server_root, "current") == DIGEST_A
    assert "RESULT deploy failed step=migrate" in capsys.readouterr().out


def test_stop_signal_during_the_switch_puts_the_version_back(in_service, server_root, capsys):
    in_service.raise_on["stop-app"] = fildeau.Interrupted(fildeau.INTERRUPTED, "interrompu")
    assert run("deploy", DIGEST_B, server=in_service) == 143
    assert in_service.running == {"app": OLD, NEXT: None}
    assert not switch(server_root, "next").exists()
    assert state(server_root, "current") == DIGEST_A
    assert "RESULT deploy failed step=switch" in capsys.readouterr().out


def test_stop_signal_handler_interrupts_the_operation():
    with pytest.raises(fildeau.Interrupted):
        fildeau.interrupt(signal.SIGTERM, None)


def test_signal_handlers_are_restored_afterwards(in_service):
    before = (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP))
    run("deploy", DIGEST_B, server=in_service)
    assert (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP)) == before


# --- Migration incompatible : --maintenance, hors des heures de travail ---------------------


def test_maintenance_deploy_stops_the_service_after_a_final_backup(in_service, server_root, capsys):
    in_service.pending_report = INCOMPATIBLE
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == 0
    assert_in_order(
        in_service.ops,
        [
            "pull", "up-services", "ps-caddy", "inspect-caddy",
            "restic-backup", "temp-pending", "temp-migrate", "temp-stop",
            # Page de maintenance, application arrêtée, sauvegarde finale (plus rien ne change).
            "stop-both", "fingerprint", "dump", "restic-backup", "fingerprint", "restic-forget",
            # Migration, empreintes de la vraie base comparées à la sauvegarde finale, démarrage.
            "migrate", "fingerprint", "up-app", "health",
        ],
    )  # fmt: skip
    assert "up-next" not in in_service.ops
    assert in_service.switches_at("stop-both") == [frozenset({"maintenance"})]
    assert in_service.switches_at("migrate") == [frozenset({"maintenance"})]
    assert in_service.switches_at("health") == [frozenset({"maintenance"})]
    assert not list((server_root / "state" / "switch").iterdir())
    assert in_service.running == {"app": NEW, NEXT: None}
    line = result_line(capsys)
    # Instantané de référence : la sauvegarde finale, prise application arrêtée.
    assert line.startswith(f"RESULT deploy ok {DIGEST_B} backup=snap2 files=inconnue durations=")
    for step in ("rehearsal", "maintenance", "final-backup", "migrate", "start"):
        assert f"{step}=" in line
    assert state(server_root, "current") == DIGEST_B
    assert state(server_root, "previous") == DIGEST_A
    # L'ancienne version ne lit plus la base migrée : pas de retour arrière vers elle.
    assert state(server_root, "rollback-blocked") == DIGEST_A


def test_maintenance_without_incompatible_migration_keeps_the_rollback(in_service, server_root):
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == 0
    assert state(server_root, "rollback-blocked") is None


@pytest.mark.parametrize("option", [[], ["--maintenance"]])
def test_redeploying_the_version_replaced_by_an_incompatible_migration_is_refused(
    in_service, server_root, option
):
    """Pas de détour par deploy pour un retour arrière bloqué."""
    (server_root / "state" / "rollback-blocked").write_text(DIGEST_B + "\n", encoding="utf-8")
    assert run("deploy", DIGEST_B, *option, server=in_service) == 2
    assert "pull" not in in_service.ops
    assert state(server_root, "current") == DIGEST_A


def test_the_block_does_not_prevent_redeploying_the_version_in_service(in_service, server_root):
    (server_root / "state" / "rollback-blocked").write_text(DIGEST_A + "\n", encoding="utf-8")
    assert run("deploy", DIGEST_A, server=in_service) == 0


@pytest.mark.parametrize(
    "moment",
    [
        WORKING_HOURS,  # lundi 10 h
        datetime(2026, 12, 14, 7, 0, tzinfo=SWISS),  # lundi 7 h
        datetime(2026, 12, 18, 18, 59, tzinfo=SWISS),  # vendredi 18 h 59
        None,  # fuseau horaire introuvable
    ],
)
def test_maintenance_is_refused_during_working_hours(in_service, server_root, capsys, moment):
    in_service.local_now = moment
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == 2
    assert "pull" not in in_service.ops
    assert in_service.running == {"app": OLD, NEXT: None}
    assert "RESULT deploy failed" in capsys.readouterr().out


@pytest.mark.parametrize(
    "moment",
    [
        datetime(2026, 12, 14, 6, 59, tzinfo=SWISS),  # lundi 6 h 59
        datetime(2026, 12, 18, 19, 0, tzinfo=SWISS),  # vendredi 19 h
        datetime(2026, 12, 19, 10, 0, tzinfo=SWISS),  # samedi 10 h
        OFF_HOURS,  # dimanche 20 h
    ],
)
def test_maintenance_is_allowed_off_hours(in_service, moment):
    in_service.local_now = moment
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == 0


@pytest.mark.parametrize("problem", ["migrate", "lost-data", "unhealthy"])
def test_failure_once_the_migration_started_keeps_the_maintenance_page(
    in_service, server_root, problem
):
    """Base peut-être migrée : l'ancienne version n'est pas relancée dessus (runbook)."""
    in_service.pending_report = INCOMPATIBLE
    if problem == "migrate":
        in_service.fail["migrate"] = 1
    elif problem == "lost-data":
        # Empreintes des fichiers des deux sauvegardes, puis vraie base après la migration.
        in_service.manifests = [MANIFEST] * 4 + [changed(MANIFEST, core_auditentry=4)]
    else:
        in_service.unhealthy_digests = {DIGEST_B}
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) in (7, 8)
    assert OLD not in in_service.images_for("up-app")
    assert switch(server_root, "maintenance").exists()
    assert state(server_root, "current") == DIGEST_A
    assert state(server_root, "rollback-blocked") is None


def test_failure_before_the_migration_restarts_the_version_in_service(
    in_service, server_root, capsys
):
    in_service.pending_report = INCOMPATIBLE
    in_service.fail_calls["restic-backup"] = [0, 1]
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == 6
    assert "migrate" not in in_service.ops
    assert in_service.images_for("up-app") == [OLD]
    assert in_service.running == {"app": OLD, NEXT: None}
    assert not switch(server_root, "maintenance").exists()
    assert state(server_root, "current") == DIGEST_A
    assert "RESULT deploy failed step=final-backup" in capsys.readouterr().out


def test_maintenance_option_repairs_a_maintenance_page_left_on(in_service, server_root):
    """Après une migration en échec : correctif déployé avec --maintenance (runbook)."""
    switch(server_root, "maintenance").write_text("", encoding="utf-8")
    in_service.running["app"] = None
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == 0
    assert in_service.running == {"app": NEW, NEXT: None}
    assert not switch(server_root, "maintenance").exists()


def test_a_maintenance_page_left_on_can_be_repaired_during_working_hours(in_service, server_root):
    """Service déjà coupé : attendre le soir ne protégerait personne."""
    switch(server_root, "maintenance").write_text("", encoding="utf-8")
    in_service.running["app"] = None
    in_service.local_now = WORKING_HOURS
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == 0
    assert not switch(server_root, "maintenance").exists()


def test_failure_from_a_maintenance_page_left_on_keeps_it(in_service, server_root):
    switch(server_root, "maintenance").write_text("", encoding="utf-8")
    in_service.running["app"] = None
    in_service.fail_calls["restic-backup"] = [0, 1]
    assert run("deploy", DIGEST_B, "--maintenance", server=in_service) == 6
    assert "up-app" not in in_service.ops
    assert switch(server_root, "maintenance").exists()


# --- Retour arrière : même chemin, sans migration ------------------------------------------


def test_rollback_replaces_progressively_without_migration(in_service, server_root, capsys):
    set_previous(in_service, server_root)
    # Image encore présente sur le serveur : aucun accès au registre nécessaire.
    in_service.registry.discard(DIGEST_C)
    assert run("rollback", server=in_service) == 0
    assert "pull" not in in_service.ops
    assert {"migrate", "temp-pending", "temp-migrate", "stop-both"}.isdisjoint(in_service.ops)
    assert_in_order(
        in_service.ops,
        [
            "up-services", "ps-caddy", "inspect-caddy", "fingerprint", "restic-backup",
            "restic-forget", "up-next", "health-next", "stop-app", "up-app", "health",
            "stop-next",
        ],
    )  # fmt: skip
    assert in_service.switches_at("stop-app") == [frozenset({"next"})]
    assert in_service.images_for("up-next") == [PREVIOUS]
    assert in_service.images_for("up-app") == [PREVIOUS]
    assert in_service.running == {"app": PREVIOUS, NEXT: None}
    assert state(server_root, "current") == DIGEST_C
    assert state(server_root, "previous") == DIGEST_A
    line = result_line(capsys)
    assert line.startswith(f"RESULT rollback ok {DIGEST_C} backup=snap1 durations=")
    for step in ("services", "backup", "switch"):
        assert f"{step}=" in line


def test_rollback_without_previous_version_is_refused(in_service):
    assert run("rollback", server=in_service) == 2
    assert {"up-next", "stop-app"}.isdisjoint(in_service.ops)


def test_unhealthy_rollback_keeps_the_current_version(in_service, server_root):
    set_previous(in_service, server_root)
    in_service.unhealthy_digests = {DIGEST_C}
    assert run("rollback", server=in_service) == 8
    assert "up-app" not in in_service.ops
    assert in_service.running == {"app": OLD, NEXT: None}
    assert state(server_root, "current") == DIGEST_A


def test_rollback_after_an_incompatible_migration_is_refused(in_service, server_root):
    set_previous(in_service, server_root)
    (server_root / "state" / "rollback-blocked").write_text(DIGEST_C + "\n", encoding="utf-8")
    assert run("rollback", server=in_service) == 2
    assert "fingerprint" not in in_service.ops
    assert state(server_root, "current") == DIGEST_A


def test_rollback_block_only_concerns_the_replaced_version(in_service, server_root):
    set_previous(in_service, server_root)
    (server_root / "state" / "rollback-blocked").write_text(DIGEST_B + "\n", encoding="utf-8")
    assert run("rollback", server=in_service) == 0
    assert state(server_root, "current") == DIGEST_C


# --- Contrat R9 (c) de la spec 013 : la production d'aujourd'hui, inchangée ------------------
# Réglages d'aujourd'hui (ni FILDEAU_DB_MODE, ni COMPOSE_PROJECT_NAME), sans --preprod : mêmes
# étapes, même projet, mêmes fichiers ; seules FILDEAU_ROOT et FILDEAU_DATA_PROTECTED s'ajoutent
# à l'environnement de docker compose, avec les valeurs par défaut de compose.yaml.

TODAY = {
    "deploy": (
        ("deploy", DIGEST_B),
        ["pull", "services", "backup", "rehearsal", "migrate", "switch"],
    ),
    "maintenance": (
        ("deploy", DIGEST_B, "--maintenance"),
        [
            "pull",
            "services",
            "backup",
            "rehearsal",
            "maintenance",
            "final-backup",
            "migrate",
            "start",
        ],
    ),
    "rollback": (("rollback",), ["pull", "services", "backup", "switch"]),
}


@pytest.mark.parametrize("scenario", sorted(TODAY))
def test_production_of_today_is_unchanged(in_service, server_root, scenario, capsys):
    argv, steps = TODAY[scenario]
    set_previous(in_service, server_root)
    assert run(*argv, server=in_service) == 0
    durations = result_line(capsys).split("durations=")[1]
    assert [item.split("=")[0] for item in durations.split(",")] == steps
    assert not {"roles", "fictitious"} & set(in_service.ops)
    compose = [
        (call, env)
        for call, env in zip(in_service.calls, in_service.envs, strict=True)
        if call[:2] == ["docker", "compose"]
    ]
    assert compose
    for call, env in compose:
        assert call[2:8] == [
            "--project-name", "fildeau",
            "--file", str(server_root / "deploy" / "compose.yaml"),
            "--env-file", str(server_root / "config" / ".env"),
        ]  # fmt: skip
        assert env["FILDEAU_ROOT"] == str(server_root)
        assert env["FILDEAU_DATA_PROTECTED"] == "1"
        added = {key for key, value in env.items() if os.environ.get(key) != value}
        assert added <= {"FILDEAU_IMAGE", "FILDEAU_ROOT", "FILDEAU_DATA_PROTECTED"}
        # Aucune autre variable passée à un conteneur que l'attente maximale d'un verrou (D-875).
        passed = [value for option, value in pairwise(call) if option == "-e"]
        assert passed == ([fildeau.MIGRATE_OPTIONS] if "migrate" in call else [])
    for call in in_service.calls:
        for argument in call:
            if argument.startswith("label=com.docker.compose.project="):
                assert argument == "label=com.docker.compose.project=fildeau"


@pytest.mark.parametrize("command", ["check", "reset"])
def test_preprod_commands_are_refused_in_production(in_service, server_root, command):
    try:
        code = run(command, server=in_service)
    except SystemExit as error:  # commande encore inconnue de l'analyse des arguments
        code = error.code
    assert code == fildeau.REFUSED
    assert in_service.ops == []
    assert state(server_root, "current") == DIGEST_A
