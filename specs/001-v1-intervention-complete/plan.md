# Implementation Plan: V1 — une intervention complète, de la demande à la facturation

**Branch**: `001-v1-intervention-complete` | **Date**: 2026-12-11 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-v1-intervention-complete/spec.md`

## Summary

Application web de suivi des interventions (demande → planification → téléphone du technicien → contrôle → « À facturer » → exports), pour une dizaine d'utilisateurs. Approche validée par JP (D-002, 11.12.2026) : monolithe **Django 5.2 LTS** rendu côté serveur, interactivité **HTMX**, **PostgreSQL 18**, exécution **Docker Compose** sur le VPS (gunicorn, PostgreSQL, **Caddy** pour HTTPS), sauvegardes **restic**, CI GitHub Actions avec gate « CI Success », une image unique publiée sur GHCR et déployée par digest via un bouton (workflow manuel).

Ce plan couvre toute la V1 ; **L0 (socle durable, CA-10 à CA-12) est détaillé** car livré en premier. Les livraisons L1 à L6 sont esquissées et seront précisées au début de chacune (même spec, `tasks.md` complété). Le plan a été revu le 11.12.2026 (revue technique GStack en fin de fichier) ; les choix retenus sont intégrés ci-dessous.

## Technical Context

**Language/Version**: Python 3.14 (CPython de l'image `python:3.14-slim-trixie`, exécuté depuis T112 sur une base `gcr.io/distroless/cc-debian13` sans shell ; images épinglées par digest) ; Django 5.2.x LTS (5.2.20 au 11.12.2026, support jusqu'en avril 2028)

**Primary Dependencies**: Django, psycopg 3, gunicorn, argon2-cffi (hachage), django-axes (blocage après échecs), whitenoise (fichiers statiques) ; à partir de L1 : django-htmx et HTMX (fichier servi localement, pas de CDN), Pillow ; L5 : openpyxl, ReportLab avec la police DejaVu Sans embarquée (ADR-0003, D-052 : WeasyPrint écarté, ses bibliothèques système porteraient des failles élevées sans correctif dans l'image). Gestion des dépendances par **uv** (`pyproject.toml` + `uv.lock`).

**Storage**: PostgreSQL 18 (image `postgres:18-trixie` épinglée) ; fichiers sur disque hors de l'application. Sur le serveur, données en **montages de répertoires de l'hôte**, jamais en volumes Docker (nommés ou anonymes) : `/srv/fildeau/data/postgres` monté sur **`/var/lib/postgresql`** (organisation de l'image PostgreSQL 18 : les données vont dans `18/docker` ; un montage sur l'ancien chemin `/var/lib/postgresql/data` laisserait les données dans le volume anonyme déclaré par l'image), `/srv/fildeau/data/media`, `/srv/fildeau/data/caddy` monté sur `/data` (certificats). `docker compose down -v` et `docker volume prune` ne peuvent pas les supprimer ; un test CI du fichier Compose et un contrôle avant chaque déploiement le vérifient.

**Testing**: pytest + pytest-django (PostgreSQL réel éphémère en CI), pytest-cov ; E2E Playwright (pytest-playwright) en vue téléphone et bureau ; smoke test de l'image publiée ; tests pytest de la commande d'exploitation `fildeau` (Python, bibliothèque standard) avec `docker` et `restic` simulés ; shellcheck du script d'installation du serveur.

**Target Platform**: serveur Linux (VPS Ubuntu 26.04 LTS, Docker Engine + Compose v2) ; navigateurs récents sur PC et smartphone (Safari iOS, Chrome Android).

**Project Type**: application web monolithique rendue côté serveur (un seul projet Django, apps par domaine).

**Performance Goals**: écrans du technicien affichés en moins de 2 s sur 4G (SC-008) ; une dizaine d'utilisateurs, quelques dizaines d'interventions par semaine.

**Constraints**: HTTPS seulement ; dev partagé = données réelles durables (aucune remise à zéro) ; interruption < 2 min par mise à jour (SC-012), puis aucune interruption du travail depuis D-071 (ADR-0004, 13.12.2026) ; dépôt public : hôte, IP et secrets uniquement dans le `.env` du serveur et les secrets GitHub ; aucun coût nouveau.

**Scale/Scope**: ~10 utilisateurs, 3 rôles, ~25 écrans en V1, quelques Go de photos par an.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe (constitution 1.0.0, ratifiée le 11.12.2026) | Application dans ce plan | État |
|---|---|---|
| I. Produit vérifiable | Spec rédigée d'après le cadrage validé par JP (D-001) ; relecture de la spec elle-même par JP en attente ; CA-1 à CA-12 tracés vers FR/SC ; chaque tâche liée à un test ou une preuve | OK (validation humaine de la spec à obtenir) |
| II. Simplicité et réversibilité | Monolithe Django, un VPS, Compose ; ADR-0001 (stack) et ADR-0002 (déploiement et durabilité) | OK |
| III. Sécurité par conception | Authentification refusée par défaut (`LoginRequiredMiddleware`) ; droits vérifiés côté serveur par vue et par objet ; un test refuse toute vue sans politique d'accès déclarée ; tests négatifs ; rôle PostgreSQL non superutilisateur ; secrets hors Git ; ASVS niveau 2 proportionné ; modèle de menaces proportionné rempli à la clôture (L6, T172), à valider par JP avant le premier usage réel | OK (modèle de menaces : L6) |
| IV. Tests et CI | Jobs `quality`, `unit-integration`, `e2e`, `security`, `build` + gate `CI Success` (script `check_ci_gate.py`), obligatoire par protection de `main` ; contrôles du socle inclus dans le gate | OK |
| V. Chaîne de production sûre | Actions épinglées par SHA, permissions par job, `uv.lock`, images de base épinglées par digest, Trivy, SBOM, attestation de provenance, déploiement du digest scanné et testé, déclenchement humain | OK |
| VI. Exploitation et durabilité | Montages hôte vérifiés, restic quotidien + test de restauration hebdomadaire automatique, sauvegarde et répétition des migrations avant chaque déploiement, garde-fous testés, migrations non destructives et compatibles avec la version précédente vérifiées en CI ; copie des sauvegardes hors du serveur et alertes en place depuis le 12.12.2026 (T108, T109) | OK (exception D-009 close le 12.12.2026) |
| VII. Responsabilité humaine | JP décide (validations du 11.12.2026) ; accords L0 explicites : push, PR, fusion si CI verte et revue faite, modifications du VPS, déploiement sur le dev partagé ; choix de la revue faits par auto-décision autorisée par JP et consignés | OK |
| VIII. Connaissances versionnées | Spec, plan, ADR, runbook et `current.md` mis à jour à chaque tranche ; preuves datées | OK |

Exception approuvée (constitution, Governance) : **copie des sauvegardes hors du serveur reportée** (D-009, JP, 11.12.2026). Limite : jusqu'aux premières données réelles. Contrôle compensatoire : sauvegardes restic locales chiffrées + test de restauration, et **aucune donnée réelle saisie avant** la copie externe et l'alerte (FR-013, FR-054). Réévaluation : avant l'ouverture du dev partagé au client. **Close le 12.12.2026** : copie hors du serveur en place et restauration complète réussie depuis elle (T108, T109), alertes par e-mail reçues (FR-054) ; vérifié de nouveau à la clôture (L6).

Re-check après la phase 1 (data model, contrats, quickstart) et après la revue technique : aucun écart nouveau.

## Project Structure

### Documentation (this feature)

```text
specs/001-v1-intervention-complete/
├── spec.md              # Spécification (relecture de JP en attente) + clarifications
├── plan.md              # Ce fichier (avec la revue technique)
├── research.md          # Phase 0 : décisions et alternatives
├── data-model.md        # Phase 1 : entités, contraintes, états
├── quickstart.md        # Phase 1 : guide de validation
├── contracts/
│   ├── routes.md        # Écrans et politique d'accès par rôle
│   ├── health.md        # Point de contrôle de santé
│   └── ops.md           # Commandes d'exploitation du serveur
├── checklists/          # requirements.md (qualité de la spec) + checklists de revue
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
pyproject.toml / uv.lock      # dépendances et réglages (ruff, pytest, coverage)
manage.py
config/                       # projet Django : settings (par variables d'environnement), urls, wsgi
apps/
├── core/                     # gabarits de base, santé, journal (AuditEntry), garde-fous, empreintes, en-têtes de sécurité
├── accounts/                 # User personnalisé, rôles, politiques d'accès, sessions, gestion des comptes (Direction)
├── directory/                # L1 : demandeurs, immeubles, lieux, personnes, occupations
├── interventions/            # L1–L4 : interventions, rendez-vous, heures, matériel, pièces jointes, statuts
└── exports/                  # L5 : tableur, CSV, rapport PDF
apps/*/templates/             # gabarits HTML (français) dans chaque app ; `templates/` à la racine contient les modèles du socle
apps/core/static/             # CSS, icônes, manifeste ; htmx servi localement (L1)
tests/                        # pytest : unit, intégration, droits, migrations, garde-fous, ops, contrat Compose ; e2e/ (Playwright)
deploy/
├── compose.yaml              # pile du serveur : caddy, app, db (image par digest, montages hôte)
├── Caddyfile                 # HTTPS automatique, en-têtes, page de maintenance (maintenance.html)
├── db-init/                  # création du rôle de l'application (non superutilisateur)
├── bin/                      # fildeau (Python : deploy, rollback, backup, restore-test, compose), deploy-entry
├── systemd/                  # timers sauvegarde quotidienne et test de restauration hebdomadaire
└── server/                   # durcissement : sshd, ufw, mises à jour automatiques, installation (bootstrap.sh)
Dockerfile                    # image unique, utilisateur non root
compose.yaml                  # développement local (db + app)
.github/workflows/            # ci.yml (gate CI Success, contrôles du socle inclus), deploy.yml (bouton), starter-checks.yml (fichier du socle, conservé)
.github/dependabot.yml        # uv, docker, github-actions
docs/                         # ADR, architecture, runbook, sécurité, plans
```

**Structure Decision**: un seul projet Django (`config/` + `apps/`), découpé par domaine ; les dépendances entre apps vont dans un seul sens (`core` ← `accounts` ← `directory` ← `interventions` ← `exports`), vérifié par un test. L'exploitation (`deploy/`) est versionnée mais ne contient aucune valeur propre au serveur : hôte, secrets et chemins éventuels viennent du `.env` du serveur. L'exploitation du serveur passe par **une seule commande `fildeau`** (Python, bibliothèque standard) ; `deploy-entry` n'est que la porte d'entrée SSH du déploiement.

## L0 — Socle durable : conception détaillée

### Ordre de livraison et PR (revue du 11.12.2026, D15)

1. **PR 1 « spec V1 + L0.1 »** : spec, plan, tâches ; application (comptes, accès, santé, garde-fous, empreintes) ; `Dockerfile` (le job `build` du gate en dépend) ; CI complète ; Dependabot. Après fusion : protection de `main` avec `CI Success` exigé.
2. **Serveur**, dans cet ordre : durcissement (L0.3) avant toute installation ; puis Docker, restic, arborescence `/srv/fildeau` et secrets générés sur place.
3. **PR 2 « L0.2 à L0.6, exploitation »** : `deploy/server/bootstrap.sh` (appliqué au serveur avant cette revue, accord « Modifier le VPS » de JP), Compose, Caddy, `fildeau`, `deploy-entry`, timers, `deploy.yml`, runbook. Après fusion : premier déploiement par le bouton, test de restauration, preuves.

### Application (tranche L0.1)

- **Comptes** : `accounts.User(AbstractUser)` dès la première migration : `role` (direction, bureau, technicien), `is_field_worker`, `must_change_password`, `sessions_revoked_at`. Identifiant = nom d'utilisateur en minuscules ; pas d'e-mail requis.
- **Politique d'accès** : authentification **refusée par défaut** par `LoginRequiredMiddleware` (Django 5.1+) ; seules les vues marquées `@login_not_required` (connexion, santé) sont publiques. Les rôles passent par des décorateurs `@access_policy(...)` (`public`, `authenticated`, `office`, `direction`, `field` ; contracts/routes.md) posés sur chaque vue ; un test parcourt toutes les routes et échoue si une vue n'a pas de politique déclarée ou si une page publique n'est pas dans la liste attendue. Les droits par objet (L1+) passent par des fonctions de requête filtrées (`interventions_visible_to(user)`), jamais par l'interface.
- **Authentification** : vues Django en français ; Argon2 ; validateurs de mot de passe (12 caractères, courants, similarité, numérique) ; django-axes : 5 échecs, 15 min, par couple compte + adresse d'origine, remise à zéro après succès, message en français ; depuis T111, limites plus larges par compte (10) et par adresse (30) comptées sur les mêmes tentatives, sans effet sur un appareil où le compte s'est déjà connecté (`apps/accounts/limits.py`), adresse IPv6 comptée par bloc /64 ; adresse d'origine = dernière valeur de `X-Forwarded-For`, posée par Caddy qui ignore celle envoyée par le client (un seul proxy de confiance).
- **Sessions** : 7 jours glissants (`SESSION_COOKIE_AGE`, `SESSION_SAVE_EVERY_REQUEST`) ; cookies `Secure`, `HttpOnly`, `SameSite=Lax` ; un **middleware unique de politique de session** refuse toute session ouverte il y a plus de 30 jours ou avant `sessions_revoked_at` (posé par « Fermer les sessions » et par la réinitialisation du mot de passe) ; désactivation = refus immédiat (comportement intégré de Django).
- **Premier mot de passe** : middleware qui impose le changement tant que `must_change_password` est vrai.
- **Gestion des comptes (Direction)** : liste, création (mot de passe provisoire), modification du rôle et de « intervient sur le terrain », désactivation/réactivation, réinitialisation du mot de passe, fermeture des sessions ; chaque action écrit une entrée `AuditEntry` (qui, quand, quoi, avant/après, jamais de mot de passe).
- **Journal de sécurité** : connexions, déconnexions, échecs et blocages écrits dans `AuditEntry` par les signaux de Django et d'axes ; un échec sur un identifiant inconnu est noté « compte inconnu », sans le texte saisi (il peut s'agir d'un mot de passe tapé au mauvais endroit).
- **Base de données** : l'application se connecte avec le rôle `fildeau_app`, propriétaire de sa base mais **non superutilisateur** (créé par un script d'initialisation de la base) ; le superutilisateur ne sert qu'aux sauvegardes et restaurations, depuis le conteneur de la base.
- **Commande `create_account`** : création du premier compte Direction sur le serveur par JP (mot de passe saisi au terminal, jamais transmis).
- **Sécurité HTTP** : derrière Caddy (`SECURE_PROXY_SSL_HEADER`), HSTS (1 an, sans `includeSubDomains` ni preload sur le nom provisoire), CSP stricte sans script en ligne, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Permissions-Policy` minimale ; administration Django **désactivée** sur le dev partagé.
- **Santé** : `/healthz` (sans authentification) répond `200` avec `{"status": "ok", "version": "<commit>"}` si la base répond, `503` sinon, sans aucune donnée (contrat `contracts/health.md`).
- **Garde-fous applicatifs** (FR-018, FR-019) : avec `FILDEAU_DATA_PROTECTED=1`, les commandes `flush`, `seed_demo` et tout `migrate` qui défait une migration refusent de s'exécuter ; `loaddata` n'est permise que sur des fichiers du dépôt marqués comme référentiels (aucun en L0). La variable est **fixée dans `deploy/compose.yaml`** (pas dans le `.env`), donc toujours présente sur le serveur. Tests unitaires de chaque refus.
- **Empreintes** (FR-017, CA-10) : commande `data_fingerprint --json` : nombre de lignes de chaque table (introspection, hors `django_migrations`) et empreinte SHA-256 de l'ensemble des fichiers (chemin relatif + SHA-256 de chaque fichier), sans aucune valeur de donnée. Comparaison avant/après par `data_fingerprint --compare avant.json après.json` (tables disparues ou comptes différents = échec ; table ajoutée = accepté). Les tables volatiles (sessions, journaux d'axes) sont exclues des comparaisons ; leur liste est tenue à un seul endroit (`apps/core`).
- **Migrations non destructives et compatibles** : test CI qui refuse toute opération destructive (`RemoveField`, `DeleteModel`, `RenameField`, `RenameModel`, `RunSQL` sans revue…) et toute migration qui casserait la version précédente lors d'un retour arrière (ajout d'un champ obligatoire sans `db_default`, passage d'un champ facultatif à obligatoire), sauf ligne listée dans `deploy/approved-destructive-migrations.txt` (accord explicite de JP requis pour y ajouter une ligne) ; harnais de test « données intactes après migration » (base à la migration de la dernière version déployée, données fictives, migration jusqu'à la tête, empreintes identiques), complété à chaque livraison.
- **Données fictives** : `seed_demo` (comptes Direction, Bureau, Technicien fictifs) pour le poste local et l'E2E ; refusée en environnement protégé.

### CI (tranche L0.1) — `.github/workflows/ci.yml`

Déclencheurs : `pull_request`, `push` sur `main`, `workflow_dispatch`, et planifié chaque jour : pip-audit et scan Trivy du digest actuellement déployé (dernier déploiement `dev-partage` enregistré par GitHub), **sans construire ni publier d'image**. Permissions par défaut `contents: read`, élargies par job seulement.

| Job | Contenu | Bloquant |
|---|---|---|
| `quality` | `ruff format --check`, `ruff check` (règles dont sécurité `S`), shellcheck de `deploy/server/*.sh`, contrôle des frontières entre apps, `manage.py check --deploy` (réglages de production), `makemigrations --check`, contrôles du socle (`scripts/check_starter.py`, `tests/starter`, `scripts/test_hook.cjs`) | Oui |
| `unit-integration` | pytest avec PostgreSQL 18 éphémère (service), couverture mesurée sur `apps/` (seuil 85 %, migrations exclues), tests de droits, garde-fous, migrations, empreintes, commande `fildeau` et `deploy-entry` (simulés), contrat Compose | Oui |
| `e2e` | Playwright (Chromium, vue téléphone 390×844 et bureau 1280×800) contre un serveur équivalent à la production (gunicorn, `DEBUG=0`, statiques collectés, PostgreSQL) ; traces conservées en cas d'échec | Oui |
| `security` | pip-audit sur le lock exporté, Bandit sur `apps/`, `config/` et `deploy/bin/`, Gitleaks sur tout l'historique | Oui |
| `build` | Sur PR : buildx de l'image unique (non root), Trivy lancé depuis son image épinglée par digest (OS + dépendances + secrets : HIGH/CRITICAL corrigeables = échec), SBOM SPDX produit par Trivy, smoke test du conteneur (migrate, `/healthz`, page de connexion, en-têtes de sécurité). Sur `main` : push GHCR `ghcr.io/jpfroud/fildeau:sha-<commit>`, puis Trivy, SBOM et smoke test **du digest poussé** (exactement l'artefact déployable), attestation de provenance. Planifié : scan du digest déployé seulement | Oui |
| `CI Success` | `if: always()`, `needs` = les 5 jobs, `scripts/check_ci_gate.py` ; seul check exigé par la protection de `main` | Oui |

Protection de `main` (après fusion de la PR 1) : PR obligatoire, check `CI Success` exigé et à jour avec `main`, pas de force push ni suppression, règles appliquées aussi aux administrateurs. Dependabot : `uv`, `docker`, `github-actions`, hebdomadaire, groupes mineurs/correctifs ; pas d'auto-merge en L0.

### Image et déploiement (tranche L0.2)

- `Dockerfile` multi-étapes : dépendances installées depuis `uv.lock` (`--locked`), utilisateur non root, `collectstatic` à la construction, `gunicorn` (3 workers), aucun secret dans l'image ; l'image porte le commit (`FILDEAU_VERSION`).
- `deploy/compose.yaml` : `caddy` (seul service publié, ports 80/443), `app` (image transmise par `fildeau` depuis l'état du serveur, `FILDEAU_DATA_PROTECTED=1` fixé), `db` (PostgreSQL 18, non publié, script d'initialisation du rôle `fildeau_app`) ; montages `/srv/fildeau/data/postgres:/var/lib/postgresql`, `/srv/fildeau/data/media` (app), `/srv/fildeau/data/caddy:/data` ; `restart: unless-stopped` ; journalisation docker limitée en taille. Un test CI vérifie ce contrat : aucun volume Docker, cibles attendues, seul `caddy` publie des ports, variable de protection présente.
- `Caddyfile` : `{$FILDEAU_DOMAIN}`, HTTPS automatique (Let's Encrypt ; repli automatique de Caddy vers ZeroSSL si `{$ACME_EMAIL}` est renseigné dans le `.env`, facultatif et vide par défaut) ; premier démarrage sur l'environnement de test de Let's Encrypt, puis production (D-010) ; redirection HTTP→HTTPS, compression ; `handle_errors` 502/503/504 → page de maintenance statique, servie dès que l'application ne répond pas (aucune bascule).
- **Bouton de déploiement** (depuis le 14.12.2026, aussi automatique après la CI réussie de `main`, action `deploy` seule : ADR-0005, D-078) : `.github/workflows/deploy.yml` (`workflow_dispatch` sur `main`, entrée facultative `commit` = tête de `main` par défaut, environnement GitHub `dev-partage`, `concurrency` : un déploiement à la fois) : 1) refuse si le check `CI Success` du commit n'est pas un succès (D-005) ; 2) obtient le digest vérifié par `gh attestation verify oci://ghcr.io/jpfroud/fildeau:sha-<commit> --repo jpfroud/fildeau --source-digest <commit> --source-ref refs/heads/main --signer-workflow jpfroud/fildeau/.github/workflows/ci.yml --format json` ; 3) se connecte en SSH à l'utilisateur `deploy` du VPS dont la clé est **limitée** (`restrict,command="…/deploy-entry"`) et qui n'accepte que `deploy sha256:<digest>` ou `rollback` ; 4) transmet le jeton éphémère du workflow sur l'entrée standard pour tirer l'image (DOCKER_CONFIG temporaire, effacé après) ; 5) enregistre un déploiement GitHub `dev-partage` portant le digest (lu par le scan quotidien).
- Secrets de l'environnement GitHub `dev-partage` : clé privée de déploiement (générée pour cet usage, distincte de la clé de JP, D-019), hôte, empreinte de clé du serveur. Aucun dans le dépôt.
- **État** : `/srv/fildeau/state/current` est la seule source du digest en service (`previous` pour le précédent) ; `fildeau` le transmet à Compose à chaque appel ; le `.env` ne contient pas d'image.

### Durcissement du serveur (tranche L0.3, faite en premier sur le serveur)

- SSH : `/etc/ssh/sshd_config.d/10-fildeau.conf` (lu avant `50-cloud-init.conf`) : authentification par clé seulement, pas de connexion root, `AllowUsers ubuntu deploy`, `MaxAuthTries 3` ; vérifié par `sshd -T` et par une connexion par mot de passe refusée, **en gardant une session ouverte** pendant le changement.
- Pare-feu `ufw` : refus entrant par défaut ; SSH limité (`ufw limit`), 80 et 443 ouverts ; aucun port de base de données publié par Docker.
- Mises à jour automatiques (`unattended-upgrades`) : sécurité Ubuntu **et dépôt Docker**, fenêtre nocturne ; Docker en `live-restore` ; redémarrage automatique à 04:30 si nécessaire (les conteneurs repartent seuls).
- Docker Engine et Compose depuis le dépôt officiel Docker (clé vérifiée) ; `deploy` (sans mot de passe ni sudo, membre du groupe `docker`) possède `/srv/fildeau` (0750, `config/` en 0600) ; les timers tournent sous `deploy` ; JP administre avec son compte habituel (sudo) ; journal systemd persistant.
- Secrets (clé Django, mots de passe PostgreSQL et restic) **générés sur le serveur** par `bootstrap.sh`, jamais affichés ni transmis ; JP copie lui-même le mot de passe restic dans son gestionnaire (commande du runbook, dans son propre terminal).
- Script idempotent `deploy/server/bootstrap.sh`, rejouable, testé par shellcheck ; vérifie Python ≥ 3.12 et la présence de restic ; état constaté consigné sur la fiche « Exploitation » du Drive (pas dans Git).

### Sauvegardes et restauration (tranche L0.4)

- restic (paquet Ubuntu) ; dépôt local chiffré `/srv/fildeau/backups/restic` (en attendant le stockage externe D-009) ; mot de passe dans `/srv/fildeau/config/restic-password` (0600), **copié par JP dans son gestionnaire de mots de passe**.
- `fildeau backup` : empreinte M1 → `pg_dump -Fc` dans un fichier temporaire du répertoire de sauvegarde (0700), contrôlé avant l'instantané (aucun instantané si le dump échoue) et supprimé après → **un seul** instantané : dump + fichiers `media` + `config` (.env) + manifeste M1 → empreinte M2 (choix d'implémentation du 11.12.2026 : un instantané `--stdin-from-command` ne contiendrait que le dump, ce qui doublerait les instantanés à vérifier et restaurer) ; si M1 ≠ M2 (écriture pendant la sauvegarde), la sauvegarde est refaite (3 essais) puis signalée en échec ; pendant un déploiement l'application est arrêtée et M1 suffit. « Vérifiée » = restic sans erreur, `restic dump` de la base lu par `pg_restore --list`, manifeste présent dans l'instantané. Puis `restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 12 --prune` ; `restic check` (lecture d'un sous-ensemble des données chaque semaine) ; signal de surveillance si `FILDEAU_HEALTHCHECK_BACKUP_URL` est configurée (FR-054).
- `fildeau restore-test` : restaure le dernier instantané dans un répertoire temporaire, démarre un PostgreSQL temporaire (même image), `pg_restore`, calcule les empreintes avec l'image de l'application et les compare au manifeste de l'instantané ; nettoie uniquement sous `/srv/fildeau/restore-test/` ; résultat journalisé. La restauration dans une base temporaire est une fonction interne de `fildeau`, partagée avec la répétition du déploiement.
- Timers systemd : sauvegarde quotidienne à 02:30, test de restauration le dimanche à 03:30 ; sortie dans le journal système.
- Exercice manuel de restauration documenté dans le runbook (FR-014).

### Sauvegarde avant déploiement et garde-fous (tranche L0.5)

`fildeau deploy sha256:<digest>` (verrou, journal horodaté, durée de chaque étape dans la ligne `RESULT`). **Révisé le 13.12.2026 par ADR-0004 (D-071)** : déploiement sans interruption (sauvegarde application en marche, empreintes sur la répétition, bascule `app` / `app-next`) ; la séquence ci-dessous, avec page de maintenance, ne sert plus qu'à `fildeau deploy --maintenance` (migration incompatible). Contrat à jour : `contracts/ops.md`.

1. Refuse si le marqueur de données protégées est absent, si le digest n'a pas la forme attendue ou ne vient pas de `ghcr.io/jpfroud/fildeau`, ou si un conteneur du projet utilise un volume Docker (nommé ou anonyme).
2. Tire l'image par digest.
3. **Répétition** : dump pris à l'instant (cohérent, sans arrêt du service), restauré dans un PostgreSQL temporaire, puis `migrate` avec la nouvelle image ; échec = arrêt sans rien toucher.
4. Arrêt de `app` (plus aucune écriture) ; Caddy sert la page de maintenance.
5. Sauvegarde vérifiée (`fildeau backup`) + empreinte « avant » (SHA-256 complet des fichiers, durée mesurée).
6. `migrate` avec la nouvelle image ; empreinte « après » ; comparaison (tables présentes et comptes identiques, fichiers identiques).
7. Démarrage de la nouvelle version, contrôle `/healthz` (version attendue) ; échec = redémarrage de la version précédente (code seulement, jamais de migration arrière) et code de sortie d'erreur ; premier déploiement sans version précédente : le service reste en maintenance et le déploiement échoue.
8. Mise à jour de `/srv/fildeau/state/current` et `previous`.

`fildeau compose …` refuse `down -v`, `volume rm/prune`, `system prune --volumes` et toute remise à zéro ; les montages hôte rendent ces commandes sans effet sur les données même si elles sont tapées directement. Tests : pytest sur `fildeau` et `deploy-entry` avec `docker` et `restic` simulés (ordre des étapes, refus, arrêts sur échec, codes de sortie, injection refusée, jeton jamais en argument).

### Runbook (tranche L0.6)

`docs/operations/runbook.md` court : déployer (bouton), retour arrière, sauvegarde et restauration (automatique et manuelle), créer un compte, copier le mot de passe restic dans le gestionnaire de JP, que faire si la sauvegarde ou le certificat échoue, ce qu'il ne faut jamais faire. Les valeurs propres au serveur sont sur la fiche « Exploitation » du Drive privé.

### Fin de L0 (preuves attendues)

Page de connexion servie en HTTPS sur le dev partagé ; CI verte sur `main` et `CI Success` exigé par la protection ; un test de restauration réussi et consigné ; un déploiement avec sauvegarde, répétition et empreintes identiques ; garde-fous testés ; runbook relu.

## Livraisons suivantes (esquisse, précisée au début de chacune)

| Livraison | Apps / éléments principaux | Points de vigilance |
|---|---|---|
| L1 Demande et répertoire | `directory` (Requester, Building, Location, Person, Occupancy), `interventions` (Intervention, numérotation annuelle, pièces jointes servies après contrôle), HTMX pour les suggestions, réglages (nom, logo) | Doublons (adresse normalisée), visibilité D-020, taille et type des fichiers vérifiés côté serveur, harnais CA-10 étendu aux interventions et fichiers |
| L2 Planification | rendez-vous et affectations, planning semaine, « À planifier », accueil ; vue de l'intervenant en lecture seule (D-031). Détaillée le 12.12.2026 : tasks.md T093, T094, T113 à T127 ; règles D-032 à D-034 | Fuseau Europe/Zurich, chevauchements, droits Bureau ; intervenant limité à ses interventions planifiées (`interventions_visible_to`), pièces jointes en `office_or_field` contrôlées par objet |
| L3 Téléphone | vues intervenant, Démarrer/Terminer, heures, matériel, photos (réduction côté serveur), compte rendu, transitions. Détaillée le 12.12.2026 : tasks.md T095, T096, T128 à T142 ; règles D-035 à D-043 | Tests négatifs CA-4, téléversement interrompu, cibles tactiles, 2 s sur 4G ; `qa` GStack au jalon ; service du terrain (`fieldwork.py`) : intervention verrouillée, affectée et modifiable, intervenants verrouillés pour les heures, jeton d'envoi contre les doublons |
| L4 Contrôle et facturation | journal des corrections, « À facturer », « À reprogrammer », vue de suivi, verrou optimiste. Détaillée le 12.12.2026 : tasks.md T097, T098, T143 à T157 ; règles D-044 à D-051 | Exactitude CA-7, aucune suppression, conflits ; transitions et corrections du bureau (`billing.py`, `corrections.py`) sous le verrou de l'intervention, version vérifiée ; filtre de suivi réutilisable par l'export de L5 (`tracking.py`) |
| L5 Exports | tableur (openpyxl), CSV, rapport PDF (ReportLab, police embarquée). Détaillée le 12.12.2026 : tasks.md T099, T158 à T168 ; règles D-052 à D-057, ADR-0003 | Pas de prix ; contenu = liste filtrée de `/suivi/` (toutes les pages) ; cellules neutralisées ; photos visibles seulement ; aucune bibliothèque système ajoutée à l'image, test de fumée qui produit un vrai PDF |
| L6 Clôture | parcours de démonstration, preuve de conservation après mise à jour, instructions, limites | `qa` GStack ; `cso` avant ouverture au client ; stockage externe des sauvegardes et alertes (D-009, FR-054) |

## Risques et mesures

| Risque | Mesure |
|---|---|
| Limite Let's Encrypt partagée sur `ovh.net` (le nom des VPS n'est pas dans la Public Suffix List) | Essai sur l'environnement de test, puis production ; repli ZeroSSL si JP renseigne un e-mail ; repli D-010 : sous-domaine du domaine du client (action DNS de JP ou du client) |
| Perte de données réelles | Montages hôte vérifiés, sauvegarde vérifiée + répétition avant chaque déploiement, garde-fous testés, aucune donnée réelle avant la copie externe (D-009) |
| Données PostgreSQL 18 hors du montage (nouveau chemin de l'image) | Montage sur `/var/lib/postgresql`, test CI du contrat Compose, refus du déploiement si un volume Docker est utilisé |
| Blocage d'accès SSH pendant le durcissement | Session ouverte conservée, test d'une nouvelle connexion avant de fermer ; secours par la console de l'hébergeur (D-019) |
| Paquet GHCR privé par défaut | Jeton éphémère du workflow transmis au serveur pour tirer l'image ; aucune clé permanente de registre sur le VPS |
| Facturation future du registre GHCR (gratuit aujourd'hui, préavis d'un mois promis par GitHub) | Exécutions planifiées sans publication ; rétention des anciennes images au backlog |
| Clé de déploiement compromise | Commande forcée (`deploy-entry`, `restrict`) n'acceptant qu'un digest du dépôt, utilisateur sans sudo, environnement GitHub limité à `main` ; rotation documentée |
| Fin du support Django 5.2 (avril 2028) | Passage à la LTS suivante (6.2, prévue en 2027) inscrit au backlog technique |
| Fichier de 20 Mo envoyé sur une connexion lente : gunicorn (travailleurs synchrones, délai de 60 s) peut couper la requête (analyse de L1, 12.12.2026) | Traité en L1 (D-028) : gunicorn en fils d'exécution et plafond de 220 Mo dans Caddy, soit 10 photos de 20 Mo par envoi en L3 ; photos réduites sur le serveur après l'envoi (D-038) |

## Complexity Tracking

Aucune violation de la constitution à justifier. Seule exception : stockage externe des sauvegardes reporté (D-009), décrite dans « Constitution Check » avec sa limite et son contrôle compensatoire.

## Revue technique GStack (plan-eng-review, 11.12.2026)

Cible fixe : `specs/001-v1-intervention-complete/plan.md` (avec spec.md, research.md, data-model.md, contracts/, quickstart.md, ADR-0001 et ADR-0002), centrée sur L0. Relecteur : Claude (session de JP). JP étant injoignable, les choix sont faits par **auto-décision autorisée** (consigne de JP du 11.12.2026 : « fais les choix recommandés ») et consignés dans le ledger.

### Step 0 — Scope Challenge

**A. Évaluation**

- Ce qui existe déjà : `scripts/check_ci_gate.py` et `templates/ci-gate.yml` (gate), `starter-checks.yml`, Dependabot (actions) ; Django (auth, `LoginRequiredMiddleware`, `SecurityMiddleware`, sessions, validateurs, Argon2), django-axes, whitenoise ; GitHub (attestations, environnements, Deployments, protection de branche) ; restic, Caddy (HTTPS automatique, `handle_errors`), systemd, unattended-upgrades, ufw. Rien n'est déjà livré sur `main` (voir already-done).
- Changements minimaux : aucun élément de L0 n'est retirable sans perdre une exigence validée (FR-011 à FR-020, CA-10 à CA-12). Simplifications retenues : page de maintenance sans bascule (D2), une seule commande d'exploitation (D1), deux PR (D15).
- Complexité [estimated] : ~45 fichiers créés (application ~20, tests ~10, exploitation ~10, CI ~3) ; ≥ 10 nouveaux éléments (User, AuditEntry, politique d'accès, 3 middlewares, commandes de gestion, `fildeau`, `deploy-entry`, timers).
- Recherche (Aside indisponible, recherche web de l'hôte, requêtes sans détail du projet) : image PostgreSQL 18 → montage sur `/var/lib/postgresql` (Docker Hub, docker-library/postgres#1259) ; GHCR : stockage et bande passante des images « actuellement gratuits », préavis d'un mois promis (docs GitHub billing) ; Caddy : Let's Encrypt puis ZeroSSL quand aucun émetteur n'est imposé, environnement de test recommandé (caddyserver.com/docs/automatic-https) ; restic : `--stdin-from-command` depuis 0.17.0 (changelog restic). **[Layer 1]** `LoginRequiredMiddleware`, `handle_errors`, `gh attestation verify`, API Deployments ; aucune recherche **[EUREKA]**.
- TODOS : pas de `TODOS.md` ; le fichier des suites du projet est `docs/plans/backlog.md` (voir « Suites (backlog) »).
- Distribution : image `ghcr.io/jpfroud/fildeau` (linux/amd64), publiée par la CI depuis `main`, déployée par le bouton ; aucune autre distribution.

**Reality rows**

| premise | claim | file:line receipt | verdict |
|---|---|---|---|
| P1 | La spec est validée par JP | spec.md:7, plan.md:39 (avant revue) ; decisions.md:5 : JP a validé le cadrage, pas la spec | FALSE → corrigé (F1) |
| P2 | Les montages hôte protègent les données de `down -v` | plan.md:170 (avant revue) ; image PostgreSQL 18 : volume déclaré `/var/lib/postgresql` | FALSE tel qu'écrit → corrigé (F2) |
| P3 | Les paquets GHCR sont privés à leur création | research.md:44 | unverified (prouvé au premier déploiement) |
| P4 | Le nom des VPS OVH n'est pas dans la PSL | research.md:37 (PSL consultée le 11.12.2026) | true |
| P5 | Django 5.2 n'a pas de CSP intégrée | research.md:32 (CSP intégrée depuis Django 6.0) | true |
| P6 | L'envoi des résultats CodeQL échoue sur les PR Dependabot | research.md:62 | unverified (CodeQL hors gate, sans effet sur L0) |
| P7 | restic du paquet Ubuntu 26.04 a `--stdin-from-command` (sans objet après la revue : sauvegarde par fichier temporaire) | research.md:73 ; option depuis 0.17.0, Ubuntu 25.04 a 0.17.2 | unverified (vérifié par `bootstrap.sh`) |
| P8 | `10-fildeau.conf` est lu avant `50-cloud-init.conf` | plan.md, Durcissement ; Include en tête de `sshd_config`, première valeur retenue | true (prouvé par `sshd -T`) |
| P9 | Docker contourne ufw pour les ports publiés | plan.md, Durcissement | true |
| P10 | `gh attestation verify` accepte `--source-digest`, `--source-ref`, `--signer-workflow`, `--format json` | `gh attestation verify --help` (gh 2.103.3) | true |
| P11 | `docker compose down -v` supprime les volumes nommés | `docker compose down --help` | true |
| P12 | Les renouvellements Let's Encrypt échappent à la limite de 50 par semaine | research.md:37 | true |
| P13 | Le jeton du workflow peut tirer une image privée du même dépôt | plan.md, Risques | true (paquet lié au dépôt) ; prouvé au premier déploiement |
| P14 | Le stockage des images GHCR est gratuit | docs GitHub billing (« currently free ») | true aujourd'hui |

unverified=3

REALITY: premise-table finding 14 prémisses, 2 fausses corrigées, unverified=3 specs/001-v1-intervention-complete/spec.md:7
REALITY: already-done pass rien de livré sur origin/main depuis le 01.12.2026 (f98497b, bfcd150 : socle et relais) specs/001-v1-intervention-complete/plan.md:71
REALITY: surface-check finding gh attestation verify et docker compose down -v vérifiés ; restic --stdin-from-command à vérifier sur le serveur (≥ 0.17) specs/001-v1-intervention-complete/research.md:73
REALITY: binding-decisions finding aucune décision GStack enregistrée ; D-001, D-002, D-005, D-009, D-010, D-019 respectées ; validation de la spec attribuée à JP à tort, corrigée docs/project/decisions.md:5
REALITY: numbers pass nombres issus de la spec (FR-007 à FR-012, SC-008, SC-012) ; versions mesurées le 11.12.2026 ; volumes [estimated] specs/001-v1-intervention-complete/research.md:3
REALITY: deferred-asks pass pas d'issue liée ; toutes les demandes du brief de session sont couvertes specs/001-v1-intervention-complete/plan.md:100
REALITY: pr-count finding pas de .gstack/ship-policy.json (défaut une PR par vague) ; 4 PR envisagées ramenées à 2 (D15) specs/001-v1-intervention-complete/plan.md:102

**B. Complexité et structure**

Gate déclenché (≥ 8 fichiers, ≥ 2 nouveaux éléments). Coupes de fonctionnalités : aucune proposée (chaque élément de L0 répond à une exigence validée).

Question D1 (structure) <gstack-qid:plan-eng-review-structure> — ELI10 : les commandes du serveur peuvent être cinq scripts qui partagent une bibliothèque, ou une seule commande à sous-commandes plus la porte SSH. Recommendation: B because une seule commande cache le chargement de la configuration, le verrou, le marqueur et les fonctions communes derrière cinq verbes, sans bibliothèque importée par chaque script. Pros / cons: ✅ B une seule entrée, rien de partagé à synchroniser ; ❌ B un fichier plus long. ✅ A scripts courts ; ❌ A `lib.sh` importé partout, configuration et verrou répétés. Net: B. Pending remedies not decided here: R1–R14.
- A) Original arrangement : `deploy/bin/` = fildeau-deploy, fildeau-backup, fildeau-restore-test, fildeau-ops, deploy-entry, lib.sh (6 fichiers, mêmes fonctions).
- B) Smaller arrangement (recommended) : `deploy/bin/` = `fildeau` (sous-commandes deploy, rollback, backup, restore-test, compose) + `deploy-entry` (2 fichiers) ; mêmes fonctions, contrats et garde-fous.

Réponse : B (auto-décision autorisée, consigne de JP du 11.12.2026).

Scope record: feature answers: none (aucune coupe proposée) ; structure: B Smaller arrangement (D1, auto-décision du 11.12.2026) ; accepted scope: L0 tel que planifié, `deploy/bin/` réduit à `fildeau` + `deploy-entry`, `contracts/ops.md` renommé en conséquence ; pending remedies: R1–R14 (résolus dans le ledger).

**C. Constats du Scope Challenge**

1. [INFORMATIONAL] (confidence: 8/10) specs/001-v1-intervention-complete/plan.md:133 — ordre des tranches incompatible : le déploiement (L0.2) appelle la sauvegarde (L0.4–L0.5) et le durcissement (L0.3) venait après le déploiement → R14 (D15).
2. [INFORMATIONAL] (confidence: 9/10) specs/001-v1-intervention-complete/spec.md:7 — « Validée par JP le 11.12.2026 » : JP a validé le cadrage (D-001), pas la spec → correction factuelle F1.

Dispositions : 1 accepted (D15, A) ; 2 accepted (F1, correction sans changement de comportement).

Résultat : **scope accepted as-is** (l'organisation plus petite conserve tout le périmètre).

### 1. Architecture

1. [CRITICAL] (confidence: 9/10) specs/001-v1-intervention-complete/plan.md:136 — « montages hôte `/srv/fildeau/data/postgres` … » sans chemin cible : avec PostgreSQL 18, un montage sur l'ancien `/var/lib/postgresql/data` empêche le démarrage ou laisse les données dans le volume anonyme `/var/lib/postgresql` déclaré par l'image, effaçable par `down -v` → F2.
2. [INFORMATIONAL] (confidence: 8/10) specs/001-v1-intervention-complete/plan.md:152 — « `pg_dump -Fc` en flux … + manifeste d'empreintes » : à chaud, manifeste et dump ne sont pas pris au même instant → D4.
3. [INFORMATIONAL] (confidence: 8/10) specs/001-v1-intervention-complete/plan.md:167 — « redémarrage de la version précédente (code seulement, jamais de migration arrière) » : un champ obligatoire sans valeur par défaut en base casse l'ancienne version → D5.
4. [INFORMATIONAL] (confidence: 8/10) specs/001-v1-intervention-complete/plan.md:120 — « planifié chaque jour » : l'exécution planifiée publierait une image par jour et ne scannerait pas la version en service → D8.
5. [INFORMATIONAL] (confidence: 8/10) specs/001-v1-intervention-complete/contracts/ops.md:3 — « fournit domaine, secrets, image courante » contre plan.md:168 « digest courant et précédent dans `/srv/fildeau/state/` » : deux propriétaires du digest en service → F6.
6. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:138 — le lien entre le commit (CI Success) et le digest déployé n'est pas défini → F3.
7. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:128 — l'image scannée et testée n'est pas forcément le digest poussé → F5.
8. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:105 — authentification par décorateur sur chaque vue, pas refusée par défaut → D9.
9. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:136 — « `db` (PostgreSQL 18, non publié) » : rôle de connexion non précisé, superutilisateur par défaut → D10.
10. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:164 — bascule de maintenance avec état → D2.
11. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:146 — propriétaire de `/srv/fildeau`, utilisateur des timers et génération des secrets non définis → F7.
12. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:138 — « clé … limitée à une commande forcée » sans `restrict` (redirections et terminal encore permis) → F4.
13. [INFORMATIONAL] (confidence: 7/10) .github/workflows/starter-checks.yml:11 — « Starter structure (not product CI) » hors du gate → D14.
14. [INFORMATIONAL] (confidence: 6/10) specs/001-v1-intervention-complete/plan.md:137 — Medium confidence, verify this is actually an issue : repli ZeroSSL et essai en environnement de test non prévus → D11.
15. [INFORMATIONAL] (confidence: 6/10) specs/001-v1-intervention-complete/plan.md:145 — Medium confidence, verify this is actually an issue : le dépôt Docker est hors des mises à jour automatiques par défaut → D12.

**Two shapes before one (design-twice)** — nouveau module à surface publique : la commande d'exploitation du serveur (appelée par systemd, `deploy-entry` et les humains).
- Forme A (plan d'origine) : 5 scripts bash + `lib.sh` sourcé par chacun ; chaque script charge le `.env`, vérifie le marqueur, prend le verrou.
- Forme B : `fildeau <verbe>` (deploy, rollback, backup, restore-test, compose) avec ses fonctions internes ; `deploy-entry` traduit seulement deux commandes SSH.
- Choix : B. Argument de profondeur : B cache configuration, verrou, marqueur, restauration temporaire et empreintes derrière 5 verbes ; A expose `lib.sh` comme interface importée par 5 fichiers.
- Seconde forme examinée pour le contrôle d'accès Django : décorateurs seuls (A) contre `LoginRequiredMiddleware` + décorateurs de rôle (B) → B (D9).

**Red flags**
- #2 Information leakage : « environnement protégé ? » décidé par la variable du `.env` et par le marqueur → variable fixée dans `deploy/compose.yaml`, marqueur vérifié seulement par `fildeau` (F11).
- #5 Split ownership : digest en service dans le `.env` et dans `state/` → `state/current` seul propriétaire (F6).
- #7 Importable internals : `lib.sh` sourcé par 5 scripts → supprimé par la forme B (D1).
- #8 Hand-synced list : tables volatiles → une seule constante dans `apps/core` (D4) ; liste des jobs requis du gate déjà vérifiée par `check_ci_gate.py` (aucun constat).
- #1, #3, #4, #6 : aucun constat.

Dispositions : 1 accepted (F2) ; 2 accepted (D4, A) ; 3 accepted (D5, A) ; 4 accepted (D8, A) ; 5 accepted (F6) ; 6 accepted (F3) ; 7 accepted (F5) ; 8 accepted (D9, A) ; 9 accepted (D10, A) ; 10 accepted (D2, A) ; 11 accepted (F7) ; 12 accepted (F4) ; 13 accepted (D14, A) ; 14 accepted (D11, A) ; 15 accepted (D12, A).

### 2. Code quality

1. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:107 — « « Fermer les sessions » supprime les sessions du compte » : sessions en base non indexées par compte → D6.
2. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:109 — journal des connexions et échecs non précisé, risque d'y écrire un mot de passe tapé dans le champ identifiant → D7.
3. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:106 — « adresse d'origine lue derrière Caddy » : valeur de `X-Forwarded-For` à retenir non précisée → F9.
4. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:165 — « Sauvegarde complète … vérifiée » : « vérifiée » non défini → F12.
5. [INFORMATIONAL] (confidence: 7/10) specs/001-v1-intervention-complete/plan.md:167 — premier déploiement sans version précédente non traité → F13.
6. [INFORMATIONAL] (confidence: 6/10) specs/001-v1-intervention-complete/plan.md:89 — Medium confidence, verify this is actually an issue : scripts bash pour une logique avec JSON, délais et reprises → D3.
7. [INFORMATIONAL] (confidence: 6/10) specs/001-v1-intervention-complete/contracts/ops.md:7 — garde-fou dépendant d'une ligne modifiable du `.env` → F11.

Code partagé (rubrique) : restauration dans une base temporaire utilisée par la répétition du déploiement et par le test de restauration (deux appelants proposés, plan.md:153 et :163) → fonction interne de `fildeau` (aucune extraction séparée après D1). Aucun autre partage justifié.

Dispositions : 1 accepted (D6, A) ; 2 accepted (D7, A) ; 3 accepted (F9) ; 4 accepted (F12) ; 5 accepted (F13) ; 6 accepted (D3, A) ; 7 accepted (F11).

### Travail commun (contrats approuvés, sans nouvelle décision)

| Id | Correction | Contrat approuvé cité |
|---|---|---|
| F1 | Statut de la spec : « rédigée d'après le cadrage validé ; relecture de JP en attente » (spec.md, plan.md) | AGENTS.md : aucune validation humaine remplie à la place de JP |
| F2 | Montages : `postgres:/var/lib/postgresql`, `caddy:/data` ; test CI du contrat Compose ; refus du déploiement si un volume Docker est utilisé | ADR-0002 (données en montages hôte), FR-011, FR-018 |
| F3 | `deploy.yml` : digest obtenu par `gh attestation verify … --source-digest <commit> --source-ref refs/heads/main --signer-workflow …/ci.yml` | D-005, FR-016 |
| F4 | `restrict,command="…/deploy-entry"` dans `authorized_keys` | ADR-0002 (clé limitée à une commande forcée), D-019 |
| F5 | Sur `main` : Trivy, SBOM et smoke test du digest poussé | FR-016 (exactement l'artefact contrôlé) |
| F6 | `state/current` seul propriétaire du digest ; pas d'image dans le `.env` | ADR-0002 (retour à la version précédente) |
| F7 | `deploy` possède `/srv/fildeau` (0750, `config/` 0600), timers sous `deploy` ; secrets générés sur le serveur, jamais affichés | AGENTS.md (secrets), plan L0.3 |
| F8 | `bootstrap.sh` vérifie restic ≥ 0.17 et Python ≥ 3.12 ; après la revue : présence de restic seulement (sauvegarde par fichier temporaire) | plan L0.4 (`--stdin-from-command`), D3 |
| F9 | Adresse d'origine = dernière valeur de `X-Forwarded-For` posée par Caddy | FR-007 (compte + origine), plan L0.1 |
| F10 | `concurrency` dans `deploy.yml` en plus du verrou serveur | plan L0.5 (un déploiement à la fois) |
| F11 | `FILDEAU_DATA_PROTECTED=1` fixé dans `deploy/compose.yaml` | FR-018 |
| F12 | « Vérifiée » = restic sans erreur + `restic dump` lu par `pg_restore --list` + manifeste présent | FR-015 |
| F13 | Premier déploiement : pas de version précédente → reste en maintenance, échec signalé | FR-017 |

### 3. Tests

Cadre détecté : aucun code encore (pas de `manage.py`) ; cadre retenu par le plan : pytest + pytest-django, pytest-playwright (aucune nouvelle question de cadre). Tous les chemins ci-dessous sont **proposés** ; aucun test n'existe hors `tests/starter`.

```
CODE PATHS (L0, proposés)                                   USER FLOWS
[+] apps/accounts                                           [+] Connexion (390×844 et 1280×800)
  ├── login + axes                                            ├── [GAP] [→E2E] (browser) Connexion → accueil
  │   ├── [GAP] succès, échec, 5 échecs → blocage 15 min      ├── [GAP] [→E2E] (browser) 5 échecs → message de blocage
  │   ├── [GAP] clé = compte + dernière IP de X-Forwarded-For ├── [GAP] [→E2E] (browser) Premier mot de passe imposé
  │   └── [GAP] remise à zéro après succès                    └── [GAP] [→E2E] (browser) Déconnexion
  ├── SessionPolicyMiddleware                               [+] Comptes (Direction)
  │   ├── [GAP] 7 jours glissants, 30 jours absolus           ├── [GAP] [→E2E] (browser) Créer un compte technicien
  │   └── [GAP] session antérieure à sessions_revoked_at      └── [GAP] [→E2E] (browser) Technicien → /comptes/ refusé
  ├── PasswordChangeRequired                                [+] États d'erreur
  │   └── [GAP] redirection tant que must_change_password     ├── [GAP] Mot de passe trop court ou courant
  ├── LoginRequiredMiddleware + @access_policy                └── [GAP] Compte désactivé → refus immédiat
  │   ├── [GAP] anonyme → connexion sur toute route non publique
  │   ├── [GAP] bureau et technicien → 403 sur /comptes/
  │   └── [GAP] inventaire : chaque route a une politique ; pages publiques = liste attendue
  ├── actions de gestion → AuditEntry
  │   └── [GAP] chaque action journalisée, jamais de mot de passe
  └── signaux de connexion → AuditEntry
      └── [GAP] identifiant inconnu → « compte inconnu », texte non conservé
[+] apps/core
  ├── /healthz ── [GAP] 200 + version ; [GAP] 503 si base indisponible
  ├── en-têtes ── [GAP] HSTS, CSP, XFO, Referrer, Permissions
  ├── garde-fous ── [GAP] flush, seed_demo, migrate arrière refusés si protégé ; [GAP] permis hors protection
  ├── data_fingerprint ── [GAP] comptes (hors django_migrations et tables volatiles) ; [GAP] SHA-256 des fichiers
  │                   └── [GAP] --compare : table disparue, compte ou fichier différent = échec ; table ajoutée = OK
  └── sécurité des migrations ── [GAP] destructif refusé sauf liste ; [GAP] champ obligatoire sans db_default refusé
                              └── [GAP] harnais « données intactes après migration »
[+] deploy/bin/fildeau + deploy-entry (Python)
  ├── deploy ── [GAP] ordre des étapes, codes 2 à 8, ligne RESULT avec durées
  │          ├── [GAP] refus : marqueur absent, digest invalide, volume Docker présent
  │          ├── [GAP] répétition en échec → aucun arrêt du service
  │          ├── [GAP] santé en échec → version précédente ; premier déploiement → maintenance + échec
  │          └── [GAP] state/current mis à jour seulement en cas de succès
  ├── backup ── [GAP] M1 = M2 → instantané ; M1 ≠ M2 → refaire ×3 puis échec ; [GAP] dump en échec → aucun instantané
  ├── restore-test ── [GAP] empreintes = manifeste ; nettoyage limité à restore-test/
  ├── compose ── [GAP] refus de down -v, volume rm/prune, system prune --volumes
  └── deploy-entry ── [GAP] accepte seulement « deploy sha256:<64 hex> » et « rollback »
                   └── [GAP] [→E2E] (headless) injection refusée ; jeton lu sur l'entrée standard, jamais en argument
[+] deploy/compose.yaml ── [GAP] contrat : montages hôte (/var/lib/postgresql, /data), seul caddy publie, FILDEAU_DATA_PROTECTED=1, rôle app ≠ superutilisateur
[+] image (job build) ── [GAP] [→E2E] (headless) smoke du digest poussé : migrate, /healthz, connexion, en-têtes, utilisateur non root
[+] serveur (preuves manuelles consignées) ── sshd -T, refus par mot de passe, ufw, mises à jour, HTTPS, restauration, déploiement à empreintes identiques

COVERAGE: 0/52 paths tested (0 %, tout est à écrire) | Code paths: 0/42 | User flows: 0/10
QUALITY: ★★★:0 ★★:0 ★:0 | GAPS: 52 (10 E2E browser, 2 E2E headless, 0 eval)
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

Constats (lacunes ajoutées à la liste des tests du plan d'origine, chacune protégée par une carte de valeur dans le plan de test) : 1) blocage par compte + IP réelle derrière Caddy ; 2) plafond de 30 jours ; 3) révocation des sessions ; 4) inventaire des pages publiques ; 5) `/healthz` en 503 ; 6) exclusion des tables volatiles ; 7) refus d'un champ obligatoire sans `db_default` ; 8) refus d'un déploiement avec volume Docker ; 9) premier déploiement ; 10) `state/current` seulement après succès ; 11) reprise M1/M2 ; 12) injection et jeton dans `deploy-entry` ; 13) contrat Compose. Règle de régression : aucun comportement existant menacé (aucun code produit) ; tests du socle (`tests/starter`) conservés et ajoutés au gate (D14). Aucun périmètre LLM/eval. Tests rendus obsolètes : aucun.

Plan de test : `~/.gstack/projects/jpfroud-fildeau/jpfro-001-v1-intervention-complete-eng-review-test-plan-20261211-171952.md`.

Dispositions : lacunes 1 à 13 accepted (preuves requises des comportements approuvés D4 à D10, D14, F2, F6, F9, F13).

### 4. Performance

1. [INFORMATIONAL] (confidence: 6/10) specs/001-v1-intervention-complete/plan.md:114 — Medium confidence, verify this is actually an issue : SHA-256 de tous les fichiers calculé deux fois pendant la coupure (plan.md:165-166) ; échelle [estimated] quelques Go par an, durée non mesurée → D13.

Autres points examinés sans constat : comptages par table (dizaines de tables, petits volumes) ; écriture de session à chaque requête (≈ 10 utilisateurs) ; `/healthz` = une requête simple ; journaux axes négligeables ; gunicorn 3 workers [estimated], mémoire du VPS à confirmer sur la fiche « Exploitation ».

Dispositions : 1 accepted (D13, A).

### Outside voice (avis indépendant)

Outside voice unavailable: Codex CLI non installé ; le relecteur natif de secours (sous-agent Plan) n'a pas rendu de rapport complet en cinq minutes (agent arrêté : succès ; minuteur terminé seul). Fix : installer la CLI Codex pour un avis externe, ou relancer l'avis indépendant lors d'une prochaine revue. Continuing to planning decisions and Approval readiness. (OUTSIDE_VOICE_UNAVAILABLE)

Consigné : `codex-plan-review` statut `unavailable`, source `none`. Aucun constat extérieur ; Cross-model tension sautée ; aucune couverture extérieure revendiquée.

### Diagrammes

```
Déploiement (bouton)
JP → deploy.yml (main, environnement dev-partage, un seul à la fois)
  ├─ CI Success du commit ? ── non → échec, rien n'est fait
  ├─ gh attestation verify (commit, main, ci.yml) → digest ── échec → stop
  └─ ssh deploy@serveur « deploy sha256:… » (jeton sur l'entrée standard)
       deploy-entry ── autre texte → refus (2)
       fildeau deploy
         1 marqueur, digest, aucun volume Docker ── 2
         2 verrou ── 3 ; pull ── 4
         3 répétition : dump → PostgreSQL temporaire → migrate ── 5 (service intact)
         4 arrêt de app (Caddy : page de maintenance)
         5 sauvegarde vérifiée + empreinte avant ── 6 → ancienne version redémarrée
         6 migrate + empreinte après + comparaison ── 7 → ancienne version, sauvegarde « avant » disponible
         7 nouvelle version + /healthz ── 8 → version précédente (ou maintenance au premier déploiement)
         8 state/current et previous ; RESULT deploy ok … (durées)

Sauvegarde (timer 02:30) et restauration (dimanche 03:30)
fildeau backup : M1 → restic (pg_dump en flux + media + config + manifeste) → M2
  M1 ≠ M2 → refaire (3 essais) → échec signalé
  vérification : restic dump | pg_restore --list ; forget 7/4/12 --prune ; check hebdomadaire ; signal de surveillance
fildeau restore-test : dernier instantané → répertoire temporaire → PostgreSQL temporaire → empreintes = manifeste ?
```

Fichiers qui demanderont un schéma en commentaire : `deploy/bin/fildeau` (étapes du déploiement et codes de sortie).

### Failure modes

| Chemin | Panne réaliste | Test / traitement | Visible ? |
|---|---|---|---|
| Connexion | Tous les utilisateurs vus avec l'IP de Caddy → blocage collectif | Test X-Forwarded-For (F9) | Oui (message) |
| Sessions | Plafond de 30 jours inopérant | Test du middleware (D6) | Non sans test → couvert |
| Accès | Vue publique par oubli | `LoginRequiredMiddleware` + inventaire (D9) | Couvert |
| Base | Données hors du montage (PostgreSQL 18) | Test du contrat Compose + refus au déploiement (F2) | Couvert |
| Déploiement | Migration en échec | Transaction de migration annulée, code 7, ancienne version | Oui (workflow rouge) |
| Déploiement | Migration qui supprime des lignes | Comparaison des empreintes, code 7 ; restauration manuelle depuis la sauvegarde « avant » (runbook) | Oui |
| Déploiement | Ancienne version incompatible avec le schéma | Test de compatibilité des migrations (D5) | Couvert |
| Sauvegarde | Disque plein, restic en échec | Code d'erreur, journal ; alerte e-mail obligatoire avant données réelles (FR-054) | Journal seulement jusqu'à FR-054 (aucune donnée réelle d'ici là) |
| Restauration | Manifeste incohérent (écriture pendant la sauvegarde) | M1/M2 + reprise (D4) | Couvert |
| Certificat | Limite Let's Encrypt atteinte | Environnement de test, repli ZeroSSL facultatif, repli D-010 | Oui (navigateur) |
| SSH | Blocage pendant le durcissement | Session ouverte conservée, console de l'hébergeur | Oui |
| Jeton | Jeton du registre dans un journal | Lecture sur l'entrée standard, test (F4, D3) | Couvert |
| Redémarrage | Redémarrage nocturne pendant un déploiement → `app` reste arrêtée | Déploiements de jour ; page de maintenance ; alerte FR-054 | Oui (maintenance) |

Critical gaps : 0 (aucun chemin sans test, sans traitement d'erreur et silencieux).

### NOT in scope

- Copie des sauvegardes hors du serveur (D-009) et alertes e-mail (FR-054) : obligatoires avant les premières données réelles, prévues avant l'ouverture au client (L6).
- CodeQL : hors gate en L0 (voir « Suites (backlog) »).
- Paquet GHCR public : simplifierait le déploiement mais publie une image ; accord de JP nécessaire (voir « Suites (backlog) »).
- Rôles PostgreSQL séparés pour la migration et l'exécution : le rôle non superutilisateur (D10) couvre l'essentiel en L0.
- Sauvegarde des données de Caddy : certificats réémis automatiquement (renouvellement exempté de la limite).
- fail2ban : `ufw limit` et clés seules suffisent pour un serveur.
- Haute disponibilité : un seul VPS par choix (D-002).

### What already exists

- Gate : `scripts/check_ci_gate.py` et `templates/ci-gate.yml` réutilisés tels quels pour `CI Success`.
- Contrôles du socle : commandes de `starter-checks.yml` réutilisées dans `quality` (D14), fichier conservé.
- Dependabot : `.github/dependabot.yml` (actions) étendu à `uv` et `docker`.
- Django : vues d'authentification, `LoginRequiredMiddleware`, `SecurityMiddleware`, `XFrameOptionsMiddleware`, validateurs, Argon2, sessions ; django-axes, whitenoise.
- GitHub : attestations (`actions/attest-build-provenance`, `gh attestation verify`), environnements, API Deployments, protection de branche.
- Serveur : restic (forget, check, dump), Caddy (HTTPS automatique, `handle_errors`), politiques de redémarrage Docker, timers systemd, unattended-upgrades, ufw.
- Aucune extraction de code partagé décidée : la restauration temporaire reste interne à `fildeau` (D1).

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| Application L0.1 | `apps/`, `config/`, `tests/` | — |
| CI | `.github/workflows/`, `.github/dependabot.yml`, `Dockerfile` | Application L0.1 (squelette) |
| Exploitation | `deploy/`, `tests/ops` | contrat `data_fingerprint` (défini dans ce plan) |
| Serveur | `deploy/server/` + VPS | — |

Lane A : Application → CI (modules partagés : `tests/`). Lane B : Exploitation (indépendante). Lane C : Serveur (indépendante). Ordre d'exécution : une seule session réalise les lanes l'une après l'autre (A puis C puis B), car les PR et le serveur sont pilotés depuis ce poste ; conflits possibles seulement sur `tests/` et `pyproject.toml`.

## Implementation Tasks

Synthesized from this review's findings. Each task derives from a specific finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : ratios par défaut (échafaudage ~100x, tests ~50x, fonctionnalités ~30x, architecture ~5x), ajustés au travail réel ; T14 et T17 sont les plus longs.

- [ ] **T1 (P1, human: ~2h / CC: ~15min)** — deploy/compose — Monter `/var/lib/postgresql` et `/data`, tester le contrat Compose, refuser un déploiement avec volume Docker
  - Surfaced by: Architecture — constat 1 (plan.md:136, PostgreSQL 18)
  - Files: `deploy/compose.yaml`, `tests/ops/test_compose_contract.py`, `deploy/bin/fildeau`
  - Verify: `uv run pytest tests/ops -k compose`
- [ ] **T2 (P1, human: ~2h / CC: ~15min)** — sauvegarde — Empreintes M1/M2 avec reprise, tables volatiles exclues
  - Surfaced by: Architecture — constat 2 (D4)
  - Files: `deploy/bin/fildeau`, `apps/core/fingerprint.py`, `tests/ops/test_backup.py`
  - Verify: `uv run pytest tests/ops -k backup`
- [ ] **T3 (P1, human: ~2h / CC: ~15min)** — migrations — Refuser les migrations incompatibles avec la version précédente
  - Surfaced by: Architecture — constat 3 (D5)
  - Files: `tests/test_migration_safety.py`, `deploy/approved-destructive-migrations.txt`
  - Verify: `uv run pytest -k migration_safety`
- [ ] **T4 (P1, human: ~2h / CC: ~15min)** — CI — Exécution planifiée sans publication, scan du digest déployé ; scan et smoke du digest poussé sur `main`
  - Surfaced by: Architecture — constats 4 et 7 (D8, F5)
  - Files: `.github/workflows/ci.yml`
  - Verify: exécution `workflow_dispatch` et `push` sur `main` observées vertes
- [ ] **T5 (P1, human: ~1h / CC: ~10min)** — état du serveur — `state/current` seul propriétaire du digest
  - Surfaced by: Architecture — constat 5 (F6)
  - Files: `deploy/bin/fildeau`, `specs/001-v1-intervention-complete/contracts/ops.md`
  - Verify: `uv run pytest tests/ops -k state`
- [ ] **T6 (P1, human: ~2h / CC: ~15min)** — deploy.yml — Digest obtenu par attestation vérifiée, `concurrency`, déploiement GitHub enregistré
  - Surfaced by: Architecture — constat 6 (F3, F10)
  - Files: `.github/workflows/deploy.yml`
  - Verify: premier déploiement par le bouton consigné
- [ ] **T7 (P1, human: ~1h / CC: ~10min)** — accès — `LoginRequiredMiddleware` + inventaire des routes
  - Surfaced by: Architecture — constat 8 (D9)
  - Files: `config/settings.py`, `apps/accounts/policies.py`, `tests/test_access_inventory.py`
  - Verify: `uv run pytest -k access`
- [ ] **T8 (P1, human: ~1h / CC: ~10min)** — base — Rôle `fildeau_app` non superutilisateur
  - Surfaced by: Architecture — constat 9 (D10)
  - Files: `deploy/db-init/`, `deploy/compose.yaml`, `compose.yaml`
  - Verify: contrat Compose + `rolsuper = false` constaté sur le serveur
- [ ] **T9 (P2, human: ~30min / CC: ~5min)** — Caddy — Page de maintenance par `handle_errors`, e-mail ACME facultatif, essai en environnement de test
  - Surfaced by: Architecture — constats 10 et 14 (D2, D11)
  - Files: `deploy/Caddyfile`, `deploy/maintenance.html`, `docs/operations/runbook.md`
  - Verify: page de maintenance servie `app` arrêtée ; certificat de production obtenu
- [ ] **T10 (P1, human: ~2h / CC: ~20min)** — serveur — Propriétaire de `/srv/fildeau`, secrets générés sur place, versions restic et Python, Docker dans les mises à jour, `live-restore`, `restrict`
  - Surfaced by: Architecture — constats 11, 12, 15 (F4, F7, F8, D12)
  - Files: `deploy/server/bootstrap.sh`, `deploy/server/` (sshd, ufw, unattended-upgrades)
  - Verify: shellcheck ; `sshd -T`, `ufw status`, droits constatés sur le serveur
- [ ] **T11 (P2, human: ~15min / CC: ~2min)** — CI — Contrôles du socle dans `quality`
  - Surfaced by: Architecture — constat 13 (D14)
  - Files: `.github/workflows/ci.yml`
  - Verify: job `quality` vert avec les trois commandes
- [ ] **T12 (P1, human: ~2h / CC: ~15min)** — sessions — `sessions_revoked_at` et middleware de politique de session
  - Surfaced by: Code quality — constat 1 (D6)
  - Files: `apps/accounts/models.py`, `apps/accounts/middleware.py`, `tests/accounts/test_sessions.py`
  - Verify: `uv run pytest tests/accounts -k session`
- [ ] **T13 (P2, human: ~1h / CC: ~10min)** — journal — Signaux de connexion vers `AuditEntry` sans texte inconnu ; adresse d'origine derrière Caddy
  - Surfaced by: Code quality — constats 2 et 3 (D7, F9)
  - Files: `apps/accounts/signals.py`, `config/settings.py`, `tests/accounts/test_audit.py`
  - Verify: `uv run pytest tests/accounts -k audit`
- [ ] **T14 (P1, human: ~1d / CC: ~1h)** — exploitation — `fildeau` et `deploy-entry` en Python : déploiement vérifié, premier déploiement, garde-fous, `compose`
  - Surfaced by: Code quality — constats 4, 5, 6, 7 (D1, D3, F11, F12, F13)
  - Files: `deploy/bin/fildeau`, `deploy/bin/deploy-entry`, `deploy/compose.yaml`, `tests/ops/`
  - Verify: `uv run pytest tests/ops`
- [ ] **T15 (P1, human: ~30min / CC: ~5min)** — documents — Corriger le statut de validation de la spec
  - Surfaced by: Scope Challenge — constat 2 (F1)
  - Files: `specs/001-v1-intervention-complete/spec.md`, `docs/plans/current.md`
  - Verify: relecture
- [ ] **T16 (P2, human: ~15min / CC: ~2min)** — mesure — Durée de chaque étape dans la ligne `RESULT`
  - Surfaced by: Performance — constat 1 (D13)
  - Files: `deploy/bin/fildeau`
  - Verify: ligne `RESULT` du premier déploiement
- [ ] **T17 (P1, human: ~3h / CC: ~30min)** — tests — Écrire les tests des lacunes 1 à 13 du plan de test
  - Surfaced by: Tests — constats 1 à 13
  - Files: `tests/`, `tests/e2e/`, `tests/ops/`
  - Verify: `uv run pytest` et job `e2e` verts

## Decision ledger

### R1: Page de maintenance pendant un déploiement
Finding: A10, INFORMATIONAL, confidence 7/10, plan.md:164 « Bascule Caddy en page de maintenance, arrêt de `app` », reviewer Claude
Plan baseline: proposition d'origine (plan.md:137, :164) : bascule de Caddy en mode maintenance par le déploiement, mécanisme non précisé
Runtime evidence: unknown (aucun code) ; `handle_errors` est une fonction documentée de Caddy
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R1 mécanisme de maintenance | bascule non précisée, pending | `handle_errors` 502/503/504 → page statique, aucune étape de bascule | indicateur posé puis retiré par `fildeau deploy` |
Question D2:
D2 — Page de maintenance (plan.md:164). ELI10 : pendant le changement de version, l'application est arrêtée environ une minute ; il faut afficher « maintenance » plutôt qu'une erreur. Soit Caddy affiche la page dès que l'application ne répond pas (rien à allumer), soit le script allume puis éteint un mode maintenance. Stakes : un interrupteur oublié bloque le site en maintenance. Recommendation: A because une page servie automatiquement n'a aucun état à oublier et couvre aussi les pannes hors déploiement. Pros / cons: ✅ A sans état, moins de code ; ❌ A la page s'affiche aussi lors d'une vraie panne (texte adapté). ✅ B contrôle explicite ; ❌ B état à gérer, risque de rester en maintenance. Net: A. Completeness: A 10/10, B 8/10.
Header: Maintenance
Options:
A) Page automatique (recommended)
Caddy `handle_errors` sert une page statique pour 502/503/504 ; aucune bascule dans `fildeau deploy`. Effort human ~30 min / CC ~5 min ; risque faible ; maintenance nulle.
B) Interrupteur explicite
Fichier indicateur + règle Caddy posés et retirés par `fildeau deploy`, nettoyage en cas d'échec. Effort human ~1 h / CC ~10 min ; risque de blocage en maintenance.
State: approved
Actual answer: A) Page automatique — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: Caddyfile `handle_errors` 502/503/504 → `maintenance.html` ; aucune étape de bascule dans `fildeau deploy` ; preuve sur le serveur : page servie quand `app` est arrêtée.
History: pending record saved and verified before the answer (11.12.2026)

### R2: Langage de la commande d'exploitation
Finding: C3, INFORMATIONAL, confidence 6/10, plan.md:89 « bin/ fildeau-deploy, fildeau-backup, fildeau-restore-test, deploy-entry, lib.sh », reviewer Claude
Plan baseline: proposition d'origine : scripts bash, shellcheck et tests pytest avec `docker` simulé (plan.md:21, :170)
Runtime evidence: unknown (aucun code) ; Python 3 est présent sur Ubuntu serveur (cloud-init)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R2 langage | bash, pending | Python, bibliothèque standard seulement | bash |
Question D3:
D3 — Langage de `fildeau` (plan.md:89). ELI10 : les commandes du serveur (déployer, sauvegarder, restaurer) enchaînent Docker, restic, JSON, délais et reprises. Recommendation: A because Python (sans dépendance) gère proprement JSON, délais, verrous et codes de sortie, et se teste avec le même pytest que l'application. Pros / cons: ✅ A erreurs structurées, tests lisibles, ruff/Bandit déjà en CI ; ❌ A dépend du Python de l'hôte (code compatible 3.12+). ✅ B usage classique pour l'exploitation ; ❌ B JSON et reprises fragiles, citations piégeuses. Net: A. Options differ in kind (no completeness score).
Header: Langage ops
Options:
A) Python standard (recommended)
Une commande `fildeau` en Python sans dépendance, compatible 3.12+, testée par pytest (exécutables `docker`/`restic` simulés). Effort human ~1 j / CC ~1 h.
B) Bash
Scripts bash + shellcheck + pytest avec faux `docker`. Effort comparable ; plus fragile pour JSON et reprises.
State: approved
Actual answer: A) Python standard — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: `deploy/bin/fildeau` et `deploy/bin/deploy-entry` en Python sans dépendance, compatibles 3.12+, couverts par ruff, Bandit et pytest (exécutables simulés) ; shellcheck réservé à `deploy/server/*.sh`.
History: pending record saved and verified before the answer (11.12.2026)

### R3: Cohérence du manifeste des sauvegardes à chaud
Finding: A2, INFORMATIONAL, confidence 8/10, plan.md:152 « `pg_dump -Fc` en flux ... + manifeste d'empreintes » et plan.md:153 « compare au manifeste de l'instantané », reviewer Claude
Plan baseline: proposition d'origine : manifeste calculé pendant la sauvegarde nocturne, application en service
Runtime evidence: unknown ; une écriture entre le comptage et le dump rend la comparaison fausse (fausse alerte) ou pousse à tolérer des écarts
Comparison grid:
| Choice | Current | A | B | C |
|---|---|---|---|---|
| R3 cohérence | non traitée, pending | empreinte avant et après ; différentes → refaire (3 essais) puis échec signalé | tolérance entre les valeurs avant et après | arrêt de l'application chaque nuit |
Question D4:
D4 — Manifeste des sauvegardes nocturnes (plan.md:152). ELI10 : la nuit, l'application tourne ; si quelqu'un saisit quelque chose pendant la sauvegarde, les comptes notés ne correspondent plus à la copie et le test de restauration du dimanche échouerait à tort. Recommendation: A because comparer l'empreinte avant et après garantit un manifeste exact sans arrêter le service ; la reprise ne se déclenche presque jamais à 02:30. Pros / cons: ✅ A exact, simple ; ❌ A rare reprise. ✅ B jamais de reprise ; ❌ B contrôle moins strict. ✅ C toujours exact ; ❌ C coupure chaque nuit et risque de ne pas redémarrer. Net: A. Completeness: A 10/10, B 7/10, C 8/10.
Header: Manifeste
Options:
A) Avant/après + reprise (recommended)
Empreinte M1, sauvegarde, empreinte M2 ; si M1 ≠ M2 la sauvegarde est refaite (3 essais) puis signalée en échec ; tables volatiles (sessions, journaux d'axes) exclues ; en déploiement l'application est arrêtée, M1 suffit. Effort human ~2 h / CC ~15 min.
B) Tolérance
Comptes restaurés acceptés entre M1 et M2. Effort comparable ; contrôle moins strict.
C) Arrêt nocturne
Application arrêtée pendant la sauvegarde chaque nuit. Coupure quotidienne, risque de panne si le redémarrage échoue.
State: approved
Actual answer: A) Avant/après + reprise — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: `fildeau backup` calcule M1 et M2, refait jusqu'à 3 fois puis échoue ; liste des tables volatiles dans une seule constante d'`apps/core` ; M1 seul pendant un déploiement ; tests : égalité, reprise, essais épuisés.
History: pending record saved and verified before the answer (11.12.2026)

### R4: Migrations compatibles avec le retour arrière
Finding: A3, INFORMATIONAL, confidence 8/10, plan.md:167 « redémarrage de la version précédente (code seulement, jamais de migration arrière) », reviewer Claude
Plan baseline: proposition d'origine (plan.md:115) : la CI refuse seulement les opérations destructives non approuvées
Runtime evidence: comportement Django/PostgreSQL : un champ NOT NULL ajouté sans valeur par défaut en base fait échouer les insertions de l'ancien code
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R4 contrôle CI | destructif seulement, pending | + champ obligatoire sans `db_default` et passage facultatif → obligatoire refusés sauf liste approuvée | destructif seulement |
Question D5:
D5 — Retour arrière sûr (plan.md:167). ELI10 : en cas d'échec, on relance l'ancienne version sur la base déjà migrée ; si la migration a ajouté un champ obligatoire sans valeur par défaut, l'ancienne version ne peut plus enregistrer. Recommendation: A because le retour arrière n'est fiable que si l'ancienne version accepte le nouveau schéma, et le test le vérifie mécaniquement. Pros / cons: ✅ A retour arrière garanti ; ❌ A migrations parfois en deux temps. ✅ B plus simple ; ❌ B retour arrière cassé sans avertissement. Net: A. Completeness: A 10/10, B 6/10.
Header: Migrations
Options:
A) Contrôle étendu (recommended)
Le test CI refuse aussi `AddField` non nul sans `db_default` et `AlterField` facultatif → obligatoire, sauf ligne approuvée par JP. Effort human ~2 h / CC ~15 min.
B) Destructif seulement
Contrôle d'origine. Aucun effort ; retour arrière non garanti.
State: approved
Actual answer: A) Contrôle étendu — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: test de sécurité des migrations étendu à `AddField` non nul sans `db_default` et à `AlterField` facultatif → obligatoire, avec exception par ligne approuvée ; tests des deux refus et de l'exception.
History: pending record saved and verified before the answer (11.12.2026)

### R5: Fermeture des sessions d'un compte
Finding: C1, INFORMATIONAL, confidence 7/10, plan.md:107 « « Fermer les sessions » supprime les sessions du compte », reviewer Claude
Plan baseline: proposition d'origine : suppression des sessions du compte
Runtime evidence: les sessions Django en base ne sont pas indexées par compte (lecture de chaque session nécessaire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R5 mécanisme | suppression, pending | `User.sessions_revoked_at` vérifié par un middleware unique de politique de session (avec le plafond de 30 jours) | décoder toutes les sessions et supprimer celles du compte |
Question D6:
D6 — Fermer les sessions (plan.md:107). ELI10 : pour déconnecter un téléphone perdu, il faut invalider les sessions d'un compte ; Django ne sait pas les retrouver directement. Recommendation: A because une date « sessions fermées le » sur le compte est immédiate, sans parcours des sessions, et réunit au même endroit la règle des 30 jours. Pros / cons: ✅ A simple, un seul responsable de la validité des sessions ; ❌ A un champ de plus. ✅ B pas de champ ; ❌ B parcours de toutes les sessions, logique dispersée. Net: A. Completeness: A 10/10, B 8/10.
Header: Sessions
Options:
A) Date de révocation (recommended)
Champ `sessions_revoked_at` posé par « Fermer les sessions » et la réinitialisation ; middleware unique refusant toute session antérieure ou de plus de 30 jours. Effort human ~2 h / CC ~15 min.
B) Suppression par parcours
Décoder chaque session et supprimer celles du compte. Effort comparable ; plus lent et dispersé.
State: approved
Actual answer: A) Date de révocation — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: champ `User.sessions_revoked_at` ; middleware unique de politique de session (plafond de 30 jours + révocation) ; posé par « Fermer les sessions » et la réinitialisation du mot de passe ; tests des deux refus.
History: pending record saved and verified before the answer (11.12.2026)

### R6: Journal des échecs de connexion
Finding: C2, INFORMATIONAL, confidence 7/10, plan.md:109 « chaque action écrit une entrée AuditEntry (... jamais de mot de passe) » et spec FR-010, reviewer Claude
Plan baseline: proposition d'origine : journal des actions de gestion ; connexions et échecs non précisés
Runtime evidence: unknown ; un mot de passe tapé dans le champ identifiant serait enregistré tel quel
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R6 échecs | non précisé, pending | signaux Django/axes → `AuditEntry` ; identifiant inconnu = « compte inconnu », texte saisi non conservé | texte saisi conservé pour chaque échec |
Question D7:
D7 — Échecs de connexion dans le journal (FR-010). ELI10 : il arrive qu'on tape son mot de passe dans la case identifiant ; si on journalise ce texte, un mot de passe finit dans le journal. Recommendation: A because FR-010 interdit tout mot de passe dans les journaux et le compte visé reste connu quand il existe. Pros / cons: ✅ A aucune fuite ; ❌ A moins d'indices sur les essais d'identifiants inconnus. ✅ B plus d'indices ; ❌ B fuite possible de mots de passe. Net: A. Completeness: A 10/10, B 5/10.
Header: Journal échecs
Options:
A) Sans texte inconnu (recommended)
Connexions, déconnexions, échecs et blocages écrits dans `AuditEntry` par les signaux ; identifiant inconnu journalisé comme « compte inconnu ». Effort human ~1 h / CC ~10 min.
B) Texte saisi conservé
Chaque échec garde l'identifiant tapé. Effort comparable ; risque de mot de passe en clair.
State: approved
Actual answer: A) Sans texte inconnu — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: récepteurs des signaux `user_logged_in`, `user_logged_out`, `user_login_failed` et du blocage d'axes écrivant `AuditEntry` ; identifiant inconnu noté « compte inconnu » ; test qu'aucun texte saisi inconnu n'est stocké.
History: pending record saved and verified before the answer (11.12.2026)

### R7: CI planifiée
Finding: A7, INFORMATIONAL, confidence 8/10, plan.md:120 « et planifié chaque jour (scan des dépendances et de l'image hors commit) », reviewer Claude
Plan baseline: proposition d'origine : exécution quotidienne de toute la CI (le job `build` publierait une image sur `main`)
Runtime evidence: unknown ; AGENTS.md exige des contrôles sur la version réellement déployée
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R7 exécution planifiée | CI complète + publication, pending | aucune publication ; scan du digest du dernier déploiement `dev-partage` (API Deployments) + pip-audit | CI complète avec publication quotidienne |
Question D8:
D8 — Exécution quotidienne de la CI (plan.md:120). ELI10 : chaque jour, la CI doit repérer les nouvelles failles ; si elle reconstruit et publie une image, elle remplit le registre et ne contrôle pas la version vraiment en service. Recommendation: A because il faut scanner ce qui tourne sur le serveur, sans créer d'image inutile. Pros / cons: ✅ A contrôle la version en service, registre propre ; ❌ A le déploiement doit enregistrer son digest. ✅ B rien à ajouter ; ❌ B image publiée chaque jour, version déployée non scannée. Net: A. Completeness: A 10/10, B 6/10.
Header: CI planifiée
Options:
A) Scan du déployé (recommended)
Les exécutions planifiées ne publient rien ; Trivy sur le digest du dernier déploiement `dev-partage` enregistré par `deploy.yml`, pip-audit sur le lock. Effort human ~2 h / CC ~15 min.
B) CI complète quotidienne
Reconstruction et publication chaque jour. Aucun effort ; registre encombré, version déployée non contrôlée.
State: approved
Actual answer: A) Scan du déployé — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: exécutions planifiées sans construction ni publication ; scan Trivy du digest du dernier déploiement `dev-partage` (annonce claire s'il n'y en a pas encore) et pip-audit ; `deploy.yml` enregistre le déploiement avec son digest.
History: pending record saved and verified before the answer (11.12.2026)

### R8: Authentification refusée par défaut
Finding: A8, INFORMATIONAL, confidence 7/10, plan.md:105 « décorateurs/mixins `@access_policy(...)` ... posés sur chaque vue », reviewer Claude
Plan baseline: proposition d'origine : décorateur sur chaque vue + test d'inventaire
Runtime evidence: Django 5.1+ fournit `LoginRequiredMiddleware` et `@login_not_required` (Layer 1)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R8 authentification | décorateurs seuls, pending | `LoginRequiredMiddleware` + décorateurs de rôle + test d'inventaire | décorateurs seuls + test d'inventaire |
Question D9:
D9 — Accès refusé par défaut (plan.md:105). ELI10 : si on oublie de protéger une page, elle devient publique ; Django sait refuser par défaut toute page non marquée publique. Recommendation: A because un oubli ne produit plus une fuite, avec un mécanisme intégré à Django. Pros / cons: ✅ A sûr par défaut, intégré ; ❌ A pages publiques à marquer. ✅ B déjà prévu ; ❌ B repose sur le test seul. Net: A. Completeness: A 10/10, B 8/10.
Header: Authentification
Options:
A) Refus par défaut (recommended)
`LoginRequiredMiddleware` ; connexion et santé marquées `@login_not_required` ; rôles par `@access_policy` ; test d'inventaire des routes et des pages publiques attendues. Effort human ~1 h / CC ~10 min.
B) Décorateurs seuls
Plan d'origine. Aucun effort de plus ; protection par le seul test.
State: approved
Actual answer: A) Refus par défaut — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: `LoginRequiredMiddleware` activé ; `@login_not_required` sur connexion et santé ; décorateurs de rôle ; test d'inventaire (politique sur chaque route, pages publiques = liste attendue).
History: pending record saved and verified before the answer (11.12.2026)

### R9: Rôle PostgreSQL de l'application
Finding: A9, INFORMATIONAL, confidence 7/10, plan.md:136 « `db` (PostgreSQL 18, non publié) », reviewer Claude
Plan baseline: non précisé ; par défaut, l'image crée un superutilisateur `POSTGRES_USER`
Runtime evidence: un superutilisateur peut exécuter des commandes système (`COPY ... TO PROGRAM`)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R9 rôle | superutilisateur de l'image, pending | rôle propriétaire non superutilisateur créé par un script d'initialisation ; superutilisateur réservé aux sauvegardes | superutilisateur de l'image |
Question D10:
D10 — Droits de l'application sur la base (plan.md:136). ELI10 : si l'application se connecte en « administrateur » de la base, une faille dans l'application donne aussi la main sur le conteneur de la base. Recommendation: A because le moindre privilège est demandé par ASVS niveau 2 et coûte un petit script. Pros / cons: ✅ A faille contenue ; ❌ A extensions à créer à l'avance. ✅ B rien à faire ; ❌ B escalade possible. Net: A. Completeness: A 10/10, B 6/10.
Header: Rôle base
Options:
A) Rôle restreint (recommended)
Script `docker-entrypoint-initdb.d` créant le rôle `fildeau_app` propriétaire de la base, non superutilisateur ; sauvegardes par le superutilisateur dans le conteneur. Effort human ~1 h / CC ~10 min.
B) Superutilisateur
Configuration par défaut de l'image. Aucun effort ; privilège excessif.
State: approved
Actual answer: A) Rôle restreint — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: `deploy/db-init/` crée `fildeau_app` (propriétaire, non superutilisateur) ; l'application s'y connecte en local et sur le serveur ; sauvegardes et restaurations par le superutilisateur dans le conteneur ; contrat Compose et constat `rolsuper = false` sur le serveur.
History: pending record saved and verified before the answer (11.12.2026)

### R10: Certificat HTTPS (D-010)
Finding: A11, INFORMATIONAL, confidence 6/10 (Medium confidence, verify this is actually an issue), plan.md:137 « HTTPS automatique Let's Encrypt (D-010) », reviewer Claude
Plan baseline: D-010 (JP) : nom OVH d'abord, repli sur un sous-domaine du client
Runtime evidence: Caddy essaie Let's Encrypt puis ZeroSSL quand aucun émetteur n'est imposé ; l'exigence d'un e-mail pour ZeroSSL n'est pas confirmée ; Let's Encrypt propose un environnement de test sans quota
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R10 émission | Let's Encrypt, repli D-010, pending | e-mail ACME facultatif lu dans le `.env` du serveur (repli ZeroSSL) + premier essai sur l'environnement de test de Let's Encrypt | Let's Encrypt seul puis repli D-010 |
Question D11:
D11 — Obtenir le certificat (D-010). ELI10 : la limite de certificats est partagée entre tous les serveurs OVH ; Caddy peut essayer une seconde autorité si on lui donne une adresse e-mail, et on peut d'abord tester la configuration sans consommer de quota. Recommendation: A because cela réduit le risque de devoir passer au domaine du client, sans rien imposer (l'e-mail reste facultatif et hors Git). Pros / cons: ✅ A plus de chances sur le nom OVH ; ❌ A une autorité tierce reçoit l'e-mail si JP le renseigne. ✅ B une seule autorité ; ❌ B repli plus probable. Net: A. Completeness: A 9/10, B 7/10.
Header: Certificat
Options:
A) Staging + repli (recommended)
Premier démarrage avec l'environnement de test, puis production ; `{$ACME_EMAIL}` facultatif dans le `.env` (vide par défaut). Effort human ~30 min / CC ~5 min.
B) Let's Encrypt seul
Configuration par défaut, repli D-010 en cas de refus. Aucun effort.
State: approved
Actual answer: A) Staging + repli — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: Caddyfile avec e-mail ACME facultatif lu dans le `.env` (vide par défaut, jamais dans Git) ; premier démarrage sur l'environnement de test de Let's Encrypt puis production ; procédure dans le runbook.
History: pending record saved and verified before the answer (11.12.2026)

### R11: Mises à jour de Docker
Finding: A14, INFORMATIONAL, confidence 6/10 (Medium confidence, verify this is actually an issue), plan.md:145 « Mises à jour de sécurité automatiques (`unattended-upgrades`) », reviewer Claude
Plan baseline: proposition d'origine : mises à jour de sécurité Ubuntu automatiques ; Docker installé depuis son dépôt officiel (hors origines autorisées par défaut)
Runtime evidence: unknown sur le serveur ; à vérifier dans la configuration d'unattended-upgrades
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R11 Docker | non mis à jour automatiquement, pending | dépôt Docker ajouté aux mises à jour automatiques + `live-restore` | mise à jour manuelle mensuelle (runbook) |
Question D12:
D12 — Mises à jour de Docker (plan.md:145). ELI10 : Docker vient d'un dépôt séparé que les mises à jour automatiques d'Ubuntu ignorent ; ses failles ne seraient corrigées que si quelqu'un y pense. Recommendation: A because un mainteneur seul oublie les tâches mensuelles, et `live-restore` limite l'interruption. Pros / cons: ✅ A correctifs sans intervention ; ❌ A rare redémarrage des conteneurs la nuit. ✅ B maîtrise ; ❌ B oubli probable. Net: A. Completeness: A 9/10, B 7/10.
Header: Docker
Options:
A) Automatique (recommended)
Origine Docker dans unattended-upgrades, `live-restore` dans `daemon.json`, fenêtre nocturne. Effort human ~30 min / CC ~5 min.
B) Manuelle
Contrôle mensuel décrit dans le runbook. Aucun effort maintenant ; dépend de la discipline.
State: approved
Actual answer: A) Automatique — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: `bootstrap.sh` ajoute l'origine Docker à unattended-upgrades, active `live-restore` et place la fenêtre de mise à jour la nuit ; note dans le runbook.
History: pending record saved and verified before the answer (11.12.2026)

### R12: Empreinte des fichiers pendant le déploiement
Finding: P1, INFORMATIONAL, confidence 6/10 (Medium confidence, verify this is actually an issue), plan.md:114 « empreinte SHA-256 de l'ensemble des fichiers », calculée deux fois pendant la coupure (plan.md:165-166), reviewer Claude
Plan baseline: proposition d'origine : SHA-256 de tous les fichiers avant et après chaque migration
Runtime evidence: volume [estimated] : quelques Go de photos par an ; durée non mesurée
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R12 empreinte des fichiers | SHA-256 complet, pending | SHA-256 complet + durée journalisée + seuil à revoir (backlog) | chemin + taille pendant le déploiement, SHA-256 dans les sauvegardes |
Question D13:
D13 — Coût de l'empreinte des fichiers (plan.md:114). ELI10 : calculer l'empreinte de toutes les photos prend du temps pendant la coupure ; aujourd'hui il y en a peu. Recommendation: A because SC-005 demande des empreintes identiques et le volume actuel est faible ; on mesure avant d'optimiser. Pros / cons: ✅ A conforme à SC-005, aucun code de plus ; ❌ A coupure qui grandira avec les photos. ✅ B coupure courte ; ❌ B contrôle plus faible, optimisation prématurée. Net: A. Completeness: A 10/10, B 8/10.
Header: Empreintes
Options:
A) Complet + mesure (recommended)
SHA-256 de tous les fichiers ; durée de chaque étape dans la ligne `RESULT` ; revoir si l'étape dépasse 20 s. Effort human ~15 min / CC ~2 min.
B) Léger au déploiement
Chemin et taille pendant le déploiement, SHA-256 complet dans les sauvegardes. Effort human ~1 h / CC ~10 min.
State: approved
Actual answer: A) Complet + mesure — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: SHA-256 complet conservé ; durée de chaque étape dans la ligne `RESULT` ; suite au backlog : revoir au-delà de 20 s.
History: pending record saved and verified before the answer (11.12.2026)

### R13: Contrôles du socle dans le gate
Finding: A16, INFORMATIONAL, confidence 7/10, .github/workflows/starter-checks.yml:11 « name: Starter structure (not product CI) », reviewer Claude
Plan baseline: proposition d'origine (plan.md:94) : `starter-checks.yml` conservé à part ; seul `CI Success` exigé
Runtime evidence: starter-checks.yml:18-21 exécute `scripts/check_starter.py`, `tests/starter`, `scripts/test_hook.cjs` ; non exigé par la protection prévue
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R13 contrôles du socle | hors gate, pending | exécutés aussi dans le job `quality` (donc dans `CI Success`) ; fichier du socle conservé | hors gate |
Question D14:
D14 — Contrôles du socle (starter-checks.yml:11). ELI10 : les vérifications des instructions et du hook ne bloquent pas une fusion si elles échouent. Recommendation: A because un seul gate stable doit tout couvrir (contrat CI) ; le fichier du socle reste intact pour ses mises à jour. Pros / cons: ✅ A garde-fous des agents protégés ; ❌ A une minute de CI en double. ✅ B rien à faire ; ❌ B régression silencieuse possible. Net: A. Completeness: A 10/10, B 7/10.
Header: Socle
Options:
A) Dans quality (recommended)
Les trois commandes du socle ajoutées au job `quality`. Effort human ~15 min / CC ~2 min.
B) Hors gate
Plan d'origine. Aucun effort.
State: approved
Actual answer: A) Dans quality — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: job `quality` exécutant `python3 scripts/check_starter.py`, `python3 -m unittest discover -s tests/starter -v` et `node scripts/test_hook.cjs` ; `starter-checks.yml` inchangé.
History: pending record saved and verified before the answer (11.12.2026)

### R14: Découpage en PR et ordre de livraison
Finding: A15 + pr-count, INFORMATIONAL, confidence 8/10, plan.md:133-170 (le déploiement L0.2 appelle la sauvegarde L0.4–L0.5 ; le durcissement L0.3 vient après le déploiement), reviewer Claude
Plan baseline: tranches L0.1 à L0.6 ; intention de session : 4 PR (spec, L0a, L0b, L0c) ; pas de `.gstack/ship-policy.json` (défaut : une PR par vague)
Runtime evidence: chaque PR coûte une CI complète, une revue GStack et une remise à jour avec `main` (protection stricte)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R14 PR | 4 PR, pending | 2 PR : (1) spec + L0.1 application et CI ; (2) L0.2–L0.6 exploitation ; serveur : durcissement d'abord | 4 PR : spec ; L0a ; L0b ; L0c |
| R14 ordre serveur | déploiement avant durcissement, pending | durcissement → installation → premier déploiement → test de restauration | ordre des tranches d'origine |
Question D15:
D15 — Nombre de PR et ordre (plan.md:133-170). ELI10 : le premier déploiement a besoin des sauvegardes, et le serveur doit être durci avant d'y installer quoi que ce soit ; chaque PR de plus coûte une revue et une CI. Recommendation: A because les éléments d'exploitation dépendent les uns des autres, et deux PR suffisent à garder des revues lisibles. Pros / cons: ✅ A ordre sûr, moins de crédits ; ❌ A seconde PR plus grosse. ✅ B PR plus petites ; ❌ B dépendances croisées, déploiement impossible avant L0c, 2 revues de plus. Net: A. Completeness: A 10/10, B 8/10.
Header: PR et ordre
Options:
A) 2 PR, durcir d'abord (recommended)
PR 1 : spec + L0.1 ; puis protection de `main`. PR 2 : image, Compose, Caddy, `fildeau`, `deploy-entry`, timers, `deploy.yml`, runbook. Sur le serveur : durcissement, installation, premier déploiement par le bouton, test de restauration. Effort : 2 revues, 2 cycles de CI.
B) 4 PR
Une PR par tranche ; 4 revues ; le déploiement attend la PR des sauvegardes.
State: approved
Actual answer: A) 2 PR, durcir d'abord — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: PR 1 (spec + L0.1), protection de `main`, puis PR 2 (L0.2 à L0.6) ; sur le serveur : durcissement, installation, premier déploiement par le bouton, test de restauration (section « Ordre de livraison et PR »).
History: pending record saved and verified before the answer (11.12.2026). La ligne « ordre serveur » est une correction de dépendance (le déploiement exige la sauvegarde), portée avec ce choix plutôt que posée à part : l'ordre d'origine n'était pas réalisable.

### R15: Paquet GHCR public (suite proposée)
Finding: TODO, INFORMATIONAL, plan.md « NOT in scope » (« Paquet GHCR public : simplifierait le déploiement mais publie une image ; accord de JP nécessaire »), reviewer Claude
Plan baseline: paquet privé (défaut de GitHub) ; jeton éphémère du workflow transmis au serveur pour tirer l'image (plan.md, Risques)
Runtime evidence: unknown (paquet pas encore publié) ; dépôt public (D-005)
Comparison grid:
| Choice | Current | A | B | C |
|---|---|---|---|---|
| R15 paquet public | non prévu, pending | inscrit au backlog, décision de JP | abandonné | rendu public dans la PR 2 |
Question D16:
D16 — Rendre public le paquet de l'image (suite). ELI10 : l'image du logiciel est rangée chez GitHub en privé et le serveur présente un jeton temporaire pour la récupérer ; le code étant déjà public, l'image pourrait l'être aussi, mais c'est une publication que seul JP décide. What : rendre public `ghcr.io/jpfroud/fildeau`. Why : supprimer le passage du jeton au serveur. Pros : déploiement plus simple, moins de secrets en transit. Cons : publication de l'image (sans secret), décision humaine requise. Context : dépôt public (D-005) ; L0 fonctionne avec le jeton éphémère ; à reprendre après le premier déploiement. Depends on : premier déploiement réussi, accord de JP. Recommendation: A because la publication exige l'accord explicite de JP et L0 fonctionne sans. Pros / cons: ✅ A décision laissée à JP ; ❌ A jeton toujours transmis. ✅ B rien à suivre ; ❌ B simplification perdue. ✅ C plus simple tout de suite ; ❌ C publication sans accord. Net: A. Options differ in kind (no completeness score).
Header: GHCR public
Options:
A) Ajouter au backlog (recommended)
Ligne dans `docs/plans/backlog.md` (Technique et exploitation), décision de JP. Aucun effort maintenant.
B) Ne pas garder
Aucune trace de la suite.
C) Faire maintenant (publication)
Paquet rendu public dans la PR 2 ; impossible sans l'accord de JP.
State: approved
Actual answer: A) Ajouter au backlog — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: une ligne dans `docs/plans/backlog.md` (Technique et exploitation) ; aucune publication ; décision de JP plus tard.
History: pending record saved and verified before the answer (11.12.2026)

### R16: Analyse CodeQL (suite proposée)
Finding: TODO, INFORMATIONAL, plan.md « NOT in scope » (« CodeQL : hors gate en L0 ») et research.md:62 (prémisse P6 non vérifiée), reviewer Claude
Plan baseline: analyse statique par ruff (règles S) et Bandit dans le gate ; pas de CodeQL
Runtime evidence: unknown ; CodeQL gratuit pour un dépôt public ; comportement sur les PR Dependabot non vérifié
Comparison grid:
| Choice | Current | A | B | C |
|---|---|---|---|---|
| R16 CodeQL | absent, pending | backlog : job non bloquant après L0, bloquant une fois stable | abandonné | ajouté au gate dans la PR 1 |
Question D17:
D17 — Analyse CodeQL (suite). ELI10 : CodeQL est l'analyseur de code de GitHub, gratuit pour les dépôts publics ; il complète Bandit, mais l'ajouter tout de suite au contrôle bloquant risque des échecs mal compris. What : ajouter CodeQL (Python et workflows). Why : seconde analyse statique, alertes dans l'onglet Sécurité. Pros : détection plus large, gratuite. Cons : une minute de CI de plus, faux positifs à trier, comportement sur Dependabot à vérifier. Context : ruff S et Bandit couvrent déjà le minimum ; ajouter après L0 en non bloquant, observer deux semaines. Depends on : PR 1 fusionnée. Recommendation: A because le gate couvre déjà l'analyse statique et un ajout non vérifié pourrait bloquer les fusions. Pros / cons: ✅ A ajout maîtrisé ; ❌ A couverture plus tard. ✅ B rien à faire ; ❌ B analyse gratuite ignorée. ✅ C couverture immédiate ; ❌ C risque de blocage des fusions. Net: A. Options differ in kind (no completeness score).
Header: CodeQL
Options:
A) Ajouter au backlog (recommended)
Ligne dans `docs/plans/backlog.md` : CodeQL non bloquant après L0, bloquant s'il est stable. Aucun effort maintenant.
B) Ne pas garder
Aucune trace de la suite.
C) Faire maintenant (gate)
Job CodeQL ajouté au gate dans la PR 1.
State: approved
Actual answer: A) Ajouter au backlog — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: une ligne dans `docs/plans/backlog.md` : CodeQL non bloquant après L0, bloquant une fois stable ; aucun changement de la CI de L0.
History: pending record saved and verified before the answer (11.12.2026)

### R17: Rétention des images GHCR (suite proposée)
Finding: TODO, INFORMATIONAL, plan.md « Risques et mesures » (« Facturation future du registre GHCR … rétention des anciennes images au backlog »), reviewer Claude
Plan baseline: une image publiée à chaque fusion sur `main`, aucune suppression
Runtime evidence: stockage GHCR « actuellement gratuit », préavis d'un mois promis (documentation GitHub billing, consultée le 11.12.2026)
Comparison grid:
| Choice | Current | A | B | C |
|---|---|---|---|---|
| R17 rétention | aucune, pending | backlog : nettoyage (garder les plus récentes et les déployées) si la facturation change | abandonné | workflow de nettoyage dans la PR 2 |
Question D18:
D18 — Rétention des anciennes images (suite). ELI10 : chaque version laisse une image chez GitHub ; c'est gratuit aujourd'hui et GitHub promet un mois de préavis avant de faire payer. What : supprimer les anciennes images en gardant les déployées. Why : éviter un coût futur. Pros : coûts maîtrisés. Cons : une règle mal réglée supprimerait une image utile au retour arrière. Context : les images déployées sont enregistrées dans les déploiements GitHub `dev-partage` (T6) ; à faire dès l'annonce d'une facturation. Depends on : annonce de GitHub, déploiements enregistrés. Recommendation: A because rien ne coûte aujourd'hui et une suppression mal réglée menacerait le retour arrière. Pros / cons: ✅ A aucun risque aujourd'hui ; ❌ A à surveiller. ✅ B rien à suivre ; ❌ B coût possible plus tard. ✅ C prêt d'avance ; ❌ C risque sur le retour arrière sans bénéfice actuel. Net: A. Options differ in kind (no completeness score).
Header: Rétention
Options:
A) Ajouter au backlog (recommended)
Ligne dans `docs/plans/backlog.md`, déclenchée par une annonce de facturation. Aucun effort maintenant.
B) Ne pas garder
Aucune trace de la suite.
C) Faire maintenant (nettoyage)
Workflow planifié de nettoyage dans la PR 2.
State: approved
Actual answer: A) Ajouter au backlog — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: une ligne dans `docs/plans/backlog.md`, déclenchée par une annonce de facturation de GHCR ; aucune suppression d'image en L0.
History: pending record saved and verified before the answer (11.12.2026)

### R18: Seuil de l'empreinte des fichiers (suite proposée)
Finding: TODO issu de R12 (D13), INFORMATIONAL, plan.md « Sauvegarde avant déploiement et garde-fous » étape 5 (SHA-256 complet, durée mesurée), reviewer Claude
Plan baseline: SHA-256 complet à chaque déploiement, durée journalisée (R12 approuvé)
Runtime evidence: volume [estimated] quelques Go par an ; durée inconnue avant L3 (photos)
Comparison grid:
| Choice | Current | A | B | C |
|---|---|---|---|---|
| R18 seuil | non suivi, pending | backlog : au-delà de 20 s, chemin + taille pendant le déploiement et SHA-256 dans les sauvegardes | abandonné | empreinte allégée dès la PR 2 |
Question D19:
D19 — Seuil de l'empreinte des fichiers (suite). ELI10 : avec beaucoup de photos, calculer leur empreinte pendant la mise à jour allongera la coupure ; on mesure la durée et on agit au-delà de 20 secondes. What : alléger l'empreinte des fichiers pendant le déploiement si l'étape dépasse 20 s. Why : tenir SC-012 (coupure de moins de 2 minutes). Pros : coupure courte à long terme. Cons : contrôle un peu moins strict pendant le déploiement. Context : durée affichée dans la ligne `RESULT` de chaque déploiement ; option B de D13. Depends on : L3 (photos) et premiers déploiements mesurés. Recommendation: A because R12 a choisi de mesurer avant d'optimiser. Pros / cons: ✅ A optimisation au bon moment ; ❌ A suivi à faire. ✅ B rien à suivre ; ❌ B coupure qui grandit sans alerte. ✅ C coupure courte dès maintenant ; ❌ C contrôle affaibli sans besoin mesuré. Net: A. Options differ in kind (no completeness score).
Header: Seuil empreinte
Options:
A) Ajouter au backlog (recommended)
Ligne dans `docs/plans/backlog.md` avec le seuil de 20 s. Aucun effort maintenant.
B) Ne pas garder
Aucune trace de la suite.
C) Faire maintenant (empreinte allégée)
Chemin + taille pendant le déploiement dès la PR 2.
State: approved
Actual answer: A) Ajouter au backlog — auto-decision authorized by JP's standing instruction (session message of 11.12.2026: « fais les choix recommandés »)
Accepted scope: une ligne dans `docs/plans/backlog.md` : revoir l'empreinte des fichiers si l'étape dépasse 20 s dans la ligne `RESULT` ; SHA-256 complet conservé en L0.
History: pending record saved and verified before the answer (11.12.2026)

Approval readiness: PASS — R1 à R18 (D2 à D19) vérifiés : chacun `State: approved`, `Actual answer` = option A, auto-décision autorisée par la consigne permanente de JP (message de session du 11.12.2026 : « fais les choix recommandés ») ; D1 (structure) = B, même autorisation, consigné dans le Scope Challenge ; travail commun F1 à F13 rattaché aux contrats approuvés cités ; lacunes de test 1 à 13 rattachées aux décisions approuvées ; aucune décision reportée ni en attente.

## Completion summary (revue technique du 11.12.2026)

- Step 0: Scope Challenge — scope accepted as-is (organisation plus petite retenue, D1 B, même périmètre)
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=3 verdict=complete`), 3 unverified premises
- Architecture Review: 15 issues found
- Code Quality Review: 7 issues found
- Test Review: diagram produced, 13 gaps identified
- Performance Review: 1 issue found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 4 items proposed (D16 à D19, auto-décision A, ajoutés à `docs/plans/backlog.md`, fichier des suites du projet)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex (CLI non installée) → relecteur natif de secours (sous-agent Plan), unavailable (aucun rapport complet en cinq minutes)
- Parallelization: 3 lanes, 0 parallel / 3 sequential
- Lake Score: 11/13 (R1, R3 à R9, R12 à R14 à 10/10 ; R10 et R11 à 9/10 ; R2 et R15 à R18 : options de nature différente, non notées)

### Unresolved decisions

Unresolved decisions that may bite you later: none.

### Suppressed findings

Aucun (aucun constat de confiance 3 ou 4).

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | `codex-plan-review` (codex → native Plan subagent fallback, plan-review) | Independent 2nd opinion | 1 | unavailable | no complete report within five minutes; no findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 36 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex (CLI non installée) → relecteur natif de secours (sous-agent Plan), phase plan-review, unavailable (aucun rapport complet en cinq minutes) ; aucun constat extérieur ; aucune couverture extérieure revendiquée.
- **CROSS-MODEL:** sans objet — aucune revue extérieure terminée.
- **VERDICT:** aucune revue CLEAR — Eng Review ISSUES OPEN (36 constats, tous traduits en décisions approuvées R1 à R18, travail commun F1 à F13 et tâches T1 à T17 ; 0 décision ouverte, 0 lacune critique) ; eng review required

NO UNRESOLVED DECISIONS
