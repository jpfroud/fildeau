# Implementation Plan: Préproduction et mise en production

**Branch**: `t4-preprod-prod` (dossier `specs/013-preprod-prod/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/013-preprod-prod/spec.md` (clarifiée le 19.12.2026, cinq choix).

## Summary

Chaque version passe d'abord par une préproduction installée sur le même serveur, puis la même image (même digest) part en production. La préproduction est une seconde instance Compose (`/srv/fildeau-preprod`, projet `fildeau-preprod`) : sa base, ses fichiers, ses sauvegardes, ses secrets et son réseau, des données fictives seulement, un Caddy en HTTP joignable sur l'interface locale du serveur, par un tunnel SSH. La même commande `fildeau` la déploie, avec l'option `--preprod`, et la même procédure : sauvegarde vérifiée, répétition, migration, remplacement progressif. Puis la commande Django `essential_journeys`, livrée dans l'image, parcourt l'application par le vrai proxy, pour chaque rôle. Le workflow `deploy.yml` gagne un job de préproduction, avec sa propre clé SSH limitée à la préproduction, avant le job de la production. Le tout s'active par la variable du dépôt `PREPROD_ENABLED`, que la session principale pose à la bascule. Avant elle, rien ne change. Le rôle de base en deux temps (D-070, EXC-01) est outillé : la préproduction l'utilise dès son installation, et la production l'attend, avec sa procédure, jusqu'à l'accord de JP.

## Technical Context

**Language/Version**: Python 3.14 (application, image de la CI) ; Python 3.12 ou plus récent, bibliothèque standard seulement, pour les commandes du serveur (`deploy/bin/fildeau.py`, `deploy/bin/deploy_entry.py`) ; Bash (`deploy/server/bootstrap.sh`) ; YAML de GitHub Actions.

**Primary Dependencies**: Django 5.2, gunicorn, PostgreSQL 18, Caddy 2.11, Docker Compose 2.24 ou plus récent sur le serveur (`deploy/server/bootstrap.sh`, `compose_supports_optional_env_file`), restic. Aucune nouvelle dépendance.

**Storage**: une base PostgreSQL et un dossier de fichiers par instance, montages de l'hôte (jamais de volume Docker pour les données) ; dépôt restic local par instance ; copie hors du serveur pour la production seulement.

**Testing**: pytest (`tests/ops` pour les commandes du serveur, avec le faux serveur `tests/ops/fakes.py` ; tests de l'application avec PostgreSQL réel) ; un test d'intégration lance `essential_journeys` contre le serveur de test de Django (`live_server`) ; le job `quality` valide déjà `compose.yaml` et le Caddyfile avec Docker ; essais réels sur Docker local (empreintes Compose, Caddy, rôles de base).

**Target Platform**: le VPS du dev partagé (Linux, Docker), sans nouveau serveur ; GitHub Actions (`ubuntu-24.04`).

**Project Type**: exploitation d'une application web (monolithe Django) : outillage du serveur, CI/CD, une commande de l'application.

**Performance Goals**: la préproduction ajoute au plus 5 minutes entre la fin de la CI de `main` et la mise en production (SC-004) ; les parcours essentiels durent moins d'une minute.

**Constraints**: aucune coupure de la production (D-071) ; la configuration effective des services `db` et `caddy` de la production ne change pas (sinon recréation hors des heures de travail) ; chemin actuel intact jusqu'à la bascule ; aucun détail du serveur dans Git ni dans le journal public ; mémoire : la production en plein remplacement et la préproduction au repos laissent au moins 1 Go au système (FR-007).

**Scale/Scope**: deux instances sur un serveur ; trois rôles parcourus ; une dizaine d'utilisateurs en production.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères du backlog T4 repris en scénarios ; chaque exigence a son test ou sa preuve (quickstart.md). | OK |
| II. Simplicité et réversibilité | Même serveur, même fichier Compose, même commande ; aucune nouvelle infrastructure ; tout s'active ou se désactive par une variable du dépôt ; ADR-0007 pour le choix structurant. | OK |
| III. Sécurité et confidentialité | Données fictives seulement, marques d'instance, interface locale seulement, seconde clé limitée à la préproduction, secrets tirés sur le serveur ; menaces TM-040 à TM-044. HTTPS : la préproduction n'a pas de site public ; on y entre par un tunnel SSH, qui chiffre tout le trajet jusqu'au serveur, et HTTP n'y circule que sur l'interface locale. | OK |
| IV. Tests et CI | Tests du faux serveur, du contrat Compose (production inchangée), du workflow, de la porte SSH, des rôles de base sur PostgreSQL réel et des parcours contre un serveur de test. | OK |
| V. Chaîne de production sûre | Même artefact en préproduction et en production (digest comparé, attestation vérifiée deux fois). « Pas de déploiement automatique en production » : voir Complexity Tracking. | Écart justifié |
| VI. Exploitation et durabilité | Préproduction avant la production (enfin en place), retour arrière exercé, sauvegarde vérifiée avant chaque déploiement des deux instances, aucune remise à zéro de la production, migrations inchangées. | OK |
| VII. Responsabilité humaine | Domaine, EXC-01, D-063, rôle de base en production, coûts et promotion automatique : préparés, listés « Pour JP », jamais faits par l'agent. | OK |
| VIII. Preuves | Résumé du run avec les lignes `RESULT` des deux instances, relevés dans `docs/plans/current.md`. | OK |

Re-check après la phase 1 : inchangé (aucune nouvelle dépendance, aucun nouveau service public, aucune donnée réelle hors de la production).

## Design

### Instances (research.md R1, R2 ; data-model.md)

- **Production** : `/srv/fildeau`, marque `PROTECTED_DATA`, projet Compose `fildeau`, comme aujourd'hui.
- **Préproduction** : `/srv/fildeau-preprod`, marque `FICTITIOUS_DATA`, projet `fildeau-preprod`. Ses dossiers de données (`config/`, `data/`, `state/`, `backups/`, `restore-test/`) sont créés par `bootstrap.sh preprod`. Les fichiers d'exploitation restent installés une seule fois, dans la production (`/srv/fildeau/deploy`, `/srv/fildeau/bin`) : la commande `fildeau` y lit `compose.yaml` pour les deux instances, et l'étape `files` ne change pas (revue, R1). Elle n'a ni minuterie, ni copie hors du serveur, ni surveillance externe, ni relève des bons, ni clés de notification. Sans minuterie, ni purge de nuit (les données fictives grossissent peu, et `reset` les remet à neuf), ni restauration d'essai ; la rétention de ses sauvegardes s'applique après chaque sauvegarde, comme en production (`forget` de `backup`).
- `deploy/compose.yaml` reste un seul fichier. Les valeurs propres à l'instance passent par des variables, et leurs valeurs par défaut sont celles d'aujourd'hui : chemins (`FILDEAU_ROOT`), ports publiés (`FILDEAU_HTTP_PUBLISH`, `FILDEAU_HTTPS_PUBLISH`), limites de mémoire, hôtes admis, rôle d'exécution de la base, protection des données. Essai du 19.12.2026 : les empreintes `config --hash` de `app`, `caddy` et `db` sont identiques avant et après, avec les valeurs de la production (R2).
- La préproduction publie Caddy sur `127.0.0.1:8798` seulement (site `:80`, HTTP, sans certificat ; R3). On y entre par `ssh -L 8798:127.0.0.1:8798` avec le compte d'administration, puis http://localhost:8798.
- Mémoire : application 768 Mo et base 512 Mo en préproduction (R9).

### Commande `fildeau` consciente de l'instance (contracts/ops-preprod.md)

- Option globale `--preprod`. La racine vient de `FILDEAU_PREPROD_ROOT` (par défaut `/srv/fildeau-preprod`) ; sans l'option, de `FILDEAU_ROOT` (par défaut `/srv/fildeau`), comme aujourd'hui. L'intention doit correspondre à la marque : sans `--preprod`, `PROTECTED_DATA` est exigée ; avec, `FICTITIOUS_DATA` est exigée et `PROTECTED_DATA` interdite. Sinon, refus (code 2) avant toute action (D-242).
- Le projet Compose, le volume temporaire et les filtres Docker suivent l'instance. Le `.env` de la préproduction fixe aussi `COMPOSE_PROJECT_NAME=fildeau-preprod`, vérifié par `fildeau` (code 2 s'il manque ou diffère) : un `docker compose` lancé à la main avec ce fichier vise la préproduction, jamais le projet `fildeau` écrit en tête de `compose.yaml` (revue, R11). `FILDEAU_ROOT` et `FILDEAU_DATA_PROTECTED` (1 pour la production, 0 pour la préproduction) sont imposés à chaque appel de Compose, d'après la marque, jamais d'après `config/.env`. La production refuse de démarrer si `config/.env` contient `FILDEAU_DATA_PROTECTED`.
- En préproduction, `offsite-setup`, `monitor-setup`, `watch`, `intake-setup`, `intake-fetch`, `intake-off`, `push-setup`, `notifications-tick` et `restore-test` sont refusés (code 2). La liste est fermée (analyse du 19.12.2026) : chaque commande est classée, admise en préproduction ou propre à la production ; une commande non classée y est refusée, et un test échoue tant qu'elle ne l'est pas. `deploy --maintenance` y est admis à toute heure.
- Avant la sauvegarde d'un déploiement en préproduction : `manage.py fictitious_check` (version en service) compte les comptes qui ne se terminent pas par `.demo`. S'il en trouve un, refus (code 2) : aucune nouvelle copie de données réelles. Au premier déploiement, aucune version n'est en service et le contrôle est sauté : la base vient alors d'être créée vide (dossier de données neuf de `bootstrap.sh preprod`), ce que la procédure d'installation relève avant ce déploiement.
- Nouvelles commandes de la préproduction : `check` (parcours essentiels, ligne `RESULT check …`) et `reset` (base recréée, migrée, rôles posés, données fictives rechargées, application redémarrée ; à la main seulement, D-247).
- Verrou de l'hôte (revue, R4) : en plus du verrou de l'instance, `deploy`, `rollback`, `reset`, `db-mode`, `check` et `restore-test` prennent un verrou commun aux deux instances (`/srv/fildeau/state/host-lock`, non bloquant, code 3 s'il est pris). Jamais deux remplacements à la fois, ni des parcours pendant un remplacement, même pour une commande lancée à la main (FR-007).
- Contrôle de santé (revue, R2) : `/healthz` est appelé avec le premier hôte admis par l'application elle-même (`DJANGO_ALLOWED_HOSTS` du conteneur), et non plus avec `FILDEAU_DOMAIN` tel quel. En préproduction, c'est `localhost` (Django refuse l'hôte `:80`). En production, c'est le domaine, comme aujourd'hui.
- `watch` et les alertes acceptent un `FILDEAU_DOMAIN` à plusieurs noms (revue, R10) : la sonde vise le premier nom, et le certificat de chaque nom est contrôlé. Le passage au domaine du client ne demande alors aucun changement de code.

### Rôles de la base (D-246, research.md R6)

- Trois modes, écrits dans `config/.env` (`FILDEAU_DB_MODE`) :
  - `single` (production aujourd'hui) : l'application est propriétaire des tables.
  - `runtime` (premier temps) : l'application se connecte avec `fildeau_runtime`, qui n'est pas propriétaire des tables. `fildeau_app` reste propriétaire et sert aux migrations.
  - `protected` (second temps) : `fildeau_runtime` perd `UPDATE`, `DELETE` et `TRUNCATE` sur `core_auditentry`, et deux déclencheurs refusent ces opérations à tous les rôles.
- Les migrations (répétition exceptée, qui tourne sur une copie), et depuis le correctif D-320 les empreintes de la vraie base, reçoivent les identifiants du propriétaire par leur nom (`docker compose run -e FILDEAU_DB_USER -e FILDEAU_DB_PASSWORD`), jamais en argument. Après chaque migration, en mode `runtime` ou `protected`, `ensure_db_roles` repose les droits et la protection, sans effet si tout y est déjà. Après une restauration sur un nouveau serveur (runbook), l'installation repart en `single` ; si la production était passée en deux temps, `db-mode` refait ensuite chaque temps, avec l'accord déjà donné par JP. En préproduction, `reset` repose les rôles (étape 5 de son contrat).
- `fildeau db-mode <single|runtime|protected>` passe d'un mode à l'autre, un temps à la fois : sauvegarde vérifiée, SQL, remplacement progressif de la version en service si les identifiants de l'application changent, contrôles (connexions de `fildeau_runtime`, refus d'une modification du journal, déclencheurs présents). La préproduction est installée en `protected`. Pour la production, la commande est prête mais ne s'utilise qu'avec l'accord de JP.
- Échec d'un passage (revue, R5) : l'ancien `config/.env` est gardé. Si une étape échoue après sa réécriture (remplacement progressif, contrôles), la commande le remet en place (remplacement atomique), défait le SQL de ce temps et répond `RESULT db-mode failed`. Le mode écrit n'est donc jamais en avance sur l'application en service, et aucune mise en ligne automatique ne finit un passage à moitié fait.
- Conséquence du second temps (revue) : une migration de données qui modifierait ou effacerait des lignes du journal est refusée par le déclencheur dès la répétition de la préproduction (essai du 19.12.2026, même pour `postgres`) ; la production n'est alors pas essayée. `RunPython` et `RunSQL` sont déjà signalés par le contrôle des migrations (`apps/core/migration_safety.py`). Le runbook décrit la suite : repasser en `runtime`, déployer, revenir en `protected` ; pour la production, avec l'accord de JP.

### Parcours essentiels (D-244, research.md R5)

- La commande `essential_journeys` est livrée dans l'image, donc elle change avec le code et la CI la teste. Elle est refusée si `FILDEAU_DATA_PROTECTED=1` ou si un compte n'est pas fictif.
- `fildeau --preprod check` la lance dans un conteneur jetable de la version en service, sur le réseau de la préproduction, vers `http://caddy` avec l'hôte `localhost` : le même chemin que le navigateur. Les secrets des comptes fictifs (`config/demo.env`) passent par leur nom.
- Étapes, pour Direction, Bureau et Technicien :
  1. Connexion réelle, avec le code à usage unique pour la Direction et le Bureau.
  2. Accueil.
  3. Chaque lien `<a href>` de même origine des trois éléments `<nav>` de l'accueil (ni `tel:`, ni `mailto:`, ni ancre, jamais le chemin de déconnexion).
  4. Feuilles de style et scripts de chaque page visitée (accueil et liens du menu), chacun une seule fois.
  5. Bureau : création d'une demande fictive, puis relecture de sa page.
  6. Technicien : refus attendu (403) sur le suivi des interventions.
  7. Déconnexion par le formulaire (POST, `apps/core/templates/base.html`), puis page protégée qui renvoie à la connexion.
- Connexion sans nouvel essai (revue, R8) : un seul envoi par mot de passe et par code. Le premier code est saisi au début d'une nouvelle période de 30 s, et chaque code n'est envoyé qu'une fois. Au premier refus, les parcours s'arrêtent sur l'étape `connexion` ou `code`. Un nouvel essai compterait comme un échec : au cinquième, le compte fictif attendrait de 15 minutes à 24 heures (second facteur) ou 15 minutes (`django-axes`), et chaque mise en ligne échouerait. `reset` remet un compte bloqué à neuf.
- Sortie de la commande (revue, R6) : une ligne `ok <rôle>:<étape>` par étape réussie, puis, au premier échec, une dernière ligne `failed <rôle>:<étape> status=<code>`. Aucun contenu de page n'est imprimé. La ligne `RESULT check …` est écrite par `fildeau` seulement : il lit la dernière ligne avec un motif strict (`[a-z]+:[a-z]+`, code numérique ou motif court), sans tenir de liste des étapes ; toute autre sortie donne `step=inconnue`.
- La règle « compte fictif : nom en `.demo` » vit dans une seule fonction de `apps/core/journeys.py`, utilisée par `essential_journeys` et `fictitious_check`.

### Mise en ligne en deux étapes (D-243, research.md R4 ; contracts/ops-preprod.md)

- `deploy.yml` gagne l'entrée `target` (`production` par défaut, ou `preprod`) et trois jobs autour de l'actuel :
  - **`route`** : sans environnement ni secret. Il lit `vars.PREPROD_ENABLED` et décide des étapes. Avec `target=preprod` et la préproduction non activée, il refuse sans rien envoyer.
  - **`preprod`** : environnement `preprod`, réservé à `main`, avec ses propres secrets `DEPLOY_*`. La clé y est différente, et sa commande forcée est `deploy-entry --preprod`. Le job reprend les contrôles de l'actuel (commit sur `main`, `CI Success` vert, « Rien à faire » si `main` a avancé, attestation). En automatique, il lit d'abord la version de la production par la sonde publique (même serveur, `DEPLOY_DOMAIN` ou `DEPLOY_HOST` de son environnement) : « Rien à faire » si elle y est déjà, sans toucher à la préproduction ; si le site ne répond pas, rien n'est déployé, comme aujourd'hui (revue, R3). Il envoie `deploy <digest> [--maintenance]` ou `rollback`, puis `check` après un déploiement. Le job réussit seulement si les deux lignes `RESULT` sont `ok`.
  - **`deploy`** (la production, inchangé sinon) : il part si la préproduction n'est pas sur la route, ou si elle a réussi. Il refuse un digest différent de celui de la préproduction.
- Même groupe de concurrence `deploy-dev-partage` pour les deux jobs. Chaque job relit `main` et la version de la production au moment où il part (R4).
- Les contrôles du plan (commit sur `main`, `CI Success`, `main` avancé, version de la production) sont un seul script, `scripts/deploy_plan.sh`, appelé par les deux jobs : c'est l'étape d'aujourd'hui, déplacée telle quelle, avec ses tests (revue, R7).
- Aucune option ne contourne la préproduction activée (clarification 5). Désactiver la variable rend le chemin d'aujourd'hui, avec l'accord de JP, le temps d'un déploiement, et le relevé le dit.
- FR-024 : l'environnement `dev-partage` peut exiger une approbation (réglage de GitHub). La préproduction a son environnement et sa clé, donc cette approbation ne peut pas être contournée par elle. Approbation activée, un job de la production en attente d'accord pourrait retenir le groupe de concurrence, et donc les versions suivantes. Ce comportement de GitHub est à vérifier à l'activation (runbook, « Pour JP »).

### Porte SSH (contracts/ops-preprod.md)

- `deploy-entry --preprod` (ligne `authorized_keys` de la seconde clé, posée par `bootstrap.sh deploy-key --preprod`) accepte seulement `deploy sha256:<64 hex> [--maintenance]`, `rollback` et `check`. La porte appelle `fildeau --preprod`. Sans l'option, rien ne change, et `check` est refusé.
- `install_deploy_key` gère deux lignes, une par instance, et remplace seulement celle de l'instance visée.

### Données fictives (D-248)

- `bootstrap.sh preprod` tire sur le serveur `config/demo.env` : le mot de passe commun et les secrets des codes à usage unique de `direction.demo` et `bureau.demo`. Le fichier est lisible par `deploy` seulement, et jamais affiché par la CI.
- `seed_demo` enrôle le second facteur des comptes du bureau si ces secrets sont fournis. Sans eux, rien ne change, pour les E2E et le poste local.
- `reset` charge `seed_demo`, `seed_demo_staff`, `seed_demo_planning` et `seed_demo_worksites` (F5) ; un test compare cette liste aux commandes `seed_demo*` de `apps/`, pour qu'une commande ajoutée par un autre lot n'y manque pas.

### Effacement de la nuit (FR-023)

- Le runbook liste ce que la purge efface (`apps/core/management/commands/purge_expired.py`) : sessions expirées, traces de connexion de plus de 90 jours, puis les crochets `purge_expired()` des applications. Celui de F3 (`apps/intake/services.py`, `purge`) efface les bons classés sans suite depuis plus de 90 jours, avec leurs fichiers, et les fichiers restés sans bon. Les crochets de `notifications` et de `staff` sont relus dans le code au moment d'écrire la liste.

## Project Structure

### Documentation (this feature)

```text
specs/013-preprod-prod/
├── plan.md              # ce fichier
├── research.md          # choix et essais (phase 0)
├── data-model.md        # instances, marques, réglages, rôles (phase 1)
├── quickstart.md        # validation de bout en bout (phase 1)
├── contracts/
│   └── ops-preprod.md   # commandes du serveur, porte SSH, workflow, parcours (phase 1)
├── checklists/          # requirements.md, puis /speckit-checklist
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
deploy/
├── compose.yaml                 # variables par instance, valeurs par défaut de la production
├── bin/fildeau.py               # --preprod, marques, refus, modes de base, check, reset, db-mode
├── bin/deploy_entry.py          # --preprod : deploy, rollback, check
└── server/bootstrap.sh          # preprod (dossiers de données, .env avec COMPOSE_PROJECT_NAME, secrets, demo.env),
                                 #   deploy-key --preprod ; files inchangé
.github/workflows/deploy.yml     # route, preprod, deploy (production), tag
scripts/deploy_plan.sh           # contrôles du plan, communs aux deux jobs (étape actuelle déplacée)
apps/core/management/commands/
├── essential_journeys.py        # parcours essentiels par HTTP
└── fictitious_check.py          # comptes non fictifs (comptage)
apps/core/journeys.py            # client HTTP des parcours (cookies, jeton CSRF, liens, code)
apps/accounts/management/commands/seed_demo.py   # second facteur des comptes du bureau (facultatif)
tests/ops/                       # instance, refus, verrou de l'hôte, hôte du contrôle de santé, modes de base
                                 #   (SQL sur PostgreSQL réel), check, reset, script de plan,
                                 #   porte SSH, contrat Compose (production inchangée), workflow
tests/core/test_essential_journeys.py   # parcours contre live_server, refus
docs/adr/0007-preproduction.md
docs/operations/runbook.md       # préproduction, bascule, rôles en deux temps, « Pour JP », effacement de la nuit
docs/architecture/overview.md, docs/security/threat-model.md (TM-040 à TM-044),
docs/security/controls.md, docs/project/decisions.md (D-240 à D-249, D-116, EXC-01),
docs/plans/backlog.md, docs/plans/current.md, specs/001-v1-intervention-complete/contracts/ops.md
```

**Structure Decision**: aucun nouveau paquet. L'outillage du serveur reste dans `deploy/` (bibliothèque standard). Les parcours sont une commande de `apps/core`, qui ne dépend d'aucune autre application : elle passe par HTTP et lit seulement le modèle des comptes, déjà dépendance de `core`. Le contrôle des frontières (`tests/test_boundaries.py`) est relu à l'implémentation.

## Rollout

1. Fusion de la PR du lot (D-078) : le workflow change, mais sans la variable, la route est celle d'aujourd'hui. Les fichiers du serveur ne changent qu'à l'étape suivante.
2. Session principale, hors des heures de travail (note de relais `fildeau-T4-preprod.md` ; détail et contrôles de chaque étape : quickstart §4, étapes 1 à 11) :
   1. Étape `files` : empreintes `db` et `caddy` comparées avant et après, identiques attendues.
   2. `bootstrap.sh preprod`.
   3. Premier déploiement de la préproduction avec le digest en service, puis `reset`, puis `check`, puis le tour des modes de la base (`db-mode runtime`, `single`, `runtime`, `protected`, chacun suivi de `check`).
   4. Seconde clé et environnement GitHub `preprod`.
   5. Variable `PREPROD_ENABLED=true` (le job `route` refuse `target=preprod` sans elle).
   6. Essais par le bouton, aussitôt (`target=preprod` : `deploy`, `rollback`, `deploy`) ; en échec, variable effacée.
   7. Retour arrière exercé en production.
   8. Mémoire relevée.
3. Retour en arrière de la bascule : effacer la variable, et le chemin d'aujourd'hui revient tel quel. La préproduction peut rester arrêtée sans gêner la production. Pour chaque étape : `files` → l'étape `files` du commit précédent (mêmes empreintes contrôlées) ; installation et premiers déploiements → `fildeau --preprod compose stop`, sans rien toucher à la production ; seconde clé → environnement `preprod` supprimé dans GitHub (la ligne du serveur, limitée à la préproduction, ne sert plus) ; mémoire insuffisante → préproduction arrêtée et variable effacée, puis question à JP (serveur plus grand).

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Principe V : mise en production automatique après la préproduction | D-078, approuvé par JP le 14.12.2026, met déjà en ligne automatiquement le dev partagé, qui devient la production. D-116 propose de garder l'automatique derrière la préproduction. | Exiger tout de suite une approbation : contraire à D-078, et JP est rarement joignable. FR-024 rend l'approbation possible par un réglage, sans code. JP tranche à la mise en production : amender le principe V, ou activer l'approbation. |
| Seconde clé SSH et environnement GitHub | Sans elle, la clé de la préproduction pourrait déployer la production et contourner une approbation (FR-024, TM-042). | Une seule clé pour deux environnements : contournement possible, et copie d'un secret que GitHub ne rend pas. |

## Revue technique GStack (plan-eng-review, 19.12.2026)

Cible fixe : `specs/013-preprod-prod/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/ops-preprod.md` et `quickstart.md`), nommée dans l'appel de la revue ; branche `t4-preprod-prod` au commit `d850fec` (`origin/main` relu à `aef2b21`), dossier de la spec pas encore versionné. Fichier de rapport : ce plan. Les constats citent les lignes des documents relus avant amendements (« avant ») ; le corps ci-dessus porte déjà les amendements. Consigne du lot (session parente, 19.12.2026) et consigne de JP du 18.12.2026 (mémoire « Autonomy over questions ») : l'agent prend les options recommandées et les consigne. Chaque choix ci-dessous est une décision automatique autorisée, « proposé (agent), à valider au premier usage ».

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : recherche par l'hôte (WebSearch), contenu des pages traité comme non fiable.
- Design doc : aucun, aucun plan CEO. **D1** (sélecteur, préférence `prereq-office-hours` : ASK_NORMALLY, consigne d'autonomie) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : la spécification clarifiée (cinq choix) tient lieu d'énoncé du problème, et JP n'est pas joignable pour office-hours.
- Leçons antérieures (10 chargées) : **Prior learning applied: plan-reality-number-receipts (confidence 8/10, from 2026-12-18)** : chaque nombre de la ligne `numbers` a son propre `path:line`.
- Historique des chemins existants touchés (`git log`) : 51 commits, aucun retour arrière ; derniers : passe de la minute des notifications (`68952f3`), `intake-setup` (`5606f62`). Chemins à créer (`apps/core/journeys.py`, commandes `essential_journeys` et `fictitious_check`, `scripts/deploy_plan.sh`, `tests/ops/test_db_roles.py`) : not available.
- Chevauchement : `origin/f5-chantiers` (lot F5) modifie `deploy/bin/fildeau.py` (passe de la minute, motif « chantiers » de `watch`) et le menu de `apps/core/templates/base.html`. T4 se met à jour avec `main` après sa fusion ; en conflit, garder les deux côtés. Les parcours lisent les liens des `<nav>` sans liste écrite : un écran ajouté au menu par F5 sera essayé sans changer les parcours (FR-014).
- Essais bornés de cette revue (Docker local, 19.12.2026) :
  - Django 5.2.20 (environnement du lot) refuse l'hôte `:80` (`DisallowedHost`), et admet `localhost` et `localhost:8798` avec `ALLOWED_HOSTS=["localhost"]` ;
  - Compose 5.6.1 : `COMPOSE_PROJECT_NAME` dans le fichier `--env-file` l'emporte sur le `name:` du fichier Compose, et l'option `--project-name` l'emporte sur les deux ;
  - PostgreSQL 18 (image épinglée) : `DROP DATABASE … WITH (FORCE)` coupe une connexion ouverte, puis `CREATE DATABASE … OWNER` réussit ;
  - rôles et déclencheurs du journal (research.md R6) rejoués deux fois ; refus vérifiés pour le rôle d'exécution et pour le propriétaire ; une restauration `pg_restore --no-owner --no-privileges` garde les déclencheurs, qui refusent alors une modification même à `postgres`.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Déploiement sans coupure : sauvegarde, répétition, migration, remplacement progressif | `Ops.deploy`, `Ops.rollout` | `deploy/bin/fildeau.py:1916`, `deploy/bin/fildeau.py:1817` |
| Verrou d'une opération | `Ops.locked` | `deploy/bin/fildeau.py:778` |
| Contrôle de santé dans le conteneur | `Ops.serves`, `HEALTH_SCRIPT` | `deploy/bin/fildeau.py:1086`, `deploy/bin/fildeau.py:179` |
| Base temporaire jetable, nom tiré au hasard | `TemporaryDatabase` | `deploy/bin/fildeau.py:986` |
| Sauvegarde sans copie hors du serveur | `backup_command` → `offsite=none` | `deploy/bin/fildeau.py:1213` |
| Porte SSH à commandes fermées | `ALLOWED` | `deploy/bin/deploy_entry.py:29` |
| Clé de déploiement `restrict` | `install_deploy_key` | `deploy/server/bootstrap.sh:389` |
| Plan du workflow (commit sur `main`, `CI Success`, `main` avancé, version en service) | étape du job `deploy` | `.github/workflows/deploy.yml:96` |
| Sonde extérieure et preuves | `scripts/deploy_probe.py` | `.github/workflows/deploy.yml:194` |
| Tests du plan du workflow (script exécuté) | `test_deploy_workflow.py` | `tests/ops/test_deploy_workflow.py:193` |
| Contrôle des migrations de données | `DESTRUCTIVE` | `apps/core/migration_safety.py:21` |
| Commandes de données refusées en environnement protégé | `refuse_if_protected` | `apps/core/guards.py:23` |
| Comptes fictifs `.demo` | `seed_demo` | `apps/accounts/management/commands/seed_demo.py:11` |
| Second facteur (codes, rejeu, attente) | `two_factor` | `apps/accounts/two_factor.py:548` |
| Routes d'autres applications nommées depuis `core` | `sections.py` | `apps/core/sections.py:71`, `apps/core/sections.py:100` |

**Prémisses** (chacune lue dans le code ou essayée le 19.12.2026 ; aucune non vérifiée) :

| # | Prémisse | Preuve | Verdict |
|---|---|---|---|
| P1 | Le contrôle de santé envoie `FILDEAU_DOMAIN` tel quel comme hôte | `deploy/bin/fildeau.py:1088`, `deploy/bin/fildeau.py:182` | vrai |
| P2 | Hôtes admis par Django lus dans `DJANGO_ALLOWED_HOSTS`, liste séparée par des virgules | `config/settings.py:54`, `config/settings.py:24` | vrai |
| P3 | `DJANGO_ALLOWED_HOSTS` et les origines de confiance de l'application viennent de `FILDEAU_DOMAIN` | `deploy/compose.yaml:39`, `deploy/compose.yaml:40` | vrai |
| P4 | L'application se connecte en `fildeau_app`, écrit en dur | `deploy/compose.yaml:33`, `deploy/compose.yaml:34` | vrai |
| P5 | Un verrou par dossier `state/` d'instance | `deploy/bin/fildeau.py:782` | vrai |
| P6 | `compose.yaml` lu sous la racine de l'instance | `deploy/bin/fildeau.py:556` | vrai |
| P7 | Montages relatifs `./caddy` et `./db-init` | `deploy/compose.yaml:88`, `deploy/compose.yaml:132` | vrai |
| P8 | `name: fildeau` en tête de `compose.yaml` ; réseaux sans nom imposé | `deploy/compose.yaml:13`, `deploy/compose.yaml:143` | vrai |
| P9 | Filtres Docker par étiquette exacte du projet | `deploy/bin/fildeau.py:758` | vrai |
| P10 | `install_deploy_key` réécrit `authorized_keys` avec une seule ligne | `deploy/server/bootstrap.sh:397`, `deploy/server/bootstrap.sh:398` | vrai |
| P11 | `config/.env` appartient à `deploy`, en `0600` | `deploy/server/bootstrap.sh:261`, `deploy/server/bootstrap.sh:262` | vrai |
| P12 | « Rien à faire » si la version est déjà en service : en automatique seulement | `.github/workflows/deploy.yml:140` | vrai |
| P13 | En automatique, site muet : rien n'est déployé | `.github/workflows/deploy.yml:150`, `.github/workflows/deploy.yml:152` | vrai |
| P14 | Identifiants du registre envoyés pour chaque action | `.github/workflows/deploy.yml:232` | vrai |
| P15 | Rejeu d'un code refusé et compté comme un échec | `apps/accounts/two_factor.py:548`, `apps/accounts/two_factor.py:549` | vrai |
| P16 | Second facteur : 5 échecs libres, puis 15 minutes doublées jusqu'à 24 heures | `apps/accounts/two_factor.py:73`, `apps/accounts/two_factor.py:74`, `apps/accounts/two_factor.py:75` | vrai |
| P17 | Codes de 30 s, fenêtre d'une période | `apps/accounts/two_factor.py:81`, `apps/accounts/two_factor.py:82` | vrai |
| P18 | `django-axes` : 5 échecs, 15 minutes, par nom et adresse | `config/settings.py:212`, `config/settings.py:213`, `config/settings.py:214` | vrai |
| P19 | Déconnexion par `LogoutView` (POST seulement), formulaire dans le menu du haut | `apps/accounts/views.py:56`, `apps/core/templates/base.html:95` | vrai |
| P20 | Trois éléments `<nav>` dans le gabarit de base | `apps/core/templates/base.html:41`, `apps/core/templates/base.html:71`, `apps/core/templates/base.html:116` | vrai |
| P21 | Journal : auteur en `PROTECT`, aucune autre clé vers lui | `apps/core/models.py:21` | vrai |
| P22 | `RunSQL` et `RunPython` signalés par le contrôle des migrations | `apps/core/migration_safety.py:27`, `apps/core/migration_safety.py:28` | vrai |
| P23 | Transaction par requête, connexions gardées 60 s avec contrôle | `config/settings.py:146`, `config/settings.py:147`, `config/settings.py:148` | vrai |
| P24 | Pas de redirection HTTPS par Django | `config/settings.py:194` | vrai |
| P25 | La restauration d'essai prend le verrou de l'instance | `deploy/bin/fildeau.py:2084` | vrai |
| P26 | Minuterie de la nuit à 04:00 | `deploy/server/bootstrap.sh:115` | vrai |
| P27 | Déploiement de la production : 42 s sur le serveur | `docs/plans/current.md:238` | vrai |
| P28 | Serveur de 8 Go | `docs/adr/0004-deploiement-sans-interruption.md:33` | vrai |
| P29 | Limites : application 2 Go, base 1 Go | `deploy/compose.yaml:60`, `deploy/compose.yaml:121` | vrai |
| P30 | Comptes fictifs tous en `.demo` | `apps/accounts/management/commands/seed_demo.py:11` | vrai |

**Changements minimaux** : tout le contenu vient du backlog (`docs/plans/backlog.md:362`) et de la spécification ; aucune coupe proposée. La seule candidate, l'étape d'écriture des parcours, est gardée : c'est elle qui prouve, à chaque version, les droits du rôle d'exécution (`INSERT`, `UPDATE`) en préproduction. Les points de JP restent des procédures, sans rien engager (research.md R10).

**Complexité** : environ 35 fichiers touchés, tests et documents compris [estimated], et 3 classes nouvelles [estimated] (le client des parcours, deux commandes `Command`) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (Aside absent ; WebSearch de l'hôte, 19.12.2026) :
- Concurrence de GitHub Actions : au niveau du job, les autres jobs avancent pendant qu'un job attend ; l'attente d'une approbation d'environnement est un frein distinct ; la documentation ne dit pas si un job en attente d'approbation garde le groupe **[Layer 1]** : R4 de research.md gardé, note FR-024 (constat 1.6). Sources : docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency, docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/control-deployments, github.blog/changelog/2026-05-07-github-actions-concurrency-groups-now-allow-larger-queues.
- Journal en ajout seul dans PostgreSQL : déclencheur de ligne `BEFORE UPDATE OR DELETE`, déclencheur d'instruction pour `TRUNCATE`, droits retirés au rôle de l'application ; le propriétaire peut toujours retirer un déclencheur ou se rendre un droit, donc c'est la séparation des rôles qui protège **[Layer 1]** : confirmé, l'application n'est jamais propriétaire en `runtime` ni en `protected` (research.md R6). Sources : postgresql.org/message-id/1741403.1615219092@sss.pgh.pa.us, jaylann.github.io/effaced/docs/guides/audit-hardening/.
- Deux projets Compose sur un hôte : isolés par leur nom ; un `container_name` fixe ou un réseau nommé casse l'isolement ; le nom du projet se choisit par instance **[Layer 1]** : `compose.yaml` n'a ni l'un ni l'autre (P8) ; un `name:` fixe demande de toujours imposer le projet (R11). Sources : docs.docker.com/compose/how-tos/project-name/, docs.docker.com/compose/how-tos/networking/.

**TODOS** : pas de `TODOS.md` dans le dépôt ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image) ; les nouveaux fichiers du serveur passent par l'étape `files` existante.

**Reality rows** :

REALITY: premise-table pass 30 premises with receipts, unverified=0 deploy/bin/fildeau.py:1088
REALITY: already-done pass no preprod, essential_journeys, FICTITIOUS_DATA or PREPROD_ENABLED code on origin/main (fetched 2026-12-19 at aef2b21); only origin/f5-chantiers touches deploy/bin/fildeau.py, in watch deploy/bin/fildeau.py:1504
REALITY: surface-check pass compose run -e NAME, config --hash, COMPOSE_PROJECT_NAME and DROP DATABASE WITH (FORCE) probed; gh variable set read in its help; deploy-entry ALLOWED, bootstrap.sh deploy-key and the routes /connexion/, /connexion/code/, /deconnexion/ (POST), /suivi/, /interventions/nouvelle/ read in the code apps/accounts/urls.py:12
REALITY: binding-decisions pass D-071 no downtime; D-078 automatic rollout; D-116 preproduction; D-070 and EXC-01 two roles; D-063 backup lock; clarifications Q1 to Q5 of 2026-12-19; gstack-decision-search empty specs/013-preprod-prod/spec.md:23
REALITY: numbers pass 5 min added [measured: SC-004] specs/013-preprod-prod/spec.md:193; 1 min journeys [estimated] specs/013-preprod-prod/plan.md:25; 1 Go free [measured: FR-007] specs/013-preprod-prod/spec.md:143; 8 Go server [measured: ADR-0004] docs/adr/0004-deploiement-sans-interruption.md:33; 2 Go app limit [measured: compose] deploy/compose.yaml:60; 1 Go db limit [measured: compose] deploy/compose.yaml:121; 768 Mo preprod app [estimated] specs/013-preprod-prod/research.md:125; 512 Mo preprod db [estimated] specs/013-preprod-prod/research.md:125; 6.25 Go of limits [estimated] specs/013-preprod-prod/research.md:125; port 8798 [estimated] specs/013-preprod-prod/plan.md:55; 42 s server deploy [measured: run 49152987746] docs/plans/current.md:238; 83 s deploy job [measured: gh run view 50399967412] docs/plans/current.md:500; 68 s deploy job [measured: gh run view 50397733439] docs/plans/current.md:430; 30 s code period [measured: code] apps/accounts/two_factor.py:81; 1 period window [measured: code] apps/accounts/two_factor.py:82; 5 free failures [measured: code] apps/accounts/two_factor.py:73; 15 min first wait [measured: code] apps/accounts/two_factor.py:74; 24 h longest wait [measured: code] apps/accounts/two_factor.py:75; 5 axes failures [measured: settings] config/settings.py:212; 15 min axes cool-off [measured: settings] config/settings.py:213; 120 s health timeout [measured: code] deploy/bin/fildeau.py:74; 2 s drain [measured: code] deploy/bin/fildeau.py:62; 60 s kept connections [measured: settings] config/settings.py:147; 3 workers [measured: gunicorn flags] Dockerfile:92; 4 threads [measured: gunicorn flags] Dockerfile:93; 3 roles [measured: FR-014] specs/013-preprod-prod/spec.md:156; 7 journey steps [estimated] specs/013-preprod-prod/plan.md:84; 10 users [estimated] specs/013-preprod-prod/plan.md:29; 64 hex digest [measured: gate] deploy/bin/deploy_entry.py:29; 90 days purge [measured: code] apps/core/management/commands/purge_expired.py:10; 04:00 night timer [measured: bootstrap] deploy/server/bootstrap.sh:115; 51 commits [measured: git log] 68952f3; 35 files [estimated] specs/013-preprod-prod/plan.md:264; 3 new classes [estimated] specs/013-preprod-prod/plan.md:264
REALITY: deferred-asks pass backlog T4 fully planned; the JP items (domain, EXC-01, D-063, two-step role on the real database, costs) are prepared as procedures and not applied, as the lot brief asks docs/plans/backlog.md:362
REALITY: pr-count pass no ship-policy file; one T4 PR; the switchover is a separate server step done by the parent session, with no extra PR specs/013-preprod-prod/plan.md:169
REALITY: transaction-semantics pass no driver or pool change, only the user read from FILDEAU_DB_USER config/settings.py:142; ATOMIC_REQUESTS stays config/settings.py:146; 60 s kept connections [measured: settings] config/settings.py:147; connection health checks stay config/settings.py:148; in runtime mode only the role changes, privileges are checked at each statement, and the role switch goes through a rolling replacement specs/013-preprod-prod/plan.md:69

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Aucune coupe de fonctionnalité proposée (voir « Changements minimaux »).
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement — l'étape `files` installe `compose.yaml`, le Caddyfile, `db-init/` et `bin/` dans chaque instance : deux copies, `install_files` modifiée, un dossier `deploy/` sous `/srv/fildeau-preprod` ; B) Smaller arrangement (recommended) — une seule copie, celle de la production : `fildeau` lit `compose.yaml` dans `/srv/fildeau/deploy` pour les deux instances (montages relatifs `./caddy` et `./db-init` communs, chemins des données par `FILDEAU_ROOT`), et `install_files` ne change pas. Pending remedies not decided here: R2–R11. Décision automatique → **B) Smaller arrangement** (R1).

**Scope record** : feature answers: none (aucune coupe) ; structure: B + D2 (auto-decided) ; accepted scope: US1 à US5, FR-001 à FR-024, avec une seule copie des fichiers d'exploitation ; pending remedies: none (R2 à R11 décidés ci-dessous).

**C. Constats du Step 0** :

1. [INFORMATIONAL] (confidence: 7/10) `specs/013-preprod-prod/plan.md:53` (avant) — « L'étape `files` installe les mêmes fichiers d'exploitation dans chaque instance présente » : deux copies de `compose.yaml`, du Caddyfile et de `db-init/`, tenues égales par `install_files` (drapeau « liste tenue à la main ») ; `Ops.compose_file` lit `self.root / "deploy" / "compose.yaml"` (`deploy/bin/fildeau.py:556`) → R1 (D2, B).

Dispositions : 1 accepté (R1, D2, B). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** (nouveau module `apps/core/journeys.py`) : (A, retenue) un module profond, `journeys.run(base_url, host, comptes)`, qui cache le client HTTP (cookies tenus à la main, jeton CSRF, redirections suivies une à une, code à usage unique, liens des `<nav>`, refus attendu), et une commande mince qui lit l'environnement et imprime les lignes ; (B) des parcours écrits comme une liste d'adresses par rôle dans la commande. B recopie le menu de `base.html` (liste tenue à la main) et demande un changement à chaque écran ajouté, contre FR-014 (`specs/013-preprod-prod/spec.md:156`) ; A cache toute la règle derrière un seul appel. A est retenue.

**Drapeaux** : (2) fuite d'information et (8) liste tenue à la main — la ligne `RESULT check` écrite par deux programmes et la liste des étapes tenue des deux côtés (R6) ; les fichiers d'exploitation en deux copies (R1) ; la règle « compte fictif » écrite dans deux commandes, réunie dans une fonction de `apps/core/journeys.py` (amendement). (6) deux façons — les contrôles du plan recopiés dans le job de la préproduction (R7). (5) propriété partagée — `config/.env` est écrit par `bootstrap.sh` à l'installation et par `db-mode` ensuite : deux moments distincts et un seul écrivain à l'exécution (`write_private`, `deploy/bin/fildeau.py:417`), sans drapeau. Aucun autre : ni module mince, ni découpage dans le temps, ni méthode qui ne fait que passer (`deploy-entry --preprod` filtre les commandes), ni internes importables.

**Constats** :

1. [CRITICAL] (confidence: 9/10) `deploy/bin/fildeau.py:1088` — `domain = self.server_settings().get("FILDEAU_DOMAIN", "")` est envoyé comme hôte de `/healthz` (`deploy/bin/fildeau.py:182`), et le plan donne `FILDEAU_DOMAIN=:80` à la préproduction (`specs/013-preprod-prod/data-model.md:33`, avant). Essai : Django refuse l'hôte `:80` (`DisallowedHost`). `/healthz` répondrait donc 400, et `wait_healthy` échouerait après 120 s (`UNHEALTHY`) : chaque remplacement de la préproduction échouerait, et avec lui chaque mise en ligne une fois la préproduction activée. Même cause pour le domaine du client à deux noms prévu pour JP (`specs/013-preprod-prod/research.md:131`) : l'hôte « a, b » serait refusé, en production cette fois → R2 (et R10 pour `watch`).
2. [INFORMATIONAL] (confidence: 8/10) `specs/013-preprod-prod/research.md:55` (avant) — « pour la production, « Rien à faire » si la version est déjà en service », contre `specs/013-preprod-prod/spec.md:46` (« … sans toucher à la préproduction ») : un nouveau lancement pour la version déjà en production redéploierait la préproduction et relancerait les parcours → R3.
3. [INFORMATIONAL] (confidence: 7/10) `deploy/bin/fildeau.py:782` — `with open(self.state_dir / "lock", "a", encoding="utf-8") as handle:` : un verrou par instance. FR-007 (`specs/013-preprod-prod/spec.md:143`) exige que deux remplacements ne tournent jamais ensemble, mais seul le groupe de concurrence de GitHub les sépare. Une commande lancée à la main, ou la restauration d'essai de la production (minuterie, `deploy/bin/fildeau.py:2084`), peut croiser un remplacement ou des parcours de la préproduction : mémoire, et codes à usage unique → R4.
4. [INFORMATIONAL] (confidence: 7/10) `specs/013-preprod-prod/plan.md:73` (avant) — `db-mode` réécrit `config/.env`, puis remplace l'application. Si le remplacement ou un contrôle échoue, `rollout` garde l'ancienne version (`deploy/bin/fildeau.py:1817`), mais `config/.env` annonce déjà le nouveau mode : la mise en ligne automatique suivante finirait le passage sans ses contrôles (et sans JP pour la production), ou échouerait à chaque fois → R5.
5. [INFORMATIONAL] (confidence: 7/10) `specs/013-preprod-prod/contracts/ops-preprod.md:144` (avant) — `essential_journeys` imprime « la ligne `RESULT check …` », pendant que `fildeau` imprime `RESULT check failed step=<rôle>:<étape> status=<code> durations=…` (`specs/013-preprod-prod/contracts/ops-preprod.md:32`) : un même format écrit par deux programmes livrés séparément (image et serveur), et une liste fixe des étapes (`specs/013-preprod-prod/data-model.md:101`, avant) à tenir des deux côtés → R6.
6. [INFORMATIONAL] (confidence: 5/10) `specs/013-preprod-prod/plan.md:95` et `:97` (avant) — avec l'approbation de FR-024 activée, un job de la production en attente d'accord pourrait garder le groupe `deploy-dev-partage` et retenir la préproduction des versions suivantes ; la documentation de GitHub ne le dit pas (recherche ci-dessus). Medium confidence, verify this is actually an issue → note au plan et au runbook (« Pour JP »), vérification à l'activation ; sans question (réglage éteint, aucun code).
7. [INFORMATIONAL] (confidence: 7/10) `apps/core/migration_safety.py:27` et `:28` — en mode `protected`, une migration de données qui modifie des lignes du journal est refusée par le déclencheur, même pour `postgres` (essai), dès la répétition de la préproduction ; la production attend alors. `RunSQL` et `RunPython` sont déjà signalés en CI → amendement (procédure du runbook, ADR-0007), sans question : documentation du contrat approuvé (clarification 4).
8. [INFORMATIONAL] (confidence: 8/10) `deploy/compose.yaml:13` — `name: fildeau` en tête du fichier. L'option `--project-name` de `fildeau` l'emporte, mais un `docker compose` lancé à la main sur ce fichier avec le `.env` de la préproduction viserait le projet de la production et recréerait ses services avec les réglages de la préproduction (essai : le `name:` du fichier s'applique quand rien d'autre n'est donné) → R11.

Échec réaliste par chemin nouveau : préproduction qui ne démarre pas → la production n'est pas essayée, le résumé donne l'étape (R2 et tests) ; parcours en échec → production non essayée, préproduction gardée pour l'examen (clarification 3) ; deux opérations croisées sur le serveur → la seconde refusée, code 3 (R4) ; passage de rôle interrompu → `config/.env` et SQL remis (R5) ; compte fictif bloqué → arrêt au premier refus, `reset` (R8) ; erreur de projet Compose à la main → refus de `fildeau`, projet de la préproduction imposé par son `.env` (R11).

Dispositions : 1 accepté (R2, D3, A) ; 2 accepté (R3, D4, A) ; 3 accepté (R4, D5, A) ; 4 accepté (R5, D6, A) ; 5 accepté (R6, D7, A) ; 6 note (vérification à l'activation) ; 7 amendement ; 8 accepté (R11, D12, A).

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 8/10) `specs/013-preprod-prod/plan.md:93` (avant) — « Le job reprend les contrôles de l'actuel », soit l'étape `.github/workflows/deploy.yml:96` à `:158` (une soixantaine de lignes de shell) recopiée dans un second job : deux copies des mêmes contrôles (« main a avancé », `CI Success`), alors que les tests (`tests/ops/test_deploy_workflow.py:193`) n'en exécuteraient qu'une → R7.
2. [INFORMATIONAL] (confidence: 8/10) `apps/accounts/two_factor.py:548` — `ok = step is not None and step > record_.last_step` : un code déjà servi est refusé et compté comme un échec ; au cinquième, attente de 15 minutes doublée jusqu'à 24 heures (`apps/accounts/two_factor.py:73` à `:75`). Un mot de passe refusé compte pour `django-axes` (5 échecs, 15 minutes, `config/settings.py:212` à `:214`). Des parcours qui réessaient bloqueraient le compte fictif, et chaque mise en ligne échouerait jusqu'à `reset` → R8.
3. [INFORMATIONAL] (confidence: 7/10) `apps/core/templates/base.html:95` — `<form method="post" action="{% url 'accounts:logout' %}">` : la déconnexion est un formulaire POST (`LogoutView`, `apps/accounts/views.py:56`) dans le `<nav>` du haut. Les parcours ne suivent que les liens `<a href>` de même origine, jamais le chemin de déconnexion, et se déconnectent par ce formulaire → amendement (plan, étapes 3 et 7 ; contrat), sans question : précision du comportement approuvé (FR-014).
4. [INFORMATIONAL] (confidence: 6/10) `specs/013-preprod-prod/contracts/ops-preprod.md:52` à `:60` (avant) — `reset` arrête l'application avant de recréer la base ; un échec en cours de route laisse la préproduction arrêtée. Les parcours suivants échouent, donc la production attend, sans rien perdre → amendement au contrat : état après un échec et reprise (relancer `reset`), sans question.
5. Correction de fait, sans question : `specs/013-preprod-prod/contracts/ops-preprod.md:79` (avant) — « sans eux pour `check` et `rollback` » ; `deploy.yml` envoie les identifiants du registre pour chaque action (`.github/workflows/deploy.yml:232`), `rollback` compris → texte corrigé, comportement inchangé.
6. Correction de fait, sans question : `specs/013-preprod-prod/research.md:48` (avant) — « Django refuserait l'hôte avec un port » : faux (essai : `localhost:8798` admis) → texte corrigé, motif rattaché à R2.

Réutilisation : aucune extraction de code commun hors de R7 (étape existante déplacée, pas de nouvelle abstraction) ; la règle « compte fictif » réunie dans une fonction de `apps/core/journeys.py` (deux appelants prévus : `essential_journeys`, `fictitious_check`).

Dispositions : 1 accepté (R7, D8, A) ; 2 accepté (R8, D9, A) ; 3 amendement ; 4 amendement ; 5 et 6 corrections de fait.

### 3. Tests

Cadre : pytest et pytest-django (PostgreSQL éphémère), faux serveur des commandes (`tests/ops/fakes.py`), étapes du workflow exécutées par les tests (`tests/ops/test_deploy_workflow.py`), validation de `compose.yaml` et du Caddyfile avec Docker dans le job `quality`, Playwright pour les E2E (`tests/e2e/`, pas nécessaire ici).

```
CODE PATHS
[+] deploy/bin/fildeau.py — instance
  ├── choix de l'instance par l'option et la marque
  │   ├── [GAP]         --preprod + FICTITIOUS_DATA : admis ; sans option + PROTECTED_DATA : admis
  │   ├── [GAP]         marque contraire, double ou absente : code 2, aucune action
  │   └── [GAP]         COMPOSE_PROJECT_NAME du .env discordant : code 2 (R11)
  ├── [GAP]             commandes propres à la production refusées en préproduction (code 2)
  ├── fichiers d'exploitation : compose.yaml de la production pour les deux instances (R1)
  │   └── [GAP]         projet, .env, FILDEAU_ROOT et FILDEAU_DATA_PROTECTED imposés par instance
  ├── verrou de l'hôte (R4)
  │   ├── [GAP]         pris par l'autre instance : code 3, rien n'est fait
  │   └── [GAP]         libéré après succès, échec ou interruption
  ├── serves / hôte du contrôle de santé (R2)
  │   ├── [GAP]         DJANGO_ALLOWED_HOSTS=localhost : hôte localhost (jamais :80)
  │   └── [GAP]         plusieurs noms : premier nom ; un seul nom : inchangé
  ├── deploy en préproduction
  │   ├── [GAP]         fictitious : compte non fictif → code 2 avant la sauvegarde
  │   ├── [GAP]         fictitious sautée au premier déploiement
  │   ├── [GAP]         --maintenance admis à toute heure
  │   └── [★★★ TESTED]  étapes d'aujourd'hui (production) — tests/ops/test_deploy.py
  ├── check : ligne RESULT d'après la dernière ligne des parcours (R6)
  │   ├── [GAP]         ok → RESULT check ok steps=<n>
  │   ├── [GAP]         failed <rôle>:<étape> status=<code> → RESULT check failed …, code 14
  │   └── [GAP]         sortie inattendue ou contenu de page → step=inconnue, rien d'autre imprimé
  ├── reset
  │   ├── [GAP]         garde-fous (option, marque, projet, version en service)
  │   └── [GAP]         étapes, et état après un échec en cours de route
  ├── db-mode
  │   ├── [GAP]         passages voisins seulement, autres refusés
  │   ├── [GAP]         contrôles de chaque temps
  │   └── [GAP]         échec après réécriture : .env remis, SQL défait (R5)
  ├── [GAP]             ensure_db_roles après migrate, sans effet si tout y est
  └── [GAP]             watch : FILDEAU_DOMAIN à plusieurs noms (R10)
[+] deploy/bin/deploy_entry.py
  ├── [GAP]             --preprod : check admis ; sans option : check refusé
  └── [★★★ TESTED]      commandes d'aujourd'hui — tests/ops/test_deploy_entry.py
[+] deploy/server/bootstrap.sh
  ├── [★   TESTED]      textes du script seulement — tests/ops/test_compose_contract.py:224
  ├── [GAP]             deploy-key --preprod : deux lignes, celle de l'autre instance gardée
  └── [GAP]             preprod : marques, .env (COMPOSE_PROJECT_NAME) et demo.env en 0600
[+] deploy/compose.yaml
  ├── [GAP]             empreintes app, caddy et db inchangées avec les valeurs de la production (R9)
  └── [GAP]             valeurs de la préproduction valides (job quality)
[+] scripts/deploy_plan.sh (R7)
  ├── [★★★ TESTED]      contrôles d'aujourd'hui (déplacés avec leurs tests) — tests/ops/test_deploy_workflow.py:166
  └── [GAP]             job preprod, automatique, version déjà en production → « Rien à faire » (R3)
[+] .github/workflows/deploy.yml
  ├── [GAP]             route : variable absente → production seule (chemin d'aujourd'hui, R9)
  ├── [GAP]             route : target=preprod sans activation → refus, rien n'est envoyé
  ├── [GAP]             production : refus d'un digest différent de celui de la préproduction
  └── [GAP]             production : part seulement si passed=true quand la préproduction est sur la route
[+] apps/core/journeys.py et commandes
  ├── [GAP]             refus sans requête : FILDEAU_DATA_PROTECTED=1, compte non fictif, variable absente
  ├── [GAP]             liens de même origine des trois <nav>, sans tel:, mailto:, ancre ni déconnexion
  └── [GAP]             fictitious_check : nombre seulement, code 2 s'il y a un compte non fictif
[+] Rôles de la base (PostgreSQL réel)
  ├── [GAP]             runtime : INSERT admis ; UPDATE, DELETE, TRUNCATE du journal refusés
  ├── [GAP]             propriétaire : refus par les déclencheurs
  ├── [GAP]             SQL rejoué sans effet ; table future accessible au rôle d'exécution
  └── [GAP]             retour protected → runtime → single

USER FLOWS
[+] Mise en ligne automatique, préproduction activée
  ├── [GAP] [→E2E] (headless) préproduction ok → production avec le même digest (quickstart 4.8, sur le serveur)
  ├── [GAP] [→E2E] (headless) parcours en échec → production non essayée (quickstart 4.9, sur le serveur)
  └── [★★★ TESTED]  préproduction non activée → chemin d'aujourd'hui — tests/ops/test_deploy_workflow.py:166
[+] Parcours essentiels (live_server)
  ├── [GAP]         trois rôles ok, code à usage unique compris
  ├── [GAP]         code refusé → arrêt, aucun second envoi (R8)
  ├── [GAP]         mot de passe refusé → un seul envoi (R8)
  ├── [GAP]         lien du menu en erreur → failed <rôle>:menu
  ├── [GAP]         technicien → 403 sur /suivi/
  └── [GAP]         déconnexion par POST, puis page protégée → connexion
[+] Bouton
  ├── [GAP]         target=preprod : deploy, rollback, deploy
  └── [★★★ TESTED]  rollback de la production — tests/ops/test_deploy_workflow.py:273

COVERAGE: 6/54 paths tested (11%)  |  Code paths: 4/43 (9%)  |  User flows: 2/11 (18%)
QUALITY: ★★★:5 ★★:0 ★:1  |  GAPS: 48 (2 E2E, 0 eval)
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

Pas de changement d'invite ni d'appel à un modèle : aucune évaluation.

**Tests à ajouter** (exigences des comportements approuvés ; aucun nouveau choix de politique) :

- `tests/ops/test_preprod_instance.py` (unitaires, faux serveur) : choix de l'instance et marques ; `COMPOSE_PROJECT_NAME` ; commandes refusées ; `compose.yaml` de la production avec le projet et le `.env` de l'instance ; verrou de l'hôte (pris, libéré, deux instances) ; hôte du contrôle de santé ; étape `fictitious` (refus, sautée au premier déploiement) ; `--maintenance` à toute heure en préproduction.
- `tests/ops/test_preprod_check_reset.py` (unitaires) : ligne `RESULT check` (réussite, échec, sortie inattendue) ; garde-fous et étapes de `reset`, état après un échec.
- `tests/ops/test_db_mode.py` (unitaires) : passages voisins, refus, contrôles, retour de `config/.env` et du SQL après un échec.
- `tests/ops/test_db_roles.py` (intégration, PostgreSQL 18 réel, `psql` nécessaire) : SQL des rôles et des déclencheurs, rejoué sans effet, refus, table future, retour.
- `tests/ops/test_deploy_entry.py` (étendu) : `--preprod` et `check`.
- `tests/ops/test_deploy_workflow.py` (étendu) : tests du plan exécutés sur `scripts/deploy_plan.sh` ; route (variable absente, `target=preprod` sans activation) ; « Rien à faire » du job `preprod` ; digest identique et `passed=true` exigés par la production.
- `tests/ops/test_bootstrap_keys.py` (unitaire, `bash`) : `deploy-key --preprod` garde la ligne de l'autre instance.
- `tests/ops/test_compose_contract.py` (étendu) : empreintes de `app`, `caddy` et `db` identiques avec les valeurs de la production ; valeurs de la préproduction valides.
- `tests/ops/test_watch.py` (étendu) : `FILDEAU_DOMAIN` à plusieurs noms.
- `tests/core/test_essential_journeys.py` (intégration, `live_server`) : trois rôles ; refus sans requête ; code refusé sans second envoi ; mot de passe refusé une seule fois ; lien en erreur ; refus attendu du technicien ; déconnexion par POST.
- Parcours sur le serveur (quickstart 4.8 et 4.9) : preuves du run, pas de test automatique (serveur réel).

Tests rendus obsolètes : aucun ; les tests de l'étape du plan suivent le script (R7).

Contrat de non-régression du chemin actuel : R9 (D10).

Plan de test pour `/qa` : `~/.gstack/projects/jpfroud-fildeau/jpfro-t4-preprod-prod-eng-review-test-plan-20261219-081451.md`.

Dispositions : exigences de test des comportements approuvés (R1 à R11), sans question ; R9 (D10, A).

### 4. Performance

1. [INFORMATIONAL] (confidence: 7/10) `specs/013-preprod-prod/spec.md:193` — SC-004 (5 minutes au plus) : le job de déploiement d'aujourd'hui dure 68 à 83 s (runs 50397733439 et 50399967412, `docs/plans/current.md:430`, `docs/plans/current.md:500`), les parcours moins d'une minute [estimated], et l'attente d'une nouvelle période du code 30 s au plus (R8) : la préproduction ajoute environ 3 minutes ; sans objet.
2. [INFORMATIONAL] (confidence: 7/10) `specs/013-preprod-prod/research.md:125` — mémoire : 6,25 Go de limites sur 8 Go pendant un remplacement de la production avec la préproduction au repos ; R4 empêche qu'un remplacement ou des parcours de la préproduction croisent un remplacement ou la restauration d'essai de la production. Mémoire réelle relevée à l'installation (quickstart 4.11) ; sans objet.
3. [INFORMATIONAL] (confidence: 6/10) `specs/013-preprod-prod/plan.md:89` (étape 5 des parcours) — chaque passage ajoute une demande fictive et des lignes au journal, que le mode `protected` garde jusqu'à `reset` ; une dizaine de passages par jour [estimated], quelques milliers de lignes par mois : négligeable, `reset` à volonté ; sans question.
4. [INFORMATIONAL] (confidence: 6/10) `specs/013-preprod-prod/plan.md:84` — environ 50 requêtes par passage [estimated] (trois rôles, une douzaine de liens et quelques ressources chacun) sur les 12 fils de gunicorn (`Dockerfile:92`, `Dockerfile:93`) de la préproduction : négligeable ; sans objet.

Dispositions : 1, 2 et 4 sans objet ; 3 noté.

### Outside voice

Codex absent (`CODEX_MODE: not_installed`) : relecteur natif lancé en arrière-plan (sous-agent Plan, même invite de revue) avec une minuterie de cinq minutes. La minuterie a fini la première ; le relecteur a été arrêté (arrêt confirmé), sans rapport complet. Outside voice unavailable: no complete report within five minutes (OUTSIDE_VOICE_UNAVAILABLE). Aucun constat extérieur, aucune tension entre relecteurs ; résultat consigné (`codex-plan-review` : status unavailable, source none, outside_status unavailable). Couverture extérieure manquante, jamais comptée comme propre : la revue de sécurité dédiée et `/gstack-review` du diff restent à faire avant la PR.

### Amendements de la revue (appliqués au plan, à la recherche, au modèle, au contrat et au quickstart)

- R1 : une seule copie des fichiers d'exploitation, celle de la production ; `files` inchangé ; `bootstrap.sh preprod` crée seulement les dossiers de données.
- R2 : `/healthz` interrogé avec le premier hôte de `DJANGO_ALLOWED_HOSTS` du conteneur.
- R3 : le job `preprod` lit la version de la production avant de rien toucher (automatique) ; `DEPLOY_DOMAIN` dans les deux environnements au passage au domaine du client.
- R4 : verrou de l'hôte pour `deploy`, `rollback`, `reset`, `db-mode`, `check` et `restore-test`.
- R5 : `db-mode` remet `config/.env` et défait le SQL après un échec.
- R6 : seule la commande `fildeau` écrit la ligne `RESULT check` ; la commande des parcours imprime `ok …` et `failed …`.
- R7 : `scripts/deploy_plan.sh` commun aux deux jobs, avec les tests de l'étape actuelle.
- R8 : un seul envoi par mot de passe et par code, nouvelle période avant le premier code, arrêt au premier refus.
- R9 : contrat de non-régression du chemin actuel (ledger).
- R10 : `watch` et les alertes acceptent un domaine à plusieurs noms.
- R11 : `COMPOSE_PROJECT_NAME=fildeau-preprod` dans le `.env` de la préproduction, vérifié par `fildeau`.
- Sans question : procédure du journal protégé (runbook, ADR-0007) ; note FR-024 sur le groupe de concurrence (runbook, « Pour JP ») ; liens des parcours et déconnexion par POST ; état de `reset` après un échec ; règle « compte fictif » dans une seule fonction ; corrections de fait (identifiants du registre, hôte avec un port).

## Decision ledger

Toutes les réponses ci-dessous sont des décisions automatiques autorisées par la consigne du lot (session parente, 19.12.2026 : « Spec Kit complet, revue du plan avant de coder ») et par la consigne de JP du 18.12.2026 (l'agent prend les options recommandées et les consigne) ; elles restent « proposé (agent), à valider au premier usage ».

### R1: Une seule copie des fichiers d'exploitation
Finding: Step 0 n°1, INFORMATIONAL, confidence 7/10, `specs/013-preprod-prod/plan.md:53` (avant), relecteur natif
Plan baseline: proposition d'origine — l'étape `files` installe `compose.yaml`, le Caddyfile, `db-init/` et `bin/` dans chaque instance présente, avec un dossier `deploy/` sous `/srv/fildeau-preprod`
Runtime evidence: `Ops.compose_file` lit `self.root / "deploy" / "compose.yaml"` (`deploy/bin/fildeau.py:556`) ; montages relatifs `./caddy` et `./db-init` (`deploy/compose.yaml:88`, `deploy/compose.yaml:132`) ; `install_files` (`deploy/server/bootstrap.sh:328`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 fichiers d'exploitation | une copie par instance (pending) | une copie par instance, `install_files` modifiée | une seule copie (production), `files` inchangé |
Question D2:
D2 — Structure des fichiers d'exploitation. Project: Fildeau, lot T4. ELI10 : la préproduction a besoin des mêmes fichiers de déploiement que la production ; deux copies doivent rester égales à chaque installation, une seule copie ne peut pas diverger. Stakes : une préproduction qui essaie un autre `compose.yaml` que celui de la production, donc un essai qui ne prouve rien. Recommendation: B because une seule copie supprime la liste tenue à la main et laisse `files` tel qu'il est. Pending remedies not decided here: R2–R11. Note: options differ in kind, not coverage — no completeness score.
Header: Structure
Options:
A) Original arrangement
`files` copie `compose.yaml`, le Caddyfile, `db-init/` et `bin/` dans chaque instance ; `install_files` modifiée ; un dossier `deploy/` de plus sous `/srv/fildeau-preprod`.
B) Smaller arrangement (recommended)
`fildeau` lit `/srv/fildeau/deploy/compose.yaml` pour les deux instances ; montages relatifs communs ; chemins des données par `FILDEAU_ROOT` ; `install_files` inchangée ; effort CC ~10 min.
State: approved
Actual answer: B) Smaller arrangement — décision automatique autorisée (19.12.2026)
Accepted scope: `Ops.deploy_dir` vaut `/srv/fildeau/deploy` pour les deux instances (`compose_file` = `deploy_dir / "compose.yaml"`) ; `/srv/fildeau-preprod` garde seulement `config/`, `data/`, `state/`, `backups/` et `restore-test/` ; `bootstrap.sh files` inchangé ; étape 2.2 du « Rollout » sans second `files` ; tests dans `tests/ops/test_preprod_instance.py`
History: none

### R2: Hôte du contrôle de santé tiré de l'application
Finding: Architecture n°1, CRITICAL, confidence 9/10, `deploy/bin/fildeau.py:1088`, relecteur natif (essai Django du 19.12.2026)
Plan baseline: proposition d'origine — `FILDEAU_DOMAIN=:80` en préproduction (`specs/013-preprod-prod/data-model.md:33`, avant) ; contrôle de santé inchangé
Runtime evidence: `HEALTH_SCRIPT` envoie l'hôte reçu en argument (`deploy/bin/fildeau.py:182`) ; `serves()` passe `FILDEAU_DOMAIN` (`deploy/bin/fildeau.py:1088`) ; essai : Django 5.2.20 refuse `:80` et `a.example.ch,b.example.ch` (`DisallowedHost`), admet `localhost` et `localhost:8798`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R2 hôte de `/healthz` | `FILDEAU_DOMAIN` tel quel (pending) | premier nom de `DJANGO_ALLOWED_HOSTS` du conteneur | clé `FILDEAU_HEALTH_HOST` à part |
Question D3:
D3 — Hôte du contrôle de santé. Project: Fildeau, lot T4. ELI10 : avant de basculer, `fildeau` demande à la nouvelle version si elle est saine en se présentant sous un nom ; Django refuse les noms qu'il ne connaît pas, et `:80` n'en est pas un. Stakes : chaque remplacement de la préproduction échoue après 120 s, donc aucune version ne passe en production ; même panne en production le jour où le domaine aura deux noms. Recommendation: A because l'application dit elle-même quels noms elle accepte : une seule source, aucune clé de plus. Completeness: A 10/10, B 8/10.
Header: Santé
Options:
A) Hôte admis par l'application (recommended)
Le script de santé lit le premier nom de `DJANGO_ALLOWED_HOSTS` dans l'environnement du conteneur ; production inchangée (domaine) ; préproduction `localhost` ; effort CC ~10 min.
B) Clé de réglage à part
Nouvelle clé `FILDEAU_HEALTH_HOST` dans `config/.env`, à tenir égale aux hôtes admis.
State: approved
Actual answer: A) Hôte admis par l'application — décision automatique autorisée (19.12.2026)
Accepted scope: `HEALTH_SCRIPT` lit le premier nom de `DJANGO_ALLOWED_HOSTS` dans l'environnement du conteneur, sans argument ; même règle pour l'application temporaire de la répétition ; premier nom vide, `*` ou commençant par un point : le script échoue tout de suite avec un motif clair, sans attendre 120 s ; `:80` jamais envoyé ; tests : `localhost` en préproduction, premier nom pour plusieurs noms, un seul nom inchangé (`tests/ops/test_preprod_instance.py`)
History: none

### R3: La préproduction lit la version de la production
Finding: Architecture n°2, INFORMATIONAL, confidence 8/10, `specs/013-preprod-prod/research.md:55` (avant), relecteur natif
Plan baseline: scénario 6 de US1 (`specs/013-preprod-prod/spec.md:46`) : « Rien à faire » sans toucher à la préproduction ; recherche R4 (avant) : contrôle au job de la production seulement
Runtime evidence: étape du plan d'aujourd'hui : « Rien à faire » si la version est déjà en service, en automatique (`.github/workflows/deploy.yml:140`) ; site muet en automatique : rien n'est déployé (`.github/workflows/deploy.yml:150`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R3 version déjà en production | contrôle au job de la production (pending) | lue dès le job `preprod`, par la sonde publique | lue par SSH, commande ouverte à la clé de la préproduction |
Question D4:
D4 — Où lire la version déjà en production. Project: Fildeau, lot T4. ELI10 : quand GitHub relance la même version, il doit voir qu'elle est déjà en production avant d'essayer quoi que ce soit, comme aujourd'hui. Stakes : une préproduction redéployée et des parcours relancés pour rien, et un scénario de la spec non tenu. Recommendation: A because la sonde publique existe déjà et ne donne aucun droit de plus à la clé de la préproduction. Completeness: A 10/10, B 7/10.
Header: Version
Options:
A) Sonde publique dès `preprod` (recommended)
Le job `preprod` lit la version de la production par `deploy_probe.py version` (`DEPLOY_DOMAIN` ou `DEPLOY_HOST` de son environnement) ; « Rien à faire » sans toucher à la préproduction ; site muet : refus comme aujourd'hui ; effort CC ~10 min.
B) Commande par SSH
Nouvelle commande ouverte à la clé de la préproduction, qui lit la version de la production sur le serveur.
State: approved
Actual answer: A) Sonde publique dès `preprod` — décision automatique autorisée (19.12.2026)
Accepted scope: script de plan, `--stage preprod` : version de la production lue par `deploy_probe.py version` avec `DEPLOY_DOMAIN` ou `DEPLOY_HOST` de l'environnement `preprod` ; en automatique, « Rien à faire » si elle est déjà en production, sans toucher à la préproduction ; site muet : refus en automatique, avertissement au bouton, comme aujourd'hui ; `DEPLOY_DOMAIN` mis à jour dans les deux environnements au passage au domaine du client (runbook) ; test dans `tests/ops/test_deploy_workflow.py`
History: none

### R4: Verrou commun aux deux instances
Finding: Architecture n°3, INFORMATIONAL, confidence 7/10, `deploy/bin/fildeau.py:782`, relecteur natif
Plan baseline: FR-007 (`specs/013-preprod-prod/spec.md:143`) et FR-013 (`specs/013-preprod-prod/spec.md:152`) ; groupe de concurrence `deploy-dev-partage` (plan)
Runtime evidence: un verrou par dossier `state/` (`deploy/bin/fildeau.py:782`) ; restauration d'essai sous ce même verrou (`deploy/bin/fildeau.py:2084`), minuterie à 04:00 (`deploy/server/bootstrap.sh:115`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 opérations croisées | verrou de l'instance seulement (pending) | verrou de l'hôte en plus, refus immédiat | verrou de l'hôte qui attend |
Question D5:
D5 — Verrou commun aux deux instances. Project: Fildeau, lot T4. ELI10 : deux remplacements en même temps peuvent dépasser la mémoire du serveur, et des parcours pendant un remplacement peuvent échouer à tort ; GitHub les sépare, mais pas une commande lancée à la main ni la restauration d'essai de la nuit. Stakes : mémoire du serveur dépassée pendant que les utilisateurs travaillent, ou une mise en production arrêtée sans raison. Recommendation: A because un refus immédiat (code 3) est déjà le comportement du verrou de l'instance, et l'opération refusée se relance. Completeness: A 10/10, B 9/10.
Header: Verrou
Options:
A) Verrou de l'hôte, refus immédiat (recommended)
`/srv/fildeau/state/host-lock`, pris en plus du verrou de l'instance par `deploy`, `rollback`, `reset`, `db-mode`, `check` et `restore-test` ; pris : code 3 ; `backup` exclu ; effort CC ~15 min.
B) Verrou de l'hôte qui attend
Même verrou, mais la seconde commande attend la fin de la première, avec un délai à fixer.
State: approved
Actual answer: A) Verrou de l'hôte, refus immédiat — décision automatique autorisée (19.12.2026)
Accepted scope: verrou non bloquant `/srv/fildeau/state/host-lock`, pris après le verrou de l'instance et rendu à la fin (succès, échec ou interruption) par `deploy`, `rollback`, `reset`, `db-mode`, `check` et `restore-test` des deux instances ; pris : code 3 ; `backup` exclu ; une restauration d'essai refusée par ce verrou échoue avec le code 3, comme aujourd'hui quand le verrou de l'instance est pris, et repasse à la minuterie suivante ; tests dans `tests/ops/test_preprod_instance.py`
History: none

### R5: Retour de `db-mode` après un échec
Finding: Architecture n°4, INFORMATIONAL, confidence 7/10, `specs/013-preprod-prod/plan.md:73` (avant), relecteur natif
Plan baseline: `db-mode` réécrit `config/.env`, puis remplace l'application (plan, « Rôles de la base »)
Runtime evidence: `rollout` garde l'ancienne version en cas d'échec (`deploy/bin/fildeau.py:1817`) ; écriture privée de `config/.env` (`deploy/bin/fildeau.py:417`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R5 échec d'un passage | `.env` déjà réécrit (pending) | ancien `.env`, SQL et application remis | `.env` écrit seulement après le succès |
Question D6:
D6 — Retour de `db-mode` après un échec. Project: Fildeau, lot T4. ELI10 : changer de mode, c'est changer à la fois un fichier de réglages et les droits de la base ; si la moitié seulement réussit, la mise en ligne suivante finirait le travail sans ses contrôles. Stakes : un passage de rôle à moitié fait, achevé en silence par une mise en ligne automatique, en production sans l'accord de JP. Recommendation: A because remettre l'état d'avant laisse une seule vérité, l'application en service. Completeness: A 10/10, B 7/10.
Header: db-mode
Options:
A) Tout remettre (recommended)
Ancien `config/.env` gardé ; échec après la réécriture : fichier remis (remplacement atomique), SQL du passage défait, application remise si elle a changé, `RESULT db-mode failed` ; effort CC ~15 min.
B) Écrire à la fin
`config/.env` écrit seulement après le succès ; le remplacement progressif lit alors un second fichier temporaire.
State: approved
Actual answer: A) Tout remettre — décision automatique autorisée (19.12.2026)
Accepted scope: `db-mode` garde une copie privée de l'ancien `config/.env` ; après un échec qui suit la réécriture : copie remise par remplacement atomique, SQL du passage défait, application remise par un remplacement progressif si elle avait changé, puis `RESULT db-mode failed step=<étape>` ; tests dans `tests/ops/test_db_mode.py`
History: none

### R6: Une seule ligne `RESULT check`, écrite par `fildeau`
Finding: Architecture n°5, INFORMATIONAL, confidence 7/10, `specs/013-preprod-prod/contracts/ops-preprod.md:144` (avant), relecteur natif
Plan baseline: `essential_journeys` imprime la ligne `RESULT check …` (contrat, avant) ; liste fixe des étapes (`specs/013-preprod-prod/data-model.md:101`, avant)
Runtime evidence: ligne d'échec écrite par `fildeau` : `RESULT <commande> failed step=… durations=…` (`deploy/bin/fildeau.py:2290`) ; image et serveur livrés séparément (`deploy` et `files`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R6 propriétaire de `RESULT check` | deux écrivains (pending) | `fildeau` seul, lit `ok …` et `failed …` | la commande des parcours seule, `fildeau` recopie |
Question D7:
D7 — Qui écrit la ligne `RESULT check`. Project: Fildeau, lot T4. ELI10 : GitHub lit une seule ligne pour savoir si les parcours ont réussi ; si deux programmes livrés à des moments différents l'écrivent, un jour leurs formats divergent. Stakes : un échec lu comme une réussite, ou une réussite jamais reconnue. Recommendation: A because `fildeau` écrit déjà toutes les lignes `RESULT`, et les parcours ne décrivent que leurs étapes. Completeness: A 10/10, B 7/10.
Header: RESULT
Options:
A) `fildeau` seul (recommended)
Parcours : `ok <rôle>:<étape>` puis, au premier échec, `failed <rôle>:<étape> status=<code>` ; `fildeau` lit la dernière ligne avec un motif strict, sans liste d'étapes ; sortie inattendue : `step=inconnue` ; effort CC ~10 min.
B) Parcours seuls
La commande des parcours écrit la ligne `RESULT check` ; `fildeau` la recopie telle quelle.
State: approved
Actual answer: A) `fildeau` seul — décision automatique autorisée (19.12.2026)
Accepted scope: parcours : `ok <rôle>:<étape>` par étape réussie, puis au premier échec `failed <rôle>:<étape> status=<code>` (code HTTP ou motif court) ; `fildeau` lit la dernière ligne avec un motif strict (`[a-z]+:[a-z]+`), sans liste d'étapes, et écrit seul `RESULT check` ; sortie inattendue : `step=inconnue` ; aucun contenu de page imprimé ; tests dans `tests/ops/test_preprod_check_reset.py` et `tests/core/test_essential_journeys.py`
History: none

### R7: Un seul script pour les contrôles du plan
Finding: Qualité n°1, INFORMATIONAL, confidence 8/10, `specs/013-preprod-prod/plan.md:93` (avant), relecteur natif
Plan baseline: « Le job reprend les contrôles de l'actuel » (plan, avant)
Runtime evidence: étape du plan de `.github/workflows/deploy.yml:96` à `.github/workflows/deploy.yml:158` ; tests qui l'exécutent (`tests/ops/test_deploy_workflow.py:193`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R7 contrôles du plan | recopiés dans le job `preprod` (pending) | `scripts/deploy_plan.sh` commun, tests déplacés | étape recopiée, tests doublés |
Question D8:
D8 — Contrôles du plan communs aux deux jobs. Project: Fildeau, lot T4. ELI10 : la règle « ne déployer qu'un commit de `main` avec une CI verte » doit être la même avant la préproduction et avant la production ; deux copies finissent par différer. Stakes : un job qui laisse passer ce que l'autre refuse, sans test pour le voir. Recommendation: A because l'étape est déplacée telle quelle et ses tests suivent : une seule règle, testée une fois. Completeness: A 10/10, B 6/10.
Header: Plan
Options:
A) Script commun (recommended)
`scripts/deploy_plan.sh --stage preprod|production`, appelé par les deux jobs ; contenu de l'étape d'aujourd'hui ; tests de `test_deploy_workflow.py` pointés sur le script ; effort CC ~15 min.
B) Deux copies
L'étape est recopiée dans le job `preprod`, et chaque test est doublé.
State: approved
Actual answer: A) Script commun — décision automatique autorisée (19.12.2026)
Accepted scope: `scripts/deploy_plan.sh` reprend l'étape de `.github/workflows/deploy.yml:96` à `.github/workflows/deploy.yml:158` sans changer son comportement pour la production ; `--stage preprod` ajoute seulement la lecture de R3 ; les deux jobs l'appellent ; les tests existants de `tests/ops/test_deploy_workflow.py` passent sur le script sans changer leurs assertions (R9 b)
History: none

### R8: Connexion des parcours sans nouvel essai
Finding: Qualité n°2, INFORMATIONAL, confidence 8/10, `apps/accounts/two_factor.py:548`, relecteur natif
Plan baseline: étapes 1 et 2 des parcours : connexion réelle, avec le code à usage unique pour la Direction et le Bureau (plan)
Runtime evidence: code déjà servi refusé et compté (`apps/accounts/two_factor.py:548`) ; 5 échecs libres, puis 15 minutes doublées jusqu'à 24 heures (`apps/accounts/two_factor.py:73`, `apps/accounts/two_factor.py:75`) ; codes de 30 s (`apps/accounts/two_factor.py:81`) ; `django-axes` : 5 échecs, 15 minutes (`config/settings.py:212`, `config/settings.py:213`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R8 essais de connexion | non dits (pending) | un envoi, nouvelle période, arrêt au premier refus | nouvel essai après 30 s |
Question D9:
D9 — Connexion des parcours. Project: Fildeau, lot T4. ELI10 : les parcours se connectent comme une vraie personne, avec un code qui change toutes les 30 secondes ; un code réutilisé ou un mot de passe refusé compte comme une tentative ratée, et cinq tentatives bloquent le compte. Stakes : un compte fictif bloqué jusqu'à 24 heures, et toutes les mises en production arrêtées pendant ce temps. Recommendation: A because un seul envoi ne peut jamais bloquer le compte, et `reset` le remet à neuf. Completeness: A 10/10, B 6/10.
Header: Connexion
Options:
A) Un seul envoi (recommended)
Un envoi par mot de passe et par code ; premier code au début d'une nouvelle période de 30 s ; arrêt au premier refus (`connexion` ou `code`) ; `reset` pour un compte bloqué ; effort CC ~10 min.
B) Nouvel essai
Après un refus, attendre la période suivante et renvoyer un code.
State: approved
Actual answer: A) Un seul envoi — décision automatique autorisée (19.12.2026)
Accepted scope: client des parcours sans nouvel essai ; attente du début d'une nouvelle période de 30 s avant le premier code ; chaque code envoyé une fois ; arrêt au premier refus sur l'étape `connexion` ou `code` ; `reset` remet un compte bloqué à neuf (runbook) ; tests : code refusé sans second envoi, mot de passe refusé une seule fois (`tests/core/test_essential_journeys.py`)
History: none

### R9: Contrat de non-régression du chemin actuel
Finding: Tests, CRITICAL (risque de régression), confidence 8/10, `.github/workflows/deploy.yml:96`, `deploy/compose.yaml:13`, relecteur natif
Plan baseline: FR-010 (`specs/013-preprod-prod/spec.md:149`) et SC-007 (`specs/013-preprod-prod/spec.md:196`) ; consigne du lot : le chemin actuel vers le dev partagé marche à chaque fusion jusqu'à la bascule
Runtime evidence: empreintes `config --hash` relevées avec les valeurs de la production (`specs/013-preprod-prod/research.md:22`) ; tests du plan du workflow (`tests/ops/test_deploy_workflow.py:166`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R9 non-régression | non dite (pending) | contrat écrit, assertions existantes gardées | tests existants seulement |
Question D10:
D10 — Contrat de non-régression. Project: Fildeau, lot T4. ELI10 : trois autres lots fusionnent pendant celui-ci, et chaque fusion doit continuer de partir en ligne comme aujourd'hui tant que la préproduction n'est pas activée. Stakes : une fusion d'un autre lot qui ne part plus en ligne, ou qui recrée un service du dev partagé (données réelles). Recommendation: A because les assertions existantes prouvent l'ancien comportement, les nouvelles seulement l'ajout. Completeness: A 10/10, B 7/10.
Header: Non-régression
Options:
A) Contrat écrit (recommended)
(a) empreintes `config --hash` de `app`, `caddy` et `db` identiques avec les valeurs de la production ; (b) sans la variable, route vers le job de la production seul, tests existants inchangés (déplacés sur le script) ; (c) `fildeau` et `deploy-entry` sans `--preprod` inchangés, `check` refusé ; (d) commande SSH de la production inchangée ; effort CC ~15 min.
B) Tests existants
Compter sur la suite actuelle sans contrat écrit.
State: approved
Actual answer: A) Contrat écrit — décision automatique autorisée (19.12.2026)
Accepted scope: assertions : (a) empreintes `config --hash` de `app`, `caddy` et `db` identiques avec les valeurs de la production (`tests/ops/test_compose_contract.py`) ; (b) sans `PREPROD_ENABLED`, route vers le job de la production seul et tests existants inchangés, déplacés sur le script (`tests/ops/test_deploy_workflow.py`) ; (c) avec les réglages d'aujourd'hui de la production, `fildeau` et `deploy-entry` sans `--preprod` inchangés, `check` refusé (`tests/ops/test_deploy.py`, `tests/ops/test_deploy_entry.py`) ; (d) commande SSH de la production inchangée (`tests/ops/test_deploy_workflow.py`) ; aucune assertion existante modifiée, sauf le chemin du script (R7)
History: none

### R10: Domaine à plusieurs noms pour `watch` et les alertes
Finding: Architecture n°1 (même cause que R2, en production), INFORMATIONAL, confidence 8/10, `deploy/bin/fildeau.py:1504`, relecteur natif
Plan baseline: procédure du domaine du client : `FILDEAU_DOMAIN` à deux noms (`specs/013-preprod-prod/research.md:131`)
Runtime evidence: `watch` sonde `https://<domaine>/healthz` (`deploy/bin/fildeau.py:1504`) ; alertes et certificat par le domaine (`deploy/bin/fildeau.py:1325`, `deploy/bin/fildeau.py:1461`, `deploy/bin/fildeau.py:1542`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R10 domaine à plusieurs noms | un nom seulement (pending) | premier nom sondé, certificat de chaque nom | changement de code au passage au domaine |
Question D11:
D11 — `watch` avec un domaine à plusieurs noms. Project: Fildeau, lot T4. ELI10 : le jour où le site aura son vrai nom en plus de l'actuel, la surveillance doit savoir quel nom appeler et vérifier le certificat de chacun. Stakes : une surveillance qui signale une panne le jour du passage au domaine du client, ou qui ne voit pas un certificat expiré. Recommendation: A because la procédure de JP n'aura alors besoin d'aucun changement de code. Completeness: A 10/10, B 6/10.
Header: Domaine
Options:
A) Prêt dès maintenant (recommended)
`watch` sonde le premier nom ; certificat contrôlé pour chaque nom ; comportement inchangé pour un seul nom ; effort CC ~15 min.
B) Plus tard
Changer `watch` au moment du passage au domaine du client.
State: approved
Actual answer: A) Prêt dès maintenant — décision automatique autorisée (19.12.2026)
Accepted scope: `watch` et les alertes découpent `FILDEAU_DOMAIN` sur les virgules ; sonde du premier nom ; certificat contrôlé pour chaque nom ; un seul nom : comportement inchangé ; test dans `tests/ops/test_watch.py`
History: none

### R11: Projet Compose fixé dans le `.env` de la préproduction
Finding: Architecture n°8, INFORMATIONAL, confidence 8/10, `deploy/compose.yaml:13`, relecteur natif (essai Compose du 19.12.2026)
Plan baseline: projet `fildeau-preprod` imposé par `fildeau` (plan, « Commande `fildeau` consciente de l'instance »)
Runtime evidence: `name: fildeau` (`deploy/compose.yaml:13`) ; `compose_base` impose `--project-name`, `--file` et `--env-file` (`deploy/bin/fildeau.py:649`) ; essai Compose 5.6.1 : `COMPOSE_PROJECT_NAME` du fichier `--env-file` l'emporte sur `name:`, l'option `--project-name` sur les deux
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R11 projet d'une commande à la main | `name: fildeau` du fichier (pending) | `COMPOSE_PROJECT_NAME=fildeau-preprod` dans le `.env`, vérifié | `name:` retiré du fichier |
Question D12:
D12 — Projet Compose d'une commande lancée à la main. Project: Fildeau, lot T4. ELI10 : le fichier Compose porte le nom du projet de la production ; une commande tapée à la main avec les réglages de la préproduction viserait la production. Stakes : services du dev partagé recréés avec les réglages et les dossiers de la préproduction, donc une coupure. Recommendation: A because le `.env` de la préproduction porte alors son propre nom, et rien ne change pour la production. Completeness: A 10/10, B 7/10.
Header: Projet
Options:
A) Nom dans le `.env` (recommended)
`bootstrap.sh preprod` écrit `COMPOSE_PROJECT_NAME=fildeau-preprod` ; `fildeau` refuse (code 2) un `.env` de la préproduction où il manque ou diffère, et un `.env` de la production qui le définit ; effort CC ~10 min.
B) Retirer `name:`
`compose.yaml` sans `name:` ; une commande à la main prend alors le nom du dossier (`deploy`) pour les deux instances.
State: approved
Actual answer: A) Nom dans le `.env` — décision automatique autorisée (19.12.2026)
Accepted scope: `bootstrap.sh preprod` écrit `COMPOSE_PROJECT_NAME=fildeau-preprod` ; la vérification de l'environnement de `fildeau` refuse (code 2) un `.env` de la préproduction où il manque ou diffère, et un `.env` de la production qui le définit ; `compose.yaml` inchangé (empreintes de R9 a) ; tests dans `tests/ops/test_preprod_instance.py`
History: none

