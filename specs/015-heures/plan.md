# Implementation Plan: Heures

**Branch**: `f6-heures` (lot F6 ; dossier `specs/015-heures/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/015-heures/spec.md` (clarifiée : D-260 à D-264)

## Summary

Une application `timesheets` compte la journée de chaque personne suivie sans saisie : des règles pures (D-260) appliquées à des lectures en nombre fixe de requêtes (horaires, jours fériés, fermetures, absences, jours de travail, heures saisies, heures supplémentaires notées, relevés). Elle tient les heures supplémentaires notées, les semaines validées (relevé figé, réouverture gardée) et les demandes de correction. Elle sert « Mes heures », la semaine de tous, la fiche des heures d'une personne et l'export mensuel.

Les couches du dessous ne l'importent jamais. Elles appellent des registres :

- dans `interventions` : verrou des semaines validées, compteur « Heures du jour », jours de travail lus par le planning ;
- dans `worksites` : total des heures d'un chantier ;
- dans `staff` : carte « Heures – <mois> ».

Changements dans les autres apps :

- `interventions` reçoit la durée comptée et la marque « En dehors des heures de travail » (migration compatible), et le chronomètre commun (sans migration) ;
- `staff` reçoit les jours de travail (migration de création) ;
- `notifications` reçoit deux types (`0005`).

Aucune tâche ni aucun minuteur du serveur : rien à faire sur le serveur pour ce lot.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: aucune nouvelle (openpyxl déjà là pour les exports).

**Storage**: PostgreSQL 18. Quatre migrations, toutes compatibles avec la version en service (D-071 ; contrôle partagé `apps/core/migration_safety.py`) :

- `interventions/0010` (après `0009_kind_due_date` du lot F14, fusionné avant) : deux champs, l'un facultatif, l'autre avec `db_default`, et deux contraintes de contrôle ;
- `staff/0002` : création d'une table ;
- `timesheets/0001_initial` : créations ;
- `notifications/0005` : choix du type et contrainte refaite, comme `0004`. La branche du lot F14 porte déjà `0005_maintenance.py` : si elle fusionne avant, la nôtre devient `0006`, régénérée par `makemigrations` sur le modèle fusionné (les types des deux lots), jamais renommée à la main (revue technique, constat 1.4).

Aucune migration dans `core`, `accounts`, `directory`, `worksites` ni `exports`.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère.

- Règles pures, dont la semaine fictive du critère SC-001.
- Intégration.
- Refus de droits par rôle et par adresse.
- Fuites : durée comptée, heures facturables, dépassement, « À facturer » et prix cherchés dans le texte de chaque réponse servie au terrain.
- Concurrence : validation contre saisie, deux « Terminer », deux « Démarrer », deux validations.
- Migrations, et l'état de la version en service relu (`tests/test_data_intact.py`).
- Export relu avec openpyxl : de vraies dates, des heures en nombres.

Playwright au téléphone (390 × 844) et au bureau (1280 × 800), avec axe. Aucun défilement horizontal à 320 px, avec le pire cas fixe : un mot de 30 lettres (« W » puis 29 « m ») dans les noms, en polices de la CI (image `fildeau-dev-cifonts`).

**Target Platform**: serveur Linux (image distroless) ; navigateurs de bureau et mobiles récents.

**Project Type**: application web serveur (rendu HTML, HTMX seulement là où il sert déjà).

**Performance Goals**:

- Chaque page des heures (semaine de tous, fiche d'une personne, « Mes heures », export) en un nombre fixe de requêtes (une douzaine), quel que soit le nombre de personnes et de jours.
- Accueil du téléphone : un nombre fixe de requêtes de plus pour « Heures du jour », environ sept [estimated], mesuré et épinglé par un test (revue technique, constat 4.1).
- Fiche d'un chantier : un nombre fixe de requêtes pour son total, quel que soit le nombre d'étapes, de jours et de personnes.
- Semaine de vingt personnes en moins de 2 s sur l'instance locale (SC-008).

**Constraints**:

- CSP stricte : aucun style ni script en ligne.
- Classes nouvelles préfixées `ts-` ; aucune classe partagée renommée.
- Lots en parallèle : en-tête de `base.html` intouché (lot F8) ; migration des notifications renumérotée si un autre lot prend `0005` avant ; `site.css` partagé, ajouts groupés sous les classes `ts-`.
- Déploiement sans coupure (D-071).
- Aucune donnée réelle ni nom du client dans le dépôt, les tests ou les captures.
- Un technicien ne voit jamais la durée comptée, les heures facturables, un dépassement, un prix, « À facturer » ni la feuille d'heures d'une autre personne (FR-021) ; les heures saisies d'une intervention restent visibles à son équipe, comme aujourd'hui.

**Scale/Scope**:

- Une dizaine de personnes suivies et une cinquantaine de semaines par an.
- 20 adresses nouvelles (`contracts/routes.md`).
- 14 pages existantes retouchées : accueil du téléphone, fiche et saisie des heures du terrain, fiche, heures, correction des heures et « À facturer » du bureau, planning du jour, fiche d'un chantier, liste et fiche des employés, profil, notifications, rubriques.

## Constitution Check

- **I. Produit vérifiable** : chaque histoire a son test indépendant ; les critères du lot (semaine fictive, verrou, export, technicien) sont des tests automatiques ; planches côte à côte regardées avant d'en parler. ✅
- **II. Simplicité et réversibilité** : aucune journée stockée, tout se calcule. Seul le relevé d'une semaine validée est gardé, puisqu'il doit rester figé. Aucune tâche du serveur. Un registre par besoin des couches du dessous. Les migrations sont additives : la version précédente ignore les tables et colonnes nouvelles, et lit les types nouveaux par le lecteur tolérant déjà en service (D-270). ✅
- **III. Sécurité et confidentialité** :
  - chaque vue déclare sa politique ;
  - filtre par personne (un technicien ne voit que ses heures, 404 ailleurs) ; geste interdit : 403 ;
  - durée comptée, heures facturables et dépassement calculés seulement dans les vues du bureau, jamais dans un contexte du terrain ;
  - notifications vers l'appareil sans nom ni message ;
  - export neutralisé contre les formules, nom de fichier sans nom de personne ;
  - menaces TM-055 à TM-059. ✅
- **IV. Tests et CI** : tests d'abord pour les règles, le verrou et les droits ; négatifs pour chaque adresse ; pire cas fixe à 320 px ; Gitleaks, Bandit, ruff et contrôles du socle avant le premier envoi. ✅
- **V. Chaîne de production** : aucune dépendance nouvelle ; une PR, fusion automatique après revue GStack et CodeQL lu (D-078). ✅
- **VI. Exploitation et données** :
  - rien ne s'efface (B-77) : retraits doux, relevés et réouvertures gardés, tout au journal ;
  - aucune donnée de démonstration sur le dev partagé ;
  - aucune étape du serveur. ✅
- **VII. Responsabilité humaine** : décisions D-260 à D-269 « à valider au premier usage » ; la paie reste hors de Fildeau. ✅
- **VIII. Connaissances versionnées** : décisions, menaces, contrôles, look, runbook, backlog et `current.md` mis à jour, avec le relevé des mises en ligne D-078 des PR 42 et 45. ✅

## Design

### Couches et registres (D-265, research.md R1)

`apps/timesheets` est au-dessus de `interventions`, `staff` et `worksites`. Pour l'export, elle lit aussi les fonctions pures de `apps/exports/spreadsheet.py`, par cette seule porte : `EXPORT_DOORS = ("apps.exports.spreadsheet",)`, vérifiée par un test comme les portes du chat ; aucune autre app n'importe les exports (revue technique, R2). Elle n'importe ni `intake`, ni `chat`, ni `notifications`. Aucune de ces apps ne l'importe, sauf `notifications`, la dernière couche, et seulement par sa porte `apps.timesheets.notify`.

Registres nouveaux. Sans inscription, chacun rend le comportement d'avant le lot, pour que les tests de 002, F4 et F5 restent valables :

- `apps/interventions/timekeeping.py` (inscrit par `timesheets`) :
  - `check_open(worker_ids, days)` : refuse une écriture d'heures dans une semaine validée ;
  - `home(user, now)` : libellé et adresse du compteur « Heures du jour ». Sans inscription : les minutes saisies du jour, sans lien.
- `apps/interventions/schedules.py` (inscrit par `staff`) : `half_days(worker_ids, start, end)`, les demi-journées de travail de chacun. Sans inscription : toutes.
- `apps/worksites/hours.py` (inscrit par `timesheets`) : total d'un chantier et sa part par personne, pour le panneau du bureau. Sans inscription : rien.
- `apps/staff/hours.py` (inscrit par `timesheets`) : carte « Heures – <mois> » de la fiche d'un employé. Sans inscription : pas de carte.

Les liens fixes vers les pages des heures sont permis par une liste `TIMESHEET_LINKS` de `tests/test_boundaries.py`, comme `STAFF_LINKS` :

- tuiles « Heures » de la liste et de la fiche des employés ;
- « Mes heures » du profil ;
- rubriques de `apps/core/sections.py`.

Le compteur de l'accueil reçoit son adresse de son fournisseur, sans nommer la route.

### Journée comptée (D-260, research.md R2)

- `apps/timesheets/rules.py`, règles pures en minutes.
  - **Plages de base** : celles des horaires du jour, limitées aux demi-journées de travail par `DayHours.limited` (`apps/interventions/availability.py`), la méthode que lit aussi le planning du jour (revue technique, R3). Le jour en retire tout dans ces cas : avant l'entrée, jour férié observé, fermeture, jour fermé ou non travaillé, absence d'une journée, ou compte désactivé ou hors du terrain pour une semaine non validée. Une absence d'une demi-journée retire sa plage. Sans date d'entrée, rien avant la création du compte ; un jour à venir ne compte rien.
  - **Heures saisies avec leurs heures** : leurs minutes hors des plages, sans la pause entre deux plages travaillées, vont dans « hors des heures ». Les minutes dans les plages vont dans « pendant les plages » (servi au total d'un chantier).
  - **Durées sans heures** : comptées entières si le jour n'a pas de plage ou si elles portent la marque. Sinon elles sont « pendant les plages ».
  - **Total** : journée de base, plus hors des heures, plus heures supplémentaires notées, compté à 16 h au plus ; le surplus est affiché. « Heures supplémentaires » = total compté moins journée de base (D-425 ; le même mot dans l'export, D-608). Pour aujourd'hui, les plages s'arrêtent à l'instant (compteur de l'accueil, mois en cours).
  - **Type du jour**, dans cet ordre : Avant l'entrée, Férié, Fermé, Non travaillé, Absence (son motif), Travail.
- `apps/timesheets/days.py` : lecture groupée pour des personnes et une période, en un nombre fixe de requêtes.
  - Lit `core.working_hours.company_hours()`, `staff.holidays` (jours fériés observés, fermetures, canton connu), `interventions.absences`, `staff.schedules`, les heures saisies gardées, les heures supplémentaires gardées et les relevés actifs.
  - Rend un `DayCount` par personne et par jour. Le relevé remplace le calcul pour un jour d'une semaine validée ; le calcul du moment reste à côté pour l'écart.
  - Avis de page : « Horaires non saisis » et « Jours fériés non déduits ».

### Semaines validées (D-261, D-266, research.md R3)

- `WeekValidation` : une personne et un lundi, qui et quand, relevé JSON (version, sept jours, totaux), réouverture (qui et quand). Le relevé ne garde que ce que la personne voit ; d'une absence, seulement son type. Une seule validation active par personne et par semaine (index unique partiel). Une réouverture garde la ligne ; une nouvelle validation en crée une autre.
- **Garde unique.** `timesheets.guard.check_open(worker_ids, days)` verrouille d'un coup les lignes des comptes concernés (`select_for_update(of=("self",))`, ordre des clés, sans `select_related`), le verrou que les saisies prennent déjà. Puis elle refuse si un de ces jours est dans une semaine validée, avec un message qui nomme la personne et la semaine. Elle est inscrite dans `interventions.timekeeping` et appelée par chaque écriture d'heures :
  - `fieldwork.record_hours` et `fieldwork.remove_time_entry` ;
  - `corrections.add_hours`, `correct_hours` (vérifie l'ancien et le nouveau jour) et `remove_hours` ;
  - les heures supplémentaires notées et retirées.
  - Elle n'est jamais appelée pour une absence, un jour férié, les horaires ou les jours de travail (FR-016).
- `apps/timesheets/weeks.py` : semaine de tous, état d'une semaine (en cours, à valider, validée le … par …), validation d'une personne ou de toutes, réouverture, écart.
  - Validation et réouverture prennent les mêmes verrous : tous les comptes concernés d'un coup, par clé croissante, avant toute lecture, pour une personne comme pour tous ; aucune `IntegrityError` attrapée, l'index unique reste un filet (revue technique, constat 1.3). Direction seulement ; au journal avec les totaux.
  - Refus : semaine pas terminée, horaires non saisis, canton non choisi, compte désactivé ou hors du terrain, chronomètre démarré dans la semaine qui tourne encore sur une de ses interventions (`fieldwork.running_starts`, une requête ; revue technique, R1). La réouverture est refusée aussi pour un compte désactivé ou hors du terrain.
  - Un membre de la Direction qui intervient valide aussi sa propre semaine.
  - « Pour tous » : chaque personne de la semaine pas encore validée, sans qu'un refus arrête les autres ; chaque refus dit sa raison.
  - Deux validations simultanées : la seconde trouve la semaine validée, sans erreur.
- **Historique de la semaine** : la fiche des heures liste les validations gardées de la semaine affichée, qui et quand, réouvertures comprises (une requête). L'application n'a pas de page de journal général : c'est là que la Direction relit validations et réouvertures, que le journal garde aussi.

### Chronomètre commun, durée comptée, heures facturables (D-262, D-263, D-267, research.md R4, R5)

**Chronomètre, sans migration.**

- Au plus un `Assignment.started_at` par intervention.
- `fieldwork.start`, sous le verrou de l'intervention qu'il prend déjà, refuse sans erreur s'il tourne déjà : message « L'intervention a déjà été démarrée par … à … ».
- La fiche du terrain montre qui l'a démarré, à toute l'équipe. Elle cache « Démarrer » tant qu'il tourne et garde « Terminer » pour chaque intervenant affecté.
- `views_field.hours?terminer=1` propose les mêmes heures pour chaque intervenant affecté actif, tous cochés. Le démarrage d'un jour précédent donne le jour du démarrage, la durée réellement écoulée (24 h au plus ; au-delà, aucune heure n'est proposée et l'enregistrement de la saisie à la main arrête le chronomètre) et la marque.
- Le formulaire porte la référence du démarrage (champ caché `timer`). `record_hours(from_timer=True)` remet ce démarrage à zéro, et refuse si un autre « Terminer » l'a déjà arrêté.
- Un chronomètre démarré avant le lot (plusieurs démarrages sur une intervention) se termine encore : celui de la personne, sinon le plus ancien.
- « Arrêter sans enregistrer » : chaque intervenant affecté (`field:stop`, depuis la page « Terminer ») et le bureau (`interventions:timer_stop`, depuis la fiche) remettent le démarrage à zéro sans heures, avec sa référence ; au journal (`assignment.stop`). Un démarrage qui ne tourne plus : information, rien ne change.
- « Fin de l'intervention » au terrain et « Terminée » ou « Annulée » au bureau effacent tous les démarrages, comme avant le lot (`fieldwork._clear_starts`) : le chronomètre commun s'arrête sans heures, après l'avertissement ; un « Terminer » resté ouvert est ensuite refusé (FR-023 ; revue technique, constat 1.5).

**Durée comptée et marque**, migration `interventions/0010` :

- `Intervention.counted_minutes` : facultatif, de 5 à 5995 par 5 ;
- `TimeEntry.outside_hours` : faux par défaut en base, permis seulement pour une durée sans heures.

**Calculs et écrans du bureau.**

- `apps/interventions/counted.py` : `billable(entries, counted)` rend les heures saisies, la durée comptée, les heures facturables et le dépassement. C'est le seul calcul, appelé seulement par les vues du bureau.
- `corrections.set_counted(…)` : bureau, contrôle de version, refus si « Facturée », journal `intervention.counted`.
- La page des heures du bureau (`interventions:hours`) reçoit le formulaire de la durée comptée. La marque est choisie avec une durée, au terrain comme au bureau.
- La fiche du bureau montre la durée comptée, les heures facturables, le dépassement et le chronomètre qui tourne, avec « Arrêter le chronomètre ». « À facturer » montre les heures facturables et le dépassement, « — » pour les lignes de chantier (lot F5).
- Le rapport PDF de l'intervention et la carte « Durée » du « Rapport d'intervention » gardent les heures saisies.

### Heures supplémentaires et demandes de correction (research.md R8)

**Heures supplémentaires.**

- `Overtime` : personne, jour, de 5 min à 12 h par 5, chantier facultatif, remarque, auteur, retrait doux.
- Le chantier est permis seulement si une étape qui occupe ce jour (D-271) compte la personne dans son équipe.
- Un technicien note pour lui seul, aujourd'hui ou un jour passé, jamais avant son entrée. L'auteur ou le bureau retire.
- Verrou de la semaine (garde unique) ; au journal.

**Demandes de correction.**

- `CorrectionRequest` : personne, jour, message (1 à 500 caractères), état (en attente, retirée, traitée), réponse (0 à 500), qui et quand.
- Une seule en attente par personne et par jour (index unique partiel). Permise même dans une semaine validée. Au plus cinq envoyées par personne et par jour, retirées comprises ; le formulaire rappelle de n'écrire aucune raison de santé (D-564) ; le message et la réponse ne vont pas au journal.
- Retrait par la personne tant qu'elle est en attente ; réponse par la Direction seulement ; au journal.

**Notifications.**

- Point d'appel `apps/timesheets/notify.py`, appelé après la validation de la transaction comme celui des congés. Auditeur `apps/notifications/hours.py` inscrit au démarrage.
- Types `hours_request` (vers chaque compte actif de la Direction) et `hours_answer` (vers la personne). Cibles « demandes à traiter » et « mes heures ».
- Vers l'appareil : le type seulement, ni nom ni message.

### Jours de travail (D-268, research.md R6)

- `staff.WorkSchedule` : une personne, « à partir du », quatorze demi-journées.
  - Une ligne par date ; l'historique reste.
  - Sans ligne : toutes les demi-journées où l'entreprise travaille. Une demi-journée cochée un jour où l'entreprise est fermée ne compte pas.
  - Page de la Direction `staff:schedule`, liée depuis la fiche des heures ; au journal.
- `staff/schedules.py` lit les jours de travail d'une période en une requête. Il est inscrit dans `interventions.schedules` et lu directement par `timesheets` et `staff/presence.py`.
- Planning du jour (`agenda.day`, `availability.lines_for`) :
  - « Disponible » seulement dans les plages des demi-journées de travail, par `DayHours.limited(morning, afternoon)`, la même limite que les heures (revue technique, R3) ;
  - un jour sans demi-journée de travail, une ligne « Ne travaille pas », sauf si un jour férié, une fermeture, une absence, une intervention ou une étape le concerne.
- « Employés » : état « Ne travaille pas » (ton éteint), après « Fermé » dans l'ordre de `presence.py`.

### Heures d'un chantier (D-264, research.md R7)

`apps/timesheets/sites.py`, inscrit dans `worksites.hours`.

- Pour chaque étape gardée du chantier, et chaque jour qu'elle occupe (D-271) jusqu'à aujourd'hui (avant l'annulation pour un chantier annulé) :
  - chaque membre de son équipe donne sa journée de base écoulée moins ses minutes pendant les plages ;
  - cette part est divisée par le nombre de ses chantiers ce jour-là ;
  - un jour d'une semaine validée se lit dans son relevé.
- S'y ajoutent les heures supplémentaires notées pour ce chantier. Un chantier annulé compte jusqu'à son annulation ; le total n'est pas plafonné à 16 h par jour.
- Total et part de chaque personne dans le panneau du bureau de la fiche (`_office_panel.html`), jamais au terrain.

### Export mensuel (D-269, research.md R9)

- `apps/timesheets/export.py` construit les lignes ; vues dans `apps/timesheets/views_export.py` ; Bureau et Direction ; au journal (`export.hours`).
- `apps/exports/spreadsheet.py` est généralisé : titres de la feuille et du document, largeurs, cellules en nombres avec leur format. Les exports existants ne changent pas.
- Une ligne par jour du mois :
  - date en vraie date (JJ.MM.AAAA), jour, type ;
  - journée de base, hors des heures, heures supplémentaires notées, total, en plus, au-delà de 16 h, en heures décimales : valeurs exactes affichées à deux décimales dans le tableur, deux décimales dans le CSV ;
  - semaine validée, et la personne en dernière colonne.
- Puis « Total du mois », calculé sur les minutes.
- Les jours d'une semaine validée viennent de son relevé.
- CSV pareil : point-virgule, BOM, point décimal. Fichiers `heures-AAAA-MM.xlsx` et `.csv`.

### Écrans (research.md R10)

Pages nouvelles, au style de s1-16 et C2 :

- **Semaine de tous** (`/heures/`, tuile « Heures » de s1-16).
  - Une ligne par personne : avatar, nom, fonction, sept jours, total, en plus, état en pastille, demandes en attente, « Valider » (Direction).
  - « Valider la semaine pour tous (n) », navigation d'une semaine à l'autre, avis.
  - Au téléphone, les jours passent sous le nom, en grille de sept cases sans défilement.
- **Fiche des heures d'une personne** (`/heures/<id>/`) : en-tête compact, puis :
  - sa semaine jour par jour (type, interventions, heures supplémentaires, total, surplus) et ses totaux ;
  - état, validation et réouverture, historique de la semaine, écart ;
  - heures supplémentaires à noter et à retirer ;
  - mois et export ;
  - jours de travail ;
  - demandes.
- **Mes heures** (`/profil/heures/`) : la même semaine, sans gestes du bureau ; mois en cours ; jours de travail ; « Noter des heures supplémentaires » ; « Demander une correction » par jour ; ses demandes et réponses.
- **Demandes de correction** (`/heures/demandes/`) et leur réponse.
- Formulaires : heures supplémentaires, demande, réponse, jours de travail, durée comptée.
- `?semaine=` et `?mois=` passent par `planning.week_from` (avec `today=` pour la semaine passée par défaut), `planning.monday_of` et `agenda.month_from`, bornés par `planning.YEARS` : une valeur hors bornes donne la page par défaut, jamais une erreur (revue technique, constat 2.1).

Pages existantes retouchées :

- tuile « Heures » de la liste des employés (s1-16) ;
- tuile et carte « Heures – <mois> » de la fiche d'un employé (s1-14 : heures effectuées, heures supplémentaires en vert « + 6 h ») ;
- profil (« Mes heures ») ;
- compteur « Heures du jour » de l'accueil du téléphone (s1-07), qui mène à « Mes heures » ;
- fiche et heures du terrain (chronomètre commun, « Arrêter sans enregistrer », marque) ;
- fiche, heures et « À facturer » du bureau ;
- planning du jour ;
- panneau du bureau d'un chantier ;
- notifications ;
- rubriques : « heures » retirée de `SOON` et de `apps/core/urls_soon.py`.

Les cartes « Durée » et « Heures » du « Rapport d'intervention » au téléphone (s1-09) restent les heures saisies, jamais la durée comptée.

### Droits et menaces (TM-055 à TM-059)

Politiques par adresse dans `contracts/routes.md`. Pour chaque adresse nouvelle, les tests négatifs couvrent :

- anonyme : 302 ;
- technicien sur une page du bureau : 403 ;
- technicien sur la demande ou les heures supplémentaires d'une autre personne : 404 ;
- Bureau sur un geste de la Direction : 403 ;
- technicien : 403 sur `interventions:timer_stop` ; non affecté : 404 sur `field:stop`.

Chaque réponse servie au terrain est relue pour « Durée comptée », « facturable », « Dépassement », « À facturer » et « CHF ».

Menaces :

- **TM-055** : fuite des heures facturables, de la durée comptée ou du dépassement vers le terrain. Exigences FR-009, FR-019, FR-021 ; critère SC-004.
- **TM-056** : lecture ou écriture de la feuille d'heures d'une autre personne : adresse devinée, champ caché, chantier d'un autre. Exigences FR-017, FR-025, FR-028, FR-034 ; critère SC-004.
- **TM-057** : changement d'une semaine validée : saisie concurrente, correction qui déplace un jour, geste sans réouverture. Exigences FR-014, FR-015, FR-016 ; critère SC-002.
- **TM-058** : export : formule injectée par un nom ou un libellé, fichier d'une autre personne, nom dans le nom du fichier. Exigences FR-033, FR-034 ; critère SC-003.
- **TM-059** : notifications et demandes : nom ou message vers l'appareil, demandes en rafale, réponse par un autre que la Direction. Exigences FR-028, FR-029 ; critère : tests négatifs des notifications (`contracts/routes.md`).

## Project Structure

### Documentation (this feature)

```text
specs/015-heures/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md, tasks.md
├── contracts/routes.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
apps/timesheets/
├── apps.py            # ready() : garde, compteur, total des chantiers, carte du mois
├── models.py          # Overtime, WeekValidation, CorrectionRequest
├── migrations/0001_initial.py
├── rules.py           # règles pures de la journée, de la semaine et du mois
├── days.py            # lecture groupée → DayCount (relevé ou calcul)
├── guard.py           # verrou des semaines validées
├── weeks.py           # semaine de tous, validation, réouverture, écart
├── overtime.py        # heures supplémentaires notées
├── corrections.py     # demandes de correction
├── sites.py           # heures d'un chantier (D-264)
├── home.py            # compteur « Heures du jour », carte du mois
├── notify.py          # point d'appel des notifications (porte)
├── export.py          # lignes du mois
├── forms.py, views.py, views_mine.py, views_export.py, urls.py
├── management/commands/seed_demo_hours.py
└── templates/timesheets/…
apps/interventions/timekeeping.py, schedules.py, counted.py (nouveaux) ; models.py, migrations/0010_…, fieldwork.py, corrections.py, forms_field.py, forms (heures du bureau), views_field.py, views.py, views_billing.py, views_planning.py, agenda.py, availability.py ; gabarits de l'accueil, du terrain, des heures et de la fiche du bureau, de « À facturer » et du planning du jour
apps/staff/models.py (WorkSchedule), migrations/0002_…, schedules.py, hours.py (nouveaux), presence.py, forms.py, views.py, urls.py, apps.py ; gabarits de la liste, de la fiche et des jours de travail
apps/worksites/hours.py (nouveau), sheets.py, views.py, templates/worksites/_office_panel.html
apps/notifications/models.py, migrations/0005_…, services.py, hours.py (nouveau), apps.py
apps/exports/spreadsheet.py (généralisé)
apps/accounts/templates/accounts/profile.html
apps/core/sections.py, urls_soon.py, static/core/site.css
config/settings.py, config/urls.py
tests/timesheets/…, tests/interventions/…, tests/staff/…, tests/worksites/…, tests/notifications/…, tests/exports/…, tests/core/…, tests/e2e/test_timesheets.py, tests/test_boundaries.py, tests/test_access_inventory.py, tests/test_data_intact.py
docs/project/decisions.md, docs/security/threat-model.md, docs/security/controls.md, docs/design/look-noir-premium.md, docs/operations/runbook.md, docs/architecture/overview.md, docs/plans/backlog.md, docs/plans/current.md
```

**Structure Decision**: monolithe Django existant. Une app de plus, au-dessus de `staff` et `worksites`, sous `notifications`.

## Rollout

Une seule PR. Aucune PR préparatoire : le lecteur tolérant des types de notification (D-270) est en service depuis la PR 42.

1. Fusion automatique (D-078), branche à jour avec `main`, revue GStack propre et CodeQL lu.
2. Déploiement sans coupure. Les migrations créent des tables, une colonne facultative, une colonne avec `db_default` et des contraintes que les lignes existantes respectent.
3. Retour arrière : l'ancienne version ignore les tables et les colonnes nouvelles. Ses saisies d'heures reçoivent la marque fausse par défaut en base. Elle montre une notification d'un type nouveau avec son texte enregistré, sans lien.
4. Pendant le déploiement, l'ancienne version peut encore créer un second démarrage sur une intervention (ils se terminent ensuite un par un, FR-023) et ignore la durée comptée dans « À facturer ». Le relevé porte sa version : une version future devra lire les précédentes.

Au premier usage, la Direction règle les jours de travail des temps partiels et valide les semaines passées. Le runbook dit comment :

- valider, rouvrir et corriger une semaine ;
- exporter un mois ;
- lire un écart et l'historique d'une semaine ;
- arrêter un chronomètre oublié.

Aucune étape du serveur, donc aucune note de relais d'étape serveur. La PR porte aussi, dans `docs/plans/current.md`, le relevé des mises en ligne D-078 des PR 42 et 45, demandé par la session principale.

## Complexity Tracking

| Ajout | Pourquoi | Plus simple écarté parce que |
|---|---|---|
| App `timesheets` et quatre registres | les heures lisent les interventions, les employés et les chantiers ; ces couches ne peuvent pas l'importer | tout mettre dans `staff` : il devrait lire `worksites`, son voisin interdit ; tout calculer dans `interventions` : il devrait lire les jours fériés, l'entrée et les jours de travail de `staff` |
| Relevé JSON d'une semaine validée | une semaine validée ne change plus, même si une absence ou un jour férié change après (FR-016) | recalculer toujours : la semaine validée bougerait ; stocker chaque journée : une table de plus, lue et écrite entière avec la semaine |
| Table `WorkSchedule` dans `staff` | temps partiels et planning (suite de 002) | le taux d'activité : il ne dit pas quels jours |
| Migration `interventions/0010` | durée comptée et marque d'une durée (D-262, D-260) | une table à part : une jointure de plus pour chaque calcul des heures et de « À facturer » |

## Revue technique GStack (plan-eng-review, 19.12.2026)

Cible fixe : `specs/015-heures/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md` et `tasks.md`), nommée dans l'appel de la revue. Fichier de rapport : ce plan. Consigne du lot (session principale, 19.12.2026) : JP injoignable, l'agent prend les options recommandées sans poser de question et les consigne ici ; chaque choix ci-dessous est une décision automatique autorisée, « à valider au premier usage ».

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : recherches par l'outil WebSearch de l'hôte (trois requêtes, résultats traités comme non fiables, sources citées au Step 0).
- Design doc et plan CEO : aucun (`No design doc found`, `No CEO plan found`). **D1** (offre de /office-hours) : A) lancer /office-hours, B) passer. Décision automatique autorisée → **B) Skip** : la spécification, ses clarifications (D-260 à D-264), l'analyse de cohérence et le message de la session principale tiennent lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours.
- Leçons antérieures (10 chargées), appliquées plus bas :
  - **Prior learning applied: select-for-update-of-self (confidence 8/10, from 2026-12-19)** : constat 1.3 ;
  - **Prior learning applied: notification-kind-read-in-four-places (confidence 9/10, from 2026-12-19)** : prémisse P10, le lecteur tolérant des types (D-270) est en service, aucune PR préparatoire ;
  - **Prior learning applied: on-commit-before-response-atomic-requests (confidence 9/10, from 2026-12-18)** : prémisse P24, les demandes de correction passent par `services.notify`, dont l'envoi aux appareils part dans un fil court après la validation ;
  - **Prior learning applied: date-overflow-long-rhythm (confidence 9/10, from 2026-12-19)** : constat 2.1.
- Historique des chemins touchés : saisie des heures, passages et chronomètre (`547b7bc`, `b285a82`, `2c4a0d4`), employés et jours fériés (`1d88959`, F4), chantiers (`5211e76`, `2a13c2c`, F5) ; aucun retour arrière (`git log --grep=revert`). Chemins futurs (`apps/timesheets/…`) : `not available`. `origin/main` relu le 19.12.2026 : `74e140b`, le point de départ de la branche.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Une couche du dessus lue par les couches du dessous | registre des jours fermés, fournisseur des chantiers | `apps/interventions/closures.py:37`, `apps/interventions/sites.py:130` |
| Verrou des comptes avant une saisie | `_locked_workers` (clé croissante), `_locked_worker` | `apps/interventions/fieldwork.py:268`, `apps/interventions/corrections.py:105` |
| Contrôles d'une journée (chevauchement, 24 h, 48 lignes) | `_check_worker_day` | `apps/interventions/fieldwork.py:295` |
| Démarrage par affectation, avertissement avant la fin | `Assignment.started_at`, `start`, `end_warnings` | `apps/interventions/models.py:502`, `apps/interventions/fieldwork.py:215`, `apps/interventions/fieldwork.py:611` |
| Plages d'un jour, jour fermé | `DayHours` (`of`, `closed`, `ranges`) | `apps/interventions/availability.py:66` |
| Horaires de l'entreprise, absences suivies | `company_hours`, `absences_tracked` | `apps/core/working_hours.py:42`, `apps/core/working_hours.py:47` |
| Jours fériés observés et fermetures | `closed_days` (deux requêtes) | `apps/staff/holidays.py:511` |
| Absences d'une période | `absences.in_force` | `apps/interventions/absences.py:60` |
| État du jour d'un employé | `presence.presences` | `apps/staff/presence.py:46` |
| Semaine et mois demandés | `monday_of`, `week_from`, `month_from` (bornés par `YEARS`) | `apps/interventions/planning.py:55`, `apps/interventions/planning.py:59`, `apps/interventions/agenda.py:33` |
| Tableur et CSV neutralisés, vraies dates | `xlsx_bytes`, `csv_bytes`, `neutralize` | `apps/exports/spreadsheet.py:86`, `apps/exports/spreadsheet.py:64`, `apps/exports/spreadsheet.py:47` |
| Point d'appel des notifications sans nommer qui écoute | `staff/notify.py` (`register`, `notify_leave_decision`) | `apps/staff/notify.py:21`, `apps/staff/notify.py:28` |
| Notification, envoi aux appareils après la validation | `services.notify`, `push.start` (fil) | `apps/notifications/services.py:108`, `apps/notifications/push.py:287` |
| Journal | `core.AuditEntry` (action et type libres, sans choix) | `apps/core/models.py:25` |
| Contrôle des migrations et de leur dérive | `migration_problems`, `makemigrations --check` | `apps/core/migration_safety.py:83`, `tests/test_migration_safety.py:53` |
| Courses dans les tests | `race`, `wait_until_a_connection_waits_for_a_lock` | `tests/locks.py:25`, `tests/locks.py:11` |
| Base protégée pour les données fictives | `refuse_if_protected` | `apps/core/guards.py:23` |

**Changements minimaux** : tout le contenu est demandé par le backlog (§ F6) et par la session principale ; aucune coupe proposée. La carte « Heures – <mois> », le compteur de l'accueil et l'export réutilisent la lecture de « Mes heures » (`days.py`).

**Complexité** : environ 90 fichiers touchés [estimated, liste du plan `specs/015-heures/plan.md:301`] et au moins 10 classes nouvelles [estimated] (`Overtime`, `WeekValidation`, `CorrectionRequest`, `WorkSchedule`, `DayCount`, `WeekRow`, `MonthHours`, `WorksiteHours`, `HomeHours`, `Billable`, formulaires) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (WebSearch, trois requêtes ; résultats non fiables) :

- Verrous de plusieurs lignes : les prendre dans le même ordre (clé croissante) sur chaque chemin **[Layer 1]** ; pièges : un ordre perdu dans une sous-requête (ticket 27193), `select_related` qui verrouille aussi les lignes jointes (`of=("self",)`). Sources : https://forum.djangoproject.com/t/unexpected-deadlock-across-two-separate-rows-using-postgres-17-and-select-for-update/44294, https://code.djangoproject.com/ticket/27193, https://zulip.readthedocs.io/en/12.0/subsystems/database-concurrency.html
- Erreur d'intégrité sous `ATOMIC_REQUESTS` : ne l'attraper que dans un bloc `atomic()` intérieur (point de sauvegarde), sinon la transaction est cassée (`TransactionManagementError`) **[Layer 1]**. Source : https://docs.djangoproject.com/en/stable/topics/db/transactions/
- Tableur : vraies dates en `date` avec un format de date ; durées en heures décimales (choix de R9) ou en `[h]:mm` (crochets au-delà de 24 h) **[Layer 1]**. Sources : https://openpyxl.readthedocs.io/en/3.1/datetime.html, https://learn.microsoft.com/en-us/answers/questions/5658300/how-to-enter-time-durations-in-excel-without-refer

**TODOS** : pas de `TODOS.md` dans le dépôt ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image, même déploiement), aucune étape du serveur (`specs/015-heures/plan.md:23`).

