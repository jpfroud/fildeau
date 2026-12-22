# Tâches : rendez-vous simples et échéance d'une offre (spécification 025)

**Entrée** : [plan.md](plan.md) (tranches 1 à 9, revue technique : constats 1 à 6),
[spec.md](spec.md) (histoires 1 à 5), [data-model.md](data-model.md),
[contracts/routes.md](contracts/routes.md), [research.md](research.md) (R1 à R13),
[quickstart.md](quickstart.md).

**Essais** : demandés (constitution IV, consigne de la session principale) ; écrits d'abord pour les
droits, la version, les barres exactes et la disponibilité. Sur le poste, seulement les essais des
écrans touchés ; la suite complète, c'est la CI.

Format : `- [ ] T000 [P?] [Histoire] Description avec le chemin`. [P] : fichiers différents, rien en
attente. Choix faits par l'agent (consigne : choisir soi-même et noter) : research.md R1 à R13 et
décisions D-523 à D-528.

## Phase 1 : préparation

- [X] T001 Basculer le kit local (`outils-mobile`, données fictives) sur la copie `fildeau-025` et vérifier que `interventions/0011` et `notifications/0011` sont toujours libres dans toutes les branches (`git ls-tree` de chaque branche sur `apps/*/migrations/`)
- [X] T002 Relever les fichiers que `l4a-interventions` change aussi (constat 5) pour la liste des conflits de la PR, dans `specs/025-rendez-vous/plan.md` (section « Revue technique GStack »)

## Phase 2 : fondations (avant toute histoire)

- [X] T003 [P] Essais du modèle d'abord : chaque contrainte en base de `data-model.md` (dates dans l'ordre, sorte, créneau, forme d'une offre, heures, « Rendue » complète, retrait complet) dans `tests/interventions/test_meetings_model.py`
- [X] T004 Modèle `Meeting` et `MeetingKind` dans `apps/interventions/models.py` : `data-model.md` `Meeting.title`, `Meeting.kind`, `Meeting.start_date`, `Meeting.end_date`, `Meeting.slot`, `Meeting.start_time`, `Meeting.end_time`, `Meeting.place`, `Meeting.note`, `Meeting.people`, `Meeting.handed_at`, `Meeting.handed_by`, `Meeting.version`, `Meeting.created_by`, `Meeting.removed_by`, `Meeting.removed_at` ; `span()` (R2)
- [X] T005 Migration additive `apps/interventions/migrations/0011_meetings.py` (tables, contraintes nommées `interventions_meeting_*`, index des dates) ; contrôle par `tests/test_migration_safety.py` (D-071)
- [X] T006 Sortes `meeting_added`, `meeting_moved`, `meeting_removed` et colonne facultative `meeting` (`data-model.md` Notification) dans `apps/notifications/models.py`, migration additive `apps/notifications/migrations/0011_meetings.py` ; `tests/notifications/test_hours.py` et `test_maintenance.py` gardent l'union des sortes (constat 4)
- [X] T007 [P] Essais des droits d'abord : balayage GET, HEAD et POST de chaque adresse de `contracts/routes.md` par rôle (bureau, Direction : permis ; technicien hors du rendez-vous, offre, numéro inconnu : 403 ; sous-traitant : 403 ; sans connexion : page de connexion) dans `tests/interventions/test_meetings_rights.py`
- [X] T008 Lectures et droits par objet dans `apps/interventions/meetings.py` : rendez-vous d'une période (une lecture, personnes en `prefetch_related`), `visible_to(user)` (R10), `busy_at` (R6) ; adresses du contrat dans `apps/interventions/urls_planning.py` (vues vides 403 au terrain) ; la liste fermée du sous-traitant ne les contient pas (`apps/subcontractors/scope.py` inchangé, vérifié par T007)

## Phase 3 : histoire 1, noter un rendez-vous simple (P1)

