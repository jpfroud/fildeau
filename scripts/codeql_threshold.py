#!/usr/bin/env python3
"""Seuil de CodeQL (SEC-02, D-123) : aucune alerte dans les fichiers SARIF d'une analyse.

Lancé par le python3 du runner GitHub après github/codeql-action/analyze (job codeql de
.github/workflows/ci.yml). Écrit le nombre d'alertes et leur tableau (règle, niveau, fichier et
ligne du dépôt public) dans le résumé du job, puis sort en erreur s'il y en a au moins une.
Une exception ne passe que par .github/codeql/codeql-config.yml, motivée et datée, et par
docs/security/controls.md.

Usage : codeql_threshold.py <dossier des fichiers .sarif>
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def alerts(sarif: object) -> list[tuple[str, str, str]]:
    """(règle, niveau, emplacement) de chaque résultat d'un document SARIF."""
    found: list[tuple[str, str, str]] = []
    runs = sarif.get("runs") if isinstance(sarif, dict) else None
    for run in runs if isinstance(runs, list) else []:
        results = run.get("results") if isinstance(run, dict) else None
        for result in results if isinstance(results, list) else []:
            if not isinstance(result, dict):
                continue
            found.append(
                (str(result.get("ruleId", "?")), str(result.get("level", "warning")), place(result))
            )
    return found


def place(result: dict) -> str:
    """Premier emplacement d'un résultat : chemin du dépôt et ligne."""
    try:
        physical = result["locations"][0]["physicalLocation"]
        path = str(physical["artifactLocation"]["uri"])
    except (KeyError, IndexError, TypeError):
        return "?"
    line = physical.get("region", {}).get("startLine") if isinstance(physical, dict) else None
    return f"{path}:{line}" if line else path


def report(rows: list[tuple[str, str, str]], files: int) -> str:
    lines = [f"### CodeQL : {len(rows)} alerte(s), seuil : aucune ({files} fichier(s) SARIF)"]
    if rows:
        lines += ["", "| Règle | Niveau | Emplacement |", "|---|---|---|"]
        lines += [f"| {rule} | {level} | {where} |" for rule, level, where in sorted(rows)]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage : codeql_threshold.py <dossier des fichiers .sarif>", file=sys.stderr)
        return 2
    paths = sorted(Path(argv[1]).glob("*.sarif"))
    if not paths:
        print("Aucun fichier SARIF : l'analyse n'a rien produit.", file=sys.stderr)
        return 1
    rows: list[tuple[str, str, str]] = []
    for path in paths:
        try:
            rows += alerts(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            print(f"Fichier SARIF illisible : {path.name}", file=sys.stderr)
            return 1
    text = report(rows, len(paths))
    print(text, end="")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(text)
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