**Prémisses du plan** :

| Prémisse | Affirmation | Preuve | Verdict |
|---|---|---|---|
| P1 | les couches du dessous lisent un registre neutre, sans importer `timesheets` | `apps/interventions/closures.py:37` | vrai (patron de F4 et F5) |
| P2 | `notifications` peut importer une porte de `timesheets` | `tests/test_boundaries.py:90` | vrai |
| P3 | `timesheets` lit `apps/exports/spreadsheet.py` (plan.md:102) | `tests/test_boundaries.py:75` | faux sans règle écrite (constat 1.2) |
| P4 | le verrou des comptes existe déjà sur les saisies (research.md:99) | `apps/interventions/fieldwork.py:268`, `apps/interventions/corrections.py:105` | vrai pour `record_hours`, `add_hours` et `correct_hours` ; `remove_time_entry` (`apps/interventions/fieldwork.py:379`) et `remove_hours` (`apps/interventions/corrections.py:192`) ne le prennent pas : la garde l'ajoute après la ligne verrouillée (ordre intervention, ligne, comptes : sans cycle) |
| P5 | « les mêmes verrous » suffisent à « Pour tous » (plan.md:146) | `apps/interventions/fieldwork.py:282` | incomplet : l'ordre entre personnes n'est pas dit (constat 1.3) |
| P6 | « Terminer » propose le jour du démarrage | `apps/interventions/views_field.py:275` | vrai (constat 1.1) |
| P7 | une semaine en cours n'est jamais validée | `specs/015-heures/spec.md:225` | vrai (FR-013) |
| P8 | le compteur de l'accueil lit aujourd'hui une requête | `apps/interventions/fieldwork.py:369` | vrai |
| P9 | « quatre requêtes de plus au plus » sur l'accueil (plan.md:59) | `specs/015-heures/research.md:370` | faux [estimated] : environ sept (constat 4.1) |
| P10 | lecteur tolérant des types en service depuis la PR 42 (plan.md:334) | `docs/project/decisions.md:307` | vrai (D-270) |
| P11 | `notifications/0005` libre (plan.md:36) | `apps/notifications/migrations/0005_maintenance.py` de la branche locale `f14-entretiens-periodiques` | faux : pris par F14, pas encore fusionné (constat 1.4) |
| P12 | une contrainte du type oubliée se voit dans les tests | `tests/test_migration_safety.py:53` | vrai (`makemigrations --check`) |
| P13 | journal sans migration de `core` (plan.md:38) | `apps/core/models.py:25` | vrai (action et type sans choix) |
| P14 | `xlsx_bytes` généralisable sans changer les exports existants (research.md:302) | `apps/exports/spreadsheet.py:39` | vrai (largeurs, feuille et titre fixes aujourd'hui) |
| P15 | une transaction par requête HTTP | `config/settings.py:149` | vrai (`ATOMIC_REQUESTS`) |
| P16 | jours et semaines à l'heure de Zurich | `config/settings.py:237` | vrai |
| P17 | l'équipe voit les heures saisies des collègues (plan.md:70) | `apps/interventions/templates/interventions/field/detail.html:91` | vrai |
| P18 | 20 adresses nouvelles (plan.md:75) | `specs/015-heures/contracts/routes.md:20` | vrai (16 + 1 + 3) |
| P19 | 14 pages existantes retouchées (plan.md:76) | `specs/015-heures/plan.md:76` | vrai (liste du plan) |
| P20 | `?semaine=` ramené au lundi, défaut si invalide (routes.md:7) | `apps/interventions/planning.py:59` | vrai, parseur existant non nommé (constat 2.1) |
| P21 | une dizaine de personnes suivies (plan.md:74) | `specs/015-heures/plan.md:74` | non vérifié (aucune mesure ; sans effet sur les choix en dessous de quelques centaines) |
| P22 | courses testables | `tests/locks.py:25` | vrai |
| P23 | la clôture efface les démarrages | `apps/interventions/fieldwork.py:205`, `apps/interventions/billing.py:254` | vrai, non dit par le plan (constat 1.5) |
| P24 | envoi aux appareils hors du fil de la requête | `apps/notifications/services.py:108`, `apps/notifications/push.py:287` | vrai |
| P25 | heures d'une personne par jour lues par un index | `apps/interventions/models.py:576` | vrai (`interventions_time_worker_day`) |
| P26 | une seconde validation simultanée est rattrapée par l'index unique (`IntegrityError` lue comme « déjà validée », research.md:113) | `config/settings.py:149` | faux sous `ATOMIC_REQUESTS` sans point de sauvegarde, et inutile sous le verrou des comptes (constat 1.3) |

Note : les affirmations P3, P5, P9, P11, P20 et P26 citent le texte d'avant la revue ; les lignes citées portent depuis le texte corrigé (amendements plus bas).

**Reality rows** :

REALITY: premise-table finding 26 premises with receipts: 4 false (P3, P9, P11, P26), 2 incomplete (P4, P5), unverified=1 (P21) specs/015-heures/plan.md:102
REALITY: already-done pass origin/main fetched 2026-12-19 at 74e140b, the branch point: no timesheets app and no F6 work on main or any branch, /heures/ is still the soon page apps/core/urls_soon.py:13; the F14 branch holds notifications 0005 (constat 1.4)
REALITY: surface-check pass 14 existing route names found: home config/urls.py:10, field:hours_remove apps/interventions/urls_field.py:22, interventions:hours apps/interventions/urls.py:19, billing:to_invoice apps/interventions/urls_billing.py:10, planning:day apps/interventions/urls_planning.py:12, worksites:detail apps/worksites/urls.py:16, staff:detail apps/staff/urls.py:11, accounts:profile apps/accounts/urls.py:14, notifications:list apps/notifications/urls.py:12, soon:heures apps/core/urls_soon.py:13; makemigrations --check tests/test_migration_safety.py:53; race tests/locks.py:25; the 20 new routes and seed_demo_hours are new specs/015-heures/contracts/routes.md:20
REALITY: binding-decisions pass no branch decision recorded by gstack-decision-search; D-071, D-078, D-102, D-119, D-260 to D-269, D-270 and D-271 honored; parent rules kept (base.html header untouched, notification migration after worksite_late, renumbered if taken) docs/project/decisions.md:339
REALITY: numbers finding 4 migrations [measured: plan list] specs/015-heures/plan.md:31; 20 routes [measured: routes table] specs/015-heures/contracts/routes.md:20; 14 pages [measured: plan list] specs/015-heures/plan.md:76; 16 h a day [measured: spec] specs/015-heures/spec.md:41; 24 h a worker-day [measured] apps/interventions/fieldwork.py:253; 48 lines a worker-day [measured] apps/interventions/fieldwork.py:71; 20 people under 2 s [measured: spec] specs/015-heures/spec.md:295; about 12 queries a page [estimated] specs/015-heures/research.md:370; 4 more home queries is false, about 7 [estimated] specs/015-heures/plan.md:59; 49 tasks [measured: tasks list] specs/015-heures/tasks.md:277; about 90 files [estimated] specs/015-heures/plan.md:301; 10 classes [estimated] specs/015-heures/plan.md:303; about 10 people and 50 weeks a year [estimated] specs/015-heures/plan.md:74
REALITY: deferred-asks pass no linked issue; parent asks covered (base day, part time, counted duration and overrun, common timer, emergencies without double count, 16 h, overtime, weekly lock, correction requests, monthly export, worksite total, technician never sees billable hours); the office-chosen timer holder is answered by D-263 with its reason; no server step docs/project/decisions.md:341
REALITY: pr-count pass no ship-policy file; one PR, no preparatory PR since D-270 is live (PR 42) specs/015-heures/plan.md:334
REALITY: transaction-semantics finding ATOMIC_REQUESTS keeps every lock until the response config/settings.py:149: validation for everyone must lock all accounts first in key order like the team entry apps/interventions/fieldwork.py:282 and never catch an IntegrityError without a savepoint (constat 1.3)
REALITY: units pass rules in minutes since midnight on half-open intervals specs/015-heures/research.md:37; export in exact decimal hours (minutes / 60, format 0.00) specs/015-heures/research.md:296; local days in Europe/Zurich config/settings.py:237; 16 h = 960 minutes specs/015-heures/spec.md:41
REALITY: perf-table pass the only timing claim is SC-008 (20 people under 2 s) specs/015-heures/spec.md:295; it is measured at QA on the kit [re-measure before gate] specs/015-heures/tasks.md:274; query counts are pinned by tests for 2 and 8 people specs/015-heures/tasks.md:49

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Coupes : aucune proposée (A ci-dessus) ; aucune question de coupe.
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement (recommended) — `apps/timesheets` en modules par savoir (`rules`, `days`, `guard`, `weeks`, `overtime`, `corrections`, `sites`, `home`, `notify`, `export`, `forms`, `views`, `views_mine`, `views_export`, `urls`) et quatre registres neutres (`interventions/timekeeping.py`, `interventions/schedules.py`, `worksites/hours.py`, `staff/hours.py`) : chaque règle se teste seule, comme aux lots F4 et F5 ; B) Smaller arrangement — `guard` dans `weeks`, `home` et `sites` dans `days`, `views_export` dans `views` : environ quatre fichiers de moins, mêmes fonctions, contrats et corrections, mais le verrou, appelé par cinq écritures d'autres apps, mêlé à la validation, et des modules plus longs. Pending remedies not decided here: R1 à R3. Note: options differ in kind, not coverage — no completeness score. Décision automatique → **A) Original arrangement**.

