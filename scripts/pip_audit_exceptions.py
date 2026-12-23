#!/usr/bin/env python3
"""Exceptions de pip-audit (EXC-03, D-358) : options du contrôle bloquant, correctif publié ?

Lancé par le python3 du runner GitHub (job security de .github/workflows/ci.yml : chaque PR,
push sur main et chaque nuit). Lit .pip-audit-ignore.yaml : une entrée par exception approuvée
par JP (docs/security/controls.md, « Exceptions »), une faille et une date d'expiration.

- ``options FICHIER`` écrit sur une ligne les options --ignore-vuln des entrées en vigueur, pour
  le contrôle bloquant (pip-audit compare l'identifiant avec celui de chaque faille et avec ses
  alias). Dès sa date d'expiration (00:00 UTC), une entrée n'est plus passée : la faille bloque
  de nouveau. Fichier mal formé ou illisible : code 1 et aucune option, le contrôle échoue.
- ``watch RAPPORT FICHIER`` lit le relevé JSON d'un passage de pip-audit sans exception et dit,
  pour chaque exception, si la faille est ignorée, avec ou sans version corrigée, plus ignorée ou
  absente du relevé. Écrit un tableau dans le résumé du job, et un avertissement GitHub quand il
  faut agir : correctif publié (mettre à jour le paquet, retirer l'entrée, clore l'exception),
  exception expirée (la faille bloque) ou faille sortie du relevé (retirer l'entrée). Marche à
  suivre : docs/operations/runbook.md. Non bloquant : sort en 0, sauf fichier illisible (1).

Usage : pip_audit_exceptions.py options <.pip-audit-ignore.yaml>
        pip_audit_exceptions.py watch <relevé JSON de pip-audit> <.pip-audit-ignore.yaml>
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sys
from pathlib import Path

RUNBOOK = "docs/operations/runbook.md, « Exceptions de pip-audit »"
USAGE = (
    "usage : pip_audit_exceptions.py options <.pip-audit-ignore.yaml>\n"
    "        pip_audit_exceptions.py watch <relevé JSON de pip-audit> <.pip-audit-ignore.yaml>"
)
# Fichier écrit à la main, au format YAML : clés de premier niveau, puis une entrée par
# « - id: » suivie de sa date « expired_at: AAAA-MM-JJ ». Seule la section vulnerabilities
# compte ; dans cette section, une entrée ou une date écrite autrement refuse tout le fichier.
SECTION = re.compile(r"^(?P<name>[A-Za-z_]+):")
ITEM = re.compile(r"^\s*-\s")
ENTRY = re.compile(r"^\s*-\s*id:\s*(?P<value>[^\s#]+)\s*(?:#.*)?$")
EXPIRY_KEY = re.compile(r"^\s*expired_at\s*:")
EXPIRY = re.compile(r"^\s*expired_at:\s*(?P<value>[^\s#]+)\s*(?:#.*)?$")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# Identifiants de faille de pip-audit (base de PyPI et OSV) : un seul mot, jamais une option.
IDENTIFIER = re.compile(r"GHSA(?:-[0-9a-z]{4}){3}|PYSEC-\d{4}-\d+|CVE-\d{4}-\d{4,}")


class InvalidFileError(ValueError):
    """Fichier d'exceptions mal formé : rien ne doit être ignoré."""


def entries(text: str) -> list[tuple[str, datetime.date]]:
    """(faille, date d'expiration) de chaque entrée de la section vulnerabilities."""
    found: list[tuple[str, datetime.date | None]] = []
    section = ""
    for number, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith("#"):
            continue
        if top := SECTION.match(line):
            section = top["name"]
            continue
        if section != "vulnerabilities":
            continue
        if ITEM.match(line):
            entry = ENTRY.match(line)
            value = entry["value"].strip("'\"") if entry else ""
            if not IDENTIFIER.fullmatch(value):
                raise InvalidFileError(f"ligne {number} : entrée illisible ou faille inconnue")
            found.append((value, None))
        elif EXPIRY_KEY.match(line):
            expiry = EXPIRY.match(line)
            value = expiry["value"].strip("'\"") if expiry else ""
            if not found or found[-1][1] is not None:
                raise InvalidFileError(f"ligne {number} : date d'expiration hors d'une entrée")
            if not DATE.fullmatch(value):
                raise InvalidFileError(f"ligne {number} : date d'expiration illisible")
            try:
                found[-1] = (found[-1][0], datetime.date.fromisoformat(value))
            except ValueError:
                raise InvalidFileError(f"ligne {number} : date d'expiration impossible") from None
    missing = [identifier for identifier, expires in found if expires is None]
    if missing:
        raise InvalidFileError(f"date d'expiration absente : {', '.join(missing)}")
    return [(identifier, expires) for identifier, expires in found if expires is not None]


def today() -> datetime.date:
    return datetime.datetime.now(datetime.UTC).date()


def in_force(exceptions: list[tuple[str, datetime.date]], day: datetime.date) -> list[str]:
    """Failles encore ignorées ce jour-là : jusqu'à la veille de leur date d'expiration."""
    return [identifier for identifier, expires in exceptions if day < expires]


def shown(day: datetime.date) -> str:
    return day.strftime("%d.%m.%Y")


