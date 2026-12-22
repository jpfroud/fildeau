# Implementation Plan: Planning par mois et par jour

**Branch**: `001-v1-intervention-complete` (branche durable ; fonctionnalité `002-planning-mois-jour`) | **Date**: 2026-12-13 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-planning-mois-jour/spec.md`

## Summary

Ajouter au planning du bureau une vue du mois pensée pour le téléphone et une vue du jour, avec une couleur stable par intervenant (toujours accompagnée de ses initiales ou de son nom), la saisie des absences (motifs neutres) et les horaires de l'entreprise dans « Réglages ». La vue du jour dit honnêtement l'état de chaque intervenant : « Disponible » n'apparaît que si les horaires du jour sont saisis et les absences confirmées par la Direction, jamais par simple absence de rendez-vous. Tout reste dans le monolithe Django existant : deux tables nouvelles dans `interventions`, une dans `core`, une colonne dans `core_sitesettings` ; aucune dépendance ajoutée ; rendu serveur, sans JavaScript nouveau.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: celles du projet (HTMX déjà servi, `hx-boost`) ; aucune nouvelle

**Storage**: PostgreSQL 18 ; migrations additives seulement (D-071, `apps/core/migration_safety.py`)

**Testing**: pytest + pytest-django sur PostgreSQL éphémère ; Playwright pour les E2E (téléphone 390×844, bureau 1280×800, axe)

**Target Platform**: serveur Linux (image distroless), navigateurs mobiles et de bureau récents

**Project Type**: application web serveur (rendu HTML, HTMX)

**Performance Goals**: mois et jour en moins de 2 s en « 4G lente » (D-042) avec 10 intervenants et 300 interventions dans le mois (SC-002) ; nombre de requêtes SQL fixe par page (FR-023)

**Constraints**: CSP stricte (`style-src 'self'`, aucun style ni script en ligne) : couleurs par classes de la feuille de style ; contraste AA sur le thème sombre (D-014) ; français simple ; fuseau de Zurich ; déploiement sans interruption (migrations compatibles avec la version en service)

**Scale/Scope**: une dizaine d'utilisateurs, une dizaine d'intervenants ; 4 écrans nouveaux (mois, jour, absences, horaires), 2 écrans retouchés (semaine, réglages)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables dans la spec ; règles absentes consignées comme décisions proposées (D-072 à D-077) et questions pour le client | OK |
| II. Simplicité et réversibilité | Monolithe ; aucune dépendance ; tables séparées, retirables ; pas de JavaScript ; aucun choix difficile à renverser (pas d'ADR) | OK |
| III. Sécurité et confidentialité | Droits côté serveur (`access_policy` : `office` pour mois, jour et absences, `direction` pour les horaires) + tests négatifs ; aucun motif de santé, aucun champ libre ; technicien sans accès aux absences ; aucune donnée réelle dans les tests et captures | OK |
| IV. Tests et CI | Tests unitaires (règles de disponibilité, initiales, couleurs, contrastes), d'intégration (vues, droits, concurrence), E2E téléphone et bureau avec axe ; inventaire des routes à jour | OK |
| V. Chaîne sûre | Aucune dépendance ni changement de CI | OK |
| VI. Exploitation et données | Migrations additives (`CreateModel`, `AddField` avec `db_default`), contrôlées par `migration_safety` ; rien d'effacé (absence retirée = marquée) ; journal des ajouts, retraits et réglages ; `LAST_DEPLOYED` inchangé (aucune migration depuis L4 en service) | OK |
| VII. Responsabilité humaine | Choix proposés par l'agent (D-072 à D-077) et questions du client, à revoir ; « Disponible » sous la responsabilité explicite de la Direction (case à cocher) | OK |
| VIII. Connaissances versionnées | Spec, plan, décisions et `current.md` à jour | OK |

Revérifié après la phase 1 : aucun écart ; rien à porter dans « Complexity Tracking ».

## Design

### Écrans et adresses (D-072, `contracts/routes.md`)

- `/planning/mois/?mois=AAAA-MM` (`planning:month`) : la vue du mois ; « Planning » du menu y mène désormais. `/planning/` reste la semaine (`planning:week`, adresses et liens existants inchangés, y compris pendant le déploiement sans interruption).
- `/planning/jour/?jour=AAAA-MM-JJ` (`planning:day`) : la vue du jour. La tuile « Aujourd'hui » de l'accueil du bureau y mène (au lieu de la semaine).
- `/planning/absences/` (`planning:absences`, GET liste et formulaire, POST ajout ; `?jour=AAAA-MM-JJ` préremplit les dates) et `/planning/absences/<id>/retirer/` (`planning:absence_remove`, POST).
- `/reglages/horaires/` (`working_hours`, Direction) : horaires et confirmation des absences ; lien depuis « Réglages ».
- Paramètres invalides ou hors de 2000 à 2100 : mois ou jour en cours, comme `?semaine=` (FR-024).
- Onglets communs (`_tabs.html`) : Mois, Semaine, Jour, Absences, avec `aria-current`.

### Calcul du mois et du jour (`apps/interventions/agenda.py`, nouveau)

- Grille : du lundi de la semaine du 1er au dimanche de la semaine du dernier jour (28 à 42 jours).
- Lectures en nombre fixe : intervenants actifs du terrain (1), affectations des interventions au planning (`IN_PLANNING`) qui touchent la grille, avec intervention et immeuble (1), absences non retirées qui touchent la grille (1), couleurs (1, plus l'attribution éventuelle), horaires (1), réglages (1). Les jours sont parcourus en mémoire (`Appointment.covers`), comme `office_week`.
- Intervenants montrés : actifs du terrain, plus ceux encore affectés ou absents dans la grille (mention `worker_note`, comme la semaine). Ces derniers n'ont jamais de dernière ligne de disponibilité (« Disponible », « Aucune plage libre », « Rien de planifié », « Hors horaires ») : seulement leurs lignes d'absence et d'intervention, et la mention (R2).
- Mois : par jour, repères « occupé » (au moins une intervention) puis « absent », triés par nom (`name_order`) ; au plus 4, puis « +N » ; texte pour lecteurs d'écran.
- Jour : rendez-vous triés par `Entry.order` (début, fin, numéro), chacun avec ses intervenants (préchargés, ordre alphabétique) ; puis une ligne par intervenant (`availability.py`).

### Couleurs et initiales (`apps/interventions/colors.py`, D-073, D-074)

- Palette de 12 couleurs claires, texte sombre (`--bg`) : clés stables en anglais (`blue`, `green`…), classes `chip--<clé>` dans `site.css`. Un test relit `site.css`, vérifie que chaque clé y a sa couleur et calcule les contrastes : texte sur le repère ≥ 4,5:1, repère sur `--surface` et `--surface-2` ≥ 3:1, couleur du texte des repères d'absence (contour) sur ces fonds ≥ 4,5:1.
- Table `interventions.WorkerColor` (intervenant en clé primaire, couleur) : séparée du compte, pour qu'aucun `User.save()` ne l'écrase et que l'ancienne version l'ignore.
- Attribution : à la première lecture d'un planning qui montre un intervenant sans couleur. Sous un verrou consultatif de transaction PostgreSQL (`pg_advisory_xact_lock` à deux entiers : espace de noms de Fildeau et objet « couleurs », constantes nommées dans `colors.py` ; tenu jusqu'à la fin de la requête, `ATOMIC_REQUESTS`, une fois par nouvel intervenant ; R5), on relit les couleurs, puis chaque intervenant sans couleur (ordre des identifiants) reçoit la première couleur de la palette qu'aucun intervenant actif du terrain n'a ; si toutes sont prises, la moins employée (ordre de la palette). Chemin rapide sans verrou quand tout le monde a déjà sa couleur. Écriture pendant une lecture : assumée (une fois par intervenant, idempotente, dans la transaction de la requête, `ATOMIC_REQUESTS`).
- Initiales (`initials(workers)`) : première lettre du prénom et du nom (majuscules, sans accent retiré) ; pour les personnes affichées ensemble qui partagent les mêmes, on allonge le nom (puis le prénom) d'une lettre jusqu'à les distinguer, 4 caractères au plus, puis le nom du compte ; sans prénom ni nom, les deux premières lettres du nom du compte.
- Semaine : la tête de ligne montre le repère (couleur, initiales) et le nom, comme avant.

### Absences (`apps/interventions/absences.py`, D-075)

- Modèle `Absence` : intervenant, premier jour, dernier jour, moment (choix `journee`, `matin`, `apres_midi` d'`AppointmentSlot`, mêmes libellés ; `Absence.span()` rend un `Appointment`, R6), motif (`conge`, `formation`, `autre`), créée par et le, retirée par et le (vides tant qu'elle est en vigueur). Contraintes en base : dernier jour ≥ premier jour, choix valides, « retirée par » et « retirée le » ensemble. Index sur (premier jour, dernier jour).
- Ajout : formulaire du bureau (intervenant parmi les actifs du terrain ; 366 jours au plus ; dates de 2000 à 2100). Sous verrou de la ligne du compte de l'intervenant (`select_for_update`), refus si une absence en vigueur du même intervenant chevauche jours et moment (`overlapping_days` : matin et après-midi ne se chevauchent pas ; la journée chevauche tout). Alerte (message, sans blocage) pour chaque intervention au planning (`Planifiée`, `En cours`) de l'intervenant qui touche ces jours et ce moment (même règle) ; journal `absence.add`.
- Retrait : POST du bureau ; l'absence est relue sous `select_for_update` (comme le retrait d'une pièce jointe) ; marque retirée (qui, quand) ; journal `absence.remove` ; une absence déjà retirée ⇒ message, aucune écriture ni journal (R7).
- « Planifier » (vue existante) : `services.plan_intervention` calcule, à côté des chevauchements et pour les mêmes statuts, une alerte par intervenant affecté absent sur les jours et le moment du rendez-vous (`PlanningResult.absences`, `overlapping_days`) ; `_report` l'affiche (« Attention : X est absent (congé) le … ») (R3).
- Conservation : à fixer avec le client (question 6 de la spec, D-075) ; rien n'est effacé dans ce lot ; l'effacement des absences anciennes est noté au backlog (R4).
- Journal : identifiant de l'absence et de l'intervenant, jours, moment et motif en codes ; aucun nom.
- Liste : absences en vigueur dont le dernier jour est postérieur à aujourd'hui moins 30 jours, par premier jour puis nom ; chaque ligne avec « Retirer ».

### Horaires et disponibilité (`apps/core/working_hours.py`, `apps/interventions/availability.py`, D-076, D-077)

- Modèle `core.WorkingDay` : jour de la semaine (0 à 6, clé primaire), plage du matin et plage de l'après-midi (heures de début et de fin, facultatives) ; les 7 lignes sont créées au premier enregistrement. Contraintes : jour valide ; début et fin d'une plage ensemble ; début < fin ; fin du matin ≤ début de l'après-midi. Colonne `core.SiteSettings.absences_tracked` (booléen, `db_default=False`).
- Formulaire de la Direction : 7 jours × 2 plages (champs heure, vides au départ) et la case « Les absences de l'équipe sont saisies dans Fildeau ». Au moins une plage dans la semaine, sinon « Indiquez les horaires d'au moins un jour. » et rien n'est enregistré (R8). Journal `settings.update` (champs `working_hours` et `absences_tracked`, valeurs en texte compact).
- `availability.py` : fonctions pures sur des minutes. Pour un intervenant actif du terrain et un jour (les autres : étape 1 seulement, R2) :
  1. lignes d'absence (moment, motif), puis lignes d'intervention (horaire, numéro) ;
  2. puis, si les horaires ne sont pas saisis : « Rien de planifié » s'il n'a ni absence ni intervention ;
  3. sinon, si le jour est fermé : « Hors horaires » s'il n'a ni absence ni intervention ;
  4. sinon, si les absences ne sont pas confirmées, ou s'il a une intervention sans heure précise : « Rien de planifié » s'il n'a ni absence ni intervention ;
  5. sinon, plages libres = plages du jour − interventions (heures précises) − absences, avec une règle prudente (R1) : une absence du matin retire `[0, 12:00)` et toute la plage du matin du jour, une absence de l'après-midi `[12:00, 24:00)` et toute la plage de l'après-midi, la journée retire tout ; ainsi un horaire qui déborde midi (07:00–12:15) ne laisse jamais une bribe « disponible » pendant une absence : « Disponible » avec les plages s'il en reste, sinon « Aucune plage libre » s'il a une intervention (rien de plus s'il est absent toute la journée).
- Bandeau du jour : « Horaires non renseignés », ou « Absences non confirmées », avec qui peut le régler (lien vers les horaires pour la Direction).
- Mois : jours fermés grisés quand les horaires sont saisis (classe et texte pour lecteurs d'écran).

### Droits (FR-021)

- `office` : mois, jour, absences (GET et POST) ; `direction` : horaires. Le technicien reçoit 403 partout ; une personne non connectée est renvoyée vers la connexion (inventaire des routes). Aucun écran du terrain ne lit `Absence`. Aucun prix n'existe dans ces données ; le statut d'une intervention n'est montré qu'au bureau.
- Tests négatifs : technicien et compte du bureau sur les horaires ; technicien sur chaque adresse en GET et POST ; « Mon planning » d'un technicien absent sans le mot « absent » ; retrait d'une absence par un technicien refusé sans effet. Les nouvelles adresses entrent dans les tables de droits existantes (`tests/interventions/test_rights.py`, `OFFICE_ROUTES` de `test_field_rights.py`, `test_field_views.py:178`) ; les cas propres vont dans les fichiers de leur sujet (R10).

### Gabarits et feuille de style

- `interventions/planning/month.html`, `day.html`, `absences.html`, `_tabs.html`, `_chip.html` ; `core/working_hours.html`. Grille du mois en `table` (en-têtes de jours, cases-liens de 44 px au moins, repères `aria-hidden` et phrase complète pour les lecteurs d'écran).
- `site.css` : palette, repères pleins (occupé) et en pointillé (absent), grille du mois au téléphone (7 colonnes de 50 px environ, deux repères par ligne, initiales) et au bureau (nom court ; le nom entier depuis I-21, FR-029, D-520 : « Hugo M. » coupait l'information que JP cherchait), impression et `forced-colors`. Sélecteurs d'icône mis à jour : menu « Planning » sur `/planning/mois/` (`site.css:216`), tuile « Aujourd'hui » sur `/planning/jour/` (`site.css:759`).
- Non-régression (R9) : la semaine (`/planning/`, `?semaine=`) ne change pas, sauf le repère en tête de ligne ; ses tests restent verts sans retouche hors navigation ; `test_office_navigation_links` et l'E2E de la semaine suivent les nouveaux liens (« Planning » → mois → onglet « Semaine »).

### Migrations

- `core/0003_working_hours` : `CreateModel(WorkingDay)`, `AddField(SiteSettings.absences_tracked, db_default=False)`.
- `interventions/0006_absences_colors` : `CreateModel(Absence)`, `CreateModel(WorkerColor)`.
- Contrôle `tests/test_migration_safety.py` ; harnais CA-10 inchangé (`LAST_DEPLOYED` reste à l'état de L4).

## Project Structure

### Documentation (this feature)

```text
specs/002-planning-mois-jour/
├── spec.md
├── plan.md              # ce fichier
├── research.md          # phase 0
├── data-model.md        # phase 1
├── quickstart.md        # phase 1
├── contracts/routes.md  # phase 1
├── checklists/          # requirements.md, planning.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
apps/core/
├── models.py            # + WorkingDay, SiteSettings.absences_tracked
├── working_hours.py     # nouveau : formulaire, lecture, enregistrement journalisé
├── views_settings.py    # + working_hours
├── templates/core/working_hours.html, site_settings.html (lien)
└── static/core/site.css # palette, mois, jour, repères
apps/interventions/
├── models.py            # + Absence, WorkerColor
├── colors.py            # nouveau : palette, attribution, initiales
├── availability.py      # nouveau : règles de disponibilité (fonctions pures)
├── absences.py          # nouveau : ajout, retrait, chevauchements, alertes
├── agenda.py            # nouveau : mois et jour
├── forms_planning.py    # + AbsenceForm
├── views_planning.py    # + month, day, absences, absence_remove ; alertes d'absence dans plan
├── urls_planning.py     # + 4 routes
└── templates/interventions/planning/ month.html, day.html, absences.html, _tabs.html, _chip.html
apps/core/templates/base.html   # « Planning » → mois
tests/interventions/ test_agenda.py, test_availability.py, test_colors.py, test_absences.py (+ lignes dans test_rights.py, test_field_rights.py)
tests/core/ test_working_hours.py
tests/e2e/ test_planning_month.py
```

**Structure Decision**: monolithe existant ; le planning reste dans `interventions` (frontières `core ← accounts ← directory ← interventions ← exports` inchangées : `core` ne lit aucun modèle d'`interventions` ; `interventions` lit `core.WorkingDay`).

## Complexity Tracking

Aucun écart à justifier.

## Revue technique GStack (plan-eng-review, 13.12.2026)

Cible fixe : `specs/002-planning-mois-jour/` (ce plan, avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`, `tasks.md`), branche `001-v1-intervention-complete`, commit `3cf9777`. Revue unique du lot (usage raisonné de GStack). JP est indisponible : les recommandations sont appliquées sans question (consigne du lot) ; chaque choix est consigné dans le « Decision ledger » ci-dessous. Les modifications acceptées sont intégrées au plan, à la spec et aux tâches (références R1 à R12).