Approval readiness: PASS — R1 (D2, B), R2 (D3, A), R3 (D4, A), R4 (D5, A), R5 (D6, A), R6 (D7, A), R7 (D8, A), R8 (D9, A), R9 (D10, A), R10 (D11, A), R11 (D12, A) : décisions automatiques autorisées du 19.12.2026. Amendements sans question rattachés à leur contrat : clarification 4 et D-070 (procédure du journal protégé), FR-024 (note sur le groupe de concurrence), FR-014 (liens des `<nav>` et déconnexion par POST), D-247 (état de `reset` après un échec), FR-016 (règle « compte fictif » dans une seule fonction), corrections de fait (identifiants du registre, hôte avec un port). Aucune réponse en attente.

## Revue : sorties

### NOT in scope
- Domaine du client (DNS, coût) : procédure prête, geste et coût pour JP (FR-019, research.md R10).
- Verrouillage des copies de sauvegarde (D-063) : procédure prête, choix et coût pour JP.
- Rôle de base en deux temps sur la production (EXC-01, D-070) : outillé et essayé en préproduction, appliqué à la production seulement avec l'accord de JP.
- Restauration sur un serveur temporaire : procédure prête, coût pour JP.
- Approbation de la production (FR-024) : simple réglage de GitHub, à activer par JP ; comportement du groupe de concurrence à vérifier ce jour-là.
- Surveillance externe, copie hors du serveur, relève des bons et notifications pour la préproduction : inutiles avec des données fictives.
- Serveur séparé pour la préproduction : écarté (coût, research.md R1).
- Mise en production automatique après le passage réel en production (principe V) : JP tranche (Complexity Tracking).

