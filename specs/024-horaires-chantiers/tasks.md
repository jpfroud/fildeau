---

description: "Tâches de la spécification 024 : moment des étapes de chantier et ouvriers prévenus"
---

# Tasks: Moment des étapes de chantier et ouvriers prévenus

**Input**: Documents de conception de `specs/024-horaires-chantiers/`

**Prerequisites**: [plan.md](plan.md) (avec sa revue technique GStack, RV0 à RV9, tâches T1 à T8 de la revue et « Ordre avec le lot L5 »), [spec.md](spec.md), [research.md](research.md) (R1 à R12), [data-model.md](data-model.md), [contracts/ui.md](contracts/ui.md), [contracts/crew-notify.md](contracts/crew-notify.md), [quickstart.md](quickstart.md)

**Tests**: demandés (tests d'abord). Chaque histoire écrit ses essais avant son code ; sur le poste, seulement les essais touchés ([quickstart.md](quickstart.md)) ; la suite complète est celle de la CI. Aucun essai ne dépend de la date du jour : dates et heures fixées, celles des objets créés comprises.

**Organization**: tâches groupées par histoire (US1, US2, US3 et US5 en P1, US4 en P2), chacune livrable et vérifiable seule.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut se faire en parallèle (fichiers différents, aucune dépendance en cours)
- **[Story]** : histoire servie (US1 à US5)
- Chemins depuis la racine du dépôt

## Phase 1: Setup (mise en place)

**Purpose**: champs, migrations et sortes nouvelles ; ajouts seulement (FR-023, D-071).

- [X] T001 Lire les migrations de `main` (`git log origin/main -- apps/worksites/migrations apps/notifications/migrations`) : si le lot L5 est fusionné, numéroter après sa `0006` ; noter les numéros retenus pour `apps/worksites/migrations/00NN_step_moment.py` et `apps/notifications/migrations/00NN_crew_kinds.py` ; réserver un port du kit dans `.local/recette-look/` (hors dépôt ; pas 8807, pris par F13) (plan « Ordre avec le lot L5 », RV4)
  - Fait (22.12.2026) : L5 n'est pas fusionné ; numéros retenus `0004_step_moment` (chantiers, après `0003_step_announced_end` de `main`) et `0009_crew_kinds` (notifications, après `0008_vehicles`) ; le lot fusionné en second renumérote (RV4). Puis L5 fusionné dans cette branche (22.12.2026, demande de la session principale : 024 part de `l5-chantiers`) : la migration devient `0007_step_moment`, après `0006_document_step` de L5 ; `0009_crew_kinds` ne change pas (L5 n'ajoute rien aux notifications). Aucun kit de plus (poste à 100 %) : essais dans le conteneur d'outillage du kit F13 sur une base à part (`f024`) ; le look (T041) reprend le port 8807 une fois F13 livré.
