# Tasks: Employés, congés et jours fériés

**Input**: Design documents from `specs/010-employes-conges/` (spec, plan, research, data-model, contracts/routes.md, quickstart)
**Prerequisites**: plan.md, spec.md ; branche `f4-employes-conges` partie de `origin/main`, avec la branche durable de C1 fusionnée (PR 30 ouverte, non « DIRTY », le 18.12.2026)

**Tests**: demandés (constitution IV) : chaque tranche écrit ses tests avec le code ; tests négatifs des droits, concurrence de deux décisions, purge, migration sur une base remplie ; un parcours E2E avec axe.

**Organization**: fondations, puis une phase par user story dans l'ordre des priorités (US1 à US3 en P1, US4 et US5 en P2, US6 en P3), puis finitions.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut avancer en parallèle (fichiers différents, sans dépendance)
- **[Story]** : US1 à US6 de la spec

## Phase 1: Setup

- [x] T001 Relire `apps/accounts` (liste C1, création, fiche du compte), le planning (`agenda`, `availability`, `planning`, `absences`, `colors`, `photos`), `apps/core` (sections, pages « Bientôt », contrôle des migrations, purge) et les tests de frontières, d'inventaire et de migrations ; aucun fichier modifié
- [x] T002 Application `apps/staff` (configuration, `INSTALLED_APPS`, adresses incluses avant les pages « Bientôt ») ; frontières : aucune couche du dessous n'importe `apps.staff`, `staff` n'importe ni `exports` ni `intake` (`tests/test_boundaries.py`)

## Phase 2: Foundational (bloque toutes les stories)

- [x] T003 Opération `CreateRowsForEach` dans `apps/core/migration_operations.py` et sa règle dans `apps/core/migration_safety.py` (admise seulement si la table cible est créée par la même migration) ; tests dans `tests/test_migration_safety.py`
- [x] T004 Modèles `Employee`, `StaffSettings`, `Closure`, `LeaveEntitlement`, `LeaveRequest` (`apps/staff/models.py`, data-model.md) et migration `apps/staff/migrations/0001_initial.py` ; signal de création des fiches ; tests : une fiche par compte existant, rien d'autre de modifié, contraintes
- [x] T005 [P] Jours fériés `apps/staff/holidays.py` (Pâques, catalogue, 26 cantons, Neuchâtel, Näfelser Fahrt, jours travaillés, fermetures) ; tests `tests/staff/test_holidays.py` (Pâques 2026–2035, Genève 2026 et 2027, Vaud, Neuchâtel, Glaris, chaque canton a sa liste)
- [x] T006 Registre `apps/interventions/closures.py`, inscrit par `StaffConfig.ready()` ; tests du registre vide et rempli
- [x] T007 [P] Solde `apps/staff/balance.py` ; tests `tests/staff/test_balance.py` (demi-journées, fériés, fermetures, deux années, « Congé » hors solde, droit absent)
- [x] T008 [P] État du jour `apps/staff/presence.py` ; tests (ordre des états, nombre fixe de requêtes)

## Phase 3: User Story 1 - Liste et fiches (P1) 🎯 MVP

- [x] T009 [US1] Liste `/employes/` (`apps/staff/views.py`, `templates/staff/employee_list.html`) d'après le gabarit C1 ; `accounts:list` renvoie vers elle ; menu « Employés » vers `staff:list` pour le bureau ; pages « Bientôt » `employes` et `conges` retirées ; rubriques (`apps/core/sections.py`)
- [x] T010 [US1] Fiche `/employes/<pk>/` (en-tête, tuiles, boutons de la Direction) ; création d'un compte → fiche ; « Compte et accès »
- [x] T011 [US1] Modification de la fiche et couleur de planning (`colors.choose_color`) ; journal
- [x] T012 [US1] Photo : `photos.reduce(longest_side=…)`, `apps/staff/photos.py`, envoi avec accord, retrait, vue protégée ; tests (accord exigé, métadonnées absentes, 404 pour un autre technicien, effacement du fichier)
- [x] T013 [US1] Tests des droits : technicien 403 sur chaque page du bureau ; Bureau en lecture, 403 sur chaque envoi ; inventaire des adresses

