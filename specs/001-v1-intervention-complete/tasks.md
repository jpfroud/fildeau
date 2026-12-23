---

description: "Tâches de la V1 : L0 à L6 détaillées"
---

# Tasks: V1 — une intervention complète, de la demande à la facturation

**Input**: Design documents from `specs/001-v1-intervention-complete/`

**Prerequisites**: plan.md (revu le 11.12.2026), spec.md, research.md, data-model.md, contracts/

**Tests**: demandés. TDD pour les garde-fous, les droits, les sessions et la commande `fildeau` : les tests sont écrits d'abord et doivent échouer avant l'implémentation.

**Organization**: une phase par User Story. **L0 (US1) est détaillée** dans l'ordre retenu par la revue technique (D15) : PR 1 (application et CI), protection de `main`, serveur durci d'abord, PR 2 (exploitation), mise en service. **L1 (US2) est détaillée** depuis le 12.12.2026 (T065) : PR 5 (répertoire et saisie), PR 6 (pièces jointes et réglages), mise en service. **L2 (US3) est détaillée** depuis le 12.12.2026 (T093) : une PR, puis la mise en service. **L3 (US4) est détaillée** depuis le 12.12.2026 (T095) : une PR, une QA GStack, puis la mise en service. **L4 (US5) est détaillée** depuis le 12.12.2026 (T097) : une PR, puis la mise en service. **L5 (US6) est détaillée** depuis le 12.12.2026 (T099) : une PR, puis la mise en service. **La clôture (L6) est détaillée** depuis le 12.12.2026 : `/speckit-converge` (Phase 10 : T169 à T181), puis T100 à T102 et T182 à T184 (Phase 9) ; une PR. Les tâches T1 à T17 et les lacunes de test 1 à 13 de la revue (plan.md) sont reprises et citées.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut se faire en parallèle (fichiers différents, aucune dépendance sur une tâche inachevée)
- **[Story]** : User Story concernée (US1 à US6)
- Chemins exacts dans chaque description

## Path Conventions

Projet unique à la racine : `config/`, `apps/<app>/` (gabarits dans `apps/<app>/templates/`, fichiers statiques dans `apps/core/static/` : `templates/` à la racine contient les modèles du socle), `tests/` (hors `tests/starter/`, propre au socle), `deploy/`, `.github/workflows/`.

Plan aligné le 11.12.2026 : le `Dockerfile` entre dans la PR 1 (le job `build` du gate en dépend) ; `deploy/server/bootstrap.sh` est versionné et revu dans la PR 2 ; les gabarits sont rangés dans les apps (voir ci-dessus).

---

## Phase 1: Setup (PR 1)

**Purpose**: projet Python/Django reproductible et outillage

- [x] T001 Créer le projet : `pyproject.toml` (Python 3.14 ; Django 5.2.x, psycopg 3, gunicorn, argon2-cffi, django-axes, whitenoise ; groupe dev : pytest, pytest-django, pytest-cov, pytest-playwright, ruff, bandit, pip-audit), `uv.lock`, `manage.py`, `config/__init__.py`, `config/wsgi.py`, `apps/__init__.py`
- [x] T002 [P] Configurer ruff (règles dont sécurité `S`), pytest (`DJANGO_SETTINGS_MODULE`, `--ignore=tests/starter`, marqueur `e2e`) et la couverture (`apps/`, migrations exclues, seuil 85 %) dans `pyproject.toml`
- [x] T003 [P] Compléter `.gitignore` (`staticfiles/`, `media/`, `.coverage`, `htmlcov/`) et créer `.dockerignore`
- [x] T004 [P] Créer `compose.yaml` (développement local : PostgreSQL 18, données fictives seulement) et `deploy/db-init/10-app-role.sh` (rôle `fildeau_app` propriétaire de la base, non superutilisateur ; revue D10, T8)
- [x] T005 [P] Documenter la commande locale rapide et la commande complète dans `README.md` (section « Développer »)

---

## Phase 2: Foundational (PR 1)

**Purpose**: socle Django commun à toutes les User Stories

**⚠️ CRITICAL**: aucune User Story ne commence avant la fin de cette phase

