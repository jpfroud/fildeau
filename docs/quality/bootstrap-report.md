# Rapport de bootstrap — Fildeau

Mis à jour le 12.12.2026 (clôture de V1, L6). Le tableau ci-dessous est l'état du socle à la fin de L0 (11.12.2026) ; l'état de V1 suit. Les preuves distinguent configuré, exécuté et bloquant.

État de V1 au 12.12.2026 : L0 à L5 fusionnées et déployées sur le dev partagé par le bouton, chacune après une sauvegarde vérifiée ; L6 en PR. Tests : 1478 verts et 21 parcours E2E (couverture 96,76 %) ; CI verte sur chaque PR et sur `main` (runs dans `docs/plans/current.md`). QA GStack de bout en bout sur l'image de `main` : aucun point critique ni élevé. Contrôles de sécurité et leurs preuves : `docs/security/controls.md` (SEC-08 exécuté par la CI planifiée) ; modèle de menaces : `docs/security/threat-model.md` ; critères CA-1 à CA-12 et preuve de conservation des données (CA-10) : `docs/plans/current.md`, section « L6 ». Socle : GStack 1.110.3.0 et Spec Kit 1.5.0 inchangés depuis L0.

| Contrôle | Version / preuve | État |
|---|---|---|
| Starter | AI Production Starter 0.2.1, `main@3ec0a93` ; CI du starter verte sur ce commit ; tests du lanceur 6/6 avec `PYTHONUTF8=1` (1 échec d'encodage sans) | Vérifié |
| Agent et prérequis | Claude Code 2.1.345 (app de bureau, absent du PATH) ; Python 3.11.4 ; Git 2.45.2 ; Node 23.3.0 ; Bun 1.4.2 ; uv 0.5.26 ; Docker Desktop installé mais arrêté | Vérifié (preflight : « claude MISSING » attendu) |
| GStack et routage FR | GStack 1.110.3.0, `garrytan/gstack` `be20e6f` (tag `v1.110.3.0`), installation globale préexistante ; réglages globaux : telemetry off, team_mode true, auto_upgrade true, proactive true, cross_project_learnings true, skill_prefix true | Installé ; skills appelés par leur nom dans des sessions du projet le 11.12.2026 (Spec Kit, `/gstack-plan-eng-review`, `/gstack-review` sur chaque PR) ; routage FR (demandes en français qui ne nomment pas le skill, `docs/engineering/bootstrap.md`) **non testé** |
| Enforcing hooks de l'agent actif | `gstack-team-init required` : `.claude/hooks/check-gstack.cjs` + `PreToolUse` (matcher `Skill\|skill`, `onFailure: block`) ; test isolé : autorisation (0) et refus (2) | Configuré ; en session, les skills se lancent sans blocage (exécution du hook non tracée, refus non observé) |
| Hook contextuel du starter | `enterprise-context.cjs` (`UserPromptSubmit`) ; `test_hook.cjs` OK | Testé hors runtime |
| Spec Kit et constitution | Constitution 1.0.0 générée par `/speckit-constitution` le 11.12.2026 (ratifiée par JP le 11.12.2026) ; specify-cli 1.5.0 (`git+https://github.com/github/spec-kit.git@v1.5.0`, tag → `27337cc`) ; `specify init --here --force --non-interactive --ignore-agent-tools --integration claude --integration-options="--events false" --script sh` ; aucun fichier existant modifié | Installé ; constitution ratifiée |
| Permissions / confidentialité | `.claude/settings.json` : mode default, lectures `.env`, `secrets/`, `.private/`, `*.pem`, `*.key` refusées ; `.local/` ignoré par Git | Configuré, non testé en runtime |
| Validation locale starter | `check_starter.py` OK ; 12/12 tests ; hook OK | Vérifié |
| CI produit et règles distantes | Workflow `CI` : `quality`, `unit-integration`, `e2e`, `security`, `build` et gate `CI Success` ; vert sur `main@942a7f8` (run 48879939912) ; protection de `main` : PR obligatoire, `CI Success` exigé et à jour, administrateurs compris, ni force push ni suppression (preuve API dans `docs/plans/current.md`) | Vérifié |

Limites : le blocage par `check-gstack` ne s'applique qu'aux appels de skills, pas aux écritures ; la barrière de livraison reste la CI et les droits distants. Les réglages globaux GStack touchent aussi les autres projets de JP (décision D-004).
