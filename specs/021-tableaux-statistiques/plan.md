# Implementation Plan: Tableaux, statistiques et reprise des fichiers Excel

**Branch**: `f15-tableaux` (lot F15 ; dossier `specs/021-tableaux-statistiques/`) | **Date**: 2026-12-21 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/021-tableaux-statistiques/spec.md` (clarifiée : D-340 à D-344)

## Summary

Le lot ajoute une rubrique « Tableaux » au bureau, dans une app nouvelle `apps/tables` :

- cinq tableaux prêts à l'emploi (chantiers, interventions sans bon reçu, heures par mois, à facturer, entretiens à venir), avec filtres, tri, pages et export .xlsx ou CSV ;
- des statistiques pour la Direction (interventions par mois, délais, heures par personne, rentabilité des chantiers terminés), en graphiques SVG rendus par le serveur, lisibles sans couleur, chacun suivi du tableau de ses chiffres ;
- l'import des fichiers actuels du client (répertoire, chantiers, articles du dépôt), par la Direction : modèle, vérification avec les erreurs ligne par ligne, puis import tout ou rien.

L'app n'a aucun modèle ni aucune migration (D-345) : tout se calcule à la demande avec les fonctions des apps existantes, et l'import ne garde rien entre la vérification et l'import, pas même le fichier (D-346). Aucune dépendance nouvelle, aucune notification, aucune étape du serveur.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: aucune nouvelle. openpyxl (déjà là pour les exports) lit aussi les fichiers .xlsx de l'import ; le module `csv` de Python lit les CSV.

**Storage**: PostgreSQL 18, sans aucune migration (D-345). Le journal (`apps.core.audit.record`) garde une ligne par export et par import, des nombres seulement. Un verrou de transaction de PostgreSQL (`pg_advisory_xact_lock`) fait passer les imports l'un après l'autre.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère.

- Calculs : lignes de chaque tableau comparées à la fiche (mêmes fonctions), filtres, tri, pages ; statistiques sur un jeu fictif de douze mois (comptages, médianes, mois vides) ; géométrie des graphiques (valeurs écrites, zéro, négatifs).
- Lecture des fichiers : .xlsx et CSV (UTF-8 avec ou sans marque, Windows-1252, « ; » et « , »), titres tolérants, colonnes absentes ou inconnues, montants et dates à la manière suisse, archive abîmée ou trop grosse, fichier vide, trop de lignes, trop gros.
- Import : tout ou rien (une erreur, zéro création), lignes déjà présentes (D-343, D-344), doublons dans le fichier, jeton (absent, faux, expiré, autre compte, autre sorte, autre fichier), double import sous le verrou, stock de départ comme mouvement du dépôt.
- Droits : chaque adresse refusée au technicien (403, aucune donnée) ; statistiques et import refusés au Bureau ; colonne « Rentabilité » absente pour le Bureau à l'écran, dans l'export et comme clé de tri ; rubrique absente du menu du terrain.
- Exports : mêmes lignes et même ordre que l'écran, types de cellules, neutralisation des formules, limite de 10 000 lignes, journal sans contenu.
- Nombre de requêtes épinglé pour chaque tableau et pour les statistiques, quel que soit le nombre de lignes.

Playwright au bureau (1280 × 800) et au téléphone (375 × 812), avec axe. Aucun défilement horizontal de la page à 320 px, avec le pire cas fixe (un mot de 30 lettres dans un nom de chantier, un client et un article), en polices de la CI (image `fildeau-dev-cifonts`).

**Target Platform**: serveur Linux (image distroless) ; navigateurs de bureau et mobiles récents.

**Project Type**: application web serveur (rendu HTML ; HTMX seulement pour l'aperçu de l'import).

**Performance Goals**: chaque tableau et les statistiques en moins de 2 s avec 5 000 interventions et 500 chantiers fictifs (SC-007), en un nombre fixe de requêtes ; un import de 1 000 lignes en moins de 30 s (SC-004).

**Constraints**:

- CSP stricte : aucun script ni style en ligne ; graphiques en attributs SVG et classes seulement.
- Classes nouvelles préfixées `tbl-` ; `site.css` partagé, ajouts groupés sous ces classes ; aucune classe partagée renommée.
- Déploiement sans coupure (D-071) : rien à migrer.
- Aucune donnée réelle ni nom du client dans le dépôt, les tests, les modèles de fichiers ou les captures ; les fichiers d'essai sont fictifs.
- Un technicien n'atteint aucune adresse du lot (FR-002) ; le Bureau ne voit jamais la rentabilité ni le coût horaire (FR-004).

**Scale/Scope**: quelques centaines de chantiers, quelques milliers d'interventions par an, une vingtaine de personnes ; 12 adresses nouvelles ([contracts/routes.md](contracts/routes.md)) ; la rubrique « Tableaux » remplace sa page « bientôt » ; aucune autre page changée. Une lecture groupée s'ajoute au registre des heures des chantiers (lots F5 et F6), sans changer ce que la fiche affiche.

## Constitution Check

- **I. Produit vérifiable** : chaque histoire a son test indépendant ; les critères du lot (chaque vue remplace une colonne d'un fichier actuel, import avec erreurs sans aucune création, graphiques lisibles sans couleur et au lecteur d'écran, droits du technicien et du Bureau) sont des tests automatiques, sauf la correspondance des colonnes, validée par le client au premier usage (SC-001). ✅
- **II. Simplicité et réversibilité** : aucun modèle, aucune migration, aucun total stocké ; l'app se retire sans rien laisser dans la base, sauf les lignes du journal. ✅
- **III. Sécurité et confidentialité** :
  - chaque vue déclare sa politique ; colonnes filtrées selon le rôle avant l'affichage, le tri et l'export ;
  - fichiers importés : taille, lignes et archive contrôlées avant lecture ; rien n'est gardé ; erreurs sans contenu dans les journaux ;
  - exports neutralisés contre les formules ;
  - menaces TM-085 à TM-089. ✅
- **IV. Tests et CI** : tests d'abord pour les calculs, la lecture des fichiers, l'import tout ou rien et les droits ; négatifs pour chaque adresse ; pire cas fixe à 320 px ; Gitleaks, Bandit, ruff, recherche des noms réels et contrôles du socle avant le premier envoi. ✅
- **V. Chaîne de production** : aucune dépendance nouvelle ; une PR, fusion automatique après revue GStack et CodeQL lu (D-078). ✅
- **VI. Exploitation et données** :
  - l'import crée des fiches sur le dev partagé seulement quand le client l'utilise lui-même ; aucun agent n'importe ni ne lit ces fichiers ;
  - les fiches importées suivent les règles de leurs apps (journal, conservation) ;
  - aucune étape du serveur. ✅
- **VII. Responsabilité humaine** : décisions D-340 à D-349 « à valider au premier usage » ; la correspondance avec les colonnes des fichiers actuels se valide avec le client. ✅
- **VIII. Connaissances versionnées** : décisions, menaces, contrôles, look, backlog, architecture et `current.md` mis à jour, avec le relevé de la mise en ligne D-078 de la PR 62. ✅

Revu après la conception (Phase 1) : aucun écart ; la lecture groupée des heures garde une seule règle de calcul, vérifiée par un test d'équivalence.

## Design

### Couches (D-345, research.md R1)

- `apps/tables/columns.py` : `Column` et `Table` (colonnes déclarées une fois, filtrées selon le rôle, tri en Python, pages de 50 lignes), servis à l'écran et à l'export.
- `apps/tables/sources/` : une fonction par tableau, qui lit les données par les fonctions publiques des apps et rend des lignes typées (Decimal, minutes en entiers, dates), en un nombre fixe de requêtes.
- `apps/tables/stats.py` et `charts.py` : séries des statistiques, puis géométrie des graphiques.
- `apps/tables/imports/` : lecture des fichiers (`reading.py`), une sorte par module (`directory.py`, `worksites.py`, `articles.py` : colonnes, contrôle d'une ligne, existence, création), jeton et verrou (`flow.py`), modèles à télécharger (`templates.py`).
- `apps/tables/views.py`, `views_import.py`, `urls.py` ; gabarits `templates/tables/`.
- Personne n'importe `apps.tables` (`tests/test_boundaries.py`).

### Tableaux (US1 à US4 ; FR-001 à FR-013)

Sources, en un nombre fixe de requêtes (research.md R2) :

- **Chantiers** : `Worksite.objects.with_progress(today)` avec client, immeuble et responsable ; état, retard et prochaine fin par `states.py` ; une somme groupée des acomptes gardés, passée à `finance.balance` ; un comptage groupé des travaux « À facturer » ; heures par la lecture groupée nouvelle du registre (`hours.many`) ; rentabilité par `finance.profitability` et `finance.current_rate()`, pour la Direction seulement.
- **Sans bon reçu** : `interventions_visible_to(user)`, sans les annulées, avec un `NOT EXISTS` sur les pièces jointes « Bon de travail » gardées ; intervenants par une lecture des affectations.
- **Heures par mois** : `days.read` pour toutes les personnes suivies d'un coup, puis `rules.totals` et `Sheet.validation` par personne et par semaine du mois.
- **À facturer** : la requête de la page « À facturer » et `sites.provider().office(today)`.
- **Entretiens à venir** : `maintenance.display.rows` des entretiens actifs, gardés si la prochaine échéance tombe dans la période.

Lecture groupée des heures des chantiers (D-345) :

- `apps/worksites/hours.py` : `many(worksites, now) -> dict[int, WorksiteHours]` à côté de `of` ; le fournisseur vide rend `{}`.
- `apps/timesheets/sites.py` : `SiteHours.many`, mêmes règles que `worksite_hours`, calculées pour tous les chantiers d'un coup : lignes d'équipe des étapes gardées lues une fois, jours d'ouverture sur toute la période, carte (personne, jour) → chantiers qui la comptent ce jour-là (journées coupées à aujourd'hui et la veille de l'annulation), journées des personnes lues une fois (`days.read`), heures notées à part groupées par chantier et par personne.
- Test d'équivalence : pour des chantiers fictifs variés (équipes partagées le même jour, chantier annulé, étape retirée ou future, heures notées à part, chantier sans étape), `many` rend exactement ce que rend `of` pour chacun.

- Filtres : un formulaire GET par tableau ; valeur inconnue ignorée ; colonnes et filtres `direction` absents pour le Bureau.
- Tri : paramètres `tri` (clé de colonne) et `ordre` (`asc`, `desc`) ; clé inconnue ou interdite au rôle : ordre par défaut du tableau ; tri stable, valeurs vides en dernier ; l'en-tête porte `aria-sort`.
- Pages : 50 lignes, numéro dans l'adresse, nombre total de lignes filtrées écrit au-dessus du tableau.
- Export : `tables:export` refait la même lecture (filtres et tri de l'adresse), toutes les pages, puis `apps.exports.spreadsheet.xlsx_bytes` ou `csv_bytes` et `filename` ; textes passés par `neutralize` ; plus de 10 000 lignes : retour à la page avec un message ; `audit.record("export.table", …)` avec le tableau, le format, les filtres et le nombre de lignes.
- Aucune modification dans les tableaux : chaque ligne mène à sa fiche (FR-013).

### Statistiques (US5 ; FR-014 à FR-017 ; D-342, D-347)

- `stats.py` : période (douze derniers mois civils ou année civile, heure suisse), comptages groupés par mois, dates lues en une requête par série et médianes en Python, heures par personne et rentabilité par les mêmes fonctions que les tableaux.
- `charts.py` : barres (verticales par mois, horizontales par personne et par chantier), échelle arrondie, valeurs écrites, zéro marqué, négatifs de l'autre côté de l'axe ; aucun calcul dans le gabarit.
- Gabarit : SVG avec `role="img"`, `<title>` et `<desc>`, motif de hachures dans `<defs>` pour la seconde série, légende ; tableau des chiffres visible juste après ; tuiles de chiffres du mois en tête, comme la maquette 03.

### Import (US6 ; FR-018 à FR-026 ; D-340, D-343, D-344, D-346, D-349)

- `reading.py` : taille et extension contrôlées d'abord ; .xlsx contrôlé comme archive, puis lu par openpyxl (`read_only=True`, `data_only=True`, première feuille) ; CSV décodé (UTF-8 avec ou sans marque, sinon Windows-1252), séparateur pris sur la ligne des titres ; lignes vides ignorées ; au plus 5 000 lignes de données.
- Sortes : chacune déclare ses colonnes (obligatoires ou non, titres admis), contrôle une ligne (valeurs nettoyées, montants et quantités par les fonctions de saisie existantes, dates suisses), dit si la fiche existe déjà (D-344) et la crée.
- Vérification : toutes les lignes contrôlées, doublons dans le fichier repérés, existence vérifiée par lots (une requête par sorte de clé, jamais une par ligne) ; aperçu : nombres « à créer » et « déjà présentes », erreurs (au plus 200 montrées, avec leur total) ; jeton signé seulement sans erreur.
- Import : jeton vérifié, fichier relu et revérifié, puis dans une transaction : verrou `pg_advisory_xact_lock` propre à l'import, existence revérifiée sous le verrou, créations par les fonctions des apps, journal `import.done` (sorte et nombres) ; une erreur, et rien n'est créé.
- Articles : le stock de départ entre comme un mouvement du dépôt, par la fonction du dépôt, pour que le stock reste la somme des mouvements (FR-023).

### Écrans

- Rubrique « Tableaux » : elle existe déjà dans le menu du bureau en page « bientôt » (`soon:tableaux`) ; le lot la remplace, comme le lot F12 l'a fait pour la sienne (research.md R3). Le menu garde ses 11 liens au Bureau et 12 à la Direction ; jamais au terrain.
- Onglets en tête de la rubrique : Chantiers, Sans bon reçu, Heures par mois, À facturer, Entretiens à venir ; pour la Direction aussi Statistiques et Import.
- Tableaux au style « Noir Premium » des listes existantes ; au téléphone, le tableau défile dans son cadre, jamais la page.
- Statistiques : cartes et tuiles de la maquette 03 ; graphiques dans des cartes.
- Import : trois sortes en cartes, chacune avec ses deux modèles (.xlsx, CSV) et ses limites ; aperçu en dessous ; erreurs dans un tableau (ligne, colonne, raison), chaque raison liée à sa ligne pour le lecteur d'écran.

### Droits et menaces (TM-085 à TM-089)

- TM-085, divulgation au Bureau ou au terrain : politiques `office` et `direction` sur chaque vue ; colonnes `direction` retirées avant le tri, l'affichage et l'export ; rubrique absente du menu du terrain ; tests de refus et de fuite (pages, fichiers, paramètres de tri).
- TM-086, formules dans les exports : `neutralize` sur chaque texte ; tests avec des valeurs fictives qui commencent par « = », « + », « - », « @ ».
- TM-087, fichier piégé à l'import : taille, extension, archive et nombre de lignes contrôlés avant lecture ; valeurs XML lues par expat avec ses protections ; aucun contenu dans les messages du journal du serveur.
- TM-088, import partiel, double ou par un autre : transaction unique, verrou, jeton lié au compte, à la sorte et à l'empreinte ; Direction seulement.
- TM-089, contenu des fichiers gardé ou montré : rien n'est enregistré ; journal en nombres seulement ; aperçu servi seulement à qui a envoyé le fichier.

## Project Structure

### Documentation (this feature)

```text
specs/021-tableaux-statistiques/
├── spec.md              spécification clarifiée (D-340 à D-344)
├── plan.md              ce fichier
├── research.md          choix techniques (D-345 à D-349)
├── data-model.md        lignes des tableaux, séries, colonnes des imports
├── quickstart.md        vérification locale
├── contracts/routes.md  adresses
├── checklists/          qualité de la spécification
└── tasks.md             tâches (/speckit-tasks)
```

### Source Code (repository root)

```text
apps/tables/                     nouvelle app, sans modèle ni migration
├── apps.py                      TablesConfig
├── columns.py                   Column, Table : colonnes selon le rôle, tri, pages
├── sources/                     worksites.py, no_order.py, hours.py, to_invoice.py, maintenance.py
├── exporting.py                 lignes → xlsx_bytes / csv_bytes, limite, journal export.table
├── stats.py, charts.py          séries par mois, médianes ; géométrie des barres
├── imports/
│   ├── reading.py               contrôles du fichier, .xlsx et CSV → titres et lignes
│   ├── values.py                textes, montants, quantités, dates, titres comparés
│   ├── directory.py, worksites.py, articles.py   sortes : colonnes, contrôle, existence, création
│   ├── flow.py                  vérification, import à blanc, jeton, verrou, journal import.done
│   └── templates.py             modèles .xlsx et CSV à télécharger
├── forms.py                     filtres des tableaux, envoi d'un fichier
├── views.py, views_import.py, urls.py
└── templates/tables/            base.html (onglets), table.html, _table.html, stats.html,
                                 _chart.html, import.html, _preview.html
