---

description: "Liste des tâches du lot F12 : géolocalisation et véhicules"
---

# Tasks: Géolocalisation et véhicules

**Input**: Design documents from `specs/019-geolocalisation-vehicules/`

**Prerequisites**: plan.md (revue technique R1 à R9 comprise), spec.md, research.md, data-model.md, contracts/routes.md, contracts/positions.md, quickstart.md, checklists/ (dont `securite-confidentialite-exploitation.md`, relue)

**Tests**: obligatoires (constitution, principe IV) : chaque règle a son test, y compris négatif, écrit avant le code et en échec avant lui. Tests unitaires et d'intégration sur PostgreSQL 18 réel, dans le conteneur jetable du lot (image `fildeau-dev`) ; parcours E2E contre le serveur de test de Django (`live_server`), avec les polices de la CI (image `fildeau-dev-cifonts`). Aucun test ne sort sur le réseau : la garde de T005 fait échouer tout appel du transport réel de la conversion, et les tuiles des E2E sont servies par `page.route`.

**Organization**: tâches groupées par story, dans l'ordre des tranches du plan (« Tranches d'implémentation » 1 à 8) et de la stratégie de parallélisation de la revue : purge isolée et jour ouvré déplacé d'abord, puis `fleet` ; les alertes (US3) après la fusion de F6 et F9 dans `main`. « Rn » renvoie à research.md, « revue Rn » au registre des décisions de la revue technique (plan.md, R1 à R9, questions D3 à D11), dont les tâches T1 à T13 sont reprises ici (T1 : T018 ; T2 : T033 ; T3 : T008 ; T4 : T014 ; T5 : T011 ; T6 : T004, T015, T047, T048 ; T7 : T007 ; T8 : T038, T039 ; T9 : T030 ; T10 : T028 ; T11 : T006 ; T12 : T005, T022 ; T13 : T043). « CHKnnn » renvoie à la checklist relue.

Champs du data-model cités ainsi : `Vehicle.<champ>`, `DeadlineNotice.<champ>`, `GeocodedAddress.<champ>`, `Position.<champ>`, `FleetSettings.<champ>` (tables du même nom dans data-model.md) et `Notification.vehicle` (« Notification (app `notifications`, existante) ») ; les contraintes sont celles de data-model.md, jamais recopiées ici.

Contraintes du lot : aucune étape urgente sur le serveur, seulement l'étape `files` sans urgence après la fusion (Phase 10) ; la réception des positions reste coupée jusqu'à l'activation par JP (runbook) ; migrations additives et compatibles avec la version en service (D-071) ; aucun hôte, aucune adresse IP, aucun nom du client ni aucun nom tiré des maquettes dans Git, les tests ou les captures (adresses publiques ou fictives seulement) ; aucun coût, aucun compte ; fusionner `origin/main` souvent (conflits de documents : garder les deux côtés).

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance)
- **[Story]** : US1 à US6 de la spec

## Phase 1: Setup

- [X] T001 Relevé D-078 de la PR 52 (correctif T4, fusion `f6a1a92`) dans `docs/plans/current.md`, d'après le résumé du run « Déployer le dev partagé » de ce commit (`gh run view`) : déploiement fait ou « Rien à faire », ligne `RESULT`, sonde, version en service ; ni hôte ni adresse. Une fois en ligne : message court à la session principale (commit de fusion, empreinte), qui refait l'étape 1 de l'installation de la préproduction
- [X] T002 Fusionner `origin/main` dans `f12-geolocalisation-vehicules` (conflits de documents : garder les deux côtés, numéros de décisions et de menaces de chaque lot) ; relancer les tests touchés par la fusion
- [X] T003 Relire les points d'appui du tableau « Ce qui existe déjà » du plan (Step 0, A) : `apps/interventions/planning.py` (`today`, `open_weekdays`, `working_days`, `_week_assignments`, `office_week`), `apps/interventions/sites.py` et `apps/worksites/provider.py` (`spans`, `SiteSpan`), `apps/interventions/closures.py`, `apps/notifications/worksites.py` (`working_day`, `notify_late_steps`), `apps/core/working_hours.py` et `apps/interventions/availability.py` (`company_hours`, `DayHours`), `apps/directory/models.py` (`Building.normalized_key`), `apps/core/policies.py`, `apps/core/middleware.py`, `apps/core/audit.py`, `apps/core/search.py`, `apps/core/sections.py`, `apps/core/templates/base.html`, `apps/core/urls_soon.py`, `apps/core/management/commands/purge_expired.py`, `apps/notifications/models.py`, `apps/notifications/services.py`, `apps/notifications/management/commands/notifications_tick.py`, `deploy/compose.yaml`, `tests/test_boundaries.py`, `tests/test_access_inventory.py`, `tests/conftest.py`, `tests/e2e/shell.py`
- [X] T004 Créer l'app `apps/fleet/` (`__init__.py`, `apps.py` avec `FleetConfig`, `urls.py`, `views.py`, `templates/fleet/`, `static/fleet/`), l'inscrire dans `config/settings.py` entre `apps.documents` et `apps.notifications` ; copier Leaflet 1.9.4 depuis l'archive npm vérifiée (registre npm, intégrité sha512 ; empreintes publiées par Leaflet) dans `apps/fleet/static/fleet/leaflet/` : `leaflet.js`, `leaflet.js.map`, `leaflet.css`, `images/`, `LICENSE`, et un `package.json` réduit au nom, à la version et à la licence de celui de l'archive (CHK037, revue R6) ; aucun fichier d'un autre paquet — fait : `.gitattributes` garde ces fichiers tels quels (`-text` : `leaflet.css` et `LICENSE` ont des fins de ligne CRLF ; sans cela, Git les convertirait et l'empreinte publiée ne correspondrait plus)

## Phase 2: Foundational (bloque toutes les stories)

