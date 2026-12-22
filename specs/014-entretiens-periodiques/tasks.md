# Tasks: Entretiens périodiques

**Input**: Design documents from `specs/014-entretiens-periodiques/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/routes.md, quickstart.md, checklists/

**Tests**: obligatoires (constitution, principe IV) : chaque règle a son test, y compris négatif ; pour le calendrier, l'unicité des demandes, la concurrence, les droits, les notifications et la commande, les tests s'écrivent avant le code.

**Organization**: tâches groupées par story ; l'app `maintenance` se place au-dessus d'`interventions` et de `directory`, sous `notifications` (point d'appel `apps/maintenance/notify.py`). Les numéros R1 à R10 renvoient à research.md. Ne pas toucher à l'en-tête de `base.html` (session look C, lot F8). En parallèle : F5 (PR 45 : pastille « Chantier », `notifications.0004_worksite_late`), F6, F8 ; conflits de documents : garder les deux côtés.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance)
- **[Story]** : US1 à US6 de la spec

## Phase 1: Setup

- [x] T001 Relire les points d'appui : `apps/interventions/{models,services,extensions,forms_planning,planning,views_planning,intervention_ui,context_processors}.py`, gabarits `interventions/planning/{to_plan,day,_week}.html`, `interventions/field/{_entry,detail}.html`, `interventions/{list,detail,home}.html`, `apps/directory/{history,views,views_suggest,models}.py`, `apps/core/{audit,policies,sections,migration_safety}.py`, `apps/notifications/{models,services,push,apps,intake}.py`, `apps/intake/notify.py`, `deploy/bin/fildeau.py` (`notifications_tick`, `check_notifications`, `watch --essai`), `deploy/systemd/`, `deploy/server/bootstrap.sh`, `tests/{test_boundaries,test_access_inventory,test_migration_safety,pages,factories}.py`, `tests/ops/test_notifications.py`
- [x] T002 Fusionner `refs/remotes/origin/main` dans la branche (PR 47 : `tests/pages.py`, `assert_absent` pour tous les contrôles « pas de prix » ; F5 si fusionné) ; contrôles « pas de prix » de F5 non convertis à `assert_absent` signalés dans le rapport ; refaire la fusion juste avant la PR (T043, plan « Rollout »)
- [x] T003 App `maintenance` (`apps/maintenance/__init__.py`, `apps/maintenance/apps.py`) ajoutée à `INSTALLED_APPS` (`config/settings.py`) ; `tests/test_boundaries.py` : `maintenance` au-dessus d'`interventions` et de `directory`, sous `notifications` (FORBIDDEN de `maintenance` : `apps.staff`, `apps.exports`, `apps.intake`, `apps.chat`, `apps.notifications`, et `apps.worksites` s'il existe ; `apps.maintenance` interdit à `core`, `accounts`, `directory`, `interventions`, `staff`, `exports`, `intake`, `chat`) ; `apps.notifications` n'importe d'`apps.maintenance` que `apps.maintenance.notify` (`MAINTENANCE_DOORS`) ; liste fermée `MAINTENANCE_LINKS = {"core/sections.py": ["maintenance:list"]}` des routes de `maintenance` nommées par les autres apps (toutes sauf `maintenance` et `notifications`), comme `CHAT_LINKS`

## Phase 2: Foundational (bloque toutes les stories)

- [x] T004 Nature et échéance d'une demande : data-model.md Intervention.kind, Intervention.due_date dans `apps/interventions/models.py` et migration `apps/interventions/migrations/0009_kind_due_date.py` (valeur par défaut posée dans la base, contrainte des valeurs) ; `kind_label` devient la propriété `get_kind_display()` et, dans la même tâche, `apps/interventions/planning.py` cesse de lire `Intervention.kind_label` sur la classe (`KIND_LABEL`) : `Bar.kind`, `Bar.label` et la largeur du libellé lisent la nature de la demande de la barre (« Chantier » de F5 gardé pour une barre de chantier) ; `tests/interventions/test_field_labels.py:67` réécrit (libellé de chaque barre), `:66` gardé ; revue technique R2 ; `create_intervention` reçoit `kind` et `due_date` facultatifs (`apps/interventions/services.py`) ; `tests/interventions/test_kind.py` (dépannage par défaut, ligne insérée sans la colonne par la version d'avant : « depannage », valeur inconnue refusée par la base, libellés) ; `tests/test_migration_safety.py` vert (research.md R5, R9)
- [x] T005 Modèles `apps/maintenance/models.py` et migration `apps/maintenance/migrations/0001_initial.py` : data-model.md MaintenanceRule.location, MaintenanceRule.requester, MaintenanceRule.subject, MaintenanceRule.description, MaintenanceRule.every, MaintenanceRule.unit, MaintenanceRule.first_due, MaintenanceRule.ends_on, MaintenanceRule.lead_days, MaintenanceRule.usual_workers, MaintenanceRule.state, MaintenanceRule.counts_from, MaintenanceRule.created_by, MaintenanceRule.created_at, MaintenanceRule.updated_at, MaintenanceRule.version ; Occurrence.rule, Occurrence.due_date, Occurrence.intervention, Occurrence.created_at (contraintes et index du data-model) ; `tests/maintenance/test_models.py` (chaque contrainte refuse la ligne fautive, dont la seconde occurrence d'une même échéance)
- [x] T006 [P] Fabriques `MaintenanceRuleFactory`, `OccurrenceFactory` dans `tests/factories.py` (noms et lieux fictifs) ; `tests/maintenance/__init__.py`, `tests/maintenance/conftest.py`
- [x] T007 [P] Calendrier `apps/maintenance/schedule.py` (fonctions pures `add_months`, `due`, `creation_day`, `first_rank`, `upcoming`, `describe`, rang maximal ; research.md R1, R2) ; tests d'abord dans `tests/maintenance/test_schedule.py` : chaque fin de mois de 2027 à 2032 pour « tous les mois » depuis un 31, « tous les ans » depuis le 29.02.2028 (28.02 puis 29.02.2032), jours, semaines, délai plus long que le rythme (jamais avant l'échéance précédente), délai de 0 et de 365, fin, premier rang après le jour du décompte, rythme en toutes lettres (« Tous les jours », « Toutes les 2 semaines », « Tous les 6 mois », « Tous les ans », « Tous les 3 ans »), rang maximal, échéance au-delà du 31.12.9999 (999 ans, 999 jours : série terminée, jamais `OverflowError` ; revue technique) (TM-052)
- [x] T008 [P] Point d'appel `apps/maintenance/notify.py` (`register(event, fn)` une seule fois par auditeur ; `requests_created(interventions)`, `requests_failed(rules)` appelés en fin de passage ; erreur d'un auditeur journalisée sans données, sans annuler les demandes, comme `apps/intake/notify.py` ; research.md R8) ; `tests/maintenance/test_notify.py`
- [x] T009 [P] Intervenants proposés : `register_suggested_workers(reader)` et `suggested_workers(intervention)` dans `apps/interventions/extensions.py`, `use(...)` les sauve et les remet ; `PlanForm` (`apps/interventions/forms_planning.py`) coche les intervenants proposés quand la demande n'en a aucun, comptes actifs du terrain seulement (research.md R6) ; `tests/interventions/test_suggested_workers.py` (aucun lecteur : rien ; demande déjà affectée : inchangé ; compte désactivé ou du bureau : jamais proposé) ; lecteur de `maintenance` (intervenants habituels de l'entretien de la demande, data-model.md MaintenanceRule.usual_workers ; aucune lecture pour une demande qui n'est pas un entretien) dans `apps/maintenance/boxes.py`, inscrit par `MaintenanceConfig.ready()`, et `tests/maintenance/test_suggested.py` (FR-016)
- [x] T010 Types de notification (data-model.md §notifications.Notification, Notification.kind) `maintenance_due` (« Entretien à planifier ») et `maintenance_failed` (« Entretien non créé ») dans `apps/notifications/models.py` (libellés, texte de la cloche, texte de l'appareil = le libellé, cible) et migration `apps/notifications/migrations/000N_maintenance.py` au numéro libre suivant de `main` au moment de la PR (`0005` après `0004_worksite_late` si F5 est fusionné, sinon `0004`, plan « Rollout ») ; cibles `TO_TO_PLAN` et `TO_MAINTENANCE` (revue technique R3) ; `tests/notifications/test_kinds_maintenance.py` (la contrainte accepte les deux types et ceux de `main`, textes et cibles ; un type inconnu reste lu « Notification » sans lien)

## Phase 3: User Story 1 - Enregistrer un entretien pour un lieu (P1) 🎯 MVP

**Goal**: le bureau enregistre un entretien et voit son rythme et ses prochaines échéances ; le technicien est refusé.

**Independent Test**: un compte du bureau fictif enregistre « Détartrage du chauffe-eau », tous les 6 mois, prochaine échéance le 31.08.2027 ; la fiche montre 31.08.2027, 29.02.2028, 31.08.2028 et « Demande prévue le 01.08.2027 » ; un technicien reçoit 403.

- [x] T011 [P] [US1] Tests des droits d'abord, `tests/maintenance/test_rights.py` : chaque adresse et chaque méthode de contracts/routes.md (liste, création GET et POST, aperçu, fiche, modification GET et POST, suspendre, reprendre, arrêter GET et POST) : technicien 403, visiteur renvoyé à la connexion, Bureau et Direction admis, GET sur une action POST : 405 ; inventaire `tests/test_access_inventory.py` (SC-002, TM-050)
- [x] T012 [P] [US1] Tests du formulaire d'abord, `tests/maintenance/test_forms.py` : rythme 0 et 1000, unité inconnue, prochaine échéance passée, fin avant la prochaine échéance, modification qui ferait passer la fin avant la nouvelle prochaine échéance (erreur du champ, jamais 500 ; revue technique R13), délai 400 et −1, objet trop long, description vide, intervenant désactivé ou du bureau refusé, demandeur proposé d'après la régie de l'immeuble ; chaque erreur en français simple, liée à son champ (US1-2, FR-019)
- [x] T013 [US1] Service `create_rule` de `apps/maintenance/services.py` (data-model.md MaintenanceRule.counts_from, MaintenanceRule.created_by, MaintenanceRule.version ; journal `maintenance.create`) ; `tests/maintenance/test_services.py`
- [x] T014 [US1] Formulaire `RuleForm` de `apps/maintenance/forms.py` (data-model.md MaintenanceRule.location, MaintenanceRule.requester, MaintenanceRule.subject, MaintenanceRule.description, MaintenanceRule.every, MaintenanceRule.unit, MaintenanceRule.first_due, MaintenanceRule.ends_on, MaintenanceRule.lead_days, MaintenanceRule.usual_workers) : lieu fixé par `?lieu=` ou choisi parmi les lieux du répertoire avec les suggestions de la V1 (`directory:suggest`, `directory:choose`), version cachée ; `clean()` compare la fin à la prochaine échéance effective, nouvelle comprise (R13)
- [x] T015 [US1] Aperçu : vue `preview` (`apps/maintenance/views.py`) et fragment `apps/maintenance/templates/maintenance/_preview.html` (rythme en toutes lettres, trois prochaines échéances, jour de création, message simple si les valeurs sont incomplètes), rechargé par HTMX au changement, annoncé poliment (`aria-live`) ; `hx-get` porté par le groupe des champs du rythme avec `hx-include` des cinq champs `every`, `unit`, `next_due`, `ends_on`, `lead_days`, la vue ne lit que ces clés (revue technique R15) ; `tests/maintenance/test_preview.py` (attribut rendu sans objet, description ni jeton)
- [x] T016 [US1] Vues `create` et `detail` (`apps/maintenance/views.py`), adresses `apps/maintenance/urls.py` montées dans `config/urls.py`, gabarits `maintenance/form.html` et `maintenance/detail.html` (en-tête, état, lieu, demandeur, rythme, prochaines échéances, « Demande prévue le … », délai, fin, intervenants) ; `tests/maintenance/test_views.py` (scénario US1-1)

## Phase 4: User Story 2 - Recevoir la demande à temps, une seule fois (P1)

**Goal**: la tâche quotidienne crée la demande de chaque échéance au bon jour, une seule fois, et prévient le bureau.

**Independent Test**: calendrier simulé de trois ans, deux passages par jour : exactement six demandes pour « tous les 6 mois » depuis le 31.08.2027, aux bons jours, aucune en double ; une notification par passage.

- [x] T017 [P] [US2] Tests du passage d'abord, `tests/maintenance/test_generate.py` : création le jour prévu (US2-1 : statut « À planifier », priorité normale, nature « Entretien », échéance, objet, description, lieu et demandeur de l'entretien, auteur = celui de l'entretien même désactivé, journal `intervention.create` puis `intervention.maintenance`), second passage sans rien (US2-2), panne de plusieurs jours (US2-5) et échéance déjà passée créée au retour, fin, jour du décompte respecté, garde-fou de 50 et compte des reportées, échéance proche à l'enregistrement (jour de création déjà passé : créée au passage suivant), demande d'entretien annulée ou terminée (échéance servie, rien de nouveau), erreur sur un entretien sans effet sur les autres, `maintenance.failed` une seule fois par échéance, violation forcée de l'occurrence (aucune demande, compteur des numéros inchangé ; revue technique R10), résumé (FR-005, FR-006, FR-017, FR-018 ; TM-051)
- [x] T018 [P] [US2] Tests de concurrence d'abord, `tests/maintenance/test_concurrency.py` (vraies transactions, deux fils) : deux passages en même temps → une demande ; passage pendant une suspension ou une modification depuis l'écran → l'une passe avant l'autre, jamais deux demandes ; arrêt, suspension ou rythme changés et validés entre la recherche et le verrou → aucune demande sur l'ancien état (revue technique R9) ; deux passages simultanés en échec → une ligne `maintenance.failed`, une notification (R11) (research.md R3)
- [x] T019 [P] [US2] Simulation d'abord, `tests/maintenance/test_simulation.py` : trois ans, deux passages par jour (SC-001) ; « tous les mois » depuis le 31.01.2027 (US2-3) ; « tous les ans » depuis le 29.02.2028 (US2-4)
- [x] T020 [P] [US2] Tests des notifications d'abord, `tests/notifications/test_maintenance.py` : une notification par passage et par type, chaque compte actif du bureau et de la Direction, auteur de l'entretien compris (`actor=None`), jamais un technicien, textes pour une et plusieurs demandes, lien (`TO_TO_PLAN` : la demande ou « À planifier » ; `TO_MAINTENANCE` : la liste ; compte du terrain : aucun lien), appareil = « Entretien à planifier » ou « Entretien non créé » seulement, échec signalé une fois par échéance, second passage sans notification (FR-007, FR-018 ; TM-053)
- [x] T021 [US2] Passage `apps/maintenance/generate.py` (`run(today, *, dry_run=False)` : une lecture des entretiens actifs et de leurs échéances servies depuis `counts_from`, transaction seulement pour un entretien dû (revue technique R14) ; dans un `atomic` par entretien, entouré d'un `try` : verrou `services.locked_rule(pk)` (`select_for_update(of=("self",))`, R1, R9), relecture de tout l'entretien et des échéances servies, `create_intervention`, `record("intervention.maintenance")`, occurrence dans la même transaction ; après une erreur, seconde transaction courte sous le même verrou qui note `maintenance.failed` s'il manque (R11) ; journal du serveur : type de l'erreur, numéro de l'entretien, échéance, jamais le message (R12) ; data-model.md Occurrence.rule, Occurrence.due_date, Occurrence.intervention ; erreurs isolées par entretien ; résumé créées, reportées, erreurs ; notifications en fin de passage ; research.md R2, R3, R4)
- [x] T022 [US2] Commande `apps/maintenance/management/commands/create_maintenance_requests.py` (`--date`, `--dry-run`, `push.deferred()`, ligne `RESULT maintenance created=N deferred=N errors=N`, code 1 si erreur, 2 si date refusée ; contracts/routes.md §Commande) ; `tests/maintenance/test_command.py` (nombres seulement, aucun objet, lieu ni demandeur dans la sortie ; date de plus d'un jour dans le futur refusée ; jour suisse et non UTC (passage à 00:30 en Suisse) ; `--dry-run` n'écrit rien ; violation de contrainte forcée : ni objet ni description dans la sortie, les erreurs et les journaux, revue technique R12)
- [x] T023 [US2] Auditeur `apps/notifications/maintenance.py` inscrit dans `NotificationsConfig.ready()` (`apps/notifications/apps.py`), `notify(office_accounts(), …, actor=None)` ; liens des cibles `TO_TO_PLAN` et `TO_MAINTENANCE`, bureau seulement (`apps/notifications/services.py`, `link`)
- [x] T024 [US2] Performance `tests/maintenance/test_performance.py` : 500 entretiens actifs dont 50 dus, passage en moins d'une minute ; lectures de la base indépendantes du nombre d'entretiens sans échéance due ; nombre de lectures fixe après 10 ans simulés (rythmes d'un jour, d'une semaine, d'un mois) ; rythme changé sur une date déjà servie sans échéance sautée (revue technique R14) (SC-005)

## Phase 5: User Story 3 - Suspendre, reprendre, modifier ou arrêter (P2)

**Goal**: le bureau gère la vie d'un entretien sans fausses demandes ni rattrapage.

**Independent Test**: suspendu, rien n'est créé ; repris, seule l'échéance suivante l'est ; arrêté, plus rien et plus de boutons.

- [x] T025 [P] [US3] Tests d'abord, `tests/maintenance/test_lifecycle.py` : suspension (US3-1), reprise sans rattrapage (US3-2), changement de rythme avec une demande existante inchangée (US3-3), arrêt après confirmation, définitif (US3-4), modification d'un entretien arrêté renvoyée à la fiche, version périmée refusée sans rien écraser (cas limite des deux personnes), modifier l'objet seul d'un entretien « tous les mois » depuis un 31 sans glissement de la série (data-model.md §Transitions), journal avec les champs changés (description « modifiée », sans le texte)
- [x] T026 [US3] Services `update_rule`, `suspend`, `resume`, `stop` de `apps/maintenance/services.py` (verrou, version, data-model.md MaintenanceRule.state, MaintenanceRule.counts_from, MaintenanceRule.version ; journal) ; vues `edit`, `suspend`, `resume`, `stop` (`apps/maintenance/views.py`), gabarit `maintenance/stop.html`, boutons selon l'état dans `maintenance/detail.html`

## Phase 6: User Story 4 - Retrouver l'historique (P2)

**Goal**: la fiche d'un entretien montre ses demandes et son journal ; la fiche d'une demande d'entretien renvoie à l'entretien.

**Independent Test**: après deux demandes, une modification et une suspension, la fiche montre deux demandes et trois lignes de journal en plus de la création.

- [x] T027 [P] [US4] Tests d'abord, `tests/maintenance/test_history.py` : demandes créées (la plus récente d'abord, échéance, jour de création, numéro avec lien, statut actuel), journal dans l'ordre avec ses auteurs (« Système » pour une demande non créée), encadré « Entretien périodique » sur la fiche du bureau (objet, « Échéance le … », lien), rien sur la fiche du technicien ; lectures bornées (US4-1, US4-2)
- [x] T028 [US4] Encadré `apps/maintenance/boxes.py` inscrit par `MaintenanceConfig.ready()` (`extensions.register_detail_box`, jamais pour le terrain ni pour une demande qui n'est pas un entretien : nombre de lectures d'une fiche de la V1 inchangé) et gabarit `maintenance/_box.html` ; sections « Demandes créées » et « Journal » de `maintenance/detail.html` (libellés des actions et des champs)

## Phase 7: User Story 5 - Reconnaître un entretien sur tous les écrans (P2)

**Goal**: pastille « Entretien » partout où « Dépannage » s'affiche ; aucun prix pour le technicien.

**Independent Test**: une demande d'entretien planifiée pour un technicien montre « Entretien » sur les cinq écrans, de 320 px au bureau ; aucune page du technicien ne contient « CHF », « Prix » ni « factur ».

- [x] T029 [P] [US5] Tests d'abord, `tests/interventions/test_kind_display.py` : « Entretien » au tableau de bord, dans « À planifier » (avec « Échéance le … »), au planning (semaine et jour), à l'accueil du téléphone, dans les listes et la fiche du terrain, dans la liste et la fiche du bureau ; « Dépannage » inchangé pour les autres (contrat de non-régression R8 : assertions existantes de `tests/interventions/test_dashboard.py`, `test_field_screens.py`, `test_agenda.py`, `tests/e2e/test_field.py` et `test_planning.py` gardées telles quelles ; « Chantier » de F5 gardé ; types de notification de F2, F3 et F10 inchangés) ; pages du technicien sans mot de prix (`tests.pages.assert_absent`) (FR-013, FR-015, SC-004, SC-006)
- [x] T030 [US5] Gabarits et code : `apps/interventions/planning.py` (nature par demande au lieu de `KIND_LABEL`), `interventions/planning/_week.html`, `interventions/planning/day.html` (« Dépannage » écrit en dur), `interventions/field/_entry.html`, `interventions/field/detail.html`, `interventions/planning/to_plan.html` (pastille et échéance), liste et fiche du bureau (pastille pour les demandes d'entretien seulement, aucune nouvelle pastille « Dépannage ») ; pastille de la famille « Dépannage » et « Chantier », texte toujours écrit

## Phase 8: User Story 6 - Voir tous les entretiens (P3)

**Goal**: liste « Entretiens » dans « Demandes » et bloc sur la fiche d'un lieu.

**Independent Test**: trois entretiens dans trois états ; la liste montre l'actif par défaut, chaque filtre le sien ; la fiche du lieu montre ses entretiens et « Ajouter un entretien ».

- [x] T031 [P] [US6] Tests d'abord, `tests/maintenance/test_list.py` : filtres (actifs par défaut, suspendus, arrêtés, filtre inconnu → actifs), tri par prochaine échéance, « Demande en retard », « Terminé », liste vide ; onglet « Entretiens » de la rubrique « Demandes » ; bloc de la fiche du lieu avec « Ajouter un entretien » (lieu déjà choisi), rien sur la fiche d'un immeuble ; lectures bornées (US6-1, US6-2, FR-014)
- [x] T032 [US6] Vue `list` et gabarits `maintenance/list.html`, `maintenance/_row.html` ; onglet dans `apps/core/sections.py` (`TABS["requests"]`, `EXACT` ou `PREFIXES`) et tests épinglés (`tests/core/test_section_tabs.py`, `tests/core/test_shell.py`, `tests/core/test_coming_soon.py`) ; bloc du lieu inscrit par `apps/directory/history.register` (`apps/maintenance/boxes.py`, gabarit `maintenance/_location.html`)

## Phase 9: Polish & Cross-Cutting Concerns

- [x] T033 Serveur : `fildeau recurring-requests` dans `deploy/bin/fildeau.py` (patron de `notifications-tick` : sautée pendant la page de maintenance, « absent » sans la commande ; ligne `RESULT` lue même avec le code 1, heure et erreurs notées dans `state/recurring-requests`, puis code 13 `RECURRING_FAILED` s'il y a des erreurs ; sans `RESULT` : rien de noté, code 13 ; revue technique R4, R6) et motif « entretiens » de `fildeau watch` (dernière passe en erreur ou de plus de 26 heures ; rien sans première passe ; `--essai entretiens`) ; `TRIALS` et les lignes d'alerte étendus ; `tests/ops/test_recurring.py` (sautée, absent, ok, erreurs : état puis code 13, plantage : code 13 sans état, motif, essai ; research.md R7, TM-051, TM-054)
- [x] T034 Minuteur `deploy/systemd/fildeau-recurring.service` (`TimeoutStartSec=10min`) et `deploy/systemd/fildeau-recurring.timer` (07:00, `Persistent=true` ; revue technique R5, R6), installés et activés par `deploy/server/bootstrap.sh` (étape `files`) ; assertion épinglée de `tests/ops/test_notifications.py` étendue à `fildeau-recurring.timer`, jamais retirée (R8)
- [x] T035 Runbook `docs/operations/runbook.md` : section « Entretiens périodiques (lot F14) » (suivi, pannes, essai du motif, retour arrière : `fildeau rollback` seul, la passe répond « absent ») ; note de relais `fildeau-F14-entretiens.md` dans le dossier de notes partagé (étape serveur de JP)
- [x] T036 Look : section « Entretiens (F14) » à la fin de `apps/core/static/core/site.css` (classes `rule-`, et `--maintenance` pour la pastille, la carte, la tuile et la barre) ; rangées au style de s1-16, cartes du téléphone au style C2, pastille de la famille « Dépannage » et « Chantier »
- [x] T037 [P] Kit local `.local/kit-f14/` (port 8799, données fictives : `look_seed_f14.py`, `capture.py`, `planches_f14.py`) ; captures aux tailles des maquettes ; planches côte à côte dans `fildeau/.local/recette-look/planches-f14/`, regardées, envoyées
- [x] T038 E2E `tests/e2e/test_maintenance.py` : bureau (enregistrer depuis la fiche du lieu avec l'aperçu, liste et filtres, suspendre, reprendre, arrêter) à 1280 × 800 et 1024 ; téléphone (carte « Entretien » à l'accueil, fiche, `entretiens/` refusé) à 390 × 844 et 320 px ; axe sans violation, clavier seul (FR-019), un entretien enregistré en un seul formulaire avec l'aperçu avant l'enregistrement (SC-003), adresse de la requête de l'aperçu sans objet, description ni jeton (R15), aucune erreur CSP à la console, aucun défilement de côté
- [x] T039 [P] Documentation : `docs/security/controls.md` (preuves de TM-050 à TM-054), `docs/architecture/overview.md` (app `maintenance`), `docs/plans/backlog.md` (F14), `docs/plans/current.md`
- [x] T040 Suite complète (`pytest -m "not e2e"` : 4162 réussis sur le code final ; puis E2E en série dans les polices de la CI : 68 réussis), `ruff check` et `ruff format --check`, `makemigrations --check`, `manage.py check --fail-level WARNING`, Bandit (commande de la CI), frontières et inventaire des routes
- [x] T041 Revue de sécurité dédiée (TM-050 à TM-054), puis `/gstack-review` (contrat vérifié) ; corrections avec leurs tests : aucune faille retenue, aucun défaut, `SKILL_CONTRACT_MET`
- [x] T042 QA dans le navigateur (`/gstack-qa`) sur le kit local, bureau et téléphone : 9 parcours, un défaut corrigé (ISSUE-001, voir « Convergence »), score 93 → 95
- [x] T043 Fusion de `refs/remotes/origin/main` juste avant la PR (branche déjà à jour, `main` à `74e140b`), numéro de la migration des notifications vérifié (`0005_maintenance` après `0004_worksite_late`, `makemigrations --check`, plan « Rollout ») ; Gitleaks sur un clone neuf (aucune fuite), contrôle des noms réels (rien à regarder), poussée avec refspec explicite, PR, CodeQL lu et corrigé, branche à jour avec `main`, `gh pr merge --auto --merge` ; rapport avec « Pour JP »
- [x] T044 Relecture du 22.12.2026 (lot L7) : fiche d'un entretien en dix demandes et dix lignes de journal, puis « Voir tout » sur la même page, le lien d'une carte gardant l'autre ouverte (décision 9) ; listes vides en carte avec le calendrier, une phrase et l'action suivante (B-F13) ; le calendrier sur « Nouvel entretien », « Modifier l'entretien » et « Arrêter l'entretien » (V-F10) : `apps/maintenance/views.py`, `display.py`, `templates/maintenance/detail.html`, `list.html`, `form.html`, `stop.html`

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

## Convergence (19.12.2026)

Écarts de l'implémentation, décidés pendant les tranches (session autonome, choix recommandés), et
reportés dans `contracts/routes.md` :

- Lieu de l'entretien (T014) : au lieu des suggestions de la V1 (`directory:suggest`), une recherche
  par adresse sur la page même (`?adresse=`), qui liste les lieux du répertoire (`?lieu=<id>`) ;
  rien n'est créé dans le répertoire. Sans lieu, seule l'étape du lieu s'affiche ; la modification
  accepte `?changer=1` et `?lieu=<id>`.
- Aperçu (T015, amendement de R15) : sur la page de modification, la vue lit en plus
  `entretien=<id>` ; rythme et prochaine échéance inchangés, l'aperçu garde le départ de la série,
  comme l'enregistrement (aucune date qui glisse à l'écran).
- Notifications du passage (T022) : la commande est sous `notifications` dans les couches
  (`tests/test_boundaries.py`), elle n'utilise donc pas `push.deferred()` ; les envois vers
  l'appareil partent par le fil non démon de `push.start`, que le processus attend avant de finir.
- Résultat côté serveur (T033) : avec des erreurs, `RESULT recurring-requests failed …` (code 13)
  et les nombres dans le journal du serveur, plutôt que `ok …` puis le code 13 ; une passe sautée
  (page de maintenance) ou « absent » note l'heure avec 0 erreur ; un plantage (sans ligne
  `RESULT`, ou un code autre que 0 et 1) ne note rien.
- « Demande en retard » (T032) : entretien actif dont le jour de création de la prochaine échéance
  sans demande est passé alors qu'un passage aurait déjà pu la servir (jamais le jour où
  l'entretien est enregistré, repris ou changé de rythme : le prochain passage la crée ; défaut vu
  par l'E2E, test de régression dans `tests/maintenance/test_list.py`), ou dont le dernier
  passage a noté une erreur.
- Fiche de l'entretien (T028) : les 50 dernières demandes et les 100 dernières entrées du journal
  (lectures bornées) ; chaque demande avec son échéance, son jour de création et son statut ;
  « Système » pour une demande non créée.
- Pastille « Entretien » (T030, T036) : violette, avec l'icône du cycle (`i-refresh`), dans la
  famille de « Dépannage » et « Chantier » ; dans la colonne étroite du planning, le libellé reste
  lu par les lecteurs d'écran (masqué visuellement, jamais `display: none`).
- Journal de la demande créée : action `intervention.maintenance`, « Créée par l'entretien
  périodique », champ « Échéance », valeur « jj.mm.aaaa (entretien n° N) ».
- Tests T012 et T013 : `tests/maintenance/test_forms.py` et `tests/maintenance/test_services.py`
  gardent ce que les écrans ne couvrent pas déjà (`tests/maintenance/test_views.py`,
  `tests/maintenance/test_lifecycle.py`) : fin comparée à la nouvelle échéance (R13), entretien en
  retard modifié sans changer sa date, comptes refusés comme intervenants, enregistrement sans
  changement, version périmée, entretien arrêté figé.
- E2E (T038) : le passage quotidien est lancé par le test comme le minuteur le ferait (commande de
  gestion sur la base du serveur de test). Le pire cas des mots longs a montré deux fiches qui
  défilaient de côté à 320 px : celle de l'entretien (titre et définitions) et celle de la demande
  de la V1 (définitions) ; le titre (`h1.rule-heading`) et les définitions de toutes les fiches
  (`dl.details dd`) passent maintenant à la ligne.
- Planches (T037, 13 planches regardées une à une) : quatre écarts corrigés. La carte « Entretien »
  de l'accueil du téléphone avait le liseré bleu des dépannages : liseré violet, comme le vert de
  « Chantier » (une urgence garde son rouge). La fiche du téléphone montrait la clé du dépannage :
  tuile violette aux flèches du cycle. À 1024 px, la pastille d'« À planifier » élargissait la
  colonne du numéro et coupait « Planifier » : la pastille et « Échéance le … » passent sur deux
  lignes (la date reste d'un seul tenant). Au téléphone, la liste des entretiens coupait la
  prochaine échéance : l'objet, le lieu et la date passent à la ligne. Écart gardé : dans la
  semaine du planning, une demi-journée reste étroite et son libellé coupé (« Q… »), comme les
  dépannages d'une demi-journée de la V1.
- Revues et QA (T041, T042) : revue de sécurité sans faille retenue ; `/gstack-review` en ligne
  sans défaut (contrat vérifié sur un extrait de la transcription). La QA dans le navigateur
  (9 parcours, bureau et téléphone, 1280, 1024 et 390 px) a trouvé un défaut, corrigé
  (`5017c71`, ISSUE-001) : quand le jour de création d'une échéance était déjà passé (entretien
  enregistré ou modifié à moins de 30 jours de l'échéance), l'aperçu et la fiche disaient
  « demande prévue le » avec une date passée ; ils disent maintenant « demande au plus tard
  demain matin », comme le prévoit la spécification (cas limites). Tests de régression dans
  `tests/maintenance/test_preview.py` et `tests/maintenance/test_views.py`. Les lignes
  `htmx:afterRequest` et `htmx:sendAbort` de la console pendant la saisie ne sont pas des
  erreurs de l'application : htmx 2.0.10 écrit ainsi chaque requête d'aperçu abandonnée
  (remplacée par la suivante, `hx-sync`).
