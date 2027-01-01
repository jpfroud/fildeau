"""Fichiers du dev partagé (T047, lacune 13) : lus et contrôlés, jamais lancés ici.

La validation par Docker lui-même (docker compose config, caddy validate) est faite en CI,
avec les valeurs de la production et avec celles de la préproduction.

Deux instances, un seul compose.yaml (spec 013, R2) : chaque valeur propre à une instance
est une variable dont la valeur par défaut est celle de la production d'aujourd'hui. La
fixture compose les rend par leur valeur par défaut : les assertions de la production,
inchangées, vérifient ainsi que rien n'a changé pour elle (contrat R9 (a)).
"""

import re
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

import pytest
import yaml
from django.test import Client

from apps.core.unread_body import ANONYMOUS_FORM
from tests.ops.fakes import PREPROD_ENV, PREPROD_SECRETS, fildeau

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
PINNED = re.compile(r"@sha256:[0-9a-f]{64}$")
# Variables d'instance et leur valeur par défaut : la production d'aujourd'hui (data-model.md,
# « Réglages » ; Instance.FILDEAU_DATA_PROTECTED, Instance.Ports de Caddy).
DEFAULTS = {
    "FILDEAU_ROOT": "/srv/fildeau",
    "FILDEAU_HTTP_PUBLISH": "80",
    "FILDEAU_HTTPS_PUBLISH": "443",
    "FILDEAU_APP_MEM_LIMIT": "2g",
    "FILDEAU_DB_MEM_LIMIT": "1g",
    "FILDEAU_DATA_PROTECTED": "1",
    "FILDEAU_DB_RUNTIME_USER": "fildeau_app",
    "FILDEAU_DB_RUNTIME_PASSWORD": "${FILDEAU_APP_DB_PASSWORD:?}",
    "FILDEAU_ALLOWED_HOSTS": "${FILDEAU_DOMAIN:?}",
    "FILDEAU_CSRF_TRUSTED_ORIGINS": "https://${FILDEAU_DOMAIN:?}",
    "FILDEAU_PREPROD_DOMAIN": "http://preprod.invalid:8081",
    "FILDEAU_TRUSTED_PROXIES": "127.0.0.1/32",
    "FILDEAU_EDGE_ALIAS": "production",
    "FILDEAU_EDGE_EXTERNAL": "false",
}
# Vide reste vide (aucune origine de confiance en préproduction) : sans deux-points.
EMPTY_KEPT = {"FILDEAU_CSRF_TRUSTED_ORIGINS"}
# Valeurs de la préproduction, racine du serveur ; FILDEAU_DATA_PROTECTED imposé par fildeau.
PREPROD = {
    **PREPROD_ENV,
    **PREPROD_SECRETS,
    "FILDEAU_ROOT": "/srv/fildeau-preprod",
    "FILDEAU_DATA_PROTECTED": "0",
}
REFERENCE = re.compile(r"\$\{(" + "|".join(DEFAULTS) + r")(:?-)")


def references(text: str) -> list[tuple[str, str, str, int, int]]:
    """Chaque ${NOM:-défaut} ou ${NOM-défaut} d'une variable d'instance : nom, forme,
    défaut (lui-même éventuellement ${…}), début et fin dans le texte."""
    found = []
    for match in REFERENCE.finditer(text):
        depth, position = 1, match.end()
        while depth:
            if text.startswith("${", position):
                depth += 1
                position += 2
                continue
            if text[position] == "}":
                depth -= 1
            position += 1
        default = text[match.end() : position - 1]
        found.append((match.group(1), match.group(2), default, match.start(), position))
    return found


def render(values: dict[str, str]) -> dict:
    """compose.yaml dont les variables d'instance prennent ces valeurs, ou leur valeur par
    défaut ; les autres variables (image, domaine, secrets) restent telles quelles."""
    text = (DEPLOY / "compose.yaml").read_text(encoding="utf-8")
    for name, form, default, start, end in reversed(references(text)):
        value = values.get(name)
        if value is None or (value == "" and form == ":-"):
            value = default
        text = text[:start] + value + text[end:]
    return yaml.safe_load(text)


@pytest.fixture(scope="module")
def compose():
    return render({})


@pytest.fixture(scope="module")
def preprod():
    return render(PREPROD)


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


