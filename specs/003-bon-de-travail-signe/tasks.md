# Tasks: Bon de travail signé

**Input**: Design documents from `specs/003-bon-de-travail-signe/` (spec, plan avec sa revue technique R1 à R20, research, data-model, contracts/routes.md, quickstart)
**Prerequisites**: plan.md, spec.md (obligatoires) ; branche `f1-bon-de-travail-signe` partie de `t1-stabilisation` (PR 28), PR vers `main`

**Tests**: demandés (constitution IV) : chaque tranche écrit ses tests avant ou avec le code ; tests négatifs (droits, immuabilité, technicien sans prix ni image), concurrence, idempotence, journal sans nom ni remarque ; E2E téléphone d'abord avec axe.

**Organization**: fondations communes, puis une phase par user story dans l'ordre des priorités (US1, US2, US5 en P1 ; US3 en P2 ; US4 en P3), puis le téléphone après C2 et la finition. Tâches de la revue technique citées « revue Tn ».

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut avancer en parallèle (fichiers différents, sans dépendance)
- **[Story]** : US1 à US5 de la spec

## Phase 1: Setup

- [x] T001 Relire `apps/interventions/fieldwork.py`, `views_field.py`, `forms_field.py`, `corrections.py`, `views.py` (fiche), `planning.py` (`headline`), `apps/exports/report.py`, `pdf.py`, `spreadsheet.py`, `apps/core/policies.py`, `tests/test_access_inventory.py`, `tests/test_boundaries.py`, `seed_demo` et les E2E du terrain ; aucun fichier modifié
- [x] T002 Fusions, une vérification chacune, sans boucle : `origin/main` dès la fusion de la PR 28 (T1) ; C1 (PR 30 ou `origin/001-v1-intervention-complete`) avant les écrans du bureau ; C2 avant l'ajustement des écrans du téléphone (Phase 8) — Fait pour T1 (PR 28) et C1 (PR 30) : `origin/main` fusionnée (`ab4baf5`). C2 (PR 31) fusionnée le 18.12.2026 (`5710c92`), puis `origin/main` fusionnée dans F1 : un seul titre (l'objet, sinon le début de la description, cartes et fiche du téléphone comprises), habillage du rapport de C2 passé sur l'écran du passage.

## Phase 2: Foundational (bloque toutes les stories)

- [x] T003 [P] Règle commune du titre : `headline` déplacée dans `apps/interventions/text.py` (importée par `planning.py`), propriété `Intervention.title` = objet ou `headline(description, 80)` ; tests `tests/interventions/test_title.py` et tests du tableau de bord inchangés (revue T6, FR-002)
- [x] T004 Modèles et migration `apps/interventions/migrations/0008_visits.py` (data-model.md) : `Intervention.subject`, `Attachment.label`, `visit` sur `TimeEntry`, `MaterialLine`, `Attachment`, modèles `Visit`, `VisitSignature` (image seule, revue T16), `StockPhrase`, choix `VisitOutcome`, `VisitProof`, `PhotoLabel`, contraintes et index ; `tests/test_migration_safety.py`, `tests/test_data_intact.py`, `makemigrations --check` propres ; frontières inchangées ; données existantes intactes (FR-033)
- [x] T005 Garde d'ajout seul dans `apps/interventions/models.py` (modèle et QuerySet communs à `Visit` et `VisitSignature`) : `save` d'une ligne existante, `delete`, `update`, `delete` et `bulk_update` en masse refusés, sans exception ; tests négatifs `tests/interventions/test_visits_model.py` (revue T13, FR-015, SC-003)
- [x] T006 `apps/interventions/visits.py` : `Summary` (partie attestée, contexte ; `to_json` texte canonique exact, quantités en texte ; `from_json` version 1, version inconnue refusée), empreinte de la partie attestée, `build_summary(intervention)` avec les identifiants couverts ; schéma du parcours en tête du module ; tests `tests/interventions/test_visits.py` : contenu, rien du bureau (prix, motif, coordonnées), passage vide, plusieurs jours, premier passage après une fin de la V1 (tout le non couvert), objet changé sans effet sur l'empreinte (revue T1, T8, T15, T17, T19 ; FR-005, FR-006)
- [x] T007 [P] `visits.parse_strokes` (lecture stricte : taille avant `json.loads`, `RecursionError` et `ValueError` refusées, types exacts, bornes, « Signature trop courte ») et `visits.render` (Pillow, PNG 500 × 200 en niveaux de gris, 100 Ko au plus) ; table de cas dans `tests/interventions/test_visits.py` (revue T4)
- [x] T008 Marques calculées dans `visits.py` : passage corrigé (ligne couverte retirée : date et auteur du premier retrait) et lignes « ajouté après le dernier passage », par sous-requêtes, nombre de requêtes fixe ; tests (revue T13, T14)

