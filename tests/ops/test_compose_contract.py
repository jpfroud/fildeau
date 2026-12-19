"""Fichiers du dev partagé (T047, lacune 13) : lus et contrôlés, jamais lancés ici.

La validation par Docker lui-même (docker compose config, caddy validate) est faite en CI.
"""

import re
from pathlib import Path

import pytest
import yaml

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
PINNED = re.compile(r"@sha256:[0-9a-f]{64}$")


@pytest.fixture(scope="module")
def compose():
    return yaml.safe_load((DEPLOY / "compose.yaml").read_text(encoding="utf-8"))


def mounts(service: dict) -> dict:
    return {mount["target"]: mount for mount in service.get("volumes", [])}


def text(*parts: str) -> str:
    return DEPLOY.joinpath(*parts).read_text(encoding="utf-8")


def test_four_services_and_app_next_is_a_copy_of_app(compose):
    """app-next : copie de app pour le déploiement sans interruption (D-071), démarrée et
    arrêtée par la commande fildeau seulement (profil rollout : jamais lancée par « up »)."""
    services = compose["services"]
    assert set(services) == {"caddy", "app", "app-next", "db"}
    assert services["app-next"] == {**services["app"], "profiles": ["rollout"]}
    assert "profiles" not in services["app"]


def test_data_are_host_mounts_and_only_tmp_is_a_docker_volume(compose):
    """Données en montages de l'hôte, jamais en volume Docker (lacune 8). Seule exception :
    /tmp de l'application, fichiers temporaires sans donnée durable (revue de la PR 14, D-067)."""
    assert compose["volumes"] == {"tmp": {}}
    for name, service in compose["services"].items():
        for mount in service.get("volumes", []):
            assert isinstance(mount, dict), f"{name} : syntaxe longue obligatoire"
            if name in ("app", "app-next") and mount["target"] == "/tmp":  # noqa: S108
                assert mount == {"type": "volume", "source": "tmp", "target": "/tmp"}  # noqa: S108
            else:
                assert mount["type"] == "bind", name


def test_real_data_lives_under_srv_fildeau_data(compose):
    services = compose["services"]
    assert mounts(services["db"])["/var/lib/postgresql"]["source"] == "/srv/fildeau/data/postgres"
    assert mounts(services["app"])["/data/media"]["source"] == "/srv/fildeau/data/media"
    caddy = mounts(services["caddy"])
    assert caddy["/data"]["source"] == "/srv/fildeau/data/caddy/data"
    assert caddy["/config"]["source"] == "/srv/fildeau/data/caddy/config"
    # Caddyfile et page de maintenance : un dossier, rechargé sans redémarrer Caddy.
    assert (caddy["/etc/caddy"]["source"], caddy["/etc/caddy"]["read_only"]) == ("./caddy", True)
    # Aiguillage écrit par la commande fildeau, seulement lu par Caddy (D-071).
    switch = caddy["/srv/switch"]
    assert (switch["source"], switch["read_only"]) == ("/srv/fildeau/state/switch", True)
    init = mounts(services["db"])["/docker-entrypoint-initdb.d"]
    assert (init["source"], init["read_only"]) == ("./db-init", True)


def test_only_caddy_publishes_ports(compose):
    services = compose["services"]
    assert sorted(services["caddy"]["ports"]) == ["443:443", "443:443/udp", "80:80"]
    for name in ("app", "app-next", "db"):
        assert "ports" not in services[name], name


def test_app_finishes_its_requests_before_stopping(compose):
    """D-071 : gunicorn termine les requêtes en cours (120 s) avant que Docker l'arrête (130 s)."""
    assert compose["services"]["app"]["stop_grace_period"] == "130s"
    dockerfile = (DEPLOY.parent / "Dockerfile").read_text(encoding="utf-8")
    assert '"--graceful-timeout", "120"' in dockerfile


def test_app_is_protected_and_uses_the_application_role(compose):
    app = compose["services"]["app"]
    assert app["image"].startswith("${FILDEAU_IMAGE:?")
    assert app["environment"]["FILDEAU_DATA_PROTECTED"] == "1"
    assert app["environment"]["FILDEAU_DB_USER"] == "fildeau_app"
    assert app["environment"]["FILDEAU_DB_HOST"] == "db"
    assert "FILDEAU_DOMAIN" in app["environment"]["DJANGO_ALLOWED_HOSTS"]


def test_old_secret_keys_reach_the_app_and_are_optional(compose):
    """D-161 : un changement de clé garde l'ancienne en secours ; sans elle, rien ne manque."""
    fallbacks = compose["services"]["app"]["environment"]["DJANGO_SECRET_KEY_FALLBACKS"]
    assert fallbacks == "${DJANGO_SECRET_KEY_FALLBACKS:-}"
    assert (
        compose["services"]["app-next"]["environment"] == compose["services"]["app"]["environment"]
    )


