#!/usr/bin/env python3
"""Test de fumée de l'image Fildeau (T038).

Démarre l'image comme sur le serveur (mode protégé, rôle de base non superutilisateur, mêmes
limites et droits réduits que le service ``app`` de deploy/compose.yaml), avec une base
PostgreSQL jetable, puis vérifie : migrations, contrôles Django de déploiement, garde-fou
contre les données de démonstration, /healthz, page de connexion, fichiers statiques, en-têtes
de sécurité, utilisateur non root, code en lecture seule, /tmp sur le disque et envoi de 20 Mo
écrit dedans, bibliothèques des modules compilés présentes, mitigation de l'exception EXC-02
(modules gconv CP1255 et CP1258 absents, seule locale C.UTF-8), mitigation de l'exception
EXC-03 (module compilé d'ImageMath absent, images toujours lues) (image sans shell : contrôles
faits avec Python).

Usage : python3 scripts/smoke_image.py IMAGE [--version COMMIT]
Réseau, base et conteneurs jetables, supprimés à la fin. Aucune donnée réelle.
Bibliothèque standard seulement (Python 3.11 ou plus).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import subprocess  # Appels à docker seulement (voir docker()).  # nosec B404
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POSTGRES_IMAGE = (
    "postgres:18-trixie@sha256:64c8b0d31e4ab6ea665e8426ea406a94bf52de3c05b3a4a8bf713704eefa9328"
)
HOST = "localhost"
EXPECTED_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
# Limites et droits du service app de deploy/compose.yaml (revue de sécurité de L6, B4) :
# l'image doit fonctionner ainsi (tests/ops/test_compose_contract.py vérifie le fichier). /tmp :
# volume sur le disque, comme le volume tmp du serveur (revue de la PR 14, D-067).
HARDENING = [
    "--memory", "2g", "--pids-limit", "256", "--cap-drop", "ALL",
    "--security-opt", "no-new-privileges:true", "--read-only",
    "--volume", "/tmp",  # Volume anonyme du conteneur.  # noqa: S108  # nosec B108
]  # fmt: skip
# Contrôles exécutés par Python dans le conteneur : l'image n'a ni shell ni outils système.
UID_SCRIPT = "import os; print(os.getuid())"
# Système de fichiers de /tmp : un volume sur le disque, pas la mémoire (tmpfs), comptée dans
# la limite du conteneur (revue de la PR 14).
TMP_SCRIPT = """\
mounts = dict(line.split()[1:3] for line in open("/proc/mounts", encoding="utf-8"))
print(mounts.get("/tmp", "absent"))
"""
WRITE_SCRIPT = "import pathlib; pathlib.Path('/app/essai').touch()"
# Un envoi de plus de 2,5 Mo passe par un fichier temporaire de Django : avec le système de
# fichiers en lecture seule, il doit pouvoir s'écrire dans /tmp (20 Mo, la taille admise).
UPLOAD_SCRIPT = """\
import os
import django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from django.core.files.uploadedfile import TemporaryUploadedFile
upload = TemporaryUploadedFile("photo.jpg", "image/jpeg", 0, None)
for _ in range(20):
    upload.write(bytes(1024 * 1024))
upload.flush()
print(os.path.getsize(upload.temporary_file_path()))
upload.close()
"""
# Chaque module compilé de Python et de l'environnement trouve ses bibliothèques (chargement
# immédiat, sans exécuter le module) : la base distroless et l'image python sont mises à jour
# séparément, une bibliothèque manquante n'apparaîtrait sinon qu'à l'usage.
MODULES_SCRIPT = """\
import ctypes, pathlib, sys
roots = [pathlib.Path(p) for p in sys.path if p.endswith(("lib-dynload", "site-packages"))]
modules = [p for r in roots for p in r.rglob("*.so") if not p.parent.name.endswith(".libs")]
for module in modules:
    ctypes.CDLL(str(module))
print(len(modules))
"""
# Exception EXC-02 (CVE-2026-146838, D-135) : la glibc de l'image refuse les conversions CP1255
# et CP1258 (modules gconv retirés par le Dockerfile) et n'a aucune locale en CP1255 (yi_US) :
# seule C.UTF-8 existe.
EXC02_SCRIPT = """\
import ctypes, locale, pathlib
libc = ctypes.CDLL("libc.so.6")
libc.iconv_open.restype = ctypes.c_void_p
libc.iconv_open.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
refused = ctypes.c_void_p(-1).value
for charset in (b"CP1255", b"CP1258"):
    if libc.iconv_open(charset, b"UTF-8") != refused:
        raise SystemExit(f"module gconv {charset.decode()} présent")
