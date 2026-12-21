# Implementation Plan: Tableaux, statistiques et reprise des fichiers Excel

**Branch**: `f15-tableaux` (lot F15 ; dossier `specs/021-tableaux-statistiques/`) | **Date**: 2026-12-21 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/021-tableaux-statistiques/spec.md` (clarifiée : D-340 à D-344)

## Summary

Le lot ajoute une rubrique « Tableaux » au bureau, dans une app nouvelle `apps/tables` :

- cinq tableaux prêts à l'emploi (chantiers, interventions sans bon reçu, heures par mois, à facturer, entretiens à venir), avec filtres, tri, pages et export .xlsx ou CSV ;
- des statistiques pour la Direction (interventions par mois, délais, heures par personne, rentabilité des chantiers terminés), en graphiques SVG rendus par le serveur, lisibles sans couleur, chacun suivi du tableau de ses chiffres ;
- l'import des fichiers actuels du client (répertoire, chantiers, articles du dépôt), par la Direction : modèle, vérification avec les erreurs ligne par ligne, puis import tout ou rien.

L'app n'a aucun modèle ni aucune migration (D-345) : tout se calcule à la demande avec les fonctions des apps existantes, et l'import ne garde rien entre la vérification et l'import, pas même le fichier (D-346). Aucune notification ni étape du serveur ; une seule dépendance change de rôle : defusedxml, déjà verrouillé pour les outils de dev, devient une dépendance de l'application (revue technique R3).

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: openpyxl (déjà là pour les exports) lit aussi les fichiers .xlsx de l'import, avec defusedxml (déjà dans `uv.lock`, jusqu'ici outil de dev seulement) devenu dépendance de l'application pour que les essais et l'image lisent le XML de la même façon (revue technique R3) ; le module `csv` de Python lit les CSV.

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

**Performance Goals**: chaque tableau et les statistiques en moins de 2 s avec 5 000 interventions et 500 chantiers fictifs (SC-007), en un nombre fixe de requêtes ; un import de 1 000 lignes en moins de 30 s (SC-004) ; pire cas mesuré dans le kit : 5 000 lignes de chaque sorte, « Vérifier » et « Importer » chacun sous 60 s, sinon la limite de D-341 baisse (revue technique R4) ; mesuré (T039) : au plus 47,8 s par requête dans les conditions du service, D-341 gardée (R4).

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
- **V. Chaîne de production** : defusedxml passe des outils de dev à l'application (déjà verrouillé et scanné, revue technique R3) ; une PR, fusion automatique après revue GStack et CodeQL lu (D-078). ✅
- **VI. Exploitation et données** :
  - l'import crée des fiches sur le dev partagé seulement quand le client l'utilise lui-même ; aucun agent n'importe ni ne lit ces fichiers ;
  - les fiches importées suivent les règles de leurs apps (journal, conservation) ;
  - aucune étape du serveur. ✅
- **VII. Responsabilité humaine** : décisions D-340 à D-349 « à valider au premier usage » ; la correspondance avec les colonnes des fichiers actuels se valide avec le client. ✅
- **VIII. Connaissances versionnées** : décisions, menaces, contrôles, look, backlog, architecture et `current.md` mis à jour, avec le relevé de la mise en ligne D-078 de la PR 62. ✅

Revu après la conception (Phase 1) : aucun écart ; la lecture groupée des heures garde une seule règle de calcul : `of` passe par `many` (revue technique R5).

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
- **À facturer** : une fonction publique des interventions, sortie de la vue `to_invoice` et servie à la page comme au tableau (revue technique R6), et `sites.provider().office(today)`.
- **Entretiens à venir** : `maintenance.display.rows` des entretiens actifs, gardés si la prochaine échéance tombe dans la période.

Lecture groupée des heures des chantiers (D-345) :

- `apps/worksites/hours.py` : `many(worksites, now) -> dict[int, WorksiteHours]` à côté de `of` ; le fournisseur vide rend `{}`.
- `apps/timesheets/sites.py` : `SiteHours.many`, seule implémentation de la règle (revue technique R5 : `of(w)` rend `many([w])[w.pk]` ; `worksite_hours` et ses aides par chantier sont retirés), calculée pour tous les chantiers d'un coup : lignes d'équipe des étapes gardées lues une fois, jours d'ouverture sur toute la période, carte (personne, jour) → chantiers qui la comptent ce jour-là (journées coupées à aujourd'hui et la veille de l'annulation), journées des personnes lues une fois (`days.read`), heures notées à part groupées par chantier et par personne.
- Essais : les essais actuels des heures (lots F6 et F7) gardent leurs assertions (revue technique R8) ; essai nouveau sur des chantiers fictifs variés (équipes partagées le même jour, chantier annulé, étape retirée ou future, heures notées à part, chantier sans étape), avec des valeurs attendues écrites à la main ; nombre de requêtes de `many` épinglé.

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

- `uploads.py` et `reading.py` : fichier reçu en mémoire seulement, envoi arrêté au-delà de 5 Mo pendant la réception, sans fichier temporaire, CSRF gardé (revue technique R1) ; extension contrôlée ; .xlsx contrôlé comme archive, puis lu par openpyxl (`read_only=True`, `data_only=True`, première feuille) ; CSV décodé (UTF-8 avec ou sans marque, sinon Windows-1252), séparateur pris sur la ligne des titres ; lignes vides ignorées, lecture arrêtée après 1 000 lignes vides de suite, dit dans l'aperçu (R7) ; au plus 5 000 lignes de données ; toute erreur de lecture (archive, XML, cellule trop longue) devient un message en français, jamais une erreur 500.
- Sortes : chacune déclare ses colonnes (obligatoires ou non, titres admis), contrôle une ligne (valeurs nettoyées, montants et quantités par les fonctions de saisie existantes, dates suisses), dit si la fiche existe déjà (D-344) et la crée.
- Vérification : toutes les lignes contrôlées, doublons dans le fichier repérés, existence vérifiée par lots (une requête par sorte de clé, jamais une par ligne) ; import à blanc, chaque ligne dans un point de reprise annulé aussitôt (revue technique R2) ; aperçu : nombres « à créer » et « déjà présentes », erreurs (au plus 200 montrées, avec leur total) ; jeton signé seulement sans erreur.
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
- TM-087, fichier piégé à l'import : taille, extension, archive et nombre de lignes contrôlés avant lecture ; XML des .xlsx lu par defusedxml, dans les essais comme dans l'image (revue technique R3) ; lecture arrêtée après 1 000 lignes vides de suite ; aucun contenu dans les messages du journal du serveur.
- TM-088, import partiel, double ou par un autre : transaction unique, verrou, jeton lié au compte, à la sorte et à l'empreinte ; Direction seulement.
- TM-089, contenu des fichiers gardé ou montré : rien n'est enregistré, pas même un fichier temporaire : réception en mémoire seulement (revue technique R1) ; journal en nombres seulement ; aperçu servi seulement à qui a envoyé le fichier.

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
│   ├── uploads.py               envoi reçu en mémoire, arrêté au-delà de 5 Mo (revue R1)
│   ├── reading.py               contrôles du fichier, .xlsx et CSV → titres et lignes
│   ├── values.py                textes, montants, quantités, dates, titres comparés
│   ├── directory.py, worksites.py, articles.py   sortes : colonnes, contrôle, existence, création
│   ├── flow.py                  vérification, import à blanc, jeton, verrou, journal import.done
│   └── templates.py             modèles .xlsx et CSV à télécharger
├── forms.py                     filtres des tableaux, envoi d'un fichier
├── views.py, views_import.py, urls.py
└── templates/tables/            base.html (onglets), table.html, _table.html, stats.html,
                                 _chart.html, import.html, _preview.html
apps/worksites/hours.py          many() ; of() passe par many() (revue R5)
apps/timesheets/sites.py         SiteHours.many, seule règle ; worksite_hours retiré (revue R5)
apps/interventions/billing.py    lignes « À facturer », fonction publique de la page et du tableau (revue R6)
pyproject.toml, uv.lock          defusedxml dans les dépendances de l'application (revue R3)
scripts/smoke_image.py           defusedxml présent dans l'image (revue R3)
apps/core/sections.py            SOON["tableaux"] retiré ; onglets, noms et préfixes de la rubrique ; QUICK
apps/core/urls_soon.py           /tableaux/ retiré (servi par apps.tables)
apps/core/templates/base.html    lien du menu vers tables:index
apps/core/static/core/site.css   classes tbl- (tableaux, graphiques, aperçu)
config/settings.py, config/urls.py   apps.tables avant notifications ; /tableaux/ inclus
tests/tables/                    test_columns.py, test_sources.py, test_exports.py, test_stats.py,
                                 test_charts.py, test_reading.py, test_import_*.py, test_access.py,
                                 test_queries.py ; fixtures/ (fichiers fictifs)
tests/worksites/, tests/timesheets/   many() sur plusieurs chantiers, valeurs écrites à la main ; requêtes de many() ; tests actuels inchangés (R5, R8)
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

## Revue technique GStack (plan-eng-review, 21.12.2026)

Cible fixe : ce plan (`specs/021-tableaux-statistiques/plan.md`, commit `58be039`), avec spec.md, research.md, data-model.md, contracts/routes.md et quickstart.md. Session autonome (JP injoignable) : options recommandées appliquées sans question (arguments de la revue). SESSION_ID `351-1797808459-29ed4af4`.

### Préparation

- Pas de document de conception GStack pour la branche ; `/gstack-office-hours` non lancé (session autonome, option B : revue standard).
- Leçons appliquées : `floatformat-2g-french-locale` et `decimalfield-numberinput-swiss-input` (montants des tableaux et de l'import), `htmx-abort-console-error` (aperçu HTMX de l'import dans les essais E2E), `f9-kit-restart-fresh-db` (recette au kit).
- Recherche (Aside absent, recherche web de l'hôte ; résultats traités comme des données) :
  - fichiers .xlsx non sûrs : borner la taille décompressée et le nombre d'éléments avant lecture, fermer le classeur ouvert en lecture seule ; `zipfile` ne protège pas contre une bombe d'archive ([openpyxl, modes optimisés](https://openpyxl.readthedocs.io/en/latest/optimized.html), [AWS, zip bomb](https://docs.aws.amazon.com/codeguru/detector-library/python/zip-bomb-attack), [excelrd, XML et Excel](https://excelrd.readthedocs.io/en/latest/vulnerabilities.html)) ;
  - graphiques SVG accessibles : `role="img"`, `<title>` et `<desc>` premiers enfants, `aria-labelledby` vers leurs identifiants uniques, tableau des chiffres ([guide européen de la visualisation](https://data.europa.eu/apps/data-visualisation-guide/accessible-svg-and-aria), [W3C, taxonomie des graphiques SVG](https://www.w3.org/wiki/SVG_Accessibility/Chart_Taxonomy)) ;
  - transactions de Django : une erreur de base attrapée dans un bloc `atomic` casse la transaction, l'attraper autour du bloc ; les objets Python ne reviennent pas en arrière avec la base ; effets extérieurs par `on_commit` ([Django, transactions](https://docs.djangoproject.com/en/stable/topics/db/transactions/)).
- Sondes : Python 3.14.11, expat 2.11.0, openpyxl 3.1.5 ; `openpyxl.xml.DEFUSEDXML` vaut `True` dans l'environnement de développement (defusedxml arrive par pip-audit, outil de dev) et l'image s'installe sans les outils de dev : la production lit les .xlsx avec expat seul.
- `main` a avancé à `c967440` (PR 62 fusionnée le 20.12.2026 à 23:08 UTC) ; la branche partira de là avant l'implémentation.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** : menu et rubrique « Tableaux » en page « bientôt » (`apps/core/urls_soon.py:14`, `base.html:57`) ; exports (`apps/exports/spreadsheet.py` : `xlsx_bytes`, `csv_bytes`, `neutralize`, `filename`) ; calculs du suivi financier (`apps/worksites/finance.py:66`, `:104`) ; liste des chantiers sans N+1 (`sheets.rows`, `Worksite.objects.with_progress`) ; « À facturer » (`apps/interventions/views_billing.py:57`) ; entretiens (`apps/maintenance/display.py:97`) ; heures (`apps/timesheets/days.py:204`) ; créations du répertoire, des chantiers et du dépôt (`apps/directory/services.py:79-124`, `apps/worksites/services.py:130`, `apps/stock/services.py:396`) ; pages Django (`PAGE_SIZE = 50`).

**Changements minimaux** : tout ce que le plan ajoute sert une exigence de la spécification ; la lecture groupée des heures est la seule retouche d'une app existante qui ne soit pas un branchement, et SC-007 l'exige (le calcul actuel coûte plusieurs requêtes par chantier, `apps/timesheets/sites.py:103-137`).

**Complexité** [estimé, depuis l'arborescence du plan] : environ 31 fichiers nouveaux dans `apps/tables` (24 modules Python, 7 gabarits), 8 fichiers existants retouchés, une quinzaine de fichiers de tests ; classes nouvelles : `Column`, `Table`, trois sortes d'import, `SiteHours.many`. Le seuil (8 fichiers, 2 classes) est dépassé : question de structure en B.

**Réalité** :

| Prémisse | Affirmation | Preuve | Verdict |
|---|---|---|---|
| Rubrique | « Tableaux » existe en page « bientôt » | `apps/core/urls_soon.py:14` | vrai |
| Menu | 11 liens au Bureau, 12 à la Direction | `tests/core/test_shell.py:49-72` (relevé de l'agent) | vrai |
| Heures | calculées un chantier à la fois | `apps/timesheets/sites.py:103-137` | vrai |
| Démarrer | aucun champ durable du premier départ | `apps/interventions/fieldwork.py:212-215, 329, 519-523` (relevé de l'agent) | vrai |
| Terminée | seulement au journal `intervention.status` | `fieldwork.py:209`, `services.py:452`, `billing.py:245` | vrai |
| openpyxl | déjà une dépendance | `pyproject.toml:15` | vrai |
| CSV | UTF-8 avec marque, « ; » | `apps/exports/spreadsheet.py:76-83` (relevé de l'agent) | vrai |
| CSP | `style-src 'self'`, aucun attribut `style` | `apps/core/middleware.py:1-21` (relevé de l'agent) | vrai |
| Dépôt | `create_article` crée le mouvement de départ | `apps/stock/services.py:396-429` (relevé de l'agent) | vrai |
| Répertoire | `find_or_create_requester` complète un client trouvé | `apps/directory/services.py:85-86` | vrai |
| Compteur | `allocate_number` verrouille la ligne de l'année | `apps/worksites/services.py:59-68` | vrai |
| XML | l'image lit les .xlsx sans defusedxml | `Dockerfile:19` (`uv sync --locked --no-dev`) ; defusedxml vient seulement de `py-serializable` (outil de dev, `uv.lock:362`) ; sonde : expat 2.11.0 | vrai (constat S3) |
| Envois | un envoi de plus de 2,5 Mo s'écrit dans `/tmp`, sur le disque | `deploy/compose.yaml:74-78` | vrai (constat S1) |
| Notifications | créer un article n'envoie aucune alerte | `apps/stock/services.py:208-216` (alerte seulement pour une prise ou un inventaire) | vrai |
| Serveur | gunicorn gthread, `--timeout 60`, `--graceful-timeout 120` | `Dockerfile:92-94` | vrai (constat S4) |
| Excel suisse | relit un CSV « ; » en UTF-8 avec marque | `research.md:121` ; export déjà en service (`apps/exports/spreadsheet.py`), aucune preuve dans le dépôt | non vérifié |

```text
REALITY: premise-table finding unverified=1 (lecture du CSV par l'Excel suisse) specs/021-tableaux-statistiques/research.md:121
REALITY: already-done pass git log origin/main --since=2026-12-20 sur apps/tables, sections.py, hours.py, sites.py, urls_soon.py : rien ; apps/tables absent de origin/main (c967440)
REALITY: surface-check pass routes citées présentes (soon:tableaux apps/core/urls_soon.py:14, billing:to_invoice apps/interventions/urls_billing.py:10) ; commandes seed_* et purge_expired présentes (apps/*/management/commands/)
REALITY: binding-decisions pass gstack-decision-search --scope branch : aucune ; décisions D-340 à D-349 respectées docs/project/decisions.md:478-487
REALITY: numbers finding limites 5 Mo, 5 000 et 10 000 lignes, 2 h, 200 erreurs, 200 éléments, 50 Mo [estimé] ; 11 et 12 liens [measured: tests/core/test_shell.py:49-72] ; SC-007 et SC-004 [re-measure before gate] research.md R5
REALITY: deferred-asks pass aucun ticket lié ; backlog F15 couvert (vues, filtres, tri, export, statistiques, import) docs/plans/backlog.md:353
REALITY: pr-count pass pas de .gstack/ship-policy.json : une PR pour le lot specs/021-tableaux-statistiques/plan.md:62
```

**B. Structure** : seuil de complexité dépassé ; aucune coupe de fonctionnalité proposée (aucun dommage concret ne la justifie) ; question de structure D1 (registre ci-dessous).

Enregistrement du périmètre : feature answers: aucune coupe proposée ; structure: A (Original arrangement), auto-décision par la préférence enregistrée `plan-eng-review-structure` = AUTO_DECIDE ; accepted scope: plan tel qu'écrit (US1 à US6, 12 adresses, app `tables` sans modèle ni migration) ; pending remedies: R1 à R8 (tranchés dans le registre).

**C. Constats du Scope Challenge**

1. [CRITICAL] (confidence: 9/10) deploy/compose.yaml:74-75 — « Fichiers temporaires (envois de plus de 2,5 Mo, …) : sur le disque » : avec les réglages par défaut de Django (aucun `FILE_UPLOAD_*` dans `config/`), un fichier d'import de 2,5 à 5 Mo (D-341) s'écrit dans `/tmp`, volume sur le disque, pendant la requête, et y reste si le processus est tué ; FR-024 interdit tout enregistrement du fichier. → R1.
2. [INFORMATIONAL] (confidence: 8/10) Dockerfile:19 — `uv sync --locked --no-dev --no-install-project` : defusedxml n'arrive que par `py-serializable` (outil de dev, `uv.lock:362`) ; les tests lisent le XML des .xlsx avec defusedxml (sonde : `openpyxl.xml.DEFUSEDXML` vaut True), l'image avec expat seul : un fichier piégé peut donner un message propre en test et une erreur 500 en production. → R3.
3. [INFORMATIONAL] (confidence: 7/10) research.md:57 — « chaque ligne dans son point de reprise, puis la transaction est toujours annulée » : les points de reprise relâchés gardent leurs verrous jusqu'à la fin (`apps/worksites/services.py:65`, compteur des chantiers ; `apps/stock/services.py:402`, famille d'articles) ; une création à la main attend la fin de la vérification, et plus de 64 sous-transactions qui écrivent débordent le cache de PostgreSQL. → R2.
4. [INFORMATIONAL] (confidence: 6/10) Dockerfile:94 — `"--timeout", "60", "--graceful-timeout", "120"` : SC-004 (spec.md:190) mesure 1 000 lignes, D-341 en admet 5 000 ; pire cas non mesuré ; un déploiement automatique (D-078, à toute heure) attend au plus 120 s les requêtes en cours. → R4.

Dispositions : 1 accepté (R1, D2) ; 2 accepté (R3, D4) ; 3 accepté (R2, D3) ; 4 accepté (R4, D5). Résultat du Scope Challenge : scope accepted as-is.

### 1. Architecture

- Frontières : `apps.tables` lit les apps par leurs fonctions publiques ; personne ne l'importe (`tests/test_boundaries.py`) ; aucune surface appelée par une autre app, sauf la lecture groupée des heures (`hours.many`).
- Flux :

```text
GET tableau ─► politique office ─► filtres (GET) ─► source (requêtes fixes) ─► Table : colonnes du rôle ─► tri ─► page ─► gabarit
GET export  ─► même lecture, toutes les pages ─► > 10 000 lignes ? message : xlsx_bytes / csv_bytes ─► journal export.table
POST vérifier ─► politique direction ─► envoi en mémoire ≤ 5 Mo (R1) ─► lecture (archive, lignes, R7) ─► contrôle des lignes
              ─► doublons du fichier ─► existence par lots ─► import à blanc, chaque ligne annulée aussitôt (R2) ─► aperçu (+ jeton si 0 erreur)
POST importer ─► jeton (signature, 2 h, compte, sorte, empreinte) ─► relecture ─► transaction + pg_advisory_xact_lock
              ─► existence revérifiée ─► créations par les apps ─► journal import.done ─► redirection ─► résumé
```

- Une panne réaliste par chemin nouveau : page lente avec beaucoup de données (requêtes épinglées, SC-007) ; export trop gros (message, 10 000 lignes) ; déploiement pendant un import (annulation complète, rien de créé ; R4 borne la durée) ; chantier créé à la main pendant un import de chantiers (attend la fin de l'import : verrou du compteur, voulu pour des numéros sans trou ; à dire dans l'aperçu de l'import des chantiers) ; mois sans données (barres à zéro, tableau vide écrit).
- Distribution : aucun artefact nouveau ; même image ; R3 ajoute defusedxml à l'image.
- Deux formes (seule surface publique nouvelle : `hours.many`) : forme 1 (plan) `many` à côté de `of`, deux implémentations tenues égales par un test ; forme 2 `many` seule implémentation, `of(w)` rend `many([w])[w.pk]`. Choix : forme 2 (R5) : la même interface cache toute la règle, une seule fois.
- Signaux d'alerte : n° 6 « deux façons de faire une chose » : heures (A1, R5) et « À facturer » (A2, R6) ; n° 8 « liste tenue à la main » : les modèles à télécharger se déduisent des colonnes déclarées par chaque sorte (exigence de réalisation), les onglets de `sections.TABS` ; autres signaux : aucun.

Constats :

1. [INFORMATIONAL] (confidence: 8/10) plan.md:95-97 — `many` ajoute une seconde copie de la règle des heures de `worksite_hours` (`apps/timesheets/sites.py:103`) et de `SiteHours.of` (`:143`), gardée égale par un seul test : une correction future faite d'un côté ferait diverger la fiche et le tableau. → R5.
2. [INFORMATIONAL] (confidence: 8/10) plan.md:90 — « la requête de la page « À facturer » » : elle est écrite dans la vue `to_invoice` (`apps/interventions/views_billing.py:57-63`) ; la source du tableau la recopierait. → R6.

Dispositions : 1 accepté (R5, D6) ; 2 accepté (R6, D7).

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 6/10) plan.md:113 — « lignes vides ignorées » sans borne : une feuille mise en forme sur des milliers de lignes vides (fréquent dans Excel) ou une feuille piégée se lit en entier avant d'être ignorée. → R7.
2. [INFORMATIONAL] (confidence: 8/10) plan.md:28 — les essais de lecture citent l'archive abîmée, mais ni la limite de taille d'une cellule du module `csv` (131 072 caractères, `_csv.Error`) ni la variété des erreurs d'openpyxl (archive invalide, partie absente, XML invalide, valeur invalide) : chaque erreur de lecture devient un message en français, jamais une erreur 500, et le journal du serveur garde la classe de l'erreur seulement. Preuve exigée d'un comportement déjà approuvé (fichier refusé avec un message) : aucune question.

Réutilisation : `apps/exports/spreadsheet` et les fonctions de saisie suisse existantes (aucune nouvelle). Prior learning applied: decimalfield-numberinput-swiss-input (confidence 9/10, from 2026-12-19) ; Prior learning applied: floatformat-2g-french-locale (confidence 9/10, from 2026-12-19) ; Prior learning applied: htmx-abort-console-error (confidence 9/10, from 2026-12-19), pour les essais E2E de l'aperçu.

Dispositions : 1 accepté (R7, D8) ; 2 accepté comme preuve exigée.

### 3. Tests

Cadre : pytest + pytest-django (`manage.py`, `pyproject.toml`), Playwright pour l'E2E. Tout le code est futur : chaque branche ci-dessous est un essai prévu.

```text
CHEMINS DE CODE (prévus)                                 PARCOURS
[+] apps/tables/columns.py                               [+] Bureau : tableau, filtre, tri, page, export
  ├── [GAP] colonnes du rôle (Bureau sans rentabilité)     ├── [GAP] [→E2E] (browser) parcours complet, 1280 et 375
  ├── [GAP] tri : clé inconnue ou interdite, vides en fin  ├── [GAP] export identique à l'écran (lignes, ordre)
  └── [GAP] pages, total filtré                            └── [GAP] 320 px sans défilement de la page
[+] apps/tables/sources/*                                [+] Direction : statistiques
  ├── [GAP] lignes = fiche (mêmes fonctions)               ├── [GAP] [→E2E] (browser) axe, lecture sans couleur
  └── [GAP] requêtes épinglées, 500 chantiers               └── [GAP] mois vides, négatifs
[+] apps/timesheets/sites.py SiteHours.many (R5)         [+] Direction : import
  ├── [GAP] valeurs écrites à la main, cas partagés        ├── [GAP] [→E2E] (browser) vérifier, corriger, importer
  └── [★★★ TESTÉ] tests actuels de la fiche (R8)            ├── [GAP] double clic, second onglet, jeton périmé
[+] apps/tables/imports/reading.py                         ├── [GAP] sans JavaScript : choisir de nouveau le fichier
  ├── [GAP] envoi en mémoire, 5,1 Mo refusé (R1)           └── [GAP] fichier de 2,5 à 5 Mo : rien sur le disque (R1)
  ├── [GAP] .xlsx piégé, abîmé, chiffré ; CSV 131 072 (R3)
  └── [GAP] arrêt après 1 000 lignes vides (R7)          [+] Technicien
[+] apps/tables/imports/flow.py                            └── [GAP] 403 sur chaque adresse, rien au menu
  ├── [GAP] tout ou rien ; déjà présentes ; doublons
  ├── [GAP] verrou rendu entre deux lignes (R2)
  └── [GAP] import concurrent sous le verrou
[+] apps/interventions « À facturer » (R6)
  └── [★★★ TESTÉ] tests actuels de la page (R8)

COVERAGE: 2/24 chemins testés (code existant seulement) | QUALITY: ★★★:2 | GAPS: 22 (4 E2E navigateur)
Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval
```

Règle de non-régression : R5 et R6 touchent du code en service (heures des chantiers ; page « À facturer ») ; contrat tranché en R8. Aucun appel à un modèle de langue : pas d'évaluation. Essais rendus inutiles : le test d'équivalence `many`/`of` du plan (remplacé par R5).

Dispositions : R8 accepté (D9) ; preuves exigées des décisions R1 à R7 ajoutées aux essais (cartes de valeur dans le plan d'essai GStack).

### 4. Performance

- Requêtes : fixes par tableau (épinglées) ; heures par la lecture groupée ; statistiques sur le journal par les index existants (`object_type, object_id, at` et `at`, `apps/core/models.py`) : aucune migration.
- Mémoire : lignes filtrées triées en Python (au plus quelques milliers) ; export plafonné à 10 000 lignes ; fichier d'import de 5 Mo au plus en mémoire (R1), vérifications de la Direction seulement.
- Chemin lent : l'import, mesuré en R4 ; échelle inconnue avant la mesure.
- Cache : aucun besoin.

Dispositions : R4 accepté (D5) ; aucun autre constat.

### Avis extérieur (outside voice)

codex n'est pas installé (`CODEX_MODE: not_installed`) ; repli natif : agent Plan de l'hôte, en lecture seule, avec le plan, les décisions R0 à R8 et une minuterie de cinq minutes. La minuterie a fini avant tout rapport ; l'agent a été arrêté (TaskStop réussi). Aucun constat extérieur, aucune couverture extérieure revendiquée ; enregistré comme `codex-plan-review`, `status: unavailable`.

Outside voice unavailable: codex not installed, native Plan fallback gave no complete report within five minutes (stopped). Fix: install the codex CLI for an external outside voice, or give the native fallback a shorter bounded input. Continuing to planning decisions and Approval readiness. (OUTSIDE_VOICE_UNAVAILABLE)

## Decision ledger

### R0: Structure des fichiers d'apps/tables
Finding: complexité (Step 0 A), environ 31 fichiers nouveaux et 8 retouchés ; reviewer plan-eng-review
Plan baseline: arborescence proposée, plan.md:153-185
Runtime evidence: inconnu (code futur)
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| R0 arrangement | 24 modules Python et 7 gabarits (plan.md:153-185) | inchangé | 15 modules : `sources.py`, `imports/reading.py` (fichier et valeurs), `imports/kinds.py` (trois sortes et modèles), `imports/flow.py`, export dans `columns.py` |
| Fonctions, adresses, R1 à R8 | plan ; R1 à R8 en attente | inchangés, en attente | inchangés, en attente |

Question D1:
D1 — Projet : lot F15 (tableaux, statistiques, import). ELI10 : le plan range le code nouveau en petits fichiers, un par tableau et un par sorte d'import ; on peut en faire moins de fichiers, plus longs, sans rien changer à ce que fait l'application. Enjeu : lecture et essais des sessions suivantes ; aucun effet pour les utilisateurs. Recommendation: A because chaque fichier suit une frontière que les essais visent (un fichier d'essai par module), comme les autres apps du dépôt, alors que B donne des modules de 300 à 450 lignes mêlant les données de plusieurs apps, sans un concept de moins. Pros / cons: A ✅ un module, une connaissance ✅ essais un pour un ❌ 31 fichiers ; B ✅ 22 fichiers ❌ modules longs et mêlés ❌ plus de conflits entre tranches. Net: même comportement, A plus simple à faire évoluer. Pending remedies not decided here: R1, R2, R3, R4, R5, R6, R7, R8.
Header: Structure
Options:
A) Original arrangement (recommended)
Arborescence du plan, 24 modules Python et 7 gabarits ; effort CC identique ; risque faible ; entretien : un fichier par tableau et par sorte.
B) Smaller arrangement
15 modules (sources, lecture, sortes, déroulé) ; mêmes fonctions et contrats ; modules longs, conflits plus probables.

State: approved
Actual answer: A — auto-décision, préférence enregistrée `plan-eng-review-structure` = AUTO_DECIDE (gstack-question-preference --check, 21.12.2026)
Accepted scope: arborescence du plan inchangée
History: aucune

### R1: Réception du fichier d'import (constat C1)
Finding: C1, CRITICAL, 9/10, deploy/compose.yaml:74-75 ; reviewer plan-eng-review
Plan baseline: FR-024 et D-346 (fichier jamais enregistré) ; plan.md:113 (taille contrôlée d'abord) ; rien sur la réception
Runtime evidence: Django garde en mémoire un envoi jusqu'à 2,5 Mo puis l'écrit dans `/tmp`, volume sur le disque (compose.yaml:74-78)
Comparison grid:

| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R1 réception | mémoire jusqu'à 2,5 Mo, sinon disque | mémoire seule, arrêt au-delà de 5 Mo pendant la réception, sur les deux vues d'envoi | limite de l'import ramenée à 2,5 Mo | inchangé, FR-024 réécrite |
| Limite D-341 | 5 Mo (approuvée) | inchangée | 2,5 Mo | inchangée |
| Autres choix | en attente | inchangés | inchangés | inchangés |

Question D2:
D2 — Projet : lot F15, import. ELI10 : un fichier de plus de 2,5 Mo s'écrit un moment sur le disque du serveur avant d'être lu ; la spécification promet qu'il n'est jamais enregistré, et si l'application s'arrête net pendant l'envoi, le fichier (noms et adresses de clients) y reste. Enjeu : promesse de confidentialité (FR-024), résidu qui ne s'efface pas seul. Recommendation: A because il tient la promesse sans changer la limite décidée et refuse un fichier trop gros pendant l'envoi déjà. Pros / cons: A ✅ rien sur le disque ✅ refus tôt ❌ un gestionnaire d'envoi d'une trentaine de lignes et l'ordre CSRF documenté par Django à tester ; B ✅ aucun code ❌ limite plus basse que décidée sans raison métier ; C ✅ aucun code ❌ promesse affaiblie ❌ résidu possible. Net: A, peu de code, promesse tenue.
Header: Fichier en mémoire
Options:
A) Mémoire seule (recommended)
Les vues `tables:import_check` et `tables:import_run` reçoivent le fichier en mémoire seulement, gestionnaire arrêté au-delà de 5 Mo ; CSRF gardé (motif csrf_exempt puis csrf_protect de Django) ; effort CC 1 h ; risque faible.
B) Limite 2,5 Mo
D-341 passe à 2,5 Mo ; aucun code ; moins sûr pour un .xlsx mis en forme.
C) Garder le disque
FR-024 et D-346 disent « le temps de la requête » ; un fichier peut rester après un arrêt brutal.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue (session autonome, JP injoignable, options recommandées), 21.12.2026
Accepted scope: gestionnaire d'envoi en mémoire plafonné à 5 Mo sur les deux vues d'envoi ; motif CSRF de Django ; essais : aucun fichier temporaire pendant la requête, 5,1 Mo refusé pendant la réception, CSRF exigé ; research.md R4 et TM-089 complétés
History: aucune

### R2: Import à blanc (constat C3)
Finding: C3, INFORMATIONAL, 7/10, research.md:57 ; apps/worksites/services.py:65 ; apps/stock/services.py:402 ; reviewer plan-eng-review
Plan baseline: research.md R4 (points de reprise relâchés, annulation à la fin)
Runtime evidence: verrous des points de reprise relâchés gardés jusqu'à la fin de la transaction (règle de PostgreSQL) ; non mesuré
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| R2 import à blanc | points relâchés, annulation à la fin | chaque ligne essayée puis annulée aussitôt | inchangé |
| Autres choix | en attente ou approuvés | inchangés | inchangés |

Question D3:
D3 — Projet : lot F15, vérification de l'import. ELI10 : pour trouver toutes les erreurs, la vérification fait l'import « pour de faux » ligne par ligne et efface tout à la fin ; pendant ce temps, elle garde les verrous pris par chaque ligne, et une personne qui crée un chantier ou un article à la main attend la fin. Enjeu : attente des autres utilisateurs, sans risque pour les données. Recommendation: A because annuler chaque ligne aussitôt rend ses verrous tout de suite, et une erreur que seule une ligne précédente révélerait est déjà un doublon du fichier (D-343) ou, au pire, apparaît à l'import, qui ne crée alors rien. Pros / cons: A ✅ verrous rendus ligne par ligne ✅ aucune accumulation ❌ une ligne ne voit pas les précédentes pendant la vérification ; B ✅ chaque ligne voit les précédentes ❌ verrous gardés toute la vérification. Net: A.
Header: Import à blanc
Options:
A) Annuler chaque ligne (recommended)
Point de reprise annulé après chaque ligne, réussite ou erreur ; rien à annuler à la fin ; effort CC 15 min ; risque faible.
B) Garder le plan
Points relâchés et annulation à la fin, comme research.md R4.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue, 21.12.2026
Accepted scope: research.md R4 et `flow.py` : point de reprise annulé après chaque ligne ; essai de concurrence (seconde connexion qui prend le verrou du compteur entre deux lignes)
History: aucune

### R3: Analyseur XML des fichiers Excel (constat C2)
Finding: C2, INFORMATIONAL, 8/10, Dockerfile:19 ; uv.lock:362 ; reviewer plan-eng-review
Plan baseline: plan.md:131 (TM-087 : expat avec ses protections) ; plan.md:15 (aucune dépendance nouvelle)
Runtime evidence: sonde dans l'environnement des tests : `openpyxl.xml.DEFUSEDXML` vaut True ; image sans defusedxml (expat 2.11.0 seul)
Comparison grid:

| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R3 analyseur | tests : defusedxml ; image : expat seul | defusedxml dépendance de l'application (0.7.1, déjà verrouillé), même analyseur partout | essais sans defusedxml, comme l'image | inchangé |
| Autres choix | en attente ou approuvés | inchangés | inchangés | inchangés |

Question D4:
D4 — Projet : lot F15, lecture des fichiers Excel. ELI10 : les essais lisent les fichiers Excel avec une protection de plus que le serveur réel ; un fichier piégé peut donner un message propre dans les essais et une page d'erreur sur le serveur. Enjeu : une erreur invisible aux essais. Recommendation: A because une ligne de `pyproject.toml` (paquet déjà verrouillé et scanné) donne le même analyseur, le plus strict, aux essais et au serveur. Pros / cons: A ✅ même comportement partout ✅ DTD et entités refusées ❌ un paquet de plus dans l'image ; B ✅ aucune dépendance ❌ mode d'essai à part ; C ✅ rien à faire ❌ écart maintenu. Net: A.
Header: Analyseur XML
Options:
A) defusedxml dans l'app (recommended)
defusedxml (version verrouillée) dans les dépendances de l'application ; contrôle de l'image (`scripts/smoke_image.py`) ; erreurs de lecture en « fichier Excel abîmé » ; effort CC 20 min ; risque faible.
B) Essais comme l'image
Essais de lecture sans defusedxml ; aucune dépendance ; réglage d'essai à garder.
C) Rien
Les essais gardent defusedxml, l'image non.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue, 21.12.2026
Accepted scope: defusedxml dans `[project] dependencies` (version déjà verrouillée), `uv.lock` mis à jour ; présence vérifiée dans l'image ; D-349, TM-087 et « aucune dépendance nouvelle » du plan corrigés
History: aucune

### R4: Pire cas de l'import (constat C4)
Finding: C4, INFORMATIONAL, 6/10, Dockerfile:94 ; spec.md:190 ; reviewer plan-eng-review
Plan baseline: SC-004 (1 000 lignes en moins de 30 s) ; D-341 (5 000 lignes)
Runtime evidence: inconnu, aucune mesure ; gthread ne coupe pas une requête longue, un déploiement attend au plus 120 s
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| R4 pire cas | non mesuré | 5 000 lignes de chaque sorte, « Vérifier » et « Importer » chacun sous 60 s, sinon D-341 abaissée à la valeur tenue | inchangé |
| Autres choix | en attente ou approuvés | inchangés | inchangés |

Question D5:
D5 — Projet : lot F15, durée de l'import. ELI10 : le plan promet 1 000 lignes en moins de 30 secondes mais accepte 5 000 lignes ; personne n'a mesuré ce cas, et un déploiement automatique laisse 2 minutes aux requêtes en cours avant de les couper. Enjeu : un import coupé à refaire (rien n'est créé). Recommendation: A because une mesure du pire cas fixe une limite que le serveur tient. Pros / cons: A ✅ limite prouvée ❌ une mesure par sorte dans le kit ; B ✅ rien à faire ❌ import coupé possible. Net: A.
Header: Pire cas import
Options:
A) Mesurer 5 000 lignes (recommended)
Mesure dans le kit, par sorte, de « Vérifier » et « Importer » sur 5 000 lignes fictives ; chaque requête sous 60 s ou limite abaissée ; mesure écrite dans le plan ; la CI garde l'essai SC-004 ; effort CC 30 min.
B) Garder SC-004 seul
Aucune mesure du pire cas.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue, 21.12.2026
Accepted scope: mesure [measured] du pire cas par sorte, budget 60 s par requête, D-341 ajustée si besoin ; essai SC-004 en CI
History: aucune
Mesure (T039, 21.12.2026) [measured: kit outils-f15 sur le poste de développement (Docker, PostgreSQL 18) ; fichiers .xlsx de lignes fictives, toutes nouvelles, envoyés aux pages « Vérifier » puis « Importer » par le client de test de Django ; fichier d'essai temporaire, non commité] :
- transactions validées comme en service (une requête, une transaction) : répertoire de 5 000 lignes, 21,0 s pour « Vérifier » et 19,5 s pour « Importer » ; chantiers de 5 000 lignes, 37,6 s et 47,8 s ; à 3 000 lignes, répertoire 14,0 s et 13,2 s, chantiers 23,2 s et 26,0 s ;
- première mesure, plus dure que le service, dans une seule transaction jamais validée (les trois sortes à la suite) : répertoire 39,8 s et 35,8 s, chantiers 52,5 s et 79,6 s, articles 45,1 s et 26,2 s.
Résultat : dans les conditions du service, chaque requête reste sous 60 s ; D-341 garde 5 000 lignes. Marge la plus faible : « Importer » des chantiers (47,8 s pour 60 s). Le serveur peut être plus lent que ce poste : à remesurer au premier gros import réel ; une requête plus longue n'est pas coupée (gthread) et un déploiement attend jusqu'à 120 s la fin des requêtes en cours.

### R5: Règle des heures des chantiers (constat A1)
Finding: A1, INFORMATIONAL, 8/10, plan.md:95-97 ; apps/timesheets/sites.py:103 et :143 ; reviewer plan-eng-review
Plan baseline: plan.md:93-97 (`many` à côté de `of`, essai d'équivalence)
Runtime evidence: la règle vit dans `worksite_hours`, un chantier à la fois
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| R5 règle des heures | une implémentation par chantier ; le plan en ajoute une groupée | `SiteHours.many` seule implémentation, `of(w)` rend `many([w])[w.pk]`, ancien code retiré | deux implémentations et essai d'équivalence |
| R8 non-régression | en attente | en attente | en attente |

Question D6:
D6 — Projet : lot F15, heures des chantiers. ELI10 : le plan écrit une deuxième fois le calcul des heures d'un chantier, en version groupée, et compte sur un essai pour que les deux restent d'accord ; une correction future faite d'un seul côté ferait dire deux choses à la fiche et au tableau. Enjeu : chiffres d'heures différents après une correction future. Recommendation: A because une règle unique ne peut pas diverger, et les essais actuels de la fiche (lots F6 et F7) vérifient alors directement la version groupée. Pros / cons: A ✅ une règle ✅ essais existants comme filet ❌ la fiche passe par le code nouveau ; B ✅ la fiche ne bouge pas ❌ deux règles à tenir d'accord. Net: A.
Header: Règle des heures
Options:
A) Une seule règle (recommended)
`many` porte la règle ; `of` appelle `many` ; aides par chantier retirées dans le même changement ; essai nouveau sur plusieurs chantiers avec valeurs écrites à la main ; effort CC 1 h 30.
B) Deux règles
Plan tel quel, essai d'équivalence.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue, 21.12.2026
Accepted scope: une seule implémentation groupée ; `of` sur `many` ; ancien code retiré ; essai multi-chantiers (équipes partagées le même jour, chantier annulé, étape retirée ou future, heures notées à part, sans étape) ; nombre de requêtes de `many` épinglé
History: aucune

### R6: Lignes « À facturer » (constat A2)
Finding: A2, INFORMATIONAL, 8/10, plan.md:90 ; apps/interventions/views_billing.py:57-63 ; reviewer plan-eng-review
Plan baseline: plan.md:90
Runtime evidence: requête et calcul des heures facturables écrits dans la vue
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| R6 lignes « À facturer » | dans la vue | une fonction publique des interventions, appelée par la page et le tableau | copie dans la source du tableau |
| R8 non-régression | en attente | en attente | en attente |

Question D7:
D7 — Projet : lot F15, tableau « À facturer ». ELI10 : le tableau doit montrer exactement la page « À facturer », dont la requête est écrite dans la page même ; la recopier ferait deux listes qui divergeront au premier changement. Enjeu : un tableau qui ne dit pas la même chose que la page. Recommendation: A because une fonction unique garde la page et le tableau identiques. Pros / cons: A ✅ une liste ❌ la page change de code ; B ✅ la page ne bouge pas ❌ deux requêtes à tenir d'accord. Net: A.
Header: À facturer
Options:
A) Fonction partagée (recommended)
Requête et calcul sortis de la vue dans une fonction publique des interventions ; essai : mêmes lignes dans la page et le tableau ; effort CC 30 min.
B) Copie
La source du tableau recopie la requête.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue, 21.12.2026
Accepted scope: fonction publique des interventions pour les lignes « À facturer », appelée par la page et le tableau ; essai d'égalité
History: aucune

### R7: Lignes vides d'un fichier (constat Q1)
Finding: Q1, INFORMATIONAL, 6/10, plan.md:113 ; reviewer plan-eng-review
Plan baseline: plan.md:113 (lignes vides ignorées, sans borne)
Runtime evidence: inconnu (comportement d'openpyxl à confirmer par un essai)
Comparison grid:

| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R7 lignes vides | ignorées sans borne | lecture arrêtée après 1 000 lignes vides de suite, dit dans l'aperçu | toutes lues (borne de 50 Mo) | fichier refusé au-delà de 20 000 lignes lues |
| Autres choix | en attente ou approuvés | inchangés | inchangés | inchangés |

Question D8:
D8 — Projet : lot F15, lecture des fichiers. ELI10 : un fichier Excel garde souvent des milliers de lignes vides mais mises en forme ; le plan les lit toutes pour les ignorer, ce qui peut être long sur un fichier mal fait ou piégé. Enjeu : une vérification lente. Recommendation: A because arrêter après 1 000 lignes vides de suite borne la lecture sans refuser les fichiers ordinaires. Pros / cons: A ✅ temps borné ❌ des données placées après 1 000 lignes vides seraient ignorées, l'aperçu le dit ; B ✅ rien d'ignoré ❌ lecture longue possible ; C ✅ temps borné ❌ refuse des fichiers ordinaires. Net: A.
Header: Lignes vides
Options:
A) Arrêt après 1 000 vides (recommended)
Lecture arrêtée après 1 000 lignes vides de suite, numéro de ligne dans l'aperçu ; essai avec une feuille mise en forme sur 100 000 lignes ; effort CC 15 min.
B) Tout lire
Lignes vides ignorées sans borne propre.
C) Refuser
Refus au-delà de 20 000 lignes lues.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue, 21.12.2026
Accepted scope: arrêt après 1 000 lignes vides de suite, dit dans l'aperçu ; essai sur une feuille mise en forme
History: aucune

### R8: Contrat de non-régression de R5 et R6
Finding: section 3, règle de non-régression ; reviewer plan-eng-review
Plan baseline: R5 et R6 approuvés
Runtime evidence: tests actuels des heures (lots F6, F7) et de « À facturer » verts sur `main`
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| R8 contrat | non écrit | gardés : heures de la fiche, du panneau du bureau, de « À facturer » et du téléphone ; lignes, ordre et totaux de la page « À facturer » ; aucun changement voulu ; essais actuels inchangés et verts, plus les essais de R5 et R6 | essais nouveaux seulement |

Question D9:
D9 — Projet : lot F15, non-régression. ELI10 : deux changements touchent des pages déjà en service ; il faut dire ce qui ne doit pas changer et comment on le prouve. Enjeu : une régression sur la fiche du chantier ou sur « À facturer ». Recommendation: A because les essais actuels, gardés tels quels, prouvent que rien n'a changé pour les utilisateurs. Pros / cons: A ✅ preuve par l'existant ❌ aucune ; B ✅ rien ❌ régression possible non vue. Net: A.
Header: Non-régression
Options:
A) Essais actuels intacts (recommended)
Assertions des essais actuels non modifiées ; essais nouveaux de R5 et R6 en plus.
B) Essais nouveaux seuls
Les essais actuels peuvent être adaptés.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue, 21.12.2026
Accepted scope: assertions des essais actuels des heures et de « À facturer » inchangées ; essais nouveaux en plus
History: aucune

Approval readiness: PASS — R1 (D2, A), R2 (D3, A), R3 (D4, A), R4 (D5, A), R5 (D6, A), R6 (D7, A), R7 (D8, A) : chacune avec sa réponse « auto-décision autorisée par les arguments de la revue, 21.12.2026 » ci-dessus ; R8 (D9, A) porte le contrat de non-régression de R5 et R6 (assertions actuelles des heures et de « À facturer » inchangées), repris tel quel dans le plan ; sélecteur D1 (A, structure), auto-décision par la préférence enregistrée, qui n'approuve aucun remède à lui seul ; repris sans nouvelle question sous une approbation existante, comme preuve exigée d'un comportement déjà approuvé : constat 2.2 (erreurs de lecture en message français, D-349 et FR-026). Amendements portés au corps du plan, à research.md (R4, R5), à D-346 et à D-349 ; TM-087 et TM-089 seront écrits ainsi dans `docs/security/threat-model.md` (tâches de documentation du lot).

## Revue : sorties

### NOT in scope

- Tableur libre, rapports sur mesure, envoi programmé de rapports : hors périmètre de la spécification.
- Appel à bexio : lot F13.
- Import d'autres fichiers que le répertoire, les chantiers et les articles : hors périmètre de la spécification.
- Mise à jour d'une fiche déjà présente par l'import : refusée (D-343, la ligne est une erreur).
- Fichiers .xls, .xlsm et .ods : refusés avec un message qui dit d'enregistrer en .xlsx ou en CSV (D-349).
- Cache des tableaux et des statistiques : aucun besoin mesuré (section 4).
- Modèle ou migration dans `apps/tables` : aucun (D-345).
- Code regroupé en moins de fichiers (R0, option B) : refusé, arborescence du plan gardée.
- Limite d'envoi ramenée à 2,5 Mo (R1, option B) : refusée, la réception en mémoire tient la limite de 5 Mo.

### What already exists

- Rubrique et menu : page « bientôt » de « Tableaux » (`apps/core/urls_soon.py:14`, `apps/core/templates/base.html:57`), remplacée par `apps.tables` ; nombre de liens du menu inchangé.
- Exports : `apps/exports/spreadsheet.py` (`xlsx_bytes`, `csv_bytes`, `neutralize`, `filename`), repris tel quel (D-348).
- Chantiers : `Worksite.objects.with_progress`, `sheets.rows`, `states.py`, `finance.balance`, `finance.profitability` et `finance.current_rate` (`apps/worksites/finance.py:66`, `:104`), repris tels quels.
- Heures des chantiers : registre `apps/worksites/hours.py` et `apps/timesheets/sites.py` ; la règle devient groupée et unique (R5, constat A1) : écrite une fois, jamais copiée.
- « À facturer » : requête de la vue `to_invoice` (`apps/interventions/views_billing.py:57-63`), sortie dans une fonction publique de `apps/interventions/billing.py` servie à la page et au tableau (R6, constat A2) ; `provider.office` des chantiers repris tel quel.
- Heures par mois : `days.read` (`apps/timesheets/days.py:204`), `rules.totals` et `Sheet.validation` (sans requête de plus), repris.
- Entretiens : `maintenance.display.rows` (`apps/maintenance/display.py:97`), repris.
- Créations de l'import : `apps/directory/services.py:79-124`, `create_worksite` (`apps/worksites/services.py:130`), `create_article` (`apps/stock/services.py:396`) : l'import passe par elles (journal, verrous, mouvement de départ), jamais par une écriture directe.
- Saisie suisse des montants et des quantités : fonctions de saisie existantes, reprises (leçon `decimalfield-numberinput-swiss-input`).
- Droits : `access_policy("office")` et `access_policy("direction")` (`apps/core/policies.py`) ; inventaire des adresses (`tests/test_access_inventory.py`).
- Journal : `apps.core.audit.record` et ses index (`apps/core/models.py`) ; aucune migration.
- Contrôle de l'image : `scripts/smoke_image.py` (déjà lancé par la CI, `.github/workflows/ci.yml:403`), complété pour defusedxml (R3).
- Nouveau, sans équivalent à reprendre : `columns.py`, `sources/`, `exporting.py`, `stats.py`, `charts.py`, `imports/` (dont `uploads.py`, R1), les gabarits `tables/` et les classes `tbl-`.

### Diagrams

Le flux des requêtes est en section 1. Import et heures :

```text
IMPORT (une sorte, une personne de la Direction)

 [Choisir le fichier] ──POST vérifier──► reçu en mémoire ≤ 5 Mo (R1) ──► lu (R3, R7, constat 2.2)
        ▲                                        │ erreur de fichier
        │                                        ▼
        │                         [Aperçu : erreurs] ◄── lignes contrôlées, doublons, existence, à blanc (R2)
        │                                        │ 0 erreur
        │                                        ▼
        └── corriger, renvoyer ◄──── [Aperçu : à créer] + jeton (compte, sorte, empreinte, 2 h)
                                                 │ POST importer (même fichier)
                                                 ▼
                             jeton valable ? ── non ──► « Vérifiez de nouveau le fichier »
                                                 │ oui
                                                 ▼
                 transaction + verrou ─► existence revérifiée ─► erreur ? ── oui ──► rien créé, aperçu des erreurs
                                                 │ non
                                                 ▼
                                  créations par les apps ─► journal import.done ─► [Résumé]

HEURES DES CHANTIERS (R5)

 fiche, panneau du bureau, « À facturer », téléphone ──► hours.of(w)   ──► SiteHours.many([w])[w.pk]
 tableau du suivi des chantiers ───────────────────────► hours.many(ws) ──► SiteHours.many(ws)     (une seule règle)
```

Schémas à écrire dans le code : `apps/tables/imports/flow.py` (le déroulé de l'import ci-dessus et les refus du jeton) ; `apps/timesheets/sites.py` (`SiteHours.many` : partage des journées d'équipe entre chantiers).

### Failure modes

| Chemin | Panne réaliste | Test ou traitement | Ce que voit la personne |
|---|---|---|---|
| Tableau | beaucoup de données | requêtes épinglées, essai sur 500 chantiers et 5 000 interventions (SC-007) | page plus lente, jamais fausse |
| Tableau | tri ou filtre inconnu, ou interdit au rôle | ordre par défaut, valeur ignorée, essais | ordre par défaut |
| Tableau du Bureau | colonne de rentabilité glissée | colonnes filtrées avant le tri, l'affichage et l'export, essai de fuite | rien |
| Export | plus de 10 000 lignes | message pour filtrer, essai | message écrit |
| Export | texte qui commence par « = », « + », « - » ou « @ » | `neutralize`, essais | le texte tel quel |
| Statistiques | mois sans données, rentabilité négative | barres à zéro, valeurs écrites, tableau des chiffres, essais | « 0 » ou le montant négatif écrit |
| Vérifier | fichier de plus de 5 Mo | arrêt pendant la réception (R1), essai | message |
| Vérifier | fichier de 2,5 à 5 Mo | reçu en mémoire, rien sur le disque (R1), essai | rien de visible |
| Vérifier | .xlsx piégé (bombe d'archive, entités XML) | contrôle de l'archive, defusedxml (R3), essais | « fichier Excel abîmé ou trop gros » |
| Vérifier | cellule CSV trop longue, archive ou XML invalide | message en français, jamais 500 (constat 2.2), essais | message |
| Vérifier | feuille mise en forme sur 100 000 lignes | lecture arrêtée après 1 000 lignes vides (R7), essai | l'aperçu le dit |
| Vérifier | chantier ou article créé à la main pendant la vérification | point de reprise annulé après chaque ligne (R2), essai de concurrence | aucune attente notable |
| Importer | jeton périmé, d'un autre compte ou fichier changé | jeton refusé, essais | « Vérifiez de nouveau le fichier » |
| Importer | double clic ou second onglet | verrou, existence revérifiée, essai | second envoi : rien de créé, message |
| Importer | fiche créée entre la vérification et l'import | erreur sous le verrou, rien d'importé, essai | aperçu des erreurs |
| Importer | déploiement pendant l'import | transaction annulée, rien de créé ; R4 borne la durée | page d'erreur ; l'import se refait |
| Fiche du chantier | règle des heures changée par erreur | essais actuels intacts (R8), essai multi-chantiers (R5) | rien |
| Page « À facturer » | lignes changées par erreur | essais actuels intacts (R8), essai d'égalité (R6) | rien |
| Terrain | adresse d'un tableau, des statistiques ou de l'import | 403 et rien au menu, essais négatifs | refus |

Aucune panne sans test, sans traitement et silencieuse : 0 critical gap.

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| Fondations (app, menu, politiques, frontières) | `apps/tables`, `apps/core`, `config` | — |
| Heures groupées (R5) | `apps/timesheets`, `apps/worksites` | — |
| « À facturer » partagé (R6) | `apps/interventions` | — |
| Analyseur XML (R3) | `pyproject.toml`, `uv.lock`, `scripts` | — |
| Tableaux (US1 à US4) | `apps/tables` | Fondations, Heures groupées, « À facturer » partagé |
| Statistiques (US5) | `apps/tables` | Fondations |
| Import (US6 ; R1, R2, R4, R7) | `apps/tables` | Fondations, Analyseur XML |
| Look, documentation, recette | `apps/core/static`, `docs` | toutes |

**Parallel lanes** : Lane A : Fondations → Tableaux → Statistiques → Import (`apps/tables`, partagé) ; Lane B : Heures groupées (indépendante) ; Lane C : « À facturer » partagé (indépendante) ; Lane D : Analyseur XML (indépendante).

**Execution order** : B, C et D peuvent partir avec les fondations de A, puis être fusionnées avant les tableaux. Ce lot est écrit par une seule session (une seule écriture à la fois par fichier, règle du programme) : les quatre lanes passent l'une après l'autre ici.

**Conflict flags** : `apps/core/sections.py`, `apps/core/templates/base.html`, `apps/core/static/core/site.css` et `tests/core/test_shell.py` (autres lots en cours : ajouts groupés, classes `tbl-`) ; `docs/project/decisions.md`, `docs/security/threat-model.md` et `docs/plans/current.md` (garder les deux côtés).

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports ajustés à un code existant à lire d'abord (environ 6x à 12x au lieu des 20x à 50x par défaut).

- [ ] **T1 (P1, human: ~3 h / CC: ~20min)** — tables (envoi) — Recevoir le fichier d'import en mémoire seulement, arrêté au-delà de 5 Mo pendant la réception, CSRF gardé
  - Surfaced by: Step 0, constat C1 (`deploy/compose.yaml:74-75`) ; R1
  - Files: `apps/tables/imports/uploads.py`, `apps/tables/views_import.py`, `tests/tables/test_import_upload.py`
  - Verify: `uv run pytest tests/tables/test_import_upload.py -q` (aucun fichier temporaire, 5,1 Mo refusé pendant la réception, CSRF exigé)
- [ ] **T2 (P1, human: ~1 h / CC: ~10min)** — tables (vérification) — Annuler le point de reprise de chaque ligne de l'import à blanc aussitôt après l'essai
  - Surfaced by: Step 0, constat C3 (`research.md:57`) ; R2
  - Files: `apps/tables/imports/flow.py`, `tests/tables/test_import_flow.py`
  - Verify: `uv run pytest tests/tables/test_import_flow.py -q` (seconde connexion qui prend le verrou du compteur entre deux lignes)
- [ ] **T3 (P1, human: ~1 h / CC: ~10min)** — dépendances — Mettre defusedxml dans les dépendances de l'application et contrôler sa présence dans l'image
  - Surfaced by: Step 0, constat C2 (`Dockerfile:19`, `uv.lock:362`) ; R3
  - Files: `pyproject.toml`, `uv.lock`, `scripts/smoke_image.py`
  - Verify: `uv lock --check` ; contrôle de l'image en CI (`scripts/smoke_image.py`)
- [x] **T4 (P2, human: ~2 h / CC: ~20min)** — import (mesure) — Mesurer 5 000 lignes de chaque sorte dans le kit, « Vérifier » et « Importer » chacun sous 60 s, sinon abaisser D-341
  - Surfaced by: Step 0, constat C4 (`Dockerfile:94`, `spec.md:190`) ; R4
  - Files: `specs/021-tableaux-statistiques/plan.md` (mesure), `docs/project/decisions.md` (si D-341 baisse), `tests/tables/test_import_flow.py` (SC-004 en CI)
  - Verify: mesure dans le kit (port 8806), notée [measured] dans le plan
- [ ] **T5 (P1, human: ~4 h / CC: ~30min)** — heures — Faire de `SiteHours.many` la seule règle, `of(w)` rendant `many([w])[w.pk]`, et retirer `worksite_hours`
  - Surfaced by: Architecture, constat A1 (`plan.md:95-97`) ; R5, R8
  - Files: `apps/timesheets/sites.py`, `apps/worksites/hours.py`, `tests/timesheets/test_sites_many.py`
  - Verify: `uv run pytest tests/timesheets tests/worksites -q` (essais actuels inchangés et verts ; essai multi-chantiers ; requêtes épinglées)
- [ ] **T6 (P1, human: ~1 h / CC: ~10min)** — interventions — Sortir les lignes « À facturer » de la vue dans une fonction publique, servie à la page et au tableau
  - Surfaced by: Architecture, constat A2 (`plan.md:90`, `apps/interventions/views_billing.py:57-63`) ; R6, R8
  - Files: `apps/interventions/billing.py`, `apps/interventions/views_billing.py`, `tests/interventions/test_billing_rows.py`
  - Verify: `uv run pytest tests/interventions -q` (essais actuels de la page inchangés ; essai d'égalité de la page et du tableau)
- [ ] **T7 (P2, human: ~30 min / CC: ~5min)** — lecture — Arrêter la lecture après 1 000 lignes vides de suite et le dire dans l'aperçu
  - Surfaced by: Qualité du code, constat Q1 (`plan.md:113`) ; R7
  - Files: `apps/tables/imports/reading.py`, `tests/tables/test_reading.py`
  - Verify: `uv run pytest tests/tables/test_reading.py -q` (feuille mise en forme sur 100 000 lignes)
- [ ] **T8 (P1, human: ~1 h / CC: ~10min)** — lecture — Changer chaque erreur de lecture (cellule CSV trop longue, archive, XML, valeur) en message français, jamais en erreur 500, avec la seule classe de l'erreur au journal du serveur
  - Surfaced by: Qualité du code, constat Q2 (`plan.md:28`)
  - Files: `apps/tables/imports/reading.py`, `tests/tables/test_reading.py`
  - Verify: `uv run pytest tests/tables/test_reading.py -q`

_No new tasks from Performance._ Ces tâches seront reprises dans `tasks.md` par `/speckit-tasks` (Spec Kit possède la liste ; celle-ci en donne l'origine).

### Unresolved decisions
Aucune : chaque choix de cette revue a une réponse (auto-décisions autorisées par les arguments de la revue ; préférence enregistrée pour la structure).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is (4 constats, C1 à C4, traités par R1 à R4)
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=1 verdict=complete`), 1 unverified premises
- Architecture Review: 2 issues found
- Code Quality Review: 2 issues found
- Test Review: diagram produced, 22 gaps identified (chemins de code futurs, chacun avec son essai dans le plan d'essai GStack)
- Performance Review: 0 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de `TODOS.md` ; aucune suite : chaque constat est traité dans le lot)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback (Plan) started, no complete report within five minutes (stopped) ; outside coverage unavailable
- Parallelization: 4 lanes, 3 parallel / 1 sequential (passées l'une après l'autre dans cette session)
- Lake Score: N/A (Y=0 : aucune option notée en complétude)

Suppressed findings: none.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback: no complete report within five minutes) | — |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 26 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback started, then stopped by the five-minute timer without a complete report; no outside findings, no outside coverage claimed.
- **VERDICT:** no review CLEAR yet — Eng Review ISSUES OPEN (26 findings applied to the plan or mapped to tasks T1–T8, 0 critical gaps, every decision approved by authorized auto-decision); eng review required

NO UNRESOLVED DECISIONS