def test_push_keys_reach_every_app_container_only_through_their_file(compose):
    """D-211, R16 : chaque conteneur de l'application (mise en ligne, passe de la minute,
    relève des bons, fildeau compose) lit les clés des notifications dans config/push.env,
    facultatif ; elles ne sont jamais dans environment (qui l'emporterait) ni ailleurs."""
    for name in ("app", "app-next"):
        service = compose["services"][name]
        assert service["env_file"] == [{"path": "/srv/fildeau/config/push.env", "required": False}]
        assert not any(key.startswith("FILDEAU_PUSH") for key in service["environment"])
    for name in ("caddy", "db"):
        assert "env_file" not in compose["services"][name]


def test_app_is_limited_and_has_no_extra_privilege(compose):
    """Revue de sécurité de L6, B4 (D-067) : mémoire et processus bornés, aucun droit ajouté,
    code en lecture seule ; seuls /tmp et les pièces jointes s'écrivent. /tmp est sur le disque,
    hors de la limite de mémoire : trois envois de 200 Mo y tiennent (revue de la PR 14)."""
    app = compose["services"]["app"]
    assert app["mem_limit"] == "2g"
    assert app["pids_limit"] == 256
    assert app["cap_drop"] == ["ALL"]
    assert app["security_opt"] == ["no-new-privileges:true"]
    assert app["read_only"] is True
    assert "tmpfs" not in app
    assert mounts(app)["/tmp"]["type"] == "volume"  # noqa: S108 — montage dans le conteneur
    assert app["restart"] == "unless-stopped"
    assert "cap_add" not in app
    assert "privileged" not in app


def test_database_memory_is_limited(compose):
    """Revue de sécurité de L6, B4 ; T1 (D-158) : la base a sa limite de mémoire, sous celle de
    l'application ; ensemble, base, application et sa copie de relève tiennent dans le serveur."""
    assert compose["services"]["db"]["mem_limit"] == "1g"


def test_database_is_created_by_the_init_script(compose):
    environment = compose["services"]["db"]["environment"]
    # POSTGRES_DB par défaut : sinon la base existerait avant deploy/db-init.
    assert "POSTGRES_DB" not in environment
    assert "FILDEAU_APP_DB_PASSWORD" in environment


def test_third_party_images_are_pinned(compose):
    for name in ("caddy", "db"):
        assert PINNED.search(compose["services"][name]["image"]), name


def test_database_has_no_outside_access(compose):
    assert compose["networks"]["backend"]["internal"] is True
    assert compose["services"]["db"]["networks"] == ["backend"]
    assert compose["services"]["caddy"]["networks"] == ["frontend"]


def test_logs_are_limited_and_services_restart(compose):
    for name, service in compose["services"].items():
        assert service["logging"]["driver"] == "local", name
        assert service["logging"]["options"]["max-size"], name
        assert service["restart"] == "unless-stopped", name


def test_caddy_https_and_maintenance_page():
    caddyfile = text("caddy", "Caddyfile")
    assert "{$FILDEAU_DOMAIN} {" in caddyfile
    assert "acme_ca {$FILDEAU_ACME_CA}" in caddyfile
    assert "reverse_proxy app:8000" in caddyfile
    assert "handle_errors 502 503 504" in caddyfile
    assert "status 503" in caddyfile
    page = text("caddy", "maintenance.html")
    assert '<html lang="fr">' in page
    assert "http" not in page  # aucune ressource extérieure


def test_caddy_switches_without_interruption():
    """D-071 : aiguillage lu à chaque requête, sans rechargement ; une requête qui arrive
    pendant un passage est retenue et renvoyée au lieu d'échouer."""
    caddyfile = text("caddy", "Caddyfile")
    for line in (
        "root /srv/switch",
        "try_files /maintenance",
        "error @maintenance 503",
        "try_files /next",
        "reverse_proxy @next app-next:8000 app:8000",
        "lb_policy first",
        "lb_try_duration 30s",
        "keepalive off",
    ):
        assert line in caddyfile, line
    assert caddyfile.count("import proxy") == 2
    # Maintenance d'abord, puis la copie app-next, enfin app.
    order = ("error @maintenance", "reverse_proxy @next", "reverse_proxy app:8000")
    positions = [caddyfile.index(line) for line in order]
    assert positions == sorted(positions)


