# Tasks: Entretiens périodiques

**Input**: Design documents from `specs/014-entretiens-periodiques/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/routes.md, quickstart.md, checklists/

**Tests**: obligatoires (constitution, principe IV) : chaque règle a son test, y compris négatif ; pour le calendrier, l'unicité des demandes, la concurrence, les droits, les notifications et la commande, les tests s'écrivent avant le code.

**Organization**: tâches groupées par story ; l'app `maintenance` se place au-dessus d'`interventions` et de `directory`, sous `notifications` (point d'appel `apps/maintenance/notify.py`). Les numéros R1 à R10 renvoient à research.md. Ne pas toucher à l'en-tête de `base.html` (session look C, lot F8). En parallèle : F5 (PR 45 : pastille « Chantier », `notifications.0004_worksite_late`), F6, F8 ; conflits de documents : garder les deux côtés.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance)
- **[Story]** : US1 à US6 de la spec

## Phase 1: Setup

- [ ] T001 Relire les points d'appui : `apps/interventions/{models,services,extensions,forms_planning,planning,views_planning,intervention_ui,context_processors}.py`, gabarits `interventions/planning/{to_plan,day,_week}.html`, `interventions/field/{_entry,detail}.html`, `interventions/{list,detail,home}.html`, `apps/directory/{history,views,views_suggest,models}.py`, `apps/core/{audit,policies,sections,migration_safety}.py`, `apps/notifications/{models,services,push,apps,intake}.py`, `apps/intake/notify.py`, `deploy/bin/fildeau.py` (`notifications_tick`, `check_notifications`, `watch --essai`), `deploy/systemd/`, `deploy/server/bootstrap.sh`, `tests/{test_boundaries,test_access_inventory,test_migration_safety,pages,factories}.py`, `tests/ops/test_notifications.py`
- [ ] T002 Fusionner `refs/remotes/origin/main` dans la branche (PR 47 : `tests/pages.py`, `assert_absent` pour tous les contrôles « pas de prix » ; F5 si fusionné) ; contrôles « pas de prix » de F5 non convertis à `assert_absent` signalés dans le rapport
- [ ] T003 App `maintenance` (`apps/maintenance/__init__.py`, `apps/maintenance/apps.py`) ajoutée à `INSTALLED_APPS` (`config/settings.py`) ; `tests/test_boundaries.py` : `maintenance` au-dessus d'`interventions` et de `directory`, sous `notifications` (FORBIDDEN de `maintenance` : `apps.staff`, `apps.exports`, `apps.intake`, `apps.chat`, `apps.notifications`, et `apps.worksites` s'il existe ; `apps.maintenance` interdit à `core`, `accounts`, `directory`, `interventions`, `staff`, `exports`, `intake`, `chat`) ; `apps.notifications` n'importe d'`apps.maintenance` que `apps.maintenance.notify` (`MAINTENANCE_DOORS`)

## Phase 2: Foundational (bloque toutes les stories)

- [ ] T004 Nature et échéance d'une demande : data-model.md Intervention.kind, Intervention.due_date dans `apps/interventions/models.py` et migration `apps/interventions/migrations/0009_kind_due_date.py` (valeur par défaut posée dans la base, contrainte des valeurs) ; `kind_label` devient la propriété `get_kind_display()` ; `create_intervention` reçoit `kind` et `due_date` facultatifs (`apps/interventions/services.py`) ; `tests/interventions/test_kind.py` (dépannage par défaut, ligne insérée sans la colonne par la version d'avant : « depannage », valeur inconnue refusée par la base, libellés) ; `tests/test_migration_safety.py` vert (research.md R5, R9)
- [ ] T005 Modèles `apps/maintenance/models.py` et migration `apps/maintenance/migrations/0001_initial.py` : data-model.md MaintenanceRule.location, MaintenanceRule.requester, MaintenanceRule.subject, MaintenanceRule.description, MaintenanceRule.every, MaintenanceRule.unit, MaintenanceRule.first_due, MaintenanceRule.ends_on, MaintenanceRule.lead_days, MaintenanceRule.usual_workers, MaintenanceRule.state, MaintenanceRule.counts_from, MaintenanceRule.created_by, MaintenanceRule.created_at, MaintenanceRule.updated_at, MaintenanceRule.version ; Occurrence.rule, Occurrence.due_date, Occurrence.intervention, Occurrence.created_at (contraintes et index du data-model) ; `tests/maintenance/test_models.py` (chaque contrainte refuse la ligne fautive, dont la seconde occurrence d'une même échéance)
- [ ] T006 [P] Fabriques `MaintenanceRuleFactory`, `OccurrenceFactory` dans `tests/factories.py` (noms et lieux fictifs) ; `tests/maintenance/__init__.py`, `tests/maintenance/conftest.py`
- [ ] T007 [P] Calendrier `apps/maintenance/schedule.py` (fonctions pures `add_months`, `due`, `creation_day`, `first_rank`, `upcoming`, `describe`, rang maximal ; research.md R1, R2) ; tests d'abord dans `tests/maintenance/test_schedule.py` : chaque fin de mois de 2027 à 2032 pour « tous les mois » depuis un 31, « tous les ans » depuis le 29.02.2028 (28.02 puis 29.02.2032), jours, semaines, délai plus long que le rythme (jamais avant l'échéance précédente), délai de 0 et de 365, fin, premier rang après le jour du décompte, rythme en toutes lettres (« Tous les jours », « Toutes les 2 semaines », « Tous les 6 mois », « Tous les ans », « Tous les 3 ans »), rang maximal (TM-052)
- [ ] T008 [P] Point d'appel `apps/maintenance/notify.py` (`register(event, fn)` une seule fois par auditeur ; `requests_created(interventions)`, `requests_failed(rules)` appelés en fin de passage ; erreur d'un auditeur journalisée sans données, sans annuler les demandes, comme `apps/intake/notify.py` ; research.md R8) ; `tests/maintenance/test_notify.py`
- [ ] T009 [P] Intervenants proposés : `register_suggested_workers(reader)` et `suggested_workers(intervention)` dans `apps/interventions/extensions.py`, `use(...)` les sauve et les remet ; `PlanForm` (`apps/interventions/forms_planning.py`) coche les intervenants proposés quand la demande n'en a aucun, comptes actifs du terrain seulement (research.md R6) ; `tests/interventions/test_suggested_workers.py` (aucun lecteur : rien ; demande déjà affectée : inchangé ; compte désactivé ou du bureau : jamais proposé) ; lecteur de `maintenance` (intervenants habituels de l'entretien de la demande, data-model.md MaintenanceRule.usual_workers) dans `apps/maintenance/boxes.py`, inscrit par `MaintenanceConfig.ready()`, et `tests/maintenance/test_suggested.py` (FR-016)
- [ ] T010 Types de notification (data-model.md §notifications.Notification, Notification.kind) `maintenance_due` (« Entretien à planifier ») et `maintenance_failed` (« Entretien non créé ») dans `apps/notifications/models.py` (libellés, texte de la cloche, texte de l'appareil = le libellé, cible) et migration `apps/notifications/migrations/0005_maintenance.py` après la dernière migration des notifications de `main` (`0004_worksite_late` de F5 attendue ; renuméroter sinon) ; `tests/notifications/test_kinds_maintenance.py` (la contrainte accepte les deux types, textes et cibles ; un type inconnu reste lu « Notification » sans lien)

## Phase 3: User Story 1 - Enregistrer un entretien pour un lieu (P1) 🎯 MVP

**Goal**: le bureau enregistre un entretien et voit son rythme et ses prochaines échéances ; le technicien est refusé.

**Independent Test**: un compte du bureau fictif enregistre « Détartrage du chauffe-eau », tous les 6 mois, prochaine échéance le 31.08.2027 ; la fiche montre 31.08.2027, 29.02.2028, 31.08.2028 et « Demande créée le 01.08.2027 » ; un technicien reçoit 403.

- [ ] T011 [P] [US1] Tests des droits d'abord, `tests/maintenance/test_rights.py` : chaque adresse et chaque méthode de contracts/routes.md (liste, création GET et POST, aperçu, fiche, modification GET et POST, suspendre, reprendre, arrêter GET et POST) : technicien 403, visiteur renvoyé à la connexion, Bureau et Direction admis, GET sur une action POST : 405 ; inventaire `tests/test_access_inventory.py` (SC-002, TM-050)
- [ ] T012 [P] [US1] Tests du formulaire d'abord, `tests/maintenance/test_forms.py` : rythme 0 et 1000, unité inconnue, prochaine échéance passée, fin avant la prochaine échéance, délai 400 et −1, objet trop long, description vide, intervenant désactivé ou du bureau refusé, demandeur proposé d'après la régie de l'immeuble ; chaque erreur en français simple, liée à son champ (US1-2, FR-019)
- [ ] T013 [US1] Service `create_rule` de `apps/maintenance/services.py` (data-model.md MaintenanceRule.counts_from, MaintenanceRule.created_by, MaintenanceRule.version ; journal `maintenance.create`) ; `tests/maintenance/test_services.py`
- [ ] T014 [US1] Formulaire `RuleForm` de `apps/maintenance/forms.py` (data-model.md MaintenanceRule.location, MaintenanceRule.requester, MaintenanceRule.subject, MaintenanceRule.description, MaintenanceRule.every, MaintenanceRule.unit, MaintenanceRule.first_due, MaintenanceRule.ends_on, MaintenanceRule.lead_days, MaintenanceRule.usual_workers) : lieu fixé par `?lieu=` ou choisi parmi les lieux du répertoire avec les suggestions de la V1 (`directory:suggest`, `directory:choose`), version cachée
- [ ] T015 [US1] Aperçu : vue `preview` (`apps/maintenance/views.py`) et fragment `apps/maintenance/templates/maintenance/_preview.html` (rythme en toutes lettres, trois prochaines échéances, jour de création, message simple si les valeurs sont incomplètes), rechargé par HTMX au changement, annoncé poliment (`aria-live`) ; `tests/maintenance/test_preview.py`
- [ ] T016 [US1] Vues `create` et `detail` (`apps/maintenance/views.py`), adresses `apps/maintenance/urls.py` montées dans `config/urls.py`, gabarits `maintenance/form.html` et `maintenance/detail.html` (en-tête, état, lieu, demandeur, rythme, prochaines échéances, délai, fin, intervenants) ; `tests/maintenance/test_views.py` (scénario US1-1)

## Phase 4: User Story 2 - Recevoir la demande à temps, une seule fois (P1)

**Goal**: la tâche quotidienne crée la demande de chaque échéance au bon jour, une seule fois, et prévient le bureau.

**Independent Test**: calendrier simulé de trois ans, deux passages par jour : exactement six demandes pour « tous les 6 mois » depuis le 31.08.2027, aux bons jours, aucune en double ; une notification par passage.

- [ ] T017 [P] [US2] Tests du passage d'abord, `tests/maintenance/test_generate.py` : création le jour prévu (US2-1 : statut « À planifier », priorité normale, nature « Entretien », échéance, objet, description, lieu et demandeur de l'entretien, auteur = celui de l'entretien même désactivé, journal `intervention.create` puis `intervention.maintenance`), second passage sans rien (US2-2), panne de plusieurs jours (US2-5) et échéance déjà passée créée au retour, fin, jour du décompte respecté, garde-fou de 50 et compte des reportées, échéance proche à l'enregistrement (jour de création déjà passé : créée au passage suivant), demande d'entretien annulée ou terminée (échéance servie, rien de nouveau), erreur sur un entretien sans effet sur les autres, `maintenance.failed` une seule fois par échéance, résumé (FR-005, FR-006, FR-017, FR-018 ; TM-051)
- [ ] T018 [P] [US2] Tests de concurrence d'abord, `tests/maintenance/test_concurrency.py` (vraies transactions, deux fils) : deux passages en même temps → une demande ; passage pendant une suspension ou une modification depuis l'écran → l'une passe avant l'autre, jamais deux demandes (research.md R3)
- [ ] T019 [P] [US2] Simulation d'abord, `tests/maintenance/test_simulation.py` : trois ans, deux passages par jour (SC-001) ; « tous les mois » depuis le 31.01.2027 (US2-3) ; « tous les ans » depuis le 29.02.2028 (US2-4)
- [ ] T020 [P] [US2] Tests des notifications d'abord, `tests/notifications/test_maintenance.py` : une notification par passage et par type, chaque compte actif du bureau et de la Direction, jamais un technicien, textes pour une et plusieurs demandes, lien (demande ou « À planifier »), appareil = « Entretien à planifier » ou « Entretien non créé » seulement, échec signalé une fois par échéance, second passage sans notification (FR-007, FR-018 ; TM-053)
- [ ] T021 [US2] Passage `apps/maintenance/generate.py` (`run(today, *, dry_run=False)` : verrou de l'entretien, relecture de l'état, `create_intervention`, `record("intervention.maintenance")`, occurrence dans la même transaction, data-model.md Occurrence.rule, Occurrence.due_date, Occurrence.intervention ; erreurs isolées par entretien ; résumé créées, reportées, erreurs ; notifications en fin de passage ; research.md R2, R3, R4)
- [ ] T022 [US2] Commande `apps/maintenance/management/commands/create_maintenance_requests.py` (`--date`, `--dry-run`, `push.deferred()`, ligne `RESULT maintenance created=N deferred=N errors=N`, code 1 si erreur, 2 si date refusée ; contracts/routes.md §Commande) ; `tests/maintenance/test_command.py` (nombres seulement, aucun objet, lieu ni demandeur dans la sortie ; date de plus d'un jour dans le futur refusée ; jour suisse et non UTC (passage à 00:30 en Suisse) ; `--dry-run` n'écrit rien)
- [ ] T023 [US2] Auditeur `apps/notifications/maintenance.py` inscrit dans `NotificationsConfig.ready()` (`apps/notifications/apps.py`) ; liens des deux types (`apps/notifications/services.py`)
- [ ] T024 [US2] Performance `tests/maintenance/test_performance.py` : 500 entretiens actifs dont 50 dus, passage en moins d'une minute ; lectures de la base indépendantes du nombre d'entretiens sans échéance due (SC-005)

## Phase 5: User Story 3 - Suspendre, reprendre, modifier ou arrêter (P2)

**Goal**: le bureau gère la vie d'un entretien sans fausses demandes ni rattrapage.

**Independent Test**: suspendu, rien n'est créé ; repris, seule l'échéance suivante l'est ; arrêté, plus rien et plus de boutons.

- [ ] T025 [P] [US3] Tests d'abord, `tests/maintenance/test_lifecycle.py` : suspension (US3-1), reprise sans rattrapage (US3-2), changement de rythme avec une demande existante inchangée (US3-3), arrêt après confirmation, définitif (US3-4), modification d'un entretien arrêté renvoyée à la fiche, version périmée refusée sans rien écraser (cas limite des deux personnes), modifier l'objet seul d'un entretien « tous les mois » depuis un 31 sans glissement de la série (data-model.md §Transitions), journal avec les champs changés (description « modifiée », sans le texte)
- [ ] T026 [US3] Services `update_rule`, `suspend`, `resume`, `stop` de `apps/maintenance/services.py` (verrou, version, data-model.md MaintenanceRule.state, MaintenanceRule.counts_from, MaintenanceRule.version ; journal) ; vues `edit`, `suspend`, `resume`, `stop` (`apps/maintenance/views.py`), gabarit `maintenance/stop.html`, boutons selon l'état dans `maintenance/detail.html`

## Phase 6: User Story 4 - Retrouver l'historique (P2)

**Goal**: la fiche d'un entretien montre ses demandes et son journal ; la fiche d'une demande d'entretien renvoie à l'entretien.

**Independent Test**: après deux demandes, une modification et une suspension, la fiche montre deux demandes et trois lignes de journal en plus de la création.

- [ ] T027 [P] [US4] Tests d'abord, `tests/maintenance/test_history.py` : demandes créées (la plus récente d'abord, échéance, jour de création, numéro avec lien, statut actuel), journal dans l'ordre avec ses auteurs (« Système » pour une demande non créée), encadré « Entretien périodique » sur la fiche du bureau (objet, « Échéance le … », lien), rien sur la fiche du technicien ; lectures bornées (US4-1, US4-2)
- [ ] T028 [US4] Encadré `apps/maintenance/boxes.py` inscrit par `MaintenanceConfig.ready()` (`extensions.register_detail_box`, jamais pour le terrain) et gabarit `maintenance/_box.html` ; sections « Demandes créées » et « Journal » de `maintenance/detail.html` (libellés des actions et des champs)

## Phase 7: User Story 5 - Reconnaître un entretien sur tous les écrans (P2)

**Goal**: pastille « Entretien » partout où « Dépannage » s'affiche ; aucun prix pour le technicien.

**Independent Test**: une demande d'entretien planifiée pour un technicien montre « Entretien » sur les cinq écrans, de 320 px au bureau ; aucune page du technicien ne contient « CHF », « Prix » ni « factur ».

- [ ] T029 [P] [US5] Tests d'abord, `tests/interventions/test_kind_display.py` : « Entretien » au tableau de bord, dans « À planifier » (avec « Échéance le … »), au planning (semaine et jour), à l'accueil du téléphone, dans les listes et la fiche du terrain, dans la liste et la fiche du bureau ; « Dépannage » inchangé pour les autres ; pages du technicien sans mot de prix (`tests.pages.assert_absent`) (FR-013, FR-015, SC-004, SC-006)
- [ ] T030 [US5] Gabarits et code : `apps/interventions/planning.py` (nature par demande au lieu de `KIND_LABEL`), `interventions/planning/_week.html`, `interventions/planning/day.html` (« Dépannage » écrit en dur), `interventions/field/_entry.html`, `interventions/field/detail.html`, `interventions/planning/to_plan.html` (pastille et échéance), liste et fiche du bureau ; pastille de la famille « Dépannage » et « Chantier », texte toujours écrit

## Phase 8: User Story 6 - Voir tous les entretiens (P3)

**Goal**: liste « Entretiens » dans « Demandes » et bloc sur la fiche d'un lieu.

**Independent Test**: trois entretiens dans trois états ; la liste montre l'actif par défaut, chaque filtre le sien ; la fiche du lieu montre ses entretiens et « Ajouter un entretien ».

- [ ] T031 [P] [US6] Tests d'abord, `tests/maintenance/test_list.py` : filtres (actifs par défaut, suspendus, arrêtés, filtre inconnu → actifs), tri par prochaine échéance, « Demande en retard », « Terminé », liste vide ; onglet « Entretiens » de la rubrique « Demandes » ; bloc de la fiche du lieu avec « Ajouter un entretien » (lieu déjà choisi), rien sur la fiche d'un immeuble ; lectures bornées (US6-1, US6-2, FR-014)
- [ ] T032 [US6] Vue `list` et gabarits `maintenance/list.html`, `maintenance/_row.html` ; onglet dans `apps/core/sections.py` (`TABS["requests"]`, `EXACT` ou `PREFIXES`) et tests épinglés (`tests/core/test_section_tabs.py`, `tests/core/test_shell.py`, `tests/core/test_coming_soon.py`) ; bloc du lieu inscrit par `apps/directory/history.register` (`apps/maintenance/boxes.py`, gabarit `maintenance/_location.html`)

## Phase 9: Polish & Cross-Cutting Concerns

- [ ] T033 Serveur : `fildeau maintenance-requests` dans `deploy/bin/fildeau.py` (patron de `notifications-tick` : sautée pendant la page de maintenance, « absent » sans la commande, ligne `RESULT` seule lue, état `state/maintenance-requests`) et motif « entretiens » de `fildeau watch` (dernière passe en erreur ou de plus de 26 heures ; rien sans première passe ; `--essai entretiens`) ; `tests/ops/test_maintenance.py` (research.md R7, TM-051, TM-054)
- [ ] T034 Minuteur `deploy/systemd/fildeau-maintenance.service` et `deploy/systemd/fildeau-maintenance.timer` (05:30, `Persistent=true`), installés et activés par `deploy/server/bootstrap.sh` (étape `files`) ; test épinglé `tests/ops/test_notifications.py` mis à jour
- [ ] T035 Runbook `docs/operations/runbook.md` : section « Entretiens périodiques (lot F14) » (suivi, pannes, essai du motif, retour arrière : arrêter le minuteur) ; note de relais `fildeau-F14-entretiens.md` dans le dossier de notes partagé (étape serveur de JP)
- [ ] T036 Look : section « Entretiens (F14) » à la fin de `apps/core/static/core/site.css` (classes `maintenance-`) ; rangées au style de s1-16, cartes du téléphone au style C2, pastille de la famille « Dépannage » et « Chantier »
- [ ] T037 [P] Kit local `.local/kit-f14/` (port 8799, données fictives : `look_seed_f14.py`, `capture.py`, `planches_f14.py`) ; captures aux tailles des maquettes ; planches côte à côte dans `fildeau/.local/recette-look/planches-f14/`, regardées, envoyées
- [ ] T038 E2E `tests/e2e/test_maintenance.py` : bureau (enregistrer depuis la fiche du lieu avec l'aperçu, liste et filtres, suspendre, reprendre, arrêter) à 1280 × 800 et 1024 ; téléphone (carte « Entretien » à l'accueil, fiche, `entretiens/` refusé) à 390 × 844 et 320 px ; axe sans violation, clavier seul (FR-019), un entretien enregistré en un seul formulaire avec l'aperçu avant l'enregistrement (SC-003), aucune erreur CSP à la console, aucun défilement de côté
- [ ] T039 [P] Documentation : `docs/security/controls.md` (preuves de TM-050 à TM-054), `docs/architecture/overview.md` (app `maintenance`), `docs/plans/backlog.md` (F14), `docs/plans/current.md`
- [ ] T040 Suite complète (`pytest -m "not e2e"`, puis E2E en série), `ruff check` et `ruff format --check`, `makemigrations --check`, `manage.py check --fail-level WARNING`, Bandit (commande de la CI), frontières et inventaire des routes
- [ ] T041 Revue de sécurité dédiée (TM-050 à TM-054), puis `/gstack-review` (contrat vérifié) ; corrections avec leurs tests
- [ ] T042 QA dans le navigateur (`/gstack-qa`) sur le kit local, bureau et téléphone
- [ ] T043 Gitleaks sur un clone neuf, contrôle des noms réels, poussée avec refspec explicite, PR, CodeQL lu et corrigé, branche à jour avec `main`, `gh pr merge --auto --merge` ; rapport avec « Pour JP »

## Dependencies & Execution Order

- Phase 1 puis Phase 2 : bloquent tout (T004 et T005 avant le reste ; T010 avant T020 et T023).
- US1 (Phase 3) d'abord : sans entretien, rien d'autre.
- US2 (Phase 4) après US1 ; US3 (Phase 5) après US1 (et US2 pour les scénarios de création) ; US4 après US2 ; US5 après T004 (indépendante des écrans des entretiens) ; US6 après US1.
- Phase 9 après les stories ; T041 à T043 en dernier.

### Parallel Opportunities

- Phase 2 : T006, T007, T008, T009 en parallèle après T005.
- US2 : T017, T018, T019, T020 (tests) en parallèle ; puis T021 avant T022 et T023.
- US5 en parallèle de US3 et US4 (fichiers différents).
- Phase 9 : T037 et T039 en parallèle de T038.

## Implementation Strategy

- MVP : Phases 1 et 2, puis US1 et US2 (enregistrer, créer les demandes une seule fois au bon jour), vérifiés par leurs tests : c'est le critère d'acceptation du lot.
- Puis US3, US4, US5 (pastilles), US6.
- Puis serveur (commande, motif, minuteur), look, E2E, planches, revues, PR (D-078).
