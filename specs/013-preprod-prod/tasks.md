---

description: "Liste des tâches du lot T4 : préproduction et mise en production"
---

# Tasks: Préproduction et mise en production

**Input**: Design documents from `specs/013-preprod-prod/`

**Prerequisites**: plan.md (revue technique R1 à R11 comprise), spec.md, research.md, data-model.md, contracts/ops-preprod.md, quickstart.md, checklists/

**Tests**: obligatoires (constitution, principe IV) : chaque règle a son test, y compris négatif, écrit avant le code et en échec avant lui. Les tests de `tests/ops` tournent dans le conteneur jetable du lot (Linux) ; ceux des rôles de la base, sur PostgreSQL 18 réel ; les parcours, contre le serveur de test de Django (`live_server`).

**Organization**: tâches groupées par story ; dans chaque story, les tranches suivent l'ordre de la revue (plan, « Worktree parallelization strategy ») : `deploy/`, puis `apps/`, puis le workflow et son script, puis la documentation, chacune testée avant la suivante. « Rn » renvoie à research.md, « revue Rn » au registre des décisions de la revue technique (plan.md), dont les tâches T1 à T11 sont reprises ici (T1 : T006, T007, T032 ; T2 : T009 ; T3 : T008 ; T4 : T010, T011, T036, T037 ; T5 : T019, T020, T021, T027, T028 ; T6 : T015, T016, T029, T030 ; T7 : T017, T018 ; T8 : T022 à T025 ; T9 : T005, T012, T017, T022, T024 ; T10 : T038 ; T11 : T026, T033, T035, T040, T042, T043, T046).

Champs du data-model cités ainsi : `Instance.<champ>` (« Instance »), `Réglages.<clé>` (« Réglages d'une instance »), `Secrets.<clé>` (« Secrets des comptes fictifs »), `Rôles.<rôle>` et `Rôles.Passages` (« Rôles de la base »), `Route.<colonne>`, `Route.digest` et `Route.passed` (« Route d'une mise en ligne »), `RESULT.check` (« Ligne `RESULT` des parcours »).

Contraintes du lot : le chemin actuel de mise en ligne reste intact à chaque fusion jusqu'à la bascule (contrat R9 de la revue : aucune assertion existante modifiée, sauf le chemin du script du plan) ; aucune étape du serveur n'est faite par l'agent (phase 9, pour mémoire) ; aucun hôte, aucune adresse ni aucun nom du client dans Git ; aucun coût engagé.

Analyse de cohérence (`/speckit-analyze`, 19.12.2026, consigne d'autonomie de JP) : 13 constats (1 critique, 3 élevés, 6 moyens, 3 faibles), tous corrigés ici et, sur place, dans plan.md, research.md, data-model.md, contracts/ops-preprod.md et quickstart.md : revue de sécurité dédiée (T050) ; `/speckit-converge` (T048) ; code de l'application sous le rôle d'exécution, et `psql` (T010) ; `push.env` et Caddyfile de la préproduction (T005) ; liste fermée des commandes (T006, T007) ; `seed_demo_worksites` de F5 (T015, T027) ; motif sur la ligne entière (T016) ; verrou de l'hôte (T008) ; tour des modes de la base en préproduction (T040, T052, T054) ; note de relais d'après le quickstart (T052).

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance)
- **[Story]** : US1 à US5 de la spec

## Phase 1: Setup

- [x] T001 Relevés D-078 dans `docs/plans/current.md` (mises en ligne relevées au début du lot suivant) : PR 27 (fusion `2b9f3cc`, run 50452821239) et PR 46 (run 50453688735), d'après le résumé de chaque run (`gh run view`) : déploiement fait ou « Rien à faire », ligne `RESULT`, sonde, version en service ; ni hôte ni adresse
- [x] T002 Relire les points d'appui : `deploy/bin/fildeau.py` (`Ops`, `compose_base`, `compose`, `locked`, `HEALTH_SCRIPT`, `serves`, `wait_healthy`, `rehearse`, `migrate`, `deploy`, `rollback`, `backup`, `restore_test`, `watch_once`, `check_certificate`, `build_parser`, `run_command`), `deploy/bin/deploy_entry.py`, `deploy/server/bootstrap.sh`, `deploy/compose.yaml`, `deploy/caddy/Caddyfile`, `deploy/db-init/`, `.github/workflows/deploy.yml`, `.github/workflows/ci.yml` (jobs `quality`, `unit-integration` et `security`), `tests/ops/{fakes,fake_site,conftest,test_deploy,test_deploy_entry,test_deploy_workflow,test_compose_contract,test_watch}.py`, `apps/accounts/management/commands/seed_demo.py`, `apps/staff/management/commands/seed_demo_staff.py`, `apps/interventions/management/commands/seed_demo_planning.py`, `apps/accounts/two_factor.py`, `apps/core/management/commands/purge_expired.py`, `apps/core/templates/base.html`, `config/settings.py`, `tests/test_boundaries.py`
- [x] T003 Branche `t4-preprod-prod` mise à jour avec `origin/main` par une fusion (jamais de rebase, de reset ni de remisage) : `origin/main` contient F5 (PR 45), qui modifie `deploy/bin/fildeau.py` (`watch`, `notifications-tick`) ; en cas de conflit, garder les deux côtés ; état des PR du lot relu (`gh pr view <n> --json state,mergeStateStatus`)

---

## Phase 2: Foundational (bloque toutes les stories)

**Purpose**: la commande `fildeau` connaît deux instances sans rien changer pour la production : marques, projet Compose, verrou de l'hôte, hôte du contrôle de santé, mode de la base (couloir A de la revue, `deploy/`).

**⚠️ CRITICAL**: aucune story ne commence avant la fin de cette phase.

