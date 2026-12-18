# Tasks: Double authentification

**Input**: Design documents from `specs/008-double-authentification/` (spec, plan, research, data-model, contracts/routes.md, quickstart)
**Prerequisites**: plan.md, spec.md (obligatoires) ; branche `t2-double-authentification` partie de `main`, PR vers `main`

**Tests**: demandés (constitution IV) : chaque tranche écrit ses tests avant ou avec le code ; tests négatifs, concurrence, journaux sans secret ; E2E téléphone d'abord avec axe.

**Organization**: fondations communes, puis une phase par user story dans l'ordre des priorités (US1, US2 en P1 ; US3, US4 en P2 ; US5, US6 en P3).

**Converge (18.12.2026)** : tâches cochées d'après le code livré et les tests exécutés ; écarts de noms notés « converge » sur la tâche, écarts de fond dans `spec.md`, « Suites ».

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut avancer en parallèle (fichiers différents, sans dépendance)
- **[Story]** : US1 à US6 de la spec

## Phase 1: Setup

- [x] T001 Dépendances `pyotp` 2.12.5 et `cryptography` 51.0.1 dans `pyproject.toml` et `uv.lock` (licences, provenance et historique vérifiés, research.md R1) ; aucune autre dépendance
- [x] T002 Relire `apps/accounts` (vues, formulaires, limites T111, signaux, middleware), `tests/conftest.py`, `tests/test_access_inventory.py`, `tests/test_boundaries.py` et les aides de connexion des E2E ; aucun fichier modifié

## Phase 2: Foundational (bloque toutes les stories)

