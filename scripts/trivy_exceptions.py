#!/usr/bin/env python3
"""Exceptions de Trivy (EXC-02, D-135) : correctif publié pour une faille ignorée ?

Lancé par le python3 du runner GitHub (job build de .github/workflows/ci.yml : chaque PR, push
sur main et chaque nuit, sur la version en service), après un scan de l'image avec
.trivyignore.yaml et --show-suppressed, au format JSON (Trivy 0.77 : champ
ExperimentalModifiedFindings). Pour chaque exception du fichier : la faille est-elle ignorée,
avec ou sans version corrigée, encore bloquante ou absente de l'image ? Écrit un tableau dans le
résumé du job, et un avertissement GitHub quand il faut agir : correctif publié (reconstruire
l'image, retirer l'entrée, clore l'exception), faille plus ignorée (exception expirée ou hors de
sa portée : elle bloque le contrôle) ou absente de l'image (retirer l'entrée). Marche à suivre :
docs/operations/runbook.md. Non bloquant : sort en 0, sauf fichier illisible (1) ou usage (2).

Usage : trivy_exceptions.py <rapport JSON de Trivy> <.trivyignore.yaml>
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

RUNBOOK = "docs/operations/runbook.md, « Exceptions de Trivy »"
# Gravités que le contrôle bloquant de l'image refuse (--severity HIGH,CRITICAL).
BLOCKING = {"HIGH", "CRITICAL"}
# Fichier d'exceptions écrit à la main, au format de Trivy : clés de premier niveau, puis une
# entrée par « - id: » ; seule la section vulnerabilities compte ici.
SECTION = re.compile(r"^(?P<name>[A-Za-z_]+):")
ENTRY = re.compile(r"^\s*-\s*id:\s*(?P<value>[^\s#]+)\s*(?:#.*)?$")
EXPIRY = re.compile(r"^\s*expired_at:\s*(?P<value>[^\s#]+)\s*(?:#.*)?$")


def entries(text: str) -> list[tuple[str, str]]:
    """(faille, date d'expiration) de chaque entrée de la section vulnerabilities."""
    found: list[tuple[str, str]] = []
    section = ""
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        if top := SECTION.match(line):
            section = top["name"]
        elif section != "vulnerabilities":
            continue
        elif entry := ENTRY.match(line):
            found.append((entry["value"].strip("'\""), ""))
        elif (expiry := EXPIRY.match(line)) and found:
            found[-1] = (found[-1][0], expiry["value"].strip("'\""))
    return found


def findings(report: dict) -> tuple[list[dict], list[dict]]:
    """Failles ignorées par une exception, puis failles signalées, du rapport de Trivy."""
    ignored: list[dict] = []
    reported: list[dict] = []
    results = report.get("Results")
    for result in results if isinstance(results, list) else []:
        if not isinstance(result, dict):
            continue
        modified = result.get("ExperimentalModifiedFindings")
        for item in modified if isinstance(modified, list) else []:
            if (
                isinstance(item, dict)
                and item.get("Type") == "vulnerability"
                and item.get("Status") == "ignored"
                and isinstance(item.get("Finding"), dict)
            ):
                ignored.append(item["Finding"])
        vulnerabilities = result.get("Vulnerabilities")
        for vulnerability in vulnerabilities if isinstance(vulnerabilities, list) else []:
            if isinstance(vulnerability, dict):
                reported.append(vulnerability)
    return ignored, reported


def states(
    exceptions: list[tuple[str, str]], ignored: list[dict], reported: list[dict]
) -> tuple[list[tuple[str, str, str, str, str]], list[str]]:
    """Lignes du tableau (faille, expiration, paquet, version, état) et avertissements."""
    rows: list[tuple[str, str, str, str, str]] = []
    warnings: list[str] = []
    for vulnerability_id, expiry in exceptions:
        expires = expiry or "?"
        matched = [f for f in ignored if f.get("VulnerabilityID") == vulnerability_id]
        still = [f for f in reported if f.get("VulnerabilityID") == vulnerability_id]
        for finding in matched:
            package = str(finding.get("PkgName") or "?")
            installed = str(finding.get("InstalledVersion") or "?")
            fixed = str(finding.get("FixedVersion") or "")
            if fixed:
                state = f"correctif publié : {fixed}"
                warnings.append(
                    f"{vulnerability_id} : correctif publié pour {package} ({fixed}). "
                    "Reconstruire l'image, retirer l'entrée de .trivyignore.yaml et clore "
                    f"l'exception ({RUNBOOK})."
                )
            else:
                state = f"ignorée, sans correctif ({finding.get('Status') or '?'})"
            rows.append((vulnerability_id, expires, package, installed, state))
        for finding in still:
            package = str(finding.get("PkgName") or "?")
            installed = str(finding.get("InstalledVersion") or "?")
            severity = str(finding.get("Severity") or "?")
            if severity in BLOCKING:
                state = "plus ignorée : bloque"
                effect = "elle bloque le contrôle de l'image"
            else:
                state = f"plus ignorée ({severity}) : ne bloque pas"
                effect = f"gravité {severity}, elle ne bloque pas le contrôle de l'image"
            rows.append((vulnerability_id, expires, package, installed, state))
            warnings.append(
                f"{vulnerability_id} : plus ignorée pour {package} (exception expirée ou hors de "
                f"sa portée) : {effect}. Réexamen ({RUNBOOK})."
            )
        if not matched and not still:
            rows.append((vulnerability_id, expires, "—", "—", "absente de l'image"))
            warnings.append(
                f"{vulnerability_id} : absente de l'image. Retirer l'entrée de .trivyignore.yaml "
                f"et clore l'exception ({RUNBOOK})."
            )
    return sorted(set(rows)), list(dict.fromkeys(warnings))


def cell(value: str) -> str:
    return " ".join(value.split()).replace("|", "\\|")


def summary(
    exceptions: list[tuple[str, str]], rows: list[tuple[str, ...]], warnings: list[str]
) -> str:
    lines = [f"### Exceptions de Trivy : {len(exceptions)} entrée(s) dans .trivyignore.yaml"]
    if rows:
        lines += ["", "| Faille | Expire le | Paquet | Version installée | État |"]
        lines += ["|---|---|---|---|---|"]
        lines += ["| " + " | ".join(cell(value) for value in row) + " |" for row in rows]
    lines.append("")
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
    return f"::warning title=Exception de Trivy::{data}"


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(
            "usage : trivy_exceptions.py <rapport JSON de Trivy> <.trivyignore.yaml>",
            file=sys.stderr,
        )
        return 2
    try:
        report = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        text = Path(argv[2]).read_text(encoding="utf-8")
    except (OSError, ValueError) as error:
        print(f"Lecture impossible : {error}", file=sys.stderr)
        return 1
    if not isinstance(report, dict) or "SchemaVersion" not in report:
        print("Rapport de Trivy illisible : JSON de Trivy attendu.", file=sys.stderr)
        return 1
    exceptions = entries(text)
    rows, warnings = states(exceptions, *findings(report))
    output = summary(exceptions, rows, warnings)
    print(output, end="")
    for message in warnings:
        print(annotation(message))
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
