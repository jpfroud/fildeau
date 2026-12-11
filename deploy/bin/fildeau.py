#!/usr/bin/env python3
"""Commande d'exploitation du dev partagé de Fildeau.

Sous-commandes : deploy, rollback, backup, restore-test et compose (contrat :
specs/001-v1-intervention-complete/contracts/ops.md ; mode d'emploi :
docs/operations/runbook.md). Tourne sous l'utilisateur deploy, bibliothèque standard
seulement (Python 3.12+). Chaque sous-commande journalise (journalctl -t fildeau), sort avec
un code non nul en cas d'échec et termine par une ligne RESULT. Aucune valeur propre au
serveur dans ce fichier : le domaine et les secrets sont dans config/.env, sur le serveur.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import secrets
import shutil
import signal
import subprocess  # Appels à docker et restic seulement, sans shell.  # nosec B404
import sys
import tempfile
import time
import urllib.request
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

IMAGE_REPOSITORY = "ghcr.io/jpfroud/fildeau"
PROJECT = "fildeau"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
TAG = re.compile(r"[A-Za-z0-9._-]{1,64}")
BACKUP_ATTEMPTS = 3
HEALTH_TIMEOUT = 120
DATABASE_TIMEOUT = 90
WAIT_TIMEOUT = "180"
RETENTION = ("--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "12")

# Codes de sortie (contracts/ops.md).
OK = 0
REFUSED = 2
LOCKED = 3
IMAGE_MISSING = 4
REHEARSAL_FAILED = 5
BACKUP_FAILED = 6
MIGRATION_FAILED = 7
UNHEALTHY = 8
INTERRUPTED = 143

# Interroge /healthz depuis le conteneur de l'application, avec le domaine autorisé.
HEALTH_SCRIPT = (
    "import sys, urllib.request\n"
    "request = urllib.request.Request("
    "'http://127.0.0.1:8000/healthz', headers={'Host': sys.argv[1]})\n"
    "print(urllib.request.urlopen(request, timeout=5).read().decode())\n"
)


class OpsError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


class Interrupted(OpsError):
    """Arrêt demandé (SIGTERM) : traité comme l'échec de l'étape en cours."""


@dataclass
class Result:
    returncode: int
    stdout: str = ""
    stderr: str = ""


@dataclass
class TemporaryDatabase:
    name: str
    password: str


def emit(text: str, stream) -> None:
    """Écrit sans jamais interrompre l'opération si la connexion SSH est perdue."""
    try:
        print(text, file=stream, flush=True)
    except OSError:
        # Sortie fermée : la suite ne part plus que dans le journal système.
        with contextlib.suppress(OSError, ValueError):
            os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())


class System:
    """Appels externes (docker, restic, réseau, horloge) ; simulés dans les tests."""

    def run(
        self,
        args: Sequence[str],
        *,
        env: dict[str, str] | None = None,
        stdin_path: Path | None = None,
        stdout_path: Path | None = None,
    ) -> Result:
        with contextlib.ExitStack() as stack:
            stdin = stack.enter_context(open(stdin_path, "rb")) if stdin_path else None
            stdout = stack.enter_context(open(stdout_path, "wb")) if stdout_path else None
            try:
                # Liste d'arguments construite ici, sans shell ; docker et restic viennent du PATH.
                completed = subprocess.run(  # noqa: S603  # nosec B603
                    list(args),
                    env=env,
                    stdin=stdin if stdin is not None else subprocess.DEVNULL,
                    stdout=stdout if stdout is not None else subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,
                )
            except FileNotFoundError:
                return Result(127, "", f"{args[0]} introuvable")
        text = "" if stdout_path else completed.stdout.decode("utf-8", "replace")
        return Result(completed.returncode, text, completed.stderr.decode("utf-8", "replace"))

    def passthrough(self, args: Sequence[str], *, env: dict[str, str]) -> int:
        # Exploitation manuelle : entrée et sorties du terminal, sans shell.
        return subprocess.run(list(args), env=env, check=False).returncode  # noqa: S603  # nosec B603

    def notify(self, url: str) -> None:
        # Adresse https:// vérifiée par l'appelant (Ops.signal_monitor).
        request = urllib.request.Request(url, headers={"User-Agent": "fildeau"})  # noqa: S310
        with urllib.request.urlopen(request, timeout=10):  # noqa: S310  # nosec B310
            pass

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def now(self) -> float:
        return time.monotonic()

    def log(self, message: str) -> None:
        emit(f"{datetime.now().astimezone():%Y-%m-%d %H:%M:%S} {message}", sys.stderr)
        if "INVOCATION_ID" not in os.environ:
            # Hors systemd (déploiement par SSH, terminal) : journal système, identifiant fildeau.
            with contextlib.suppress(ImportError, OSError):
                import syslog

                syslog.openlog("fildeau")
                syslog.syslog(message)


