# Implementation Plan: Double authentification

**Branch**: `t2-double-authentification` (lot T2 ; dossier `specs/008-double-authentification/`) | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/008-double-authentification/spec.md`

## Summary

Ajouter à la connexion un second facteur : le code à 6 chiffres d'une application d'authentification (TOTP, RFC 6238), obligatoire pour la Direction et le Bureau après un délai de 7 jours, facultatif pour les techniciens, avec dix codes de secours à usage unique, un appareil reconnu 30 jours, des limites d'essais par compte et une réinitialisation par la Direction au journal. La connexion devient un parcours en deux pages : le mot de passe (vue existante, avec ses limites) puis le code ; la session ne s'ouvre qu'au code juste. Les secrets sont chiffrés dans la base avec une clé dérivée de la clé secrète Django ; les codes de secours ne sont gardés qu'en empreinte. Tout vit dans `apps/accounts` (une migration additive : deux tables nouvelles), sans toucher au modèle `User`.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: deux ajouts, épinglés dans `uv.lock` avec leurs empreintes (D-160, [research.md](research.md) R1) : `pyotp` 2.12.5 (codes TOTP, MIT, sans dépendance) et `cryptography` 51.0.1 (Fernet et HKDF, Apache-2.0 ou BSD-3-Clause, PyCA ; `cffi` était déjà présent). Le code QR utilise l'encodeur QR de ReportLab, déjà présent (rapport PDF) : aucune bibliothèque de QR en plus.

**Storage**: PostgreSQL 18 ; migration `accounts/0002_two_factor` additive (deux `CreateModel`), compatible avec la version en service (D-071, `apps/core/migration_safety.py`) ; aucune colonne ajoutée à `accounts_user`.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère (unitaires, intégration, concurrence par deux transactions réelles) ; Playwright pour un parcours E2E complet (téléphone 390×844 et bureau 1280×800, axe) ; passage de l'agent dans le navigateur sur une instance locale fictive.

**Target Platform**: serveur Linux (image distroless), navigateurs mobiles et de bureau récents ; applications d'authentification courantes (iPhone et Android).

**Project Type**: application web serveur (rendu HTML ; les pages de connexion restent sans script).

**Performance Goals**: vérification d'un code en quelques millisecondes (une HMAC par période, dix au plus pour les codes de secours) ; page d'activation (code QR compris) sous 2 s en « 4G lente » (D-042) ; aucune requête de plus par page pour les sessions qui ne sont pas dans le délai (état gardé dans la session).

**Constraints**: CSP stricte inchangée (code QR en SVG intégré, attributs de présentation seulement, aucun style ni script en ligne, aucune ressource externe) ; aucune déconnexion à la mise en ligne (D-071) ; aucun secret dans Git, les journaux, les adresses ou la session ; français simple ; accessibilité (axe, cibles de 44 px, clavier numérique).

**Scale/Scope**: une dizaine de comptes ; 5 pages nouvelles (code, code de secours, double authentification, nouveaux codes, réinitialisation), 4 retouchées (connexion, profil, fiche et liste des comptes) ; une commande du serveur.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-160 à D-169) | OK |
| II. Simplicité et réversibilité | Monolithe ; deux tables retirables ; deux bibliothèques éprouvées au lieu d'un cadre complet (django-two-factor-auth écarté, R1) ; pas de JavaScript ; secrets relisibles avec une ancienne clé (réversible) | OK |
| III. Sécurité et confidentialité | Authentification renforcée (ASVS niveau 2, V2.6 et V2.8) ; droits côté serveur (`access_policy`, Direction seule pour la réinitialisation) et tests négatifs ; secrets chiffrés, codes en empreinte, rien dans les journaux ; limites d'essais ; modèle de menaces mis à jour | OK |
| IV. Tests et CI | Tests de chaque règle, tests négatifs (rôles, adresses, cookies falsifiés, rejeu, concurrence), E2E avec axe ; inventaire des routes publiques mis à jour (deux nouvelles, revues) ; aucun seuil abaissé | OK |
| V. Chaîne de production sûre | Dépendances épinglées et empreintes dans `uv.lock`, licences et provenance (attestations PyPI) vérifiées, `pip-audit` et Trivy en CI ; test de fumée de l'image (module compilé de `cryptography`) | OK |
| VI. Exploitation et durabilité | Migration additive compatible (CI et répétition) ; mise en ligne sans interruption ; aucun geste sur le serveur ; commande de secours et procédure de changement de clé au runbook | OK |
| VII. Responsabilité humaine | Décisions « à valider au premier usage » ; activation de JP à sa connexion suivante (seule action) | OK |
| VIII. Connaissances et preuves | Spec, plan, tâches, décisions, modèle de menaces, contrôles, runbook et `current.md` à jour ; preuves des tests dans `current.md` | OK |

Re-vérifié après la phase 1 (modèle de données et routes ci-dessous) : aucun écart.

## Design

### Parcours de connexion

1. `/connexion/` (vue existante `LimitedLoginView`) : le formulaire vérifie le mot de passe avec les mêmes moteurs (django-axes, limites T111, `ModelBackend`). En cas de succès, `two_factor.login_step()` décide :
   - application active : si ce navigateur est reconnu pour ce compte (cookie signé, conditions de FR-013), connexion directe (journal « appareil reconnu ») ; sinon une **connexion en attente** est notée dans la session anonyme, sous une nouvelle clé de session (`cycle_key()`, R3) (compte, moteur, empreinte de session du compte, heure, adresse de retour validée) et la personne va sur `/connexion/code/` ; aucune session n'est ouverte ;
   - compte du bureau sans application : date limite fixée si elle est vide (maintenant + 7 jours, journal) ; passée, la connexion est refusée (403, message, journal) ; sinon connexion ouverte, avec dans la session l'état « délai » (date limite) qui sert au rappel et à l'obligation de FR-005 ;
   - technicien sans application : connexion comme avant.
2. `/connexion/code/` et `/connexion/code-de-secours/` (vues publiques, sans script) : sans connexion en attente valable (10 minutes, compte actif, empreinte de session inchangée, application toujours active), retour à `/connexion/` avec un message (« La connexion a expiré : recommencez. », R7). Le code passe par `two_factor.check_code()` (ci-dessous) ; au succès, `django.contrib.auth.login()` (nouvelle clé de session, signaux existants : journal `auth.login`, remise à zéro de django-axes), cookie d'appareil connu de T111, cookie d'appareil reconnu si la case est cochée, heure du dernier code juste notée dans la session (confirmation récente).

### Vérification d'un code (`check_code`)

Dans la transaction de la requête (`ATOMIC_REQUESTS`), la ligne `TwoFactor` du compte est verrouillée (`select_for_update`) : les essais simultanés d'un même compte passent l'un après l'autre (compteur d'essais, rejeu, code de secours). Ordre : attente en cours ? refus sans examen (journal `auth.2fa_throttled`, 429) ; sinon le code est examiné :

- code de l'application : chiffres seulement (espaces retirés), 6 chiffres ; `pyotp.TOTP.verify_and_get_timecode(valid_window=1)` ; période trouvée ≤ dernière période acceptée : refus (rejeu) ; sinon la période est notée ;
- code de secours : majuscules, tirets et espaces retirés, 10 caractères de l'alphabet ; comparaison en temps constant avec l'empreinte de chaque code non utilisé ; le code trouvé est marqué par une mise à jour conditionnelle (`used_at IS NULL`).

Code faux : compteur + 1, date du dernier, journal `auth.2fa_failed`. Code juste : compteur à zéro. Attente : aucune sous 5 codes faux ; ensuite 15 minutes × 2^(codes faux − 5) après le dernier, 24 heures au plus (SC-005).

Saisie mal formée (autre chose que 6 chiffres, ou que 10 caractères de l'alphabet pour un code de secours, après retrait des espaces et tirets) : erreur du formulaire, non comptée (R7). Secret qu'aucune clé ne lit (`InvalidToken`, clé changée sans l'ancienne) : refus avec le message « Votre double authentification doit être réinitialisée par la direction », journal `auth.2fa_failed` (« application illisible »), jamais d'erreur 500 (R1).

Cookie d'appareil reconnu : liste signée `[compte, date]` lue et écrite par la même aide que le cookie d'appareil connu de T111 (`limits.read_signed_entries`, `limits.write_signed_entries`, R6), avec son sel et sa durée.

### Activation, changement de téléphone, nouveaux codes

- `/profil/double-authentification/` : sans application, page d'activation (secret en attente créé au premier affichage et gardé pour la session qui l'affiche, repère de session : empreinte du jeton chiffré ; affiché dans une autre session, remplacé ; activation refusée hors de cette session, revue de sécurité de la PR 29 ; code QR, clé, lien `otpauth://`, champ du code) ; le code juste active (secret en attente → secret actif, période notée), produit 10 codes de secours et les affiche une fois (réponse à l'envoi du formulaire, page `no-store`, jamais réaffichés) ; état « délai » retiré de la session. Avec application : état, codes restants et liens.
- `/profil/double-authentification/changer/` et `/profil/double-authentification/codes-de-secours/` : exigent une **confirmation récente** (code juste depuis moins de 15 minutes dans cette session : connexion par code ou formulaire de confirmation sur la page même, soumis aux limites d'essais). Changer : nouveau secret en attente, l'ancien reste actif jusqu'au code juste du nouveau ; ensuite date d'activation renouvelée (appareils reconnus oubliés), codes de secours gardés. Nouveaux codes : les 10 anciens effacés, 10 nouveaux affichés une fois.

### Obligation pendant et après le délai (`TwoFactorPolicyMiddleware`)

Placé après `PasswordChangeRequiredMiddleware`. Il ne lit que le repère « délai » de la session, posé à chaque connexion (date limite ou « rien à demander »). Converge : une session sans repère (ouverte avant la mise en ligne ; une session vit jusqu'à 30 jours après la connexion, sans rappel ni délai sinon) est réglée à sa première requête, comme à une connexion (une ou deux lectures, une fois ; aucune pour un technicien) ; la fixture `login_client` des tests pose le repère « rien à demander ». Ensuite : avant la date limite, rappel au plus une fois par jour (`messages.warning`, jamais pour une requête HTMX), précédé d'une lecture de la base : une application activée depuis une autre session, ou un rôle qui ne l'exige plus, efface le repère (revue GStack de la PR 29) ; après, si le compte n'a toujours pas d'application (une lecture de la base), seules l'activation, le changement de mot de passe, la déconnexion et les vues publiques restent permises, tout le reste renvoie vers l'activation (en-tête `HX-Redirect` pour une requête HTMX, R4).

### Réinitialisation

`two_factor.reset(account, actor)` : secret actif et en attente vidés, date d'activation, période, compteur et date limite remis à vide, codes de secours effacés, `sessions_revoked_at` = maintenant (sessions et appareils reconnus fermés), journal `account.2fa_reset`. Appelée par la vue de la Direction (`/comptes/<id>/double-authentification/`, confirmation, jamais sur son propre compte) et par la commande `reset_two_factor --username` (sans auteur, « commande du serveur »). La fiche du compte montre l'état, la date d'activation et la dernière réinitialisation (date, auteur ou « commande du serveur »), lue au journal (R5) ; la liste lit l'état de tous les comptes en une jointure (R9).

### Secrets ([research.md](research.md) R2 à R4)

- Clé de chiffrement : HKDF-SHA256 de `SECRET_KEY` (et de chaque clé de `SECRET_KEY_FALLBACKS`), libellé `fildeau/two-factor/totp-secret/v1`, 32 octets → une clé Fernet par clé Django, essayées dans l'ordre : courante puis anciennes (chiffre avec la courante ; secret relu avec une ancienne : rechiffré au passage). Liste plutôt que `MultiFernet` (converge) : elle dit quelle clé a lu le secret, donc s'il faut le rechiffrer.
- Codes de secours : HMAC-SHA256 avec une clé dérivée de la même façon (libellé `…/recovery-code/v1`) sur `sel + code`, sel aléatoire de 128 bits par code ; essai avec chaque clé.
- `SECRET_KEY_FALLBACKS` lu dans `DJANGO_SECRET_KEY_FALLBACKS` (vide par défaut ; procédure au runbook). Commande `rekey_two_factor` : rechiffre tous les secrets (actifs et en attente) avec la clé courante et n'affiche que des nombres, pour retirer l'ancienne clé sans risque (R2).
- Vues qui reçoivent des codes : `sensitive_post_parameters` ; fonctions qui manipulent des secrets : `sensitive_variables` (rapports d'erreur de Django) ; pages `no-store` (déjà par défaut).

### Code QR

`apps/accounts/qr.py` : l'adresse `otpauth://` (construite par pyotp : émetteur = nom de l'entreprise des Réglages ou « Fildeau », compte = identifiant) est encodée par `reportlab.graphics.barcode.qrencoder` (correction d'erreur M) ; la matrice devient un SVG intégré : un fond blanc avec une marge de 4 modules et un seul `path` noir fait de rectangles d'une ligne, attributs de présentation seulement (`fill`, `viewBox`, `shape-rendering`), `role="img"` et un titre. Vérifié une fois par un décodeur indépendant (R5).

## Project Structure

### Documentation (this feature)

```text
specs/008-double-authentification/
├── spec.md
├── plan.md              # ce fichier
├── research.md          # choix et alternatives (R1 à R8)
├── data-model.md        # tables et états
├── contracts/routes.md  # adresses, politiques d'accès, réponses
├── quickstart.md        # essayer en local
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
apps/accounts/
├── models.py                    # + TwoFactor, RecoveryCode (User inchangé)
├── two_factor.py                # règles : obligation et délai, secrets, codes, limites, appareil reconnu, connexion en attente, réinitialisation
├── qr.py                        # code QR en SVG intégré
├── forms.py                     # + formulaires de code ; rôle sans choix vide
├── views.py                     # connexion en deux temps ; retour après le mot de passe provisoire
├── views_two_factor.py          # pages du code et de la double authentification
├── views_manage.py              # + réinitialisation par la Direction, états dans la liste et la fiche
├── middleware.py                # + TwoFactorPolicyMiddleware
├── urls.py                      # + 6 routes
├── migrations/0002_two_factor.py
├── limits.py                    # + aide commune des listes signées (cookies d'appareil, R6)
├── management/commands/reset_two_factor.py, rekey_two_factor.py
└── templates/accounts/          # + login_code.html, two_factor*.html, account_two_factor_reset.html ; retouches : profile, account_detail, account_list
config/settings.py               # middleware, SECRET_KEY_FALLBACKS
apps/core/static/core/site.css   # + section « Double authentification » (code QR, clé, codes de secours)
tests/accounts/test_two_factor_*.py, tests/e2e/test_two_factor.py ; tests/test_access_inventory.py (routes publiques)
```

**Structure Decision**: tout reste dans `apps/accounts`, comme le prévoit le backlog (« Touche : apps/accounts ») ; une application Django à part aurait créé une dépendance circulaire avec la vue de connexion (frontières de `tests/test_boundaries.py`). Les modèles sont nouveaux et séparés de `User` : aucune colonne ajoutée à la table des comptes, donc aucune contrainte de compatibilité sur l'écriture des comptes par l'ancienne version pendant la mise en ligne. Lots en parallèle : T1 touche `core` et `interventions`, pas `accounts` ; aucun conflit de migrations.

## Rollout

- Mise en ligne automatique après la fusion (D-078) ; migration additive ; aucune étape sur le serveur (ni `files`, ni Caddy, ni compose).
- Sessions ouvertes : inchangées jusqu'à leur fin ; la double authentification est demandée à la connexion suivante.
- Retour arrière à la version précédente : elle ignore les nouvelles tables ; aucun code n'est demandé tant qu'elle tourne ; tables et réglages gardés, tout revient au redéploiement (R11, runbook).
- JP : activer la sienne à sa connexion suivante, dans les 7 jours (« Ce qui attend JP ») ; guide du client complété sur le Drive privé.

## Complexity Tracking

| Écart | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Deux dépendances nouvelles | Pas d'algorithme maison pour un facteur d'authentification (politique de sécurité) ; chiffrement sans primitive maison | Écrire TOTP et le chiffrement soi-même (crypto artisanale) ; garder les secrets en clair (ASVS 2.8.2) |
| Connexion en deux pages | Le second facteur doit être vérifié avant d'ouvrir la session | Ouvrir la session puis exiger le code (une session existerait sans second facteur) |

## Revue technique GStack (plan-eng-review, 18.12.2026)

Cible fixe : `specs/008-double-authentification/` (ce plan, avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`, `tasks.md`), branche `t2-double-authentification`, commit de base `14b690c`. JP est indisponible : les recommandations sont appliquées sans question (consigne du lot, transmise en argument de la revue : « pick the recommended option for every question yourself and record it ») ; chaque choix est consigné dans le « Decision ledger » ci-dessous et intégré au plan, à la spec et aux tâches (R1 à R11).

### Step 0 — Scope Challenge

- **Prérequis** : aucun document de conception ni plan CEO. D1 (offre `/office-hours`) : B) Skip, décidé automatiquement : le besoin, les critères et les choix sont déjà fixés par le backlog (`docs/plans/backlog.md:196-204`) et D-114 (`docs/project/decisions.md:128`). Revue standard.
- **Ce qui existe déjà** : vue de connexion unique `LimitedLoginView` (`apps/accounts/views.py:14-33`) et aucune administration Django (`config/settings.py:73`) : pas d'autre porte d'entrée à fermer ; cookie d'appareil connu signé, liste `[compte, date]`, 5 comptes, chemin `/connexion/` (`apps/accounts/limits.py:40-43`, `:47-60`, `:78-97`) ; middleware de changement de mot de passe imposé et sa liste de vues permises (`apps/accounts/middleware.py:10`, `:56-65`) ; fermeture des sessions par `sessions_revoked_at` (`apps/accounts/views_manage.py:135-136`, `apps/accounts/middleware.py:24-37`) ; journal `record()` (`apps/core/audit.py:10`) ; politiques d'accès et inventaire des routes publiques (`apps/core/policies.py:21`, `tests/test_access_inventory.py:11`) ; redirection HTMX côté client (`apps/interventions/views_field.py:24`, `:81-84`) ; commande `create_account` comme modèle de commande ; verrou de ligne et tests de concurrence (`tests/locks.py`).
- **Minimum** : tout le contenu du backlog est requis. Seuls ajouts de la spec au-delà de la lettre du backlog : nouveaux codes de secours et changement de téléphone (FR-015, FR-017). D2 (coupe du changement de téléphone) : A) Keep, décidé automatiquement : sans lui, chaque changement de téléphone passe par une réinitialisation de la Direction, qui ferme aussi les sessions ; coût marginal (une vue, une page, des tests). Les nouveaux codes de secours sont nécessaires quand les dix sont épuisés (aucune question).
- **Complexité** [estimé] : 4 modules nouveaux (`two_factor.py`, `qr.py`, `views_two_factor.py`, commande), 2 modèles, 1 middleware, 1 migration, 5 gabarits nouveaux, une douzaine de fichiers retouchés : seuil franchi (8 fichiers, 2 services) → D3.
- **D3 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement (recommended) — `two_factor.py` (règles), `qr.py` (rendu), `views_two_factor.py` (pages) : le rendu du code QR reste hors du module de sécurité et se teste seul. B) Smaller arrangement — `qr.py` fondu dans `two_factor.py`, pages dans `views.py` : deux fichiers de moins, rendu et sécurité mêlés, `views.py` triple. Note: options differ in kind, not coverage — no completeness score. Pending remedies not decided here: R1–R11. Auto-decided structure → A) Original arrangement.
- **Recherche** (Aside indisponible, `NEEDS_ASIDE` ; WebSearch, contenu non fiable, cité) :
  - connexion en deux temps [Layer 1 + Layer 2] : pièges connus : autres portes de connexion (administration Django), état en attente sans durée, aucune sortie pour qui ne peut pas finir, case « appareil reconnu » qui fait du navigateur le second facteur ([django-two-factor-auth](https://django-two-factor-auth.readthedocs.io/en/1.14.0/implementing.html), [django-mfa](https://pypi.org/p/django-mfa)). Ici : une seule porte (vérifié), 10 minutes, lien « Annuler » et déconnexion permise, case non cochée par défaut avec avertissement.
  - clé dérivée de `SECRET_KEY` [Layer 2] : pratique courante (HKDF avec un libellé propre, liste `MultiFernet` : courante puis anciennes) ; pièges : changer `SECRET_KEY` sans garder l'ancienne rend les secrets illisibles (`InvalidToken`), retirer l'ancienne trop tôt aussi ; une clé dédiée éviterait ce lien ([TOM Toolkit](https://tom-toolkit.readthedocs.io/en/3.0.0/deployment/encryption.html), [django-fernet-fields](https://django-fernet-fields.readthedocs.io/), [ticket Django 35400](https://code.djangoproject.com/ticket/35400)). La clé dédiée est écartée par la consigne (aucun nouveau secret pour JP) → constats A1 et A2.
  - rejeu et usage unique sous concurrence [Layer 1] : dernière période acceptée gardée par compte, mise à jour atomique (verrou de ligne ou mise à jour conditionnelle) ; le rejeu bloqué n'empêche pas un relais d'hameçonnage ([oneuptime, 2026](https://oneuptime.com/blog/post/2026-08-29-how-to-block-reuse-of-a-totp-code-during-its-30-second-validity-window/view), [devise-two-factor](https://github.com/tinfoil/devise-two-factor/pull/43)). Conforme au plan ; hameçonnage : risque résiduel (TODO D15).
- **TODOS** : pas de `TODOS.md` ; le suivi est `docs/plans/backlog.md` (ligne d'état du lot seulement, consigne) et la section « Suites » de la spec.
- **Distribution** : aucun nouvel artefact ; même image. `cryptography` apporte un module compilé : roue `abi3` avec OpenSSL inclus, à charger par le test de fumée de l'image (`scripts/smoke_image.py`, T022).

**Reality rows**

| premise | claim | file:line receipt | verdict |
|---|---|---|---|
| P1 | Chaque requête est une transaction | `config/settings.py:123` (`"ATOMIC_REQUESTS": True`) | vrai |
| P2 | CSP sans style en ligne | `apps/core/middleware.py:5` (`style-src 'self'`) | vrai |
| P3 | Une seule porte de connexion, pas d'administration Django | `config/settings.py:73`, `apps/accounts/views.py:33` | vrai |
| P4 | Cookie d'appareil connu : liste signée `[compte, date]`, 5 comptes, chemin `/connexion/`, `Secure` selon le réglage des sessions | `apps/accounts/limits.py:40-43`, `:91-97` ; `config/settings.py:164` | vrai |
| P5 | Le changement de mot de passe imposé redirige tout sauf ses vues permises et les vues publiques | `apps/accounts/middleware.py:10`, `:56-65` | vrai |
| P6 | Le signal de connexion note l'heure de connexion et journalise `auth.login` | `apps/accounts/signals.py:29-32` | vrai |
| P7 | django-axes remet ses compteurs à zéro au succès | `config/settings.py:192` | vrai |
| P8 | Fermer les sessions = `sessions_revoked_at` | `apps/accounts/views_manage.py:135-136`, `apps/accounts/middleware.py:24-37` | vrai |
| P9 | `CreateModel` admis par le contrôle des migrations | `apps/core/migration_safety.py:81` | vrai |
| P10 | Routes publiques inventoriées | `tests/test_access_inventory.py:11` | vrai |
| P11 | Versions épinglées | `uv.lock:281-282` (cryptography 51.0.1), `:826-827` (pyotp 2.12.5), `:947-948` (reportlab 5.1.3) | vrai |
| P12 | pyotp 2.12.5 a `verify_and_get_timecode` | `/venv/…/pyotp/totp.py:113` (environnement verrouillé du lot) | vrai |
| P13 | L'encodeur QR de ReportLab expose la matrice | `/venv/…/reportlab/graphics/barcode/qrencoder.py:287`, `:312`, `:315` | vrai |
| P14 | Le journal des comptes n'est affiché nulle part | seul `interventions:journal` (`apps/interventions/urls.py:38`) | vrai |
| P15 | Redirection HTMX côté client disponible | `apps/interventions/views_field.py:24`, `:81-84` | vrai |
| P16 | Rôles du bureau : `is_office` | `apps/accounts/models.py:82` | vrai |

unverified=0

```text
REALITY: premise-table pass 16 premises with receipts, unverified=0 config/settings.py:123
REALITY: already-done pass no commit on origin/main since 2026-12-18 touching apps/accounts or 2FA (fetched 2026-12-18); open PR 26 restyles account templates (sequencing note F2) apps/accounts/views.py:14
REALITY: surface-check pass existing routes and create_account verified; pyotp verify_and_get_timecode and ReportLab QRCode verified in the locked env; new routes and commands declared specs/008-double-authentification/contracts/routes.md:8
REALITY: binding-decisions pass D-114 honored (TOTP, Direction and Bureau, 7 days, 10 codes, 30 days, Direction reset, no SMS); subcontractors F11 not built yet, rule kept in one place (F4) docs/project/decisions.md:128
REALITY: numbers pass 7 d, 10 codes, 30 d from D-114 docs/project/decisions.md:128; 10 min [estimated] specs/008-double-authentification/data-model.md:49; 11 codes in 24 h derived from 15 min x 2^(n-5) capped 24 h specs/008-double-authentification/research.md:47; recovery code entropy derived from a 30-letter alphabet and 10 letters specs/008-double-authentification/research.md:28; 2 s slow 4G cited D-042 [re-measure before gate] specs/008-double-authentification/plan.md:25
REALITY: deferred-asks pass backlog T2 asks all covered (TOTP, 7 days, technicians optional, server QR, 10 codes, 30 days, Direction reset journaled, limits, role without blank) docs/plans/backlog.md:199
REALITY: pr-count pass no ship-policy file, one PR specs/008-double-authentification/tasks.md:4
```

**Scope record** : feature answers: D2 → A) Keep (auto-decided) ; structure: A + D3 (auto-decided) ; accepted scope: US1 à US6, FR-001 à FR-024 ; pending remedies: none (R1–R11 décidés ci-dessous).

**Constats du Scope Challenge** : aucun (« No issues found ») ; corrections de faits sans changement de comportement, appliquées sans question :

- F1 `quickstart.md` (point 7) disait « le journal montre la réinitialisation » : aucun écran ne montre le journal des comptes (P14) ; le texte suit R5.
- F2 Ordre : la PR 26 (look, ouverte, fusion automatique) retouche `account_list.html`, `account_detail.html` et les formulaires des comptes : fusionner `origin/main` avant de toucher ces gabarits (T016, T018).
- F3 Le parcours de connexion reçoit un schéma (« Diagrams » ci-dessous), repris en tête de `two_factor.py`.
- F4 D-114 rend la double authentification obligatoire aussi pour les sous-traitants (F11, pas encore construit) : la règle d'obligation vit à un seul endroit (`two_factor.REQUIRED_ROLES`), F11 n'aura qu'à y ajouter son rôle.

Résultat : scope accepted as-is.

### 1. Architecture

Deux formes comparées pour le module `two_factor.py` (nouvelle surface appelée par les vues, le middleware et les commandes) :

- **A (retenue)** : un module de règles à petite surface : `state(user)`, `password_step(request, user)`, `pending_user(request)`, `check_code(user, code, kind)`, `finish_login(request, response, user, remember)`, `reminder(request)`, `past_deadline(request)`, `start_setup(user)`, `confirm_setup(request, user, code)`, `new_recovery_codes(user)`, `reset(user, actor)`, `rekey()`. Il cache les clés de session, le format des cookies, l'ordre des verrous, les limites, le journal et le chiffrement.
- **B** : « modèle épais » : `TwoFactor.verify()`, `RecoveryCode.consume()`, chiffrement dans `crypto.py`, état en attente et rappels gérés par les vues et le middleware.
- Choix A : B fait écrire les clés de session par trois modules (vues de connexion, pages, middleware) et laisse aux vues l'ordre « verrou, attente, examen, journal » ; A le cache derrière une dizaine de fonctions. Signaux d'alerte sur A : (2) fuite d'information évitée si les clés de session et la règle d'obligation ne sortent pas du module (le middleware appelle `reminder()` et `past_deadline()`) ; (5) `sessions_revoked_at` est déjà écrit par trois vues (`views_manage.py:81`, `:112`, `:135`) : `reset()` l'écrit de la même façon, sans nouvelle aide (similitude de forme seulement) ; (6) une seule réinitialisation pour la vue et la commande ; (7) aides de chiffrement privées (préfixe `_`) ; (8) la liste des routes publiques est vérifiée par l'inventaire (échec si elle diverge). Aucun signal ouvert.

Constats :

- A1 [INFORMATIONAL] (confidence: 8/10) `specs/008-double-authentification/plan.md:82` — « secret relu avec une ancienne clé : rechiffré au passage » : rien n'est prévu quand aucune clé ne lit le secret (`InvalidToken`), par exemple après un changement de `SECRET_KEY` sans garder l'ancienne : erreur 500 à chaque connexion des comptes concernés. → R1 (D4).
- A2 [INFORMATIONAL] (confidence: 7/10) `specs/008-double-authentification/plan.md:82` — le rechiffrement ne se fait qu'à la vérification d'un code ; une connexion par appareil reconnu ne déchiffre rien : on ne sait jamais quand l'ancienne clé peut être retirée. → R2 (D5).
- A3 [INFORMATIONAL] (confidence: 6/10) `specs/008-double-authentification/plan.md:53` — « une connexion en attente est notée dans la session anonyme » : la clé de session ne change qu'au code juste ; une clé de session posée à l'avance par un tiers porterait l'état en attente. Medium confidence, verify this is actually an issue (cookies `HttpOnly`, `Secure`, propres à l'hôte). → R3 (D6).
- A4 [INFORMATIONAL] (confidence: 7/10) `specs/008-double-authentification/plan.md:74` — « tout le reste renvoie vers l'activation » : une redirection 302 suivie par HTMX insère la page d'activation dans un fragment ; l'aide `HttpResponseClientRedirect` existe (`apps/interventions/views_field.py:24`). → R4 (D7).
- A5 [INFORMATIONAL] (confidence: 8/10) `specs/008-double-authentification/quickstart.md:23` — « le journal montre la réinitialisation » : le journal des comptes n'est affiché nulle part (P14) ; la Direction ne voit pas qui a réinitialisé quoi. → R5 (D8).
- A6 [INFORMATIONAL] (confidence: 8/10) `specs/008-double-authentification/plan.md:65` — « Code faux : compteur + 1 » par compte, tous appareils confondus : quelqu'un qui connaît le mot de passe peut imposer l'attente à la personne. → R10 (D13).
- A7 [INFORMATIONAL] (confidence: 9/10) `specs/008-double-authentification/plan.md:132` — « Mise en ligne automatique… » : rien sur le retour arrière ; la version précédente ignore les nouvelles tables et ne demande plus de code tant qu'elle tourne. → R11 (D14).

Dispositions : A1 accepté (R1, D4) ; A2 accepté (R2, D5) ; A3 accepté (R3, D6) ; A4 accepté (R4, D7) ; A5 accepté (R5, D8) ; A6 accepté comme risque documenté (R10, D13) ; A7 accepté (R11, D14).

### 2. Code quality

- C1 [INFORMATIONAL] (confidence: 7/10) `apps/accounts/limits.py:47-60` et `:78-97` — `known_accounts` et `remember_device` lisent et écrivent une liste signée `[compte, date]` (5 au plus, chemin `/connexion/`) ; le cookie d'appareil reconnu (`plan.md:53`, appelant proposé) a la même forme avec un autre sel et une autre durée. Grille de mise en commun : appelants réels `limits.known_accounts` (`limits.py:47`) et `limits.remember_device` (`limits.py:78`), appelant proposé (hypothèse) : lecture et écriture du cookie d'appareil reconnu ; contrat commun : lire des entrées signées valides (signature, âge, forme) et écrire la liste la plus récente d'abord ; différences gardées : sel, durée, règles de validité propres à chaque appelant ; [estimé] code retiré 15 à 20 lignes, ajouté 25 à 30 (aide), copie évitée 30 à 35 lignes : net de −20 à −25 lignes contre une seconde copie ; tests de T111 (`tests/accounts/test_login_limits.py`) gardés verts, plus des tests de l'aide ; une panne de l'aide toucherait les deux cookies (rayon d'impact : connexion). → R6 (D9).
- C2 [INFORMATIONAL] (confidence: 7/10) `specs/008-double-authentification/plan.md:62-63` — le plan ne dit pas si une saisie mal formée (lettres, longueur) compte comme un code faux, ni ce que voit la personne quand la connexion en attente a expiré. → R7 (D10).

Dispositions : C1 accepté (R6, D9) ; C2 accepté (R7, D10). Schémas : le parcours de connexion (ci-dessous « Diagrams ») va en tête de `two_factor.py` (F3).

### 3. Tests

Cadre : pytest + pytest-django (`RUNTIME:python FRAMEWORK:django`), Playwright pour l'E2E (`tests/e2e/`).

```
CODE PATHS (proposés)                                   USER FLOWS
[+] views.LimitedLoginView.form_valid (modifiée)        [+] Activation au bureau (US1)
  ├── [GAP] appli + appareil reconnu → session (T013)    ├── [GAP] [→E2E] (browser) compte créé → mot de passe → activation → codes une fois (T021)
  ├── [GAP] appli → attente + redirection (T013)         └── [GAP] rappel une fois par jour (T011)
  ├── [GAP] bureau sans appli : date fixée, journal (T011)[+] Connexion par code (US2)
  ├── [GAP] bureau, date passée → 403, journal (T011)     ├── [GAP] [→E2E] (browser) mot de passe → code → accueil (T021)
  └── [★★ TESTED] technicien → inchangé (test_login.py)  ├── [GAP] rejeu refusé (T013)
[+] two_factor.check_code                                 └── [GAP] appareil reconnu, falsifié, périmé (T013)
  ├── [GAP] attente → 429 sans examen (T006)            [+] Codes de secours (US3)
  ├── [GAP] TOTP ±1 période, rejeu (T006)                 ├── [GAP] [→E2E] (browser) une fois, réemploi refusé (T021)
  ├── [GAP] code de secours une fois, 2 envois (T006)     └── [GAP] nouveaux codes, changement de téléphone (T015)
  ├── [GAP] secret illisible → message (R1, T004)       [+] Réinitialisation (US4)
  └── [GAP] bornes de l'attente, 11 en 24 h (T006)        ├── [GAP] [→E2E] (browser) Direction → compte Bureau (T021)
[+] connexion en attente : début (nouvelle clé), durée,   └── [GAP] son propre compte refusé ; commande (T017)
    mot de passe changé, compte désactivé (T013, R3)    [+] Erreurs vues par la personne
[+] TwoFactorPolicyMiddleware : repère, rappel, date      ├── [GAP] attente expirée → message (R7, T013)
    passée, HTMX (R4, T011)                               ├── [GAP] saisie mal formée → erreur, non comptée (R7, T013)
[+] chiffrement, ancienne clé, rekey (R1, R2, T004)       └── [GAP] 429 avec l'heure de reprise (T013)
[+] qr.svg : matrice fidèle (T005)
[+] reset(user, actor), commande (T017) ; fiche : activation, dernière réinitialisation (R5, T017)
[+] liste des comptes : requêtes en nombre fixe (R9, T016) ; formulaires : rôle sans vide (T019)

COVERAGE: 1/32 paths tested (3%)  |  Code paths: 1/20  |  User flows: 0/12 — chemins nouveaux, chacun relié à une tâche de test
QUALITY: ★★★:0 ★★:1 ★:0  |  GAPS: 31 (5 E2E, 0 eval)
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

- T1 [CRITICAL] (confidence: 8/10) `apps/accounts/views.py:21-24` — `form_valid` (connexion, appareil connu de T111, adresse de retour) est réécrite (`plan.md:52-55`) : comportements existants à protéger (technicien, cookie T111, 429, `next`, remise à zéro de django-axes, connexions du bureau dans l'E2E). Règle de non-régression : contrat à fixer. → R8 (D11).
- Aucune évaluation de modèle de langage (aucun prompt touché).
- Tests rendus obsolètes : aucun.

Dispositions : T1 accepté (R8, D11). Plan de test enregistré pour `/qa` (artefact GStack du lot).

### 4. Performance

- P1 [INFORMATIONAL] (confidence: 7/10) `apps/accounts/views_manage.py:23` — la liste des comptes montrera l'état de chaque compte (FR-020) : une lecture de `two_factor` par ligne si rien n'est prévu ([estimé] une dizaine de comptes aujourd'hui ; croît avec les sous-traitants de F11). → R9 (D12).
- Autres chemins : vérification d'un code = une ligne verrouillée et au plus 10 HMAC par clé ([estimé] quelques millisecondes) ; middleware sans requête hors du rappel du jour et du délai dépassé ; code QR de version 8 calculé à chaque affichage de la page d'activation ([estimé] quelques millisecondes, page rare). Aucun cache utile.

Dispositions : P1 accepté (R9, D12).

### NOT in scope

- Clés d'accès (WebAuthn), seul second facteur résistant à l'hameçonnage : « Suites » (TODO D15).
- SMS ou courriel comme second facteur : écartés par D-114 (coût, faiblesse).
- Rôle des sous-traitants : lot F11 ; la règle d'obligation l'attend à un seul endroit (F4).
- Compteur d'essais par appareil : écarté (R10, D13).
- Date limite fixée dès la mise en ligne pour les comptes qui ne se connectent pas : la Direction voit « Pas encore demandée » et désactive les comptes inutilisés (research.md R6).
- Désactivation par la personne elle-même : la Direction réinitialise (spec, US5).
- Redirection HTMX du changement de mot de passe imposé (comportement existant) : sans objet en pratique (TODO D16).

### What already exists

Réutilisé tel quel : `LimitedLoginView` et ses limites (T111), `record()`, `access_policy`/`public_view`, `sessions_revoked_at` et `SessionPolicyMiddleware`, le signal de connexion, `HttpResponseClientRedirect`, `tests/locks.py`, l'encodeur QR de ReportLab, `django.core.signing`, `SECRET_KEY_FALLBACKS` de Django. Mis en commun : la lecture et l'écriture des listes signées des deux cookies d'appareil (R6, D9, grille en C1). Nouveau : règles de la double authentification, pages, middleware, commandes.

### Diagrams

```text
/connexion/ POST (mot de passe, limites T111 et django-axes inchangées)
   │ faux ──► page de connexion (200 ; 429 si une limite refuse)
   ▼ juste
password_step(user)
   ├─ application active ── appareil reconnu ? ── oui ──► login() ──► adresse demandée
   │                                           └─ non ──► attente (nouvelle clé de session, 10 min) ──► /connexion/code/
   ├─ bureau sans application ── date limite vide ? ──► fixée (+7 j, journal)
   │        ├─ date passée ──► 403 « demandez à la direction » (journal), aucune session
   │        └─ sinon ──► login() + repère « délai » + rappel ──► adresse demandée
   └─ technicien sans application ──► login() (comme avant)

/connexion/code/ ou /code-de-secours/ POST
   attente valable ? (10 min, compte actif, mot de passe inchangé) ── non ──► /connexion/ + message
   check_code (ligne verrouillée) : attente en cours → 429 sans examen
        mal formé → erreur, non compté │ faux → compteur, journal │ juste → compteur à 0
   juste ──► login() (nouvelle clé) + cookies (appareil connu, appareil reconnu si coché) ──► adresse demandée
```

États d'une ligne `TwoFactor` : sans application (date limite vide ou fixée) → application en attente (`pending_secret`) → active (`confirmed_at`) → [changer : nouvelle en attente, l'ancienne reste active] → active renouvelée ; réinitialisation : retour à « sans application, date vide ».

### Failure modes

| Chemin | Panne réaliste | Test ou traitement | Ce que voit la personne |
|---|---|---|---|
| Chiffrement | `SECRET_KEY` changée sans l'ancienne | R1 (message, journal), R2 (commande), runbook | message clair : demander une réinitialisation |
| Vérification | horloge du serveur décalée de plus de 30 s | tolérance ±1 période ; heure du serveur synchronisée par l'hôte | « Code faux » (visible, pas silencieux) |
| Code de secours | deux envois simultanés | verrou de ligne + mise à jour conditionnelle (T006) | un seul accepté |
| Connexion en attente | page laissée ouverte plus de 10 minutes | R7 | retour à la connexion avec un message |
| Après la date | requête HTMX d'une session du délai | R4 | page d'activation entière |
| Code QR | application qui ne lit pas le code | clé en clair et lien `otpauth://` | saisie de la clé à la main |
| Retour arrière | version précédente remise en service | R11 (runbook) | plus de code demandé jusqu'au redéploiement |

Lacunes critiques (sans test, sans traitement et silencieuses) : 0.

### Worktree parallelization strategy

Sequential implementation, no parallelization opportunity (un seul module, `apps/accounts`, plus ses tests).

## Implementation Tasks

Synthesized from this review's findings. Each task derives from a specific finding above. Run with Claude Code or Codex; checkbox as you ship. Estimations : ratio humain ÷ CC de 20 à 50 selon le type (tests ~50x, fonctionnalités ~30x).

- [ ] **T1 (P1, human: ~3h / CC: ~10min)** — connexion — Contrat de non-régression de la connexion (R8)
  - Surfaced by: Tests — T1 (`apps/accounts/views.py:21-24`)
  - Files: `tests/accounts/test_two_factor_login.py`, tests existants inchangés (T013)
  - Verify: `uv run pytest tests/accounts/` puis l'E2E complet
- [ ] **T2 (P2, human: ~1h / CC: ~5min)** — chiffrement — Secret illisible : message, journal, test (R1)
  - Surfaced by: Architecture — A1 (`plan.md:82`)
  - Files: `apps/accounts/two_factor.py`, `apps/accounts/views_two_factor.py`, `tests/accounts/test_two_factor_crypto.py` (T004)
  - Verify: test avec une clé changée sans clé de secours
- [ ] **T3 (P2, human: ~1h / CC: ~5min)** — exploitation — Commande `rekey_two_factor` et procédure du runbook (R2)
  - Surfaced by: Architecture — A2 (`plan.md:82`)
  - Files: `apps/accounts/management/commands/rekey_two_factor.py`, `tests/accounts/test_two_factor_crypto.py`, `docs/operations/runbook.md` (T004, T023)
  - Verify: test : clé changée, ancienne en secours, commande, lecture avec la seule nouvelle clé
- [ ] **T4 (P2, human: ~15min / CC: ~2min)** — connexion — Nouvelle clé de session au début de l'attente (R3)
  - Surfaced by: Architecture — A3 (`plan.md:53`)
  - Files: `apps/accounts/two_factor.py`, `tests/accounts/test_two_factor_login.py` (T012, T013)
  - Verify: la clé de session change entre le formulaire et la page du code
- [ ] **T5 (P2, human: ~30min / CC: ~3min)** — middleware — Redirection HTMX après la date limite (R4)
  - Surfaced by: Architecture — A4 (`plan.md:74`)
  - Files: `apps/accounts/middleware.py`, `tests/accounts/test_two_factor_setup.py` (T009, T011)
  - Verify: requête HTMX → en-tête `HX-Redirect`
- [ ] **T6 (P2, human: ~1h / CC: ~5min)** — comptes — Fiche : date d'activation et dernière réinitialisation (R5)
  - Surfaced by: Architecture — A5 (`quickstart.md:23`)
  - Files: `apps/accounts/views_manage.py`, `apps/accounts/templates/accounts/account_detail.html`, `tests/accounts/test_two_factor_reset.py` (T016, T017)
  - Verify: après une réinitialisation, la fiche montre la date et l'auteur
- [ ] **T7 (P2, human: ~1h / CC: ~5min)** — cookies — Aide commune des listes signées (R6)
  - Surfaced by: Code quality — C1 (`limits.py:47-60`, `:78-97`)
  - Files: `apps/accounts/limits.py`, `apps/accounts/two_factor.py`, `tests/accounts/test_login_limits.py` inchangé (T012)
  - Verify: tests de T111 verts sans retouche ; tests du cookie d'appareil reconnu
- [ ] **T8 (P2, human: ~30min / CC: ~3min)** — formulaires — Saisie mal formée non comptée ; attente expirée avec message (R7)
  - Surfaced by: Code quality — C2 (`plan.md:62-63`)
  - Files: `apps/accounts/forms.py`, `apps/accounts/views_two_factor.py`, `tests/accounts/test_two_factor_login.py` (T012, T013)
  - Verify: « abc » → erreur, compteur inchangé
- [ ] **T9 (P2, human: ~30min / CC: ~3min)** — comptes — Liste des comptes en nombre fixe de requêtes (R9)
  - Surfaced by: Performance — P1 (`views_manage.py:23`)
  - Files: `apps/accounts/views_manage.py`, `tests/accounts/test_two_factor_reset.py` (T016, T017)
  - Verify: même nombre de requêtes pour 3 et 10 comptes
- [ ] **T10 (P2, human: ~30min / CC: ~3min)** — documents — Risques acceptés : attente imposée par un détenteur du mot de passe, retour arrière (R10, R11)
  - Surfaced by: Architecture — A6, A7 (`plan.md:65`, `:132`)
  - Files: `docs/security/threat-model.md`, `docs/operations/runbook.md`, ce plan (T023)
  - Verify: relecture
- [ ] **T11 (P3, human: ~10min / CC: ~1min)** — spec — Suite « clés d'accès (WebAuthn) » (D15)
  - Surfaced by: TODOS — D15
  - Files: `specs/008-double-authentification/spec.md` (« Suites », T024)
  - Verify: relecture

_No new tasks from Outside voice (unavailable)._

## Decision ledger

Chaque décision ci-dessous : auto-decision authorized by the lot's instruction (« No clarification questions to JP », « take recommended defaults ») and the review argument (« pick the recommended option for every question yourself and record it, never ask the user »), préférence `AUTO_DECIDE`. Aucune question n'a été envoyée.

### R1: Secret illisible
Finding: A1, INFORMATIONAL, confidence 8/10, plan.md:82, reviewer Claude
Plan baseline: proposition d'origine (plan.md:82) : `MultiFernet` lit avec toutes les clés ; aucun cas « aucune clé »
Runtime evidence: unknown (code à écrire) ; `InvalidToken` est l'erreur de `cryptography` quand aucune clé ne convient
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R1 secret illisible | non traité (erreur 500), pending | refus propre : message « demandez à la direction de réinitialiser », journal `auth.2fa_failed` (« application illisible »), test | non traité |
Question D4:
D4 — Secret illisible après un changement de clé (plan.md:82) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, branche t2-double-authentification, lot T2. ELI10 : le secret de chaque téléphone est rangé chiffré ; si la clé du serveur change sans garder l'ancienne, le serveur ne peut plus le lire. Le plan ne dit pas ce qui se passe alors : une erreur technique à chaque connexion. Stakes if we pick wrong : des personnes bloquées devant une page d'erreur, sans savoir quoi faire. Recommendation: A because une personne doit toujours voir quoi faire, et le cas coûte quelques lignes. Completeness: A=10/10, B=5/10. Pros / cons: A) ✅ message clair, trace au journal ; ❌ une branche et un test de plus. B) ✅ rien à faire ; ❌ erreur 500, personne ne comprend. Net: A.
Header: Secret illisible
Options:
A) Refus propre (recommended)
Message pour demander une réinitialisation à la Direction, journal, test ; effort CC ~5 min ; aucun risque ; entretien nul.
B) Ne rien faire
Erreur 500 tant que la Direction n'a pas réinitialisé ; aucun effort.

State: approved
Actual answer: A) Refus propre — auto-decision (consigne du lot et argument de la revue), 18.12.2026
Accepted scope: traitement de `InvalidToken` dans la vérification d'un code et à l'activation d'un nouveau téléphone ; message ; journal `auth.2fa_failed` avec la valeur « application illisible » ; test (T004)
History: —