def test_every_thread_of_two_copies_has_its_database_connection(compose):
    """D-028, D-550 : une connexion par fil (CONN_MAX_AGE) et deux copies pendant un déploiement
    (D-071) ; PostgreSQL en accepte 100, réglage par défaut que rien ne change, et la moitié reste
    aux envois de notifications et aux tâches du serveur. Mémoire de la glibc bornée (D-550) et
    même nombre de fils sur les serveurs des parcours de la CI (ci.yml : avec, puis sans bexio)."""
    dockerfile = (DEPLOY.parent / "Dockerfile").read_text(encoding="utf-8")
    workers, threads = (
        int(re.search(rf'"--{name}", "(\d+)"', dockerfile)[1]) for name in ("workers", "threads")
    )
    assert (workers, threads) == (3, 8)
    assert "command" not in compose["services"]["db"]
    assert 2 * workers * threads <= 50
    assert "MALLOC_ARENA_MAX=2" in dockerfile
    for name, servers in (("ci.yml", 2), ("ios-safari.yml", 1)):
        workflow = (DEPLOY.parent / ".github" / "workflows" / name).read_text(encoding="utf-8")
        assert re.findall(r"--threads (\d+)", workflow) == [str(threads)] * servers, name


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
        assert service["env_file"] == [
            {"path": "/srv/fildeau/config/push.env", "required": False},
            {"path": "/srv/fildeau/config/trackers.env", "required": False},
            {"path": "/srv/fildeau/config/bexio.env", "required": False},
        ]
        assert not any(key.startswith("FILDEAU_PUSH") for key in service["environment"])
        # Secret des traceurs (lot F12, D-311) : par son fichier seulement, facultatif.
        assert "FLEET_TRACKER_SECRET" not in service["environment"]
        # Identifiants bexio (lot F13, D-386) : par leur fichier seulement, facultatifs.
        assert not any(key.startswith("BEXIO") for key in service["environment"])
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
    assert set(compose["services"]["caddy"]["networks"]) == {"frontend", "edge"}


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
    assert "OnCalendar=*-*-* 01:30:00" in text("systemd", "fildeau-backup.timer")
    assert "OnCalendar=Sun *-*-* 03:30:00" in text("systemd", "fildeau-restore-test.timer")
    for name in ("fildeau-backup.service", "fildeau-restore-test.service"):
        unit = text("systemd", name)
        assert "User=deploy" in unit
        assert "SyslogIdentifier=fildeau" in unit
    backup = text("systemd", "fildeau-backup.service")
    # Effacement de la nuit d'abord ; son échec n'empêche pas la sauvegarde (test_purge.py).
    assert "ExecStartPre=-/srv/fildeau/bin/fildeau purge\n" in backup
    assert backup.index("fildeau purge") < backup.index("ExecStart=/srv/fildeau/bin/fildeau backup")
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


def test_caddy_receives_a_short_form_before_the_application():
    """D-550 : un formulaire de connexion arrive d'un bloc à l'application, qui ne lit rien de
    plus grand sans compte. « KB » de Caddy : mille octets."""
    sizes = re.findall(r"^\s*request_buffers (\d+)KB$", text("caddy", "Caddyfile"), re.MULTILINE)
    assert [int(size) * 1000 for size in sizes] == [ANONYMOUS_FORM]


@pytest.mark.django_db
def test_caddy_own_answers_are_protected_like_the_pages_of_the_application():
    """D-557 : page de maintenance et envoi trop gros ; mêmes en-têtes qu'une page de Django. La
    politique de contenu n'admet que le style de la page de maintenance, par son empreinte."""
    caddyfile = text("caddy", "Caddyfile")
    snippet = caddyfile[caddyfile.index("(protections) {") : caddyfile.index("{$FILDEAU_DOMAIN} {")]
    headers = dict(re.findall(r'^\t\t([A-Z][A-Za-z-]+) "(.+)"$', snippet, re.MULTILINE))
    (style,) = re.findall(r"<style>(.*?)</style>", text("caddy", "maintenance.html"), re.DOTALL)
    print_of_style = b64encode(sha256(style.encode()).digest()).decode()
    assert headers.pop("Content-Security-Policy").split("; ") == [
        "default-src 'none'",
        f"style-src 'sha256-{print_of_style}'",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'none'",
    ]
    page = Client().get("/adresse-inconnue/", headers={"X-Forwarded-Proto": "https"})
    assert headers == {name: page[name] for name in headers}
    assert {"Strict-Transport-Security", "X-Frame-Options", "Cache-Control"} <= set(headers)
    # Chaque réponse d'erreur de Caddy les reçoit : maintenance, puis tous les autres refus.
    handlers = caddyfile[caddyfile.index("handle_errors") :]
    assert handlers.count("handle_errors") == handlers.count("import protections") == 3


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