def image_ref(digest: str) -> str:
    return f"{IMAGE_REPOSITORY}@{digest}"


def compare_manifests(before: dict, after: dict) -> list[str]:
    """Écarts entre deux manifestes de data_fingerprint.

    Les tables volatiles et les métadonnées recréées par Django sont déjà exclues des manifestes
    (IGNORED_TABLES dans apps/core/fingerprint.py, seule liste tenue).

    Même règle que apps/core/fingerprint.py : une table ajoutée par une migration est
    acceptée ; une table disparue, un comptage ou une empreinte de fichiers différents comptent.
    """
    problems: list[str] = []
    after_tables = after.get("tables", {})
    for table, count in sorted(before.get("tables", {}).items()):
        if table not in after_tables:
            problems.append(f"table disparue : {table}")
        elif after_tables[table] != count:
            problems.append(f"{table} : {count} ligne(s) avant, {after_tables[table]} après")
    if before.get("files") != after.get("files"):
        problems.append("fichiers : nombre ou empreinte différents")
    return problems


def parse_manifest(text: str, code: int) -> dict:
    try:
        manifest = json.loads(text)
    except ValueError:
        raise OpsError(code, "empreinte des données illisible") from None
    if (
        not isinstance(manifest, dict)
        or not isinstance(manifest.get("tables"), dict)
        or not isinstance(manifest.get("files"), dict)
    ):
        raise OpsError(code, "empreinte des données incomplète")
    return manifest


def refused_compose(args: Sequence[str]) -> str | None:
    """Raison du refus d'une commande docker compose qui pourrait effacer des données."""
    words = list(args)
    tokens = set(words)
    volume_flag = any(
        word in ("-v", "--volumes")
        or word.startswith("--volumes=")
        or (word.startswith("-") and not word.startswith("--") and "v" in word[1:])
        for word in words
    )
    if volume_flag and tokens & {"down", "rm"}:
        return "la suppression des volumes (down -v, rm -v) est interdite"
    if tokens & {"volume", "volumes"} and tokens & {"rm", "remove", "prune"}:
        return "la suppression de volumes est interdite"
    if "prune" in tokens:
        return "prune est interdit sur le dev partagé"
    return None