**Checkpoint** : modèles, garde, récapitulatif, traits, image et marques en place et testés.

## Phase 3: User Story 1 - Faire signer le client à la fin du passage (P1) 🎯 MVP

**Goal**: l'écran « Rapport d'intervention », la preuve obligatoire, l'enregistrement indivisible et unique.

**Independent Test**: un technicien fictif affecté termine sur 390 × 844 : refus sans preuve ; avec signature et nom, « Terminée », et la fiche du bureau montre le passage.

- [x] T009 [US1] `fieldwork.record_visit` en trois temps (plan §Passage, revue T1, T2) ; fins de la V1 rendues privées ; photo du motif hors du passage ; journal `visit.record` avec les SHA-256 du texte enregistré et de l'image ; tests `tests/interventions/test_visits_record.py` : trois preuves × deux issues, preuve ou nom manquant, trop longs, récapitulatif changé (rien d'enregistré), jeton rejoué (un passage), collègue qui termine, intervenant retiré (404), échec après la photo (fichier effacé, rien d'enregistré), empreintes du journal égales au recalcul, nom et remarque absents du journal, comptes refusés par le serveur (technicien non affecté, bureau, intervention close) (FR-007, FR-008, FR-009, FR-014, FR-030)
- [x] T010 [US1] Contrat de non-régression (revue T9) : les tests qui appellent `fieldwork.finish`, `to_continue` ou `to_continue_from` (`tests/interventions/test_fieldwork_service.py`, `test_continue_reasons.py`, `test_office_fieldwork.py`, `test_billing_service.py`, `test_planning_service.py`) passent par `record_visit` avec les mêmes assertions (statuts, démarrages effacés, motifs de T1, photo du motif, journal, jeton, message de verrou, 404) ; aucune retirée sans équivalent
- [x] T011 [US1] Retraits sur le terrain : heures et matériel couverts refusés avec « Ces heures font partie d'un passage signé : seul le bureau peut les corriger. » (matériel : « Ce matériel… »), photo couverte retirable ; tests dans `tests/interventions/test_fieldwork_service.py` et `test_field_views.py` (FR-016) — Écart : tests dans `tests/interventions/test_visits_record.py` (service) et `test_visit_views.py` (écran).
- [x] T012 [US1] Formulaire `VisitForm` dans `apps/interventions/forms_field.py` (issue, motif de T1, preuve, nom, remarque, traits, empreinte montrée) ; tests (FR-007, FR-013)
- [x] T013 [US1] Vues dans `apps/interventions/views_field.py` et `urls_field.py` : `field:visit` `/terminer/` (hors transaction de la requête, page revenue avec saisies et traits, récapitulatif changé : traits effacés, confirmation « Rapport envoyé au bureau ») ; `field:end` `/fin/` renvoie vers lui sans rien enregistrer (revue T11) ; inventaire des routes ; tests `tests/interventions/test_field_views.py` (droits, rejeu, POST de la V1 sur `/fin/` : aucun passage, aucun statut changé, aucun e-mail envoyé) (FR-004, FR-011, FR-030)
- [x] T014 [P] [US1] Zone de signature `apps/core/static/core/signature.js` et règles de `site.css` (plan §Signature, revue T3, T12) : `canvas` 5:2, pointeurs, écouteurs tactiles non passifs dans la zone, `devicePixelRatio`, traits normalisés redessinés, « Effacer », tracé qui coche « Signature du client » ; chargé par `apps/core/templates/base.html`, démarré sur `htmx:load` pour chaque `[data-signature]` ; aucun style ni script en ligne (FR-012)
- [x] T015 [US1] Gabarit `apps/interventions/templates/interventions/field/visit.html` dans la structure de la V1 (revue T18) : durée, travaux, photos, matériel (liens vers les pages de la V1), avertissements, issue et motif, récapitulatif pour le client, preuve, nom, remarque, zone, `noscript`, bouton ; ligne d'issue suivie en CSS (`:has`) ; accessibilité (nom et consigne de la zone, mentions au clavier) (FR-004, FR-032)
- [x] T016 [US1] Fiche du terrain `field/detail.html` : issue et « Signé par <nom> le <date> » ou la mention, jamais l'image ; tests négatifs du technicien (aucune adresse d'image, aucun prix) (FR-010, FR-031, SC-005)
- [x] T017 [US1] E2E `tests/e2e/test_signed_report.py` (390 × 844) : signature au doigt (événements tactiles) et nom → « Terminée » ; « Client absent » avec remarque ; « Refus de signer » ; « À poursuivre » signé ; envoi refusé → traits redessinés et zone utilisable (revue T12) ; redimensionnement ; sans script ; double envoi et coupure → un passage ; « 4G lente » sous 2 s ; axe sans violation, aucun défilement horizontal, cibles de 44 px (FR-032, SC-001, SC-002, SC-006) — Écart : réponse perdue puis renvoi (un seul passage) et cibles de 44 px (écran et phrases types) ajoutés après la revue ; « 4G lente » mesurée sur l'écran `terminer/` par `tests/e2e/test_field.py` ; coupure du réseau sans réponse : règle commune des envois (`core/field.js`), essayée par `test_field.py`.

