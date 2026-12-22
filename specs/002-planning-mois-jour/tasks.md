# Tasks: Planning par mois et par jour

**Input**: Design documents from `specs/002-planning-mois-jour/` (spec, plan, research, data-model, contracts/routes.md, quickstart)
**Prerequisites**: plan.md, spec.md (obligatoires) ; branche durable `001-v1-intervention-complete`, PR vers `main`

**Tests**: demandés (constitution IV) : chaque tranche écrit ses tests avant ou avec le code ; tests négatifs de droits ; E2E téléphone d'abord.

**Organization**: une phase par user story, dans l'ordre des priorités (US1, US2, US5 en P1 ; US3, US4 en P2).

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut avancer en parallèle (fichiers différents, sans dépendance)
- **[Story]** : US1 à US5 de la spec

## Phase 1: Setup

- [X] T001 Relire l'E2E de la semaine (`tests/e2e/test_planning.py`), `tests/test_access_inventory.py`, `tests/test_boundaries.py` et `seed_demo` pour réutiliser leurs aides ; aucun fichier modifié

## Phase 2: Foundational (bloque toutes les stories)

- [X] T002 [P] Palette, initiales et attribution des couleurs dans `apps/interventions/colors.py` (clés de data-model.md `WorkerColor.color`, verrou consultatif à deux entiers en constantes nommées, pris seulement si une couleur manque (R5), première couleur libre puis la moins employée) ; tests `tests/interventions/test_colors.py` (stabilité, unicité jusqu'à 12, moins employée au-delà, concurrence à deux connexions, initiales en doublon, sans prénom ni nom)
- [X] T003 [P] Modèles `Absence` et `WorkerColor` dans `apps/interventions/models.py` (data-model.md `Absence.worker`, `Absence.start_date`, `Absence.end_date`, `Absence.period`, `Absence.reason`, `Absence.created_by`, `Absence.created_at`, `Absence.removed_by`, `Absence.removed_at`, `WorkerColor.worker`, `WorkerColor.color` ; contraintes en base et index), migration `apps/interventions/migrations/0006_absences_colors.py`
- [X] T004 [P] Modèle `WorkingDay` et colonne `SiteSettings.absences_tracked` dans `apps/core/models.py` (data-model.md `WorkingDay.weekday`, `WorkingDay.morning_start`, `WorkingDay.morning_end`, `WorkingDay.afternoon_start`, `WorkingDay.afternoon_end`, `SiteSettings.absences_tracked` avec `db_default=False`), migration `apps/core/migrations/0003_working_hours.py`
- [X] T005 Contrôles des migrations : `tests/test_migration_safety.py` et `tests/test_data_intact.py` verts sans changer `LAST_DEPLOYED` ; `makemigrations --check` propre
- [X] T006 Routes `planning:month`, `planning:day`, `planning:absences`, `planning:absence_remove` dans `apps/interventions/urls_planning.py` et `working_hours` dans `config/urls.py` (contracts/routes.md) ; onglets `apps/interventions/templates/interventions/planning/_tabs.html` ; repère `_chip.html` ; menu « Planning » vers le mois et sélecteur d'icône dans `apps/core/templates/base.html` et `apps/core/static/core/site.css`
- [X] T007 [P] Palette et repères dans `apps/core/static/core/site.css` (pleins, en pointillé, impression, `forced-colors`) ; test `tests/interventions/test_colors.py::test_palette_contrast` qui relit `site.css` (4,5:1 texte, 3:1 repère sur `--surface` et `--surface-2`)

**Checkpoint** : modèles, migrations, routes et palette en place ; inventaire des routes vert.

## Phase 3: User Story 1 - Voir le mois et repérer qui travaille (P1) 🎯 MVP

**Goal**: la grille du mois avec les repères des intervenants occupés et absents, la légende et la navigation.

**Independent Test**: deux intervenants fictifs avec des interventions sur le mois ; le mois au téléphone montre les bonnes initiales et couleurs ; mois suivant et précédent ; toucher un jour ouvre ce jour.

- [X] T008 [P] [US1] Tests du calcul du mois dans `tests/interventions/test_agenda.py` : grille de 4 à 6 semaines, repères occupés sur plusieurs jours, absents, ordre alphabétique, « +N » au-delà de 4, statuts exclus, intervenant désactivé encore affecté, nombre de requêtes fixe (10 intervenants, 300 interventions)
- [X] T009 [US1] `month(...)` dans `apps/interventions/agenda.py` (lectures en nombre fixe, attribution des couleurs, initiales distinctes, jours fermés si horaires saisis)
- [X] T010 [US1] Vue `month` dans `apps/interventions/views_planning.py` (paramètre `mois`, bornes 2000 à 2100, mois en cours par défaut) et gabarit `apps/interventions/templates/interventions/planning/month.html` (table, cases-liens, texte pour lecteurs d'écran, légende, navigation)
- [X] T011 [P] [US1] Grille du mois au téléphone et au bureau dans `apps/core/static/core/site.css` (7 colonnes, deux repères par ligne, initiales au téléphone, nom court au bureau, aucune barre de défilement horizontale)
- [X] T012 [US1] Tests de vue dans `tests/interventions/test_agenda.py` : paramètres invalides, bornes, liens des jours voisins, légende (noms complets), « Planning » du menu vers le mois, onglets ; contrat de non-régression R9 : `test_office_navigation_links` (`tests/interventions/test_planning_views.py:400`) vérifie les liens vers `planning:month` et `planning:day`, les autres tests de la semaine restent verts sans retouche

**Checkpoint** : le mois est utilisable seul (MVP).

## Phase 4: User Story 2 - Le détail d'un jour (P1)

**Goal**: la liste triée des rendez-vous d'un jour et les lignes de chaque intervenant.

**Independent Test**: trois interventions fictives (« matin », 08:00, 13:00) apparaissent dans cet ordre, avec noms, couleurs, adresse et lien.

- [X] T013 [P] [US2] Tests de `day(...)` dans `tests/interventions/test_agenda.py` : ordre, plusieurs intervenants par rendez-vous, « heure non précisée », adresse courte, statut, jour vide, paramètre `jour` invalide ou hors bornes, nombre de requêtes fixe ; compte désactivé et intervenant retiré du terrain, affectés ce jour-là : leurs lignes et la mention, jamais « Disponible » ni « Rien de planifié » (R2)
- [X] T014 [US2] `day(...)` dans `apps/interventions/agenda.py` et vue `day` dans `apps/interventions/views_planning.py` (paramètre `jour`, navigation jour, mois et semaine du jour)
- [X] T015 [US2] Gabarit `apps/interventions/templates/interventions/planning/day.html` et styles du jour dans `site.css` ; tuile « Aujourd'hui » de l'accueil vers `planning:day` dans `apps/interventions/templates/interventions/home.html` et son sélecteur d'icône (`site.css:759`, R9)

## Phase 5: User Story 5 - Droits (P1)

**Goal**: le technicien ne voit rien de plus ; tout est contrôlé par le serveur.

**Independent Test**: 403 sur chaque nouvelle adresse pour un technicien, en GET et en POST.

- [X] T016 [P] [US5] Droits dans les tables existantes (R10) : mois, jour, absences, retrait et horaires ajoutés à `tests/interventions/test_rights.py` (technicien 403 en GET et POST, rien n'est écrit) et à `OFFICE_ROUTES` (`tests/interventions/test_field_rights.py`) ; `test_field_views.py:178` sans lien vers le mois, le jour ni les absences ; Bureau 403 sur les horaires (`tests/core/test_working_hours.py`) ; « Mon planning » et la fiche du terrain d'un technicien absent sans le mot « absent » (`test_field_screens.py`) ; aucune donnée de facturation dans le mois et le jour pour le bureau autre que le statut
- [X] T017 [US5] Inventaire des routes (`tests/test_access_inventory.py`) vert avec les nouvelles routes ; aucune nouvelle route `office_or_field`

## Phase 6: User Story 3 - Saisir les absences (P2)

**Goal**: ajout, liste, retrait journalisés ; alertes ; repères dans le mois et le jour.

**Independent Test**: un congé fictif du 21 au 31.12 apparaît dans le mois et le jour ; le retrait le fait disparaître ; le journal garde les deux.

- [X] T018 [P] [US3] Tests `tests/interventions/test_absences.py` : formulaire (motifs fermés, valeur forgée refusée, bornes, 366 jours), chevauchement refusé (journée, matin et après-midi), concurrence à deux connexions, alerte d'intervention touchée, journal `absence.add` et `absence.remove` sans nom, retrait déjà fait (aucune écriture ni journal), deux retraits : une seule ligne de journal (R7), inexistant (404), liste (fenêtre de 30 jours)
- [X] T019 [US3] `apps/interventions/absences.py` (ajout sous verrou du compte ; chevauchements et alertes par `Absence.span()` et `overlapping_days`, R6 ; retrait sous `select_for_update`, R7) et `AbsenceForm` dans `apps/interventions/forms_planning.py` (data-model.md `Absence.period`, `Absence.reason`)
- [X] T020 [US3] Vues `absences` et `absence_remove` dans `apps/interventions/views_planning.py`, gabarit `apps/interventions/templates/interventions/planning/absences.html` (`?jour=` préremplit ; cinq champs au plus, SC-006) ; lien « Ajouter une absence » depuis le jour
- [X] T021 [US3] Alerte d'absence après « Planifier » : calculée dans `apps/interventions/services.py` (`PlanningResult.absences`, mêmes statuts que `conflicts`), affichée par `_report` (R3) ; tests du service et de la vue dans `tests/interventions/test_absences.py`

## Phase 7: User Story 4 - Horaires et disponibilité honnête (P2)

**Goal**: horaires saisis par la Direction ; états honnêtes de chaque intervenant dans le jour.

**Independent Test**: sans horaires, aucun « Disponible » ; avec horaires et confirmation, plages libres exactes.

- [X] T022 [P] [US4] Tests `tests/interventions/test_availability.py` (fonctions pures) : chacun des cas 1 à 7 de US4, étapes 1 à 5 du plan, absence d'une demi-journée, plages qui se touchent, jour avec le matin seulement, intervention sans heure précise ; règle prudente R1 : matin 07:00–12:15 et absence le matin, après-midi dès 11:45 et absence l'après-midi, jamais « Disponible » pendant l'absence
- [X] T023 [US4] `apps/interventions/availability.py` et branchement dans `day(...)` (`apps/interventions/agenda.py`), bandeaux du jour dans `day.html`
- [X] T024 [P] [US4] Tests `tests/core/test_working_hours.py` : formulaire vide au départ, erreurs (une seule heure, fin avant début, après-midi avant la fin du matin, aucune plage dans la semaine, R8), sept lignes créées, « Aucune modification », journal `settings.update`, Direction seulement
- [X] T025 [US4] `apps/core/working_hours.py` (formulaire, lecture, enregistrement journalisé ; data-model.md `WorkingDay.morning_start`, `WorkingDay.afternoon_start`, `SiteSettings.absences_tracked`), vue `working_hours` dans `apps/core/views_settings.py`, gabarit `apps/core/templates/core/working_hours.html`, lien depuis `site_settings.html`

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T026 [P] Semaine : repère et nom en tête de ligne dans `apps/interventions/templates/interventions/planning/_week.html` (couleurs attribuées par `office_week`) ; tests existants de la semaine verts sans retouche hors navigation (R9)
- [X] T027 E2E `tests/e2e/test_planning_month.py` : téléphone 390×844 puis bureau 1280×800 ; mois, jour, absences, horaires ; axe sur chaque nouvel écran ; aucun défilement horizontal ; technicien refusé ; SC-001 (deux gestes) ; E2E de la semaine (`tests/e2e/test_planning.py:155`) : « Planning » ouvre le mois, puis l'onglet « Semaine », vérifications inchangées (R9) ; mesure de SC-002 (mois et jour en « 4G lente », D-042, avec 10 intervenants et 300 interventions fictives)
- [X] T028 `/speckit-converge` : chaque FR et SC démontré par un test ou une preuve notée ; écarts corrigés
- [X] T029 Documents : décisions D-072 à D-077 dans `docs/project/decisions.md` (D-075 : « conservation à fixer avec le client », R4) ; `docs/plans/backlog.md` (B-43, B-52 en partie faits ; nouvelles entrées « Effacement des absences anciennes » (R4), « Choix manuel des couleurs d'un intervenant par la Direction » (R11) et « Horaires par intervenant (temps partiels, jours fixes) » (R12)) ; section du lot et point 8 de « Prochaines étapes » dans `docs/plans/current.md`
- [X] T030 Contrôles complets (ruff, Bandit, `manage.py check`, `makemigrations --check`, tests et couverture, contrôles du socle avec `PYTHONUTF8=1`) ; QA dans le navigateur en local, téléphone d'abord, données fictives
- [X] T031 Revue GStack du diff (`/gstack-review`) ; constats corrigés avec un test
- [X] T032 PR vers `main`, CI verte, fusion ; déploiement par le bouton (sauvegarde d'abord) ; contrôle de l'extérieur (`/healthz`, nouvelles adresses en 302 vers la connexion) ; relevé dans `current.md` ; compte rendu pour JP

## Phase 9: Retour de JP du 14.12.2026 — saisir les horaires une seule fois

JP, à l'essai au téléphone : la page des horaires répète la même saisie pour chaque jour (sept blocs, 28 champs) et devient très longue. Critères d'acceptation : cocher les jours ouverts et saisir leurs horaires une seule fois ; d'autres horaires pour un jour donné, sans répéter les autres ; page courte au téléphone (3080 px de haut avant, à 375 px de large) ; enregistrement, journal et planning inchangés (sept lignes `WorkingDay`, aucune migration).

- [X] T033 FR-016 et `contracts/routes.md` mis à jour ; `apps/core/working_hours.py` : jours ouverts (cases), horaires habituels, autres horaires par jour, page tirée des sept jours enregistrés (horaires les plus fréquents = habituels), décocher un jour le ferme ; gabarit `core/working_hours.html` (pastilles des jours, jours aux horaires différents repliés) et `site.css`
- [X] T034 Tests : `tests/core/test_working_hours.py` (aller-retour de la page sans modification, horaires les plus fréquents, nouvelles erreurs, page d'avant la mise à jour refusée sans rien enregistrer) ; E2E `tests/e2e/test_planning_month.py` (cases cochées, horaires habituels, samedi à part ; hauteur au téléphone)
- [X] T035 QA dans le navigateur, téléphone d'abord ; contrôles complets ; revue GStack du diff ; PR, CI verte, fusion ; déploiement par le bouton ; contrôle de l'extérieur ; relevé dans `current.md` ; compte rendu pour JP


## Lot L4b : rangs 3, 13 et 15 du plan des demandes manquantes (22.12.2026)

- [X] T036 [FR-026] Bouton « Nouvelle intervention » de la barre du planning (`planning/_bar.html`, semaine, mois et jour, le jour montré prérempli) ; `tests/interventions/test_planning_entries.py`
- [X] T037 [FR-026] Demi-journées vides de la semaine (`ol.slots`, matin et après-midi, personne), « + » des personnes libres du jour (`availability.Line.free`, première plage libre), « + » au survol d'un jour du mois ; rien au tableau de bord ni au téléphone ; essais du même fichier
- [X] T038 [FR-027] Absences en barre grise en pointillé à la semaine et au tableau de bord (`planning.Away`, `_bars(absences=)`, une lecture), sans motif ni lien, sans rallonge ; `tests/interventions/test_planning_away.py`
- [X] T039 Rang 15 : planning d'un seul employé (mois, semaine, jour) filtré sur une personne, avec sa légende ; la tuile « Planning » de sa fiche l'ouvre ; essais (droits, valeur fausse ignorée)
- [X] T041 [FR-029] I-21 : noms entiers et pastilles d'initiales qui tiennent au mois (`month.html`, `site.css`), barre du rendez-vous du jour sur deux lignes au téléphone (nature et numéro, puis la rue à 1rem), numéros sans coupure ; `tests/interventions/test_planning_readable.py`, `tests/e2e/test_planning_l4b.py` (pire cas à 320 px) Ajout du 22.12.2026 : numéros de « Qui est disponible » à 44 px au téléphone (E2E).
- [X] T042 [FR-003, FR-004, FR-007, FR-015, FR-030] Relecture du vrai Safari d'iPhone du groupe 2 : jours d'une étape dans sa barre de la semaine (R-12, `planning.Bar.days`) ; chiffres des personnes prises et des absents au mois du téléphone, casque du repère « sur chantier » (R-13, D-521) ; ordre du jour, état et intervenants sur une rangée (R-32, D-522) ; liste des absences d'abord, saisie repliée (R-33) ; aide de l'heure de début d'une urgence (R-34, spécification 004) ; jours du mois sans soulignement (R-36) ; titre de semaine au téléphone (R-37) ; `tests/interventions/test_planning_iphone.py`, `tests/e2e/test_planning_l4b.py`. Les noms des modes d'une urgence restent ceux de D-204 (R-34) ; R-35 (initiales en double hors du planning) est à L6.
- [ ] T040 E2E des rangs 3, 13 et 15 à 390 et 1280 px dans les polices de la CI ; captures à 390, 820, 1180, 1280 et 1440 px regardées une à une ; revue GStack ; PR en brouillon — fait le 22.12.2026 : E2E `tests/e2e/test_planning_l4b.py` (7 essais, rangs 3, 13, 15, N-G1 et I-21, pire cas à 320 et 440 px) et 34 E2E des écrans touchés verts dans les polices de la CI ; captures regardées ; revue GStack en ligne (un constat mineur corrigé). Reste la PR : le lot de l'aspect prend `l4b-planning` dans le groupe 3.

## Dependencies & Execution Order

- Phase 2 bloque tout : T003 et T004 avant T005 ; T002 et T007 en parallèle ; T006 après T003 (vues à venir) mais peut pointer vers des vues minimales.
- US1 (T008 à T012) puis US2 (T013 à T015) : `agenda.py` est commun, un seul écrivain.
- US5 (T016, T017) dès que les vues existent ; US3 (T018 à T021) avant US4 (T022 à T025), qui lit les absences.
- Phase 8 en dernier ; T031 avant T032.

### Parallel Opportunities

- T002, T003, T004, T007 (fichiers distincts) ; T008 et T011 ; T016 et T018 ; T022 et T024.

## Implementation Strategy

- MVP : phases 1 à 3 (le mois) ; puis le jour (US2) et les droits (US5) ; puis absences et horaires (US3, US4) ; enfin la semaine en couleurs, l'E2E, la convergence et la livraison.
- Une seule PR pour le lot (comme les livraisons de la V1), commits par tranche, contrôles rapides à chaque tranche.

## Analyse de cohérence (`/speckit-analyze`, 13.12.2026)

Spec, plan et tâches relus ensemble : 25 exigences et 6 critères, tous couverts par au moins une tâche ; aucun point critique ni élevé ; constitution respectée.

- Moyen, corrigé : SC-002 (2 s en « 4G lente ») n'avait aucune tâche de mesure ; ajoutée à T027.
- Bas, corrigés : FR-004 (légende) et FR-024 (paramètre `jour` invalide) sans test nommé, ajoutés à T012 et T013 ; SC-006 (cinq champs) rappelé dans T020.
- Noté : les alertes d'absence suivent la règle des chevauchements de la V1 (matin avant 12:00, D-032) ; la règle « heure non précisée = toute la journée » ne vaut que pour la disponibilité (FR-019).

## Revue technique GStack (`/gstack-plan-eng-review`, 13.12.2026)

Décisions R1 à R12 (détail et ledger dans `plan.md`) intégrées aux tâches T002, T003, T012, T013, T015, T016, T018, T019, T021, T022, T024, T026, T027 et T029. Deux points critiques corrigés dans le plan avant tout code : retrait prudent des demi-journées d'absence (R1) et aucune disponibilité pour un intervenant désactivé ou retiré du terrain (R2).
