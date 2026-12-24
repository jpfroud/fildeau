# Tasks: Heures

**Input**: Design documents from `specs/015-heures/` (spec, plan, research, data-model, contracts/routes.md, quickstart, checklists/securite-integration.md)
**Prerequisites**: plan.md, spec.md ; branche `f6-heures` partie de `origin/main` à `74e140b` (19.12.2026, après la fusion de la PR 45)

**Tests**: demandés (constitution IV).

- Chaque tranche écrit ses tests avec le code : les règles, le verrou et les droits négatifs d'abord.
- Les mots réservés au bureau sont cherchés dans chaque réponse servie au terrain.
- Concurrence : saisie contre validation, deux validations, deux « Démarrer », deux « Terminer ».
- Migrations, et l'état de la version en service relu.
- E2E au téléphone et au bureau, avec axe et le pire cas fixe à 320 px.

**Organization**: mise en place, fondations, puis une phase par user story dans l'ordre des priorités (US1 à US3 en P1, US4 à US7 en P2, US8 en P3), puis finitions et livraison.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut avancer en parallèle (fichiers différents, sans dépendance)
- **[Story]** : US1 à US8 de la spec

## Phase 1: Setup

- [x] T001 Relire le code touché : `apps/interventions` (`models.py`, `fieldwork.py`, `corrections.py`, `visits.py`, `absences.py`, `agenda.py`, `availability.py`, `forms_field.py`, `forms_billing.py`, `views.py`, `views_field.py`, `views_billing.py`, `views_planning.py`, `urls*.py`, gabarits `field/`, `billing/`, `planning/day.html`, `_home_phone.html`, `detail.html`), `apps/staff` (`models.py`, `presence.py`, `holidays.py`, `views.py`, `urls.py`, `forms.py`, `employee_list.html`, `employee_detail.html`), `apps/worksites` (`sheets.py`, `provider.py`, `views.py`, `_office_panel.html`), `apps/notifications` (`models.py`, `services.py`, `leave.py`, `worksites.py`, `apps.py`, migration `0004`), `apps/exports` (`spreadsheet.py`, `views.py`), `apps/core` (`sections.py`, `urls_soon.py`, `policies.py`, `audit.py`, `migration_safety.py`, `working_hours.py`), `apps/accounts/templates/accounts/profile.html`, `tests/test_boundaries.py`, `tests/test_access_inventory.py`, `tests/test_data_intact.py`
- [x] T002 Application `apps/timesheets` (`__init__.py`, `apps.py` avec un `ready()` vide, `urls.py` avec `app_name = "timesheets"`, `INSTALLED_APPS` dans `config/settings.py`, `path("", include("apps.timesheets.urls"))` avant les pages « Bientôt » dans `config/urls.py`) ; `tests/timesheets/__init__.py` et `tests/timesheets/conftest.py` (personnes suivies, horaires 07:30–12:00 et 13:00–16:30, canton choisi)
- [x] T003 Kit local `.local/recette-look/outils-f6/` (copie de `outils-f5` : port 8800, conteneurs `fildeau-f6-*`, réseau `fildeau-f6`), hors Git
- [x] T004 [P] Relevé des mises en ligne D-078 dans `docs/plans/current.md`, demandé par la session principale : PR 42, run 50438580383, `RESULT deploy ok`, aucune coupure, « Tout est conforme » ; PR 45, run 50461040729, `RESULT deploy ok`, 136 sondes `/healthz` toutes en 200, aucune coupure, « Tout est conforme » ; avec le relevé de l'étape serveur du lot F5 envoyé par la session principale (19.12.2026, 8 h 46 à 8 h 48) et l'essai `notifications` du lot F2 noté fait

## Phase 2: Foundational (bloque toutes les stories)