### R2: Rechiffrement de tous les secrets
Finding: A2, INFORMATIONAL, confidence 7/10, plan.md:82, reviewer Claude
Plan baseline: proposition d'origine (plan.md:82) : rechiffrement au passage seulement
Runtime evidence: unknown (code à écrire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R2 rechiffrement | au passage seulement, pending | commande `rekey_two_factor` (tous les secrets actifs et en attente ; affiche des nombres seulement) + runbook | au passage seulement + runbook « garder l'ancienne clé 90 jours » |
Question D5:
D5 — Rechiffrer tous les secrets après un changement de clé (plan.md:82) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot T2. ELI10 : après un changement de clé, chaque secret n'est rechiffré que quand la personne tape un code ; avec un appareil reconnu, ça peut ne jamais arriver. Une commande qui rechiffre tout d'un coup permet de retirer l'ancienne clé sans risque. Stakes if we pick wrong : retirer l'ancienne clé trop tôt bloque des comptes (R1). Recommendation: A because la procédure devient sûre et vérifiable, pour une commande courte. Completeness: A=10/10, B=7/10. Pros / cons: A) ✅ rotation sûre, nombres affichés ; ❌ une commande et un test de plus. B) ✅ rien à coder ; ❌ attente arbitraire, comptes oubliés. Net: A.
Header: Rechiffrement
Options:
A) Commande de rechiffrement (recommended)
`rekey_two_factor` rechiffre tous les secrets avec la clé courante et affiche des nombres ; runbook ; effort CC ~5 min.
B) Au passage seulement
Runbook : garder l'ancienne clé 90 jours ; aucun code.

