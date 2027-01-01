"""Serveur simulé pour les tests d'exploitation : docker, docker compose et restic.

Aucun conteneur, aucun réseau, aucune donnée réelle : chaque commande que la commande
fildeau lancerait est reconnue, enregistrée et reçoit une réponse plausible. Les fichiers
(état, aiguillage, dumps, restauration) sont écrits pour de vrai dans le dossier temporaire du
test. La version servie par app et par sa copie app-next est suivie, comme les fichiers
d'aiguillage présents à chaque commande (D-071).

Deux instances (spec 013) : la production (/srv/fildeau, marque PROTECTED_DATA, projet
fildeau) et la préproduction (/srv/fildeau-preprod, marque FICTITIOUS_DATA, projet
fildeau-preprod), chacune avec son FakeServer ; les appels gardent leur projet et leur
environnement, pour vérifier qu'une instance ne vise jamais l'autre.
"""

from __future__ import annotations

import fcntl
import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

BIN = Path(__file__).resolve().parents[2] / "deploy" / "bin"
DIGEST_A = "sha256:" + "a" * 64
DIGEST_B = "sha256:" + "b" * 64
DIGEST_C = "sha256:" + "c" * 64
REVISIONS = {DIGEST_A: "rev-a", DIGEST_B: "rev-b", DIGEST_C: "rev-c"}
DB_IMAGE = "postgres:18-trixie@sha256:" + "d" * 64
DUMP = b"PGDMP fictif"
MANIFEST = {
    "tables": {"accounts_user": 2, "core_auditentry": 5},
    "files": {"count": 1, "sha256": "f" * 64},
    "version": "rev-a",
}
# Heure suisse d'hiver : dimanche soir (hors des heures de travail), lundi matin (pendant).
SWISS = timezone(timedelta(hours=1))
OFF_HOURS = datetime(2026, 12, 13, 20, 0, tzinfo=SWISS)
WORKING_HOURS = datetime(2026, 12, 14, 10, 0, tzinfo=SWISS)
CADDY_MOUNTS = ["/etc/caddy", "/srv/switch", "/data", "/config"]
UNKNOWN_COMMAND = "Unknown command: 'pending_migrations'\nType 'manage.py help' for usage."
# Surveillance (spec 006) : vendredi 18.12.2026, 10 h UTC ; dernier contrôle quotidien réussi
# le matin même ; certificat valable encore 60 jours ; disques à moitié pleins.
NOW = datetime(2026, 12, 18, 10, 0, tzinfo=UTC).timestamp()
DAY = 86400
SCAN_RUN = {"id": 101, "created_at": "2026-12-18T09:50:12Z", "conclusion": "success"}
# Clés des notifications web créées par push_keys (spec 004) : valeurs fictives, de la forme
# attendue (base64url, 87 et 43 caractères), pour vérifier qu'elles ne sortent jamais.
PUSH_PUBLIC = "B" + "q" * 86
PUSH_PRIVATE = "p" * 43
PUSH_OUTPUT = f"FILDEAU_PUSH_PUBLIC_KEY={PUSH_PUBLIC}\nFILDEAU_PUSH_PRIVATE_KEY={PUSH_PRIVATE}\n"
TICK_OK = "RESULT notifications alerts=0 pushed=0 failed=0\n"
RECURRING_OK = "RESULT maintenance created=0 deferred=0 errors=0\n"
# Préproduction (spec 013, data-model.md « Réglages ») : valeurs de son config/.env, hors
# racine (FILDEAU_ROOT, propre au dossier du test) et secrets ; les mêmes pour le faux
# serveur et pour le contrat de deploy/compose.yaml.
PREPROD_PROJECT = "fildeau-preprod"
PREPROD_ENV = {
    "FILDEAU_DOMAIN": ":80",
    "COMPOSE_PROJECT_NAME": PREPROD_PROJECT,
    "FILDEAU_HTTP_PUBLISH": "127.0.0.1:8798",
    "FILDEAU_HTTPS_PUBLISH": "127.0.0.1:8799",
    "FILDEAU_APP_MEM_LIMIT": "768m",
    "FILDEAU_DB_MEM_LIMIT": "512m",
    "FILDEAU_ALLOWED_HOSTS": "localhost",
    "FILDEAU_CSRF_TRUSTED_ORIGINS": "",
    "FILDEAU_EDGE_ALIAS": "preprod",
    "FILDEAU_EDGE_EXTERNAL": "true",
    "FILDEAU_TRUSTED_PROXIES": "private_ranges",
    "FILDEAU_DB_MODE": "protected",
    "FILDEAU_DB_RUNTIME_USER": "fildeau_runtime",
}
# Sortie de manage.py essential_journeys quand tout passe (trois étapes, pour les tests).
JOURNEYS_OK = "ok direction:connexion\nok direction:code\nok bureau:connexion\n"
# config/demo.env de la préproduction : secrets des comptes fictifs (valeurs factices).
DEMO_SECRETS = {
    "FILDEAU_DEMO_PASSWORD": "demo-fictif-preprod",
    "FILDEAU_DEMO_TOTP_DIRECTION": "AAAAAAAAAAAAAAAA",
    "FILDEAU_DEMO_TOTP_BUREAU": "BBBBBBBBBBBBBBBB",
}
# Secrets fictifs de la préproduction (tirés par bootstrap.sh preprod sur le serveur).
PREPROD_SECRETS = {
    "DJANGO_SECRET_KEY": "secret-fictif-preprod",
    "POSTGRES_PASSWORD": "postgres-fictif-preprod",
    "FILDEAU_APP_DB_PASSWORD": "app-fictif-preprod",
    "FILDEAU_DB_RUNTIME_PASSWORD": "runtime-fictif-preprod",
}