# --- Préproduction (spec 013) : mêmes fichiers, autres valeurs ------------------------------


def test_instance_variables_default_to_todays_values():
    """R2, R9 (a) : chaque valeur propre à une instance a pour défaut celle d'aujourd'hui ;
    sans config/.env de préproduction, Compose voit le fichier d'avant (empreintes de
    config --hash de app, caddy et db identiques, relevées sur le poste pour la PR)."""
    text = (DEPLOY / "compose.yaml").read_text(encoding="utf-8")
    found = references(text)
    assert {name for name, *_ in found} == set(DEFAULTS)
    for name, form, default, *_ in found:
        assert default == DEFAULTS[name], name
        assert form == ("-" if name in EMPTY_KEPT else ":-"), name
    # Aucune variable d'instance sans valeur par défaut.
    for name in DEFAULTS:
        assert "${" + name + "}" not in text, name
        assert "${" + name + ":?" not in text, name


def test_preprod_publishes_on_the_local_interface_only(preprod):
    """D-245, TM-043 : la préproduction ne publie aucun port vers l'extérieur ; seul le Caddy de
    la production y mène (D-862), et le tunnel SSH."""
    ports = preprod["services"]["caddy"]["ports"]
    assert sorted(ports) == ["127.0.0.1:8798:80", "127.0.0.1:8799:443", "127.0.0.1:8799:443/udp"]
    for name in ("app", "app-next", "db"):
        assert "ports" not in preprod["services"][name], name


def test_only_the_two_caddies_share_the_edge_network(compose, preprod):
    """D-862 : la préproduction en ligne passe par le Caddy de la production ; ni application ni
    base sur ce réseau, créé par la production, et rejoint par la préproduction."""
    for instance, alias, external in ((compose, "production", False), (preprod, "preprod", True)):
        assert instance["networks"]["edge"] == {"name": "fildeau-edge", "external": external}
        assert instance["services"]["caddy"]["networks"]["edge"] == {"aliases": [alias]}
        for name in ("app", "app-next", "db"):
            assert "edge" not in instance["services"][name]["networks"], name


def test_only_the_preprod_trusts_a_proxy(compose, preprod):
    """D-862 : en production, l'adresse annoncée par un visiteur n'est jamais crue ; en
    préproduction, celle posée par le Caddy de la production l'est."""
    key = "FILDEAU_TRUSTED_PROXIES"
    assert compose["services"]["caddy"]["environment"][key] == "127.0.0.1/32"
    assert preprod["services"]["caddy"]["environment"][key] == "private_ranges"
    caddyfile = text("caddy", "Caddyfile")
    assert "header_up X-Forwarded-For {client_ip}" in caddyfile
    site = caddyfile[caddyfile.index("{$FILDEAU_PREPROD_DOMAIN:http://preprod.invalid:8081} {") :]
    assert "reverse_proxy preprod:80" in site
    assert 'X-Robots-Tag "noindex, nofollow"' in site
    assert "app:8000" not in site
    # Sans nom réglé, jamais sur le port 80 : la préproduction s'y relaierait à elle-même.
    assert "http://preprod.invalid {" not in caddyfile


def test_preprod_limits_hosts_and_role(preprod):
    """Mémoire de la préproduction (R9 du plan), hôte localhost (site :80, R3), aucune
    origine de confiance, rôle d'exécution de la base (mode protected, D-246), données
    fictives (garde-fous levés, imposés par fildeau d'après la marque)."""
    services = preprod["services"]
    assert (services["app"]["mem_limit"], services["db"]["mem_limit"]) == ("768m", "512m")
    environment = services["app"]["environment"]
    assert environment["DJANGO_ALLOWED_HOSTS"] == "localhost"
    assert not environment["DJANGO_CSRF_TRUSTED_ORIGINS"]
    assert environment["FILDEAU_DB_USER"] == "fildeau_runtime"
    assert environment["FILDEAU_DB_PASSWORD"] == PREPROD_SECRETS["FILDEAU_DB_RUNTIME_PASSWORD"]
    assert environment["FILDEAU_DATA_PROTECTED"] == "0"
    assert services["app-next"] == {**services["app"], "profiles": ["rollout"]}


def strings(value) -> list[str]:
    if isinstance(value, dict):
        return [text for item in value.values() for text in strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in strings(item)]
    return [value] if isinstance(value, str) else []