## Phase 4: User Story 2 - Demandes et décisions (P1)

- [x] T014 [US2] Règles `apps/staff/leave.py` (demande, saisie directe, accepter, refuser, annuler, retirer ; verrous ; journal sans remarque) et `apps/staff/notify.py` ; tests des transitions, des chevauchements, de l'absence créée et retirée, de la concurrence de deux décisions
- [x] T015 [US2] Pages « Congés / Vacances » (`/conges/`), congés d'un employé, saisie directe, décisions
- [x] T016 [US2] « Mes congés » (`/profil/conges/`, nouvelle demande, annulation) ; tests 404 sur la demande d'un autre

## Phase 5: User Story 3 - Jours fériés et fermetures (P1)

- [x] T017 [US3] Page `/reglages/jours-feries/` (canton, année, jours travaillés, fermetures) ; onglet « Jours fériés » de Paramètres
- [x] T018 [US3] Planning : mois, jour, semaine, alertes après « Planifier » ; « Disponible » seulement si le canton est choisi ; tests (jamais « Disponible » un jour fermé, avis sans canton, alerte sans blocage)

## Phase 6: User Story 4 - Solde (P2)

- [x] T019 [US4] Droit annuel et report (fiche, « Congés / Vacances », « Mes congés ») ; tests de saisie (demi-journées, bornes, Direction seule)

## Phase 7: User Story 5 - Conservation (P2)

- [x] T020 [US5] Durée de conservation (page « Congés / Vacances ») ; `apps/staff/purge.py`, `absences.purge_ended_before`, crochet de `purge_expired` ; tests (rien sans durée, effacement au-delà, photos des comptes désactivés, journal)

## Phase 8: User Story 6 - Mes congés au téléphone (P3)

- [x] T021 [US6] Pages « Mes congés » au format téléphone (axe, aucun défilement horizontal) ; lien dans « Profil » après la partie C2 du look (D-189)

## Phase 9: Polish

- [x] T022 Données fictives `seed_demo_staff` (refusée sur une base protégée)
- [x] T023 E2E `tests/e2e/test_leave.py` : demande d'un technicien, acceptation, absence au planning, jour férié « Fermé » ; axe au bureau et au téléphone
- [x] T024 Captures et planches côte à côte (s1-16, s1-14) ; classes `emp-` notées dans `docs/design/look-noir-premium.md`
- [x] T025 Documentation : décisions D-180 à D-189, `docs/plans/current.md`, `docs/plans/backlog.md`, modèle de menaces et contrôles si besoin, runbook (purge)
- [x] T026 Contrôles : pytest, E2E, ruff, Bandit, `makemigrations --check`, Gitleaks ; revue GStack ; PR, CodeQL, fusion automatique (D-078) — PR 36 : CodeQL sans alerte, fusion automatique activée le 18.12.2026

## Amendements de la revue technique (plan.md, R1 à R22)

Les tâches ci-dessus restent ; la revue y ajoute ces exigences (origine : plan.md, « Implementation Tasks » T1 à T14) :