**Scope record** : feature answers: none (aucune coupe) ; structure: A + D2 (auto-decided) ; accepted scope: US1 à US8, FR-001 à FR-038 et SC-001 à SC-008 de la spécification ; pending remedies: R1 à R3 (décidés ci-dessous).

**C. Constats du Step 0** : No issues found (les écarts relevés par les prémisses sont traités dans les sections 1 à 4). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** : (A, retenue) une app `timesheets` au-dessus d'`interventions`, `staff` et `worksites`, avec une garde unique `check_open(worker_ids, days)` inscrite dans un registre d'`interventions` et appelée par les cinq écritures d'heures ; (B) le verrou des semaines et le calcul des journées dans `interventions`, à côté de `fieldwork.py`, que `staff` et `worksites` liraient. Esquisse de B : `interventions/weeks.py` : `validate(user, monday, actor) -> WeekValidation`, `reopen(validation, actor)`, `is_locked(worker_id, day) -> bool` ; `interventions/daycount.py` : `counts(users, start, end) -> dict` (corps `not implemented`). B ferait lire au planning les jours de travail, les heures supplémentaires et les relevés, et mettrait la politique du verrou dans l'app déjà la plus chargée ; A cache règles, relevé et verrou derrière une garde et trois registres, et les couches du dessous gardent leur comportement d'avant le lot sans inscription (contrat de non-régression, `specs/015-heures/plan.md:104`). Retenue : A (interface plus profonde : une garde pour cinq écritures).