def load(name: str, filename: str):
    """Charge un script de deploy/bin comme module (ils ne sont pas dans un paquet)."""
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, BIN / filename)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


fildeau = load("fildeau_ops", "fildeau.py")
deploy_entry = load("fildeau_deploy_entry", "deploy_entry.py")
NEXT = fildeau.NEXT_SERVICE


def changed(manifest: dict, **tables: int) -> dict:
    return {**manifest, "tables": {**manifest["tables"], **tables}}


def files_changed(manifest: dict, count: int = 2) -> dict:
    """Pièce jointe ajoutée ou supprimée : nombre et empreinte des fichiers différents."""
    return {**manifest, "files": {"count": count, "sha256": f"{count:x}" * 64}}


def run(*argv: str, server: FakeServer) -> int:
    return fildeau.main(list(argv), system=server)


def result_line(capsys) -> str:
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("RESULT")]
    assert len(lines) == 1, lines
    return lines[0]


def state(root: Path, name: str) -> str | None:
    path = root / "state" / name
    return path.read_text(encoding="utf-8").strip() if path.exists() else None


def write_env(root: Path, **changes: str | None) -> None:
    """Modifie le config/.env d'une instance (None : clé retirée)."""
    values = fildeau.read_env(root / "config" / ".env")
    for key, value in changes.items():
        if value is None:
            values.pop(key, None)
        else:
            values[key] = value
    (root / "config" / ".env").write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8"
    )