**Checkpoint** : la fin signée fonctionne de bout en bout, la V1 garde toutes ses garanties.

## Phase 4: User Story 2 - Un objet court pour chaque intervention (P1)

**Goal**: l'objet saisi par le bureau, titre partout.

**Independent Test**: une demande avec objet et une sans : titres justes dans la liste, le planning, la fiche, le téléphone et le PDF.

- [x] T018 [US2] Champ `subject` dans `RequestForm` et `RequestUpdateForm` (`apps/interventions/forms.py`, gabarit `request_form.html`) : 80 caractères, espaces réduits, vide si seulement des espaces, journal de la modification ; tests `tests/interventions/test_create.py`, `test_edit.py` (FR-001, US2-3)
- [x] T019 [US2] Titre partout par `Intervention.title` : listes, planning, fiche, tableau de bord (libellé court tiré du titre), cartes du téléphone, titre du PDF à côté du numéro ; colonne « Objet » des exports tableur et CSV, neutralisée ; technicien en lecture seule ; tests (FR-002, FR-003, FR-027, FR-029)

## Phase 5: User Story 5 - Le bureau retrouve les signatures et le PDF les montre (P1)

**Goal**: la section « Passages et signatures » de la fiche et du PDF, avec les marques.

**Independent Test**: une intervention en deux passages, puis une correction du bureau : fiche et PDF montrent les deux passages et la marque.