- [x] T005 [P] Registres neutres dans les couches du dessous (research.md R1, D-265), chacun avec `register`, `provider`, `use` et le comportement d'avant le lot sans inscription : `apps/interventions/timekeeping.py` (`check_open`, `home` → `HomeHours` de data-model.md), `apps/interventions/schedules.py` (`half_days`), `apps/worksites/hours.py` (`of` → `WorksiteHours`), `apps/staff/hours.py` (`month_card` → `MonthHours`) ; tests `tests/interventions/test_timekeeping_registry.py`, `tests/interventions/test_schedules_registry.py`, `tests/worksites/test_hours_registry.py`, `tests/staff/test_hours_registry.py`
- [x] T006 [P] Frontières dans `tests/test_boundaries.py` : `timesheets` n'importe ni `intake`, ni `chat`, ni `notifications` ; `timesheets` ajouté aux interdits de `core`, `accounts`, `directory`, `interventions`, `staff`, `worksites` et `exports` ; `TIMESHEET_DOORS = ("apps.timesheets.notify",)` pour `notifications` ; liste `TIMESHEET_LINKS`, remplie par les stories ; `EXPORT_DOORS = ("apps.exports.spreadsheet",)` : `timesheets` n'importe des exports que ce module, test par l'arbre de syntaxe comme `CHAT_DOORS`, commentaire de la couche des exports mis à jour (revue technique, R2)
- [x] T007 [P] `apps/interventions/models.py` et migration `apps/interventions/migrations/0010_counted_and_outside.py` (d'abord `0009`, régénérée après `0009_kind_due_date` du lot F14 à la reprise de `main`) : data-model.md `Intervention.counted_minutes` (contrainte `interventions_intervention_counted_valid`) et `TimeEntry.outside_hours` (avec `db_default` ; contrainte `interventions_timeentry_outside_duration_only`) ; `TimeEntry.label` ajoute « (en dehors des heures) » ; tests `tests/interventions/test_counted_model.py` (contraintes, libellé) ; `tests/test_migration_safety.py` passe
- [x] T008 `apps/staff/models.py` et migration `apps/staff/migrations/0002_workschedule.py` : data-model.md `WorkSchedule.employee`, `WorkSchedule.valid_from`, `WorkSchedule.monday_morning` … `WorkSchedule.sunday_afternoon`, `WorkSchedule.created_by`, `WorkSchedule.created_at`, `WorkSchedule.updated_by`, `WorkSchedule.updated_at` (contrainte `staff_workschedule_one_per_date`) ; lecteur `apps/staff/schedules.py` (`half_days(worker_ids, start, end)` en une requête), inscrit dans `apps.interventions.schedules` par `apps/staff/apps.py` ; tests `tests/staff/test_schedules.py` (sans ligne : toutes les demi-journées ; la ligne la plus récente avant le jour ; historique ; demi-journée sans plage de l'entreprise)
- [x] T009 [P] Modèles `apps/timesheets/models.py` et migration `apps/timesheets/migrations/0001_initial.py`, avec les contraintes et index de data-model.md :
  - data-model.md `Overtime.worker`, `Overtime.day`, `Overtime.minutes`, `Overtime.worksite`, `Overtime.note`, `Overtime.entered_by`, `Overtime.created_at`, `Overtime.removed_at`, `Overtime.removed_by` ;
  - data-model.md `WeekValidation.worker`, `WeekValidation.monday`, `WeekValidation.validated_by`, `WeekValidation.validated_at`, `WeekValidation.snapshot`, `WeekValidation.reopened_at`, `WeekValidation.reopened_by` ;
  - data-model.md `CorrectionRequest.worker`, `CorrectionRequest.day`, `CorrectionRequest.message`, `CorrectionRequest.status`, `CorrectionRequest.created_at`, `CorrectionRequest.withdrawn_at`, `CorrectionRequest.answered_at`, `CorrectionRequest.answered_by`, `CorrectionRequest.answer` ;
  - tests `tests/timesheets/test_models.py` : chaque contrainte refuse sa valeur interdite.
- [x] T010 [P] Règles pures `apps/timesheets/rules.py` (D-260, research.md R2), tests d'abord dans `tests/timesheets/test_rules.py` :
  - plages et demi-journées, par `DayHours.limited(morning, afternoon)`, créée dans `apps/interventions/availability.py` avec sa table de tests dans `tests/interventions/test_availability.py` (deux plages, une seule, aucune ; matin seul, après-midi seul ; revue technique, R3) ; pause seulement entre deux plages travaillées ;
  - saisies avec leurs heures (hors des heures, pendant les plages, 11:30–13:30) ; durées marquées ou non ; jour sans base ;
  - 16 h et surplus ; « en plus » ; aujourd'hui jusqu'à l'instant ;
  - type du jour et son ordre ; avant l'entrée, et avant la création du compte sans date d'entrée ; jour à venir ; changement d'heure ;
  - semaine du critère SC-001 : 480, 480, 660, 0, 0, soit 1620 min dont 180 en plus.
- [x] T011 Lecture groupée `apps/timesheets/days.py`, un `DayCount` par personne et par jour (research.md R12) :
  - lit horaires, jours fériés observés, fermetures, absences, jours de travail, heures saisies et notées gardées, relevés actifs ; plages limitées par `DayHours.limited` (R3) ;
  - le relevé remplace le calcul d'un jour validé ; le calcul du moment reste à côté pour l'écart ;
  - avis « Horaires non saisis » et « Jours fériés non déduits » ;
  - tests `tests/timesheets/test_days.py` : même nombre de requêtes pour 2 et 8 personnes, relevé prioritaire, personne désactivée ; intervention annulée ou intervenant retiré : ses heures saisies restent comptées (FR-014).
- [x] T012 Garde `apps/timesheets/guard.py` (D-266, research.md R3) :
  - `check_open(worker_ids, days)` verrouille d'un coup les comptes (`select_for_update(of=("self",))`, par clé croissante, sans `select_related`) ; aucune `IntegrityError` attrapée (revue technique, constat 1.3) ;
  - puis refuse un jour d'une semaine validée, avec la personne et la semaine dans le message, et « Demandez une correction depuis « Mes heures » » pour soi ;
  - inscrite dans `apps.interventions.timekeeping` par `apps/timesheets/apps.py` ;
  - tests `tests/timesheets/test_guard.py`.

## Phase 3: User Story 1 - Les heures de la journée se comptent seules (P1) 🎯 MVP

**Goal**: la journée comptée sans saisie, « Mes heures », le compteur « Heures du jour », la marque d'une durée.
**Independent Test**: spec §US1 (semaine fictive : 8 h, 8 h, 11 h, 0 h, 0 h ; 2 h 30 à 10:00 sur l'accueil).

- [x] T013 [US1] Tests d'abord `tests/timesheets/test_views_mine.py` :
  - « Mes heures » d'une personne suivie : semaine et navigation, types des jours, interventions, totaux de la semaine et du mois, état, jours de travail, avis ;
  - 403 pour un compte qui n'intervient pas ; 302 pour un anonyme ;
  - aucun mot réservé au bureau (FR-021) dans la réponse.
- [x] T014 [US1] Marque « En dehors des heures de travail » (FR-004, FR-038) dans `apps/interventions/forms_field.py`, `forms_billing.py`, `fieldwork.py` et `corrections.py` :
  - data-model.md `TimeEntry.outside_hours` dans `apps/interventions/forms_field.py` (`HoursForm`) et `apps/interventions/forms_billing.py` (ajout, correction) ;
  - `apps/interventions/fieldwork.py` (`record_hours`) ; `apps/interventions/corrections.py` (`add_hours` ; `correct_hours` compare aussi la marque) ;
  - gabarits `field/hours.html`, `billing/hours.html`, `billing/hours_correct.html` ;
  - tests `tests/interventions/test_outside_mark.py` : marque refusée avec des heures ; chevauchement, 24 h, nombre de saisies, collègues cochés (D-036) et heures couvertes par un passage non retirables, inchangés (FR-038).
- [x] T015 [US1] Compteur de l'accueil (FR-007), `apps/timesheets/home.py` :
  - `apps/timesheets/home.py` : `HomeHours`, les heures comptées jusqu'à l'instant et l'adresse de `timesheets:mine` ; inscrit dans `apps.interventions.timekeeping` ;
  - `apps/interventions/views_planning.py` : `_field_home` lit `timekeeping.home` ;
  - `_home_phone.html` : la mini-tuile devient un lien quand une adresse est donnée ;
  - tests `tests/interventions/test_home_phone.py` (sans fournisseur : comme avant) et `tests/timesheets/test_home.py` (2 h 30 à 10:00 ; horaires non saisis : heures saisies et notées ; nombre de requêtes de l'accueil épinglé par `django_assert_num_queries`, sans étape à venir et avec une étape à venir : environ sept de plus, revue technique constat 4.1).
- [x] T016 [US1] Page « Mes heures » (`apps/timesheets/views_mine.py`) :
  - `apps/timesheets/views_mine.py` (`mine`, `?semaine=`) et `apps/timesheets/urls.py` (`profil/heures/`) ;
  - gabarits `apps/timesheets/templates/timesheets/mine.html`, `_week.html`, `_day.html`, avec une grille de sept cases au téléphone ;
  - classes `ts-` dans `apps/core/static/core/site.css` ;
  - `apps/core/sections.py` : `EXACT` des adresses de « Mes heures » vers « profile » ;
  - lien « Mes heures » dans `apps/accounts/templates/accounts/profile.html` pour une personne suivie (`TIMESHEET_LINKS`) ;
  - inventaire `tests/test_access_inventory.py`.

## Phase 4: User Story 2 - La Direction valide chaque semaine (P1)

**Goal**: la semaine de tous, la fiche des heures d'une personne, la validation, la réouverture et le verrou sur chaque écriture.
**Independent Test**: spec §US2 (validation, refus partout, réouverture au journal).

- [x] T017 [US2] Tests d'abord `tests/timesheets/test_lock.py` (SC-002) :
  - chaque chemin de FR-014 refusé dans une semaine validée : saisie au terrain, saisie à plusieurs refusée entière, retrait au terrain, ajout au bureau, correction (ancien et nouveau jour), retrait au bureau ;
  - les mêmes gestes permis après réouverture ;
  - un changement d'absence, de jour férié, d'horaires ou de jours de travail ne touche pas le relevé, et l'écart s'affiche ;
  - concurrence avec `tests/locks.py` : saisie contre validation (dans le relevé ou refusée), deux validations (une seule enregistrée) ; « Pour tous » contre une saisie pour deux personnes dont l'ordre des noms contredit celui des clés : aucune erreur, la saisie dans le relevé ou refusée (revue technique, constat 1.3) ;
  - validation refusée tant qu'un chronomètre démarré dans la semaine tourne sur une intervention de la personne, avec la raison ; « Pour tous » valide les autres ; chronomètre arrêté, la validation passe (revue technique, R1) ;
  - réouverture refusée pour un compte désactivé ou qui n'intervient plus ;
  - un membre de la Direction qui intervient valide sa propre semaine ;
  - ni la validation ni la réouverture ne notifient personne (FR-009).
- [x] T018 [US2] Appels de la garde (`apps.interventions.timekeeping.check_open`) dans `apps/interventions/fieldwork.py` et `apps/interventions/corrections.py`, dans la transaction :
  - `apps/interventions/fieldwork.py` : `record_hours` (pour chaque personne cochée) et `remove_time_entry` ;
  - `apps/interventions/corrections.py` : `add_hours`, `correct_hours` (les deux jours) et `remove_hours` ;
  - tests `tests/interventions/test_timekeeping_calls.py` : sans fournisseur, rien ne change ; avec un faux refus, rien n'est écrit.
- [x] T019 [US2] Service `apps/timesheets/weeks.py` (D-261, D-266) :
  - lignes de la semaine de tous : état, en plus, demandes en attente ;
  - validation d'une personne et de toutes (résultat par personne), réouverture, écart ;
  - relevé selon data-model.md `WeekValidation.snapshot` : version 1, seulement ce que la personne voit, seulement le type d'une absence ;
  - data-model.md `WeekValidation.validated_by`, `WeekValidation.reopened_at`, `WeekValidation.reopened_by` ;
  - refus : semaine pas terminée, horaires non saisis, canton non choisi, compte désactivé ou hors du terrain, chronomètre démarré dans la semaine qui tourne encore (`fieldwork.running_starts`, revue technique R1) ;
  - verrous : tous les comptes concernés d'un coup, par clé croissante (`of=("self",)`), avant toute lecture, pour une personne comme pour tous ; aucune `IntegrityError` attrapée (constat 1.3) ;
  - journal `timesheet.validate` et `timesheet.reopen`, avec les totaux ;
  - historique de la semaine : les validations gardées de la personne pour ce lundi, qui et quand, réouvertures comprises.
- [x] T020 [US2] Vues et adresses dans `apps/timesheets/views.py` et `apps/timesheets/urls.py` : `timesheets:week`, `validate_all`, `person`, `validate`, `reopen` (contracts/routes.md) :
  - gabarits `week.html`, `_row.html` (style s1-16), `person.html` (avec l'historique de la semaine), `_state.html` ;
  - `apps/core/sections.py` : préfixe `timesheets:` vers « employees », comme l'ancienne page « Bientôt » ;
  - tests `tests/timesheets/test_views_office.py` : Bureau sans bouton, Direction avec ; 403 du technicien ; 404 d'une personne jamais suivie ; semaine passée par défaut ; `?semaine=` invalide ou hors bornes (`9999-12-31`, `abc`), lu par `planning.week_from` (revue technique, constat 2.1) ; écart ; historique ; « Valider la semaine pour tous (n) » ; refus de valider une semaine en cours, sans horaires, sans canton, d'un compte désactivé ou avec un chronomètre de la semaine qui tourne (R1), avec la raison et le lien (US2, scénarios 7 et 8) ; demande en attente affichée à côté du bouton (FR-013) ;
  - inventaire `tests/test_access_inventory.py`.
- [x] T021 [US2] Tuiles « Heures » (FR-036) dans `apps/staff/templates/staff/` :
  - `apps/staff/templates/staff/employee_list.html` vers `timesheets:week`, `apps/staff/templates/staff/employee_detail.html` vers `timesheets:person` ;
  - route `heures` retirée de `apps/core/urls_soon.py`, entrée retirée de `SOON` dans `apps/core/sections.py` ;
  - `TIMESHEET_LINKS` complétée ;
  - tests mis à jour : `tests/core/test_coming_soon.py`, `tests/core/test_shell.py`, `tests/core/test_section_tabs.py`, `tests/staff/test_views.py`.
- [x] T022 [US2] Carte « Heures – <mois> » de la fiche d'un employé (s1-14, FR-036), `apps/staff/templates/staff/employee_detail.html` :
  - `MonthHours` dans `apps/timesheets/home.py`, inscrit dans `apps.staff.hours` ;
  - carte dans `.emp-panels` de `apps/staff/templates/staff/employee_detail.html` : heures effectuées, heures supplémentaires (les heures en plus du mois), en vert ;
  - tests dans `tests/staff/test_views.py` (sans fournisseur : pas de carte) et `tests/timesheets/test_home.py`.

## Phase 5: User Story 3 - Durée comptée, heures facturables et chronomètre commun (P1)

**Goal**: la durée comptée et les heures facturables au bureau seulement ; un seul chronomètre par intervention.
**Independent Test**: spec §US3 (2 h 30 comptées, dépassement de 45 min, deux intervenants, aucun mot réservé au terrain).

- [x] T023 [US3] Tests d'abord dans `tests/interventions/` :
  - `tests/interventions/test_counted.py` : bureau seulement, version, refus si « Facturée », effacement, journal ;
  - `tests/interventions/test_billable.py` : heures facturables, dépassement, « — » pour une ligne de chantier ;
  - `tests/interventions/test_common_timer.py` : un démarrage par intervention ; second « Démarrer » informé, rien n'est noté ; deux « Démarrer » et deux « Terminer » simultanés (`tests/locks.py`) ; « Terminer » propose l'équipe active cochée ; second « Terminer » refusé ; passé minuit ; au-delà de 24 h ; jour de changement d'heure (temps réellement écoulé) ; arrêt sans enregistrer au terrain et au bureau ; 403 du technicien sur `interventions:timer_stop`, 404 du non affecté sur `field:stop` ; démarrages d'avant le lot ; intervenant retiré ou désactivé ; « Fin de l'intervention » au terrain (ou « Terminée », « Annulée » au bureau) puis « Terminer » resté ouvert : refusé, rien enregistré (revue technique, constat 1.5) ;
  - `tests/interventions/test_hours_leaks.py` (SC-004) : accueil, fiche, heures, compte rendu, « Rapport d'intervention » et notifications du terrain sans « Durée comptée », « facturable », « Dépassement », « À facturer » ni « CHF », le texte relu sans les champs cachés ; les heures saisies des collègues de l'intervention restent visibles (FR-021).
- [x] T024 [US3] Durée comptée (D-262, D-267), `apps/interventions/counted.py` :
  - `apps/interventions/counted.py` : `billable(entries, counted) -> Billable` ;
  - `apps/interventions/corrections.py` : `set_counted`, data-model.md `Intervention.counted_minutes`, journal `intervention.counted` ;
  - formulaire dans `apps/interventions/forms_billing.py` : « 2 h 30 », « 2:30 », « 2.5 » ;
  - route `interventions:counted` dans `apps/interventions/urls.py` et `apps/interventions/views_billing.py` ;
  - inventaire `tests/test_access_inventory.py`.
- [x] T025 [US3] Écrans du bureau (`apps/interventions/views.py`, `views_billing.py`) :
  - `apps/interventions/views.py` (`fieldwork_summary` : durée comptée, heures facturables, dépassement, chronomètre qui tourne) et `interventions/detail.html` ;
  - formulaire de la durée comptée dans `billing/hours.html` ;
  - colonnes « Heures facturables » et « Dépassement » dans `apps/interventions/views_billing.py` (`to_invoice`) et `billing/to_invoice.html`, « — » pour les lignes de chantier ;
  - le rapport PDF garde les heures saisies : test dans `tests/exports/test_report.py`.
- [x] T026 [US3] Chronomètre commun (D-263, D-267, research.md R4) dans `apps/interventions/fieldwork.py` et `views_field.py` :
  - `apps/interventions/fieldwork.py` : `start` refuse un second démarrage ; `running_timer` ; `running_starts(worker_ids, start, end)` pour la validation (une requête, revue technique R1) ; `record_hours(from_timer, timer)` vérifie le démarrage, puis le remet à zéro ; `stop_timer`, journal `assignment.stop` ;
  - `apps/interventions/views_field.py` : `detail` (« Démarrée à » ou « Démarrée par … à … ») ; `hours?terminer=1` (équipe active cochée, passé minuit, au-delà de 24 h, champ caché `timer`) ; `stop` ;
  - `apps/interventions/urls_field.py` (`field:stop`) ; gabarits `field/detail.html` et `field/hours.html` ;
  - arrêt au bureau : `interventions:timer_stop` (`apps/interventions/urls.py` et sa vue) ;
  - inventaire `tests/test_access_inventory.py`.

## Phase 6: User Story 4 - Heures supplémentaires notées (P2)

**Goal**: noter et retirer des heures supplémentaires, pour soi ou par le bureau, rattachées ou non à un chantier.
**Independent Test**: spec §US4.

- [x] T027 [US4] Tests d'abord `tests/timesheets/test_overtime.py` :
  - pour soi seul : une personne envoyée dans le formulaire est ignorée ;
  - aujourd'hui ou passé, pas avant l'entrée, jamais dans une semaine validée ;
  - chantier permis seulement si une étape gardée d'un chantier non annulé occupe ce jour (D-271) avec la personne dans son équipe ;
  - retrait par l'auteur ou le bureau ; 404 au technicien pour l'heure supplémentaire d'un autre ; journal ;
  - compte dans la journée et dans « en plus » ;
  - noter des heures au bureau pour une personne ne la notifie pas (FR-009).
- [x] T028 [US4] Service `apps/timesheets/overtime.py`, sous la garde de T012 :
  - data-model.md `Overtime.worker`, `Overtime.day`, `Overtime.minutes`, `Overtime.worksite`, `Overtime.note`, `Overtime.entered_by`, `Overtime.removed_at`, `Overtime.removed_by` ;
  - choix des chantiers des 31 derniers jours, revérifié à l'envoi ;
  - journal `overtime.add` et `overtime.remove` ;
  - formulaire `apps/timesheets/forms.py` (`OvertimeForm`).
- [x] T029 [US4] Vues des heures supplémentaires (`apps/timesheets/views.py`, `views_mine.py`) :
  - `timesheets:overtime_add` et `overtime_remove` dans `apps/timesheets/views.py` ; `my_overtime_add` et `my_overtime_remove` dans `apps/timesheets/views_mine.py` ;
  - gabarit `overtime_form.html` ; liens depuis `person.html` et `mine.html`, avec l'auteur affiché ;
  - inventaire `tests/test_access_inventory.py`.

## Phase 7: User Story 5 - Demandes de correction (P2)

**Goal**: la personne demande, la Direction répond, chacun est notifié.
**Independent Test**: spec §US5.

- [x] T030 [US5] Tests d'abord (`tests/timesheets/test_requests.py`, `tests/notifications/test_hours.py`) :
  - `tests/timesheets/test_requests.py` : pour un de ses jours ; 1 à 500 caractères ; une en attente par jour ; au plus cinq par jour, retirées comprises ; permise dans une semaine validée ; retrait d'une demande en attente seulement ; réponse par la Direction seulement ; Bureau 403 en GET et en POST ; 404 au technicien pour celle d'un autre ; journal sans message ni réponse ;
  - `tests/notifications/test_hours.py` : `hours_request` vers chaque compte actif de la Direction, `hours_answer` vers la personne ; vers l'appareil, ni nom ni message ; jamais urgente ; liens, et accès perdu ; migration `0005`.
- [x] T031 [US5] Service `apps/timesheets/corrections.py` et porte des notifications :
  - data-model.md `CorrectionRequest.worker`, `CorrectionRequest.day`, `CorrectionRequest.message`, `CorrectionRequest.status`, `CorrectionRequest.withdrawn_at`, `CorrectionRequest.answered_at`, `CorrectionRequest.answered_by`, `CorrectionRequest.answer`, avec la limite de cinq demandes créées par personne et par jour (data-model.md, états de `CorrectionRequest`) ;
  - porte `apps/timesheets/notify.py` : `register`, `notify_request` après la transaction, jamais d'exception.
- [x] T032 [US5] Notifications (research.md R8) dans `apps/notifications/models.py` :
  - data-model.md `Notification.kind` : `hours_request` et `hours_answer` après `worksite_late`, cibles `hours_review` et `my_hours`, dans `apps/notifications/models.py` ;
  - migration `apps/notifications/migrations/0006_hours_kinds.py` faite comme `0004` : le lot F14 a fusionné avant avec `0005_maintenance.py`, la nôtre est donc `0006`, régénérée par `makemigrations` sur le modèle fusionné, jamais renommée à la main (revue technique, constat 1.4) ;
  - `apps/notifications/services.py` (`link`) ;
  - auditeur `apps/notifications/hours.py`, inscrit dans `apps/notifications/apps.py` ; `TIMESHEET_DOORS`.
- [x] T033 [US5] Vues des demandes (`apps/timesheets/views.py`, `views_mine.py`) :
  - `timesheets:requests` et `request_answer` dans `apps/timesheets/views.py` ; `my_request_new` et `my_request_withdraw` dans `apps/timesheets/views_mine.py` ;
  - gabarits `requests.html`, `request_form.html` (rappel : aucune raison de santé), `answer_form.html` ;
  - demandes et réponses dans `mine.html` ; pastilles dans `week.html` et `person.html` ;
  - inventaire `tests/test_access_inventory.py`.

## Phase 8: User Story 6 - Jours de travail des temps partiels (P2)

**Goal**: la Direction règle les demi-journées de travail ; la journée de base, le planning du jour et « Employés » les suivent.
**Independent Test**: spec §US6.

- [x] T034 [US6] Tests d'abord (`tests/staff/test_schedule_views.py`, `tests/interventions/test_availability.py`, `tests/staff/test_presence.py`) :
  - `tests/staff/test_schedule_views.py` : Direction seulement ; Bureau 403 en GET et en POST ; une même date mise à jour, au journal ; historique gardé ;
  - `tests/interventions/test_availability.py` et `tests/interventions/test_agenda.py` : le planning du jour lit `DayHours.limited` (T010, R3) ; « Disponible » seulement dans les demi-journées travaillées ; « Ne travaille pas » sauf jour férié, fermeture, absence, intervention ou étape ; vues semaine et mois inchangées ;
  - `tests/staff/test_presence.py` : « Ne travaille pas » après « Fermé » et avant « En poste » ; appelée en urgence ce jour-là : « En intervention ».
- [x] T035 [US6] Page `staff:schedule` dans `apps/staff/forms.py`, `apps/staff/views.py`, `apps/staff/urls.py` et `apps/staff/templates/staff/schedule.html` :
  - data-model.md `WorkSchedule.valid_from` et `WorkSchedule.monday_morning` … `WorkSchedule.sunday_afternoon` ;
  - data-model.md `WorkSchedule.updated_by` et `WorkSchedule.updated_at` pour une date qui existe déjà ;
  - journal `work_schedule.set` ;
  - jours de travail en lecture sur `person.html` (Bureau et Direction) et dans « Mes heures » ; liens « Jours de travail » depuis `person.html` et `employee_detail.html`, pour la Direction ;
  - inventaire `tests/test_access_inventory.py`.
- [x] T036 [US6] Planning et état du jour (D-268, FR-031) dans `apps/interventions/agenda.py` :
  - `apps/interventions/agenda.py` : `day` lit `schedules.half_days` en une requête, avec la `DayHours` limitée par `DayHours.limited` (T010, revue technique R3) et un drapeau « ne travaille pas » ;
  - `apps/interventions/availability.py` : `lines_for` reçoit la ligne « Ne travaille pas » ;
  - `apps/staff/presence.py` : état « Ne travaille pas », ton « off ».

## Phase 9: User Story 7 - Total des heures d'un chantier (P2)

**Goal**: le total des heures d'un chantier, et la part de chacun, au bureau.
**Independent Test**: spec §US7 (22 h 30 pour la semaine fictive).

- [x] T037 [US7] Tests d'abord (`tests/timesheets/test_sites.py`) :
  - `tests/timesheets/test_sites.py` (D-264) : part du jour = base écoulée moins pendant les plages, divisée par le nombre de chantiers du jour ; jours D-271 ; étapes retirées exclues ; chantier annulé compté jusqu'à son annulation ; relevé d'une semaine validée ; heures supplémentaires notées pour ce chantier ; total non plafonné ; nombre fixe de requêtes ;
  - `tests/worksites/test_views_field.py` : le terrain ne voit jamais « Heures jusqu'à maintenant ».
- [x] T038 [US7] Heures d'un chantier (`apps/timesheets/sites.py`) :
  - `apps/timesheets/sites.py`, inscrit dans `apps.worksites.hours` ;
  - `apps/worksites/sheets.py` : `OfficePanel` reçoit les heures ;
  - carte « Heures jusqu'à maintenant » dans `apps/worksites/templates/worksites/_office_panel.html`.

## Phase 10: User Story 8 - Export mensuel par personne (P3)

**Goal**: le mois d'une personne en Excel et en CSV.
**Independent Test**: spec §US8 (vraies dates, heures additionnables, total du mois).

- [x] T039 [US8] Tests d'abord (`tests/timesheets/test_export.py`) :
  - `tests/timesheets/test_export.py`, relu avec openpyxl : vraies dates `DD.MM.YYYY` ; heures en valeurs exactes au format `0.00` ; une ligne par jour ; total calculé sur les minutes ; jours validés tirés du relevé ; colonne « Personne » ; formules neutralisées dans les noms et les libellés ; colonnes « Heures supplémentaires notées » et « En plus » ; semaine à cheval sur deux mois (seuls les jours du mois) ; CSV en point-virgule et point décimal ; noms `heures-AAAA-MM.xlsx` et `.csv` ; aucun cache ; journal `export.hours` ; 403 au technicien ;
  - `tests/timesheets/test_export.py` : `?mois=` invalide ou hors bornes (`9999-12`, `2026-13`) donne le mois en cours, sans erreur (`agenda.month_from`, revue technique constat 2.1) ;
  - `tests/exports/test_spreadsheet.py` : les exports existants restent identiques.
- [x] T040 [US8] Export (`apps/timesheets/export.py`) :
  - `apps/exports/spreadsheet.py` généralisé : titres de la feuille et du document, largeurs, cellules `Decimal` au format `0.00` ; lu par `timesheets` par sa seule porte (`EXPORT_DOORS`, revue technique R2) ;
  - lignes dans `apps/timesheets/export.py`, colonnes de FR-033 (dont « Heures supplémentaires notées » et « En plus ») ;
  - vues `apps/timesheets/views_export.py` : `timesheets:month_xlsx` et `month_csv`, avec `?mois=` lu par `agenda.month_from` (constat 2.1) ;
  - carte du mois et boutons dans `person.html` ;
  - inventaire `tests/test_access_inventory.py`.

## Phase 11: Polish & Cross-Cutting Concerns

- [x] T041 Données fictives `apps/timesheets/management/commands/seed_demo_hours.py` (research.md R11) : semaine du critère, temps partiel, semaine validée, demande en attente, durée comptée avec dépassement ; tests `tests/timesheets/test_seed.py` (refus sur une base protégée, relance sans doublon)
- [x] T042 E2E `tests/e2e/test_timesheets.py` (nommé pour passer après `test_planning_month.py`, qui saisit les horaires de l'entreprise : les parcours d'avant gardent un serveur sans horaires ; seul, il les saisit lui-même avec les mêmes valeurs), en polices de la CI :
  - semaine de tous et fiche des heures au navigateur, au bureau et au téléphone ; la semaine passée compte sa journée de base ; les totaux exacts de la semaine fictive (chantier, urgence de jour, urgence de nuit, congé, férié) restent vérifiés par `tests/timesheets/test_rules.py`, le serveur E2E n'ayant ni canton ni date d'entrée ancienne ;
  - validation par la Direction, puis saisie refusée (message du verrou), puis réouverture au journal de la semaine ; la date d'entrée de l'intervenant ne vaut que le temps du test ; le canton choisi reste (il ne s'efface plus, I-11, D-428), avec tous ses jours fériés décochés ;
  - export téléchargé (tableur et CSV), avec de vraies dates ; colonne « Semaine validée » du relevé ;
  - chronomètre commun à deux : « Démarrée par … à … », puis « Terminer » pour les deux ;
  - technicien sans aucun mot réservé ;
  - parcours au clavier de la semaine de tous et de « Mes heures » (FR-037) ;
  - axe au bureau (1280 × 800) et au téléphone (390 × 844) ;
  - aucun défilement horizontal à 320 px avec le pire cas fixe (« W » puis 29 « m ») sur chaque écran.
  - Fait le 19.12.2026 : suite navigateur complète dans le kit aux polices de la CI, 85 parcours verts, dans l'ordre de la CI ; `tests/e2e/test_billing.py` suit le lien renommé « Corriger les heures et la durée comptée ».
- [x] T043 `tests/test_data_intact.py` : `LAST_DEPLOYED` passé à la version en service, relevée comme le dit sa docstring : têtes des migrations de `main` à `74e140b`, mis en ligne par le run « Déployer le dev partagé » 50461040729 (PR 45) ; relu à la livraison (T049) : si un autre lot est mis en ligne entre-temps (F14 et sa `0005`), ses têtes le remplacent (revue technique, constat 1.4). Fait le 19.12.2026 : têtes de `main` à `abe3bb5` (PR 49, lot F8), mis en ligne par le run 50480056904, F14 compris (PR 48, run 50472612949) : interventions 0009, notifications 0005, worksites, chat, maintenance et documents 0001 ; à relire à la livraison
- [x] T044 Converge (`/speckit-converge`) : le code comparé à la spec, au plan et aux tâches ; tâches ajoutées à `specs/015-heures/tasks.md` si un écart reste
- [x] T045 Documentation dans `docs/` :
  - `docs/project/decisions.md` (D-260 à D-269) ;
  - `docs/security/threat-model.md` (TM-055 à TM-059) et `docs/security/controls.md` ;
  - `docs/design/look-noir-premium.md` (classes `ts-`) ;
  - `docs/operations/runbook.md` : valider, rouvrir, corriger, exporter, lire un écart, arrêter un chronomètre ; aucune étape du serveur ;
  - `docs/architecture/overview.md` (app `timesheets`, registres) ;
  - `docs/plans/backlog.md` (F6) et `docs/plans/current.md` (état des tests et de la CI).
  - Fait le 19.12.2026 (`cadac5e`) : menaces TM-055 à TM-059 et leurs preuves, runbook « Heures », classes `ts-` et écrans, architecture et registres, précisions des décisions, backlog (B-32, B-40, B-41), section du lot dans `current.md` et relevés des mises en ligne des PR 48 et 49 ; l'état des tests et de la CI y entre avec T047.
- [x] T046 Look, avec le kit `.local/recette-look/outils-f6/` :
  - `look_seed.py` et `capture.py` repris pour les écrans des heures ;
  - planches côte à côte s1-16 (liste des employés, semaine de tous), s1-14 (fiche d'un employé et carte du mois), s1-07 (accueil du technicien) ;
  - planches regardées avant d'en parler ; chemins envoyés ; conteneurs du kit arrêtés.
  - Fait le 19.12.2026 : kit `look_seed_f6.py` (heures en plus, dépannages fictifs finis) après `seed_demo_hours`, `capture_f6.py` ; six planches regardées une à une (`.local/recette-look/planches-f6/`, hors dépôt) : employés et semaine de tous (s1-16), fiche d'un employé et fiche des heures (s1-14), accueil et « Mes heures » (s1-07). Un écart corrigé : la carte « Heures – <mois> » de la fiche d'un employé passe en lignes libellé / valeur comme s1-14 (`.ts-month-rows`), avec son test (`tests/staff/test_views.py`). Relevés hors du lot, sans y toucher (en-tête de `base.html`) : à 1024 × 576, la vague du menu couvre « Paramètres » ; au téléphone du bureau, la loupe de la recherche (F8) chevauche la goutte du logo.
- [x] T047 Contrôles complets, résultats dans `docs/plans/current.md` :
  - `ruff check`, `ruff format --check` ; suite complète et couverture ; E2E ;
  - Bandit (commande de la CI) ; `makemigrations --check` ; contrôle des migrations ; contrôles du socle (`PYTHONUTF8=1`) ;
  - SC-008 mesuré au kit, sur vingt personnes et un chantier d'un an créés par `look_seed.py` (données fictives) ;
  - Gitleaks sur un clone nu avant le premier envoi.
  - Fait le 19.12.2026 (détail dans `docs/plans/current.md`, « État des tests et CI ») : suite complète à 5589 verts, couverture 95,85 % ; 87 parcours E2E verts dans les polices de la CI, sur `a54eeb1` ; ruff, Bandit, `manage.py check`, `makemigrations --check`, contrôle des migrations (`tests/test_migration_safety.py` et `tests/test_data_intact.py`, dans la suite) et contrôles du socle propres ; SC-008 tenu (au plus 168 ms) ; Gitleaks : aucune fuite sur 320 commits.
- [x] T048 Revue GStack (`/gstack-review`, en ligne) jusqu'à une revue propre ; QA au navigateur sur le kit `.local/recette-look/outils-f6/`
  - Fait le 19.12.2026 : trois revues en ligne ; la première propre (`5fd7a89`) ; la deuxième (`e884dc3`) a trouvé un défaut critique, corrigé dans `a54eeb1` avec son test de régression (`tests/timesheets/test_lock.py` : « Retirer » une heure d'une semaine validée, au téléphone, donnait une erreur du serveur au lieu du refus) ; la troisième propre (`a54eeb1`). QA au navigateur sur le kit : un défaut corrigé dans `e884dc3` (« Terminer » refusé garde la page de fin du chronomètre), vérifié dans le navigateur.
- [ ] T049 Livraison (D-078) de la branche `f6-heures`, PR et run notés dans `docs/plans/current.md` :
  - envoi de la branche, puis PR ; CodeQL et commentaires lus une fois et corrigés ;
  - branche à jour avec `main` (si `0005` est prise, notre migration régénérée en `0006` par `makemigrations` et `LAST_DEPLOYED` relu, revue technique constat 1.4), puis `gh pr merge --auto --merge` ;
  - message de jalon à la session principale ;
  - aucune étape du serveur, donc pas de note de relais d'étape.

## Dependencies & Execution Order

### Phase Dependencies

- Setup (T001–T004), puis fondations (T005–T012), puis stories. T004 avance seule, avant T049.
- T008 après T005 (il s'inscrit dans `apps.interventions.schedules`) ; T011 après T008, T009 et T010 ; T012 après T005 et T009.
- Finitions après les stories ; T049 en dernier.

### User Story Dependencies

- US1 : fondations.
- US2 : US1 (gabarits `_week.html` et `_day.html`).
- US3 : US2, à cause de T018 (mêmes fichiers `fieldwork.py` et `corrections.py`).
- US4 : US2 (garde appelée, `person.html`).
- US5 : US1 et US2 (`mine.html`, `week.html`).
- US6 : fondations (T008, T010), et US2 pour `person.html` et la fiche d'un employé (T035).
- US7 : US4 (heures supplémentaires notées pour un chantier).
- US8 : US2 (relevés).

### Within Each User Story

- Tests d'abord, puis modèles et services, puis vues et gabarits, puis intégration.

### Parallel Opportunities

- T004, T005, T006, T007, T009 et T010 (fichiers différents).
- US6 (T034, T036, et T035 sans ses liens) pendant US3 à US5 : `apps/staff`, `agenda.py` et `availability.py`, contre `fieldwork.py`, `views_field.py` et `apps/timesheets` ; les liens de T035 dans `person.html` s'ajoutent hors de ces tranches.
- US7 et US8.
- T045 pendant T046.

## Parallel Example: Foundational

```text
T005 registres (apps/interventions/timekeeping.py, schedules.py, apps/worksites/hours.py, apps/staff/hours.py)
T007 migration interventions 0010 (apps/interventions/models.py)
T009 modèles timesheets (apps/timesheets/models.py)
T010 règles pures (apps/timesheets/rules.py)
```

## Implementation Strategy

### MVP First (User Story 1 Only)

US1 seule donne déjà la journée comptée, « Mes heures » et le compteur de l'accueil. Les critères du lot demandent aussi US2 (verrou), US3 (rien de facturable au terrain) et US8 (export).

### Incremental Delivery

Une PR pour tout le lot (règle du programme), construite tranche par tranche. Chaque tranche laisse la suite verte.

### Parallel Team Strategy

Une seule session écrit (ce lot) ; aucun autre lot ne touche `apps/timesheets`. Conflits possibles :

- avec F14 ou F8 sur `apps/notifications/migrations/0005` : renuméroter ;
- avec F8 sur l'en-tête de `base.html` : ce lot n'y touche pas ;
- sur les documents partagés : garder les deux côtés.

## Notes

- Tâches cochées au fil du lot ; les cases de `checklists/securite-integration.md` appartiennent au relecteur.
- La revue technique GStack du plan (`/gstack-plan-eng-review`) passe avant T002 ; ses conclusions vont dans `plan.md` (« Revue technique GStack ») et, s'il le faut, en tâches ici.

## Phase 12: Convergence

- [x] T050 Sur la fiche des heures d'une personne (`apps/timesheets/views.py`, vue `person` ; `apps/timesheets/templates/timesheets/person.html`), lister ses demandes de correction, les plus récentes d'abord comme dans « Mes heures » (`pages.request_row`), avec « Répondre » pour la Direction, sans retrait ; tests dans `tests/timesheets/test_views_office.py` (le Bureau lit sans « Répondre », la Direction répond, le technicien reçoit 403) et nombre de requêtes de la fiche épinglé per FR-011, plan « Écrans » (fiche : « demandes ») (partial) Fait le 19.12.2026 : en attente d'abord, puis les plus récentes (dix), « Toutes » mène à la liste ; tri et rangées partagés avec `timesheets:requests` ; trois tests, dont le nombre de requêtes fixe.
- [x] T051 Étendre `tests/e2e/test_timesheets.py` aux écrans du lot pas encore vus au navigateur, chacun avec axe au téléphone (390 × 844) et au bureau (1280 × 800) et sans défilement horizontal à 320 px avec le pire cas fixe : formulaire du bureau des heures supplémentaires, liste des demandes, réponse de la Direction lue ensuite dans « Mes heures », jours de travail (`/employes/<id>/jours-de-travail/`, ouverte sans rien enregistrer), fiche d'un employé avec sa carte « Heures – <mois> », heures et fiche du bureau d'une intervention du test avec durée comptée, heures facturables et dépassement, « Mes heures » à 1280 × 800 per SC-006, FR-037, T042 (partial) Fait le 19.12.2026 : `test_the_other_hours_screens_at_both_sizes` ; il a trouvé le tableau des heures de la fiche du bureau qui défile au téléphone sans se prendre au clavier (axe, `scrollable-region-focusable`, d'avant le lot) : zone `tabindex="0"`, `role="region"` et nommée, comme celle du journal, test dans `tests/interventions/test_billable.py`.
- [x] T052 Ajouter à la relecture des réponses du terrain (`tests/interventions/test_hours_leaks.py`, `_field_pages`) les formulaires `timesheets:my_overtime_add` et `timesheets:my_request_new`, leurs réponses refusées (POST invalide) et « Mes heures » d'une semaine validée, lue dans son relevé (`?semaine=`) ; la fiche d'un chantier l'est déjà (`tests/worksites/test_views_field.py`) per SC-004, contracts/routes.md « Fuites » (partial) Fait le 19.12.2026 : trois tests de plus, aucune fuite trouvée.

## Phase 13: Lot L6 - les écrans (22.12.2026)

- [x] T053 Semaine de tous en une ligne par personne, semaine d'une personne en une ligne par jour, deux colonnes dès 768 px, mêmes flèches pour la semaine et le mois (FR-039, D-425) ; tests et E2E adaptés
- [x] T054 La journée à côté d'une demande de correction, d'une réponse et des heures supplémentaires ; numéro d'intervention qui mène à ses heures (bureau seulement), retour à la demande après une réouverture (FR-040, D-429) ; tests
- [x] T055 Heures changées par le bureau : troisième service du registre `apps/interventions/timekeeping.py` (`changed`), textes composés dans `apps/timesheets/notify.py`, une seule notification par personne et par jour (`services.notify_hours_changed`, sous le verrou du compte), lien vers la bonne semaine, migration `notifications/0010_hours_changed` ; tests écrits d'abord, dont ses propres gestes, la semaine validée, deux changements simultanés et ce que lit un collègue (D-543, FR-041)
- [x] T056 Phrase des horaires de l'entreprise sur les semaines passées pas encore validées ; test écrit d'abord (D-544, FR-042)
- [x] T057 Durée en deux cases, « h » et « min » : composant `apps/core/durations.py` et `core/_duration.html`, les cinq formulaires, une seule lecture (`counted.parse_minutes`, à la minute la plus proche), formulaire ouvert avant la mise à jour encore lu ; tests écrits d'abord (`tests/core/test_duration_field.py`), E2E adaptés (`type_duration`) (D-545, FR-043)
- [x] T058 Flèches du mois : elles reviennent sur la carte (`#mois`) et sont aussi dans « Mes heures » (`?mois=`), sans l'export ; tests écrits d'abord (D-546, FR-044)
