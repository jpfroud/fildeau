# Tasks: Stabilisation de la V1

**Input**: Design documents from `specs/007-stabilisation-v1/` (spec, plan)
**Prerequisites**: plan.md, spec.md ; branche `t1-stabilisation` depuis `main`, PR vers `main`

**Tests**: demandés (constitution IV) : chaque tranche écrit ses tests avec le code ; tests négatifs (règles des motifs hors formulaire, technicien) ; E2E des parcours du téléphone.

**Organization**: le serveur d'abord (consigne du lot : US2, US3, US4), puis les photos dans le téléphone (US1), l'accueil au téléphone (US5) en dernier.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut avancer en parallèle (fichiers différents, sans dépendance)
- **[Story]** : US1 à US5 de la spec

## Phase 1: Setup

- [X] T001 Relire le parcours des photos (`photos.py`, `fieldwork.add_photos_from`, `views_field.photos`), la fin de passage (`EndForm`, `to_continue`, `end.html`), les intergiciels, le rapport PDF et les E2E du terrain ; base de test et conteneurs propres au lot ; suite de référence verte (1972 tests)

## Phase 2: User Story 2 - Motifs « À poursuivre » (P1)

- [X] T002 [US2] `ContinueAccess`, `Intervention.continue_access`, `Intervention.continue_photo`, contrainte de valeurs, `continue_reason_display` dans `apps/interventions/models.py` ; migration `apps/interventions/migrations/0007_continue_access_photo.py` ; `makemigrations --check`, `test_migration_safety`, `test_data_intact`
- [X] T003 [US2] Règles dans `fieldwork.to_continue` et `fieldwork.to_continue_from` (photo par le parcours des photos, jeton, intervention ouverte, journal) ; tests `tests/interventions/test_continue_reasons.py` (chaque règle refusée hors formulaire, raison ignorée pour un autre motif, photo liée et visible, rejeu, intervention close sans décodage, serveur occupé)
- [X] T004 [US2] `EndForm` (raison d'accès, photo, libellés, messages) dans `apps/interventions/forms_field.py` ; vue `end` (`multipart`, `non_atomic_requests`) dans `apps/interventions/views_field.py` ; gabarit `field/end.html` ; règle `:has()` dans `apps/core/static/core/site.css` ; tests de vue
- [X] T005 [US2] Affichage du motif et de la photo liée (« À reprogrammer », fiche du bureau, fiche du terrain, « Planifier ») ; tests ; E2E « À poursuivre » avec raison d'accès et photo

## Phase 3: User Story 3 - `HEAD`, logo, icône (P2)

- [X] T006 [P] [US3] `HeadAsGetMiddleware` (premier de `MIDDLEWARE`) et `refuse_head` sur les trois exports ; tests unitaires de l'intergiciel (contenu, flux, fichier fermé, `Content-Length`) et parcours de toutes les routes `GET` ; E2E brut sur gunicorn
- [X] T007 [P] [US3] `SiteSettings.logo_on_disk`, `base.html`, message de « Réglages » ; tests (et, au passage, aperçu et « Retirer le logo » de nouveau visibles : variable `current` de la vue masquée par celle du gabarit de base, renommée `saved`)
- [X] T008 [P] [US3] `favicon.svg`, `favicon-32.png`, `<link rel="icon">` ; tests (fichiers servis, lien présent sur la connexion et les pages)

## Phase 4: User Story 4 - Bornes (P2)

- [X] T009 [P] [US4] Index du journal, migration `apps/core/migrations/0004_auditentry_object_index.py` ; test du plan de requête
- [X] T010 [P] [US4] Plafond de 48 plages dans `fieldwork._check_worker_day` ; tests terrain, bureau, correction
- [X] T011 [P] [US4] `photos.decoding_turn` public ; logo du rapport dans le tour ; tests (tour pris, serveur occupé, rien gardé)
- [X] T012 [P] [US4] `mem_limit: 1g` sur `db` dans `deploy/compose.yaml` ; test du contrat de Compose ; runbook (mise en service sur le serveur : « Suites »)

## Phase 5: User Story 1 - Photos réduites dans le téléphone (P1)

- [X] T013 [US1] Réduction dans `apps/core/static/core/field.js` (`data-reduce`, préparation, paliers de qualité, repli sur l'original) ; `data-reduce` sur les champs de `PhotoForm` et de `EndForm` ; message de préparation dans `_send.html`
- [X] T014 [US1] E2E : photo de 12 Mpx en « 4G lente » en moins de 15 s (7,0 s), photo préparée de 700 Ko au plus et corps de la requête à peine plus, photo enregistrée de 2048 points au plus ; format lu par le navigateur et refusé par le serveur accepté après conversion ; photo illisible envoyée telle quelle

## Phase 6: User Story 5 - Accueil au téléphone (P3)

- [ ] T015 [US5] Si la partie C2 du lot look est dans `main` : accueil au téléphone (structure de la maquette s1-07), tests négatifs du technicien ; sinon, reporté (« Suites » de la spec, `current.md`). **Reporté le 18.12.2026** : C2 pas faite (la partie B2, PR 26, vient d'être fusionnée)

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T016 Suite complète, E2E, passage dans le navigateur local (téléphone et bureau), mesure en « 4G lente » (2099 tests, 2131 après la fusion de `main` ; 35 parcours E2E ; 7,0 s)
- [X] T017 Décisions D-150 à D-159, `docs/plans/current.md` (section T1), ligne d'état de T1 dans `backlog.md`, runbook (limite de la base), contrôles et modèle de menaces (`HEAD`, photo du motif)
- [X] T018 Revue GStack (2 remarques mineures, corrigées), alertes CodeQL (aucune), corrections poussées ; fusion de `main` ; PR 28 et fusion automatique (D-078)
