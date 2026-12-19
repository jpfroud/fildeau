#!/usr/bin/env python3
"""Porte d'entrée SSH du déploiement : commande forcée de l'utilisateur deploy.

authorized_keys : restrict,command="/srv/fildeau/bin/deploy-entry" <clé publique>
seconde clé (préproduction, spec 013) :
              restrict,command="/srv/fildeau/bin/deploy-entry --preprod" <autre clé>

N'accepte que « deploy sha256:<64 hexadécimaux> », suivi ou non de « --maintenance » (migration
incompatible, D-071), ou « rollback » (SSH_ORIGINAL_COMMAND) ; avec --preprod, aussi « check »
(parcours essentiels), et fildeau est appelée avec --preprod. Aucune autre option admise.
Les identifiants du registre arrivent sur l'entrée standard (utilisateur puis jeton, une
ligne chacun), jamais en argument, pour deploy et rollback seulement ; la configuration Docker
temporaire qui les reçoit est supprimée à la fin. La commande fildeau est appelée sans shell
(contracts/ops.md, contracts/ops-preprod.md).
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess  # Appels à docker et fildeau seulement, sans shell.  # nosec B404
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import BinaryIO

REGISTRY = "ghcr.io"
FILDEAU = Path(__file__).resolve().with_name("fildeau")
ALLOWED = re.compile(r"deploy sha256:[0-9a-f]{64}(?: --maintenance)?|rollback")
# Seconde clé (préproduction) : les mêmes, et check, sans identifiants du registre.
PREPROD_ALLOWED = re.compile(r"deploy sha256:[0-9a-f]{64}(?: --maintenance)?|rollback|check")
PREPROD_OPTION = "--preprod"
USERNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
# Jeton opaque (son format change selon GitHub) : ASCII imprimable sans espace. Il ne passe
# jamais par un shell ni en argument, seulement sur l'entrée standard de docker login.
TOKEN = re.compile(r"[\x21-\x7e]{20,2048}")
MAX_INPUT = 4096
REFUSED = 2
IMAGE_MISSING = 4
# Environnement transmis à docker et à fildeau : une liste fermée, jamais celui de la session
# SSH tel quel (DOCKER_HOST, FILDEAU_ROOT, PYTHONPATH... posés par un client si sshd les
# acceptait). Chemin fixe ; compte et dossier personnel de deploy ; UTF-8 (messages en français).
SAFE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
KEPT_ENVIRONMENT = ("HOME", "USER", "LOGNAME")


class Refused(Exception):
    pass


def parse_command(text: str | None, preprod: bool = False) -> list[str]:
    allowed = PREPROD_ALLOWED if preprod else ALLOWED
    if text is None or not allowed.fullmatch(text):
        raise Refused(
            "seulement « deploy sha256:<64 hexadécimaux> [--maintenance] », « rollback »"
            + (" ou « check »" if preprod else "")
        )
    return text.split(" ")


def parse_options(argv: Sequence[str]) -> bool:
    """Option de la commande forcée (authorized_keys) : aucune, ou --preprod seule."""
    if list(argv) not in ([], [PREPROD_OPTION]):
        # Message fixe : l'option reçue n'est pas répétée.
        raise Refused("option de la commande forcée non admise")
    return bool(argv)


def read_credentials(stream: BinaryIO) -> tuple[str, str] | None:
    """Utilisateur et jeton du registre lus sur l'entrée standard ; rien : pas de connexion."""
    data = stream.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise Refused("entrée standard trop longue")
    try:
        lines = [line.strip() for line in data.decode("ascii").splitlines() if line.strip()]
    except UnicodeDecodeError:
        raise Refused("entrée standard illisible") from None
    if not lines:
        return None
    # Messages fixes : aucune valeur reçue n'est répétée (journal public de la CI).
    if len(lines) != 2:
        raise Refused("identifiants du registre attendus : deux lignes, utilisateur puis jeton")
    if not USERNAME.fullmatch(lines[0]):
        raise Refused("utilisateur du registre non valide")
    if not TOKEN.fullmatch(lines[1]):
        raise Refused("jeton du registre non valide")
    return lines[0], lines[1]


def log_refusal(message: str) -> None:
    """Refus aussi dans le journal du serveur (journalctl -t deploy-entry)."""
    with contextlib.suppress(ImportError, OSError):
        import syslog

        syslog.openlog("deploy-entry")
        syslog.syslog(syslog.LOG_WARNING, message)


def main(
    environ: Mapping[str, str] | None = None,
    stdin: BinaryIO | None = None,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    argv: Sequence[str] | None = None,
) -> int:
    environ = os.environ if environ is None else environ
    stdin = sys.stdin.buffer if stdin is None else stdin
    argv = sys.argv[1:] if argv is None else argv
    # Connexion perdue pendant un déploiement : fildeau va jusqu'au bout (signal hérité).
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        preprod = parse_options(argv)
        args = parse_command(environ.get("SSH_ORIGINAL_COMMAND"), preprod)
        # check n'utilise pas le registre : l'entrée standard n'est pas lue.
        credentials = None if args == ["check"] else read_credentials(stdin)
    except Refused as error:
        print(f"refusé : {error}", file=sys.stderr)
        log_refusal(f"refusé : {error}")
        return REFUSED
    docker_config = tempfile.mkdtemp(prefix="fildeau-registre-")
    env = {key: environ[key] for key in KEPT_ENVIRONMENT if key in environ}
    env.update(PATH=SAFE_PATH, LANG="C.UTF-8", DOCKER_CONFIG=docker_config)
    try:
        if credentials is not None:
            user, token = credentials
            # Sans shell ; jeton sur l'entrée standard de docker login, jamais en argument.
            login = run(
                ["docker", "login", REGISTRY, "--username", user, "--password-stdin"],
                input=token.encode("ascii"),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                check=False,
            )
            if login.returncode != 0:
                print("refusé : connexion au registre impossible", file=sys.stderr)
                log_refusal("refusé : connexion au registre impossible")
                return IMAGE_MISSING
        # Liste d'arguments, sans shell : la commande a été validée par parse_command.
        instance = [PREPROD_OPTION] if preprod else []
        return run([str(FILDEAU), *instance, *args], env=env, check=False).returncode
    finally:
        shutil.rmtree(docker_config, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