**But** : le bureau note un rendez-vous et le voit partout au planning. **Essai indépendant** :
quickstart 1.

- [X] T009 [P] [US1] Essais d'abord : services (créer avec personnes actives du personnel, sous-traitant ou compte désactivé refusé par le champ, journal `meeting_created`) dans `tests/interventions/test_meetings_services.py`
- [X] T010 [P] [US1] Essais d'abord : barres exactes comme une absence (constat 1 : une heure ne prend pas la journée, la demi-journée libre reste une case), ligne d'une personne sans ligne (FR-003a), liste du jour, mois « en rendez-vous : … » (constat 2), semaine du téléphone jour par jour (R13, constat 3) dans `tests/interventions/test_meetings_planning.py`
- [X] T011 [US1] Service `create_meeting` (transaction, contrôle des personnes, journal R11, alertes de chevauchement R5) dans `apps/interventions/meetings.py`
- [X] T012 [US1] Formulaire `MeetingForm` (personnes proposées : terrain d'abord, puis bureau et Direction, D-528 ; erreurs à côté des champs) dans `apps/interventions/forms_meetings.py`
- [X] T013 [US1] Vues « Nouveau rendez-vous » (`?jour=`, `?personne=`, `?sorte=offre`) et fiche dans `apps/interventions/views_meetings.py`, gabarits `apps/interventions/templates/interventions/meetings/form.html` et `detail.html`
- [X] T014 [US1] Bouton « Nouveau rendez-vous » à côté de « Nouvelle intervention » (semaine, mois, jour ; R12) dans les gabarits du planning
- [X] T015 [US1] Semaine : `Bar.meeting` et placement exact dans `apps/interventions/planning.py` (`_bars`), lignes des personnes d'un rendez-vous (R3), `by_day` (R13), gabarits `planning/_week.html` et `_week_days.html` ; ajouts courts qui appellent `meetings.py` (constat 5)
- [X] T016 [US1] Mois et jour : personnes prises et liste « en rendez-vous » dans `apps/interventions/agenda.py`, liste « Rendez-vous » du jour (FR-008) et gabarits `planning/month.html`, `planning/day.html`

## Phase 4 : histoire 2, la personne voit ses rendez-vous et en est avertie (P1)

**But** : chaque personne le voit sur son accueil et reçoit sa notification. **Essai** : quickstart 2.

- [X] T017 [P] [US2] Essais d'abord : accueil du technicien (« Aujourd'hui », « À venir », sa semaine, sans « Démarrer »), « Mes rendez-vous » du bureau, fiche ouverte par la personne et refusée à un autre technicien, aucun prix ni facturation (essais négatifs) dans `tests/interventions/test_meetings_home.py`
- [X] T018 [P] [US2] Essais d'abord : notification « Rendez-vous » à chaque personne ajoutée, texte sans titre ni lieu, titre et lien lus selon les droits à l'affichage dans `tests/notifications/test_meetings.py`
- [X] T019 [US2] Écouteur inscrit `register_meeting_listener` / `meeting_changed` dans `apps/interventions/extensions.py` et notifications dans `apps/notifications/meetings.py` (R7)
- [X] T020 [US2] Accueils : cartes du terrain dans `apps/interventions/planning.py` (accueil et semaine du technicien) et « Mes rendez-vous » de l'accueil du bureau (R12) dans `apps/interventions/views.py` et `templates/interventions/_home_phone.html`

## Phase 5 : histoire 3, une disponibilité honnête (P2)

- [X] T021 [P] [US3] Essais d'abord : « En rendez-vous 10:00–11:30 », plages libres sans ce moment, urgence non proposée à qui est en rendez-vous, alerte de « Planifier » dans `tests/interventions/test_meetings_availability.py`
- [X] T022 [US3] `DayWork` de sorte rendez-vous dans `apps/interventions/availability.py`, `workday.day_texts` dans `apps/interventions/workday.py`, `available_workers` dans `apps/notifications/urgent.py`, `find_conflicts` dans `apps/interventions/planning.py` (R5, R6)