- [x] T004 Faux serveur à deux instances dans `tests/ops/fakes.py` et `tests/ops/conftest.py` : racines de la production et de la préproduction dans un dossier temporaire, marques, `config/.env` de chaque instance, appels de Compose et de Docker relevés avec leur projet et leur environnement ; aucun test existant modifié
- [x] T005 [P] Variables d'instance de `deploy/compose.yaml`, valeur d'aujourd'hui par défaut (R2 ; data-model.md Réglages.FILDEAU_ROOT, Réglages.FILDEAU_HTTP_PUBLISH, Réglages.FILDEAU_HTTPS_PUBLISH, Réglages.FILDEAU_APP_MEM_LIMIT, Réglages.FILDEAU_DB_MEM_LIMIT, Réglages.FILDEAU_ALLOWED_HOSTS, Réglages.FILDEAU_CSRF_TRUSTED_ORIGINS, Réglages.FILDEAU_DB_RUNTIME_USER, Réglages.FILDEAU_DB_RUNTIME_PASSWORD ; Instance.FILDEAU_DATA_PROTECTED, Instance.Ports de Caddy). Tests dans `tests/ops/test_compose_contract.py` (contrat R9 (a) de la revue) : la fixture `compose` rend chaque variable par sa valeur par défaut, et les assertions existantes, inchangées, vérifient ainsi la production ; nouveaux tests : chaque nouvelle variable a pour défaut la valeur d'aujourd'hui ; avec les valeurs de la préproduction, Caddy publie sur `127.0.0.1:8798` et `127.0.0.1:8799` seulement, limites `768m` et `512m`, hôtes admis `localhost` ; aucun chemin de l'hôte sous `/srv/fildeau/` dans la configuration de la préproduction, montages et `env_file` (`push.env`, écrit en dur aujourd'hui) compris, hors fichiers communs de `deploy/` (chemins relatifs). Job `quality` de `.github/workflows/ci.yml` : `config --quiet` et `caddy validate` aussi avec un `.env` fictif de la préproduction (site `:80`). Empreintes `config --hash` de `app`, `caddy` et `db` comparées sur le poste entre le fichier de `main` et celui de la branche, valeurs de la production (quickstart §1.4) ; résultat noté pour la PR
- [x] T006 Tests d'abord `tests/ops/test_preprod_instance.py` (choix de l'instance ; contracts/ops-preprod.md §Commande `fildeau`) : `--preprod` avec `FICTITIOUS_DATA` admis, sans option avec `PROTECTED_DATA` admis ; marque absente, contraire ou double → `RESULT <commande> failed step=environment`, code 2, aucun appel de Compose ni de Docker ; `COMPOSE_PROJECT_NAME` absente en production et égale à `fildeau-preprod` en préproduction, sinon code 2 (revue R11) ; projet, volume temporaire, filtres Docker, `FILDEAU_ROOT` et `FILDEAU_DATA_PROTECTED` imposés d'après l'instance, jamais lus dans `config/.env` ; production refusée si son `config/.env` définit `FILDEAU_DATA_PROTECTED` ; en préproduction, `offsite-setup`, `monitor-setup`, `watch`, `intake-setup`, `intake-fetch`, `intake-off`, `push-setup`, `notifications-tick` et `restore-test` refusés (code 2) sans rien changer ; liste fermée : chaque commande de `build_parser` classée, admise en préproduction ou propre à la production, une commande non classée refusée en préproduction (code 2), et un test qui échoue tant qu'une commande n'est pas classée (commandes ajoutées par d'autres lots) ; `compose` vise le projet `fildeau-preprod` ; fichiers d'exploitation lus dans la racine de la production pour les deux instances (revue R1)
- [x] T007 Choix de l'instance dans `deploy/bin/fildeau.py` : option globale `--preprod`, racine (`FILDEAU_PREPROD_ROOT` ou `FILDEAU_ROOT`), marque exigée, projet et volume par instance, cohérence de `COMPOSE_PROJECT_NAME`, liste fermée des commandes admises en préproduction ; schéma en commentaire (choix de l'instance et verrous) (data-model.md Instance.Racine, Instance.Option de fildeau, Instance.Fichiers d'exploitation, Instance.Marque, Instance.Projet Compose, Instance.Volume temporaire, Instance.FILDEAU_DATA_PROTECTED, Réglages.COMPOSE_PROJECT_NAME, Réglages.FILDEAU_ROOT) ; T006 vert
- [x] T008 Verrou de l'hôte (revue R4 ; data-model.md, règle « Verrou de l'hôte » de l'Instance) : tests d'abord dans `tests/ops/test_preprod_instance.py` (`deploy`, `rollback`, `reset`, `db-mode`, `check` et `restore-test`, chacune dans l'instance où elle est admise, le prennent en plus du verrou de l'instance ; pris par l'autre instance → code 3, rien n'est fait, et une restauration d'essai de la nuit échoue de même ; libéré après une réussite, un échec ou une interruption ; les autres commandes ne le prennent pas), puis `deploy/bin/fildeau.py` (`/srv/fildeau/state/host-lock`, non bloquant, dans le dossier d'état de la production, même pour la préproduction)
- [x] T009 Hôte du contrôle de santé (revue R2) : tests d'abord dans `tests/ops/test_preprod_instance.py` (`DJANGO_ALLOWED_HOSTS=localhost` → hôte `localhost`, jamais `:80` ; plusieurs noms → le premier ; un seul nom → inchangé, comme aujourd'hui ; application temporaire de la répétition comprise), puis `HEALTH_SCRIPT`, `serves` et `wait_healthy` de `deploy/bin/fildeau.py` : premier nom du `DJANGO_ALLOWED_HOSTS` du conteneur lui-même (data-model.md Réglages.FILDEAU_DOMAIN, Réglages.FILDEAU_ALLOWED_HOSTS)
- [x] T010 SQL des rôles de la base (R6) : tests d'abord `tests/ops/test_db_roles.py` sur PostgreSQL 18 réel, rôles et base tirés au hasard, SQL envoyé à `psql` (15 ou plus, pour `\getenv`) comme sur le serveur (rôle d'exécution : `INSERT` admis, `UPDATE`, `DELETE` et `TRUNCATE` du journal refusés ; propriétaire refusé par les déclencheurs ; SQL rejoué sans effet ; table créée ensuite accessible au rôle d'exécution par les droits par défaut ; retour `protected` → `runtime` → `single`) ; ces tests tournent aussi dans le job `unit-integration` (service PostgreSQL) ; puis le SQL produit par `deploy/bin/fildeau.py`, envoyé à `psql` en `postgres` dans le conteneur `db` du projet, mot de passe lu par `\getenv`, jamais en argument (data-model.md Rôles.fildeau_app, Rôles.fildeau_runtime, Rôles.Déclencheurs). Dans la même base, le code de l'application est lancé avec les identifiants du rôle d'exécution dans chaque mode (FR-018, US4 scénario 1) : écritures des commandes `seed_demo*`, `fictitious_check`, ajout au journal admis et modification refusée en `protected` ; migrations encore admises au propriétaire en `protected` ; application qui marche encore après le retour à `single`. `psql` manque à l'image `fildeau-dev` (relevé le 19.12.2026) : pris dans une image locale dérivée ou dans le conteneur PostgreSQL 18 ; sur le runner du job `unit-integration`, version relevée, installation épinglée s'il manque ; en CI, un `psql` absent fait échouer le test, jamais le sauter
- [x] T011 Mode de la base dans chaque déploiement : tests d'abord `tests/ops/test_db_mode.py` (cohérence de `config/.env` : en `single`, aucune clé `FILDEAU_DB_RUNTIME_*` ; en `runtime` et `protected`, présentes, avec l'utilisateur `fildeau_runtime` ; sinon code 2 ; migrations avec les identifiants du propriétaire passés par leur nom (`-e FILDEAU_DB_USER -e FILDEAU_DB_PASSWORD`), jamais en argument ; étape `roles` après `migrate` en `runtime` et `protected` seulement, dans les deux instances, sans effet si tout y est ; répétition inchangée ; production en `single`, comme aujourd'hui : étapes et appels inchangés), puis `ensure_db_roles` et l'étape `roles` dans `deploy/bin/fildeau.py` (data-model.md Réglages.FILDEAU_DB_MODE, Réglages.FILDEAU_DB_RUNTIME_USER, Réglages.FILDEAU_DB_RUNTIME_PASSWORD, Instance.Mode de la base)
- [x] T012 Contrat R9 (c) de la revue dans `tests/ops/test_deploy.py` : avec les réglages d'aujourd'hui de la production (ni mode, ni `COMPOSE_PROJECT_NAME`), `fildeau` sans `--preprod` fait les mêmes appels (projet `fildeau`, mêmes variables) et les mêmes étapes qu'avant ; `check` et `reset` refusés en production (code 2) ; aucune assertion existante modifiée ; `uv run pytest tests/ops -q` vert

**Checkpoint**: la production se comporte comme avant (tests existants intacts) ; une préproduction marquée est reconnue, isolée par son projet, et ne prend jamais la place de la production.

---

## Phase 3: User Story 1 - Chaque version passe par la préproduction avant la production (Priority: P1) 🎯 MVP

**Goal**: après une fusion, la même image passe en préproduction (déploiement complet, puis parcours essentiels), puis seulement en production ; une préproduction en échec arrête la mise en production.

**Independent Test**: sur le faux serveur et dans le workflow, une version saine passe par la préproduction puis la production avec le même digest ; un parcours en échec arrête le run après la préproduction, production non essayée ; sans la variable, la route est celle d'aujourd'hui.