locales = sorted(path.name for path in pathlib.Path("/usr/lib/locale").iterdir())
if locales != ["C.utf8"]:
    raise SystemExit(f"locales inattendues : {locales}")
try:
    locale.setlocale(locale.LC_ALL, "yi_US.CP1255")
except locale.Error:
    print(locales[0])
else:
    raise SystemExit("locale yi_US.CP1255 disponible")
"""
# Exception EXC-03 (GHSA-rr9w-vmjp-9cg9, D-358) : le module compilé d'ImageMath (Pillow) est
# retiré par le Dockerfile, ImageMath ne s'importe plus ; Pillow lit toujours les images que
# l'application accepte (JPEG, PNG, WebP).
EXC03_SCRIPT = """\
import importlib.util, io
from PIL import Image
if importlib.util.find_spec("PIL._imagingmath") is not None:
    raise SystemExit("module PIL._imagingmath présent")
try:
    import PIL.ImageMath  # doit échouer sans le module compilé
except ImportError:
    pass
else:
    raise SystemExit("PIL.ImageMath importable")
for kind in ("JPEG", "PNG", "WEBP"):
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 20, 30)).save(buffer, format=kind)
    buffer.seek(0)
    with Image.open(buffer, formats=[kind]) as image:
        image.load()
print("ImageMath absent")
"""
# Les exports de L5 fonctionnent dans l'image (ADR-0003) : un vrai rapport PDF, avec la police
# embarquée (accents et caractères suisses), une photo JPEG et un logo PNG décodés par Pillow,
# puis un tableur (openpyxl écrit dans un fichier temporaire), par l'utilisateur non root.
EXPORTS_SCRIPT = """\
import io
from PIL import Image
from apps.exports import pdf, spreadsheet

def image(kind, color):
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buffer, format=kind)
    return buffer.getvalue()

def need(condition, what):
    if not condition:
        raise SystemExit(f"absent : {what}")

report = pdf.Report(
    number="2026-0001",
    produced_on="14.12.2026 à 10:00",
    company="Entreprise d'essai",
    logo=image("PNG", (20, 60, 120)),
    requester="Régie Zürich",
    description="Genève, Neuchâtel – « œ » č ł ş ½",
    photos=(pdf.Photo("Photo 1", image("JPEG", (200, 120, 40)), 64, 48),),
)
data = pdf.render(report)
need(data.startswith(b"%PDF-") and b"%%EOF" in data[-32:], "PDF complet")
for marker in (b"/FontFile2", b"/ToUnicode", b"/DCTDecode"):
    need(marker in data, marker.decode())