**Purpose**: garde-fous et socle communs ; rien de visible pour l'utilisateur, sauf le menu.

- [X] T005 [P] Garde réseau automatique dans `tests/conftest.py` (revue R9) : tout appel du transport réel de la conversion (`apps/fleet/geocoding.py`) lève une erreur ; fixture d'un faux transport enregistreur (hôte, chemin, paramètres, en-têtes de chaque demande) pour SC-003 ; test de la garde elle-même dans `tests/fleet/test_network_guard.py`
- [X] T006 [P] Contrat de non-régression (revue R8, écrit avant toute modification et vert avant comme après) : menu et « Accès rapide » de chaque rôle inchangés sauf l'entrée « Géolocalisation » (`tests/core/test_shell.py`, `tests/interventions/test_home_phone.py`), valeur littérale, octet pour octet, de la politique de contenu des autres pages (`tests/core/test_security_headers.py`), comportement de `working_day` et d'`office_week` (`tests/interventions/test_planning_service.py`)
- [X] T007 [P] Isoler chaque crochet de l'effacement de la nuit (revue R7) : test d'abord dans `tests/core/test_purge.py` (un crochet en erreur, le suivant tourne, journal avec l'app et le type seulement, code de sortie non nul), puis `apps/core/management/commands/purge_expired.py`
- [X] T008 [P] Déplacer `working_day` de `apps/notifications/worksites.py` vers `apps/interventions/planning.py` (revue R3), même corps, importée sous le même nom par `apps/notifications/worksites.py` ; tests des retards des chantiers inchangés et verts
- [X] T009 Modèles dans `apps/fleet/models.py`, tests des contraintes d'abord dans `tests/fleet/test_models.py` : `Vehicle` (data-model.md `Vehicle.name`, `Vehicle.plate`, `Vehicle.driver`, `Vehicle.service_due`, `Vehicle.inspection_due`, `Vehicle.tracker_id`, `Vehicle.retired_at`, `Vehicle.created_at`, `Vehicle.updated_at` ; contraintes `fleet_vehicle_plate_in_fleet` et `fleet_vehicle_tracker_in_fleet`), `DeadlineNotice` (data-model.md `DeadlineNotice.vehicle`, `DeadlineNotice.deadline`, `DeadlineNotice.due`, `DeadlineNotice.stage`, `DeadlineNotice.created_at`, unicité), `GeocodedAddress` (data-model.md `GeocodedAddress.key`, `GeocodedAddress.country`, `GeocodedAddress.outcome`, `GeocodedAddress.latitude`, `GeocodedAddress.longitude`, `GeocodedAddress.retry_after`, `GeocodedAddress.converted_at`, `GeocodedAddress.last_used` ; coordonnées si et seulement si `placed`), `Position` (data-model.md `Position.vehicle`, `Position.day`, `Position.measured_at`, `Position.latitude`, `Position.longitude`, `Position.received_at` ; unicité du véhicule et du jour), `FleetSettings` (data-model.md `FleetSettings.reception_on`, `FleetSettings.informed_on`, `FleetSettings.rules_confirmed`, `FleetSettings.changed_at`, `FleetSettings.changed_by`, `FleetSettings.deadlines_checked_at` ; une seule ligne ; « activée ⇒ date d'information et règlement confirmé »)
- [X] T010 Migration `apps/fleet/migrations/0001_initial.py` (cinq tables, additive) ; `tests/test_migration_safety.py` et `makemigrations --check` verts
- [X] T011 Routes et vues protégées vides dans `apps/fleet/urls.py` et `apps/fleet/views.py` (les douze routes de contracts/routes.md, politique déclarée sur chaque vue : `office`, `direction`, publique pour `fleet:tracker`, POST seul et sans session pour elle) ; `config/urls.py` monte `fleet` sous `/geolocalisation/` à la place de `soon:geolocalisation` (`apps/core/urls_soon.py`, `SOON`) ; `tests/test_access_inventory.py` : `fleet:tracker` dans `EXPECTED_PUBLIC` et seule vue exemptée du jeton CSRF de toute l'application (revue R5)
- [X] T012 [P] Frontières dans `tests/test_boundaries.py` : entrées `FORBIDDEN` (aucune app du dessous n'importe `fleet`), `FLEET_DOORS` (les notifications ne lisent que `apps.fleet.deadlines`), `FLEET_LINKS` (seuls `apps/core/templates/base.html` et `apps/core/sections.py` nomment `fleet:map` et `fleet:vehicles`) — fait ; l'assertion « le test ne passe pas à vide » de `FLEET_DOORS` (notifications/fleet.py lit bien `apps.fleet.deadlines`) arrive avec T035
- [X] T013 Menu et rubrique dans `apps/core/templates/base.html` et `apps/core/sections.py` : entrée « Géolocalisation » (icône `i-pin`) vers `fleet:map`, onglets « Carte du jour » et « Véhicules », tuile de l'« Accès rapide » (règle explicite sur la tuile) ; aucune pour un technicien ; page « bientôt » de la rubrique retirée ; tests dans `tests/core/test_shell.py` (avec T006)
- [X] T014 Politique de contenu (revue R4) : fonction `content_security_policy(img_sources=())` dans `apps/core/middleware.py`, la constante actuelle en découle (même valeur, test de T006) ; constante `TILES` dans `apps/fleet/views.py` (modèle d'adresse, origine, mention « © swisstopo », `minZoom` 8, `maxZoom` 18, `maxNativeZoom` 16), seule écriture de l'hôte des tuiles ; la vue de la carte pose sa politique avec `img-src` élargi à l'origine de `TILES` ; `tests/fleet/test_map.py` : l'en-tête de la carte ne diffère de celui d'une autre page que par cette origine dans `img-src`, et `Permissions-Policy` reste `geolocation=()`
- [X] T015 [P] Test des empreintes de Leaflet dans `tests/fleet/test_leaflet_files.py` (revue R6, CHK037) : SHA-256 de chaque fichier copié, `package.json` réduit (nom `leaflet`, version 1.9.4, licence BSD-2-Clause, aucune dépendance) ; chaque `url()` de `leaflet.css` et le `sourceMappingURL` de `leaflet.js` existent (manifeste des fichiers statiques)

**Checkpoint**: socle prêt ; `pytest -m "not e2e"` vert ; la rubrique ouvre une page vide protégée.

## Phase 3: User Story 1 - Voir où l'équipe travaille aujourd'hui (Priority: P1) 🎯 MVP

**Goal**: la carte du jour et sa liste montrent exactement les lieux que le planning de l'équipe montre aujourd'hui.

**Independent Test**: avec des données fictives, deux interventions planifiées aujourd'hui à deux adresses suisses, une en France voisine et une étape de chantier du jour donnent quatre lieux dans la liste et quatre repères ; une intervention de demain et une annulée n'apparaissent pas (spec, US1).

- [X] T016 [P] [US1] Tests puis `team_day(day)` ajoutée en fin de `apps/interventions/planning.py` : affectations et étapes de chantier que le planning montre ce jour-là, mêmes règles qu'`office_week` (jamais une annulée, intervention de plusieurs jours, étape seulement sur la ligne d'un intervenant de son équipe), dans `tests/interventions/test_team_day.py`
- [X] T017 [P] [US1] Tests puis `apps/fleet/places.py` (`places.today(day)`, `Place`) dans `tests/fleet/test_places.py` : identifiants `lieu-i-<numéro>` et `lieu-s-<étape>`, un lieu par intervention même avec deux intervenants, plage ou « Journée », titre ou chantier et étape, intervenants (prénom et initiale), état en mots, lien vers la fiche, ordre des heures, deux lectures de la base (FR-002 à FR-007)
- [X] T018 [P] [US1] Tests puis `apps/fleet/geocoding.py` (commentaire de tête : états du cache) dans `tests/fleet/test_geocoding.py` (revue R1) : fournisseurs `Swisstopo` (NPA à 4 chiffres) et `Geoplateforme` (5 chiffres), demande faite de l'adresse seule (SC-003 sur chaque demande enregistrée), contrôles des réponses (research.md R3, R4 ; boîte du pays), bornes (25 adresses, 3 s par appel, 8 s en tout, `waiting`), nouveaux essais (data-model.md `GeocodedAddress.outcome`, `GeocodedAddress.retry_after`), pause sur 429 et 403, réponse lue sur 256 Kio au plus, aucune redirection suivie, journal du serveur sans adresse, User-Agent réglable (`FLEET_GEOCODER_USER_AGENT`, défaut `geocodage/1.0`), cache (SC-002), écriture groupée dans une transaction courte hors de la transaction de la requête et deux ouvertures simultanées sans attente, une ligne par clé (data-model.md `GeocodedAddress.key`), `GeocodedAddress.last_used` noté au plus une fois par jour ; réglage `FLEET_GEOCODING` (`on` par défaut, `off` : aucune demande aux fournisseurs, seules les adresses déjà converties sont placées), posé à `off` pour le serveur des E2E de la CI (`.github/workflows/ci.yml`) et le kit du look : les données de démonstration du planning (NPA à 4 chiffres) partiraient sinon chez swisstopo (D11 : aucun test n'envoie une adresse, même fictive) ; consigné sous D-315
- [X] T019 [US1] Vue `fleet:map_data` dans `apps/fleet/views.py` (`transaction.non_atomic_requests`, `Cache-Control: no-store`) : `markers`, `unplaced`, `waiting` (contracts/routes.md) ; aucune adresse, aucun nom ni aucun texte saisi dans la réponse ; tests dans `tests/fleet/test_map_data.py`, dont deux lieux à la même adresse sous un seul repère (FR-004) et une journée fictive de 20 lieux à 20 adresses, dont une en France voisine, avec le faux transport : 20 repères dès la première ouverture et `waiting` à 0 (SC-001)
- [X] T020 [US1] Page `fleet:map` : `apps/fleet/templates/fleet/map.html` et `_place.html` (liste rendue par le serveur, zone de carte vide nommée « Carte des lieux du jour », attributs `data-` tirés de `TILES`, phrase qui renvoie à la liste, journée sans lieu dite en une phrase avec un lien vers le planning, lieux déjà introuvables marqués « Pas placé sur la carte ») ; tests dans `tests/fleet/test_map.py` (la liste est dans la page initiale : SC-010)
- [X] T021 [US1] Script `apps/fleet/static/fleet/map.js` (en `defer`, après `leaflet.js`) : demande `carte.json`, fond de carte décrit par les attributs `data-` (aucun hôte écrit dans le script, `referrerPolicy: "no-referrer"`), repère doré par adresse, lieux de `unplaced` marqués « Pas placé sur la carte » dans la liste (FR-006), cadrage de tous les repères (Genève par défaut), fenêtres faites de copies du texte de la liste (jamais de HTML reçu), toucher un lieu de la liste ouvre son repère, une seule nouvelle demande après 5 s si `waiting > 0`, phrase « La carte ne s'affiche pas ; la liste reste complète. » si les tuiles échouent
- [X] T022 [US1] E2E de la carte dans `tests/e2e/test_fleet.py` (revue R9) : lignes `GeocodedAddress` créées par le test, tuiles servies par `page.route`, aucune `securitypolicyviolation`, liste et repères (quatre lieux, dont un en France voisine), toucher un lieu, fond de carte en erreur (phrase et liste complète), page sans script (liste seule)