- [X] T002 Ajouter `Step.slot`, `Step.start_time` et `Step.end_time` (data-model.md, Step.slot, Step.start_time, Step.end_time) et les contraintes `worksites_step_slot_known` et `worksites_step_slot_times` (data-model.md, Step : contraintes) dans `apps/worksites/models.py`, puis la migration `apps/worksites/migrations/00NN_step_moment.py` (`AddField` × 3, `db_default` « journee » pour `slot`, `AddConstraint` × 2)
- [X] T003 [P] Ajouter les cinq sortes `crew_added`, `crew_removed`, `crew_moved`, `site_cancelled`, `site_restored` (data-model.md, Notification.kind) à `apps/notifications/models.py` (`Kind`, `KINDS` : textes de l'appareil, cible la fiche du chantier) et la migration `apps/notifications/migrations/00NN_crew_kinds.py` (choix du champ seulement)
- [X] T004 Étendre `tests/test_migration_safety.py` aux deux migrations : ajouts seulement ; une étape créée sans les colonnes nouvelles vaut « journee » ; `makemigrations --check` sans changement
  - Fait : `tests/test_migration_safety.py` couvre déjà toutes les migrations du projet (ajouts seulement, `makemigrations --check`) ; l'étape insérée par la version d'avant est dans `tests/worksites/test_steps.py` (`test_a_row_inserted_by_the_previous_version_is_a_whole_day`).

---

## Phase 2: Foundational (fondations, bloquantes)

**Purpose**: règle unique du moment et registre des étapes enrichi, avant toute histoire.

**⚠️ CRITICAL**: aucune histoire avant la fin de cette phase.

- [X] T005 [P] Essais d'abord : dans `tests/interventions/test_planning_views.py`, les messages du créneau d'un rendez-vous restent mot pour mot ; dans `tests/interventions/test_step_moment_planning.py`, `slot_errors` (« Choisissez un moment. », heures manquantes, fin avant début, heures sans « Heures précises ») et `StepMoment` : `window` (séparation à la fin de la plage du matin, sinon au début de l'après-midi, sinon à midi), `occupies`, `when`, `in_a_sentence` (R2, R3, R4)
- [X] T006 Extraire `appointments.slot_errors(slot, start_time, end_time, missing=...)` de `Appointment.validate` dans `apps/interventions/appointments.py` ; `Appointment.validate` l'appelle, ses messages ne changent pas (R2)
- [X] T007 Écrire `StepMoment` (data-model.md, StepMoment : slot, start_time, end_time, all_day, window, occupies, when, in_a_sentence) dans `apps/interventions/appointments.py`, à côté des créneaux ; mots tirés de `SHORT`, `IN_A_SENTENCE` et de l'écriture des heures des rendez-vous ; horaires reçus en valeurs (RV5, RV8, R3)
- [X] T008 Écrire `opening(first, last)` dans `apps/interventions/planning.py` : jours ouverts et demi-journées ouvertes par jour de la semaine, d'une seule lecture des horaires ; `open_days` s'appuie dessus (R4, RV8)
- [X] T009 Ajouter `SiteSpan.moment` (data-model.md, SiteSpan.moment ; défaut « Toute la journée ») dans `apps/interventions/sites.py` ; `apps/worksites/provider.py` le remplit depuis l'étape déjà lue ; `tests/worksites/test_provider.py` garde ses nombres de requêtes
- [X] T010 Contrat « Toute la journée » (RV7, FR-004, SC-003) : lancer sans en changer une valeur les essais existants du planning (`tests/interventions/test_week.py`, `test_planning_sites.py`, `test_availability.py`, `test_agenda.py`), de l'avertissement (`test_planning_sites.py`), des heures (`tests/timesheets/test_sites.py`, `test_sites_many.py`, `test_days.py`) et des notifications (`tests/notifications/`) ; chaque histoire ajoute ensuite le cas « Toute la journée » de sa règle
  - Fait : 295 essais du planning, de la disponibilité, du mois, des heures, du registre des chantiers et des migrations passent sans changement ; dossiers `tests/worksites`, `tests/notifications` et `tests/subcontractors` relancés après US1.

**Checkpoint**: règle du moment, lecture unique des horaires et registre prêts ; essais existants verts.

---

## Phase 3: User Story 1 - Le bureau met une étape le matin, l'après-midi ou à des heures précises (Priority: P1) 🎯 MVP

**Goal**: la Direction et le Bureau règlent le moment d'une étape ; le terrain ne le peut pas ; l'historique le garde.

**Independent Test**: régler « Matin » puis « Heures précises » sur une étape, lire la frise et l'historique ; un envoi d'un technicien ou d'un sous-traitant est refusé sans rien changer.

### Tests for User Story 1 ⚠️

- [X] T011 [P] [US1] Dans `tests/worksites/test_steps.py` : valeurs et défaut (data-model.md, Step.slot), heures exigées seulement avec « Heures précises » (data-model.md, Step.start_time, Step.end_time), contraintes en base, `add_step` sans moment → « journee » ; journal `worksite.step_add` et `worksite.step_update` avec le moment en toutes lettres (FR-001, FR-007)
- [X] T012 [P] [US1] Dans `tests/worksites/test_office_gestures.py` : ajout et modification par la Direction et le Bureau, erreurs sous le champ sans perdre la saisie (FR-006), aide des jours passés pour une étape commencée (FR-002), historique « Moment de l'étape « … » modifié » (FR-007) ; dans `tests/worksites/test_views_field.py` : technicien et sous-traitant refusés (403) sans rien changer, « Fin annoncée » qui ignore des champs du moment ajoutés à la main (FR-003, FR-021)
  - Note : les refus du sous-traitant et l'annonce de fin vivent dans `tests/subcontractors/test_gestures.py` et `test_announce.py`, où sont ses comptes d'essai.

### Implementation for User Story 1

- [X] T013 [US1] Ajouter « Moment » (boutons radio, « Toute la journée » coché par défaut) et « Heure de début », « Heure de fin » à `StepForm` dans `apps/worksites/forms.py`, validés par `slot_errors` (data-model.md, Step.slot, Step.start_time, Step.end_time) ; `Step.clean` dans `apps/worksites/models.py` l'appelle aussi
- [X] T014 [US1] Passer le moment dans `add_step` (moment par défaut « journee ») et `update_step` de `apps/worksites/services.py` ; écrire le moment au journal (« Gros œuvre (14.12 – 18.12.2026, le matin) » ; champ `moment` de `step_update`)
- [X] T015 [US1] Écrire l'historique « Moment de l'étape « … » modifié : toute la journée → le matin » dans `apps/worksites/sheets.py` (`FIELD_NAMES` et texte de l'entrée)
- [X] T016 [US1] Mettre à jour les gabarits de `apps/worksites/templates/worksites/` : formulaire d'étape (aide sous « Moment » et sous les heures, aide des jours passés, aide sous « Libellé » qui rappelle qu'il est lu par l'équipe et dans ses messages : SC-005) et frise de la fiche (« 14.12 – 18.12.2026 · Matin ») (contracts/ui.md, FR-013) ; classes `stp-` dans `apps/core/static/core/site.css`, sans réglage au pixel
  - Fait : aucune classe nouvelle ; le formulaire reprend la mise en page du créneau d'un rendez-vous (`field`, `field-row`, `narrow`, `radios`, `hint`), la frise sa ligne `ws-line`.
- [X] T017 [US1] Tâche conditionnelle, faite par le lot fusionné en second (RV4) : moment par ligne dans `PlannedStepForm` (`apps/worksites/forms.py`, liste déroulante, « Toute la journée » par défaut) et passage à `add_step` dans `create` (`apps/worksites/views.py`) ; un envoi sans ces champs crée des étapes « Toute la journée » ; essai de « Nouveau chantier » de L5 étendu — Fait après la fusion de L5 (0cded30) : liste « Moment » et deux heures par rangée, contrôlées seulement pour une rangée qui a ses dates (D-413) ; une rangée envoyée sans ces champs est « Toute la journée » ; `create` passe le moment à `add_step` ; classe `stp-plan-moment` ; essais ajoutés à `tests/worksites/test_usual_steps.py`. L'enregistrement des messages autour de la création reste à T034.

**Checkpoint**: le moment se règle et se lit sur la fiche ; terrain refusé.

---

## Phase 4: User Story 2 - Le planning du bureau montre la partie du jour occupée et ce qui reste libre (Priority: P1)

**Goal**: jours occupés selon le moment, demi-barres de largeur exacte, jour et mois avec le moment, « Disponible » l'après-midi, avertissement de D-275 qui suit le moment.

**Independent Test**: une étape « Matin » : demi-barres le matin de la semaine, après-midi libre ; vue du jour « Sur chantier le matin » puis « Disponible » ; planifier un dépannage l'après-midi sans avertissement.

### Tests for User Story 2 ⚠️

- [X] T018 [P] [US2] Dans `tests/interventions/test_step_moment_planning.py` : jours occupés (FR-008 : matin seul, après-midi seul, aucun horaire, jour fermé) ; demi-barres de la semaine : début et largeur exacts, jamais allongées dans l'après-midi libre (RV1), heures précises qui passent la séparation, flèches sur la première et la dernière barre, libellé abrégé et infobulle entière (FR-009) ; cas « Toute la journée » égal à aujourd'hui
- [X] T019 [P] [US2] Dans `tests/interventions/test_availability.py` : lignes « Sur chantier le matin : … » et « Sur chantier 10:00–15:30 : … » dans l'ordre de la journée, « Disponible » l'après-midi dans les cas de SC-002 (horaires de l'entreprise saisis ou non, personne à demi-journées, rendez-vous sans heure précise le même jour), retour anticipé seulement pour « Toute la journée » (data-model.md, DaySite.moment ; FR-011) ; dans `tests/interventions/test_agenda.py` : mois « (matin) » (FR-010) — Fait : le mois « (matin) » est essayé dans `tests/interventions/test_step_moment_planning.py` (`test_the_month_says_the_moment_beside_the_name`), avec les autres pages du planning.
- [X] T020 [P] [US2] Dans `tests/interventions/test_planning_sites.py` : avertissement de D-275 seulement les jours où le moment de l'étape chevauche le créneau du rendez-vous, avec le moment dans le texte (FR-024, contracts/ui.md) — Fait : essais dans `tests/interventions/test_step_moment_planning.py` (`test_the_alert_follows_the_moment_of_the_step`, `test_a_whole_day_step_still_warns_for_any_appointment`), à côté des autres pages de l'US2.

### Implementation for User Story 2

- [X] T021 [US2] Faire suivre le moment à `site_days` (R4) et à `_bars` (une barre par jour occupé, sur les moitiés couvertes, largeur exacte : pas d'allongement pour le libellé, RV1, R5) dans `apps/interventions/planning.py`
- [X] T022 [US2] Ajouter `DaySite.moment` et sa fenêtre (data-model.md, DaySite.moment) dans `apps/interventions/availability.py` ; `lines_for` (ordre, texte du moment, retour anticipé limité à « Toute la journée ») ; `free_ranges` retire la fenêtre (R6)
- [X] T023 [US2] Écrire le moment au jour et au mois dans `apps/interventions/agenda.py` (FR-010)
- [X] T024 [US2] Faire suivre le moment à `_site_alerts` dans `apps/interventions/absences.py` (chevauchement par `StepMoment.window` et le créneau du rendez-vous ; texte « (étape « … », le matin) ») (FR-024)
- [X] T025 [US2] Mettre à jour les gabarits de la semaine, du jour et du mois dans `apps/interventions/templates/interventions/` (demi-barres, heures écrites, infobulle) ; classes `stp-` dans `apps/core/static/core/site.css` — Fait : la semaine (`planning/_week.html`, heures dans la barre et l'infobulle, classe `stp-when`) ; le jour et le mois reçoivent leur texte tout fait d'`availability.py` et d'`agenda.py`, leurs gabarits ne changent pas. Série du 22.12.2026 dans le kit (interventions, heures des chantiers, chantiers, sous-traitants, frontières, migrations, pages, horloge) : 2782 réussis.

**Checkpoint**: le planning du bureau montre ce qui reste libre ; avertissement juste.

---

## Phase 5: User Story 3 - Le technicien et le sous-traitant voient l'heure de leur chantier (Priority: P1)

**Goal**: accueil et planning du terrain avec le moment, dans l'ordre de la journée, sans prix, facturation ni régie.

**Independent Test**: un technicien avec une étape de 13:30 et un dépannage de 8:00 voit le dépannage d'abord ; le sous-traitant voit ses étapes seulement.

### Tests for User Story 3 ⚠️

- [X] T026 [P] [US3] Dans `tests/interventions/test_home_phone.py` et `tests/interventions/test_field_screens.py` : ordre de la journée (clé des rendez-vous, « Toute la journée » en tête, étape avant dépannage à égalité, R7), « Matin » et « 10:00–15:30 » écrits (FR-012) ; dans `tests/interventions/test_field_rights.py` : ni prix, ni facturation, ni régie avec une étape partielle (FR-021) ; dans `tests/subcontractors/test_home.py` : ses étapes seulement, avec le moment — Fait : ordre du jour (accueil et semaine) et égalité étape avant dépannage dans `tests/interventions/test_home_phone.py` (la semaine y est lue par `worker_week`, plutôt que dans `test_field_screens.py`) ; FR-021 avec une étape du matin dans `test_field_rights.py` ; sous-traitant dans `tests/subcontractors/test_home.py`.

### Implementation for User Story 3

- [X] T027 [US3] Fondre cartes d'étape et dépannages du jour en une liste triée dans `_with_sites`, `site_lists` et `SiteCard` de `apps/interventions/planning.py` (R7) — Fait : `day_order` (clé des rendez-vous ; « Toute la journée » en tête ; à égalité, l'étape d'abord), `WorkerLists.day` et `Day.items` ; `StepMoment.minutes()` dans `appointments.py`.
- [X] T028 [US3] Écrire le moment dans `apps/interventions/templates/interventions/field/_lists.html`, `_home_phone.html`, `_site_card.html` et `apps/subcontractors/templates/subcontractors/home.html` — Fait : listes du jour fondues (`field_lists.day`, `day.items`, `lists.day`) et « · Matin », « · 10:00–15:30 » sur la carte d'une étape (`ws-job-moment`), rien pour la journée.

**Checkpoint**: le terrain voit l'heure de son chantier, dans l'ordre de sa journée.

---

## Phase 6: User Story 5 - L'ouvrier est prévenu des changements de ses chantiers (Priority: P1)

**Goal**: un seul message par personne et par enregistrement, du type le plus fort, sans nom ni rue ni prix, vers la fiche seulement si elle est visible.

**Independent Test**: retirer une personne d'une étape et l'ajouter à une autre du même chantier en un enregistrement : un seul message « Retrait d'une étape, chantier n° … » qui dit les deux changements ; rien pour l'auteur.

### Tests for User Story 5 ⚠️

- [X] T029 [P] [US5] Dans `tests/worksites/test_crew_notify.py` : `record` imbriqué, service seul, sortie sur erreur ; point de sauvegarde défait : aucun message (RV2) ; ordre relevés puis envoi ; regroupement et type le plus fort (FR-016 ; data-model.md, CrewChange.kind, CrewChange.facts) ; étape terminée, passée avant et après, auteur : rien (FR-017) ; étape passée remise dans l'avenir, étape à venir mise dans le passé : message (D-496) ; auditeur qui lève : erreur journalisée par son type, enregistrement validé ; essai qui lit la liste des services qui envoient `team_changed` dans `tests/subcontractors/test_signals.py` et exige leurs relevés (RV3) — Fait : `tests/worksites/test_crew_notify.py` (12 essais ; auditeur d'essai à la place de ceux de l'application).
- [X] T030 [P] [US5] Dans `tests/notifications/test_crews.py` : textes de l'appareil et de la cloche (FR-018, D-095) ; place comptée à 199, 200 et 201 caractères, repli sur le nombre d'étapes (RV6) ; aucun nom, rue, régie ni montant dans ce que l'application compose, sur toutes les sortes ; libellé de l'étape repris tel quel dans la cloche seulement, jamais vers l'appareil (SC-005, TM-104) ; effacement après 90 jours par la purge existante pour les sortes nouvelles (FR-020) ; sous-traitants admis pour ces cinq sortes seulement, compte désactivé et accès fermé écartés (FR-015, FR-020) ; lien vers la fiche seulement si elle est visible, ligne de la liste sans nom ni rue (FR-019, D-495) — Fait : `tests/notifications/test_crews.py` (7 essais) ; ajouté à une équipe, un sous-traitant entre aussi dans le groupe du chantier (lot F11) : l'essai ne compte que les sortes des équipes.
- [X] T031 [P] [US5] Dans `tests/test_boundaries.py` : porte `WORKSITE_DOORS = ("apps.worksites.notify",)` ; `apps/notifications` n'importe de `worksites` que cette porte — Fait : `WORKSITE_DOORS` garde aussi `apps.worksites.access` et `apps.worksites.late`, lus par les notifications depuis le lot F5.

### Implementation for User Story 5

- [X] T032 [US5] Écrire la porte `apps/worksites/notify.py` selon contracts/crew-notify.md : `register`, `record(actor)` (variable de contexte, imbriqué), `watch(step)`, `added(step)`, `worksite_cancelled`, `worksite_restored` ; relevés confiés à `transaction.on_commit` et gardant leur enregistrement ; envoi groupé confié en dernier (data-model.md, CrewChange.person_id, CrewChange.worksite, CrewChange.kind, CrewChange.facts) ; court schéma en commentaire de l'ordre des appels (RV2, RV3, R9, R10) — Fait ; `CrewChange.short` (nombre d'étapes, repli de la cloche, RV6) ajouté au modèle de données.
- [X] T033 [US5] Faire les relevés dans `apps/worksites/services.py` : `add_step` (`added`), `update_step` et `remove_step` (`watch`), `cancel` et `restore` (étapes actives), sous le verrou existant — Fait.
- [X] T034 [US5] Ouvrir l'enregistrement autour des gestes à plusieurs services dans `apps/worksites/views.py` (« Nouveau chantier » et ses étapes proposées une fois réunis avec L5, T017) — Fait : vue `create` (chantier et étapes proposées en un envoi).
- [X] T035 [US5] Écrire l'auditeur `apps/notifications/crews.py` (un `notify` par personne, faits bornés avant l'appel, RV6, R11) et l'inscrire dans `apps/notifications/apps.py` ; dans `apps/notifications/services.py`, admettre les sous-traitants pour les cinq sortes et ne pas ajouter nom et rue à leurs lignes dans `rows()` — Fait : `bell_facts` compte la place avant l'appel ; le lien suivait déjà la visibilité (`worksites_visible_to`).

**Checkpoint**: messages d'équipe justes, regroupés et sans fuite.

---

## Phase 7: User Story 4 - Les heures du chantier suivent le moment de l'étape (Priority: P2)

**Goal**: la part de la journée donnée à un chantier suit le moment de l'étape (D-264, D-498), semaines validées comprises.

**Independent Test**: un ouvrier sur une étape « Matin » d'un chantier et une étape « Après-midi » d'un autre, journée de base 7:30–12:00 et 13:00–16:30 : 4 h 30 et 3 h 30.

### Tests for User Story 4 ⚠️

- [X] T036 [P] [US4] Dans `tests/timesheets/test_sites_moment.py` : 4 h 30 et 3 h 30 (US4) ; personne du matin seulement sur une étape « Après-midi » : rien ; deux étapes qui se chevauchent : parts égales ; intervention de l'après-midi sans effet sur le matin ; durées sans heure au prorata ; semaine validée : total inchangé, répartition selon `live.free` ; sans plage libre : parts égales ; « Toute la journée » égal à aujourd'hui (RV7) ; nombre de requêtes inchangé (RV8) — Fait : `tests/timesheets/test_sites_moment.py` (11 essais ; « sans plage libre » : semaine validée puis saisie qui couvre toute la journée, un jour sans horaires n'étant plus un jour ouvert).

### Implementation for User Story 4

- [X] T037 [US4] Calculer `DayCount.free` (data-model.md, DayCount.free) dans `count_day` de `apps/timesheets/rules.py` — Fait (`_without`).
- [X] T038 [US4] Répartir selon D-498 dans `apps/timesheets/sites.py` (morceaux libres découpés aux fenêtres des moments, prorata, parts égales entre chantiers d'un même morceau, horaires lus par la feuille) ; court schéma en commentaire (R8, RV8) — Fait : `_part` ; horaires gardés par la feuille (`Sheet.hours`), moments lus par la même requête que les chantiers du jour.

**Checkpoint**: heures des chantiers justes selon le moment.

---

## Phase 8: Polish & Cross-Cutting Concerns (finitions)

- [X] T039 [P] Écrire le parcours E2E `tests/e2e/test_step_moment.py` (bureau règle « Matin » → semaine → jour « Disponible » → accueil du technicien → cloche) et adapter les libellés de `tests/e2e/test_worksites.py` — Fait : `test_a_morning_step_from_the_office_to_the_technician` (horaires et canton fixés, remis après).
- [X] T040 Relancer les essais à nombre de requêtes fixe sans changer les nombres : `tests/worksites/test_provider.py`, `tests/timesheets/test_days.py`, `tests/interventions/test_team_day.py`, `test_field_actions.py`, `test_search.py`, `test_colors.py` — Fait : 104 essais verts (avec `tests/subcontractors/test_notifications.py`), nombres inchangés.
- [ ] T041 Look au kit (port réservé en T001) : planches du formulaire d'étape, de la semaine, du jour, de l'accueil du technicien et de la cloche, à côté des maquettes s1-07 et s1-13 ; iPhone simulé (workflow « iOS Safari ») à 390 px
- [X] T042 Pire cas à 320 px dans les polices de la CI, puis 390, 820, 1180, 1280 et 1440 px (SC-006) : correction par la mise en page seulement, jamais au pixel
- [X] T043 Documentation : statut de D-497 à D-499 dans `docs/project/decisions.md`, TM-104 dans `docs/security/threat-model.md`, contrôles dans `docs/security/controls.md`, porte `WORKSITE_DOORS` dans `docs/architecture/overview.md`, rangs 4 et 5 dans `docs/plans/backlog.md`, état réel dans `docs/plans/current.md` — Fait, complété après la revue GStack (deux migrations, TM-104 et TM-071, contrôles M1, M3, M4 et FR-008).
- [X] T044 `/speckit-converge`, ruff, Bandit, `makemigrations --check`, essais touchés de quickstart.md, Gitleaks — fait le 22.12.2026 : converge sans écart hors T041, T042, T045 et T046 ; `ruff check .` et `ruff format --check .` propres ; Bandit (commande de la CI) sans alerte ; `makemigrations --check --dry-run` : aucun changement ; essais touchés réussis (1 810, puis 308 et 5 E2E après la QA) ; Gitleaks sur la branche : aucune fuite
- [X] T045 Revue GStack (`/gstack-review`), revue de sécurité dédiée (droits du terrain, messages vers le terrain, migration : TM-104 ; constitution, « Cycle de développement ») et QA (`/gstack-qa`) au kit — fait le 22.12.2026 : revue GStack (3 passes, non convergée), revue de sécurité dédiée, QA au kit (ISSUE-001 corrigée en `2402eb9`)
- [ ] T046 CI de la PR (suite complète), CodeQL complet sur la branche (`gh workflow run ci.yml --ref 024-horaires-chantiers`), puis livraison D-078 : branche à jour avec `main`, `gh pr merge --auto --merge`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)** : aucune dépendance ; T001 d'abord.
- **Foundational (Phase 2)** : après la phase 1 ; bloque toutes les histoires.
- **US1 (Phase 3)** : après la phase 2.
- **US2 (Phase 4)** et **US3 (Phase 5)** : après la phase 2 ; elles lisent le moment par le registre (T009) et se vérifient avec des étapes créées par `add_step` (T014 utile, pas bloquante pour les essais unitaires).
- **US5 (Phase 6)** : après US1 (T014 : `add_step` et `update_step` portent le moment, que les messages disent).
- **US4 (Phase 7)** : après la phase 2 ; indépendante des autres histoires.
- **Polish (Phase 8)** : après les histoires voulues.

### Within Each User Story

- Essais d'abord, en échec avant le code.
- Modèle et règle, puis services, puis vues et gabarits.
- Commit local à chaque histoire.

### Parallel Opportunities

- T003 avec T002 (fichiers différents) ; T005 avec T006 à T009 une fois les essais écrits.
- Essais marqués [P] d'une même histoire ensemble.
- US2, US3 et US4 en parallèle après la phase 2 (`planning.py` partagé entre US2 et US3 : les faire l'une après l'autre si un seul développeur).
- Le poste est à 100 % : en pratique une seule session, dans l'ordre des phases.

---

## Parallel Example: User Story 2

```bash
# Essais de l'histoire 2 ensemble :
Task: "Jours occupés et demi-barres dans tests/interventions/test_step_moment_planning.py"
Task: "Disponibilité et mois dans tests/interventions/test_availability.py et test_agenda.py"
Task: "Avertissement de D-275 dans tests/interventions/test_planning_sites.py"
```

## Parallel Example: User Story 5

```bash
Task: "Porte et regroupement dans tests/worksites/test_crew_notify.py"
Task: "Textes, place et destinataires dans tests/notifications/test_crews.py"
Task: "Frontière WORKSITE_DOORS dans tests/test_boundaries.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phases 1 et 2.
2. Phase 3 (US1) : le moment se règle et se lit sur la fiche.
3. **Arrêt et vérification** : essais de US1, contrat « Toute la journée » (T010).

### Incremental Delivery

1. Fondations → US1 (MVP) → US2 (planning du bureau) → US3 (terrain) → US5 (messages) → US4 (heures).
2. Chaque histoire ajoute sa valeur sans casser les précédentes ; une seule PR pour le lot (livraison D-078 en T046).

### Ordre avec le lot L5

- Aucune attente : le lot part de `main` (plan « Ordre avec le lot L5 »).
- T001 fixe les numéros de migration ; T017 et la part « Nouveau chantier » de T034 reviennent au lot fusionné en second.

---

## Notes

- [P] = fichiers différents, aucune dépendance.
- Chaque tâche cite son exigence ou sa décision (FR, SC, R, RV) ; les champs contraints citent data-model.md.
- Données fictives seulement ; aucun nom du client ni détail du serveur.
- Cocher chaque tâche faite ; commit local à chaque tranche.

## Retouche demandée pendant le lot

- [X] T047 I-15 (s1-10) : au téléphone, vue du terrain, le seul geste d'une étape terminée ou à venir (« Rouvrir », « Terminer ») passe sur la rangée de sa pastille, à droite, cible de 44 px ; l'étape en cours garde sa rangée de gestes ; marge du bas resserrée pour une étape sans geste visible (`apps/core/static/core/site.css`, grille de l'étape, sans largeur au pixel) ; essai E2E `_one_gesture_beside_its_state` dans le parcours du chantier au téléphone (`tests/e2e/test_worksites.py`). Mesure à 390 × 844 (parcours du kit, page rechargée) : les étapes commencent à 603 px, la barre du bas à 770 px, une étape terminée sans photo fait 161 px ; la deuxième étape n'est donc pas visible à l'arrivée. Pour y arriver, il faut réduire le haut de la page (bandeau, en-tête, carte du chantier, onglets) : à décider au look.
- [X] T048 Haut de la fiche d'un chantier au téléphone rapproché de s1-10 (décision du 22.12.2026) : carte aux marges de 12 px, photo de 4 rem de haut, nom à 18 px, adresse et dates serrées, numéro en petit sous la photo ; « où on en est » réduit à la ligne d'un retard (la liste des étapes le dit juste dessous) ; onglets de 50 px sur une ligne, chacun au moins aussi large que son texte ; 10 px entre les blocs ; étapes aux lignes serrées, cibles de 44 px gardées (`apps/core/static/core/site.css`). Essai E2E `test_the_current_step_shows_on_arrival_on_a_phone` (deux photos sur les deux premières étapes, la deuxième en cours) : à 440 × 956, l'étape en cours entière à l'arrivée ; à 390 × 844, son titre, ses dates et sa pastille. Mesures du kit : carte 199 px, dont 52 pour « Itinéraire » (D-487, 44 px), onglets 50 px, étape terminée avec photos 148 px (ses dates passent sur deux lignes à côté des photos).