**Drapeaux** : (2) fuite d'information — « un chronomètre qui tourne » lu par le terrain, le bureau, `end_warnings` et bientôt la validation : une seule fonction d'`interventions` lue par tous (R1) ; (6) deux façons — limite des plages par les demi-journées travaillées écrite deux fois → R3, parseurs de `?semaine=` et `?mois=` → constat 2.1 ; (7) internes importables — `timesheets` qui importe `apps/exports/spreadsheet.py` contre la règle des exports → R2, et couches du dessous interdites d'importer `timesheets` (T006) ; (8) liste tenue à la main — types de notification lus en quatre endroits, déjà par une seule fonction tolérante (D-270), `TIMESHEET_LINKS` vérifié par un test (T006) ; (1), (3), (4), (5) : rien.

**Constats** :

1. [INFORMATIONAL] (confidence: 8/10) `specs/015-heures/spec.md:225` — FR-013 refuse la validation d'une semaine « en cours ou à venir », pas celle d'une semaine dont un chronomètre tourne encore. « Terminer » propose le jour du démarrage (`apps/interventions/views_field.py:275`, `"day": started.date(),`) et la garde refuse ensuite ce jour (FR-014) : un chronomètre oublié vendredi, une semaine validée lundi matin, et les heures de toute l'équipe ne s'enregistrent plus sans réouverture → R1.
2. [INFORMATIONAL] (confidence: 9/10) `specs/015-heures/plan.md:102` — « Pour l'export, elle lit aussi les fonctions pures de `apps/exports/spreadsheet.py` » contre `tests/test_boundaries.py:75` (« Dernière couche (L5) : elle lit les autres apps et aucune ne l'importe ») : chaque app interdit `apps.exports` ; sans règle écrite, T006 échoue ou affaiblit la frontière sans le dire → R2.
3. [INFORMATIONAL] (confidence: 8/10) `specs/015-heures/plan.md:146` — « Pour tous » valide chaque personne sous « les mêmes verrous » sans dire leur ordre ; une saisie d'équipe verrouille ses comptes par clé croissante (`apps/interventions/fieldwork.py:282`, `.order_by("pk")`). Une validation personne par personne, dans l'ordre des noms et dans la transaction de la requête (`config/settings.py:149`, `ATOMIC_REQUESTS`), garde chaque verrou jusqu'à la fin : face à une saisie pour deux personnes dont l'ordre des noms contredit celui des clés, chacune attend l'autre et PostgreSQL arrête l'une des deux (page d'erreur). Mise en œuvre nécessaire de FR-014 (« passent l'une après l'autre », « jamais perdue »), sans question : la validation (d'une personne ou de toutes) verrouille d'abord tous les comptes concernés d'un coup, par clé croissante, avec `select_for_update(of=("self",))` sans `select_related` (fiches lues ensuite), puis relit les validations actives ; aucune `IntegrityError` attrapée, alors que `specs/015-heures/research.md:113` la lisait comme « déjà validée » (l'index unique `timesheets_one_active_validation` reste un filet : sous `ATOMIC_REQUESTS`, une erreur attrapée sans point de sauvegarde casse la transaction) ; la garde verrouille de la même façon ; course « Pour tous » contre une saisie de deux personnes à ordres contraires (`tests/locks.py`, T017).
4. [INFORMATIONAL] (confidence: 9/10) `specs/015-heures/plan.md:36` — « À renuméroter si un autre lot prend `0005` avant » : la branche du lot F14 (`f14-entretiens-periodiques`, pas encore fusionnée) porte déjà `apps/notifications/migrations/0005_maintenance.py`, qui dépend de `0004_worksite_late` et refait `notifications_notification_kind_valid`. Correction sans question : si F14 fusionne avant, notre migration devient `0006`, régénérée par `makemigrations` sur le modèle fusionné (les types des deux lots), jamais renommée à la main ; une contrainte sans le type de F14 se voit à `tests/test_migration_safety.py:53` ; `LAST_DEPLOYED` (T043) relu à la livraison (T049).
5. [INFORMATIONAL] (confidence: 7/10) `apps/interventions/fieldwork.py:205` — `_clear_starts` efface tous les démarrages à la fin d'une visite et à « Terminée » ou « Annulée » au bureau (`apps/interventions/billing.py:254`), sans heures : avec le chronomètre commun, c'est celui de toute l'équipe. Comportement d'avant le lot, annoncé par `end_warnings` (`apps/interventions/fieldwork.py:611`), que le plan ne dit pas. Correction sans question : le plan et research.md R4 le disent ; T023 ajoute une clôture suivie d'un « Terminer » resté ouvert, refusé sans rien enregistrer (FR-023).

Échec réaliste par chemin nouveau : garde qui refuse → message clair, rien d'écrit (T017, T018) ; saisie et validation simultanées → l'une après l'autre (constat 3, T017) ; chronomètre oublié à la validation → R1 ; retour arrière après le lot → lecteur tolérant des types (D-270), colonnes et tables ignorées par l'ancienne version (Rollout) ; migration des notifications prise par F14 → constat 4 ; formule cachée dans un nom exporté → `neutralize` (T039) ; lecture des heures en erreur → page 500 journalisée, jamais muette.

Dispositions : 1 → R1 (D3) ; 2 → R2 (D4) ; 3, 4 et 5 intégrés aux tâches (T012, T017, T019, T023, T032, T043, T049), corrections sans question.

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 8/10) `specs/015-heures/contracts/routes.md:7` — « `?semaine=AAAA-MM-JJ` : un jour de la semaine voulue, ramené à son lundi. Valeur invalide : semaine par défaut », sans nommer `planning.week_from` (`apps/interventions/planning.py:59`), borné par `YEARS` (`apps/interventions/planning.py:41`, `YEARS = range(2000, 2101)`), ni `agenda.month_from` (`apps/interventions/agenda.py:33`). Un second parseur sans borne fait `?semaine=9999-12-31` plus six jours : `OverflowError`, page 500. Correction sans question : `week_from(value, today=…)` (la semaine passée par défaut passe par `today`), `monday_of` et `month_from` réutilisés ; lignes de test `?semaine=9999-12-31` et `?mois=9999-12` (T020, T039).
2. [INFORMATIONAL] (confidence: 7/10) `specs/015-heures/research.md:39` — « les plages du jour de la semaine (`DayHours.ranges()`), limitées aux demi-journées de travail », et `specs/015-heures/research.md:216` — `agenda.day` « passe à `lines_for` une `DayHours` limitée » : la même limite (matin → plage du matin, après-midi → plage de l'après-midi) écrite dans `timesheets` et dans `interventions` ; un jour à une seule plage pourrait se lire autrement au planning et aux heures → R3.

Réutilisation : une extraction proposée (R3, grille complète au registre) ; les autres réutilisations sont directes (Step 0). Dispositions : 1 intégré à T020 et T039, sans question ; 2 → R3 (D5).

### 3. Tests

Cadre : pytest + pytest-django sur PostgreSQL éphémère (`specs/015-heures/plan.md:40`) ; E2E Playwright dans `tests/e2e/`, aux polices de la CI. Code lu avant le schéma : `apps/interventions/fieldwork.py`, `apps/interventions/corrections.py`, `apps/interventions/views_field.py`, `apps/interventions/availability.py`, `tests/test_boundaries.py`, `tests/locks.py`. Les tests du lot sont à écrire (tâches « tests d'abord ») : `[PLANNED Tnnn]` marque un test prévu.

```
CODE PATHS                                               USER FLOWS
[+] apps/timesheets/rules.py (journée)                   [+] Journée du technicien
  ├── [PLANNED T010] plages ∩ demi-journées − absence      ├── [PLANNED T013] « Mes heures » : semaine fictive SC-001
  ├── [PLANNED T010] pause seulement entre deux plages      ├── [PLANNED T015] « Heures du jour » à 10:00
  ├── [PLANNED T010] férié, fermeture, absence → 0          └── [PLANNED T042] [→E2E] (browser) téléphone 320 px, bureau
  ├── [PLANNED T010] hors des plages ajouté, dedans non   [+] Semaine validée
  ├── [PLANNED T010] durée sans heures et sa marque         ├── [PLANNED T020] valider une personne, pour tous
  ├── [PLANNED T010] 16 h, surplus indiqué                  ├── [PLANNED T017] rouvrir, corriger, revalider
  └── [PLANNED T011] avant l'entrée, compte désactivé       ├── [PLANNED T019] historique de la semaine
[+] apps/timesheets/days.py                                 ├── [GAP] refus : chronomètre de la semaine (R1)
  ├── [PLANNED T011] relevé prioritaire, écart              └── [PLANNED T042] [→E2E] (browser) valider pour tous
  └── [PLANNED T011] requêtes fixes (2 et 8 personnes)    [+] Demande de correction
[+] apps/timesheets/guard.py                                ├── [PLANNED T030] demande, notification à la Direction
  ├── [PLANNED T012] comptes verrouillés, clé croissante    └── [PLANNED T033] réponse, notification à la personne
  ├── [PLANNED T017] refus dans une semaine validée       [+] Chronomètre commun
  ├── [PLANNED T018] cinq écritures appelantes              ├── [PLANNED T023] « Démarrée par … à … », second refusé
  └── [PLANNED T027] heures supplémentaires                 ├── [PLANNED T023] « Terminer » pour l'équipe cochée
[+] apps/timesheets/weeks.py                                ├── [PLANNED T023] arrêt au terrain et au bureau
  ├── [PLANNED T019] refus : pas terminée, horaires,        └── [GAP] clôture puis « Terminer » resté ouvert (1.5)
  │                  canton, compte                       [+] Export du mois
  ├── [GAP] refus : chronomètre de la semaine (R1)          ├── [PLANNED T039] vraies dates, heures décimales
  ├── [PLANNED T017] saisie contre validation               ├── [PLANNED T039] semaine sur deux mois
  ├── [GAP] « Pour tous » contre saisie à deux (1.3)        └── [GAP] ?mois= hors bornes (2.1)
  ├── [PLANNED T017] deux validations simultanées         [+] États d'erreur
  └── [PLANNED T017] réouverture refusée (compte)           ├── [PLANNED T017] message de la garde (soi, autre)
[+] apps/interventions (chronomètre, durée comptée)         ├── [GAP] ?semaine=9999-12-31 (2.1)
  ├── [PLANNED T023] un démarrage par intervention          └── [PLANNED T023] 403 et 404 du technicien
  ├── [PLANNED T023] passé minuit, au-delà de 24 h
  ├── [PLANNED T023] durée comptée, facturables, dépassement
  └── [PLANNED T023] fuites vers le terrain (SC-004)
[+] apps/staff, apps/interventions/agenda.py (temps partiels)
  ├── [PLANNED T034] « Disponible » des demi-journées travaillées
  ├── [PLANNED T034] état du jour « Ne travaille pas »
  └── [GAP] une seule limite des plages (R3)
[+] apps/timesheets (chantiers, export, notifications), frontières
  ├── [PLANNED T037] total d'un chantier (parts égales, annulé)
  ├── [PLANNED T039] formules neutralisées
  ├── [PLANNED T030] types nouveaux lus par le lecteur tolérant
  ├── [PLANNED T006] couches du dessous sans import de timesheets
  ├── [GAP] porte des exports pour timesheets (R2)
  └── [GAP] requêtes de l'accueil comptées (4.1)

COVERAGE: 43/52 paths planned (83%)  |  Code paths: 27/32 (84%)  |  User flows: 16/20 (80%)
QUALITY: tests prévus ★★★ (comportement, bords, erreurs ; tâches « tests d'abord »)  |  GAPS: 9 (0 E2E, 0 eval)
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

Aucun appel à un modèle de langue : pas d'évaluation à prévoir.

**Tests à ajouter** (les neuf manques, chacun dans une tâche existante) :

1. R1 — `tests/timesheets/test_lock.py` (T017) : validation refusée tant qu'un chronomètre démarré dans la semaine tourne, avec la raison ; « Pour tous » valide les autres ; chronomètre arrêté, la validation passe. Test rapide de comportement.
   Value: protects=une semaine ne se valide pas tant qu'un chronomètre de cette semaine tourne; fails_when=la validation ne lit plus les démarrages qui tournent; why_new=aucun test ne mêle chronomètre et validation; seam=none; no_claim=none beyond protects
2. Constat 1.3 — `tests/timesheets/test_lock.py` (T017) : course « Pour tous » contre `record_hours` pour deux personnes dont l'ordre des noms contredit celui des clés (`tests/locks.py`) : aucune erreur, la saisie est dans le relevé ou refusée. Test rapide de concurrence.
   Value: protects=validation pour tous et saisie à deux passent l'une après l'autre sans arrêt de PostgreSQL; fails_when=la validation verrouille personne par personne dans l'ordre des noms; why_new=la course prévue ne prend qu'une personne; seam=none; no_claim=charge réelle (deux connexions de test seulement)
3. Constat 1.5 — `tests/interventions/test_common_timer.py` (T023) : fin de visite, puis « Terminer » resté ouvert : refusé, rien enregistré.
   Value: protects=un « Terminer » après la clôture n'enregistre rien; fails_when=record_hours(from_timer) ne vérifie plus le démarrage effacé; why_new=le second « Terminer » prévu ne passe pas par la clôture; seam=none; no_claim=none beyond protects
4. Constat 2.1 — `tests/timesheets/test_views_office.py` (T020) et `tests/timesheets/test_export.py` (T039) : `?semaine=9999-12-31`, `?semaine=abc`, `?mois=9999-12`, `?mois=2026-13` donnent la semaine ou le mois par défaut (200).
   Value: protects=un paramètre hors bornes donne la page par défaut; fails_when=un parseur maison sans borne d'années; why_new=les tests de week_from couvrent le planning seulement; seam=none; no_claim=none beyond protects
5. R2 — `tests/test_boundaries.py` (T006) : `timesheets` n'importe d'`exports` que `apps.exports.spreadsheet`.
   Value: protects=la seule porte permise de timesheets vers les exports; fails_when=timesheets importe une vue ou un modèle des exports; why_new=les frontières n'ont pas d'entrée timesheets; seam=none; no_claim=imports dynamiques (lecture de l'arbre de syntaxe)
6. R3 — `tests/interventions/test_availability.py` (T036) : table de `DayHours.limited` (deux plages, une seule, aucune ; matin seul, après-midi seul), lue par le planning et par les heures.
   Value: protects=planning et heures limitent les plages de la même façon; fails_when=l'un des deux réécrit sa propre limite; why_new=aucun test d'une limite partagée; seam=none; no_claim=rendu du planning (fonction et deux appelants seulement)
7. Constat 4.1 — `tests/timesheets/test_home.py` (T015) : `django_assert_num_queries` sur l'accueil, sans étape et avec une étape à venir.
   Value: protects=le coût fixe du compteur de l'accueil; fails_when=une lecture par ligne ou en double; why_new=aucun test ne compte les requêtes de l'accueil; seam=none; no_claim=temps réel (nombre de requêtes seulement)
8. Constat 1.4 — Rejected (covered_elsewhere) : `tests/test_migration_safety.py:53` voit déjà une contrainte du type différente du modèle fusionné.
9. Chemin et parcours R1 : le même test que le n° 1 couvre la ligne du code et celle du parcours.

**Règle de non-régression** : contrat approuvé repris tel quel, sans question — « Sans inscription, chacun rend le comportement d'avant le lot » (`specs/015-heures/plan.md:104`) : tests « sans fournisseur, rien ne change » (T005, T018), accueil sans fournisseur (`tests/interventions/test_home_phone.py`, T015) ; les tests existants du planning (002), de l'état du jour (F4) et des chantiers (F5) restent inchangés et passent. Tests rendus obsolètes : aucun.

**Test Plan Artifact** : `~/.gstack/projects/jpfroud-fildeau/<utilisateur>-f6-heures-eng-review-test-plan-20261219-100445.md`, hors du dépôt (pages, gestes, huit cas limites et cinq parcours critiques, chacun avec sa carte de valeur ; aucun test à retirer ; aucune décision en attente), pour `/gstack-qa`.

Dispositions : manques 1 et 9 → R1 (D3) ; 5 → R2 (D4) ; 6 → R3 (D5) ; 2, 3, 4 et 7 intégrés aux tâches (T015, T017, T020, T023, T039), sans question ; 8 couvert.

### 4. Performance

1. [INFORMATIONAL] (confidence: 8/10) `specs/015-heures/plan.md:59` — « quatre requêtes de plus au plus pour « Heures du jour » » ; la liste de `days.py` (`specs/015-heures/research.md:370`) donne, pour une personne et aujourd'hui : horaires (une, `apps/core/working_hours.py:44`), jours fériés et fermetures (deux, `apps/staff/holidays.py:511`), absences (une), jours de travail (une), fiche pour la date d'entrée (une), heures notées (une) ; les heures saisies remplacent la lecture d'aujourd'hui (`apps/interventions/fieldwork.py:369`) ; le relevé n'est pas lu (une semaine en cours n'est jamais validée, FR-013) : environ sept de plus [estimated]. L'accueil ne lit horaires et jours fermés que pour une étape à venir (`apps/interventions/planning.py:594`). Correction sans question : objectif « un nombre fixe, mesuré et épinglé par un test (environ sept de plus) » ; T015 compte pour une personne sans étape et avec une étape à venir.

Autres points, sans constat : pages des heures en un nombre fixe de requêtes, épinglé pour 2 et 8 personnes (T011) ; heures d'une personne lues par l'index `interventions_time_worker_day` (`apps/interventions/models.py:576`) ; total d'un chantier d'un an : environ 250 jours × 5 personnes, soit 1 250 tours de boucle en mémoire [estimated], requêtes en nombre fixe (research.md R7) ; temps de SC-008 mesuré à la QA [re-measure before gate].

Dispositions : 1 intégré à T015 et à `specs/015-heures/plan.md:59`, sans question.

### Amendements de la revue (appliqués au plan)

- Constat 1.3 : `plan.md` (garde et validation), research.md R3, T012, T017 et T019 — tous les comptes verrouillés d'un coup par clé croissante, `of=("self",)`, aucune `IntegrityError` attrapée, course à deux personnes ; D-266 (précision).
- Constat 1.4 : `plan.md` (migrations), research.md R8, data-model.md, quickstart.md, T032, T043 et T049 — `0005` ou `0006` selon F14, régénérée, jamais renommée à la main.
- Constat 1.5 : `plan.md` (chronomètre commun), spec.md (cas limites), research.md R4 et T023 — la clôture efface le chronomètre commun sans heures, puis un « Terminer » resté ouvert est refusé.
- Constat 2.1 : `plan.md` (écrans), contracts/routes.md (paramètres communs), T020, T039 et T040 — `week_from`, `monday_of`, `month_from` réutilisés.
- Constat 4.1 : `plan.md:59`, research.md R12 et T015 — nombre de requêtes de l'accueil mesuré et épinglé.
- R1 (A) : spec.md (FR-013, cas limites), research.md R3, plan.md (semaines validées), T017, T019, T020 et T026 ; D-261 (précision).
- R2 (A) : research.md R1 et R9, plan.md (couches), T006 et T040 ; D-265 (précision).
- R3 (A) : research.md R2 et R6, plan.md (journée comptée, planning du jour), T010, T011, T034 et T036 ; D-268 (précision).
- Décisions : précisions de la revue dans D-261, D-265, D-266 et D-268, sans numéro nouveau.

## Decision ledger

Chaque choix ci-dessous est une décision automatique autorisée par la consigne du lot (session principale, 19.12.2026) : l'option recommandée est prise et consignée, « à valider au premier usage ».

### R1: Validation pendant un chronomètre de la semaine
Finding: Section 1 n°1, INFORMATIONAL, confidence 8/10, `specs/015-heures/spec.md:225`, relecteur natif
Plan baseline: proposition d'origine — FR-013 (refus : semaine en cours ou à venir, horaires non saisis, canton non choisi, compte désactivé ou hors du terrain) ; FR-014 (« Terminer » refusé dans une semaine validée) ; research.md R3 ; rien sur un chronomètre qui tourne
Runtime evidence: `apps/interventions/views_field.py:275` (« Terminer » propose le jour du démarrage) ; `apps/interventions/models.py:502` (un démarrage reste jusqu'à « Terminer », un arrêt ou la clôture) ; la garde est future (T012)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R1 validation d'une personne dont un chronomètre de la semaine tourne | non défini (validée) | refusée avec sa raison et le lien vers la fiche où l'arrêter ; « Pour tous » la saute avec cette raison et valide les autres | validée ; « Terminer » ensuite refusé par la garde ; demande de correction et réouverture | validée ; avis « chronomètre en cours » à côté de la personne dans la semaine de tous |
| Personnes concernées | — | chaque intervenant affecté actif d'une intervention dont le démarrage, daté d'un jour de la semaine, tourne encore | — | les mêmes |
| Lecture | — | une requête par validation, par une fonction d'`interventions` (démarrages qui tournent, pour des personnes et une période) | aucune | une requête par page |
| Effort | — | humain ~2 h / CC ~15 min | nul | humain ~1 h / CC ~10 min |
Question D3:
D3 — Valider une semaine dont un chronomètre tourne encore ?
Project/branch/task: Fildeau, branche f6-heures, revue du plan du lot F6 (heures).
ELI10: un chronomètre démarré vendredi et oublié tourne encore lundi. Si la Direction valide la semaine lundi matin, « Terminer » proposera vendredi, que le verrou refuse : les heures de toute l'équipe ne s'enregistrent plus sans rouvrir la semaine.
Stakes if we pick wrong: une semaine validée à laquelle il manque des heures réellement faites ; réparable (demande de correction, réouverture, nouvelle validation), mais c'est le cas que le verrou doit éviter, et l'équipe ne comprend pas le refus.
Recommendation: A, parce qu'une semaine dont un chronomètre tourne n'est pas terminée, et que le bureau peut l'arrêter depuis sa fiche (FR-024).
Completeness: A=9/10, B=6/10, C=7/10
Pros / cons:
A) Refuser cette personne (recommended)
  ✅ Aucune semaine validée ne manque les heures d'un chronomètre en cours.
  ✅ Même forme que les refus existants (raison et lien) ; « Pour tous » valide les autres.
  ❌ Un chronomètre oublié retient la validation jusqu'à ce que quelqu'un le termine ou l'arrête.
B) Valider quand même
  ✅ Aucun travail ni aucune lecture de plus.
  ✅ La validation ne dépend que des heures enregistrées.
  ❌ « Terminer » refusé ensuite ; il faut une demande de correction et une réouverture.
C) Avis sans blocage
  ✅ La Direction voit le chronomètre avant de valider.
  ✅ Rien n'est bloqué.
  ❌ Une validation par mégarde laisse le même trou que B.
Net: un refus clair maintenant contre une réparation plus tard.
Header: Chronomètre et validation
Options:
A) Refuser cette personne (recommended)
La validation d'une personne est refusée tant qu'un chronomètre démarré un jour de cette semaine tourne sur une intervention dont elle est intervenante affectée active : « Un chronomètre démarré le … tourne encore sur l'intervention n° … : terminez-le ou arrêtez-le d'abord. », avec le lien vers la fiche du bureau où l'arrêter (FR-024) ; « Pour tous » la saute avec cette raison et valide les autres ; une fonction d'`interventions` (démarrages qui tournent, pour des personnes et une période) lue par la validation, une requête ; FR-013, D-261, research.md R3, T017 et T019 précisés ; effort humain ~2 h / CC ~15 min ; risque faible.
B) Valider quand même
Plan actuel : la validation ne regarde pas les chronomètres ; un « Terminer » ensuite est refusé par la garde avec son message ; la personne arrête le chronomètre et demande une correction ; effort nul ; trou réparable par une réouverture.
C) Avis sans blocage
La semaine de tous montre « chronomètre en cours » à côté de la personne, la validation reste possible ; une requête par page ; effort humain ~1 h / CC ~10 min ; même trou que B si la Direction valide quand même.

State: approved
Actual answer: A) Refuser cette personne — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/timesheets/weeks.py` refuse la validation d'une personne tant qu'un démarrage daté (heure de Zurich) d'un jour de la semaine tourne sur une intervention dont elle est intervenante affectée active, avec la raison « Un chronomètre démarré le … tourne encore sur l'intervention n° … : terminez-le ou arrêtez-le d'abord. » et le lien vers la fiche du bureau où l'arrêter (FR-024) ; « Pour tous » la saute avec cette raison et valide les autres ; lecture par `running_starts(worker_ids, start, end)` dans `apps/interventions/fieldwork.py`, à côté de `running_timer` (T026), une requête pour toutes les personnes ; un démarrage d'avant le lot (plusieurs sur une intervention) compte aussi ; FR-013, cas limites de la spécification, D-261 (précision), research.md R3, T017 et T020 (tests), T019 (refus) et T026 (fonction) précisés
History: —

### R2: Porte des exports pour les heures
Finding: Section 1 n°2, INFORMATIONAL, confidence 9/10, `specs/015-heures/plan.md:102`, relecteur natif
Plan baseline: proposition d'origine — « Pour l'export, elle lit aussi les fonctions pures de `apps/exports/spreadsheet.py` » (plan.md:102) ; vues `timesheets:month_xlsx` et `timesheets:month_csv` (contracts/routes.md:27) ; frontières écrites par T006 ; rien sur la règle des exports
Runtime evidence: `tests/test_boundaries.py:75` (« Dernière couche (L5) : elle lit les autres apps et aucune ne l'importe ») ; les neuf autres apps interdisent `apps.exports` (`tests/test_boundaries.py:90` pour `notifications`) ; portes étroites déjà vérifiées par l'arbre de syntaxe (`tests/test_boundaries.py:95`, `tests/test_boundaries.py:256`)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R2 tableur du mois des heures | `timesheets` importe `apps/exports/spreadsheet.py`, règle des exports non dite | porte étroite : `apps.exports.spreadsheet` seul, permis à `timesheets` seulement, vérifié comme les portes du chat | tableur déplacé dans `apps/core/spreadsheet.py`, lu par `exports` et `timesheets` | vues d'export des heures dans `apps/exports` (`exports:hours_*`), qui lit `timesheets` |
| Règle « aucune app n'importe les exports » | contredite sans le dire | gardée, une exception nommée et testée | gardée sans exception | gardée sans exception |
| Fichiers existants touchés | — | `tests/test_boundaries.py` | `apps/exports/spreadsheet.py` déplacé, ses imports et ses tests | `apps/exports/urls.py`, `views.py`, contrat des routes, boutons de la fiche des heures |
| Effort | — | humain ~30 min / CC ~5 min | humain ~1 h / CC ~10 min | humain ~2 h / CC ~15 min |
Question D4:
D4 — Comment l'export des heures lit-il le tableur des exports ?
Project/branch/task: Fildeau, branche f6-heures, revue du plan du lot F6 (heures).
ELI10: les exports sont la dernière couche : aucune autre partie de l'application ne les lit, et un test le vérifie. Le plan fait lire leur fabrique de tableur par les heures, sans écrire cette exception ; le test des frontières échouerait, ou serait affaibli sans que personne le voie.
Stakes if we pick wrong: une frontière affaiblie en silence, qui laisse plus tard une app lire n'importe quoi des exports ; réparable (code seulement, rien d'enregistré).
Recommendation: A, parce qu'une seule exception nommée et testée garde la règle et ne déplace aucun fichier existant.
Completeness: A=9/10, B=8/10, C=7/10
Pros / cons:
A) Porte étroite (recommended)
  ✅ La règle des exports reste vraie et dit son unique exception.
  ✅ Même forme que les portes du chat et des commandes reçues, déjà vérifiées par un test.
  ❌ Une exception de plus à connaître dans les frontières.
B) Tableur dans core
  ✅ Aucune exception : `exports` et `timesheets` lisent tous deux une fonction du socle.
  ✅ Le tableur devient réutilisable par d'autres lots sans nouvelle règle.
  ❌ Déplace un module existant et ses tests ; met dans le socle un savoir propre aux exports.