- [x] T006 Écrire `config/settings.py` piloté par variables d'environnement : base PostgreSQL (rôle `fildeau_app`), hachage Argon2 en tête, validateurs de mot de passe (12 caractères, courants, ressemblance, numérique), français et Europe/Zurich, `LoginRequiredMiddleware`, django-axes, whitenoise, sessions (7 jours glissants, cookies `Secure`, `HttpOnly`, `SameSite=Lax`), `SECURE_PROXY_SSL_HEADER`, HSTS 1 an sans sous-domaines ni preload, journalisation sur la sortie standard, sans `django.contrib.admin`
- [x] T007 Créer `config/urls.py`, `apps/core/apps.py` et `apps/accounts/apps.py`
- [x] T008 [P] Écrire les fixtures de test (comptes fictifs par rôle, client connecté, environnement protégé) dans `tests/conftest.py`
- [x] T009 [P] Créer le gabarit de base en français, sans script en ligne, avec déconnexion sur chaque écran (FR-009), dans `apps/core/templates/base.html` et la feuille de style `apps/core/static/core/site.css` (contraste AA, cibles tactiles d'au moins 44 px : FR-051)

**Checkpoint**: `manage.py check` passe, la page de connexion s'affiche en local

---

## Phase 3: User Story 1 - Accès sécurisé et données durables (Priority: P1) 🎯 MVP — L0

**Goal**: comptes individuels par rôle, accès refusé par défaut, journal de sécurité ; données du dev partagé conservées, sauvegardées, restaurables ; déploiement par digest vérifié (CA-10 à CA-12).

**Independent Test**: ouvrir l'adresse publique en HTTPS, se connecter avec un compte Direction, créer un compte Technicien, se connecter avec ce compte ; déployer une nouvelle version et vérifier que les comptages et empreintes sont identiques ; restaurer une sauvegarde sur une copie et comparer au manifeste (spec §US1, quickstart.md).

### PR 1 — Tests de l'application (L0.1, écrits d'abord) ⚠️

> **NOTE: écrire ces tests d'abord, s'assurer qu'ils ÉCHOUENT avant l'implémentation**

- [x] T010 [P] [US1] Tests du modèle `User` (identifiant enregistré en minuscules et unique, rôle obligatoire, `is_field_worker` vrai par défaut pour un technicien ; data-model.md User.username, User.role, User.is_field_worker) dans `tests/accounts/test_models.py`
- [x] T011 [P] [US1] Tests de connexion et de blocage : succès, échec, 5 échecs pour un même compte et une même origine → refus pendant 15 minutes avec message en français, autre origine non bloquée, remise à zéro après succès, origine = dernière valeur de `X-Forwarded-For` posée par Caddy (lacune 1), compte désactivé refusé (FR-006, FR-007) dans `tests/accounts/test_login.py`
- [x] T012 [P] [US1] Tests de sessions : expiration après 7 jours sans utilisation, plafond de 30 jours après la connexion (lacune 2), refus d'une session antérieure à `sessions_revoked_at` (lacune 3), déconnexion (FR-009, revue D6) dans `tests/accounts/test_sessions.py`
- [x] T013 [P] [US1] Tests du premier mot de passe imposé (`must_change_password`) et des validateurs (FR-006, FR-008) dans `tests/accounts/test_password.py`
- [x] T014 [P] [US1] Tests de la gestion des comptes : réservée à la Direction (Bureau et Technicien → 403), création avec mot de passe provisoire, rôle, « intervient sur le terrain », désactivation, réactivation, réinitialisation, fermeture des sessions, pas d'auto-désactivation ni d'auto-rétrogradation de la Direction, journal sans mot de passe (FR-003, FR-004, FR-006, FR-010) dans `tests/accounts/test_account_management.py`
- [x] T015 [P] [US1] Tests du journal de sécurité : connexion, déconnexion, échec, blocage ; identifiant inconnu noté « compte inconnu » sans le texte saisi (FR-010, revue D7) dans `tests/accounts/test_audit.py`
- [x] T016 [P] [US1] Test d'inventaire des routes : chaque vue a une politique d'accès déclarée, pages publiques = liste attendue (connexion, santé), anonyme redirigé vers la connexion (lacune 4, FR-001, revue D9) dans `tests/test_access_inventory.py`
- [x] T017 [P] [US1] Tests de `/healthz` (200 avec version, 503 si la base ne répond pas, aucune donnée ; lacune 5, contracts/health.md) et des en-têtes de sécurité (HSTS, CSP, X-Frame-Options, Referrer-Policy, Permissions-Policy) dans `tests/core/test_health.py` et `tests/core/test_security_headers.py`
- [x] T018 [P] [US1] Tests des garde-fous : `flush`, `seed_demo`, `loaddata` et toute migration arrière refusés avec `FILDEAU_DATA_PROTECTED=1`, permis sinon (FR-018) dans `tests/core/test_guards.py`
- [x] T019 [P] [US1] Tests des empreintes : `data_fingerprint --json` (comptages hors `django_migrations` et tables volatiles, lacune 6 ; SHA-256 des fichiers) et `--compare` (table disparue, compte ou fichier différent = échec ; table ajoutée = accepté) (FR-017) dans `tests/core/test_fingerprint.py`
- [x] T020 [P] [US1] Tests de sécurité des migrations (opérations destructives, champ obligatoire sans `db_default`, passage facultatif → obligatoire refusés sauf ligne de `deploy/approved-destructive-migrations.txt` ; lacune 7, revue D5, FR-019) et harnais « données intactes après migration » (CA-10) dans `tests/test_migration_safety.py` et `tests/test_data_intact.py`
- [x] T021 [P] [US1] Test des frontières entre apps (`apps.core` n'importe pas `apps.accounts`) dans `tests/test_boundaries.py`
- [x] T022 [P] [US1] Tests de `purge_expired` : sessions expirées et journaux django-axes de plus de 90 jours supprimés, aucune autre table touchée (data-model.md « Tables techniques ») dans `tests/core/test_purge.py`

### PR 1 — Implémentation de l'application (L0.1)

- [x] T023 [US1] Créer `accounts.User` et sa migration initiale (data-model.md User.username, User.first_name, User.last_name, User.role, User.is_field_worker, User.must_change_password, User.is_active, User.email, User.is_staff, User.is_superuser, User.sessions_revoked_at) dans `apps/accounts/models.py`
- [x] T024 [P] [US1] Créer `core.AuditEntry`, sa migration et la fonction d'écriture dans la même transaction (data-model.md AuditEntry.at, AuditEntry.actor, AuditEntry.action, AuditEntry.object_type, AuditEntry.object_id, AuditEntry.field, AuditEntry.old_value, AuditEntry.new_value) dans `apps/core/models.py` et `apps/core/audit.py`
- [x] T025 [US1] Écrire l'adresse d'origine (`client_ip` : dernière valeur de `X-Forwarded-For`, un seul proxy de confiance) dans `apps/core/http.py` et la politique d'accès (`access_policy` : `public`, `authenticated`, `office`, `direction`, `field` ; contracts/routes.md) dans `apps/core/policies.py` (revue F9, D9 ; dans `core` et non `accounts` pour respecter la frontière `core` → `accounts`)
- [x] T026 [US1] Écrire connexion, déconnexion (POST), changement de mot de passe, page de blocage et accueil `/` (nom et rôle ; contracts/routes.md), formulaires et messages en français, dans `apps/accounts/views.py`, `apps/accounts/forms.py`, `apps/accounts/urls.py` et `apps/accounts/templates/accounts/`
- [x] T027 [US1] Écrire le middleware unique de politique de session (plafond de 30 jours, `sessions_revoked_at`) et le middleware de premier mot de passe dans `apps/accounts/middleware.py` (revue D6, T12)
- [x] T028 [US1] Écrire la gestion des comptes par la Direction (liste, création, modification, désactivation, réactivation, réinitialisation, fermeture des sessions) avec une entrée `AuditEntry` par action dans `apps/accounts/views_manage.py` et `apps/accounts/templates/accounts/`
- [x] T029 [US1] Écrire les récepteurs de signaux de connexion, déconnexion, échec et blocage vers `AuditEntry` dans `apps/accounts/signals.py` (revue D7, T13)
- [x] T030 [P] [US1] Écrire la commande `create_account` (mot de passe saisi au terminal, jamais en argument) dans `apps/accounts/management/commands/create_account.py`
- [x] T031 [P] [US1] Écrire `/healthz` et le middleware d'en-têtes (CSP stricte, Permissions-Policy) dans `apps/core/views.py` et `apps/core/middleware.py`
- [x] T032 [P] [US1] Écrire les garde-fous : commandes `flush`, `migrate`, `loaddata` surchargées dans `apps/core/guards.py` et `apps/core/management/commands/`, et `seed_demo` (comptes fictifs, refusé en mode protégé) dans `apps/accounts/management/commands/seed_demo.py`
- [x] T033 [P] [US1] Écrire `data_fingerprint` (liste des tables volatiles dans une seule constante) dans `apps/core/fingerprint.py` et `apps/core/management/commands/data_fingerprint.py` (revue D4, T2)
- [x] T034 [P] [US1] Écrire la commande `purge_expired` (`clearsessions` et journaux django-axes de plus de 90 jours) dans `apps/core/management/commands/purge_expired.py`
- [x] T035 [P] [US1] Créer `deploy/approved-destructive-migrations.txt` (vide ; ajouter une ligne exige l'accord explicite de JP)
- [x] T036 [US1] Écrire le `Dockerfile` multi-étapes (dépendances depuis `uv.lock` avec `--locked`, utilisateur non root, `collectstatic` à la construction, gunicorn, `FILDEAU_VERSION`, images de base épinglées par digest)
- [x] T037 [P] [US1] Écrire les tests E2E en vue téléphone 390×844 et bureau 1280×800 (connexion, blocage, premier mot de passe, création d'un compte technicien, refus de `/comptes/` pour un technicien, déconnexion) dans `tests/e2e/test_access.py`
- [x] T038 [P] [US1] Écrire le smoke test de l'image (migrate, `/healthz`, page de connexion, en-têtes, utilisateur non root) dans `scripts/smoke_image.py`
- [x] T039 [US1] Écrire `.github/workflows/ci.yml` : `quality` (contrôles du socle avant `uv sync`, revue D14, T11), `unit-integration` (PostgreSQL 18 éphémère, couverture), `e2e`, `security` (pip-audit, Bandit, Gitleaks), `build` (PR : construction locale, Trivy, SBOM, smoke ; `main` : push GHCR puis Trivy, SBOM et smoke du digest poussé, attestation ; planifié : scan du digest déployé sans publication, revue D8, T4) et `CI Success` (`scripts/check_ci_gate.py`)
- [x] T040 [P] [US1] Étendre `.github/dependabot.yml` aux écosystèmes `uv`, `docker` et `docker-compose` (Django limité aux correctifs 5.2.x, Python à 3.14, pas de version majeure de PostgreSQL)
- [x] T041 [US1] Corriger le statut de validation de la spec dans `docs/plans/current.md` (revue F1, T15) et exécuter localement la commande complète
- [x] T042 [US1] Ouvrir la PR 1, faire la revue GStack (`/gstack-review`), corriger, fusionner quand `CI Success` est vert (accord L0 de JP) ; lien et résultat dans `docs/plans/current.md`
- [x] T043 [US1] Protéger `main` : PR obligatoire, `CI Success` exigé et à jour, pas de force push ni de suppression, règles appliquées aux administrateurs ; vérifier la configuration réelle par l'API ; preuve dans `docs/plans/current.md`

**Checkpoint PR 1**: CI verte sur `main`, gate exigé, image `sha-<commit>` publiée avec attestation

### Serveur — durcissement d'abord (L0.3)

> `deploy/server/bootstrap.sh` est versionné et revu dans la PR 2 ; il est appliqué au serveur avant cette revue, dans le cadre de l'accord « Modifier le VPS » donné par JP.

- [x] T044 [US1] Écrire la partie durcissement de `deploy/server/bootstrap.sh` (idempotent, shellcheck) : `/etc/ssh/sshd_config.d/10-fildeau.conf` (clé seulement, pas de root, `AllowUsers`, `MaxAuthTries 3`), ufw (refus entrant, SSH limité, 80 et 443), unattended-upgrades (sécurité Ubuntu et dépôt Docker, redémarrage à 04:30), journal persistant (revue D12, T10)
- [x] T045 [US1] Appliquer le durcissement sur le VPS en gardant une session ouverte ; preuves `sshd -T`, connexion par mot de passe refusée, `ufw status`, consignées sur la fiche « Exploitation » du Drive (pas dans Git), état résumé sans hôte ni IP dans `docs/plans/current.md`
- [x] T046 [US1] Écrire puis appliquer la partie installation de `deploy/server/bootstrap.sh` : Docker officiel avec `live-restore`, restic, utilisateur `deploy` (sans sudo), `/srv/fildeau` (0750, `config/` 0600), secrets générés sur place et jamais affichés, marqueur `PROTECTED_DATA`, Python ≥ 3.12 vérifié (revue F7, F8, T10)

### PR 2 — Tests de l'exploitation (L0.2, L0.4, L0.5, écrits d'abord) ⚠️

- [x] T047 [P] [US1] Test du contrat Compose : montages hôte (`/var/lib/postgresql`, `/data`, `/config`, fichiers), aucun volume Docker, seul `caddy` publie des ports, `FILDEAU_DATA_PROTECTED=1` fixé, application connectée avec `fildeau_app` (lacune 13, revue F2, T1) dans `tests/ops/test_compose_contract.py`
- [x] T048 [P] [US1] Tests de `fildeau deploy` et `rollback` avec `docker` simulé : ordre des étapes, codes 2 à 8, refus d'un volume Docker (lacune 8), répétition en échec sans arrêt du service, retour à la version précédente, premier déploiement laissé en maintenance (lacune 9), `state/current` écrit seulement en cas de succès (lacune 10), durées dans la ligne `RESULT` (revue D13, T16) dans `tests/ops/test_deploy.py`
- [x] T049 [P] [US1] Tests de `fildeau backup` et `restore-test` avec `docker` et `restic` simulés : M1 = M2 → instantané ; M1 ≠ M2 → reprise, 3 échecs → code 6 (lacune 11) ; dump en échec → aucun instantané ; sauvegarde « vérifiée » (revue F12) ; nettoyage limité à `restore-test/` ; rétention `forget` 7 quotidiennes, 4 hebdomadaires, 12 mensuelles avec `--prune` (FR-012) ; disque plein ou restic en échec → code 6, rien d'autre supprimé (cas limite de la spec) ; signal de surveillance envoyé seulement si une adresse est configurée, sans faire échouer la sauvegarde (FR-054) dans `tests/ops/test_backup.py`
- [x] T050 [P] [US1] Tests de `fildeau compose` (refus de `down -v`, `volume rm/prune`, `system prune --volumes`) et de `deploy-entry` (seulement `deploy sha256:<64 hexadécimaux>` et `rollback`, injection refusée, jeton lu sur l'entrée standard et jamais en argument ; lacune 12) dans `tests/ops/test_compose_guard.py` et `tests/ops/test_deploy_entry.py`

### PR 2 — Implémentation de l'exploitation

- [x] T051 [US1] Écrire `deploy/compose.yaml` (caddy, app, db ; montages hôte sous `/srv/fildeau/data/` ; image transmise par `fildeau` ; `FILDEAU_DATA_PROTECTED=1` ; script d'initialisation du rôle ; journalisation limitée) (revue F2, F11, T1, T8)
- [x] T052 [P] [US1] Écrire `deploy/Caddyfile` et `deploy/maintenance.html` : `{$FILDEAU_DOMAIN}`, e-mail ACME facultatif, environnement de test de Let's Encrypt activable, `handle_errors` 502/503/504 → page de maintenance (revue D2, D11, T9)
- [x] T053 [US1] Écrire `deploy/bin/fildeau.py` (installé comme `fildeau`) : `deploy`, `rollback`, `backup`, `restore-test`, `compose` ; verrou, marqueur, contrôle des volumes, répétition, sauvegarde M1/M2 vérifiée, empreintes, santé, `state/current` seul propriétaire du digest, rétention 7/4/12 et signal de surveillance facultatif (FR-012, FR-054), codes de sortie de contracts/ops.md (revue D1, D3, D4, F6, F12, F13, T2, T5, T14, T16)
- [x] T054 [US1] Écrire `deploy/bin/deploy_entry.py` (installé comme `deploy-entry`, appelé par `restrict,command=` ; revue F4, T14)
- [x] T055 [P] [US1] Écrire les timers `deploy/systemd/fildeau-backup.service`, `deploy/systemd/fildeau-backup.timer` (02:30) et `deploy/systemd/fildeau-restore-test.service`, `deploy/systemd/fildeau-restore-test.timer` (dimanche 03:30), sous l'utilisateur `deploy` ; le service de sauvegarde lance d'abord `purge_expired` (data-model.md « Tables techniques »)
- [x] T056 [US1] Écrire `.github/workflows/deploy.yml` : `workflow_dispatch` sur `main`, entrée `commit` facultative, environnement `dev-partage`, un déploiement à la fois, `CI Success` exigé, digest obtenu par `gh attestation verify`, SSH vers `deploy-entry`, jeton sur l'entrée standard, déploiement GitHub enregistré avec le digest (revue F3, F10, T6)
- [x] T057 [P] [US1] Réécrire `docs/operations/runbook.md` (déployer, retour arrière, sauvegarde et restauration automatiques et manuelles, créer un compte, copier le mot de passe restic, certificat ou sauvegarde en échec, ce qu'il ne faut jamais faire) (L0.6)
- [x] T058 [US1] Ouvrir la PR 2, revue GStack (`/gstack-review`), corriger, fusionner quand `CI Success` est vert ; lien et résultat dans `docs/plans/current.md`

### Mise en service (preuves de L0)

- [x] T059 [US1] Installer les fichiers d'exploitation sur le VPS depuis `main` ; créer l'environnement GitHub `dev-partage` (limité à `main`) et ses secrets : clé de déploiement générée pour cet usage (D-019), hôte, empreinte de clé du serveur ; poser la clé publique avec `restrict,command="/srv/fildeau/bin/deploy-entry"`
- [x] T060 [US1] Premier déploiement par le bouton : environnement de test de Let's Encrypt, puis production (repli ZeroSSL ou D-010 en cas de refus) ; preuves : page de connexion servie en HTTPS, `http://` redirigé vers `https://` (SC-010), ligne `RESULT deploy ok`, consignées dans `docs/plans/current.md`
- [x] T061 [US1] Exécuter `fildeau restore-test` (durée consignée, SC-006 : moins de 2 heures) et vérifier les deux timers ; preuve consignée dans `docs/plans/current.md` (CA-11, sauf copie externe D-009)
- [x] T062 [US1] Second déploiement (même version ou suivante) : sauvegarde vérifiée, répétition, empreintes identiques (CA-10), interruption du service mesurée (SC-012 : moins de 2 minutes) ; preuve consignée dans `docs/plans/current.md`
- [x] T063 [US1] Action humaine : JP crée le premier compte Direction avec `create_account` sur le serveur (mot de passe saisi par lui, jamais transmis ; procédure dans `docs/operations/runbook.md`)
- [x] T064 [US1] Action humaine : JP relit et valide la spec V1 (au moins la User Story 1 et les critères CA-10 à CA-12) ; l'agent reporte ensuite ce statut dans `specs/001-v1-intervention-complete/spec.md` et `docs/plans/current.md`, sans jamais le remplir à la place de JP (constitution I)

**Checkpoint L0**: page de connexion en HTTPS, CI verte et gate exigé, restauration testée, déploiement à empreintes identiques, runbook relu, spec V1 validée par JP

---

## Phase 4: User Story 2 - Saisir une demande et alimenter le répertoire (Priority: P2) — L1

**Goal**: le bureau saisit une demande avec le PDF du bon et alimente le répertoire (spec §US2).

**Independent Test**: saisir une demande téléphonique complète avec un immeuble et un occupant inconnus, puis une deuxième au même logement : le lieu est proposé ; consulter l'historique du logement (spec §US2). SC-001 (moins de 2 minutes) se mesure avec une personne du bureau : l'E2E vérifie seulement que tout se fait sur un seul écran (CA-1).

Détaillée le 12.12.2026 (T065). Deux tranches, une PR chacune, puis un seul déploiement. Choix proposés par l'agent et consignés : doublons (D-023), occupants (D-024), régie d'un nouvel immeuble (D-025), formats des pièces jointes (D-026), journal des coordonnées (D-027) ; HTMX 2 servi par django-htmx (research.md R4) ; routes précises dans `contracts/routes.md`. Les affectations (`Assignment`) restent en L2 : en L1, un technicien n'accède à aucune intervention ni pièce jointe, et la case « visible par le technicien » est enregistrée et modifiable, appliquée dès L2.

- [x] T065 [US2] Détailler les tâches de L1 au début de la livraison dans `specs/001-v1-intervention-complete/tasks.md` (tests d'abord : droits par objet, technicien exclu du répertoire (FR-005), doublons, pièces jointes servies après contrôle (D-020), indicateur urgent (D-021))

### Tranche L1.1 — Répertoire et saisie de la demande (PR 5) : tests écrits d'abord ⚠️

> Écrire ces tests d'abord et vérifier qu'ils ÉCHOUENT avant l'implémentation.

- [x] T066 [P] [US2] Tests de normalisation : noms (casse, accents, espaces, ponctuation), adresses (abréviations courantes « av. », « ch. », « rte », « bd », « pl. », « st » ; « 12 A » = « 12a »), étages (« 2e », « 2ème étage » = « 2 » ; « rez », « rdc », « rez-de-chaussée » = « rez ») (FR-023, D-023) dans `tests/directory/test_normalize.py`
- [x] T067 [P] [US2] Tests des modèles et des fiches du répertoire : quatre types de demandeur (FR-022) ; immeuble unique par adresse normalisée (deux orthographes → un immeuble, contrainte en base), lieu unique par immeuble, nature, étage et désignation normalisés, logement avec étage ou désignation, une seule occupation en cours par logement (contrainte en base), occupation réservée aux logements, sortie postérieure à l'entrée ; fiches : nouvel occupant (l'ancien garde ses dates, date d'entrée antérieure refusée), adresse corrigée vers une adresse déjà connue refusée, coordonnées d'une personne corrigées ou effacées sans toucher à ses liens, journal sans valeurs pour les coordonnées (FR-023, FR-053, US2-9, D-024, D-027) dans `tests/directory/test_models.py` et `tests/directory/test_views.py`
- [x] T068 [P] [US2] Tests de la numérotation : `AAAA-NNNN`, suite propre à chaque année, année du jour à Zurich et non en UTC, deux créations simultanées → deux numéros distincts (FR-021) dans `tests/interventions/test_numbering.py`
- [x] T069 [P] [US2] Tests de la création d'une demande : tout inconnu → demandeur, immeuble, logement et personne créés, intervention « À planifier » ; même adresse autrement orthographiée → immeuble repris ; demandeur repris (même type et même nom) ; destinataire de la facture = le demandeur par défaut, ou un autre ; partie commune à emplacement proposé ou libre ; contact « occupant » d'un logement sans occupant → occupation ouverte ; régie du nouvel immeuble ; champs obligatoires et messages en français ; entrées de journal (FR-021 à FR-024, US2-1 à US2-4, D-023 à D-025) dans `tests/interventions/test_create.py`
- [x] T070 [P] [US2] Tests de droits : chaque route de L1 refusée au technicien (403, répertoire et suggestions compris : FR-005), permise au Bureau et à la Direction ; numéro ou fiche inconnus → 404 ; inventaire des routes complété d'une valeur d'exemple par convertisseur (FR-004, CA-4, SC-004) dans `tests/interventions/test_rights.py` et `tests/test_access_inventory.py`
- [x] T071 [P] [US2] Tests des suggestions (fragments HTMX) : dès les premières lettres, sans tenir compte des accents ni de la casse, mots dans le désordre, 8 au plus ; logements de l'immeuble choisi ; occupant actuel proposé comme contact (US2-2) dans `tests/directory/test_suggestions.py`
- [x] T072 [P] [US2] Tests des listes et historiques : « Demandes » (pages de 50) avec badge « Urgent », urgentes d'abord puis les plus anciennes (FR-030, D-021, US2-8) ; historique d'un immeuble et d'un logement avec les interventions des anciens occupants, badge « Urgent » et ordre chronologique, la plus récente d'abord (FR-029, CA-9, US2-9) dans `tests/interventions/test_lists.py`
- [x] T073 [P] [US2] Tests de la modification d'une demande : référence du bon complétée plus tard (FR-025, B-78), journal par élément avec avant et après, modification simultanée refusée sans rien écraser (FR-047 pour cet écran) dans `tests/interventions/test_edit.py`
- [x] T074 [P] [US2] Étendre `tests/test_boundaries.py` : `apps.core` n'importe aucune app métier, `apps.accounts` ni `directory` ni `interventions`, `apps.directory` pas `interventions` (plan.md, Structure Decision)

### Tranche L1.1 — Implémentation

- [x] T075 [US2] Normalisation dans `apps/directory/normalize.py`, modèles du répertoire et leur migration selon data-model.md (Requester.kind, Requester.name, Requester.name_key, Requester.phone, Requester.email, Requester.address, Requester.notes, Building.street, Building.number, Building.postal_code, Building.city, Building.normalized_key, Building.managing_agency, Location.building, Location.kind, Location.floor, Location.designation, Location.floor_key, Location.designation_key, Person.name, Person.name_key, Person.phone, Person.email, Person.notes, Occupancy.location, Occupancy.person, Occupancy.start_date, Occupancy.end_date) dans `apps/directory/models.py`
- [x] T076 [US2] Modèles de l'intervention et du compteur annuel et leur migration selon data-model.md (Intervention.number, Intervention.requester, Intervention.location, Intervention.onsite_contact, Intervention.onsite_contact_role, Intervention.invoice_recipient, Intervention.work_order_ref, Intervention.description, Intervention.priority, Intervention.status, Intervention.created_by, Intervention.created_at, Intervention.updated_at, Intervention.version, InterventionCounter.year, InterventionCounter.last_number) dans `apps/interventions/models.py` ; droits par objet par `interventions_visible_to(user)` (Bureau et Direction : toutes ; terrain : aucune avant les affectations de L2) dans `apps/interventions/access.py`
- [x] T077 [US2] Services de création et de modification d'une demande (reprise ou création des éléments du répertoire selon D-023 à D-025, numéro, journal dans la même transaction, version) dans `apps/interventions/services.py`
- [x] T078 [US2] HTMX 2 servi localement par django-htmx (research.md R4 ; configuration sans `eval` ni style en ligne, CSP inchangée) ; suggestions et sélecteurs du répertoire dans `apps/directory/views_suggest.py` et `apps/directory/templates/directory/pickers/`
- [x] T079 [US2] Écrans « Nouvelle demande », « Demandes », fiche et modification d'une demande dans `apps/interventions/forms.py`, `apps/interventions/views.py`, `apps/interventions/urls.py` et `apps/interventions/templates/interventions/` ; navigation et accueil du bureau dans `apps/core/templates/base.html` et `apps/accounts/templates/accounts/home.html`
- [x] T080 [US2] Répertoire : recherche, fiches et corrections (demandeur, immeuble, lieu avec ses occupants successifs, personne avec effacement des coordonnées, nouvel occupant) dans `apps/directory/views.py` et `apps/directory/templates/directory/` ; historique des demandes d'un immeuble ou d'un lieu fourni par `apps/interventions/history.py`, enregistré au démarrage auprès de `apps/directory/history.py` (le répertoire n'importe jamais les demandes) (FR-023, FR-029, FR-053)
- [x] T081 [US2] Parcours E2E (bureau 1280×800 et téléphone 390×844) : demande complète avec immeuble et contact inconnus sur un seul écran (CA-1), seconde demande au même logement par les suggestions, historique du logement, badge « Urgent » ; contrôle automatique d'accessibilité des nouveaux écrans (research.md R11) dans `tests/e2e/test_requests.py`. Avec le parcours de l'agent dans un vrai navigateur en local et le premier usage réel par le client (T092), c'est la QA réelle des parcours touchés exigée par la constitution, `qa` GStack restant prévu en L3 et L6 (économie de crédits, choix de JP)
- [x] T082 [US2] Ouvrir la PR 5, revue GStack (`/gstack-review`), corriger, fusionner quand `CI Success` est vert ; résultat dans `docs/plans/current.md`

**Checkpoint L1.1**: le bureau saisit une demande et alimente le répertoire ; le technicien est refusé partout (tests négatifs) ; CI verte

### Tranche L1.2 — Pièces jointes et réglages (PR 6) : tests écrits d'abord ⚠️

- [x] T083 [P] [US2] Tests des pièces jointes : PDF et images JPEG, PNG ou WebP acceptés d'après leur contenu ; plus de 20 Mo, autre type ou extension trompeuse refusés avec un message clair (FR-026, CA-2, D-026) ; « visible par le technicien » décochée par défaut pour le bon, cochée sinon, modifiable et journalisée (D-020, US2-5) ; bon joint plus tard à la même intervention avec sa référence, sans doublon (FR-025, US2-7) ; retrait : fichier effacé du disque, ligne et journal conservés (FR-028) ; échec pendant l'enregistrement → aucun fichier laissé sur le disque (cas limite « téléversement interrompu ») dans `tests/interventions/test_attachments.py`
- [x] T084 [P] [US2] Tests du service des fichiers : servis seulement par la vue, après contrôle (Bureau et Direction ; technicien 403 ; pièce retirée ou inconnue 404 ; rien sous `/media/`), type vérifié, `nosniff`, `no-store`, nom de fichier assaini (FR-027, SC-004) dans `tests/interventions/test_attachment_access.py`
- [x] T085 [P] [US2] Tests des réglages : `/reglages/` réservé à la Direction (Bureau et technicien 403), nom et logo (image de 2 Mo au plus) affichés en tête des pages, modifications journalisées (FR-052) dans `tests/core/test_site_settings.py`
- [x] T086 [P] [US2] Étendre le harnais CA-10 aux modèles de L1 (répertoire, demandes, pièces jointes et fichiers fictifs) ; `LAST_DEPLOYED` reste l'état de L0 jusqu'au déploiement de L1 (FR-017, SC-005) dans `tests/test_data_intact.py`

### Tranche L1.2 — Implémentation

- [x] T087 [US2] Pièces jointes et leur migration selon data-model.md (Attachment.intervention, Attachment.file, Attachment.original_name, Attachment.content_type, Attachment.size, Attachment.sha256, Attachment.kind, Attachment.visible_to_field, Attachment.uploaded_by, Attachment.uploaded_at, Attachment.removed_at, Attachment.removed_by) : contrôle du contenu (PDF, images par Pillow) dans `apps/core/uploads.py`, ajout à la création et sur la fiche, service, visibilité et retrait dans `apps/interventions/views_attachments.py`
- [x] T088 [US2] Réglages selon data-model.md (SiteSettings.company_name, SiteSettings.logo) dans `apps/core/models.py`, écran `/reglages/` et logo dans `apps/core/views_settings.py`, nom et logo en tête par `apps/core/context_processors.py`
- [x] T089 [US2] E2E : bon PDF fictif joint à la création puis rendu visible, document retiré, fichier trop lourd ou d'un autre type refusé dans `tests/e2e/test_requests.py` ; réglages (nom et logo en tête, page de connexion neutre) dans le même fichier
- [x] T090 [US2] Ouvrir la PR 6, revue GStack (`/gstack-review`), corriger, fusionner quand `CI Success` est vert ; résultat dans `docs/plans/current.md`

### Mise en service de L1

- [x] T091 [US2] Déployer par le bouton (même image que la CI ; sauvegarde vérifiée et répétition de la migration par `fildeau`) ; vérifier `/healthz` (version) et que les nouveaux écrans répondent, sans lire de données ; passer `LAST_DEPLOYED` à l'état de L1 dans `tests/test_data_intact.py` ; preuves dans `docs/plans/current.md`
- [ ] T092 [US2] Action humaine : premier usage réel de L1, qui tient lieu d'essai. Rien n'est saisi sur le dev partagé avant T108, T109 et T111 (aucune donnée inventée : ce qui y est saisi y reste) ; ensuite, le client y saisit directement ses vraies demandes, dont une saisie téléphonique chronométrée (SC-001). Points à observer dans `docs/plans/current.md`. Pour essayer plus tôt : une instance locale jetable seulement (décision de JP transmise le 12.12.2026). Demande de JP le 12.12.2026 : l'application n'est donnée au client qu'avec le scénario de bout en bout, donc après L2 à L5 et la clôture L6 (`docs/plans/current.md`, « Objectif »)

**Checkpoint L1**: demande saisie avec pièces jointes et répertoire alimenté sur le dev partagé, déployée par le bouton après une sauvegarde vérifiée ; JP sait quoi essayer

---

## Phase 5: User Story 3 - Planifier les interventions (Priority: P3) — L2

**Goal**: rendez-vous, affectations, planning de la semaine, « À planifier », accueil avec résumé (spec §US3).

**Independent Test**: planifier une intervention avec deux intervenants et la retrouver dans le planning de la semaine des deux, et dans « Mon planning » de chacun ; elle quitte « À planifier » (spec §US3).

Détaillée le 12.12.2026 (T093). Une seule PR (une revue GStack), en petites tranches : tests d'abord, puis implémentation. Choix proposés par l'agent et consignés : vue de l'intervenant en lecture seule dès L2 (D-031), règles du rendez-vous (D-032), affectation retirée (D-033), résumé de l'accueil (D-034) ; routes précises dans `contracts/routes.md`. Migration seulement additive (FR-019). Les compteurs « À reprogrammer » et « À facturer » de l'accueil comptent les vrais statuts (zéro tant que L3 et L4 n'existent pas), sans lien ni écran factice.

- [x] T093 [US3] Détailler les tâches de L2 au début de la livraison dans `specs/001-v1-intervention-complete/tasks.md` (accès du technicien affecté aux pièces jointes visibles de ses interventions, FR-027, D-020 ; `/pieces-jointes/<id>/` passe alors à la politique `office_or_field`, contrôlée par objet)

### Tranche L2 — tests écrits d'abord ⚠️

> Écrire ces tests d'abord et vérifier qu'ils ÉCHOUENT avant l'implémentation.

- [x] T113 [P] [US3] Tests du modèle : affectation unique par intervention et intervenant (contrainte en base) ; rendez-vous : sans date ⇒ ni fin, ni créneau, ni heures ; avec date ⇒ fin ≥ début et créneau connu ; créneau « heure » ⇔ début < fin, autres créneaux sans heures ; « Planifiée » ⇒ date (contraintes en base) ; libellé lisible du rendez-vous (jour, période, créneau ou heures) (FR-031, D-032) dans `tests/interventions/test_planning_model.py`
- [x] T114 [P] [US3] Tests du service de planification : date, créneau et un ou deux intervenants ⇒ « Planifiée » (US3-1, US3-2, CA-3) ; planification partielle (date sans intervenant, intervenant sans date) ⇒ reste « À planifier » ; retirer la date ou tous les intervenants ⇒ « À planifier » ; déplacer le rendez-vous, retirer un intervenant (US3-7) ; journal dans la même transaction : ancien et nouveau rendez-vous, intervenant ajouté ou retiré, statut avant et après (FR-034) ; version augmentée et modification simultanée refusée sans rien écraser (FR-047) ; intervention hors « À planifier » ou « Planifiée » refusée (D-032) ; compte inactif ou qui n'intervient pas sur le terrain refusé comme nouvel intervenant ; deux enregistrements simultanés ⇒ affectations cohérentes (verrou de l'intervention) dans `tests/interventions/test_planning_service.py`
- [x] T115 [P] [US3] Tests des chevauchements (FR-033, US3-4) : heures qui se croisent, matin, après-midi, journée, rendez-vous sur plusieurs jours ; heures qui se touchent sans se croiser, autre intervenant, même intervention et interventions non planifiées ignorés ; avertissement après l'enregistrement, qui n'empêche jamais l'affectation dans `tests/interventions/test_overlaps.py`
- [x] T116 [P] [US3] Tests de la semaine et du fuseau : semaine du lundi au dimanche, « aujourd'hui » à Zurich et non en UTC (23 h 30 UTC un dimanche), paramètre `semaine` invalide ⇒ semaine courante, rendez-vous sur plusieurs jours affiché chaque jour de la semaine qu'il couvre (plan.md, vigilance « fuseau Europe/Zurich ») dans `tests/interventions/test_week.py`
- [x] T117 [P] [US3] Tests des écrans du bureau : « Planifier » depuis la fiche (formulaire, intervenants actifs qui interviennent sur le terrain, erreurs en français, conflit de version, avertissement de chevauchement après l'enregistrement) ; « À planifier » : toutes les interventions « À planifier », urgentes d'abord puis les plus anciennes, pages de 50, planification partielle affichée (US3-5, FR-030) ; planning de la semaine par intervenant : créneaux et heures, intervention à deux intervenants dans les deux lignes, semaines précédente et suivante, intervenant désactivé encore affecté (US3-1 à US3-3) ; accueil du bureau : résumé (à planifier, urgentes, aujourd'hui, à reprogrammer, à facturer) avant le planning de la semaine, « à reprogrammer » et « à facturer » sans lien (US3-6, D-034) dans `tests/interventions/test_planning_views.py`
- [x] T118 [P] [US3] Tests de droits (FR-004, FR-005, FR-027, CA-4, SC-004) : planning, « À planifier » et « Planifier » refusés au technicien (403) ; « Mon planning » et fiche de l'intervenant : seulement ses interventions planifiées (autre intervenant ou intervention non planifiée ⇒ 404 ; Bureau qui n'intervient pas sur le terrain ⇒ 403) ; aucun demandeur, destinataire ou référence de facture, référence du bon, prix, « Facturée », « Non facturable » ni « À facturer » dans ses pages (« Facturée » et « Non facturable » montrées « Terminée », D-018, D-031) ; pièces jointes : seulement visibles et non retirées, de ses interventions (bon masqué, pièce retirée ou autre intervention ⇒ 404) ; intervenant retiré ⇒ plus d'accès à la requête suivante (cas limite de la spec) ; inventaire des routes complété (`office_or_field`) dans `tests/interventions/test_rights.py`, `tests/interventions/test_attachment_access.py`, `tests/interventions/test_field_views.py` et `tests/test_access_inventory.py`
- [x] T119 [P] [US3] Étendre le harnais CA-10 aux modèles de L2 (rendez-vous et affectations fictifs) ; `LAST_DEPLOYED` reste l'état en service (L1) jusqu'au déploiement de L2 (FR-017, SC-005) dans `tests/test_data_intact.py`

### Tranche L2 — implémentation

- [x] T094 [US3] Affectations et rendez-vous selon data-model.md (Assignment.intervention, Assignment.worker, Assignment.assigned_by, Assignment.assigned_at, Intervention.appointment_start_date, Intervention.appointment_end_date, Intervention.appointment_slot, Intervention.start_time, Intervention.end_time) dans `apps/interventions/models.py`, et leur migration `0003`, seulement additive : champs facultatifs, créneau vide par défaut en base (`db_default`), contraintes vérifiées par les données existantes (« À planifier » sans rendez-vous)
- [x] T120 [US3] Règles du planning dans `apps/interventions/planning.py` (semaine, créneaux en intervalles, chevauchements, compteurs de l'accueil) et service `plan_intervention` dans `apps/interventions/services.py` (transitions « À planifier » ⇄ « Planifiée », journal, version, verrou de l'intervention) (FR-031, FR-033, FR-034, FR-041, D-032 à D-034)
- [x] T121 [US3] Droits par objet : `interventions_visible_to` (terrain : ses interventions planifiées, D-031) et `interventions_assigned_to` dans `apps/interventions/access.py` ; politique `office_or_field` (Bureau, Direction ou intervenant) dans `apps/core/policies.py` et `apps/accounts/models.py` ; `/pieces-jointes/<id>/` à l'intervenant affecté, pièce visible et non retirée (FR-027, D-020) dans `apps/interventions/views_attachments.py`
- [x] T122 [US3] Écrans du bureau : « Planifier » (fiche de la demande), « À planifier », planning de la semaine, accueil avec résumé et planning ; la vue d'accueil passe dans `interventions` (frontière `accounts` ← `interventions` respectée) dans `apps/interventions/forms_planning.py`, `apps/interventions/views_planning.py`, `apps/interventions/urls_planning.py`, `apps/interventions/templates/interventions/planning/`, `config/urls.py`, `apps/core/templates/base.html` et `apps/core/static/core/site.css` (FR-032, US3-1 à US3-7)
- [x] T123 [US3] Écrans de l'intervenant, en lecture seule (D-031) : « Mon planning » (accueil et `/mes-interventions/`, semaine par semaine) et fiche `/mes-interventions/<numéro>/` (rendez-vous, adresse, lieu, contact, description, collègues affectés, pièces visibles) dans `apps/interventions/views_field.py`, `apps/interventions/urls_field.py` et `apps/interventions/templates/interventions/field/` (US3-3, FR-034)
- [x] T124 [US3] Second technicien fictif dans `seed_demo` pour l'E2E à deux intervenants (refusé en environnement protégé, comme le reste de la commande) dans `apps/accounts/management/commands/seed_demo.py` et `tests/core/test_guards.py`
- [x] T125 [US3] Parcours E2E (bureau 1280×800 et téléphone 390×844) : planifier une demande sur deux techniciens (aujourd'hui, matin) ; elle quitte « À planifier », apparaît dans le planning de la semaine sur les deux lignes et dans « Mon planning » de chacun ; deuxième rendez-vous qui chevauche ⇒ avertissement, affectation gardée ; déplacement et retrait d'un technicien à jour chez lui ; accueil avec résumé ; pièce masquée absente de la fiche du technicien ; contrôle d'accessibilité axe sur chaque nouvel écran dans `tests/e2e/test_planning.py`. Avec le parcours de l'agent dans un vrai navigateur en local, c'est la QA réelle des parcours touchés (constitution) ; `qa` GStack au jalon L3
- [x] T126 [US3] Documentation : `contracts/routes.md` (routes de L2), `data-model.md` (rendez-vous, affectation retirée), `docs/project/decisions.md` (D-031 à D-034), `docs/security/controls.md` (SEC-04) ; ouvrir la PR, une seule revue GStack (`/gstack-review`) dans un contexte indépendant, corriger chaque point critique avec un test, fusionner quand `CI Success` est vert ; résultat dans `docs/plans/current.md`

### Mise en service de L2

- [x] T127 [US3] Déployer par le bouton (même image que la CI ; sauvegarde vérifiée et répétition de la migration par `fildeau`) ; vérifier `RESULT deploy ok`, `/healthz` (nouvelle version) et que les nouveaux écrans renvoient vers la connexion, sans lire de données ; passer `LAST_DEPLOYED` à l'état de L2 dans `tests/test_data_intact.py` ; preuves dans `docs/plans/current.md`

**Checkpoint L2**: le bureau planifie une demande sur un ou deux intervenants et la retrouve dans le planning ; chaque intervenant voit ses interventions planifiées, et seulement elles (tests négatifs) ; déployée par le bouton après une sauvegarde vérifiée

---

## Phase 6: User Story 4 - Le technicien traite l'intervention sur son téléphone (Priority: P4) — L3

**Goal**: vues du technicien, heures, matériel, photos, compte rendu, transitions (spec §US4).

**Independent Test**: un technicien saisit heures, matériel, une photo et un compte rendu puis termine en moins de 3 minutes (SC-002) ; tests négatifs CA-4.

Détaillée le 12.12.2026 (T095). Une seule PR (une revue GStack), en petites tranches : tests d'abord, puis implémentation. Choix proposés par l'agent et consignés (D-035 à D-043) : écrans et actions du terrain (D-035), heures (D-036), matériel et suggestions (D-037), photos (D-038), compte rendu commun (D-039), réseau faible et renvois (D-040), écran d'accueil du téléphone (D-041), mesure des 2 s sur 4G (D-042), planifier une intervention « En cours » (D-043) ; routes dans `contracts/routes.md`. Les actions arrivent sur les adresses de L2 (`/mes-interventions/<numéro>/`, D-031). Migration seulement additive (FR-019). Toute nouvelle route est `field` : un test impose que `office_or_field` ne serve qu'à ouvrir une pièce jointe.

- [x] T095 [US4] Détailler les tâches de L3 au début de la livraison dans `specs/001-v1-intervention-complete/tasks.md` (QA GStack au jalon ; tests négatifs FR-005 ; écrans en moins de 2 s sur 4G, SC-008 ; ajout à l'écran d'accueil, FR-050)

### Tranche L3 — tests écrits d'abord ⚠️

> Écrire ces tests d'abord et vérifier qu'ils ÉCHOUENT avant l'implémentation.

- [x] T128 [P] [US4] Tests du modèle : heures avec début et fin (fin après le début) ou durée (plus de 0, 24 h au plus), jamais les deux ; retrait complet (date et auteur) ; matériel : quantité plus grande que 0, unité et libellé non vides ; « À poursuivre » ⇒ motif connu, « Autre » ⇒ texte ; jeton d'envoi unique (contraintes en base ; data-model.md, D-036, D-037, D-040) dans `tests/interventions/test_fieldwork_model.py`
- [x] T129 [P] [US4] Tests du service du terrain : « Démarrer » ⇒ « En cours » au premier démarrage, heure gardée, journal, version (US4-3) ; heures : jour entre la création et aujourd'hui (Zurich), début et fin ou durée, pour soi et pour un collègue affecté qui intervient encore, jamais pour un autre ; chevauchement refusé pour un même intervenant le même jour, toutes interventions confondues, sans nommer l'autre intervention ; 24 h au plus par jour ; première saisie ⇒ « En cours » ; « Terminer » reprend l'heure du démarrage puis l'efface ; auteur de chaque saisie gardé (US4-4, US4-5, FR-037) ; matériel journalisé, aucun prix (US4-6) ; compte rendu commun journalisé avant et après, avec l'auteur et l'heure ; modification simultanée ⇒ conflit, rien d'écrasé (US4-8, D-039) ; « Terminée » et « À poursuivre » (motif obligatoire, « Autre » ⇒ texte ; démarrages effacés ; ensuite plus aucune saisie, FR-039, FR-041) ; retraits : ses photos, son matériel, les heures qu'il a saisies ou qui le concernent, avant la fin seulement ; jeton d'envoi : un formulaire renvoyé n'enregistre rien deux fois (D-040) ; deux saisies simultanées qui se chevauchent ⇒ une seule acceptée ; « Terminée » pendant la saisie d'un collègue ⇒ saisie refusée (verrou de l'intervention) dans `tests/interventions/test_fieldwork_service.py`
- [x] T130 [P] [US4] Tests des photos (CA-2, D-026, D-038) : JPEG, PNG et WebP acceptés, réduits à 2048 px au plus et enregistrés en JPEG sans métadonnées (ni position GPS), orientation appliquée, transparence sur fond blanc ; HEIC refusé avec un message qui dit quoi faire ; plus de 20 Mo, autre type ou image abîmée refusés ; 10 au plus par envoi ; un échec n'enregistre rien et n'efface que les fichiers de cet envoi (aucun fichier partiel, US4-11) dans `tests/interventions/test_photos.py` et `tests/core/test_uploads.py`
- [x] T131 [P] [US4] Tests des écrans de l'intervenant : « Aujourd'hui », « À venir » et « Pas encore terminées » (jour de Zurich, US4-1, FR-035) ; semaine par semaine ; fiche : itinéraire (Plans sur iPhone et iPad, Google Maps ailleurs ; Google Maps partout depuis D-480, 22.12.2026), appel du contact, heures par jour avec leur auteur, matériel, photos, compte rendu, motif (US4-2, FR-036) ; actions seulement quand la fiche est modifiable ; formulaires en français, erreurs, saisie gardée ; réponses aux requêtes HTMX (redirection par en-tête, D-040) ; page de fin avec ses avertissements ; nombre de requêtes borné par écran (SC-008) ; manifeste et icônes (FR-050, D-041) dans `tests/interventions/test_field_screens.py`
- [x] T132 [P] [US4] Tests de droits (CA-4, FR-004, FR-005, FR-027, SC-004) : chaque route du terrain, en lecture et en écriture, répond 404 pour une intervention d'un autre ou non planifiée, et 403 pour un compte du bureau qui n'intervient pas ; pages du bureau, répertoire et suggestions du bureau refusés au technicien (403) ; aucun demandeur, prix, référence de facture ni statut de facturation dans les pages du terrain ; après « Terminée » ou « À poursuivre », toute saisie refusée sans rien changer ; retrait des photos, du matériel ou des heures d'un autre refusé (404) ; intervenant retiré ⇒ plus d'accès à l'action suivante, sans erreur technique ; suggestions de matériel sans libellé propre à une autre intervention (D-037) ; inventaire des routes : `office_or_field` toujours réservé à l'ouverture d'une pièce jointe dans `tests/interventions/test_field_rights.py` et `tests/test_access_inventory.py`
- [x] T133 [P] [US4] Tests du bureau : fiche de la demande avec les heures, le matériel, le compte rendu, le motif « À poursuivre » et les photos du terrain ; accueil : « À reprogrammer » et « À facturer » comptent les vraies interventions, toujours sans lien avant L4 (D-034) ; planifier une intervention « En cours » : jours et intervenants modifiables, une date et au moins un intervenant gardés, elle reste « En cours » (D-043) ; les heures saisies restent après un changement de rendez-vous ou le retrait d'un intervenant, et celles d'un compte désactivé restent à son nom (cas limites de la spec) dans `tests/interventions/test_office_fieldwork.py` et `tests/interventions/test_planning_service.py`
- [x] T134 [P] [US4] Étendre le harnais CA-10 aux modèles de L3 (heures, matériel, compte rendu, motif, démarrage, jeton d'envoi, photo fictifs) ; `LAST_DEPLOYED` reste l'état en service (L2) jusqu'au déploiement de L3 (FR-017, SC-005) dans `tests/test_data_intact.py`

### Tranche L3 — implémentation

- [x] T096 [US4] Heures, matériel, compte rendu et motif selon data-model.md (TimeEntry.intervention, TimeEntry.worker, TimeEntry.day, TimeEntry.start_time, TimeEntry.end_time, TimeEntry.duration_minutes, TimeEntry.entered_by, TimeEntry.created_at, TimeEntry.removed_at, TimeEntry.removed_by, MaterialLine.intervention, MaterialLine.quantity, MaterialLine.unit, MaterialLine.label, MaterialLine.added_by, MaterialLine.created_at, MaterialLine.removed_at, MaterialLine.removed_by, Intervention.report, Intervention.report_updated_at, Intervention.report_updated_by, Intervention.continue_reason_kind, Intervention.continue_reason, Assignment.started_at, FieldSubmission.token, FieldSubmission.intervention, FieldSubmission.actor, FieldSubmission.created_at) dans `apps/interventions/models.py`, et leur migration `0004`, seulement additive : champs facultatifs ou avec `db_default`, contraintes vérifiées par les données existantes (aucune intervention « À poursuivre » avant L3)
- [x] T135 [US4] Service du terrain dans `apps/interventions/fieldwork.py` (intervention verrouillée, affectée et « Planifiée » ou « En cours » ; transitions, journal, version ; intervenants verrouillés pour les heures ; jeton d'envoi) ; photos réduites dans `apps/interventions/photos.py` ; HEIC reconnu et refusé avec un message dans `apps/core/uploads.py` ; `plan_intervention` accepte « En cours » dans `apps/interventions/services.py` (FR-037 à FR-039, FR-041, D-035 à D-040, D-043)
- [x] T136 [US4] Écrans de l'intervenant : « Mon planning » (« Aujourd'hui », « À venir », « Pas encore terminées ») sur l'accueil et `/mes-interventions/`, semaine sur `/mes-interventions/semaine/`, fiche avec ses actions, pages « Heures », « Matériel », « Photos », « Compte rendu » et « Fin de l'intervention » dans `apps/interventions/views_field.py`, `apps/interventions/forms_field.py`, `apps/interventions/urls_field.py`, `apps/interventions/templates/interventions/field/` ; envois par HTMX avec message en cas d'échec (`apps/core/static/core/field.js`, `config/settings.py` : `HtmxMiddleware`) et styles dans `apps/core/static/core/site.css` (US4-1 à US4-11, FR-040, FR-051)
- [x] T137 [US4] Bureau : fiche de la demande avec les saisies du terrain (heures, matériel, compte rendu, motif, auteur des photos) et « Planifier » une intervention « En cours » dans `apps/interventions/views.py`, `apps/interventions/views_planning.py` et `apps/interventions/templates/interventions/detail.html`
- [x] T138 [US4] Ajout à l'écran d'accueil du téléphone (FR-050, D-041) : manifeste, icônes et balises dans `apps/core/static/core/` et `apps/core/templates/base.html`
- [x] T139 [US4] Parcours E2E (téléphone 390×844 et bureau 1280×800) : le bureau planifie deux demandes pour aujourd'hui ; au téléphone, le technicien les retrouve dans « Aujourd'hui », démarre, termine ses heures, ajoute du matériel (suggestion), une photo et le compte rendu, puis « Terminée » ; la seconde passe « À poursuivre » avec un motif ; ensuite plus aucune action ; le bureau voit les heures, le matériel, la photo, le compte rendu, le motif et les compteurs de l'accueil ; réseau coupé pendant un envoi ⇒ message clair, saisie gardée, rien d'enregistré ; réponse perdue puis renvoi ⇒ rien en double (US4-11, D-040) ; « 4G lente » simulée ⇒ chaque écran du terrain en moins de 2 s (SC-008, D-042) ; manifeste lisible ; contrôle d'accessibilité axe sur chaque nouvel écran dans `tests/e2e/test_field.py`
- [x] T140 [US4] Documentation : `contracts/routes.md` (routes de L3), `data-model.md` (heures, matériel, compte rendu, jeton d'envoi), Assumptions de la spec, `docs/project/decisions.md` (D-035 à D-043), `docs/security/controls.md` (SEC-04, SEC-11) ; ouvrir la PR, une seule revue GStack (`/gstack-review`) dans un contexte indépendant, corriger chaque point critique avec un test, fusionner quand `CI Success` est vert ; résultat dans `docs/plans/current.md`
- [x] T141 [US4] QA GStack du jalon L3 (`/gstack-qa`, une passe) sur une instance locale jetable avec les données fictives de `seed_demo`, jamais sur le dev partagé : le technicien au téléphone, de « Aujourd'hui » à « Terminée » et à « À poursuivre », puis le bureau qui voit le résultat ; critique et haut corrigés avec un test, le reste consigné ; rapport dans `.local/qa/` (hors Git)

### Mise en service de L3

- [x] T142 [US4] Déployer par le bouton (même image que la CI ; sauvegarde vérifiée et répétition de la migration par `fildeau`) ; vérifier `RESULT deploy ok`, `/healthz` (nouvelle version) et que les nouvelles adresses renvoient vers la connexion, sans lire de données ; passer `LAST_DEPLOYED` à l'état de L3 dans `tests/test_data_intact.py` ; preuves dans `docs/plans/current.md`

**Checkpoint L3**: au téléphone, un intervenant traite son intervention de « Aujourd'hui » à « Terminée » ou « À poursuivre » (heures, matériel, photos, compte rendu), ne voit et ne modifie que ses interventions ouvertes (tests négatifs), et le bureau voit le résultat ; déployée par le bouton après une sauvegarde vérifiée

---

## Phase 7: User Story 5 - Contrôler et suivre la facturation (Priority: P5) — L4

**Goal**: corrections journalisées, « À facturer », « À reprogrammer », suivi, verrou optimiste (spec §US5).

**Independent Test**: terminer une intervention sur le téléphone, la retrouver dans « À facturer », corriger une heure, saisir la référence de la facture bexio, vérifier le journal et la vue de suivi (spec §US5) ; 100 % des interventions terminées et non facturées figurent dans « À facturer », et aucune autre (SC-003).

Détaillée le 12.12.2026 (T097). Une seule PR (une revue GStack), en petites tranches : tests d'abord, puis implémentation. Choix proposés par l'agent et consignés (D-044 à D-051) : statuts et transitions du bureau (D-044), référence de la facture bexio (D-045), annulation et réactivation (D-046), corrections du bureau (D-047), modifications simultanées au bureau (D-048), « À facturer », « À reprogrammer » et accueil (D-049), vue de suivi (D-050), journal d'une intervention (D-051) ; routes dans `contracts/routes.md`. Migration seulement additive (FR-019). Toutes les nouvelles routes sont `office` : aucune nouvelle route mixte, donc le test qui réserve `office_or_field` à l'ouverture d'une pièce jointe reste tel quel. Pas de `qa` GStack à ce jalon (prévue en L3 et L6) : les E2E et le parcours de l'agent dans un vrai navigateur, en local, en tiennent lieu.

- [x] T097 [US5] Détailler les tâches de L4 au début de la livraison dans `specs/001-v1-intervention-complete/tasks.md` (tests négatifs FR-005 : aucun prix ni donnée de facturation pour un technicien)

### Tranche L4 — tests écrits d'abord ⚠️

> Écrire ces tests d'abord et vérifier qu'ils ÉCHOUENT avant l'implémentation.

- [x] T143 [P] [US5] Tests du modèle : référence de facture non vide ⇔ « Facturée » ; motif de clôture non vide ⇔ « Non facturable » ou « Annulée » (contraintes en base) ; valeurs vides par défaut en base (`db_default`), pour que la version précédente puisse encore écrire (data-model.md, D-044, D-045) dans `tests/interventions/test_billing_model.py`
- [x] T144 [P] [US5] Tests du service de contrôle : chaque transition du bureau permise depuis ses seuls statuts, refusée ailleurs avec un message (D-044) : « Facturée » avec une référence (format, espaces retirés, doublon signalé sans blocage, D-045), « Non facturable » et « Annulée » avec un motif obligatoire (US5-3, US5-6, FR-043), « Terminée » décidée par le bureau, « Rouvrir », retour à « Terminée », « Réactiver » ; référence corrigée, ou effacée avec retour à « Terminée » (FR-041) ; journal dans la même transaction : statut, référence et motif avant et après, auteur (CA-6) ; version augmentée ; version périmée ⇒ rien de modifié (US5-9, FR-047) ; démarrages effacés à l'annulation et à la fin ; rien n'est jamais supprimé : heures, matériel, photos et pièces gardés (B-77, FR-045) ; compte qui n'est pas du bureau refusé par le service même dans `tests/interventions/test_billing_service.py`
- [x] T145 [P] [US5] Tests des corrections du bureau (US5-4, FR-044, D-047) : heures ajoutées, corrigées ou retirées pour un intervenant affecté ou qui a déjà des heures sur l'intervention, compte désactivé compris ; mêmes règles qu'au terrain (jour, chevauchement sans compter la ligne corrigée, 24 h par jour, D-036) ; corriger = ancienne ligne marquée retirée et nouvelle ligne, en une entrée de journal avec l'ancienne et la nouvelle valeur ; matériel ajouté, corrigé ou retiré ; compte rendu corrigé ; chaque correction journalisée (qui, quand, élément, avant, après) et version augmentée ; modification simultanée refusée sans rien écraser ; intervention « Facturée » : correction faite, avec un rappel de corriger aussi la facture dans bexio dans `tests/interventions/test_office_corrections.py`
- [x] T146 [P] [US5] Tests de « Reprogrammer » : une intervention « À poursuivre » planifiée avec un jour et au moins un intervenant repasse « Planifiée » et quitte « À reprogrammer » (US5-5) ; sans jour ou sans intervenant, refusé, elle reste « À poursuivre » ; le motif reste (D-035), les heures aussi ; le terrain peut de nouveau saisir dans `tests/interventions/test_planning_service.py`
- [x] T147 [P] [US5] Tests des listes et de l'accueil : « À facturer » contient exactement les interventions « Terminée », ni facturées ni non facturables, quel que soit le statut des autres (CA-7, SC-003, FR-042), urgentes d'abord puis les plus anciennes, avec le destinataire de la facture et le total des heures ; « À reprogrammer » contient exactement les « À poursuivre », avec le motif et le dernier rendez-vous ; les compteurs « À reprogrammer » et « À facturer » de l'accueil deviennent des liens (D-034, D-049) ; liens de navigation du bureau dans `tests/interventions/test_billing_lists.py`
- [x] T148 [P] [US5] Tests de la vue de suivi (US5-7, FR-045, FR-046, D-050) : filtres état (« À traiter » par défaut, « Toutes », chaque statut), demandeur, période (date de l'intervention, à Zurich), priorité et adresse ; recherche par numéro, adresse, demandeur, occupant, référence du bon et référence de facture ; colonnes numéro, date, demandeur, adresse, état et référence de facture ; filtres invalides expliqués, aucune liste trompeuse ; pages de 50 ; nombre de requêtes borné ; une seule fonction de filtre, réutilisable par l'export de L5 dans `tests/interventions/test_tracking.py`
- [x] T149 [P] [US5] Tests des écrans du bureau : fiche avec statut, référence ou motif, et actions selon le statut ; « Statut et facturation » (formulaires selon le statut, erreurs en français ; conflit de version montré avec l'état actuel, saisie gardée, nouvel envoi accepté après lecture, US5-9, D-048) ; pages « Heures », « Matériel » et « Compte rendu » du bureau ; journal de l'intervention : qui, quand, action, élément, avant et après, le plus récent d'abord, libellés en français (US5-4, CA-6, D-051) dans `tests/interventions/test_billing_views.py`
- [x] T150 [P] [US5] Tests de droits (FR-004, FR-005, US5-8, CA-4, SC-004) : chaque nouvelle route refusée au technicien (403), en lecture et en écriture, sans rien changer ; pages du terrain d'une intervention « Facturée » ou « Non facturable » : « Terminée » seulement, ni référence de facture, ni motif, ni « Facturée », « Non facturable » ou « À facturer » ; intervention annulée : 404 pour l'intervenant (D-046) ; inventaire des routes : `office_or_field` toujours réservé à l'ouverture d'une pièce jointe dans `tests/interventions/test_billing_rights.py` et `tests/test_access_inventory.py`
- [x] T151 [P] [US5] Étendre le harnais CA-10 aux champs de L4 (intervention facturée avec sa référence, annulée avec son motif) ; `LAST_DEPLOYED` reste l'état en service (L3) jusqu'au déploiement de L4 (FR-017, SC-005) dans `tests/test_data_intact.py` ; `force_status` pose la référence ou le motif que la nouvelle contrainte exige, et les tests qui posaient ces statuts en base l'utilisent, dans `tests/factories.py`

### Tranche L4 — implémentation

- [x] T098 [US5] Facturation et clôture selon data-model.md (Intervention.invoice_ref, Intervention.closing_reason, Intervention.status, Intervention.version) dans `apps/interventions/models.py`, et leur migration `0005`, seulement additive : champs vides par défaut en base (`db_default`), contraintes vérifiées par les données existantes (aucune intervention facturée, non facturable ou annulée avant L4) ; service de contrôle dans `apps/interventions/billing.py` (transitions, référence, motif, journal, version, verrou de l'intervention) (FR-041, FR-043, FR-045, FR-047, D-044 à D-046, D-048)
- [x] T152 [US5] Corrections du bureau dans `apps/interventions/corrections.py` (heures, matériel et compte rendu ; contrôles partagés avec `apps/interventions/fieldwork.py`) et reprogrammation d'une « À poursuivre » dans `apps/interventions/services.py` (`plan_intervention`) (FR-044, US5-5, D-044, D-047)
- [x] T153 [US5] Vue de suivi : filtre et colonnes réutilisables dans `apps/interventions/tracking.py` (FR-046, D-050) ; listes « À facturer » et « À reprogrammer », « Statut et facturation », corrections et journal dans `apps/interventions/views_billing.py`, `apps/interventions/forms_billing.py`, `apps/interventions/urls.py`, `apps/interventions/urls_billing.py` (espace `billing`, inclus dans `config/urls.py`) et `apps/interventions/templates/interventions/billing/` ; formulaires d'heures et de matériel partagés avec le terrain (`HoursForm`, `MaterialFields` dans `apps/interventions/forms_field.py`) (US5-1 à US5-9, D-049, D-051)
- [x] T154 [US5] Fiche de la demande (statut, référence ou motif, actions du bureau, « Reprogrammer », « Journal »), accueil (compteurs en liens) et navigation du bureau dans `apps/interventions/templates/interventions/detail.html`, `apps/interventions/templates/interventions/planning/plan.html` (titre « Reprogrammer »), `apps/interventions/templates/interventions/home.html`, `apps/core/templates/base.html` et `apps/core/static/core/site.css`
- [x] T155 [US5] Parcours E2E (téléphone 390×844 et bureau 1280×800) : le bureau saisit et planifie une demande ; le technicien la termine au téléphone ; le bureau la trouve dans « À facturer » depuis l'accueil, corrige une heure, saisit la référence bexio ⇒ « Facturée » ; elle quitte « À facturer », figure dans la vue de suivi avec sa référence et au journal (avant et après) ; le technicien voit « Terminée », sans référence ; une seconde demande « À poursuivre » ⇒ « À reprogrammer » ⇒ nouveau rendez-vous ⇒ « Planifiée », de nouveau chez le technicien ; contrôle d'accessibilité axe sur chaque nouvel écran dans `tests/e2e/test_billing.py`. Avec le parcours de l'agent dans un vrai navigateur, en local, c'est la QA réelle des parcours touchés (constitution) ; `qa` GStack au jalon L6
- [x] T156 [US5] Documentation : `contracts/routes.md` (routes de L4), `data-model.md` (référence, motif, transitions du bureau), Assumptions de la spec, `docs/project/decisions.md` (D-044 à D-051), `docs/security/controls.md` (SEC-04) ; ouvrir la PR, une seule revue GStack (`/gstack-review`) dans un contexte indépendant, corriger chaque point critique avec un test, fusionner quand `CI Success` est vert ; résultat dans `docs/plans/current.md`

### Mise en service de L4

- [x] T157 [US5] Déployer par le bouton (même image que la CI ; sauvegarde vérifiée et répétition de la migration par `fildeau`) ; vérifier `RESULT deploy ok`, `/healthz` (nouvelle version) et que les nouvelles adresses renvoient vers la connexion, sans lire de données ; passer `LAST_DEPLOYED` à l'état de L4 dans `tests/test_data_intact.py` ; preuves dans `docs/plans/current.md`

**Checkpoint L4**: le bureau contrôle et corrige le dossier (journal avant et après), facture avec la référence bexio ou marque « Non facturable », reprogramme les « À poursuivre » et suit tout dans une vue filtrable ; « À facturer » est exacte (tests sur chaque statut) ; le technicien ne voit jamais de facturation (tests négatifs) ; déployée par le bouton après une sauvegarde vérifiée

---

## Phase 8: User Story 6 - Exporter la liste et le rapport d'intervention (Priority: P6) — L5

**Goal**: exports tableur et CSV de la liste filtrée, rapport PDF (spec §US6).

**Independent Test**: filtrer la vue de suivi sur « Terminée » et un mois, exporter en tableur et en CSV, comparer avec la liste affichée ; produire le PDF d'une intervention avec photos (spec §US6) ; les exports contiennent exactement la liste filtrée et le PDF tous les éléments prévus (SC-009).

Détaillée le 12.12.2026 (T099). Une seule PR (une revue GStack), en petites tranches : tests d'abord, puis implémentation. Choix proposés par l'agent et consignés (D-052 à D-056) : bibliothèque du rapport PDF (D-052, ADR-0003 : ReportLab, en pur Python, à la place de WeasyPrint et de ses bibliothèques système, pour garder l'image minimale sans faille élevée ni critique), export de la liste filtrée (D-053), CSV pour Excel en français et cellules neutralisées (D-054), contenu du rapport (D-055), exports journalisés (D-056) ; routes dans `contracts/routes.md`. Nouvelle app `apps/exports`, qui dépend de `interventions` et jamais l'inverse (`tests/test_boundaries.py`). Aucune migration : `LAST_DEPLOYED` reste l'état en service (L4, `interventions` `0005_billing`), vérifié au début de la livraison. Toutes les nouvelles routes sont `office` : aucune nouvelle route mixte, donc le test qui réserve `office_or_field` à l'ouverture d'une pièce jointe reste tel quel. Pas de `qa` GStack à ce jalon (prévue en L3 et L6) : les E2E et le parcours de l'agent dans un vrai navigateur, en local, en tiennent lieu.

- [x] T099 [US6] Détailler les tâches de L5 au début de la livraison dans `specs/001-v1-intervention-complete/tasks.md` (bibliothèque du PDF et image : D-052, ADR-0003)

### Tranche L5 — tests écrits d'abord ⚠️

> Écrire ces tests d'abord et vérifier qu'ils ÉCHOUENT avant l'implémentation.

- [x] T158 [P] [US6] Tests des fichiers de la liste (D-053, D-054) : cellules qui commencent par `=`, `+`, `-`, `@`, une tabulation ou un retour chariot neutralisées par une apostrophe, les autres inchangées ; CSV en UTF-8 avec BOM, point-virgule, fins de ligne CRLF, champs avec `;`, `"` ou saut de ligne entre guillemets, accents intacts ; tableur : une ligne d'en-têtes (`tracking.COLUMNS`), dates réelles affichées JJ.MM.AAAA, retour à la ligne de « Adresse et lieu », aucune formule, propriétés du document sans nom de personne ; noms des fichiers sans donnée personnelle dans `tests/exports/test_spreadsheet.py`
- [x] T159 [P] [US6] Tests de l'export de la liste (US6-1, US6-4, FR-048, CA-8, SC-009, D-053) : mêmes filtres que `/suivi/` (« À traiter » par défaut, « Toutes », un statut, demandeur, période, priorité, adresse, recherche), toutes les pages (plus de 50 interventions), même ordre, mêmes colonnes et mêmes valeurs que l'écran (`tracking.tracked`, `tracking.COLUMNS`, `tracking.row`), cellules neutralisées ; filtre invalide ⇒ retour au suivi avec le message, aucun fichier ; liste vide ⇒ en-têtes seuls ; `Cache-Control: no-store`, `Content-Disposition` avec `suivi-AAAA-MM-JJ` ; nombre de requêtes borné ; boutons de la vue de suivi seulement quand la liste est valide et non vide, avec les filtres affichés ; journal (D-056) dans `tests/exports/test_list_export.py`
- [x] T160 [P] [US6] Tests du rapport PDF (US6-2, FR-049, B-36, SC-009, D-055), texte et images relus avec pypdf : nom et logo de l'entreprise, numéro, état vu du terrain, demandeur, lieu, référence du bon, rendez-vous, intervenants, description, heures par intervenant et par jour (lignes retirées exclues, totaux par intervenant et total), matériel actif, compte rendu, photos visibles seulement (une photo masquée ou retirée n'y est jamais ; nombre d'images) ; jamais de prix, de référence de facture, de « Facturée », « Non facturable » ou « À facturer », de motif de clôture, de coordonnées ni de journal ; accents et caractères suisses ; balises des textes rendues telles quelles (ni image ni lien injectés) ; textes très longs sur plusieurs pages ; logo ou photo illisibles ⇒ rapport produit quand même, avec une mention ; intervention sans saisie ; `no-store`, `rapport-AAAA-NNNN.pdf` ; journal (D-056) dans `tests/exports/test_report.py` et `tests/exports/test_pdf.py`
- [x] T161 [P] [US6] Tests de droits (US6-3, FR-004, FR-005, CA-4, SC-004) : un technicien, affecté ou non, reçoit 403 sur les trois routes, en GET comme en POST, par adresse directe, sans fichier ni entrée de journal ; Bureau et Direction obtiennent les fichiers ; aucune nouvelle route mixte (`office_or_field` toujours réservé à l'ouverture d'une pièce jointe) ; `apps/exports` dépend de `interventions`, jamais l'inverse (seuls les boutons de deux gabarits d'`interventions` nomment ses trois routes, figé par un test), dans `tests/exports/test_export_rights.py`, `tests/test_access_inventory.py` et `tests/test_boundaries.py`
- [x] T162 [P] [US6] Test de fumée de l'image : l'image finale produit un vrai PDF (police embarquée, accents, photo JPEG) et un tableur, sans base de données, dans `scripts/smoke_image.py`
- [x] T163 [US6] Parcours E2E (bureau 1280×800, téléphone 390×844), suite du scénario de L4 : le technicien termine au téléphone une intervention avec heures, matériel, compte rendu et une photo ; le bureau ouvre « À facturer », puis le suivi filtré sur « Terminée » et le mois courant ; il exporte la liste en tableur et en CSV, chaque fichier est relu et comparé à l'écran ; il produit le rapport PDF de l'intervention, relu (numéro, demandeur, description, heures, matériel, compte rendu, une photo) ; le technicien reçoit 403 sur les trois adresses ; contrôle d'accessibilité axe de la vue de suivi avec ses boutons et de la fiche avec « Rapport PDF », aux deux tailles, dans `tests/e2e/test_exports.py`

### Tranche L5 — implémentation

- [x] T164 [US6] Bibliothèques (D-052, ADR-0003) : `reportlab` et `openpyxl` (exécution), `pypdf` (tests) dans `pyproject.toml` et `uv.lock` ; police DejaVu Sans (normale et grasse) du paquet Debian `fonts-dejavu-core`, avec sa licence et sa provenance, dans `apps/exports/fonts/` ; `*.ttf` binaire dans `.gitattributes` ; aucune bibliothèque système ajoutée à l'image (Trivy local)
- [x] T165 [US6] Export de la liste : `apps/exports/spreadsheet.py` (neutralisation, CSV, tableur), `apps/exports/views.py` et `apps/exports/urls.py` (espace `exports`, inclus dans `config/urls.py`), app déclarée dans `config/settings.py` ; boutons « Exporter » de `apps/interventions/templates/interventions/billing/tracking.html` (FR-048, D-053, D-054, D-056)
- [x] T166 [US6] Rapport PDF : données du rapport dans `apps/exports/report.py` (lignes actives, photos visibles réduites, logo et nom des réglages) et mise en page dans `apps/exports/pdf.py` (ReportLab, textes échappés, en-tête, pied de page « page x sur y ») ; bouton « Rapport PDF » et mention des photos sur `apps/interventions/templates/interventions/detail.html` ; libellés du journal dans `apps/interventions/views_billing.py` (FR-049, D-055, D-056)
- [x] T167 [US6] Documentation : `contracts/routes.md` (routes de L5), `plan.md` (L5, dépendances), Assumptions de la spec, `docs/project/decisions.md` (D-052 à D-056), `docs/adr/0003-rapport-pdf.md`, `docs/security/controls.md` (SEC-04, SEC-05, SEC-11) ; ouvrir la PR, une seule revue GStack (`/gstack-review`) dans un contexte indépendant, corriger chaque point critique avec un test, fusionner quand `CI Success` est vert ; résultat dans `docs/plans/current.md`

### Mise en service de L5

- [x] T168 [US6] Déployer par le bouton (même image que la CI ; sauvegarde vérifiée et répétition de la migration par `fildeau`) ; vérifier `RESULT deploy ok`, `/healthz` (nouvelle version) et que les nouvelles adresses renvoient vers la connexion, sans lire de données ; `LAST_DEPLOYED` à l'état de L5 dans `tests/test_data_intact.py` (inchangé : L5 n'a pas de migration) ; preuves dans `docs/plans/current.md`

**Checkpoint L5**: le bureau exporte la liste filtrée (tableur et CSV identiques à l'écran, cellules neutralisées) et produit le rapport PDF d'une intervention (photos visibles, ni prix ni donnée de facturation) ; le technicien n'obtient aucun export (tests négatifs) ; l'image reste sans faille élevée ni critique ; déployée par le bouton après une sauvegarde vérifiée

---

## Phase 9: Polish & Cross-Cutting Concerns — clôture (L6)

**Goal**: le scénario de bout en bout (L1 à L5) vérifié sur une instance neuve, les preuves de CA-1 à CA-12 rassemblées, la documentation d'exploitation à jour pour JP et un guide du scénario pour le client, avant son premier usage réel (T092).

Détaillée le 12.12.2026, au début de L6, à partir de `/speckit-converge` (Phase 10 : T169 à T181). Une seule PR, sans migration : `LAST_DEPLOYED` reste l'état en service (L4, `interventions` `0005_billing`). Faits ailleurs : la revue de sécurité (`cso`, par un agent indépendant, en parallèle ; ses points sont repris par T182), la revue GStack de la PR (un agent indépendant, après la PR) et la fusion avec le déploiement (session pilote). Rien n'est saisi ni lu sur le dev partagé. Choix proposés par l'agent : D-058 et suivantes.

- [x] T100 Mettre à jour `docs/plans/current.md`, `docs/quality/bootstrap-report.md` et `docs/security/controls.md` avec l'état réel et les preuves de V1 (L0 à L6) : détaillée en T175, T176 et T183
- [x] T101 Avant les premières données réelles : copie des sauvegardes hors du serveur avec restauration testée (FR-013, D-009) et alertes par e-mail (FR-054), dans `deploy/` et `docs/operations/runbook.md`. Détaillée en T103 à T109, faite le 12.12.2026 (PR 7, T108 et T109)
- [x] T102 Parcours de démonstration, preuve de conservation après mise à jour, QA GStack et revue de sécurité (`cso`) avant l'ouverture au client, consignés dans `docs/plans/current.md` : détaillée en T169 à T174, T177 à T182 et T184 — fait le 12.12.2026 : parcours, preuves et QA (T169 à T181), revue de sécurité indépendante (`main` `f131bb5`) et ses suites (T182) ; reste T184 (revue de la PR, fusion et déploiement par la session pilote)
- [x] T182 Reprendre les points de la revue de sécurité indépendante de L6 (`cso`, autre agent) : chaque point critique ou élevé corrigé avec un test avant la fusion, le reste consigné (`docs/security/controls.md`, SEC-06 ; limites connues) — fait le 12.12.2026 (PR 14) : aucun point critique ni élevé ; le moyen (M1, photo JPEG fabriquée, D-065) et les bas B1 (rapport PDF), B2 (CSV, D-066) et B4 (conteneur `app`, D-067) corrigés avec un test chacun ; remarques R1 (suggestions de matériel, D-068) et R3 (« Démarrer » journalisé, D-069) traitées, R2 rappelée dans le guide du client ; B3 (journal et rôle de la base) limite connue (D-070)
- [x] T183 Consigner les choix de L6 (D-058 et suivantes, « Proposé (agent) ») dans `docs/project/decisions.md`, les Assumptions de la spec si le comportement attendu change, et l'état réel dans `docs/plans/current.md` (QA, mesures, CA-1 à CA-12, nom du guide dans le dossier Drive privé, sans lien ni adresse de l'application : lien retiré en T186)
- [x] T184 Ouvrir la PR « L6 : clôture de V1 » vers `main` (description en français) ; `CI Success` vert ; une revue GStack par un agent indépendant ; fusion et déploiement par la session pilote, hors de cette livraison ; ensuite le premier usage réel par le client (T092) — fait le 13.12.2026 : PR 14 fusionnée par la session pilote (commit de fusion `c55f13c`), CI verte sur la PR (run 49039473704) puis sur `main` (CI 49039962883, starter 49039962961) ; revue GStack faite, ses points corrigés (T186) ; étape `files` depuis `main` à `c55f13c`, puis déploiement par le bouton (run 49040358712, `RESULT deploy ok`, sauvegarde vérifiée avant) ; conteneur `app` vérifié sur le serveur ; aucune migration (`LAST_DEPLOYED` inchangé, état de L4) ; preuves dans `docs/plans/current.md`, section « L6 », « Mise en service »
- [x] T185 Corriger ISSUE-001 (QA de L6) avant la fusion, à la demande de la session pilote : « Dernier jour » laissé vide pour un rendez-vous d'un jour, reprogrammer à une date plus tardive ne demande que le premier jour ; test de formulaire et E2E de reprogrammation (`tests/interventions/test_planning_views.py`, `tests/e2e/test_billing.py`) ; contournement retiré du guide et des limites connues per D-058 — fait le 12.12.2026 (PR 14)
- [x] T186 Corriger les points de la revue GStack de la PR 14 (agent indépendant) avant la fusion, chacun avec un test, à la demande de la session pilote : photos (critique), plafonds par format lus dans l'en-tête (WebP 10 Mpx ; PNG 20 Mpx, 10 avec transparence), JPEG non entrelacé soumis au plafond progressif, un seul décodage à la fois dans le conteneur et pic de mémoire mesuré dans l'image de production (D-065) ; CSV (critique), guillemet entre le séparateur et la formule (D-066) ; `/tmp` sur un volume disque (informatif, D-067) ; lien direct vers le guide privé remplacé par son nom (informatif) ; exception EXC-01 proposée pour B3 (D-070, `docs/security/controls.md`), approbation de JP en attente — fait le 13.12.2026 (PR 14, `160ee01`)

**Checkpoint L6**: le scénario complet passe sur une instance neuve (QA sans point critique ni haut ouvert) ; CA-1 à CA-12 ont chacun une preuve ou une limite écrite ; le runbook suffit à JP pour déployer, sauvegarder et restaurer ; le client a son guide ; ce qui reste à observer au premier usage est listé

### Préparatifs avant les premières données réelles (PR 7, détail de T101 et T102, 12.12.2026) : tests écrits d'abord ⚠️

- [x] T103 [P] Tests de la copie hors du serveur dans `tests/ops/test_offsite.py` : copie après la sauvegarde locale vérifiée, même rétention, `restic check`, clés S3 par l'environnement seulement ; échec : code 9, alerte, sauvegarde locale gardée ; `offsite-setup` (entrées contrôlées avant toute question, clés sans écho, `init --copy-chunker-params`, `offsite.env` en 0600, rien d'enregistré en cas de refus) ; restauration depuis la copie
- [x] T104 [P] Tests de la restauration complète (SC-006) dans `tests/ops/test_backup.py` : application de l'image démarrée sur la base restaurée (réseau interne, aucun port, fichiers en lecture seule), `/healthz` avec la bonne version, étapes chronométrées, échec signalé à la surveillance, nettoyage
- [x] T105 [P] Tests de la surveillance (FR-054) dans `tests/ops/test_watch.py`, `tests/ops/test_system.py` et `tests/ops/test_compose_contract.py` : `watch` (signal seulement si `/healthz` répond), `monitor-setup`, service `fildeau-watch`, plafond des envois dans Caddy (D-028)
- [x] T106 Implémentation dans `deploy/bin/fildeau.py` (`offsite-setup`, `monitor-setup`, `watch`, `restore-test --source`), `deploy/systemd/fildeau-watch.service`, `deploy/server/bootstrap.sh` (étape `files`) et `deploy/Caddyfile` ; contrat `contracts/ops.md`, runbook, D-009, D-028, D-030, SEC-10, SEC-12
- [x] T107 PR 7 : revue GStack, CI verte, fusion, déploiement par le bouton, étape `files` sur le serveur, `fildeau compose restart caddy` ; service `fildeau-watch` et minuteries actifs (12.12.2026, fusion `03ca3ed`, preuves dans `docs/plans/current.md`)
- [x] T108 Action humaine (JP), réduite à ce que lui seul peut faire : conteneur OVHcloud Object Storage et utilisateur S3 (payant), compte Healthchecks.io avec une clé API. Un script préparé, hors Git (`.local/preparatifs/sauvegarde-et-alertes.ps1`), reçoit les clés collées par JP, crée les deux contrôles par l'API de Healthchecks, puis lance `fildeau offsite-setup` et `fildeau monitor-setup` (runbook). Fait le 12.12.2026 : projet Public Cloud activé avec le moyen de paiement du compte ; à la demande de JP, l'agent a rempli les formulaires dans son navigateur sans voir les clés (conteneur S3 Standard 1-AZ dans un autre centre de données que le serveur, versionnement, utilisateur S3, règle de cycle de vie qui efface les anciennes versions après 30 jours ; inscription Healthchecks.io avec l'adresse choisie par JP, hors Git) ; JP a collé les clés dans le script : `RESULT offsite-setup ok snapshots=3` (copie 8 s), deux contrôles créés, `monitor-setup` fait
- [x] T109 Restauration complète depuis la copie hors du serveur (`fildeau restore-test`), résultat et durée consignés (SC-006, SEC-10) ; première alerte d'essai reçue par JP (FR-054). 12.12.2026 : `restore-test ok b5534ce3… source=offsite tables=15 files=0`, 10 s (fichiers 1, base 3, application 1, empreintes 2) ; alerte d'essai : signal d'échec du contrôle « sauvegarde », puis sauvegarde réussie avec sa copie (`backup ok f2699460… offsite=ok`), qui le remet à « up » ; Healthchecks : e-mails remis (« Delivered ») ; e-mails DOWN puis UP reçus, confirmé par JP le 12.12.2026
- [x] T110 Revue de sécurité `/gstack-cso` sur le code et la configuration déployés, QA `/gstack-qa` sur une instance locale seulement (aucune donnée d'essai sur le dev partagé) ; résultats dans `docs/plans/current.md` et `docs/security/controls.md` (SEC-06). Fait le 12.12.2026 : `cso` absent de la version de GStack installée, remplacé par une revue dédiée selon ses phases ; aucun constat critique ni élevé ; QA 98/100
- [x] T111 Corrections de sécurité avant les premières données réelles (revue de T110), décidées sur délégation de JP le 12.12.2026 (« fais les choix recommandés ») et faites dans la PR 8, fusionnée (`2a8dd3e`) et déployée le 12.12.2026 (preuves dans `docs/plans/current.md`) :
  - limitation des connexions au-delà du couple compte + adresse (constat moyen) : 10 échecs par compte, toutes adresses confondues, et 30 par adresse, tous comptes confondus, sur 15 minutes ; au-delà, refus sans vérifier le mot de passe jusqu'à 15 minutes après le dernier échec (ralentir, jamais bloquer définitivement) ; un navigateur où le compte s'est déjà connecté (cookie d'appareil signé) n'est pas concerné ; en IPv6, une adresse compte pour son bloc /64 (`apps/accounts/limits.py`, `tests/accounts/test_login_limits.py`) ;
  - refus du mot de passe actuel, provisoire compris, comme nouveau mot de passe, avec des tests ;
  - `Cache-Control: no-store` sur les pages produites par l'application ;
  - passage Trivy visible et non bloquant sans `--ignore-unfixed` (résumé du job `build`) ; 11 failles élevées sans correctif dans l'image de base, supprimées ensuite par T112 plutôt que par des exceptions ;
  - reportés à L2 ou plus tard : limites et `cap_drop` du conteneur `app` ; rôle de base sans droit de modifier le journal ; points bas de la QA (HEAD refusé, logo manquant, icône d'onglet, choix vide du rôle).
- [x] T112 Image d'exécution minimale, à la demande de JP (12.12.2026), plutôt que des exceptions pour les 11 failles élevées sans correctif de l'image de base. Base distroless Debian 13, sans shell ni gestionnaire de paquets ; CPython et les seules bibliothèques nécessaires copiés depuis `python:3.14-slim-trixie` ; utilisateur 10001 gardé. Test de fumée sans shell, qui charge aussi tous les modules compilés. Contrôle Trivy bloquant sans `--ignore-unfixed` (`docs/security/policy.md`). PR 9, fusionnée et déployée le 12.12.2026 (déploiement : run 48961903439) ; aucune faille élevée ou critique sur l'image en service

### Déploiements sans interruption (D-071, ADR-0004, PR 17, 13.12.2026) : tests écrits d'abord ⚠️

- [x] T187 [P] Tests dans `tests/ops/` (`test_deploy.py`, `test_backup.py`, `test_compose_contract.py`, `test_deploy_entry.py`) et `tests/test_migration_safety.py` : ordre de la bascule et aiguillage, sauvegarde application en marche, répétition avec liste des migrations incompatibles (code 10), `--maintenance` (horaires, sauvegarde finale, retour arrière bloqué), retour arrière par la même bascule, échecs, refus et signaux, contrat Compose et Caddy
- [x] T188 Implémentation : `deploy/bin/fildeau.py` (bascule `app` / `app-next`, sauvegarde en marche, répétition, `--maintenance`, retour arrière), `apps/core/migration_safety.py` et commande `pending_migrations` (même règle que la CI), `deploy/compose.yaml` (`app-next`, arrêt en 130 s), `deploy/caddy/` (aiguillage par fichiers, requêtes retenues), `Dockerfile` (arrêt gracieux en 120 s), `deploy_entry.py` et `deploy.yml` (action `deploy-maintenance`), `bootstrap.sh` (étape `files`), CI (`caddy validate`, profil `rollout`)
- [x] T189 Documentation : ADR-0004 (révise ADR-0002), contrat `contracts/ops.md` (code 10), runbook (« Déployer », « Revenir à la version précédente », « Modifier Caddy », incidents), D-071 et backlog
- [x] T190 Preuve sur une instance locale jetable (données fictives) : lectures et envois continus pendant un déploiement avec migration puis un retour arrière, 0 erreur et aucun envoi perdu ; relevé dans `docs/plans/current.md`
- [x] T191 PR 17 : revue GStack, `CI Success` vert, fusion ; sur le serveur, étape `files` puis `fildeau compose up --detach caddy` hors des heures de travail ; déploiement par le bouton sondé de l'extérieur (`/healthz` toutes les 200 ms, uniquement des réponses 200) ; relevé dans `docs/plans/current.md` ; règle d'attente de D-071 levée dans `AGENTS.md`. Fait le 13.12.2026 au soir : fusion `cd2fb4d`, run 49152987746, 378 requêtes de sonde toutes en 200 (relevé « Mise en service de D-071 »)

### Fusion et mise en ligne automatiques (D-078, ADR-0005, PR 20, 14.12.2026) : tests écrits d'abord ⚠️

- [x] T192 [P] Tests dans `tests/ops/` : `test_deploy_workflow.py` (scripts des étapes avec `gh` et `ssh` simulés : départ automatique sur la tête de `main` seulement, entrées du bouton ignorées, version déjà en service, site injoignable, contrôles du bouton gardés, action inconnue qui n'envoie rien, code 10 dit en clair, aucun secret dans le journal), `test_deploy_probe.py` (sonde et contrôles contre un faux site local, `fake_site.py`), `test_compose_contract.py` (déclencheurs, condition exacte du job, concurrence de la CI et du déploiement, preuves au résumé)
- [x] T193 Implémentation : `deploy.yml` (`workflow_run` sur la fin de « CI », action `deploy` seule, concurrence au niveau du job, preuves au résumé), `scripts/deploy_probe.py`, `ci.yml` (file de concurrence par événement, Bandit sur la sonde) ; réglage « Allow auto-merge » du dépôt activé
- [x] T194 Documentation : ADR-0005 (complète ADR-0004 et ADR-0002), D-078, `AGENTS.md`, runbook (« Déployer », « Secrets », incidents), `docs/engineering/workflow.md`, modèle de menaces (TM-008), contrôles (SEC-08, SEC-09), nouveau déroulement d'un lot et relevé dans `docs/plans/current.md`, consigne de `LAST_DEPLOYED`
- [ ] T195 PR 20 : revue GStack (angle sécurité : déclencheur, secrets, journaux publics), puis fusion automatique activée ; sa fusion est la première mise en ligne automatique, relevée au début du lot suivant (résumé du run : `RESULT`, sonde, contrôles)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)** → **Foundational (Phase 2)** → **US1 (Phase 3)**.
- Dans US1 : tests de l'application (T010–T022) → implémentation (T023–T040) → T041–T043 (PR 1 fusionnée, `main` protégée) → serveur (T044–T046) → tests d'exploitation (T047–T050) → implémentation (T051–T057) → T058 (PR 2) → mise en service (T059–T064).
- Dans US2 : tests de L1.1 (T066–T074) → implémentation (T075–T081, T075 et T076 d'abord) → T082 (PR 5) → tests de L1.2 (T083–T086) → implémentation (T087–T089) → T090 (PR 6) → T091 (déploiement) → T092 (premier usage réel par le client, après T108, T109 et T111).
- Dans US3 : tests (T113–T119) → implémentation (T094 d'abord, puis T120–T125) → T126 (PR) → T127 (déploiement).
- Dans US4 : tests (T128–T134) → implémentation (T096 d'abord, puis T135–T140) → T141 (QA) → T142 (déploiement).
- Dans US5 : tests (T143–T151) → implémentation (T098 d'abord, puis T152–T155) → T156 (PR) → T157 (déploiement).
- Dans US6 : tests (T158–T163) → implémentation (T164 d'abord, puis T165 et T166) → T167 (PR) → T168 (déploiement).
- Phase 9 : T100 à la fin de L0 ; T101 avant les premières données réelles, détaillée en T103–T109 (T103–T105 → T106 → T107 → T108 par JP → T109) ; T110 avant l'ouverture au client (fait le 12.12.2026) ; T111 avant les premières données réelles (décidée sur délégation de JP, faite le 12.12.2026) ; T112 (image minimale) à la suite de T111 ; T102 en L6.
- L6 (Phase 9 et Phase 10) : T169 et T170 (QA et mesures sur l'image de `main`, corrections avec leurs tests) → T182 (points de la revue de sécurité, dès qu'ils arrivent) et T185 (ISSUE-001, ajoutée avant la fusion) → T172 à T181 (preuves, documents, limites ; en parallèle) → T171 (guide, après la QA, qui en fixe les écrans) → T183 → T184 (PR ; les points de sa revue GStack : T186). T092 après la fusion et le déploiement de L6.

### User Story Dependencies

- **US1** : aucune ; bloque toutes les autres (accès et durabilité).
- **US2 à US6** : dépendent de US1 et de la précédente (L1 → L2 → L3 → L4 → L5).

### Within Each User Story

- Tests d'abord (doivent échouer), puis modèles, services, vues, intégration.
- Le serveur est durci (T044–T045) avant toute installation (T046).

### Parallel Opportunities

- Phase 1 : T002 à T005.
- Tests de l'application : T010 à T022 (fichiers distincts).
- Implémentation : T024, T030 à T035, T037, T038, T040 une fois T023 et T025 faits.
- Tests d'exploitation : T047 à T050 ; T052, T055, T057 en parallèle de T053.
- L1 : tests T066 à T074, puis T083 à T086 (fichiers distincts) ; T078 et T080 en parallèle de T079 une fois T075 à T077 faits.
- L2 : tests T113 à T119 (fichiers distincts) ; T122 et T123 en parallèle une fois T094, T120 et T121 faits ; T124 à tout moment.
- L4 : tests T143 à T151 (fichiers distincts) ; T153 et T154 en parallèle une fois T098 et T152 faits.
- L5 : tests T158 à T162 (fichiers distincts) ; T165 et T166 en parallèle une fois T164 fait.

---

## Parallel Example: User Story 1

```bash
# Tests de l'application, en parallèle :
Task: "Tests de connexion et de blocage dans tests/accounts/test_login.py"
Task: "Tests de sessions dans tests/accounts/test_sessions.py"
Task: "Tests des garde-fous dans tests/core/test_guards.py"
Task: "Tests des empreintes dans tests/core/test_fingerprint.py"

# Tests d'exploitation, en parallèle :
Task: "Test du contrat Compose dans tests/ops/test_compose_contract.py"
Task: "Tests de fildeau deploy dans tests/ops/test_deploy.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phases 1 et 2, puis PR 1 (application, CI, `Dockerfile`) et protection de `main`.
2. Serveur durci, puis installé.
3. PR 2 (exploitation), mise en service et preuves.
4. **STOP et VALIDATION** : page de connexion en HTTPS, restauration testée, déploiement à empreintes identiques ; rapport à JP.

### Incremental Delivery

L1 à L5 ajoutent chacune un parcours testable de bout en bout, déployé par le bouton avec sauvegarde vérifiée ; L6 clôt la V1 (démonstration, copie externe des sauvegardes, alertes, QA, `cso`).

---

## Notes

- [P] = fichiers différents, aucune dépendance ; [Story] = traçabilité vers la spec.
- Aucune donnée réelle dans les tests ; aucune valeur propre au serveur dans Git.
- Les preuves du serveur (sorties de commandes) vont sur la fiche « Exploitation » du Drive ou dans `docs/plans/current.md` sans hôte ni IP.
- Committer après chaque tâche ou groupe logique ; s'arrêter à chaque checkpoint pour valider.

## Phase 10: Convergence

- [x] T169 Vérifier d'une traite le scénario de bout en bout (demande avec pièce jointe, planification sur deux techniciens, saisies au téléphone et « Terminée », une autre « À poursuivre », « À facturer », correction journalisée, référence bexio puis « Facturée », « Non facturable », « À reprogrammer » puis « Planifiée », export tableur et CSV, rapport PDF) sur une instance locale neuve et jetable, avec l'image construite depuis `main` et les comptes fictifs de `seed_demo` : une passe `/gstack-qa`, Direction et Bureau en 1280×800, technicien en 390×844 ; corriger chaque point critique ou haut avec un test, consigner le reste ; rapport dans `.local/qa/` per T102, US1 à US6 (partial)
- [x] T170 Mesurer SC-002 (le technicien saisit heures, matériel, une photo et un compte rendu, puis termine) et SC-008 (écrans du technicien en « 4G lente », 95 % des ouvertures sous 2 s) sur l'image construite depuis `main` ; la mesure par un vrai technicien qui découvre l'application reste au premier usage (T092) per SC-002, SC-008 (partial)
- [x] T171 Écrire le guide du client en français simple, rôle par rôle (Direction, Bureau, technicien au téléphone), avec ce qu'il faut savoir et ce qu'il faut vérifier au premier usage ; Google Doc dans le dossier Drive privé, lien dans `docs/plans/current.md` sans l'adresse de l'application per FR-050, plan L6 « instructions » (missing)
- [x] T172 Remplir le modèle de menaces, proportionné (actifs, acteurs, frontières, menaces STRIDE, contrôles et tests qui les couvrent, risques résiduels et responsable, à valider par JP) dans `docs/security/threat-model.md` per Constitution III, profil Production (missing)
- [x] T173 Rassembler la preuve de conservation des données après mise à jour : déploiements de L1 à L5 (sauvegarde vérifiée, répétition des migrations sur une copie, empreintes identiques), harnais `LAST_DEPLOYED` en CI, restaurations (T061, T109) per CA-10, SC-005 (partial)
- [x] T174 Dresser le tableau CA-1 à CA-12, chaque critère avec sa preuve (tests, E2E, QA, déploiements) et ce qui reste à observer au premier usage per spec « Correspondance avec le cadrage » (partial)
- [x] T175 Mettre à jour `docs/quality/bootstrap-report.md`, `docs/security/controls.md` (SEC-06 à L6 ; SEC-08 exécuté par le scan planifié du 12.12.2026, run 49010621189), le runbook (« déployer, sauvegarder, restaurer » pour JP, sans hôte ni IP) et l'exception D-009 de `plan.md` (close par T108 et T109) per T100, FR-014, Constitution Governance (partial)
- [x] T176 Écrire les limites connues de la V1 et les propositions au client (ordre après V1) dans `docs/plans/backlog.md` per backlog L6 (partial)
- [x] T177 Consigner comme limite connue que la restauration complète sur un nouveau serveur n'a jamais été répétée, et proposer à JP l'essai sur un serveur temporaire (coût à accepter par lui) per SC-006, CA-11 (partial)
- [x] T178 Consigner que le retour arrière n'a été exercé qu'en tests (commande simulée) et proposer à JP un exercice sans coût par le bouton (`rollback`, puis `deploy` de la version en service) per Constitution VI (partial)
- [x] T179 Ouvrir un CSV fictif dans Excel si Excel est installé sur le poste (un numéro `AAAA-NNNN` peut-il devenir une date ?), sinon le reporter au premier usage per D-054, FR-048 (partial)
- [x] T180 Reporter au premier usage, sur de vrais téléphones, la photo HEIC d'un iPhone, l'appareil photo et l'ajout à l'écran d'accueil, et les inscrire dans le guide per D-038, D-041, FR-050 (partial)
- [x] T181 Traiter les points bas reportés (T110, T111, revue de L4) : HEAD refusé (405), logo manquant affiché cassé, icône d'onglet, choix vide « --------- » du rôle, limites et `cap_drop` du conteneur `app`, journal modifiable par le rôle de l'application, index du journal par intervention ; corriger ce qui est simple et sûr avec un test, sinon limite connue per SEC-06, T111 (partial)