State: approved
Actual answer: A) Commande de rechiffrement — auto-decision, 18.12.2026
Accepted scope: commande `rekey_two_factor` (secrets actifs et en attente ; sortie : nombres seulement), test, procédure du runbook (codes de secours : relus avec les anciennes clés tant qu'elles sont gardées ; à refaire par chacun avant leur retrait) (T004, T023)
History: —

### R3: Nouvelle clé de session au début de l'attente
Finding: A3, INFORMATIONAL, confidence 6/10, plan.md:53, reviewer Claude
Plan baseline: proposition d'origine (plan.md:53) : état en attente dans la session anonyme existante
Runtime evidence: `django.contrib.auth.login()` change la clé au code juste (comportement de Django) ; rien avant
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R3 clé de session | changée au code juste seulement, pending | changée aussi au début de l'attente (`cycle_key()`) | changée au code juste seulement |
Question D6:
D6 — Changer la clé de session au début de l'attente (plan.md:53) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot T2. ELI10 : entre le mot de passe et le code, le navigateur garde une session « en attente ». En changer la clé à ce moment empêche qu'une clé connue d'un tiers serve à cette étape. Stakes if we pick wrong : risque faible (cookies protégés), mais une étape de connexion qui garde une clé fixée d'avance. Recommendation: A because une ligne de code ferme le cas. Completeness: A=10/10, B=8/10. Pros / cons: A) ✅ aucune clé fixée à l'avance ; ❌ une ligne et un test. B) ✅ rien ; ❌ cas théorique laissé ouvert. Net: A.
Header: Clé de session
Options:
A) Changer la clé (recommended)
`cycle_key()` au début de l'attente ; test ; effort CC ~2 min.
B) Laisser
Clé changée au code juste seulement.