def test_timers_and_services():
    assert "OnCalendar=*-*-* 02:30:00" in text("systemd", "fildeau-backup.timer")
    assert "OnCalendar=Sun *-*-* 03:30:00" in text("systemd", "fildeau-restore-test.timer")
    for name in ("fildeau-backup.service", "fildeau-restore-test.service"):
        unit = text("systemd", name)
        assert "User=deploy" in unit
        assert "SyslogIdentifier=fildeau" in unit
    backup = text("systemd", "fildeau-backup.service")
    # Purge des tables techniques d'abord ; son échec n'empêche pas la sauvegarde.
    assert "ExecStartPre=-/srv/fildeau/bin/fildeau compose run" in backup
    assert backup.index("purge_expired") < backup.index("ExecStart=/srv/fildeau/bin/fildeau backup")
    assert "ExecStart=/srv/fildeau/bin/fildeau restore-test" in text(
        "systemd", "fildeau-restore-test.service"
    )


def test_watch_service_signals_every_minute_and_restarts():
    """FR-054 : surveillance lancée en continu, relancée si elle s'arrête, sous deploy."""
    unit = text("systemd", "fildeau-watch.service")
    assert "ExecStart=/srv/fildeau/bin/fildeau watch\n" in unit
    assert "Restart=always" in unit
    assert "User=deploy" in unit
    assert "SyslogIdentifier=fildeau" in unit
    assert "WantedBy=multi-user.target" in unit
    bootstrap = text("server", "bootstrap.sh")
    assert "systemctl enable --quiet fildeau-watch.service" in bootstrap
    assert "systemctl restart fildeau-watch.service" in bootstrap


def test_files_step_installs_the_caddy_folder_and_the_switch():
    """Étape files : dossier de Caddy à jour et aiguillage modifiable par deploy (D-071)."""
    bootstrap = text("server", "bootstrap.sh")
    assert '"$src/caddy/$file" "$ROOT_DIR/deploy/caddy/$file"' in bootstrap
    assert 'make_dir 0750 "$DEPLOY_USER:$DEPLOY_USER" "$ROOT_DIR/state/switch"' in bootstrap


def test_caddy_refuses_oversized_requests():
    """D-028 : un envoi démesuré, même anonyme, est refusé par Caddy avant l'application."""
    caddyfile = text("caddy", "Caddyfile")
    assert "max_size 220MB" in caddyfile
    assert caddyfile.index("request_body") < caddyfile.index("reverse_proxy app:8000")


def test_no_host_or_address_in_deploy_files():
    """Dépôt public : ni adresse IP ni nom d'hôte du serveur dans deploy/."""
    address = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
    # Fichiers du dépôt seulement : ni caches (__pycache__, .ruff_cache), ni fichiers cachés.
    files = [
        path
        for path in DEPLOY.rglob("*")
        if path.is_file()
        and not any(
            part == "__pycache__" or part.startswith(".") for part in path.relative_to(DEPLOY).parts
        )
    ]
    assert files
    for path in files:
        content = path.read_text(encoding="utf-8")
        assert set(address.findall(content)) <= {"127.0.0.1"}, path
        assert "ovh" not in content.lower(), path


# --- Bouton de déploiement (.github/workflows/deploy.yml) ------------------------------------

WORKFLOW = DEPLOY.parent / ".github" / "workflows" / "deploy.yml"


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def steps(workflow, job: str) -> dict:
    return {step.get("id") or step.get("name"): step for step in workflow["jobs"][job]["steps"]}


def test_deploy_runs_on_main_only_with_minimal_rights(workflow):
    # PyYAML lit la clé « on » comme le booléen True.
    assert set(workflow[True]) == {"workflow_run", "workflow_dispatch"}
    assert workflow["permissions"] == {}
    deploy = workflow["jobs"]["deploy"]
    assert deploy["environment"] == "dev-partage"
    assert set(deploy["permissions"].values()) == {"read"}
    # Un seul déploiement à la fois, bouton et automatique, celui en cours jamais annulé ; au
    # niveau du job, pour qu'un run écarté (CI planifiée ou en échec) n'y entre pas.
    assert "concurrency" not in workflow
    assert deploy["concurrency"] == {"group": "deploy-dev-partage", "cancel-in-progress": False}


