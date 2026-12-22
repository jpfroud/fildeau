# Tasks: bexio — brouillons de factures, état des factures, devis et acomptes

**Input**: Design documents from `specs/022-bexio/` (spec clarifiée, D-380 à D-384 ; plan avec sa revue technique GStack, RV0 à RV7 ; research R1 à R12 et hypothèses H-01 à H-12 ; data-model ; contracts/routes.md ; contracts/bexio-api.md ; quickstart)
**Prerequisites**: plan.md, spec.md ; branche `f13-bexio` partie de `ab7d1ce` ; plan revu (`468ba57`) ; `main` à fusionner juste avant la livraison (passe d'affichage de `site.css` par une autre session)

**Tests**: demandés (constitution IV, FR-062, critères du backlog F13).

- Chaque tranche écrit ses tests avec le code, vus en échec d'abord, en particulier pour :
  - les droits négatifs : technicien et sous-traitant en 403 sur chaque adresse du lot, activé ou non, et aucun élément bexio sur leurs pages ; Bureau en 403 sur l'onglet de Paramètres ;
  - la désactivation : sans secrets, chaque adresse en 404 après le contrôle du rôle ; les pages existantes restent identiques (même HTML utile) ; le nombre de requêtes est épinglé (0 de plus sans activation ; 3 au plus une fois activé, relié ou non : revue N1, corrigée par l'analyse I1) ;
  - l'idempotence des brouillons : deux clics, deux personnes, réponse perdue, ligne abandonnée ;
  - les pannes : lent, injoignable, 503 et maintenance, 429 (pause commune), 401 et jeton retiré, contact introuvable ou en double ;
  - les passages système à « Facturée » (interventions et chantiers, RV2) et la référence saisie à la main, jamais écrasée.
- Canari : de faux jetons reconnaissables sont cherchés dans les pages, les messages, le journal, les journaux techniques et les erreurs (TM-090, FR-053).
- Aucun essai ne joint le réseau : une garde automatique fait échouer toute connexion réelle (R11) ; chaque demande au faux est comparée à [contracts/bexio-api.md](contracts/bexio-api.md).
- Migration : la seule nouvelle est `apps/bexio/migrations/0001_initial.py` ; `makemigrations --check` ne trouve rien d'autre.
- E2E au bureau et au téléphone, avec axe et le pire cas fixe à 320 px ; la connexion est rejouée dans Chromium (RV1).

**Organization**: mise en place, fondations, puis une phase par user story.

- Les P1 dans l'ordre de leurs dépendances :
  - US1 (connexion) ;
  - US3 (contacts) avant US2, car un brouillon vise un contact relié ;
  - US2 (brouillon d'une intervention) ;
  - US4 (relecture) ;
  - US8 (pannes) en dernier des P1, éprouvée sur les gestes des stories précédentes ; le client et la pause commune sont dans les fondations.
- Puis US5 (P2), US6 et US7 (P3), puis finitions et livraison.
- Les tâches T1 à T10 de la revue technique (`plan.md`, « Implementation Tasks ») sont reprises ici ; chacune cite sa tâche d'origine et sa décision (RV0 à RV7, A3, N1).

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut avancer en parallèle (fichiers différents, sans dépendance)
- **[Story]** : US1 à US8 de la spec

## Phase 1: Setup

- [X] T001 Relire le code touché :
  - `apps/core` : `middleware.py` (`content_security_policy`, `setdefault`), `sections.py` (`Tab`, onglets de Paramètres), `policies.py`, `audit.py` ;
  - `apps/accounts/two_factor.py` (`_TOTP_INFO`, `_derive`, `_fernets`, `_encrypt`, `_decrypt`, `Unreadable`) ;
  - `apps/interventions` : `extensions.py` (registres), `billing.py` (`apply`, `check_office`), `views_billing.py` (`to_invoice`, `ACTIONS`, `journal_row`), gabarit d'« À facturer » ;
  - `apps/worksites` : `boxes.py`, `services.py` (`set_invoice`), `views.py` (« Nouveau chantier »), `models.py` (contrainte `worksites_worksite_invoice_complete`, `Deposit`, référence du devis) ;
  - `apps/directory/history.py` et le gabarit de la fiche d'un demandeur ;
  - `apps/fleet/geocoding.py` (transport unique, faux transport, garde réseau des essais) et `apps/fleet/views.py` (`MAP_POLICY`) ;
  - `config/settings.py` (secrets facultatifs, refus de `DJANGO_DEBUG` sur un environnement protégé) ;
  - serveur : `deploy/compose.yaml` (`trackers.env`), `deploy/bin/fildeau.py` (`PREPROD_COMMANDS`, `PRODUCTION_ONLY`, `recurring-requests`, `app_command`), `deploy/systemd/`, `deploy/server/bootstrap.sh` ;
  - tests : `tests/conftest.py`, `tests/test_boundaries.py`, `tests/test_access_inventory.py`, `tests/core/test_shell.py`, essais de la double authentification et de la politique de contenu, `tests/interventions/` (facturation, libellés du journal), `tests/worksites/`, `tests/ops/`.
- [X] T002 Kit local `.local/recette-look/outils-f13/` dans la copie `fildeau`, hors Git (port 8807, conteneurs `fildeau-f13-*`) :
  - adapter `look.sh` (planches `planches-f13`) et `capture.py` ;
  - conteneur du faux bexio : petit serveur HTTP qui sert `tests/bexio_fake.py` de la copie `fildeau-f13` ;
  - l'application du kit reçoit `BEXIO_KIT_ORIGIN`, `BEXIO_KIT_BROWSER_ORIGIN` et des identifiants d'application visiblement factices ;
  - README du kit ; `specs/022-bexio/quickstart.md` le nomme.
- [X] T003 Créer l'app `apps/bexio` : `__init__.py`, `apps.py` (`BexioConfig`), `urls.py` (espace de noms `bexio`), `templates/bexio/` ; l'inscrire dans `INSTALLED_APPS` (`config/settings.py`) et brancher ses adresses dans `config/urls.py`.
- [X] T004 Réglages dans `config/settings.py` (research.md R2, R11), essais d'abord dans `tests/bexio/test_settings.py` :
  - `BEXIO_CLIENT_ID` et `BEXIO_CLIENT_SECRET` lus dans l'environnement ;
  - `BEXIO_ENABLED` vrai seulement si les deux sont présents ;
  - `BEXIO_KIT_ORIGIN` et `BEXIO_KIT_BROWSER_ORIGIN` refusés au démarrage quand `FILDEAU_DATA_PROTECTED=1`, comme `DJANGO_DEBUG`.
- [X] T005 [P] `deploy/compose.yaml` : `env_file` `${FILDEAU_ROOT:-/srv/fildeau}/config/bexio.env` avec `required: false` pour chaque service de l'application, comme `trackers.env` ; essai de `tests/ops/` sur la présence et le caractère facultatif de la ligne.

---

## Phase 2: Foundational (bloque toutes les stories)

- [X] T006 [P] Essais d'abord dans `tests/core/test_sealing.py` (tâche T4 de la revue, RV6), écrits avec le code d'aujourd'hui :
  - un secret de double authentification chiffré par le code actuel (texte chiffré épinglé dans l'essai, clé fictive fixe) doit se relire après le changement ;
  - `seal` puis `unseal` rend le texte ;
  - une clé de repli rend `stale` vrai ;
  - un texte abîmé lève `Unreadable` ;
  - deux étiquettes différentes ne se lisent pas l'une l'autre.
- [X] T007 `apps/core/sealing.py` : `seal(label, text)`, `unseal(label, token)` qui rend `(text, stale)`, `Unreadable`, dérivation HKDF de `SECRET_KEY` et `SECRET_KEY_FALLBACKS` ; `apps/accounts/two_factor.py` s'appuie dessus avec `_TOTP_INFO` inchangée (RV6) ; T006 et les essais existants de la double authentification passent sans changement.
- [X] T008 [P] `content_security_policy(form_targets=…)` dans `apps/core/middleware.py` (tâche T1 de la revue, RV1), essais d'abord dans le fichier d'essais existant de la politique de contenu (`tests/core/`) : sans argument, l'en-tête reste identique octet pour octet ; avec une origine, seule `form-action` s'élargit.
- [X] T009 Modèles `apps/bexio/models.py` et migration `apps/bexio/migrations/0001_initial.py`, d'après data-model.md :
  - `Connection.singleton`, `Connection.state`, `Connection.company_id`, `Connection.company_name`, `Connection.bexio_user_id`, `Connection.connected_by`, `Connection.connected_at`, `Connection.access_token`, `Connection.refresh_token`, `Connection.access_expires_at`, `Connection.scopes`, `Connection.paused_until`, `Connection.last_success_at`, `Connection.last_sync_at`, `Connection.last_problem_at`, `Connection.last_problem`, `Connection.labour_article_id`, `Connection.labour_article_code`, `Connection.labour_article_name` ;
  - `ContactLink.requester`, `ContactLink.company_id`, `ContactLink.contact_id`, `ContactLink.contact_nr`, `ContactLink.contact_name`, `ContactLink.linked_by`, `ContactLink.linked_at` ;
  - `Draft.intervention`, `Draft.worksite`, `Draft.attempt`, `Draft.api_reference`, `Draft.company_id`, `Draft.state`, `Draft.claimed_until`, `Draft.bexio_id`, `Draft.document_nr`, `Draft.contact_id`, `Draft.prepared_by`, `Draft.prepared_at`, `Draft.sent`, `Draft.bexio_status`, `Draft.read_at`, `Draft.invoiced_at`, `Draft.problem`, avec la contrainte « exactement un des deux » et l'unique partielle des lignes ouvertes ;
  - `DepositCheck.deposit`, `DepositCheck.company_id`, `DepositCheck.outcome`, `DepositCheck.bexio_id`, `DepositCheck.amount_read`, `DepositCheck.paid_on`, `DepositCheck.read_at` ;
  - essais des contraintes dans `tests/bexio/test_models.py` ; `makemigrations --check` propre ; aucune autre app ne change.
- [X] T010 [P] Faux bexio `tests/bexio_fake.py` (research.md R11 ; contrat [contracts/bexio-api.md](contracts/bexio-api.md)) :
  - jeton, utilisateur, entreprise, contacts, factures (états 7, 8, 9, 16, 19, 31 ; recherche par `api_reference`), devis, articles, paiements, révocation ; registre des demandes reçues ;
  - modes : lent, en panne, maintenance (503), 429 avec `Retry-After`, 401, réponse perdue après une création ;
  - fixture `bexio_fake` dans `tests/conftest.py`, qui le met à la place de `apps.bexio.client.transport`, et garde automatique qui fait échouer toute connexion réelle (comme la géolocalisation) ;
  - `tests/bexio/test_contract.py` compare chaque demande reçue (méthode, chemin, en-têtes, champs) au contrat.
- [X] T011 Client `apps/bexio/client.py` (research.md R6, D-389), essais d'abord dans `tests/bexio/test_client.py` :
  - `transport(method, url, *, headers, body, timeout)`, seul accès au réseau (HTTPS par `http.client`, 10 s par appel, réponse lue jusqu'à 1 Mio) ;
  - adresses de bexio fixées dans le code ; seul remplacement : `BEXIO_KIT_ORIGIN` ;
  - `Deadline` (15 s par geste) ; sortes d'erreurs de R6, avec des messages en français tirés d'une table du code, jamais du texte de bexio ;
  - un seul nouvel essai après un 401 renouvelé ; respect de la pause commune, gardée par `connection.py` ;
  - essais : délais, tailles, `ssl.SSLError` et `TimeoutError`, aucun texte de bexio dans un message.
- [X] T012 Jetons dans `apps/bexio/connection.py`, seul à écrire `Connection` (tâches T6 et T10 de la revue, RV0 et RV4 ; research.md R4 à R6), essais d'abord dans `tests/bexio/test_tokens.py` :
  - `current(request)` : une seule lecture de la connexion par requête, mémorisée sur la requête ;
  - `Connection.access_token` et `Connection.refresh_token` scellés par `core.sealing` (étiquette propre), relus avec les clés de repli ; illisibles → état « à renouveler » (`Connection.state`) ;
  - renouvellement 60 s avant `Connection.access_expires_at`, sous verrou de ligne dans sa propre transaction ; la ligne est relue après le verrou ; si elle est alors absente ou « à renouveler », le geste s'arrête avec le message de reconnexion (checklist CHK016) ;
  - une réponse sans nouveau jeton de rafraîchissement garde l'ancien (RV4) ;
  - `invalid_grant` → « à renouveler », journal `bexio.renew` (système) ;
  - pause après un 429 (`Connection.paused_until`) ; `Connection.last_success_at`, `Connection.last_problem_at` et `Connection.last_problem` tenus à jour ;
  - essais : deux processus en même temps ne renouvellent qu'une fois ; réponse sans `refresh_token` ; clé de repli ; canari.
- [X] T013 Droits communs dans `apps/bexio/views.py` (research.md R2, R5) :
  - décorateur : politique déclarée (`access_policy` : Direction pour l'onglet, `office` pour le reste) ; 404 sans activation, après le contrôle du rôle ; vue hors de la transaction de la requête (`non_atomic_requests`) ;
  - `tests/bexio/test_access.py` énumère toutes les adresses `bexio:*` depuis le résolveur : technicien et sous-traitant en 403 partout, activé ou non ; échec si une adresse n'a pas de politique ; ainsi chaque nouvelle adresse est couverte d'office ;
  - `tests/test_access_inventory.py` mis à jour.
- [X] T014 [P] Frontières dans `tests/test_boundaries.py` (D-385, research.md R1 ; tâche T10 de la revue, RV0) :
  - `apps/bexio` en haut, aucune app ne l'importe ; liens nommés `BEXIO_LINKS` ;
  - seul `apps/bexio/sync.py` appelle `billing.invoice_by_system` et `worksites.services.invoice_by_system` ;
  - seul `apps/bexio/connection.py` écrit `Connection` ;
  - seul `apps/bexio/client.py` ouvre une connexion réseau.
- [X] T015 [P] Registres muets (tâches T3 et T9 de la revue, RV7 et N1), essais d'abord dans `tests/bexio/test_disabled.py` :
  - registres nouveaux dans les apps du dessous :
    - `interventions.extensions` : `register_invoice_notes`, `register_invoice_header` ;
    - `worksites.boxes` : `register_invoice_notes`, `register_deposit_notes`, `register_creation_block` ;
    - `directory.history` : `register_requester` ;
  - sans inscription, les pages restent identiques ;
  - `apps/bexio/notes.py` : garde commune qui rend « rien » sans activation (aucune requête) et lit la connexion une fois par requête ; sans connexion ou « à renouveler », seuls les liens et numéros déjà là restent visibles, sans action (US1, scénario 4) ;
  - essais :
    - chaque adresse du lot en 404 sans secrets, même avec une connexion gardée en base (secrets retirés : cas limite de la spec) ;
    - « À facturer », fiche d'un demandeur, « Nouveau chantier », fiche d'un chantier et Paramètres identiques (même HTML utile) ;
    - nombre de requêtes épinglé : 0 de plus sans activation.
- [X] T016 Onglet soumis à un réglage dans `apps/core/sections.py` (`Tab(..., setting="BEXIO_ENABLED")`) : l'onglet « bexio » de Paramètres est absent sans activation ; `tests/core/test_shell.py` : menus et onglets inchangés sans activation (RV7).
- [X] T017 [P] Libellés du journal dans `ACTIONS` de `apps/interventions/views_billing.py` : `bexio.connect`, `bexio.disconnect`, `bexio.renew`, `bexio.article`, `bexio.contact_link`, `bexio.contact_unlink`, `bexio.contact_create`, `bexio.draft`, `bexio.invoiced` (data-model.md, « Journal ») ; un essai échoue si une action `bexio.*` écrite dans le code n'a pas de libellé.

**Checkpoint** : fondations prêtes ; sans secrets, rien ne change (T015, T016) ; les stories peuvent commencer.

---

## Phase 3: User Story 1 - La Direction relie le compte bexio de l'entreprise (P1) 🎯 MVP

**Goal** : la Direction relie le compte bexio, voit l'état de la connexion, choisit l'article de main-d'œuvre et peut déconnecter (FR-002 à FR-008, FR-060).

**Independent Test** : contre le faux, relier puis refuser chez bexio, avec un `state` faux, expiré ou d'un autre compte, et des droits incomplets ; jetons chiffrés en base ; « Déconnecter » efface la ligne et plus aucune demande ne part ; le Bureau reçoit 403.

### Tests for User Story 1

- [X] T018 [P] [US1] Essais dans `tests/bexio/test_connect.py` :
  - « Relier bexio » : 302 vers la page d'autorisation du faux avec `client_id`, `redirect_uri`, `scope`, `state` et `code_challenge` (S256) ;
  - retour réussi : `Connection.company_id`, `Connection.company_name`, `Connection.bexio_user_id`, `Connection.scopes`, `Connection.connected_by`, `Connection.connected_at` relus (data-model.md) ;
  - retours refusés, sans rien garder : `error=`, `state` faux (comparaison en temps constant), expiré (10 minutes), déjà servi, d'un autre compte, droits incomplets, échange du code en panne ;
  - canari des jetons ; Direction seule (Bureau 403).
- [X] T019 [P] [US1] Essais de la politique de contenu de l'onglet (tâche T1 de la revue, RV1) : en-tête exact de `bexio:settings` (`form-action 'self'` plus l'origine d'autorisation, ou l'origine navigateur du faux au kit) ; toutes les autres pages inchangées.

### Implementation for User Story 1

- [X] T020 [US1] Autorisation dans `apps/bexio/connection.py` (research.md R3, R4) :
  - `start(request)` : session avec `state` de 32 octets, vérificateur PKCE, adresse de retour, compte et heure (10 minutes, un seul usage) ;
  - `finish(request)` : contrôles, échange du code par POST, droits accordés comparés aux droits demandés, `/3.0/users/me` et `/2.0/company_profile`, ligne créée ou remplacée (`Connection.state`, `Connection.company_id`, `Connection.company_name`, `Connection.bexio_user_id`, `Connection.scopes`, `Connection.connected_by`, `Connection.connected_at`), journal `bexio.connect` avec l'entreprise reliée ;
  - `disconnect(actor)` : révocation essayée (5 s, H-08), ligne effacée quoi qu'il arrive, journal `bexio.disconnect`.
- [X] T021 [US1] Vues `bexio:settings`, `bexio:connect`, `bexio:callback` et `bexio:disconnect` ([contracts/routes.md](contracts/routes.md)) dans `apps/bexio/views.py` et `apps/bexio/urls.py` :
  - l'onglet emploie `content_security_policy(form_targets=…)` (RV1) ;
  - gabarit `apps/bexio/templates/bexio/settings.html` : non relié (droits demandés en français, « Relier bexio »), relié (compte, par qui, depuis quand, dernière relecture réussie, dernier problème), à renouveler ; « Déconnecter » avec confirmation.
- [X] T022 [US1] Article de main-d'œuvre (FR-008) :
  - `bexio:articles` : fragment HTMX, 20 articles au plus ;
  - `bexio:article` : identifiant relu dans bexio avant d'être gardé (`Connection.labour_article_id`, `Connection.labour_article_code`, `Connection.labour_article_name`) ; journal `bexio.article` ;
  - essais dans `tests/bexio/test_connect.py`.
- [X] T023 [US1] E2E de la connexion dans `tests/e2e/test_bexio.py`, dans Chromium, contre le faux servi par un petit serveur local lancé par la fixture : « Relier bexio » arrive sur la page d'autorisation du faux sans refus de la politique de contenu dans la console, puis l'onglet montre « Relié » (RV1).

**Checkpoint** : US1 utilisable seule (onglet, connexion, article, déconnexion).

---

## Phase 4: User Story 3 - Relier le répertoire aux contacts bexio (P1)

**Goal** : le Bureau et la Direction relient une fiche de demandeur à un contact bexio existant, ou le créent dans bexio, sans aucun choix automatique ambigu (FR-010 à FR-013).

**Independent Test** : contre le faux, zéro, un ou plusieurs résultats et des homonymes signalés ; lien seulement après un choix ; création pré-remplie ; lien changé ou défait au journal ; contact disparu signalé.

### Tests for User Story 3

- [X] T024 [P] [US3] Essais dans `tests/bexio/test_contacts.py` :
  - recherche : zéro, un ou plusieurs résultats, 20 au plus, homonymes signalés ;
  - lien seulement après un choix explicite (contact relu par son identifiant) ;
  - création : formulaire pré-rempli (type d'après la sorte du demandeur), homonymes cherchés d'abord ;
  - lien changé ou défait, journal avec l'ancien et le nouveau numéro ;
  - contact disparu dans bexio ; lien d'une autre entreprise bexio ignoré (`ContactLink.company_id`) ;
  - Bureau et Direction seulement.

### Implementation for User Story 3

- [X] T025 [US3] `apps/bexio/contacts.py` :
  - recherche ;
  - lien (`ContactLink.requester`, `ContactLink.company_id`, `ContactLink.contact_id`, `ContactLink.contact_nr`, `ContactLink.contact_name`, `ContactLink.linked_by`, `ContactLink.linked_at`, d'après data-model.md ; journal `bexio.contact_link`) ;
  - création (journal `bexio.contact_create`) ;
  - retrait (journal `bexio.contact_unlink`).
- [X] T026 [US3] Vues, formulaires et gabarits `bexio:contact_search`, `bexio:contact_link`, `bexio:contact_unlink` et `bexio:contact_create` (`apps/bexio/views.py`, `apps/bexio/forms.py`, `apps/bexio/templates/bexio/contact_*.html`), avec l'aide et les erreurs sous les champs.
- [X] T027 [US3] Encadré « Contact bexio » de la fiche d'un demandeur : `directory.history.register_requester` inscrit depuis `apps/bexio/notes.py` et `BexioConfig.ready` (`apps/bexio/apps.py`) ; rien sans activation ; sans connexion ou « à renouveler », le lien déjà là reste visible, sans « Changer » ni « Défaire le lien » (US1, scénario 4).

**Checkpoint** : US1 et US3 utilisables ; un demandeur peut être relié.

---

## Phase 5: User Story 2 - Le bureau prépare la facture d'une intervention dans bexio (P1)

**Goal** : depuis « À facturer », un brouillon de facture d'une intervention terminée est créé dans bexio, avec les bonnes lignes et le bon contact, jamais deux fois (FR-020, FR-021, FR-023 à FR-027).

**Independent Test** : contre le faux, le brouillon reçu porte le contact relié, le rappel, les heures facturables sur l'article de main-d'œuvre et le matériel en texte, sans aucun prix venant de Fildeau ; deux clics, deux personnes ou une réponse perdue ne créent qu'un brouillon ; la ligne d'« À facturer » montre le numéro.

### Tests for User Story 2

- [X] T028 [P] [US2] Essais d'une intervention dans `tests/bexio/test_drafts.py` :
  - lignes reçues par le faux : contact relié au destinataire de la facture, rappel, heures facturables au centième sur l'article de main-d'œuvre, matériel en lignes de texte, aucun prix venant de Fildeau ;
  - limites : textes coupés à 1 000 caractères (H-11) ; au-delà de 150 lignes, le reste du matériel en une seule ligne (R8) ;
  - refus clairs : pas de contact relié, pas d'article alors qu'il y a des heures (FR-008), article supprimé ou désactivé dans bexio (message qui renvoie la Direction à l'onglet), intervention pas « Terminée » ;
  - ni heure ni matériel : brouillon avec la seule ligne de rappel, et un message qui le dit (US2, scénario 4) ;
  - caractères spéciaux envoyés tels quels, comme texte ;
  - un seul brouillon pour deux clics, deux personnes en même temps, ou une réponse perdue (`Draft.api_reference` cherché avant la création) ;
  - « Modifiée depuis la préparation » et ce qui a changé ;
  - saisie de la référence à la main encore possible (FR-027) ; technicien 403.

### Implementation for User Story 2

- [X] T029 [US2] `apps/bexio/drafts.py`, seul à connaître le résumé envoyé (research.md R7, R8 ; RV0) :
  - contenu : lignes, et résumé `Draft.sent` (minutes facturables, nombre et empreinte du matériel, identifiant du destinataire ; jamais un prix ni un montant) ;
  - ligne de brouillon : `Draft.intervention`, `Draft.attempt`, `Draft.api_reference` (`fildeau-i<id>-<essai>`), `Draft.company_id`, `Draft.state`, `Draft.contact_id`, `Draft.prepared_by`, `Draft.prepared_at` ;
  - réservation de 60 s par une mise à jour conditionnelle de `Draft.claimed_until`, recherche avant création, création ;
  - reprise après une réponse perdue (`Draft.bexio_id`, `Draft.document_nr`) ;
  - comparaison du résumé avec l'état du moment.
- [X] T030 [US2] Vue `bexio:intervention_draft` et gabarit `apps/bexio/templates/bexio/draft.html` :
  - GET : ce qui partira, brouillon existant et ses signaux, lien « Rapport PDF » vers `exports:report_pdf` ;
  - sans contact relié : rien n'est créé ; la page propose de relier ou de créer le contact du destinataire (`bexio:contact_search`, puis retour à la préparation ; US2 scénario 3, FR-010) ;
  - POST : prépare le brouillon, puis 302 vers « À facturer » avec le numéro ; journal `bexio.draft`.
- [X] T031 [US2] Notes d'« À facturer » dans `apps/bexio/notes.py`, via `interventions.extensions.register_invoice_notes` et `register_invoice_header` :
  - par ligne : « Préparer dans bexio », ou « Brouillon n° … du … par … », ses signaux et le lien « Rapport PDF » (FR-024) ; un seul appel par page ;
  - en-tête (`register_invoice_header`) : liste « À vérifier dans bexio » des problèmes d'objets qui ont quitté la liste (`status_differs`, `reference_duplicate` ; data-model.md, « Problèmes ») ;
  - gabarit d'« À facturer » qui rend les notes ;
  - au plus 3 requêtes de plus une fois activé, relié ou non, épinglées par un essai (tâche T9 de la revue, N1 ; analyse I1).

**Checkpoint** : critère du backlog « brouillon créé avec les bonnes lignes et le bon contact » couvert.

---

## Phase 6: User Story 4 - L'état des factures revient tout seul dans Fildeau (P1)

**Goal** : chaque nuit et à la demande, une facture émise dans bexio fait passer l'intervention à « Facturée » avec son numéro, par les règles de la saisie à la main ; les brouillons annulés ou supprimés sont signalés (FR-030 à FR-034).

**Independent Test** : contre le faux :
- les états 8, 9, 16 et 31 font passer à « Facturée » avec le numéro ; 7 ne change rien ;
- 19 et 404 sont signalés, avec un nouvel essai possible ;
- une référence saisie à la main n'est jamais écrasée ;
- la commande de nuit écrit sa ligne `RESULT`.

### Tests for User Story 4

- [X] T032 [P] [US4] Essais d'abord de `invoice_by_system` pour une intervention (`tests/interventions/`) : seulement depuis « Terminée », journal « Système », référence gardée, références en double rendues comme par `apply` (`Outcome.duplicates`, FR-031) ; la saisie à la main reste inchangée (RV7).
- [X] T033 [P] [US4] Essais d'abord de `worksites.services.invoice_by_system(worksite, reference, *, prepared_by)` dans `tests/worksites/` (tâche T2 de la revue, RV2) :
  - chantier terminé facturé avec `invoiced_by` = `prepared_by` ;
  - chantier annulé ou non terminé refusé ;
  - référence saisie à la main gardée ; journal « Système » ;
  - `set_invoice` inchangé.
- [X] T034 [P] [US4] Essais dans `tests/bexio/test_sync.py` :
  - 8, 9, 16 et 31 → « Facturée » avec le numéro (journal « Facturée d'après bexio ») ; 7 ne change rien ;
  - 19 et 404 signalés (`Draft.problem`), nouvel essai possible (`Draft.attempt` + 1) ;
  - référence à la main jamais écrasée (`reference_differs`) ; remise en brouillon signalée (`reverted`) ;
  - numéro déjà référence d'une autre fiche : facturée quand même et signalée (`reference_duplicate`, FR-031) ;
  - intervention annulée ou « Non facturable », chantier annulé, avec un brouillon ouvert : rien ne change, signalé (`status_differs`) ;
  - lignes « en préparation » abandonnées, cherchées par leur référence (tâche T5 de la revue, RV3) : une facture → reprise, plusieurs → `duplicate`, aucune → inchangée ;
  - panne pendant la passe : rien ne change (FR-054) ;
  - passe bornée (tâche T7 de la revue, RV5) : 300 lectures et 10 minutes la nuit, arrêt propre avec un faux lent ; 15 s et 30 lectures au bouton.

### Implementation for User Story 4

- [X] T035 [US4] Fonctions système (RV2), appelées seulement par `apps/bexio/sync.py` (frontière, T014) :
  - `invoice_by_system(intervention, reference)` dans `apps/interventions/billing.py` ;
  - `invoice_by_system(worksite, reference, *, prepared_by)` dans `apps/worksites/services.py`.
- [X] T036 [US4] Passe de relecture dans `apps/bexio/sync.py` (research.md R9 ; D-382, D-388) :
  - passe bornée commune à la nuit et au bouton, du plus anciennement lu au plus récent ;
  - champs tenus à jour : `Draft.read_at`, `Draft.bexio_status`, `Draft.invoiced_at`, `Draft.problem` (valeurs et sens : data-model.md, « Problèmes »), `Draft.state`, `Connection.last_sync_at` ;
  - une transaction courte par ligne ; reprise des lignes abandonnées (RV3) ;
  - 429 → pause commune et arrêt ; 401 → un renouvellement puis un seul nouvel essai.
- [X] T037 [US4] Commande `apps/bexio/management/commands/bexio_sync.py` et bouton ([contracts/routes.md](contracts/routes.md), « Commande et serveur ») :
  - dernière ligne `RESULT bexio off` (sans activation, ou aucun compte relié), `renew`, `paused` ou `read=<n> invoiced=<n> problems=<n>` ; code 0 dans tous ces cas ;
  - vue `bexio:refresh` (« Relire bexio maintenant ») et en-tête d'« À facturer » avec la dernière relecture ;
  - essais.
- [X] T038 [US4] Serveur (tâches T7 et T8 de la revue, RV5 et A3) :
  - `deploy/bin/fildeau.py` : sous-commande `bexio-sync` dans `PRODUCTION_ONLY`, qui lance la commande dans un conteneur jetable de la version en service et lit la seule ligne `RESULT` (sans elle, code d'erreur) ;
  - `deploy/systemd/fildeau-bexio.service` (`TimeoutStartSec=20min`) et `deploy/systemd/fildeau-bexio.timer` (05:30) avec `Persistent=true` comme `fildeau-backup.timer` (rattrapage après un arrêt du serveur, checklist CHK046), installés par `deploy/server/bootstrap.sh` ;
  - essais `tests/ops/` : classement des commandes, ligne `RESULT`, minuteur.

**Checkpoint** : critère du backlog « facture émise → Facturée » couvert, de nuit et à la demande.

---

## Phase 7: User Story 8 - Une panne de bexio n'arrête rien d'autre (P1)

**Goal** : panne, lenteur, maintenance, 429 ou jeton retiré se signalent clairement en 15 secondes au plus, sans bloquer aucune autre page ni divulguer aucun secret (FR-050 à FR-054).

**Independent Test** : le faux est mis en panne, ralenti, en maintenance, en 429 ou en 401 ; chaque geste bexio répond avec un message clair en 15 s au plus ; « Planning » et la fiche d'une intervention répondent normalement ; aucune demande pendant la pause.

### Tests for User Story 8

- [X] T039 [P] [US8] Essais dans `tests/bexio/test_failures.py`, sur chaque geste (connexion, articles, contacts, brouillon, relecture ; les devis en US6) :
  - lent, injoignable, 503 et maintenance, réponse illisible ;
  - 429 avec `Retry-After` : aucune demande avant la fin de `Connection.paused_until`, message avec l'attente ;
  - 401 puis jeton retiré : « Connexion à renouveler » (`Connection.state`) ;
  - message en 15 s au plus ; « Planning », fiche d'une intervention et « À facturer » répondent sans attendre bexio (FR-050) ;
  - canari : aucun secret ni texte brut de bexio dans un message, le journal ou les journaux techniques (FR-053).

### Implementation for User Story 8

- [X] T040 [US8] Signes visibles des pannes, d'après le tableau « Failure modes » de la revue (`plan.md`) :
  - « Connexion à renouveler » dans l'onglet (Direction) ; « bexio est à reconnecter par la Direction » pour le Bureau, sur « À facturer » et dans les messages des gestes (US8, scénario 3 ; FR-052) ;
  - attente affichée après un 429 ;
  - « Dernière relecture il y a plus d'un jour » quand la relecture échoue depuis plus de 24 heures ;
  - dernier problème dans l'onglet ; messages tirés de la table du code (`apps/bexio/client.py`), dans les vues et gabarits du lot.

**Checkpoint** : critère du backlog « une panne de bexio n'empêche rien d'autre et se signale » couvert.

---

## Phase 8: User Story 5 - La facture d'un chantier terminé (P2)

**Goal** : un brouillon de facture pour un chantier terminé (rappel, travaux supplémentaires « À facturer », acomptes en texte) et son passage à « Facturé » d'après bexio (FR-022, FR-031).

**Independent Test** : contre le faux, le brouillon d'un chantier porte le contact relié au client, les travaux « À facturer » seuls et les acomptes sans montant ; la relecture le fait passer « Facturé » avec `invoiced_by` = qui l'a préparé.

### Tests for User Story 5

- [X] T041 [P] [US5] Essais d'un chantier dans `tests/bexio/test_worksite_drafts.py` (brouillon et relecture) :
  - contact relié au client du chantier, ligne de rappel, travaux supplémentaires « À facturer » seuls en lignes de texte, acomptes en texte sans montant ;
  - encadré « Chantiers terminés » d'« À facturer » ;
  - deux clics : un seul brouillon ;
  - relecture → chantier « Facturé » par `invoice_by_system` (RV2).

### Implementation for User Story 5

- [X] T042 [US5] Contenu d'un chantier, d'un bout à l'autre :
  - `apps/bexio/drafts.py` : `Draft.worksite`, `Draft.api_reference` = `fildeau-c<id>-<essai>` ;
  - vue `bexio:worksite_draft` ;
  - notes via `worksites.boxes.register_invoice_notes` ;
  - relecture des chantiers dans `apps/bexio/sync.py`.

---

## Phase 9: User Story 6 - Les devis acceptés proposés à la création d'un chantier (P3)

**Goal** : « Nouveau chantier » propose au plus 20 devis acceptés dans bexio et non encore liés ; « Utiliser ce devis » pré-remplit le formulaire sans rien enregistrer (FR-040, FR-041).

**Independent Test** : contre le faux, le fragment liste les devis acceptés non liés ; un devis déjà lié n'apparaît plus ; en panne, le fragment dit « Devis bexio indisponibles pour le moment » et la page reste utilisable.

### Tests for User Story 6

- [X] T043 [P] [US6] Essais dans `tests/bexio/test_quotes.py` et `tests/worksites/` :
  - 20 devis acceptés au plus (état 3), les plus récents d'abord ;
  - un devis dont la référence est déjà celle d'un chantier n'est pas proposé ;
  - en panne, le fragment répond « Devis bexio indisponibles pour le moment » ;
  - « Utiliser ce devis » ne crée rien sans « Enregistrer » ;
  - contact du devis relié à un demandeur : client pré-rempli ; sinon, Fildeau le dit et laisse choisir le client à la main (US6, scénario 2) ;
  - « Nouveau chantier » sans paramètres reste identique (RV7) ;
  - valeurs de départ `nom`, `devis`, `montant` et `client` validées par le formulaire ; une valeur invalide est ignorée.

### Implementation for User Story 6

- [X] T044 [US6] Devis proposés :
  - `apps/bexio/quotes.py` (research.md R10, H-10) ;
  - vue `bexio:quotes`, fragment chargé après la page ;
  - inscription via `worksites.boxes.register_creation_block` ;
  - valeurs de départ acceptées dans `apps/worksites/views.py`.

---

## Phase 10: User Story 7 - Les acomptes rapprochés de bexio (P3)

**Goal** : sur la carte « Suivi financier », chaque acompte qui porte une référence bexio montre l'état lu dans bexio, en lecture seule (FR-042, D-383).

**Independent Test** : contre le faux :
- un acompte payé, en partie, ouvert, annulé, introuvable ou en plusieurs montre le bon état et la date du dernier paiement ;
- « Montant différent » s'affiche quand le total diffère ;
- rien n'est écrit dans bexio ;
- le technicien ne voit ni état ni montant.

### Tests for User Story 7

- [X] T045 [P] [US7] Essais dans `tests/bexio/test_deposits.py` :
  - acompte avec une référence bexio : état lu (payé, en partie, ouvert, annulé, introuvable, plusieurs) et date du dernier paiement ;
  - « Montant différent » quand le total lu diffère ;
  - rien sans référence ; lecture seule, aucune écriture dans bexio ;
  - technicien : aucun état ni montant (FR-062).

### Implementation for User Story 7

- [X] T046 [US7] Rapprochement des acomptes :
  - dans `apps/bexio/sync.py` : `DepositCheck.deposit`, `DepositCheck.company_id`, `DepositCheck.outcome`, `DepositCheck.bexio_id`, `DepositCheck.amount_read`, `DepositCheck.paid_on`, `DepositCheck.read_at` (data-model.md) ;
  - affichage sur la carte « Suivi financier » via `worksites.boxes.register_deposit_notes`.

---

## Phase 11: Polish & Cross-Cutting Concerns

- [X] T047 Droits finaux :
  - `tests/bexio/test_access.py` couvre chaque adresse `bexio:*` ;
  - pages du terrain relues : aucune trace de bexio (mot « bexio », numéros de brouillon, états de facture, états d'acompte) ;
  - `tests/test_access_inventory.py` à jour.
- [X] T048 [P] Styles et formulaires :
  - `static/css/site.css` : classes `bx-`, graisse 700 au plus ;
  - gabarits du lot avec l'aide et les erreurs sous les champs : gabarit de champ commun s'il est dans `main`, sinon le gabarit actuel des formulaires (R12).
- [X] T049 E2E dans `tests/e2e/test_bexio.py` :
  - parcours du bureau : relier un contact, préparer, voir le numéro ;
  - au téléphone (375 × 812), avec axe ;
  - pire cas fixe à 320 px dans les polices de la CI (noms de 30 lettres) ;
  - aucune régression dans `tests/e2e/test_shell_overlaps.py`.
- [X] T050 Look :
  - planches côte à côte des écrans du lot avec les écrans voisins du bureau (kit 8807, `planches-f13`) ;
  - vu sur l'iPhone simulé (workflow « iOS Safari » de la passe mobile, notes `passe-mobile/`) ;
  - corrections.
  - fait le 22.12.2026 : planches au kit (8807) ; iPhone simulé, run 50968421477 sur la branche jetable `ios-safari/f13-bexio` (iPhone 17 Pro Max, iOS 26.5, comptes `bureau.demo` et `direction.demo`) : 23 pages mesurées, aucun débordement, aucun décalage, aucun orphelin. Seuls constats, hérités des styles communs de `main` : aides collées à l'élément suivant (moins de 3 px), aussi sur des pages de Paramètres que le lot ne touche pas, et champ de recherche à moins de 16 px sur « À facturer » ; le relevé iPhone de la branche du groupe (`bfcc337`, qui contient `main` et ses corrections des champs et de la barre de recherche) n'en montre aucun sur ces pages, hormis l'aide d'une ligne du tableau d'« À facturer », déjà là. Les captures (artefact du run) n'ont pas été téléchargées.
- [X] T051 [P] Documentation :
  - `docs/project/decisions.md` : D-385 à D-389 ;
  - `docs/security/threat-model.md` : TM-090 à TM-094 ;
  - `docs/security/controls.md`, `docs/architecture/overview.md`, `docs/plans/backlog.md` (F13) ;
  - `docs/operations/runbook.md`, page « bexio : activation » pour JP (FR-071) : ce qu'il vérifie, enregistre et pose, dans l'ordre et sans aucun secret ; contrôles H-01 à H-12 ; retour arrière ;
  - hypothèses à contrôler à l'activation (FR-072, `research.md`).
- [X] T052 Convergence et contrôles complets :
  - `/speckit-converge` d'abord (cycle de la constitution), puis les tâches qu'il ajoute ;
  - ruff, Bandit (commande complète de la CI), `makemigrations --check` ;
  - suite complète avec une couverture d'au moins 85 % ; E2E ; Gitleaks ;
  - `docs/plans/current.md` à jour.
  - fait le 22.12.2026 : `/speckit-converge` (T055, T056) ; ruff, Bandit (commande de la CI), `makemigrations --check` (aucun changement) ; essais de `tests/bexio`, des sauvegardes, des frontières, de l'inventaire des accès et de la sûreté des migrations ; E2E complet au kit (116 réussis ; les 2 de bexio réussis après R1) ; Gitleaks. Reste : la suite complète avec la couverture, dans la CI de la PR (le poste est à 100 %).
  - CI complète de la PR 76 (run 50974830492) : 2 échecs sur 8053, corrigés : `invoice_by_system` n'était pas classée dans la garde des signaux de `services.py` (classée muette) ; une réponse imbriquée sur 100 000 niveaux se décodait sur la machine de la CI (pile plus grande que celle du kit) : l'imbrication est désormais comptée avant le décodage (`too_deep`, 32 niveaux au plus), la même sur toute machine. CodeQL : aucune alerte ouverte.
  - suite complète de la CI : couverture 96 % ; E2E réussis ; les 2 essais corrigés relancés au kit avec `tests/bexio` (270 réussis) et la garde des signaux.
- [X] T053 Revue et QA :
  - revue GStack du diff (`/gstack-review`) et corrections ;
  - revue de sécurité dédiée et indépendante (agent `enterprise-security-reviewer`, en lecture seule) : autorisation et retour, jetons, adresses fixes, droits, journaux et messages (constitution, « Cycle de développement » : droits, secrets, exposition réseau) ;
  - QA au kit (port 8807) et sur l'iPhone simulé (`quickstart.md`, « Dans le navigateur »).
  - fait le 22.12.2026 : revue GStack propre ; revue de sécurité dédiée, constats C1 à C8 corrigés et H1 devenu H-13 (`plan.md`, « Revue de sécurité dédiée ») ; revue GStack de ces corrections, constats R1 et R2 corrigés ; QA au kit ; iPhone simulé fait (T050). Revue GStack du correctif de CI : 1 constat critique corrigé (réponse en UTF-16 ou UTF-32, que `json.loads` reconnaît : un guillemet échappé décalait le compte de l'imbrication ; le JSON de bexio se lit désormais en UTF-8 seulement, marque d'ordre admise, essais ajoutés).
- [X] T054 Livraison D-078 :
  - fusion de `origin/main` par un commit de fusion, puis Gitleaks ;
  - envoi, PR, `gh workflow run ci.yml --ref f13-bexio`, CodeQL lu et corrigé, puis `gh pr merge --auto --merge` ;
  - compte rendu avec « Pour JP » ;
  - signaler à la session principale que les fichiers du serveur demandent une étape sur le serveur.
  - fait le 22.12.2026 : `main` fusionnée (`15ddc06`), Gitleaks à chaque envoi ; PR 76, CI complète (run 50974830492) et CodeQL lus, échecs corrigés (`70bbbc8`, revue GStack `e027b23`) ; fusion automatique armée (commit de fusion), en attente de `CI Success`, rouge sur le seul contrôle de Pillow tant que JP n'a pas répondu.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)** : T001 d'abord ; T002 à T005 ensuite, T005 en parallèle.
- **Foundational (Phase 2)** : après la mise en place ; bloque toutes les stories.
  - T006 avant T007 : l'essai épinglé est écrit avec le code d'aujourd'hui.
  - T009 avant T012 et T015.
  - T010 et T011 avant T012.
  - T008, T014 et T017 en parallèle.
- **User Stories (Phases 3 à 10)** : après les fondations, dans l'ordre US1, US3, US2, US4, US8, US5, US6, US7 pour une seule session.
- **Polish (Phase 11)** : après les stories voulues ; T054 en dernier.

### User Story Dependencies

- **US1 (P1)** : fondations seulement.
- **US3 (P1)** : US1 (connexion reliée).
- **US2 (P1)** : US1 (article de main-d'œuvre) et US3 (contact relié).
- **US4 (P1)** : US2 (brouillons à relire).
- **US8 (P1)** : US1 à US4 (gestes à éprouver) ; le client et la pause sont dans les fondations (T011, T012).
- **US5 (P2)** : US2 (`drafts.py`) et US4 (`sync.py`).
- **US6 (P3)** : US1 seulement ; indépendante des brouillons.
- **US7 (P3)** : US4 (`sync.py`).

### Within Each User Story

- Tests écrits d'abord et vus en échec, puis le service, puis la vue et le gabarit, puis le registre.
- Requêtes épinglées et droits négatifs avant de passer à la story suivante.
- Un commit local par tranche ; envoi seulement quand la PR est prête (T054).

### Parallel Opportunities

- Mise en place : T005.
- Fondations : T006, T008, T010, T014, T015 et T017 (fichiers différents).
- Dans chaque story : les tâches de tests marquées [P].
- US6 ne dépend que d'US1 et pourrait avancer en parallèle d'US2 à US4 avec une seconde session. Ce lot n'en a qu'une (une seule écriture à la fois par fichier ; `apps/bexio` et `apps/worksites` sont partagés).

### Tâches de la revue technique

| Revue | Ici |
|---|---|
| T1 (RV1, politique de contenu) | T008, T019, T021, T023 |
| T2 (RV2, chantier facturé d'après bexio) | T033, T035, T041 |
| T3 (RV7, non-régression) | T015, T016, T032, T043 |
| T4 (RV6, scellement partagé) | T006, T007 |
| T5 (RV3, lignes abandonnées) | T034, T036 |
| T6 (RV4, ancien jeton gardé) | T012 |
| T7 (RV5, passe de 10 minutes) | T034, T036, T038 |
| T8 (A3, production seulement) | T038 |
| T9 (N1, requêtes épinglées) | T015, T031 |
| T10 (RV0, dix modules) | T012, T014, T029 |

---

## Parallel Example: Foundational

```text
Task: "T006 Essai épinglé du scellement dans tests/core/test_sealing.py"
Task: "T008 form_targets dans apps/core/middleware.py"
Task: "T010 Faux bexio dans tests/bexio_fake.py"
Task: "T014 Frontières dans tests/test_boundaries.py"
Task: "T017 Libellés du journal dans apps/interventions/views_billing.py"
```

## Parallel Example: User Story 4

```text
Task: "T032 Essais de invoice_by_system (interventions)"
Task: "T033 Essais de invoice_by_system (chantiers)"
Task: "T034 Essais de la relecture dans tests/bexio/test_sync.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Mise en place et fondations : sans secrets, rien ne change (T015, T016).
2. US1 : la Direction relie le compte et choisit l'article, contre le faux.
3. **STOP et valider** : connexion, refus, déconnexion, canari et droits.

### Incremental Delivery

1. US1, puis US3 et US2 : premier brouillon complet (critère du backlog).
2. US4 : la facture émise revient « Facturée » (critère du backlog).
3. US8 : pannes éprouvées sur tous les gestes (critère du backlog).
4. US5, puis US6 et US7.
5. Finitions, revue, QA et livraison (D-078) dans la même PR : le lot arrive désactivé.

### Parallel Team Strategy

Une seule session écrit (fichiers partagés) ; la revue GStack et la QA viennent après l'implémentation.

---

## Notes

- [P] = fichiers différents, sans dépendance.
- Données fictives seulement (« Exemple Sanitaire SA », « Exemple Gérance SA », « Sacha Exemple », « Camille Exemple », « Noé Rivière », domaine `example.com`) ; aucun nom du client, aucun hôte.
- Aucun essai ni geste du kit ne joint la vraie API de bexio ; aucun compte bexio n'est ouvert.
- Pas de constante nommée `*_KEY = "..."` ; faux jetons et identifiants du kit visiblement factices.
- Commit après chaque tranche ; quota relu à chaque tranche (à 95 %, aucune étape longue ; à 96 %, arrêt propre).

---

## Phase 12: Convergence

- [X] T055 Dire, dans la page « bexio : activation » de docs/operations/runbook.md, comment constater la réussite des étapes 2 (utilisateur bexio), 4 (droits 600 root:root et deux lignes `BEXIO_CLIENT_` du fichier config/bexio.env, sans afficher aucune valeur) et 7 (article montré dans l'onglet) per SC-009 (partial)
  - depuis la revue de sécurité dédiée (C3) : droits `600 deploy:deploy`, Compose lisant le fichier avec les droits de `deploy`.
- [X] T056 Prendre le verrou du faux bexio servi dans les adresses de contrôle `/_kit/mode`, `/_kit/status` et `/_kit/invoices` de tests/bexio_fake.py, comme `/_kit/contact` et les appels transmis, pour que l'E2E et le kit ne lisent jamais un état à moitié changé per plan : faux bexio du kit et de l'E2E, T048 (partial)