- [x] T027 [T003] Le contrôle des migrations refuse toute opération qui ne vient pas de Django, sauf `CreateRowsForEach` sur une table créée par la même migration ; trois tests (R4)
- [x] T028 [T006, T018] Lecteur neutre `ClosedDays({}, True)` pour les tests de 002 (`tests/interventions/conftest.py`, `closures.use()`), tests planning + calendrier dans `tests/staff/` ; aucune assertion de 002 modifiée (R3, R7)
- [x] T029 [T018] Avis « jours fériés pas encore réglés » au mois, à la semaine et au jour, lien « Choisir le canton » pour la Direction (R8)
- [x] T030 [T014] Garde de retrait : `absences.register_removal_guard`, refus au planning du retrait d'une absence liée à un congé accepté, message vers « Congés / Vacances » ; tests (R9)
- [x] T031 [T009, T013] Registre de présence de C1 supprimé, `staff.presence` seule source (R1) ; Bureau : actifs seulement, sans identifiant ni connexion, 404 sur les pages d'un désactivé (R2, R10)
- [x] T032 [T007, T019] Avis sans canton et phrase « calculé avec les jours fériés et fermetures actuels » sous chaque solde (R11, R12)
- [x] T033 [T005, T017] Genève testée contre les dates officielles 2026 et 2027 ; phrase d'aide de la page des jours fériés (R13)
- [x] T034 [T004, T020] `LeaveRequest.absence` en `SET_NULL` ; purge testée dans les deux ordres (R14)
- [x] T035 [T025] Risque résiduel du journal (absences et `leave.*`) dans D-186 et le modèle de menaces (R5, R16) ; suites au backlog : lien Profil après C2 (R19), durée du journal (R20), alerte de purge dans T3 (R21)
- [x] T036 [T002] `STAFF_LINKS` dans `tests/test_boundaries.py` (R18)
- [x] T037 [T024] Après les planches : fiche avec les cartes « Congés / Vacances » (solde) et « Demandes en attente » (décision sur place, retour à la fiche) de la colonne de droite de s1-14, recherche des employés dans la barre du haut ; en-tête sur une ligne par information ; autres pages des employés sans la recherche générale (D-143) ; titre « Paramètres » sur la page des jours fériés ; onglet « Profil » allumé sur « Mes congés » au téléphone ; tests

## Phase 10: Lot L6 - ce qui manque à la fiche (22.12.2026 ; US7, US8)