- [x] T003 Modèles `TwoFactor` et `RecoveryCode` dans `apps/accounts/models.py` (data-model.md, contrainte secret ⇔ activation), migration `apps/accounts/migrations/0002_two_factor.py` (deux `CreateModel`)
- [x] T004 [P] Chiffrement et empreintes dans `apps/accounts/two_factor.py` : clés dérivées par HKDF de `SECRET_KEY` et `SECRET_KEY_FALLBACKS`, clés Fernet essayées dans l'ordre (converge : liste plutôt que `MultiFernet`, pour savoir quand rechiffrer), rechiffrement après lecture par une ancienne clé, secret illisible traité sans erreur 500 (R1), codes de secours (tirage, format, normalisation, HMAC salé) ; commande `rekey_two_factor` (R2) ; `SECRET_KEY_FALLBACKS` lu dans `config/settings.py` et passé par `deploy/compose.yaml` (converge) ; tests `tests/accounts/test_two_factor_crypto.py`
- [x] T005 [P] Code QR en SVG dans `apps/accounts/qr.py` (encodeur de ReportLab, marge de 4 modules, un seul tracé, titre accessible, aucun attribut `style`) ; tests `tests/accounts/test_two_factor_qr.py` (matrice relue depuis le SVG identique à celle de l'encodeur) ; contrôle unique par un décodeur indépendant (research.md R5) : SVG rendu par Chromium à 240 et 160 px, décodé par zxing-cpp 2.3.0 dans un conteneur jetable (hors du projet), deux contenus dont un long avec accents et « & » : 4 sur 4 relus à l'identique, correction M
- [x] T006 Vérification d'un code dans `apps/accounts/two_factor.py` : ligne verrouillée, attente avant tout examen, période ±1, rejeu refusé, code de secours à usage unique, compteur et attente exponentielle plafonnée, journal (`auth.2fa_failed`, `auth.2fa_throttled`, `auth.2fa_recovery_used`) ; tests `tests/accounts/test_two_factor_codes.py` (bornes de l'attente, 11 codes en 24 heures, rejeu, concurrence à deux connexions pour un code de secours et pour un code de l'application)
- [x] T007 Contrôles des migrations : `tests/test_migration_safety.py` et `tests/test_data_intact.py` verts sans changer `LAST_DEPLOYED` ; `makemigrations --check` propre ; frontières (`tests/test_boundaries.py`) inchangées

**Checkpoint** : modèles, chiffrement, codes et QR en place et testés.

## Phase 3: User Story 1 - Activation par une personne du bureau (P1) 🎯 MVP

**Goal**: la date limite, le rappel, la page d'activation, les codes de secours affichés une fois, le refus après la date.

**Independent Test**: un compte Bureau fictif se connecte : rappel, page d'activation, code juste, dix codes ; un autre dont la date est passée est refusé.

- [x] T008 [US1] Connexion par mot de passe dans `apps/accounts/views.py` : date limite fixée (journal `account.2fa_deadline`), rappel et repère de session, refus après la date (403, message, journal `auth.2fa_refused`) ; rien de changé pour un technicien sans application
- [x] T009 [US1] Rappel quotidien et accès restreint après la date dans `apps/accounts/middleware.py` (`TwoFactorPolicyMiddleware`, après `PasswordChangeRequiredMiddleware` dans `config/settings.py`) ; jamais sur une réponse partielle HTMX ; requête HTMX après la date : en-tête `HX-Redirect` (R4)
- [x] T010 [US1] Page d'activation `accounts:two_factor` dans `apps/accounts/views_two_factor.py`, `apps/accounts/urls.py` (converge : gabarit `two_factor_setup.html` pour l'activation, `two_factor.html` pour l'état une fois activée), QR, clé groupée, lien `otpauth://`, champ du code ; page des codes `two_factor_codes.html` (converge : nom plus court) ; styles `.qr`, `.secret-key`, `.recovery-codes` dans `apps/core/static/core/site.css`
- [x] T011 [US1] Tests `tests/accounts/test_two_factor_setup.py` et `tests/accounts/test_two_factor_login.py` : date limite fixée une fois, rappel une fois par jour, refus après la date (Direction et Bureau), session ouverte limitée après la date, activation (code faux, code juste, codes affichés une fois, pages non gardées en cache)

## Phase 4: User Story 2 - Se connecter avec un code (P1)

**Goal**: mot de passe puis code, appareil reconnu, limites.

**Independent Test**: un compte avec application : mot de passe puis code juste ; le même code refusé ensuite ; appareil reconnu ; attente après 5 codes faux.

- [x] T012 [US2] Connexion en attente dans `apps/accounts/two_factor.py` et `apps/accounts/views.py` (nouvelle clé de session au début (R3), 10 minutes, empreinte du mot de passe, adresse de retour validée), page `accounts:login_code` (`apps/accounts/templates/accounts/login_code.html`), saisie mal formée non comptée et attente expirée avec message (R7), case de l'appareil reconnu, cookie signé (D-164) par l'aide commune de `limits.py` (R6), cookie d'appareil connu de T111 posé au code juste
- [x] T013 [US2] Tests `tests/accounts/test_two_factor_login.py` : sans attente → retour à la connexion, attente expirée (message), clé de session changée au début de l'attente, mot de passe changé entre-temps, compte désactivé entre-temps, adresse de retour extérieure refusée, saisie mal formée non comptée, code juste → session et journal `auth.login`, rejeu, 429 avec heure de reprise, appareil reconnu (valable, d'un autre compte, d'avant un changement de téléphone, d'avant une fermeture des sessions, falsifié), `fildeau_2fa_appareil` limité à `/connexion/` ; contrat de non-régression R8 : tests existants de `tests/accounts/` verts sans retouche, technicien sans application (même redirection, cookie T111, aucune ligne `TwoFactor`), bureau pendant le délai (adresse demandée et rappel), application active (aucune session, cookie T111 seulement après le code), 429 inchangé

## Phase 5: User Story 3 - Codes de secours, nouveaux codes, changement de téléphone (P2)

- [x] T014 [US3] Page `accounts:login_recovery` (`login_recovery.html`) ; nouveaux codes `accounts:two_factor_recovery_codes` ; changement de téléphone `accounts:two_factor_replace` ; confirmation récente (15 minutes) ; état et codes restants dans `two_factor.html`
- [x] T015 [US3] Tests (converge : répartis par sujet dans `test_two_factor_codes.py`, `test_two_factor_login.py` et `test_two_factor_setup.py`, pas de fichier `test_two_factor_recovery.py`) : code de secours une fois (casse, tirets, espaces), deux envois simultanés, compteur partagé avec les codes de l'application, invitation sous 3 codes, nouveaux codes (anciens refusés), changement de téléphone (ancienne application valable jusqu'au code juste de la nouvelle, appareils reconnus oubliés, journal)

