"""Serveur simulé pour les tests d'exploitation : docker, docker compose et restic.

Aucun conteneur, aucun réseau, aucune donnée réelle : chaque commande que la commande
fildeau lancerait est reconnue, enregistrée et reçoit une réponse plausible. Les fichiers
(état, dumps, restauration) sont écrits pour de vrai dans le dossier temporaire du test.
"""

from __future__ import annotations

import importlib.util
import json
import sys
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


def changed(manifest: dict, **tables: int) -> dict:
    return {**manifest, "tables": {**manifest["tables"], **tables}}


def run(*argv: str, server: FakeServer) -> int:
    return fildeau.main(list(argv), system=server)


def result_line(capsys) -> str:
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("RESULT")]
    assert len(lines) == 1, lines
    return lines[0]


def state(root: Path, name: str) -> str | None:
    path = root / "state" / name
    return path.read_text(encoding="utf-8").strip() if path.exists() else None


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
        self.raise_on: dict[str, Exception] = {}
        self.local_images: set[str] = set()
        self.registry = set(REVISIONS)
        self.containers: list[str] = []
        self.mounts: list[list[dict]] = []
        self.manifests: list[dict] = []
        self.manifest = MANIFEST
        self.restored_manifest: dict | None = None
        self.unhealthy = False
        self.empty_dump = False
        self.hide_manifest = False
        self.snapshots: list[dict] = []
        self.backed_up: dict[str, dict] = {}
        self.notified: list[str] = []
        self.notify_error: Exception | None = None
        self.passthrough_calls: list[tuple[list[str], str | None]] = []
        self.logs: list[str] = []
        self.clock = 0.0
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

    # --- Interface de fildeau.System ---------------------------------------------------

    def log(self, message: str) -> None:
        self.logs.append(message)

    def now(self) -> float:
        self.clock += 1
        return self.clock

    def sleep(self, seconds: float) -> None:
        self.clock += seconds
        if self.stop_after_sleeps is not None:
            self.stop_after_sleeps -= 1
            if self.stop_after_sleeps < 0:
                raise fildeau.Interrupted(fildeau.INTERRUPTED, "arrêt simulé")

    def notify(self, url: str) -> None:
        self.notified.append(url)
        if self.notify_error is not None:
            raise self.notify_error

    def ask_secret(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.answers.pop(0) if self.answers else ""

    def probe(self, url: str) -> bool:
        self.probes.append(url)
        return self.app_up

    def is_root(self) -> bool:
        return self.root_user

    def passthrough(self, args, *, env) -> int:
        self.passthrough_calls.append((list(args), env.get("FILDEAU_IMAGE")))
        return 0

    def run(self, args, *, env=None, stdin_path=None, stdout_path=None):
        args = list(args)
        operation = self.classify(args)
        image = (env or {}).get("FILDEAU_IMAGE")
        self.calls.append(args)
        self.ops.append(operation)
        self.images.append(image)
        self.envs.append(env)
        if operation in self.raise_on:
            raise self.raise_on[operation]
        if operation in self.fail:
            return fildeau.Result(self.fail[operation], "", f"{operation} : échec simulé")
        handler = getattr(self, "do_" + operation.replace("-", "_"), None)
        if handler is None:
            return fildeau.Result(0)
        return handler(args, image=image, stdin_path=stdin_path, stdout_path=stdout_path)

    # --- Reconnaissance des commandes --------------------------------------------------

    @staticmethod
    def classify(args: list[str]) -> str:
        words = set(args)
        if args[0] == "restic":
            # Dépôt hors du serveur : stockage S3 (D-009).
            return ("offsite-" if args[2].startswith("s3:") else "restic-") + args[5]
        if args[:2] == ["docker", "compose"]:
            sub = args[8:]
            if sub[0] == "up":
                return "up-app" if "app" in sub else "up-services"
            if sub[0] == "stop":
                return "stop-app"
            if sub[0] == "config":
                return "config"
            if sub[0] == "run":
                return "fingerprint" if "data_fingerprint" in words else "migrate"
            if "pg_dump" in words:
                return "dump"
            if "pg_restore" in words:
                return "check-dump"
            return "health"
        kind = args[1]
        if kind == "image":
            return "image-inspect"
        if kind in {"network", "run", "exec"}:
            if kind == "network":
                return "network-" + args[2]
            if kind == "run" and "--detach" in words:
                serves_app = any(arg.startswith(fildeau.IMAGE_REPOSITORY) for arg in args)
                return "temp-app" if serves_app else "temp-db"
            if kind == "run":
                return "temp-fingerprint" if "data_fingerprint" in words else "temp-migrate"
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

    def do_image_inspect(self, args, **_):
        digest = args[-1].split("@", 1)[1]
        if digest not in self.local_images:
            return fildeau.Result(1, "", "No such image")
        return self.ok(REVISIONS[digest] + "\n")

    def do_pull(self, args, **_):
        digest = args[-1].split("@", 1)[1]
        if digest not in self.registry:
            return fildeau.Result(1, "", "manifest unknown")
        self.local_images.add(digest)
        return self.ok()

    def do_fingerprint(self, args, **_):
        manifest = self.manifests.pop(0) if self.manifests else self.manifest
        return self.ok(json.dumps(manifest))

    def do_temp_fingerprint(self, args, **_):
        manifest = self.restored_manifest or self.manifest
        return self.ok(json.dumps(manifest))

    def do_dump(self, args, *, stdout_path, **_):
        stdout_path.write_bytes(b"" if self.empty_dump else DUMP)
        return self.ok()

    def do_config(self, args, **_):
        return self.ok(json.dumps({"services": {"db": {"image": DB_IMAGE}}}))

    def do_health(self, args, *, image, **_):
        if self.unhealthy:
            return fildeau.Result(1, "", "Connection refused")
        digest = image.split("@", 1)[1]
        return self.ok(json.dumps({"status": "ok", "version": REVISIONS[digest]}))

    # --- restic ------------------------------------------------------------------------

    def do_restic_backup(self, args, **_):
        snapshot = f"snap{len(self.snapshots) + 1}"
        paths = [arg for arg in args[6:] if arg.startswith("/") or ":" in arg[:3]]
        staging = self.root / "backups" / "staging"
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
