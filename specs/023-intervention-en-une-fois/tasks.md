# Tasks: Intervention en une fois

**Input**: Design documents from `specs/023-intervention-en-une-fois/` (spec.md, plan.md avec sa revue technique R0 à R4, research.md, data-model.md, contracts/routes.md, quickstart.md)
**Prerequisites**: plan.md (required), spec.md (required for user stories)

**Tests**: demandés (constitution : essais d'abord ; plan, « Tranches d'implémentation »). Chaque tranche commence par ses essais, qui doivent échouer avant le code.

**Organization**: tâches groupées par récit (US1 à US5 de spec.md), dans l'ordre des tranches du plan (1 cœur, 2 formulaires, 3 page, 4 journée de chacun, 5 E2E et captures) et des tâches de la revue (« Implementation Tasks » T1 à T4 de plan.md, notées « revue T1 » … pour ne pas les confondre avec les numéros ci-dessous).

Aucune migration, aucune étape sur le serveur (data-model.md). Essais dans les conteneurs jetables du lot (image `fildeau-dev`, PostgreSQL 18), E2E dans la police de la CI (image `fildeau-dev-cifonts`).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: peut tourner en parallèle (fichiers différents, sans dépendance sur une tâche inachevée)
- **[Story]**: récit de spec.md (US1 … US5)

## Path Conventions

Projet Django unique : `apps/`, `tests/` à la racine de la copie `fildeau-l4a`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: base à jour et état « avant » des écrans touchés

- [X] T001 Vérifier que `l4a-interventions` contient la dernière tête de `l1-surete-mots` (fusion 8568847, puis toute correction de L1 suivante) et que `git status` est propre dans la copie `fildeau-l4a`
- [X] T002 [P] Prendre les captures « avant » de « Nouvelle intervention » et de « Planifier » à 390, 820, 1180, 1280 et 1440 px (kit local, données fictives `seed_demo`) dans le dossier de notes partagé `passe-bureau/l4a/avant/` (jamais dans Git)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: cause « travail déjà fait », cause transmise au cœur de la planification, base commune des champs du rendez-vous (tranche 1 et début de la tranche 2)

**⚠️ CRITICAL**: aucun récit ne commence avant la fin de cette phase

