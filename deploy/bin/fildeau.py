#!/usr/bin/env python3
"""Commande d'exploitation du dev partagé de Fildeau.

Sous-commandes : deploy, rollback, backup, restore-test, compose, offsite-setup,
monitor-setup, watch, intake-setup, intake-fetch, intake-off, push-setup,
notifications-tick, recurring-requests et bexio-sync (contrat :
specs/001-v1-intervention-complete/contracts/ops.md ; mode d'emploi :
docs/operations/runbook.md). Tourne sous l'utilisateur deploy, bibliothèque standard
seulement (Python 3.12+). Chaque sous-commande journalise (journalctl -t fildeau), sort avec
un code non nul en cas d'échec et termine par une ligne RESULT. Aucune valeur propre au
serveur dans ce fichier : le domaine et les secrets sont dans config/.env, sur le serveur.

Déploiement et retour arrière sans interruption (D-071, ADR-0004) : sauvegarde vérifiée prise
application en marche, répétition de la migration sur une copie de la base, migration
compatible appliquée pendant que l'ancienne version tourne, puis remplacement progressif par
la copie app-next ; Caddy aiguille les requêtes selon les fichiers de state/switch.

Surveillance (FR-054, spec 006) : chaque minute, watch signale que l'application répond, ou
l'alerte avec ses motifs (disque, certificat, erreurs du serveur, contrôle de sécurité
quotidien de GitHub, passe de la minute des notifications, contrôle des retards des chantiers,
passage quotidien des entretiens périodiques) ; watch --essai provoque ces motifs sans rien
changer au serveur.

Deux instances sur le même serveur (spec 013, contracts/ops-preprod.md) :

    fildeau <commande>            production (dev partagé, données réelles)
      racine FILDEAU_ROOT (/srv/fildeau), marque PROTECTED_DATA, projet fildeau
    fildeau --preprod <commande>  préproduction (données fictives seulement)
      racine FILDEAU_PREPROD_ROOT (/srv/fildeau-preprod), marque FICTITIOUS_DATA,
      projet fildeau-preprod ; compose.yaml lu dans la production (une seule copie)

Avant toute action : commande admise dans l'instance (liste fermée), intention conforme à la
marque (une seule marque, la bonne), COMPOSE_PROJECT_NAME absente en production et égale à
fildeau-preprod en préproduction ; sinon refus, code 2, step=environment. FILDEAU_ROOT et
FILDEAU_DATA_PROTECTED sont imposés à chaque appel de Compose d'après la marque, jamais lus
dans config/.env. Verrous : celui de l'instance (state/lock), et, pour les opérations qui
remplacent ou essaient l'application, celui de l'hôte (state/host-lock de la production),
commun aux deux instances : jamais deux remplacements à la fois.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import functools
import getpass
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess  # Appels à docker et restic seulement, sans shell.  # nosec B404
import sys
import tempfile
import time
import urllib.request
import zoneinfo
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from typing import TextIO

REPOSITORY = "jpfroud/fildeau"
IMAGE_REPOSITORY = f"ghcr.io/{REPOSITORY}"
PROJECT = "fildeau"
# Instances (spec 013) : racines par défaut, marques, projet de la préproduction.
DEFAULT_ROOT = "/srv/fildeau"
DEFAULT_PREPROD_ROOT = "/srv/fildeau-preprod"
PRODUCTION_MARKER = "PROTECTED_DATA"
PREPROD_MARKER = "FICTITIOUS_DATA"
PREPROD_PROJECT = "fildeau-preprod"
# Liste fermée (D-242) : chaque commande est admise en préproduction ou propre à la
# production ; une commande qui n'est pas dans PREPROD_COMMANDS y est refusée, et un test
# exige que chaque commande de build_parser soit classée.
PREPROD_COMMANDS = frozenset(
    {"deploy", "rollback", "backup", "compose", "check", "reset", "db-mode"}
)
PRODUCTION_ONLY = frozenset(
    {
        "restore-test", "offsite-setup", "monitor-setup", "watch", "intake-setup",
        "intake-fetch", "intake-off", "push-setup", "notifications-tick", "recurring-requests",
        "purge", "bexio-sync",
    }
)  # fmt: skip
# Seulement en préproduction : refusées en production.
PREPROD_ONLY = frozenset({"check", "reset"})
# Verrou de l'hôte (revue R4, FR-007) : commun aux deux instances, dans le dossier d'état de la
# production, pris en plus du verrou de l'instance par les commandes qui remplacent ou essaient
# l'application, chacune dans l'instance où elle est admise.
HOST_LOCK = "host-lock"
HOST_LOCKED = frozenset({"deploy", "rollback", "reset", "db-mode", "check", "restore-test"})
# Restauration d'essai de la nuit (minuterie, personne pour relancer) : attend la fin d'une
# opération de l'autre instance, au plus 30 minutes, puis alerte (revue de sécurité du lot T4).
# Les autres commandes ne l'attendent pas : code 3, rien n'est fait.
HOST_LOCK_WAITS = {"restore-test": (1800, 30)}  # (attente maximale, intervalle), en secondes
# Préproduction (D-241, TM-043) : Caddy publié sur l'interface locale seulement.
LOCAL_PUBLISH = re.compile(r"127\.0\.0\.1:[0-9]{1,5}")
PREPROD_PUBLISH_KEYS = ("FILDEAU_HTTP_PUBLISH", "FILDEAU_HTTPS_PUBLISH")
# Détenteur du verrou de l'hôte, écrit dans son fichier ; relu seulement s'il a cette forme.
HOLDER = re.compile(r"(production|préproduction) [a-z-]{1,32} depuis \d{2}\.\d{2} \d{2}:\d{2}")
# Copie de l'application pendant une bascule (deploy/compose.yaml, D-071).
NEXT_SERVICE = "app-next"
# Fichiers d'aiguillage lus par Caddy à chaque requête (state/switch, monté sur /srv/switch).
SWITCH_NEXT = "next"
SWITCH_MAINTENANCE = "maintenance"
SWITCH_MOUNT = "/srv/switch"
# Après une bascule, laisse partir les requêtes déjà aiguillées vers l'ancienne version
# avant de l'arrêter (comme le délai preStop d'un rollout restart).
DRAIN_DELAY = 2
# Maintenance explicite (migration incompatible) : jamais pendant les heures de travail du
# client, du lundi au vendredi de 7 h à 19 h, heure suisse (D-071).
TIMEZONE = "Europe/Zurich"
WORK_HOURS = (7, 19)
# Seul volume Docker admis : /tmp de l'application, fichiers temporaires sans donnée durable
# (revue de la PR 14, D-067). Les données restent des montages de l'hôte.
TEMPORARY_DIR = "/tmp"  # dossier du conteneur  # noqa: S108  # nosec B108
TEMPORARY_VOLUME = {"Type": "volume", "Name": f"{PROJECT}_tmp", "Destination": TEMPORARY_DIR}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
# fildeau compose sans version en service (premier déploiement pas encore fait, ou en échec) :
# seules ces commandes, qui ne créent, ne démarrent ni ne tirent rien, sont admises ; l'image
# exigée par compose.yaml est alors une référence factice, jamais tirée (correctif T4, D-320).
COMPOSE_WITHOUT_VERSION = frozenset({"stop", "ps", "logs"})
NO_VERSION_DIGEST = "sha256:" + "0" * 64
TAG = re.compile(r"[A-Za-z0-9._-]{1,64}")
BACKUP_ATTEMPTS = 3
HEALTH_TIMEOUT = 120
DATABASE_TIMEOUT = 90
WAIT_TIMEOUT = "180"
RETENTION = ("--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "12")
WATCH_INTERVAL = 60
# Motifs d'alerte portés par le signal de l'application (D-120, D-121), sans autre contrôle.
# Disque : alerte dès 85 %, fin sous 83 % (pas d'alerte à chaque minute autour du seuil).
DISK_ALERT = 85.0
DISK_CLEAR = 83.0
DISK_PATHS = ("/var/lib/docker", "/")  # avec le dossier de Fildeau
CERTIFICATE_DAYS = 14
# Erreurs du serveur : réponses 500 journalisées par Django (format de config/settings.py),
# requêtes abandonnées par gunicorn (son format d'erreur). Motifs ancrés en début de ligne :
# une adresse demandée qui contient ces mots (404 journalisée par Django) ne compte pas.
ERRORS_WINDOW = 300
ERRORS_ALERT = 3
ERROR_LINES = (
    re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} ERROR django\.request "),
    re.compile(r"\[[^\]]*\] \[\d+\] \[CRITICAL\] WORKER TIMEOUT\b"),
)
ERROR_SERVICES = ("app", NEXT_SERVICE)
# Contrôle de sécurité quotidien (job build de la CI planifiée) lu sur l'API publique de
# GitHub, sans jeton : au plus une lecture par heure, nouvel essai 10 minutes après un échec.
GITHUB_API = f"https://api.github.com/repos/{REPOSITORY}"
SCAN_RUNS = (
    f"{GITHUB_API}/actions/workflows/ci.yml/runs"
    "?event=schedule&branch=main&status=completed&per_page=10"
)
SCAN_JOB = "build"
SCAN_REFRESH = 3600
SCAN_RETRY = 600
TRIALS = (
    "disque", "certificat", "erreurs", "scan", "notifications", "chantiers", "entretiens",
    "effacement", "restauration", "redemarrages", "isolement",
)  # fmt: skip
TRIAL_HEADER = (
    "ESSAI (aucune panne) : alerte provoquée pour vérifier l'envoi ; "
    "elle se termine d'elle-même à la minute suivante.\n"
)
# Empreinte des fichiers pendant un déploiement (D19, D-124) : chemin et taille seulement si
# la dernière empreinte complète a pris plus de 20 s ; la sauvegarde de nuit reste complète.
LIGHT_AFTER_SECONDS = 20
FINGERPRINT_STATE = "files-fingerprint-seconds"
# Copie hors du serveur (D-009) : stockage S3, adresse et clés dans config/offsite.env.
ENDPOINT = re.compile(r"https://[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?(?::[0-9]{1,5})?")
REGION = re.compile(r"[a-z][a-z0-9-]{0,31}")
BUCKET = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
S3_KEY = re.compile(r"[!-~]{8,256}")
OFFSITE_KEYS = (
    "OFFSITE_REPOSITORY",
    "AWS_DEFAULT_REGION",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
)
# Surveillance (FR-054) : adresses de signal du service externe, dans config/monitor.env.
MONITOR_URL = re.compile(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[!-~]*)?")
# Relève des bons (spec 009) : boîte IMAP dans config/intake.env (intake-setup), mot de passe
# saisi sans écho. Mêmes noms que apps/intake/mailbox.py, comparés par un test (R6) ; les
# valeurs passent au conteneur par l'environnement de docker compose, jamais en argument.
INTAKE_ENVIRONMENT = (
    "FILDEAU_INTAKE_IMAP_HOST",
    "FILDEAU_INTAKE_IMAP_PORT",
    "FILDEAU_INTAKE_IMAP_USER",
    "FILDEAU_INTAKE_IMAP_PASSWORD",
)
IMAP_SERVER = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?")
MAILBOX_USER = re.compile(r"[!-~]{1,254}")
# Ni caractère de contrôle ni séparateur de ligne Unicode (U+0085, U+2028, U+2029) : le
# fichier relu par read_env (splitlines) couperait le mot de passe là (revue F3).
MAILBOX_PASSWORD = re.compile(r"[^\x00-\x1f\x7f-\x9f\u2028\u2029]{1,256}")
# Dernière ligne de la commande intake_fetch : état et nombres seulement (contracts/routes.md).
INTAKE_LINE = re.compile(
    r"RESULT intake ((?:check )?[a-z]+(?: \([A-Za-z]+\))?(?: emails=\d+ bons=\d+ lignes=\d+)?)"
)
INTAKE_BUSY = 7  # code de intake_fetch : une autre relève tourne déjà
# Notifications (spec 004) : les clés des notifications web sont créées sur le serveur par
# push-setup et rangées dans config/push.env, que chaque conteneur de l'application lit lui-même
# (env_file de compose.yaml, D-211, R16) : cette commande ne les transmet jamais, ne les
# affiche jamais et ne les écrit jamais au journal. Mêmes noms que la commande push_keys.
PUSH_NAMES = ("FILDEAU_PUSH_PUBLIC_KEY", "FILDEAU_PUSH_PRIVATE_KEY")
# Clés P-256 en base64url sans remplissage : point public de 65 octets, clé privée de 32.
PUSH_VALUES = (re.compile(r"[A-Za-z0-9_-]{87}"), re.compile(r"[A-Za-z0-9_-]{43}"))
PUSH_CHECKED = "RESULT push keys ok"
# Passe de la minute (D-212) : seule sa ligne RESULT est lue, des nombres seulement.
TICK_LINE = re.compile(r"RESULT notifications (alerts=\d+ pushed=\d+ failed=\d+)")
TICK_UNKNOWN = "Unknown command: 'notifications_tick'"
# Heure (secondes UTC) de la dernière passe ; motif « notifications » de la surveillance
# quand elle a plus de 10 minutes (R14).
TICK_STATE = "notifications-tick"
TICK_ALERT = 600
# Contrôle des retards des chantiers, dans la même passe (lot F5, D-273) : code 3 quand lui seul
# échoue, après les urgences livrées et leur ligne écrite. Heure du dernier contrôle réussi
# (notée à chaque code 0) : motif « chantiers » de la surveillance après 10 minutes.
LATE_CHECK_FAILED = 3
WORKSITES_STATE = "worksites-check"
# Passage quotidien des entretiens périodiques (lot F14, D-255), à 7 h : seule sa ligne RESULT
# est lue, des nombres seulement. « maintenance » y désigne déjà la page de maintenance : la
# sous-commande s'appelle recurring-requests. Heure (secondes UTC) et nombre d'entretiens en
# erreur de la dernière passe dans state/recurring-requests ; motif « entretiens » de la
# surveillance quand elle compte une erreur ou a plus de 26 heures (research.md R7).
RECURRING_LINE = re.compile(r"RESULT maintenance (created=\d+ deferred=\d+ errors=(\d+))")
RECURRING_UNKNOWN = "Unknown command: 'create_maintenance_requests'"
RECURRING_STATE = "recurring-requests"
RECURRING_ALERT = 26 * 3600
# Relecture de nuit des factures dans bexio (lot F13, spec 022, R9), à 05:30 : seule sa ligne
# RESULT est lue. La surveillance ne la suit pas : une panne de bexio n'est pas une panne du
# serveur, et l'application montre la dernière relecture réussie (« À facturer », onglet bexio).
BEXIO_LINE = re.compile(r"RESULT bexio (off|renew|paused|read=\d+ invoiced=\d+ problems=\d+)")
BEXIO_UNKNOWN = "Unknown command: 'bexio_sync'"
# Effacement de la nuit (commande purge_expired : crochets des applications, revue de sécurité
# du lot F12) : « fildeau purge », lancé avant la sauvegarde par fildeau-backup.service, dont il
# n'empêche jamais la sauvegarde. Heure (secondes UTC) du dernier effacement réussi dans
# state/nightly-purge ; motif « effacement » de la surveillance au-delà de 50 heures (deux nuits
# manquées ; 2 heures de marge, comme le motif « entretiens », pour l'heure variable de la fin),
# à avoir avant l'activation des positions des véhicules (30 jours au plus).
PURGE_STATE = "nightly-purge"
PURGE_ALERT = 50 * 3600
# Test de restauration du dimanche (D-876) : heure (secondes UTC) du dernier test réussi dans
# state/restore-test ; motif « restauration » au-delà de 8 jours. La première surveillance sans
# cette heure la note : une minuterie qui n'a jamais tourné alerte aussi.
RESTORE_STATE = "restore-test"
RESTORE_ALERT = 8 * 86400
# Service relancé tout seul par Docker (plantage, mémoire épuisée) : motif « redemarrages »
# pendant 15 minutes après le redémarrage (D-876). Un déploiement recrée, compteur à zéro.
RESTARTED_WINDOW = 900
RESTARTED = re.compile(r"(\d+) (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d+)?Z")
# Disque presque plein : un déploiement ne commence pas (sauvegarde, image et état à écrire).
DISK_FULL = 95.0
# Une migration n'attend pas un verrou de la base plus de 10 s (D-875) : au-delà, les requêtes des
# utilisateurs s'empileraient derrière elle. Elle échoue (code 7), l'ancienne version sert encore.
MIGRATE_OPTIONS = "PGOPTIONS=-c lock_timeout=10s"
# Fichiers d'exploitation installés (bootstrap.sh files) : commit dans deploy/REVISION.
COMMIT = re.compile(r"[0-9a-f]{40}")
# Au journal : les lignes de la commande (une par application, des nombres seulement, comme avant
# dans le journal du service) et, en échec, les applications en cause (étiquettes du code).
PURGE_LINES = 20
PURGE_HOOKS = re.compile(r"effacement de la nuit en échec pour ([a-z_]+(?:, [a-z_]+)*)")
RESTIC_NO_REPOSITORY = 10  # code de sortie de restic : dépôt inexistant
# Rôles de la base (D-246, R6 de la spec 013) : propriétaire des tables (migrations, comme
# aujourd'hui), rôle d'exécution de l'application (modes runtime et protected) et journal
# protégé (mode protected). Le SQL est envoyé à psql en postgres dans le conteneur de la base ;
# le mot de passe du rôle d'exécution n'y va qu'en empreinte SCRAM, lue par \getenv (psql 15 ou
# plus) dans l'environnement, jamais en argument ni en clair dans le SQL.
DB_MODES = ("single", "runtime", "protected")
DATABASE = "fildeau"
OWNER_ROLE = "fildeau_app"
RUNTIME_ROLE = "fildeau_runtime"
JOURNAL = "core_auditentry"
JOURNAL_FUNCTION = "fildeau_journal_refuse"
JOURNAL_TRIGGERS = {
    "fildeau_journal_no_update": "BEFORE UPDATE OR DELETE ON public.{table} FOR EACH ROW",
    "fildeau_journal_no_truncate": "BEFORE TRUNCATE ON public.{table} FOR EACH STATEMENT",
}
RUNTIME_VERIFIER = "FILDEAU_DB_RUNTIME_VERIFIER"
SCRAM_ITERATIONS = 4096  # valeur par défaut de PostgreSQL (scram_iterations)
SQL_NAME = re.compile(r"[a-z_][a-z0-9_]{0,62}")
PSQL_OPTIONS = ("--no-psqlrc", "--quiet", "--set", "ON_ERROR_STOP=1")
# Verrous du SQL des rôles : une requête qui écrit au journal n'attend jamais plus de 10 s.
ROLES_LOCK_TIMEOUT = "10s"
# Passages de db-mode (D-246, data-model.md Rôles.Passages), un temps à la fois :
#     single  ⇄  runtime  ⇄  protected
DB_PASSAGES = frozenset(
    {
        ("single", "runtime"),
        ("runtime", "single"),
        ("runtime", "protected"),
        ("protected", "runtime"),
    }
)
# Contrôles de db-mode repris pendant 30 s : le temps que PostgreSQL ferme les connexions
# d'une copie arrêtée. Essai d'une modification du journal : passée, ou droit refusé.
DB_STATE_TIMEOUT = 30
SQLSTATE_OK = "00000"
SQLSTATE_REFUSED = "42501"  # insufficient_privilege
# Préproduction (R8, FR-016) : seule sortie admise de manage.py fictitious_check.
FICTITIOUS_COUNTS = re.compile(r"comptes=([0-9]+) non_fictifs=([0-9]+)")
# Sortie des parcours essentiels (revue R6) : lue ligne par ligne, motifs stricts sur la
# ligne entière, sans liste des étapes ; toute autre sortie donne step=inconnue.
JOURNEY_OK = re.compile(r"ok [a-z]+:[a-z]+")
JOURNEY_FAILED = re.compile(r"failed ([a-z]+:[a-z]+) status=([0-9]{3}|[a-z]+)")
# Parcours par HTTP réel, à travers le Caddy de la préproduction (site :80, hôte admis).
JOURNEYS_BASE_URL = "http://caddy"
JOURNEYS_HOST = "localhost"
# Secrets des comptes fictifs (config/demo.env, préproduction) : passés par leur nom.
DEMO_KEYS = ("FILDEAU_DEMO_PASSWORD", "FILDEAU_DEMO_TOTP_DIRECTION", "FILDEAU_DEMO_TOTP_BUREAU")
# Commandes seed_demo* de apps/ lancées par reset, seed_demo d'abord (les autres s'appuient
# sur ses comptes) ; un test compare cette liste aux commandes trouvées dans apps/. Les heures
# fictives (lot F6) viennent en dernier : elles prennent les semaines passées des comptes.
DEMO_SEEDS = (
    "seed_demo",
    "seed_demo_staff",
    "seed_demo_planning",
    "seed_demo_worksites",
    "seed_demo_fleet",
    "seed_demo_hours",
)
# reset : base recréée vide, comme deploy/db-init/10-app-role.sh (IF EXISTS : un reset
# interrompu entre les deux instructions se relance).
RESET_SQL = (
    "DROP DATABASE IF EXISTS fildeau WITH (FORCE);\n"
    "CREATE DATABASE fildeau OWNER fildeau_app;\n"
    "REVOKE ALL ON DATABASE fildeau FROM PUBLIC;\n"
)

# Codes de sortie (contracts/ops.md).
OK = 0
REFUSED = 2
LOCKED = 3
IMAGE_MISSING = 4
REHEARSAL_FAILED = 5
BACKUP_FAILED = 6
MIGRATION_FAILED = 7
UNHEALTHY = 8
OFFSITE_FAILED = 9
INCOMPATIBLE = 10
INTAKE_FAILED = 11
NOTIFICATIONS_FAILED = 12
RECURRING_FAILED = 13
CHECK_FAILED = 14  # contrôle en échec : parcours essentiels, mode de la base (spec 013)
PURGE_FAILED = 15  # effacement de la nuit en échec (un crochet au moins, code 3 de la commande)
BEXIO_FAILED = 16  # relecture de bexio en échec (plantage, sans ligne RESULT)
SYSTEM_FAILED = 17  # erreur du système (disque plein, fichier illisible)
INTERRUPTED = 143

# Interroge /healthz depuis le conteneur de l'application, avec le premier hôte qu'elle admet
# elle-même (son DJANGO_ALLOWED_HOSTS, lu comme config/settings.py) : le domaine en production,
# localhost en préproduction, dont le site :80 de Caddy n'est pas un hôte pour Django (revue R2
# de la spec 013). Un nom de la forme .domaine vaut pour domaine ; * pour localhost.
HEALTH_SCRIPT = (
    "import os, urllib.request\n"
    "names = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')\n"
    "host = next((n.strip().lstrip('.') for n in names if n.strip().strip('.*')), 'localhost')\n"
    "request = urllib.request.Request("
    "'http://127.0.0.1:8000/healthz', headers={'Host': host})\n"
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

    def notify(self, url: str, body: str | None = None) -> bool:
        """Signal au service de surveillance ; avec un corps (motifs d'alerte), en POST.

        Adresse https:// vérifiée par l'appelant. Vrai si le service l'a accepté (200, « OK »).
        """
        headers = {"User-Agent": "fildeau"}
        data = None
        if body is not None:
            data = body.encode("utf-8")
            headers["Content-Type"] = "text/plain; charset=utf-8"
        request = urllib.request.Request(url, data=data, headers=headers)  # noqa: S310
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310  # nosec B310
            answer = response.read(64).decode("utf-8", "replace").strip()
            return response.status == 200 and answer.startswith("OK")

    def certificate_expiry(
        self, host: str, port: int = 443, cafile: str | None = None
    ) -> float | None:
        """Fin de validité (secondes UTC) du certificat que le site présente, ou None.

        Certificat vérifié comme par un navigateur : un certificat déjà expiré ou refusé donne
        None (la sonde de /healthz échoue alors aussi).
        """
        context = ssl.create_default_context(cafile=cafile)
        context.minimum_version = ssl.TLSVersion.TLSv1_2  # déjà le défaut, dit pour CodeQL
        try:
            with (
                socket.create_connection((host, port), timeout=15) as raw,
                context.wrap_socket(raw, server_hostname=host) as connection,
            ):
                certificate = connection.getpeercert()
            return float(ssl.cert_time_to_seconds(certificate["notAfter"]))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def disk_usage(self, path: str) -> tuple[int, float] | None:
        """Système de fichiers d'un chemin (identifiant) et part utilisée en %, comme df."""
        try:
            device = os.stat(path).st_dev
            usage = shutil.disk_usage(path)
        except OSError:
            return None
        usable = usage.used + usage.free
        return device, (100.0 * usage.used / usable if usable else 0.0)

    def fetch_json(self, url: str) -> object | None:
        """Lecture d'une API publique (GitHub), sans jeton ; None si elle échoue."""
        request = urllib.request.Request(  # noqa: S310
            url, headers={"User-Agent": "fildeau", "Accept": "application/vnd.github+json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310  # nosec B310
                return json.loads(response.read(2_000_000).decode("utf-8"))
        except (OSError, ValueError, http.client.HTTPException):
            return None

    def epoch(self) -> float:
        """Heure réelle (secondes UTC) : échéances du certificat et du contrôle quotidien."""
        return time.time()

    def ask_secret(self, prompt: str) -> str:
        # Clés et adresses de signal : saisies au clavier sans écho, jamais en argument.
        return getpass.getpass(prompt)

    def probe(self, url: str) -> bool:
        """/healthz vu de l'extérieur (HTTPS, certificat vérifié) : vrai s'il répond « ok »."""
        request = urllib.request.Request(url, headers={"User-Agent": "fildeau"})  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310  # nosec B310
                health = json.loads(response.read(4096).decode("utf-8"))
        except (OSError, ValueError, http.client.HTTPException):
            return False
        return isinstance(health, dict) and health.get("status") == "ok"

    def is_root(self) -> bool:
        return getattr(os, "geteuid", lambda: -1)() == 0

    def reaches(self, host: str, port: int) -> bool:
        """Vrai si une connexion s'ouvre : un port censé être fermé de l'extérieur."""
        try:
            with socket.create_connection((host, port), timeout=3):
                return True
        except OSError:
            return False

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def now(self) -> float:
        return time.monotonic()

    def local_time(self) -> datetime | None:
        """Heure suisse (heures de travail du client) ; None si le fuseau est introuvable."""
        try:
            return datetime.now(zoneinfo.ZoneInfo(TIMEZONE))
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):
            return None

    def log(self, message: str) -> None:
        emit(f"{datetime.now().astimezone():%Y-%m-%d %H:%M:%S} {message}", sys.stderr)
        if "INVOCATION_ID" not in os.environ:
            # Hors systemd (déploiement par SSH, terminal) : journal système, identifiant fildeau.
            with contextlib.suppress(ImportError, OSError):
                import syslog

                syslog.openlog("fildeau")
                syslog.syslog(message)


# Secrets facultatifs que Compose lit avec les droits de deploy (compose.yaml, env_file) : posé
# illisible (root:root), un seul ferait échouer chaque commande sur une erreur de Compose peu
# claire (revue de sécurité du lot F13, C3).
SECRET_FILES = ("push.env", "trackers.env", "bexio.env")


def readable(path: Path) -> bool:
    return os.access(path, os.R_OK)


def is_temporary_volume(mount: dict, project: str = PROJECT) -> bool:
    """Le volume /tmp de l'application de l'instance (D-067), seul volume Docker admis."""
    expected = {**TEMPORARY_VOLUME, "Name": f"{project}_tmp"}
    return all(mount.get(key) == value for key, value in expected.items())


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
    """Raison du refus d'une commande docker compose qui pourrait effacer des données, ou
    viser une autre instance."""
    words = list(args)
    if words and words[0].startswith("-"):
        # Options de docker compose avant la sous-commande (-p, -f, --env-file,
        # --project-directory, --, ...) : elles changeraient de projet, de fichier ou de réglages.
        return "options avant la sous-commande interdites : le projet et ses fichiers sont fixés"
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
    write_private_text(path, "".join(f"{key}={value}\n" for key, value in values.items()))


def write_private_text(path: Path, text: str) -> None:
    """Fichier lisible par deploy seulement."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)


def replace_private_text(path: Path, text: str) -> None:
    """Remplacement atomique d'un fichier lisible par deploy seulement : écrit à côté, mis sur
    disque, puis renommé ; une coupure en cours d'écriture laisse l'ancien fichier entier."""
    temporary = path.with_name(path.name + ".nouveau")
    with contextlib.suppress(FileNotFoundError):
        temporary.unlink()
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def parse_env(text: str) -> dict[str, str]:
    """Contenu KEY=valeur d'un fichier d'environnement du serveur."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def read_env(path: Path) -> dict[str, str]:
    """Fichier KEY=valeur du serveur ; absent : vide."""
    try:
        return parse_env(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def push_keys_from(output: str) -> dict[str, str] | None:
    """Les deux lignes ``NOM=valeur`` de ``push_keys``, contrôlées ; None pour toute autre
    sortie. Jamais de valeur dans un message : la sortie reste ici, en mémoire."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if len(lines) != len(PUSH_NAMES):
        return None
    values: dict[str, str] = {}
    for line, name, form in zip(lines, PUSH_NAMES, PUSH_VALUES, strict=True):
        key, _, value = line.partition("=")
        if key != name or not form.fullmatch(value):
            return None
        values[name] = value
    return values


def is_healthy(output: str, version: str) -> bool:
    with contextlib.suppress(ValueError):
        health = json.loads(output)
        return (
            isinstance(health, dict)
            and health.get("status") == "ok"
            and health.get("version") == version
        )
    return False


def light_files(root: Path) -> dict:
    """Empreinte légère des fichiers (D19, D-124) : chemin relatif et taille, sans les lire.

    Même parcours que files_digest (apps/core/fingerprint.py) ; marquée « light » pour ne
    jamais être comparée à une empreinte complète.
    """
    digest = hashlib.sha256()
    count = 0
    if root.is_dir():
        files = sorted(
            (path for path in root.rglob("*") if path.is_file()),
            key=lambda path: path.relative_to(root).as_posix(),
        )
        for path in files:
            try:
                size = path.stat().st_size
            except FileNotFoundError:
                continue  # supprimé pendant le parcours : la sauvegarde recommence
            relative = path.relative_to(root).as_posix().encode("utf-8")
            digest.update(relative + b"\0" + str(size).encode("ascii") + b"\n")
            count += 1
    return {"count": count, "sha256": digest.hexdigest(), "mode": "light"}


def same_kind_files(manifest: dict, after: dict, media: Path) -> dict:
    """Empreinte d'après de même nature que celle du manifeste (légère ou complète)."""
    if manifest.get("files", {}).get("mode") == "light":
        return {**after, "files": light_files(media)}
    return after


def github_time(value: object) -> float | None:
    """Date de l'API de GitHub (2026-12-18T09:50:12Z) en secondes UTC, ou None."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.timestamp() if moment.tzinfo else None


def swiss_text(seconds: float) -> str:
    """Date lisible, heure suisse (UTC si le fuseau manque)."""
    try:
        zone: tzinfo = zoneinfo.ZoneInfo(TIMEZONE)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        zone = UTC
    return datetime.fromtimestamp(seconds, zone).strftime("%d.%m.%Y à %H:%M")


def plural(count: int, word: str) -> str:
    return f"{count} {word}{'s' if abs(count) > 1 else ''}"


def domain_names(value: str) -> list[str]:
    """Noms du site dans FILDEAU_DOMAIN, séparés par des virgules ou des espaces comme les
    adresses d'un site Caddy ; la surveillance sonde le premier (revue R10, spec 013)."""
    return [name for name in re.split(r"[\s,]+", value.strip()) if name]


def alert_body(lines: Sequence[str], trial: bool = False) -> str:
    """Corps du signal d'alerte, en français : ni nom du serveur, ni adresse, ni donnée."""
    return (
        (TRIAL_HEADER if trial else "")
        + "Fildeau, surveillance du serveur :\n"
        + "".join(f"- {line}\n" for line in lines)
        + "Que faire : runbook, section « Surveillance et alertes ».\n"
    )


def valid_runtime_password(password: str | None) -> bool:
    """Mot de passe du rôle d'exécution admis : ASCII imprimable, sans espace, non vide."""
    return bool(password) and all(33 <= ord(char) <= 126 for char in password)


def scram_verifier(password: str, *, salt: bytes | None = None) -> str:
    """Empreinte SCRAM-SHA-256 du mot de passe, au format que PostgreSQL garde tel quel
    (RFC 5803) : le mot de passe en clair n'est jamais envoyé au serveur de la base, ni ne peut
    finir dans ses journaux. Mot de passe ASCII imprimable sans espace, comme ceux que tire
    bootstrap.sh : la préparation SASLprep de PostgreSQL le laisse alors inchangé."""
    if not valid_runtime_password(password):
        raise ValueError("mot de passe du rôle d'exécution vide ou non admis")
    salt = secrets.token_bytes(16) if salt is None else salt
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, SCRAM_ITERATIONS)
    stored = hashlib.sha256(hmac.digest(salted, b"Client Key", "sha256")).digest()
    server = hmac.digest(salted, b"Server Key", "sha256")
    salt_b64, stored_b64, server_b64 = (
        base64.b64encode(v).decode() for v in (salt, stored, server)
    )
    return f"SCRAM-SHA-256${SCRAM_ITERATIONS}:{salt_b64}${stored_b64}:{server_b64}"


def check_db_mode(settings: dict[str, str]) -> None:
    """Réglages du mode de la base cohérents (D-246), sinon refus (code 2) avant toute action.

    single (ou absent) : aucune clé FILDEAU_DB_RUNTIME_* ; runtime et protected : utilisateur
    fildeau_runtime, son mot de passe admis, et celui du propriétaire pour les migrations.
    """
    mode = settings.get("FILDEAU_DB_MODE", "single")
    if mode not in DB_MODES:
        raise OpsError(REFUSED, f"config/.env : FILDEAU_DB_MODE inconnu ({', '.join(DB_MODES)})")
    runtime_keys = sorted(key for key in settings if key.startswith("FILDEAU_DB_RUNTIME_"))
    if mode == "single":
        if runtime_keys:
            raise OpsError(
                REFUSED, f"config/.env : mode single, {', '.join(runtime_keys)} à retirer"
            )
        return
    if settings.get("FILDEAU_DB_RUNTIME_USER") != RUNTIME_ROLE:
        raise OpsError(
            REFUSED, f"config/.env : mode {mode}, FILDEAU_DB_RUNTIME_USER={RUNTIME_ROLE} attendu"
        )
    if not valid_runtime_password(settings.get("FILDEAU_DB_RUNTIME_PASSWORD")):
        raise OpsError(
            REFUSED,
            f"config/.env : mode {mode}, mot de passe du rôle d'exécution absent ou non admis "
            "(ASCII imprimable, sans espace)",
        )
    if not settings.get("FILDEAU_APP_DB_PASSWORD"):
        raise OpsError(
            REFUSED,
            f"config/.env : mode {mode}, mot de passe du propriétaire absent (migrations)",
        )


def roles_sql(
    mode: str,
    *,
    database: str = DATABASE,
    owner: str = OWNER_ROLE,
    runtime: str = RUNTIME_ROLE,
    table: str = JOURNAL,
) -> str:
    """SQL qui pose le mode de la base, en une transaction, rejoué sans effet (D-246).

        single     aucun SQL : l'application se connecte en propriétaire des tables ; un rôle
                   d'exécution laissé par un mode précédent reste, sans connexion
        runtime    rôle d'exécution créé s'il manque (LOGIN seulement), mot de passe reposé
                   d'après l'empreinte reçue (nouveau sel à chaque passage, ce qui permet
                   aussi de le changer), droits sur les tables, les séquences et celles à
                   venir du propriétaire ; journal modifiable, déclencheurs retirés s'il y en a
        protected  idem, puis UPDATE, DELETE et TRUNCATE du journal retirés au rôle
                   d'exécution, et deux déclencheurs qui les refusent à tous les rôles

    Un déclencheur n'est créé, réactivé ou retiré que s'il le faut : rejoué, le SQL ne prend
    aucun verrou sur le journal. Lancé par psql en postgres, base de l'instance.
    """
    if mode not in DB_MODES:
        raise ValueError(f"mode de la base inconnu : {mode}")
    for name in (database, owner, runtime, table):
        if not SQL_NAME.fullmatch(name):
            raise ValueError(f"nom SQL non admis : {name}")
    if mode == "single":
        return ""
    triggers = [
        f"SELECT 'DROP TRIGGER {name} ON public.{table}' WHERE EXISTS (SELECT FROM pg_trigger "  # noqa: S608 — noms contrôlés par SQL_NAME  # nosec B608
        f"WHERE tgname = '{name}' AND tgrelid = 'public.{table}'::regclass) \\gexec"
        for name in JOURNAL_TRIGGERS
    ]
    if mode == "protected":
        triggers = [
            f'REVOKE UPDATE, DELETE, TRUNCATE ON public.{table} FROM "{runtime}";',
            f"CREATE OR REPLACE FUNCTION public.{JOURNAL_FUNCTION}() RETURNS trigger "
            "LANGUAGE plpgsql AS $fn$",
            "BEGIN",
            "    RAISE EXCEPTION 'journal protégé (D-070) : % refusé sur %', TG_OP, TG_TABLE_NAME",
            "        USING ERRCODE = 'insufficient_privilege';",
            "END",
            "$fn$;",
        ]
        for name, when in JOURNAL_TRIGGERS.items():
            triggers += [
                f"SELECT 'CREATE TRIGGER {name} {when.format(table=table)} EXECUTE FUNCTION "  # noqa: S608 — noms contrôlés par SQL_NAME  # nosec B608
                f"public.{JOURNAL_FUNCTION}()' WHERE NOT EXISTS (SELECT FROM pg_trigger WHERE "
                f"tgname = '{name}' AND tgrelid = 'public.{table}'::regclass) \\gexec",
                f"SELECT 'ALTER TABLE public.{table} ENABLE TRIGGER {name}' WHERE EXISTS (SELECT "  # noqa: S608 — noms contrôlés par SQL_NAME  # nosec B608
                f"FROM pg_trigger WHERE tgname = '{name}' AND tgrelid = 'public.{table}'::regclass "
                "AND tgenabled <> 'O') \\gexec",
            ]
    lines = [
        f"\\getenv runtime_verifier {RUNTIME_VERIFIER}",
        "\\if :{?runtime_verifier}",
        "\\else",
        "\\set runtime_verifier ''",
        "\\endif",
        "SELECT :'runtime_verifier' !~ "
        "'^SCRAM-SHA-256\\$[0-9]+:[A-Za-z0-9+/=]+\\$[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+$' "
        "AS runtime_verifier_invalid \\gset",
        "\\if :runtime_verifier_invalid",
        f"DO $$ BEGIN RAISE EXCEPTION '{RUNTIME_VERIFIER} absente ou invalide'; END $$;",
        "\\endif",
        "BEGIN;",
        f"SET LOCAL lock_timeout = '{ROLES_LOCK_TIMEOUT}';",
        f"SELECT 'CREATE ROLE \"{runtime}\"' WHERE NOT EXISTS "  # noqa: S608 — noms contrôlés par SQL_NAME  # nosec B608
        f"(SELECT FROM pg_roles WHERE rolname = '{runtime}') \\gexec",
        f'ALTER ROLE "{runtime}" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION '
        "NOBYPASSRLS PASSWORD :'runtime_verifier';",
        f'GRANT CONNECT ON DATABASE "{database}" TO "{runtime}";',
        f'GRANT USAGE ON SCHEMA public TO "{runtime}";',
        f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "{runtime}";',
        f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{runtime}";',
        f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA public '
        f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "{runtime}";',
        f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA public '
        f'GRANT USAGE, SELECT ON SEQUENCES TO "{runtime}";',
        *triggers,
        "COMMIT;",
    ]
    return "".join(line + "\n" for line in lines)


def db_state_sql(
    *,
    database: str = DATABASE,
    owner: str = OWNER_ROLE,
    runtime: str = RUNTIME_ROLE,
    table: str = JOURNAL,
) -> str:
    """Contrôles de db-mode (contracts/ops-preprod.md), dans une transaction annulée : rien
    n'est changé. Une ligne par fait : connexions de l'application par rôle, déclencheurs du
    journal et leur état (pg_trigger.tgenabled), puis l'essai d'une modification du journal sous
    le rôle d'exécution (UPDATE sans ligne visée) : SQLSTATE 00000 si elle passe, 42501 si le
    droit manque, autre code sinon (rôle absent, verrou). Lancé par psql en postgres.
    """
    for name in (database, owner, runtime, table):
        if not SQL_NAME.fullmatch(name):
            raise ValueError(f"nom SQL non admis : {name}")
    names = ", ".join(f"'{name}'" for name in JOURNAL_TRIGGERS)
    lines = [
        "BEGIN;",
        f"SET LOCAL lock_timeout = '{ROLES_LOCK_TIMEOUT}';",
        "SELECT 'connexions ' || usename::text || ' ' || count(*)::text FROM pg_stat_activity "  # noqa: S608 — noms contrôlés par SQL_NAME  # nosec B608
        f"WHERE datname = '{database}' AND usename IN ('{owner}', '{runtime}') "
        "AND backend_type = 'client backend' GROUP BY usename ORDER BY usename;",
        "SELECT 'trigger ' || tgname::text || ' ' || tgenabled::text FROM pg_trigger "  # noqa: S608 — noms contrôlés par SQL_NAME  # nosec B608
        f"WHERE tgrelid = 'public.{table}'::regclass AND tgname IN ({names}) ORDER BY tgname;",
        "CREATE FUNCTION pg_temp.fildeau_journal_check() RETURNS text LANGUAGE plpgsql AS $fn$",
        "BEGIN",
        f'    SET LOCAL ROLE "{runtime}";',
        f"    UPDATE public.{table} SET at = at WHERE false;",  # noqa: S608 — nom contrôlé par SQL_NAME  # nosec B608
        f"    RETURN '{SQLSTATE_OK}';",
        "EXCEPTION WHEN OTHERS THEN",
        "    RETURN SQLSTATE;",
        "END",
        "$fn$;",
        "SELECT 'journal ' || pg_temp.fildeau_journal_check();",
        "ROLLBACK;",
    ]
    return "".join(line + "\n" for line in lines)


@dataclass(frozen=True)
class DbState:
    """Ce que les contrôles de db-mode lisent dans la base (db_state_sql)."""

    connections: dict[str, int]
    triggers: dict[str, str]
    journal: str


def parse_db_state(
    output: str, *, owner: str = OWNER_ROLE, runtime: str = RUNTIME_ROLE
) -> DbState | None:
    """Sortie de db_state_sql, lue ligne par ligne avec des motifs stricts sur la ligne
    entière ; None pour toute autre sortie, qui n'est jamais recopiée."""
    line_pattern = re.compile(
        rf"connexions ({re.escape(owner)}|{re.escape(runtime)}) ([0-9]+)"
        rf"|trigger ({'|'.join(map(re.escape, JOURNAL_TRIGGERS))}) ([A-Z])"
        r"|journal ([0-9A-Z]{5})"
    )
    connections: dict[str, int] = {}
    triggers: dict[str, str] = {}
    journal = None
    for line in output.splitlines():
        if not line.strip():
            continue
        match = line_pattern.fullmatch(line.strip())
        if match is None:
            return None
        role, count, trigger, enabled, code = match.groups()
        if role:
            connections[role] = int(count)
        elif trigger:
            triggers[trigger] = enabled
        else:
            journal = code
    return None if journal is None else DbState(connections, triggers, journal)


def db_mode_problems(previous: str, target: str, state: DbState) -> list[str]:
    """Écarts au mode visé (contracts/ops-preprod.md, db-mode : contrôles) ; vide : conforme.

    Entre single et runtime : l'application se connecte avec le rôle du mode visé, et plus du
    tout avec l'autre. Entre runtime et protected : en protected, modification du journal
    refusée au rôle d'exécution et deux déclencheurs actifs ; en runtime, l'inverse.
    """
    problems: list[str] = []
    if "single" in (previous, target):
        wanted, gone = (
            (RUNTIME_ROLE, OWNER_ROLE) if target == "runtime" else (OWNER_ROLE, RUNTIME_ROLE)
        )
        if not state.connections.get(wanted):
            problems.append(f"aucune connexion de {wanted}")
        if lingering := state.connections.get(gone):
            problems.append(f"{lingering} connexion(s) de {gone} venant de l'application")
        return problems
    active = {name for name, enabled in state.triggers.items() if enabled in ("O", "A")}
    if target == "protected":
        if state.journal != SQLSTATE_REFUSED:
            problems.append(
                f"modification du journal non refusée à {RUNTIME_ROLE} (code {state.journal})"
            )
        if missing := sorted(set(JOURNAL_TRIGGERS) - active):
            problems.append(f"déclencheurs du journal absents ou inactifs : {', '.join(missing)}")
        return problems
    if state.journal != SQLSTATE_OK:
        problems.append(f"modification du journal refusée à {RUNTIME_ROLE} (code {state.journal})")
    if state.triggers:
        problems.append(f"déclencheurs du journal encore là : {', '.join(sorted(state.triggers))}")
    return problems


def env_with_mode(text: str, mode: str, password: str | None) -> str:
    """config/.env pour le mode visé : FILDEAU_DB_MODE et FILDEAU_DB_RUNTIME_* réécrites à la
    fin (aucune clé du rôle d'exécution en single), toutes les autres lignes gardées telles
    quelles et dans leur ordre."""

    def mode_line(line: str) -> bool:
        key = line.split("=", 1)[0].strip()
        return key == "FILDEAU_DB_MODE" or key.startswith("FILDEAU_DB_RUNTIME_")

    lines = [line for line in text.splitlines() if not mode_line(line)]
    lines.append(f"FILDEAU_DB_MODE={mode}")
    if mode != "single":
        lines += [
            f"FILDEAU_DB_RUNTIME_USER={RUNTIME_ROLE}",
            f"FILDEAU_DB_RUNTIME_PASSWORD={password}",
        ]
    return "".join(line + "\n" for line in lines)


@dataclass
class WatchMemory:
    """Ce que la surveillance retient d'une minute à l'autre (perdu à son redémarrage)."""

    disk_alert: bool = False
    # Dernier contrôle quotidien réussi (secondes UTC) ; 0 : aucun récent ; None : inconnu.
    scan_success: float | None = None
    scan_next: float | None = None  # prochaine lecture de GitHub (horloge monotone)
    alerts: tuple[str, ...] = ()
    unread: frozenset[str] = frozenset()


@dataclass
class Ops:
    root: Path
    system: System
    durations: dict[str, int] = field(default_factory=dict)
    step_name: str = ""
    memory: WatchMemory = field(default_factory=WatchMemory)
    slowest_fingerprint: float = 0.0
    # Préproduction (option --preprod) ; racine de la production, où sont les fichiers
    # d'exploitation communs (compose.yaml) et le verrou de l'hôte : root par défaut.
    preprod: bool = False
    files_root: Path | None = None
    # Attente d'un verrou pris ailleurs (HOST_LOCK_WAITS) : aucune par défaut, code 3.
    lock_wait: tuple[int, int] = (0, 0)

    # --- Instance -------------------------------------------------------------------------

    @property
    def project(self) -> str:
        return PREPROD_PROJECT if self.preprod else PROJECT

    @property
    def protected(self) -> str:
        """FILDEAU_DATA_PROTECTED imposé à chaque appel de Compose, d'après la marque."""
        return "0" if self.preprod else "1"

    @property
    def operations_root(self) -> Path:
        return self.files_root or self.root

    # --- Chemins ------------------------------------------------------------------------

    @property
    def marker(self) -> Path:
        return self.root / (PREPROD_MARKER if self.preprod else PRODUCTION_MARKER)

    @property
    def compose_file(self) -> Path:
        return self.operations_root / "deploy" / "compose.yaml"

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
    def switch_dir(self) -> Path:
        return self.state_dir / "switch"

    @property
    def media_dir(self) -> Path:
        return self.root / "data" / "media"

    @property
    def staging(self) -> Path:
        return self.root / "backups" / "staging"

    @property
    def restore_dir(self) -> Path:
        return self.root / "restore-test"

    @property
    def local_repository(self) -> Path:
        return self.root / "backups" / "restic"

    @property
    def password_file(self) -> Path:
        return self.config_dir / "restic-password"

    @property
    def demo_file(self) -> Path:
        return self.config_dir / "demo.env"

    @property
    def offsite_file(self) -> Path:
        return self.config_dir / "offsite.env"

    @property
    def monitor_file(self) -> Path:
        return self.config_dir / "monitor.env"

    @property
    def intake_file(self) -> Path:
        return self.config_dir / "intake.env"

    @property
    def push_file(self) -> Path:
        return self.config_dir / "push.env"

    @property
    def bexio_file(self) -> Path:
        """Secret du client bexio (lot F13) : jamais dans une sauvegarde. Avec la base et la clé
        Django, il suffirait à renouveler les jetons ; sans lui, une copie volée ne sert pas
        (revue de sécurité du lot F13, C1). Reposé par JP après une restauration (runbook)."""
        return self.config_dir / "bexio.env"

    # --- Outils ---------------------------------------------------------------------------

    def log(self, message: str) -> None:
        self.system.log(f"préproduction : {message}" if self.preprod else message)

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
            self.project,
            "--file",
            str(self.compose_file),
            "--env-file",
            str(self.env_file),
        ]

    def compose_env(self, digest: str, **extra: str) -> dict[str, str]:
        """Environnement de docker compose : image, racine et protection de l'instance,
        imposées ici (elles l'emportent sur config/.env), jamais lues dans ses réglages."""
        return {
            **os.environ,
            "FILDEAU_IMAGE": image_ref(digest),
            "FILDEAU_ROOT": str(self.root),
            "FILDEAU_DATA_PROTECTED": self.protected,
            **extra,
        }

    def compose(
        self,
        *args: str,
        digest: str,
        code: int,
        check: bool = True,
        extra_env: dict[str, str] | None = None,
        **kwargs,
    ) -> Result:
        env = self.compose_env(digest, **(extra_env or {}))
        return self.run(
            [*self.compose_base(), *args],
            what=f"docker compose {args[0]}",
            code=code,
            check=check,
            env=env,
            **kwargs,
        )

    def restic(self, *args: str, code: int = BACKUP_FAILED, **kwargs) -> Result:
        command = [
            "restic", "--repo", str(self.local_repository),
            "--password-file", str(self.password_file), *args,
        ]  # fmt: skip
        return self.run(command, what=f"restic {args[0]}", code=code, **kwargs)

    def offsite_restic(
        self, settings: dict[str, str], *args: str, code: int = OFFSITE_FAILED, **kwargs
    ) -> Result:
        """restic sur la copie hors du serveur : clés S3 par l'environnement, jamais en argument."""
        env = {**os.environ, **{key: settings[key] for key in OFFSITE_KEYS[1:]}}
        command = [
            "restic", "--repo", settings["OFFSITE_REPOSITORY"],
            "--password-file", str(self.password_file), *args,
        ]  # fmt: skip
        return self.run(
            command, what=f"restic {args[0]} hors du serveur", code=code, env=env, **kwargs
        )

    def server_settings(self) -> dict[str, str]:
        return read_env(self.env_file)

    def monitor_settings(self) -> dict[str, str]:
        # config/monitor.env (monitor-setup) ; config/.env accepté aussi pour MONITOR_BACKUP_URL.
        legacy = {
            key: value
            for key, value in self.server_settings().items()
            if key.startswith("MONITOR_")
        }
        return {**legacy, **read_env(self.monitor_file)}

    def offsite_settings(self) -> dict[str, str] | None:
        """Copie hors du serveur (D-009), ou None tant que offsite-setup n'a pas été fait."""
        if not self.offsite_file.exists():
            return None
        values = read_env(self.offsite_file)
        if any(not values.get(key) for key in OFFSITE_KEYS):
            raise OpsError(
                OFFSITE_FAILED, "config/offsite.env incomplet : relancer fildeau offsite-setup"
            )
        return {key: values[key] for key in OFFSITE_KEYS}

    # --- État et contrôles ----------------------------------------------------------------

    def read_state(self, name: str) -> str | None:
        try:
            value = (self.state_dir / name).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return None
        if not DIGEST.fullmatch(value):
            raise OpsError(REFUSED, f"état illisible : state/{name}")
        return value

    def write_state_value(self, name: str, value: str) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.state_dir / f".{name}.tmp"
        temporary.write_text(value + "\n", encoding="utf-8")
        os.replace(temporary, self.state_dir / name)

    def stage_state(
        self, current: str, previous: str | None, blocked: str | None = None
    ) -> Callable[[], None]:
        """Seul propriétaire du digest en service : prépare l'état avant la bascule, et renvoie ce
        qui le met en place après un succès (D-875).

        Tout est écrit à côté d'abord. Disque plein : l'échec arrive ici, l'ancienne version
        encore en service ; après la bascule, il ne reste que des renommages.
        """
        values = {"previous": previous, "rollback-blocked": blocked, "current": current}
        names = [name for name, value in values.items() if value is not None]
        self.state_dir.mkdir(parents=True, exist_ok=True)
        for name in names:
            (self.state_dir / f".{name}.next").write_text(f"{values[name]}\n", encoding="utf-8")

        def commit() -> None:
            for name in names:
                os.replace(self.state_dir / f".{name}.next", self.state_dir / name)

        return commit

    def switch_on(self, name: str) -> bool:
        return (self.switch_dir / name).is_file()

    def set_switch(self, name: str, on: bool) -> None:
        """Aiguillage de Caddy (D-071) : fichier lu à chaque requête, effet immédiat."""
        path = self.switch_dir / name
        if on:
            self.switch_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{datetime.now().astimezone():%Y-%m-%d %H:%M:%S}\n", encoding="utf-8")
            self.log(f"aiguillage : {name}")
        elif path.exists():
            path.unlink()
            self.log(f"aiguillage : {name} retiré")

    def check_instance(self) -> None:
        """Intention conforme à la marque, réglages de l'instance cohérents (D-242, R11).

        Sans --preprod, la marque PROTECTED_DATA seule ; avec, FICTITIOUS_DATA seule. Aucun
        appel à Docker : le refus vient avant toute action.
        """
        present = {
            name for name in (PRODUCTION_MARKER, PREPROD_MARKER) if (self.root / name).is_file()
        }
        if present != {self.marker.name}:
            found = ", ".join(sorted(present)) or "aucune"
            raise OpsError(
                REFUSED,
                f"environnement non reconnu : marque {self.marker.name} seule attendue dans "
                f"{self.root} (trouvée : {found})",
            )
        settings = self.server_settings()
        project = settings.get("COMPOSE_PROJECT_NAME")
        if project != (PREPROD_PROJECT if self.preprod else None):
            raise OpsError(
                REFUSED,
                "config/.env : COMPOSE_PROJECT_NAME doit valoir fildeau-preprod en "
                "préproduction et rester absente en production",
            )
        if not self.preprod and "FILDEAU_DATA_PROTECTED" in settings:
            raise OpsError(
                REFUSED,
                "config/.env : FILDEAU_DATA_PROTECTED est imposé par fildeau, jamais réglé ici",
            )
        if self.preprod:
            # Sans ces lignes, Caddy publierait les ports 80 et 443 sur toutes les interfaces
            # (valeurs par défaut de compose.yaml) ; refus avant toute action (D-241, TM-043).
            for key in PREPROD_PUBLISH_KEYS:
                if not LOCAL_PUBLISH.fullmatch(settings.get(key, "")):
                    raise OpsError(
                        REFUSED,
                        f"config/.env : {key}=127.0.0.1:<port> attendu en préproduction "
                        "(interface locale seulement)",
                    )
        check_db_mode(settings)

    def check_space(self) -> None:
        """Assez de place pour aller au bout d'un déploiement ; sinon rien ne commence."""
        for path in (str(self.root), *DISK_PATHS):
            usage = self.system.disk_usage(path)
            if usage is not None and usage[1] >= DISK_FULL:
                raise OpsError(
                    REFUSED,
                    f"disque de {path} rempli à {int(usage[1])} % : faire de la place d'abord "
                    "(runbook, « Incidents »)",
                )

    def files_revision(self) -> str:
        """Commit des fichiers d'exploitation du serveur (bootstrap.sh files), comparé à la version
        déployée par le workflow ; « inconnue » s'il n'est pas noté."""
        try:
            text = (self.files_root / "deploy" / "REVISION").read_text(encoding="utf-8").strip()
        except OSError:
            return "inconnue"
        return text if COMMIT.fullmatch(text) else "inconnue"

    def remove_old_images(self) -> None:
        """Images de Fildeau devenues inutiles retirées après un déploiement de la production
        (D-877) : restent la version en service et la précédente de chaque instance. Jamais de
        « prune », jamais l'image d'un autre logiciel, jamais de retrait forcé. Le verrou de
        l'hôte est tenu : aucune autre opération ne tire une image. Un échec ne fait qu'une ligne
        au journal."""
        preprod = Path(os.environ.get("FILDEAU_PREPROD_ROOT", DEFAULT_PREPROD_ROOT))
        kept = set()
        try:
            for root in (self.root, preprod):
                for name in ("current", "previous"):
                    path = root / "state" / name
                    if not path.exists():
                        continue
                    digest = path.read_text(encoding="utf-8").strip()
                    if not DIGEST.fullmatch(digest):
                        raise ValueError("état illisible")
                    kept.add(digest)
        except (OSError, ValueError) as error:
            self.log(f"anciennes images gardées : {error}")
            return
        listing = self.docker(
            "image", "ls", "--digests", "--no-trunc", "--format", "{{.Digest}}",
            IMAGE_REPOSITORY, code=UNHEALTHY, check=False,
        )  # fmt: skip
        if listing.returncode != 0:
            self.log("anciennes images gardées : liste illisible")
            return
        found = {line for line in listing.stdout.split() if DIGEST.fullmatch(line)}
        for digest in sorted(found - kept):
            removed = self.docker("image", "rm", image_ref(digest), code=UNHEALTHY, check=False)
            outcome = "retirée" if removed.returncode == 0 else "non retirée"
            self.log(f"ancienne image {outcome} : {digest}")

    def db_mode(self) -> str:
        """Mode de la base de l'instance (config/.env, contrôlé par check_db_mode)."""
        return self.server_settings().get("FILDEAU_DB_MODE", "single")

    def check_environment(self) -> None:
        self.check_instance()
        self.check_no_docker_volume()
        self.check_secret_files()

    def check_secret_files(self) -> None:
        for name in SECRET_FILES:
            path = self.config_dir / name
            if path.exists() and not readable(path):
                raise OpsError(
                    REFUSED,
                    f"config/{name} est illisible pour deploy : le poser avec « sudo chown "
                    f"deploy:deploy » et « sudo chmod 600 » (runbook), puis relancer",
                )

    def check_no_docker_volume(self) -> None:
        label = f"label=com.docker.compose.project={self.project}"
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
                destination = mount.get("Destination", "?")
                if mount.get("Type") == "volume" and not is_temporary_volume(mount, self.project):
                    raise OpsError(
                        REFUSED,
                        f"volume Docker sur {destination} : les données doivent être des "
                        "montages de l'hôte",
                    )
                if mount.get("Type") == "bind" and not self.own_mount(mount.get("Source")):
                    # Conteneur de ce projet monté sur les dossiers de l'autre instance (Compose
                    # lancé à la main avec d'autres réglages) : jamais démarré, ni sa base vidée.
                    raise OpsError(
                        REFUSED,
                        f"montage de l'hôte sur {destination} hors de {self.root} et des "
                        "fichiers d'exploitation : conteneur d'une autre instance ?",
                    )

    def own_mount(self, source: object) -> bool:
        """Source d'un montage de l'hôte dans la racine de l'instance ou dans les fichiers
        d'exploitation (deploy/ : caddy, db-init), comparée dossier par dossier."""
        if not isinstance(source, str) or not source.startswith("/"):
            return False
        path = Path(os.path.normpath(source))
        return any(path.is_relative_to(base) for base in (self.root, self.compose_file.parent))

    def acquire(self, handle: TextIO, taken: Callable[[], str]) -> None:
        """Verrou exclusif (flock) ; pris ailleurs : attente bornée selon lock_wait, puis code 3,
        avec le motif donné par taken."""
        import fcntl  # Serveur Linux seulement.

        limit, interval = self.lock_wait
        waited = 0
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if waited >= limit:
                    raise OpsError(LOCKED, taken()) from None
                if waited == 0:
                    self.log(f"{taken()} : attente, au plus {limit // 60} min")
                self.system.sleep(interval)
                waited += interval

    @contextlib.contextmanager
    def locked(self) -> Iterator[None]:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(self.state_dir / "lock", "a", encoding="utf-8") as handle:
            self.acquire(handle, lambda: "une autre opération est en cours (verrou pris)")
            yield

    @contextlib.contextmanager
    def host_locked(self, command: str) -> Iterator[None]:
        """Verrou de l'hôte (revue R4, FR-007), commun aux deux instances : jamais deux
        remplacements à la fois, ni des parcours pendant un remplacement, même pour une
        commande lancée à la main. Non bloquant (sauf HOST_LOCK_WAITS) : pris ailleurs, code 3,
        rien n'est fait. Le détenteur (instance, commande, heure) est noté dans le fichier du
        verrou et repris dans le motif du refus."""
        state = self.operations_root / "state"
        state.mkdir(parents=True, exist_ok=True)
        path = state / HOST_LOCK

        def taken() -> str:
            with contextlib.suppress(OSError):
                holder = path.read_text(encoding="utf-8").strip()
                if HOLDER.fullmatch(holder):
                    return f"une autre opération est en cours sur le serveur ({holder})"
            return "une autre opération est en cours sur le serveur (verrou de l'hôte pris)"

        with open(path, "a", encoding="utf-8") as handle:
            self.acquire(handle, taken)
            instance = "préproduction" if self.preprod else "production"
            stamp = datetime.now().astimezone()
            handle.truncate(0)
            handle.write(f"{instance} {command} depuis {stamp:%d.%m %H:%M}\n")
            handle.flush()
            try:
                yield
            finally:
                handle.truncate(0)  # rendu : fichier vide, comme avant

    def require_current(self) -> str:
        current = self.read_state("current")
        if current is None:
            raise OpsError(REFUSED, "aucune version en service : déployer d'abord")
        return current

    def operation_running(self) -> bool:
        """Vrai si une opération (déploiement, sauvegarde, restauration) tient le verrou.

        Le verrou est seulement regardé, jamais gardé : une opération n'attend jamais la
        relève des bons et n'échoue jamais à cause d'elle."""
        import fcntl  # Serveur Linux seulement.

        path = self.state_dir / "lock"
        if not path.exists():
            return False
        with open(path, "a", encoding="utf-8") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(handle, fcntl.LOCK_UN)
        return False

    def check_proxy(self) -> None:
        """Caddy doit lire l'aiguillage (state/switch) : sinon une bascule couperait le service."""
        ids = self.docker(
            "ps", "--quiet",
            "--filter", f"label=com.docker.compose.project={self.project}",
            "--filter", "label=com.docker.compose.service=caddy",
            code=REFUSED,
        ).stdout.split()  # fmt: skip
        destinations: list[str] = []
        if ids:
            destinations = self.docker(
                "inspect", "--format", "{{range .Mounts}}{{println .Destination}}{{end}}", *ids,
                code=REFUSED,
            ).stdout.split()  # fmt: skip
        if SWITCH_MOUNT not in destinations:
            raise OpsError(
                REFUSED,
                "Caddy ne lit pas l'aiguillage (state/switch) : appliquer l'étape files, puis "
                "« fildeau compose up --detach caddy » hors des heures de travail (runbook)",
            )

    def check_off_hours(self) -> None:
        """--maintenance : jamais pendant les heures de travail du client (D-071)."""
        now = self.system.local_time()
        if now is None:
            raise OpsError(REFUSED, f"fuseau {TIMEZONE} introuvable : maintenance refusée")
        start, end = WORK_HOURS
        if now.weekday() < 5 and start <= now.hour < end:
            raise OpsError(
                REFUSED,
                f"maintenance refusée pendant les heures de travail (du lundi au vendredi, de "
                f"{start} h à {end} h, heure suisse) : relancer après {end} h ou le week-end",
            )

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
        """Empreintes de la vraie base et des fichiers (data_fingerprint, des comptages
        seulement) dans un conteneur éphémère connecté en propriétaire des tables
        (owner_credentials) : elles ne dépendent pas du rôle d'exécution, absent d'une base
        neuve jusqu'à l'étape roles (correctif T4, D-320)."""
        owner, extra = self.owner_credentials()
        output = self.compose(
            "run", "--rm", "--no-deps", "-T", *owner, "app",
            "python", "manage.py", "data_fingerprint",
            digest=digest, code=code, extra_env=extra,
        ).stdout  # fmt: skip
        return parse_manifest(output, code)

    def files_fingerprint(self, digest: str, code: int, light: bool) -> dict:
        """Empreinte des fichiers d'une sauvegarde : complète (dans le conteneur) ou légère."""
        if light:
            return light_files(self.media_dir)
        started = self.system.now()
        files = self.fingerprint(digest, code)["files"]
        self.slowest_fingerprint = max(self.slowest_fingerprint, self.system.now() - started)
        return files

    def light_wanted(self) -> bool:
        """D19 : empreinte légère pendant un déploiement si la dernière complète a dépassé 20 s."""
        try:
            text = (self.state_dir / FINGERPRINT_STATE).read_text(encoding="utf-8")
            seconds = float(text.strip())
        except (FileNotFoundError, ValueError):
            return False
        if seconds <= LIGHT_AFTER_SECONDS:
            return False
        self.log(
            f"empreinte des fichiers légère (chemin et taille) : la dernière complète a pris "
            f"{seconds:.0f} s"
        )
        return True

    def record_fingerprint_duration(self) -> None:
        """Durée de la plus lente empreinte complète, lue par le déploiement suivant (D19).

        Simple indication : une écriture impossible (disque plein) est journalisée et ne fait
        pas échouer la sauvegarde, déjà vérifiée ; le déploiement suivant relit l'ancienne.
        """
        seconds = round(self.slowest_fingerprint)
        try:
            self.write_state_value(FINGERPRINT_STATE, str(seconds))
        except OSError as error:
            self.log(f"durée de l'empreinte des fichiers non notée : {error}")
            return
        if seconds > LIGHT_AFTER_SECONDS:
            self.log(
                f"empreinte complète des fichiers : {seconds} s ; les déploiements prendront "
                "l'empreinte légère (chemin et taille)"
            )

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
        check: bool = True,
    ) -> Result:
        """Lance l'image de l'application contre une base temporaire, jamais la base réelle."""
        args = ["run", "--rm", *self.temporary_app_options(database, work)]
        if media is not None:
            args += ["--volume", f"{media}:/data/media:ro"]
        return self.docker(*args, image_ref(digest), *command, code=code, check=check)

    def temporary_fingerprint(
        self, digest: str, database: TemporaryDatabase, work: Path, code: int
    ) -> dict:
        """Manifeste des tables d'une base temporaire (sans les fichiers, non montés)."""
        output = self.run_app(
            digest, database, work, ["python", "manage.py", "data_fingerprint"], code
        ).stdout
        return parse_manifest(output, code)

    def temporary_app_options(self, database: TemporaryDatabase, work: Path) -> list[str]:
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
        return [
            "--network", database.name, "--env-file", str(env_file),
            "--user", f"{os.getuid()}:{os.getgid()}",
        ]  # fmt: skip

    @contextlib.contextmanager
    def serve_app(
        self, digest: str, database: TemporaryDatabase, work: Path, media: Path, code: int
    ) -> Iterator[str]:
        """Application de l'image (gunicorn) sur la base temporaire : réseau interne, aucun port."""
        name = f"{database.name}-app"
        self.docker(
            "run", "--detach", "--rm", "--name", name,
            *self.temporary_app_options(database, work),
            "--volume", f"{media}:/data/media:ro", image_ref(digest),
            code=code,
        )  # fmt: skip
        try:
            yield name
        finally:
            self.docker("stop", name, code=code, check=False)

    def wait_temporary_app(self, name: str, version: str, code: int) -> None:
        deadline = self.system.now() + HEALTH_TIMEOUT
        while True:
            result = self.docker(
                "exec", name, "python", "-c", HEALTH_SCRIPT, code=code, check=False
            )
            if result.returncode == 0 and is_healthy(result.stdout, version):
                return
            if self.system.now() >= deadline:
                raise OpsError(code, "application restaurée : /healthz ne répond pas")
            self.system.sleep(3)

    def serves(self, digest: str, version: str, service: str = "app") -> bool:
        """Un appel à /healthz dans le conteneur du service : la version attendue répond-elle ?"""
        result = self.compose(
            "exec", "-T", service, "python", "-c", HEALTH_SCRIPT,
            digest=digest, code=UNHEALTHY, check=False,
        )  # fmt: skip
        return result.returncode == 0 and is_healthy(result.stdout, version)

    def wait_healthy(self, digest: str, version: str, service: str = "app") -> None:
        deadline = self.system.now() + HEALTH_TIMEOUT
        while not self.serves(digest, version, service):
            if self.system.now() >= deadline:
                raise OpsError(
                    UNHEALTHY, f"{service} : /healthz ne répond pas avec la version {version}"
                )
            self.system.sleep(3)

    # --- Sauvegarde ----------------------------------------------------------------------

    def snapshot(self, tag: str | None, files: Sequence[Path]) -> str:
        args = ["backup", "--json", "--tag", PROJECT, f"--exclude={self.bexio_file}"]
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

    def backup(
        self,
        digest: str,
        tag: str | None,
        *,
        stack: contextlib.ExitStack,
        work: Path,
        light: bool = False,
    ) -> tuple[str, dict, TemporaryDatabase]:
        """Sauvegarde vérifiée, application en marche (D-071, ADR-0004).

        Le dump est cohérent par lui-même (pg_dump) : le manifeste de ses tables est calculé sur
        une base temporaire restaurée de ce dump, ce qui prouve aussi qu'il se restaure. Les
        fichiers ne se figent pas : leur empreinte est prise avant le dump et reprise après
        l'instantané ; si elle a changé (pièce jointe ajoutée ou supprimée), l'instantané est
        écarté et la sauvegarde recommence. Empreinte légère (chemin et taille) si light, pour
        un déploiement quand la complète est trop lente (D19) ; sinon sa durée est retenue.
        Renvoie l'instantané, son manifeste et la base temporaire, laissée ouverte pour la
        répétition et fermée avec stack.
        """
        if tag is not None and not TAG.fullmatch(tag):
            raise OpsError(REFUSED, "étiquette non valide (lettres, chiffres, . _ -)")
        # Verrou laissé dans le dépôt par une coupure de courant : retiré s'il est abandonné
        # (processus disparu, ou plus de 30 minutes), sinon « forget » échouerait chaque nuit.
        self.restic("unlock")
        self.staging.mkdir(mode=0o700, parents=True, exist_ok=True)
        dump = self.staging / "fildeau.dump"
        manifest_path = self.staging / "manifest.json"
        self.slowest_fingerprint = 0.0
        try:
            for attempt in range(1, BACKUP_ATTEMPTS + 1):
                files = self.files_fingerprint(digest, BACKUP_FAILED, light)
                self.dump_database(dump, digest, BACKUP_FAILED)
                with contextlib.ExitStack() as attempt_stack:
                    database = attempt_stack.enter_context(
                        self.temporary_database(dump, digest, work, BACKUP_FAILED)
                    )
                    tables = self.temporary_fingerprint(digest, database, work, BACKUP_FAILED)
                    manifest = {**tables, "files": files}
                    manifest_path.write_text(
                        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
                    )
                    snapshot = self.snapshot(tag, [dump, manifest_path])
                    if self.files_fingerprint(digest, BACKUP_FAILED, light) == files:
                        self.verify_snapshot(snapshot, digest)
                        self.restic("forget", "--tag", PROJECT, *RETENTION, "--prune")
                        if not light:
                            self.record_fingerprint_duration()
                        stack.enter_context(attempt_stack.pop_all())
                        return snapshot, manifest, database
                    self.log(
                        f"fichiers modifiés pendant la sauvegarde (essai {attempt}/"
                        f"{BACKUP_ATTEMPTS}) : instantané {snapshot} écarté"
                    )
                    self.restic("forget", snapshot)
            raise OpsError(
                BACKUP_FAILED, f"fichiers modifiés pendant la sauvegarde ({BACKUP_ATTEMPTS} essais)"
            )
        finally:
            for name in ("fildeau.dump", "manifest.json", "verify.dump"):
                (self.staging / name).unlink(missing_ok=True)

    def backup_command(self, tag: str | None) -> tuple[str, str]:
        """Sauvegarde vérifiée, puis copie hors du serveur si elle est configurée (D-009)."""
        self.check_environment()
        with self.locked():
            digest = self.require_current()
            with (
                self.step("backup"),
                self.workspace("sauvegarde") as work,
                contextlib.ExitStack() as stack,
            ):
                snapshot, _, _ = self.backup(digest, tag, stack=stack, work=work)
            self.log(f"instantané local {snapshot} vérifié")
            if self.preprod:
                self.log("aucune copie hors du serveur : données fictives (spec 013)")
                return snapshot, "none"
            if self.offsite_settings() is None:
                self.log("copie hors du serveur non configurée (D-009) : fildeau offsite-setup")
                return snapshot, "none"
            with self.step("offsite"):
                self.offsite_copy(self.offsite_settings(), snapshot)
        return snapshot, "ok"

    def list_snapshots(self, restic: Callable[..., Result], code: int) -> list[dict]:
        output = restic("snapshots", "--json", "--tag", PROJECT, code=code).stdout
        try:
            snapshots = json.loads(output)
        except ValueError:
            raise OpsError(code, "liste des instantanés illisible") from None
        if not isinstance(snapshots, list):
            raise OpsError(code, "liste des instantanés illisible")
        return [item for item in snapshots if isinstance(item, dict)]

    def offsite_copy(self, settings: dict[str, str], snapshot: str) -> int:
        """Copie les instantanés manquants, même rétention, puis vérifie la copie."""
        self.offsite_restic(settings, "unlock")  # comme pour le dépôt local (backup)
        self.offsite_restic(
            settings, "copy", "--from-repo", str(self.local_repository),
            "--from-password-file", str(self.password_file), "--tag", PROJECT,
        )  # fmt: skip
        self.offsite_restic(settings, "forget", "--tag", PROJECT, *RETENTION, "--prune")
        copies = self.list_snapshots(
            functools.partial(self.offsite_restic, settings), OFFSITE_FAILED
        )
        if not any(snapshot in (item.get("id"), item.get("original")) for item in copies):
            raise OpsError(
                OFFSITE_FAILED, f"instantané {snapshot} absent de la copie hors du serveur"
            )
        self.offsite_restic(settings, "check")
        return len(copies)

    def offsite_setup(self, endpoint: str, region: str, bucket: str) -> int:
        """Mise en place par JP (D-009) : clés saisies au clavier, gardées si elles marchent."""
        endpoint = endpoint.removesuffix("/")
        if not ENDPOINT.fullmatch(endpoint):
            raise OpsError(REFUSED, "adresse S3 non valide : https://<nom>, sans chemin")
        if not REGION.fullmatch(region):
            raise OpsError(REFUSED, "région non valide : minuscules, chiffres et tirets")
        if not BUCKET.fullmatch(bucket) or ".." in bucket:
            raise OpsError(REFUSED, "nom de bucket non valide : minuscules, chiffres, . et -")
        access = self.system.ask_secret("Clé d'accès S3 (rien ne s'affiche) : ").strip()
        secret = self.system.ask_secret("Clé secrète S3 (rien ne s'affiche) : ").strip()
        if not S3_KEY.fullmatch(access) or not S3_KEY.fullmatch(secret):
            raise OpsError(REFUSED, "clé vide ou non valide : rien n'est enregistré")
        settings = {
            "OFFSITE_REPOSITORY": f"s3:{endpoint}/{bucket}/{PROJECT}",
            "AWS_DEFAULT_REGION": region,
            "AWS_ACCESS_KEY_ID": access,
            "AWS_SECRET_ACCESS_KEY": secret,
        }
        self.check_environment()
        with self.locked():
            snapshot = self.latest_snapshot(self.restic, BACKUP_FAILED)
            found = self.offsite_restic(settings, "cat", "config", check=False)
            if found.returncode == RESTIC_NO_REPOSITORY:
                # Mêmes paramètres de découpage que le dépôt local : la copie déduplique.
                self.offsite_restic(
                    settings, "init", "--from-repo", str(self.local_repository),
                    "--from-password-file", str(self.password_file), "--copy-chunker-params",
                )  # fmt: skip
            elif found.returncode != 0:
                raise OpsError(
                    OFFSITE_FAILED,
                    "stockage injoignable ou clés refusées : rien n'est enregistré",
                )
            write_private(self.offsite_file, settings)
            with self.step("offsite"):
                return self.offsite_copy(settings, snapshot)

    def send_signal(self, url: str, body: str | None = None) -> bool:
        """Signal au service de surveillance (FR-054) : son échec ne fait jamais échouer.

        Vrai si le service l'a accepté.
        """
        try:
            return self.system.notify(url, body)
        except (OSError, ValueError, http.client.HTTPException) as error:
            self.log(f"signal de surveillance impossible : {error}")
            return False

    def signal_monitor(self, ok: bool) -> None:
        """Résultat d'une sauvegarde : réussite, ou échec (/fail) qui alerte tout de suite."""
        url = self.monitor_settings().get("MONITOR_BACKUP_URL", "")
        if not url:
            return
        if not url.startswith("https://"):
            self.log("MONITOR_BACKUP_URL ignorée : adresse https:// attendue")
            return
        self.send_signal(url if ok else url.rstrip("/") + "/fail")

    # --- Motifs d'alerte de la surveillance (D-120, D-121) --------------------------------
    # Chaque mesure renvoie (alerte ?, phrase) ou None si elle est impossible. En essai, la
    # vraie mesure est faite et le motif part quel que soit son résultat (seuil d'essai).

    def check_disk(self, trial: bool) -> tuple[bool, str] | None:
        """Le plus rempli des systèmes de fichiers de Fildeau, de Docker et de la racine."""
        seen: dict[int, tuple[str, float]] = {}
        for path in (str(self.root), *DISK_PATHS):
            usage = self.system.disk_usage(path)
            if usage is not None:
                seen.setdefault(usage[0], (path, usage[1]))
        if not seen:
            return None
        path, percent = max(seen.values(), key=lambda item: item[1])
        measure = f"Disque de {path} rempli à {int(percent)} %"
        if trial:
            return True, f"{measure} (seuil d'essai : 0 %)."
        threshold = DISK_CLEAR if self.memory.disk_alert else DISK_ALERT
        self.memory.disk_alert = percent >= threshold
        return self.memory.disk_alert, f"{measure} (alerte dès {int(DISK_ALERT)} %)."

    def check_certificate(self, domain: str, trial: bool) -> tuple[bool, str] | None:
        """Certificat de chaque nom du site (revue R10). Un seul nom : « du site ». Plusieurs :
        chaque nom désigné par son rang dans FILDEAU_DOMAIN, jamais par le nom lui-même (le
        signal part chez le service d'alerte) ; un certificat illisible est un défaut quand un
        autre se lit, la sonde ne visant que le premier nom. Aucun lisible : mesure impossible.
        """
        names = domain_names(domain)
        expiries = [self.system.certificate_expiry(name) for name in names]
        if all(expiry is None for expiry in expiries):
            return None
        now = self.system.epoch()
        if len(names) == 1:
            left = expiries[0] - now
            measure = f"Certificat du site valable encore {plural(int(left // 86400), 'jour')}"
            if trial:
                return True, f"{measure} (seuil d'essai : toujours)."
            return left < CERTIFICATE_DAYS * 86400, (
                f"{measure} (alerte sous {CERTIFICATE_DAYS} jours) : le renouvellement "
                "automatique ne se fait plus."
            )
        measures: list[str] = []
        faults: list[str] = []
        for rank, expiry in enumerate(expiries, 1):
            name = f"Certificat du nom {rank} du site (FILDEAU_DOMAIN)"
            if expiry is None:
                measures.append(f"nom {rank} illisible")
                faults.append(f"{name} illisible : ce nom ne répond pas en HTTPS.")
                continue
            left = expiry - now
            days = plural(int(left // 86400), "jour")
            measures.append(f"nom {rank} valable encore {days}")
            if left < CERTIFICATE_DAYS * 86400:
                faults.append(
                    f"{name} valable encore {days} (alerte sous {CERTIFICATE_DAYS} jours) : "
                    "le renouvellement automatique ne se fait plus."
                )
        if trial:
            return True, (
                f"Certificats du site (FILDEAU_DOMAIN) : {', '.join(measures)} "
                "(seuil d'essai : toujours)."
            )
        return bool(faults), " ".join(faults)

    def check_errors(self, trial: bool) -> tuple[bool, str] | None:
        """Erreurs du serveur des 5 dernières minutes, comptées dans le journal de app et
        app-next : les lignes ne sont jamais affichées ni transmises."""
        listing = self.docker(
            "ps", "--filter", f"label=com.docker.compose.project={self.project}",
            "--filter", "label=com.docker.compose.oneoff=False",
            "--format", '{{.ID}} {{.Label "com.docker.compose.service"}}',
            code=UNHEALTHY, check=False,
        )  # fmt: skip
        if listing.returncode != 0:
            return None
        containers = [
            words[0]
            for words in map(str.split, listing.stdout.splitlines())
            if len(words) == 2 and words[1] in ERROR_SERVICES
        ]
        count = 0
        read = not containers
        for container in containers:
            logs = self.docker(
                "logs", "--since", f"{ERRORS_WINDOW}s", "--tail", "20000", container,
                code=UNHEALTHY, check=False,
            )  # fmt: skip
            if logs.returncode != 0:
                continue  # conteneur remplacé entre-temps (bascule d'un déploiement)
            read = True
            lines = (logs.stdout + "\n" + logs.stderr).splitlines()
            count += sum(1 for line in lines if any(form.match(line) for form in ERROR_LINES))
        if not read:
            return None
        measure = f"{plural(count, 'erreur')} du serveur sur les 5 dernières minutes"
        if trial:
            return True, f"{measure} (seuil d'essai : 0)."
        return count >= ERRORS_ALERT, f"{measure} (alerte dès {ERRORS_ALERT})."

    def last_scan(self) -> float | None:
        """Création (secondes UTC) du dernier scan planifié dont le job build a réussi.

        0 : aucun parmi les dix derniers ; None : GitHub illisible.
        """
        listing = self.system.fetch_json(SCAN_RUNS)
        runs = listing.get("workflow_runs") if isinstance(listing, dict) else None
        if not isinstance(runs, list):
            return None
        dated = []
        for run in runs:
            if isinstance(run, dict) and isinstance(run.get("id"), int):
                created = github_time(run.get("created_at"))
                if created is not None:
                    dated.append((created, run))
        for created, run in sorted(dated, key=lambda item: item[0], reverse=True):
            if run.get("conclusion") == "success":
                return created
            # Échec d'un autre job (tests) : le contrôle de l'image a pu réussir quand même.
            listing = self.system.fetch_json(f"{GITHUB_API}/actions/runs/{run['id']}/jobs")
            jobs = listing.get("jobs") if isinstance(listing, dict) else None
            if not isinstance(jobs, list):
                return None
            if any(
                isinstance(job, dict)
                and job.get("name") == SCAN_JOB
                and job.get("conclusion") == "success"
                for job in jobs
            ):
                return created
        return 0.0

    def check_scan(self, trial: bool) -> tuple[bool, str] | None:
        """Alerte si aucun contrôle quotidien n'a réussi ni hier ni aujourd'hui (jours UTC)."""
        memory = self.memory
        now = self.system.now()
        if trial or memory.scan_next is None or now >= memory.scan_next:
            found = self.last_scan()
            if found is not None:
                memory.scan_success = found
                memory.scan_next = now + SCAN_REFRESH
            else:
                memory.scan_next = now + SCAN_RETRY
                if trial:
                    return None
        success = memory.scan_success
        if success is None:
            return None
        today = datetime.fromtimestamp(self.system.epoch(), UTC).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        missing = success < (today - timedelta(days=1)).timestamp()
        if success:
            measure = f"Dernier contrôle de sécurité quotidien réussi le {swiss_text(success)}"
        else:
            measure = "Aucun contrôle de sécurité quotidien réussi parmi les dix derniers"
        if trial:
            return True, f"{measure} (seuil d'essai : toujours)."
        return missing, (
            f"{measure} (alerte s'il manque un jour) : CI planifiée de GitHub en retard ou en "
            "échec."
        )

    def check_notifications(self, trial: bool) -> tuple[bool, str] | None:
        """Passe de la minute des notifications (R14), seul chemin de l'alerte au bureau des
        urgences sans réponse : alerte quand la dernière passe notée a plus de 10 minutes
        (minuteur arrêté, passe en échec à chaque minute). Rien tant que le minuteur n'a
        jamais tourné : aucune heure notée."""
        try:
            text = (self.state_dir / TICK_STATE).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return None if trial else (False, "")
        except OSError:
            return None
        try:
            last = float(text)
        except ValueError:
            return None
        age = self.system.epoch() - last
        minutes = plural(max(0, int(age // 60)), "minute")
        measure = f"Dernière passe des notifications il y a {minutes}"
        if trial:
            return True, f"{measure} (seuil d'essai : toujours)."
        return age > TICK_ALERT, (
            f"{measure} (alerte après {TICK_ALERT // 60} minutes) : l'alerte au bureau des "
            "urgences sans réponse ne part plus."
        )

    def check_worksites(self, trial: bool) -> tuple[bool, str] | None:
        """Contrôle des retards des chantiers (D-273) : alerte quand le dernier contrôle réussi a
        plus de 10 minutes alors que la passe des urgences tourne ; passe arrêtée : le motif
        « notifications » le dit seul. Rien tant qu'aucune passe ne l'a noté."""
        try:
            text = (self.state_dir / WORKSITES_STATE).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return None if trial else (False, "")
        except OSError:
            return None
        try:
            last = float(text)
        except ValueError:
            return None
        age = self.system.epoch() - last
        minutes = plural(max(0, int(age // 60)), "minute")
        measure = f"Dernier contrôle des retards des chantiers il y a {minutes}"
        if trial:
            return True, f"{measure} (seuil d'essai : toujours)."
        urgents = self.check_notifications(False)
        if urgents is None or urgents[0]:
            return False, ""
        return age > TICK_ALERT, (
            f"{measure} (alerte après {TICK_ALERT // 60} minutes) : le contrôle des retards des "
            "chantiers ne tourne plus ; les alertes d'urgence partent."
        )

    def check_recurring(self, trial: bool) -> tuple[bool, str] | None:
        """Passage quotidien des entretiens (lot F14, D-255) : alerte quand la dernière passe
        notée compte un entretien en erreur, ou a plus de 26 heures (minuteur arrêté, passage
        en panne sans ligne RESULT). Rien tant que le minuteur n'a jamais tourné."""
        try:
            text = (self.state_dir / RECURRING_STATE).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return None if trial else (False, "")
        except OSError:
            return None
        try:
            stamp, counted = text.split()
            last, errors = float(stamp), int(counted)
        except ValueError:
            return None
        age = self.system.epoch() - last
        measure = (
            f"Dernière passe des entretiens il y a {plural(max(0, int(age // 3600)), 'heure')}"
        )
        if trial:
            return True, f"{measure} (seuil d'essai : toujours)."
        if errors > 0:
            return True, (
                f"{measure}, avec {plural(errors, 'entretien')} en erreur : leurs demandes ne "
                "sont pas créées (journal du serveur : journalctl -t fildeau)."
            )
        return age > RECURRING_ALERT, (
            f"{measure} (alerte après {RECURRING_ALERT // 3600} heures) : les demandes des "
            "entretiens périodiques ne sont plus créées."
        )

    def check_purge(self, trial: bool) -> tuple[bool, str] | None:
        """Effacement de la nuit (revue de sécurité du lot F12) : alerte quand le dernier
        effacement réussi a plus de 50 heures (crochet en échec, minuteur de la sauvegarde
        arrêté). Rien tant que « fildeau purge » n'a jamais tourné ; son premier échec note
        l'heure, pour que le motif parte aussi d'une panne dès le début."""
        try:
            text = (self.state_dir / PURGE_STATE).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return None if trial else (False, "")
        except OSError:
            return None
        try:
            last = float(text)
        except ValueError:
            return None
        age = self.system.epoch() - last
        hours = plural(max(0, int(age // 3600)), "heure")
        measure = f"Dernier effacement de la nuit réussi il y a {hours}"
        if trial:
            return True, f"{measure} (seuil d'essai : toujours)."
        return age > PURGE_ALERT, (
            f"{measure} (alerte après {PURGE_ALERT // 3600} heures) : des données dont la durée "
            "de conservation est écoulée (entre autres les positions des véhicules de plus de 30 "
            "jours, les adresses converties et les traces de connexion) ne sont plus effacées "
            "(journal du serveur : journalctl -t fildeau)."
        )

    def check_restore(self, trial: bool) -> tuple[bool, str] | None:
        """Test de restauration du dimanche (D-876) : alerte quand le dernier test réussi a plus de
        8 jours (minuterie arrêtée, test jamais lancé). Un test en échec alerte déjà lui-même."""
        try:
            last = float((self.state_dir / RESTORE_STATE).read_text(encoding="utf-8"))
        except FileNotFoundError:
            if trial:
                return None
            try:
                self.write_state_value(RESTORE_STATE, str(int(self.system.epoch())))
            except OSError:
                return None
            return False, ""
        except (OSError, ValueError):
            return None
        days = plural(max(0, int((self.system.epoch() - last) // 86400)), "jour")
        measure = f"Dernier test de restauration réussi il y a {days}"
        if trial:
            return True, f"{measure} (seuil d'essai : toujours)."
        return self.system.epoch() - last > RESTORE_ALERT, (
            f"{measure} (alerte après {RESTORE_ALERT // 86400} jours) : plus rien ne prouve que "
            "les sauvegardes se restaurent (runbook, « Test de restauration »)."
        )

    def check_restarts(self, trial: bool) -> tuple[bool, str] | None:
        """Services de la production relancés par Docker depuis moins de 15 minutes (plantage,
        mémoire épuisée) : le site répond de nouveau, rien d'autre ne le dirait (D-876)."""
        listing = self.docker(
            "ps", "--quiet", "--filter", f"label=com.docker.compose.project={self.project}",
            "--filter", "label=com.docker.compose.oneoff=False",
            code=UNHEALTHY, check=False,
        )  # fmt: skip
        containers = listing.stdout.split()
        if listing.returncode != 0 or not containers:
            return None
        recent = []
        read = False
        for container in containers:
            shown = self.docker(
                "inspect", "--format",
                '{{.RestartCount}} {{.State.StartedAt}} '
                '{{index .Config.Labels "com.docker.compose.service"}}',
                container, code=UNHEALTHY, check=False,
            )  # fmt: skip
            count_and_start, _, service = shown.stdout.strip().rpartition(" ")
            found = RESTARTED.fullmatch(count_and_start)
            if shown.returncode != 0 or not found:
                continue  # conteneur remplacé entre-temps (bascule d'un déploiement)
            read = True
            started = datetime.fromisoformat(found[2]).replace(tzinfo=UTC).timestamp()
            if int(found[1]) and self.system.epoch() - started < RESTARTED_WINDOW:
                recent.append(service)
        if not read:
            return None
        names = ", ".join(sorted(recent)) or "aucun"
        measure = f"Services relancés par Docker depuis 15 minutes : {names}"
        if trial:
            return True, f"{measure} (seuil d'essai : toujours)."
        return bool(recent), f"{measure} (plantage ou mémoire épuisée ; runbook, « Incidents »)."

    def check_isolation(self, domain: str, trial: bool) -> tuple[bool, str] | None:
        """Préproduction jamais joignable par l'adresse du site (D-876) : ses ports ne s'ouvrent que
        sur l'interface locale, à revérifier après chaque mise à jour de Docker, faite seule la
        nuit. Sans préproduction sur ce serveur : rien à contrôler."""
        preprod = Path(os.environ.get("FILDEAU_PREPROD_ROOT", DEFAULT_PREPROD_ROOT))
        names = domain_names(domain)
        if not (preprod / PREPROD_MARKER).is_file() or not names:
            return None if trial else (False, "")
        try:
            settings = read_env(preprod / "config" / ".env")
        except (OSError, ValueError):
            return None
        published = [settings.get(key, "") for key in PREPROD_PUBLISH_KEYS]
        ports = [int(value.rpartition(":")[2]) for value in published if LOCAL_PUBLISH.match(value)]
        opened = [str(port) for port in ports if self.system.reaches(names[0], port)]
        measure = (
            f"Ports de la préproduction ouverts à l'extérieur : {', '.join(opened) or 'aucun'}"
        )
        if trial:
            return True, f"{measure} (seuil d'essai : toujours)."
        return bool(opened), f"{measure} (runbook, « Après une mise à jour de Docker »)."

    def alert_lines(self, domain: str, trials: Collection[str] = ()) -> list[str]:
        """Motifs constatés (phrases) ; les mesures impossibles sont journalisées une fois."""
        checks: dict[str, Callable[[bool], tuple[bool, str] | None]] = {
            "disque": self.check_disk,
            "certificat": functools.partial(self.check_certificate, domain),
            "erreurs": self.check_errors,
            "scan": self.check_scan,
            "notifications": self.check_notifications,
            "chantiers": self.check_worksites,
            "entretiens": self.check_recurring,
            "effacement": self.check_purge,
            "restauration": self.check_restore,
            "redemarrages": self.check_restarts,
            "isolement": functools.partial(self.check_isolation, domain),
        }
        lines: list[str] = []
        alerts: list[str] = []
        unread: set[str] = set()
        for name, check in checks.items():
            result = check(name in trials)
            if result is None:
                unread.add(name)
            elif result[0]:
                lines.append(result[1])
                alerts.append(name)
        if frozenset(unread) != self.memory.unread:
            if unread:
                self.log("mesure impossible pour la surveillance : " + ", ".join(sorted(unread)))
            else:
                self.log("mesures de la surveillance de nouveau lisibles")
            self.memory.unread = frozenset(unread)
        missing = sorted(set(trials) & unread)
        if missing:
            raise OpsError(
                UNHEALTHY, "essai impossible, mesure indisponible : " + ", ".join(missing)
            )
        self.memory.alerts = tuple(alerts)
        return lines

    def watch_once(self) -> str:
        """Signal de l'application seulement si /healthz répond vu de l'extérieur (FR-054).

        Avec un motif (disque, certificat, erreurs, contrôle quotidien), le signal est un échec
        (/fail) dont le corps donne les motifs : le service d'alerte envoie l'e-mail tout de
        suite, puis celui du retour à la normale au premier signal sans motif.
        """
        url = self.monitor_settings().get("MONITOR_APP_URL", "")
        if not url.startswith("https://"):
            return "off"
        domain = self.server_settings().get("FILDEAU_DOMAIN", "")
        names = domain_names(domain)
        if not names or not self.system.probe(f"https://{names[0]}/healthz"):
            # Pas de signal : le service externe alerte après 5 minutes sans signal.
            return "down"
        lines = self.alert_lines(domain)
        if lines:
            self.send_signal(url.rstrip("/") + "/fail", alert_body(lines))
            return "alert"
        self.send_signal(url)
        return "ok"

    def watch(self, once: bool) -> str:
        previous: tuple[str, tuple[str, ...]] | None = None
        while True:
            status = self.watch_once()
            current = (status, self.memory.alerts if status == "alert" else ())
            if current != previous:
                messages = {
                    "ok": "application joignable",
                    "alert": "alerte envoyée : " + ", ".join(current[1]),
                    "down": "application injoignable de l'extérieur (/healthz)",
                    "off": "surveillance non configurée : fildeau monitor-setup",
                }
                self.log(messages[status])
                previous = current
            if once:
                return status
            self.system.sleep(WATCH_INTERVAL)

    def watch_trial(self, trials: Sequence[str]) -> str:
        """Essai des motifs (D-122) : vraie mesure, seuil d'essai, signal marqué « ESSAI ».

        Ne change rien sur le serveur. La surveillance en service envoie le signal suivant
        dans la minute, ce qui termine l'alerte (e-mail de retour à la normale).
        """
        url = self.monitor_settings().get("MONITOR_APP_URL", "")
        if not url.startswith("https://"):
            raise OpsError(REFUSED, "surveillance non configurée : fildeau monitor-setup")
        domain = self.server_settings().get("FILDEAU_DOMAIN", "")
        chosen = [name for name in TRIALS if name in trials]
        lines = self.alert_lines(domain, chosen)
        if not self.send_signal(url.rstrip("/") + "/fail", alert_body(lines, trial=True)):
            raise OpsError(UNHEALTHY, "signal d'essai refusé ou perdu par le service d'alerte")
        self.log("essai de la surveillance envoyé et accepté : " + ", ".join(chosen))
        return f"essai {','.join(chosen)} accepted"

    def monitor_setup(self) -> str:
        """Mise en place par JP (FR-054) : deux adresses de signal saisies sans écho."""
        backup = self.system.ask_secret("Adresse de signal des sauvegardes (rien ne s'affiche) : ")
        app = self.system.ask_secret("Adresse de signal de l'application (rien ne s'affiche) : ")
        backup, app = backup.strip(), app.strip()
        if not MONITOR_URL.fullmatch(backup) or not MONITOR_URL.fullmatch(app):
            raise OpsError(
                REFUSED, "adresse non valide (https://…, sans espace) : rien n'est enregistré"
            )
        if backup == app:
            raise OpsError(REFUSED, "deux adresses différentes attendues : rien n'est enregistré")
        write_private(self.monitor_file, {"MONITOR_BACKUP_URL": backup, "MONITOR_APP_URL": app})
        # Premier signal de l'application tout de suite ; celui des sauvegardes cette nuit.
        return self.watch_once()

    # --- Relève des bons (spec 009) -------------------------------------------------------

    def intake_settings(self) -> dict[str, str] | None:
        """Boîte des bons, ou None tant que intake-setup n'a pas été fait (ou après intake-off)."""
        if not self.intake_file.exists():
            return None
        values = read_env(self.intake_file)
        settings = {name: values.get(name, "") for name in INTAKE_ENVIRONMENT}
        host, _, user, password = settings.values()
        if not host or not user or not password:
            raise OpsError(
                INTAKE_FAILED, "config/intake.env incomplet : relancer fildeau intake-setup"
            )
        return settings

    def run_intake(self, settings: dict[str, str], *args: str) -> tuple[int, str]:
        """intake_fetch dans un conteneur éphémère de la version en service.

        Retourne son code de sortie et son état (« ok emails=… », « check auth »…), lu dans sa
        seule ligne RESULT ; jamais d'autre texte du conteneur dans le journal."""
        digest = self.require_current()
        names = [part for name in settings for part in ("-e", name)]
        result = self.run(
            [
                *self.compose_base(), "run", "--rm", "--no-deps", "-T", *names,
                "app", "python", "manage.py", "intake_fetch", *args,
            ],
            what="relève des bons",
            code=INTAKE_FAILED,
            check=False,
            env=self.compose_env(digest, **settings),
        )  # fmt: skip
        outcome = ""
        for line in reversed(result.stdout.splitlines()):
            if match := INTAKE_LINE.match(line.strip()):
                outcome = match.group(1)
                break
        return result.returncode, outcome or f"code={result.returncode}"

    def intake_fetch(self) -> str:
        """Une relève (minuteur fildeau-intake.timer, toutes les 5 minutes)."""
        settings = self.intake_settings()
        if settings is None:
            return "off"
        if self.operation_running():
            # Sauvegarde ou déploiement en cours : la relève suivante reprendra les e-mails.
            self.log("relève des bons remise au passage suivant : une opération est en cours")
            return "skipped"
        code, outcome = self.run_intake(settings)
        if code not in (OK, INTAKE_BUSY):
            raise OpsError(INTAKE_FAILED, f"relève des bons en échec : {outcome}")
        return outcome

    def intake_setup(self, address: str, server: str, port: int) -> str:
        """Mise en place par JP (spec 009) : mot de passe saisi sans écho, gardé s'il marche."""
        address, server = address.strip(), server.strip().lower().removesuffix(".")
        if not MAILBOX_USER.fullmatch(address):
            raise OpsError(REFUSED, "adresse de la boîte non valide : rien n'est enregistré")
        if not IMAP_SERVER.fullmatch(server) or ".." in server:
            raise OpsError(
                REFUSED, "serveur IMAP non valide (un nom, sans https://) : rien n'est enregistré"
            )
        if not 1 <= port <= 65535:
            raise OpsError(REFUSED, "port non valide : rien n'est enregistré")
        password = self.system.ask_secret(
            "Mot de passe de la boîte des bons (rien ne s'affiche) : "
        ).strip()
        if not MAILBOX_PASSWORD.fullmatch(password):
            raise OpsError(REFUSED, "mot de passe vide ou non valide : rien n'est enregistré")
        settings = dict(
            zip(INTAKE_ENVIRONMENT, (server, str(port), address, password), strict=True)
        )
        self.check_environment()
        with self.step("check"):
            code, outcome = self.run_intake(settings, "--check")
        if code != OK:
            raise OpsError(
                INTAKE_FAILED, f"boîte refusée ou injoignable ({outcome}) : rien n'est enregistré"
            )
        write_private(self.intake_file, settings)
        # Première relève tout de suite ; ensuite le minuteur, toutes les 5 minutes.
        with self.step("fetch"):
            code, outcome = self.run_intake(settings)
        return f"first={outcome.replace(' ', ',')}"

    def intake_off(self) -> str:
        """Relève arrêtée : config/intake.env retiré, puis la page dit « pas activée »."""
        self.require_current()
        existed = self.intake_file.exists()
        if existed:
            self.intake_file.unlink()
        code, outcome = self.run_intake({}, "--disable")
        if code != OK:
            raise OpsError(
                INTAKE_FAILED,
                f"relève arrêtée, mais la page la dit encore active ({outcome}) : relancer "
                "fildeau intake-off",
            )
        return "removed" if existed else "already-off"

    # --- Notifications (spec 004) ---------------------------------------------------------

    def app_command(self, digest: str, *command: str, what: str, run: bool = True) -> Result:
        """Commande de manage.py dans un conteneur éphémère de la version en service (run) ou
        dans l'application en service (exec). Les clés des notifications n'y passent jamais :
        chaque conteneur les lit lui-même dans config/push.env (compose.yaml, R16)."""
        where = ["run", "--rm", "--no-deps", "-T"] if run else ["exec", "-T"]
        return self.run(
            [*self.compose_base(), *where, "app", "python", "manage.py", *command],
            what=what,
            code=NOTIFICATIONS_FAILED,
            check=False,
            env=self.compose_env(digest),
        )

    def push_setup(self) -> str:
        """Clés des notifications web (D-211), une fois, par la session principale.

        Créées par l'application en service (exec : sa sortie ne va pas au journal du
        conteneur, R10) et lues par un tube ; jamais affichées ni journalisées, même en cas
        d'échec. Rangées dans config/push.env (0600), puis un nouveau conteneur de
        l'application doit y lire une paire valide (R16) ; sinon rien n'est gardé. Servies à la
        mise en ligne suivante. Refusée si le fichier existe : changer de clés rend muets les
        appareils déjà activés (runbook, « Notifications »).
        """
        self.check_environment()
        digest = self.require_current()
        if self.push_file.exists():
            raise OpsError(
                REFUSED,
                "config/push.env existe déjà : de nouvelles clés rendraient muets les appareils "
                "activés (runbook, « Notifications ») ; rien n'est changé",
            )
        if self.operation_running():
            raise OpsError(REFUSED, "une opération est en cours : relancer push-setup ensuite")
        with self.step("keys"):
            created = self.app_command(digest, "push_keys", what="création des clés", run=False)
            values = push_keys_from(created.stdout) if created.returncode == OK else None
            if values is None:
                raise OpsError(
                    NOTIFICATIONS_FAILED,
                    f"clés non créées (code={created.returncode}) : rien n'est enregistré",
                )
            write_private(self.push_file, values)
        try:
            with self.step("check"):
                checked = self.app_command(digest, "push_keys", "--check", what="contrôle des clés")
                lines = [line.strip() for line in checked.stdout.splitlines()]
                if checked.returncode != OK or PUSH_CHECKED not in lines:
                    raise OpsError(
                        NOTIFICATIONS_FAILED,
                        "clés non lues par un nouveau conteneur de l'application (Docker "
                        f"Compose 2.24 ou plus récent ? code={checked.returncode}) : rien n'est "
                        "gardé",
                    )
        except BaseException:
            # Contrôle en échec ou interrompu : aucune clé gardée, push-setup se relance.
            self.push_file.unlink(missing_ok=True)
            raise
        self.log("clés des notifications créées : servies à la prochaine mise en ligne")
        return "created"

    def stamp_tick(self, *, worksites: bool = True) -> None:
        """Heure de la passe des urgences ; avec ``worksites``, aussi celle du contrôle des
        retards des chantiers (D-273)."""
        now = f"{self.system.epoch():.0f}"
        self.write_state_value(TICK_STATE, now)
        if worksites:
            self.write_state_value(WORKSITES_STATE, now)

    def notifications_tick(self) -> str:
        """Une passe de la minute (minuteur fildeau-notifications.timer, D-212).

        Aussi pendant une sauvegarde, une mise en ligne ou un retour arrière, qui supportent des
        écritures en cours (R13) : l'alerte au bureau n'attend pas. Remise seulement pendant la
        page de maintenance, dont la comparaison des empreintes ne supporte aucune écriture.
        Une version en service sans la commande (retour arrière avant le lot F2) : « absent ».
        L'heure de la passe est notée, sauf échec, pour le motif « notifications » de watch ;
        celle du contrôle des retards des chantiers (lot F5, D-273) à chaque code 0, pour le
        motif « chantiers ». Code 3 avec la ligne des urgences : seules les urgences ont réussi.
        """
        if self.switch_on(SWITCH_MAINTENANCE):
            self.stamp_tick()
            return "skipped"
        digest = self.require_current()
        result = self.app_command(digest, "notifications_tick", what="passe des notifications")
        if result.returncode != OK and TICK_UNKNOWN in result.stderr:
            self.stamp_tick()
            return "absent"
        outcome = ""
        for line in reversed(result.stdout.splitlines()):
            if match := TICK_LINE.fullmatch(line.strip()):
                outcome = match.group(1)
                break
        if result.returncode == LATE_CHECK_FAILED and outcome:
            # Urgences livrées ; l'heure du dernier contrôle réussi reste (créée si elle manque,
            # pour que le motif « chantiers » parte aussi d'une panne dès le premier contrôle).
            self.stamp_tick(worksites=not (self.state_dir / WORKSITES_STATE).exists())
            self.log(f"contrôle des retards en échec : code={result.returncode}")
            return f"ok {outcome} late=failed"
        if result.returncode != OK or not outcome:
            # Ni la sortie ni les erreurs du conteneur au journal : le code seulement.
            raise OpsError(
                NOTIFICATIONS_FAILED, f"passe des notifications en échec : code={result.returncode}"
            )
        self.stamp_tick()
        return f"ok {outcome}"

    # --- Effacement de la nuit (revue de sécurité du lot F12) ----------------------------------

    def purge(self) -> str:
        """Effacement de la nuit (``purge_expired``), avant la sauvegarde (fildeau-backup.service,
        qui ne l'attend pas en cas d'échec). Remis pendant la page de maintenance, dont la
        comparaison des empreintes ne supporte aucune écriture (rien de noté : la nuit suivante
        rattrape, l'alerte attend 48 heures). Code 0 : heure notée pour le motif « effacement ».
        Sinon (un crochet en échec, code 3 de la commande) : code 15, l'heure n'est notée que si
        elle manque encore (premier passage). Au journal : les lignes de la commande (des
        nombres) et les applications en échec, jamais le reste des erreurs du conteneur."""
        if self.switch_on(SWITCH_MAINTENANCE):
            return "skipped"
        digest = self.require_current()
        result = self.app_command(digest, "purge_expired", what="effacement de la nuit")
        for line in result.stdout.splitlines()[:PURGE_LINES]:
            if line.strip():
                self.log(f"effacement de la nuit : {line.strip()[:200]}")
        now = f"{self.system.epoch():.0f}"
        if result.returncode != OK:
            if not (self.state_dir / PURGE_STATE).exists():
                self.write_state_value(PURGE_STATE, now)
            failed = PURGE_HOOKS.findall(result.stderr)
            where = f" applications={failed[-1]}" if failed else ""
            raise OpsError(
                PURGE_FAILED, f"effacement de la nuit en échec : code={result.returncode}{where}"
            )
        self.write_state_value(PURGE_STATE, now)
        return "ok"

    # --- Entretiens périodiques (lot F14) -------------------------------------------------

    def stamp_recurring(self, errors: int) -> None:
        self.write_state_value(RECURRING_STATE, f"{self.system.epoch():.0f} {errors}")

    def recurring_requests(self) -> str:
        """Passage quotidien des entretiens (minuteur fildeau-recurring.timer, 7 h, D-255).

        Comme la passe de la minute : remis pendant la page de maintenance, dont la comparaison
        des empreintes ne supporte aucune écriture (le passage du lendemain crée les demandes
        en attente) ; « absent » si la version en service n'a pas la commande (retour arrière
        avant le lot F14). Les deux notent l'heure, sans erreur. La ligne RESULT est lue même
        avec le code 1 (un entretien en erreur, les autres traités) : heure et nombre
        d'entretiens en erreur sont notés pour le motif « entretiens », puis code 13. Sans
        ligne RESULT (plantage) : rien de noté, code 13 ; le motif alerte au bout de 26 heures.
        """
        if self.switch_on(SWITCH_MAINTENANCE):
            self.stamp_recurring(0)
            return "skipped"
        digest = self.require_current()
        result = self.app_command(
            digest, "create_maintenance_requests", what="passage des entretiens"
        )
        if result.returncode != OK and RECURRING_UNKNOWN in result.stderr:
            self.stamp_recurring(0)
            return "absent"
        outcome, errors = "", 0
        for line in reversed(result.stdout.splitlines()):
            if match := RECURRING_LINE.fullmatch(line.strip()):
                outcome, errors = match.group(1), int(match.group(2))
                break
        if not outcome or result.returncode not in (OK, 1):
            # Ni la sortie ni les erreurs du conteneur au journal : le code seulement.
            raise OpsError(
                RECURRING_FAILED, f"passage des entretiens en échec : code={result.returncode}"
            )
        self.stamp_recurring(errors)
        if errors or result.returncode != OK:
            raise OpsError(RECURRING_FAILED, f"passage des entretiens avec erreurs : {outcome}")
        return f"ok {outcome}"

    # --- Relecture de bexio (lot F13) ------------------------------------------------------

    def bexio_sync(self) -> str:
        """Relecture de nuit des factures dans bexio (minuteur fildeau-bexio.timer, 05:30, R9).

        Remise pendant la page de maintenance (aucune écriture pendant la comparaison des
        empreintes ; la nuit suivante relit) ; « absent » si la version en service n'a pas la
        commande (retour arrière avant le lot F13). Seule la ligne RESULT est relayée : « off »
        sans secrets ni compte relié, « renew », « paused » ou les nombres de la passe. Sans
        ligne RESULT ou avec un autre code que 0 : le code seulement au journal, code 16.
        """
        if self.switch_on(SWITCH_MAINTENANCE):
            return "skipped"
        digest = self.require_current()
        result = self.app_command(digest, "bexio_sync", what="relecture de bexio")
        if result.returncode != OK and BEXIO_UNKNOWN in result.stderr:
            return "absent"
        outcome = ""
        for line in reversed(result.stdout.splitlines()):
            if match := BEXIO_LINE.fullmatch(line.strip()):
                outcome = match.group(1)
                break
        if not outcome or result.returncode != OK:
            # Ni la sortie ni les erreurs du conteneur au journal : le code seulement.
            raise OpsError(BEXIO_FAILED, f"relecture de bexio en échec : code={result.returncode}")
        return f"ok {outcome}"

    # --- Déploiement ---------------------------------------------------------------------

    def start_services(self, digest: str, code: int) -> None:
        """Base et Caddy démarrés s'ils sont arrêtés, jamais recréés par une opération (D-071).

        Un changement de leur configuration s'applique à part, hors des heures de travail.
        """
        self.compose(
            "up", "--detach", "--wait", "--wait-timeout", WAIT_TIMEOUT, "--no-recreate",
            "db", "caddy", digest=digest, code=code,
        )  # fmt: skip

    def prepare_services(self, current: str | None, running: str, *, maintenance: bool) -> bool:
        """Base et Caddy en marche, aiguillage lu par Caddy ; renvoie True si en maintenance."""
        self.start_services(running, UNHEALTHY)
        self.check_proxy()
        in_maintenance = self.switch_on(SWITCH_MAINTENANCE)
        if in_maintenance and not maintenance:
            raise OpsError(
                REFUSED, "page de maintenance active (state/switch/maintenance) : suivre le runbook"
            )
        if current is not None and not in_maintenance and self.switch_on(SWITCH_NEXT):
            self.log("bascule précédente inachevée : version en service remise d'abord")
            self.restore_service(current, current)
        return in_maintenance

    def restore_service(self, current: str | None, fallback: str) -> None:
        """La version en service sert seule (app, sans aiguillage), comme avant l'opération.

        Sans version en service (premier déploiement) : page de maintenance.
        """
        if current is None:
            self.log("aucune version précédente : le service reste en maintenance")
            self.set_switch(SWITCH_MAINTENANCE, True)
            self.compose("stop", "app", NEXT_SERVICE, digest=fallback, code=UNHEALTHY)
            return
        version = self.pull(current)
        if not self.serves(current, version):
            self.compose(
                "up", "--detach", "--no-deps", "--force-recreate", "app",
                digest=current, code=UNHEALTHY,
            )  # fmt: skip
            self.wait_healthy(current, version)
        self.set_switch(SWITCH_NEXT, False)
        self.system.sleep(DRAIN_DELAY)
        self.compose("stop", NEXT_SERVICE, digest=current, code=UNHEALTHY)
        self.log(f"version en service remise : {current}")

    def recover(self, current: str | None, fallback: str) -> bool:
        """Après un échec : remise en service, sans masquer l'erreur d'origine."""
        try:
            self.restore_service(current, fallback)
        except (OpsError, OSError) as error:
            self.log(f"ÉCHEC de la remise en service : {error} ; suivre le runbook")
            return False
        return True

    def rollout(self, digest: str, version: str) -> None:
        """Remplacement progressif, comme un rollout restart (D-071, ADR-0004).

        La copie app-next démarre avec la version visée ; saine, elle reçoit les requêtes
        (state/switch/next) et app s'arrête après ses requêtes en cours. app redémarre avec la
        même version ; saine, elle reprend les requêtes et app-next s'arrête à son tour. Une
        requête qui arrive pendant un passage est retenue et renvoyée par Caddy.
        """
        self.compose(
            "up", "--detach", "--no-deps", "--force-recreate", NEXT_SERVICE,
            digest=digest, code=UNHEALTHY,
        )  # fmt: skip
        self.wait_healthy(digest, version, NEXT_SERVICE)
        self.set_switch(SWITCH_NEXT, True)
        self.system.sleep(DRAIN_DELAY)
        self.compose("stop", "app", digest=digest, code=UNHEALTHY)
        self.compose(
            "up", "--detach", "--no-deps", "--force-recreate", "app", digest=digest, code=UNHEALTHY
        )
        self.wait_healthy(digest, version)
        self.set_switch(SWITCH_NEXT, False)
        self.system.sleep(DRAIN_DELAY)
        self.compose("stop", NEXT_SERVICE, digest=digest, code=UNHEALTHY)

    def owner_credentials(self) -> tuple[list[str], dict[str, str]]:
        """Options et environnement d'un conteneur éphémère connecté en propriétaire des
        tables : migrations (D-246) et empreintes (D-320). En runtime et protected,
        l'application tourne sous le rôle d'exécution ; les identifiants du propriétaire
        passent par leur nom (-e NOM), jamais en argument. En single : rien à ajouter,
        l'application est déjà le propriétaire."""
        if self.db_mode() == "single":
            return [], {}
        return ["-e", "FILDEAU_DB_USER", "-e", "FILDEAU_DB_PASSWORD"], {
            "FILDEAU_DB_USER": OWNER_ROLE,
            "FILDEAU_DB_PASSWORD": self.server_settings()["FILDEAU_APP_DB_PASSWORD"],
        }

    def migrate(self, digest: str) -> None:
        """migrate dans un conteneur éphémère de la version visée, en propriétaire des tables
        (owner_credentials). En single : appel d'aujourd'hui."""
        owner, extra = self.owner_credentials()
        self.compose(
            "run", "--rm", "--no-deps", "-T", *owner, "-e", MIGRATE_OPTIONS, "app",
            "python", "manage.py", "migrate", "--noinput",
            digest=digest, code=MIGRATION_FAILED, extra_env=extra,
        )  # fmt: skip

    def check_fictitious(self, digest: str) -> int:
        """Remise à neuf de la préproduction (R8) : manage.py fictitious_check après les données
        fictives, dans un conteneur éphémère ; la base neuve n'a que leurs comptes. Autre compte,
        sortie inattendue ou contrôle impossible : refus (code 2). Seuls des nombres sont
        journalisés, jamais un nom ni la sortie brute. Un déploiement et les parcours acceptent
        tous les comptes : les testeurs en ajoutent (D-869)."""
        result = self.compose(
            "run", "--rm", "--no-deps", "-T", "app",
            "python", "manage.py", "fictitious_check",
            digest=digest, code=REFUSED, check=False,
        )  # fmt: skip
        lines = result.stdout.strip().splitlines()
        counts = FICTITIOUS_COUNTS.fullmatch(lines[-1].strip()) if lines else None
        if counts is None or (result.returncode == 0) != (counts.group(2) == "0"):
            raise OpsError(
                REFUSED, f"comptes fictifs : contrôle impossible (code {result.returncode})"
            )
        total, others = counts.groups()
        if result.returncode != 0:
            raise OpsError(
                REFUSED,
                f"{others} compte(s) non fictif(s) sur {total} : la préproduction n'accepte que "
                "des comptes en .demo juste après sa remise à neuf (runbook)",
            )
        self.log(f"comptes fictifs seulement ({total})")
        return int(total)

    # --- Préproduction : parcours essentiels et remise à neuf (spec 013) -------------------

    def demo_secrets(self) -> dict[str, str]:
        """Secrets des comptes fictifs (config/demo.env), lus avant toute action ; passés par
        leur nom aux conteneurs jetables de check et de reset, jamais en argument ni journalisés."""
        values = read_env(self.demo_file) if self.demo_file.exists() else {}
        missing = [key for key in DEMO_KEYS if not values.get(key)]
        if missing:
            raise OpsError(
                REFUSED,
                f"config/demo.env incomplet ({', '.join(missing)}) : "
                "bootstrap.sh preprod (runbook)",
            )
        return {key: values[key] for key in DEMO_KEYS}

    def check(self) -> int:
        """Parcours essentiels de chaque rôle (D-244, revue R6), version en service inchangée.

        manage.py essential_journeys dans un conteneur jetable de la version en service, sur le
        réseau de la préproduction, par HTTP réel à travers son Caddy. Renvoie le nombre d'étapes.
        """
        secrets = self.demo_secrets()
        self.check_environment()
        with self.locked():
            digest = self.require_current()
            with self.step("check"):
                result = self.compose(
                    "run", "--rm", "--no-deps", "-T",
                    *(option for key in DEMO_KEYS for option in ("-e", key)), "app",
                    "python", "manage.py", "essential_journeys",
                    "--base-url", JOURNEYS_BASE_URL, "--host", JOURNEYS_HOST,
                    digest=digest, code=CHECK_FAILED, check=False, extra_env=secrets,
                )  # fmt: skip
                return self.journeys_outcome(result)

    def journeys_outcome(self, result: Result) -> int:
        """Lecture stricte (revue R6) : des lignes « ok <rôle>:<étape> », puis, au premier
        échec, une dernière « failed <rôle>:<étape> status=<code> » avec le code 14. Toute autre
        sortie, ou un code qui ne lui correspond pas : step=inconnue. Rien de la sortie n'est
        réimprimé ni journalisé (contenu de page possible)."""
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        passed = sum(1 for line in lines if JOURNEY_OK.fullmatch(line))
        if result.returncode == OK and lines and passed == len(lines):
            self.log(f"parcours essentiels : {passed} étape(s) réussie(s)")
            return passed
        failed = JOURNEY_FAILED.fullmatch(lines[-1]) if lines else None
        if result.returncode == CHECK_FAILED and failed and passed == len(lines) - 1:
            where, status = failed.groups()
            self.step_name = f"{where} status={status}"  # RESULT check failed step=… status=…
            raise OpsError(CHECK_FAILED, f"parcours essentiels : échec à {where} ({status})")
        self.step_name = "inconnue"
        raise OpsError(
            CHECK_FAILED, f"parcours essentiels : sortie inattendue (code {result.returncode})"
        )

    def reset(self) -> int:
        """Préproduction remise à neuf (D-247, contrat §reset), à la main seulement.

        Base recréée, migrée en propriétaire, rôles posés, données fictives (DEMO_SEEDS),
        application redémarrée et saine. Échec en cours de route : préproduction arrêtée, rien
        de perdu (données fictives) ; reset relancé repart du début. Renvoie le nombre de
        comptes, tous fictifs.
        """
        if not self.preprod or self.project != PREPROD_PROJECT:  # double garde (liste fermée)
            raise OpsError(REFUSED, "reset : préproduction seulement")
        secrets = self.demo_secrets()
        self.check_environment()
        with self.locked():
            digest = self.require_current()
            with self.step("pull"):
                version = self.pull(digest)
            with self.step("services"):
                self.start_services(digest, UNHEALTHY)
            with self.workspace("remise-a-neuf") as work:
                with self.step("stop"):
                    self.compose("stop", "app", NEXT_SERVICE, digest=digest, code=UNHEALTHY)
                    self.set_switch(SWITCH_NEXT, False)
                with self.step("database"):
                    script = work / "reset.sql"
                    write_private_text(script, RESET_SQL)
                    self.compose(
                        "exec", "-T", "db",
                        "psql", *PSQL_OPTIONS, "--username", "postgres", "--dbname", "postgres",
                        digest=digest, code=MIGRATION_FAILED, stdin_path=script,
                    )  # fmt: skip
                with self.step("migrate"):
                    self.migrate(digest)
                if self.db_mode() != "single":
                    with self.step("roles"):
                        self.ensure_db_roles(digest, work)
            with self.step("seed"):
                for command in DEMO_SEEDS:
                    self.compose(
                        "run", "--rm", "--no-deps", "-T",
                        *(option for key in DEMO_KEYS for option in ("-e", key)), "app",
                        "python", "manage.py", command,
                        digest=digest, code=MIGRATION_FAILED, extra_env=secrets,
                    )  # fmt: skip
                accounts = self.check_fictitious(digest)
            with self.step("start"):
                self.set_switch(SWITCH_MAINTENANCE, False)
                self.compose(
                    "up", "--detach", "--no-deps", "--force-recreate", "app",
                    digest=digest, code=UNHEALTHY,
                )  # fmt: skip
                self.wait_healthy(digest, version)
        return accounts

    def ensure_db_roles(
        self, digest: str, work: Path, mode: str | None = None, password: str | None = None
    ) -> None:
        """Étape roles (D-246) : le SQL du mode (roles_sql), rejoué sans effet, envoyé à psql
        en postgres dans le conteneur db de l'instance, par un fichier privé de l'espace de
        travail ; empreinte SCRAM du mot de passe passée par son nom (-e NOM), jamais en
        argument. Mode et mot de passe de config/.env, ou ceux d'un passage de db-mode.
        Échec : code 7, la version en service reste ; message fixe, sans la sortie de psql
        (une erreur pourrait recopier une partie de l'empreinte)."""
        settings = self.server_settings()
        if mode is None:
            mode = settings.get("FILDEAU_DB_MODE", "single")
        if password is None:
            password = settings["FILDEAU_DB_RUNTIME_PASSWORD"]
        script = work / "roles.sql"
        write_private_text(script, roles_sql(mode))
        verifier = scram_verifier(password)
        result = self.compose(
            "exec", "-T", "-e", RUNTIME_VERIFIER, "db",
            "psql", *PSQL_OPTIONS, "--username", "postgres", "--dbname", DATABASE,
            digest=digest, code=MIGRATION_FAILED, check=False, stdin_path=script,
            extra_env={RUNTIME_VERIFIER: verifier},
        )  # fmt: skip
        if result.returncode != 0:
            raise OpsError(
                MIGRATION_FAILED,
                f"rôles de la base (mode {mode}) : échec de psql ({result.returncode}), "
                "sortie non recopiée",
            )

    def db_state(self, digest: str, work: Path) -> DbState:
        """Contrôles de db-mode lus dans la base (db_state_sql), en postgres dans le conteneur
        db ; sortie inattendue : échec sans la recopier."""
        script = work / "db-state.sql"
        write_private_text(script, db_state_sql())
        result = self.compose(
            "exec", "-T", "db", "psql", *PSQL_OPTIONS, "--tuples-only", "--no-align",
            "--username", "postgres", "--dbname", DATABASE,
            digest=digest, code=CHECK_FAILED, check=False, stdin_path=script,
        )  # fmt: skip
        found = parse_db_state(result.stdout) if result.returncode == 0 else None
        if found is None:
            raise OpsError(
                CHECK_FAILED, f"contrôles de la base impossibles (code {result.returncode})"
            )
        return found

    def check_db_state(self, digest: str, previous: str, target: str, work: Path) -> None:
        """Étape controls de db-mode, reprise jusqu'à DB_STATE_TIMEOUT (connexions d'une copie
        arrêtée encore ouvertes un instant) ; échec : code 14, écarts nommés."""
        deadline = self.system.now() + DB_STATE_TIMEOUT
        while problems := db_mode_problems(previous, target, self.db_state(digest, work)):
            if self.system.now() >= deadline:
                raise OpsError(CHECK_FAILED, f"mode {target} non conforme : {' ; '.join(problems)}")
            self.system.sleep(3)
        self.log(f"contrôles du mode {target} conformes")

    def undo_db_mode(
        self, digest: str, previous: str, old_text: str, work: Path, rollout: bool
    ) -> None:
        """Retour au mode précédent après un échec de db-mode : l'ancien config/.env remis
        (remplacement atomique), puis l'application remise avec ses anciens identifiants
        (remplacement progressif) si elle en avait changé, sinon le SQL du mode précédent
        rejoué (entre runtime et protected). Le rôle d'exécution posé par single → runtime
        reste, sans connexion, comme après runtime → single. Un échec ici est signalé sans
        masquer l'erreur d'origine."""
        try:
            replace_private_text(self.env_file, old_text)
            if rollout:
                self.rollout(digest, self.pull(digest))
            else:
                self.ensure_db_roles(digest, work, mode=previous)
        except (OpsError, OSError) as error:
            self.log(f"ÉCHEC de la remise du mode {previous} : {error} ; suivre le runbook")
            return
        self.log(f"mode {previous} remis")

    def db_mode_change(self, target: str) -> str:
        """fildeau db-mode <mode> : la base passe au mode voisin, un temps à la fois (D-246).

            single  ⇄  runtime  ⇄  protected

            single → runtime     roles (rôle d'exécution, nouveau mot de passe), settings,
                                 switch (remplacement progressif) ; controls : l'application
                                 se connecte en fildeau_runtime, plus du tout en fildeau_app
            runtime → protected  roles (droits du journal retirés, déclencheurs), settings ;
                                 controls : modification du journal refusée, deux déclencheurs
            protected → runtime  roles (déclencheurs retirés, droits rendus), settings ;
                                 controls inversés
            runtime → single     settings (le rôle reste, sans connexion), switch ; controls
                                 inversés

        Verrous, version en service et réglages visés cohérents d'abord, puis sauvegarde
        vérifiée. Le SQL d'un temps tient en une transaction ; un échec après la réécriture de
        config/.env (settings) remet le mode précédent (undo_db_mode). Renvoie l'instantané.
        """
        self.check_environment()
        with self.locked():
            digest = self.require_current()
            settings = self.server_settings()
            previous = settings.get("FILDEAU_DB_MODE", "single")
            if previous == target:
                raise OpsError(REFUSED, f"base déjà en mode {target} : rien à faire")
            if (previous, target) not in DB_PASSAGES:
                raise OpsError(
                    REFUSED,
                    f"passage {previous} → {target} refusé : un temps à la fois "
                    "(single ↔ runtime ↔ protected)",
                )
            password = (
                secrets.token_urlsafe(48)
                if previous == "single"
                else settings["FILDEAU_DB_RUNTIME_PASSWORD"]
            )
            old_text = self.env_file.read_text(encoding="utf-8")
            new_text = env_with_mode(old_text, target, password)
            check_db_mode(parse_env(new_text))
            rollout = "single" in (previous, target)
            with self.workspace("mode-base") as work:
                with self.step("backup"), contextlib.ExitStack() as stack:
                    snapshot, _, _ = self.backup(
                        digest, None, stack=stack, work=work, light=self.light_wanted()
                    )
                if target != "single":
                    with self.step("roles"):
                        self.ensure_db_roles(digest, work, mode=target, password=password)
                try:
                    with self.step("settings"):
                        try:
                            replace_private_text(self.env_file, new_text)
                        except OSError as error:
                            raise OpsError(
                                MIGRATION_FAILED, f"config/.env non réécrit : {error.strerror}"
                            ) from error
                    if rollout:
                        with self.step("switch"):
                            self.rollout(digest, self.pull(digest))
                    with self.step("controls"):
                        self.check_db_state(digest, previous, target, work)
                except (OpsError, OSError):
                    self.undo_db_mode(digest, previous, old_text, work, rollout)
                    raise
            self.log(f"base en mode {target}")
            return snapshot

    def pending_migrations(
        self, digest: str, database: TemporaryDatabase, work: Path
    ) -> tuple[list[str], list[str]] | None:
        """Migrations en attente pour l'image visée, et leurs incompatibilités, sur la copie.

        None : image antérieure à D-071, sans la commande pending_migrations.
        """
        result = self.run_app(
            digest, database, work, ["python", "manage.py", "pending_migrations"],
            REHEARSAL_FAILED, check=False,
        )  # fmt: skip
        if result.returncode != 0:
            if "Unknown command" in result.stderr:
                return None
            detail = " / ".join(result.stderr.strip().splitlines()[-3:])
            raise OpsError(
                REHEARSAL_FAILED, f"pending_migrations : échec ({result.returncode}) {detail}"
            )
        try:
            report = json.loads(result.stdout)
            pending, incompatible = report["pending"], report["incompatible"]
        except (ValueError, KeyError, TypeError):
            raise OpsError(REHEARSAL_FAILED, "liste des migrations illisible") from None
        for value in (pending, incompatible):
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise OpsError(REHEARSAL_FAILED, "liste des migrations illisible")
        return pending, incompatible

    def rehearse(
        self, digest: str, database: TemporaryDatabase, work: Path, *, maintenance: bool
    ) -> bool:
        """Répétition sur la copie de la base (D-071) : compatibilité, migrate, empreintes.

        Renvoie True si une migration est incompatible avec la version en service, ou si
        l'image visée ne sait pas le dire : seulement admis avec --maintenance.
        """
        report = self.pending_migrations(digest, database, work)
        if report is None:
            problems = [
                "image antérieure à D-071 (sans pending_migrations) : compatibilité inconnue"
            ]
        else:
            pending, problems = report
            self.log(f"migrations en attente : {len(pending)}")
        if problems and not maintenance:
            raise OpsError(
                INCOMPATIBLE,
                "migration incompatible avec la version en service : "
                + "; ".join(problems)
                + " ; déployer avec --maintenance, hors des heures de travail",
            )
        for problem in problems:
            self.log(f"incompatible avec la version en service (--maintenance) : {problem}")
        before = self.temporary_fingerprint(digest, database, work, REHEARSAL_FAILED)
        self.run_app(
            digest, database, work, ["python", "manage.py", "migrate", "--noinput"],
            REHEARSAL_FAILED,
        )  # fmt: skip
        lost = compare_manifests(
            before, self.temporary_fingerprint(digest, database, work, REHEARSAL_FAILED)
        )
        if lost:
            raise OpsError(
                MIGRATION_FAILED,
                "empreintes différentes après la migration (répétition) : " + "; ".join(lost),
            )
        return bool(problems)

    def deploy(self, digest: str, maintenance: bool = False) -> str:
        """Déploiement sans interruption, ou avec --maintenance pour une migration incompatible."""
        if not DIGEST.fullmatch(digest):
            raise OpsError(
                REFUSED, "digest non valide : sha256: suivi de 64 caractères hexadécimaux"
            )
        self.check_environment()
        self.check_space()
        with self.locked():
            current = self.read_state("current")
            if digest != current and digest == self.read_state("rollback-blocked"):
                # Même garde que le retour arrière : cette version ne lit plus la base migrée.
                raise OpsError(
                    REFUSED,
                    "version remplacée par une migration incompatible (--maintenance) : elle ne "
                    "lit plus la base ; déployer un correctif (runbook)",
                )
            # Page de maintenance déjà affichée (échec d'une migration) : le service est déjà
            # coupé, le correctif part sans attendre le soir. Préproduction : à toute heure
            # (données fictives, personne n'y travaille).
            if (
                maintenance
                and current is not None
                and not self.preprod
                and not self.switch_on(SWITCH_MAINTENANCE)
            ):
                self.check_off_hours()
            # Premier déploiement : rien ne tourne, aucune version à garder en service.
            maintenance = maintenance or current is None
            running = current or digest
            light = self.light_wanted()
            with self.step("pull"):
                version = self.pull(digest)
            with self.step("services"):
                in_maintenance = self.prepare_services(current, running, maintenance=maintenance)
            with self.workspace("deploiement") as work, contextlib.ExitStack() as stack:
                with self.step("backup"):
                    snapshot, _, database = self.backup(
                        running, None, stack=stack, work=work, light=light
                    )
                with self.step("rehearsal"):
                    incompatible = self.rehearse(digest, database, work, maintenance=maintenance)
                stack.close()
                previous = current if current != digest else self.read_state("previous")
                # La version remplacée ne lit plus la base migrée : pas de retour vers elle.
                blocked = current if incompatible and current != digest else None
                commit_state = self.stage_state(digest, previous, blocked)
                if maintenance:
                    snapshot = self.deploy_in_maintenance(
                        digest, version, current, running, work, in_maintenance, light
                    )
                else:
                    with self.step("migrate"):
                        self.migrate(digest)
                    if self.db_mode() != "single":
                        with self.step("roles"):
                            self.ensure_db_roles(digest, work)
                    with self.step("switch"):
                        try:
                            self.rollout(digest, version)
                        except (OpsError, OSError):
                            self.recover(current, digest)
                            raise
                # Dès la bascule faite : un nettoyage en échec ensuite ne fausse pas l'état.
                commit_state()
            if not self.preprod:
                self.remove_old_images()
            return snapshot

    def deploy_in_maintenance(
        self,
        digest: str,
        version: str,
        current: str | None,
        running: str,
        work: Path,
        in_maintenance: bool,
        light: bool = False,
    ) -> str:
        """Migration incompatible (--maintenance) : page de maintenance, hors des heures de travail.

        Sauvegarde finale application arrêtée (rien n'est perdu si la migration échoue), puis
        empreintes de la vraie base comparées à cette sauvegarde, comme avant D-071 (fichiers :
        empreinte de même nature que celle de la sauvegarde, D19).
        """
        migrating = False
        try:
            with self.step("maintenance"):
                self.set_switch(SWITCH_MAINTENANCE, True)
                self.compose("stop", "app", NEXT_SERVICE, digest=running, code=UNHEALTHY)
            with self.step("final-backup"), contextlib.ExitStack() as stack:
                snapshot, manifest, _ = self.backup(
                    running, None, stack=stack, work=work, light=light
                )
            with self.step("migrate"):
                migrating = True
                self.migrate(digest)
                after = same_kind_files(
                    manifest, self.fingerprint(digest, MIGRATION_FAILED), self.media_dir
                )
                lost = compare_manifests(manifest, after)
                if lost:
                    raise OpsError(
                        MIGRATION_FAILED,
                        "empreintes différentes après la migration : " + "; ".join(lost),
                    )
            if self.db_mode() != "single":
                with self.step("roles"):
                    self.ensure_db_roles(digest, work)
            with self.step("start"):
                self.compose(
                    "up", "--detach", "--no-deps", "--force-recreate", "app",
                    digest=digest, code=UNHEALTHY,
                )  # fmt: skip
                self.wait_healthy(digest, version)
        except (OpsError, OSError):
            if migrating or in_maintenance or current is None:
                self.log("page de maintenance gardée (base peut-être migrée) : suivre le runbook")
            elif self.recover(current, digest):
                self.set_switch(SWITCH_MAINTENANCE, False)
            raise
        self.set_switch(SWITCH_NEXT, False)
        self.set_switch(SWITCH_MAINTENANCE, False)
        return snapshot

    def rollback(self) -> tuple[str, str]:
        """Retour à la version précédente par le même remplacement progressif, sans migration."""
        self.check_environment()
        with self.locked():
            current = self.read_state("current")
            previous = self.read_state("previous")
            if current is None or previous is None:
                raise OpsError(REFUSED, "aucune version précédente")
            if self.read_state("rollback-blocked") == previous:
                raise OpsError(
                    REFUSED,
                    "retour arrière impossible : base migrée avec --maintenance, que la version "
                    "précédente ne lit plus ; déployer un correctif (runbook)",
                )
            light = self.light_wanted()
            with self.step("pull"):
                version = self.pull(previous)
            with self.step("services"):
                self.prepare_services(current, current, maintenance=False)
            with (
                self.step("backup"),
                self.workspace("retour") as work,
                contextlib.ExitStack() as stack,
            ):
                snapshot, _, _ = self.backup(current, None, stack=stack, work=work, light=light)
            commit_state = self.stage_state(previous, current)
            with self.step("switch"):
                try:
                    self.rollout(previous, version)
                except (OpsError, OSError):
                    self.recover(current, current)
                    raise
            commit_state()
            return previous, snapshot

    # --- Test de restauration ------------------------------------------------------------

    def latest_snapshot(self, restic: Callable[..., Result], code: int) -> str:
        try:
            snapshots = self.list_snapshots(restic, code)
            latest = max(snapshots, key=lambda item: datetime.fromisoformat(item["time"]))
            return str(latest["id"])
        except (ValueError, KeyError, TypeError):
            raise OpsError(BACKUP_FAILED, "aucun instantané à restaurer") from None

    def restore_source(self, source: str | None) -> tuple[str, Callable[..., Result], int]:
        """Dépôt à restaurer : la copie hors du serveur si elle est configurée, sinon le local."""
        if source == "local":
            return source, self.restic, BACKUP_FAILED
        settings = self.offsite_settings()
        if settings is None:
            if source == "offsite":
                raise OpsError(
                    REFUSED, "copie hors du serveur non configurée : fildeau offsite-setup"
                )
            return "local", self.restic, BACKUP_FAILED
        return "offsite", functools.partial(self.offsite_restic, settings), OFFSITE_FAILED

    def restore_test(self, source: str | None) -> tuple[str, str, int, int]:
        """Restauration complète à part (SC-006) : fichiers, base, application, empreintes."""
        with self.locked():
            digest = self.require_current()
            source, restic, code = self.restore_source(source)
            snapshot = self.latest_snapshot(restic, code)
            version = self.pull(digest)
            with self.workspace("restauration") as work, contextlib.ExitStack() as running:
                with self.step("restore"):
                    target = work / "fichiers"
                    restic("restore", snapshot, "--target", str(target), code=code)
                    staging = target / self.staging.relative_to(self.staging.anchor)
                    media = target / self.media_dir.relative_to(self.media_dir.anchor)
                    try:
                        text = (staging / "manifest.json").read_text(encoding="utf-8")
                    except FileNotFoundError:
                        raise OpsError(
                            BACKUP_FAILED, "manifeste absent de la restauration"
                        ) from None
                    manifest = parse_manifest(text, BACKUP_FAILED)
                with self.step("database"):
                    database = running.enter_context(
                        self.temporary_database(
                            staging / "fildeau.dump", digest, work, BACKUP_FAILED
                        )
                    )
                with self.step("app"):
                    app = running.enter_context(
                        self.serve_app(digest, database, work, media, BACKUP_FAILED)
                    )
                    self.wait_temporary_app(app, version, BACKUP_FAILED)
                with self.step("check"):
                    output = self.run_app(
                        digest, database, work,
                        ["python", "manage.py", "data_fingerprint"],
                        BACKUP_FAILED, media=media,
                    ).stdout  # fmt: skip
                    restored = same_kind_files(
                        manifest, parse_manifest(output, BACKUP_FAILED), media
                    )
                    problems = compare_manifests(manifest, restored)
                    if problems:
                        raise OpsError(
                            BACKUP_FAILED,
                            "restauration différente du manifeste : " + "; ".join(problems),
                        )
        files = int(manifest["files"].get("count", 0))
        return snapshot, source, len(manifest["tables"]), files

    # --- Exploitation manuelle -----------------------------------------------------------

    def compose_passthrough(self, args: Sequence[str]) -> int:
        reason = refused_compose(args)
        if reason:
            raise OpsError(REFUSED, f"refusé : {reason}")
        digest = self.read_state("current")
        if digest is None:
            if not args or args[0] not in COMPOSE_WITHOUT_VERSION:
                raise OpsError(
                    REFUSED,
                    "aucune version en service : déployer d'abord (seuls stop, ps et logs "
                    "sont admis avant)",
                )
            digest = NO_VERSION_DIGEST
        return self.system.passthrough([*self.compose_base(), *args], env=self.compose_env(digest))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fildeau",
        description="Exploitation du dev partagé de Fildeau (docs/operations/runbook.md).",
    )
    parser.add_argument(
        "--preprod",
        action="store_true",
        help="viser la préproduction (données fictives, /srv/fildeau-preprod), pas la production",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    deploy = commands.add_parser("deploy", help="déployer une image par son digest, sans coupure")
    deploy.add_argument("digest", help="sha256: suivi de 64 caractères hexadécimaux")
    deploy.add_argument(
        "--maintenance",
        action="store_true",
        help="migration incompatible avec la version en service : page de maintenance, "
        "hors des heures de travail (D-071)",
    )
    commands.add_parser("rollback", help="remettre la version précédente, sans coupure")
    commands.add_parser(
        "check", help="préproduction : parcours essentiels de chaque rôle (version en service)"
    )
    commands.add_parser(
        "reset",
        help="préproduction : base remise à neuf avec des données fictives (à la main seulement)",
    )
    db_mode = commands.add_parser(
        "db-mode",
        help="rôles de la base : passer au mode voisin, un temps à la fois "
        "(production : accord de JP, runbook)",
    )
    db_mode.add_argument("mode", choices=DB_MODES, help="single, runtime ou protected")
    backup = commands.add_parser("backup", help="sauvegarde vérifiée (restic)")
    backup.add_argument("--tag", help="étiquette restic supplémentaire")
    restore = commands.add_parser(
        "restore-test",
        help="restaurer la dernière sauvegarde à part, y démarrer l'application et la vérifier",
    )
    restore.add_argument(
        "--source",
        choices=("local", "offsite"),
        help="dépôt restauré (par défaut : la copie hors du serveur si elle est configurée)",
    )
    compose = commands.add_parser(
        "compose", help="docker compose du projet, sans remise à zéro", add_help=False
    )
    compose.add_argument("args", nargs=argparse.REMAINDER)
    offsite = commands.add_parser(
        "offsite-setup",
        help="copie des sauvegardes hors du serveur (D-009) ; clés S3 saisies au clavier",
    )
    offsite.add_argument("--endpoint", required=True, help="adresse S3 : https://<nom>")
    offsite.add_argument("--region", required=True, help="région du stockage")
    offsite.add_argument("--bucket", required=True, help="nom du bucket")
    commands.add_parser(
        "monitor-setup", help="adresses de signal de la surveillance (FR-054), saisies au clavier"
    )
    intake = commands.add_parser(
        "intake-setup",
        help="relève de la boîte des bons (spec 009) ; mot de passe saisi au clavier, essayé "
        "avant d'être enregistré",
    )
    intake.add_argument("--address", required=True, help="adresse (identifiant) de la boîte")
    intake.add_argument("--server", required=True, help="serveur IMAP du fournisseur de la boîte")
    intake.add_argument("--port", type=int, default=993, help="port IMAP sur TLS (993)")
    commands.add_parser(
        "intake-fetch", help="une relève de la boîte des bons (minuteur, toutes les 5 minutes)"
    )
    commands.add_parser("intake-off", help="arrête la relève de la boîte des bons")
    commands.add_parser(
        "push-setup",
        help="crée les clés des notifications web dans config/push.env, sans les afficher "
        "(spec 004)",
    )
    commands.add_parser(
        "notifications-tick",
        help="une passe des notifications : alerte au bureau des urgences sans réponse "
        "(minuteur, chaque minute)",
    )
    commands.add_parser(
        "purge",
        help="effacement de la nuit : données dont la durée de conservation est écoulée (avant "
        "la sauvegarde, fildeau-backup.service ; heure notée pour la surveillance)",
    )
    commands.add_parser(
        "recurring-requests",
        help="passage quotidien des entretiens périodiques : crée les demandes dues (minuteur, "
        "chaque jour à 7 h, lot F14)",
    )
    commands.add_parser(
        "bexio-sync",
        help="relecture de nuit des factures dans bexio (minuteur, chaque jour à 05:30, lot "
        "F13) ; sans config/bexio.env : rien",
    )
    watch = commands.add_parser(
        "watch",
        help="signale chaque minute que l'application répond, ou l'alerte avec ses motifs "
        "(FR-054, spec 006)",
    )
    mode = watch.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="un seul contrôle")
    mode.add_argument(
        "--essai",
        nargs="+",
        choices=TRIALS,
        metavar="MOTIF",
        help="provoque une alerte d'essai avec ces motifs (disque, certificat, erreurs, scan, "
        "notifications, chantiers, entretiens), sans rien changer au serveur",
    )
    return parser


def interrupt(signum, frame) -> None:
    raise Interrupted(INTERRUPTED, "interrompu par un signal d'arrêt")


def run_command(ops: Ops, args: argparse.Namespace) -> str:
    command = args.command
    if command == "deploy":
        snapshot = ops.deploy(args.digest, maintenance=args.maintenance)
        return f"RESULT deploy ok {args.digest} backup={snapshot} files={ops.files_revision()}"
    if command == "rollback":
        digest, snapshot = ops.rollback()
        return f"RESULT rollback ok {digest} backup={snapshot}"
    if command == "backup":
        try:
            snapshot, offsite = ops.backup_command(args.tag)
        except (OpsError, OSError):
            ops.signal_monitor(ok=False)
            raise
        ops.signal_monitor(ok=True)
        return f"RESULT backup ok {snapshot} offsite={offsite}"
    if command == "offsite-setup":
        count = ops.offsite_setup(args.endpoint, args.region, args.bucket)
        return f"RESULT offsite-setup ok snapshots={count}"
    if command == "monitor-setup":
        return f"RESULT monitor-setup ok app={ops.monitor_setup()}"
    if command == "intake-setup":
        return f"RESULT intake-setup ok {ops.intake_setup(args.address, args.server, args.port)}"
    if command == "intake-fetch":
        return f"RESULT intake-fetch {ops.intake_fetch()}"
    if command == "intake-off":
        return f"RESULT intake-off ok {ops.intake_off()}"
    if command == "push-setup":
        return f"RESULT push-setup {ops.push_setup()}"
    if command == "notifications-tick":
        return f"RESULT notifications-tick {ops.notifications_tick()}"
    if command == "recurring-requests":
        return f"RESULT recurring-requests {ops.recurring_requests()}"
    if command == "bexio-sync":
        return f"RESULT bexio-sync {ops.bexio_sync()}"
    if command == "purge":
        return f"RESULT purge {ops.purge()}"
    if command == "check":
        return f"RESULT check ok steps={ops.check()}"
    if command == "reset":
        return f"RESULT reset ok accounts={ops.reset()}"
    if command == "db-mode":
        snapshot = ops.db_mode_change(args.mode)
        return f"RESULT db-mode ok mode={args.mode} backup={snapshot}"
    if command == "watch":
        if args.essai:
            return f"RESULT watch {ops.watch_trial(args.essai)}"
        return f"RESULT watch {ops.watch(args.once)}"
    try:
        with ops.step("restore-test"):
            snapshot, source, tables, files = ops.restore_test(args.source)
            ops.write_state_value(RESTORE_STATE, str(int(ops.system.epoch())))
    except (OpsError, OSError) as error:
        # Un essai qui n'a pas pu tourner (verrou pris après l'attente) alerte aussi : sinon
        # rien ne le dirait avant la semaine suivante (revue de sécurité du lot T4).
        if not isinstance(error, OpsError) or error.code != REFUSED:
            ops.signal_monitor(ok=False)
        raise
    return f"RESULT restore-test ok {snapshot} source={source} tables={tables} files={files}"


def instance_refusal(ops: Ops, command: str) -> str | None:
    """Motif du refus d'une commande dans cette instance (liste fermée), ou None."""
    if ops.preprod and command not in PREPROD_COMMANDS:
        return f"{command} : propre à la production, refusé en préproduction"
    if not ops.preprod and command in PREPROD_ONLY:
        return f"{command} : seulement en préproduction (fildeau --preprod {command})"
    return None


def main(argv: Sequence[str] | None = None, system: System | None = None) -> int:
    args = build_parser().parse_args(argv)
    files_root = Path(os.environ.get("FILDEAU_ROOT", DEFAULT_ROOT))
    root = (
        Path(os.environ.get("FILDEAU_PREPROD_ROOT", DEFAULT_PREPROD_ROOT))
        if args.preprod
        else files_root
    )
    ops = Ops(root, system or System(), preprod=args.preprod, files_root=files_root)
    if ops.system.is_root():
        # Fichiers de root illisibles par deploy : sauvegardes et surveillance en panne.
        ops.log("refusé en root : sudo -iu deploy /srv/fildeau/bin/fildeau <commande>")
        emit(f"RESULT {args.command} failed step=user durations=", sys.stdout)
        return REFUSED
    if reason := instance_refusal(ops, args.command):
        ops.log(f"refusé : {reason}")
        emit(f"RESULT {args.command} failed step={args.command} durations=", sys.stdout)
        return REFUSED
    try:
        ops.check_instance()
    except OpsError as error:
        ops.log(f"refusé : {error}")
        emit(f"RESULT {args.command} failed step=environment durations=", sys.stdout)
        return error.code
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
    ops.lock_wait = HOST_LOCK_WAITS.get(args.command, (0, 0))
    host_lock = args.command in HOST_LOCKED
    try:
        with ops.host_locked(args.command) if host_lock else contextlib.nullcontext():
            try:
                line = run_command(ops, args)
            except OSError as error:
                # Disque plein, fichier illisible : un échec ordinaire, avec sa ligne RESULT.
                raise OpsError(SYSTEM_FAILED, f"erreur du système : {error}") from error
    except OpsError as error:
        if args.command == "restore-test" and error.code == LOCKED and not ops.step_name:
            # Verrou de l'hôte encore pris après l'attente : l'essai de la semaine n'a pas eu
            # lieu, alerte (les autres échecs de restore-test alertent dans run_command).
            ops.signal_monitor(ok=False)
        ops.log(f"échec (code {error.code}) : {error}")
        step = ops.step_name or args.command
        durations = ops.durations_text()
        emit(f"RESULT {args.command} failed step={step} durations={durations}", sys.stdout)
        return error.code
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    ops.log(f"{args.command} terminé")
    emit(f"{line} durations={ops.durations_text()}" if ops.durations else line, sys.stdout)
    return OK


if __name__ == "__main__":
    sys.exit(main())