### Step 0 — Scope Challenge

- **Prérequis** : aucun document de conception ni plan CEO ; l'offre `/office-hours` (D1) est écartée automatiquement (pas d'`office-hours`, `docs/plans/current.md:369`). Revue standard.
- **Ce qui existe déjà** : `AppointmentSlot`, `SLOT_MINUTES` et `overlapping_days` (`apps/interventions/appointments.py:23-46`, `:143`) connaissent déjà la coupure de midi et les chevauchements de créneaux ; `office_week`, `_week_assignments` et `name_order` (`apps/interventions/planning.py:179-214`) lisent le planning en nombre fixe de requêtes ; `worker_note` (`apps/interventions/access.py:28`) ; `find_conflicts` et `PlanningResult` (`apps/interventions/services.py:281`, `:382`) produisent les alertes de « Planifier » ; `save_settings` (`apps/core/site_settings.py:85-108`) enregistre sous verrou, champ par champ ; verrou de la ligne d'un intervenant déjà employé (`apps/interventions/corrections.py:108`) ; profil « 4G lente » des E2E (`tests/e2e/test_field.py:36`) ; tables de droits (`tests/interventions/test_rights.py:38`, `tests/interventions/test_field_rights.py:41`).
- **Minimum** : les quatre écrans sont dans le périmètre accordé par JP ; aucune coupe proposée. Choix manuel des couleurs, horaires individuels et jours fériés restent hors périmètre.
- **Complexité** [estimé] : 5 modules nouveaux (`agenda`, `colors`, `availability`, `absences`, `core/working_hours`), 3 modèles, 2 migrations, 6 gabarits nouveaux, une quinzaine de fichiers existants retouchés : seuil franchi (8 fichiers, 2 services) → question de structure D2.
- **Recherche** (Aside indisponible, `NEEDS_ASIDE` ; WebSearch) : verrou consultatif de transaction [Layer 1], libéré seul au commit ou à l'annulation ; pièges : collisions de clés (clé à deux entiers conseillée) et verrou tenu jusqu'à la fin de la transaction englobante, ici la requête (constat A5). Chevauchements : le natif est `ExclusionConstraint` (`django.contrib.postgres`) avec `btree_gist` [Layer 1] ; écart assumé (research R5) : extension à installer par migration avec un rôle d'application non superutilisateur, règle des demi-journées à coder dans une seconde plage ; le verrou de la ligne parente (compte de l'intervenant) sérialise les ajouts, motif déjà employé (`corrections.py:108`) [Layer 2].
- **TODOS** : pas de `TODOS.md` ; le suivi du projet est `docs/plans/backlog.md` (B-43, B-52).
- **Distribution** : aucun nouvel artefact ; même image et mêmes contrôles de CI.