- [X] T003 [P] Écrire les essais de la cause `ALREADY_DONE` dans `tests/notifications/test_planning.py` : `changes()` ne rend rien pour cette cause ; les causes `""` et `URGENT` gardent leur comportement (contrat de non-régression)
- [X] T004 Ajouter `ALREADY_DONE` dans `apps/interventions/extensions.py` et la condition dans `apps/notifications/planning.py` (`changes()` et `on_planning_changed`, qui ne ferme pas les urgences pour cette cause) jusqu'à ce que T003 passe
- [X] T005 Écrire l'essai de `plan_intervention(…, cause=…)` dans `tests/interventions/test_create_once.py` : la cause arrive à `extensions.planning_changed` ; sans cause, comportement inchangé
- [X] T006 Ajouter le paramètre `cause=""` à `plan_intervention` dans `apps/interventions/services.py` et le passer à `_plan_locked` (déjà prévu pour `plan_urgent`) ; les essais existants de la planification restent verts sans changement d'attente
- [X] T007 Extraire `AppointmentFields` (jours, moment, heures, intervenants, `clean()` qui construit l'`Appointment`) de `PlanForm` dans `apps/interventions/forms_planning.py` ; `PlanForm` en hérite avec son `version` et son préremplissage. Contrat de non-régression (plan.md, « 3. Essais ») : `tests/interventions/test_absences.py`, `test_continue_reasons.py`, `test_office_fieldwork.py`, `test_field_rights.py`, `test_billing_lists.py`, `tests/e2e/test_forms_frame.py` verts sans changement d'attente
- [X] T008 [P] Ajouter `agenda.parse_day(value)` dans `apps/interventions/agenda.py` (même règle que `day_from`, mais `None` si la valeur est fausse ou absente) et ses essais dans `tests/interventions/test_workers_day.py`

**Checkpoint**: base prête ; aucun écran n'a changé

---

## Phase 3: User Story 1 - Saisir et planifier en un seul envoi (Priority: P1) 🎯 MVP

**Goal**: « Enregistrer » crée l'intervention et, si la partie « Rendez-vous » est remplie, la planifie dans le même envoi, avec les mêmes règles, journal et notifications que « Planifier » (FR-001 à FR-008, FR-016, D-460, D-463)

**Independent Test**: au bureau, saisir une demande, un jour et deux intervenants, enregistrer : une seule intervention « Planifiée », journal dans l'ordre, intervenants notifiés ; sans rendez-vous, elle reste « À planifier » comme aujourd'hui

### Tests for User Story 1 ⚠️

- [X] T009 [P] [US1] Essais du service dans `tests/interventions/test_create_once.py` : sans rendez-vous → « À planifier » ; jour et intervenants → « Planifiée » et notifications ; jour seul ou intervenant seul → « À planifier » ; durée comptée enregistrée (revue T1 : version relue, aucune `StaleVersionError`) ; intervenant désactivé entre l'affichage et l'envoi → erreur et rien de créé (point de sauvegarde) ; ordre du journal (data-model.md) ; chevauchement ou absence d'un intervenant signalés après l'enregistrement, sans bloquer (FR-008)
- [X] T010 [P] [US1] Essais du jeton dans `tests/interventions/test_create_once.py` : même jeton, même auteur → l'intervention existante, même message ; autre auteur → refus « Ce formulaire a déjà servi : rechargez la page, puis recommencez. » (contracts/routes.md) ; course à deux connexions (`transaction=True`) → une seule intervention ; une autre `IntegrityError` est relancée (revue T2)
- [X] T011 [P] [US1] Essais des vues dans `tests/interventions/test_create_once.py` : `POST /interventions/nouvelle/` crée toujours par `create_and_plan`, avec ou sans rendez-vous (revue T3) ; une erreur garde tout ce qui est saisi et rouvre la partie « Rendez-vous », et l'avis des fichiers joints à renvoyer reste affiché (FR-015) ; messages du tableau de contracts/routes.md

### Implementation for User Story 1

- [X] T012 [US1] Créer `apps/interventions/creation.py` : `create_and_plan(data, *, appointment, workers, counted, done, token, actor) -> Created` (plan.md, « Design » étapes 1 à 7) ; version relue entre les étapes (revue T1) ; course du jeton reconnue par la contrainte `interventions_fieldsubmission_pkey` comme `apps/stock/services.py`, toute autre erreur relancée (revue T2) ; `FieldSubmission` écrit en dernier (data-model.md, `FieldSubmission.token`)
- [X] T013 [US1] Ajouter `NewAppointmentForm(AppointmentFields)` dans `apps/interventions/forms_planning.py` avec `counted` (même analyse que `CountedForm`, D-262) et `token` (champ caché, `INCOMPLETE` comme `FieldForm`) ; partie facultative : vide → aucun rendez-vous
- [X] T014 [US1] Brancher `views.create` dans `apps/interventions/views.py` : les trois formulaires, `create_and_plan` toujours (revue T3), messages de contracts/routes.md et avertissements de chevauchement et d'absence repris de `views_planning._report` (FR-008), rejeu → redirection vers l'intervention existante ; contrat de non-régression : `tests/interventions/test_create.py` vert sans changement d'attente (FR-019)
- [X] T015 [US1] Créer `apps/interventions/templates/interventions/planning/_appointment.html` (jours, moment, heures) et l'inclure dans `plan.html` et dans le bloc « Rendez-vous » de `request_form.html` (`details` fermé par défaut, ouvert sur erreur) ; conventions du balayage L2 (champ commun, « (facultatif) », `cta`) ; champs d'heure et de jour alignés par le bas (défaut I-2, plan.md « Gabarits et styles »)
- [X] T016 [US1] Styles de la partie repliable et de l'alignement par le bas dans `apps/core/static/core/site.css` : mise en page en flux, cibles de 44 px au téléphone, aucune largeur au pixel

**Checkpoint**: US1 complète et vérifiable seule (MVP)

---

## Phase 4: User Story 2 - Voir la journée de chacun avant d'enregistrer (Priority: P1)

**Goal**: à côté de chaque nom, la journée de la personne au jour choisi (absence sans motif, autres rendez-vous, « Disponible » aux conditions de la spéc. 002), mise à jour quand le jour change, sans jamais bloquer (D-032) ni deviner (D-077) ; même liste dans « Planifier » (D-464)

**Independent Test**: choisir un jour où un intervenant est absent et un autre déjà pris : les deux lignes s'affichent sans le motif ; changer de jour met la liste à jour ; « Planifier » montre la même liste

### Tests for User Story 2 ⚠️

- [X] T017 [P] [US2] Essais dans `tests/interventions/test_workers_day.py` : `worker_lines` rend les lignes de la vue du jour sans le motif d'absence ; « Disponible » seulement aux conditions de la spéc. 002 ; la vue du jour garde ses lignes avec motif (`tests/interventions/test_agenda.py` vert sans changement d'attente) ; fragment : `start_date` faux → lignes sans journée, `intervention=<numéro>` inconnu → 404, intervenant affecté puis désactivé encore listé (revue T4) ; nombre de requêtes fixe quel que soit le nombre d'intervenants (`django_assert_max_num_queries`)

