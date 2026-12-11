# Rapport de bootstrap — Fildeau

Mis à jour le 11.12.2026. Aucun produit, aucune CI applicative, aucune protection distante vérifiée. Les preuves ci-dessous distinguent configuré, exécuté et bloquant.

| Contrôle | Version / preuve | État |
|---|---|---|
| Starter | AI Production Starter 0.2.1, `main@3ec0a93` ; CI du starter verte sur ce commit ; tests du lanceur 6/6 avec `PYTHONUTF8=1` (1 échec d'encodage sans) | Vérifié |
| Agent et prérequis | Claude Code 2.1.345 (app de bureau, absent du PATH) ; Python 3.11.4 ; Git 2.45.2 ; Node 23.3.0 ; Bun 1.4.2 ; uv 0.5.26 ; Docker Desktop installé mais arrêté | Vérifié (preflight : « claude MISSING » attendu) |
| GStack et routage FR | GStack 1.110.3.0, `garrytan/gstack` `be20e6f` (tag `v1.110.3.0`), installation globale préexistante ; réglages globaux : telemetry off, team_mode true, auto_upgrade true, proactive true, cross_project_learnings true, skill_prefix true | Installé ; routage FR **non testé** dans une session du projet |
| Enforcing hooks de l'agent actif | `gstack-team-init required` : `.claude/hooks/check-gstack.cjs` + `PreToolUse` (matcher `Skill|skill`, `onFailure: block`) ; test isolé : autorisation (0) et refus (2) | Configuré, testé hors runtime ; **à vérifier dans une session ouverte sur le projet** |
| Hook contextuel du starter | `enterprise-context.cjs` (`UserPromptSubmit`) ; `test_hook.cjs` OK | Testé hors runtime |
| Spec Kit et constitution | Constitution 1.0.0 générée par `/speckit-constitution` le 11.12.2026 (non ratifiée : accord de JP attendu) ; specify-cli 1.5.0 (`git+https://github.com/github/spec-kit.git@v1.5.0`, tag → `27337cc`) ; `specify init --here --force --non-interactive --ignore-agent-tools --integration claude --integration-options="--events false" --script sh` ; aucun fichier existant modifié | Installé ; constitution générée, à ratifier |
| Permissions / confidentialité | `.claude/settings.json` : mode default, lectures `.env`, `secrets/`, `.private/`, `*.pem`, `*.key` refusées ; `.local/` ignoré par Git | Configuré, non testé en runtime |
| Validation locale starter | `check_starter.py` OK ; 12/12 tests ; hook OK | Vérifié |
| CI produit et règles distantes | Produit non développé | Non applicable |

Limites : le blocage par `check-gstack` ne s'applique qu'aux appels de skills, pas aux écritures ; la barrière de livraison reste la CI et les droits distants. Les réglages globaux GStack touchent aussi les autres projets de JP (décision D-004).
