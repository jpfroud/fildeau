# Tasks: Chantiers

**Input**: Design documents from `specs/011-chantiers/` (spec, plan, research, data-model, contracts/routes.md, quickstart)
**Prerequisites**: plan.md, spec.md ; branche `f5-chantiers` partie de `origin/main` à `d9effb4` (19.12.2026)

**Tests**: demandés (constitution IV) : chaque tranche écrit ses tests avec le code, les règles et les droits négatifs d'abord ; fuite du devis cherchée dans chaque réponse du terrain ; concurrence de deux fins et de deux passes du contrôle ; migrations ; un parcours E2E avec axe.

**Organization**: fondations, puis une phase par user story dans l'ordre des priorités (US1 à US3 en P1, US4 à US6 en P2, US7 en P3), puis finitions et livraison.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut avancer en parallèle (fichiers différents, sans dépendance)
- **[Story]** : US1 à US7 de la spec

## Phase 1: Setup

- [x] T001 Relire le planning (`apps/interventions/planning.py`, `agenda.py`, `availability.py`, `extensions.py`, `closures.py`, `views_planning.py`, `views_field.py`, `views_billing.py`, `photos.py`, `attachments.py`), `apps/core` (`sections.py`, `urls_soon.py`, `policies.py`, `audit.py`, `migration_safety.py`, `base.html`), `apps/notifications` (`models.py`, `services.py`, `push.py`, `notifications_tick.py`), `deploy/bin/fildeau.py` (`TICK_LINE`) et les tests de frontières et d'inventaire
- [x] T002 Application `apps/worksites` (`apps.py`, `__init__.py`, `INSTALLED_APPS` dans `config/settings.py`, `path("chantiers/", include("apps.worksites.urls"))` avant les pages « Bientôt » dans `config/urls.py`) ; route `chantiers` retirée de `apps/core/urls_soon.py` et entrée `chantiers` retirée de `SOON` et de `FOR_EVERYONE` dans `apps/core/sections.py` (test `FOR_EVERYONE <= set(SOON)` dans `tests/core/test_coming_soon.py` ; revue du plan) ; frontières dans `tests/test_boundaries.py` : les couches du dessous n'importent pas `apps.worksites`, `worksites` n'importe ni `staff`, ni `intake`, ni `exports`, ni `notifications`, liste `WORKSITE_LINKS` des routes de `worksites` nommées par `core`
- [x] T003 Kit local `.local/recette-look/outils-f5/` (copie de `outils-f4` : port 8796, conteneurs `fildeau-f5-*`, réseau `fildeau-f5`, dossier `fildeau-f5`), hors Git
- [x] T004 Lecteurs d'abord (D-270) : PR préparatoire depuis `origin/main`, dans un dossier de travail à part (`fildeau-f5-prep`, à côté du dépôt ; branche `f5-prep-notifications`), qui fait passer les quatre lectures directes du type par une seule fonction tolérante (`apps/notifications/models.py` `Notification.info`, `apps/notifications/services.py` `link`, `apps/notifications/push.py` `push_text` et `deliver` : texte enregistré, aucun lien, jamais urgent, rien vers les appareils ; `notify()` reste stricte) ; tests `tests/notifications/test_unknown_kind.py` à la vraie frontière (ligne d'un type inconnu insérée après retrait de la contrainte du type dans la transaction du test : liste, page de la notification, `push_text`, `deliver`) ; contrôles, Gitleaks, revue GStack, fusion automatique (D-078) ; dossier retiré ensuite par `git worktree remove`

## Phase 2: Foundational (bloque toutes les stories)

