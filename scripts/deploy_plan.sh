#!/usr/bin/env bash
# Que faire avant une mise en ligne (.github/workflows/deploy.yml, D-078 ; spec 013, revue R3
# et R7) : l'étape « plan » d'avant la préproduction, déplacée telle quelle ici pour que les deux
# jobs appliquent la même règle (commit de main, CI Success vert, main avancé, version en
# production). Chaque job l'appelle avec son étape :
#
#   bash scripts/deploy_plan.sh --stage production   job deploy (dev partagé, la production)
#   bash scripts/deploy_plan.sh --stage preprod      job preprod (avant la production)
#
#   EVENT ─┬─ workflow_run (automatique) ─ action deploy, commit de la CI de main
#          └─ workflow_dispatch (bouton) ── action et commit du bouton (vide : GITHUB_SHA)
#   action inconnue ─────────────────────────────── refus, code 1
#   deploy, deploy-maintenance ─ commit de 40 caractères, sur main, CI Success vert, sinon refus
#     automatique et main a avancé ──────────────── go=false (« Rien à faire »)
#   version en production (sonde publique) ─┬─ lue : automatique et égale au commit → go=false
#                                           └─ muette : automatique → refus ; bouton → suite
#   sinon ───────────────────────────────────────── go=true
#
# Entrées : variables d'environnement posées par le workflow, jamais écrites dans le script
# (EVENT, INPUT_ACTION, INPUT_COMMIT, RUN_COMMIT, FILDEAU_SITE_URL, GH_TOKEN, et celles de
# GitHub). Sorties (GITHUB_OUTPUT) : action, sha (sauf rollback), go. Le résumé du run reçoit le
# titre de l'étape, le commit, la version lue et le motif d'un refus ou d'un « Rien à faire »,
# sans adresse ni secret. Selon l'étape, seuls trois libellés changent : le titre, la version
# lue (en service avant ce déploiement, ou en production avant l'essai) et le « Rien à faire »
# d'une version déjà en production, qui laisse la préproduction intacte (revue, R3).
set -eo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
stage=""
if [ "$#" -eq 2 ] && [ "$1" = --stage ]; then
  stage="$2"
fi
case "$stage" in
  production)
    title="Dev partagé" version_label="Version en service avant"
    already="cette version est déjà en service."
    ;;
  preprod)
    title="Préproduction" version_label="Version en production"
    already="cette version est déjà en production ; la préproduction n'est pas touchée."
    ;;
  *)
    echo "::error::Étape attendue : --stage production ou --stage preprod ; rien n'est fait."
    exit 1
    ;;
esac

note() { printf '%s\n' "$@" | tee -a "$GITHUB_STEP_SUMMARY"; }
if [ "$EVENT" = workflow_run ]; then
  # Mise en ligne automatique (D-078) : jamais deploy-maintenance ni rollback.
  action=deploy auto=true commit="$RUN_COMMIT" origin="automatique, après la CI de main"
else
  action="$INPUT_ACTION" auto=false commit="${INPUT_COMMIT:-$GITHUB_SHA}" origin=bouton
fi
case "$action" in
  deploy | deploy-maintenance | rollback) ;;
  *)
    echo "::error::Action inconnue : rien n'est fait."
    exit 1
    ;;
esac
echo "action=$action" >> "$GITHUB_OUTPUT"
note "### $title : $action ($origin)" ""
if [ "$action" != rollback ]; then
  if ! [[ "$commit" =~ ^[0-9a-f]{40}$ ]]; then
    echo "::error::Commit attendu : 40 caractères hexadécimaux."
    exit 1
  fi
  head="$(gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/main" --jq .object.sha)"
  status="$(gh api "repos/$GITHUB_REPOSITORY/compare/$commit...$head" --jq .status)"
  if [ "$status" != identical ] && [ "$status" != ahead ]; then
    echo "::error::Ce commit n'est pas sur main."
    exit 1
  fi
  # CI Success de GitHub Actions (app 15368), le gate exigé par la protection de main.
  conclusion="$(gh api \
    "repos/$GITHUB_REPOSITORY/commits/$commit/check-runs?check_name=CI%20Success&filter=latest" \
    --jq '[.check_runs[] | select(.app.id == 15368)][0].conclusion // "absent"')"
  if [ "$conclusion" != success ]; then
    echo "::error::CI Success n'est pas vert pour ce commit ($conclusion)."
    exit 1
  fi
  note "- Commit : \`$commit\`, sur main, CI Success vert."
  if [ "$auto" = true ] && [ "$commit" != "$head" ]; then
    # Jamais une version plus ancienne par-dessus une plus récente.
    note "- **Rien à faire** : main a avancé (\`$head\`) ; ce commit plus récent part en ligne après sa propre CI."
    echo "go=false" >> "$GITHUB_OUTPUT"
    exit 0
  fi
  echo "sha=$commit" >> "$GITHUB_OUTPUT"
fi
if before="$(python3 "$here/deploy_probe.py" version 2> "$RUNNER_TEMP/version.err")"; then
  note "- $version_label : \`$before\`."
  if [ "$auto" = true ] && [ "$before" = "$commit" ]; then
    note "- **Rien à faire** : $already"
    echo "go=false" >> "$GITHUB_OUTPUT"
    exit 0
  fi
else
  # Motif : un message fixe du script, sans adresse ; tout autre texte est écarté.
  reason="$(grep -E '^(/healthz : |Adresse du site )' "$RUNNER_TEMP/version.err" | tail -n 1 || true)"
  reason="${reason:-Motif inconnu.}"
  if [ "$auto" = true ]; then
    note "- **Le site n'a pas répondu à GitHub : rien n'est déployé automatiquement.** $reason Runbook, « Déployer »."
    echo "::error::Le site n'a pas répondu avant la mise en ligne : rien n'est déployé."
    exit 1
  fi
  note "- $version_label : inconnue, le site n'a pas répondu à GitHub ; le bouton continue. $reason"
  echo "::warning::Le site n'a pas répondu avant l'opération."
fi
echo "go=true" >> "$GITHUB_OUTPUT"
