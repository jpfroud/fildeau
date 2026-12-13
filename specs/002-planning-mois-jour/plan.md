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
- Intervenants montrés : actifs du terrain, plus ceux encore affectés ou absents dans la grille (mention `worker_note`, comme la semaine).
- Mois : par jour, repères « occupé » (au moins une intervention) puis « absent », triés par nom (`name_order`) ; au plus 4, puis « +N » ; texte pour lecteurs d'écran.
- Jour : rendez-vous triés par `Entry.order` (début, fin, numéro), chacun avec ses intervenants (préchargés, ordre alphabétique) ; puis une ligne par intervenant (`availability.py`).

### Couleurs et initiales (`apps/interventions/colors.py`, D-073, D-074)

- Palette de 12 couleurs claires, texte sombre (`--bg`) : clés stables en anglais (`blue`, `green`…), classes `chip--<clé>` dans `site.css`. Un test relit `site.css`, vérifie que chaque clé y a sa couleur et calcule les contrastes : texte sur le repère ≥ 4,5:1, repère sur `--surface` et `--surface-2` ≥ 3:1, couleur du texte des repères d'absence (contour) sur ces fonds ≥ 4,5:1.
- Table `interventions.WorkerColor` (intervenant en clé primaire, couleur) : séparée du compte, pour qu'aucun `User.save()` ne l'écrase et que l'ancienne version l'ignore.
- Attribution : à la première lecture d'un planning qui montre un intervenant sans couleur. Sous un verrou consultatif de transaction PostgreSQL (`pg_advisory_xact_lock`, clé fixe), on relit les couleurs, puis chaque intervenant sans couleur (ordre des identifiants) reçoit la première couleur de la palette qu'aucun intervenant actif du terrain n'a ; si toutes sont prises, la moins employée (ordre de la palette). Chemin rapide sans verrou quand tout le monde a déjà sa couleur. Écriture pendant une lecture : assumée (une fois par intervenant, idempotente, dans la transaction de la requête, `ATOMIC_REQUESTS`).
- Initiales (`initials(workers)`) : première lettre du prénom et du nom (majuscules, sans accent retiré) ; pour les personnes affichées ensemble qui partagent les mêmes, on allonge le nom (puis le prénom) d'une lettre jusqu'à les distinguer, 4 caractères au plus, puis le nom du compte ; sans prénom ni nom, les deux premières lettres du nom du compte.
- Semaine : la tête de ligne montre le repère (couleur, initiales) et le nom, comme avant.

### Absences (`apps/interventions/absences.py`, D-075)