### Couloir A : `deploy/`

- [x] T013 [US1] Tests d'abord dans `tests/ops/test_preprod_instance.py` (contracts/ops-preprod.md §`deploy` en préproduction) : `fildeau --preprod deploy sha256:<64 hex>` suit `pull`, `services`, `backup`, `rehearsal`, `migrate`, `roles`, `switch` ; `--maintenance` admis à toute heure en préproduction, toujours refusé en production pendant les heures de travail ; sauvegarde locale seulement (`offsite=none`) ; migration incompatible → code 10, rien de changé ; échec du remplacement → version précédente gardée, comme en production ; lignes `RESULT deploy ok <digest> backup=<snapshot> durations=…` et `RESULT rollback ok …`
- [x] T014 [US1] Déploiement et retour arrière de la préproduction dans `deploy/bin/fildeau.py` (contrôle des heures sauté en préproduction, aucune copie hors du serveur ; data-model.md Instance.Copie hors du serveur) ; T013 vert
- [x] T015 [US1] Tests d'abord `tests/ops/test_preprod_check_reset.py` (contracts/ops-preprod.md §Commande `fildeau` et §`reset` : garde-fous ; revue R6) : `check` refusé en production ; lancé dans un conteneur jetable de la version en service, sur le réseau de la préproduction, avec `--base-url http://caddy --host localhost`, secrets des comptes fictifs passés par leur nom (`-e NOM`), jamais en argument ; toutes les lignes `ok …` → `RESULT check ok steps=<n> durations=check=<s>` ; dernière ligne `failed <rôle>:<étape> status=<code>` → `RESULT check failed step=<rôle>:<étape> status=<code>`, code 14 ; sortie inattendue ou contenu de page → `step=inconnue`, rien d'autre imprimé ; commande absente de l'image → code 13 ; `reset` : garde-fous (option, marque `FICTITIOUS_DATA` sans `PROTECTED_DATA`, projet `fildeau-preprod`, version en service) ; étapes 1 à 7 dans l'ordre (`DROP DATABASE … WITH (FORCE)` puis `CREATE DATABASE … OWNER fildeau_app` en `postgres` dans le conteneur `db` du projet ; `migrate` en propriétaire ; rôles ; `seed_demo` avec les secrets de `config/demo.env`, puis `seed_demo_staff`, `seed_demo_planning` et `seed_demo_worksites`, liste comparée par un test aux commandes `seed_demo*` trouvées dans `apps/` ; `app` démarrée et saine) ; échec en cours de route → `RESULT reset failed step=<étape>`, préproduction arrêtée, et `reset` relancé repart de l'étape 1 ; `RESULT reset ok accounts=<n>`
- [x] T016 [US1] `check` et `reset` dans `deploy/bin/fildeau.py` (`CHECK_FAILED = 14`, 13 étant pris par le passage des entretiens du lot F14 ; motifs stricts sur la ligne entière, `ok [a-z]+:[a-z]+` et `failed [a-z]+:[a-z]+ status=([0-9]{3}|[a-z]+)`, aucune liste des étapes ; data-model.md RESULT.check ; Secrets.FILDEAU_DEMO_PASSWORD, Secrets.FILDEAU_DEMO_TOTP_DIRECTION et Secrets.FILDEAU_DEMO_TOTP_BUREAU passés par leur nom aux conteneurs jetables) ; T015 vert
- [x] T017 [US1] Porte SSH : tests d'abord dans `tests/ops/test_deploy_entry.py` (`--preprod` admet `deploy sha256:<64 hex>`, avec ou sans `--maintenance`, `rollback` et `check`, et appelle `fildeau --preprod` ; identifiants du registre lus sur l'entrée standard pour `deploy` et `rollback`, aucun pour `check` ; sans l'option, `check` refusé (code 2, contrat R9 (c)) ; toute autre option refusée ; assertions existantes inchangées), puis `deploy/bin/deploy_entry.py` (data-model.md Instance.Clé SSH de la CI)
- [x] T018 [US1] Seconde clé : tests d'abord `tests/ops/test_bootstrap_keys.py` (la fonction qui écrit `authorized_keys`, lancée par bash sur un fichier temporaire, `bootstrap.sh` chargé sans lancer `main` : `deploy-key --preprod` écrit `restrict,command="/srv/fildeau/bin/deploy-entry --preprod" <clé>` et garde la ligne de la production, et inversement ; format de la clé contrôlé), puis `install_deploy_key`, l'aide et le lancement de `main` dans `deploy/server/bootstrap.sh` (contracts/ops-preprod.md §Porte SSH ; data-model.md Instance.Clé SSH de la CI)

### Couloir B : `apps/`

- [x] T019 [P] [US1] Second facteur des comptes fictifs du bureau : tests d'abord dans `tests/accounts/test_commands.py` (avec `FILDEAU_DEMO_PASSWORD`, `FILDEAU_DEMO_TOTP_DIRECTION` et `FILDEAU_DEMO_TOTP_BUREAU` : mot de passe commun, second facteur de `direction.demo` et `bureau.demo` enrôlé avec ces secrets, code valide accepté ; sans eux : comportement d'aujourd'hui, pour les E2E et le poste ; aucun secret imprimé), puis `apps/accounts/management/commands/seed_demo.py` (data-model.md Secrets.FILDEAU_DEMO_PASSWORD, Secrets.FILDEAU_DEMO_TOTP_DIRECTION, Secrets.FILDEAU_DEMO_TOTP_BUREAU)
- [x] T020 [US1] Tests d'abord `tests/core/test_essential_journeys.py` (`live_server`, données de `seed_demo` avec secrets ; contracts/ops-preprod.md §Commande `manage.py essential_journeys` ; revue R6, R8) : Direction, Bureau et Technicien passent (code à usage unique compris), une ligne `ok <rôle>:<étape>` par étape ; liens de même origine de tous les `<nav>` de l'accueil, sans `tel:`, `mailto:`, ancre ni chemin de déconnexion ; feuilles de style et scripts de chaque page visitée, chacun une seule fois ; Bureau : demande fictive créée puis relue ; Technicien : 403 sur le suivi des interventions ; déconnexion par le formulaire (POST), puis page protégée → connexion ; code refusé → arrêt sur `<rôle>:code`, aucun second envoi (envois comptés) ; mauvais mot de passe → un seul envoi, arrêt sur `<rôle>:connexion` ; lien du menu en erreur → `failed <rôle>:menu status=500` ; premier code saisi au début d'une nouvelle période de 30 s (horloge injectée) ; sortie limitée aux lignes `ok` et `failed` ; codes de sortie 0 et 14
- [x] T021 [US1] Client des parcours `apps/core/journeys.py` (cookies gérés par le client, sécurisés compris, sur HTTP ; jeton CSRF ; liens des `<nav>` ; ressources ; code à usage unique calculé par la bibliothèque déjà utilisée par l'application (pyotp, compteur RFC 6238), sans importer `apps.accounts`, interdit à `core` par `tests/test_boundaries.py` ; comptes lus par `get_user_model()` ; un seul envoi par mot de passe et par code) et commande `apps/core/management/commands/essential_journeys.py` (`--base-url`, `--host`, sortie et codes ; data-model.md RESULT.check, noms d'étapes) ; T020 et `tests/test_boundaries.py` verts

### Couloir C : workflow et script