C) Vues dans les exports
  ✅ Les exports restent la seule couche qui fabrique des fichiers.
  ✅ Aucune exception dans les frontières.
  ❌ L'export des heures se partage entre deux apps ; contrat des routes et boutons à refaire.
Net: une exception nommée contre un déplacement ou un partage du savoir.
Header: Porte des exports
Options:
A) Porte étroite (recommended)
`timesheets` n'importe des exports que `apps.exports.spreadsheet` (fonctions pures : `xlsx_bytes`, `csv_bytes`, `neutralize`, `filename`) ; `EXPORT_DOORS = ("apps.exports.spreadsheet",)` et un test par l'arbre de syntaxe, comme `CHAT_DOORS` ; commentaire de la couche des exports mis à jour ; aucune autre app ne l'importe ; effort humain ~30 min / CC ~5 min ; risque faible.
B) Tableur dans core
`apps/exports/spreadsheet.py` devient `apps/core/spreadsheet.py` ; `exports` et `timesheets` l'importent du socle ; tests existants des exports adaptés ; effort humain ~1 h / CC ~10 min ; risque faible, diff plus large.
C) Vues dans les exports
`apps/exports` sert `/heures/<id>/mois.xlsx` et `.csv` (`exports:hours_xlsx`, `exports:hours_csv`) et lit les lignes de `timesheets` ; la fiche des heures nomme ces routes (comme `EXPORT_BUTTONS`) ; contrat des routes et T039 refaits ; effort humain ~2 h / CC ~15 min.

