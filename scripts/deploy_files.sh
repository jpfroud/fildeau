#!/usr/bin/env bash
# Fichiers d'exploitation du serveur (deploy/) comparés à ceux de la version déployée (D-877).
#
# Une mise en ligne ne livre que l'image : commande fildeau, compose.yaml, Caddyfile et minuteries
# attendent l'étape « files » (runbook). Oubliée, l'ancienne commande continue de tourner sans que
# rien ne le dise. Avertit dans le résumé du run, ne bloque jamais.
#
# Variables : GH_TOKEN, GITHUB_REPOSITORY, GITHUB_STEP_SUMMARY, VERSION (commit déployé),
# INSTALLED (commit des fichiers du serveur, lu dans la ligne RESULT de fildeau deploy).
set -euo pipefail

tree() {
  gh api "repos/$GITHUB_REPOSITORY/git/trees/$1" --jq '.tree[] | select(.path == "deploy") | .sha'
}

warn() {
  echo "- **Fichiers d'exploitation du serveur : $1** Étape \`files\` du runbook, « Fichiers d'exploitation »." >> "$GITHUB_STEP_SUMMARY"
  echo "::warning::Fichiers d'exploitation du serveur : $1 Runbook, étape files."
}

if ! [[ "${INSTALLED:-}" =~ ^[0-9a-f]{40}$ ]]; then
  warn "version inconnue."
  exit 0
fi
if ! installed="$(tree "$INSTALLED")" || ! wanted="$(tree "$VERSION")" \
  || [ -z "$installed" ] || [ -z "$wanted" ]; then
  warn "comparaison impossible."
elif [ "$installed" != "$wanted" ]; then
  warn "pas à jour (\`${INSTALLED:0:8}\`)."
else
  echo "- Fichiers d'exploitation du serveur : à jour." >> "$GITHUB_STEP_SUMMARY"
fi