### What already exists
Voir Step 0 (tableau des réutilisations). Aucune extraction de code commun hors de R7, qui déplace l'étape du plan telle quelle avec ses tests. Le déploiement, le remplacement progressif, la sauvegarde, la répétition, la porte SSH, la sonde et les données fictives sont repris tels qu'ils sont ; la préproduction les appelle avec son option, sa marque et sa racine. La règle « compte fictif » est réunie dans une fonction de `apps/core/journeys.py` (deux appelants).

### Diagrams
```
Mise en ligne (.github/workflows/deploy.yml)
  route (sans secret) : vars.PREPROD_ENABLED ?
    non ─► deploy (production) : scripts/deploy_plan.sh --stage production ─► chemin d'aujourd'hui (R9)
    oui ─► preprod (environnement preprod, clé de la préproduction)
             scripts/deploy_plan.sh --stage preprod :
               commit sur main ? CI Success ? main avancé ? ─► sinon « Rien à faire » ou refus
               version de la production (sonde publique) = commit ? ─► « Rien à faire » (R3)
             ssh ─► deploy-entry --preprod ─► fildeau --preprod deploy sha256:…
               verrou de l'hôte, puis verrou de l'instance (R4)
               fictitious_check ─► sauvegarde vérifiée ─► répétition ─► migrate (propriétaire)
               ─► ensure_db_roles ─► remplacement progressif (santé : 1er hôte admis, localhost ; R2)
             ssh ─► deploy-entry --preprod ─► fildeau --preprod check
               conteneur jetable ─► essential_journeys ─► http://caddy, hôte localhost
               lignes ok …, dernière ligne failed … ─► RESULT check écrite par fildeau (R6)
             deux RESULT ok ─► passed=true, digest
           deploy (production) : passed=true et même digest ─► fildeau deploy (comme aujourd'hui)
           sinon ─► production non essayée, run en échec avec l'étape

db-mode (un temps à la fois ; single ⇸ protected refusé)
  single ⇄ runtime ⇄ protected
  passage : sauvegarde vérifiée ─► SQL ─► config/.env réécrit (copie gardée) ─► remplacement progressif ─► contrôles
  échec après la réécriture ─► config/.env remis, SQL défait, application remise ─► RESULT db-mode failed (R5)
```
Diagrammes en commentaire dans le code : `deploy/bin/fildeau.py` (choix de l'instance et verrous ; passages de `db-mode`), `scripts/deploy_plan.sh` (étapes et sorties).

### Failure modes
| Chemin | Échec réaliste | Test | Traitement | Visible |
|---|---|---|---|---|
| Remplacement de la préproduction | hôte du contrôle de santé refusé par Django | `tests/ops/test_preprod_instance.py` | premier hôte admis par l'application (R2) | sans objet après correction ; sinon `RESULT deploy failed` avec l'étape |
| Parcours | code à usage unique refusé (horloge, rejeu) | `tests/core/test_essential_journeys.py` | arrêt sans second envoi (R8) | `RESULT check failed step=<rôle>:code` |
| Parcours | lien du menu en erreur (version cassée) | `tests/core/test_essential_journeys.py` | arrêt, production non essayée | `RESULT check failed step=<rôle>:menu` |
| Parcours | compte fictif bloqué | `tests/core/test_essential_journeys.py` | arrêt ; `reset` au runbook | `RESULT check failed step=<rôle>:connexion` |
| Opérations croisées | remplacement et restauration d'essai, ou commande à la main | `tests/ops/test_preprod_instance.py` | verrou de l'hôte (R4) | code 3, « verrou pris » |
| `db-mode` | échec après la réécriture de `config/.env` | `tests/ops/test_db_mode.py` | fichier, SQL et application remis (R5) | `RESULT db-mode failed step=<étape>` |
| Données | compte non fictif dans la base de la préproduction | `tests/ops/test_preprod_instance.py` | refus avant la sauvegarde | `RESULT deploy failed`, code 2 |
| Workflow | version déjà en production | `tests/ops/test_deploy_workflow.py` | « Rien à faire » dès le job `preprod` (R3) | résumé du run |
| Workflow | site muet | `tests/ops/test_deploy_workflow.py` | refus en automatique, comme aujourd'hui | résumé du run |
| Workflow | digest différent entre les deux jobs | `tests/ops/test_deploy_workflow.py` | refus du job de la production | run en échec |
| Commande à la main | `docker compose` avec le `.env` de la préproduction | `tests/ops/test_preprod_instance.py` | `COMPOSE_PROJECT_NAME` (R11) | vise la préproduction |
| `reset` | échec en cours de route | `tests/ops/test_preprod_check_reset.py` | préproduction arrêtée, relancer `reset` | `RESULT reset failed step=<étape>` |
| Journal protégé | migration de données qui modifie le journal | `tests/ops/test_db_roles.py` | refus du déclencheur dès la répétition | `RESULT deploy failed`, production non essayée |
| Clés | `deploy-key --preprod` qui effacerait la clé de la production | `tests/ops/test_bootstrap_keys.py` | deux lignes, une par instance | sans objet |

Critical gaps: 0.

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| Instance, verrous, santé, `db-mode`, `check`, `reset`, porte SSH, clés | `deploy/` | — |
| Parcours et données fictives | `apps/core/`, `apps/accounts/` | — |
| Workflow et script de plan | `.github/workflows/`, `scripts/` | contrat de `check` et de la porte (étape 1) |
| Documentation | `docs/`, `specs/` | les trois étapes |

**Parallel lanes:** Lane A : `deploy/` ; Lane B : `apps/` (indépendante) ; Lane C : workflow et script, après le contrat de A.
**Execution order:** une seule session de lot, dans un seul dossier : A, puis B, puis C, puis la documentation, chaque tranche testée avant la suivante.
**Conflict flags:** `deploy/bin/fildeau.py` est aussi modifié par F5 (`origin/f5-chantiers`, `watch`) : mettre la branche à jour avec `main` après sa fusion, garder les deux côtés. Le menu de `apps/core/templates/base.html` change avec F5 et F8 : les parcours lisent les liens des `<nav>` sans liste écrite, donc rien à recopier.

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports par défaut (fonctionnalité ~30x, tests ~50x, architecture ~5x).

- [ ] **T1 (P1, human: ~4h / CC: ~20min)** — deploy (instance) — Choix de l'instance, une seule copie des fichiers d'exploitation, `COMPOSE_PROJECT_NAME` vérifié, commandes refusées en préproduction
  - Surfaced by: Step 0 n°1 (R1), Architecture n°8 (R11)
  - Files: `deploy/bin/fildeau.py`, `deploy/server/bootstrap.sh`, `tests/ops/test_preprod_instance.py`
  - Verify: `pytest tests/ops/test_preprod_instance.py -q`
- [ ] **T2 (P1, human: ~2h / CC: ~10min)** — deploy (santé) — Hôte de `/healthz` tiré de `DJANGO_ALLOWED_HOSTS` du conteneur
  - Surfaced by: Architecture n°1 (R2)
  - Files: `deploy/bin/fildeau.py`, `tests/ops/test_preprod_instance.py`
  - Verify: `pytest tests/ops/test_preprod_instance.py -q -k health`
- [ ] **T3 (P1, human: ~2h / CC: ~15min)** — deploy (verrous) — Verrou de l'hôte pour `deploy`, `rollback`, `reset`, `db-mode`, `check` et `restore-test`
  - Surfaced by: Architecture n°3 (R4)
  - Files: `deploy/bin/fildeau.py`, `tests/ops/test_preprod_instance.py`
  - Verify: `pytest tests/ops/test_preprod_instance.py -q -k lock`
- [ ] **T4 (P1, human: ~6h / CC: ~30min)** — deploy (rôles) — Modes de la base, `ensure_db_roles`, `db-mode` qui remet tout après un échec
  - Surfaced by: Architecture n°4 (R5) et n°7 (journal protégé)
  - Files: `deploy/bin/fildeau.py`, `tests/ops/test_db_mode.py`, `tests/ops/test_db_roles.py`
  - Verify: `pytest tests/ops/test_db_mode.py tests/ops/test_db_roles.py -q` (PostgreSQL 18 réel)
- [ ] **T5 (P1, human: ~6h / CC: ~30min)** — core (parcours) — Client des parcours, `essential_journeys`, `fictitious_check`, sortie `ok`/`failed`, un seul envoi par code
  - Surfaced by: Architecture n°5 (R6), Qualité n°2 (R8) et n°3 (liens, déconnexion)
  - Files: `apps/core/journeys.py`, `apps/core/management/commands/essential_journeys.py`, `apps/core/management/commands/fictitious_check.py`, `apps/accounts/management/commands/seed_demo.py`, `tests/core/test_essential_journeys.py`
  - Verify: `pytest tests/core/test_essential_journeys.py -q`
- [ ] **T6 (P1, human: ~3h / CC: ~15min)** — deploy (`check`, `reset`) — Ligne `RESULT check` écrite par `fildeau`, étapes de `reset` et état après un échec
  - Surfaced by: Architecture n°5 (R6), Qualité n°4
  - Files: `deploy/bin/fildeau.py`, `tests/ops/test_preprod_check_reset.py`
  - Verify: `pytest tests/ops/test_preprod_check_reset.py -q`
- [ ] **T7 (P1, human: ~2h / CC: ~10min)** — deploy (porte SSH, clés) — `deploy-entry --preprod` ; `deploy-key --preprod` garde la ligne de l'autre instance
  - Surfaced by: Tests (chemins de `deploy_entry.py` et de `bootstrap.sh`)
  - Files: `deploy/bin/deploy_entry.py`, `deploy/server/bootstrap.sh`, `tests/ops/test_deploy_entry.py`, `tests/ops/test_bootstrap_keys.py`
  - Verify: `pytest tests/ops/test_deploy_entry.py tests/ops/test_bootstrap_keys.py -q`
- [ ] **T8 (P1, human: ~6h / CC: ~30min)** — workflow — `scripts/deploy_plan.sh` commun, route, job `preprod`, version de la production lue d'abord, digest identique exigé
  - Surfaced by: Architecture n°2 (R3), Qualité n°1 (R7)
  - Files: `scripts/deploy_plan.sh`, `.github/workflows/deploy.yml`, `tests/ops/test_deploy_workflow.py`
  - Verify: `pytest tests/ops/test_deploy_workflow.py -q`
- [ ] **T9 (P1, human: ~3h / CC: ~15min)** — non-régression — Contrat R9 (a) à (d) du chemin actuel
  - Surfaced by: Tests (R9)
  - Files: `deploy/compose.yaml`, `tests/ops/test_compose_contract.py`, `tests/ops/test_deploy_workflow.py`, `tests/ops/test_deploy_entry.py`, `tests/ops/test_deploy.py`
  - Verify: `pytest tests/ops -q` (assertions existantes inchangées, sauf le chemin du script)
- [ ] **T10 (P2, human: ~2h / CC: ~15min)** — deploy (`watch`) — Domaine à plusieurs noms : premier nom sondé, certificat de chaque nom
  - Surfaced by: Architecture n°1 (R10)
  - Files: `deploy/bin/fildeau.py`, `tests/ops/test_watch.py`
  - Verify: `pytest tests/ops/test_watch.py -q`
- [ ] **T11 (P1, human: ~4h / CC: ~20min)** — documentation — Runbook (préproduction, bascule, journal protégé, note FR-024, `reset` après un échec, effacement de la nuit), ADR-0007, contrat `ops.md`
  - Surfaced by: Architecture n°6 et n°7, Qualité n°4
  - Files: `docs/operations/runbook.md`, `docs/adr/0007-preproduction.md`, `specs/001-v1-intervention-complete/contracts/ops.md`
  - Verify: relecture des commandes et des chemins du runbook contre le code ; Gitleaks avant le premier envoi

_No new tasks from Performance._ (la mémoire réelle est relevée à l'installation, étape 2.8 du « Rollout »)

Ces tâches sont reprises dans `tasks.md` (Spec Kit possède la liste ; ce tableau en donne l'origine).

### Unresolved decisions
Aucune : chaque choix de cette revue a une réponse (décisions automatiques autorisées du 19.12.2026).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 8/8 applicable rows emitted (`PLAN_REALITY: phase=eng rows=8/8 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 8 issues found
- Code Quality Review: 6 issues found
- Test Review: diagram produced, 48 gaps identified
- Performance Review: 4 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de `TODOS.md` ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`, les points de JP dans le compte rendu « Pour JP »)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback launched, no complete report within five minutes (unavailable) ; outside coverage unavailable
- Parallelization: 3 lanes, 2 parallel / 1 sequential (exécutées en séquence par la session du lot)
- Lake Score: 10/10 = answers picking a 10/10 option / answers scored for Completeness

Suppressed findings: none.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback gave no complete report within five minutes) | 0 findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 66 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback launched in the background and stopped when the five-minute timer finished first, without a complete report; no outside findings and no outside coverage claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (66 findings mapped to tasks T1–T11, every decision approved by authorized auto-decision) — eng review required

NO UNRESOLVED DECISIONS