### Implementation for User Story 2

- [X] T018 [US2] Extraire `worker_lines(day, *, reasons)` de `agenda.day` dans `apps/interventions/agenda.py` et rendre `_absence_line` sans parenthèses quand le motif est tu dans `apps/interventions/availability.py`
- [X] T019 [US2] Ajouter la vue `workers_day` (GET, `access_policy("office")`, requête de `PlanForm` reprise, revue T4) dans `apps/interventions/views_planning.py` et la route `intervenants-du-jour/` (`interventions:workers_day`) dans `apps/interventions/urls.py`
- [X] T020 [US2] Créer `apps/interventions/templates/interventions/planning/_workers.html` (cases des intervenants, ligne de la journée liée par `aria-describedby`) et l'utiliser dans `plan.html` et `request_form.html` ; `hx-get` sur `workers_day`, `hx-trigger="change"` sur le premier jour, `hx-include` des cases cochées (cochées gardées)
- [X] T021 [US2] Styles des lignes de la journée dans `apps/core/static/core/site.css` (passent sous le nom au téléphone, mise en page seulement)

**Checkpoint**: US1 et US2 fonctionnent chacune seule

---

## Phase 5: User Story 3 - « Travail déjà fait » (Priority: P1)

**Goal**: la case met l'intervention « Terminée » dans le même envoi, prête pour « À facturer », sans notification ni heures créées (D-461)

**Independent Test**: cocher la case avec un jour passé, un intervenant et une durée comptée : « Terminée », aucune notification, visible dans « À facturer »

### Tests for User Story 3 ⚠️

- [X] T022 [P] [US3] Essais dans `tests/interventions/test_create_once.py` : jour après aujourd'hui à Genève (`timezone.localdate()`) → « Un travail déjà fait ne peut pas être daté après aujourd'hui. » ; sans jour ou sans intervenant → « Pour un travail déjà fait, indiquez le jour et qui l'a fait. » ; cas valide → « Terminée », journal complet, aucune notification, aucune heure créée, ligne dans « À facturer »

### Implementation for User Story 3

- [X] T023 [US3] Ajouter `already_done` et ses règles à `NewAppointmentForm` dans `apps/interventions/forms_planning.py`
- [X] T024 [US3] Dans `apps/interventions/creation.py` : `plan_intervention(…, cause=ALREADY_DONE)` puis `billing.apply(COMPLETE)` avec la version relue (revue T1) ; case et texte d'aide dans `_appointment.html`

**Checkpoint**: US1, US2 et US3 fonctionnent chacune seule

---

## Phase 6: User Story 4 - Préremplir depuis le planning (Priority: P2)

**Goal**: `?jour=…&personne=…&moment=…&debut=…&fin=…` préremplit la partie « Rendez-vous » et l'ouvre dès qu'une valeur est juste ; valeurs fausses ignorées sans erreur (contracts/routes.md, R6)

**Independent Test**: ouvrir l'adresse avec un jour, une personne et « matin » : partie ouverte et remplie ; avec des valeurs fausses, la page s'ouvre comme d'habitude

### Tests for User Story 4 ⚠️