def write_private(path: Path, values: dict[str, str]) -> None:
    """Fichier d'environnement lisible par deploy seulement (secrets jamais en argument)."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.writelines(f"{key}={value}\n" for key, value in values.items())


@dataclass
class Ops:
    root: Path
    system: System
    durations: dict[str, int] = field(default_factory=dict)
    step_name: str = ""

    # --- Chemins ------------------------------------------------------------------------

    @property
    def marker(self) -> Path:
        return self.root / "PROTECTED_DATA"

    @property
    def compose_file(self) -> Path:
        return self.root / "deploy" / "compose.yaml"

    @property
    def env_file(self) -> Path:
        return self.root / "config" / ".env"

    @property
    def config_dir(self) -> Path:
        return self.root / "config"

    @property
    def state_dir(self) -> Path:
        return self.root / "state"

    @property
    def media_dir(self) -> Path:
        return self.root / "data" / "media"

    @property
    def staging(self) -> Path:
        return self.root / "backups" / "staging"

    @property
    def restore_dir(self) -> Path:
        return self.root / "restore-test"

    # --- Outils ---------------------------------------------------------------------------

    def log(self, message: str) -> None:
        self.system.log(message)

    @contextlib.contextmanager
    def step(self, name: str) -> Iterator[None]:
        self.step_name = name
        self.log(f"étape : {name}")
        started = self.system.now()
        try:
            yield
        finally:
            self.durations[name] = round(self.system.now() - started)

    def durations_text(self) -> str:
        return ",".join(f"{name}={seconds}" for name, seconds in self.durations.items()) or "-"

    def run(
        self,
        args: Sequence[str],
        *,
        what: str,
        code: int,
        check: bool = True,
        env: dict[str, str] | None = None,
        stdin_path: Path | None = None,
        stdout_path: Path | None = None,
    ) -> Result:
        result = self.system.run(args, env=env, stdin_path=stdin_path, stdout_path=stdout_path)
        if check and result.returncode != 0:
            detail = " / ".join(result.stderr.strip().splitlines()[-3:])
            raise OpsError(code, f"{what} : échec ({result.returncode}) {detail}".strip())
        return result

    def docker(self, *args: str, code: int, check: bool = True, **kwargs) -> Result:
        what = f"docker {args[0]}"
        return self.run(["docker", *args], what=what, code=code, check=check, **kwargs)

    def compose_base(self) -> list[str]:
        return [
            "docker",
            "compose",
            "--project-name",
            PROJECT,
            "--file",
            str(self.compose_file),
            "--env-file",
            str(self.env_file),
        ]

    def compose(self, *args: str, digest: str, code: int, check: bool = True, **kwargs) -> Result:
        env = {**os.environ, "FILDEAU_IMAGE": image_ref(digest)}
        return self.run(
            [*self.compose_base(), *args],
            what=f"docker compose {args[0]}",
            code=code,
            check=check,
            env=env,
            **kwargs,
        )

    def restic(self, *args: str, code: int = BACKUP_FAILED, **kwargs) -> Result:
        password = self.config_dir / "restic-password"
        repository = self.root / "backups" / "restic"
        command = ["restic", "--repo", str(repository), "--password-file", str(password), *args]
        return self.run(command, what=f"restic {args[0]}", code=code, **kwargs)

    def server_settings(self) -> dict[str, str]:
        values: dict[str, str] = {}
        with contextlib.suppress(FileNotFoundError):
            for line in self.env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    values[key.strip()] = value.strip()
        return values

    # --- État et contrôles ----------------------------------------------------------------

    def read_state(self, name: str) -> str | None:
        try:
            value = (self.state_dir / name).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return None
        if not DIGEST.fullmatch(value):
            raise OpsError(REFUSED, f"état illisible : state/{name}")
        return value

    def write_state(self, current: str, previous: str | None) -> None:
        """Seul propriétaire du digest en service ; écrit seulement après un succès."""
        self.state_dir.mkdir(parents=True, exist_ok=True)
        for name, value in (("previous", previous), ("current", current)):
            if value is None:
                continue
            temporary = self.state_dir / f".{name}.tmp"
            temporary.write_text(value + "\n", encoding="utf-8")
            os.replace(temporary, self.state_dir / name)

    def check_environment(self) -> None:
        if not self.marker.is_file():
            raise OpsError(REFUSED, "environnement non reconnu : marqueur PROTECTED_DATA absent")
        self.check_no_docker_volume()

    def check_no_docker_volume(self) -> None:
        label = f"label=com.docker.compose.project={PROJECT}"
        ids = self.docker("ps", "--all", "--quiet", "--filter", label, code=REFUSED).stdout.split()
        if not ids:
            return
        output = self.docker("inspect", "--format", "{{json .Mounts}}", *ids, code=REFUSED).stdout
        for line in output.splitlines():
            try:
                mounts = json.loads(line) or []
            except ValueError:
                raise OpsError(REFUSED, "montages des conteneurs illisibles") from None
            for mount in mounts:
                if mount.get("Type") == "volume":
                    destination = mount.get("Destination", "?")
                    raise OpsError(
                        REFUSED,
                        f"volume Docker sur {destination} : les données doivent être des "
                        "montages de l'hôte",
                    )

    @contextlib.contextmanager
    def locked(self) -> Iterator[None]:
        import fcntl  # Serveur Linux seulement.

        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(self.state_dir / "lock", "a", encoding="utf-8") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise OpsError(LOCKED, "une autre opération est en cours (verrou pris)") from None
            yield

    def require_current(self) -> str:
        current = self.read_state("current")
        if current is None:
            raise OpsError(REFUSED, "aucune version en service : déployer d'abord")
        return current

    # --- Images, empreintes, base ---------------------------------------------------------

    def image_revision(self, reference: str) -> Result:
        return self.docker(
            "image",
            "inspect",
            "--format",
            '{{index .Config.Labels "org.opencontainers.image.revision"}}',
            reference,
            code=IMAGE_MISSING,
            check=False,
        )

    def pull(self, digest: str) -> str:
        """Image par digest (tirée si absente) ; renvoie sa révision, attendue par /healthz.

        Un digest désigne un contenu immuable : une image déjà présente est la bonne, ce qui
        permet un retour arrière sans accès au registre.
        """
        reference = image_ref(digest)
        local = self.image_revision(reference)
        if local.returncode != 0:
            self.docker("pull", "--quiet", reference, code=IMAGE_MISSING)
            local = self.image_revision(reference)
        revision = local.stdout.strip() if local.returncode == 0 else ""
        if not revision or revision == "<no value>":
            raise OpsError(IMAGE_MISSING, "image sans révision (étiquette OCI absente)")
        return revision

    def fingerprint(self, digest: str, code: int) -> dict:
        output = self.compose(
            "run", "--rm", "--no-deps", "-T", "app",
            "python", "manage.py", "data_fingerprint",
            digest=digest, code=code,
        ).stdout  # fmt: skip
        return parse_manifest(output, code)

    def check_dump(self, path: Path, digest: str, code: int) -> None:
        self.compose(
            "exec", "-T", "db", "pg_restore", "--list",
            digest=digest, code=code, stdin_path=path,
        )  # fmt: skip

    def dump_database(self, path: Path, digest: str, code: int) -> None:
        self.compose(
            "exec", "-T", "db",
            "pg_dump", "--username", "postgres", "--format", "custom", "fildeau",
            digest=digest, code=code, stdout_path=path,
        )  # fmt: skip
        if not path.is_file() or path.stat().st_size == 0:
            raise OpsError(code, "dump de la base vide")
        self.check_dump(path, digest, code)

    def db_image(self, digest: str, code: int) -> str:
        # La configuration résolue contient des secrets : lue ici, jamais affichée.
        output = self.compose("config", "--format", "json", digest=digest, code=code).stdout
        try:
            return str(json.loads(output)["services"]["db"]["image"])
        except (ValueError, KeyError, TypeError):
            raise OpsError(code, "image de la base introuvable dans compose.yaml") from None

    @contextlib.contextmanager
    def workspace(self, prefix: str) -> Iterator[Path]:
        """Répertoire de travail sous restore-test/, seul endroit nettoyé par cette commande."""
        self.restore_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
        path = Path(tempfile.mkdtemp(prefix=f"{prefix}-{stamp}-", dir=self.restore_dir))
        try:
            yield path
        finally:
            base, target = self.restore_dir.resolve(), path.resolve()
            if base in target.parents:
                # Les dossiers restaurés gardent leurs droits : les rendre modifiables d'abord.
                for directory, _, _ in os.walk(target):
                    with contextlib.suppress(OSError):
                        os.chmod(directory, 0o700)
                shutil.rmtree(target)

    def wait_for_database(self, name: str, code: int) -> None:
        deadline = self.system.now() + DATABASE_TIMEOUT
        while True:
            ready = self.docker(
                "exec", name, "pg_isready", "--host", "127.0.0.1", "--username", "postgres",
                code=code, check=False,
            )  # fmt: skip
            if ready.returncode == 0:
                return
            if self.system.now() >= deadline:
                raise OpsError(code, "base temporaire non prête")
            self.system.sleep(2)

    @contextlib.contextmanager
    def temporary_database(
        self, dump: Path, digest: str, work: Path, code: int
    ) -> Iterator[TemporaryDatabase]:
        """PostgreSQL jetable (même image, en mémoire, réseau interne) restauré depuis un dump."""
        database = TemporaryDatabase(
            name=f"fildeau-temp-{secrets.token_hex(4)}", password=secrets.token_urlsafe(24)
        )
        env_file = work / "db.env"
        write_private(env_file, {"POSTGRES_PASSWORD": database.password})
        image = self.db_image(digest, code)
        self.docker("network", "create", "--internal", database.name, code=code)
        try:
            self.docker(
                "run", "--detach", "--rm", "--name", database.name, "--network", database.name,
                "--env-file", str(env_file), "--tmpfs", "/var/lib/postgresql", image,
                code=code,
            )  # fmt: skip
            try:
                self.wait_for_database(database.name, code)
                self.docker(
                    "exec", "--interactive", database.name,
                    "pg_restore", "--username", "postgres", "--no-owner", "--no-privileges",
                    "--create", "--dbname", "postgres",
                    code=code, stdin_path=dump,
                )  # fmt: skip
                yield database
            finally:
                self.docker("stop", database.name, code=code, check=False)
        finally:
            self.docker("network", "rm", database.name, code=code, check=False)

    def run_app(
        self,
        digest: str,
        database: TemporaryDatabase,
        work: Path,
        command: Sequence[str],
        code: int,
        media: Path | None = None,
    ) -> Result:
        """Lance l'image de l'application contre une base temporaire, jamais la base réelle."""
        env_file = work / "app.env"
        write_private(
            env_file,
            {
                "FILDEAU_DATA_PROTECTED": "1",
                "FILDEAU_DB_HOST": database.name,
                "FILDEAU_DB_NAME": "fildeau",
                "FILDEAU_DB_USER": "postgres",
                "FILDEAU_DB_PASSWORD": database.password,
                "DJANGO_SECRET_KEY": secrets.token_urlsafe(50),
                "DJANGO_ALLOWED_HOSTS": "localhost",
            },
        )
        # Utilisateur deploy : les fichiers restaurés lui appartiennent.
        args = [
            "run", "--rm", "--network", database.name, "--env-file", str(env_file),
            "--user", f"{os.getuid()}:{os.getgid()}",
        ]  # fmt: skip
        if media is not None:
            args += ["--volume", f"{media}:/data/media:ro"]
        return self.docker(*args, image_ref(digest), *command, code=code)

    def wait_healthy(self, digest: str, version: str, code: int = UNHEALTHY) -> None:
        domain = self.server_settings().get("FILDEAU_DOMAIN", "")
        deadline = self.system.now() + HEALTH_TIMEOUT
        while True:
            result = self.compose(
                "exec", "-T", "app", "python", "-c", HEALTH_SCRIPT, domain,
                digest=digest, code=code, check=False,
            )  # fmt: skip
            if result.returncode == 0:
                with contextlib.suppress(ValueError):
                    health = json.loads(result.stdout)
                    if (
                        isinstance(health, dict)
                        and health.get("status") == "ok"
                        and health.get("version") == version
                    ):
                        return
            if self.system.now() >= deadline:
                raise OpsError(code, f"/healthz ne répond pas avec la version {version}")
            self.system.sleep(3)

    # --- Sauvegarde ----------------------------------------------------------------------

    def snapshot(self, tag: str | None, files: Sequence[Path]) -> str:
        args = ["backup", "--json", "--tag", PROJECT]
        if tag:
            args += ["--tag", tag]
        paths = [*map(str, files), str(self.media_dir), str(self.config_dir)]
        output = self.restic(*args, *paths).stdout
        for line in reversed(output.splitlines()):
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if (
                isinstance(message, dict)
                and message.get("message_type") == "summary"
                and message.get("snapshot_id")
            ):
                return str(message["snapshot_id"])
        raise OpsError(BACKUP_FAILED, "identifiant de l'instantané introuvable")

    def verify_snapshot(self, snapshot: str, digest: str) -> None:
        """Vérifiée = manifeste présent dans l'instantané et dump relu par pg_restore --list."""
        manifest_path = str(self.staging / "manifest.json")
        listed = set()
        for line in self.restic("ls", "--json", snapshot).stdout.splitlines():
            with contextlib.suppress(ValueError):
                node = json.loads(line)
                if isinstance(node, dict) and "path" in node:
                    listed.add(node["path"])
        if manifest_path not in listed:
            raise OpsError(BACKUP_FAILED, "manifeste absent de l'instantané")
        verify = self.staging / "verify.dump"
        self.restic("dump", snapshot, str(self.staging / "fildeau.dump"), stdout_path=verify)
        self.check_dump(verify, digest, BACKUP_FAILED)

    def backup(self, digest: str, tag: str | None = None) -> tuple[str, dict]:
        """Sauvegarde vérifiée ; renvoie l'instantané et le manifeste M1 (« avant »)."""
        if tag is not None and not TAG.fullmatch(tag):
            raise OpsError(REFUSED, "étiquette non valide (lettres, chiffres, . _ -)")
        self.staging.mkdir(mode=0o700, parents=True, exist_ok=True)
        dump = self.staging / "fildeau.dump"
        manifest_path = self.staging / "manifest.json"
        try:
            for attempt in range(1, BACKUP_ATTEMPTS + 1):
                before = self.fingerprint(digest, BACKUP_FAILED)
                self.dump_database(dump, digest, BACKUP_FAILED)
                manifest_path.write_text(
                    json.dumps(before, sort_keys=True, indent=2) + "\n", encoding="utf-8"
                )
                snapshot = self.snapshot(tag, [dump, manifest_path])
                after = self.fingerprint(digest, BACKUP_FAILED)
                if not compare_manifests(before, after):
                    self.verify_snapshot(snapshot, digest)
                    self.restic("forget", "--tag", PROJECT, *RETENTION, "--prune")
                    return snapshot, before
                self.log(
                    f"données modifiées pendant la sauvegarde (essai {attempt}/{BACKUP_ATTEMPTS}) :"
                    f" instantané {snapshot} écarté"
                )
                self.restic("forget", snapshot)
            raise OpsError(
                BACKUP_FAILED, f"données modifiées pendant la sauvegarde ({BACKUP_ATTEMPTS} essais)"
            )
        finally:
            for name in ("fildeau.dump", "manifest.json", "verify.dump"):
                (self.staging / name).unlink(missing_ok=True)

    def backup_command(self, tag: str | None) -> str:
        self.check_environment()
        with self.locked():
            digest = self.require_current()
            with self.step("backup"):
                snapshot, _ = self.backup(digest, tag)
        return snapshot

    def signal_monitor(self, ok: bool) -> None:
        """Signal de surveillance facultatif (FR-054) : son échec ne fait pas échouer."""
        url = self.server_settings().get("MONITOR_BACKUP_URL", "")
        if not url:
            return
        if not url.startswith("https://"):
            self.log("MONITOR_BACKUP_URL ignorée : adresse https:// attendue")
            return
        try:
            self.system.notify(url if ok else url.rstrip("/") + "/fail")
        except (OSError, ValueError) as error:
            self.log(f"signal de surveillance impossible : {error}")

    # --- Déploiement ---------------------------------------------------------------------

    def stop_app(self, digest: str, code: int) -> None:
        # Caddy sert alors la page de maintenance.
        self.compose("stop", "app", digest=digest, code=code)

    def restore_service(self, current: str | None, fallback: str) -> None:
        """Après un échec : version en service remise, ou maintenance s'il n'y en a pas."""
        if current is None:
            self.log("aucune version précédente : le service reste en maintenance")
            self.compose("stop", "app", digest=fallback, code=UNHEALTHY, check=False)
            return
        result = self.compose(
            "up", "--detach", "--no-deps", "app", digest=current, code=UNHEALTHY, check=False
        )
        if result.returncode == 0:
            self.log(f"version en service remise : {current}")
        else:
            self.log("ÉCHEC de la remise en service : suivre le runbook (retour arrière manuel)")

    def start_services(self, digest: str, code: int, *, recreate: bool) -> None:
        """Base et Caddy démarrés ; sans recréation tant que la sauvegarde n'est pas faite."""
        args = ["up", "--detach", "--wait", "--wait-timeout", WAIT_TIMEOUT]
        if not recreate:
            args.append("--no-recreate")
        self.compose(*args, "db", "caddy", digest=digest, code=code)

    def deploy(self, digest: str) -> str:
        if not DIGEST.fullmatch(digest):
            raise OpsError(
                REFUSED, "digest non valide : sha256: suivi de 64 caractères hexadécimaux"
            )
        self.check_environment()
        with self.locked():
            current = self.read_state("current")
            running = current or digest
            with self.step("pull"):
                version = self.pull(digest)
            with self.step("rehearsal"):
                self.start_services(running, REHEARSAL_FAILED, recreate=False)
                self.rehearse(digest, running)
            try:
                with self.step("maintenance"):
                    self.stop_app(running, BACKUP_FAILED)
                with self.step("backup"):
                    snapshot, before = self.backup(running)
                with self.step("migrate"):
                    self.start_services(digest, MIGRATION_FAILED, recreate=True)
                    self.compose(
                        "run", "--rm", "--no-deps", "-T", "app",
                        "python", "manage.py", "migrate", "--noinput",
                        digest=digest, code=MIGRATION_FAILED,
                    )  # fmt: skip
                    after = self.fingerprint(digest, MIGRATION_FAILED)
                    problems = compare_manifests(before, after)
                    if problems:
                        raise OpsError(
                            MIGRATION_FAILED,
                            "empreintes différentes après la migration : " + "; ".join(problems),
                        )
                with self.step("start"):
                    self.compose(
                        "up", "--detach", "--no-deps", "app", digest=digest, code=UNHEALTHY
                    )
                    self.wait_healthy(digest, version)
            except OpsError:
                self.restore_service(current, fallback=digest)
                raise
            self.write_state(current=digest, previous=current)
            return snapshot

    def rehearse(self, digest: str, running: str) -> None:
        """Répétition : dump pris à l'instant, base temporaire, migrate avec la nouvelle image."""
        with self.workspace("repetition") as work:
            dump = work / "fildeau.dump"
            self.dump_database(dump, running, REHEARSAL_FAILED)
            with self.temporary_database(dump, running, work, REHEARSAL_FAILED) as database:
                self.run_app(
                    digest, database, work,
                    ["python", "manage.py", "migrate", "--noinput"],
                    REHEARSAL_FAILED,
                )  # fmt: skip

    def rollback(self) -> tuple[str, str]:
        self.check_environment()
        with self.locked():
            current = self.read_state("current")
            previous = self.read_state("previous")
            if current is None or previous is None:
                raise OpsError(REFUSED, "aucune version précédente")
            with self.step("pull"):
                version = self.pull(previous)
            try:
                with self.step("maintenance"):
                    self.stop_app(current, BACKUP_FAILED)
                with self.step("backup"):
                    snapshot, _ = self.backup(current)
                with self.step("start"):
                    self.compose(
                        "up", "--detach", "--no-deps", "app", digest=previous, code=UNHEALTHY
                    )
                    self.wait_healthy(previous, version)
            except OpsError:
                self.restore_service(current, fallback=current)
                raise
            self.write_state(current=previous, previous=current)
            return previous, snapshot

    # --- Test de restauration ------------------------------------------------------------

    def latest_snapshot(self) -> str:
        output = self.restic("snapshots", "--json", "--tag", PROJECT).stdout
        try:
            snapshots = json.loads(output)
            latest = max(snapshots, key=lambda item: datetime.fromisoformat(item["time"]))
            return str(latest["id"])
        except (ValueError, KeyError, TypeError):
            raise OpsError(BACKUP_FAILED, "aucun instantané à restaurer") from None

    def restore_test(self) -> tuple[str, int, int]:
        with self.locked():
            digest = self.require_current()
            snapshot = self.latest_snapshot()
            with self.workspace("restauration") as work:
                target = work / "fichiers"
                self.restic("restore", snapshot, "--target", str(target))
                staging = target / self.staging.relative_to(self.staging.anchor)
                media = target / self.media_dir.relative_to(self.media_dir.anchor)
                try:
                    text = (staging / "manifest.json").read_text(encoding="utf-8")
                except FileNotFoundError:
                    raise OpsError(BACKUP_FAILED, "manifeste absent de la restauration") from None
                manifest = parse_manifest(text, BACKUP_FAILED)
                with self.temporary_database(
                    staging / "fildeau.dump", digest, work, BACKUP_FAILED
                ) as database:
                    output = self.run_app(
                        digest, database, work,
                        ["python", "manage.py", "data_fingerprint"],
                        BACKUP_FAILED, media=media,
                    ).stdout  # fmt: skip
                problems = compare_manifests(manifest, parse_manifest(output, BACKUP_FAILED))
                if problems:
                    raise OpsError(
                        BACKUP_FAILED,
                        "restauration différente du manifeste : " + "; ".join(problems),
                    )
        return snapshot, len(manifest["tables"]), int(manifest["files"].get("count", 0))

    # --- Exploitation manuelle -----------------------------------------------------------

    def compose_passthrough(self, args: Sequence[str]) -> int:
        reason = refused_compose(args)
        if reason:
            raise OpsError(REFUSED, f"refusé : {reason}")
        digest = self.require_current()
        env = {**os.environ, "FILDEAU_IMAGE": image_ref(digest)}
        return self.system.passthrough([*self.compose_base(), *args], env=env)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fildeau",
        description="Exploitation du dev partagé de Fildeau (docs/operations/runbook.md).",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    deploy = commands.add_parser("deploy", help="déployer une image par son digest")
    deploy.add_argument("digest", help="sha256: suivi de 64 caractères hexadécimaux")
    commands.add_parser("rollback", help="remettre la version précédente")
    backup = commands.add_parser("backup", help="sauvegarde vérifiée (restic)")
    backup.add_argument("--tag", help="étiquette restic supplémentaire")
    commands.add_parser(
        "restore-test", help="restaurer le dernier instantané à part et le vérifier"
    )
    compose = commands.add_parser(
        "compose", help="docker compose du projet, sans remise à zéro", add_help=False
    )
    compose.add_argument("args", nargs=argparse.REMAINDER)
    return parser


