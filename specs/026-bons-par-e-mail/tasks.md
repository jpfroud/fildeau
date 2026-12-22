# Tasks: Bons par e-mail : ce qu'il faut retaper (spéc. 026)

**Input**: specs/026-bons-par-e-mail/ — plan.md (revue technique R0 à R20, « Implementation Tasks » T1 à T11), spec.md, research.md, data-model.md, contracts/pages.md, contracts/reading.md, quickstart.md
**Prerequisites**: spéc. 009 en place (apps/intake) ; décisions D-444 à D-449

**Tests**: demandés (constitution : essais d'abord). Chaque tâche d'essai échoue avant son code. Essais dans les conteneurs jetables du lot (image fildeau-dev, PostgreSQL 18), une suite pytest à la fois ; aucune donnée réelle, corpus fictif seulement.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut se faire en parallèle (fichiers différents, aucune dépendance ouverte)
- **[Story]** : US1, US2, US3 de spec.md
- Revue technique : « (R n) » renvoie au registre de décisions de plan.md ; « (T n) » à ses « Implementation Tasks »

## Path Conventions

Application Django existante : `apps/intake/` (code), `tests/intake/` (essais), `tests/e2e/` (Playwright), `apps/core/static/core/site.css` (feuille commune), `docs/` (documents).

## Phase 1: Setup (Shared Infrastructure)

- [X] T001 Relever l'état de départ : suite `tests/intake/` verte une fois dans le conteneur jetable du lot, avant tout changement (aucun fichier modifié)
- [X] T002 [P] Étendre le corpus fictif dans tests/intake/samples.py : PDF texte avec les quatre informations, deux locataires, téléphone de la régie seul, « sous-sol », autre langue, réponse avec message cité et signature, e-mail HTML seul, `text/vcard` et `text/calendar` en ligne, e-mail sans pièce jointe, photo HEIC (noms, numéros et adresses fictifs)

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: le module du corps, les colonnes et la migration, dont dépendent les trois histoires.

- [X] T003 [P] Essais de `body.leaves` (ex-`mailbox._leaves`, 200 parties, `(partie, related, alternative)`) et de `body.is_file_part`, plus `body_of` limité à `text/plain` et `text/html` (un `.txt` joint, `text/vcard`, `text/calendar` hors du texte ; transfert HTML derrière un mot en texte brut dedans) dans tests/intake/test_body.py (R1, R15 ; T1)
- [X] T004 [P] Essais de `body.visible` (Cc sauf retour à la ligne et tabulation → espace ; Cf, Co, Cs, Cn retirés), de `body.clean` (coupure à une fin de ligne, drapeau `coupé`, citations et signature retirées) et de `body.KEPT` égal à `RequestForm.base_fields["description"].max_length` dans tests/intake/test_body.py (R5, R11 ; T3)
- [X] T005 [P] Essais de `body.html_text` : coupe à 500 000 caractères, un seul `feed()` puis `close()`, exception → `""`, quatre entrées pathologiques de 500 000 caractères (commentaire non fermé, suites de « < », références de caractère non finies, balises imbriquées) chacune sous 5 s mesurées par `time.perf_counter()` dans tests/intake/test_body.py (R4, R14 ; T2)
- [X] T006 Écrire apps/intake/body.py (`KEPT`, `leaves`, `is_file_part`, `visible`, `clean`, `html_text`, `message_part`, `body_of`) selon research.md R1 à R3, sans dépendance nouvelle, motifs bornés (CodeQL py/polynomial-redos)
- [X] T007 Faire utiliser `body.leaves`, `body.is_file_part` et `body.visible` par apps/intake/mailbox.py (`attachments_of`, `clean` = `visible` puis espaces regroupés et coupure) ; essais existants de tests/intake/test_mailbox.py verts sans changement (R1, R11)
- [X] T008 Ajouter à `ReceivedOrder` dans apps/intake/models.py les champs de data-model.md `ReceivedOrder.proposed_contact_name`, `ReceivedOrder.proposed_contact_role`, `ReceivedOrder.proposed_contact_phone`, `ReceivedOrder.proposed_floor`, `ReceivedOrder.proposed_problem`, `ReceivedOrder.contact_read_from`, `ReceivedOrder.phone_read_from`, `ReceivedOrder.floor_read_from`, `ReceivedOrder.problem_read_from`, `ReceivedOrder.message_text`, `ReceivedOrder.message_cut`, la classe de choix `ReadFrom` (data-model.md), `ReceivedOrder.PERSONAL_FIELDS` (R3) et `ReceivedOrder.can_create` (fichier présent, ou ligne `Problem.NO_ATTACHMENT` ; D-449, R12)
- [X] T009 Écrire apps/intake/migrations/0002_message_text.py (AddField avec `db_default` pour chaque colonne de T008, D-071) ; vérifier `makemigrations --check` et `pending_migrations` (code 0, aucune migration incompatible)

**Checkpoint**: corps lu, colonnes présentes, essais existants verts.

## Phase 3: User Story 1 - Le locataire, son téléphone, l'étage et le problème déjà remplis (Priority: P1) 🎯 MVP

**Goal**: les quatre informations lues dans un PDF qui contient du texte, sinon dans le corps de l'e-mail d'un seul bon, proposées et corrigibles, jamais inventées.

**Independent Test**: déposer un PDF fictif qui contient les quatre informations, ouvrir « Créer l'intervention » : les quatre champs sont remplis et modifiables ; un PDF ambigu ne propose rien.

### Tests for User Story 1

- [X] T010 [P] [US1] Essais des lecteurs selon contracts/reading.md dans tests/intake/test_proposals.py : contact, rôle, téléphone, étage, problème, provenance PDF puis e-mail ; deux locataires, numéro de la régie seul, « sous-sol », autre langue → rien (SC-001, SC-002, SC-006)
- [X] T011 [P] [US1] Essais de la relève dans tests/intake/test_mailbox.py et tests/intake/test_services.py : un bon avec fichier → corps lu pour les propositions ; deux PDF, PDF + HEIC, plus de 10 pièces → aucun corps ; `services.store` lève `ValueError` avec `body` et plus d'un bon (R2, R8, R20 ; T4)
- [X] T012 [P] [US1] Essais de `initial_for` et de la fiche dans tests/intake/test_views.py : contact, rôle (défaut « Occupant »), téléphone, étage, description préremplis selon data-model.md « Formulaire prérempli » ; propositions avec provenance sur la fiche

### Implementation for User Story 1

- [X] T013 [US1] Écrire les lecteurs dans apps/intake/proposals.py (`propose(text, sender="", body="")`, PDF d'abord puis corps, motifs bornés) et remplir `ReceivedOrder.proposed_contact_name`, `ReceivedOrder.proposed_contact_role`, `ReceivedOrder.proposed_contact_phone`, `ReceivedOrder.proposed_floor`, `ReceivedOrder.proposed_problem` et leurs provenances `ReceivedOrder.contact_read_from`, `ReceivedOrder.phone_read_from`, `ReceivedOrder.floor_read_from`, `ReceivedOrder.problem_read_from` (data-model.md)
- [X] T014 [US1] Faire voyager le corps : `Received.body` et `Received.reads_body` dans apps/intake/mailbox.py (corps tiré avant le calcul du temps laissé), `body=` nommé dans `services.store` et `services.store_problem` d'apps/intake/services.py, refus `ValueError` (R2, R20)
- [X] T015 [US1] Préremplir par `initial_for` dans apps/intake/views.py et montrer les propositions (« Contact sur place », « Téléphone du contact », « Étage », « Problème », provenance) dans apps/intake/templates/intake/detail.html selon contracts/pages.md
- [X] T016 [US1] E2E dans tests/e2e/test_intake.py : PDF fictif déposé → quatre propositions « lu dans le PDF » → « Créer l'intervention » prérempli, à 390 et 1280 px

**Checkpoint**: US1 essayée seule (PDF et e-mail d'un seul bon).

## Phase 4: User Story 2 - Un e-mail sans pièce jointe se traite comme un bon (Priority: P1)

**Goal**: une ligne « aucune pièce jointe » garde son texte et devient une intervention ; les autres lignes sans fichier restent comme dans la spéc. 009 (D-449).

**Independent Test**: relever un e-mail fictif sans pièce jointe, ouvrir le bon, « Créer l'intervention », enregistrer : l'intervention existe, sa description vient du message, le bon est « Demande créée ».

### Tests for User Story 2

- [X] T017 [US2] Appliquer le contrat de non-régression de plan.md (R9 ; T9) : réécrire tests/intake/test_services.py:214 et tests/intake/test_mailbox.py:57 ; garder tests/intake/test_views.py:222 pour sa ligne HEIC et ajouter son pendant « aucune pièce jointe »
- [X] T018 [P] [US2] Essais dans tests/intake/test_mailbox.py et tests/intake/test_services.py : ligne « aucune pièce jointe » → `ReceivedOrder.message_text` et `ReceivedOrder.message_cut` remplis (data-model.md) ; lignes HEIC, trop grande, type non lu, e-mail trop grand ou illisible → aucun texte et création refusée (D-449, R12)
- [X] T019 [P] [US2] Essais dans tests/intake/test_views.py : création sans fichier (`NO_FILE_MESSAGE` pour une ligne écartée, rattachement refusé), trois messages de réussite (R6), interventions proches (immeuble, régie, aucune ; R13), texte échappé (balise, lien inactif, caractères bidirectionnels retirés), « Détacher ce bon » absent et envoi forgé refusé

### Implementation for User Story 2

- [X] T020 [US2] Dans apps/intake/services.py : `NO_FILE_MESSAGE`, création selon `ReceivedOrder.can_create`, `create_request` sans `_move_file` quand le bon n'a pas de fichier, `_require_file` pour `attach` ; `ReceivedOrder.message_text` et `ReceivedOrder.message_cut` (data-model.md) remplis par `store_problem` pour la seule ligne « aucune pièce jointe » (R7, R12 ; T6)
- [X] T021 [US2] Dans apps/intake/views.py : `_open_order(request, pk, need_file=...)`, `had_file` avant l'appel et message de réussite (R6 ; T7), interventions proches par `_candidates`, cinq au plus (R13 ; T8)
- [X] T022 [US2] Gabarits apps/intake/templates/intake/detail.html (carte « Texte de l'e-mail », conseil de la raison, « Déjà une intervention ? », « Créer l'intervention » selon `can_create`) et apps/intake/templates/intake/create_request.html (repli ouvert « Texte de l'e-mail », sans « Ouvrir le bon ») ; règle `.message-text` dans apps/core/static/core/site.css selon contracts/pages.md

**Checkpoint**: US1 et US2 essayées seules.

## Phase 5: User Story 3 - Le texte gardé reste au bureau et s'efface (Priority: P2)

**Goal**: texte et propositions personnelles au bureau seul, effacés au traitement et par la purge, jamais au journal.

**Independent Test**: un technicien reçoit 403 sur la fiche ; après « Créer l'intervention », le texte et les propositions personnelles ne sont plus gardés ; le journal ne les contient pas.

### Tests for User Story 3

- [X] T023 [P] [US3] Essais dans tests/intake/test_services.py : effacement de `ReceivedOrder.PERSONAL_FIELDS` à la création et au rattachement, purge des restes avec un compte sans contenu, classement sans suite et remise qui gardent tout, journal sans texte ni proposition (FR-013) ; 403 technicien sur fiche, création, rattachement et fichier dans tests/intake/test_views.py

### Implementation for User Story 3

- [X] T024 [US3] Vider `ReceivedOrder.PERSONAL_FIELDS` dans `services._close` vers « Demande créée » et « Rattaché », et dans `services.purge` (apps/intake/services.py) ; `defer` du texte et du problème dans la liste de apps/intake/views.py (R3 ; T5)

**Checkpoint**: les trois histoires essayées.

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T025 [P] Compléter TM-015, TM-016 et TM-017 dans docs/security/threat-model.md : corps lu, analyse HTML en un passage et correctifs de Python, ce qui reste après l'effacement (objet, nom du fichier) (R14, R18 ; T11)
- [X] T026 [P] Mettre à jour docs/plans/current.md (section L4a : rang 2, état, suites)
- [X] T027 ruff, essais `tests/intake/` et contrôle des migrations dans les conteneurs jetables du lot
- [X] T028 QA au navigateur (conteneur de QA du lot) : bon PDF fictif et ligne « aucune pièce jointe » fictive ; captures avant/après à 390, 820, 1180, 1280, 1440 px dans le dossier de notes, jamais dans Git
- [X] T029 E2E tests/e2e/test_intake.py à 390 et 1280 px dans la police de la CI
- [X] T030 Revue GStack du diff (/gstack-review) et corrections
- [X] T031 Gitleaks sur un clone nu ; aucun nom de client, hôte, adresse ni nom tiré des maquettes dans les lignes ajoutées
- [X] T032 Envoi dans la PR 77 (brouillon, sans fusion automatique) ; une lecture de la CI ; une analyse CodeQL complète lancée sur la branche et lue une fois (R10 ; T10) — fait le 22.12.2026 à d5bdb2c : analyse complète lancée sur la branche, lue une fois ; CodeQL (python, actions), qualité, construction, unitaires et intégration, E2E verts ; seul « security » est rouge, l'alerte connue de Pillow qui attend l'exception de JP.

## Dependencies & Execution Order

### Phase Dependencies

- Setup (T001, T002) → Foundational (T003 à T009) → US1 → US2 → US3 → Polish
- US2 dépend de T014 (corps transporté) ; US3 dépend des colonnes (T008) et de `_close` (T020)

### User Story Dependencies

- US1 : après Foundational
- US2 : après Foundational et T014
- US3 : après US2 (effacement des bons créés sans fichier compris)

### Within Each User Story

- Essais d'abord (ils échouent), puis modèle, services, vues, gabarits
- Un commit par tranche verte

### Parallel Opportunities

- T002 avec T001 ; T003, T004, T005 ensemble (même fichier d'essais écrit en une fois si un seul agent)
- T010, T011, T012 ensemble ; T018 et T019 ensemble ; T025 et T026 ensemble

## Parallel Example: User Story 1

```bash
# Essais de US1 ensemble :
Task: "T010 Essais des lecteurs dans tests/intake/test_proposals.py"
Task: "T011 Essais de la relève dans tests/intake/test_mailbox.py et tests/intake/test_services.py"
Task: "T012 Essais de initial_for et de la fiche dans tests/intake/test_views.py"
```

## Implementation Strategy

### MVP First (User Story 1 Only)

Setup, Foundational, puis US1 : les quatre informations préremplies pour un PDF qui contient du texte. Arrêt et essai seul.

### Incremental Delivery

US1 → US2 (e-mail sans pièce jointe) → US3 (effacement) → Polish ; chaque tranche verte est commitée, l'envoi part une fois à la fin (T032).

### Parallel Team Strategy

Une session, un seul agent d'écriture (règle du lot) : pas d'équipe parallèle.

## Notes

- Consigne d'autonomie de JP (18.12.2026) : choix recommandés pris sans question, consignés dans plan.md.
- L'envoi T032 part avec les retouches du téléphone demandées pour « À facturer » et les onglets (hors spéc. 026, suivies dans docs/plans/current.md).
- Les données du dev partagé ne sont ni affichées ni interrogées ; aucune graine nouvelle (R19).

## Analyse (/speckit-analyze, 22.12.2026)

Aucun défaut critique ; 16 exigences sur 16 et les 7 critères à construire ont au moins une tâche ; les 11 champs de data-model.md sont cités par T008 (et T013, T020). Écarts corrigés sans question (consigne d'autonomie de JP du 18.12.2026) :

| ID | Gravité | Lieu | Écart | Correction |
|---|---|---|---|---|
| I1 | Moyenne | contracts/reading.md:26 | `Fetcher.process` n'existe pas (`Fetcher.handle`) ; « un seul bon » sans D-449 | nom corrigé, règle `reads_body` dite |
| I2 | Moyenne | plan.md (R2) | `Received.single` devenu `Received.reads_body` (R12) | noté ici : le code suit R12 (`reads_body`) |
| I3 | Moyenne | quickstart.md | rien pour la ligne écartée ni les interventions proches | étape ajoutée |
| I4 | Basse | plan.md:9, spec.md:115 | « sans pièce jointe utilisable » d'avant D-449 | « sans pièce jointe » |
| I5 | Basse | data-model.md:31 | « gardé (bon sans fichier) » | « ligne « aucune pièce jointe » » |
| I6 | Basse | plan.md:588 | « Créer la demande » (ancien nom du bouton) | « Créer l'intervention » |
| I7 | Basse | tasks.md T017 | « réécrire les trois essais » alors que l'essai HEIC est gardé | T017 précisé |

Les mentions de « toute ligne sans fichier » et de `need_file=False` dans les décisions R7 et R12 de plan.md restent comme trace de la revue : R12 les remplace.

## Implémentation (/speckit-implement, 22.12.2026)

Choix faits en codant, sans question (consigne d'autonomie de JP du 18.12.2026) ; « Proposé (agent, rang 2), à valider au premier usage » :

- `body.py` porte aussi `one_line`, `unescaped` et `filename` : la relève les reprend (`mailbox.clean` = `body.one_line`, R11), un seul endroit pour chaque règle.
- Le nom du contact est proposé tel qu'il est écrit, civilité comprise (« Mme Anne Exemple ») ; deux noms sont le même quand les mots de l'un sont tous dans l'autre (« Mme Exemple », « Mme Anne Exemple ») ; plus de cinq noms différents : doute, rien.
- Une valeur douteuse du PDF (deux noms ou deux étages différents) n'est pas complétée par le corps : le doute reste un doute (FR-003).
- Un téléphone sans contact nommé est pris au premier groupe de mots qui le qualifie (contact sur place, puis locataire, puis concierge).
- `lines_of` retire les caractères invisibles (`body.visible`) pour tous les lecteurs, ceux de la spéc. 009 compris (TM-016).
- Le corps d'un e-mail qui n'apporte qu'un bon sert aussi aux propositions de la spéc. 009 (régie lue, référence, adresse) quand le PDF ne les écrit pas, par exemple pour un bon photo.
- Un téléphone de plus de 50 caractères n'est pas coupé : rien n'est proposé (`Proposal.fields`).
- `Received.body` n'apparaît pas dans la représentation de l'objet (`repr=False`) : le texte ne peut pas sortir dans un journal d'erreur.
- `store_problem` lit les propositions dans le texte gardé (nettoyé, 5 000 caractères) : ce que le bureau voit et ce qui est proposé viennent du même texte.
- Deux messages de refus au lieu d'un (précise R7 après R12) : `NO_FILE_MESSAGE` (« créez l'intervention ou classez-le sans suite ») pour une ligne « aucune pièce jointe » qu'on voudrait rattacher ; `ONLY_DISMISS_MESSAGE`, le message d'aujourd'hui (« il ne peut être que classé sans suite »), pour une ligne dont une pièce a été écartée, qu'on ne peut ni créer ni rattacher ; `services.no_file_message(order)` choisit.
- Le conseil d'une ligne « aucune pièce jointe » reçue avant ce changement (sans texte gardé) renvoie à la boîte des bons : « Lisez cet e-mail dans la boîte des bons : créez l'intervention, ou classez-le sans suite. »
- « Déjà une intervention ? » est montré pour toute ligne sans fichier à traiter qui a un immeuble ou une régie proposés (une relance HEIC aussi) ; le groupe « Autres interventions » de « Rattacher » n'y est jamais.
- Le texte de l'e-mail au-dessus du formulaire défile dans sa partie repliable : la zone peut recevoir le focus (`tabindex="0"`, `role="region"`), pour le clavier.
- Revue GStack du diff (T030, `bffd734..6764ad6`) : deux constats informatifs, corrigés avec un essai chacun. I1 : la description préremplie est coupée pour tenir dans ses 5 000 caractères une fois envoyée (le navigateur envoie chaque saut de ligne en CR LF). I2 : une formule de politesse suivie d'un court message transféré ne le coupe plus (`_FORWARDED`).
- QA au navigateur (T028, serveur jetable, données fictives) : fiche et « Créer l'intervention » d'un bon PDF et d'une ligne « aucune pièce jointe », à 390 (WebKit, iPhone simulé), 820, 1180, 1280 et 1440 px, avant (`bffd734`) et après : aucun défilement de côté, aucune cible de moins de 44 px ; avant, « Créer » d'une ligne sans fichier renvoyait à sa fiche. Captures dans le dossier de notes, hors de Git.
- Gitleaks (T031) sur un clone nu : 49 commits, aucune fuite ; aucun nom de client, chemin local, hôte ni adresse IP dans les lignes ajoutées.
- E2E (T029) `tests/e2e/test_intake.py` dans la police de la CI, base neuve et données de démonstration : 4 réussis (390 et 1280 px).