sheet = spreadsheet.xlsx_bytes(("Numéro", "Demandeur"), [("2026-0001", "=1+1")])
need(sheet.startswith(b"PK"), "tableur")
# Les fichiers Excel importés sont lus par defusedxml, comme dans les essais (D-349, TM-087).
from openpyxl import xml as openpyxl_xml
need(openpyxl_xml.DEFUSEDXML, "defusedxml pour la lecture des fichiers Excel")
print(len(data))
"""


class SmokeFailure(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # une redirection est un résultat à vérifier, pas à suivre


OPENER = urllib.request.build_opener(_NoRedirect)


def docker(
    *args: str, check: bool = True, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    # Liste d'arguments construite par ce script, sans shell ; docker vient du PATH (poste ou CI).
    # env : variables ajoutées à l'environnement du client docker, que `-e NOM` (sans valeur)
    # transmet au conteneur : les secrets jetables ne sont ni écrits sur le disque ni visibles
    # dans la liste des processus.
    command = ["docker", *args]
    result = subprocess.run(  # noqa: S603  # nosec B603
        command,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=None if env is None else {**os.environ, **env},
    )
    if check and result.returncode != 0:
        raise SmokeFailure(
            f"docker {args[0]} : échec ({result.returncode})\n{result.stderr[-2000:]}"
        )
    return result


def pull(image: str, attempts: int = 3) -> None:
    """Télécharge une image absente ; le registre public échoue parfois (délai dépassé)."""
    if docker("image", "inspect", image, check=False).returncode == 0:
        return
    for attempt in range(1, attempts + 1):
        result = docker("pull", "--quiet", image, check=False)
        if result.returncode == 0:
            return
        if attempt < attempts:
            time.sleep(15 * attempt)
    raise SmokeFailure(f"docker pull : échec après {attempts} essais\n{result.stderr[-2000:]}")


def http_get(port: int, path: str, headers: dict[str, str] | None = None):
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", headers={"Host": HOST, **(headers or {})}
    )
    try:
        with OPENER.open(request, timeout=5) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read().decode("utf-8", "replace")


def wait_for(description: str, probe, timeout: float = 90.0):
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            result = probe()
            if result:
                return result
        except (OSError, SmokeFailure) as error:
            last_error = error
        time.sleep(1)
    raise SmokeFailure(f"{description} : délai dépassé ({last_error})")


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)
    print(f"ok - {message}")


def run_smoke(image: str, expected_version: str | None) -> None:
    pull(POSTGRES_IMAGE)
    suffix = secrets.token_hex(4)
    network, db, app = (
        f"fildeau-smoke-{suffix}",
        f"fildeau-smoke-db-{suffix}",
        f"fildeau-smoke-app-{suffix}",
    )
    app_password = secrets.token_urlsafe(24)
    # Réglages de l'application jetable, passés par l'environnement du client docker
    # (`-e NOM` sans valeur) : aucun fichier de secrets, même temporaire.
    app_env = {
        "FILDEAU_DB_HOST": db,
        "FILDEAU_DB_NAME": "fildeau",
        "FILDEAU_DB_USER": "fildeau_app",
        "FILDEAU_DB_PASSWORD": app_password,
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(50),
        "DJANGO_ALLOWED_HOSTS": HOST,
        "FILDEAU_DATA_PROTECTED": "1",
    }
    env_args = [arg for name in app_env for arg in ("-e", name)]
    db_env = {
        "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
        "FILDEAU_APP_DB_PASSWORD": app_password,
        "FILDEAU_DB_NAME": "fildeau",
        "PGPASSWORD": app_password,
    }
    run_app = ["run", "--rm", "--network", network, *env_args, *HARDENING, image]
    try:
        docker("network", "create", network)
        docker(
            "run", "-d", "--name", db, "--network", network,
            "-e", "POSTGRES_PASSWORD", "-e", "FILDEAU_APP_DB_PASSWORD", "-e", "FILDEAU_DB_NAME",
            "-v", f"{ROOT / 'deploy' / 'db-init'}:/docker-entrypoint-initdb.d:ro",
            "--tmpfs", "/var/lib/postgresql",
            POSTGRES_IMAGE,
            env=db_env,
        )  # fmt: skip
        wait_for(
            "base PostgreSQL prête (rôle fildeau_app, connexion TCP)",
            lambda: docker(
                "exec", "-e", "PGPASSWORD", db,
                "psql", "-h", "127.0.0.1", "-U", "fildeau_app", "-d", "fildeau",
                "-tAc", "SELECT 1",
                check=False,
                env=db_env,
            ).returncode == 0,
        )  # fmt: skip
        print("ok - base jetable prête avec le rôle applicatif")

        docker(*run_app, "python", "manage.py", "migrate", "--noinput", env=app_env)
        print("ok - migrations appliquées par le rôle non superutilisateur")
        docker(
            *run_app, "python", "manage.py", "check", "--deploy", "--fail-level", "WARNING",
            env=app_env,
        )  # fmt: skip
        print("ok - contrôles Django de déploiement sans avertissement")
        refused = docker(*run_app, "python", "manage.py", "seed_demo", check=False, env=app_env)
        check(
            refused.returncode != 0 and "Refusé" in refused.stderr,
            "données de démonstration refusées en mode protégé",
        )

        docker(
            "run", "-d", "--name", app, "--network", network, *env_args,
            "-p", "127.0.0.1::8000", *HARDENING, image,
            env=app_env,
        )  # fmt: skip
        port = int(docker("port", app, "8000/tcp").stdout.strip().splitlines()[0].rsplit(":", 1)[1])
        status, headers, body = wait_for(
            "/healthz répond 200",
            lambda: (lambda r: r if r[0] == 200 else None)(http_get(port, "/healthz")),
        )
        health = json.loads(body)
        check(health.get("status") == "ok", "/healthz : statut ok")
        if expected_version:
            check(
                health.get("version") == expected_version,
                f"/healthz : version {expected_version}",
            )
        check(headers.get("Cache-Control") == "no-store", "/healthz : Cache-Control no-store")
        check(
            "sessionid" not in headers.get("Set-Cookie", ""),
            "/healthz : aucun cookie de session",
        )

        status, headers, body = http_get(port, "/connexion/", {"X-Forwarded-Proto": "https"})
        check(status == 200 and "Connexion" in body, "page de connexion en français")
        for name, value in EXPECTED_HEADERS.items():
            check(headers.get(name) == value, f"en-tête {name}: {value}")
        check("script-src 'self'" in headers.get("Content-Security-Policy", ""), "CSP stricte")
        check("Permissions-Policy" in headers, "en-tête Permissions-Policy")

        status, _, _ = http_get(port, "/", {"X-Forwarded-Proto": "https"})
        check(status == 302, "accueil refusé sans connexion (redirection)")

        css = re.search(r'href="(/static/core/site\.[0-9a-f]+\.css)"', body)
        check(css is not None, "feuille de style avec empreinte (collectstatic)")
        status, headers, _ = http_get(port, css.group(1))
        check(status == 200, "feuille de style servie par l'application")

        user = docker("inspect", "--format", "{{.Config.User}}", image).stdout.strip()
        check(
            user not in {"", "0", "root"} and not user.startswith(("0:", "root")),
            f"utilisateur non root ({user})",
        )
        uid = docker("exec", app, "python", "-c", UID_SCRIPT).stdout.strip()
        check(uid.isdigit() and uid != "0", f"processus non root (uid {uid})")
        write = docker("exec", app, "python", "-c", WRITE_SCRIPT, check=False)
        check(
            write.returncode != 0
            and ("PermissionError" in write.stderr or "Read-only file system" in write.stderr),
            "code de l'application en lecture seule",
        )
        filesystem = docker("exec", app, "python", "-c", TMP_SCRIPT).stdout.strip()
        check(
            filesystem not in {"tmpfs", "absent"},
            f"dossier /tmp sur le disque, hors de la limite de mémoire ({filesystem})",
        )
        upload = docker("exec", app, "python", "-c", UPLOAD_SCRIPT, check=False)
        check(
            upload.returncode == 0 and upload.stdout.strip() == str(20 * 1024 * 1024),
            "envoi de 20 Mo écrit dans /tmp malgré la lecture seule"
            if upload.returncode == 0
            else f"envoi de 20 Mo : échec\n{upload.stderr[-2000:]}",
        )
        modules = docker("exec", app, "python", "-c", MODULES_SCRIPT).stdout.strip()
        check(
            modules.isdigit() and int(modules) > 0,
            f"bibliothèques des modules compilés présentes ({modules} modules)",
        )
        exc02 = docker("exec", app, "python", "-c", EXC02_SCRIPT, check=False)
        check(
            exc02.returncode == 0 and exc02.stdout.strip() == "C.utf8",
            "EXC-02 : conversions CP1255 et CP1258 refusées, seule locale C.UTF-8"
            if exc02.returncode == 0
            else f"EXC-02 : mitigation absente\n{exc02.stderr[-2000:]}",
        )
        exc03 = docker("exec", app, "python", "-c", EXC03_SCRIPT, check=False)
        check(
            exc03.returncode == 0 and exc03.stdout.strip() == "ImageMath absent",
            "EXC-03 : module d'ImageMath absent, JPEG, PNG et WebP lus"
            if exc03.returncode == 0
            else f"EXC-03 : mitigation absente\n{exc03.stderr[-2000:]}",
        )
        exports = docker("exec", app, "python", "-c", EXPORTS_SCRIPT, check=False)
        size = exports.stdout.strip()
        check(
            exports.returncode == 0 and size.isdigit(),
            f"rapport PDF et tableur produits dans l'image (PDF de {size} octets)"
            if exports.returncode == 0
            else f"exports dans l'image : échec\n{exports.stderr[-2000:]}",
        )
    except SmokeFailure:
        logs = docker("logs", "--tail", "60", app, check=False)
        if logs.returncode == 0:
            print("--- journal de l'application (60 dernières lignes) ---", file=sys.stderr)
            print(logs.stdout[-6000:], logs.stderr[-6000:], file=sys.stderr)
        raise
    finally:
        docker("rm", "--force", "--volumes", app, db, check=False)
        docker("network", "rm", network, check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("image", help="Image à tester (étiquette ou digest).")
    parser.add_argument("--version", help="Version attendue dans /healthz (commit).")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    started = time.monotonic()
    try:
        run_smoke(args.image, args.version)
    except SmokeFailure as error:
        print(f"RESULT smoke=failed duration={time.monotonic() - started:.0f}s", file=sys.stderr)
        print(f"ÉCHEC : {error}", file=sys.stderr)
        return 1
    print(f"RESULT smoke=ok duration={time.monotonic() - started:.0f}s image={args.image}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