apps/worksites/hours.py          many() à côté de of()
apps/timesheets/sites.py         SiteHours.many (même règle que worksite_hours, groupée)
apps/core/sections.py            SOON["tableaux"] retiré ; onglets, noms et préfixes de la rubrique ; QUICK
apps/core/urls_soon.py           /tableaux/ retiré (servi par apps.tables)
apps/core/templates/base.html    lien du menu vers tables:index
apps/core/static/core/site.css   classes tbl- (tableaux, graphiques, aperçu)
config/settings.py, config/urls.py   apps.tables avant notifications ; /tableaux/ inclus
tests/tables/                    test_columns.py, test_sources.py, test_exports.py, test_stats.py,
                                 test_charts.py, test_reading.py, test_import_*.py, test_access.py,
                                 test_queries.py ; fixtures/ (fichiers fictifs)
tests/worksites/, tests/timesheets/   many() égal à of() ; nombre de requêtes de many()
tests/core/test_shell.py, test_coming_soon.py, tests/interventions/test_home_phone.py
                                 lien « Tableaux » vers tables:index (nombre de liens inchangé)
tests/test_boundaries.py         clé tables ; apps.tables interdit aux autres apps
tests/e2e/test_tables.py         bureau et téléphone, 320 px, axe
```

## Rollout

- **Migration** : aucune.
- **Données** : aucune reprise par un agent ; le client importe lui-même ses fichiers quand il le veut, depuis la page d'import (Direction).
- **Serveur** : aucune étape (aucun minuteur, aucun réglage, aucun crochet nouveau de `purge_expired`).
- **Préproduction** : rien de plus ; les données fictives des lots précédents suffisent aux tableaux et aux statistiques.

## Complexity Tracking

Aucun écart à la constitution.