- [x] T020 [US5] Corrections dans `apps/interventions/corrections.py` : la nouvelle ligne reprend le passage de l'ancienne ; tests `tests/interventions/test_office_corrections.py` : marque calculée après correction ou retrait (date, auteur), ajout → « ajouté après le dernier passage », compte rendu modifié → aucune marque, fin par le bureau → aucun passage (FR-016, FR-018)
- [x] T021 [US5] Fiche du bureau : section « Passages et signatures » (ordre, issue avec motif, preuve, nom, remarque, intervenant, date, image, marques, récapitulatif signé lu par `Summary`), requêtes en nombre fixe (revue T10) ; vue `interventions:visit_signature` (bureau, `no-store`, `nosniff`, 404 hors de l'intervention ou sans signature, 403 technicien) ; inventaire des routes ; tests (FR-017, FR-025)
- [x] T022 [US5] PDF dans `apps/exports/report.py` et `pdf.py` : section « Passages et signatures » (date et heure, issue, image et nom ou mention, marque ; ni remarque, ni motif, ni prix), lignes « ajouté après le dernier passage », caractères absents de la police remplacés (revue T7), image illisible remplacée par une mention, aucune section sans passage ; tests `tests/exports/` dont 10 photos et 3 passages sous 3 Mo (FR-026, FR-028, FR-033, SC-004, US5-4)

## Phase 6: User Story 3 - Écrire les travaux effectués plus vite (P2)

**Goal**: phrases types gérées par la Direction, ajoutées en un toucher, rappel de la dictée.

**Independent Test**: la Direction ajoute trois phrases ; un technicien en ajoute deux en deux touchers ; une phrase désactivée n'est plus proposée.

- [x] T023 [US3] Service et pages de la Direction `apps/interventions/views_phrases.py`, `urls_phrases.py` (incluses à `/reglages/phrases-types/` dans `config/urls.py`), gabarits : liste, ajout, modification, déplacement, désactivation, réactivation, 100 actives au plus sous verrou, journal ; onglet « Phrases types » de la rubrique « Paramètres » (`apps/core/sections.py`, nom de route seulement) ; inventaire des routes ; tests (Direction seulement, Bureau et technicien 403, limites) (FR-019, FR-031, SC-005)
- [x] T024 [US3] Compte rendu au téléphone : boutons des phrases actives, ajout côté serveur à la fin sur une nouvelle ligne avec la règle de D-039, phrase inactive ou inconnue refusée, trop long refusé sans changer le texte, rappel de la dictée (libellé qui place le curseur, aucun accès au micro) ; tests (FR-020 à FR-022, SC-007)

## Phase 7: User Story 4 - Étiqueter les photos (P3)

**Goal**: « Avant », « Pendant », « Après » à l'ajout et plus tard, repris dans le PDF.

**Independent Test**: une photo « Avant » et une sans étiquette : le PDF montre « Avant » pour la première seulement.

- [x] T025 [US4] Étiquette à l'ajout (`field:photos`), changement sur le terrain `field:photo_label` (intervention ouverte, photo visible par le terrain) et au bureau `attachments:label` (photos seulement, à tout statut), journal `attachment.label` ; légende du PDF « Photo n · Après · ajoutée le … par … » ; inventaire des routes ; tests (FR-023, FR-024)

## Phase 8: Téléphone après C2, accueil

- [x] T026 Après la fusion de C2 (`origin/main`) : `field/visit.html` ajusté à la structure s1-09 (fait à la fusion de C2 : sections, vignettes et corbeille, « Modifier » et matériel avec retour au rapport ; `field/end.html` retiré ; réglage fin et planches dans la PR suivante, 18.12.2026 : heures en carte, issue discrète tant qu'elle n'est pas choisie, vignette devant le nom des photos, écran de signature sans menu ni lien vers d'autres pages, TM-019), retouches de la fiche, des photos, du compte rendu et des messages de retrait dans les gabarits de C2, `field/end.html` retiré ; planches à côté de s1-09 et s1-08 (outillage du look, hors du dépôt) ; C2 en retard : une question à la session principale (revue T18)
- [x] T027 Accueil au téléphone (D-119) : blocs produits côté serveur selon le rôle ; tests négatifs du technicien (aucun bloc du bureau) ; fait dans la PR suivante (18.12.2026) : `tests/interventions/test_home_phone.py`, `tests/e2e/test_home_phone.py` (spécification 007, US5)

## Phase 9: Polish & Cross-Cutting Concerns

- [x] T028 [P] Données fictives (`seed_demo`, `seed_demo_planning`) : objets, passages signés, absents, refus, phrases types, étiquettes ; tests de la commande (FR-034) — Écart : phrases types et passages fictifs dans `seed_demo_planning`, pas dans `seed_demo` (la commande des comptes n'importe pas les interventions).
- [x] T029 [P] Documentation : décisions D-190 à D-199 (`docs/project/decisions.md`), modèle de menaces (signatures, limite de l'ajout seul), contrôles, runbook (retour arrière, revue T5), état du lot dans `docs/plans/backlog.md`, section F1 de `docs/plans/current.md`
- [x] T030 Contrôles complets : ruff, `makemigrations --check`, suite complète avec couverture, E2E, Gitleaks (image épinglée) ; GStack qa au navigateur, passe de sécurité, GStack review ; lecture de CodeQL après l'envoi — 18.12.2026 : ruff, `makemigrations --check`, suite complète avec couverture, E2E (40 réussis), QA au navigateur (score 99, deux points bas reportés), passe de sécurité (rien au-dessus de bas : 3 points corrigés, 1 noté au modèle de menaces), revue GStack propre. Après les fusions de `main` (C1 et C2, puis F3) : ruff, format, `makemigrations --check`, suite complète (2803 verts, couverture 97,19 % mesurée avant les fusions), E2E (42 réussis), revue GStack de chaque fusion (un point informatif corrigé), Gitleaks (image épinglée, tout l'historique) : aucune fuite ; CodeQL lu sur la PR 32.
- [x] T031 Converge : tâches cochées d'après le code livré et les tests exécutés ; écarts notés sur la tâche, écarts de fond dans `spec.md` — Écarts notés sur T002, T011, T017 et T028 ; écarts de fond dans `spec.md` : FR-006 (titre du récapitulatif) et FR-016 (compte rendu modifié après le dernier passage), après la passe de sécurité.

## Dependencies & Execution Order

- Phase 2 bloque tout. T009 dépend de T004 à T007 ; T013 de T009 et T012 ; T015 de T014 ; T017 de T013 à T016.
- US2 (Phase 4) dépend de T003 et T004 seulement. US5 (Phase 5) dépend de T009 et, pour la fiche du bureau, de C1 (T002). US3 et US4 dépendent de T004.
- Phase 8 attend C2 ; Phase 9 vient en dernier.
- Une seule PR ; implémentation séquentielle (un module principal, `apps/interventions`), sans parallélisation entre sessions.

## Analyse de cohérence (`/speckit-analyze`, 18.12.2026)

Spec, plan (avec sa revue R1 à R20), data-model, routes, recherche, guide et tâches relus ensemble : 34 exigences et 7 critères, tous couverts par au moins une tâche ; aucun point critique ni élevé ; constitution respectée (tests d'abord, droits côté serveur, données fictives, migration compatible).

- Moyen, corrigé : FR-004, FR-011, FR-012, FR-030 à FR-033 n'étaient cités par aucune tâche (couverts sans le dire) ; ajoutés à T004, T009, T013 à T017, T022 et T023.
- Bas, vérifié : FR-019 dit « Paramètres » : c'est le nom de la rubrique depuis la partie C1 du look (onglets « Entreprise » et « Horaires ») ; les phrases types y deviennent un troisième onglet.
- Bas, corrigé : FR-016 complétée par la marque « ajouté après le dernier passage » (R14) ; FR-005 par la règle de couverture (R15).
- Noté : FR-004 garde « la page de fin de la V1 devient l'écran » ; l'adresse change (`/terminer/`, R11) et l'ancienne y renvoie : même parcours pour l'intervenant.
- Noté : les traits reçus ne sont pas gardés (R16) ; la spec ne demandait que l'image (FR-014, FR-017).

## Revue technique GStack (`/gstack-plan-eng-review`, 18.12.2026)

Décisions R1 à R20 (détail et ledger dans `plan.md`) intégrées aux tâches T003 à T017, T020 à T022, T026 et T029 ; 19 tâches de revue (revue T1 à T19) citées sur les tâches. Aucun point critique ouvert ; TODO D14 (ajout seul dans la base) dans les « Suites » de la spec.