- [x] T005 Modèles `apps/worksites/models.py` et migration `apps/worksites/migrations/0001_initial.py` selon data-model.md : `WorksiteCounter.year`, `WorksiteCounter.last_number` ; `Worksite.number`, `Worksite.name`, `Worksite.requester`, `Worksite.building`, `Worksite.quote_reference`, `Worksite.quote_amount`, `Worksite.manager`, `Worksite.team`, `Worksite.cover`, `Worksite.cancelled_at`, `Worksite.cancelled_by`, `Worksite.invoice_reference`, `Worksite.invoiced_at`, `Worksite.invoiced_by`, `Worksite.created_at`, `Worksite.created_by`, `Worksite.updated_at` ; `Step.worksite`, `Step.label`, `Step.start_date`, `Step.end_date`, `Step.team`, `Step.done_at`, `Step.done_by`, `Step.late_notice_end`, `Step.removed_at`, `Step.removed_by`, `Step.created_at` ; `Photo.worksite`, `Photo.step`, `Photo.observation`, `Photo.file`, `Photo.original_name`, `Photo.size`, `Photo.uploaded_at`, `Photo.uploaded_by`, `Photo.removed_at`, `Photo.removed_by` ; `Observation.worksite`, `Observation.step`, `Observation.text`, `Observation.created_at`, `Observation.author`, `Observation.removed_at`, `Observation.removed_by` ; `Document.worksite`, `Document.kind`, `Document.label`, `Document.file`, `Document.original_name`, `Document.content_type`, `Document.size`, `Document.has_prices`, `Document.team_visible`, `Document.uploaded_at`, `Document.uploaded_by`, `Document.removed_at`, `Document.removed_by` ; contraintes et index de data-model.md ; `WorksiteQuerySet.with_progress(today)` et `StepQuerySet.active()` ; tests `tests/worksites/test_models.py` (chaque contrainte refuse sa valeur interdite ; `with_progress` sur 0, 1 et 3 étapes dont une retirée) et migration compatible (`tests/test_migration_safety.py`)
- [x] T006 [P] Règles pures `apps/worksites/states.py` (état du chantier et de l'étape, avancement, segments, « Étape n sur N », « Dates à fixer ») : seul juge de l'état et du retard, aussi pour les filtres de la liste et les compteurs (revue du plan, R4) ; tests `tests/worksites/test_states.py` sans base (toutes les lignes des deux tableaux d'état de data-model.md, retard dès le lendemain de la fin, 0 % sans étape, arrondi entier)
- [x] T007 [P] Droits `apps/worksites/access.py` (`worksites_visible_to`, `can_act_on_step`, `can_remove`, D-221 ; `field_documents`, seul choix des documents du terrain, revue du plan R4) ; tests `tests/worksites/test_access.py` : matrice bureau, Direction, responsable, équipe par défaut, équipe d'une étape, équipe d'une étape retirée, chantier annulé, compte désactivé, technicien qui n'intervient plus sur le terrain
- [x] T008 [P] Registre `apps/interventions/sites.py` (`SiteSpan`, `OfficeSites`, `FieldSites`, `register`, `provider`, `use`, fournisseur vide) ; tests `tests/interventions/test_sites_registry.py` (vide par défaut dans `use()`, inscription unique)
- [x] T009 Numéro « CH-AAAA-NNN » (`apps/worksites/services.py`, `allocate_number`, data-model.md `Worksite.number`, `WorksiteCounter.last_number`) ; tests : suite par année, au-delà de 999, deux attributions concurrentes distinctes (`tests/worksites/test_numbering.py`)

## Phase 3: User Story 1 - Le bureau crée un chantier et ses étapes (P1) 🎯 MVP

**Goal**: fiche du chantier, étapes datées avec leurs équipes, liste avec recherche et filtres.
**Independent Test**: spec §US1 (chantier de trois étapes, « En préparation » puis « En cours », recherche, 403 du technicien).

- [x] T010 [US1] Tests d'abord `tests/worksites/test_views_office.py` : création (numéro, « En préparation », « Dates à fixer », 0 %), modification au journal, étapes (ajout avec l'équipe par défaut copiée, numérotation par dates, modification, retrait refusé si terminée ou avec photo ou observation), recherche (nom, numéro, client, rue, localité) et filtres d'état, 403 du technicien sur chaque adresse du bureau, anonyme 302
- [x] T011 [US1] Services `apps/worksites/services.py` : création et modification du chantier (data-model.md `Worksite.requester`, `Worksite.building` par `apps/directory/services.py`), ajout, modification et retrait doux d'une étape (data-model.md `Step.removed_at`), refusés sur un chantier facturé ou annulé (data-model.md, gestes refusés) ; chaque geste au journal (`object_type` « worksite » et « worksite_step » ; changements de la fiche par `apps/directory/services.py` `journal_changes`)
- [x] T012 [US1] Formulaires `apps/worksites/forms.py` : chantier (client et lieu trouvés ou créés, responsable parmi les comptes actifs, équipe par défaut parmi les intervenants actifs, devis, photo du chantier : data-model.md `Worksite.cover`, une de ses photos ou une image envoyée avec la fiche), étape (data-model.md `Step.start_date`, `Step.end_date` : message clair si la fin précède le début ; `Step.team`)
- [x] T013 [US1] Vues et adresses `apps/worksites/views.py`, `apps/worksites/urls.py`, `apps/worksites/converters.py` : `worksites:list`, `create`, `detail` (onglet Étapes), `edit`, `step_add`, `step_edit`, `step_remove` (contracts/routes.md)
- [x] T014 [US1] Gabarits `apps/worksites/templates/worksites/` : `list.html` et `_row.html` (style s1-16), `form.html`, `step_form.html`, `detail.html` (en-tête, carte, onglets, frise des étapes, panneau du bureau, historique) ; classes `ws-` dans `apps/core/static/core/site.css`
- [x] T015 [US1] Menu et sections : `apps/core/templates/base.html` (menu du bureau et du terrain, onglet « Chantiers » du téléphone vers `worksites:list`), `apps/core/sections.py` (`QUICK`, `EXACT`, `PREFIXES`, section « chantiers ») ; tests `tests/core/test_shell.py`, `tests/core/test_coming_soon.py`, `tests/interventions/test_home_phone.py` mis à jour
- [x] T016 [US1] Inventaire `tests/test_access_inventory.py` : valeur d'exemple « CH-2026-001 » ; politique de chaque nouvelle adresse

**Checkpoint**: le bureau tient ses chantiers et leurs étapes ; rien d'autre n'a changé.

## Phase 4: User Story 2 - L'équipe suit son chantier au téléphone (P1)

**Goal**: même fiche au terrain, fin et réouverture d'une étape, photos et observations.
**Independent Test**: spec §US2.

- [x] T017 [US2] Tests d'abord `tests/worksites/test_views_field.py` : liste et fiche du technicien (ses chantiers seulement, 404 sinon), fin sans photo (page de rappel, rien changé), « Terminer quand même », fin avec photo, réouverture et historique, 403 sur l'étape d'une autre équipe, deux fins simultanées (une seule enregistrée), photos (plusieurs, étape choisie, refus d'un fichier abîmé), observation sans notification, retraits par l'auteur ou le bureau (403 sinon) ; fuite : aucune réponse servie au technicien ne contient le montant ni la référence fictifs du devis (data-model.md `Worksite.quote_amount`, `Worksite.quote_reference`), « À facturer » ni « Facturé »
- [x] T018 [US2] Fin et réouverture dans `apps/worksites/services.py` (data-model.md `Step.done_at`, `Step.done_by` : verrou de l'étape, fin déjà faite sans erreur ; refus si le chantier est facturé ou annulé)
- [x] T019 [US2] Photos et observations `apps/worksites/files.py` (chaîne `apps/core/uploads.py` et `apps/interventions/photos.py` ; data-model.md `Photo.file`, `Photo.original_name`, `Photo.size`, `Photo.step`, `Photo.observation`, `Observation.text`, `Photo.removed_at`, `Observation.removed_at` ; fichier effacé après la validation ; une photo jointe à l'observation d'une étape porte cette étape ; retrait de la photo du chantier : data-model.md `Worksite.cover` vidé)
- [x] T020 [US2] Vues `apps/worksites/views.py` et `apps/worksites/views_files.py` : `step_done`, `step_reopen`, `photo_add`, `photo_remove`, `photo`, `photo_thumb`, `observation_add`, `observation_remove` ; contexte du terrain construit sans les données du bureau ; réponses des fichiers par deux aides (revue du plan, R5) : `apps/core/uploads.py` `private_file` et `apps/interventions/photos.py` `thumbnail_response` (clé `vignette-chantier:{pk}`), utilisées aussi par `apps/interventions/views_attachments.py` (`serve`, `thumb`) sans changement de leurs tests ; test du contrat `tests/core/test_uploads.py` (`no-store`, `nosniff`, 404 si le fichier manque)
- [x] T021 [US2] Gabarits : onglet Photos, vignettes et « +n » sous chaque étape, page de rappel, formulaires de photos et d'observation (téléphone, cibles de 44 px)
- [x] T022 [US2] Inventaire : `test_mixed_policy_only_opens_files` élargi aux routes de fichiers des chantiers ; docstring de `apps/core/policies.py`

**Checkpoint**: critère « une étape terminée sans photo donne un rappel, sans bloquer ».

## Phase 5: User Story 3 - Le chantier au planning et sur l'accueil (P1)

**Goal**: barres vertes, « Sur chantier », repères du mois, cartes et compteur du technicien.
**Independent Test**: spec §US3.

- [x] T023 [US3] Tests d'abord `tests/interventions/test_planning_sites.py` avec un fournisseur de test (`sites.use`) : barres vertes (libellé, lien, « En retard »), pas de colonne pour un jour fermé couvert par une étape, « Sur chantier » et jamais « Disponible », absence et intervention du même jour gardées, repères et phrase du mois, semaine et accueil du technicien (compteur « Chantier », cartes d'abord, « À venir » par le prochain jour occupé) ; jours occupés (D-271) par une table partagée lue par la semaine, le jour, le mois et l'accueil (férié au milieu d'une étape, samedi fermé, fermeture, étape posée seulement sur des jours fermés, étape sans personne : « Fermé », jamais « Sur chantier ») ; étapes en retard de ses équipes en tête de « Pas encore terminées », avec « En retard » écrit, comptées dans « Pas terminées » (D-272) ; non-régression FR-025 : les tests de 002 passent sans changement de sortie
- [x] T024 [US3] Fournisseur `apps/worksites/provider.py` : `spans(start, end, worker=None)` (deux requêtes : étapes de la période avec chantier et intervenants, par la table des équipes ; étapes actives de ces chantiers pour le rang et les segments ; chantiers annulés et étapes retirées exclus) et `field(user, today)` (dont les étapes en retard de ses équipes, D-272) ; tests `tests/worksites/test_provider.py`
- [x] T025 [US3] `apps/interventions/planning.py` : `site_days(start, end, open_days)` (D-271 ; jours ouvrés de la période lus une fois par page, et au technicien seulement s'il a une étape dans la période), `Bar.site`, placement commun dans `_bars`, étapes de la semaine dans `office_week`, `Day.sites` dans `worker_week`, étapes d'aujourd'hui, à venir et en retard dans `worker_lists` (D-272)
- [x] T026 [US3] `apps/interventions/availability.py` (`lines_for(…, sites=())`) et `apps/interventions/agenda.py` (`MonthDay.on_site`, `day()`)
- [x] T027 [US3] Vues `apps/interventions/views_planning.py` (accueil du terrain : `FieldSites`, étapes d'aujourd'hui et à venir) et `apps/interventions/views_field.py` (semaine) ; gabarits `planning/_week.html`, `planning/day.html`, `planning/month.html`, `field/_week.html`, `_home_phone.html` (« Chantier » à la place de « À venir »), `field/_site_card.html` (carte verte « Étape n sur N » et ses segments)
- [x] T028 [US3] Tests qui fixent un nombre de requêtes (`tests/interventions/test_field_screens.py`) : nouvelle valeur et raison écrite (deux requêtes pour les étapes ; trois de plus au technicien, horaires et jours fermés, seulement s'il a une étape dans la période), et nombre fixe quel que soit le nombre d'étapes
- [x] T049 [US3] Alerte de « Planifier » (D-275, FR-026, revue R7) : `apps/interventions/absences.py` `planning_alerts` ajoute, après les jours fermés et les absences, une alerte sans blocage par intervenant affecté et par étape qui occupe un jour du rendez-vous (`site_days`, registre `sites`) ; tests dans `tests/interventions/test_planning_sites.py` (alerte avec le numéro et le nom du chantier, aucune un jour fermé ni hors de l'étape, aucune pour un chantier annulé ou une étape retirée, intervention planifiée quand même)

**Checkpoint**: critère « un chantier de trois étapes avec équipes apparaît au planning et dans l'onglet de chaque intervenant ».

## Phase 6: User Story 4 - Retards signalés (P2)

**Goal**: « En retard » partout ; une notification à la Direction par étape et par date de fin.
**Independent Test**: spec §US4.

- [x] T029 [US4] Tests d'abord `tests/worksites/test_late.py` (prise une seule fois par étape et par date de fin, nouvelle date, réouverture jamais signalée, exclusions annulé, facturé, terminé, retiré ; deux prises simultanées ; parité du retard SQL de la prise et de `states.step_state`, revue R4) et `tests/notifications/test_worksite_late.py` (jour ouvré selon les horaires, fériés et fermetures, avant et après 7 h, Direction active seulement, aucun compte actif de la Direction : rien de pris ni marqué puis signalé au contrôle suivant qui en trouve un (D-274), un message par chantier, texte sans nom, adresse ni prix, lien vers la fiche ; nombre de requêtes : aucune avant 7 h, une seule sans étape à signaler) et `tests/notifications/test_commands.py` (ligne `RESULT notifications …` inchangée puis `RESULT worksites …` ; erreur du contrôle : urgences livrées et leur ligne écrite, puis code 3, D-273 ; envois des retards faits par la passe elle-même, pas par un fil lancé après)
- [x] T030 [US4] `apps/worksites/late.py` (`claim_newly_late`, data-model.md `Step.late_notice_end`)
- [x] T031 [US4] `apps/notifications/models.py` (data-model.md `Notification.kind` : valeur `worksite_late` et contrainte du type refaite ; `KINDS` et cible ; data-model.md `Notification.worksite`) et migration `apps/notifications/migrations/0002_…` (admise par `apps/core/migration_safety.py`) ; `apps/notifications/push.py` (numéro du chantier dans la charge des appareils) ; `apps/notifications/services.py` (`notify(…, worksite=)`, `link`, `rows`) ; `apps/notifications/worksites.py` (`notify_late_steps` : ordre heure, étapes à signaler, jour ouvré, comptes de la Direction, puis prise et messages dans une transaction à l'intérieur du `push.deferred()` de la commande) ; `apps/notifications/management/commands/notifications_tick.py` (second bloc et ligne ; code 3 par `CommandError(returncode=3)` après la ligne des urgences si le contrôle échoue, D-273)
- [x] T032 [US4] Marque « En retard » sur la fiche, la liste, les échéances, les barres et les cartes (texte et couleur, jamais la couleur seule)
- [x] T048 [US4] Surveillance du serveur (D-273) : tests d'abord `tests/ops/test_notifications.py` (faux système de `tests/ops/fakes.py`), puis `deploy/bin/fildeau.py` : code 3 de la passe avec la ligne des urgences = passe des urgences notée (`stamp_tick`), journal « contrôle des retards en échec : code=3 » ; heure `worksites-check` notée à chaque code 0 (avec ou sans ligne `RESULT worksites`), créée si elle manque à la première passe en code 3 ; `check_worksites` et motif « chantiers » dans `alert_lines` (essai compris) après 10 minutes, texte « le contrôle des retards des chantiers ne tourne plus ; les alertes d'urgence partent » ; tout autre code : échec de la passe comme aujourd'hui

**Checkpoint**: critère « une étape en retard passe en rouge et notifie une seule fois ».

## Phase 7: User Story 5 - Plans et documents, jamais de prix au terrain (P2)

**Goal**: plans et documents choisis par le bureau ; aucun prix au terrain.
**Independent Test**: spec §US5.

- [x] T033 [US5] Tests d'abord `tests/worksites/test_documents.py` : formulaire et base refusent « avec prix » et « visible par l'équipe » ensemble (data-model.md `Document.has_prices`, `Document.team_visible`), le technicien voit seulement les documents visibles sans prix, 404 sur l'adresse directe des autres, nom d'un document caché absent de ses pages, compteurs Plans (n) et Documents (n) du technicien sans les documents cachés (un seul choix, `access.field_documents`, revue R4), modification des cases au journal, retrait (data-model.md `Document.removed_at`)
- [x] T034 [US5] Documents dans `apps/worksites/files.py`, formulaires, vues `document_add`, `document_edit`, `document_remove`, `document_file` (data-model.md `Document.kind`, `Document.label`, `Document.file`, `Document.content_type`), onglets Plans et Documents

**Checkpoint**: critère « un technicien ne voit ni le montant du devis ni un document à prix ».

## Phase 8: User Story 6 - Tableau de bord du bureau (P2)

**Goal**: compteurs D-220, « Échéances chantiers », « Chantiers en cours (n) ».
**Independent Test**: spec §US6.

- [x] T035 [US6] Tests d'abord `tests/interventions/test_dashboard_sites.py` : ordre et liens des quatre compteurs, nombre rouge « À reprogrammer » sur « Interventions » et son onglet (paresseux, bureau seulement, absent à zéro), échéances (retards d'abord, cinq au plus), chantiers en cours (trois au plus, photo ou illustration, `<progress>` et pourcentage écrit), « Documents récents » toujours « Bientôt », mêmes compteurs au téléphone
- [x] T036 [US6] `apps/worksites/provider.py` : `office(request, today)` (`OfficeSites`) et blocs `templates/worksites/_deadlines_box.html`, `_running_box.html`
- [x] T037 [US6] `apps/interventions/views_planning.py` et `templates/interventions/home.html`, `_home_phone.html` (bureau) ; `apps/interventions/context_processors.py` (`nav_to_reschedule`) ; `apps/core/sections.py` (`TAB_COUNTS`) ; `base.html` ; `tests/core/test_shell.py` (les deux pastilles d'une seule agrégation paresseuse : aucune requête à la construction, une seule à la lecture, comme `tests/core/test_shell.py:185` aujourd'hui)

## Phase 9: User Story 7 - Fin du chantier et facturation (P3)

**Goal**: « À facturer » jusqu'à la référence de facture ; annulation et réactivation.
**Independent Test**: spec §US7.

- [x] T038 [US7] Tests d'abord `tests/worksites/test_billing.py` : chantier terminé dans « À facturer » et dans son compteur, référence saisie, corrigée puis effacée au journal (data-model.md `Worksite.invoice_reference`, `Worksite.invoiced_at`, `Worksite.invoiced_by`), étapes figées pour tous une fois facturé, annulation refusée si facturé (data-model.md `Worksite.cancelled_at`, `Worksite.cancelled_by`), gestes refusés sur un chantier annulé sauf la réactivation, réactivation tel qu'il était, technicien : « Terminé » seulement
- [x] T039 [US7] Services et vues `invoice`, `cancel`, `restore` ; panneau du bureau ; `OfficeSites.to_invoice` et bloc `templates/worksites/_to_invoice_box.html` ; `apps/interventions/views_billing.py` et `templates/interventions/billing/to_invoice.html`

**Checkpoint**: critère « un chantier terminé entre dans À facturer ».

## Phase 10: Polish & Cross-Cutting Concerns

- [x] T040 Données fictives `apps/worksites/management/commands/seed_demo_worksites.py` (research.md R9) ; tests `tests/worksites/test_seed.py` (refus sur base protégée, relance sans doublon, trois états)
- [x] T041 E2E `tests/e2e/test_worksites.py` : trois des cinq critères du lot (planning et onglet de chaque intervenant ; rappel sans photo ; « À facturer » ; les deux autres, retard et prix, par T017, T029 et T033), axe au bureau (1280 × 800) et au téléphone (390 × 844), aucun défilement horizontal à 320 px
- [x] T042 Converge (`/speckit-converge`) : code comparé à la spec, au plan et aux tâches ; tâches ajoutées si un écart reste
- [x] T043 Documentation : `docs/security/threat-model.md` (TM-025 à TM-034), `docs/security/controls.md`, `docs/design/look-noir-premium.md` (classes `ws-`), `docs/operations/runbook.md` (lecture de `RESULT worksites …`, code 3, motif « chantiers » de `watch`, procédure de l'étape « fichiers » du script du serveur ; aucune tâche nouvelle du serveur), `docs/architecture/overview.md` (app `worksites`, registre `sites`), `docs/plans/backlog.md` (F5), `docs/plans/current.md` (section du lot, état des tests et CI)
- [x] T044 Look : captures du kit et planches côte à côte (s1-13 tableau de bord, s1-07 accueil du technicien, s1-10 fiche au téléphone, s1-16 liste), regardées avant d'en parler ; chemins envoyés ; conteneurs du kit arrêtés
- [x] T045 Contrôles complets : `ruff check`, `ruff format --check`, suite complète et couverture, E2E, Bandit, `makemigrations --check`, contrôle des migrations, Gitleaks avant le premier envoi (3884 verts, couverture 95,68 %, 63 parcours E2E ; détail dans `docs/plans/current.md`, « État des tests et CI »)
- [x] T046 Revue GStack (`/gstack-review`, en ligne) jusqu'à une revue propre ; QA au navigateur sur le kit (revue : 1 point corrigé, `5e32ac3` ; 4 morceaux de garde-fous relus et gardés ; contrat `SKILL_CONTRACT_MET` ; QA du kit sur le code final : 5 rôles et tailles, 104 pages, 777 liens et images, 0 problème)
- [ ] T047 Livraison (D-078) : envoi de la branche, PR, CodeQL et commentaires lus une fois et corrigés, branche à jour avec `main` (migration `notifications/0002` régénérée si F10 a fusionné la sienne d'abord), `gh pr merge --auto --merge` (après une seule lecture, `gh run list`, du déploiement réussi de `main` qui contient T004), note de relais `fildeau-F5-chantiers.md`, procédures du runbook (lecture de `RESULT worksites …`, code 3, motif « chantiers », étape « fichiers » du script du serveur, D-273) envoyées à la session principale, compte rendu final avec « Pour JP »

## Dependencies & Execution Order

### Phase Dependencies

- Setup (T001–T004) → Foundational (T005–T009) → stories ; T004 (PR préparatoire) avance seule et doit être en ligne avant T047.
- US1 (T010–T016) avant toutes les autres : les autres stories ont besoin de chantiers et d'étapes.
- US2 et US3 peuvent avancer en parallèle après US1 (fichiers différents : `apps/worksites/views*.py` contre `apps/interventions/*`).
- US4 après US2 (fin d'une étape) ; T048 (script du serveur) après T031 (code 3 de la passe) ; US5 après US1 ; US6 après US3 (fournisseur) ; US7 après US2.
- Finitions après les stories ; T047 en dernier.

### User Story Dependencies

- US1 : aucune autre story.
- US2 : US1. US3 : US1. US4 : US1, US2. US5 : US1. US6 : US1, US3. US7 : US1, US2.

### Within Each User Story

- Tests d'abord, puis modèles et services, puis vues et gabarits, puis intégration.

### Parallel Opportunities

- T006, T007, T008 (fichiers différents) ; dans US1, T012 et T014 après T011 ; US2 et US3 ; US5 et US6 ; T043 pendant T044.

## Parallel Example: User Story 3

```text
T024 fournisseur (apps/worksites/provider.py)
T025 planning (apps/interventions/planning.py)    ← après T023
T026 jour et mois (availability.py, agenda.py)
```

## Implementation Strategy

### MVP First (User Story 1 Only)

US1 seule donne déjà la fin du tableau Excel du bureau ; les critères du lot demandent US1 à US4, US5 et US7.

### Incremental Delivery

Une PR pour tout le lot (règle du programme), construite tranche par tranche ; chaque tranche laisse la suite verte.

### Parallel Team Strategy

Une seule session écrit (ce lot) ; aucun autre lot ne touche `apps/worksites` ; conflits possibles avec F10 (`notifications/0002`) et look-C (`_home_phone.html`) : garder les deux côtés.

## Notes

- Tâches cochées au fil du lot ; les cases de `checklists/securite-integration.md` appartiennent au relecteur.

## Phase 11: Convergence

Écarts relevés par la revue de convergence (lecture seule, 19.12.2026) et vérifiés dans le code ; les plus graves d'abord.

- [x] T050 Barre d'une étape en retard (semaine du bureau et « Planning des équipes ») : un repère qui n'est pas la couleur, le triangle d'alerte des interventions urgentes, avec le rouge ; le mot reste dans l'info-bulle et pour les lecteurs d'écran ; test de page sur `planning:week` et `home` dans `tests/interventions/test_planning_sites.py` per FR-030, US4/AC1 (contradicts)
- [x] T051 Tests négatifs d'un technicien hors de toute équipe sur chaque route d'un chantier (GET et POST, fichiers compris) : 404, rien d'écrit (lignes, journal, fichiers), dans `tests/worksites/test_views_field.py` per FR-070, SC-003, Constitution IV (partial)
- [x] T052 Tests du retrait d'une observation : par son auteur et par le bureau (retrait doux, `removed_by`, journal `worksite.observation_remove`, photos gardées), 403 pour un autre membre de l'équipe, dans `tests/worksites/test_views_field.py` per FR-015 (missing)
- [x] T053 Formulaires du bureau envoyés (POST) par un technicien : 403 et rien ne change (création, modification, annulation, réactivation, facture, étapes, documents), dans `tests/worksites/test_views_office.py` per US1/AC4, FR-006 (partial)
- [x] T054 Réouverture d'une étape d'un chantier terminé : il quitte « À facturer » (bloc et compteur) et redevient « En cours » ; compteur « À facturer » = interventions + chantiers (1 + 1 = 2), dans `tests/worksites/test_billing.py` et `tests/interventions/test_dashboard_sites.py` per US7/AC3, FR-060 (missing)
- [x] T055 Client sur les lignes de la liste du bureau seulement (jamais sur la carte du terrain, D-221) : `apps/worksites/sheets.py` `Card.client` rempli au bureau, `apps/worksites/templates/worksites/list.html` ; tests bureau et terrain per FR-001 (partial)
- [x] T056 « Voir tout » de « Échéances chantiers » vers la liste des chantiers : `apps/worksites/provider.py`, `apps/worksites/templates/worksites/_deadlines_box.html` ; test per FR-051 (missing)
- [x] T057 Table commune des jours occupés (D-271) : jour férié au milieu d'une étape, fermeture, samedi fermé, étape sur des jours fermés seulement, étape sans équipe ; semaine, jour (« Fermé », jamais « Sur chantier »), mois (pas de repère), semaine et accueil du technicien ; et FR-021 (absence, intervention et étape le même jour, lignes gardées), dans `tests/interventions/test_planning_sites.py` per plan R1/T023, FR-021 (partial)
- [x] T058 Alerte de « Planifier » (D-275) : jour fermé, chantier annulé, étape retirée, et l'intervention se planifie quand même par la vue « Planifier » (sans blocage), dans `tests/interventions/test_planning_sites.py` per plan R7/T049, FR-026 (partial)
- [x] T059 E2E `tests/e2e/test_worksites.py` avec trois étapes : jour du bureau « Sur chantier », repère du mois, semaine et accueil du technicien « Étape n sur 3 » per SC-005, T041 (partial)
- [x] T060 E2E `tests/e2e/test_worksites.py` : axe et 320 px aussi sur la liste, les formulaires (chantier, étape, photo, observation, document), les onglets Photos, Plans et Documents, les blocs du tableau de bord, l'accueil et la semaine du technicien per SC-006, FR-072 (partial)
- [x] T061 Tests de page : « En retard » écrit (mot et classe) sur la liste et sur la fiche, dans `tests/worksites/test_views_office.py` per US4/AC1 (partial)
- [x] T062 Test de page du bloc « Chantiers en cours (n) » (photo ou illustration, barre, pourcentage, « Voir tout » vers « En cours ») ; nom juste du test des échéances dans `tests/worksites/test_provider.py` (étape terminée, chantier annulé et facturé) per US6/AC3, FR-052 (partial)
- [x] T063 Parité de la règle du retard (`states.step_state`) étendue à `with_progress` (étapes en retard), au filtre du terrain et aux échéances (`apps/worksites/provider.py`), dans `tests/worksites/test_late.py` per plan R4 (contradicts)
- [x] T064 Segments de la carte du technicien : l'état de chaque étape lu sans la couleur (texte pour les lecteurs d'écran) ; `apps/interventions/templates/interventions/field/_site_card.html` ; test per FR-072 (partial)
- [x] T065 Chantier facturé : photos et observations s'ajoutent encore (test) per FR-061 (partial)
- [x] T066 `notifications_tick` : l'envoi des notifications de retard passe par le code 3 en cas d'échec (la passe des urgences reste faite) ; test dans `tests/notifications/test_commands.py` per FR-033, D-273 (partial)
- [x] T067 Tests du journal : annulation, réactivation, retrait d'étape, ajout et retrait de photo, ajout d'observation ; historique des fins et réouvertures lu par le bureau sur la fiche per FR-008, FR-013, FR-062 (partial)

## Phase 12: Correctif après la CI

Échec du job e2e de la PR 45 (run 50450382478, 19.12.2026) : défilement horizontal à 320 px sur la fiche d'un chantier, vue par le bureau, avec un nom tiré au hasard.

- [x] T068 Mots longs à 320 px, corrigés à la racine dans `apps/core/static/core/site.css` : colonne bornée de la rangée de la liste (la ligne des dates et du client ne l'élargit plus), lignes de la fiche (lieu, dates) coupées n'importe où, `fieldset.section` et client choisi bornés (formulaire du chantier), jour du planning sur une colonne bornée ; E2E déterministe du pire cas `tests/e2e/test_worksites.py::test_long_words_never_scroll_sideways` (un mot de 30 lettres larges dans chaque texte saisi, plus de 30 écrans au bureau et au terrain à 320 px, en échec sur l'ancien CSS ; l'échec nomme ce qui dépasse) per SC-006 (partial)
- [x] T069 Contrôles « pas de prix ni de facturation » des chantiers au terrain par `tests.pages.assert_absent` (règle de la PR 47 : les valeurs tirées au sort, comme le jeton CSRF, n'y comptent plus ; mêmes mots, même casse) dans `tests/worksites/test_billing.py`, `tests/worksites/test_documents.py` et `tests/worksites/test_views_field.py` per SC-003, FR-070 (partial)
- [x] T070 Deuxième échec e2e de la CI (run 50455843776, tête `ffac088`) : à 320 px, la fiche d'un chantier débordait de 1 à 2 px avec la police de la CI (DejaVu Sans, plus large que celle du conteneur local, où le même parcours passait). Reproduit en local avec cette police (image du kit `fildeau-dev-cifonts`), puis corrigé dans `apps/core/static/core/site.css` : la barre d'avancement passe sous « Avancement global » quand la place manque (`.ws-overall`) ; les onglets de la fiche (`.ws-tabs`) se rangent deux par deux sous 360 px, et plus large le nombre passe sous le mot quand il ne tient pas (« Documents (1) » sortait de sa case, mesuré de 360 à 430 px), icônes alignées en haut ; revue GStack en ligne : le libellé « Avancement global » peut maintenant se couper s'il est seul trop large (gros caractères). Le diagnostic du test nomme désormais tout ce qui dépasse, sans tolérance d'un pixel (`tests/e2e/test_worksites.py`) per SC-006 (partial)

## Phase 13: Demandes du client (lot L5, 22.12.2026)

Rangs 10, 12 et 17 de la relecture de couverture des demandes ; décisions D-485 à D-491, menace TM-102.

- [x] T071 [US8] Tests d'abord `tests/worksites/test_usual_steps.py` : liste du client par défaut, réglage par la Direction et le Bureau au journal, liste inchangée non notée, liste vide, refus (11 lignes, ligne de 121 caractères), 403 du technicien et du sous-traitant, onglets de Paramètres du Bureau, « Nouveau chantier » avec ses trois lignes cochées, création des lignes cochées avec l'équipe par défaut, refus sans dates ou sans nom ou à l'envers (rien de créé, saisie gardée), ligne décochée jamais contrôlée, 11 lignes refusées, envoi sans lignes, 403 du technicien, rien à la modification per FR-080 à FR-082
- [x] T072 [US8] `UsualSteps` et migration `0004_usual_steps` (table neuve, aucune donnée écrite), `apps/worksites/usual.py`, formulaires `PlannedSteps` et `UsualStepsForm`, vues `create` et `usual_steps_settings`, `apps/worksites/urls_usual.py`, `config/urls.py`, onglet et `EXACT` de `apps/core/sections.py` (les autres onglets de Paramètres à la Direction), gabarits `form.html` et `usual_steps.html`, style `ws-plan-` de `site.css` per FR-080 à FR-082, D-485
- [x] T073 [US9] Tests d'abord `tests/worksites/test_contact_route.py` : contact noté, facultatif, numéro avec des lettres refusé, changement au journal, page d'avant la mise en ligne sans effet, 403 du terrain, lecture et « Appeler » par l'équipe et un sous-traitant d'une étape, sans numéro ni contact, 404 hors du chantier, « Itinéraire » Google et Apple, lien de l'intervention inchangé per FR-083 à FR-085
- [x] T074 [US9] `Worksite.contact_name` et `contact_phone`, migration `0005_worksite_contact`, `WorksiteForm`, vues `create`, `edit` et `detail`, `route_url` (un chantier aussi), `Sheet`, gabarits `form.html` et `detail.html`, style `ws-reach` et `ws-contact` de `site.css` per FR-083 à FR-085, D-487
- [x] T075 [US10] Tests d'abord `tests/worksites/test_team_documents.py` : ajout par l'équipe d'une étape, prix et visibilité envoyés ignorés, tuile, 403 sans étape, 404 hors du chantier ou annulé, étape d'un autre et étape retirée refusées, contrôle du service, sous-traitant de l'étape et d'une autre étape, chantier terminé et facturé, fichiers refusés, le bureau cache le document ; `tests/subcontractors` (route ouverte, objets) per FR-086 à FR-089
- [x] T076 [US10] `Document.step`, migration `0006_document_step`, `files.add_team_document` et `_check_team`, `TeamDocumentForm`, vue et route `document_send`, liste fermée du sous-traitant, `Sheet.can_send_document`, gabarits `detail.html` et `document_send.html`, contrats des routes (011 et 018) per FR-086 à FR-089, D-488, TM-102
- [x] T077 [US11] Tests d'abord `tests/directory/test_sheet_blocks.py` : interventions d'un demandeur (ordre, nombre, 25 au plus puis 20 avec I-4, lien du suivi, aucune), chantiers d'un immeuble (état, annulé compris, aucun prix, aucun), fiche d'un lieu sans bloc, 403 du terrain, blocs venus des apps du dessus per FR-090 et FR-091
- [x] T078 [US11] `apps/directory/history.py` (`register_requester`, `requester_blocks`), vue et gabarit `requester`, `apps/interventions/history.py` (`requester_history`) et son gabarit, `apps/worksites/places.py` (`building_worksites`) et son gabarit, inscriptions dans `apps.py` per FR-090 et FR-091, D-490
- [x] T079 [US11] Tests d'abord `tests/directory/test_sheet_cards.py` : fiche d'un client en cartes (type, coordonnées, « Aucune coordonnée »), correction sur sa page, 405 sur la fiche, immeubles et chantiers du client en rangées, 403 du terrain, régie et lieux de l'immeuble, occupants d'un logement per FR-092
- [x] T080 [US11] Gabarits `requester.html`, `requester_form.html`, `building.html`, `location.html`, vues et route `requester_update`, `requester_worksites` et `place_worksites.html` per FR-092 (relecture C-G7)
- [x] T081 [US11] Tests d'abord : `tests/directory/test_sheet_blocks.py` (historique d'un immeuble et d'un lieu : les plus récentes, leur nombre, rangées des listes, « Voir toutes » vers le suivi filtré, historique court sans lien, aucun) et `tests/interventions/test_tracking.py` (filtre exact d'un immeuble face au voisin que prend « Adresse », d'un lieu, gardé dans le formulaire et l'export CSV, immeuble inconnu ou illisible sans liste) per FR-093 (I-4)
- [x] T082 [US11] `apps/interventions/history.py` (`LATEST` à 20, `place_history`), gabarits `place_history.html` et `requester_history.html` (« Voir toutes »), `apps/interventions/tracking.py` (champs cachés `immeuble` et `lieu`, `Tracking.place`), vue et gabarit du suivi (ligne « Immeuble : … · Retirer ce filtre ») per FR-093, D-491
- [x] T083 [US10] Tuiles d'action de la fiche : deux par rangée au téléphone, une seule tuile sur la rangée entière, une par rangée dans la colonne de droite (`site.css`, partie des chantiers), note du look per FR-094 (I-5), D-491
- [x] T084 [US8] Échecs E2E de la CI de la PR 79 (run 50977417584, tête `c5fa1fb` : 16 sur 160). « Nouveau chantier » refusait un chantier sans dates (12 parcours, par leur `_create`) : plus de case à cocher, une étape habituelle est créée quand elle a ses dates, sans date elle ne l'est pas, une seule date est refusée sous celle qui manque, et « Ajouter une étape » propose les noms habituels pas encore utilisés (D-413, FR-080, FR-081 ; `PlannedStepForm`, `StepForm`, vues `create` et `step_add`, `form.html`, `step_form.html`, `usual_steps.html`). Fiche d'un lieu : la carte des occupants portait la classe de l'historique des demandes (deux `section.history`) ; les blocs des fiches du répertoire ont la leur, `.dir-block`. `tests/e2e/test_forms_frame.py` lit l'aide d'un choix groupé sous le titre du groupe, comme le gabarit de D-364 la place (aide de « Visibilité » des documents, C-G2). Essais d'abord : `tests/worksites/test_usual_steps.py` (rangées sans case, sans dates, une seule date, page d'avant, noms proposés et échappés) ; les parcours `_create` repassent sans changement. Derrière eux, à 320 px avec les polices de la CI, deux débordements : la période d'une rangée de la liste passe à la ligne entre deux mots, les lignes de « où on en est » coupent un mot long. Parcours du kit : les 16 réussis
- [ ] T085 « Voir toutes » de la fiche d'un demandeur : filtrer le suivi par le demandeur lui-même et non par les premiers mots de son nom (« Régie Exemple » prend aussi « Régie Exemple Nord »), comme l'immeuble et le lieu (I-4), sans écrire le nom d'une régie sur une page du terrain ; un nom de plus de 100 caractères ne doit plus rendre le filtre invalide (revue GStack du lot L5, constat 2 ; FR-090 à préciser)