State: approved
Actual answer: A) Changer la clé — auto-decision, 18.12.2026
Accepted scope: `request.session.cycle_key()` au début de la connexion en attente ; test (T012, T013)
History: —

### R4: Requêtes HTMX après la date limite
Finding: A4, INFORMATIONAL, confidence 7/10, plan.md:74, reviewer Claude
Plan baseline: proposition d'origine (plan.md:74) : redirection vers l'activation
Runtime evidence: `PasswordChangeRequiredMiddleware` renvoie une 302 même pour HTMX (`apps/accounts/middleware.py:65`) ; `HttpResponseClientRedirect` existe (`apps/interventions/views_field.py:24`)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R4 redirection HTMX | 302 pour tout, pending | `HX-Redirect` pour HTMX, 302 sinon | 302 pour tout |
Question D7:
D7 — Redirection des requêtes HTMX après la date limite (plan.md:74) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot T2. ELI10 : une partie de page qui se recharge seule (HTMX) suivrait la redirection et afficherait la page d'activation dans un petit cadre. L'en-tête prévu pour HTMX ouvre la page entière. Stakes if we pick wrong : une page cassée, sans danger. Recommendation: A because l'aide existe déjà dans le projet. Completeness: A=10/10, B=7/10. Pros / cons: A) ✅ page entière, comme attendu ; ❌ deux lignes et un test. B) ✅ même code que le mot de passe imposé ; ❌ page d'activation dans un fragment. Net: A.
Header: Redirection HTMX
Options:
A) En-tête HX-Redirect (recommended)
`HttpResponseClientRedirect` pour HTMX, 302 sinon ; test ; effort CC ~3 min.
B) 302 pour tout
Comme le changement de mot de passe imposé.