- Modèle `Absence` : intervenant, premier jour, dernier jour, moment (`journee`, `matin`, `apres_midi`), motif (`conge`, `formation`, `autre`), créée par et le, retirée par et le (vides tant qu'elle est en vigueur). Contraintes en base : dernier jour ≥ premier jour, choix valides, « retirée par » et « retirée le » ensemble. Index sur (premier jour, dernier jour).
- Ajout : formulaire du bureau (intervenant parmi les actifs du terrain ; 366 jours au plus ; dates de 2000 à 2100). Sous verrou de la ligne du compte de l'intervenant (`select_for_update`), refus si une absence en vigueur du même intervenant chevauche jours et moment (matin et après-midi ne se chevauchent pas ; la journée chevauche tout). Alerte (message, sans blocage) pour chaque intervention au planning (`Planifiée`, `En cours`) de l'intervenant qui touche ces jours et ce moment ; journal `absence.add`.
- Retrait : POST du bureau ; marque retirée (qui, quand) ; journal `absence.remove` ; une absence déjà retirée ⇒ message, rien ne change.
- « Planifier » (vue existante) : après l'enregistrement, en plus des chevauchements, une alerte par intervenant affecté absent sur les jours et le moment du rendez-vous (« Attention : X est absent (congé) le … »).
- Journal : identifiant de l'absence et de l'intervenant, jours, moment et motif en codes ; aucun nom.
- Liste : absences en vigueur dont le dernier jour est postérieur à aujourd'hui moins 30 jours, par premier jour puis nom ; chaque ligne avec « Retirer ».

### Horaires et disponibilité (`apps/core/working_hours.py`, `apps/interventions/availability.py`, D-076, D-077)

- Modèle `core.WorkingDay` : jour de la semaine (0 à 6, clé primaire), plage du matin et plage de l'après-midi (heures de début et de fin, facultatives) ; les 7 lignes sont créées au premier enregistrement. Contraintes : jour valide ; début et fin d'une plage ensemble ; début < fin ; fin du matin ≤ début de l'après-midi. Colonne `core.SiteSettings.absences_tracked` (booléen, `db_default=False`).
- Formulaire de la Direction : 7 jours × 2 plages (champs heure, vides au départ) et la case « Les absences de l'équipe sont saisies dans Fildeau ». Journal `settings.update` (champs `working_hours` et `absences_tracked`, valeurs en texte compact).
- `availability.py` : fonctions pures sur des minutes. Pour un intervenant et un jour :
  1. lignes d'absence (moment, motif), puis lignes d'intervention (horaire, numéro) ;
  2. puis, si les horaires ne sont pas saisis : « Rien de planifié » s'il n'a ni absence ni intervention ;
  3. sinon, si le jour est fermé : « Hors horaires » s'il n'a ni absence ni intervention ;
  4. sinon, si les absences ne sont pas confirmées, ou s'il a une intervention sans heure précise : « Rien de planifié » s'il n'a ni absence ni intervention ;
  5. sinon, plages libres = plages du jour − interventions (heures précises) − absences (matin `[0, 12:00)`, après-midi `[12:00, 24:00)`, journée) : « Disponible » avec les plages s'il en reste, sinon « Aucune plage libre » s'il a une intervention (rien de plus s'il est absent toute la journée).
- Bandeau du jour : « Horaires non renseignés », ou « Absences non confirmées », avec qui peut le régler (lien vers les horaires pour la Direction).
- Mois : jours fermés grisés quand les horaires sont saisis (classe et texte pour lecteurs d'écran).

### Droits (FR-021)

- `office` : mois, jour, absences (GET et POST) ; `direction` : horaires. Le technicien reçoit 403 partout ; une personne non connectée est renvoyée vers la connexion (inventaire des routes). Aucun écran du terrain ne lit `Absence`. Aucun prix n'existe dans ces données ; le statut d'une intervention n'est montré qu'au bureau.
- Tests négatifs : technicien et compte du bureau sur les horaires ; technicien sur chaque adresse en GET et POST ; « Mon planning » d'un technicien absent sans le mot « absent » ; retrait d'une absence par un technicien refusé sans effet.

### Gabarits et feuille de style

- `interventions/planning/month.html`, `day.html`, `absences.html`, `_tabs.html`, `_chip.html` ; `core/working_hours.html`. Grille du mois en `table` (en-têtes de jours, cases-liens de 44 px au moins, repères `aria-hidden` et phrase complète pour les lecteurs d'écran).
- `site.css` : palette, repères pleins (occupé) et en pointillé (absent), grille du mois au téléphone (7 colonnes de 50 px environ, deux repères par ligne, initiales) et au bureau (nom court), impression et `forced-colors`. Sélecteur d'icône du menu mis à jour pour `/planning/mois/`.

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
tests/interventions/ test_agenda.py, test_availability.py, test_colors.py, test_absences.py, test_planning_rights.py
tests/core/ test_working_hours.py
tests/e2e/ test_planning_month.py
```

**Structure Decision**: monolithe existant ; le planning reste dans `interventions` (frontières `core ← accounts ← directory ← interventions ← exports` inchangées : `core` ne lit aucun modèle d'`interventions` ; `interventions` lit `core.WorkingDay`).

## Complexity Tracking

Aucun écart à justifier.