State: approved
Actual answer: A) Porte étroite — décision automatique autorisée (19.12.2026)
Accepted scope: `timesheets` n'importe des exports que `apps.exports.spreadsheet` (fonctions pures) ; `EXPORT_DOORS = ("apps.exports.spreadsheet",)` dans `tests/test_boundaries.py` avec un test par l'arbre de syntaxe comme `CHAT_DOORS` ; commentaire de la couche des exports : « aucune ne l'importe, sauf `timesheets` par sa porte `apps.exports.spreadsheet` » ; aucune autre app ne l'importe ; plan.md (couches), research.md R1 et R9, T006 et T040 précisés ; D-265 (précision)
History: —

### R3: Limite des plages d'un jour aux demi-journées travaillées
Finding: Section 2 n°2, INFORMATIONAL, confidence 7/10, `specs/015-heures/research.md:39`, relecteur natif
Plan baseline: proposition d'origine — research.md:39 (calcul des heures : « les plages du jour de la semaine (`DayHours.ranges()`), limitées aux demi-journées de travail ») ; research.md:216 (`agenda.day` « passe à `lines_for` une `DayHours` limitée ») ; T010 et T036 écrivent chacun cette limite
Runtime evidence: `apps/interventions/availability.py:66` (`DayHours` : `morning`, `afternoon`, `of`, `closed`, `ranges`, aucune limite aujourd'hui) ; `apps/interventions/availability.py:147` (`lines_for`) et `apps/interventions/availability.py:188` (`free_ranges`) la lisent ; `apps/interventions/agenda.py:336` (planning du jour) ; `timesheets` est au-dessus d'`interventions` et peut lire `availability` ; l'inverse est interdit
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R3 limite des plages aux demi-journées travaillées | écrite deux fois (heures et planning) | une méthode `DayHours.limited(morning, afternoon)` dans `availability.py`, lue par le planning du jour et par les heures | deux écritures, testées chacune de son côté |
| Jour à une seule plage, ou demi-journée cochée sans plage | lu par chacun | même réponse partout (rien hors des plages de l'entreprise) | réponse possible différente au planning et aux heures |
| Tests | — | une table partagée (deux plages, une seule, aucune ; matin seul, après-midi seul) | deux tables |
| Effort | — | humain ~30 min / CC ~5 min | nul de plus |
Question D5:
D5 — Une seule façon de limiter les plages d'un jour aux demi-journées travaillées ?
Project/branch/task: Fildeau, branche f6-heures, revue du plan du lot F6 (heures).
ELI10: une personne à temps partiel ne travaille que le matin. Le planning ne doit la montrer « Disponible » que le matin, et ses heures ne doivent compter que la plage du matin. Le plan écrit cette règle deux fois, une pour le planning et une pour les heures : elles peuvent diverger un jour où l'entreprise n'a qu'une plage.
Stakes if we pick wrong: le planning et les heures se contredisent pour un temps partiel ; réparable (calcul seulement, rien d'enregistré), mais la recette des temps partiels échoue.
Recommendation: A, parce que la règle est la même et que `DayHours` est déjà lue par les deux côtés.
Completeness: A=9/10, B=7/10
Pros / cons:
A) Une méthode partagée (recommended)
  ✅ Le planning et les heures répondent pareil pour chaque jour et chaque temps partiel.
  ✅ Une table de tests couvre les deux usages ; aucune couche nouvelle à franchir.
  ❌ Une méthode de plus dans `availability.py`, que deux lots lisent.
B) Deux écritures
  ✅ Chaque côté reste maître de son calcul.
  ✅ Aucune méthode partagée à maintenir.
  ❌ Deux règles à garder identiques à la main, que rien ne relie.
Net: une règle partagée contre deux copies qui peuvent diverger.
Header: Limite des plages
Options:
A) Une méthode partagée (recommended)
`DayHours.limited(morning: bool, afternoon: bool) -> DayHours` dans `apps/interventions/availability.py` : la plage du matin si le matin est travaillé, celle de l'après-midi si l'après-midi l'est, rien d'autre ; lue par `agenda.day` (T036) et par `apps/timesheets/rules.py` et `days.py` (T010, T011) ; table de tests partagée dans `tests/interventions/test_availability.py` (T034) ; effort humain ~30 min / CC ~5 min ; risque faible.
B) Deux écritures
Plan actuel : `rules.py` limite les plages pour le calcul, `agenda.day` construit sa propre `DayHours` limitée ; deux tables de tests ; effort nul de plus ; divergence possible un jour à une seule plage.