State: approved
Actual answer: A) En-tête HX-Redirect — auto-decision, 18.12.2026
Accepted scope: `TwoFactorPolicyMiddleware` : `HttpResponseClientRedirect` pour une requête HTMX, 302 sinon ; test (T009, T011)
History: —

### R5: Réinitialisation visible par la Direction
Finding: A5, INFORMATIONAL, confidence 8/10, quickstart.md:23, reviewer Claude
Plan baseline: proposition d'origine : état dans la fiche et la liste (FR-020) ; journal non affiché
Runtime evidence: aucun écran du journal des comptes (P14)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R5 fiche du compte | état seulement, pending | état + date d'activation + dernière réinitialisation (date, auteur ou « commande du serveur »), lue au journal (une requête) | état seulement |
Question D8:
D8 — Montrer la dernière réinitialisation sur la fiche du compte (quickstart.md:23) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot T2. ELI10 : la réinitialisation est notée au journal, mais aucun écran ne montre ce journal pour les comptes ; la Direction ne voit donc pas qui l'a faite ni quand. Stakes if we pick wrong : une réinitialisation inattendue passerait inaperçue. Recommendation: A because une ligne sur la fiche rend la trace utile, pour une requête. Completeness: A=10/10, B=8/10. Pros / cons: A) ✅ trace visible, critère du backlog visible ; ❌ une requête sur la fiche. B) ✅ rien ; ❌ trace invisible hors de la base. Net: A.
Header: Trace visible
Options:
A) Montrer sur la fiche (recommended)
Date d'activation et dernière réinitialisation (date, auteur) ; une requête ; test ; effort CC ~5 min.
B) Journal seulement
Vérifié par les tests, invisible à l'écran.