**Reality rows**

| premise | claim | file:line receipt | verdict |
|---|---|---|---|
| P1 | Chaque requête est une transaction | `config/settings.py:122` (`ATOMIC_REQUESTS: True`) | vrai |
| P2 | CSP sans style en ligne | `apps/core/middleware.py:5` (`style-src 'self'`) | vrai |
| P3 | Les codes `matin`, `apres_midi`, `journee` existent | `apps/interventions/appointments.py:24-26` | vrai |
| P4 | Le matin finit à 12:00 pour les chevauchements | `apps/interventions/appointments.py:42-46` | vrai |
| P5 | Les alertes de « Planifier » naissent dans le service | `apps/interventions/services.py:382` | vrai |
| P6 | Les réglages s'enregistrent champ par champ | `apps/core/site_settings.py:108` (`update_fields=changed`) | vrai |
| P7 | Un seul thème, sombre | `apps/core/static/core/site.css:8-13`, aucun `prefers-color-scheme` | vrai |
| P8 | La semaine est à `/planning/` | `apps/interventions/urls_planning.py:10` | vrai |
| P9 | Profil « 4G lente » réutilisable pour SC-002 | `tests/e2e/test_field.py:36` | vrai |
| P10 | Un nom d'entreprise vide affiche « Fildeau » | `apps/core/templates/base.html:28` | vrai |

unverified=0

```text
REALITY: premise-table pass 10 premises with receipts, unverified=0 config/settings.py:122
REALITY: already-done pass no commit on origin/main since 2026-12-13 touching planning files (fetched 2026-12-13) apps/interventions/planning.py:193
REALITY: surface-check pass existing routes /planning/ and /reglages/ verified, new routes declared, select_for_update precedent, db_default in Django 5.2 apps/interventions/urls_planning.py:10
REALITY: binding-decisions pass only binding decision is the 001 eng review of 2026-12-11; credit rule honored docs/plans/current.md:369
REALITY: numbers pass design numbers tagged estimated, grid days derived, 2 s slow 4G cited D-042 re-measure before gate tests/e2e/test_field.py:36
REALITY: deferred-asks pass no linked issue; all client asks in scope; 5 client questions recorded specs/002-planning-mois-jour/spec.md:214
REALITY: pr-count pass no ship-policy file, one PR specs/002-planning-mois-jour/tasks.md:109
REALITY: transaction-semantics n/a no driver, pool or protocol change config/settings.py:122
PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete
```

**D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement (recommended) — `agenda.py`, `colors.py`, `availability.py`, `absences.py`, `core/working_hours.py` : les règles de disponibilité restent des fonctions pures testées sans base. B) Smaller arrangement — `agenda.py` absorbe `availability.py` (4 modules) : un fichier de moins, règles mêlées aux lectures en base. Note: options differ in kind, not coverage — no completeness score. Pending remedies not decided here: none. Auto-decided structure → A) Original arrangement (your preference). Change with /plan-tune.

**Scope record** : feature answers: aucune (pas de coupe proposée ; périmètre accordé par JP le 13.12.2026) ; structure: A + D2 (auto-decided) ; accepted scope: US1 à US5, FR-001 à FR-025, 5 modules nouveaux ; pending remedies: none.

**Constats du Scope Challenge**

1. S1 [INFORMATIONAL] (confidence: 9/10) `specs/002-planning-mois-jour/spec.md:188` — « Couleur de planning (sur le compte) » contredit la table à part du plan (`plan.md:70`) : correction de texte sans changement de comportement, appliquée (« liée au compte, dans une table à part ») ; aucune question.

Dispositions : S1 corrigé. Résultat : scope accepted as-is.

### 1. Architecture

1. A1 [CRITICAL] (confidence: 8/10) `plan.md:93` — « absences (matin `[0, 12:00)`, après-midi `[12:00, 24:00)`, journée) », alors que les plages de l'entreprise peuvent déborder midi (`data-model.md:39`, seule contrainte : « début ≥ fin du matin ») : avec un matin 07:00–12:15 et une absence le matin, Fildeau afficherait « Disponible 12:00–12:15 » pour un absent ; avec un après-midi dès 11:45 et une absence l'après-midi, « Disponible 11:45–12:00 ». Contraire à la consigne de JP. → R1.
2. A2 [CRITICAL] (confidence: 8/10) `plan.md:63` « actifs du terrain, plus ceux encore affectés ou absents dans la grille » et `plan.md:88-93` (aucune exclusion) — un compte désactivé ou qui n'intervient plus sur le terrain (`apps/interventions/access.py:30-33`), encore affecté ce jour-là, recevrait « Disponible » ou « Rien de planifié ». → R2.
3. A3 [INFORMATIONAL] (confidence: 8/10) `plan.md:80`, `tasks.md:72` — l'alerte d'absence de « Planifier » serait calculée dans la vue (`_report`), alors que les chevauchements le sont dans le service (`services.py:382` : `conflicts = planning.find_conflicts(current) if status in planning.BUSY else []`) et seulement affichés par `_report` (`views_planning.py:95-96`). → R3.
4. A4 [INFORMATIONAL] (confidence: 8/10) `docs/security/policy.md:17` « Export, rétention et effacement définis avant données réelles » — les absences, données personnelles d'employés, n'ont aucune durée de conservation (`data-model.md:21` « Jamais supprimée »). → R4.
5. A5 [INFORMATIONAL] (confidence: 7/10) `plan.md:71` « `pg_advisory_xact_lock`, clé fixe » — clé à un entier sans espace de noms ; verrou tenu jusqu'à la fin de la requête (`ATOMIC_REQUESTS`), non dit. → R5.

**Deux formes (design-twice)** — Forme A (le plan) : vues et règles du planning dans `interventions` (`agenda`, `colors`, `availability`, `absences`), horaires dans `core` à côté de `SiteSettings`. Forme B : une app `apps/staff` qui posséderait `Absence`, `WorkingDay`, `WorkerColor` et les règles :

```python
# apps/staff/api.py (forme B, esquisse)
def absences_between(start: date, end: date) -> list["AbsenceSpan"]: ...  # not implemented
def working_hours() -> "WeekHours | None": ...  # not implemented
def colors_for(workers: list) -> dict[int, str]: ...  # not implemented
def availability(worker, day, spans, entries) -> list["Line"]: ...  # not implemented
```

Choix : A. La disponibilité a besoin des absences et des rendez-vous : en B, `staff` devrait importer `interventions` (sens interdit par `tests/test_boundaries.py`) ou recevoir des rendez-vous prédigérés (la règle de midi fuirait d'une app à l'autre). A cache lectures, couleurs, initiales et règles derrière deux appels (`agenda.month`, `agenda.day`) : module plus profond, sans frontière nouvelle.