def test_preprod_reads_no_file_of_the_production(preprod):
    """TM-040 : aucun chemin de l'hôte sous /srv/fildeau/ dans la configuration de la
    préproduction, montages et env_file (push.env) compris ; seuls les fichiers communs de
    deploy/ (Caddyfile, initialisation de la base) sont partagés, par chemin relatif."""
    assert not [text for text in strings(preprod) if "/srv/fildeau/" in text]
    services = preprod["services"]
    assert services["app"]["env_file"] == [
        {"path": "/srv/fildeau-preprod/config/push.env", "required": False},
        {"path": "/srv/fildeau-preprod/config/trackers.env", "required": False},
        {"path": "/srv/fildeau-preprod/config/bexio.env", "required": False},
    ]
    sources = [
        mount["source"]
        for service in services.values()
        for mount in service.get("volumes", [])
        if mount["type"] == "bind"
    ]
    shared = [source for source in sources if not source.startswith("/srv/fildeau-preprod/")]
    assert sorted(shared) == ["./caddy", "./db-init"]


def test_ci_validates_both_instances():
    """Docker valide Compose et le Caddyfile avec les valeurs de chaque instance (T005)."""
    ci = yaml.safe_load((WORKFLOW.parent / "ci.yml").read_text(encoding="utf-8"))
    step = next(
        step
        for step in ci["jobs"]["quality"]["steps"]
        if "Compose et Caddy" in step.get("name", "")
    )
    script = step["run"]
    for value in (
        "FILDEAU_DOMAIN=:80",
        "COMPOSE_PROJECT_NAME=fildeau-preprod",
        "FILDEAU_HTTP_PUBLISH=127.0.0.1:8798",
        "FILDEAU_DATA_PROTECTED=0",
    ):
        assert value in script, value
    assert script.count("config --quiet") == 4
    assert script.count("caddy validate") == 2


# --- Bouton de déploiement (.github/workflows/deploy.yml) ------------------------------------

WORKFLOW = DEPLOY.parent / ".github" / "workflows" / "deploy.yml"
# Contrôles du plan, communs aux jobs de la préproduction et de la production (spec 013, R7).
PLAN_SCRIPT = DEPLOY.parent / "scripts" / "deploy_plan.sh"
# Déclenchements d'avant le lot T4, inchangés : chaque job qui touche au serveur les exige.
EVENT_CONDITION = (
    "github.ref == 'refs/heads/main' && (github.event_name == 'workflow_dispatch' || "
    "(github.event_name == 'workflow_run' && github.event.workflow_run.event == 'push' && "
    "github.event.workflow_run.conclusion == 'success' && "
    "github.event.workflow_run.head_branch == 'main' && "
    "github.event.workflow_run.head_repository.full_name == github.repository))"
)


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
    # D-874 : aucun groupe, sinon une version qui attend l'accord de JP bloque la suivante et le
    # retour arrière. Une opération à la fois : le verrou du serveur (HOST_LOCKED, code 3).
    assert "concurrency" not in workflow
    assert "concurrency" not in deploy
    assert {"deploy", "rollback", "check"} <= fildeau.HOST_LOCKED


def test_automatic_deploy_only_after_the_green_ci_of_a_push_to_main(workflow):
    """D-078 : jamais pour une PR, un fork, une CI planifiée ou lancée à la main, un autre
    dépôt ; le bouton, sur main seulement."""
    assert workflow[True]["workflow_run"] == {
        "workflows": ["CI"],
        "types": ["completed"],
        "branches": ["main"],
    }
    # Spec 013 : la condition d'avant reste entière dans chaque job ; la route et la réussite
    # de la préproduction s'y ajoutent devant (écart consigné dans tasks.md, « Convergence »).
    conditions = {
        name: " ".join(job["if"].split()) for name, job in workflow["jobs"].items() if name != "tag"
    }
    assert conditions == {
        "route": EVENT_CONDITION,
        "preprod": "needs.route.outputs.preprod == 'true' && " + EVENT_CONDITION,
        "deploy": "!cancelled() && needs.route.outputs.production == 'true' && "
        "(needs.route.outputs.preprod != 'true' || needs.preprod.outputs.passed == 'true') && "
        + EVENT_CONDITION,
    }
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
    assert "CI%20Success" in PLAN_SCRIPT.read_text(encoding="utf-8")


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
    assert "action=deploy auto=true" in PLAN_SCRIPT.read_text(encoding="utf-8")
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


# --- Mise en ligne en deux étapes (spec 013, contracts/ops-preprod.md, D-243) ----------------


def test_target_input_defaults_to_production(workflow):
    target = workflow[True]["workflow_dispatch"]["inputs"]["target"]
    assert target["type"] == "choice"
    assert target["options"] == ["production", "preprod"]
    assert target["default"] == "production"