def is_locked(path: Path) -> bool:
    """Vrai si un verrou (flock) est tenu sur ce fichier par un autre descripteur."""
    if not path.exists():
        return False
    with open(path, "a", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(handle, fcntl.LOCK_UN)
    return False


def assert_in_order(operations: list[str], expected: list[str]) -> None:
    """Chaque opération attendue apparaît après la précédente (d'autres peuvent s'intercaler)."""
    position = -1
    for operation in expected:
        assert operation in operations[position + 1 :], f"{operation} absent après {position}"
        position = operations.index(operation, position + 1)


class FakeServer:
    """Remplace fildeau.System : reconnaît chaque commande et note l'ordre des opérations."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.calls: list[list[str]] = []
        self.ops: list[str] = []
        self.images: list[str | None] = []
        self.fail: dict[str, int] = {}
        # Codes de retour des appels successifs d'une opération (0 : réussite), puis normal.
        self.fail_calls: dict[str, list[int]] = {}
        self.raise_on: dict[str, Exception] = {}
        self.local_images: set[str] = set()
        self.registry = set(REVISIONS)
        self.containers: list[str] = []
        self.mounts: list[list[dict]] = []
        self.manifests: list[dict] = []
        self.temp_manifests: list[dict] = []
        self.manifest = MANIFEST
        self.restored_manifest: dict | None = None
        self.unhealthy = False
        self.unhealthy_digests: set[str] = set()
        self.empty_dump = False
        self.hide_manifest = False
        self.snapshots: list[dict] = []
        self.backed_up: dict[str, dict] = {}
        self.notified: list[str] = []
        self.notify_error: Exception | None = None
        self.passthrough_calls: list[tuple[list[str], str | None]] = []
        self.passthrough_envs: list[dict[str, str]] = []
        self.logs: list[str] = []
        self.clock = 0.0
        self.sleeps: list[tuple[int, float]] = []
        # Déploiement sans interruption (D-071) : image servie par service, aiguillage de Caddy.
        self.running: dict[str, str | None] = {"app": None, NEXT: None}
        self.switches: list[frozenset[str]] = []
        self.caddy_mounts: list[str] | None = list(CADDY_MOUNTS)
        # Rapport de pending_migrations ; None : image sans la commande (antérieure à D-071).
        self.pending_report: dict | None = {"pending": [], "incompatible": []}
        self.local_now: datetime | None = OFF_HOURS
        # Copie hors du serveur (D-009) : dépôt restic S3 simulé.
        self.envs: list[dict | None] = []
        self.offsite_ready = False
        self.offsite: list[dict] = []
        self.offsite_drops_copies = False
        # Saisies au clavier (sans écho), surveillance de l'application (FR-054).
        self.answers: list[str] = []
        self.prompts: list[str] = []
        self.app_up = True
        self.probes: list[str] = []
        self.temp_app_digest: str | None = None
        self.stop_after_sleeps: int | None = None
        self.root_user = False
        # Motifs de la surveillance (spec 006) : corps des signaux, mesures simulées.
        self.bodies: list[str | None] = []
        self.accepts = True
        self.wall = NOW
        self.certificate_end: float | None = NOW + 60 * DAY
        # Fin du certificat d'un nom en particulier (domaine à plusieurs noms) ; sinon la même.
        self.certificate_ends: dict[str, float | None] = {}
        self.certificate_hosts: list[str] = []
        self.disks: dict[str, tuple[int, float] | None] = {
            str(root): (1, 40.0), "/var/lib/docker": (1, 40.0), "/": (1, 40.0),
        }  # fmt: skip
        self.compose_containers = "c1 app\nc2 db\nc3 caddy\n"
        self.container_logs: dict[str, str] = {"c1": ""}
        # Redémarrages par Docker : nombre, heure de départ et service de chaque conteneur.
        self.restarts = {"c1": "0 2026-12-18T09:55:00.123456789Z app"}
        self.open_ports: set[tuple[str, int]] = set()
        self.github: dict[str, object] = {fildeau.SCAN_RUNS: {"workflow_runs": [SCAN_RUN]}}
        self.github_calls: list[str] = []
        # Relève des bons (spec 009) : réponses successives de intake_fetch (code, sortie).
        self.intake_answers: list[tuple[int, str]] = []
        # Notifications (spec 004) : réponses successives (code, sortie, erreurs) de push_keys,
        # de push_keys --check et de notifications_tick.
        self.push_answers: list[tuple[int, str, str]] = []
        self.check_answers: list[tuple[int, str, str]] = []
        self.tick_answers: list[tuple[int, str, str]] = []
        # Entretiens périodiques (lot F14) : réponses successives de create_maintenance_requests.
        self.recurring_answers: list[tuple[int, str, str]] = []
        # Relecture de bexio (lot F13) : réponses successives de bexio_sync.
        self.bexio_answers: list[tuple[int, str, str]] = []
        self.purge_answers: list[tuple[int, str, str]] = []
        # Empreinte complète des fichiers (D19) : durée simulée de chaque calcul, en secondes.
        self.fingerprint_delay = 0.0
        self.media_added_during_backup = False
        self.restored_extra_file = False
        # Verrous relevés à chaque commande (spec 013) : fichiers surveillés, état tenu ou non.
        self.watched_locks: list[Path] = []
        self.locks_held: list[tuple[bool, ...]] = []
        # SQL des rôles reçu par psql sur l'entrée standard (étape roles, spec 013).
        self.roles_scripts: list[str] = []
        # manage.py fictitious_check (préproduction) : code, sortie standard.
        self.fictitious_answer: tuple[int, str] = (0, "comptes=12 non_fictifs=0\n")
        # manage.py essential_journeys (préproduction) : code, sortie standard, erreurs.
        self.journeys_answer: tuple[int, str, str] = (0, JOURNEYS_OK, "")
        self.recreate_scripts: list[str] = []
        # État simulé de la base pour db-mode : journal protégé (déclencheurs, droits
        # retirés) et rôle de connexion de chaque copie de l'application, lu dans
        # config/.env à son démarrage, comme docker compose.
        self.journal_protected = False
        self.app_users = dict.fromkeys(("app", NEXT), self.env_db_user())
        # Rôles absents de la base : une base neuve n'a le rôle d'exécution qu'après l'étape
        # roles (premier déploiement de la préproduction, 19.12.2026). PostgreSQL refuse alors
        # la connexion d'un conteneur éphémère ou de l'application sous ce rôle.
        self.missing_roles: set[str] = set()
        self.db_state_answer: str | None = None
        self.db_state_scripts: list[str] = []

    # --- Interface de fildeau.System ---------------------------------------------------

    def log(self, message: str) -> None:
        self.logs.append(message)

    def now(self) -> float:
        self.clock += 1
        return self.clock

    def local_time(self) -> datetime | None:
        return self.local_now

    def sleep(self, seconds: float) -> None:
        self.clock += seconds
        self.sleeps.append((len(self.ops), seconds))
        if self.stop_after_sleeps is not None:
            self.stop_after_sleeps -= 1
            if self.stop_after_sleeps < 0:
                raise fildeau.Interrupted(fildeau.INTERRUPTED, "arrêt simulé")

    def notify(self, url: str, body: str | None = None) -> bool:
        self.notified.append(url)
        self.bodies.append(body)
        if self.notify_error is not None:
            raise self.notify_error
        return self.accepts

    def certificate_expiry(self, host: str, port: int = 443, cafile=None) -> float | None:
        self.certificate_hosts.append(host)
        return self.certificate_ends.get(host, self.certificate_end)

    def disk_usage(self, path: str) -> tuple[int, float] | None:
        return self.disks.get(path)

    def fetch_json(self, url: str) -> object | None:
        self.github_calls.append(url)
        return self.github.get(url)

    def epoch(self) -> float:
        return self.wall

    def ask_secret(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.answers.pop(0) if self.answers else ""

    def probe(self, url: str) -> bool:
        self.probes.append(url)
        return self.app_up

    def reaches(self, host: str, port: int) -> bool:
        return (host, port) in self.open_ports

    def is_root(self) -> bool:
        return self.root_user

    def passthrough(self, args, *, env) -> int:
        self.passthrough_calls.append((list(args), env.get("FILDEAU_IMAGE")))
        self.passthrough_envs.append(dict(env))
        return 0

    def run(self, args, *, env=None, stdin_path=None, stdout_path=None):
        args = list(args)
        operation = self.classify(args)
        image = (env or {}).get("FILDEAU_IMAGE")
        self.calls.append(args)
        self.ops.append(operation)
        self.images.append(image)
        self.envs.append(env)
        self.switches.append(self.switch_files())
        self.locks_held.append(tuple(is_locked(path) for path in self.watched_locks))
        if operation in self.raise_on:
            raise self.raise_on[operation]
        if operation in self.fail:
            return fildeau.Result(self.fail[operation], "", f"{operation} : échec simulé")
        if self.fail_calls.get(operation):
            code = self.fail_calls[operation].pop(0)
            if code:
                return fildeau.Result(code, "", f"{operation} : échec simulé")
        if (refusal := self.refused_connection(args, env)) is not None:
            return refusal
        handler = getattr(self, "do_" + operation.replace("-", "_"), None)
        if handler is None:
            return fildeau.Result(0)
        return handler(args, image=image, stdin_path=stdin_path, stdout_path=stdout_path)

    def refused_connection(self, args: list[str], env) -> fildeau.Result | None:
        """Conteneur éphémère sur la vraie base (docker compose run) sous un rôle absent : refus
        de PostgreSQL, comme sur le serveur. Rôle passé par son nom (-e FILDEAU_DB_USER), sinon
        celui de config/.env (compose.yaml)."""
        if args[:2] != ["docker", "compose"] or args[8] != "run":
            return None
        user = (env or {})["FILDEAU_DB_USER"] if "FILDEAU_DB_USER" in args else self.env_db_user()
        if user not in self.missing_roles:
            return None
        return fildeau.Result(1, "", f'FATAL: password authentication failed for user "{user}"')

    def switch_files(self) -> frozenset[str]:
        switch = self.root / "state" / "switch"
        if not switch.is_dir():
            return frozenset()
        return frozenset(path.name for path in switch.iterdir())

    # --- Reconnaissance des commandes --------------------------------------------------

    @staticmethod
    def classify(args: list[str]) -> str:
        words = set(args)
        if args[0] == "restic":
            # Dépôt hors du serveur : stockage S3 (D-009).
            return ("offsite-" if args[2].startswith("s3:") else "restic-") + args[5]
        if args[:2] == ["docker", "compose"]:
            sub = args[8:]
            services = set(sub[1:])
            if sub[0] == "up":
                if "app" in services:
                    return "up-app"
                return "up-next" if NEXT in services else "up-services"
            if sub[0] == "stop":
                if {"app", NEXT} <= services:
                    return "stop-both"
                return "stop-next" if NEXT in services else "stop-app"
            if sub[0] == "config":
                return "config"
            if sub[0] == "exec" and "push_keys" in words:
                return "push-keys"
            if sub[0] == "exec" and "psql" in words and "--tuples-only" in words:
                return "db-state"  # contrôles de db-mode : connexions, déclencheurs, journal
            if sub[0] == "exec" and "psql" in words:
                # reset recrée la base depuis la base postgres ; roles agit dans fildeau.
                return "recreate-db" if sub[-1] == "postgres" else "roles"
            if sub[0] == "run":
                if "fictitious_check" in words:
                    return "fictitious"
                if "essential_journeys" in words:
                    return "journeys"
                if any(word.startswith("seed_demo") for word in words):
                    return "seed"
                if "intake_fetch" in words:
                    return "intake"
                if "push_keys" in words:
                    return "push-check"
                if "notifications_tick" in words:
                    return "notifications"
                if "create_maintenance_requests" in words:
                    return "recurring"
                if "bexio_sync" in words:
                    return "bexio"
                if "purge_expired" in words:
                    return "purge"
                return "fingerprint" if "data_fingerprint" in words else "migrate"
            if "pg_dump" in words:
                return "dump"
            if "pg_restore" in words:
                return "check-dump"
            return "health-next" if NEXT in services else "health"
        kind = args[1]
        if kind == "image":
            return "image-" + args[2]
        if kind == "ps" and any(arg.endswith("service=caddy") for arg in args):
            return "ps-caddy"
        if kind == "ps" and "--quiet" in words and "label=com.docker.compose.oneoff=False" in words:
            return "ps-restarts"
        if kind == "ps" and "label=com.docker.compose.oneoff=False" in words:
            return "ps-services"
        if kind == "inspect" and args[3].startswith("{{range .Mounts}}"):
            return "inspect-caddy"
        if kind == "inspect" and "RestartCount" in args[3]:
            return "inspect-restarts"
        if kind in {"network", "run", "exec"}:
            if kind == "network":
                return "network-" + args[2]
            if kind == "run" and "--detach" in words:
                serves_app = any(arg.startswith(fildeau.IMAGE_REPOSITORY) for arg in args)
                return "temp-app" if serves_app else "temp-db"
            if kind == "run":
                if "data_fingerprint" in words:
                    return "temp-fingerprint"
                return "temp-pending" if "pending_migrations" in words else "temp-migrate"
            if "-c" in words:
                return "temp-health"
            return "temp-ready" if "pg_isready" in words else "temp-restore"
        if kind == "stop":
            return "temp-stop"
        return kind  # ps, inspect, pull

    def ok(self, stdout: str = ""):
        return fildeau.Result(0, stdout, "")

    # --- Docker ------------------------------------------------------------------------

    def do_ps(self, args, **_):
        return self.ok("\n".join(self.containers))

    def do_inspect(self, args, **_):
        return self.ok("\n".join(json.dumps(mounts) for mounts in self.mounts))

    def do_ps_services(self, args, **_):
        return self.ok(self.compose_containers)

    def do_logs(self, args, **_):
        # Journal de l'application : Django et gunicorn écrivent sur la sortie d'erreur.
        container = args[-1]
        if container not in self.container_logs:
            return fildeau.Result(1, "", f"Error: No such container: {container}")
        return fildeau.Result(0, "", self.container_logs[container])

    def do_ps_caddy(self, args, **_):
        return self.ok("" if self.caddy_mounts is None else "caddy1\n")

    def do_inspect_caddy(self, args, **_):
        return self.ok("".join(f"{destination}\n" for destination in self.caddy_mounts or []))

    def do_image_inspect(self, args, **_):
        digest = args[-1].split("@", 1)[1]
        if digest not in self.local_images:
            return fildeau.Result(1, "", "No such image")
        return self.ok(REVISIONS[digest] + "\n")

    def do_image_ls(self, args, **_):
        return self.ok("".join(f"{digest}\n" for digest in sorted(self.local_images)) + "<none>\n")

    def do_image_rm(self, args, **_):
        self.local_images.remove(args[-1].split("@", 1)[1])
        return self.ok()

    def do_ps_restarts(self, args, **_):
        return self.ok("".join(f"{name}\n" for name in self.restarts))

    def do_inspect_restarts(self, args, **_):
        return self.ok(self.restarts[args[-1]] + "\n")

    def do_pull(self, args, **_):
        digest = args[-1].split("@", 1)[1]
        if digest not in self.registry:
            return fildeau.Result(1, "", "manifest unknown")
        self.local_images.add(digest)
        return self.ok()

    def do_intake(self, args, **_):
        if self.intake_answers:
            code, out = self.intake_answers.pop(0)
            return fildeau.Result(code, out, "")
        if "--check" in args:
            return self.ok("RESULT intake check ok\n")
        if "--disable" in args:
            return self.ok("RESULT intake off\n")
        return self.ok("RESULT intake ok emails=0 bons=0 lignes=0\n")

    def do_push_keys(self, args, **_):
        if self.push_answers:
            return fildeau.Result(*self.push_answers.pop(0))
        return self.ok(PUSH_OUTPUT)

    def do_push_check(self, args, **_):
        if self.check_answers:
            return fildeau.Result(*self.check_answers.pop(0))
        # Nouveau conteneur : il lit config/push.env lui-même (env_file de compose.yaml).
        values = fildeau.read_env(self.root / "config" / "push.env")
        if values.get("FILDEAU_PUSH_PRIVATE_KEY") == PUSH_PRIVATE:
            return self.ok("RESULT push keys ok\n")
        return fildeau.Result(1, "RESULT push keys missing\n", "")

    def do_notifications(self, args, **_):
        if self.tick_answers:
            return fildeau.Result(*self.tick_answers.pop(0))
        return self.ok(TICK_OK)

    def do_purge(self, args, **_):
        if self.purge_answers:
            return fildeau.Result(*self.purge_answers.pop(0))
        return self.ok("Sessions expirées supprimées ; 0 trace(s) ancienne(s) supprimée(s).\n")

    def do_recurring(self, args, **_):
        if self.recurring_answers:
            return fildeau.Result(*self.recurring_answers.pop(0))
        return self.ok(RECURRING_OK)

    def do_bexio(self, args, **_):
        if self.bexio_answers:
            return fildeau.Result(*self.bexio_answers.pop(0))
        return self.ok("RESULT bexio off\n")

    def do_fingerprint(self, args, **_):
        self.clock += self.fingerprint_delay
        manifest = self.manifests.pop(0) if self.manifests else self.manifest
        return self.ok(json.dumps(manifest))

    def do_temp_fingerprint(self, args, **_):
        if any(arg.endswith(":/data/media:ro") for arg in args):
            # restore-test : fichiers restaurés montés.
            manifest = self.restored_manifest or self.manifest
        elif self.temp_manifests:
            manifest = self.temp_manifests.pop(0)
        else:
            manifest = self.manifest
        return self.ok(json.dumps(manifest))

    def do_temp_pending(self, args, **_):
        if self.pending_report is None:
            return fildeau.Result(1, "", UNKNOWN_COMMAND)
        return self.ok(json.dumps(self.pending_report))

    def do_dump(self, args, *, stdout_path, **_):
        stdout_path.write_bytes(b"" if self.empty_dump else DUMP)
        return self.ok()

    def do_config(self, args, **_):
        return self.ok(json.dumps({"services": {"db": {"image": DB_IMAGE}}}))

    # --- Application et sa copie app-next (D-071) --------------------------------------

    def do_up_app(self, args, *, image, **_):
        self.running["app"] = image
        self.app_users["app"] = self.env_db_user()
        return self.ok()

    def do_up_next(self, args, *, image, **_):
        self.running[NEXT] = image
        self.app_users[NEXT] = self.env_db_user()
        return self.ok()

    def env_db_user(self) -> str:
        """Rôle de connexion de l'application d'après config/.env (compose.yaml)."""
        values = fildeau.read_env(self.root / "config" / ".env")
        if values.get("FILDEAU_DB_MODE", "single") == "single":
            return "fildeau_app"
        return values.get("FILDEAU_DB_RUNTIME_USER", "fildeau_runtime")

    def do_db_state(self, args, stdin_path=None, **_):
        self.db_state_scripts.append(Path(stdin_path).read_text(encoding="utf-8"))
        if self.db_state_answer is not None:
            return self.ok(self.db_state_answer)
        users = [self.app_users[name] for name in ("app", NEXT) if self.running.get(name)]
        lines = [f"connexions {user} {users.count(user)}" for user in sorted(set(users))]
        if self.journal_protected:
            lines += [
                "trigger fildeau_journal_no_truncate O",
                "trigger fildeau_journal_no_update O",
            ]
        lines.append("journal " + ("42501" if self.journal_protected else "00000"))
        return self.ok("\n".join(lines) + "\n")

    def do_stop_app(self, args, **_):
        self.running["app"] = None
        return self.ok()

    def do_stop_next(self, args, **_):
        self.running[NEXT] = None
        return self.ok()

    def do_stop_both(self, args, **_):
        self.running = dict.fromkeys(self.running)
        return self.ok()

    def do_journeys(self, args, **_):
        return fildeau.Result(*self.journeys_answer)

    def do_recreate_db(self, args, stdin_path=None, **_):
        self.recreate_scripts.append(Path(stdin_path).read_text(encoding="utf-8"))
        return self.ok()

    def do_fictitious(self, args, **_):
        code, stdout = self.fictitious_answer
        return fildeau.Result(code, stdout, "")

    def do_roles(self, args, stdin_path=None, **_):
        script = Path(stdin_path).read_text(encoding="utf-8")
        self.roles_scripts.append(script)
        self.journal_protected = "REVOKE UPDATE, DELETE, TRUNCATE" in script
        if f'CREATE ROLE "{fildeau.RUNTIME_ROLE}"' in script:
            self.missing_roles.discard(fildeau.RUNTIME_ROLE)
        return self.ok()

    def do_health(self, args, **_):
        return self.health_of("app")

    def do_health_next(self, args, **_):
        return self.health_of(NEXT)

    def health_of(self, service: str):
        image = self.running[service]
        if image is None:
            return fildeau.Result(1, "", f'service "{service}" is not running')
        if self.app_users[service] in self.missing_roles:
            return fildeau.Result(1, "", "password authentication failed")
        digest = image.split("@", 1)[1]
        if self.unhealthy or digest in self.unhealthy_digests:
            return fildeau.Result(1, "", "Connection refused")
        return self.ok(json.dumps({"status": "ok", "version": REVISIONS[digest]}))

    # --- restic ------------------------------------------------------------------------

    def do_restic_backup(self, args, **_):
        snapshot = f"snap{len(self.snapshots) + 1}"
        paths = [arg for arg in args[6:] if arg.startswith("/") or ":" in arg[:3]]
        staging = self.root / "backups" / "staging"
        if self.media_added_during_backup:
            # Pièce jointe ajoutée pendant la sauvegarde (une seule fois).
            self.media_added_during_backup = False
            (self.root / "data" / "media" / "photo.jpg").write_bytes(b"JPEG fictif")
        self.backed_up[snapshot] = {
            "manifest": (staging / "manifest.json").read_text(encoding="utf-8"),
            "paths": paths,
        }
        minute = 30 + len(self.snapshots)
        # Format de restic (RFC 3339, nanosecondes).
        self.snapshots.append(
            {"id": snapshot, "time": f"2026-12-11T02:{minute:02d}:00.123456789+01:00"}
        )
        lines = [
            {"message_type": "status", "percent_done": 1},
            {"message_type": "summary", "snapshot_id": snapshot},
        ]
        return self.ok("\n".join(json.dumps(line) for line in lines))

    def do_restic_ls(self, args, **_):
        snapshot = args[-1]
        nodes = [{"struct_type": "snapshot", "id": snapshot}]
        for path in self.backed_up[snapshot]["paths"]:
            if self.hide_manifest and path.endswith("manifest.json"):
                continue
            nodes.append({"struct_type": "node", "path": path})
        return self.ok("\n".join(json.dumps(node) for node in nodes))

    def do_restic_dump(self, args, *, stdout_path, **_):
        stdout_path.write_bytes(DUMP)
        return self.ok()

    def do_restic_snapshots(self, args, **_):
        return self.ok(json.dumps(self.snapshots))

    def do_restic_restore(self, args, **_):
        snapshot, target = args[6], Path(args[-1])
        staging = target / (self.root / "backups" / "staging").relative_to(self.root.anchor)
        media = target / (self.root / "data" / "media").relative_to(self.root.anchor)
        staging.mkdir(parents=True)
        media.mkdir(parents=True)
        (staging / "manifest.json").write_text(self.backed_up[snapshot]["manifest"], "utf-8")
        (staging / "fildeau.dump").write_bytes(DUMP)
        (media / "devis.pdf").write_bytes(b"%PDF fictif")
        if self.restored_extra_file:
            (media / "inattendu.txt").write_bytes(b"?")
        return self.ok()

    # --- Application servie sur la base temporaire (restore-test) ----------------------

    def do_temp_app(self, args, **_):
        image = next(arg for arg in args if arg.startswith(fildeau.IMAGE_REPOSITORY))
        self.temp_app_digest = image.split("@", 1)[1]
        return self.ok("conteneur\n")

    def do_temp_health(self, args, **_):
        if self.unhealthy:
            return fildeau.Result(1, "", "Connection refused")
        return self.ok(json.dumps({"status": "ok", "version": REVISIONS[self.temp_app_digest]}))

    # --- Dépôt restic hors du serveur (D-009) -----------------------------------------

    def do_offsite_cat(self, args, **_):
        if not self.offsite_ready:
            return fildeau.Result(10, "", "Fatal: repository does not exist")
        return self.ok("{}")

    def do_offsite_init(self, args, **_):
        self.offsite_ready = True
        return self.ok()

    def do_offsite_copy(self, args, **_):
        if self.offsite_drops_copies:
            return self.ok()
        for snapshot in self.snapshots:
            if not any(copy["original"] == snapshot["id"] for copy in self.offsite):
                self.offsite.append(
                    {"id": "copie-" + snapshot["id"], "original": snapshot["id"],
                     "time": snapshot["time"]}
                )  # fmt: skip
        return self.ok()

    def do_offsite_snapshots(self, args, **_):
        return self.ok(json.dumps(self.offsite))

    def do_offsite_restore(self, args, **kwargs):
        copy = next(item for item in self.offsite if item["id"] == args[6])
        return self.do_restic_restore([*args[:6], copy["original"], *args[7:]], **kwargs)

    # --- Aides aux assertions ----------------------------------------------------------

    def index(self, operation: str, start: int = 0) -> int:
        return self.ops.index(operation, start)

    def images_for(self, operation: str) -> list[str | None]:
        return [image for op, image in zip(self.ops, self.images, strict=True) if op == operation]

    def call_for(self, operation: str) -> list[str]:
        return self.calls[self.ops.index(operation)]

    def calls_for(self, operation: str) -> list[list[str]]:
        return [call for call, op in zip(self.calls, self.ops, strict=True) if op == operation]

    def compose_calls(self) -> list[tuple[list[str], dict]]:
        """Appels de docker compose (relayés compris) et leur environnement."""
        calls = [
            (call, env or {})
            for call, env in zip(self.calls, self.envs, strict=True)
            if call[:2] == ["docker", "compose"]
        ]
        return calls + [
            (call, env)
            for (call, _), env in zip(self.passthrough_calls, self.passthrough_envs, strict=True)
        ]

    def compose_projects(self) -> set[str]:
        """Projets visés par docker compose (--project-name)."""
        return {call[call.index("--project-name") + 1] for call, _ in self.compose_calls()}

    def compose_values(self, name: str) -> set[str | None]:
        """Valeurs d'une variable dans l'environnement de chaque appel de docker compose."""
        return {env.get(name) for _, env in self.compose_calls()}

    def docker_projects(self) -> set[str]:
        """Projets des filtres de docker (étiquette com.docker.compose.project)."""
        prefix = "label=com.docker.compose.project="
        return {
            argument.removeprefix(prefix)
            for call in self.calls
            for argument in call
            if argument.startswith(prefix)
        }

    def switches_at(self, operation: str) -> list[frozenset[str]]:
        """Fichiers d'aiguillage présents à chaque appel de l'opération."""
        return [
            switch for op, switch in zip(self.ops, self.switches, strict=True) if op == operation
        ]

    def slept_between(self, first: int, last: int) -> float:
        return sum(seconds for position, seconds in self.sleeps if first < position <= last)