**Checkpoint**: US1 utilisable seule (Bureau et Direction).

## Phase 4: User Story 2 - Gérer les véhicules et leurs échéances (Priority: P1)

**Goal**: le Bureau et la Direction tiennent la liste des véhicules, leurs échéances et leur état.

**Independent Test**: le Bureau ajoute « Fourgon 1 », plaque fictive, conducteur habituel un technicien fictif, expertise dans 20 jours : « Échéance proche » ; il reporte l'expertise d'un an : « À jour », le journal garde l'avant et l'après (spec, US2).

- [X] T023 [P] [US2] Tests puis état des échéances dans `apps/fleet/deadlines.py` (`state(vehicle, today)`, FR-015 : « Échéance dépassée » dès le lendemain, « Échéance proche » à 30 jours ou moins, « À jour », « Aucune échéance saisie », date la plus proche ; data-model.md `Vehicle.service_due`, `Vehicle.inspection_due`) dans `tests/fleet/test_deadline_state.py`
- [X] T024 [P] [US2] Tests puis `apps/fleet/forms.py` dans `tests/fleet/test_vehicle_forms.py` : data-model.md `Vehicle.name`, `Vehicle.plate` (normalisée « GE 123456 », un des 26 codes des cantons, unique parmi les véhicules du parc, reprise permise après un retrait), `Vehicle.driver` (comptes actifs, ordre alphabétique), `Vehicle.service_due`, `Vehicle.inspection_due`, `Vehicle.tracker_id` (champ présent pour la Direction seulement, ignoré s'il est envoyé par le Bureau ; unique parmi les véhicules du parc)
- [X] T025 [P] [US2] Tests puis `apps/fleet/services.py` dans `tests/fleet/test_services.py` : `create`, `update` (verrou de la ligne, journal `fleet.vehicle.update` par champ, avant et après), `retire` (rien n'est effacé ; `Vehicle.retired_at`), `restore` (refusé avec un message si la plaque ou l'identifiant du traceur est repris), `IntegrityError` rendue en message ; journal `fleet.vehicle.create`, `.retire`, `.restore` (FR-017, FR-018)
- [X] T026 [US2] Vues et gabarits des véhicules dans `apps/fleet/views.py`, `apps/fleet/templates/fleet/vehicles.html`, `vehicle.html`, `vehicle_form.html` : tuiles « Véhicules du parc », « Échéances proches », « Échéances dépassées » (FR-016), lignes (nom, plaque, conducteur ou « compte désactivé », état en mots et date, chevron), lien « Véhicules retirés (n) » et `?retires=1`, fiche (identifiant du traceur montré à la Direction seulement, FR-013), ajout, modification, retrait et remise après confirmation ; tests dans `tests/fleet/test_vehicle_views.py`
- [X] T027 [US2] E2E des véhicules dans `tests/e2e/test_fleet.py` : ajout en moins d'une minute (SC-008), état, report de l'échéance, retrait puis remise au parc
- [X] T028 [US2] Recherche : `apps/fleet/search.py` (`VehicleSearch`, nom et plaque seulement, plaque comparée sans espaces, véhicules du parc, Bureau et Direction) inscrite sous « vehicules » en fin d'`ORDER` (`apps/core/search.py`) ; `tests/fleet/test_search.py` : un identifiant de traceur ne trouve rien, un technicien ne voit pas le groupe (FR-013, FR-019, revue T10)
- [X] T029 [US2] Données fictives (FR-036) : `apps/fleet/management/commands/seed_demo_fleet.py` (refusée sur un environnement protégé : `refuse_if_protected`) : trois véhicules aux noms génériques, autres que « Fourgon 1 » du quickstart (une échéance proche, une dépassée, une à jour ; plaques « GE 000001 » à « GE 000003 », conducteurs fictifs) et des lieux du jour (interventions et une étape de chantier aujourd'hui, dont une adresse publique en France voisine) ; ajoutée à `DEMO_SEEDS` de `deploy/bin/fildeau.py` après `seed_demo_worksites` ; tests dans `tests/fleet/test_seed.py`, `tests/core/test_fictitious_check.py` et `tests/ops/test_preprod_check_reset.py` (`DEMO_SEEDS` égale aux commandes présentes)

**Checkpoint**: US1 et US2 utilisables ensemble.

## Phase 5: User Story 5 - Le technicien n'a pas accès à la rubrique (Priority: P1)

**Goal**: chaque page du lot refuse le technicien ; aucune position n'est vue hors de la Direction.

**Independent Test**: un technicien fictif tente chaque adresse du lot : 403 partout ; la réception des traceurs répond 404 sans le bon secret ; la localisation reste interdite sur chaque page (spec, US5).

- [X] T030 [US5] Tests des droits dans `tests/fleet/test_rights.py` (revue T9, FR-029, FR-030, SC-006) : chaque route du lot × Direction, Bureau, technicien, personne non connectée (technicien : 403 sur chaque page ; `fleet:tracker` : 404 sans le bon secret pour tous ; Bureau : 403 sur les trois routes de la réception, ni identifiant du traceur (fiche, formulaire) ni position ; non connecté : page de connexion) ; HEAD comme GET, 405 sur une route POST seule
- [X] T031 [US5] Menu et « Accès rapide » du technicien sans la rubrique, au téléphone comme au poste ; `Permissions-Policy: geolocation=()` sur chaque page du lot, carte comprise (FR-012) ; tests dans `tests/fleet/test_rights.py`

**Checkpoint**: MVP complet (US1, US2, US5).

## Phase 6: User Story 3 - Être averti avant une échéance (Priority: P2)

**Goal**: la Direction reçoit une alerte par seuil et par date d'échéance, jamais deux fois.

**Independent Test**: expertise dans 30 jours : une alerte à chaque compte de la Direction, une seule fois ; le lendemain de l'échéance, une seconde ; aucune au Bureau ni aux techniciens (spec, US3).

**Précondition**: F6 et F9 fusionnés dans `main` (types de notification), puis T002 refait ; sinon, passer d'abord à US4 et US6.

- [X] T032 [US3] Fusionner `origin/main` après F6 et F9 ; relever le dernier numéro de migration des notifications (après `0006`)
- [X] T033 [US3] Tests puis `deadlines.pending(today)` et `deadlines.claim_due(today)` dans `apps/fleet/deadlines.py` (revue R2) dans `tests/fleet/test_deadlines.py` : alertes dues (data-model.md `DeadlineNotice.vehicle`, `DeadlineNotice.deadline`, `DeadlineNotice.due`, `DeadlineNotice.stage`), une par seuil et par date (unicité, point de sauvegarde par alerte), date reportée : nouvelles alertes (FR-021), véhicule retiré : aucune, date déjà passée : seule l'alerte « dépassée », deux passes simultanées : une alerte, `FleetSettings.deadlines_checked_at` écrit au plus une fois par heure
- [X] T034 [US3] Notifications : types `vehicle_soon` et `vehicle_overdue`, colonne `Notification.vehicle` (data-model.md), cible « fiche du véhicule » pour qui peut encore l'ouvrir, textes (cloche : nom, plaque, échéance et date ; appareil : « Échéance proche d'un véhicule » ou « Échéance dépassée d'un véhicule », aucun nom, sans deux-points) dans `apps/notifications/models.py` et `apps/notifications/services.py` ; migration générée par `makemigrations` sur le modèle fusionné (numérotée après celles de F6 et F9, jamais renommée à la main) dans `apps/notifications/migrations/` ; `tests/test_migration_safety.py` vert
- [X] T035 [US3] Tests puis `notify_deadlines(now)` dans `apps/notifications/fleet.py` et son appel par `apps/notifications/management/commands/notifications_tick.py` après les chantiers, dans son propre bloc, dans `tests/notifications/test_fleet.py` : rien avant 7 h ni un jour fermé (`planning.working_day`), une notification par alerte réservée à chaque compte actif de la Direction, aucune à un autre rôle (SC-007), échec isolé (type sur la sortie d'erreur, `RESULT fleet deadlines=failed`, code de sortie inchangé) ; `FLEET_DOORS` de T012 respecté ; ajouter l'assertion « pas à vide » de `test_notifications_read_the_fleet_only_through_its_door` (`tests/test_boundaries.py`)
- [X] T036 [US3] Avertissement de la page des véhicules pour la Direction quand le dernier contrôle réussi a plus de 26 heures (`FleetSettings.deadlines_checked_at`, research.md R8) ; test dans `tests/fleet/test_vehicle_views.py`

**Checkpoint**: alertes en place ; US1, US2, US5 inchangées.

## Phase 7: User Story 4 - Positions des véhicules, une fois les traceurs posés (Priority: P3)

**Goal**: la réception des positions est construite, coupée tant que les deux clés ne sont pas réunies, et montre la dernière position du jour à la Direction seulement.

**Independent Test**: sans secret, puis avec le secret sans activation, un envoi est refusé et rien n'est gardé ; activée en test, une position valide pendant les heures de travail apparaît pour la Direction seulement et disparaît après 30 jours ; après une coupure, tout envoi est refusé (spec, US4).

- [X] T037 [P] [US4] Réglages dans `config/settings.py` : `FLEET_TRACKER_SECRET` lu de l'environnement (tenu pour absent sous 32 caractères), `FLEET_GEOCODER_USER_AGENT` ; `deploy/compose.yaml` lit `config/trackers.env` s'il existe (`required: false`, comme `config/push.env`) ; tests de `tests/ops` verts (services `db` et `caddy` inchangés)
- [X] T038 [P] [US4] Tests de la réception dans `tests/fleet/test_tracking.py`, dans l'ordre de contracts/positions.md : 405 ; secret absent ou trop court, en-tête absent ou faux : 404 sans aucune lecture de la base ; chaîne de requête : 400 ; corps de plus de 2 048 octets, même par morceaux et sans `Content-Length` : 413 ; réception coupée : 404 ; champs invalides ou texte non UTF-8 : 400 ; traceur inconnu ou véhicule retiré : 404 ; mesure future (plus de 2 minutes) ou de plus de 30 jours : `ignored` ; hors des heures de travail (D-317 : horaires des Paramètres, fériés et fermetures, pause de midi, défaut du lundi au vendredi de 7 h à 19 h, horodatage sans fuseau tenu pour UTC) : `ignored` ; même véhicule il y a moins de 10 s : 429 et `Retry-After: 10` ; mesure plus ancienne que celle du jour : `ignored` ; sinon `ok` et position du jour créée ou remplacée (data-model.md `Position.vehicle`, `Position.day`, `Position.measured_at`, `Position.latitude`, `Position.longitude`, `Position.received_at`) ; vitesse, cap et autres champs jamais gardés ; `Cache-Control: no-store` ; SC-004
- [X] T039 [US4] `apps/fleet/tracking.py` (commentaire de tête : ordre des contrôles) et vue `fleet:tracker` (revue T8) : corps lu depuis le flux, 2 049 octets au plus, analysé par `QueryDict` de ces octets (jamais `request.POST` ni `request.body`), comparaison du secret à temps constant, enregistrement sous verrou de la ligne du jour (création concurrente départagée par l'unicité), heures de travail par `planning.working_day`, `company_hours()` et `DayHours` ; tests de T038 verts
- [X] T040 [US4] Réglage de la réception (`fleet:reception`, `fleet:reception_on`, `fleet:reception_off` ; page « Positions des véhicules », lien depuis la page des véhicules pour la Direction seulement) dans `apps/fleet/views.py`, `apps/fleet/forms.py`, `apps/fleet/services.py` et `apps/fleet/templates/fleet/reception.html` : secret « posé » ou « absent » (jamais montré), activation refusée sans secret, exigeant data-model.md `FleetSettings.informed_on` et `FleetSettings.rules_confirmed`, qui et quand (`FleetSettings.changed_at`, `FleetSettings.changed_by`), coupure à effet immédiat, journal `fleet.reception.on` (date de l'information) et `fleet.reception.off`, dernière position reçue ; tests dans `tests/fleet/test_reception.py`
- [X] T041 [US4] Affichage pour la Direction : clé `vehicles` de `carte.json` (identifiant `vehicule-<numéro>`, heure et coordonnées, aucun texte saisi : CHK018) seulement réception activée et secret posé, liste « Véhicules (positions du jour) » de la page (nom, plaque, heure), repères distincts dans `map.js` (fenêtre faite du texte de la liste) ; positions cachées dès la coupure ou le retrait du secret (CHK033) ; tests SC-005 dans `tests/fleet/test_map_data.py` et `tests/fleet/test_rights.py` (Bureau et technicien : jamais de position, même réception activée)
- [X] T042 [US4] E2E de la Direction dans `tests/e2e/test_fleet.py` : réception activée avec un secret d'essai fictif, position d'essai reçue puis montrée avec son heure ; coupure, puis 404
- [X] T043 [US4] Effacement de la nuit (revue structure D2, T13) : `tracking.purge(today)` (positions de plus de 30 jours) et `geocoding.purge(today)` (adresses converties sans usage depuis 13 mois), réunies par `FleetConfig.purge_expired` en une ligne « Géolocalisation : N position(s) et M adresse(s) convertie(s) effacée(s). » (rien quand les deux sont nuls) ; tests dans `tests/fleet/test_purge.py` (positions de 31 jours, adresses de 13 mois sans usage, nombres)

**Checkpoint**: réception construite et coupée ; aucune position sans les deux clés.

## Phase 8: User Story 6 - La rubrique au style des maquettes (Priority: P2)

**Goal**: la rubrique a l'apparence des maquettes « Noir Premium » (s1-16, s1-13) au poste et au téléphone.

**Independent Test**: les planches côte à côte (maquette | Fildeau), ordinateur et téléphone, montrent la même structure et le même style ; à 320 px, rien ne dépasse, même avec des noms très longs (spec, US6).

- [X] T044 [US6] Styles dans `apps/fleet/static/fleet/fleet.css` : couche des tuiles en gris inversée et assombrie, repères dorés, liste des lieux comme le bloc « Interventions du jour » de s1-13, tuiles de s1-13, lignes des véhicules comme celles des employés de s1-16 ; au grand écran liste à gauche et carte à droite, au téléphone carte puis liste ; cibles de 44 px ; états en mots (FR-031 à FR-033)
- [X] T045 [US6] E2E à 320 px dans `tests/e2e/test_fleet.py` (SC-009) : sur chaque écran du lot, aucun défilement horizontal et aucune cible de moins de 44 px (mesurée comme dans `tests/e2e/test_documents.py`), avec le pire cas fixe (« W » suivi de 29 « m ») dans les noms, les adresses et les plaques, lancé dans les polices de la CI (image `fildeau-dev-cifonts`) ; contrôle automatique d'accessibilité sans défaut grave
- [X] T046 [US6] Planches du look avec le kit de `.local/recette-look` (`look.sh`, port 8804, données fictives) : captures à l'échelle des maquettes, planches côte à côte s1-16 (menu, liste des véhicules) et s1-13 (tuiles, liste du jour), ordinateur et téléphone, dans `.local/recette-look/planches-f12` (hors de Git) ; regardées avant tout compte rendu, écarts corrigés ; kit arrêté après usage

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T047 [P] `docs/operations/runbook.md` : « Positions des véhicules : activation » (choix des traceurs et du fournisseur avec le client, information écrite et règlement, secret tiré au hasard sur le serveur dans `config/trackers.env` en 0600, étape `files`, mise en ligne, identifiants des traceurs par la Direction, activation, essai, coupure et retour à l'état coupé, responsable de chaque étape), « Changer le secret du fournisseur », points de l'information écrite des employés (données gardées et but, heures, durées dans la base et dans les sauvegardes, qui les voit, droit d'accès), « Mettre à jour la bibliothèque de carte » (et veille mensuelle si Trivy ne la liste pas), « Fond de carte ou conversion indisponible », ligne « Géolocalisation » de « Effacement de la nuit » (liste relue contre les crochets)
- [X] T048 [P] `docs/security/controls.md` : ligne SEC-01 (Leaflet 1.9.4, fichiers copiés et épinglés, `package.json` réduit, veille) et constat du premier passage de Trivy sur l'image de la CI (Leaflet listée ou non)
- [X] T049 [P] `docs/architecture/overview.md` : app `fleet` et dépendances externes nouvelles (tuiles de swisstopo, conversion de swisstopo et de l'IGN, traceurs coupés) ; relire D-310 à D-319 (`docs/project/decisions.md`), TM-075 à TM-079 (`docs/security/threat-model.md`) et la politique (`docs/security/policy.md`) contre le code livré
- [X] T050 `docs/plans/current.md` : état du lot F12, relevé D-078 de T001, « Pour JP » (traceurs et abonnement, fournisseur des traceurs comme sous-traitant, information écrite et règlement, secret, contact du User-Agent, format du fournisseur), suites
- [X] T051 `/speckit-converge` sur le code livré ; tâches ajoutées faites. **Reporté à la reprise** (règle d'arrêt à 93 % du quota de la semaine, JP 19.12.2026) : la revue de sécurité et la revue GStack passent avant Fait le 20.12.2026 : analyse sur `main` 4cda791 (sous-agent en lecture seule), aucun écart critique ni élevé ; tâches T057 à T064 ajoutées (Phase 11) et faites.
- [X] T052 Revue de sécurité dédiée en lecture seule (agent `enterprise-security-reviewer` : réception des traceurs, flux vers les fournisseurs, droits, politique de contenu, bibliothèque copiée) ; constats corrigés et consignés ici. Fait le 19.12.2026 : aucun constat de gravité 5 ou plus ; corrigés : réponse du géocodeur lue dans le délai de l'appel (`geocoding._read_body`, aussi constat de la revue GStack), refus neutre pour le Bureau quand le traceur d'un véhicule retiré est repris (FR-013), test prouvant qu'aucune réponse de la réception n'écrit le secret, le traceur ni une coordonnée au journal, politique et information des employés précisées (position la plus récente remplacée au fil de la journée ; NPA à 5 chiffres) ; à trancher par JP avant l'activation : garder ce remplacement ou le réduire (« Pour JP ») ; suites proposées dans `current.md` (alerte si l'effacement de la nuit échoue, CodeQL du JavaScript)
- [X] T053 **Reporté à la reprise** (règle d'arrêt à 93 % du quota de la semaine, JP 19.12.2026 ; parcours E2E à 320 px verts en attendant). QA navigateur (`/gstack-qa`) sur le kit local, données fictives : parcours du quickstart (Bureau, Direction, technicien ; poste et téléphone) ; défauts corrigés avec leur test Fait le 20.12.2026 (kit local, données fictives, `/gstack-qa` Standard) : chartes B1 à B5 et F1 à F4 conformes, aucun défaut ; rapport dans `.gstack/qa-reports/` (ignoré par Git), résumé dans `docs/plans/current.md`.
- [X] T054 Avant le premier envoi : fusion d'`origin/main` ; `ruff format --check` et `ruff check` ; Bandit avec la commande exacte du job `security` de la CI ; Gitleaks sur un clone nu de la branche ; aucun nom du client, aucun nom tiré des maquettes, aucun hôte ni aucune adresse IP dans les lignes ajoutées ; `pytest -m "not e2e"` et `pytest -m e2e` verts dans les conteneurs du lot Fait le 19.12.2026 : `origin/main` fusionnée (F9) ; ruff, Bandit (commande de la CI, code 0), Gitleaks sur un clone nu (rien de nouveau), aucun nom ni adresse dans les lignes ajoutées ; suite unitaire complète 6 513 réussis, couverture 95,76 % ; E2E de la rubrique 8 réussis à 320 px dans la police de la CI.
- [X] T055 Revue GStack du diff (`/gstack-review`, contrat vérifié), constats corrigés ; CodeQL du premier passage lu et corrigé avant d'armer la fusion Fait le 19.12.2026 : un constat informatif (réponse du géocodeur lue sans délai total), corrigé (commit 91b5854) ; contrat de la revue vérifié (SKILL_CONTRACT_MET).
- [X] T056 PR vers `main` (pourquoi, contenu, preuves, téléchargement de Leaflet : archive npm de 869 361 octets du registre npm, « Pour JP ») ; branche à jour avec `main` ; fusion automatique D-078 armée en commit de fusion après la revue propre ; état de la PR relu une fois par tranche jusqu'à la fusion (`update-branch` si BEHIND) ; à la fusion, note `fildeau-F12-geolocalisation.md` (étape `files` de la Phase 10) dans le dossier de notes partagé et message à la session principale ; message quand le lot est fini Fait : PR 57, fusionnée le 19.12.2026 (commit de fusion `4cda791`), en ligne le même soir (run 50527844927).

## Phase 10: Étapes du serveur (pour mémoire)

Aucune étape urgente : la mise en ligne D-078 suffit aux utilisateurs (migrations additives) ; sans `config/trackers.env`, la réception reste coupée. Le lot change `deploy/compose.yaml` (fichier `config/trackers.env` facultatif) et `deploy/bin/fildeau.py` (`seed_demo_fleet` dans `DEMO_SEEDS`) : une étape `files` après la fusion (runbook, « Fichiers du serveur »), sans service recréé, donc à toute heure (D-071), sans urgence ; le déploiement suivant applique `compose.yaml` sans interruption ; jusque-là, la préproduction n'a pas les véhicules fictifs. Note `fildeau-F12-geolocalisation.md` pour la session principale (T056). L'activation des positions suit le runbook, sur décision de JP et du client.

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)** : T001 et T002 d'abord ; T004 avant toute tâche de `fleet`.
- **Foundational (Phase 2)** : après le Setup ; bloque toutes les stories. T006 avant T013 et T014 (le contrat doit être vert avant les modifications) ; T009 avant T010 et T011.
- **US1 (Phase 3)** et **US2 (Phase 4)** : après la Phase 2, indépendantes l'une de l'autre (seul `apps/fleet/views.py` est partagé : en série dans une seule session).
- **US5 (Phase 5)** : après US1 et US2 (toutes les routes existent) ; complétée à chaque tranche suivante.
- **US3 (Phase 6)** : après US2 (véhicules et état des échéances), T008, et la fusion de F6 et F9 dans `main`.
- **US4 (Phase 7)** : après US2 (identifiant du traceur) et T008 (jour ouvré).
- **US6 (Phase 8)** : après US1 et US2 ; T045 refait après US3 et US4 si leurs écrans changent.
- **Polish (Phase 9)** : après les stories ; T054 à T056 en dernier, dans cet ordre.

### User Story Dependencies

- **US1 (P1)** : aucune autre story.
- **US2 (P1)** : aucune autre story.
- **US5 (P1)** : routes de US1 et US2.
- **US3 (P2)** : US2.
- **US4 (P3)** : US2 ; l'affichage complète la carte de US1.
- **US6 (P2)** : US1 et US2.

### Within Each User Story

- Tests écrits d'abord, en échec avant le code.
- Modèles, puis services, puis vues et gabarits, puis E2E.
- Chaque tranche finie : tests verts, commit, fusion d'`origin/main` si `main` a avancé, état de la PR 52 relu une fois (jusqu'à sa mise en ligne).

### Parallel Opportunities

- Phase 2 : T005, T006, T007, T008, T012 et T015 touchent des fichiers distincts.
- US1 : T016, T017 et T018 (planning, lieux, conversion).
- US2 : T023, T024 et T025 (état, formulaires, services).
- US4 : T037 et T038 (réglages, tests de la réception).
- Phase 9 : T047, T048 et T049 (documents distincts).

## Parallel Example: User Story 1

```text
Tâche : « Tests puis team_day dans tests/interventions/test_team_day.py » (T016)
Tâche : « Tests puis places.today dans tests/fleet/test_places.py » (T017)
Tâche : « Tests puis geocoding dans tests/fleet/test_geocoding.py » (T018)
```

## Parallel Example: Polish

```text
Tâche : « Runbook : activation des positions, secret, information écrite, Leaflet » (T047)
Tâche : « controls.md : SEC-01 et constat de Trivy » (T048)
Tâche : « overview.md, décisions, menaces, politique relues » (T049)
```

## Implementation Strategy

### MVP First (US1, US2 et US5)

1. Setup et Foundational.
2. US1 (carte du jour), puis US2 (véhicules), puis US5 (droits rassemblés).
3. **Arrêt et validation** : quickstart, parcours 1 à 3 et 5.

### Incremental Delivery

1. Socle → US1 → US2 → US5 : la rubrique est utile sans position (consigne : « carte et véhicules, sans position »).
2. US3 dès que F6 et F9 sont dans `main` ; sinon US4 et US6 d'abord.
3. US4 (réception construite, coupée), puis US6 (look), puis documents et livraison.

### Parallel Team Strategy

Une seule session, une seule copie : les couloirs de la revue (A : `apps/fleet` ; B : purge isolée ; C : jour ouvré puis alertes) sont faits en série, B et le début de C d'abord.

## Notes

- [P] : fichiers différents, aucune dépendance sur une tâche non finie.
- Un commit par tâche ou par groupe logique, message en français, ligne d'attribution à la fin.
- Les cases de la checklist relue portent sur les exigences ; celles-ci, sur le travail fait.
- Aucune donnée réelle : adresses publiques ou fictives, plaques « GE 0000nn », secret d'essai fictif de faible entropie.
- Analyse de cohérence (`/speckit-analyze`, 19.12.2026) : 14 constats, aucun critique, corrigés sur place : renvois au modèle de données (T009, T018, T040) ; étape `files` après la fusion (Phase 10, T056, plan, research.md R12) ; plaque du quickstart (« GE 000004 ») ; commande `seed_demo_fleet` et son test (T029, plan) ; fermetures de l'entreprise (FR-025 et cas limite, comme D-317) ; SC-001 et repère partagé (T019) ; cibles de 44 px (T045) ; identifiant du traceur caché au Bureau (T026, T030) ; ordre des contrôles (T038) ; `last_used` (T018) ; lieux non placés (T021) ; lien « Positions des véhicules » (T040) ; correspondance de T6.

## Phase 11: Convergence

Analyse du 20.12.2026 (`/speckit-converge`, T051, sur `main` 4cda791, lecture seule par un sous-agent) : aucun écart critique ni élevé ; 2 moyens, 6 faibles.

- [X] T057 Montrer le nom du conducteur habituel suivi de « compte désactivé » dans la liste des véhicules (`apps/fleet/views.py`, `tests/fleet/test_vehicle_views.py`), comme la fiche, per US2/AC6 (contradicts)
- [X] T058 Relever dans la CI de `main` si Trivy liste Leaflet, l'écrire dans SEC-01 de `docs/security/controls.md`, aligner « Mettre à jour la bibliothèque de carte » de `docs/operations/runbook.md` et garder la veille à chaque lot qui touche la carte, per plan D8/R6 et Constitution VI/VIII (partial)
- [X] T059 Lien vers le planning sur la carte du jour dans tous les cas (lieux listés, positions seules, journée vide) dans `apps/fleet/templates/fleet/map.html`, avec son test, per FR-001/FR-007/D-313 (partial)
- [X] T060 Montrer à la Direction l'état de la réception (activée ou coupée) à côté de « Positions des véhicules » sur la page des véhicules (`apps/fleet/templates/fleet/vehicles.html`, `apps/fleet/views.py`), avec son test, per plan « Véhicules » (partial)
- [X] T061 Écrire la durée réelle au pire d'un appel de conversion (résolution DNS, connexion, TLS, en-têtes, une lecture après l'échéance) dans R5 de `specs/019-geolocalisation-vehicules/research.md` et TM-079 de `docs/security/threat-model.md`, per FR-011/TM-079 (partial)
- [X] T062 Aligner `specs/019-geolocalisation-vehicules/contracts/positions.md` sur le code : 429 quand une position du même véhicule a été gardée il y a moins de 10 secondes (« gardée », pas « reçue »), per FR-028 (partial)
- [X] T063 Test de SC-001 où chaque conversion prend environ 300 ms (horloge simulée) : les 20 lieux ont leur repère dès la première ouverture ; écrire dans `docs/plans/current.md` que SC-008 (ajout en moins d'une minute) et le chargement en « 4G lente » ne sont vérifiés qu'à la main, per SC-001/SC-008/FR-032 (partial)
- [X] T064 Corriger le résumé F12 de `docs/plans/current.md` (« Pas placé sur la carte » ; pause de la conversion seulement sur 429 ou 403), per Constitution VIII (partial)
- [X] T065 Relecture du 22.12.2026 (lot L7) : la phrase décidée de V-G15 (D-439) sur la page « Positions des véhicules » même, « Fournisseur des traceurs : pas encore branché » au lieu du « code du fournisseur » ; la flèche des autres listes sur chaque lieu de la carte du jour (A-F15) ; listes vides des véhicules en carte avec l'icône, une phrase et l'action suivante (B-F13) : `apps/fleet/templates/fleet/reception.html`, `views.py`, `vehicles.html`, `static/fleet/fleet.css`
