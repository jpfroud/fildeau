#!/usr/bin/env python3
"""Sonde et contrôles du dev partagé pendant et après une opération (D-078, ADR-0005).

Lancé par .github/workflows/deploy.yml sur le runner GitHub, pour la mise en ligne automatique
comme pour le bouton. L'adresse du site vient de FILDEAU_SITE_URL, construite depuis le secret
DEPLOY_DOMAIN de l'environnement dev-partage, ou DEPLOY_HOST s'il est absent, et n'est jamais
affichée : le journal et le résumé du run sont publics. Les sorties ne contiennent que des
chemins fixes, des codes HTTP, des durées et des commits ; une erreur réseau est nommée par son
genre, jamais par son message, qui peut contenir l'adresse. Aucune donnée lue : /healthz, et
des pages protégées demandées sans session (302 vers la connexion).

Usage :
  deploy_probe.py version                   version en service (/healthz), en 3 essais
  deploy_probe.py probe --out F --stop S    /healthz toutes les 200 ms, jusqu'au fichier S
  deploy_probe.py report F [--maintenance]  résumé de la sonde en Markdown
  deploy_probe.py check [--expect COMMIT]   /healthz et pages protégées en Markdown
Codes de sortie : 0 conforme ; 1 coupure, écart ou site injoignable ; 2 adresse ou commit
invalide. Bibliothèque standard seulement, Python 3.12 ou plus (python3 du runner Ubuntu).
"""

import argparse
import http.client
import json
import os
import re
import ssl
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

HEALTH = "/healthz"
LOGIN = "/connexion/"
# Pages protégées : sans session, une redirection vers la connexion, rien d'autre.
PROTECTED = (
    "/",
    "/planning/",
    "/planning/mois/",
    "/planning/jour/",
    "/a-facturer/",
    "/suivi/",
    "/reglages/horaires/",
)
SITE_URL = re.compile(r"https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?")
VERSION = re.compile(r"[0-9a-f]{40}")
LOGIN_REDIRECT = re.compile(r"/connexion/\?next=[A-Za-z0-9%/._~-]*")
END = json.dumps({"end": True})
TIMEOUT = 10  # secondes par requête
INTERVAL = 0.2  # secondes entre deux requêtes de la sonde
MAX_SECONDS = 1800  # la sonde s'arrête d'elle-même après 30 minutes, la durée du job
ATTEMPTS = 3
USER_AGENT = "fildeau-deploy-probe"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Une redirection est un résultat à contrôler : jamais suivie."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(_NoRedirect)


@dataclass(frozen=True)
class Answer:
    status: int  # 0 : aucune réponse HTTP
    error: str  # genre d'erreur réseau, jamais son message
    body: bytes
    location: str
    ms: float


def error_kind(error: BaseException) -> str:
    reason = getattr(error, "reason", None)
    if isinstance(reason, BaseException):
        error = reason
    if isinstance(error, TimeoutError):
        return "délai dépassé"
    if isinstance(error, ssl.SSLError):
        return "erreur TLS"
    if isinstance(error, ConnectionRefusedError):
        return "connexion refusée"
    return f"erreur réseau ({type(error).__name__})"


def fetch(base: str, path: str) -> Answer:
    """GET sans cookie ni redirection suivie ; adresse déjà vérifiée (http ou https)."""
    request = urllib.request.Request(  # noqa: S310  # nosec B310
        base + path, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"}
    )
    start = time.monotonic()
    try:
        with OPENER.open(request, timeout=TIMEOUT) as response:
            status, body = response.status, response.read(65536)
            location = response.headers.get("Location") or ""
    except urllib.error.HTTPError as error:  # redirection non suivie, 4xx, 5xx
        status, body, location = error.code, b"", error.headers.get("Location") or ""
        error.close()
    except (OSError, http.client.HTTPException, ValueError) as error:
        return Answer(0, error_kind(error), b"", "", (time.monotonic() - start) * 1000)
    return Answer(status, "", body, location, (time.monotonic() - start) * 1000)