def test_route_has_no_environment_no_secret_and_no_right(workflow):
    """Un refus n'envoie rien et ne crée aucun environnement (research.md, R4)."""
    route = workflow["jobs"]["route"]
    assert "environment" not in route and "needs" not in route and "concurrency" not in route
    assert route["permissions"] == {}
    assert "secrets." not in yaml.safe_dump(route, allow_unicode=True)
    assert steps(workflow, "route")["route"]["env"] == {
        "EVENT": "${{ github.event_name }}",
        "INPUT_ACTION": "${{ inputs.action }}",
        "INPUT_TARGET": "${{ inputs.target }}",
        "PREPROD_ENABLED": "${{ vars.PREPROD_ENABLED }}",
    }
    assert route["outputs"] == {
        "preprod": "${{ steps.route.outputs.preprod }}",
        "production": "${{ steps.route.outputs.production }}",
    }


def test_preprod_runs_first_in_its_own_environment(workflow):
    preprod = workflow["jobs"]["preprod"]
    assert preprod["needs"] == "route"
    assert preprod["environment"] == "preprod"
    assert set(preprod["permissions"].values()) == {"read"}
    # Son propre groupe (D-874) ; jamais deux remplacements à la fois : verrou du serveur (FR-007).
    assert preprod["concurrency"] == {"group": "deploy-preprod", "cancel-in-progress": False}
    assert preprod["outputs"] == {
        "digest": "${{ steps.server.outputs.digest }}",
        "passed": "${{ steps.check.outputs.passed }}",
    }
    job = steps(workflow, "preprod")
    assert job["check"]["if"] == "steps.server.outcome == 'success'"
    assert job["not-tried"]["if"] == "failure()"
    assert job["not-tried"]["env"] == {"PRODUCTION": "${{ needs.route.outputs.production }}"}
    # Ni sonde ni contrôles du site public, ni étiquette : la préproduction n'est pas en ligne.
    assert not {"probe", "probe-report", "checks"} & set(job)
    order = [step.get("id") for step in preprod["steps"]]
    assert order.index("plan") < order.index("image") < order.index("server")
    assert order.index("server") < order.index("check") < order.index("not-tried")
    checkout = preprod["steps"][0]
    assert checkout["uses"] == workflow["jobs"]["deploy"]["steps"][0]["uses"]
    assert checkout["with"] == {"persist-credentials": False}


def test_preprod_sends_its_image_like_the_production(workflow):
    """Même image vérifiée, même envoi au serveur : les deux étapes sont recopiées à
    l'identique ; seuls les secrets de l'environnement (la clé de la préproduction et sa
    commande forcée, deploy-entry --preprod) font la différence."""
    preprod, production = steps(workflow, "preprod"), steps(workflow, "deploy")
    for step_id in ("image", "server"):
        for key in ("if", "env", "run"):
            assert preprod[step_id].get(key) == production[step_id].get(key), (step_id, key)
    check = preprod["check"]
    assert (
        '"deploy@$DEPLOY_HOST" check < /dev/null > "$RUNNER_TEMP/check.log" 2>&1' in (check["run"])
    )
    assert "tee" not in check["run"]
    assert "grep -E '^(RESULT check |refusé : )'" in check["run"]


def test_production_follows_a_passed_preprod_with_the_same_image(workflow):
    deploy = workflow["jobs"]["deploy"]
    assert deploy["needs"] == ["route", "preprod"]
    same = steps(workflow, "deploy")["same-image"]
    assert " ".join(same["if"].split()) == (
        "steps.plan.outputs.go == 'true' && steps.plan.outputs.action != 'rollback' && "
        "needs.route.outputs.preprod == 'true'"
    )
    assert same["env"] == {
        "DIGEST": "${{ steps.image.outputs.digest }}",
        "TRIED": "${{ needs.preprod.outputs.digest }}",
    }
    order = [step.get("id") for step in deploy["steps"]]
    assert order.index("image") < order.index("same-image") < order.index("probe")
    assert order.index("probe") < order.index("server")


def test_actions_are_pinned_by_commit(workflow):
    for name, job in workflow["jobs"].items():
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", step["uses"]), name


def test_plan_script_is_checked_by_shellcheck():
    ci = yaml.safe_load((WORKFLOW.parent / "ci.yml").read_text(encoding="utf-8"))
    shell = next(
        step["run"]
        for step in ci["jobs"]["quality"]["steps"]
        if step.get("name") == "Scripts shell"
    )
    assert "scripts/deploy_plan.sh" in shell.split()