State: approved
Actual answer: A) Une méthode partagée — décision automatique autorisée (19.12.2026)
Accepted scope: `DayHours.limited(morning: bool, afternoon: bool) -> DayHours` dans `apps/interventions/availability.py` (plage du matin si le matin est travaillé, de l'après-midi si l'après-midi l'est) ; lue par `agenda.day` et par `apps/timesheets/rules.py` et `days.py` ; table de tests partagée dans `tests/interventions/test_availability.py` ; plan.md (journée comptée, planning du jour), research.md R2 et R6, T010, T011, T034 et T036 précisés ; D-268 (précision)
History: —

### Outside voice

Running the outside voice automatically (standard step). Disable: `gstack-config set codex_reviews disabled`. Préflight : `CODEX_MODE: not_installed` (CLI codex absente) → relecteur natif de secours (sous-agent Plan, en arrière-plan, minuteur de cinq minutes ; le plan et ses documents compagnons lui sont donnés par leurs chemins, à lire en entier, avec la liste des constats déjà trouvés).

Outside voice unavailable: no complete report within five minutes (the timer ended first; the reviewer was stopped, stop confirmed). Fix: install and log in to the Codex CLI so the outside voice runs in the foreground, or give the native reviewer a shorter excerpt of the plan. Continuing to planning decisions and Approval readiness. (OUTSIDE_VOICE_UNAVAILABLE)

Aucun constat extérieur, donc aucune tension entre modèles ; couverture extérieure manquante, consignée au journal des revues (`codex-plan-review`, `unavailable`). La revue de ce plan reste celle d'un seul relecteur ; la revue du code (`/gstack-review`) et la QA viendront avant la fusion.

### Suites (TODO)

Le dépôt n'a pas de `TODOS.md` : les suites vont au backlog (`docs/plans/backlog.md`) et au suivi (`docs/plans/current.md`), où Spec Kit et le projet les tiennent (AGENTS.md). Aucune suite proposée par cette revue : chaque constat est traité dans le lot (sections 1 à 4, R1 à R3) ; les limites que la spécification écrit déjà restent hors du lot (« NOT in scope » ci-dessous).

Approval readiness: PASS — R1 (D3, A), R2 (D4, A), R3 (D5, A) : chacune avec sa réponse « décision automatique autorisée (19.12.2026) » ci-dessus ; repris sans nouvelle question sous une approbation existante : constat 1.3 (preuve requise de FR-014, précisée dans D-266), constat 1.4 (consigne de la session principale du 19.12.2026 : « Renumérote si un autre lot l'a pris avant »), constat 2.1 (contrat des routes : « Valeur invalide : semaine par défaut ») ; corrections factuelles sans changement de comportement, avec leur test : constats 1.5 et 4.1 ; contrat de non-régression (`specs/015-heures/plan.md:104`) repris tel quel ; sélecteurs D1 (Skip) et D2 (A), qui n'approuvent aucun remède.

## Revue : sorties

### NOT in scope
- Calcul légal et paie (majorations, piquet, solde d'heures) : hors de Fildeau ; l'application compte et exporte (spécification, hypothèses).
- Budget d'heures et rentabilité des chantiers : lot F7, qui lira le total des heures d'un chantier de ce lot.
- Envoi des heures vers bexio : lot F13.
- Mode hors ligne : aucun, comme le reste de l'application.
- Tâche ou minuteur nouveau du serveur : aucun ; pas d'étape du serveur pour ce lot (`specs/015-heures/plan.md:23`).
- Nombre réel de personnes suivies (P21) : non mesuré ; sans effet sur les choix en dessous de quelques centaines.
- Charge réelle des courses : les tests de concurrence prennent deux connexions (`tests/locks.py`), pas une charge de production.
- Couverture extérieure (Codex) : CLI absente de ce poste ; pas de nouvelle tentative.

### What already exists
Voir Step 0 (tableau des réutilisations). Ajouts de la revue :
- `?semaine=` et `?mois=` passent par `planning.week_from`, `planning.monday_of` et `agenda.month_from` (`apps/interventions/planning.py:59`, `apps/interventions/planning.py:55`, `apps/interventions/agenda.py:33`), bornés par `YEARS` (constat 2.1) : deux parseurs nouveaux non écrits, environ 20 à 30 lignes [estimated], et une page 500 évitée (`?semaine=9999-12-31`).
- La validation verrouille comme les saisies d'équipe (`apps/interventions/fieldwork.py:282`, clé croissante), avec `of=("self",)` (leçon `select-for-update-of-self`, constat 1.3).
- La porte des exports (R2) suit les portes du chat (`tests/test_boundaries.py:95`) : un test de plus, aucun code déplacé.
- Code partagé (R3, grille de la revue) : `DayHours.limited(morning, afternoon)` dans `apps/interventions/availability.py`, à côté de `ranges()` (`apps/interventions/availability.py:66`). Appelants proposés (hypothèses de cette revue de plan, pas du code existant) : `agenda.day` (`apps/interventions/agenda.py:336`, planning du jour) et `apps/timesheets/rules.py` et `days.py` (journée comptée) ; `lines_for` et `free_ranges` (`apps/interventions/availability.py:147`, `apps/interventions/availability.py:188`) lisent une `DayHours` sans changement. Bilan [estimated] : code évité 16 à 24 lignes (deux limites), ajouté 10 à 14 (une méthode, deux appels), gain 6 à 10 ; tests évités environ 40 lignes (deux tables), ajoutés environ 25 (une table), gain environ 15. Panne partagée possible (planning et heures faux ensemble) : couverte par la table de `tests/interventions/test_availability.py` et par la semaine fictive (SC-001).

### Diagrams
```
Écriture d'heures (record_hours, add_hours, correct_hours, remove_time_entry, remove_hours ; heures supplémentaires)
  interventions.timekeeping.check_open(worker_ids, days)      registre neutre ; sans inscription : comportement d'avant le lot
     └─► timesheets.guard : comptes verrouillés d'un coup, clé croissante, select_for_update(of=("self",))
           ├─ un jour dans une semaine validée active ─► refus avec son message, rien d'écrit (FR-014)
           └─ sinon ─► écriture ; les verrous tiennent jusqu'à la réponse (ATOMIC_REQUESTS)

Validation (une personne, ou « Pour tous »)
  comptes de toutes les personnes verrouillés d'un coup, clé croissante ─► validations actives relues
    par personne : semaine en cours ou à venir | horaires non saisis | canton non choisi
                   | compte désactivé ou hors du terrain | chronomètre de la semaine qui tourne (R1, running_starts)
                     ─► refus avec sa raison (« Pour tous » : la personne est sautée, les autres validées)
                   | déjà validée ─► « déjà validée » (aucune IntegrityError attrapée)
                   | sinon ─► relevé figé des jours + WeekValidation active + journal
  Réouverture (Direction) ─► validation inactive + journal ─► saisies possibles ─► nouvelle validation, nouveau relevé

Chronomètre commun (une intervention, FR-022 et FR-023)
  aucun ─ Démarrer (l'intervenant affecté qui démarre le premier le tient) ─► en cours ;
          les autres voient « Démarrée par … à … » ; un second démarrage est refusé
  en cours ─ Terminer (tout intervenant affecté) ─► mêmes heures pour chaque intervenant affecté actif, décochables
                                                   ─► record_hours (garde) ─► aucun
           ─ Arrêter sans enregistrer (tout intervenant affecté, bureau ; au journal) ─► aucun
           ─ « Fin de l'intervention », ou « Terminée » / « Annulée » au bureau ─► aucun, sans heures (constat 1.5)
  « Terminer » ou arrêt d'un démarrage qui ne tourne plus ─► refusé, rien d'enregistré
  démarré un jour précédent ─► jour du démarrage, durée écoulée (24 h au plus), marque « En dehors des heures de travail »

Journée comptée (apps/timesheets/rules.py : une personne, un jour)
  company_hours ─► DayHours.of(jour) ─► .limited(matin, après-midi travaillés) (R3)
     férié observé | fermeture | absence d'un jour ─► 0 ; absence d'une demi-journée ─► une seule plage
  base = somme des plages (la pause entre deux plages ne compte jamais)
  brut = base + minutes d'intervention hors des plages (dedans : rien, jamais de double compte)
              + durée sans heures marquée « En dehors des heures de travail » + heures supplémentaires notées
  compté = min(brut, 16 h) ; surplus = brut − compté, affiché « au-delà de 16 h »
  semaine validée ─► le relevé figé prime (apps/timesheets/days.py), écart signalé au bureau
```
Diagrammes en commentaire dans le code : `apps/timesheets/rules.py` (journée comptée), `apps/timesheets/guard.py` et `apps/timesheets/weeks.py` (ordre des verrous, refus), `apps/interventions/fieldwork.py` (états du chronomètre commun).

### Failure modes
| Chemin | Échec réaliste | Test | Traitement | Visible |
|---|---|---|---|---|
| Garde des écritures | saisie, « Terminer » ou correction dans une semaine validée | `tests/timesheets/test_guard.py`, `tests/interventions/test_timekeeping_calls.py` | refus avec message, rien d'écrit (FR-014) | oui |
| Garde et validation | « Pour tous » contre une saisie de deux personnes à ordres contraires | `tests/timesheets/test_lock.py` (constat 1.3) | comptes verrouillés d'un coup par clé croissante : l'une après l'autre | sans objet |
| Validation | deux validations simultanées de la même semaine | `tests/timesheets/test_lock.py` | la seconde lit la première après le verrou : « déjà validée » | oui |
| Validation | chronomètre de la semaine encore en cours | `tests/timesheets/test_lock.py` (R1) | refus avec sa raison et le lien ; « Pour tous » valide les autres | oui |
| Relevé | horaires, absence ou jours de travail changés après la validation | `tests/timesheets/test_days.py` | relevé prioritaire, écart signalé au bureau (FR-016) | oui |
| Journée comptée | temps partiel un jour à une seule plage | `tests/interventions/test_availability.py`, `tests/timesheets/test_rules.py` (R3) | une seule limite des plages | non (chiffre faux) ; couvert par la table et par la semaine fictive SC-001 |
| Chronomètre commun | « Terminer » resté ouvert après la clôture | `tests/interventions/test_common_timer.py` (constat 1.5) | refus, rien d'enregistré | oui |
| Chronomètre commun | deux démarrages au même instant | `tests/interventions/test_common_timer.py` | un seul démarrage, le second refusé | oui |
| Pages des heures et export | `?semaine=9999-12-31`, `?mois=2026-13` | `tests/timesheets/test_views_office.py`, `tests/timesheets/test_export.py` (constat 2.1) | semaine ou mois par défaut (`week_from`, `month_from`) | oui |
| Export | formule cachée dans un nom | `tests/timesheets/test_export.py` | `neutralize` | sans objet |
| Terrain | durée comptée, facturables ou dépassement montrés à un technicien | `tests/interventions/test_hours_leaks.py` (SC-004) | jamais rendus au terrain ; 403 et 404 | non (fuite) ; couvert par les tests négatifs |
| Retour arrière | notification d'un type inconnu pour l'ancienne version | lecteur tolérant en service (D-270), `tests/notifications/test_hours.py` | lue sans erreur, sans lien | oui |
| Mise à jour | F14 fusionne d'abord sa `notifications/0005` | `makemigrations --check` (`tests/test_migration_safety.py:53`) | `0006` régénérée (T049) | sans objet (CI) |
| Accueil | lecture des heures du jour en erreur | `tests/timesheets/test_home.py` | erreur 500 journalisée, comme toute lecture | oui |

Critical gaps: 0.

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| Fondations (T001–T012) | apps/timesheets, apps/interventions (registres), apps/staff, apps/worksites, apps/notifications (migration), tests | — |
| Journée comptée (US1) | apps/timesheets, apps/interventions (disponibilités, accueil) | Fondations |
| Semaines validées (US2) | apps/timesheets, apps/interventions (saisies) | US1 |
| Durée comptée et chronomètre commun (US3) | apps/interventions | US2 |
| Heures supplémentaires (US4) | apps/timesheets | US2 |
| Demandes de correction (US5) | apps/timesheets, apps/notifications | US1, US2 |
| Temps partiels (US6) | apps/staff, apps/interventions (planning du jour) | Fondations, US2 |
| Total d'un chantier (US7) | apps/timesheets, apps/worksites | US4 |
| Export du mois (US8) | apps/timesheets, apps/exports (porte, lecture seule) | US2 |
| Finitions (look, documentation, QA, livraison) | gabarits, apps/core (site.css), docs | toutes |

**Parallel lanes:** Lane A : toutes les étapes à la suite (`apps/timesheets` et `apps/interventions` partagés par presque toutes ; une seule session écrit ce lot, règle du programme).
**Execution order:** Fondations, puis US1 à US8 dans l'ordre de `tasks.md`, puis les finitions ; T049 en dernier.
**Conflict flags:** `apps/notifications/migrations` (lot F14), en-tête de `templates/base.html` (lot F8, intouché), `apps/core/static/core/site.css` (ajouts groupés sous les classes `ts-`), `docs/project/decisions.md` et `docs/plans/current.md` (autres lots) : garder les deux côtés.

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports ajustés à un code existant à lire d'abord (environ 6x à 12x au lieu des 20x à 50x par défaut).

- [ ] **T1 (P1, human: ~2 h / CC: ~15min)** — timesheets (validation) — Refuser la validation d'une personne tant qu'un chronomètre de la semaine tourne
  - Surfaced by: Architecture n°1 (R1, D-261) ; Test review, manques 1 et 9
  - Files: `apps/timesheets/weeks.py`, `apps/interventions/fieldwork.py` (`running_starts`), `tests/timesheets/test_lock.py`, `tests/timesheets/test_views_office.py`
  - Verify: `pytest tests/timesheets/test_lock.py tests/timesheets/test_views_office.py -q`
- [ ] **T2 (P1, human: ~2 h / CC: ~15min)** — timesheets (garde et validation) — Verrouiller tous les comptes d'un coup par clé croissante, sans attraper d'`IntegrityError`
  - Surfaced by: Architecture n°3 (constat 1.3, D-266) ; Test review, manque 2
  - Files: `apps/timesheets/guard.py`, `apps/timesheets/weeks.py`, `tests/timesheets/test_lock.py`
  - Verify: `pytest tests/timesheets/test_lock.py -q` (course « Pour tous » contre une saisie de deux personnes)
- [ ] **T3 (P1, human: ~30min / CC: ~5min)** — frontières — Porte étroite `EXPORT_DOORS` pour `timesheets`
  - Surfaced by: Architecture n°2 (R2, D-265) ; Test review, manque 5
  - Files: `tests/test_boundaries.py`, `apps/timesheets/export.py`
  - Verify: `pytest tests/test_boundaries.py -q`
- [ ] **T4 (P2, human: ~30min / CC: ~5min)** — interventions (disponibilités) — `DayHours.limited` lue par le planning du jour et par les heures
  - Surfaced by: Code Quality n°2 (R3, D-268) ; Test review, manque 6
  - Files: `apps/interventions/availability.py`, `apps/interventions/agenda.py`, `apps/timesheets/rules.py`, `apps/timesheets/days.py`, `tests/interventions/test_availability.py`
  - Verify: `pytest tests/interventions/test_availability.py tests/timesheets/test_rules.py -q`
- [ ] **T5 (P2, human: ~30min / CC: ~5min)** — notifications (migration) — `0005`, ou `0006` régénérée si F14 fusionne avant ; `LAST_DEPLOYED` relu à la livraison
  - Surfaced by: Architecture n°4 (constat 1.4)
  - Files: `apps/notifications/migrations/`, `tests/test_data_intact.py`
  - Verify: `pytest tests/test_migration_safety.py tests/test_data_intact.py -q`
- [ ] **T6 (P2, human: ~1 h / CC: ~10min)** — interventions (chronomètre commun) — Clôture, puis « Terminer » resté ouvert : refusé, rien enregistré
  - Surfaced by: Architecture n°5 (constat 1.5) ; Test review, manque 3
  - Files: `apps/interventions/fieldwork.py`, `tests/interventions/test_common_timer.py`
  - Verify: `pytest tests/interventions/test_common_timer.py -q`
- [ ] **T7 (P2, human: ~1 h / CC: ~10min)** — timesheets (écrans, export) — `week_from`, `monday_of` et `month_from` réutilisés ; valeurs hors bornes
  - Surfaced by: Code Quality n°1 (constat 2.1) ; Test review, manque 4
  - Files: `apps/timesheets/views.py`, `apps/timesheets/views_mine.py`, `apps/timesheets/views_export.py`, `tests/timesheets/test_views_office.py`, `tests/timesheets/test_export.py`
  - Verify: `pytest tests/timesheets/test_views_office.py tests/timesheets/test_export.py -q`
- [ ] **T8 (P2, human: ~30min / CC: ~5min)** — timesheets (accueil) — Nombre de requêtes de l'accueil mesuré et épinglé
  - Surfaced by: Performance n°1 (constat 4.1) ; Test review, manque 7
  - Files: `apps/timesheets/home.py`, `tests/timesheets/test_home.py`
  - Verify: `pytest tests/timesheets/test_home.py -q`

Ces tâches sont reprises dans `tasks.md` (Spec Kit possède la liste ; ce tableau en donne l'origine) : T1 → T017, T019, T020, T026 ; T2 → T012, T017, T019 ; T3 → T006, T040 ; T4 → T010, T011, T034, T036 ; T5 → T032, T043, T049 ; T6 → T023 ; T7 → T020, T039, T040 ; T8 → T015.

### Unresolved decisions
Aucune : chaque choix de cette revue a une réponse (décisions automatiques autorisées).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=1 verdict=complete`), 1 unverified premises
- Architecture Review: 5 issues found
- Code Quality Review: 2 issues found
- Test Review: diagram produced, 9 gaps identified
- Performance Review: 1 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de `TODOS.md` ; aucune suite : chaque constat est traité dans le lot)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback started, no complete report within five minutes (stopped) ; outside coverage unavailable
- Parallelization: 1 lanes, 0 parallel / 10 sequential
- Lake Score: 0/3 = answers picking a 10/10 option / answers scored for Completeness (D3, D4 et D5 : l'option retenue vaut 9/10, la plus complète de chaque question)

Suppressed findings: none.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback: no complete report within five minutes) | — |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 17 issues, 0 critical gaps |
| Code Review | `/gstack-review` (inline) | Pre-landing diff against `main` `52d7761` | 3 | CLEAR | run 1 (`5fd7a89`): 0 issues; run 2 (`e884dc3`): 1 critical (field « Retirer » in a validated week gave a server error), fixed in `a54eeb1` with a regression test; run 3 (`a54eeb1`): 0 issues (0 critical, 0 informational); inline edge-case audits clean; codex not installed |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback started, then stopped by the five-minute timer without a complete report; no outside findings, no outside coverage claimed.
- **VERDICT:** Code Review CLEAR (run 3, `a54eeb1`) — Eng Review ISSUES OPEN as recorded at plan time (17 findings mapped to tasks T1–T8, every decision approved by authorized auto-decision)

NO UNRESOLVED DECISIONS