def health_version(answer: Answer) -> str | None:
    """Commit servi par /healthz, ou None si la réponse n'est pas celle d'une version saine."""
    if answer.status != 200:
        return None
    try:
        data = json.loads(answer.body)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("status") != "ok":
        return None
    version = data.get("version")
    return version if isinstance(version, str) and VERSION.fullmatch(version) else None


def describe(answer: Answer) -> str:
    if answer.status == 0:
        return answer.error
    if answer.status == 200:
        return "200, réponse inattendue"
    return f"HTTP {answer.status}"


def relative(location: str) -> str:
    """Chemin et requête d'une redirection, sans l'adresse du site."""
    parts = urllib.parse.urlsplit(location)
    return parts.path + (f"?{parts.query}" if parts.query else "")


def decimal(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def cmd_version(base: str) -> int:
    delay = float(os.environ.get("DEPLOY_PROBE_RETRY_DELAY", "5"))
    for attempt in range(1, ATTEMPTS + 1):
        answer = fetch(base, HEALTH)
        version = health_version(answer)
        if version:
            print(version)
            return 0
        if attempt < ATTEMPTS:
            time.sleep(delay)
    print(
        f"{HEALTH} : aucune réponse valable en {ATTEMPTS} essais ({describe(answer)}).",
        file=sys.stderr,
    )
    return 1


def cmd_probe(base: str, out: Path, stop: Path, interval: float) -> int:
    start = time.monotonic()
    with out.open("a", encoding="utf-8") as log:
        while not stop.exists() and time.monotonic() - start < MAX_SECONDS:
            tick = time.monotonic()
            answer = fetch(base, HEALTH)
            version = health_version(answer)
            record = {
                "t": round(tick - start, 3),
                "ms": round(answer.ms, 1),
                "version": version or "",
                "problem": "" if version else describe(answer),
            }
            log.write(json.dumps(record) + "\n")
            log.flush()
            time.sleep(max(0.0, interval - (time.monotonic() - tick)))
        log.write(END + "\n")
    return 0


def read_records(path: Path, wait: float) -> list[dict]:
    """Mesures de la sonde, après sa dernière ligne (au plus `wait` secondes d'attente)."""
    deadline = time.monotonic() + wait
    while True:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        complete = text.split("\n")[:-1]  # la dernière ligne peut être en cours d'écriture
        if (complete and complete[-1] == END) or time.monotonic() >= deadline:
            return [json.loads(line) for line in complete if line != END]
        time.sleep(0.2)


def versions_seen(records: list[dict]) -> str:
    changes: list[tuple[float, str]] = []
    for record in records:
        version = record["version"]
        if version and (not changes or changes[-1][1] != version):
            changes.append((record["t"], version))
    if not changes:
        return "aucune"
    first, *others = changes
    text = f"`{first[1][:7]}` au début"
    return text + "".join(f", puis `{version[:7]}` à {decimal(t)} s" for t, version in others)


def cmd_report(path: Path, wait: float, maintenance: bool) -> int:
    lines = ["#### Sonde extérieure pendant l'opération", ""]
    try:
        records = read_records(path, wait)
    except (OSError, ValueError, KeyError):
        records = []
    if not records:
        lines.append("**Aucune mesure exploitable** : la sonde n'a rien enregistré.")
        print("\n".join(lines))
        return 1
    count, span = len(records), records[-1]["t"] - records[0]["t"]
    failures = [record for record in records if record["problem"]]
    lines.append(
        f"- {count} requêtes `{HEALTH}` en {decimal(span, 0)} s depuis GitHub, "
        f"une toutes les {decimal(INTERVAL)} s au plus."
    )
    if failures:
        kinds = Counter(record["problem"] for record in failures)
        detail = ", ".join(f"{kind} ({number})" for kind, number in kinds.most_common())
        label = "Coupure attendue (page de maintenance)" if maintenance else "**Coupure**"
        lines.append(
            f"- {label} : {len(failures)} sans réponse valable, de "
            f"{decimal(failures[0]['t'])} s à {decimal(failures[-1]['t'])} s : {detail}."
        )
    else:
        lines.append("- **Toutes en 200 : aucune coupure.**")
    times = [record["ms"] for record in records if not record["problem"]]
    if times:
        lines.append(
            f"- Temps de réponse : médiane {decimal(statistics.median(times), 0)} ms, "
            f"le plus lent {decimal(max(times), 0)} ms."
        )
    lines.append(f"- Version vue : {versions_seen(records)}.")
    print("\n".join(lines))
    return 1 if failures and not maintenance else 0


def page_result(answer: Answer) -> tuple[str, bool]:
    target = relative(answer.location)
    if answer.status == 302 and LOGIN_REDIRECT.fullmatch(target):
        return f"302 vers `{target}`", True
    if answer.status == 200:
        return "**200 sans connexion**", False
    if 300 <= answer.status < 400:
        return f"{answer.status} vers une autre adresse", False
    return describe(answer), False


def cmd_check(base: str, expect: str) -> int:
    rows: list[tuple[str, str, str, bool]] = []
    answer = fetch(base, HEALTH)
    version = health_version(answer)
    wanted = f"200, version `{expect}`" if expect else "200 et une version"
    got = f"200, version `{version}`" if version else describe(answer)
    rows.append((HEALTH, wanted, got, version is not None and version == (expect or version)))
    for path in PROTECTED:
        got, ok = page_result(fetch(base, path))
        rows.append((path, "302 vers la connexion", got, ok))
    answer = fetch(base, LOGIN)
    rows.append(
        (LOGIN, "200", "200" if answer.status == 200 else describe(answer), answer.status == 200)
    )
    problems = sum(1 for *_, ok in rows if not ok)
    lines = [
        "#### Contrôles après l'opération",
        "",
        "| Adresse | Attendu | Obtenu |",
        "|---|---|---|",
    ]
    lines += [
        f"| `{path}` | {wanted} | {got} {'✓' if ok else '✗'} |" for path, wanted, got, ok in rows
    ]
    lines.append("")
    lines.append(f"**{problems} écart(s).**" if problems else "**Tout est conforme.**")
    print("\n".join(lines))
    return 1 if problems else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("version", help="version en service (/healthz)")
    probe = commands.add_parser("probe", help="/healthz en continu, jusqu'au fichier d'arrêt")
    probe.add_argument("--out", type=Path, required=True)
    probe.add_argument("--stop", type=Path, required=True)
    probe.add_argument("--interval", type=float, default=INTERVAL)
    report = commands.add_parser("report", help="résumé de la sonde (Markdown)")
    report.add_argument("log", type=Path)
    report.add_argument("--wait", type=float, default=20.0)
    report.add_argument(
        "--maintenance", action="store_true", help="coupure attendue (deploy-maintenance)"
    )
    check = commands.add_parser("check", help="/healthz et pages protégées (Markdown)")
    check.add_argument("--expect", default="", help="commit attendu dans /healthz")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "report":
        return cmd_report(args.log, args.wait, args.maintenance)
    base = os.environ.get("FILDEAU_SITE_URL", "")
    if not SITE_URL.fullmatch(base):
        print(
            "Adresse du site absente ou invalide : secrets DEPLOY_DOMAIN ou DEPLOY_HOST de "
            "l'environnement dev-partage (runbook, « Secrets »).",
            file=sys.stderr,
        )
        return 2
    if args.command == "version":
        return cmd_version(base)
    if args.command == "probe":
        return cmd_probe(base, args.out, args.stop, args.interval)
    if args.expect and not VERSION.fullmatch(args.expect):
        print("Commit attendu : 40 caractères hexadécimaux.", file=sys.stderr)
        return 2
    return cmd_check(base, args.expect)


if __name__ == "__main__":
    sys.exit(main())