**Huit signaux** — 1 module creux : aucun. 2 fuite d'information : règle de midi redite pour les absences (`plan.md:78`, `:93`, `data-model.md:22`) alors qu'elle appartient à `appointments.py:42-46` → Q1 (R6). 3 découpage temporel : aucun. 4 méthode relais : aucune. 5 propriété partagée : alertes de « Planifier » entre service et vue → A3 (R3). 6 deux façons de faire : deux règles de chevauchement → Q1 (R6). 7 intérieurs importables : aucun (`availability.py` n'est importé que par `agenda.py`). 8 liste tenue à la main : clés de la palette dans `colors.py` et `site.css`, le test des contrastes échoue si elles divergent (`plan.md:69`).

Dispositions : A1 accepté (R1, D3 : A) ; A2 accepté (R2, D4 : A) ; A3 accepté (R3, D5 : A) ; A4 accepté (R4, D6 : A) ; A5 accepté (R5, D7 : A).

### 2. Code quality

1. Q1 [INFORMATIONAL] (confidence: 9/10) `data-model.md:12` (`period` : « `journee`, `matin`, `apres_midi` ») et `data-model.md:22` (règle de chevauchement redite) — mêmes codes et libellés que `AppointmentSlot` (`appointments.py:24-26`) ; `overlapping_days` (`appointments.py:143-154`) applique déjà « la journée chevauche tout, matin et après-midi non » et la règle D-032 des alertes. Réutiliser, ne pas écrire une seconde règle. Appelants : `planning.find_conflicts` (`planning.py:95`, existant) ; ajout, alertes et disponibilité des absences [proposés]. Aucune extraction : réutilisation d'une aide existante ; environ 25 à 40 lignes de règle et leurs tests en double évitées, 5 lignes ajoutées (`Absence.span()`) [estimé]. → R6.
2. Q2 [INFORMATIONAL] (confidence: 7/10) `plan.md:79` « Retrait : POST du bureau ; marque retirée (qui, quand) » — aucun verrou : deux retraits simultanés écriraient deux lignes de journal, le second « retirée par » écrasant le premier ; le projet verrouille la ligne avant un retrait (`apps/interventions/attachments.py:112` : `attachment = Attachment.objects.select_for_update().get(pk=attachment.pk)`). → R7.
3. Q3 [INFORMATIONAL] (confidence: 7/10) `contracts/routes.md:37` — un formulaire des horaires envoyé tout vide est valide : sept jours fermés, tout le monde « Hors horaires » chaque jour, ce qui est faux. → R8.

Dispositions : Q1 accepté (R6, D8 : A) ; Q2 accepté (R7, D9 : A) ; Q3 accepté (R8, D10 : A).

### 3. Tests

Cadre : Django + pytest-django sur PostgreSQL, Playwright pour les E2E (`manage.py`, `pyproject.toml`). Rien n'est écrit pendant la revue.

```text
CODE PATHS (proposés)                                   USER FLOWS
[+] interventions/colors.py                              [+] Mois au téléphone (US1)
  ├── [PLANNED T002] première couleur libre, stable        ├── [PLANNED T027] [→E2E] (browser) Planning → mois → jour (SC-001)
  ├── [PLANNED T002] au-delà de 12 : la moins employée     ├── [PLANNED T027] [→E2E] (browser) aucun défilement horizontal, axe
  ├── [PLANNED T002] deux connexions en même temps         └── [PLANNED T027] [→E2E] (browser) 4G lente < 2 s (SC-002)
  └── [PLANNED T002] initiales en double, sans nom         [+] Jour (US2)
[+] interventions/agenda.py                                ├── [PLANNED T013] ordre matin, 08:00, 13:00 ; jour vide
  ├── month() [PLANNED T008] grille, +N, statuts exclus    └── [GAP→R2] intervenant avec mention : jamais « Disponible »
  ├── month() [PLANNED T008] requêtes fixes 1 vs 10        [+] Absences (US3)
  └── day()   [PLANNED T013] tri, intervenants, adresse    ├── [PLANNED T018] ajout, refus, alerte, liste 30 jours
[+] interventions/availability.py                          ├── [GAP→R7] deux retraits : une ligne de journal
  ├── [PLANNED T022] étapes 1 à 5, cas US4-1 à US4-7       └── [GAP→R3] alerte d'absence de « Planifier » (service)
  └── [GAP→R1] plages qui débordent midi + demi-journée    [+] Horaires (US4)
[+] interventions/absences.py                              ├── [PLANNED T024] erreurs, journal, Direction seule
  ├── [PLANNED T018] chevauchements journée/matin/aprem    └── [GAP→R8] formulaire tout vide refusé
  └── [PLANNED T018] concurrence à deux connexions        [+] Droits (US5)
[+] core/working_hours.py                                  ├── [GAP→R10] lignes des tables de droits existantes
  └── [PLANNED T024] 7 lignes, « Aucune modification »     └── [PLANNED T016] « Mon planning » d'un absent sans « absent »
[~] navigation existante                                   [~] Semaine (existante)
  ├── [★★ TESTED] lien Planning → semaine — test_planning_views.py:403 [CHANGE→R9]
  └── [★★ TESTED] E2E Planning → semaine — e2e/test_planning.py:155 [CHANGE→R9]

COVERAGE (plan initial) : 21/29 chemins avec un test prévu ou existant (72 %) | lacunes : 8 (R1, R2, R3, R7, R8, R9 ×2, R10)
QUALITY : ★★★ visés pour les règles, droits et concurrence | E2E : 3 parcours navigateur
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

Aucun appel à un modèle de langage : pas d'évaluation.

1. T1 [CRITICAL] (confidence: 9/10) `tests/e2e/test_planning.py:155` (`page.get_by_role("link", name="Planning", exact=True).first.click()`, puis le tableau de la semaine) et `tests/interventions/test_planning_views.py:403` (`assert f'href="{reverse("planning:week")}"' in page`) — le plan change volontairement la cible de « Planning » (`base.html:37`), de la tuile « Aujourd'hui » (`home.html:11`) et des sélecteurs d'icône (`site.css:216`, `:759`) ; aucun contrat de non-régression écrit. → R9 (règle de non-régression).
2. T2 [INFORMATIONAL] (confidence: 8/10) `tasks.md:60` — un nouveau fichier `test_planning_rights.py` doublerait les tables de droits existantes (`tests/interventions/test_rights.py:38-56`, `tests/interventions/test_field_rights.py:41-50`, `tests/interventions/test_field_views.py:178`). → R10.
3. Preuves exigées par R1, R2, R3, R7 et R8 (comportements approuvés) : ajoutées aux tâches T013, T018, T021, T022 et T024 sans autre question.

Plan de test pour `/qa` : `~/.gstack/projects/jpfroud-fildeau/jpfro-001-v1-intervention-complete-eng-review-test-plan-20261213-223258.md`. Tests rendus caducs par ce plan : aucun (deux assertions de navigation changent de cible, R9).

Dispositions : T1 accepté (R9, D11 : A) ; T2 accepté (R10, D12 : A) ; preuves de R1, R2, R3, R7 et R8 ajoutées à T013, T018, T021, T022 et T024.

### 4. Performance

No issues found. Requêtes fixes par page (6 lectures plus la session [estimé], mesurées par T008 et T013 avec 1 puis 10 intervenants) ; parcours en mémoire d'au plus 42 jours × environ 450 affectations [estimé] ; `worker_note` ne lit rien en base (`User.allows`, `apps/accounts/models.py:65-73`) ; chemin rapide des couleurs sans verrou ; table des absences petite (index sur les dates). Échelle : une dizaine d'intervenants, 300 interventions par mois (SC-002). Dispositions : aucune.

### Outside voice (avis indépendant)

Codex non installé (`CODEX_MODE: not_installed`) ; relecteur natif de secours (sous-agent Plan, même invite, minuterie de cinq minutes) : la minuterie a fini la première, l'agent a été arrêté (arrêt confirmé), aucun rapport complet. Couverture extérieure manquante, consignée (`codex-plan-review`, `unavailable`) ; pas de « Cross-model tension ».

### Diagrammes

```text
Vue du jour, pour chaque intervenant montré (availability.py, étapes du plan)
  ├─ lignes d'absence (moment, motif), puis d'intervention (horaire, numéro)
  ├─ mention (désactivé, plus sur le terrain) ? ── oui ──> fin : lignes + mention (R2)
  ├─ horaires non saisis ? ── oui ──> « Rien de planifié » s'il n'a aucune ligne ; bandeau
  ├─ jour fermé ? ── oui ──> « Hors horaires » s'il n'a aucune ligne
  ├─ absences non confirmées, ou intervention sans heure ? ── oui ──> « Rien de planifié » s'il n'a aucune ligne
  └─ plages libres = plages − interventions − absences (règle prudente, R1)
       ├─ il en reste ──> « Disponible 07:30–08:00, 10:00–12:00, … »
       └─ aucune ──> « Aucune plage libre » s'il a une intervention ; rien s'il est absent toute la journée

POST /planning/absences/ ──> AbsenceForm (5 champs, choix fermés, 2000–2100, 366 jours au plus)
  └─ transaction de la requête (ATOMIC_REQUESTS)
       ├─ verrou de la ligne du compte de l'intervenant (select_for_update)
       ├─ absences en vigueur du même intervenant, dates communes ──> overlapping_days(span, span) ?
       │     └─ oui ──> formulaire rendu : « Une absence de X couvre déjà ces jours : retirez-la d'abord. »
       ├─ Absence créée + journal absence.add (codes et identifiants, aucun nom)
       └─ alertes : interventions Planifiée / En cours de l'intervenant ∩ span (overlapping_days) ──> messages
```

Diagrammes à reprendre dans le code : docstring de `availability.py` (étapes ci-dessus) et de `colors.py` (attribution sous verrou, chemin rapide).

### Failure modes

| Chemin | Panne réaliste | Test ou traitement | Ce que voit l'utilisateur |
|---|---|---|---|
| Couleurs (lecture) | deux pages ouvertes en même temps attribuent des couleurs | verrou consultatif et relecture ; test à deux connexions (T002) | rien ; jamais de couleur en double |
| Mois, jour | une requête par jour réintroduite | nombre de requêtes 1 contre 10 intervenants (T008, T013) | lenteur ; test bloquant |
| Disponibilité | horaires qui débordent midi | R1, T022 | corrigé : aucune bribe « disponible » |
| Disponibilité | compte désactivé encore affecté | R2, T013 | corrigé : lignes et mention seulement |
| Ajout d'absence | deux saisies simultanées qui se chevauchent | verrou du compte ; test à deux connexions (T018) | message de refus clair |
| Retrait | deux retraits simultanés | R7, T018 | « déjà retirée », un seul journal |
| Horaires | formulaire envoyé vide | R8, T024 | message d'erreur |
| Planifier | alerte d'absence oubliée par un appel du service | R3, T021 | alerte affichée après l'enregistrement |
| Déploiement | ancienne version en service pendant la bascule | migrations additives, `db_default`, `migration_safety` | rien |

Critical gaps : 0 (A1 et A2, silencieux dans le plan initial, sont corrigés avec leurs tests).

### NOT in scope

- Choix manuel des couleurs par la Direction : automatique d'abord (question 3 au client) ; backlog (R11).
- Horaires par intervenant et temps partiels : une absence ou un jour fermé en tient lieu ; backlog (R12).
- Jours fériés (B-43) : au backlog ; un jour fermé ou une absence en tient lieu.
- Effacement des absences anciennes : durée à fixer par le client (R4) ; backlog.
- Mois, jour et absences pour le technicien ; notifications : hors périmètre (US5).
- Second avis extérieur : Codex absent, couverture manquante consignée.

### What already exists

Réutilisé : `Appointment`, `AppointmentSlot`, `SLOT_MINUTES`, `overlapping_days` (R6) ; la lecture en nombre fixe d'`office_week` (modèle pour `agenda.py`) ; `worker_note` (R2) ; `find_conflicts` et `PlanningResult` (étendu, R3) ; `save_settings` (modèle pour l'enregistrement des horaires) ; verrous de ligne de `corrections.py:108` et `attachments.py:112` (R7) ; `SLOW_4G` des E2E (SC-002) ; tables de droits (R10) ; `tests/test_access_inventory.py` (redirection des personnes non connectées, sans test à écrire). Rien n'est reconstruit.

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| Modèles et migrations | `apps/interventions/`, `apps/core/` | — |
| Couleurs et palette | `apps/interventions/`, `apps/core/static/` | Modèles et migrations |
| Mois et jour | `apps/interventions/`, `apps/core/static/`, `apps/core/templates/` | Couleurs et palette |
| Absences | `apps/interventions/` | Modèles et migrations |
| Horaires et disponibilité | `apps/core/`, `apps/interventions/` | Absences ; Mois et jour |
| Semaine, E2E, documents | `apps/interventions/`, `tests/e2e/`, `docs/` | toutes |

Lane A : toutes les étapes, dans l'ordre (vues, gabarits, `site.css` et tests de navigation partagés). Exécution : une seule session, tranches T002 à T032. Conflits : `views_planning.py`, `site.css`, `base.html`. Sequential implementation, no parallelization opportunity.

## Implementation Tasks

Synthesized from this review's findings. Each task derives from a specific finding above. Run with Claude Code or Codex; checkbox as you ship. Effort CC estimé (ratios : tests ~50x, fonctions ~30x, documents ~5x).

- [ ] **T1 (P1, human: ~30min / CC: ~5min)** — disponibilité — Retrait prudent des demi-journées d'absence (R1)
  - Surfaced by: Architecture — A1 (`plan.md:93`)
  - Files: `apps/interventions/availability.py`, `tests/interventions/test_availability.py` (tâches T022, T023)
  - Verify: `pytest tests/interventions/test_availability.py`
- [ ] **T2 (P1, human: ~20min / CC: ~3min)** — jour — Aucune dernière ligne pour un intervenant avec mention (R2)
  - Surfaced by: Architecture — A2 (`plan.md:63`)
  - Files: `apps/interventions/agenda.py`, `tests/interventions/test_agenda.py` (T013, T014)
  - Verify: `pytest tests/interventions/test_agenda.py`
- [ ] **T3 (P2, human: ~30min / CC: ~5min)** — planification — Alerte d'absence dans `PlanningResult` (R3)
  - Surfaced by: Architecture — A3 (`plan.md:80`)
  - Files: `apps/interventions/services.py`, `apps/interventions/views_planning.py`, `tests/interventions/test_absences.py` (T021)
  - Verify: `pytest tests/interventions/test_absences.py`
- [ ] **T4 (P2, human: ~15min / CC: ~3min)** — documents — Conservation des absences : D-075 et backlog (R4)
  - Surfaced by: Architecture — A4 (`docs/security/policy.md:17`)
  - Files: `docs/project/decisions.md`, `docs/plans/backlog.md` (T029) ; question 6 déjà dans la spec
  - Verify: relecture de D-075 et de l'entrée du backlog
- [ ] **T5 (P2, human: ~10min / CC: ~2min)** — couleurs — Clé de verrou à deux entiers (R5)
  - Surfaced by: Architecture — A5 (`plan.md:71`)
  - Files: `apps/interventions/colors.py` (T002)
  - Verify: `pytest tests/interventions/test_colors.py`
- [ ] **T6 (P2, human: ~20min / CC: ~3min)** — absences — Créneaux et chevauchements des rendez-vous réutilisés (R6)
  - Surfaced by: Code quality — Q1 (`data-model.md:12`)
  - Files: `apps/interventions/models.py`, `apps/interventions/absences.py` (T003, T019)
  - Verify: `pytest tests/interventions/test_absences.py`
- [ ] **T7 (P2, human: ~15min / CC: ~3min)** — absences — Retrait sous `select_for_update` (R7)
  - Surfaced by: Code quality — Q2 (`plan.md:79`)
  - Files: `apps/interventions/absences.py`, `tests/interventions/test_absences.py` (T018, T019)
  - Verify: `pytest tests/interventions/test_absences.py`
- [ ] **T8 (P2, human: ~10min / CC: ~2min)** — horaires — Au moins une plage dans la semaine (R8)
  - Surfaced by: Code quality — Q3 (`contracts/routes.md:37`)
  - Files: `apps/core/working_hours.py`, `tests/core/test_working_hours.py` (T024, T025)
  - Verify: `pytest tests/core/test_working_hours.py`
- [ ] **T9 (P1, human: ~1h / CC: ~10min)** — tests — Contrat de non-régression de la semaine et des liens (R9)
  - Surfaced by: Tests — T1 (`tests/e2e/test_planning.py:155`, `tests/interventions/test_planning_views.py:403`)
  - Files: `tests/interventions/test_planning_views.py`, `tests/e2e/test_planning.py`, `tests/interventions/test_field_views.py`, `apps/core/templates/base.html`, `apps/interventions/templates/interventions/home.html`, `apps/core/static/core/site.css` (T012, T015, T026, T027)
  - Verify: `pytest tests/interventions` et E2E de la semaine
- [ ] **T10 (P2, human: ~30min / CC: ~5min)** — tests — Droits dans les tables existantes (R10)
  - Surfaced by: Tests — T2 (`tasks.md:60`)
  - Files: `tests/interventions/test_rights.py`, `tests/interventions/test_field_rights.py`, `tests/interventions/test_field_screens.py` (T016)
  - Verify: `pytest tests/interventions/test_rights.py tests/interventions/test_field_rights.py`
- [ ] **T11 (P3, human: ~10min / CC: ~2min)** — backlog — Entrées « Choix manuel des couleurs » et « Horaires par intervenant » (R11, R12)
  - Surfaced by: TODOS — D13, D14
  - Files: `docs/plans/backlog.md` (T029)
  - Verify: relecture du backlog

_No new tasks from Performance._ _No new tasks from Outside voice (unavailable)._

## Decision ledger

### R1: Absence d'une demi-journée quand les horaires débordent midi
Finding: A1, CRITICAL, confidence 8/10, plan.md:93, data-model.md:39, reviewer Claude
Plan baseline: proposition d'origine (plan.md:93) : plages libres = horaires − interventions − absences, demi-journées coupées à 12:00
Runtime evidence: unknown (code à écrire) ; coupure de midi des chevauchements : `SLOT_MINUTES` (appointments.py:42-46)
Comparison grid:
| Choice | Current | A | B | C |
|---|---|---|---|---|
| R1 retrait d'une absence d'une demi-journée | coupure à 12:00 seule, pending | coupure à 12:00 et toute la plage de l'entreprise du même moment | coupure à 12:00 ; le formulaire refuse un matin qui finit après 12:00 ou un après-midi qui commence avant | coupure à 12:00 seule |
Question D3:
D3 — Absence d'une demi-journée quand les horaires débordent midi (plan.md:93) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, branche 001-v1-intervention-complete, fonctionnalité 002. ELI10 : une absence « le matin » retire les heures avant midi. Si l'entreprise travaille le matin jusqu'à 12:15, il resterait 12:00–12:15 « disponible » pour quelqu'un d'absent. Stakes if we pick wrong : Fildeau affirmerait une disponibilité fausse, contre la consigne de JP. Recommendation: A because la règle prudente ne dit jamais « disponible » pendant une demi-journée d'absence, quelles que soient les heures, sans restreindre le formulaire. Completeness: A=10/10, B=9/10, C=5/10. Pros / cons: A) ✅ jamais de fausse disponibilité, formulaire libre ; ❌ peut taire quelques minutes vraiment libres. B) ✅ règle simple à expliquer ; ❌ refuse un horaire réel comme 07:00–12:15. C) ✅ rien à faire ; ❌ fausse disponibilité possible. Net: A, prudence sans contrainte inventée.
Header: Demi-journée
Options:
A) Retrait prudent (recommended)
Une absence du matin retire [0, 12:00) et toute la plage du matin du jour ; l'après-midi retire [12:00, 24:00) et toute la plage de l'après-midi ; la journée retire tout. Tests : matin 07:00–12:15 et après-midi dès 11:45. Effort human ~30 min / CC ~5 min ; risque faible ; maintenance nulle.
B) Horaires bornés à midi
Le formulaire refuse un matin qui finit après 12:00 et un après-midi qui commence avant ; retrait coupé à 12:00. Effort human ~20 min / CC ~5 min ; contrainte inventée sur les horaires du client.
C) Inchangé
Coupure à 12:00 seule. Aucun effort ; fausse disponibilité possible.

State: approved
Actual answer: A) Retrait prudent — auto-decision authorized by JP's standing instruction (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question »)
Accepted scope: étape 5 de « Horaires et disponibilité » et FR-018 : une absence du matin retire [0, 12:00) et la plage du matin du jour, une absence de l'après-midi [12:00, 24:00) et la plage de l'après-midi, la journée tout ; T022 : cas « matin 07:00–12:15, absence le matin » et « après-midi dès 11:45, absence l'après-midi », jamais « Disponible » pendant l'absence.
History: pending record saved and verified before the answer (13.12.2026)

### R2: Intervenants avec mention dans la vue du jour
Finding: A2, CRITICAL, confidence 8/10, plan.md:63, plan.md:88-93, access.py:30-33, reviewer Claude
Plan baseline: proposition d'origine : une ligne de disponibilité pour chaque intervenant montré
Runtime evidence: `worker_note` renvoie « compte désactivé » ou « n'intervient plus sur le terrain » (access.py:30-33) ; la semaine montre déjà ces intervenants avec la mention (planning.py:148-150)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R2 dernière ligne d'un intervenant avec mention | calculée comme les autres, pending | jamais de dernière ligne : ses absences, ses interventions et la mention | calculée comme les autres |
Question D4:
D4 — Intervenant désactivé ou qui n'intervient plus, dans la vue du jour (plan.md:63) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : quelqu'un qui a quitté l'entreprise peut rester affecté à une intervention tant que le bureau ne l'a pas remplacé ; le jour le montre avec la mention « compte désactivé ». Le plan lui calculerait pourtant « Disponible » après son rendez-vous. Stakes if we pick wrong : on proposerait d'envoyer quelqu'un qui ne travaille plus là. Recommendation: A because seuls les intervenants actifs du terrain peuvent être dits disponibles. Completeness: A=10/10, B=6/10. Pros / cons: A) ✅ aucune disponibilité pour un compte qui ne travaille plus ; ❌ une condition de plus dans `day()`. B) ✅ rien à faire ; ❌ « Disponible » faux possible. Net: A.
Header: Mention
Options:
A) Lignes et mention seulement (recommended)
« Disponible », « Aucune plage libre », « Rien de planifié » et « Hors horaires » ne sont calculés que pour les intervenants actifs du terrain ; les autres gardent leurs lignes d'absence et d'intervention et la mention. Test dans T013. Effort human ~20 min / CC ~3 min ; risque faible.
B) Inchangé
Même calcul pour tous. Aucun effort ; fausse disponibilité possible.

State: approved
Actual answer: A) Lignes et mention seulement — auto-decision authorized by JP's standing instruction (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question »)
Accepted scope: plan (« Calcul du mois et du jour », « Horaires et disponibilité ») et FR-017 : dernière ligne seulement pour les intervenants actifs du terrain ; les autres gardent leurs lignes et la mention ; T013 : compte désactivé et intervenant retiré du terrain, affectés ce jour-là, sans « Disponible » ni « Rien de planifié ».
History: pending record saved and verified before the answer (13.12.2026)

### R3: Où naît l'alerte d'absence de « Planifier »
Finding: A3, INFORMATIONAL, confidence 8/10, plan.md:80, tasks.md:72, services.py:382, views_planning.py:95-96, reviewer Claude
Plan baseline: proposition d'origine : alerte ajoutée dans `_report` (vue)
Runtime evidence: les chevauchements sont calculés par `services.plan_intervention` (services.py:382) et rendus par `_report` (views_planning.py:95-96)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R3 calcul de l'alerte d'absence | dans la vue `_report`, pending | dans le service : `PlanningResult.absences` à côté de `conflicts` (mêmes statuts), `_report` les affiche | dans la vue `_report` |
Question D5:
D5 — Alerte d'absence après « Planifier » : service ou vue (plan.md:80) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : après « Planifier », Fildeau avertit déjà si un intervenant a une autre intervention ; ce calcul est fait par le service, la page ne fait que l'afficher. Le plan calculerait l'alerte d'absence dans la page. Stakes if we pick wrong : deux endroits décident des alertes d'un même enregistrement ; un appel du service sans la page les perdrait. Recommendation: A because une seule source pour les alertes de planification, testable sans page. Note: options differ in kind, not coverage — no completeness score. Pros / cons: A) ✅ alertes au même endroit, tests du service ; ❌ un champ de plus dans `PlanningResult`. B) ✅ changement local à la vue ; ❌ logique métier dans la vue. Net: A.
Header: Alertes
Options:
A) Dans le service (recommended)
`services.plan_intervention` remplit `PlanningResult.absences` (statuts `Planifiée` et `En cours`, comme `conflicts`) avec les absences en vigueur des intervenants affectés qui chevauchent le rendez-vous (`overlapping_days`) ; `_report` affiche les deux listes. Effort human ~30 min / CC ~5 min ; risque faible.
B) Dans la vue
`_report` interroge les absences après l'enregistrement. Effort human ~20 min / CC ~3 min ; logique répartie.

State: approved
Actual answer: A) Dans le service — auto-decision authorized by JP's standing instruction (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question »)
Accepted scope: `services.plan_intervention` remplit `PlanningResult.absences` (statuts `Planifiée`, `En cours`, comme `conflicts`) ; `_report` affiche les deux listes ; T021 avec un test du service et un de la vue.
History: pending record saved and verified before the answer (13.12.2026)

### R4: Durée de conservation des absences
Finding: A4, INFORMATIONAL, confidence 8/10, docs/security/policy.md:17, data-model.md:21, reviewer Claude
Plan baseline: proposition d'origine : rien n'est effacé, aucune durée
Runtime evidence: aucune règle de conservation des absences dans `docs/project/decisions.md` (recherche « conservation », « rétention », « effacement »)
Comparison grid:
| Choice | Current | A | B | C |
|---|---|---|---|---|
| R4 conservation des absences | non définie, pending | question au client (Q6) et mention dans D-075 ; entrée du backlog pour l'effacement ; aucun effacement dans ce lot | effacement automatique après une durée fixée par l'agent, codé dans ce lot | rien |
Question D6:
D6 — Combien de temps garder les absences (policy.md:17) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : les absences sont des données personnelles d'employés ; la politique du projet veut une durée de conservation définie. Fixer une durée est une décision du client (droit du travail, salaires), pas de l'agent. Stakes if we pick wrong : garder sans limite ou effacer trop tôt des données utiles aux salaires. Recommendation: A because la durée revient au client ; on la demande, on la note et on prépare l'effacement sans l'inventer. Note: options differ in kind, not coverage — no completeness score. Pros / cons: A) ✅ décision au bon niveau, trace écrite ; ❌ rien n'est effacé en attendant. B) ✅ effacement en place ; ❌ durée inventée, peut contredire une obligation. C) ✅ rien à faire ; ❌ écart à la politique non signalé. Net: A.
Header: Conservation
Options:
A) Question et backlog (recommended)
Question 6 ajoutée à la spec (« Combien de temps garder les absences passées ? ») ; D-075 note « conservation à fixer avec le client » ; entrée du backlog « Effacement des absences anciennes ». Aucun code d'effacement dans ce lot. Effort human ~15 min / CC ~3 min.
B) Effacement automatique
Durée choisie par l'agent, tâche d'effacement codée et testée. Effort human ~3 h / CC ~30 min ; risque juridique.
C) Rien
Aucun effort ; écart à la politique.

State: approved
Actual answer: A) Question et backlog — auto-decision authorized by JP's standing instruction (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question »)
Accepted scope: question 6 dans la spec ; D-075 note « conservation à fixer avec le client » ; entrée du backlog « Effacement des absences anciennes » (T029) ; aucun code d'effacement dans ce lot.
History: pending record saved and verified before the answer (13.12.2026)

### R5: Clé du verrou consultatif des couleurs
Finding: A5, INFORMATIONAL, confidence 7/10, plan.md:71, reviewer Claude (recherche : collisions de clés, verrou tenu jusqu'à la fin de la transaction)
Plan baseline: proposition d'origine : `pg_advisory_xact_lock`, clé fixe à un entier
Runtime evidence: aucun verrou consultatif dans le code actuel (recherche de « advisory » dans `apps/`) ; `ATOMIC_REQUESTS: True` (config/settings.py:122)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R5 clé et durée du verrou | entier fixe, durée non dite, pending | deux entiers (espace de noms du projet, objet « couleurs ») ; verrou pris seulement si une couleur manque ; durée jusqu'à la fin de la requête notée et acceptée | entier fixe |
Question D7:
D7 — Clé du verrou des couleurs (plan.md:71) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : le verrou évite que deux pages ouvertes en même temps donnent la même couleur à deux nouveaux intervenants. Une clé à un seul nombre peut un jour se confondre avec un autre verrou du projet ; une clé à deux nombres la range sous un nom. Stakes if we pick wrong : deux verrous sans rapport qui s'attendent, ou une couleur en double. Recommendation: A because c'est la pratique conseillée, sans coût. Note: options differ in kind, not coverage — no completeness score. Pros / cons: A) ✅ pas de collision possible, durée écrite ; ❌ une constante de plus. B) ✅ rien à faire ; ❌ collision possible plus tard. Net: A.
Header: Verrou
Options:
A) Clé à deux entiers (recommended)
`pg_advisory_xact_lock(<espace de noms Fildeau>, <objet couleurs>)`, constantes nommées dans `colors.py` ; verrou pris seulement si une couleur manque ; tenu jusqu'à la fin de la requête (ATOMIC_REQUESTS), accepté (une fois par nouvel intervenant). Effort human ~10 min / CC ~2 min.
B) Inchangé
Entier fixe. Aucun effort.

State: approved
Actual answer: A) Clé à deux entiers — auto-decision authorized by JP's standing instruction (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question »)
Accepted scope: `pg_advisory_xact_lock(<espace de noms>, <couleurs>)` en constantes nommées de `colors.py` ; verrou pris seulement si une couleur manque ; tenu jusqu'à la fin de la requête (`ATOMIC_REQUESTS`), noté dans le plan.
History: pending record saved and verified before the answer (13.12.2026)

### R6: Codes et chevauchements des absences
Finding: Q1, INFORMATIONAL, confidence 9/10, data-model.md:12, data-model.md:22, appointments.py:24-26, appointments.py:143-154, reviewer Claude
Plan baseline: proposition d'origine : codes et règle de chevauchement propres à `absences.py`
Runtime evidence: `AppointmentSlot` a les mêmes codes et libellés (appointments.py:24-26) ; `overlapping_days` et `Appointment.minutes()` appliquent la coupure de midi (appointments.py:116-120, :143-154)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R6 périodes et chevauchements des absences | codes et règle propres, pending | choix = `AppointmentSlot` sans « heures précises » ; `Absence.span()` → `Appointment` ; `overlapping_days` et `minutes()` pour chevauchements, alertes et disponibilité | codes et règle propres |
Question D8:
D8 — Réutiliser les créneaux des rendez-vous pour les absences (data-model.md:12) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : un rendez-vous sait déjà ce que veulent dire « matin », « après-midi » et « toute la journée », et quand deux périodes se chevauchent. Une absence a exactement les mêmes moments. Écrire une seconde règle ferait deux définitions de « matin » qui peuvent diverger. Stakes if we pick wrong : une alerte ou un refus de chevauchement qui ne suit pas la même règle que le planning. Recommendation: A because une seule règle, déjà testée. Note: options differ in kind, not coverage — no completeness score. Pros / cons: A) ✅ une définition, moins de code et de tests ; ❌ `absences.py` dépend d'`appointments.py`. B) ✅ indépendance ; ❌ règle en double. Net: A.
Header: Créneaux
Options:
A) Réutiliser les créneaux (recommended)
`Absence.period` prend les choix `journee`, `matin`, `apres_midi` d'`AppointmentSlot` ; `Absence.span()` rend un `Appointment` ; chevauchement entre absences, alertes et disponibilité passent par `overlapping_days` et `minutes()`. Effort human ~20 min / CC ~3 min ; risque faible.
B) Règle propre
Codes et chevauchements recodés dans `absences.py`. Effort human ~1 h / CC ~10 min ; double maintenance.

State: approved
Actual answer: A) Réutiliser les créneaux — auto-decision authorized by JP's standing instruction (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question »)
Accepted scope: `Absence.period` = choix `journee`, `matin`, `apres_midi` d'`AppointmentSlot` ; `Absence.span()` rend un `Appointment` ; chevauchements entre absences, alertes et disponibilité via `overlapping_days` et `minutes()` (data-model, plan, T019).
History: pending record saved and verified before the answer (13.12.2026)

### R7: Retrait d'une absence sous verrou
Finding: Q2, INFORMATIONAL, confidence 7/10, plan.md:79, attachments.py:112, reviewer Claude
Plan baseline: proposition d'origine : marque retirée, journal, « déjà retirée ⇒ message », sans verrou
Runtime evidence: retraits du projet sous `select_for_update` (attachments.py:91, :112)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R7 retraits simultanés | sans verrou, pending | `select_for_update` de la ligne ; déjà retirée ⇒ message, rien n'est écrit ; test : deux retraits, une ligne de journal | sans verrou |
Question D9:
D9 — Retrait d'une absence par deux personnes en même temps (plan.md:79) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : si deux personnes du bureau retirent la même absence au même moment, le journal noterait deux retraits et le second effacerait le nom du premier. Verrouiller la ligne, comme pour les pièces jointes, garde un seul retrait. Stakes if we pick wrong : journal faux sur qui a retiré l'absence. Recommendation: A because même motif que les pièces jointes, coût nul. Completeness: A=10/10, B=7/10. Pros / cons: A) ✅ un seul retrait journalisé ; ❌ une ligne de code et un test. B) ✅ rien à faire ; ❌ journal faux possible. Net: A.
Header: Retrait
Options:
A) Verrou de la ligne (recommended)
Le retrait relit l'absence sous `select_for_update` ; si elle est déjà retirée : message, aucune écriture ni journal. Test dans T018. Effort human ~15 min / CC ~3 min.
B) Inchangé
Sans verrou. Aucun effort.

State: approved
Actual answer: A) Verrou de la ligne — auto-decision authorized by JP's standing instruction (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question »)
Accepted scope: retrait sous `select_for_update` ; absence déjà retirée ⇒ message, aucune écriture ni journal ; T018 : deux retraits, une seule ligne de journal.
History: pending record saved and verified before the answer (13.12.2026)

### R8: Formulaire des horaires entièrement vide
Finding: Q3, INFORMATIONAL, confidence 7/10, contracts/routes.md:37, reviewer Claude
Plan baseline: proposition d'origine : erreurs seulement pour une heure isolée, une fin avant le début et un après-midi avant la fin du matin
Runtime evidence: unknown (code à écrire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R8 envoi sans aucune plage | accepté (sept jours fermés), pending | refusé : « Indiquez les horaires d'au moins un jour. » | accepté |
Question D10:
D10 — Horaires envoyés sans aucune plage (contracts/routes.md:37) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : si la Direction enregistre les horaires sans rien remplir, Fildeau croirait l'entreprise fermée tous les jours et dirait « Hors horaires » pour tout le monde. Refuser ce cas évite une information fausse. Stakes if we pick wrong : planning trompeur pour tous. Recommendation: A because une entreprise travaille au moins un jour ; le refus coûte une ligne. Completeness: A=10/10, B=7/10. Pros / cons: A) ✅ pas de semaine fermée par erreur ; ❌ une règle de plus. B) ✅ rien à faire ; ❌ « Hors horaires » faux pour tous. Net: A.
Header: Horaires vides
Options:
A) Refuser (recommended)
Le formulaire exige au moins une plage dans la semaine ; message « Indiquez les horaires d'au moins un jour. » ; rien n'est enregistré. Test dans T024. Effort human ~10 min / CC ~2 min.
B) Accepter
Sept jours fermés possibles. Aucun effort.

State: approved
Actual answer: A) Refuser — auto-decision authorized by JP's standing instruction (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question »)
Accepted scope: formulaire des horaires : au moins une plage dans la semaine, sinon « Indiquez les horaires d'au moins un jour. » et rien n'est enregistré (contrat des routes, T024).
History: pending record saved and verified before the answer (13.12.2026)

### R9: Contrat de non-régression de la navigation et de la semaine
Finding: T1, CRITICAL, confidence 9/10, tests/e2e/test_planning.py:155, tests/interventions/test_planning_views.py:403, base.html:37, home.html:11, site.css:216, site.css:759, reviewer Claude
Plan baseline: proposition d'origine : « tests existants de la semaine verts » (tasks.md:87), sans liste des changements voulus
Runtime evidence: les deux tests cités vérifient que « Planning » et l'accueil mènent à `planning:week`
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R9 couverture de non-régression | aucun contrat écrit, pending | contrat complet (comportement gardé, changements voulus, assertions) | mise à jour minimale des deux tests qui cassent |
Question D11:
D11 — Non-régression : semaine et liens existants (test_planning.py:155) <gstack-qid:plan-eng-review-test-gap>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : « Planning » mènera au mois et la tuile « Aujourd'hui » au jour ; deux tests actuels vérifient l'ancien lien. Il faut dire ce qui doit rester identique (la semaine), ce qui change exprès, et comment on le vérifie. Stakes if we pick wrong : la semaine pourrait changer sans qu'aucun test ne le voie. Recommendation: A because la règle de non-régression l'exige et le coût est faible. Completeness: A=10/10, B=7/10. Pros / cons: A) ✅ la semaine reste prouvée, les changements sont voulus et testés ; ❌ quelques assertions de plus. B) ✅ moins de travail ; ❌ seuls les liens cassés sont réparés. Net: A.
Header: Régression
Options:
A) Contrat complet (recommended)
Gardé : `/planning/` et `?semaine=` (lignes, mentions, chevauchements, messages vides, refus au technicien) ; tous les tests existants de la semaine restent verts sans retouche hors navigation. Voulu : « Planning » → `planning:month` ; tuile « Aujourd'hui » → `planning:day` ; sélecteurs d'icône (`site.css:216`, `:759`) sur les nouvelles adresses ; repère et nom en tête de ligne de la semaine (T026). Assertions : `test_office_navigation_links` vérifie les liens vers `planning:month` et `planning:day` ; l'E2E ouvre « Planning », voit le mois, puis l'onglet « Semaine » et garde ses vérifications ; `test_field_views.py:178` vérifie aussi l'absence de lien vers le mois, le jour et les absences. Effort human ~1 h / CC ~10 min.
B) Mise à jour minimale
Seules les deux assertions qui cassent sont adaptées. Effort human ~15 min / CC ~3 min.

State: approved
Actual answer: A) Contrat complet — auto-decision authorized by JP's standing instruction (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question ») ; préférence `AUTO_DECIDE` (`plan-eng-review-test-gap`)
Accepted scope: Gardé : `/planning/` et `?semaine=` (lignes, mentions, chevauchements, messages vides, refus au technicien) ; tous les tests existants de la semaine restent verts sans retouche hors navigation. Voulu : « Planning » → `planning:month` ; tuile « Aujourd'hui » → `planning:day` ; sélecteurs d'icône (`site.css:216`, `:759`) sur les nouvelles adresses ; repère et nom en tête de ligne de la semaine (T026). Assertions : `test_office_navigation_links` vérifie les liens vers `planning:month` et `planning:day` ; l'E2E ouvre « Planning », voit le mois, puis l'onglet « Semaine » et garde ses vérifications ; `test_field_views.py:178` vérifie aussi l'absence de lien vers le mois, le jour et les absences (T012, T015, T026, T027).
History: pending record saved and verified before the answer (13.12.2026)

### R10: Emplacement des tests de droits
Finding: T2, INFORMATIONAL, confidence 8/10, tasks.md:60, tests/interventions/test_rights.py:38-56, tests/interventions/test_field_rights.py:41-50, reviewer Claude
Plan baseline: proposition d'origine : nouveau fichier `tests/interventions/test_planning_rights.py`
Runtime evidence: tables existantes des adresses du bureau refusées au technicien (test_rights.py:38-56, test_field_rights.py:41-50)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R10 tests de droits des nouvelles adresses | nouveau fichier, pending | lignes ajoutées aux tables existantes ; cas propres dans `test_absences.py`, `test_field_screens.py`, `tests/core/test_working_hours.py` | nouveau fichier |
Question D12:
D12 — Où écrire les tests de droits (tasks.md:60) <gstack-qid:plan-eng-review-test-gap>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : le projet a déjà des listes d'adresses refusées au technicien ; ajouter les nouvelles adresses à ces listes évite un second fichier qui dirait la même chose. Stakes if we pick wrong : deux listes à tenir, une nouvelle adresse oubliée dans l'une. Recommendation: A because une seule liste à tenir. Note: options differ in kind, not coverage — no completeness score. Pros / cons: A) ✅ une liste, même couverture ; ❌ fichiers existants touchés. B) ✅ tout au même endroit ; ❌ doublon. Net: A.
Header: Tests droits
Options:
A) Tables existantes (recommended)
Mois, jour, absences, retrait et horaires ajoutés à `test_rights.py` (GET et POST) et à `OFFICE_ROUTES` ; cas propres (technicien absent sans « absent », POST refusé sans écriture, Bureau refusé sur les horaires) dans les fichiers de leur sujet. Effort human ~30 min / CC ~5 min.
B) Nouveau fichier
`test_planning_rights.py`. Effort human ~30 min / CC ~5 min ; doublon.

State: approved
Actual answer: A) Tables existantes — auto-decision authorized by JP's standing instruction (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question ») ; préférence `AUTO_DECIDE` (`plan-eng-review-test-gap`)
Accepted scope: lignes ajoutées à `test_rights.py` (GET et POST) et à `OFFICE_ROUTES` ; cas propres dans `test_absences.py`, `test_field_screens.py` et `tests/core/test_working_hours.py` ; pas de `test_planning_rights.py` (T016).
History: pending record saved and verified before the answer (13.12.2026)

### R11: TODO « Choix manuel des couleurs par la Direction »
Finding: TODO, INFORMATIONAL, confidence 8/10, spec.md:220 (question 3 au client), reviewer Claude
Plan baseline: hors périmètre, « un choix manuel par la Direction viendra si le client le demande » (spec.md, Assumptions)
Runtime evidence: aucune entrée correspondante dans `docs/plans/backlog.md` (recherche « couleur » : seulement « thèmes de couleurs », ligne 50)
Comparison grid:
| Choice | Current | A | B | C |
|---|---|---|---|---|
| R11 suite « choix manuel des couleurs » | non suivie, pending | entrée du backlog (T029) | rien | construit dans ce lot |
Question D13:
D13 — Suivre le choix manuel des couleurs (spec.md:220) <gstack-qid:plan-eng-review-todo-add>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : les couleurs sont données automatiquement ; le client dira peut-être qu'il veut les choisir. What : permettre à la Direction de changer la couleur d'un intervenant. Why : question 3 au client. Pros : prêt si le client le demande. Cons : un écran et une règle d'unicité en plus. Context : `WorkerColor` est déjà une table à part ; partir de `colors.py`. Depends on : réponse du client à la question 3 ; ce lot livré. Stakes if we pick wrong : la demande se perd, ou le lot grossit pour rien. Recommendation: A because la question est ouverte ; le backlog la garde visible sans grossir le lot. Note: options differ in kind, not coverage — no completeness score. Pros / cons: A) ✅ suite visible, aucun coût ; ❌ une ligne de plus au backlog. B) ✅ rien ; ❌ suite oubliée. C) ✅ prêt tout de suite ; ❌ hors périmètre accordé. Net: A.
Header: Couleurs
Options:
A) Ajouter au backlog (recommended)
Entrée « Choix manuel des couleurs d'un intervenant par la Direction (si le client le demande, question 3) » dans `docs/plans/backlog.md`, pendant T029. Effort human ~5 min / CC ~1 min.
B) Skip — not valuable enough
Rien n'est noté.
C) Build it now in this PR instead of deferring
Écran de la Direction et règle d'unicité dans ce lot. Effort human ~3 h / CC ~30 min.

State: approved
Actual answer: A) Ajouter au backlog — préférence `AUTO_DECIDE` (`plan-eng-review-todo-add`), dans le cadre de la consigne de JP (recommandations appliquées sans question)
Accepted scope: entrée « Choix manuel des couleurs d'un intervenant par la Direction (si le client le demande, question 3) » dans `docs/plans/backlog.md`, pendant T029 ; aucun code dans ce lot.
History: pending record saved and verified before the answer (13.12.2026)

### R12: TODO « Horaires par intervenant (temps partiels) »
Finding: TODO, INFORMATIONAL, confidence 7/10, spec.md:206 (Assumptions : « temps partiels, horaires individuels et jours fériés ne sont pas gérés »), reviewer Claude
Plan baseline: hors périmètre ; une absence ou un jour fermé en tient lieu
Runtime evidence: backlog ligne 45 (rang 7, « Congés, absences, jours fériés », B-43, B-52) sans horaires individuels
Comparison grid:
| Choice | Current | A | B | C |
|---|---|---|---|---|
| R12 suite « horaires par intervenant » | non suivie, pending | entrée du backlog (T029) | rien | construit dans ce lot |
Question D14:
D14 — Suivre les horaires par intervenant (spec.md:206) <gstack-qid:plan-eng-review-todo-add>. Project/branch/task: Fildeau, fonctionnalité 002. ELI10 : « Disponible » se fonde sur les horaires de l'entreprise ; une personne à temps partiel paraîtrait disponible les jours où elle ne travaille pas, sauf si le bureau saisit une absence. What : des horaires propres à un intervenant. Why : disponibilité juste pour les temps partiels. Pros : moins d'absences à saisir. Cons : modèle et écran en plus. Context : `availability.py` reçoit les plages en entrée ; on lui passerait celles de l'intervenant. Depends on : usage réel du client. Stakes if we pick wrong : besoin oublié, ou lot alourdi. Recommendation: A because le besoin n'est pas confirmé ; le noter suffit, la case de confirmation de la Direction couvre l'honnêteté d'ici là. Note: options differ in kind, not coverage — no completeness score. Pros / cons: A) ✅ suite visible ; ❌ une ligne de plus. B) ✅ rien ; ❌ besoin oublié. C) ✅ disponibilité plus fine ; ❌ hors périmètre accordé. Net: A.
Header: Temps partiels
Options:
A) Ajouter au backlog (recommended)
Entrée « Horaires par intervenant (temps partiels, jours fixes) » dans `docs/plans/backlog.md`, avec B-52, pendant T029. Effort human ~5 min / CC ~1 min.
B) Skip — not valuable enough
Rien n'est noté.
C) Build it now in this PR instead of deferring
Modèle, écran et règles dans ce lot. Effort human ~1 j / CC ~1 h.

State: approved
Actual answer: A) Ajouter au backlog — préférence `AUTO_DECIDE` (`plan-eng-review-todo-add`), dans le cadre de la consigne de JP (recommandations appliquées sans question)
Accepted scope: entrée « Horaires par intervenant (temps partiels, jours fixes) » dans `docs/plans/backlog.md`, avec B-52, pendant T029 ; aucun code dans ce lot.
History: pending record saved and verified before the answer (13.12.2026)

Approval readiness: PASS — R1 à R12 (D3 à D14) vérifiés : chacun `State: approved`, `Actual answer` = option A ; R1 à R10 par auto-décision autorisée par la consigne de JP (demande du lot du 13.12.2026 : « Ne le dérange pas pour ce qui a une recommandation évidente » ; arguments de la revue : « JP est indisponible, appliquer les recommandations sans poser de question »), R9 et R10 aussi par la préférence `AUTO_DECIDE` (`plan-eng-review-test-gap`), R11 et R12 par la préférence `AUTO_DECIDE` (`plan-eng-review-todo-add`) ; D2 (structure) = A, préférence `AUTO_DECIDE` (`plan-eng-review-structure`), consigné dans le Scope Challenge ; S1 : correction de texte sans changement de comportement ; contrat de non-régression R9 approuvé avec ses assertions (T012, T026, T027) ; lacunes de test rattachées à R1, R2, R3, R7, R8, R9 et R10 ; aucune décision reportée ni en attente.

## Completion summary (revue technique du 13.12.2026)

- Step 0: Scope Challenge — scope accepted as-is (aucune coupe ; structure d'origine, D2 A ; S1 corrigé)
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 5 issues found
- Code Quality Review: 3 issues found
- Test Review: diagram produced, 8 gaps identified
- Performance Review: 0 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 2 items proposed (D13, D14, auto-décision A ; entrées à ajouter à `docs/plans/backlog.md`, fichier des suites du projet, pendant T029)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex (CLI non installée) → relecteur natif de secours (sous-agent Plan), unavailable (aucun rapport complet en cinq minutes)
- Parallelization: 1 lane, 0 parallel / 1 sequential
- Lake Score: 5/5 (D3, D4, D9, D10 et D11 notés, réponse A à 10/10 ; D2, D5 à D8 et D12 à D14 : options de nature différente, non notées)

### Unresolved decisions

Unresolved decisions that may bite you later: none.

### Suppressed findings

- `apps/interventions/absences.py` (à créer) — verrou de la ligne du compte de l'intervenant pendant l'ajout : `select_for_update(no_key=True)` bloquerait moins les insertions qui référencent ce compte (affectations, par exemple) ; confiance 4/10, non retenu : transactions de quelques millisecondes, une dizaine d'intervenants, et le motif existant (`apps/interventions/corrections.py:108`) emploie le verrou simple.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | `codex-plan-review` (codex → native Plan subagent fallback, plan-review) | Independent 2nd opinion | 2 | unavailable | no complete report within five minutes (11.12 and 13.12.2026); no findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 2 | ISSUES OPEN | 16 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex (CLI non installée) → relecteur natif de secours (sous-agent Plan), phase plan-review, unavailable (minuterie de cinq minutes finie la première, agent arrêté, aucun rapport complet) ; aucun constat extérieur ; aucune couverture extérieure revendiquée.
- **CROSS-MODEL:** sans objet — aucune revue extérieure terminée.
- **VERDICT:** aucune revue CLEAR — Eng Review ISSUES OPEN (16 constats, tous traduits en décisions approuvées R1 à R12 et en tâches T1 à T11 ; 0 décision ouverte, 0 lacune critique) ; eng review required

NO UNRESOLVED DECISIONS