- [x] T022 [US1] Tests d'abord dans `tests/ops/test_deploy_workflow.py` (revue R3, R7 ; contrat R9 (b)) : les tests de l'étape « plan » visent `scripts/deploy_plan.sh`, assertions inchangées (seul le chemin change) ; nouveaux tests : option `--stage preprod` ou `--stage production`, les contrôles d'aujourd'hui valant pour les deux ; en automatique, à l'étape `preprod`, version de la production lue d'abord par la sonde publique : égale au commit → « Rien à faire », sans toucher à la préproduction ; site muet → refus en automatique, comme aujourd'hui
- [x] T023 [US1] `scripts/deploy_plan.sh` : l'étape « plan » d'aujourd'hui déplacée telle quelle, avec l'option `--stage` et le schéma des étapes et des sorties en commentaire, appelée par l'étape actuelle de `.github/workflows/deploy.yml` (comportement de la production inchangé) ; `shellcheck` du job `quality` de `.github/workflows/ci.yml` étendu à `scripts/deploy_plan.sh` ; T022 vert
- [x] T024 [US1] Tests d'abord dans `tests/ops/test_deploy_workflow.py` et `tests/ops/test_compose_contract.py` (contracts/ops-preprod.md §Workflow `deploy.yml` ; data-model.md Route.Déclenchement, Route.Action, Route.target, Route.PREPROD_ENABLED, Route.Étapes, Route.digest, Route.passed) : entrée `target` (`production` par défaut, `preprod`) ; job `route` sans environnement ni secret : variable absente → job de la production seul, chemin d'aujourd'hui (contrat R9 (b)) ; `target=preprod` sans activation → refus, rien n'est envoyé ; action inconnue refusée ; en automatique, `deploy` seulement ; job `preprod` : environnement `preprod`, réservé à `main`, ses secrets `DEPLOY_*`, concurrence `deploy-dev-partage`, envoie `deploy <digest> [--maintenance]` ou `rollback`, puis `check` après un déploiement ; `passed=true` seulement si les deux lignes `RESULT` sont `ok` ; job `deploy` : part si la préproduction n'est pas sur la route ou a réussi, refuse un digest différent ; commande SSH de la production inchangée (contrat R9 (d)) ; résumé : section « Préproduction » (commit, `RESULT`, `RESULT check`), « Préproduction : non activée », production « non essayée » quand la préproduction échoue, refus ou « Rien à faire » en clair avec l'étape, ni hôte, ni adresse, ni secret
- [x] T025 [US1] Jobs `route`, `preprod`, `deploy` et `tag` dans `.github/workflows/deploy.yml` (actions épinglées par SHA, droits minimaux, entrées et secrets jamais écrits dans les scripts, `scripts/deploy_plan.sh` appelé par les deux jobs ; data-model.md Instance.Environnement GitHub) ; T024 et tous les tests existants du workflow verts

### Documentation

- [x] T026 [US1] `docs/operations/runbook.md`, section « Préproduction : installation et bascule » (FR-021 ; quickstart §4, étapes 1 à 8, avec leurs résultats attendus ; plan, « Rollout ») : hors des heures de travail, heure suisse relevée d'abord ; empreintes de `db` et `caddy` avant et après l'étape `files` ; Docker 28 ou plus, sans `DOCKER_INSECURE_NO_IPTABLES_RAW` ; seconde clé générée sur le poste de JP par la session principale, clé privée dans l'environnement GitHub `preprod` seulement (réservé à `main`, secrets `DEPLOY_*`) ; activation par `PREPROD_ENABLED=true` ; retour en arrière de chaque étape (plan, « Rollout » 3) ; puis « Si la préproduction bloque les mises en ligne » (FR-022 : réparer ; en urgence, avec l'accord de JP, variable effacée le temps d'un déploiement, puis remise, et relevé)

**Checkpoint**: `uv run pytest tests/ops tests/core/test_essential_journeys.py tests/accounts/test_commands.py -q` vert ; US1 testable seule sur le faux serveur et dans le workflow.

---

## Phase 4: User Story 2 - Aucune donnée réelle en préproduction (Priority: P1)

**Goal**: la préproduction a ses dossiers, sa base, ses secrets, ses sauvegardes et son réseau ; elle ne contient que des données fictives et refuse ce qui ferait entrer des données réelles.

**Independent Test**: sur le faux serveur, et avec `bootstrap.sh` lancé dans un dossier temporaire : dossiers, secrets, projet et ports distincts de ceux de la production ; commandes propres à la production refusées ; compte non fictif → déploiement et parcours refusés.