State: approved
Actual answer: A) Montrer sur la fiche — auto-decision, 18.12.2026
Accepted scope: fiche du compte : état, date d'activation, dernière réinitialisation (date, auteur ou « commande du serveur ») lue dans `AuditEntry` ; FR-020 complété ; test (T016, T017) ; quickstart point 7 (F1)
History: —

### R6: Aide commune des cookies d'appareil
Finding: C1, INFORMATIONAL, confidence 7/10, apps/accounts/limits.py:47-60 et :78-97, reviewer Claude
Plan baseline: proposition d'origine (plan.md:53) : cookie signé propre à la double authentification
Runtime evidence: `known_accounts` et `remember_device` lisent et écrivent la même forme (`limits.py:47-60`, `:78-97`)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R6 lecture et écriture | une copie par cookie, pending | aide commune dans `limits.py` (lecture des entrées signées valides, écriture la plus récente d'abord), sel et durée par appelant | seconde copie dans `two_factor.py` |
Question D9:
D9 — Mettre en commun la lecture des cookies d'appareil (limits.py:47) <gstack-qid:plan-eng-review-code-quality>. Project/branch/task: Fildeau, lot T2. ELI10 : un cookie existant retient les comptes déjà connectés sur ce navigateur ; le nouveau retient les comptes dispensés de code. Ils ont la même forme ; une seule façon de les lire et de les écrire évite qu'un correctif n'en touche qu'un. Stakes if we pick wrong : deux copies d'un code de sécurité qui divergent. Recommendation: A because une règle de lecture, protégée par les tests existants, sans élargir les comportements. Note: options differ in kind, not coverage — no completeness score. Pros / cons: A) ✅ une façon de faire, net de −20 lignes [estimé] ; ❌ code de T111 touché. B) ✅ T111 intact ; ❌ copie à tenir à jour. Net: A.
Header: Aide commune
Options:
A) Aide commune (recommended)
Deux fonctions dans `limits.py` utilisées par les deux cookies ; tests de T111 inchangés et verts ; effort CC ~5 min.
B) Seconde copie
Lecture et écriture propres à `two_factor.py`.