- [X] T025 [P] [US4] Essais dans `tests/interventions/test_create_once.py` : chaque paramètre juste, faux, absent ou répété (première valeur juste retenue) ; `moment=heure` avec et sans `debut`/`fin` ; personne inactive ou inconnue ignorée ; noms des paramètres figés (contrat envoyé au lot L4b) ; valeurs de `moment` tirées d'`AppointmentSlot`

### Implementation for User Story 4

- [X] T026 [US4] Ajouter `prefill(query)` dans `apps/interventions/forms_planning.py` et l'utiliser dans `views.create` (GET) pour les valeurs initiales et l'ouverture de la partie

**Checkpoint**: tous les récits fonctionnels sont en place

---

## Phase 7: User Story 5 - Bureau seulement, toutes les tailles (Priority: P1)

**Goal**: Bureau et Direction seulement, vérifié côté serveur ; technicien et sous-traitant refusés partout, jamais de prix ; écrans justes de 390 à 1440 px (FR-017, FR-018, TM-095 à TM-097)

**Independent Test**: technicien et sous-traitant reçoivent 403 sur les deux routes ; parcours au téléphone et au bureau sans débordement

- [X] T027 [P] [US5] Essais négatifs dans `tests/interventions/test_create_once.py` et `tests/interventions/test_workers_day.py` : technicien et sous-traitant → 403 sur `GET`/`POST /interventions/nouvelle/` et `GET /interventions/intervenants-du-jour/` ; aucune journée d'une autre personne dans une réponse refusée (TM-095) ; `tests/test_access_inventory.py` vert
- [X] T028 [US5] E2E `tests/e2e/test_create_once.py` à 390 et 1280 px dans la police de la CI : saisir et planifier, la journée se met à jour au changement de jour, double clic sur « Enregistrer » → une seule intervention, « Travail déjà fait », aucun défilement de côté ; tests lus via `section_tab` de `tests/e2e/shell.py` si un onglet compte

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T029 [P] Menaces TM-095 (journée d'autrui vue par un mauvais compte), TM-096 (double envoi et notifications) et TM-097 (paramètres d'adresse détournés) dans `docs/security/threat-model.md`
- [X] T030 [P] Section L4a de `docs/plans/current.md` (état, essais réellement passés, « Pour JP » : rien d'attendu côté serveur) et décisions éventuelles D-465 à D-469 dans `docs/project/decisions.md`
- [X] T031 Parcours à la main de `specs/023-intervention-en-une-fois/quickstart.md` et captures « après » à 390, 820, 1180, 1280 et 1440 px dans `passe-bureau/l4a/apres/` du dossier de notes partagé (jamais dans Git)
  - Fait (22.12.2026) : 25 captures « après » (nouvelle intervention, partie « Rendez-vous » préremplie, « Planifier » avec « Heures précises », journal), aucune page ne défile de côté, cibles d'au moins 44 px à 390. Les étapes 1 à 8 du parcours sont couvertes par les essais nommés (unitaires de `test_create_once.py` et `test_workers_day.py`, E2E de `tests/e2e/test_create_once.py`) ; pas de parcours au navigateur fait à la main en plus.
- [ ] T032 Contrôles avant l'envoi : `ruff check` et `ruff format --check`, essais des applications touchées (`tests/interventions`, `tests/notifications`, E2E touchés), Gitleaks sur un clone nu, aucun nom ni chemin local dans les lignes ajoutées, aucun nom tiré des maquettes
- [X] T033 Revue GStack du diff (`/gstack-review`), constats intégrés à ces documents, puis PR selon la consigne de la session principale
  - Fait (22.12.2026) : un constat informatif corrigé (journal au téléphone, valeur effacée), voir `plan.md`, « GSTACK REVIEW REPORT » ; PR en brouillon vers `affichage-groupe`, sans fusion automatique, comme L1.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)** : aucune dépendance ; T002 avant tout changement d'écran
- **Foundational (Phase 2)** : après Setup ; bloque tous les récits
- **US1 (Phase 3)** : après Phase 2 ; MVP
- **US2 (Phase 4)** : après Phase 2 ; T020 touche `request_form.html` et `plan.html` après T015
- **US3 (Phase 5)** : après US1 (même service, même formulaire)
- **US4 (Phase 6)** : après US1 (même vue et même formulaire)
- **US5 (Phase 7)** : T027 dès Phase 2 ; T028 après US1 à US4
- **Polish (Phase 8)** : après les récits voulus