## Phase 6: User Story 4 - Réinitialisation par la Direction (P2)

- [x] T016 [US4] Vue `accounts:two_factor_reset` dans `apps/accounts/views_manage.py` (confirmation, refus sur son propre compte, sessions fermées, journal `account.2fa_reset`), gabarit `account_two_factor_reset.html` ; état dans la fiche (avec date d'activation et dernière réinitialisation, R5) et dans la liste des comptes (jointure, R9), après la fusion de `origin/main` (PR 26, F2) ; commande `apps/accounts/management/commands/reset_two_factor.py`
- [x] T017 [US4] Tests `tests/accounts/test_two_factor_reset.py` : Direction seulement (Bureau et Technicien refusés), propre compte refusé, effacement complet, nouvelle date limite à la connexion suivante, sessions fermées, fiche (date et auteur de la dernière réinitialisation), liste (même nombre de requêtes pour 3 et 10 comptes), commande (journal « commande du serveur », identifiant inconnu)

## Phase 7: User Story 5 - Technicien (P3)

- [x] T018 [US5] Lien « Double authentification » dans `apps/accounts/templates/accounts/profile.html` pour tous ; tests : technicien sans application jamais rappelé ni refusé, activation facultative puis code demandé, pas de désactivation par lui-même

## Phase 8: User Story 6 - Rôle sans choix vide (P3)

- [x] T019 [US6] `apps/accounts/forms.py` : choix du rôle sans valeur vide (création et modification), Technicien par défaut à la création ; tests dans `tests/accounts/test_account_management.py`

## Phase 9: Polish & cross-cutting

- [x] T020 Inventaire des routes (`tests/test_access_inventory.py`, deux routes publiques de plus) ; journaux sans secret `tests/accounts/test_two_factor_logs.py` (journaux capturés au niveau DEBUG sur les parcours complets, journal de l'application, sessions, adresses et rapports d'erreur ; base sans secret en clair : `test_two_factor_crypto.py`)
- [x] T021 E2E `tests/e2e/test_two_factor.py` : création d'un compte Bureau, activation en lisant la clé de la page, connexion par code, code de secours une fois, réinitialisation par la Direction ; axe au téléphone et au bureau ; aucun défilement horizontal ; reste de l'E2E vert
- [x] T022 Passage dans le navigateur (serveur local) aux deux tailles ; image de production construite et test de fumée (module compilé de `cryptography`) ; ruff, Bandit, `manage.py check --fail-level WARNING` (converge : en plus, Trivy strict sur l'image et code QR lu par un lecteur indépendant)
- [x] T023 Documents : décisions D-160 à D-169 (`docs/project/decisions.md`), modèle de menaces (risques acceptés R10 et R11), contrôles, runbook (commandes de réinitialisation et de rechiffrement, changement de la clé secrète, effet d'un retour arrière), architecture, `docs/plans/current.md` (section du lot, tests, « Attendu de JP »), ligne d'état du backlog ; section du guide du client (Drive privé) (converge : architecture tenue par les décisions et ce plan ; `docs/architecture/overview.md` est encore le gabarit du socle, et le lot ne change aucune structure : aucun ADR)
- [x] T024 Converge : relire la spec contre le code livré, noter les écarts et les suites dans `spec.md` (dont les clés d'accès, D15) ; cocher les tâches faites
- [x] T025 Revue GStack de la PR 29 (diff complet) : une session ouverte avant l'activation sur un autre appareil rappelait encore le délai chaque jour ; lecture de la base avant chaque rappel (application active ou rôle qui ne l'exige plus : repère effacé), deux tests de régression ; justification des sessions d'avant la mise en ligne corrigée (une session vit jusqu'à 30 jours après la connexion)
- [x] T026 Revue de sécurité du diff (agent indépendant, lecture seule ; `/security-review` inutilisable dans cette copie de travail sans `origin/HEAD`) : 1 point moyen, corrigé : la clé en attente était commune à toutes les sessions du compte, si bien que quelqu'un qui connaît le mot de passe pendant le délai pouvait la copier, puis garder un générateur de codes valable après l'activation par la personne. Clé en attente liée à la session qui l'affiche (FR-006), message « La clé a changé » ailleurs, trois tests de régression (activation et changement de téléphone)