State: approved
Actual answer: A) Aide commune — auto-decision, 18.12.2026
Accepted scope: `read_signed_entries` et `write_signed_entries` dans `limits.py`, utilisées par le cookie d'appareil connu et le cookie d'appareil reconnu ; `tests/accounts/test_login_limits.py` vert sans retouche ; tests du cookie d'appareil reconnu (T012, T013)
History: —

### R7: Saisie mal formée et attente expirée
Finding: C2, INFORMATIONAL, confidence 7/10, plan.md:62-63, reviewer Claude
Plan baseline: proposition d'origine (plan.md:62-63) : normalisation, sans règle pour une saisie mal formée
Runtime evidence: unknown (code à écrire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R7 saisie mal formée | non précisé, pending | erreur du formulaire, non comptée ; attente expirée : retour à la connexion avec un message | tout envoi compte comme un essai |
Question D10:
D10 — Saisie mal formée et connexion en attente expirée (plan.md:62) <gstack-qid:plan-eng-review-code-quality>. Project/branch/task: Fildeau, lot T2. ELI10 : taper « 12345 » ou une lettre n'est pas un essai de code ; le compter rapprocherait l'attente pour rien. Et une page restée ouverte trop longtemps doit dire pourquoi elle renvoie au début. Stakes if we pick wrong : attentes inutiles, retours au début incompris. Recommendation: A because seules les vraies tentatives comptent et la personne sait quoi faire. Completeness: A=10/10, B=8/10. Pros / cons: A) ✅ limites justes, message clair ; ❌ deux règles de formulaire. B) ✅ plus simple ; ❌ fautes de frappe punies. Net: A.
Header: Saisie mal formée
Options:
A) Erreur non comptée (recommended)
Erreur du formulaire sans compter l'essai ; attente expirée → connexion avec un message ; tests ; effort CC ~3 min.
B) Tout compte
Chaque envoi est un essai.

State: approved
Actual answer: A) Erreur non comptée — auto-decision, 18.12.2026
Accepted scope: formulaires : code de l'application = 6 chiffres après retrait des espaces, code de secours = 10 caractères de l'alphabet après retrait des tirets et espaces, sinon erreur non comptée ; attente expirée ou invalide → `/connexion/` avec un message ; tests (T012, T013)
History: —

### R8: Contrat de non-régression de la connexion
Finding: T1, CRITICAL, confidence 8/10, apps/accounts/views.py:21-24, reviewer Claude
Plan baseline: proposition d'origine (plan.md:52-55) : `form_valid` réécrite
Runtime evidence: `form_valid` appelle `super().form_valid` puis `limits.remember_device` (`views.py:21-24`) ; tests existants dans `tests/accounts/test_login.py`, `test_login_limits.py`, `test_sessions.py`, `test_auth.py` ; connexions par formulaire dans l'E2E
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R8 contrat | aucun contrat écrit, pending | (1) tests existants verts sans retouche ; (2) nouveaux tests : technicien sans application = même redirection, cookie T111, aucune ligne `TwoFactor` ; bureau pendant le délai = adresse demandée + rappel ; application active = aucune session, cookie T111 seulement après le code ; 429 inchangé ; (3) E2E complet vert | tests existants seulement |
Question D11:
D11 — Non-régression de la connexion (views.py:21) <gstack-qid:plan-eng-review-test-gap>. Project/branch/task: Fildeau, lot T2. ELI10 : la page de connexion change pour tout le monde ; il faut écrire ce qui ne doit pas changer (techniciens, limites, appareil connu, adresse de retour) et le vérifier. Stakes if we pick wrong : une régression de connexion vue par toute l'équipe. Recommendation: A because la règle de non-régression l'exige et le coût est faible. Completeness: A=10/10, B=6/10. Pros / cons: A) ✅ comportements gardés prouvés, changements voulus testés ; ❌ quelques tests de plus. B) ✅ moins de travail ; ❌ seuls les comportements déjà testés sont protégés. Net: A.
Header: Non-régression
Options:
A) Contrat complet (recommended)
Tests existants verts sans retouche, nouveaux tests des comportements gardés et changés, E2E complet vert ; effort CC ~10 min.
B) Tests existants seulement
Aucune assertion nouvelle sur les comportements gardés.

State: approved
Actual answer: A) Contrat complet — auto-decision, 18.12.2026
Accepted scope: contrat (1) à (3) de la grille (T013, T021)
History: —

