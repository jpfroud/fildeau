# Implementation Plan: Géolocalisation et véhicules

**Branch**: `f12-geolocalisation-vehicules` (lot F12 ; dossier `specs/019-geolocalisation-vehicules/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/019-geolocalisation-vehicules/spec.md`

## Summary

Une nouvelle app Django `fleet` porte la rubrique « Géolocalisation » (adresse de l'ancienne page « bientôt ») : la carte des lieux du jour (exactement ce que le planning de l'équipe montre aujourd'hui : interventions et étapes de chantier, avec leurs intervenants), dessinée par Leaflet 1.9.4 servi par Fildeau sur la carte nationale grise de swisstopo ; les adresses sont converties par le serveur (swisstopo pour un NPA suisse, Géoplateforme de l'IGN pour un NPA français), en cache, l'adresse seule partant chez le fournisseur. Un onglet « Véhicules » gère le parc (nom, plaque, conducteur habituel, échéances de service et d'expertise, identifiant du traceur pour la Direction), avec tuiles, recherche de l'en-tête et alertes à la Direction 30 jours avant une échéance puis le lendemain d'une échéance dépassée. La réception des positions des traceurs est construite et coupée : deux clés (secret du fournisseur sur le serveur, activation par la Direction après l'information écrite des employés), heures de travail seulement, une position par véhicule et par jour, Direction seulement, effacée à 30 jours. Jamais de localisation des téléphones ; un technicien reçoit 403 partout. Aucun coût, aucun compte.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; un script de la rubrique (`fleet/map.js`, sans bibliothèque autre que Leaflet) sous la CSP stricte.

**Primary Dependencies**: Leaflet 1.9.4 (BSD-2-Clause), fichiers copiés et épinglés (research.md R1) ; aucune dépendance Python nouvelle (`http.client` de la bibliothèque standard). Registres existants : planning (`apps/interventions/planning.py`, nouvelle fonction publique `team_day`), fournisseur des chantiers (`apps/interventions/sites.py`), jours fermés (`closures.py`), horaires (`apps/core/working_hours.py`), recherche (`apps/core/search.py`), journal (`apps/core/audit.py`), notifications (`services.notify`, passe de la minute), effacement de la nuit (`purge_expired`).

**Storage**: PostgreSQL 18 ; migration `fleet/0001_initial` (cinq tables nouvelles, additive) ; migration des notifications (deux types, une colonne facultative), numérotée après celles de F6 et F9 et regénérée après leur fusion. Compatibles avec la version en service (D-071, `apps/core/migration_safety.py`).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : unitaires (normalisation et contrôles des réponses des deux fournisseurs, état des échéances, heures de travail, format OsmAnd, plaque), intégration (lieux du jour contre le planning, cache et bornes, vues, alertes, réception), droits (chaque route × Direction, Bureau, technicien, non connecté), négatifs (secret faux, réception coupée, traceur inconnu, véhicule retiré, hors heures, trop gros, trop fréquent, données dans l'adresse), données envoyées aux fournisseurs (SC-003), politique de contenu propre à la page de la carte, empreintes de Leaflet, frontières et inventaire des routes ; E2E Playwright (bureau, téléphone, 320 px au pire cas fixe « W » + 29 « m » dans les polices de la CI, axe), tuiles interceptées et conversion simulée.

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; navigateurs récents au bureau et au téléphone ; sortie HTTPS vers trois hôtes publics (tuiles depuis le navigateur ; conversion depuis le serveur).

**Project Type**: application web serveur (rendu HTML ; un script pour la carte).

**Performance Goals**: liste du jour rendue sans aucun appel extérieur (SC-010) ; données de la carte : 2 lectures de la base pour les lieux, 1 pour le cache, conversions bornées (25 adresses, 3 s par appel, 8 s en tout, research.md R5) ; page des véhicules en un nombre fixe de lectures ; réception des positions sans lecture de la base avant le bon secret.

**Constraints**: CSP du socle inchangée, sauf `img-src` de la seule page de la carte (D-319) ; `Permissions-Policy: geolocation=()` gardée sur chaque page ; aucun prix (aucun n'existe ici) ; frontières des couches (`tests/test_boundaries.py`) ; Bandit (aucun `mark_safe`, aucun `urlopen`) ; Gitleaks (aucun secret littéral, même fictif, sous un nom `*SECRET*` ou `*TOKEN*`) ; aucun nom tiré des maquettes ; lots parallèles F11 (comptes, chantiers, documents, groupes), F6 (heures, chantiers), F9 (stock, écrans du terrain) : `main` fusionnée souvent, changements hors de `fleet` réduits et regroupés.

**Scale/Scope**: une dizaine de comptes, une trentaine de lieux par jour au plus, une dizaine de véhicules ; 12 routes nouvelles ; 5 tables nouvelles ; 1 fournisseur de recherche ; 2 types de notification.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-310 à D-319) ; SC-001 et SC-002 mesurés par des tests sur données fictives | OK |
| II. Simplicité et réversibilité | Une app ; lieux calculés depuis le planning, jamais copiés ; une ligne de position par véhicule et par jour ; aucune dépendance Python ; fond de carte et conversion publics, remplaçables (un module par fournisseur) ; aucun changement du serveur pour ce lot | OK |
| III. Sécurité et confidentialité | Droits côté serveur sur chaque vue (403 technicien, Direction seule pour les positions) ; adresse seule vers les fournisseurs (testé) ; deux clés pour les positions, secret hors du dépôt, comparaison à temps constant, refus sans lecture de la base ; minimisation (ni vitesse, ni cap, ni trajet ; heures de travail ; 30 jours) ; CSP élargie aux seules images du fond de carte, sur la seule page de la carte ; menaces TM-075 à TM-079 ; flux de données inscrits à la politique (nLPD) | OK |
| IV. Tests et CI | Négatifs pour chaque refus, droits de chaque route, données envoyées aux fournisseurs, concurrence (alertes uniques, position du jour), E2E au téléphone et à 320 px ; aucun seuil abaissé, aucun contrôle retiré | OK |
| V. Chaîne de production sûre | Leaflet vérifié par deux sources indépendantes et épinglé par un test ; procédure de mise à jour écrite ; même artefact et mêmes scans ; mise en ligne du dev partagé par D-078 seulement | OK |
| VI. Exploitation et durabilité des données | Migrations additives et compatibles (D-071) ; effacement de la nuit (positions 30 jours, adresses 13 mois) ; aucun geste sur le serveur dans ce lot ; activation des positions décrite au runbook ; aucune donnée fictive sur le dev partagé | OK |
| VII. Responsabilité humaine | Traceurs, abonnement, information écrite des employés, règlement et secret : à JP et au client (« Pour JP ») ; activation par la Direction seulement ; décisions « à valider au premier usage » | OK |
| VIII. Connaissances et preuves | Spec, recherche (sources datées, vérifications à la main), modèle, contrats, tâches dans `specs/019-geolocalisation-vehicules/` ; conclusions de la revue technique intégrées ici | OK |

## Design

### Couches et registres (D-319)

`fleet` se place comme `documents` : elle lit `core`, `accounts`, `directory`, `interventions` et `worksites` ; aucune app du dessous ne l'importe (nouvelles entrées de `FORBIDDEN`). Les notifications, dernière couche, ne lisent que sa porte `apps.fleet.deadlines` (`FLEET_DOORS`) et nomment la fiche d'un véhicule. Seuls le menu (`core/templates/base.html`) et les rubriques (`core/sections.py` : rubrique ouverte, onglets, « Accès rapide ») nomment `fleet:map` et `fleet:vehicles` (`FLEET_LINKS`). La page « bientôt » de la rubrique disparaît (`urls_soon.py`, `SOON`) ; l'adresse `/geolocalisation/` reste.

Changements hors de `fleet`, réduits au nécessaire :

- `apps/interventions/planning.py` : fonction publique `team_day(day)` (ajoutée en fin de module) ;
- `apps/core/` : menu, rubriques et onglets (« Carte du jour », « Véhicules »), clé « vehicules » de la recherche, fonction de la politique de contenu (`content_security_policy(img_sources=())`, la constante actuelle en découle) ;
- `apps/notifications/` : types, colonne, cible, texte ; passe de la minute (contrôle des échéances) ;
- `config/urls.py`, `config/settings.py` (app, réglages des fournisseurs lus de l'environnement), `deploy/compose.yaml` (`config/trackers.env` facultatif), seed de démonstration.

### Modèle (data-model.md)

`Vehicle`, `DeadlineNotice`, `GeocodedAddress`, `Position`, `FleetSettings` ; deux types de notification et une colonne `vehicle`.

### Lieux du jour (`apps/fleet/places.py`, R6, FR-002 à FR-007)

`planning.team_day(day)` rend les affectations des interventions et les étapes de chantier que le planning de l'équipe montre ce jour-là (mêmes règles qu'`office_week`). `places.today(day)` en fait des `Place` : identifiant (`lieu-i-<numéro>`, `lieu-s-<étape>`), immeuble (adresse et clé normalisée), plage (`Appointment.of(i).when()` ; « Journée » pour une étape), titre (intervention) ou chantier et étape, intervenants (prénom et initiale, ordre alphabétique), état en mots (état de l'intervention ; « En retard » ou « En cours » pour une étape), lien. Une intervention avec deux intervenants est un seul lieu ; une étape avec deux intervenants de son équipe montrés ce jour-là, un seul lieu. Ordre : début (minutes, l'après-midi à midi, les étapes en tête comme « Journée »), puis numéro. Deux lectures de la base (affectations ; étapes et leurs immeubles), plus le fournisseur des chantiers.

### Conversion des adresses (`apps/fleet/geocoding.py`, R3 à R5, FR-009 à FR-011)

- `locate(buildings, *, budget)` : lit le cache pour toutes les clés (une lecture) ; pour chaque adresse sans conversion utilisable (absente, ou en échec avec `retry_after` passé), dans la limite des bornes, appelle le fournisseur du pays ; écrit le résultat (créé ou mis à jour par la clé unique) ; note `last_used` (une mise à jour groupée, une fois par jour). Rend, par clé, les coordonnées ou l'échec, et le nombre d'adresses laissées pour plus tard.
- Deux fournisseurs, une seule interface (`Swisstopo`, `Geoplateforme`) : construction de la requête (adresse seule : rue, numéro, NPA, localité ; paramètres fixes ; aucun identifiant), contrôle de la réponse (research.md R3, R4), boîte du pays.
- Transport : `http.client.HTTPSConnection(hôte fixe, timeout=3)`, `GET`, en-têtes `User-Agent` (réglage) et `Accept: application/json` seulement, réponse lue sur 256 Kio au plus, aucune redirection suivie ; 429 et 403 : pause du fournisseur en mémoire du processus (`cache` locmem), journal du serveur (type et code seulement, jamais l'adresse).
- Tests : un faux transport enregistre chaque demande (hôte, chemin, paramètres, en-têtes) : SC-003 vérifie qu'aucune ne contient autre chose que l'adresse ; aucun test ne sort sur le réseau.

### Carte (`fleet:map`, `fleet:map_data`, `apps/fleet/static/fleet/map.js`)

- La page rend la liste des lieux (serveur) et une zone de carte vide ; `leaflet.js` et `map.js` en `defer`. Le script demande `carte.json`, pose le fond de carte (`maxNativeZoom` 16, `maxZoom` 18, `minZoom` 8, `referrerPolicy: "no-referrer"`, mention « © swisstopo »), un repère doré (`circleMarker`) par adresse, cadre tous les repères (`fitBounds`, Genève par défaut), et un repère distinct par véhicule pour la Direction. Fenêtre d'un repère : clones des lieux de la liste (texte du DOM, jamais du HTML reçu). Toucher un lieu de la liste : la carte va à son repère et ouvre sa fenêtre ; chaque lieu garde son lien vers sa fiche.
- `waiting > 0` : une seule nouvelle demande après 5 s ; fond de carte en erreur : phrase « La carte ne s'affiche pas ; la liste reste complète. » ; sans script : la liste seule (aucune information n'existe seulement sur la carte).
- Politique de contenu propre à la page (R10) ; un test compare l'en-tête de la carte à celui d'une autre page : seule `img-src` diffère.

### Véhicules (`forms.py`, `services.py`, `views.py`, R11, FR-013 à FR-019)

- Formulaire : nom, plaque (normalisée « GE 123456 », canton parmi les 26 codes suisses), conducteur habituel (comptes actifs, ordre alphabétique), deux échéances (dates), identifiant du traceur (Direction seulement : champ absent pour le Bureau et ignoré s'il est envoyé).
- Services : `create`, `update` (verrou de la ligne, journal par champ, avant et après), `retire`, `restore` (refusé avec un message si la plaque ou l'identifiant est repris entre-temps) ; unicité vérifiée par le formulaire et garantie par la base (`IntegrityError` rendue en message).
- Liste : tuiles « Véhicules du parc », « Échéances proches », « Échéances dépassées » ; lignes : nom en gras, plaque et conducteur dessous (« compte désactivé » si le compte l'est), pastille d'état avec un mot et la date la plus proche, chevron ; lien « Véhicules retirés (n) » ; pour la Direction, l'état de la réception des positions et le lien vers son réglage, et l'avertissement du contrôle des échéances en retard (R8).
- Recherche : `VehicleSearch` inscrite sous « vehicules » (fin d'`ORDER`).

### Alertes des échéances (`apps/fleet/deadlines.py`, `apps/notifications/fleet.py`, R8, FR-020 à FR-022)

- `deadlines.pending(today)` : véhicules du parc dont une échéance est dans 30 jours ou moins (sans alerte `soon` pour cette date, et pas encore dépassée) ou dépassée (sans alerte `overdue` pour cette date) ; une lecture.
- `notifications/fleet.py` : `notify_deadlines(now)` : rien avant 7 h ni un jour fermé ; sinon, dans une transaction, crée les `DeadlineNotice` (`ignore_conflicts`, puis seulement celles réellement créées notifient) et une notification par alerte à chaque compte actif de la Direction ; note l'heure du contrôle réussi (au plus une fois par heure). Appelée par `notifications_tick` après les chantiers, dans son propre bloc : un échec écrit son type et `RESULT fleet deadlines=failed`, sans changer le code de sortie (R8).

### Positions des traceurs (`apps/fleet/tracking.py`, vue `fleet:tracker`, R7, FR-023 à FR-028)

- `tracking.receive(request)` applique l'ordre des contrôles du contrat (`contracts/positions.md`) et rend le code ; la vue est publique, `csrf_exempt`, POST seulement, sans session.
- Enregistrement : `Position` du (véhicule, jour) créée ou remplacée si la mesure est plus récente (`select_for_update` sur la ligne du jour ; création concurrente départagée par la contrainte d'unicité).
- Réglage (`fleet:reception`) : secret « posé » ou « absent » (jamais montré), réception « activée » ou « coupée », qui et quand, date de l'information, dernière position reçue ; activation (formulaire : date de l'information, pas dans le futur ; case du règlement) refusée sans secret ; coupure ; journal.
- Affichage : dans `carte.json`, pour la Direction seulement, réception activée et secret posé : dernière position du jour de chaque véhicule du parc ; et, sous la liste des lieux, une liste « Véhicules (positions du jour) » pour la Direction (équivalent textuel).

### Droits (R9, FR-026, FR-029, FR-030)

Politique déclarée sur chaque vue ; tests paramétrés : chaque route × chaque rôle ; `carte.json` sans clé `vehicles` pour le Bureau, même réception activée ; le menu et l'« Accès rapide » d'un technicien sans la rubrique ; `Permissions-Policy` sur la carte.

### Écrans (s1-16, s1-13, FR-031 à FR-033)

- Menu : « Géolocalisation » à sa place (icône `i-pin`) ; onglets « Carte du jour » et « Véhicules » (bureau).
- Carte : au grand écran, liste à gauche (blocs « Interventions du jour » de s1-13 : ligne par lieu, heure, adresse, intervenants, pastille d'état) et carte à droite ; au téléphone, carte puis liste, sans défilement horizontal à 320 px ; cibles de 44 px.
- Véhicules : tuiles de s1-13, lignes de la liste des employés de s1-16 ; formulaire et fiche au style des fiches existantes.
- États en mots ; liste lisible au lecteur d'écran ; zone de carte nommée (« Carte des lieux du jour »), précédée d'une phrase qui renvoie à la liste.

### Journal

Ajout, modification (par champ), retrait, remise au parc ; activation (avec la date de l'information) et coupure de la réception. Rien pour les positions ni les conversions.

### Exploitation et « Pour JP » (R12, FR-034, FR-035)

- Effacement de la nuit : crochet `FleetConfig.purge_expired` (positions de plus de 30 jours, adresses de 13 mois sans usage), ligne au compte rendu ; runbook (« Effacement de la nuit ») complété.
- `deploy/compose.yaml` : `config/trackers.env`, `required: false`.
- Runbook : « Positions des véhicules : activation » (choix des traceurs et du fournisseur avec le client, information écrite des employés et règlement, secret de 32 caractères au moins dans `config/trackers.env`, étape `files`, mise en ligne, identifiants des traceurs par la Direction, activation, essai, coupure et retour à l'état coupé) ; « Mettre à jour la bibliothèque de carte » ; « Fond de carte ou conversion indisponible ».
- « Pour JP » : traceurs et abonnement (coût), information écrite et règlement (nLPD, OLT 3), secret du fournisseur, contact éventuel dans le User-Agent de la conversion, adaptation du format si le fournisseur ne parle pas OsmAnd.

### Données fictives (FR-036)

`seed_demo` : trois véhicules (une échéance proche, une dépassée, une à jour ; plaques « GE 000001 » à « GE 000003 », conducteurs fictifs) ; interventions et une étape de chantier aujourd'hui, dont une adresse publique en France voisine ; refusé sur un environnement protégé (règle actuelle).

## Tranches d'implémentation

1. **Fondations** : app, modèles, migration, routes et vues vides protégées, menu et rubriques (page « bientôt » remplacée), frontières, inventaire des routes, Leaflet copié et test des empreintes, politique de contenu de la carte.
2. **US1 Carte du jour** : `team_day`, lieux, conversion et cache, données de la carte, page et script, tests (lieux contre le planning, SC-001, SC-002, SC-003), E2E.
3. **US2 Véhicules** : formulaires, services, journal, liste et tuiles, fiche, retrait et remise, recherche, tests.
4. **US5 Droits** : tests de chaque route × rôle, menu du technicien, `Permissions-Policy` (avec chaque tranche, rassemblés ici).
5. **US3 Alertes** : échéances, types et migration des notifications, passe de la minute, avertissement du contrôle, tests (unicité, report, retrait, Direction seule).
6. **US4 Positions** : réception, réglage, affichage Direction, effacement, `compose.yaml`, tests négatifs et SC-004, SC-005.
7. **US6 Look** : styles, planches côte à côte, E2E à 320 px au pire cas fixe dans les polices de la CI.
8. **Documents** : décisions D-310 à D-319, menaces TM-075 à TM-079, politique (flux nLPD), runbook, `current.md`, « Pour JP », revue GStack, contrôles avant l'envoi (Gitleaks sur un clone nu, Bandit, ruff), PR.

## Project Structure

### Documentation (this feature)

```text
specs/019-geolocalisation-vehicules/
├── spec.md
├── plan.md              # ce fichier
├── research.md          # R1 à R12
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── routes.md        # routes, politique, données de la carte
│   └── positions.md     # réception des positions (OsmAnd, deux clés)
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
apps/fleet/
├── __init__.py
├── apps.py              # registres (recherche), purge_expired
├── models.py            # Vehicle, DeadlineNotice, GeocodedAddress, Position, FleetSettings
├── migrations/0001_initial.py
├── places.py            # lieux du jour (depuis planning.team_day)
├── geocoding.py         # fournisseurs, cache, bornes
├── deadlines.py         # état des échéances, alertes dues (porte des notifications)
├── tracking.py          # réception des positions, heures de travail
├── forms.py
├── services.py          # véhicules et réglage, journal
├── search.py            # VehicleSearch
├── purge.py
├── urls.py
├── views.py
├── templates/fleet/     # map.html, vehicles.html, vehicle.html, vehicle_form.html, reception.html, _place.html
└── static/fleet/        # map.js, fleet.css, leaflet/ (leaflet.js, leaflet.js.map, leaflet.css, images/, LICENSE)
apps/interventions/planning.py        # + team_day
apps/core/                            # base.html, sections.py, search.py, middleware.py, urls_soon.py
apps/notifications/                   # models.py, services.py, fleet.py, management/commands/notifications_tick.py, migrations/
config/settings.py, config/urls.py, deploy/compose.yaml
tests/fleet/                          # unitaires, intégration, droits
tests/e2e/test_fleet.py
docs/                                 # decisions.md, security/threat-model.md, security/policy.md, operations/runbook.md, plans/current.md
```

**Structure Decision**: une app de plus au-dessus des interventions et des chantiers, sous les notifications ; le planning reste la source des lieux.

## Rollout

Fusion par D-078 (fusion automatique après une revue propre, mise en ligne du dev partagé après la CI de `main`) : migrations additives, aucun geste sur le serveur. Après la mise en ligne : la carte et les véhicules sont utilisables ; la réception des positions reste coupée (aucun `config/trackers.env`). L'activation des positions suit le runbook, sur décision de JP et du client.

## Complexity Tracking

Aucun écart à la constitution. Deux choix à surveiller : une bibliothèque copiée hors de Dependabot (compensée par le test des empreintes et la procédure de mise à jour) ; un échec du contrôle des échéances ne change pas le code de sortie de la passe (compensé par l'avertissement de la page des véhicules, research.md R8).