- [x] T038 [US7] Migration additive `staff/0003` : `Employee.work_email`, `Employee.inactive_since`, `EmployeeDocument` et ses contraintes ; contrôle de compatibilité des migrations
- [x] T039 [US7] E-mail professionnel : formulaire de la fiche, journal sans la valeur, lien pour écrire sous le téléphone ; tests (Direction seule l'écrit, Bureau le lit, un technicien reçoit 403, adresse échappée)
- [x] T040 [US7] `staff.presence` : « jusqu'au », « aujourd'hui », « ce matin », « cet après-midi », suites de congés, année ; mêmes textes à la liste, à la fiche, au tableau de bord et à l'envoi d'une urgence ; tests des dates limites et du nombre de lectures
- [x] T041 [US8] `apps/staff/documents.py` (ajout, ouverture, retrait ; contrôles et enregistrement de `apps.core.uploads`) et ses tests : tout ou rien, faux types, taille, journal sans nom
- [x] T042 [US8] Pages « Documents » de la fiche (Direction) et « Mes documents » (Profil) ; phrase sur les documents de santé ; retrait confirmé
- [x] T043 [US8] Essais négatifs de droits, un par rôle et par adresse ; jamais dans la recherche, « Documents » ni « Documents récents »
- [x] T044 [US8] Conservation : `inactive_since` tenue par la purge, effacement des documents au-delà de la durée, texte du réglage ; tests
- [x] T045 Politique de données, modèle de menaces (TM-105 et suivantes), contrôles, runbook, décisions D-420 à D-423, guide du look
- [x] T046 E2E : ajouter, ouvrir et retirer un document ; l'employé le retrouve dans « Profil » ; pages sans défilement de côté (320 px) et sans défaut axe

## Phase 11: Lot L6 - les écrans (22.12.2026 ; US9)

- [x] T047 [US9] Fiche : cartes de s1-14 dans leur ordre, ce qui manque dit en clair, un nom long passe à la ligne (D-424)
- [x] T048 [US9] Congés : ce qu'il restera sous chaque demande et à côté des formulaires, « Saisir un congé » et « Droits annuels » de l'équipe, un solde par ligne, retour à l'année du congé ; tests dont tout ou rien et droits (D-426, FR-035, FR-036)
- [x] T049 [US9] Absences et fermetures : une ligne chacune, ajout depuis la fiche, « Voir le congé » ; tests (D-429, FR-037)
- [x] T050 [US9] Paramètres : onglet « Conservation », jours fériés alignés avec leur jour, canton jamais remis à vide, horaires de chaque jour, une ligne par phrase type ; tests écrits d'abord pour le canton (D-428, FR-038, FR-039)
- [x] T051 [US9] « Ajouter un employé » et « Modifier la fiche » d'une page, « Compte et accès » et « Jours de travail » en deux cartes, liste au téléphone ; anciennes adresses gardées ; tests (D-427, FR-033, FR-034)
- [x] T052 [US9] E2E `tests/e2e/test_staff_forms.py` : ajouter, corriger une erreur, compléter la fiche et la photo, jours de travail, désactiver ; axe, 320 px avec le pire cas
- [x] T053 [US9] « Compte et accès » : prénom et nom gardés, gestes d'un compte actif seulement ; « Annuler » sur les pages du mot de passe et de la double authentification, sauf imposées ; tests écrits d'abord (D-427, FR-033)
- [x] T054 [US9] Retouches de la relecture : absence retirée de la fiche quel que soit son âge, semaine validée inchangée (tests écrits d'abord) ; deux dates sur une ligne, choix courts à la suite et boutons d'un encadré sur une rangée au téléphone ; E2E `tests/e2e/test_phone_forms.py` et `test_leave.py` (D-429, FR-037)

## Phase 12: Lot L6 - le départ d'un employé et ce qui l'accompagne (22.12.2026 ; US10)

- [x] T055 [US10] Départ : registre `apps/accounts/open_work.py`, une réponse par application (interventions, étapes, congés, heures), liste dans la confirmation, sur la page du compte désactivé et sur sa propre page ; tests écrits d'abord, dont les droits, les liens qui s'ouvrent encore et le nombre fixe de lectures (D-540, FR-040)
- [x] T056 [US10] Téléphone perdu : registre `apps/accounts/devices.py`, un seul endroit qui ferme les sessions (`User.close_sessions`), messages avant et après, sous-traitants compris ; tests écrits d'abord avec un vrai envoi (D-541, FR-041, TM-111)
- [x] T057 [US10] Vacances d'un temps partiel : `balance.counted_days` reçoit les demi-journées travaillées (argument obligatoire, pour qu'aucun écran ne l'oublie) ; phrase à l'écran du droit annuel ; tests écrits d'abord, dont le même nombre partout et le nombre fixe de lectures (D-542, FR-042)
- [x] T058 [US10] Groupes de discussion dans la liste « Encore à son nom » et dans « Compte et accès » (012, FR-031) ; le motif d'un refus se lit comme la remarque (FR-009) ; tests écrits d'abord, droits de chaque rôle compris (D-549, FR-040)
- [x] T059 Petits défauts du vrai Safari d'iPhone (D-548) : mot de passe, double authentification, logo, droit annuel, jours de travail, jours fériés, coût horaire, horaires de l'entreprise, profil ; tests écrits d'abord, écarts mesurés dans `tests/e2e/test_phone_forms.py`
- [x] T060 [US10] « Encore à son nom » : aussi les véhicules du parc (`apps/fleet/open_work.py`) et les chantiers ouverts dont la personne est responsable ou dans l'équipe par défaut ; tests écrits d'abord, dont chaque état d'un chantier et le nombre fixe de lectures ; le fourgon se dessine aussi hors de la « Géolocalisation », donc dans la recherche (D-540, FR-040)

## Départ d'un employé (US12, D-868)

- [x] T061 [US12] `User.last_day`, accès fermé à chaque requête, `here_q` partout où une personne est proposée ou prévenue ; tests de minuit
- [x] T062 [US12] Service `staff/departures.py`, pages « Archiver l'employé » et « Réintégrer », « Anciens employés », fermeture par la purge ; `tests/staff/test_departures.py`
- [x] T063 [US12] Bureau : employés archivés en lecture et dernière fiche de salaire ; parcours E2E téléphone et bureau
