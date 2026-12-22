# Tasks: Tableaux, statistiques et reprise des fichiers Excel

**Input**: Design documents from `specs/021-tableaux-statistiques/` (spec clarifiée, plan avec sa revue technique GStack, research, data-model, contracts/routes.md, quickstart)
**Prerequisites**: plan.md, spec.md ; branche `f15-tableaux` ; plan revu (`5deb66b`) ; `main` à fusionner après la PR 62 (`c967440`, 20.12.2026)

**Tests**: demandés (constitution IV).

- Chaque tranche écrit ses tests avec le code, d'abord pour :
  - les colonnes selon le rôle et les droits négatifs (terrain sur chaque adresse ; Bureau sur les statistiques, l'import et la rentabilité) ;
  - le tri, les filtres et les pages ;
  - les exports (lignes, ordre, valeurs de tableur, formules neutralisées, limite, journal) ;
  - les statistiques et la géométrie des graphiques ;
  - la lecture des fichiers et l'import tout ou rien.
- Fuite vers le Bureau : le mot « Rentabilité », le coût horaire et les montants de rentabilité écrits de toutes les manières suisses sont cherchés dans les pages, les fichiers .xlsx et CSV et les paramètres de tri et de filtre.
- Concurrence : deux imports en même temps ; une seconde connexion qui prend le verrou du compteur des chantiers pendant une vérification (R2) ; une fiche créée entre la vérification et l'import.
- Nombre de requêtes épinglé pour chaque tableau et pour `SiteHours.many`, indépendant du nombre de lignes.
- Aucune migration (D-345) : `makemigrations --check` ne trouve rien.
- E2E au bureau et au téléphone, avec axe et le pire cas fixe à 320 px.

**Organization**: mise en place, fondations, puis une phase par user story dans l'ordre des priorités (US1 et US2 en P1, US3 à US6 en P2), puis finitions et livraison. Les tâches T1 à T8 de la revue technique (`plan.md`, « Implementation Tasks ») sont reprises ici ; chacune cite sa tâche d'origine et sa décision (R1 à R8).

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut avancer en parallèle (fichiers différents, sans dépendance)
- **[Story]** : US1 à US6 de la spec

## Phase 1: Setup

- [X] T001 Fusionner `origin/main` (`c967440`, PR 62) dans `f15-tableaux` par un commit de fusion (ni rebase, ni reset, ni changement de branche), conflits résolus en gardant les deux côtés ; relire ensuite `tests/test_data_intact.py` et `docs/plans/current.md` venus de `main`.
- [X] T002 Relire le code touché :
  - `apps/core` : `sections.py` (`SOON`, `TABS`, `SECTION_NAMES`, `EXACT`, `PREFIXES`, `QUICK`), `urls_soon.py`, `templates/base.html`, `policies.py`, `audit.py`, `views.py` (`coming_soon_office`) ;
  - `apps/exports/spreadsheet.py` (`neutralize`, `csv_bytes`, `xlsx_bytes`, `filename`) ;
  - `apps/worksites` : `hours.py`, `finance.py` (`balance`, `profitability`, `current_rate`), `states.py`, `sheets.py` (`rows`), `provider.py` (`office`), `services.py` (`allocate_number`, `create_worksite`) ;
  - `apps/timesheets` : `sites.py` (`worksite_hours`, `_team_days`, `_other_sites`, `SiteHours`), `days.py` (`read`, `Sheet.validation`), `rules.py` (`totals`) ;
  - `apps/interventions` : `views_billing.py` (`to_invoice`), `billing.py`, `interventions_visible_to`, pièces jointes `AttachmentKind.BON`, journal `intervention.status` et `assignment.start` ;
  - `apps/maintenance/display.py` (`rows`) ; `apps/directory/services.py` (`find_or_create_requester`, `find_or_create_building`) et `normalize.py` (`name_key`, `building_key`) ; `apps/stock/services.py` (`create_article`) ;
  - tests : `tests/core/test_shell.py`, `tests/core/test_coming_soon.py`, `tests/interventions/test_home_phone.py`, `tests/e2e/test_shell_overlaps.py`, `tests/test_boundaries.py`, `tests/test_access_inventory.py`, `tests/test_data_intact.py`, `tests/interventions/test_journal_labels.py`, `tests/timesheets/test_sites.py`, `tests/worksites/test_hours_registry.py`, `tests/interventions/test_billing_lists.py` et `test_billing_views.py` ; précédent de la page « bientôt » remplacée : commit `f50528f` (lot F12).
- [X] T003 Kit local `.local/recette-look/outils-f15/` dans la copie `fildeau`, hors Git : copie de `outils-f7`, port 8806 (note de coordination), conteneurs `fildeau-f15-*`, réseau `fildeau-f15`, `FILDEAU_REPO` vers `fildeau-f15`, sa propre copie du mot de passe de test ; `specs/021-tableaux-statistiques/quickstart.md` le nomme.
- [X] T004 [P] defusedxml dans les dépendances de l'application (research.md R5, D-349 ; tâche T3 de la revue, R3) :
  - `pyproject.toml` (`[project] dependencies`, version déjà verrouillée) et `uv.lock` mis à jour par le kit (`dev.sh uv lock`) ;
  - `scripts/smoke_image.py` vérifie dans l'image que defusedxml s'importe et que `openpyxl.xml.DEFUSEDXML` vaut vrai (étape de la CI existante, `.github/workflows/ci.yml:403`) ;
  - `uv lock --check` passe.
- [X] T005 [P] Relevé de la mise en ligne D-078 de la PR 62 dans `docs/plans/current.md` : run de mise en ligne lu sur GitHub (`gh run list`, `gh run view`), résumé (sonde, version, pages protégées), sans aucun accès au serveur ni aux données du dev partagé.

---

## Phase 2: Foundational (bloque toutes les stories)

- [X] T006 App `apps/tables` et rubrique (research.md R3 ; contracts/routes.md « Adresses existantes touchées ») :
  - `apps/tables/__init__.py`, `apps.py` (`TablesConfig`), `urls.py` (`app_name = "tables"`, `tables:index` seulement pour l'instant) ; `config/settings.py` (`apps.tables` avant `apps.notifications`) ; `config/urls.py` (`/tableaux/`) ;
  - `apps/core/urls_soon.py` : `/tableaux/` retiré ; `apps/core/sections.py` : `SOON["tableaux"]` retiré, onglets, noms, préfixes et `QUICK` de la rubrique ; `apps/core/templates/base.html` : lien du menu vers `tables:index` ;
  - tests d'abord : `tests/core/test_shell.py` (`MENU_BY_ROLE` : 11 liens au Bureau, 12 à la Direction, « Tableaux » vers `tables:index`, absent du terrain), `tests/core/test_coming_soon.py`, `tests/interventions/test_home_phone.py`, `tests/e2e/test_shell_overlaps.py`.
- [X] T007 [P] Frontières dans `tests/test_boundaries.py` : clé `tables` dans `FORBIDDEN` ; `apps.tables` interdit à toutes les autres apps.
- [X] T008 [P] Aides de test `tests/tables/__init__.py` et `tests/tables/make.py` : comptes des trois rôles, chantiers dans des états variés, interventions avec et sans bon, heures, entretiens, en reprenant les fabriques existantes (`tests/worksites/make.py` et celles des autres apps) ; noms fictifs seulement (« Exemple Sanitaire SA », « Sacha Exemple », « Noé Rivière », « Camille Exemple »).
- [X] T009 Droits, tests d'abord, dans `tests/tables/test_access.py` (contracts/routes.md « Règles communes » ; TM-085) :
  - liste des 12 adresses du lot, complétée par chaque story : anonyme 302 vers `/connexion/?next=…` ; technicien 403 sans aucune donnée sur chacune ; Bureau 403 sur `tables:stats` et les cinq adresses de l'import ;
  - aide de fuite pour le Bureau (« Rentabilité », coût horaire, montants de rentabilité dans toutes les écritures suisses), réutilisée par US1 et US5 ;
  - `tests/test_access_inventory.py` : chaque vue de `apps.tables` déclare `access_policy("office")` ou `access_policy("direction")`.
- [X] T010 [P] Colonnes et tableau dans `apps/tables/columns.py` (data-model.md « Colonnes d'un tableau » : `Column.key`, `Column.label`, `Column.kind`, `Column.roles`, `Column.sortable`) :
  - colonnes `direction` retirées pour le Bureau avant le tri, l'affichage et l'export ; clé de tri ou de filtre inconnue ou interdite au rôle : ordre par défaut, comme absente ;
  - tri stable, croissant et décroissant (`tri`, `ordre`), valeurs vides en dernier ; pages de 50 lignes ; nombre total de lignes filtrées ; valeur absente écrite « — » à l'écran, cellule vide dans le fichier, jamais 0 ;
  - tests d'abord dans `tests/tables/test_columns.py`.
- [X] T011 Gabarits et formulaires communs (FR-009, FR-010, FR-013, FR-028, FR-029) :
  - `apps/tables/templates/tables/base.html` (onglets : cinq tableaux, plus Statistiques et Import pour la Direction), `table.html` et `_table.html` (`<th scope="col">`, `aria-sort`, liens de tri, pages, total, phrase du tableau vide, cadre qui défile au téléphone, liens « Exporter » .xlsx et CSV) ;
  - `apps/tables/forms.py` : formulaire GET de base (valeur inconnue ignorée, jamais d'erreur 500, recherche simple) ;
  - classes `tbl-` dans `apps/core/static/core/site.css`, sans attribut `style` (CSP), graisse au plus 700 ;
  - aucune vue des tableaux n'accepte de POST (FR-013), vérifié dans `tests/tables/test_access.py`.
- [X] T012 Export commun `apps/tables/exporting.py` et vue `tables:export` (`/tableaux/<table>/export/<format>/` ; research.md R8, D-348 ; FR-011, FR-012 ; TM-086) :
  - même lecture que la page (filtres et tri de l'adresse), toutes les pages ; `xlsx_bytes` ou `csv_bytes` et `filename` ; `neutralize` sur chaque texte ; montants, minutes et dates en vraies valeurs de tableur ;
  - plus de 10 000 lignes : retour à la page avec un message, aucun fichier (D-341) ; tableau ou format inconnu : 404 ;
  - journal `export.table` (objet `export` : tableau, format, filtres, nombre de lignes ; data-model.md « Journal »), jamais le contenu ; libellé dans `tests/interventions/test_journal_labels.py` (`OTHER_OBJECTS` au besoin) ;
  - tests d'abord dans `tests/tables/test_exports.py` sur un tableau d'essai : valeurs fictives qui commencent par « = », « + », « - », « @ » ; 10 001 lignes ; fichier d'un tableau vide avec les seuls titres ; journal sans contenu.
- [X] T013 [P] Lecture groupée des heures des chantiers (research.md R2 ; tâche T5 de la revue, R5 et R8) :
  - `apps/timesheets/sites.py` : `SiteHours.many` porte seule la règle ; `of(w)` rend `many([w])[w.pk]` ; `worksite_hours`, `_team_days` et `_other_sites` retirés dans le même changement ; schéma du partage des journées d'équipe entre chantiers en commentaire ;
  - `apps/worksites/hours.py` : `many(worksites, now) -> dict[int, WorksiteHours]` ; fournisseur vide : `{}` ;
  - tests d'abord dans `tests/timesheets/test_sites_many.py` : valeurs attendues écrites à la main pour des chantiers fictifs (équipes partagées le même jour, chantier annulé, étape retirée ou future, heures notées à part, chantier sans étape) ; nombre de requêtes de `many` épinglé, le même pour 3 et pour 30 chantiers ; `tests/worksites/test_hours_registry.py` : `many` sans fournisseur ;
  - essais actuels des heures (`tests/timesheets/test_sites.py`, `tests/worksites/test_hours_registry.py`, `tests/worksites/test_finance_*.py` et pages du lot F6) inchangés et verts : aucune assertion modifiée.
- [X] T014 [P] Lignes « À facturer » partagées (tâche T6 de la revue, R6 et R8) :
  - requête et calcul des heures facturables sortis de la vue `to_invoice` (`apps/interventions/views_billing.py:57-63`) dans une fonction publique de `apps/interventions/billing.py`, appelée par la page ;
  - tests de la fonction dans `tests/interventions/test_billing_rows.py` (lignes, ordre, heures) ;
  - essais actuels de la page (`tests/interventions/test_billing_lists.py`, `test_billing_views.py`, `test_billing_rights.py`) inchangés et verts.

**Checkpoint** : rubrique servie par `apps.tables`, menu inchangé en nombre, droits de base et export commun testés ; heures groupées et « À facturer » partagé sans régression.

---

## Phase 3: User Story 1 - Le bureau suit ses chantiers dans un tableau (P1) 🎯 MVP

**Goal**: le tableau « Chantiers » avec ses filtres, son tri, ses pages et son export ; la rentabilité pour la Direction seulement.
**Independent Test**: spec §US1 (en cours, en retard, terminé avec un reste à facturer ; « En retard » ; tri par « Reste à facturer » décroissant puis export ; colonne « Rentabilité » pour la Direction seulement).

- [X] T015 [P] [US1] Tests d'abord dans `tests/tables/test_sources.py` (data-model.md « Tableau Chantiers ») : pour des chantiers fictifs, mêmes devis, acomptes, reste à facturer, budget d'heures, heures et travaux à facturer que la fiche ; état en français ; avancement « 3 / 5 » ; échéance ; retard en jours ; annulés absents par défaut, présents avec leur filtre ; facturé sans reste à facturer ; devis absent : « — » ; heures pas disponibles : « Heures pas disponibles » ; filtres état, responsable, « En retard », « Reste à facturer », recherche.
- [X] T016 [P] [US1] Tests de droits et de fuite dans `tests/tables/test_access.py` (FR-004, SC-005) : Bureau : aucune « Rentabilité », aucun montant de rentabilité ni coût horaire dans la page, le .xlsx et le CSV, même avec `?tri=` ou un filtre sur la colonne ; Direction : la colonne existe à l'écran et dans les deux fichiers ; technicien : 403 sur `tables:worksites` et son export.
- [X] T017 [US1] Source `apps/tables/sources/worksites.py` en un nombre fixe de requêtes (research.md R2) : `Worksite.objects.with_progress(today)` avec client, immeuble et responsable ; `states.py` ; somme groupée des acomptes gardés passée à `finance.balance` ; comptage groupé des travaux « À facturer » ; `hours.many` ; `finance.profitability` et `finance.current_rate()` pour la Direction seulement ; requêtes épinglées dans `tests/tables/test_queries.py` (3 et 30 chantiers).
- [X] T018 [US1] Tableau « Chantiers » : colonnes de data-model.md « Tableau Chantiers » (Numéro et Nom en liens, Client, Lieu, Responsable, État, Avancement, Échéance, Retard, Devis, Acomptes, Reste à facturer, Budget d'heures, Heures du chantier, Travaux à facturer ; Rentabilité `direction`) ; filtres dans `apps/tables/forms.py` ; vues `tables:index` (redirection vers « Chantiers ») et `tables:worksites` dans `apps/tables/views.py`, `apps/tables/urls.py`.
- [X] T019 [US1] Export `chantiers` dans `tests/tables/test_exports.py` : mêmes lignes et même ordre que la page triée par « Reste à facturer » décroissant, montants en nombres (SC-003), colonne « Rentabilité » pour la Direction seulement.

**Checkpoint** : US1 utilisable seule par le bureau (MVP).

---

## Phase 4: User Story 2 - Le bureau suit les interventions sans bon reçu (P1)

**Goal**: le tableau « Sans bon reçu » ; un bon joint fait sortir la ligne.
**Independent Test**: spec §US2 (sans bon depuis 12 jours : « 12 jours » ; « Plus de 7 jours » ; bon joint : la ligne sort).

- [X] T020 [P] [US2] Tests d'abord dans `tests/tables/test_sources.py` (data-model.md « Tableau Sans bon reçu ») : « 12 jours », compté en heure suisse ; bon joint gardé : la ligne sort ; bon retiré (`removed_at`) : la ligne reste ; référence écrite sans fichier joint : la ligne reste ; intervention annulée : jamais ; intervenants dans l'ordre du planning ; filtres 7, 14 et 30 jours, état, recherche ; technicien 403 dans `tests/tables/test_access.py`.
- [X] T021 [US2] Source `apps/tables/sources/no_order.py` (`interventions_visible_to(user)`, sans les annulées, `NOT EXISTS` sur les pièces jointes « Bon de travail » gardées, intervenants en une lecture des affectations), tableau, filtres, vue `tables:no_order`, export `sans-bon` ; requêtes épinglées dans `tests/tables/test_queries.py`.

**Checkpoint** : US1 et US2 servent le bureau ; les deux fichiers Excel suivis aujourd'hui ont leur tableau.

---

## Phase 5: User Story 3 - Heures par mois (P2)

**Goal**: le tableau « Heures par mois » avec la ligne de total.
**Independent Test**: spec §US3 (novembre puis décembre : totaux par personne et total général ; « 3 semaines validées sur 4 »).

- [X] T022 [P] [US3] Tests d'abord dans `tests/tables/test_sources.py` (data-model.md « Tableau Heures par mois ») : mêmes chiffres que la carte du mois de la personne (`rules.totals`) ; semaine à cheval sur deux mois comptée dans les deux, ses heures jour par jour dans le mois de chaque jour ; « 3 sur 4 » ; total égal à la somme des lignes ; `?mois=` futur ou mal écrit : mois en cours ; recherche d'une personne ; requêtes épinglées dans `tests/tables/test_queries.py`.
- [X] T023 [US3] Source `apps/tables/sources/hours.py` (`days.read` pour toutes les personnes suivies d'un coup, `rules.totals`, `Sheet.validation`), tableau (Personne en lien vers ses heures, Heures effectuées, Heures en plus, Semaines validées) et ligne de total, vue `tables:hours`, export `heures`.

---

## Phase 6: User Story 4 - À facturer et entretiens à venir (P2)

**Goal**: les tableaux « À facturer » et « Entretiens à venir », avec filtres, tri et export.
**Independent Test**: spec §US4 (intervention terminée non facturée et chantier terminé avec un travail à facturer ; entretiens à 10, 40 et 100 jours, « 60 prochains jours »).

- [X] T024 [P] [US4] Tests d'abord dans `tests/tables/test_sources.py` (data-model.md « Tableau À facturer » et « Tableau Entretiens à venir ») : « À facturer » montre exactement les éléments de la page `billing:to_invoice` (essai d'égalité de la page et du tableau, R6), avec type et lien ; entretiens à 10, 40 et 100 jours : « 60 prochains jours » (par défaut) en garde deux, triés par échéance ; 30 et 90 jours ; recherche ; technicien 403.
- [X] T025 [US4] Source `apps/tables/sources/to_invoice.py` (fonction partagée de T014 et `sites.provider().office(today)`), tableau, filtre de type et recherche, vue `tables:to_invoice`, export `a-facturer` ; requêtes épinglées.
- [X] T026 [P] [US4] Source `apps/tables/sources/maintenance.py` (`maintenance.display.rows` des entretiens actifs dont la prochaine échéance tombe dans la période), tableau, filtre de période et recherche, vue `tables:maintenance`, export `entretiens` ; requêtes épinglées.

**Checkpoint** : les cinq tableaux du bureau servis et exportés.

---

## Phase 7: User Story 5 - Statistiques pour la Direction (P2)

**Goal**: l'onglet « Statistiques », réservé à la Direction, avec des graphiques lisibles sans couleur et leur tableau de chiffres.
**Independent Test**: spec §US5 (5 demandes en octobre et 8 en novembre : barres « 5 » et « 8 », tableau des chiffres ; Bureau et technicien refusés ; sans coût horaire : « Coût horaire pas encore réglé »).

- [X] T027 [P] [US5] Tests d'abord dans `tests/tables/test_stats.py` (data-model.md « Séries des statistiques » ; D-342) : demandées et terminées par mois (première entrée `intervention.status` vers « Terminée ») ; délai d'intervention (première entrée `assignment.start`) et délai de fin, médianes en jours au dixième avec le nombre compté ; intervention jamais démarrée ou pas terminée exclue du délai concerné ; mois sans donnée : 0 ; bords des mois en heure suisse ; période « 12 derniers mois » et année civile, `?periode=` invalide : défaut ; heures par personne égales au tableau « Heures par mois » ; rentabilité des chantiers terminés par la règle du lot F7 ; sans coût horaire : la phrase.
- [X] T028 [P] [US5] Tests d'abord dans `tests/tables/test_charts.py` (research.md R6, D-347 ; FR-016, SC-006) : échelle arrondie, zéro marqué, négatifs de l'autre côté de l'axe, valeurs écrites ; SVG avec `role="img"`, `<title>` et `<desc>` premiers enfants, `aria-labelledby` vers des identifiants uniques ; hachures pour la seconde série ; aucun attribut `style` ; tableau des chiffres qui reprend 100 % des valeurs.
- [X] T029 [US5] `apps/tables/stats.py` : période, comptages groupés par mois, dates lues en une requête par série, médianes en Python, heures par personne et rentabilité par les mêmes fonctions que les tableaux.
- [X] T030 [US5] `apps/tables/charts.py` (géométrie des barres, aucun calcul dans le gabarit), gabarits `apps/tables/templates/tables/stats.html` et `_chart.html` (tuiles du mois et cartes comme la maquette 03 du tableau de bord), vue `tables:stats` (`access_policy("direction")`) ; Bureau et technicien 403 et aucune fuite dans `tests/tables/test_access.py`.

---

## Phase 8: User Story 6 - Reprise des fichiers Excel actuels (P2)

**Goal**: modèles à télécharger, envoi, aperçu avec les erreurs ligne par ligne, puis import tout ou rien, par la Direction seulement.
**Independent Test**: spec §US6 (20 articles dont deux lignes fausses : lignes 7 et 15 nommées, pas de bouton « Importer » ; corrigé : 20 articles avec leur stock de départ ; renvoyé : « 20 déjà présents » ; Bureau et technicien refusés).

- [X] T031 [P] [US6] Aide `tests/tables/files.py` : fichiers fictifs construits en mémoire (.xlsx par openpyxl, CSV en UTF-8 avec et sans marque, en Windows-1252, « ; » et « , »), aucun fichier binaire dans Git ; la recette au kit écrit les mêmes fichiers dans `.local/recette-look/` par cette aide.
- [X] T032 [P] [US6] `apps/tables/imports/values.py` (research.md R5) : textes nettoyés ; montants et quantités par les fonctions de saisie suisse existantes (« 1'250.50 », « 1 250,50 », « 1250.5 ») ; dates « 05.12.2026 », « 5.12.2026 », ISO ou cellule Excel ; titres comparés sans majuscules, accents ni espaces en trop ; tests d'abord dans `tests/tables/test_values.py`.
- [X] T033 [US6] Réception du fichier en mémoire seulement (D-346 ; tâche T1 de la revue, R1 ; TM-089) :
  - `apps/tables/imports/uploads.py` : gestionnaire d'envoi en mémoire, arrêté au-delà de 5 Mo pendant la réception ; posé sur `tables:import_check` et `tables:import_run` avec le motif CSRF de Django (`csrf_exempt` sur la vue extérieure, `csrf_protect` sur la vue intérieure) ;
  - tests d'abord dans `tests/tables/test_import_upload.py` : un fichier de 4,9 Mo reste en mémoire, aucun fichier temporaire créé pendant la requête ; 5,1 Mo refusé pendant la réception avec un message ; CSRF exigé (client avec `enforce_csrf_checks=True`).
- [X] T034 [US6] Lecture des fichiers `apps/tables/imports/reading.py` (research.md R5, D-349 ; tâches T7 et T8 de la revue, R3 et R7 ; TM-087) :
  - extension contrôlée ; .xls, .xlsm et .ods refusés avec le message qui dit d'enregistrer en .xlsx ou en CSV ;
  - .xlsx contrôlé comme archive avant ouverture (au plus 200 éléments, 50 Mo décompressés), puis openpyxl (`read_only=True`, `data_only=True`, première feuille, classeur fermé), XML lu par defusedxml ;
  - CSV en UTF-8 avec ou sans marque, sinon Windows-1252 ; séparateur pris sur la ligne des titres ; guillemets à la manière d'Excel ;
  - titres sur la première ligne non vide ; colonne obligatoire absente ou colonne inconnue : erreur du fichier, nommée ; lignes vides ignorées, lecture arrêtée après 1 000 lignes vides de suite et dit dans l'aperçu ; au plus 5 000 lignes de données ;
  - toute erreur de lecture (cellule CSV trop longue, archive, XML, valeur) devient un message en français, jamais une erreur 500 ; journal du serveur : la classe de l'erreur seulement, aucun contenu ;
  - tests d'abord dans `tests/tables/test_reading.py` : bombe d'archive, entités XML, fichier abîmé ou chiffré, cellule CSV de 200 000 caractères, feuille mise en forme sur 100 000 lignes, fichier vide, colonnes manquantes ou en trop, 5 001 lignes, chaque encodage et chaque séparateur.
- [X] T035 [US6] Sortes `apps/tables/imports/directory.py`, `worksites.py` et `articles.py` (D-343, D-344) : colonnes déclarées, contrôle d'une ligne, existence, création par les fonctions des apps :
  - data-model.md « Répertoire » : « Type de client », « Nom du client », « Téléphone », « E-mail », « Rue », « Numéro », « NPA », « Localité » ; client par `normalize.name_key` (plusieurs : erreur), immeuble par `normalize.building_key`, jamais changé ; immeuble créé sur la ligne d'une régie : gérance de cette régie ; `find_or_create_requester` et `find_or_create_building` pour ce qui manque seulement ;
  - data-model.md « Chantiers » : « Nom du chantier », « Type de client », « Nom du client », « Rue », « Numéro », « NPA », « Localité », « Référence du devis », « Montant du devis », « Budget d'heures », « Responsable » ; client inconnu : erreur qui dit d'importer d'abord le répertoire ; présent par la référence du devis, sinon par le nom dans le même immeuble ; créé « En préparation » par `create_worksite` ;
  - data-model.md « Articles du dépôt » : « Famille », « Article », « Unité », « Stock de départ », « Seuil d'alerte », « Emplacement » ; présent par le nom sans majuscules dans la famille ; famille absente créée et comptée ; créé par `create_article`, stock de départ en mouvement « START » (FR-023) ;
  - tests d'abord dans `tests/tables/test_import_kinds.py` : chaque colonne obligatoire, chaque longueur, chaque refus avec sa raison en français.
- [X] T036 [US6] Déroulé `apps/tables/imports/flow.py` (research.md R4, D-346 ; tâche T2 de la revue, R2 ; TM-088), schéma du déroulé et des refus du jeton en commentaire :
  - vérification : toutes les lignes contrôlées ; doublon dans le fichier (« déjà plus haut dans ce fichier, ligne N ») ; existence vérifiée par lots, une requête par sorte de clé ; import à blanc, chaque ligne dans un point de reprise annulé aussitôt après l'essai ; aperçu : à créer, déjà présentes, familles créées, erreurs (200 montrées au plus, avec leur total) ;
  - jeton signé seulement sans erreur (data-model.md « Jeton de l'aperçu » : `kind`, `user`, `sha256`, 2 heures ; sel propre à l'import) ;
  - import : jeton vérifié, fichier relu et revérifié, puis une transaction avec `pg_advisory_xact_lock` propre à l'import, existence revérifiée sous le verrou, créations par les sortes, journal `import.done` (objet `import`, sorte et nombres, jamais une valeur du fichier ; libellé dans `tests/interventions/test_journal_labels.py`) ; une erreur et rien n'est créé ;
  - tests d'abord dans `tests/tables/test_import_flow.py` : une erreur crée 0 ligne (SC-004) ; « déjà présentes » comptées sans erreur ; renvoyer le même fichier n'ajoute rien ; jeton absent, faux, expiré, d'un autre compte, d'une autre sorte ou d'un autre fichier ; fiche créée entre la vérification et l'import ; deux imports en même temps (deux connexions) ; seconde connexion qui prend le verrou du compteur des chantiers entre deux lignes de la vérification ; stock égal à la somme des mouvements ; 1 000 lignes valides en moins de 30 s (SC-004, en CI).
- [X] T037 [US6] Modèles à télécharger `apps/tables/imports/templates.py` et vue `tables:import_template` (`/tableaux/import/modele/<sorte>.<format>`) : colonnes déduites des sortes, une ligne d'exemple fictive, consignes ; .xlsx et CSV ; sorte ou format inconnu : 404 ; tests dans `tests/tables/test_import_views.py` (un modèle relu par `reading.py` donne exactement les colonnes déclarées).
- [X] T038 [US6] Vues `apps/tables/views_import.py` (`tables:import`, `tables:import_check`, `tables:import_run`) et gabarits `apps/tables/templates/tables/import.html` et `_preview.html` (FR-020, FR-026, FR-028) : trois sortes en cartes avec leurs modèles et les limites annoncées ; aperçu en zone HTMX ou page entière sans JavaScript (le fichier se choisit de nouveau pour importer) ; erreurs dans un tableau (ligne, colonne, raison), chaque raison liée à sa ligne ; « Importer » seulement sans erreur ; après l'import, redirection avec le résumé (« 20 articles créés, 0 déjà présents ») ; Bureau et technicien 403 ; tests dans `tests/tables/test_import_views.py` et `tests/tables/test_access.py`.
- [X] T039 [US6] Mesure du pire cas de l'import dans le kit `outils-f15` (port 8806 ; tâche T4 de la revue, R4) : 5 000 lignes de chaque sorte, « Vérifier » et « Importer » chacun sous 60 s ; mesure notée [measured] dans `specs/021-tableaux-statistiques/plan.md` ; sinon la limite de D-341 est abaissée à la valeur tenue (`docs/project/decisions.md`, spec, contracts, page d'import).

**Checkpoint** : les six histoires fonctionnent seules ; le lot est complet.

---

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T040 SC-007 mesuré au kit avec `seed_volume` (5 000 interventions, 500 chantiers, données fictives) : chaque tableau et les statistiques en moins de 2 s ; mesures dans `docs/plans/current.md`.
- [X] T041 E2E `tests/e2e/test_tables.py`, en polices de la CI :
  - Bureau : menu, « Chantiers », filtre « En retard », tri, page, export ; « Sans bon reçu » ; changement de mois ; « À facturer » ; « Entretiens à venir » ;
  - Direction : statistiques ; import (vérifier un fichier avec des erreurs, corriger, importer), aperçu HTMX sans erreur de console (leçon `htmx-abort-console-error`) ;
  - technicien : rien au menu, 403 ;
  - axe au bureau (1280 × 800) et au téléphone (375 px) ; au téléphone, le tableau défile dans son cadre, jamais la page ;
  - aucun défilement horizontal à 320 px avec le pire cas fixe (« W » puis 29 « m ») dans un nom de chantier, un nom de client et une raison d'erreur de l'aperçu.
- [X] T042 `tests/test_data_intact.py` : `LAST_DEPLOYED` passé à la version en service, relevée comme le dit sa docstring (mise en ligne de la PR 62, T005) ; relu à la livraison (T049).
- [X] T043 Converge (`/speckit-converge`) : le code comparé à la spec, au plan et aux tâches ; tâches ajoutées à `specs/021-tableaux-statistiques/tasks.md` si un écart reste.
- [X] T044 Documentation dans `docs/` :
  - `docs/project/decisions.md` (D-345 à D-349, et D-341 si T039 l'abaisse) ;
  - `docs/security/threat-model.md` (TM-085 à TM-089, écrites comme le plan les amende : réception en mémoire, defusedxml, lignes vides) et `docs/security/controls.md` ;
  - `docs/design/look-noir-premium.md` (classes `tbl-`, graphiques, aperçu de l'import) ;
  - `docs/operations/runbook.md` : import par la Direction (modèles, limites, que faire d'un aperçu en erreur, import refait après un déploiement) ; aucune étape du serveur ;
  - `docs/architecture/overview.md` (`apps/tables`, `hours.many`, lignes « À facturer » partagées, defusedxml dans l'image) ;
  - `docs/plans/backlog.md` (F15) et `docs/plans/current.md` (section du lot, état des tests et de la CI).
- [X] T045 SC-001 : correspondance des colonnes des tableaux avec celles des deux fichiers Excel actuels, préparée hors Git (`.local/`) depuis le dossier Drive privé lu par le connecteur, pour la validation par le client au premier usage ; si le Drive ne décrit pas ces colonnes, point ouvert noté dans `docs/plans/current.md`.
- [X] T046 Look, avec le kit `.local/recette-look/outils-f15/` (port 8806) :
  - données de la recette et captures pour les écrans du lot ;
  - planches côte à côte : statistiques à côté de la maquette 03 du tableau de bord ; un tableau au bureau et au téléphone ; l'aperçu de l'import avec des erreurs ; page des statistiques en niveaux de gris (SC-006) ;
  - planches dans `.local/recette-look/planches-f15/`, regardées une à une avant d'en parler, chemins envoyés à la session principale ;
  - conteneurs du kit arrêtés.
- [X] T047 Contrôles complets, résultats dans `docs/plans/current.md` :
  - `ruff check`, `ruff format --check` ; suite complète et couverture (au moins 85 %) ; E2E dans les polices de la CI ;
  - Bandit (commande de la CI) ; `makemigrations --check` (aucune migration) ; contrôle des migrations ; contrôles du socle (`PYTHONUTF8=1`) ; `uv lock --check` ;
  - recherche des noms réels (comptes seulement) ;
  - Gitleaks sur un clone nu avant le premier envoi.
- [X] T048 Revue GStack (`/gstack-review`, en ligne) jusqu'à une revue propre ; QA au navigateur sur le kit `outils-f15`, avec SC-002 chronométré (chantiers en retard trouvés depuis le menu en moins de 30 s) ; résultats dans `docs/plans/current.md`.
- [X] T049 Livraison (D-078) de la branche `f15-tableaux`, PR et run notés dans `docs/plans/current.md` :
  - envoi de la branche, puis PR ;
  - CodeQL en analyse complète : la CI lancée à la main sur la branche, puisque l'analyse incrémentale d'une PR peut manquer une alerte ;
  - commentaires lus une fois et corrigés ;
  - branche à jour avec `main` (`LAST_DEPLOYED` relu), puis `gh pr merge --auto --merge` ;
  - message de jalon à la session principale ;
  - aucune étape du serveur, donc pas de note de relais.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)** : T001 d'abord (le lot part de `main` à jour) ; T002 à T005 ensuite, T004 et T005 en parallèle.
- **Foundational (Phase 2)** : après la mise en place ; bloque toutes les stories. T006 avant T009 à T012 (adresses et rubrique) ; T007, T008, T010, T013 et T014 en parallèle.
- **User Stories (Phases 3 à 8)** : après les fondations ; dans l'ordre des priorités pour une seule session (US1, US2, puis US3 à US6).
- **Polish (Phase 9)** : après les stories voulues ; T049 en dernier.

### User Story Dependencies

- **US1 (P1)** : fondations seulement (T010 à T013).
- **US2 (P1)** : fondations seulement.
- **US3 (P2)** : fondations seulement.
- **US4 (P2)** : fondations, dont T014 pour « À facturer ».
- **US5 (P2)** : fondations ; reprend les fonctions des tableaux pour les heures (US3) et la rentabilité (US1) : US1 et US3 avant US5.
- **US6 (P2)** : fondations et T004 (defusedxml) ; indépendante des tableaux.

### Within Each User Story

- Tests écrits d'abord et vus en échec, puis la source, puis le tableau et la vue, puis l'export.
- Requêtes épinglées avant de passer à la story suivante.
- Un commit local par tranche ; envoi seulement quand la PR est prête (T049).

### Parallel Opportunities

- Mise en place : T004 et T005.
- Fondations : T007, T008, T010, T013, T014 (fichiers différents).
- Dans chaque story, les tâches de tests marquées [P].
- US6 (dossier `imports/`) est indépendante des tableaux et pourrait avancer en parallèle d'US1 à US4 avec une seconde session ; ce lot n'en a qu'une (une seule écriture à la fois par fichier).

---

## Parallel Example: Foundational

```text
Task: "T007 Frontières dans tests/test_boundaries.py"
Task: "T010 Colonnes et tableau dans apps/tables/columns.py"
Task: "T013 SiteHours.many dans apps/timesheets/sites.py"
Task: "T014 Lignes « À facturer » partagées dans apps/interventions/billing.py"
```

## Parallel Example: User Story 6

```text
Task: "T031 Aide tests/tables/files.py"
Task: "T032 apps/tables/imports/values.py et tests/tables/test_values.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 et Phase 2.
2. Phase 3 (US1) : le tableau « Chantiers », ses droits et son export.
3. **Arrêt et vérification** : US1 seule, au kit.

### Incremental Delivery

1. Fondations, puis US1 et US2 (P1) : les deux fichiers Excel suivis aujourd'hui sont remplacés.
2. US3 et US4 : les autres tableaux du bureau.
3. US5 : les statistiques de la Direction.
4. US6 : la reprise des fichiers.
5. Une seule PR pour le lot (plan, « Chaîne de production ») : chaque tranche est un commit local vert ; envoi et fusion automatique à la fin (T049).

### Parallel Team Strategy

Une seule session écrit ce lot. Avec deux sessions, US6 (import) irait dans une seconde session après les fondations, sans fichier commun avec les tableaux sauf `apps/tables/urls.py`, `tests/tables/test_access.py` et `site.css`, à fusionner avec soin.

---

## Notes

- Quota relu (`get_usage`) à chaque tranche : à 95 %, aucune étape longue ; à 96 % ou sur ordre de la session principale, arrêt propre (commit local, `docs/plans/current.md` à jour et commité, kit arrêté, rapport de cinq lignes).
- Données fictives seulement ; aucun nom du client, aucun hôte ni adresse dans Git, les tests ou les captures ; aucun accès au dev partagé.
- Aucune constante nommée `*_KEY = "..."` ; aucun attribut `style` ; graisse au plus 700 ; commentaires `{# #}` de Django sur une seule ligne.
- Ne pas modifier le code pendant qu'une suite d'essais tourne sur la copie de travail ; jamais deux suites en même temps.

## Phase 10: Convergence

- [X] T050 Dire dans l'aperçu de l'import des chantiers qu'un chantier créé à la main pendant l'import attend la fin de celui-ci (verrou du compteur, numéros sans trou) : `announce` de `apps/tables/imports/worksites.py`, essai dans `tests/tables/test_import_kinds.py` per plan: revue technique, pannes réalistes (plan.md, Step 0) (partial)
- [X] T051 Écrire dans `specs/021-tableaux-statistiques/spec.md` (FR-019) et `docs/project/decisions.md` (D-349) que la ligne d'exemple du modèle laissée telle quelle est refusée à la vérification (`apps/tables/imports/base.py`, `EXAMPLE`), pour qu'aucune donnée fictive n'entre dans les données réelles per FR-019 (unrequested)

## Phase 11: Lot L7 — rangs 7 et 8 du plan des manques (22.12.2026)

**But** : « Sans bon reçu » avec les colonnes du tableau Excel du client, et la reprise de ce tableau par une quatrième sorte d'import (D-470 à D-479).

**Ordre après la revue technique du rang 7** (plan.md, 22.12.2026) : T053, puis T057 avant T054 ; T058 après T057 ; T059 et T061 après T054 (T061 avec T055) ; T060 après T059 ; T056 en dernier.

**Test indépendant** : le scénario 5 de l'US6 et les essais de « Sans bon reçu » (colonnes, particuliers et closes cachés par défaut).

- [X] T052 [US2] Colonnes Date, Travail et N° de facture, particuliers et interventions closes cachés par défaut, filtres « Clients » et « État » dans `apps/tables/sources/no_order.py` ; essais dans `tests/tables/test_sources.py` (D-470, D-471)
- [x] T053 [P] [US6] Essais d'abord dans `tests/tables/test_import_kinds.py` : colonnes du modèle et longueurs, client inconnu et homonymes refusés, date à venir (jour suisse) et d'avant 2000 refusées (D-474), travail vide ou de plus de 5 000 caractères refusé, travail en description et objet vide (D-478), numéro de facture hors de la règle de la saisie refusé (« =1+1 », 41 caractères ; D-045), intervention déjà présente avec un travail écrit autrement en majuscules ou accents (D-473), doublon dans le fichier, création close « Terminée » ou « Facturée » avec sa référence, numéro de l'année de la date et demande datée du jour d'intervention (D-476), rendez-vous d'un jour sans intervenant, immeuble repris ou créé, lieu « Lieu non précisé » créé une seule fois par immeuble (D-475), journal « Importée », lectures fixes du `look_up` (deux requêtes, même nombre pour 3 et 30 lignes)
- [x] T054 [US6] Sorte « Interventions sans bon » (`interventions`) dans `apps/tables/imports/interventions.py` (data-model.md « Interventions sans bon ») et `flow.KINDS` ; création par `create_closed_intervention` (T057, D-476) au lieu « Lieu non précisé » (D-475) ; ligne d'exemple du modèle : date passée écrite en texte, numéro de facture conforme (FR-019)
- [x] T055 [US6] Page de l'import, modèle téléchargeable et résumé pour la quatrième sorte (`apps/tables/templates/tables/import.html`, `apps/tables/imports/templates.py`) ; essais dans `tests/tables/test_import_views.py` et `tests/tables/test_import_flow.py` (tout ou rien, refus du Bureau et du terrain)
- [x] T056 [US6] Parcours E2E du scénario 5 au bureau et au téléphone (`tests/e2e/test_tables.py`), puis revue GStack du diff
- [x] T057 [US6] Essais d'abord dans `tests/interventions/test_closed_creation.py`, puis `create_closed_intervention(*, actor, requester, location, description, day, invoice_ref="")` dans `apps/interventions/services.py` : compte du bureau contrôlé ; « Terminée » sans référence, « Facturée » avec ; référence par la règle de la saisie, déplacée de `apps/interventions/billing.py` dans `apps/interventions/text.py` (messages inchangés) ; numéro `allocate_number(day)` de l'année de la date ; demande datée du début du jour d'intervention (heure suisse) ; rendez-vous d'un jour « Toute la journée », sans intervenant ; une seule entrée de journal `intervention.import`, libellé « Importée » dans `apps/interventions/views_billing.py` ; ni entrée de création ni de statut ; aucune notification ; seuls `apps/tables/imports/interventions.py` et `services.py` la nomment (`tests/test_boundaries.py`) ; essais actuels de la facturation et des libellés inchangés et verts (D-476, D-478, D-045 ; revue technique R11 à R13, R18)
- [x] T058 [US5] Interventions importées (entrée `intervention.import`) hors des « Interventions demandées » et des délais dans `apps/tables/stats.py`, en une requête de plus ; essais dans `tests/tables/test_stats.py` : séries actuelles inchangées, importée exclue, même nombre de requêtes pour 3 et 30 importées (D-477 ; revue technique R14)
- [x] T059 [US6] Annonces de l'aperçu de la sorte `interventions` (`announce`, une requête, rien gardé sur la sorte) : lignes qui ressemblent à une intervention de Fildeau (même client, immeuble et jour de « Suivi », ou même numéro de facture sans majuscules ; 20 numéros de ligne au plus, puis le nombre), « N interventions sans numéro de facture entreront dans « À facturer ». », attente des créations à la main seulement avec des lignes de l'année en cours ; consigne du modèle ; essais dans `tests/tables/test_import_kinds.py` et `tests/tables/test_import_concurrency.py` (D-479 ; revue technique R12, R16, R17)
- [x] T060 Mesurer 5 000 lignes fictives de la sorte `interventions` dans le kit local : « Vérifier » et « Importer » chacun sous 60 s, noté [measured] dans `plan.md`, sinon abaisser D-341 (revue technique R4 et P1 du rang 7)
- [x] T061 [US6] Titre de la page de l'import sans nombre (`apps/tables/templates/tables/import.html`, docstring de `apps/tables/views_import.py`) ; essais des modèles et de la page tirés de `flow.KINDS` (`tests/tables/test_import_views.py`) ; contrat des adresses avec la sorte `interventions` (`specs/021-tableaux-statistiques/contracts/routes.md`) (FR-018 ; revue technique A6)

## Phase 12: Cahier de recette de la recette finale (22.12.2026)

- [x] T062 [US6] Après un import de chantiers, nombre des chantiers qui attendent leurs étapes et lien vers les chantiers en préparation (FR-031, cahier de recette V13) : `waiting()` dans `apps/tables/imports/worksites.py`, `?importe=chantiers` après « Importer », avis dans `apps/tables/templates/tables/import.html` ; essais dans `tests/tables/test_import_views.py`
- [x] T063 [US1] Tableau vide : « rien encore » distinct de « rien pour ces filtres » pour les cinq tableaux (cahier de recette ; cas limites de `spec.md`) : `Table.nothing` dans `apps/tables/columns.py`, `Listing.anything` et `empty_text` dans `apps/tables/listings.py` (lu seulement pour une page vide, une requête), `anything()` dans chaque source de `apps/tables/sources/`, « Sans bon reçu » sans « ont leur bon de travail » ; essais dans `tests/tables/test_empty.py`

## Phase 13: Relecture du vrai Safari d'iPhone (lot L7, 22.12.2026)

- [x] T064 [US5] Graphiques au téléphone (R-15, FR-016) : variante `phone` de chaque graphique dans `apps/tables/charts.py` (une rangée par libellé, valeurs au bout de la ligne, libellé après l'axe zéro), gabarit `tables/_svg.html`, chiffres sous « Voir les chiffres » (`tables/_chart.html`, affichés au bureau), mots simples des délais et nom du chantier d'abord (`apps/tables/stats.py`) ; essais `tests/tables/test_charts.py`, `tests/tables/test_stats.py`.
- [x] T065 [US1] Tableaux au téléphone (R-16, R-17) : titre de colonne de chaque cellule (`Cell.label`, `Cell.absent` dans `apps/tables/columns.py`, `data-label` dans `tables/_table.html`), cartes et filtres repliés (`tables/table.html`, `site.css`), nombre de filtres appliqués (`apps/tables/views.py`) ; essais `tests/tables/test_phone.py`.
- [x] T066 [US1] Petits textes (R-87 à R-89) : lien en haut de sa rangée, case des filtres sans place vide au téléphone, « N'importe quand », heures groupées par milliers (`minutes_text`) ; essais `tests/tables/test_phone.py`.

## Phase 14: Relecture de l'iPad et de la session principale (lot L7, 22.12.2026)

- [x] T067 [US1] Tableaux dans la règle commune des listes (D-572) : `Table.cards` dans `apps/tables/columns.py` (« Heures par mois » à `False` dans `apps/tables/sources/hours.py`, première colonne fixe à toute taille), cartes et filtres jusqu'à 1023 px dans `apps/core/static/core/site.css`, exports et leur phrase sous la liste dans `apps/tables/templates/tables/table.html` ; essais `tests/tables/test_phone.py` et E2E à 375, 820 et 1280 px dans `tests/e2e/test_tables.py`
- [x] T068 [US5] Tuiles et graphiques des statistiques (D-571) : mois au-dessus des tuiles, titres courts, délais avec leur unité (`_delay_tile` dans `apps/tables/stats.py`), rien au-dessus d'une barre vide (`_bar_text` dans `apps/tables/charts.py`) ; essais `tests/tables/test_stats.py` et `tests/tables/test_charts.py`
- [x] T069 Réserve unique de la rentabilité (D-573) : `finance.PROFIT_RESERVE` sous le tableau « Chantiers » et le graphique des statistiques, à la fusion du groupe 2
- [x] T070 « État » (décision 27) dans « Sans bon reçu » et « Entretiens à venir » ; aide de la recherche avec le mot de la colonne (« demandeur », V-F12) ; « Sans bon reçu » : « Intervention », « Reçue depuis », carte « Demande reçue depuis », export « Date » (D-586) dans `apps/tables/sources/no_order.py`, `maintenance.py`, `to_invoice.py` et `apps/tables/columns.py` (`card_label`, `export_label`)
- [x] T071 Pages des tableaux : une seule recherche (décision 15, D-140, `{% block top_search %}` vide dans `T/table.html`), changement de page aussi au-dessus de la liste (décision 9, gabarit commun de L8 `interventions/billing/_pages.html` avec `at_top`), « Heures supplémentaires » et « Suppl. » au téléphone (décision 23, `Column.short_label`, `T/_head_label.html`), « Avancement » sur une ligne
- [x] T072 Import : « Vérifier » et « Importer » en pilule bleue avec la coche (décision 5, D-366), la phrase « Rien n'est encore enregistré à cette étape. » sous la pilule (`T/import.html`, `T/_preview.html`)