### Within Each User Story

- Essais écrits d'abord et en échec, puis le code ; un commit par tranche
- Service avant formulaire, formulaire avant vue, vue avant gabarit

### Parallel Opportunities

- T003 et T008 (fichiers différents) ; T009, T010 et T011 (mêmes essais, sections différentes, écrits ensemble) ; T017 pendant la phase 3 ; T029 et T030
- Au plus un sous-agent par session : en pratique, implémentation séquentielle (plan.md, « Parallélisation »)

---

## Parallel Example: User Story 1

```bash
# Essais du récit 1 écrits ensemble, puis lancés dans un conteneur jetable du lot :
pytest tests/interventions/test_create_once.py -k "service or token or views"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 puis Phase 2
2. Phase 3 (US1) : saisir et planifier en un envoi
3. **STOP et VALIDER** : essais de US1, puis parcours à la main du quickstart (étapes 1 à 3)

### Incremental Delivery

1. US1 → US2 (journée de chacun) → US3 (déjà fait) → US4 (préremplissage) → US5 (droits, tailles, E2E)
2. Chaque tranche : essais verts, commit, fusion de `origin/main` et de la dernière tête de L1 si elle a bougé

## Notes

- [P] = fichiers différents, sans dépendance
- Vérifier que les essais échouent avant le code
- Les captures restent hors de Git (dépôt public) ; aucun nom réel ni détail d'infrastructure dans les essais
- Ne jamais présenter une étape comme faite sans l'avoir observée

## Phase 9: Reprise après la relecture de la PR 77 (22.12.2026)

**But** : la partie « Rendez-vous » toujours ouverte (D-467) et une page plus courte, sur deux colonnes dès 1024 px (D-468, FR-020 à FR-022, SC-008), demandées par la session principale après les captures de la PR 77.

- [X] T034 [US4] Essais d'abord : partie toujours ouverte et vide sans paramètre, `prefill` qui rend les seules valeurs initiales, trois groupes puis le bouton, « Facture » repliée jusqu'à une valeur ou une erreur, « Pièces jointes » repliables au téléphone seulement, aide de « Travail déjà fait » en une phrase, dans `tests/interventions/test_create_once.py` ; journée en mots courts, moments réunis, vue du jour inchangée, dans `tests/interventions/test_workers_day.py`
- [X] T035 [US4] Gabarit en trois groupes, carte « Rendez-vous » toujours ouverte, parties repliables `details.fold`, bouton collé en bas dans `apps/interventions/templates/interventions/request_form.html` ; `Picker.filled` dans `apps/directory/pickers.py` ; `prefill` sans « ouverte » dans `apps/interventions/forms_planning.py` et `apps/interventions/views.py`
- [X] T036 [US2] Journée en mots courts (`DayWork.brief`), rendez-vous du jour sur une ligne et lignes identiques réunies pour la seule liste des intervenants, dans `apps/interventions/availability.py` et `apps/interventions/agenda.py` (la vue du jour garde les siennes)
- [X] T037 [US5] Mise en page dans `apps/core/static/core/site.css` : grille dès 64rem (colonne de droite un peu plus large dès 80rem), paires sur une ligne (`.field-row.pair`, `.field-row.compact`), choix à la suite ou en colonnes, aides de champ court sur toute la largeur, liste des intervenants serrée, bouton collé avec sa marge de défilement ; repli au téléphone dans `apps/core/static/core/field.js` ; paires dans les gabarits de `apps/directory/templates/directory/pickers/`
- [X] T038 [US5] Mesures avec dix intervenants et un jour choisi (outil hors dépôt, données de démonstration) : 3 954 px à 390, 3 816 à 440, 3 217 à 820, 2 328 à 1024, 2 200 à 1180, 1 945 à 1280, 1 825 à 1440 ; « Planifier » de 1 226 à 1 846 px (la grille en deux colonnes ne vaut que pour le formulaire en groupes : les autres formulaires « request-form » gardent leur carte de 46 rem, vu par l'E2E de `test_forms_frame.py`) ; le champ qui reçoit le focus reste au-dessus du bouton
- [X] T039 [US5] E2E adapté (`_appointment_open`) et nouvel essai de la page courte (hauteur à dix intervenants, parties repliées, paires, deux colonnes, focus au-dessus du bouton) dans `tests/e2e/test_create_once.py`, lancé dans la police de la CI
- [X] T040 Captures à 1280, 1024, 440 et 390 px (et 820, 1180, 1440 pour la règle des PR) dans `passe-bureau/l4a/nouvelle-apres/` du dossier de notes partagé, envoyées à la session principale avec les hauteurs
- [X] T041 [US5] Retouches de la relecture (D-468) : e-mail du demandeur seul sur sa ligne (`field wide`) et téléphone du contact de 11,5 rem dans `apps/directory/templates/directory/pickers/` (largeur revue par le lot L8 : le nom prend la plus grande part, D-468), libellé de la désignation qui suit la nature du lieu par `:has()` (et `LocationForm` de la fiche du lieu), formats une fois et qui voit chaque fichier (`AttachmentForm(formats_above=True)` dans `views.create` et `intake.views.create_request`), écart sous la rangée alignée et aucun « · » devant une pastille (`core/_head_context.html`) ; essais dans `tests/interventions/test_create_once.py`, `tests/directory/test_views.py`, `tests/core/test_head_context.py` et l'E2E de la page courte
- [X] T042 Règle commune du lot L2 : le bouton de « Modifier l'intervention » s'appelle « Enregistrer », « Annuler » à sa droite (`request_form.html`) ; les autres règles du lot L2 (aide à droite, « Voir tout », `data-page-head`) ne touchent aucune page du lot pour l'instant, revues à la reprise d'`affichage-groupe-2`

## Phase 10: Concierge de l'immeuble (demande A10, 22.12.2026)

**But** : le concierge noté une fois sur l'immeuble, montré par chaque intervention de cet immeuble (US6, FR-023 à FR-027, SC-009, D-616 à D-618). T045 à T047 attendent la version des écrans de t1 (branche `l4a-ios`) dans le groupe, au signal de la session principale.

- [X] T043 [US6] Essais d'abord (`tests/directory/test_concierge.py`), puis `Building.concierge` (migration `directory` 0002, ajout seul), `services.set_concierge`, sélecteur « concierge » (`pickers/concierge.html`, préfixe dans `views_suggest.py`), « Modifier l'immeuble », fiches de l'immeuble et de la personne (FR-023)
- [X] T044 [US6] Essais d'abord (`tests/intake/test_proposals.py`, `test_views.py`, `test_services.py`), puis le concierge en plus du contact dans `apps/intake/proposals.py` (téléphone de chacun près de son nom), trois colonnes d'ajout (migration `intake` 0004) effacées au traitement, ligne « Concierge » de la fiche d'un bon (FR-024)
- [X] T045 [US6] « Concierge de l'immeuble » sous le contact dans « Nouvelle intervention » et sa modification (même sélecteur, prérempli par l'immeuble et par un bon via `initial_for`), rôle « Concierge » qui remplit l'immeuble sans double saisie, saisie depuis le planning comprise (FR-025)
- [X] T046 [US6] Ligne « Concierge » (nom, téléphone, « Appeler ») sur la carte du contact des fiches du bureau, du technicien et du sous-traitant, jamais deux fois la même personne ; carte d'urgence sans contact seulement (FR-026, maquette s1-08)
- [X] T047 [US6] Essais négatifs : le technicien ne lit le concierge que sur ses interventions, le sous-traitant sur aucune (il ne voit aucun dépannage) ; répertoire et fragments refusés aux deux (`tests/interventions/test_concierge.py`, carte d'urgence dans `tests/notifications/test_views.py`) (FR-027)

## Analyse (/speckit-analyze, 22.12.2026)

Corrections appliquées sans question (consigne d'autonomie de JP, 18.12.2026) : C1 (FR-008, avertissements après la création : T009, T014), C2 (FR-019, `tests/interventions/test_create.py` : T014), C3 (FR-015, avis des fichiers joints : T011), U1 (chemin exact de T003), U2 (aujourd'hui à Genève : T022). Aucun problème critique ; couverture 26/26 exigences.