- [x] T027 [US2] Tests d'abord `tests/core/test_fictitious_check.py` (refus si `FILDEAU_DATA_PROTECTED=1`, code 2 ; nombre seulement des comptes dont le nom ne se termine pas par `.demo` ; code 0 s'il n'y en a aucun, 2 sinon ; chaque commande `seed_demo*` de `apps/`, `seed_demo_worksites` comprise, ne crée que des comptes en `.demo`) et, dans `tests/core/test_essential_journeys.py`, refus sans aucune requête HTTP (`FILDEAU_DATA_PROTECTED=1`, compte non fictif, variable absente ; code 2)
- [x] T028 [US2] Règle « compte fictif : nom en `.demo` » dans une seule fonction de `apps/core/journeys.py`, appelée par la nouvelle commande `apps/core/management/commands/fictitious_check.py` et par `apps/core/management/commands/essential_journeys.py` (R8, FR-016) ; T027 vert
- [x] T029 [US2] Tests d'abord dans `tests/ops/test_preprod_instance.py` (étape `fictitious` du déploiement de la préproduction : entre `services` et `backup`, `manage.py fictitious_check` dans la version en service ; compte non fictif → `RESULT deploy failed step=fictitious`, code 2, avant toute sauvegarde, rien de changé ; étape sautée au premier déploiement, aucune version n'étant en service) et dans `tests/ops/test_preprod_check_reset.py` (`check` lance d'abord `fictitious_check` : compte non fictif → `RESULT check failed step=comptes`, code 2, parcours non lancés)
- [x] T030 [US2] Étape `fictitious` et contrôle préalable de `check` dans `deploy/bin/fildeau.py` (contracts/ops-preprod.md §`deploy` en préproduction : ordre) ; T029 vert
- [x] T031 [US2] Tests d'abord `tests/ops/test_bootstrap_preprod.py` (fonctions de `bootstrap.sh preprod` lancées par bash dans un dossier temporaire, script chargé sans lancer `main`, `chown` et `id` remplacés) : dossiers `config/`, `data/` (`postgres`, `media`, `caddy`), `state/` (avec `switch/`), `backups/`, `restore-test/`, sans `bin/` ni `deploy/` (une seule copie, celle de la production) ; marque `FICTITIOUS_DATA`, refus si `PROTECTED_DATA` est présente ; `config/.env` avec les valeurs de la préproduction et des secrets tirés ; mot de passe restic et dépôt local de la préproduction ; `config/demo.env` ; fichiers de secrets en `0600`, jamais régénérés s'ils existent ; aucune minuterie, aucune copie hors du serveur, aucune surveillance ; refus si Docker est plus ancien que 28 ou si `DOCKER_INSECURE_NO_IPTABLES_RAW` est posée (R3, TM-043) ; `RESULT preprod ok` ; étape `files` inchangée (tests existants)
- [x] T032 [US2] Sous-commande `preprod` de `deploy/server/bootstrap.sh`, aide comprise, `shellcheck` vert (data-model.md Instance.Racine, Instance.Marque, Instance.Ports de Caddy, Instance.Site de Caddy, Instance.Minuteries systemd, Instance.Copie hors du serveur, Réglages.FILDEAU_DOMAIN, Réglages.DJANGO_SECRET_KEY, Réglages.POSTGRES_PASSWORD, Réglages.FILDEAU_APP_DB_PASSWORD, Réglages.FILDEAU_ROOT, Réglages.COMPOSE_PROJECT_NAME, Réglages.FILDEAU_HTTP_PUBLISH, Réglages.FILDEAU_HTTPS_PUBLISH, Réglages.FILDEAU_APP_MEM_LIMIT, Réglages.FILDEAU_DB_MEM_LIMIT, Réglages.FILDEAU_ALLOWED_HOSTS, Réglages.FILDEAU_CSRF_TRUSTED_ORIGINS, Réglages.FILDEAU_DB_MODE, Réglages.FILDEAU_DB_RUNTIME_USER, Réglages.FILDEAU_DB_RUNTIME_PASSWORD, Secrets.FILDEAU_DEMO_PASSWORD, Secrets.FILDEAU_DEMO_TOTP_DIRECTION, Secrets.FILDEAU_DEMO_TOTP_BUREAU) ; T031 vert
- [x] T033 [US2] `docs/operations/runbook.md`, sections « Ouvrir la préproduction » (tunnel `ssh -L 8798:127.0.0.1:8798` avec le compte d'administration existant, puis http://localhost:8798 ; compte fictif dont les secrets se lisent sur le serveur, jamais collés dans une conversation ; navigateur qui accepte les cookies sécurisés) et « Remettre la préproduction à neuf » (`fildeau --preprod reset`, à la main seulement ; état après un échec ; reprise) (FR-022, D-247)

**Checkpoint**: contrôles d'isolement verts (SC-005, pour ce qui se vérifie hors du serveur) ; aucune commande de la préproduction ne lit ni n'écrit de données réelles.

---

## Phase 5: User Story 3 - Retour arrière exercé (Priority: P2)

**Goal**: le bouton vise la préproduction seule pour un déploiement ou un retour arrière ; le retour arrière est prêt à être exercé en préproduction, puis en production.

**Independent Test**: sur le faux serveur et dans le workflow, `target=preprod` avec `rollback`, puis `deploy` : chaque fois `RESULT … ok`, production jamais touchée.

- [x] T034 [US3] Tests dans `tests/ops/test_preprod_instance.py` (`fildeau --preprod rollback` : sauvegarde vérifiée d'abord, version précédente, production intacte ; retour vers une version remplacée par une migration incompatible refusé, comme en production) et dans `tests/ops/test_deploy_workflow.py` (bouton `target=preprod` avec `rollback` : job `preprod` seul, sans `check`, job de la production non lancé ; `rollback` avec `target=production` : production seule, quelle que soit la variable ; jamais de retour arrière automatique) ; correctifs éventuels dans `deploy/bin/fildeau.py` ou `.github/workflows/deploy.yml`
- [x] T035 [US3] `docs/operations/runbook.md`, section « Retour arrière » : par le bouton en préproduction (`target=preprod`), puis en production hors des heures de travail par la session principale, preuves de D-071, relevé dans `docs/plans/current.md` ; la mention « à essayer une fois » reste jusqu'au relevé de la session principale (T056)

---

## Phase 6: User Story 4 - Ce qui attend JP est prêt (Priority: P2)

**Goal**: chaque point qui attend un accord, un coût ou un compte de JP a sa procédure prête, avec ce qu'elle protège, son coût estimé et son retour en arrière ; rien n'est engagé.

**Independent Test**: `db-mode` passe en deux temps et revient, sur le faux serveur et sur PostgreSQL réel ; chaque autre point a sa section dans le runbook, avec son coût daté.

- [x] T036 [US4] Tests d'abord dans `tests/ops/test_db_mode.py` (contracts/ops-preprod.md §`db-mode` : contrôles ; revue R5) : passages voisins seulement (`single` ↔ `runtime` ↔ `protected`), `single` → `protected` refusé (code 2) ; préalables (verrous, version en service, sauvegarde vérifiée) ; contrôles de chaque temps (`runtime` : au moins une connexion de `fildeau_runtime` après le remplacement progressif, aucune de `fildeau_app` venant de l'application ; `protected` : modification du journal refusée sous `SET ROLE fildeau_runtime`, deux déclencheurs présents et actifs ; retour : contrôles inversés) ; échec après la réécriture de `config/.env` → ancien fichier remis (remplacement atomique), SQL défait, application remise, `RESULT db-mode failed step=<étape>` ; `RESULT db-mode ok mode=<mode> backup=<snapshot> durations=…` ; dans les deux instances
- [x] T037 [US4] Commande `db-mode` dans `deploy/bin/fildeau.py` (schéma des passages en commentaire ; data-model.md Rôles.Passages, Réglages.FILDEAU_DB_MODE) ; T036 vert
- [x] T038 [US4] Domaine à plusieurs noms pour `watch` et les alertes (revue R10) : tests d'abord dans `tests/ops/test_watch.py` (`FILDEAU_DOMAIN` à deux noms : sonde sur le premier, certificat de chaque nom contrôlé, alerte qui nomme le nom en défaut ; un seul nom : inchangé), puis `watch_once`, `check_certificate` et `alert_lines` de `deploy/bin/fildeau.py`, en gardant les ajouts de F5 (`check_worksites`)
- [x] T039 [P] [US4] Coûts estimés (R10 ; FR-019, SC-008) : prix lus sur les pages publiques du fournisseur, avec leur date, pour le verrouillage des copies (deux options), une instance louée à l'heure pour la restauration sur un serveur temporaire, et le domaine s'il en coûte ; aucun compte ouvert, aucun achat ; une page qui ne permet pas d'estimer est notée pour « Pour JP », avec son adresse ; résultats portés dans `docs/operations/runbook.md` par T040
- [x] T040 [US4] `docs/operations/runbook.md`, procédures « Pour JP » (FR-018, FR-019, FR-024 ; R10) : « Rôles de la base en deux temps » (répétée d'abord en préproduction, quickstart §4, étape 4 ; production, accord de JP, en semaine hors des heures de travail, sauvegarde vérifiée d'abord, `db-mode runtime`, puis un jour plus tard `db-mode protected`, contrôles et retour en arrière de chaque temps ; après une restauration sur un nouveau serveur, installation en `single`, puis chaque temps refait ; migration de données qui toucherait le journal refusée dès la répétition de la préproduction : repasser en `runtime`, déployer, revenir en `protected`, avec l'accord de JP pour la production) ; « Domaine du client » (deux noms dans `FILDEAU_DOMAIN`, `FILDEAU_CSRF_TRUSTED_ORIGINS` explicite, Caddy recréé hors des heures de travail, certificat du nouveau nom vérifié avant de l'annoncer, ancien nom gardé jusqu'à ce que JP le retire, secret `DEPLOY_DOMAIN` changé dans `dev-partage` et `preprod`, notifications des téléphones à réactiver) ; « Verrouillage des copies » (deux options : ce que chacune protège, effets sur `forget`, `prune` et les sauvegardes de la nuit, essai, coût daté) ; « Restauration sur un serveur temporaire » (création, restauration depuis la copie hors du serveur, vérification, chronométrage, suppression, coût daté) ; « Approbation de la production » (réglage de l'environnement `dev-partage` ; la préproduction n'attend jamais ; comportement du groupe de concurrence à vérifier ce jour-là) ; « Serveur plus grand » (seulement si la mémoire relevée l'exige, coût)
- [x] T041 [US4] `docs/security/controls.md` : EXC-01 (procédure prête, journal protégé en préproduction dès l'installation, production en attente de l'accord de JP, date de réexamen), preuves des contrôles de la préproduction (marques, isolement, verrou de l'hôte, rôles de la base) avec les tests qui les portent, points de D-063

---

## Phase 7: User Story 5 - Liste de l'effacement de la nuit à jour (Priority: P3)

**Goal**: le runbook dit tout ce que la purge de nuit efface, bons reçus de F3 compris.

**Independent Test**: la liste du runbook correspond au code de `purge_expired` et des crochets `purge_expired()` des applications.

- [x] T042 [US5] `docs/operations/runbook.md`, section « Effacement de la nuit » (FR-023) : relue contre `apps/core/management/commands/purge_expired.py` et les crochets `purge_expired()` de `apps/intake/apps.py` (bons classés sans suite depuis plus de 90 jours, avec leurs fichiers ; fichiers restés sans bon), `apps/notifications/apps.py` et `apps/staff/apps.py`, et tout autre crochet trouvé dans `apps/` ; pour chacun, la durée et la ligne du journal qui en donne le nombre

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: documents de référence, contrôles avant l'envoi, revue, PR, note de relais et compte rendu.

- [x] T043 [P] `docs/adr/0007-preproduction.md` : contexte (D-116, D-078, ADR-0004, ADR-0005), décision (seconde instance Compose sur le même serveur, mise en ligne en deux étapes, rôles de la base en deux temps), options écartées (serveur séparé, domaine public, une seule clé), conséquences, écart au principe V et décision de JP attendue
- [x] T044 [P] `docs/project/decisions.md` : D-240 à D-249 d'après la correspondance de research.md (« Correspondances : décisions et menaces »), chacune « proposé (agent), à valider au premier usage » ; D-116 (préproduction outillée, bascule par la session principale) ; renvois de D-070 et d'EXC-01
- [x] T045 [P] `docs/security/threat-model.md` : TM-040 à TM-044 (menace, contrôles, tests qui les portent, risque résiduel), d'après research.md (« Correspondances : décisions et menaces »)
- [x] T046 [P] `docs/architecture/overview.md` (deux instances, mise en ligne en deux étapes, rôles de la base) et `specs/001-v1-intervention-complete/contracts/ops.md` (`--preprod`, `check`, `reset`, `db-mode`, verrou de l'hôte, `CHECK_FAILED = 14` (13 pris par le lot F14, voir « Convergence »), hôte du contrôle de santé ; renvoi à `specs/013-preprod-prod/contracts/ops-preprod.md`)
- [x] T047 `docs/plans/backlog.md` (section T4 : fait, en attente de la session principale, en attente de JP) et `docs/plans/current.md` (état du lot, étapes du serveur à faire, « Pour JP »)
- [x] T048 `/speckit-converge` d'abord (constitution, cycle de développement) : travail restant ajouté à la fin de ce fichier et fait ; puis validation locale (quickstart §1), dans le conteneur jetable du lot : `uv run pytest tests/ops -q`, `tests/ops/test_db_roles.py` sur PostgreSQL 18, `tests/core/test_essential_journeys.py`, empreintes Compose (T005), `uv run ruff check`, `uv run ruff format --check`, `uv run bandit -c pyproject.toml -r apps config scripts/smoke_image.py` (commande du job `security`), `shellcheck deploy/db-init/*.sh deploy/server/*.sh scripts/deploy_plan.sh`, `uv run pytest -m "not e2e"`, puis les E2E (`uv run pytest tests/e2e -m e2e`, image aux polices de la CI), car `seed_demo` change ; `PYTHONUTF8=1 python -I -m unittest discover -s tests/starter` ; tout est relevé dans `docs/plans/current.md`
- [x] T049 Avant le premier envoi : branche mise à jour avec `origin/main` (fusion, garder les deux côtés), contrôles rapides de T048 relancés ; Gitleaks sur un clone nu de la branche (tous ses commits) ; recherche, dans le diff, d'hôte, d'adresse IP ou de nom du client (aucun) ; `git add` limité aux fichiers du lot (`specs/013-preprod-prod/`, `deploy/`, `scripts/deploy_plan.sh`, `.github/workflows/`, `apps/core/`, `apps/accounts/management/commands/seed_demo.py`, `tests/`, `docs/`)
- [x] T050 Revue de sécurité dédiée (constitution : droits de la base, secrets, clés SSH, ports, isolement des données ; TM-040 à TM-044), par un agent en lecture seule distinct de l'auteur ; constats corrigés avec leurs tests ; puis revue GStack du diff de la branche (`/gstack-review`, en ligne) ; constats corrigés, puis revus ; résultats portés dans la PR et dans `docs/plans/current.md`
- [x] T051 Envoi et PR vers `main` (résumé, tests lancés, empreintes Compose, contrat R9, étapes du serveur en attente, « Pour JP ») ; CodeQL relu ; fusion automatique armée (`gh pr merge --auto --merge`) après une revue propre, branche à jour avec `main` (D-078, `docs/plans/current.md`) ; état de la PR relu à chaque tranche suivante, branche mise à jour si elle est en retard
- [x] T052 Note de relais `fildeau-T4-preprod.md` dans le dossier de notes partagé (hors du dépôt) : étapes du serveur du quickstart §4 (étapes 1 à 11, qui détaillent le « Rollout » 2.1 à 2.8 du plan : isolement, tunnel, tour des modes de la base et échec provoqué compris) avec les commandes de `docs/operations/runbook.md`, les résultats attendus, les contrôles et le retour en arrière de chacune, hors des heures de travail (heure suisse relevée d'abord), sans secret ; message court à la session principale (jalon « étape serveur »)
- [x] T053 Compte rendu final avec « Pour JP » (FR-020, une question oui ou non par point : domaine du client ; rôle de la base en deux temps sur la production, qui lève EXC-01, sinon EXC-01 à approuver avec une date de réexamen ; verrouillage des copies ; serveur temporaire ; mise en ligne automatique après la mise en production, ou approbation de la production, avec la note sur le groupe de concurrence ; serveur plus grand si la mémoire l'exige) ; `docs/plans/current.md` à jour ; message à la session principale (jalon « T4 attend JP » ou « lot fini »)

---

## Phase 9: Étapes du serveur (session principale, pour mémoire)

Faites par la session principale, hors des heures de travail, d'après le runbook et la note de relais ; l'agent ne les coche pas. Elles portent l'acceptation de US1 (scénario 7) et de US3 (scénario 2), de SC-001 à SC-006, de FR-007 et de FR-017, ainsi que la part « en préproduction » du test de US4 (FR-018).

- [ ] T054 Étape `files` avec empreintes comparées, `bootstrap.sh preprod`, premier déploiement, `reset`, `check`, tour des modes de la base (US4), contrôles d'isolement et tunnel (quickstart §4, étapes 1 à 6 ; `docs/operations/runbook.md`)
- [ ] T055 Seconde clé et environnement `preprod`, `PREPROD_ENABLED=true`, puis aussitôt essais `target=preprod` (`deploy`, `rollback`, `deploy` ; variable effacée en cas d'échec), échec provoqué (quickstart §4, étapes 7 à 9 ; `docs/operations/runbook.md`)
- [ ] T056 Retour arrière exercé en production, mémoire relevée, relevés dans `docs/plans/current.md` (quickstart §4, étapes 10 et 11)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)** : aucune dépendance ; T003 avant toute modification de `deploy/bin/fildeau.py`.
- **Foundational (Phase 2)** : après le Setup ; bloque toutes les stories. T004 d'abord, T005 en parallèle ; puis T006 → T007 → T008 → T009 → T010 → T011 → T012 (même fichier `deploy/bin/fildeau.py`).
- **US1 (Phase 3)** : après la phase 2. Couloir A (T013 à T018), puis couloir B (T019 à T021 ; T019 peut partir en parallèle du couloir A), puis couloir C (T022 à T025, après le contrat de `check` et de la porte : T016, T017), puis T026.
- **US2 (Phase 4)** : après la phase 2 ; T027 et T028 après T020 et T021 (même client, même fichier de tests) ; T029 et T030 après T013 à T016 (étapes du déploiement et de `check`) ; T031 et T032 après T018 (même `bootstrap.sh`).
- **US3 (Phase 5)** : après US1 (déploiement de la préproduction et workflow).
- **US4 (Phase 6)** : T036 et T037 après T010 et T011 ; T038 après T003 seulement ; T039 à tout moment ; T040 après T037 et T039 ; T041 après T040.
- **US5 (Phase 7)** : indépendante (documentation seule).
- **Polish (Phase 8)** : après les stories ; T043 à T046 en parallèle ; puis T047 → T048 → T049 → T050 → T051 → T052 → T053.
- **Étapes du serveur (Phase 9)** : après la fusion de la PR, par la session principale.

### User Story Dependencies

- **US1 (P1)** : après la phase 2 ; aucune autre story.
- **US2 (P1)** : après la phase 2 ; ajoute une étape au déploiement et des refus aux parcours d'US1 ; l'installation (`bootstrap.sh preprod`) et les refus se testent seuls.
- **US3 (P2)** : s'appuie sur US1.
- **US4 (P2)** : s'appuie sur la phase 2 (rôles de la base) ; indépendante d'US1 à US3.
- **US5 (P3)** : indépendante.

### Within Each User Story

- Tests écrits d'abord, en échec avant le code.
- `deploy/`, puis `apps/`, puis workflow et script, puis documentation (ordre de la revue).
- Story terminée et testée avant la suivante.

### Parallel Opportunities

- Phase 2 : T005 en parallèle de T004 et du reste (fichiers différents).
- US1 : T019 (`apps/accounts`) en parallèle du couloir A ; T020 et T021 (`apps/core`) ne touchent pas `deploy/`.
- US4 : T039 en parallèle de tout ; T038 touche aussi `deploy/bin/fildeau.py`, donc pas en même temps que T037.
- US5 : T042 à tout moment, hors des autres modifications du runbook.
- Polish : T043, T044, T045 et T046 en parallèle.

---

## Parallel Example: User Story 1

```bash
# Couloir B pendant le couloir A (fichiers différents) :
Task: "T019 Second facteur des comptes fictifs du bureau (seed_demo)"
Task: "T020 Tests d'abord tests/core/test_essential_journeys.py"

# Couloir A, dans l'ordre (même fichier deploy/bin/fildeau.py) :
Task: "T013 → T014 → T015 → T016"
```

## Parallel Example: Polish

```bash
Task: "T043 ADR-0007"
Task: "T044 D-240 à D-249"
Task: "T045 TM-040 à TM-044"
Task: "T046 overview et ops.md"
```

---

## Implementation Strategy

### MVP First (US1 et US2)

1. Phase 1 : relevés, lecture, branche à jour.
2. Phase 2 : instances, verrous, santé, rôles ; la production reste identique (contrat R9).
3. US1, puis US2 : les deux stories P1 forment ensemble le minimum utile ; une préproduction sans ses garde-fous ne doit pas être activée.
4. **STOP and VALIDATE** : `uv run pytest tests/ops tests/core tests/accounts -q`, contrat R9 vert.

### Incremental Delivery

1. Une seule PR pour le lot : le code reste inerte jusqu'à la bascule (variable absente, fichiers du serveur inchangés avant l'étape `files`), et chaque fusion d'un autre lot garde le chemin d'aujourd'hui.
2. US3, US4 et US5 complètent la même PR (tests, procédures, documentation).
3. Après la fusion : relevé D-078 de la mise en ligne au début du lot suivant ; étapes du serveur par la session principale (phase 9).

### Parallel Team Strategy

Une seule session de lot, dans un seul dossier (plan, « Worktree parallelization strategy ») : couloirs A, B et C exécutés en séquence, chaque tranche testée avant la suivante.

---

## Notes

- [P] = fichiers différents, sans dépendance ; [Story] relie la tâche à sa story.
- Vérifier que chaque test échoue avant d'écrire le code ; un commit par tâche ou par groupe logique, jamais `git add -A`.
- Aucune assertion existante modifiée, sauf le chemin du script du plan (contrat R9) ; aucun test désactivé, aucun seuil abaissé.
- Aucune commande destructrice hors des fichiers temporaires des tests ; les données réelles ne sont jamais lues ni affichées.
- Si une revue ou un test change une exigence, mettre à jour la spec, le plan ou le contrat dans la même PR.

---

## Convergence : écarts de l'implémentation (consignés)

Choix faits pendant l'implémentation, proposés par l'agent, à valider au premier usage (consigne d'autonomie de JP, 18.12.2026) :

- **Code 14 pour le contrôle** (`CHECK_FAILED`) : le code 13 a été pris par le passage des entretiens du lot F14 (`RECURRING_FAILED`), fusionné et en ligne avant ce lot. `fildeau check`, `db-mode` et `manage.py essential_journeys` sortent en 14 ; contrat et tâches suivent.
- **Seule assertion existante modifiée, hors du chemin du script du plan** : la condition du job `deploy` (`tests/ops/test_compose_contract.py`). La condition d'avant y reste entière et exacte, dans chacun des trois jobs qui touchent au serveur (`route`, `preprod`, `deploy`) ; la route et la réussite de la préproduction s'y ajoutent devant. Une égalité de chaînes ne pouvait pas survivre au `needs` du job `deploy` : un job qui attend un job sauté est sauté, sauf avec `!cancelled()`.
- **Étapes « image » et « serveur » du job `preprod`** : recopiées à l'identique de la production, et un test exige l'identité (`if`, `env`, `run`). Un script commun aurait changé l'étape de la production, que le contrat R9 (d) garde telle quelle jusqu'à la bascule. Les parcours (`check`) et la ligne « Production : non essayée » sont des étapes propres à la préproduction.
- **Liens visités par les parcours** : tous les `<nav>` de l'accueil (menu, barre du haut, onglets du téléphone et ceux de la page), pas seulement trois ; feuilles de style et scripts une fois par rôle ; motifs d'échec `refuse`, `absent`, `injoignable` et `redirections` (contrat, `essential_journeys`).
- **Second facteur des comptes fictifs** : codes calculés avec pyotp, déjà utilisé par l'application ; secret d'au moins 16 octets en base 32 ; enrôlement journalisé (« données de démonstration »), sans le secret ; un réenrôlement garde le dernier pas utilisé, donc un code déjà servi reste refusé ; chaque variable `FILDEAU_DEMO_TOTP_*` est indépendante.
- **Contrôle de Docker de `bootstrap.sh preprod`** : lecture de l'environnement du démon sans tube (`grep -q … < <(…)`) ; avec `pipefail`, un tube pouvait laisser passer `DOCKER_INSECURE_NO_IPTABLES_RAW` (signalé par une version récente de ShellCheck, SC2337).
- **ADR numérotée 0007** : ADR-0006 a été prise par le lot F3 (`docs/adr/0006-releve-des-bons-et-lecture-isolee.md`), fusionné avant ce lot ; plan et tâches renvoient à `docs/adr/0007-preproduction.md`.
- **Ordre de la bascule** : le job `route` refuse `target=preprod` sans `PREPROD_ENABLED=true` (contrat, plan l. 99, tests), alors que le « Rollout » mettait les essais du bouton avant l'activation. Les essais viennent donc juste après l'activation, variable effacée aussitôt en cas d'échec (plan « Rollout », quickstart §4 étape 8, runbook). Une fusion pendant l'essai passerait aussi par la préproduction ; en échec, la production n'est pas touchée et la version attend le run suivant.
- **Domaine du client à deux noms** (procédure du runbook) : Caddy refuse deux adresses séparées par une virgule seule, et l'application lit la liste de ses noms à la virgule ; d'où « virgule et espace » dans `FILDEAU_DOMAIN`, `FILDEAU_CSRF_TRUSTED_ORIGINS` explicite (sa valeur par défaut ne prend que `FILDEAU_DOMAIN` entier), et `caddy validate` avant de recréer Caddy.
- **Moments du contrôle des comptes fictifs** : avant chaque déploiement de la préproduction (avant sa sauvegarde), avant ses parcours et à chaque remise à neuf ; pas avant une sauvegarde ou un retour arrière lancés seuls. Limite connue : des données réelles importées à la main entre deux déploiements iraient dans une sauvegarde locale de la préproduction lancée seule, sur le même serveur que celles de la production ; le déploiement suivant les refuse (interdit écrit au runbook).

## Revue de sécurité dédiée (T050, 19.12.2026) : constats corrigés

Agent en lecture seule, distinct de l'auteur : aucun constat critique ni élevé ; 1 moyen, 6 faibles (dont 2 hypothétiques), des points à arbitrer. Corrections avec leurs tests, contrôlées en local (tests d'exploitation, rôles de la base sur PostgreSQL 18) :

- [x] T057 Moyen : `fildeau compose` refuse toute option avant la sous-commande (`-p`, `-f`, `--env-file`, `--project-directory`, `--`), qui viserait un autre projet ou d'autres réglages (second PostgreSQL sur les données réelles, production recréée avec les réglages de la préproduction) ; `deploy/bin/fildeau.py` (`refused_compose`), `tests/ops/test_compose_guard.py`
- [x] T058 Faible : montages de l'hôte des conteneurs du projet contrôlés avant tout démarrage ou `reset` (source dans la racine de l'instance ou dans `deploy/`, comparée dossier par dossier ; source absente ou relative : refus) ; `deploy/bin/fildeau.py` (`check_no_docker_volume`, `own_mount`), `tests/ops/test_preprod_instance.py`, `tests/ops/test_deploy.py`
- [x] T059 Faible : ports de la préproduction contrôlés par chaque commande (`127.0.0.1:<port>`, sinon `step=environment`, code 2) ; `check_instance`, `tests/ops/test_preprod_instance.py`
- [x] T060 Faible, à vérifier avant l'étape 7 : `deploy-key` refuse sans rien écrire une ligne non reconnue ou en double (fin de ligne Windows, commentaire de deux mots, autre clé), au lieu de l'écarter sans bruit ; `deploy/server/bootstrap.sh`, `tests/ops/test_bootstrap_keys.py`, runbook (étape 7)
- [x] T061 Faible : verrou de l'hôte : détenteur (instance, commande, heure) écrit dans le fichier pendant l'opération et repris au journal ; `restore-test` (minuterie de la nuit) attend chaque verrou 30 minutes au plus, puis code 3 et alerte ; réponse à une clé de la préproduction abusée (runbook, « Incidents ») ; `tests/ops/test_preprod_instance.py`
- [x] T062 Faible, hypothétique : `deploy-entry` transmet un environnement fixe (chemin, `HOME`, `USER`, `LOGNAME`, `LANG=C.UTF-8`, configuration Docker), jamais celui de la session SSH ; `deploy/bin/deploy_entry.py`, `tests/ops/test_deploy_entry.py`
- [x] T063 Faible, hypothétique : étape `roles` : message fixe, sans la sortie de psql (une erreur pourrait recopier une partie de l'empreinte) ; `tests/ops/test_db_mode.py`
- [x] T064 Points arbitrés : `PREPROD_ENABLED` autre que `true`, `false` ou vide refusée, rien n'est fait (`.github/workflows/deploy.yml`, `tests/ops/test_deploy_workflow.py`) ; mode réplique (`SET session_replication_role`) refusé aux deux rôles, testé sur PostgreSQL 18 (`tests/ops/test_db_roles.py`) ; ordre des verrous corrigé dans le schéma du plan (hôte, puis instance) ; restes inscrits dans TM-041 (marques : contre l'erreur, pas contre un compte `deploy` compromis), TM-042 (verrou commun tenu par une clé volée), TM-043 (Docker contrôlé à l'installation seulement, contrôle refait après une mise à jour) et dans le runbook (comptage des réglages d'instance avant l'étape `files`)

Non fait, consigné : `check` ne dit pas quel digest il a essayé. Le verrou de l'hôte et le groupe de concurrence de GitHub couvrent les mises en ligne automatiques ; seul un déploiement lancé à la main sur la préproduction dans les secondes entre son `deploy` et son `check` ferait porter les parcours sur une autre version, et le runbook ne lance rien à la main pendant une mise en ligne. Journal : le rôle d'exécution peut toujours ajouter une entrée (choix de conception, les déclencheurs couvrent la modification et l'effacement).

## Phase 10: Convergence

- [x] T065 Aligner le cas limite « Opération déjà en cours sur le serveur » de `specs/013-preprod-prod/spec.md` sur le comportement revu (la restauration d'essai attend 30 minutes au plus, puis échoue avec le code 3, alerte et se refait) per spec Edge Cases, T061 (contradicts)
- [x] T066 Mettre à jour D-243 dans `docs/project/decisions.md` (`true` active ; absente, vide ou `false` : chemin d'avant ; toute autre valeur : refus, rien n'est fait) per plan: D-243, T064 (partial)
- [x] T067 Porter dans `docs/plans/current.md` la revue de sécurité dédiée, ses corrections (T057 à T064) et les tests relancés après elles per T047, T048 (partial)

## Phase 11: Correctif après l'installation du 19.12.2026 (D-320)

Étape 3 du runbook en échec sur le serveur : premier déploiement de la préproduction, base neuve en `protected`, `RESULT deploy failed step=backup`, code 6 (rôle d'exécution absent) ; puis `fildeau --preprod compose stop` refusé. Petite PR séparée, partie de `main`.

- [x] T068 Reproduire le premier déploiement sur une base neuve en `protected`, rôle d'exécution absent : serveur simulé qui refuse la connexion comme PostgreSQL (`tests/ops/fakes.py`) ; `test_first_protected_deploy_on_a_new_database` échoue sur le code d'avant avec la ligne du serveur (`step=backup`, code 6), et sa garde `test_without_the_fix_the_deploy_fails_like_the_server` : empreintes remises sous le rôle d'exécution, même étape et même code que sur le serveur (`tests/ops/test_db_mode.py`) per D-320
- [x] T069 Empreintes de la vraie base en propriétaire des tables, identifiants passés par leur nom, appel inchangé en `single` (`owner_credentials`, `fingerprint` et `migrate` dans `deploy/bin/fildeau.py`) ; `test_single_fingerprints_are_unchanged`, `test_fingerprints_connect_as_the_owner_passed_by_name` per D-320
- [x] T070 `fildeau compose` sans version en service : `stop`, `ps` et `logs` seulement, référence d'image factice, le reste refusé dans les deux instances (`deploy/bin/fildeau.py`, `tests/ops/test_compose_guard.py`) per D-320
- [x] T071 Documentation : runbook (« Préproduction : installation et bascule », étapes 2, 3 et 5 ; « Rôles de la base en deux temps »), `quickstart.md` (étapes 4 et 5, arguments factices d'`offsite-setup`), `contracts/ops-preprod.md`, `data-model.md`, `plan.md`, D-320 (`docs/project/decisions.md`)
- [x] T072 Relevé de l'installation du 19.12.2026 (étapes 0 à 3, par la session principale) et de la mise en ligne de la PR 51 dans `docs/plans/current.md`
- [x] T073 Revue GStack du diff (`/gstack-review`), propre avant la PR (deux constats informatifs, corrigés dans 034d080) ; PR, puis fusion automatique (D-078)