def interrupt(signum, frame) -> None:
    raise Interrupted(INTERRUPTED, "interrompu par un signal d'arrêt")


def run_command(ops: Ops, args: argparse.Namespace) -> str:
    command = args.command
    if command == "deploy":
        snapshot = ops.deploy(args.digest)
        return f"RESULT deploy ok {args.digest} backup={snapshot}"
    if command == "rollback":
        digest, snapshot = ops.rollback()
        return f"RESULT rollback ok {digest} backup={snapshot}"
    if command == "backup":
        try:
            snapshot = ops.backup_command(args.tag)
        except OpsError:
            ops.signal_monitor(ok=False)
            raise
        ops.signal_monitor(ok=True)
        return f"RESULT backup ok {snapshot}"
    with ops.step("restore-test"):
        snapshot, tables, files = ops.restore_test()
    return f"RESULT restore-test ok {snapshot} tables={tables} files={files}"


def main(argv: Sequence[str] | None = None, system: System | None = None) -> int:
    args = build_parser().parse_args(argv)
    ops = Ops(Path(os.environ.get("FILDEAU_ROOT", "/srv/fildeau")), system or System())
    if args.command == "compose":
        try:
            return ops.compose_passthrough(args.args)
        except OpsError as error:
            ops.log(str(error))
            return error.code
    # Connexion SSH perdue : l'opération va jusqu'au bout. Arrêt demandé : échec propre.
    previous = {sig: signal.getsignal(sig) for sig in (signal.SIGHUP, signal.SIGTERM)}
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, interrupt)
    try:
        line = run_command(ops, args)
    except OpsError as error:
        ops.log(f"échec (code {error.code}) : {error}")
        step = ops.step_name or args.command
        durations = ops.durations_text()
        emit(f"RESULT {args.command} failed step={step} durations={durations}", sys.stdout)
        return error.code
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    ops.log(f"{args.command} terminé")
    emit(f"{line} durations={ops.durations_text()}", sys.stdout)
    return OK


if __name__ == "__main__":
    sys.exit(main())