def test_automatic_deploy_only_after_the_green_ci_of_a_push_to_main(workflow):
    """D-078 : jamais pour une PR, un fork, une CI planifiée ou lancée à la main, un autre
    dépôt ; le bouton, sur main seulement."""
    assert workflow[True]["workflow_run"] == {
        "workflows": ["CI"],
        "types": ["completed"],
        "branches": ["main"],
    }
    assert " ".join(workflow["jobs"]["deploy"]["if"].split()) == (
        "github.ref == 'refs/heads/main' && (github.event_name == 'workflow_dispatch' || "
        "(github.event_name == 'workflow_run' && github.event.workflow_run.event == 'push' && "
        "github.event.workflow_run.conclusion == 'success' && "
        "github.event.workflow_run.head_branch == 'main' && "
        "github.event.workflow_run.head_repository.full_name == github.repository))"
    )
    # « CI » est ci.yml, qui construit et atteste l'image vérifiée avant le déploiement.
    ci = yaml.safe_load((WORKFLOW.parent / "ci.yml").read_text(encoding="utf-8"))
    assert ci["name"] == "CI"


def test_ci_of_a_push_to_main_is_never_replaced_by_another_event():
    """Une CI planifiée ou lancée à la main ne prend jamais la place, dans la file, de la CI
    d'un push vers main en attente : la mise en ligne automatique en dépend (D-078)."""
    ci = yaml.safe_load((WORKFLOW.parent / "ci.yml").read_text(encoding="utf-8"))
    assert ci["concurrency"] == {
        "group": "ci-${{ github.event_name }}-"
        "${{ github.event.pull_request.number || github.ref }}",
        "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
    }


def test_deployed_image_is_the_attested_ci_image(workflow):
    image = steps(workflow, "deploy")["image"]["run"]
    for option in (
        "--signer-workflow",
        "--source-ref refs/heads/main",
        '--source-digest "$COMMIT"',
        "--deny-self-hosted-runners",
    ):
        assert option in image
    assert "CI%20Success" in steps(workflow, "deploy")["plan"]["run"]


def test_maintenance_deploy_is_a_separate_choice(workflow):
    """D-071 : migration incompatible seulement par un choix explicite du bouton."""
    action = workflow[True]["workflow_dispatch"]["inputs"]["action"]
    assert action["options"] == ["deploy", "deploy-maintenance", "rollback"]
    assert action["default"] == "deploy"
    job = steps(workflow, "deploy")
    server = job["server"]["run"]
    assert 'deploy) command="deploy $DIGEST" ;;' in server
    assert 'deploy-maintenance) command="deploy $DIGEST --maintenance" ;;' in server
    assert "rollback) command=rollback ;;" in server
    # Automatique : toujours deploy (D-078).
    assert "action=deploy auto=true" in job["plan"]["run"]
    # Les deux déploiements vérifient l'image ; le retour arrière n'en a pas besoin.
    assert job["image"]["if"] == (
        "steps.plan.outputs.go == 'true' && steps.plan.outputs.action != 'rollback'"
    )
    assert job["server"]["if"] == "steps.plan.outputs.go == 'true'"


def test_the_run_carries_its_own_evidence(workflow):
    """Sonde extérieure pendant l'opération et contrôles après coup, dans le résumé (D-078)."""
    job = steps(workflow, "deploy")
    assert job["probe"]["if"] == "steps.plan.outputs.go == 'true'"
    assert "> /dev/null 2>&1 &" in job["probe"]["run"]
    assert job["probe-report"]["if"] == "${{ !cancelled() && steps.probe.outcome == 'success' }}"
    assert job["checks"]["if"] == "${{ !cancelled() && steps.server.outcome == 'success' }}"
    for step in ("probe-report", "checks"):
        assert 'tee -a "$GITHUB_STEP_SUMMARY"' in job[step]["run"]
    # Le script de la sonde vient de main, jamais d'une PR.
    checkout = workflow["jobs"]["deploy"]["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"] == {"persist-credentials": False}


def test_tag_follows_the_image_in_service(workflow):
    tag = workflow["jobs"]["tag"]
    assert tag["needs"] == "deploy"
    # Aussi quand un contrôle d'après coup échoue : l'image est en service.
    assert tag["if"] == "${{ !cancelled() && needs.deploy.outputs.digest != '' }}"
    assert tag["concurrency"] == {"group": "deploy-dev-partage-tag", "cancel-in-progress": False}
    assert tag["permissions"] == {"packages": "write"}
    assert "environment" not in tag


def test_server_details_stay_out_of_the_public_log(workflow):
    """Journal public : la sortie du serveur va dans un fichier, seule la ligne RESULT sort."""
    server = steps(workflow, "deploy")["server"]["run"]
    assert '> "$RUNNER_TEMP/server.log" 2>&1' in server
    assert "tee" not in server
    assert "grep -E '^(RESULT |refusé : )'" in server


def test_inputs_and_secrets_never_go_straight_into_scripts():
    """Entrées et secrets passent par des variables d'environnement, jamais dans le script."""
    for job in yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", ""), step.get("name")