### R9: Liste des comptes en nombre fixe de requêtes
Finding: P1, INFORMATIONAL, confidence 7/10, apps/accounts/views_manage.py:23, reviewer Claude
Plan baseline: proposition d'origine : état dans la liste (FR-020), sans précision de lecture
Runtime evidence: `account_list` (`views_manage.py:23`) ; nombre de comptes [estimé] une dizaine
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R9 lectures | une par ligne possible, pending | `select_related("two_factor")` + test du nombre de requêtes (3 et 10 comptes) | rien |
Question D12:
D12 — Lire l'état de tous les comptes en une fois (views_manage.py:23) <gstack-qid:plan-eng-review-perf>. Project/branch/task: Fildeau, lot T2. ELI10 : la liste des comptes affichera l'état de chacun ; lu ligne par ligne, chaque compte de plus ajoute une lecture. Une jointure le lit en une fois. Stakes if we pick wrong : liste plus lente quand les comptes augmentent (sous-traitants). Recommendation: A because une jointure et un test suffisent. Completeness: A=10/10, B=7/10. Pros / cons: A) ✅ coût fixe, protégé par un test ; ❌ un test de plus. B) ✅ rien ; ❌ lecture par ligne. Net: A.
Header: Lecture groupée
Options:
A) Jointure et test (recommended)
`select_related("two_factor")`, test du nombre de requêtes ; effort CC ~3 min.
B) Rien
Lecture par ligne.

State: approved
Actual answer: A) Jointure et test — auto-decision, 18.12.2026
Accepted scope: `select_related("two_factor")` dans la liste ; test du nombre de requêtes identique pour 3 et 10 comptes (T016, T017)
History: —

### R10: Attente imposée par un détenteur du mot de passe
Finding: A6, INFORMATIONAL, confidence 8/10, plan.md:65, reviewer Claude
Plan baseline: proposition d'origine (plan.md:65) : compteur par compte, tous appareils
Runtime evidence: unknown (code à écrire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R10 compteur | par compte, risque non écrit, pending | par compte ; risque accepté et écrit (modèle de menaces) ; journal `auth.2fa_failed` ; la réinitialisation remet le compteur à zéro ; changer le mot de passe | compteur par appareil en plus |
Question D13:
D13 — Quelqu'un qui connaît le mot de passe peut faire attendre la personne (plan.md:65) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot T2. ELI10 : le compteur de codes faux est commun à tous les appareils, pour bloquer une attaque répartie. Mais un voleur du mot de passe peut s'en servir pour imposer une attente à la vraie personne. Il a alors le mot de passe : il faut le changer de toute façon. Stakes if we pick wrong : B affaiblirait la limite contre une attaque depuis plusieurs appareils. Recommendation: A because la limite par compte protège le plus important, et le cas se règle par la Direction (réinitialisation, nouveau mot de passe). Note: options differ in kind, not coverage — no completeness score. Pros / cons: A) ✅ limite forte, risque écrit, issue connue ; ❌ attente possible pour la personne. B) ✅ la personne passe plus vite ; ❌ limite contournable, plus de code. Net: A.
Header: Compteur partagé
Options:
A) Accepter et écrire (recommended)
Compteur par compte ; risque au modèle de menaces ; issue : réinitialisation et nouveau mot de passe ; aucun code de plus.
B) Compteur par appareil
Un compteur de plus par navigateur.

State: approved
Actual answer: A) Accepter et écrire — auto-decision, 18.12.2026
Accepted scope: risque résiduel au modèle de menaces et dans ce plan ; aucun code de plus (T023)
History: —

### R11: Retour arrière
Finding: A7, INFORMATIONAL, confidence 9/10, plan.md:132, reviewer Claude
Plan baseline: proposition d'origine (plan.md:130-134) : rien sur le retour arrière
Runtime evidence: la version en service n'a ni les tables ni les vues (`apps/accounts/views.py:14-33`)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R11 retour arrière | non écrit, pending | écrit au plan et au runbook : codes plus demandés tant que l'ancienne version tourne, tables gardées, tout revient au redéploiement | rien |
Question D14:
D14 — Écrire l'effet d'un retour arrière (plan.md:132) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot T2. ELI10 : si l'on revient à la version d'avant, elle ne connaît pas la double authentification : les connexions ne demandent plus de code jusqu'au redéploiement. Les tables restent, rien n'est perdu. Stakes if we pick wrong : une protection levée sans que personne le sache. Recommendation: A because une phrase au runbook suffit. Completeness: A=10/10, B=6/10. Pros / cons: A) ✅ effet connu de qui revient en arrière ; ❌ rien. B) ✅ rien ; ❌ surprise. Net: A.
Header: Retour arrière
Options:
A) Écrire l'effet (recommended)
Plan (« Rollout ») et runbook ; aucun code.
B) Rien
Effet non écrit.

State: approved
Actual answer: A) Écrire l'effet — auto-decision, 18.12.2026
Accepted scope: phrase au « Rollout » de ce plan et au runbook (« Revenir à la version précédente ») (T023)
History: —

### TODO D15: Clés d'accès (WebAuthn)
What : un second facteur résistant à l'hameçonnage (clé d'accès du téléphone ou de l'ordinateur). Why : un code TOTP peut être relayé par un faux site. Pros : protection la plus forte, pas de code à taper. Cons : bibliothèque et parcours de plus, appareils compatibles. Context : la double authentification par code est en place (lot T2) ; à reprendre après la production si le risque d'hameçonnage le justifie. Depends on : T2.
Options : A) Add (« Suites » de la spec ; le projet n'a pas de `TODOS.md`) (recommended) ; B) Skip ; C) Build now.
Actual answer: A — auto-decision, 18.12.2026.

### TODO D16: Redirection HTMX du changement de mot de passe imposé
What : renvoyer `HX-Redirect` dans `PasswordChangeRequiredMiddleware` (`apps/accounts/middleware.py:65`). Why : même cas que R4. Pros : cohérence. Cons : comportement existant, hors du lot. Context : le drapeau n'est posé que par la Direction, qui ferme les sessions en même temps (`views_manage.py:112-113`), ou à la création d'un compte : aucune session ouverte ne peut le rencontrer. Depends on : —.
Options : A) Add ; B) Skip (sans objet en pratique) (recommended) ; C) Build now.
Actual answer: B — auto-decision, 18.12.2026.

Approval readiness: PASS — R1 (D4, A), R2 (D5, A), R3 (D6, A), R4 (D7, A), R5 (D8, A), R6 (D9, A), R7 (D10, A), R8 (D11, A), R9 (D12, A), R10 (D13, A), R11 (D14, A) ; TODO D15 (A), D16 (B) ; sélecteurs D1 (B), D2 (A), D3 (A) ; toutes des décisions automatiques autorisées par la consigne du lot (18.12.2026).

## Completion summary (revue technique du 18.12.2026)

- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 7 issues found (A1 à A7)
- Code Quality Review: 2 issues found (C1, C2)
- Test Review: diagram produced, 1 gaps identified (T1, contrat de non-régression ; chaque chemin nouveau relié à une tâche de test)
- Performance Review: 1 issues found (P1)
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 2 items proposed to user (D15 ajouté aux « Suites », D16 écarté ; décisions automatiques)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex (CLI non installée) → relecteur natif de secours (sous-agent Plan), unavailable (aucun rapport complet en cinq minutes ; arrêté)
- Parallelization: 1 lanes, 0 parallel / 1 sequential
- Lake Score: 9/9 = answers picking a 10/10 option / answers scored for Completeness (D4, D5, D6, D7, D8, D10, D11, D12, D14 ; D2, D3, D9, D13 : options de nature différente, non notées)

### Unresolved decisions

Unresolved decisions that may bite you later: none.

### Suppressed findings

- `apps/accounts/views.py:21` — l'étape du mot de passe révèle qu'il est juste (passage à la page du code) : inhérent à toute connexion en deux temps ; les limites du mot de passe restent devant ; confiance 3/10, non retenu.
- `specs/008-double-authentification/research.md` (R6) — une date limite fixée dès la mise en ligne pour tous les comptes du bureau couvrirait aussi ceux qui ne se connectent pas ; écarté (requête à chaque page ou tâche planifiée ; la Direction voit l'état) ; confiance 4/10.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | `codex-plan-review` (codex → native Plan subagent fallback, plan-review) | Independent 2nd opinion | 1 | unavailable | no complete report within five minutes (18.12.2026); no findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 11 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex (CLI non installée) → relecteur natif de secours (sous-agent Plan), phase plan-review, unavailable (minuterie de cinq minutes finie la première, agent arrêté, aucun rapport complet) ; aucun constat extérieur ; aucune couverture extérieure revendiquée.
- **CROSS-MODEL:** sans objet — aucune revue extérieure terminée.
- **VERDICT:** aucune revue CLEAR — Eng Review ISSUES OPEN (11 constats, tous traduits en décisions approuvées R1 à R11 et en tâches T1 à T11 ; 0 décision ouverte, 0 lacune critique) ; eng review required

NO UNRESOLVED DECISIONS