## Phase 6 : histoire 4, l'échéance d'une offre (P2)

- [X] T023 [P] [US4] Essais d'abord : ligne dans « Échéances chantiers » le jour même, « Offre » sur la case du mois et en tête du jour, « Rendue » la sort et « Pas encore rendue » la remet, version refusée dans `tests/worksites/test_meeting_offers.py`
- [X] T024 [US4] Fournisseur des échéances dans `apps/worksites/provider.py` (R8) et vue « Rendue » (POST, `data-model.md` `Meeting.handed_at`, `Meeting.handed_by`) dans `apps/interventions/views_meetings.py`

## Phase 7 : histoire 5, modifier et retirer (P2)

- [X] T025 [P] [US5] Essais d'abord : deux onglets (le second enregistrement refusé, rien d'écrit ; `data-model.md` `Meeting.version`), retrait confirmé qui quitte toutes les vues et reste au journal, « n'existe plus » ensuite, notifications « déplacé » et « retiré » dans `tests/interventions/test_meetings_edit.py`
- [X] T026 [US5] Services `update_meeting` (version, R9 ; journal champ par champ) et `remove_meeting` (`Meeting.removed_by`, `Meeting.removed_at`) dans `apps/interventions/meetings.py`, vues et gabarits « Modifier » et « Retirer » dans `apps/interventions/views_meetings.py`, `templates/interventions/meetings/remove.html`

## Phase 8 : écrans, preuves et livraison

- [X] T027 Partie « Rendez-vous » de `apps/core/static/core/site.css` (toutes les tailles au même endroit, classes préfixées `meeting-` pour ne rien heurter), icône `i-meeting`
- [ ] T028 E2E `tests/e2e/test_meetings.py` : noter puis voir à 440 et 320 px (pire cas fixe, polices de la CI), 820 et 1 440 px ; aucun défilement horizontal, cibles de 44 px ; droits du technicien
- [X] T029 Données fictives du kit (une séance, une visite, une offre), sans rien de réel — changé à la réalisation (research.md R14) : par le script du kit, hors du dépôt, et non par `seed_demo_planning`, que la CI lance avant tous les E2E (des rendez-vous dans la semaine en cours changeraient les essais des autres écrans selon le jour) ; l'E2E note et retire les siens
- [ ] T030 Documents : D-529 si un choix de produit le demande (`docs/project/decisions.md`), menaces TM-100 et TM-101 (`docs/security/threat-model.md`), contrôles, `docs/plans/current.md`
- [ ] T031 Captures avant et après à 390, 820, 1 180, 1 280 et 1 440 px, regardées une à une (hors dépôt)
- [ ] T032 Contrôles : ruff, Bandit (commande de la CI), unitaires des applications touchées, E2E des écrans touchés, Gitleaks sur la branche
- [ ] T033 Revue GStack en ligne depuis `b326fd2` (les quatre points de l4b et la spécification 025), corrections
- [ ] T034 PR en brouillon vers `affichage-groupe-2`, sans fusion automatique (D-078 : pas ici) ; la PR liste les conflits attendus avec L4a (constat 5) et l'union des sortes de notification à la fusion du groupe (constat 4)

## Dépendances

Phase 1 → phase 2 → histoires. US1 d'abord (le modèle sert à tout) ; US2, US3 et US4 ensuite, dans
cet ordre (même fichier `planning.py` pour US1 et US3) ; US5 après US1. Phase 8 en dernier.

## Parallélisme

Les essais marqués [P] de chaque phase s'écrivent ensemble (fichiers différents). Une seule session
écrit : pas de travail en parallèle sur le code.

## Stratégie

Produit minimal : phases 1 à 3 (noter et voir au planning). Puis les histoires 2 à 5, chacune avec
ses essais verts avant la suivante, puis la phase 8.
