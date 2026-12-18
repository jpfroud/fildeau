# Tasks: Bons régie et demandes reçues

**Input**: Design documents from `specs/009-bons-regie/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/routes.md

**Tests**: obligatoires (constitution, principe IV) : chaque règle a son test, y compris négatif.

**Organization**: tâches groupées par story ; l'app `intake` est la dernière couche (après `interventions`).

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance)
- **[Story]** : US1 à US6 de la spec

## Phase 1: Setup

- [x] T001 `pypdf` 7.3.1 passe des dépendances de développement à celles de l'application (`pyproject.toml`, `uv.lock`, même version et mêmes empreintes) ; app `intake` ajoutée à `INSTALLED_APPS` et à `tests/test_boundaries.py` (aucune app ne l'importe ; elle n'importe pas `exports`)
- [x] T002 Relire `apps/core/uploads.py`, `apps/interventions/{attachments,photos,services,forms,views}.py`, `apps/core/{sections,templatetags/shell}.py`, `base.html`, `purge_expired`, `deploy/bin/fildeau.py`, `tests/ops/fakes.py`

## Phase 2: Foundational (bloque toutes les stories)

- [x] T003 Modèles `ReceivedOrder`, `SenderMemory`, `MailboxState` (`apps/intake/models.py`, data-model.md : contraintes, index), migration `0001_initial` ; `tests/test_migration_safety.py` et `tests/test_data_intact.py` verts
- [x] T004 [P] Lecteur isolé `apps/intake/pdftext.py` (limites du processus, plafonds de pypdf, 5 pages, 50 000 caractères, JSON) et `apps/intake/reading.py` (délai, environnement vide, tour de décodage partagé avec les photos, budget par envoi, sortie d'erreur jetée, sortie de plus de 1 Mo refusée) ; tests : PDF normal, scanné, chiffré, cassé, faux PDF, bombe de décompression, boucle, délai dépassé, flot d'avertissements ; test de fumée de l'image (`scripts/smoke_image.py` : un PDF lu par le lecteur isolé dans l'image de production)
- [x] T005 [P] Propositions `apps/intake/proposals.py` : régie (expéditeur retenu non ambigu, adresse, domaine hors messageries publiques, nom dans le texte), référence, adresse suisse, immeuble connu ; tests sur des bons fictifs variés
- [x] T006 Réception commune `services.receive` (`apps/intake/services.py`, seul module qui écrit les bons) : contrôle par `check_file` (option `fix_extension` pour les e-mails, ajoutée dans `apps/core/uploads.py` avec ses tests, fausse par défaut), photo réduite par `photos.reduce`, PDF lu, fichier sous un nom tiré au hasard, ligne et journal `bon.receive` ; fichier effacé si l'enregistrement échoue ; `photos.decoding_turn` rendu public

## Phase 3: User Story 1 - Dépôt d'un bon PDF et demande préremplie (P1) 🎯 MVP

- [x] T007 [US1] Liste « Bons reçus » (`intake:inbox`) : filtre, recherche, pagination, rangées en cartes, pastilles, « Déposer un bon », « Nouvelle demande »
- [x] T008 [US1] Dépôt (`intake:upload`) : 1 à 10 fichiers, budget de lecture, messages d'erreur liés au champ, redirection
- [x] T009 [US1] Fiche (`intake:detail`) et fichier (`intake:file`, `no-store`, `nosniff`, nom assaini)
- [x] T010 [US1] « Créer la demande » (`intake:create_request`) : `RequestForm` prérempli par `interventions.views.request_form_page` (rendue publique) ; deux blocs neutres dans `request_form.html` (`form_intro`, `work_order_field`), remplis par `intake/create_request.html` (bloc « Bon reçu », sans le champ « Bon de travail ») ; `POST` en une transaction (verrou, `submit_request`, d'abord les écritures de la base : état, expéditeur retenu, journal ; puis pièce jointe « Bon de travail » non visible par le technicien et autres documents ; fichier du bon effacé après validation ; fichier copié effacé si une erreur suit) ; tests dont concurrence (deux enregistrements), erreur après la copie, pages de la V1 inchangées
- [x] T011 [US1] Test E2E : dépôt d'un PDF fictif → demande préremplie enregistrée en moins d'une minute (bureau 1280×800, axe)

## Phase 4: User Story 2 - Relève de la boîte e-mail (P1)

- [x] T012 [US2] Lecture d'un e-mail `apps/intake/mailbox.py` : en-têtes coupés et décodés, adresse, date, clé du message, parcours des parties (200 au plus, messages transférés compris), PDF et images, petites images et images intégrées ignorées, raisons des lignes sans fichier ; en-tête indécodable gardé en texte brut nettoyé ; tests d'en-têtes et de structures piégés
- [x] T013 [US2] Relève IMAP (`intake_fetch`) : TLS vérifié, `EXAMINE`, `BODY.PEEK[]`, UID et UIDVALIDITY, premier passage sur 30 jours, bornes (50, 300, 200 s, 30 Mo), chaque réponse du serveur contrôlée (`NO`, `BAD`), e-mail poison (trois essais, erreur passagère relue au passage suivant), attente du tour de décodage jusqu'à 90 s, verrou consultatif (une relève à la fois), état et codes de sortie, `--check`, `--disable` ; boîte simulée `tests/intake/fake_imap.py` ; tests : idempotence (deux relèves, boîte recréée), erreurs, aucun corps, aucun secret ni objet dans la sortie
- [x] T014 [US2] Serveur : `fildeau intake-setup`, `intake-fetch`, `intake-off` (`deploy/bin/fildeau.py`) ; `deploy/systemd/fildeau-intake.{service,timer}` ; `bootstrap.sh files` ; tests `tests/ops/test_intake.py` (dont noms des variables identiques dans `fildeau.py` et `intake_fetch`) et contrat des unités

## Phase 5: User Story 3 - Rattacher, classer sans suite, doublons, purge (P2)

- [x] T015 [US3] « Rattacher » (`intake:attach`) : demandes du même immeuble ou de la même régie d'abord, recherche, référence (`set_work_order_ref`), pièce jointe, état, journal ; tests
- [x] T016 [US3] « Classer sans suite » et « Remettre à traiter » ; bon déjà traité refusé sans changement ; tests
- [x] T017 [US3] Doublons signalés (fiche et liste, calculés par une sous-requête) ; purge des bons sans suite après 90 jours et des fichiers de `bons-recus/` de plus de 2 jours qu'aucune ligne ne nomme, par le crochet `purge_expired()` de `IntakeConfig`, appelé par la commande de nuit sans import de `intake` dans `core` ; tests

## Phase 6: User Story 4 - Photo depuis le téléphone (P2)

- [x] T018 [US4] Dépôt au téléphone : photo réduite sans métadonnées, aucune lecture, HEIC refusé avec le message de la V1 ; E2E téléphone 390×844 (aucun défilement horizontal, axe)

## Phase 7: User Story 5 - État de la relève (P2)

- [x] T019 [US5] « Paramètres », « Bons régie » (`intake:mailbox`, Direction) : pas activée (marche à suivre), active (adresse, dernière relève, nombre sur 30 jours), en panne (depuis quand, raison, quoi faire) ; bandeau de « Bons reçus » après une heure de panne ; tests

## Phase 8: User Story 6 - Nombre à traiter et droits (P3)

- [x] T020 [US6] Pastille du menu (bons à traiter), onglets avec leur nombre (`section_tabs`), rubriques (`sections.py`) ; tests du menu et des onglets
- [x] T021 [US6] Inventaire des routes (`tests/test_access_inventory.py`) et tests négatifs : 403 pour un technicien sur chaque adresse, Direction seule pour `intake:mailbox`

## Phase 9: Polish & Cross-Cutting Concerns

- [x] T022 Passage de l'agent dans le navigateur (instance locale, port 8793) ; planches côte à côte avec les maquettes s1-16 (liste) au bureau et au téléphone ; corrections
- [x] T023 Revue de sécurité dédiée (fichiers et e-mails non fiables, relève, mot de passe) ; modèle de menaces (TM-015 à TM-017), `docs/security/controls.md` (SEC-11), `policy.md` (conservation des bons). Fait : aucun point au-dessus du seuil ; un nom de pièce jointe trop long, qui faisait échouer un e-mail, corrigé avec un test (`apps/core/uploads.py`)
- [x] T024 Décisions D-170 à D-179, ADR-0006 (relève par tâche du serveur et lecture isolée), `docs/architecture/overview.md`, runbook (activation, panne, arrêt), backlog (état de F3), `docs/plans/current.md` (section du lot)
- [x] T025 Revue GStack du diff, Gitleaks, suite complète et E2E, PR et fusion automatique (D-078). Fait : revue GStack, 1 point d'information corrigé avec un test (mot de passe avec un séparateur de ligne Unicode) ; Gitleaks sans fuite ; 2534 tests verts, puis 2597 après la fusion de `main` (partie C2 du look), couverture 96 % ; 39 parcours E2E verts avant et après cette fusion ; PR 33 ouverte avec la fusion automatique

## Dependencies & Execution Order

- Phase 1 → Phase 2 → stories. US1 d'abord (MVP) ; US2 dépend de la réception commune (T006) ; US3 à US6 dépendent de US1.
- T004 et T005 en parallèle ; T014 (serveur) en parallèle des vues.