def findings(report: dict) -> tuple[list[tuple[str, str, dict]], list[str]]:
    """(paquet, version, faille) de chaque faille du relevé, puis les paquets non vérifiés."""
    found: list[tuple[str, str, dict]] = []
    skipped: list[str] = []
    dependencies = report.get("dependencies")
    for dependency in dependencies if isinstance(dependencies, list) else []:
        if not isinstance(dependency, dict):
            continue
        name = str(dependency.get("name") or "?")
        if "skip_reason" in dependency:
            skipped.append(name)
        vulnerabilities = dependency.get("vulns")
        for vulnerability in vulnerabilities if isinstance(vulnerabilities, list) else []:
            if isinstance(vulnerability, dict):
                found.append((name, str(dependency.get("version") or "?"), vulnerability))
    return found, skipped


def names(vulnerability: dict) -> set[str]:
    """Identifiant de la faille et ses alias (CVE, GHSA, PYSEC)."""
    found = {str(vulnerability.get("id") or "")}
    aliases = vulnerability.get("aliases")
    if isinstance(aliases, list):
        found.update(str(alias) for alias in aliases if alias)
    return found - {""}


def states(
    exceptions: list[tuple[str, datetime.date]],
    reported: list[tuple[str, str, dict]],
    day: datetime.date,
) -> tuple[list[tuple[str, str, str, str, str]], list[str]]:
    """Lignes du tableau (faille, expiration, paquet, version, état) et avertissements."""
    rows: list[tuple[str, str, str, str, str]] = []
    warnings: list[str] = []
    for identifier, expires in exceptions:
        matched = [item for item in reported if identifier in names(item[2])]
        for package, installed, vulnerability in matched:
            versions = vulnerability.get("fix_versions")
            fixes = [str(v) for v in versions if v] if isinstance(versions, list) else []
            parts = []
            if day >= expires:
                parts.append(f"plus ignorée depuis le {shown(expires)} : bloque")
                warnings.append(
                    f"{identifier} : exception expirée le {shown(expires)}, la faille de "
                    f"{package} bloque de nouveau la CI. Réexamen ({RUNBOOK})."
                )
            if fixes:
                parts.append(f"correctif publié : {', '.join(fixes)}")
                warnings.append(
                    f"{identifier} : correctif publié pour {package} ({', '.join(fixes)}). "
                    f"Mettre à jour {package}, retirer l'entrée de .pip-audit-ignore.yaml et "
                    f"clore l'exception ({RUNBOOK})."
                )
            state = " ; ".join(parts) or "ignorée, sans correctif"
            rows.append((identifier, shown(expires), package, installed, state))
        if not matched:
            rows.append((identifier, shown(expires), "—", "—", "absente du relevé"))
            warnings.append(
                f"{identifier} : absente du relevé de pip-audit. Retirer l'entrée de "
                f".pip-audit-ignore.yaml et clore l'exception ({RUNBOOK})."
            )
    return sorted(set(rows)), list(dict.fromkeys(warnings))


def cell(value: str) -> str:
    return " ".join(value.split()).replace("|", "\\|")


def summary(
    exceptions: list[tuple[str, datetime.date]],
    rows: list[tuple[str, ...]],
    warnings: list[str],
    skipped: list[str],
) -> str:
    lines = [
        f"### Exceptions de pip-audit : {len(exceptions)} entrée(s) dans .pip-audit-ignore.yaml"
    ]
    if rows:
        lines += ["", "| Faille | Expire le | Paquet | Version installée | État |"]
        lines += ["|---|---|---|---|---|"]
        lines += ["| " + " | ".join(cell(value) for value in row) + " |" for row in rows]
    lines.append("")
    if skipped:
        lines += [f"Paquets non vérifiés par pip-audit : {cell(', '.join(skipped))}.", ""]
    if warnings:
        lines.append(f"À faire : {len(warnings)} point(s), voir les avertissements ({RUNBOOK}).")
    elif exceptions:
        lines.append("Rien à faire : aucun correctif publié pour une faille ignorée.")
    else:
        lines.append("Aucune exception en cours.")
    return "\n".join(lines) + "\n"


def annotation(message: str) -> str:
    """Avertissement GitHub (commande de workflow), message échappé : une seule ligne."""
    data = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::warning title=Exception de pip-audit::{data}"


def read_exceptions(path: str) -> list[tuple[str, datetime.date]]:
    return entries(Path(path).read_text(encoding="utf-8"))


def options(path: str) -> int:
    try:
        exceptions = read_exceptions(path)
    except (OSError, ValueError) as error:
        print(f"Fichier d'exceptions de pip-audit refusé : {error}", file=sys.stderr)
        return 1
    day = today()
    for identifier, expires in exceptions:
        if day < expires:
            note = f"ignorée jusqu'au {shown(expires - datetime.timedelta(days=1))} inclus"
        else:
            note = f"expirée le {shown(expires)} : plus ignorée, elle bloque"
        print(f"Exception de pip-audit : {identifier} {note}.", file=sys.stderr)
    print(" ".join(f"--ignore-vuln={identifier}" for identifier in in_force(exceptions, day)))
    return 0


def watch(report_path: str, path: str) -> int:
    try:
        report = json.loads(Path(report_path).read_text(encoding="utf-8"))
        exceptions = read_exceptions(path)
    except (OSError, ValueError) as error:
        print(f"Lecture impossible : {error}", file=sys.stderr)
        return 1
    if not isinstance(report, dict) or not isinstance(report.get("dependencies"), list):
        print("Relevé de pip-audit illisible : JSON de pip-audit attendu.", file=sys.stderr)
        return 1
    reported, skipped = findings(report)
    rows, warnings = states(exceptions, reported, today())
    output = summary(exceptions, rows, warnings, skipped)
    print(output, end="")
    for message in warnings:
        print(annotation(message))
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(output)
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[1] == "options":
        return options(argv[2])
    if len(argv) == 4 and argv[1] == "watch":
        return watch(argv[2], argv[3])
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
