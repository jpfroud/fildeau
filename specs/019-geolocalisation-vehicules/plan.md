# Implementation Plan: Géolocalisation et véhicules

**Branch**: `f12-geolocalisation-vehicules` (lot F12 ; dossier `specs/019-geolocalisation-vehicules/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/019-geolocalisation-vehicules/spec.md`

## Summary

Une nouvelle app Django `fleet` porte la rubrique « Géolocalisation » (adresse de l'ancienne page « bientôt ») : la carte des lieux du jour (exactement ce que le planning de l'équipe montre aujourd'hui : interventions et étapes de chantier, avec leurs intervenants), dessinée par Leaflet 1.9.4 servi par Fildeau sur la carte nationale grise de swisstopo ; les adresses sont converties par le serveur (swisstopo pour un NPA suisse, Géoplateforme de l'IGN pour un NPA français), en cache, l'adresse seule partant chez le fournisseur. Un onglet « Véhicules » gère le parc (nom, plaque, conducteur habituel, échéances de service et d'expertise, identifiant du traceur pour la Direction), avec tuiles, recherche de l'en-tête et alertes à la Direction 30 jours avant une échéance puis le lendemain d'une échéance dépassée. La réception des positions des traceurs est construite et coupée : deux clés (secret du fournisseur sur le serveur, activation par la Direction après l'information écrite des employés), heures de travail seulement, une position par véhicule et par jour, Direction seulement, effacée à 30 jours. Jamais de localisation des téléphones ; un technicien reçoit 403 sur chaque page du lot. Aucun coût, aucun compte.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; un script de la rubrique (`fleet/map.js`, sans bibliothèque autre que Leaflet) sous la CSP stricte.

**Primary Dependencies**: Leaflet 1.9.4 (BSD-2-Clause), fichiers copiés et épinglés (research.md R1) ; aucune dépendance Python nouvelle (`http.client` de la bibliothèque standard). Registres existants : planning (`apps/interventions/planning.py`, nouvelle fonction publique `team_day`), fournisseur des chantiers (`apps/interventions/sites.py`), jours fermés (`closures.py`), jour ouvré (`working_day`, déplacée dans `planning.py`, revue D5), horaires (`apps/core/working_hours.py`), recherche (`apps/core/search.py`), journal (`apps/core/audit.py`), notifications (`services.notify`, passe de la minute), effacement de la nuit (`purge_expired`).

**Storage**: PostgreSQL 18 ; migration `fleet/0001_initial` (cinq tables nouvelles, additive) ; migration des notifications (deux types, une colonne facultative), numérotée après celles de F6 et F9 et regénérée après leur fusion. Compatibles avec la version en service (D-071, `apps/core/migration_safety.py`).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : unitaires (normalisation et contrôles des réponses des deux fournisseurs, état des échéances, heures de travail, format OsmAnd, plaque), intégration (lieux du jour contre le planning, cache et bornes, vues, alertes, réception), droits (chaque route × Direction, Bureau, technicien, non connecté), négatifs (secret faux, réception coupée, traceur inconnu, véhicule retiré, hors heures, trop gros, trop fréquent, données dans l'adresse), données envoyées aux fournisseurs (SC-003), politique de contenu propre à la page de la carte, empreintes de Leaflet, frontières, inventaire des routes et seule exemption du jeton CSRF (revue D7), isolement des crochets de l'effacement de la nuit (D9), contrat de non-régression (D10), garde automatique contre toute sortie réseau des tests (D11) ; E2E Playwright (bureau, téléphone, 320 px au pire cas fixe « W » + 29 « m » dans les polices de la CI, axe), tuiles interceptées, adresses converties créées par le test (aucune conversion, aucun crochet dans le code de production), aucune violation de la politique de contenu.

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; navigateurs récents au bureau et au téléphone ; sortie HTTPS vers trois hôtes publics (tuiles depuis le navigateur ; conversion depuis le serveur).

**Project Type**: application web serveur (rendu HTML ; un script pour la carte).

**Performance Goals**: liste du jour rendue sans aucun appel extérieur (SC-010) ; données de la carte : 2 lectures de la base pour les lieux, 1 pour le cache, conversions bornées (25 adresses, 3 s par appel, 8 s en tout, research.md R5) ; page des véhicules en un nombre fixe de lectures ; réception des positions sans lecture de la base avant le bon secret.

**Constraints**: CSP du socle inchangée, octet pour octet (revue D10), sauf `img-src` de la seule page de la carte (D-319) ; `Permissions-Policy: geolocation=()` gardée sur chaque page ; aucun prix (aucun n'existe ici) ; frontières des couches (`tests/test_boundaries.py`) ; Bandit (aucun `mark_safe`, aucun `urlopen`) ; Gitleaks (aucun secret littéral, même fictif, sous un nom `*SECRET*` ou `*TOKEN*`) ; aucun nom tiré des maquettes ; lots parallèles F11 (comptes, chantiers, documents, groupes), F6 (heures, chantiers), F9 (stock, écrans du terrain) : `main` fusionnée souvent, changements hors de `fleet` réduits et regroupés.

**Scale/Scope**: une dizaine de comptes, une trentaine de lieux par jour au plus, une dizaine de véhicules ; 12 routes nouvelles ; 5 tables nouvelles ; 1 fournisseur de recherche ; 2 types de notification.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-310 à D-319) ; SC-001 et SC-002 mesurés par des tests sur données fictives | OK |
| II. Simplicité et réversibilité | Une app ; lieux calculés depuis le planning, jamais copiés ; une ligne de position par véhicule et par jour ; aucune dépendance Python ; fond de carte et conversion publics, remplaçables (un module par fournisseur) ; aucun service du serveur recréé (une étape `files` sans urgence après la fusion) | OK |
| III. Sécurité et confidentialité | Droits côté serveur sur chaque vue (403 technicien, Direction seule pour les positions) ; adresse seule vers les fournisseurs (testé) ; deux clés pour les positions, secret hors du dépôt, comparaison à temps constant, refus sans lecture de la base ; minimisation (ni vitesse, ni cap, ni trajet ; heures de travail ; 30 jours) ; CSP élargie aux seules images du fond de carte, sur la seule page de la carte ; menaces TM-075 à TM-079 ; flux de données inscrits à la politique (nLPD) | OK |
| IV. Tests et CI | Négatifs pour chaque refus, droits de chaque route, données envoyées aux fournisseurs, concurrence (alertes uniques, position du jour), E2E au téléphone et à 320 px ; aucun seuil abaissé, aucun contrôle retiré | OK |
| V. Chaîne de production sûre | Leaflet vérifié par deux sources indépendantes et épinglé par un test ; procédure de mise à jour écrite ; même artefact et mêmes scans ; mise en ligne du dev partagé par D-078 seulement | OK |
| VI. Exploitation et durabilité des données | Migrations additives et compatibles (D-071) ; effacement de la nuit (positions 30 jours, adresses 13 mois) ; une étape `files` sans urgence après la fusion, sans service recréé ; activation des positions décrite au runbook ; aucune donnée fictive sur le dev partagé | OK |
| VII. Responsabilité humaine | Traceurs, abonnement, information écrite des employés, règlement et secret : à JP et au client (« Pour JP ») ; activation par la Direction seulement ; décisions « à valider au premier usage » | OK |
| VIII. Connaissances et preuves | Spec, recherche (sources datées, vérifications à la main), modèle, contrats, tâches dans `specs/019-geolocalisation-vehicules/` ; conclusions de la revue technique intégrées ici | OK |

## Design

### Couches et registres (D-319)

`fleet` se place comme `documents` : elle lit `core`, `accounts`, `directory`, `interventions` et `worksites` ; aucune app du dessous ne l'importe (nouvelles entrées de `FORBIDDEN`). Les notifications, dernière couche, ne lisent que sa porte `apps.fleet.deadlines` (`FLEET_DOORS`) et nomment la fiche d'un véhicule ; `fleet` seule écrit ses tables (revue D4). Seuls le menu (`core/templates/base.html`) et les rubriques (`core/sections.py` : rubrique ouverte, onglets, « Accès rapide ») nomment `fleet:map` et `fleet:vehicles` (`FLEET_LINKS`). La page « bientôt » de la rubrique disparaît (`urls_soon.py`, `SOON`) ; l'adresse `/geolocalisation/` reste.

Changements hors de `fleet`, réduits au nécessaire :

- `apps/interventions/planning.py` : fonction publique `team_day(day)` (ajoutée en fin de module) ; `working_day(day)` déplacée depuis `apps/notifications/worksites.py`, même corps, importée sous le même nom par les notifications (revue D5) ;
- `apps/core/` : menu, rubriques et onglets (« Carte du jour », « Véhicules »), clé « vehicules » de la recherche, fonction de la politique de contenu (`content_security_policy(img_sources=())`, la constante actuelle en découle, même valeur octet pour octet, revue D10) ; commande `purge_expired` : chaque crochet isolé (revue D9) ;
- `apps/notifications/` : types, colonne, cible, texte ; passe de la minute (contrôle des échéances, qui notifie les alertes réservées par `fleet.deadlines`) ; `worksites.py` importe `working_day` du planning ;
- `config/urls.py`, `config/settings.py` (app, réglages des fournisseurs lus de l'environnement), `deploy/compose.yaml` (`config/trackers.env` facultatif), seed de démonstration ;
- tests transverses : `tests/test_boundaries.py`, `tests/test_access_inventory.py` (route publique et seule exemption CSRF, revue D7), `tests/conftest.py` (garde réseau, revue D11), `tests/core/test_purge.py` (isolement, D9).

### Modèle (data-model.md)

`Vehicle`, `DeadlineNotice`, `GeocodedAddress`, `Position`, `FleetSettings` ; deux types de notification et une colonne `vehicle`.

### Lieux du jour (`apps/fleet/places.py`, R6, FR-002 à FR-007)

`planning.team_day(day)` rend les affectations des interventions et les étapes de chantier que le planning de l'équipe montre ce jour-là (mêmes règles qu'`office_week`). `places.today(day)` en fait des `Place` : identifiant (`lieu-i-<numéro>`, `lieu-s-<étape>`), immeuble (adresse et clé normalisée), plage (`Appointment.of(i).when()` ; « Journée » pour une étape), titre (intervention) ou chantier et étape, intervenants (prénom et initiale, ordre alphabétique), état en mots (état de l'intervention ; « En retard » ou « En cours » pour une étape), lien. Une intervention avec deux intervenants est un seul lieu ; une étape avec deux intervenants de son équipe montrés ce jour-là, un seul lieu. Ordre : début (minutes, l'après-midi à midi, les étapes en tête comme « Journée »), puis numéro. Deux lectures de la base (affectations ; étapes et leurs immeubles), plus le fournisseur des chantiers.

### Conversion des adresses (`apps/fleet/geocoding.py`, R3 à R5, FR-009 à FR-011)

- `locate(buildings, *, budget)` : lit le cache pour toutes les clés (une lecture) ; pour chaque adresse sans conversion utilisable (absente, ou en échec avec `retry_after` passé), dans la limite des bornes, appelle le fournisseur du pays, hors de toute transaction (la vue `carte.json` est `transaction.non_atomic_requests`, comme les documents, D-065) ; puis, dans une transaction courte, écrit tous les résultats en une instruction (`bulk_create(update_conflicts=True, unique_fields=["key"], update_fields=[…])`, sur la contrainte d'unicité simple de `key`) et note `last_used` (une mise à jour groupée, une fois par jour) ; deux ouvertures simultanées ne s'attendent pas (revue D3, test de concurrence). Rend, par clé, les coordonnées ou l'échec, et le nombre d'adresses laissées pour plus tard.
- Deux fournisseurs, une seule interface (`Swisstopo`, `Geoplateforme`) : construction de la requête (adresse seule : rue, numéro, NPA, localité ; paramètres fixes ; aucun identifiant), contrôle de la réponse (research.md R3, R4), boîte du pays.
- Transport : `http.client.HTTPSConnection(hôte fixe, timeout=3)`, `GET`, en-têtes `User-Agent` (réglage) et `Accept: application/json` seulement, réponse lue sur 256 Kio au plus, aucune redirection suivie ; 429 et 403 : pause du fournisseur en mémoire du processus (`cache` locmem), journal du serveur (type et code seulement, jamais l'adresse).
- Tests : un faux transport enregistre chaque demande (hôte, chemin, paramètres, en-têtes) : SC-003 vérifie qu'aucune ne contient autre chose que l'adresse ; une garde automatique de `tests/conftest.py` fait échouer tout appel du transport réel : aucun test ne sort sur le réseau (revue D11).

### Carte (`fleet:map`, `fleet:map_data`, `apps/fleet/static/fleet/map.js`)

- La page rend la liste des lieux (serveur) et une zone de carte vide qui porte le fond de carte en attributs `data-` : constante `TILES` de `apps/fleet/views.py` (modèle d'adresse, origine, mention « © swisstopo », `minZoom` 8, `maxZoom` 18, `maxNativeZoom` 16), seule écriture de l'hôte des tuiles (revue D6) ; `leaflet.js` et `map.js` en `defer`. Le script demande `carte.json`, pose le fond de carte décrit par ces attributs (aucun hôte écrit dans le script ; `referrerPolicy: "no-referrer"`), un repère doré (`circleMarker`) par adresse, cadre tous les repères (`fitBounds`, Genève par défaut), et un repère distinct par véhicule pour la Direction. Fenêtre d'un repère : clones des lieux de la liste (texte du DOM, jamais du HTML reçu). Toucher un lieu de la liste : la carte va à son repère et ouvre sa fenêtre ; chaque lieu garde son lien vers sa fiche.
- `waiting > 0` : une seule nouvelle demande après 5 s ; fond de carte en erreur : phrase « La carte ne s'affiche pas ; la liste reste complète. » ; sans script : la liste seule (aucune information n'existe seulement sur la carte).
- Politique de contenu propre à la page (R10) : `img-src` reçoit l'origine de `TILES` (revue D6) ; un test compare l'en-tête de la carte à celui d'une autre page : seule `img-src` diffère, de cette origine exactement.

### Véhicules (`forms.py`, `services.py`, `views.py`, R11, FR-013 à FR-019)

- Formulaire : nom, plaque (normalisée « GE 123456 », canton parmi les 26 codes suisses), conducteur habituel (comptes actifs, ordre alphabétique), deux échéances (dates), identifiant du traceur (Direction seulement : champ absent pour le Bureau et ignoré s'il est envoyé).
- Services : `create`, `update` (verrou de la ligne, journal par champ, avant et après), `retire`, `restore` (refusé avec un message si la plaque ou l'identifiant est repris entre-temps) ; unicité vérifiée par le formulaire et garantie par la base (`IntegrityError` rendue en message).
- Liste : tuiles « Véhicules du parc », « Échéances proches », « Échéances dépassées » ; lignes : nom en gras, plaque et conducteur dessous (« compte désactivé » si le compte l'est), pastille d'état avec un mot et la date la plus proche, chevron ; lien « Véhicules retirés (n) » ; pour la Direction, l'état de la réception des positions et le lien vers son réglage, et l'avertissement du contrôle des échéances en retard (R8).
- Recherche : `VehicleSearch` inscrite sous « vehicules » (fin d'`ORDER`) ; lit le nom et la plaque seulement, jamais l'identifiant du traceur (FR-013 et FR-019, amendement de la revue ; test).

### Alertes des échéances (`apps/fleet/deadlines.py`, `apps/notifications/fleet.py`, R8, FR-020 à FR-022)

- `deadlines.pending(today)` : véhicules du parc dont une échéance est dans 30 jours ou moins (sans alerte `soon` pour cette date, et pas encore dépassée) ou dépassée (sans alerte `overdue` pour cette date) ; une lecture.
- `deadlines.claim_due(today)` (revue D4) : crée chaque `DeadlineNotice` due dans un point de sauvegarde (la contrainte d'unicité tranche : une violation veut dire « déjà réservée »), rend seulement celles réellement créées et note l'heure du contrôle réussi (au plus une fois par heure) ; `fleet` seule écrit ses tables.
- `notifications/fleet.py` : `notify_deadlines(now)` : rien avant 7 h ni un jour fermé (`planning.working_day`) ; sinon, dans une transaction, appelle `claim_due` et envoie une notification par alerte réservée à chaque compte actif de la Direction ; deux passes simultanées : une seule alerte. Appelée par `notifications_tick` après les chantiers, dans son propre bloc : un échec écrit son type et `RESULT fleet deadlines=failed`, sans changer le code de sortie (R8).

### Positions des traceurs (`apps/fleet/tracking.py`, vue `fleet:tracker`, R7, FR-023 à FR-028)

- `tracking.receive(request)` applique l'ordre des contrôles du contrat (`contracts/positions.md`) et rend le code ; la vue est publique, `csrf_exempt` (seule exemption de l'application, vérifiée par l'inventaire, revue D7), POST seulement, sans session. Corps lu depuis le flux, 2 049 octets au plus (même envoyé par morceaux) : au-delà, 413 ; analysé par `QueryDict` de ces octets, jamais `request.POST` ni `request.body` ; texte non UTF-8 : 400 (amendement de la revue).
- Heures de travail (D-317) : `planning.working_day(day)`, `company_hours()` et `DayHours.of(...).ranges()` (revue D5), la même règle que les alertes et les retards des chantiers.
- Enregistrement : `Position` du (véhicule, jour) créée ou remplacée si la mesure est plus récente (`select_for_update` sur la ligne du jour ; création concurrente départagée par la contrainte d'unicité).
- Réglage (`fleet:reception`) : secret « posé » ou « absent » (jamais montré), réception « activée » ou « coupée », qui et quand, date de l'information, dernière position reçue ; activation (formulaire : date de l'information, pas dans le futur ; case du règlement) refusée sans secret ; coupure ; journal.
- Affichage : dans `carte.json`, pour la Direction seulement, réception activée et secret posé : dernière position du jour de chaque véhicule du parc (identifiant `vehicule-<numéro>`, heure et coordonnées seulement, aucun texte saisi : TM-078) ; et, sous la liste des lieux, une liste « Véhicules (positions du jour) » pour la Direction (équivalent textuel : nom, plaque et heure ; la fenêtre d'un repère de véhicule en reprend le texte). Une coupure de la réception ou le retrait du secret cachent aussitôt les positions déjà gardées ; elles s'effacent au bout de 30 jours, comme les autres.

### Droits (R9, FR-026, FR-029, FR-030)

Politique déclarée sur chaque vue ; tests paramétrés : chaque route × chaque rôle (technicien : 403 sur chaque page ; la réception des traceurs répond 404 à tout envoi sans le bon secret) ; inventaire : `fleet:tracker` seule vue exemptée du jeton CSRF, publique, POST seule (revue D7) ; `carte.json` sans clé `vehicles` pour le Bureau, même réception activée ; le menu et l'« Accès rapide » d'un technicien sans la rubrique ; `Permissions-Policy` sur la carte.

### Écrans (s1-16, s1-13, FR-031 à FR-033)

- Menu : « Géolocalisation » à sa place (icône `i-pin`) ; onglets « Carte du jour » et « Véhicules » (bureau).
- Carte : au grand écran, liste à gauche (blocs « Interventions du jour » de s1-13 : ligne par lieu, heure, adresse, intervenants, pastille d'état) et carte à droite ; au téléphone, carte puis liste, sans défilement horizontal à 320 px ; cibles de 44 px.
- Véhicules : tuiles de s1-13, lignes de la liste des employés de s1-16 ; formulaire et fiche au style des fiches existantes.
- États en mots ; liste lisible au lecteur d'écran ; zone de carte nommée (« Carte des lieux du jour »), précédée d'une phrase qui renvoie à la liste.

### Journal

Ajout, modification (par champ), retrait, remise au parc ; activation (avec la date de l'information) et coupure de la réception. Rien pour les positions ni les conversions. Aucune page de ce lot ne montre ce journal : l'identifiant du traceur qui y est écrit (avant et après) n'est lu par aucun compte du Bureau.

### Exploitation et « Pour JP » (R12, FR-034, FR-035)

- Effacement de la nuit : crochet `FleetConfig.purge_expired`, qui réunit `tracking.purge(today)` (positions de plus de 30 jours) et `geocoding.purge(today)` (adresses de 13 mois sans usage) en une ligne au compte rendu (chaque propriétaire efface sa table, revue D2) ; la commande `purge_expired` isole chaque crochet (revue D9) : un échec, écrit au journal (app et type seulement), n'empêche pas les suivants, et la commande finit avec un code non nul ; runbook (« Effacement de la nuit ») complété.
- Leaflet : `package.json` réduit au nom, à la version et à la licence de celui de l'archive npm (l'original porte 27 dépendances de construction, que l'inventaire des dépendances de GitHub prendrait pour celles de Fildeau et signalerait à tort), copié avec la bibliothèque et épinglé par le test des empreintes ; ligne SEC-01 de `docs/security/controls.md` ; au premier passage de la CI, constater si Trivy liste `leaflet` 1.9.4 dans l'image (l'analyse de la nuit de la version en service la suivra alors), sinon veille manuelle écrite au runbook : le mainteneur lit chaque mois, et à chaque lot qui touche la carte, les avis de sécurité du dépôt de Leaflet et la base OSV ; une faille élevée ou critique se traite comme celles des autres dépendances (revue D8, relecture de la checklist).
- `deploy/compose.yaml` : `config/trackers.env`, `required: false`.
- Runbook : « Positions des véhicules : activation » (choix des traceurs et du fournisseur avec le client, information écrite des employés et règlement, secret tiré au hasard sur le serveur, de 32 caractères au moins, dans `config/trackers.env` (0600, comme `config/push.env` ; jamais dans Git, une conversation, un argument ni le journal), étape `files`, mise en ligne, identifiants des traceurs par la Direction, activation, essai, coupure et retour à l'état coupé), avec le responsable de chaque étape (JP, le client, la Direction), le changement du secret (fuite soupçonnée ou changement de fournisseur : couper la réception, poser le nouveau secret, déployer la version en service pour que l'application le lise, sans coupure, le donner au fournisseur, réactiver ; les envois avec l'ancien secret reçoivent 404) et les points que l'information écrite des employés doit couvrir (données gardées et but, heures de travail, durées dans la base et dans les sauvegardes, qui les voit, droit d'accès) ; « Mettre à jour la bibliothèque de carte » ; « Fond de carte ou conversion indisponible ».
- « Pour JP » : traceurs et abonnement (coût) ; fournisseur des traceurs, qui reçoit les positions avant Fildeau, à toute heure (sous-traitant au sens de la nLPD : contrat, pays et durée de conservation de ses données, réglage de l'envoi) ; information écrite et règlement (nLPD, OLT 3 ; points préparés au runbook, durée dans les sauvegardes comprise) ; secret du fournisseur ; contact éventuel dans le User-Agent de la conversion ; adaptation du format si le fournisseur ne parle pas OsmAnd.

### Données fictives (FR-036)

`seed_demo_fleet` (commande de `fleet`, ajoutée à `DEMO_SEEDS` de `deploy/bin/fildeau.py`) : trois véhicules aux noms génériques (une échéance proche, une dépassée, une à jour ; plaques « GE 000001 » à « GE 000003 », conducteurs fictifs) ; interventions et une étape de chantier aujourd'hui, dont une adresse publique en France voisine ; refusé sur un environnement protégé (règle actuelle).

## Tranches d'implémentation

1. **Fondations** : app, modèles, migration, routes et vues vides protégées, menu et rubriques (page « bientôt » remplacée), frontières, inventaire des routes et exemption CSRF unique (D7), Leaflet copié avec son `package.json` et test des empreintes (D8), politique de contenu de la carte (constante `TILES`, D6), `working_day` déplacée (D5), isolement des crochets de la purge (D9), garde réseau des tests (D11), contrat de non-régression (D10).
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
│   └── requirements.md, securite-confidentialite-exploitation.md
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
├── urls.py
├── views.py
├── templates/fleet/     # map.html, vehicles.html, vehicle.html, vehicle_form.html, reception.html, _place.html
└── static/fleet/        # map.js, fleet.css, leaflet/ (leaflet.js, leaflet.js.map, leaflet.css, images/, LICENSE, package.json)
apps/interventions/planning.py        # + team_day, + working_day (déplacée)
apps/core/                            # base.html, sections.py, search.py, middleware.py, urls_soon.py, management/commands/purge_expired.py
apps/notifications/                   # models.py, services.py, fleet.py, worksites.py, management/commands/notifications_tick.py, migrations/
config/settings.py, config/urls.py, deploy/compose.yaml
tests/fleet/                          # unitaires, intégration, droits
tests/conftest.py, tests/test_access_inventory.py, tests/test_boundaries.py, tests/core/test_purge.py
tests/e2e/test_fleet.py
docs/                                 # decisions.md, security/threat-model.md, security/policy.md, operations/runbook.md, plans/current.md
```

**Structure Decision**: une app de plus au-dessus des interventions et des chantiers, sous les notifications ; le planning reste la source des lieux.

## Rollout

Fusion par D-078 (fusion automatique après une revue propre, mise en ligne du dev partagé après la CI de `main`) : migrations additives ; aucune étape urgente sur le serveur : l'étape `files` après la fusion installe `deploy/compose.yaml` et `deploy/bin/fildeau.py`, sans service recréé, à toute heure (la préproduction a les véhicules fictifs après elle). Après la mise en ligne : la carte et les véhicules sont utilisables ; la réception des positions reste coupée (aucun `config/trackers.env`). L'activation des positions suit le runbook, sur décision de JP et du client. Retour arrière (`rollback`, sans coupure) : les tables nouvelles restent (migrations additives) ; l'ancienne version ignore la rubrique, montre une alerte d'un type qu'elle ne connaît pas avec son texte enregistré et l'entrée générique (`kind_info`, `UNKNOWN_KIND`, `apps/notifications/models.py:153`) ; la réception disparaît avec la version (404).

## Complexity Tracking

Aucun écart à la constitution. Deux choix à surveiller : une bibliothèque copiée hors de Dependabot (compensée par le test des empreintes, le `package.json` réduit (nom, version, licence) dans l'image et la procédure de mise à jour, revue D8) ; un échec du contrôle des échéances ne change pas le code de sortie de la passe (compensé par l'avertissement de la page des véhicules, research.md R8).

## Revue technique GStack (plan-eng-review, 19.12.2026)

Cible fixe : `specs/019-geolocalisation-vehicules/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`, `contracts/positions.md`, `quickstart.md`), nommée dans l'appel de la revue ; branche `f12-geolocalisation-vehicules` au commit `5b3bab2` (fusion d'`origin/main` à `52d7761`, sans conflit). Fichier de rapport : ce plan. Les constats citent les lignes du plan relu (`2d60608`, corps inchangé par la fusion) ; le corps ci-dessus porte les amendements (« Amendements de la revue »).

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : recherche par l'hôte (extraits de résultats, pages non ouvertes), contenu traité comme non fiable.
- Design doc : aucun (`No design doc found`), aucun plan CEO. **D1** (sélecteur, décision automatique) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : la spécification clarifiée (D-310 à D-313) tient lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours (consigne d'autonomie de JP, 18.12.2026).
- Leçons antérieures (10 chargées, projet seul) :
  - **Prior learning applied: on-commit-before-response-atomic-requests (confidence 9/10, from 2026-12-18)** : les appels au fournisseur de la conversion ne doivent pas tenir la transaction de la requête ni un fil plus que nécessaire (R1).
  - **Prior learning applied: notification-kind-read-in-four-places (confidence 9/10, from 2026-12-19)** : le lecteur tolérant de D-270 est en place (`apps/notifications/models.py:148`, `apps/notifications/push.py:83`, `apps/notifications/services.py:272`) ; seule l'écriture lit `KINDS[kind]` (`apps/notifications/services.py:92`), avec un type que la version écrit elle-même : les deux types nouveaux ne gênent pas un retour arrière.
  - **Prior learning applied: migration-number-taken-by-sibling-branch (confidence 9/10, from 2026-12-19)** : F6 (`f6-heures`) et F9 (`f9-depot-stocks`) ajoutent chacune une migration des notifications, non fusionnées ; celle de F12 est créée en dernier et regénérée après leurs fusions, jamais renommée à la main.
  - **Prior learning applied: quick-links-no-dedupe (confidence 9/10, from 2026-12-19)** : la tuile « Géolocalisation » de l'« Accès rapide » reste réservée au bureau ; aucune tuile du terrain du même nom.
- Historique des chemins existants touchés (`git log`) : derniers commits sur `planning.py`, `sections.py`, `middleware.py`, `search.py`, les notifications, `compose.yaml` et les tests de frontières : F8 (`9cf3a0b`, `a4986d0`), T4 (`aa26592`), F14 (`a37f92a`), look E (`288fb76`) ; aucun retour arrière (`git log --grep=revert` vide).
- Chevauchement : branches locales en cours sur les mêmes fichiers : `f6-heures` (18 commits : `sections.py`, `notifications/models.py`, `notifications/services.py`, `settings.py`, `urls.py`, `test_boundaries.py`) et `f9-depot-stocks` (13 commits : les mêmes, plus `core/search.py`) ; `f11-sous-traitants` n'en touche aucun. Listes fusionnées en gardant les deux côtés ; `main` fusionnée souvent.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Affectations du planning et lignes des intervenants | `_week_assignments`, `office_week` | `apps/interventions/planning.py:404`, `apps/interventions/planning.py:418` |
| Étapes de chantier montrées au planning | `sites.provider().spans`, `SiteSpan` | `apps/interventions/sites.py:116`, `apps/interventions/sites.py:35`, `apps/worksites/provider.py:72` |
| Jours ouverts, jours ouvrés, fériés et fermetures | `open_weekdays`, `working_days`, `closures.closed_days` | `apps/interventions/planning.py:97`, `apps/interventions/planning.py:108`, `apps/interventions/closures.py:44` |
| Jour ouvré d'une alerte | `working_day` | `apps/notifications/worksites.py:47` |
| Horaires de l'entreprise (matin, après-midi) | `company_hours`, `DayHours.of`, `ranges` | `apps/core/working_hours.py:42`, `apps/interventions/availability.py:66` |
| Jour à Zurich | `planning.today` | `apps/interventions/planning.py:46` |
| Clé normalisée de l'adresse (clé du cache) | `Building.normalized_key` | `apps/directory/models.py:66`, `apps/directory/models.py:95` |
| Politiques d'accès, vue publique | `access_policy`, `public_view` | `apps/core/policies.py:22`, `apps/core/policies.py:44` |
| En-têtes de sécurité posés par `setdefault` | `SecurityHeadersMiddleware` | `apps/core/middleware.py:61`, `apps/core/middleware.py:62`, `apps/core/middleware.py:63` |
| Vue hors de la transaction de la requête | `transaction.non_atomic_requests` | `apps/documents/views.py:103`, `apps/interventions/views_field.py:411` |
| Journal | `record` | `apps/core/audit.py:10` |
| Recherche globale | `ORDER`, `register` | `apps/core/search.py:26`, `apps/core/search.py:70` |
| Notifications, lecteur tolérant, passe de la minute | `notify`, `kind_info`, `notifications_tick` | `apps/notifications/services.py:71`, `apps/notifications/models.py:148`, `apps/notifications/management/commands/notifications_tick.py:35` |
| Alerte unique de la Direction, rien avant 7 h | `notify_late_steps` | `apps/notifications/worksites.py:54` |
| Effacement de la nuit | crochets `purge_expired` | `apps/core/management/commands/purge_expired.py:33` |
| Fichier d'environnement facultatif du serveur | `env_file`, `required: false` | `deploy/compose.yaml:62`, `deploy/compose.yaml:64` |
| Frontières des couches, portes des notifications | `FORBIDDEN`, `MAINTENANCE_DOORS` | `tests/test_boundaries.py:36`, `tests/test_boundaries.py:178` |
| Inventaire des routes publiques | `EXPECTED_PUBLIC` | `tests/test_access_inventory.py:15` |
| Contrôle des migrations compatibles | `migration_problems` | `apps/core/migration_safety.py:83` |

**Prémisses** (chacune lue dans le code le 19.12.2026 ; aucune non vérifiée) :

| # | Prémisse | Preuve | Verdict |
|---|---|---|---|
| P1 | Une transaction par requête | `config/settings.py:155` | vrai |
| P2 | Cache en mémoire de chaque processus | `config/settings.py:256`, `config/settings.py:257` | vrai |
| P3 | Session enregistrée à chaque requête | `config/settings.py:193` | vrai |
| P4 | Connexion exigée par défaut ; `public_view` l'enlève | `config/settings.py:114`, `apps/core/policies.py:28` | vrai |
| P5 | Jeton CSRF exigé ; aucune vue exemptée aujourd'hui (`grep -rn csrf_exempt apps` vide) | `config/settings.py:110` | vrai |
| P6 | CSP stricte posée par `setdefault` : une vue peut poser la sienne | `apps/core/middleware.py:1`, `apps/core/middleware.py:61` | vrai |
| P7 | `Permissions-Policy` avec `geolocation=()` sur chaque page | `apps/core/middleware.py:15`, `apps/core/middleware.py:62` | vrai |
| P8 | Référent `same-origin` | `config/settings.py:209` | vrai |
| P9 | Heure de Zurich, dates avec fuseau | `config/settings.py:243`, `config/settings.py:245` | vrai |
| P10 | Gunicorn : 3 processus de 4 fils, délai de 60 s | `Dockerfile:92`, `Dockerfile:93`, `Dockerfile:94` | vrai |
| P11 | Fichiers statiques avec manifeste (chaque `url()` du CSS et chaque `sourceMappingURL` doit exister) | `config/settings.py:252` | vrai |
| P12 | CodeQL analyse Python et les workflows seulement (Leaflet n'est pas analysé) | `.github/workflows/ci.yml:419` | vrai |
| P13 | Inventaire des dépendances : pip-audit, Trivy sur l'image (OS et Python), Dependabot | `docs/security/controls.md:9` | vrai |
| P14 | Clé normalisée recalculée à chaque enregistrement d'un immeuble | `apps/directory/models.py:95` | vrai |
| P15 | NPA de 4 ou 5 chiffres (Suisse ou France voisine) | `apps/directory/models.py:86` | vrai |
| P16 | Fournisseur des chantiers : `spans(start, end, *, worker=None, today)` ; `key` = étape ; `place` sans NPA | `apps/interventions/sites.py:116`, `apps/worksites/provider.py:72`, `apps/worksites/provider.py:79` | vrai |
| P17 | Planning du bureau : intervenants actifs du terrain et affectés ; étapes aux jours ouvrés | `apps/interventions/planning.py:418` | vrai |
| P18 | Le jour ouvré d'une alerte est défini dans la couche des notifications | `apps/notifications/worksites.py:47` | vrai |
| P19 | Horaires : sept lignes ou aucune ; plages du matin et de l'après-midi | `apps/core/working_hours.py:42`, `apps/interventions/availability.py:66` | vrai |
| P20 | Lecteur tolérant des types de notification (D-270) | `apps/notifications/models.py:148` | vrai |
| P21 | Le texte de la cloche se forme à l'écriture avec `KINDS[kind]` | `apps/notifications/services.py:92` | vrai |
| P22 | Passe de la minute : urgences, puis retards des chantiers (code 3 en échec) | `apps/notifications/management/commands/notifications_tick.py:35`, `apps/notifications/management/commands/notifications_tick.py:45` | vrai |
| P23 | Crochets de la purge appelés l'un après l'autre, sans isolement des échecs | `apps/core/management/commands/purge_expired.py:31` | vrai |
| P24 | Recherche : ordre fixe des groupes, inscription par clé | `apps/core/search.py:26`, `apps/core/search.py:70` | vrai |
| P25 | Rubrique « bientôt » de la géolocalisation : page, menu, tuile | `apps/core/sections.py:28`, `apps/core/sections.py:181`, `apps/core/templates/base.html:53`, `apps/core/urls_soon.py:15` | vrai |
| P26 | Tests qui nomment la page « bientôt » | `tests/core/test_shell.py:41`, `tests/core/test_shell.py:97`, `tests/interventions/test_home_phone.py:33` | vrai |
| P27 | Un test compare la CSP posée à la constante | `tests/core/test_security_headers.py:54` | vrai |
| P28 | Compose lit un fichier d'environnement facultatif | `deploy/compose.yaml:62`, `deploy/compose.yaml:64` | vrai |
| P29 | Frontières : listes `FORBIDDEN`, portes des notifications | `tests/test_boundaries.py:36`, `tests/test_boundaries.py:178` | vrai |
| P30 | Inventaire des routes publiques | `tests/test_access_inventory.py:15` | vrai |
| P31 | Leaflet 1.9.4 : option `referrerPolicy` des tuiles ; drapeau de la mention sans style en ligne | paquet npm vérifié (`research.md` R1), `dist/leaflet-src.js:12101` | vrai |
| P32 | Les vues des documents travaillent hors de la transaction de la requête (D-065) | `apps/documents/views.py:103` | vrai |

**Changements minimaux** : tout le contenu vient du backlog (§ F12) et de la consigne du lot (carte, véhicules, alertes, réception construite et coupée) ; aucune coupe de fonctionnalité.

**Complexité** : environ 55 fichiers touchés, tests et documents compris [estimated], et plus de 10 classes nouvelles [estimated] (cinq modèles, `FleetConfig`, trois formulaires, deux fournisseurs de conversion, `VehicleSearch`, `Place`) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (Aside absent ; hôte ; extraits de résultats consultés le 19.12.2026, pages non ouvertes) :
- `bulk_create(update_conflicts=True, unique_fields=…)` : l'upsert atomique de PostgreSQL (`INSERT … ON CONFLICT DO UPDATE`) ; pièges signalés : index unique partiel (prédicat non pris en charge), expressions dans `unique_fields`, valeurs calculées à la mise à jour **[Layer 1]** → R1 : clé `unique=True` simple, valeurs venues de la ligne.
- Tuiles et CSP : une tuile est une image, régie par `img-src` ; le remède courant ajoute l'hôte des tuiles plutôt que d'affaiblir la politique **[Layer 1]** → D-319 tenu ; `referrerPolicy` confirmé dans le source de Leaflet 1.9.4.
- Réception d'un service extérieur : `csrf_exempt` sur la seule vue, jamais retirer le middleware ; `hmac.compare_digest` ; secret dans l'environnement **[Layer 1]** → R5.
- Sources (extraits) : code.djangoproject.com/ticket/34171, code.djangoproject.com/ticket/36567, forum.djangoproject.com/t/unique-constraint-not-found-in-bulk-creates-unique-fields/42820, community.openstreetmap.org/t/leaflet-tiles-referrer-problem/142657, www.drupal.org/i/3409506, adamj.eu/tech/2021/05/09/how-to-build-a-webhook-receiver-in-django/.

**TODOS** : pas de `TODOS.md` ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image), aucune unité ni commande sur le serveur ; `config/trackers.env` reste facultatif.

**Reality rows** :

REALITY: premise-table pass 32 premises with receipts, unverified=0 config/settings.py:155
REALITY: already-done pass no fleet app or F12 code on origin/main (fetched 2026-12-19 at 52d7761) nor on any branch (git log --all -- apps/fleet is empty); the menu still points at the soon page apps/core/templates/base.html:53
REALITY: surface-check pass /geolocalisation/ is served only by the soon page that F12 replaces; access_policy, public_view, record, register, notify, kind_info, spans, closed_days, company_hours, DayHours.of and non_atomic_requests exist with the planned signatures apps/core/urls_soon.py:15
REALITY: binding-decisions pass D-065 work outside the request transaction; D-071 compatible migrations; D-078 automatic rollout; D-091 one section per lot; D-109 geolocation scope; D-144 final menu; D-152 HEAD as GET; D-223 working day; D-270 tolerant kind reader; D-283 search order; D-310 to D-319 proposed; gstack-decision-search empty docs/project/decisions.md:393
REALITY: numbers pass 25 new addresses per opening [estimated] specs/019-geolocalisation-vehicules/research.md:62; 3 s per call [estimated] specs/019-geolocalisation-vehicules/research.md:62; 8 s per opening [estimated] specs/019-geolocalisation-vehicules/research.md:62; 5 s before the single retry [estimated] specs/019-geolocalisation-vehicules/contracts/routes.md:37; 7 days before retrying a not-found address [estimated] specs/019-geolocalisation-vehicules/research.md:63; 15 min after a provider failure [estimated] specs/019-geolocalisation-vehicules/research.md:63; 256 KiB per response [estimated] specs/019-geolocalisation-vehicules/research.md:65; 13 months cache retention [estimated] specs/019-geolocalisation-vehicules/research.md:64; 30 days position retention [measured: consigne] specs/019-geolocalisation-vehicules/spec.md:201; 30 days alert threshold [measured: clarification] specs/019-geolocalisation-vehicules/spec.md:19; 2 KiB tracker body [estimated] specs/019-geolocalisation-vehicules/contracts/positions.md:9; 10 s per vehicle [estimated] specs/019-geolocalisation-vehicules/contracts/positions.md:27; 32 characters secret [estimated] specs/019-geolocalisation-vehicules/contracts/positions.md:3; 2 minutes future tolerance [estimated] specs/019-geolocalisation-vehicules/contracts/positions.md:28; 7 h first alert [measured: code] apps/notifications/worksites.py:24; zoom 16 native tiles [measured: tiles 2026-12-19] specs/019-geolocalisation-vehicules/research.md:29; 3 workers [measured: config] Dockerfile:92; 4 threads [measured: config] Dockerfile:93; 60 s timeout [measured: config] Dockerfile:94; 12 routes [measured: contract] specs/019-geolocalisation-vehicules/contracts/routes.md:7; 30 places a day [estimated] specs/019-geolocalisation-vehicules/plan.md:29; 20 places for SC-001 [measured: spec] specs/019-geolocalisation-vehicules/spec.md:234
REALITY: deferred-asks pass backlog F12 fully planned; what waits for JP (trackers and subscription, written information, provider secret, User-Agent contact) is listed in « Pour JP » specs/019-geolocalisation-vehicules/plan.md:123
REALITY: pr-count pass no ship-policy file; one F12 PR, main merged first specs/019-geolocalisation-vehicules/plan.md:138

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Aucune coupe de fonctionnalité proposée (voir « Changements minimaux »).
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement — `apps/fleet/purge.py` à part, qui efface les positions et les adresses converties d'autres modules ; B) Smaller arrangement (recommended) — chaque propriétaire efface sa table (`tracking.purge(today)`, `geocoding.purge(today)`), `FleetConfig.purge_expired` réunit les deux nombres en une ligne ; un fichier de moins, la règle de conservation à côté de la donnée. Pending remedies not decided here: R1 à R9. Décision automatique → **B**.

**Scope record** : feature answers: none (aucune coupe) ; structure: B + D2 (auto-decided) ; accepted scope: US1 à US6, FR-001 à FR-036 ; pending remedies: R1 à R9 (décidés ci-dessous).

**C. Constats du Step 0** : No issues found (la structure est réglée par D2).

Dispositions : aucune. Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** (une app nouvelle, une table de cache, une adresse publique) :

- (A, retenue) app `fleet` au-dessus des interventions et des chantiers ; cache des conversions dans sa propre table, par adresse normalisée (`Building.normalized_key`) ; lieux calculés par le planning (`team_day`).
- (B, écartée) coordonnées rangées sur `directory.Building` (colonnes et état du fournisseur), carte dans `interventions`, propriétaire du planning. Coûts : migration d'une app partagée ; une correction d'adresse doit effacer les coordonnées (une seconde règle dans le répertoire) ; `interventions` ne peut pas lire les adresses des étapes (les chantiers sont au-dessus, `tests/test_boundaries.py:36`) ; le client des fournisseurs et l'exception de la CSP arrivent dans l'app métier centrale.
- Profondeur : A cache fournisseurs, bornes, nouveaux essais et cache derrière `geocoding.locate()` ; une adresse corrigée change de clé d'elle-même ; B répartit ce savoir entre le répertoire (état), les interventions (carte) et un module client.

**Drapeaux** :
1. Module peu profond : aucun (`locate`, `team_day`, `receive`, `claim_due` cachent chacun leur règle).
2. Fuite d'information : l'hôte des tuiles est écrit dans `map.js` et dans la CSP de la vue → constat n° 4 (R4).
3. Découpage par étapes : aucun.
4. Méthode de passage : `places.today()` ajoute adresses, identifiants, ordre et états ; ce n'est pas un simple relais de `team_day`.
5. Propriété partagée : les tables de `fleet` (`DeadlineNotice`, heure du contrôle) écrites par `notifications/fleet.py` → constat n° 2 (R2).
6. Deux façons pour une tâche : le jour ouvré, déjà défini dans la couche des notifications → constat n° 3 (R3).
7. Détails importables : la porte unique des notifications (`apps.fleet.deadlines`) est vérifiée par `tests/test_boundaries.py` (prévu).
8. Liste tenue à la main : l'hôte des tuiles (R4) ; l'ordre de la recherche est déjà testé ; les 26 cantons : une seule constante.

**Constats** :

1. [INFORMATIONAL] (confidence: 8/10) `specs/019-geolocalisation-vehicules/plan.md:69` (2d60608), `config/settings.py:155` — « écrit le résultat (créé ou mis à jour par la clé unique) » dans la vue `carte.json`, sous `"ATOMIC_REQUESTS": True` : la transaction de la requête reste ouverte pendant jusqu'à 8 s d'appels au fournisseur, et `update_or_create` (verrou de la ligne, puis insertion) fait attendre une deuxième ouverture qui convertit la même adresse nouvelle jusqu'à la fin de la première → R1.
2. [INFORMATIONAL] (confidence: 8/10) `specs/019-geolocalisation-vehicules/plan.md:90` (2d60608) — « `notifications/fleet.py` … crée les `DeadlineNotice` … note l'heure du contrôle réussi » : deux apps écrivent l'état de `fleet` → R2.
3. [INFORMATIONAL] (confidence: 9/10) `apps/notifications/worksites.py:47`, `specs/019-geolocalisation-vehicules/research.md:81` — `def working_day(day: date) -> bool:` vit dans la couche des notifications, que `fleet` ne peut pas importer ; la règle des positions (« jour ouvert de l'entreprise, hors jour férié et fermeture ») serait recopiée → R3.
4. [INFORMATIONAL] (confidence: 8/10) `specs/019-geolocalisation-vehicules/plan.md:76` (2d60608), `specs/019-geolocalisation-vehicules/contracts/routes.md:45` — l'adresse des tuiles (script) et `img-src … https://wmts.geo.admin.ch` (vue) sont deux écritures de la même source → R4.
5. [INFORMATIONAL] (confidence: 8/10) `specs/019-geolocalisation-vehicules/contracts/routes.md:18`, `config/settings.py:110` — `fleet:tracker` sera la première vue exemptée du jeton CSRF ; rien n'empêche une seconde exemption silencieuse → R5.
6. [INFORMATIONAL] (confidence: 7/10) `specs/019-geolocalisation-vehicules/plan.md:15` et `:192` (2d60608), `docs/security/controls.md:9` — la bibliothèque copiée est hors de l'inventaire (SEC-01) et de l'analyse de la nuit (SEC-08) : le test des empreintes prouve qu'elle n'a pas changé, pas qu'elle reste sans faille connue → R6.
7. [INFORMATIONAL] (confidence: 7/10) `apps/core/management/commands/purge_expired.py:31`, `config/settings.py:85`, `config/settings.py:87`, `docs/operations/runbook.md:166` — `for config in apps.get_app_configs():` appelle chaque crochet sans isoler un échec : un crochet en erreur arrête les suivants. `fleet` se placera entre `apps.documents` et `apps.notifications` ; une erreur d'une app placée avant elle laisserait les positions au-delà de 30 jours, avec pour seul signe une ligne du journal (l'effacement passe avant la sauvegarde, `ExecStartPre=-`) → R7.

Vérifié sans constat : la mention de Leaflet 1.9.4 met le drapeau par une classe (`leaflet-attribution-flag`), sans style en ligne, et les fenêtres reçoivent des éléments construits par le script (CSP `style-src 'self'` tenue) ; données vers les fournisseurs (SC-003) ; aucune page ne demande la position de l'appareil (P7) ; réception : 404 sans lecture de la base avant le bon secret ; colonne `vehicle` des notifications : même forme que la colonne `worksite` (`apps/notifications/models.py:215`), une colonne facultative et des choix ajoutés, compatibles avec la version en service (D-071) et lus par le lecteur tolérant (D-270).

Une panne réaliste par chemin nouveau : fournisseur de conversion injoignable (lieu « Pas placé sur la carte », nouvel essai après 15 minutes) ; tuiles bloquées (phrase sous la carte, liste complète) ; contrôle des échéances en échec (ligne `RESULT`, avertissement après 26 h) ; envois massifs à la réception (404 constant, base intacte) ; secret volé chez le fournisseur (rotation au runbook) ; effacement de la nuit en échec (journal, les autres crochets tournent, code non nul, R7). Distribution : aucun artefact nouveau.

Dispositions : 1 accepté (R1, D3) ; 2 accepté (R2, D4) ; 3 accepté (R3, D5) ; 4 accepté (R4, D6) ; 5 accepté (R5, D7) ; 6 accepté (R6, D8) ; 7 accepté (R7, D9).

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 8/10) `specs/019-geolocalisation-vehicules/contracts/positions.md:9`, `:26`, `:31` — « Corps … 2 Kio au plus » et « 413 » : lire `request.POST` ou `request.body` avant le contrôle lirait jusqu'à la limite par défaut de Django (2,5 Mo), et un corps envoyé par morceaux n'a pas de `Content-Length`. Amendement sans question (mise en œuvre nécessaire du contrat approuvé) : lecture bornée du flux (2 049 octets au plus), 413 au-delà quel que soit l'en-tête, analyse par `QueryDict` de ces octets, texte non UTF-8 → 400 ; tests : corps de 2 049 octets, corps par morceaux.
2. [INFORMATIONAL] (confidence: 7/10) `specs/019-geolocalisation-vehicules/contracts/routes.md:20`, `specs/019-geolocalisation-vehicules/spec.md:206` — « technicien → 403 partout » et « Chaque adresse du lot DOIT être refusée (403) à un technicien » alors que `fleet:tracker` répond 404 à tous sans le secret. Correction sans question (aucun comportement changé) : « chaque page du lot » ; la réception des traceurs répond 404 à tout envoi sans le bon secret, technicien compris.
3. [INFORMATIONAL] (confidence: 7/10) `specs/019-geolocalisation-vehicules/plan.md:85` (2d60608), `specs/019-geolocalisation-vehicules/contracts/routes.md:12` — « Recherche : `VehicleSearch` » sans les champs lus, alors que l'identifiant du traceur est réservé à la Direction. Amendement sans question (application de FR-013 et FR-019) : la recherche lit le nom et la plaque seulement ; test : un identifiant de traceur ne trouve rien.

Erreurs des fournisseurs (délai, nom inconnu, TLS, code autre que 200, redirection, réponse trop grosse, JSON invalide, forme inattendue) : déjà listées par `research.md` (lignes 62 à 65) ; chaque branche a son test (section 3). Dispositions : 1, 2, 3 acceptés sans question (amendements).

### 3. Tests

Cadre : pytest et pytest-django (`manage.py`, `pyproject.toml`), Playwright pour les E2E (`tests/e2e`). Rien n'existe encore pour F12 : chaque branche ci-dessous est un manque [GAP] couvert par le test prévu.

```
CODE PATHS                                              USER FLOWS
[+] planning.team_day / places.today                    [+] Carte du jour (bureau, Direction)
  ├── [GAP] intervention à deux intervenants : 1 lieu     ├── [GAP] [→E2E] (browser) liste puis repères (tuiles interceptées)
  ├── [GAP] étape, deux membres de l'équipe : 1 lieu      ├── [GAP] [→E2E] (browser) toucher un lieu : repère et fenêtre
  ├── [GAP] jour fermé, intervention annulée, hors jour   ├── [GAP] [→E2E] (browser) fond de carte en erreur : phrase, liste
  └── [GAP] égalité avec office_week (SC-001)             └── [GAP] [→E2E] (browser) 320 px, pire cas fixe, polices de la CI
[+] geocoding.locate                                    [+] Véhicules (bureau, Direction)
  ├── [GAP] cache placé / introuvable / en échec          ├── [GAP] [→E2E] (browser) ajout, tuiles, fiche, retrait, remise
  ├── [GAP] bornes 25 adresses, 3 s, 8 s ; waiting        ├── [GAP] plaque reprise, traceur repris (message)
  ├── [GAP] 429 Retry-After, 403 pause, 5xx, délai        └── [GAP] Bureau : champ du traceur absent et ignoré
  ├── [GAP] redirection, > 256 Kio, JSON invalide       [+] Réglage des positions (Direction)
  ├── [GAP] contrôles CH (numéro, NPA, boîte), FR (0,5)   ├── [GAP] activation sans secret refusée
  ├── [GAP] demandes : adresse seule (SC-003)             ├── [GAP] date future refusée, règlement exigé
  └── [GAP] deux ouvertures simultanées (R1)              └── [GAP] coupure : 404 dès la requête suivante
[+] deadlines.claim_due / notifications.fleet           [+] Droits
  ├── [GAP] 30 jours, dépassée, reportée, retirée         ├── [GAP] chaque page × Direction, Bureau, technicien, anonyme
  ├── [GAP] avant 7 h, jour fermé : rien                  ├── [GAP] carte.json : pas de « vehicles » pour le Bureau
  ├── [GAP] deux passes simultanées : une alerte (R2)     └── [GAP] menu et accès rapide du technicien sans la rubrique
  └── [GAP] échec : RESULT, code inchangé, alerte 26 h  [+] Recherche
[+] tracking.receive (ordre du contrat)                   └── [GAP] nom et plaque ; traceur jamais
  ├── [GAP] 405, secret absent/court, en-tête faux → 404
  ├── [GAP] chaîne de requête 400, 2 049 octets 413, morceaux
  ├── [GAP] réception coupée, traceur inconnu, retiré → 404
  ├── [GAP] champs invalides 400 ; futur, > 30 jours, hors heures → ignored
  ├── [GAP] 10 s → 429 ; plus ancienne que celle du jour → ignored
  └── [GAP] même jour remplacé ; deux envois simultanés
[+] effacement de la nuit (FleetConfig, commande)
  ├── [GAP] positions 30 jours, adresses 13 mois, nombres au journal
  └── [GAP] un crochet en échec : les suivants tournent, code non nul (R7)
[+] politique de contenu et bibliothèque
  ├── [GAP] carte : img-src seul différent, origine de TILES (R4)
  └── [GAP] Leaflet : empreintes, package.json (R6)
[+] CSRF
  └── [GAP] seule fleet:tracker exemptée (R5)
[+] non-régression (R8)
  ├── [GAP] menu, accès rapide, CSP des autres pages (valeur littérale)
  └── [GAP] working_day et office_week : mêmes réponses

COVERAGE: 0/42 paths tested (0 %), all planned  |  Code paths: 0/28  |  User flows: 0/14
QUALITY: ★★★:0 ★★:0 ★:0  |  GAPS: 42 (5 E2E, 0 eval)
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

LLM : aucun appel ni gabarit de modèle ; pas d'évaluation.

**Règle de non-régression** : comportements existants touchés : menu, tuile d'accès rapide et page « bientôt » de la rubrique ; CSP de toute autre page (fonction nouvelle) ; jour ouvré des retards des chantiers (déplacé par R3) ; planning du bureau (fonction voisine ajoutée) → R8 (constat CRITICAL, confidence 9/10).

**Tests prévus** (fichiers, assertions, nature, fiche de valeur) : voir « Test Plan Artifact » (`~/.gstack/projects/…-eng-review-test-plan-…md`) ; profondeur des tests sans réseau et des E2E → R9. Tests rendus obsolètes : aucun (les tests de la page « bientôt » changent de nom de route, rien n'est retiré).

Dispositions : non-régression acceptée (R8, D10) ; profondeur acceptée (R9, D11).

### 4. Performance

No issues found. Échelles : une trentaine de lieux par jour [estimated] (deux lectures, plus le fournisseur des chantiers, plus une lecture du cache) ; une dizaine de véhicules [estimated] (une lecture, états calculés en Python) ; positions : au plus véhicules × 30 lignes [estimated] ; effacements sur des tables de quelques milliers de lignes au plus [estimated], par leurs clés uniques. Une ouverture qui convertit tient un fil au plus 8 s sur 12 (3 × 4, `Dockerfile:92`, `Dockerfile:93`) ; deux ouvertures simultanées peuvent convertir la même adresse deux fois (au plus 25 appels chacune, trois comptes du bureau) : accepté, l'écriture devient idempotente avec R1. `carte.json` recalcule les lieux de la page (deux lectures) : accepté.

Dispositions : aucune.

### Outside voice

Indisponible (OUTSIDE_VOICE_UNAVAILABLE) : Codex n'est pas installé sur le poste (`CODEX_MODE: not_installed`) ; le relecteur de secours (sous-agent Claude, type Plan, lecture seule) n'a pas rendu de rapport complet dans les cinq minutes et a été arrêté. Aucune critique extérieure n'a donc été reçue : pas de tension entre relecteurs à trancher, et la revue n'est pas comptée comme validée par une seconde voix. Résultat consigné dans le journal des revues (`codex-plan-review`, `unavailable`). Correction possible : installer et connecter Codex sur le poste, ou relancer la revue quand un sous-agent peut finir dans le délai.

### Amendements de la revue (appliqués au plan, à la spécification, à la recherche, au modèle, aux contrats et au quickstart)

- D2 (structure) : pas de `purge.py` ; `tracking.purge(today)` et `geocoding.purge(today)`, réunis en une ligne par `FleetConfig.purge_expired` (plan « Exploitation », « Project Structure »).
- D3 (R1) : `carte.json` hors de la transaction de la requête ; appels sans transaction ; une écriture groupée sur la contrainte d'unicité simple de `key` ; test de deux ouvertures simultanées (plan « Conversion », recherche R5, modèle `GeocodedAddress.key`).
- D4 (R2) : `deadlines.claim_due(today)` réserve les alertes (un point de sauvegarde par alerte) et note l'heure du contrôle ; les notifications notifient seulement (plan « Couches », « Alertes », recherche R8).
- D5 (R3) : `working_day` déplacée dans `apps/interventions/planning.py`, même corps, importée sous le même nom par `notifications/worksites.py` ; alertes et positions l'utilisent (plan « Technical Context », « Changements hors de fleet », « Positions »).
- D6 (R4) : constante `TILES` de `apps/fleet/views.py`, attributs `data-` de la zone de carte, `img-src` de la carte tirée de la même constante, test (plan « Carte », recherche R10).
- D7 (R5) : l'inventaire vérifie que `fleet:tracker` est la seule vue exemptée du jeton CSRF (plan « Positions », « Droits », « Testing »).
- D8 (R6) : `package.json` (nom, version et licence de l'archive npm, réduit à la relecture de la checklist, CHK037) copié et épinglé ; ligne SEC-01 ; constat de Trivy au premier passage de la CI, sinon veille manuelle au runbook (plan « Exploitation », « Complexity Tracking », recherche R1).
- D9 (R7) : `purge_expired` isole chaque crochet ; code non nul à la fin si l'un a échoué ; test (plan « Changements hors de fleet », « Exploitation »).
- D10 (R8) : contrat de non-régression complet (plan « Constraints », « Testing », tranche 1 ; détail dans le registre et le Test Plan).
- D11 (R9) : garde automatique contre toute sortie réseau des tests ; E2E avec adresses converties créées par le test, tuiles interceptées, écoute des violations de la politique de contenu, fond de carte en erreur simulé (plan « Testing », « Conversion »).
- Sans question (qualité du code, mise en œuvre de contrats approuvés ou correction sans changement de comportement) : lecture bornée du corps des traceurs (contrat des positions, plan « Positions ») ; « 403 sur chaque page du lot », la réception répondant 404 sans le bon secret (spec FR-029, SC-006, scénario 1 de US5, contrat des routes, quickstart, plan) ; recherche par nom et plaque seulement (plan « Véhicules »).

## Decision ledger

Toutes les réponses ci-dessous sont des décisions automatiques autorisées par la consigne d'autonomie de JP (18.12.2026 : prendre les choix recommandés sans attendre, les consigner) et par la consigne du lot (session principale, 19.12.2026 : « Spec Kit complet ») ; elles restent « à valider au premier usage ».

### R1: Écritures du cache hors de la transaction de la requête
Finding: Architecture n°1, INFORMATIONAL, confidence 8/10, `specs/019-geolocalisation-vehicules/plan.md:69` (2d60608), `config/settings.py:155`, relecteur natif
Plan baseline: proposition d'origine — `locate` dans la vue `carte.json`, sous la transaction de la requête ; chaque résultat « créé ou mis à jour par la clé unique »
Runtime evidence: une transaction par requête (`config/settings.py:155`) ; vues déjà sorties de cette transaction pour un travail long (`apps/documents/views.py:103`, `apps/interventions/views_field.py:411`) ; aucun code de la conversion encore
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 portée de la transaction de `carte.json` | requête entière, appels compris (pending) | requête entière | `non_atomic_requests` ; lecture du cache, appels hors transaction, puis une transaction courte |
| R1 écriture du cache | « créé ou mis à jour par la clé » (pending) | `update_or_create` par adresse | un seul `bulk_create(update_conflicts=True, unique_fields=["key"])` ; `last_used` en une mise à jour |
Question D3:
D3 — Où se font les écritures du cache des adresses ? Project: Fildeau, lot F12. ELI10 : pour placer les lieux, le serveur demande les coordonnées à swisstopo ou à l'IGN, jusqu'à 8 secondes. Si ces appels se font dans la transaction de la page, la base garde une transaction ouverte pendant l'attente, et deux personnes qui ouvrent la carte au même moment s'attendent l'une l'autre sur la même adresse nouvelle. Stakes : une carte deux fois plus lente à se remplir, des fils du serveur occupés pour rien. Recommendation: B because les appels lents se font hors de toute transaction et l'écriture devient une seule instruction, sans course. Completeness: A 7/10, B 10/10.
Header: Cache
Options:
A) Garder la requête
Appels et écritures dans la transaction de la requête ; `update_or_create` par adresse ; attente mutuelle possible jusqu'à 8 s ; aucun effort.
B) Transaction courte (recommended)
`carte.json` hors de la transaction de la requête (comme les documents) ; lecture du cache, appels sans transaction, puis une transaction courte : un `bulk_create` avec `update_conflicts` sur la clé et `last_used` en une mise à jour ; test de deux ouvertures simultanées ; effort CC ~10 min.
State: approved
Actual answer: B) Transaction courte (recommended) — décision automatique autorisée (19.12.2026)
Accepted scope: `carte.json` (`fleet:map_data`) décorée `transaction.non_atomic_requests` ; `geocoding.locate` : une lecture du cache, appels au fournisseur hors de toute transaction, puis une transaction courte : un `bulk_create(update_conflicts=True, unique_fields=["key"], update_fields=[…])` et `last_used` en une mise à jour groupée ; contrainte d'unicité simple sur `GeocodedAddress.key` ; test de deux ouvertures simultanées (aucune attente, aucune erreur, une ligne par clé) dans `tests/fleet/`
History: none

### R2: Les alertes réservées par `fleet.deadlines`
Finding: Architecture n°2, INFORMATIONAL, confidence 8/10, `specs/019-geolocalisation-vehicules/plan.md:90` (2d60608), relecteur natif
Plan baseline: proposition d'origine — `notifications/fleet.py` crée les `DeadlineNotice` (`ignore_conflicts`) et note `deadlines_checked_at`, deux états de `fleet`
Runtime evidence: les notifications lisent les entretiens par une seule porte (`tests/test_boundaries.py:178`) ; aucun code de `fleet` encore
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R2 qui écrit les tables de `fleet` | `notifications/fleet.py` (pending) | `notifications/fleet.py` | `fleet.deadlines.claim_due(today)` réserve les alertes et note l'heure ; les notifications l'appellent dans leur transaction et notifient |
| R1 écriture du cache | approuvé (D3 : B) | inchangé | inchangé |
Question D4:
D4 — Qui écrit les alertes réservées des véhicules ? Project: Fildeau, lot F12. ELI10 : pour qu'une alerte ne parte qu'une fois, elle est notée dans une table de `fleet`. Si la passe des notifications écrit elle-même cette table, deux modules écrivent le même état, et qui change la règle d'un côté ne voit pas l'autre. Stakes : une alerte en double, ou perdue, après un changement fait d'un seul côté. Recommendation: B because une seule app écrit ses tables et la porte des notifications reste `deadlines`. Completeness: A 8/10, B 10/10.
Header: Alertes
Options:
A) Écrites par les notifications
`notifications/fleet.py` crée les lignes et note l'heure ; deux apps écrivent l'état de `fleet` ; aucun effort.
B) Réservées par fleet (recommended)
`fleet.deadlines.claim_due(today)` crée chaque ligne due dans un point de sauvegarde (la contrainte d'unicité tranche), rend seulement celles réellement créées et note l'heure du contrôle ; `notifications/fleet.py` l'appelle dans sa transaction, puis notifie ; effort CC ~5 min.
State: approved
Actual answer: B) Réservées par fleet (recommended) — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/fleet/deadlines.py` : `claim_due(today)` crée chaque `DeadlineNotice` due dans un point de sauvegarde (violation d'unicité : déjà réservée), rend seulement les alertes réellement créées et note l'heure du contrôle réussi (au plus une fois par heure) ; `apps/notifications/fleet.py` : `notify_deadlines(now)` l'appelle dans sa transaction et notifie ; tests : deux passes simultanées donnent une seule alerte ; une alerte déjà réservée ne notifie pas
History: none

### R3: Une seule règle du jour ouvré
Finding: Architecture n°3, INFORMATIONAL, confidence 9/10, `apps/notifications/worksites.py:47`, `specs/019-geolocalisation-vehicules/research.md:81`, `specs/019-geolocalisation-vehicules/plan.md:90` (2d60608), relecteur natif
Plan baseline: proposition d'origine — « jour fermé » (alertes) et « jour ouvert, hors jour férié et fermeture » (positions, D-317), sans dire quelle fonction les calcule
Runtime evidence: `working_day(day)` est dans la couche des notifications (`apps/notifications/worksites.py:47`), que `fleet` ne peut pas importer ; ses briques sont au planning (`apps/interventions/planning.py:97`, `apps/interventions/closures.py:44`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R3 règle du jour ouvré | non dite (pending) | une copie dans `fleet` | `working_day(day)` déplacée dans `apps/interventions/planning.py`, importée sous le même nom par `notifications/worksites.py` ; `fleet` l'utilise |
| R1, R2 | approuvés (D3, D4 : B) | inchangés | inchangés |
Question D5:
D5 — Où vit la règle « jour ouvré » ? Project: Fildeau, lot F12. ELI10 : un jour ouvré, c'est un jour ouvert de l'entreprise qui n'est ni férié ni fermé. Cette règle existe déjà pour l'alerte des retards des chantiers, mais dans un module que la géolocalisation n'a pas le droit d'importer. La recopier, c'est deux règles à tenir d'accord. Stakes : une alerte ou une position acceptée un jour férié d'un côté seulement. Recommendation: B because une seule définition sert les chantiers, les alertes et les positions. Completeness: A 8/10, B 10/10.
Header: Jour ouvré
Options:
A) Copie dans fleet
Trois lignes recopiées dans `fleet` ; deux règles à garder d'accord ; aucun fichier partagé touché.
B) Règle au planning (recommended)
`working_day` déplacée dans `apps/interventions/planning.py` (même corps) ; `apps/notifications/worksites.py` l'importe sous le même nom (aucun appelant changé) ; heures des positions par `company_hours()` et `DayHours.of(...).ranges()` ; effort CC ~5 min.
State: approved
Actual answer: B) Règle au planning (recommended) — décision automatique autorisée (19.12.2026)
Accepted scope: `working_day(day)` déplacée de `apps/notifications/worksites.py` vers `apps/interventions/planning.py` (même corps, publique) ; `apps/notifications/worksites.py` l'importe sous le même nom ; `fleet` l'utilise pour les alertes et pour les heures des positions (avec `company_hours()` et `DayHours.of(...).ranges()`) ; tests des retards des chantiers inchangés et verts
History: none

### R4: Le fond de carte décrit à un seul endroit
Finding: Architecture n°4, INFORMATIONAL, confidence 8/10, `specs/019-geolocalisation-vehicules/plan.md:76` (2d60608), `specs/019-geolocalisation-vehicules/contracts/routes.md:45`, relecteur natif
Plan baseline: proposition d'origine — adresse des tuiles dans `map.js`, origine dans la CSP de la vue
Runtime evidence: aucun code encore ; la CSP du socle est une constante (`apps/core/middleware.py:1`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 source du fond de carte | deux écritures (pending) | deux écritures | constante `TILES` (adresse, origine, mention, niveaux) dans `apps/fleet/views.py` ; la page la passe au script par des attributs `data-` ; la CSP prend l'origine de la même constante ; test |
| R1 à R3 | approuvés (D3 à D5 : B) | inchangés | inchangés |
Question D6:
D6 — Où s'écrit l'adresse du fond de carte ? Project: Fildeau, lot F12. ELI10 : l'adresse des images de swisstopo serait écrite dans le script de la carte et, à part, dans la règle de sécurité qui autorise ces images. Changer l'une sans l'autre et la carte devient grise, sans erreur au serveur. Stakes : une carte vide après une mise à jour du fournisseur. Recommendation: B because une seule écriture, et un test compare la règle à l'adresse. Completeness: A 8/10, B 10/10.
Header: Tuiles
Options:
A) Deux écritures
Adresse dans `map.js`, origine dans la vue ; à tenir d'accord à la main ; aucun effort.
B) Une constante (recommended)
`TILES` dans `apps/fleet/views.py` ; attributs `data-` sur la zone de la carte ; aucun hôte dans le script ; test : l'`img-src` de la carte = celle du socle + l'origine de `TILES` ; effort CC ~5 min.
State: approved
Actual answer: B) Une constante (recommended) — décision automatique autorisée (19.12.2026)
Accepted scope: constante `TILES` dans `apps/fleet/views.py` (modèle d'adresse, origine, mention, `minZoom` 8, `maxZoom` 18, `maxNativeZoom` 16) ; attributs `data-` sur la zone de carte ; aucun hôte dans `map.js` ; `img-src` de la carte = celle du socle + l'origine de `TILES`, par `content_security_policy(img_sources=…)` ; test de cette égalité
History: none

### R5: Une seule vue exemptée du jeton CSRF
Finding: Architecture n°5 (sécurité), INFORMATIONAL, confidence 8/10, `specs/019-geolocalisation-vehicules/contracts/routes.md:18`, `config/settings.py:110`, relecteur natif
Plan baseline: proposition d'origine — `fleet:tracker` publique, `csrf_exempt`, POST seule ; aucun contrôle des autres exemptions
Runtime evidence: aucune vue exemptée aujourd'hui (`grep -rn csrf_exempt apps` vide) ; inventaire des routes publiques (`tests/test_access_inventory.py:15`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R5 garde-fou des exemptions CSRF | aucun (pending) | aucun | `tests/test_access_inventory.py` : seule `fleet:tracker` est exemptée ; elle est publique, POST seule, et répond 404 sans le secret |
| R1 à R4 | approuvés (D3 à D6 : B) | inchangés | inchangés |
Question D7:
D7 — Faut-il interdire toute autre exemption du jeton CSRF ? Project: Fildeau, lot F12. ELI10 : un traceur ne peut pas envoyer le jeton qui protège les formulaires ; son adresse en est donc dispensée, la première de l'application. Sans garde-fou, une deuxième dispense pourrait s'ajouter sans que personne le voie et ouvrir un formulaire du bureau aux sites malveillants. Stakes : falsification de requêtes (harm : authz). Recommendation: B because le test fait d'une règle orale un contrôle de la CI. Completeness: A 7/10, B 10/10.
Header: CSRF
Options:
A) Pas de contrôle
La dispense de la réception reste seule par habitude ; aucun effort.
B) Inventaire (recommended)
Le test d'inventaire liste les vues exemptées : `fleet:tracker` seule, publique, POST seule, 404 sans le secret ; harm évité : authz ; effort CC ~5 min.
State: approved
Actual answer: B) Inventaire (recommended) — décision automatique autorisée (19.12.2026)
Accepted scope: `tests/test_access_inventory.py` : la liste des vues exemptées du jeton CSRF est `fleet:tracker` seule ; cette vue est publique (dans `EXPECTED_PUBLIC`), POST seule, et répond 404 sans le bon secret
History: none

### R6: Inventaire et veille de Leaflet
Finding: Architecture n°6 (chaîne d'approvisionnement), INFORMATIONAL, confidence 7/10, `specs/019-geolocalisation-vehicules/plan.md:15` et `:192` (2d60608), `docs/security/controls.md:9`, relecteur natif
Plan baseline: proposition d'origine (D-314) — fichiers copiés, empreintes épinglées par un test, procédure de mise à jour au runbook ; hors de Dependabot
Runtime evidence: inventaire et analyses : pip-audit, Trivy sur l'image (OS et Python), Dependabot (`docs/security/controls.md:9`) ; analyse de la nuit de la version en service (`docs/security/controls.md:16`) ; aucune bibliothèque JavaScript copiée aujourd'hui
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R6 inventaire et veille | empreintes et runbook (pending) | empreintes et runbook | en plus : le `package.json` d'origine copié avec la bibliothèque (et épinglé) ; ligne SEC-01 dans `controls.md` ; au premier passage de la CI, vérifier que Trivy la liste, sinon veille manuelle écrite au runbook |
| R1 à R5 | approuvés (D3 à D7 : B) | inchangés | inchangés |
Question D8:
D8 — Comment surveiller les failles de Leaflet ? Project: Fildeau, lot F12. ELI10 : Leaflet est copiée dans le dépôt ; les outils qui cherchent les failles connues ne regardent que les paquets Python et le système. Une faille publiée demain dans Leaflet passerait inaperçue. Stakes : une faille connue servie aux postes du bureau. Recommendation: B because l'analyse existante de l'image peut reconnaître la bibliothèque par son `package.json`, sans outil nouveau, et l'inventaire écrit la nomme. Completeness: A 7/10, B 9/10 (la reconnaissance par Trivy reste à constater sur la CI).
Header: Leaflet
Options:
A) Empreintes seules
Intégrité prouvée, failles connues non suivies ; aucun effort.
B) Inventaire et analyse (recommended)
`package.json` d'origine copié et épinglé ; ligne SEC-01 ; constat sur la CI, sinon veille manuelle au runbook ; effort CC ~10 min.
State: approved
Actual answer: B) Inventaire et analyse (recommended) — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/fleet/static/fleet/leaflet/package.json` (celui de l'archive npm vérifiée) copié et épinglé par `tests/fleet/test_leaflet_files.py` ; ligne SEC-01 de `docs/security/controls.md` (Leaflet 1.9.4, fichiers copiés, veille) ; au premier passage de la CI, constater dans le tableau de Trivy si `leaflet` 1.9.4 est listée ; sinon, veille manuelle écrite au runbook (« Mettre à jour la bibliothèque de carte »)
History: amendé le 19.12.2026 à la relecture de la checklist (CHK037), décision automatique autorisée : le `package.json` copié est réduit au nom, à la version et à la licence, l'original portant 27 dépendances de construction que l'inventaire des dépendances de GitHub prendrait pour celles de Fildeau ; veille manuelle précisée (avis du dépôt de Leaflet et base OSV, chaque mois et à chaque lot qui touche la carte)

### R7: Chaque crochet de l'effacement de la nuit tourne
Finding: Architecture n°7 (conservation des données), INFORMATIONAL, confidence 7/10, `apps/core/management/commands/purge_expired.py:31`, `config/settings.py:85`, `config/settings.py:87`, `docs/operations/runbook.md:166`, relecteur natif
Plan baseline: proposition d'origine — crochet `FleetConfig.purge_expired` (positions 30 jours, adresses 13 mois) appelé par la commande existante, comme les autres
Runtime evidence: la commande appelle les crochets l'un après l'autre, sans isoler un échec (`apps/core/management/commands/purge_expired.py:31` à `:34`) ; `fleet` se placera entre `apps.documents` (`config/settings.py:85`) et `apps.notifications` (`config/settings.py:87`) ; l'effacement passe avant la sauvegarde et un échec ne se voit que dans le journal (`docs/operations/runbook.md:166`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R7 isolement des crochets | aucun : un crochet en échec arrête les suivants (pending) | aucun | chaque crochet dans son propre essai ; app et type de l'erreur au journal ; les suivants tournent ; code de sortie non nul à la fin si un crochet a échoué ; test |
| R1 à R6 | approuvés (D3 à D8 : B) | inchangés | inchangés |
Question D9:
D9 — Un échec dans l'effacement de la nuit doit-il arrêter les autres effacements ? Project: Fildeau, lot F12. ELI10 : chaque nuit, une commande efface ce qui a dépassé sa durée de conservation, module après module. Aujourd'hui, si un module échoue, ceux qui suivent ne sont pas effacés cette nuit-là, avec pour seul signe une ligne dans le journal du serveur. Avec F12, l'effacement des positions des véhicules (des données personnelles, gardées 30 jours au plus) dépendrait du bon passage des modules d'avant. Stakes : des positions d'employés gardées plus longtemps que la règle écrite (harm : privacy). Recommendation: B because chaque effacement tourne quoi qu'il arrive aux autres, et l'échec reste visible par le code de sortie. Completeness: A 7/10, B 10/10.
Header: Purge nuit
Options:
A) Laisser la commande
Un crochet en échec arrête les suivants ; aucune ligne changée dans `core` ; aucun effort.
B) Isoler chaque crochet (recommended)
`apps/core/management/commands/purge_expired.py` : chaque crochet dans son propre essai ; une erreur écrit l'app et son type au journal (jamais de donnée), les suivants tournent, la commande finit avec un code non nul ; test dans `tests/core/test_purge.py` ; harm évité : privacy ; effort CC ~10 min.
State: approved
Actual answer: B) Isoler chaque crochet (recommended) — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/core/management/commands/purge_expired.py` : chaque crochet d'app dans son propre essai ; une erreur écrit l'app et le type de l'erreur (jamais de donnée) ; les crochets suivants tournent ; la commande finit avec un code non nul si un crochet a échoué ; test dans `tests/core/test_purge.py` (un crochet en erreur, le suivant tourne, code non nul)
History: none

### R8: Contrat de non-régression
Finding: Tests, règle de non-régression, CRITICAL, confidence 9/10, `apps/core/templates/base.html:53`, `apps/core/sections.py:181`, `apps/core/middleware.py:1`, `apps/notifications/worksites.py:47`, `apps/interventions/planning.py:418`, relecteur natif
Plan baseline: aucun contrat écrit ; le plan liste les changements hors de `fleet` (`specs/019-geolocalisation-vehicules/plan.md:54` à `:56`, 2d60608)
Runtime evidence: tests qui nomment la page « bientôt » (`tests/core/test_shell.py:41`, `tests/core/test_shell.py:97`, `tests/interventions/test_home_phone.py:33`, `tests/interventions/test_home_phone.py:48`, `tests/interventions/test_home_phone.py:59`) ; CSP comparée à la constante, pas à sa valeur (`tests/core/test_security_headers.py:54`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R8 couverture de non-régression | non écrite (pending) | contrat complet, quatre assertions | tests existants adaptés seulement |
| R1 à R7 | approuvés (D3 à D9 : B) | inchangés | inchangés |
Question D10:
D10 — Comment protéger ce qui marche déjà ? Project: Fildeau, lot F12. ELI10 : F12 remplace la page « bientôt » de la rubrique, écrit la règle de sécurité des pages par une fonction et déplace la règle du jour ouvré. Le lien du menu, la tuile d'accès rapide, la règle de sécurité de toutes les autres pages, l'alerte des retards des chantiers et le planning doivent rester identiques. Changement voulu : la route `soon:geolocalisation` disparaît, la même adresse est servie par `fleet:map`. Recommendation: A because chaque comportement gardé a son assertion. Completeness: A 10/10, B 7/10.
Header: Régression
Options:
A) Contrat complet (recommended)
(1) menu : « Géolocalisation » à la même place, même icône, `aria-current` sur la rubrique, adresse `/geolocalisation/` ; tuile de l'« Accès rapide » au bureau seulement, aucune chez le technicien ; (2) CSP de toute autre page : chaîne identique, valeur littérale dans le test ; (3) `working_day` : mêmes réponses (jour ouvert, samedi, jour férié, fermeture), tests des retards des chantiers inchangés et verts ; (4) `office_week` inchangé, tests du planning inchangés et verts ; tests de la page « bientôt » adaptés (nom de route) ; effort CC ~10 min.
B) Tests existants
Noms de route adaptés ; aucune assertion nouvelle ; la valeur de la CSP n'est pas fixée ; effort CC ~3 min.
State: approved
Actual answer: A) Contrat complet (recommended) — décision automatique autorisée (19.12.2026)
Accepted scope: (1) menu : « Géolocalisation » à la même place, même icône `i-pin`, `aria-current` sur la rubrique, adresse `/geolocalisation/` ; tuile de l'« Accès rapide » au bureau seulement, aucune chez le technicien ; (2) CSP de toute autre page : valeur littérale dans `tests/core/test_security_headers.py`, inchangée ; (3) `working_day` : mêmes réponses (jour ouvert, samedi, jour férié, fermeture), tests des retards des chantiers inchangés et verts ; (4) `office_week` inchangé, tests du planning inchangés et verts ; tests qui nomment `soon:geolocalisation` adaptés à `fleet:map` (`tests/core/test_shell.py`, `tests/interventions/test_home_phone.py`)
History: none

### R9: Tests sans réseau et E2E de la carte
Finding: Tests, INFORMATIONAL, confidence 8/10, `specs/019-geolocalisation-vehicules/plan.md:73` et `:128` (2d60608), relecteur natif
Plan baseline: proposition d'origine — « un faux transport enregistre chaque demande … aucun test ne sort sur le réseau » ; E2E « tuiles interceptées et conversion simulée », sans dire comment le serveur des E2E évite le réseau
Runtime evidence: les E2E interceptent déjà des requêtes du navigateur (`tests/e2e/test_field.py:112`, `tests/e2e/test_notifications.py:509`) ; aucun garde-fou réseau dans les tests aujourd'hui
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R9 profondeur des tests sans réseau | faux transport par test (pending) | faux transport par test | en plus : garde automatique (tout appel réel du transport échoue) ; E2E : cache rempli d'avance, tuiles interceptées, écoute des violations de CSP, fond de carte en erreur simulé |
| R1 à R8 | approuvés (D3 à D9 : B ; D10 : A) | inchangés | inchangés |
Question D11:
D11 — Jusqu'où vérifier que les tests ne sortent jamais sur le réseau ? Project: Fildeau, lot F12. ELI10 : la CI ne doit dépendre ni de swisstopo ni de l'IGN, et un test ne doit jamais envoyer une adresse, même fictive, à un vrai service. Stakes : une CI rouge quand un service public est lent, ou des adresses d'essai envoyées dehors. Recommendation: B because le garde rend toute sortie impossible, sans crochet dans le code de production, et les E2E prouvent la page sans réseau. Completeness: A 7/10, B 10/10.
Header: Tests réseau
Options:
A) Faux transport par test
Chaque test qui convertit remplace le transport ; un test oublié pourrait sortir ; aucun effort de plus.
B) Garde et E2E fermés (recommended)
Garde automatique dans `tests/conftest.py` (le transport réel lève une erreur) ; E2E : lignes du cache créées par le test, tuiles servies par `page.route`, écoute de `securitypolicyviolation` (zéro), fond de carte en erreur simulé ; effort CC ~10 min.
State: approved
Actual answer: B) Garde et E2E fermés (recommended) — décision automatique autorisée (19.12.2026)
Accepted scope: garde automatique dans `tests/conftest.py` : tout appel du transport réel de la conversion lève une erreur ; faux transport enregistreur pour SC-003 ; E2E (`tests/e2e/test_fleet.py`) : lignes `GeocodedAddress` créées par le test, tuiles servies par `page.route`, aucune `securitypolicyviolation`, fond de carte en erreur simulé (phrase et liste complète)
History: none

Approval readiness: PASS — vérifiés : D2 (structure : B) ; R1 (D3 : B) ; R2 (D4 : B) ; R3 (D5 : B) ; R4 (D6 : B) ; R5 (D7 : B) ; R6 (D8 : B) ; R7 (D9 : B) ; R8 (D10 : A, contrat de non-régression approuvé tel quel) ; R9 (D11 : B). Chaque réponse est l'« Actual answer » de son registre, décision automatique autorisée (consigne de JP du 18.12.2026, consigne du lot du 19.12.2026). Amendements sans question : mise en œuvre de FR-013 et FR-019, de FR-029 et du contrat des positions, approuvés à la clarification (D-310 à D-313), sans comportement nouveau.

## Fin de la revue (plan-eng-review)

### Décisions finales : TODOS.md

Aucun TODO proposé. Le dépôt n'a pas de `TODOS.md` : les suites vont au backlog (`docs/plans/backlog.md`) et à `docs/plans/current.md`. Candidats examinés, dont aucun n'est un travail d'ingénierie à reporter : la veille manuelle de Leaflet si Trivy ne la liste pas (dans le lot, R6) ; l'adaptation du format si le fournisseur des traceurs ne parle pas OsmAnd, le contact du User-Agent de la conversion, le secret, les traceurs et l'information écrite (« Pour JP » : décisions de JP et du client, pas un report).

### Hors du périmètre (NOT in scope)

- Localisation des téléphones ou des ordinateurs : jamais (FR-012, consigne du lot).
- Trajets, vitesse, cap et historique fin : jamais gardés (minimisation, une position par véhicule et par jour, D-318).
- Choix, achat et abonnement des traceurs : à JP et au client, puisqu'ils coûtent (« Pour JP »).
- Activation de la réception sur le dev partagé : après l'information écrite des employés et la pose du secret (« Pour JP », runbook).
- Format d'un fournisseur de traceurs autre qu'OsmAnd : adapté quand le fournisseur sera choisi.
- Fond de carte hors ligne ou serveur de tuiles propre : le fond public gratuit suffit, et il se remplace par une constante (D6).
- Itinéraires et tournées : hors du backlog F12.

### Ce qui existe déjà

Voir le tableau du Step 0 (A) : planning, fournisseur des chantiers, jours fermés, horaires, jour à Zurich, clé normalisée des immeubles, politiques d'accès, en-têtes de sécurité, vues hors de la transaction de la requête, journal, recherche, notifications et passe de la minute, effacement de la nuit, fichier d'environnement facultatif, frontières, inventaire des routes, contrôle des migrations. Tout est réutilisé ; `working_day` est déplacée, pas recopiée (D5) ; aucun code partagé nouveau, donc aucune grille de réutilisation à remplir.

### Diagrammes

```text
OUVERTURE DE LA CARTE
navigateur ── GET /geolocalisation/ ──► places.today(jour) ──► liste rendue par le serveur (aucun appel extérieur)
    └── GET carte.json (hors de la transaction de la requête)
          places.today(jour) ──► immeubles ──► geocoding.locate(budget)
              1 lecture du cache (clés normalisées)
              ├─ placée ───────────────────────────────────────► repère
              ├─ introuvable (moins de 7 j) ou en échec (moins de 15 min) ──► unplaced
              └─ absente ou à retenter ──► fournisseur (NPA à 4 chiffres : swisstopo ; à 5 : IGN)
                    bornes : 25 adresses, 3 s par appel, 8 s en tout
                    ├─ coordonnées dans le pays ──► placée
                    ├─ rien, ambiguë ou hors du pays ──► introuvable
                    ├─ 429, 403, 5xx ou délai ──► en échec (pause du fournisseur)
                    └─ bornes atteintes ──► waiting (une nouvelle demande après 5 s)
              transaction courte : bulk_create(update_conflicts, unique_fields=["key"]) ; last_used groupé

RÉCEPTION D'UNE POSITION (ordre du contrat des positions)
méthode POST ? ─ non ─► 405
secret posé (32 caractères au moins) ? ─ non ─► 404 ┐
en-tête Authorization égal (temps constant) ? ─ non ─► 404 ┘ aucune lecture de la base
chaîne de requête ? ─ oui ─► 400
corps de plus de 2 048 octets (flux, même par morceaux) ? ─ oui ─► 413
réception activée par la Direction ? ─ non ─► 404
champs valides (id, lat, lon, timestamp ; UTF-8) ? ─ non ─► 400
traceur inscrit, véhicule au parc ? ─ non ─► 404
datée du futur (plus de 2 min) ou de plus de 30 jours ? ─ oui ─► 200 ignored
hors des heures de travail (working_day, horaires) ? ─ oui ─► 200 ignored
même véhicule il y a moins de 10 s ? ─ oui ─► 429 (Retry-After: 10)
plus ancienne que la position gardée du jour ? ─ oui ─► 200 ignored ; sinon créée ou remplacée ─► 200 ok

ALERTES DES ÉCHÉANCES (passe de la minute)
notifications_tick ─► urgences ─► retards des chantiers ─► notify_deadlines(maintenant)
    avant 7 h ou jour fermé (planning.working_day) ─► rien
    transaction : deadlines.claim_due(jour)
        dues : échéance dans 30 jours au plus (soon) ou dépassée (overdue), sans alerte pour cette date
        chaque DeadlineNotice dans un point de sauvegarde ; violation d'unicité = déjà réservée
        ─► alertes réellement créées ─► notify(chaque compte actif de la Direction)
    échec ─► journal (type) et RESULT fleet deadlines=failed ; code de sortie inchangé
```

Commentaires en tête de module à écrire : `apps/fleet/tracking.py` (ordre des contrôles ci-dessus) et `apps/fleet/geocoding.py` (états du cache).

### Modes de panne

| Chemin nouveau | Panne réaliste | Test | Traitement | L'utilisateur le voit ? |
|---|---|---|---|---|
| Conversion (`geocoding.locate`) | fournisseur lent ou injoignable, 429, 403 | bornes, délai, 429, 403, 5xx (T1) | lieu « Pas placé sur la carte », pause du fournisseur, nouvel essai après 15 min | oui : mention sur le lieu |
| Conversion | réponse changée par le fournisseur (forme, pays) | contrôles des réponses suisses et françaises | refusée comme un échec | oui : mention sur le lieu |
| Cache des adresses | deux ouvertures simultanées | concurrence (T1) | écriture groupée idempotente sur la clé | rien à voir : aucune erreur |
| Carte (navigateur) | tuiles bloquées, fournisseur en panne | E2E du fond de carte en erreur (T12) | phrase sous la carte, liste complète | oui : phrase |
| Données de la carte | trop d'adresses nouvelles | bornes (T1) | `waiting`, une nouvelle demande après 5 s | oui : lieux « Pas placé » le temps de la conversion |
| Alertes des échéances | contrôle en échec | bloc isolé de la passe (T2) | `RESULT fleet deadlines=failed`, avertissement sur la page des véhicules après 26 h | oui : Direction |
| Alertes des échéances | deux passes simultanées | concurrence (T2) | contrainte d'unicité : une alerte | rien à voir : une alerte |
| Réception des positions | envois massifs, secret faux | 404, 413, 429 (T8) | 404 sans lecture de la base | voulu : l'émetteur ne voit qu'un 404 ; base intacte |
| Réception des positions | secret volé chez le fournisseur | contrôles du traceur, des heures et de la fréquence | rotation du secret et coupure par la Direction (runbook) | en partie : positions anormales visibles par la Direction |
| Effacement de la nuit | crochet d'une autre app en erreur | isolement (T7) | les crochets suivants tournent, code non nul, journal | oui : code de sortie et journal |

Lacunes critiques (aucun test, aucun traitement et panne silencieuse) : 0.

### Stratégie de parallélisation

| Step | Modules touched | Depends on |
|------|----------------|------------|
| Fondations | apps/fleet, apps/core (menu, rubriques, CSP), config, tests | — |
| Purge isolée | apps/core (commande), tests/core | — |
| Jour ouvré déplacé | apps/interventions, apps/notifications | — |
| US1 Carte du jour | apps/fleet, apps/interventions (team_day) | Fondations |
| US2 Véhicules | apps/fleet, apps/core (recherche) | Fondations |
| US5 Droits | tests/fleet, tests | US1, US2 |
| US3 Alertes | apps/fleet, apps/notifications | US2, Jour ouvré déplacé, fusion de F6 et F9 |
| US4 Positions | apps/fleet, deploy | US2, Jour ouvré déplacé |
| US6 Look | apps/fleet (gabarits, styles), tests/e2e | US1, US2 |
| Documents | docs, specs | tout |

**Parallel lanes:** Lane A: Fondations → US1 → US2 → US5 → US4 → US6 (apps/fleet) / Lane B: Purge isolée (apps/core, commande ; indépendante) / Lane C: Jour ouvré déplacé → US3 (apps/notifications, après la fusion de F6 et F9).
**Execution order:** une seule session dans une seule copie : B et le début de C (petits) d'abord, puis A ; US3 après la fusion de F6 et F9 dans `main` (migration des notifications regénérée) ; documents à la fin.
**Conflict flags:** `apps/core` est touché par A (menu, rubriques, recherche, CSP) et par B (commande), dans des fichiers distincts ; `apps/notifications`, `sections.py`, `settings.py`, `urls.py` et `tests/test_boundaries.py` le sont aussi par F6 et F9 : fusionner `main` souvent, garder les deux côtés.

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

- [ ] **T1 (P1, human: ~4h / CC: ~15min)** — geocoding — Écrire le cache des adresses hors de la transaction de la requête
  - Surfaced by: Architecture n°1 (R1, D3) — écriture du cache sous `ATOMIC_REQUESTS`, attente mutuelle possible
  - Files: `apps/fleet/geocoding.py`, `apps/fleet/views.py`, `apps/fleet/models.py`, `tests/fleet/test_geocoding.py`
  - Verify: `uv run pytest tests/fleet/test_geocoding.py` (deux ouvertures simultanées : aucune attente, une ligne par clé)
- [ ] **T2 (P1, human: ~3h / CC: ~10min)** — deadlines — Réserver les alertes dans `fleet.deadlines.claim_due` ; les notifications notifient seulement
  - Surfaced by: Architecture n°2 (R2, D4) — deux apps écrivent l'état de `fleet`
  - Files: `apps/fleet/deadlines.py`, `apps/notifications/fleet.py`, `tests/fleet/test_deadlines.py`, `tests/test_boundaries.py`
  - Verify: `uv run pytest tests/fleet/test_deadlines.py tests/test_boundaries.py` (deux passes simultanées : une alerte)
- [ ] **T3 (P1, human: ~1h / CC: ~5min)** — planning — Déplacer `working_day` dans `apps/interventions/planning.py`
  - Surfaced by: Architecture n°3 (R3, D5) — règle du jour ouvré dans la couche des notifications
  - Files: `apps/interventions/planning.py`, `apps/notifications/worksites.py`
  - Verify: tests des retards des chantiers et du planning inchangés et verts
- [ ] **T4 (P1, human: ~2h / CC: ~10min)** — map — Constante `TILES`, attributs `data-` et `img-src` tirée de la même constante
  - Surfaced by: Architecture n°4 (R4, D6) — deux écritures de l'hôte des tuiles
  - Files: `apps/fleet/views.py`, `apps/fleet/templates/fleet/map.html`, `apps/fleet/static/fleet/map.js`, `apps/core/middleware.py`, `tests/fleet/test_map.py`
  - Verify: l'en-tête de la carte ne diffère du socle que par `img-src` et l'origine de `TILES`
- [ ] **T5 (P1, human: ~1h / CC: ~5min)** — security — Inventaire : `fleet:tracker` seule vue exemptée du jeton CSRF
  - Surfaced by: Architecture n°5 (R5, D7) — première exemption sans garde-fou
  - Files: `tests/test_access_inventory.py`
  - Verify: `uv run pytest tests/test_access_inventory.py`
- [ ] **T6 (P2, human: ~2h / CC: ~10min)** — supply-chain — `package.json` réduit de Leaflet (nom, version, licence) épinglé, ligne SEC-01, constat de Trivy, veille écrite
  - Surfaced by: Architecture n°6 (R6, D8) — bibliothèque copiée hors de l'inventaire
  - Files: `apps/fleet/static/fleet/leaflet/package.json`, `tests/fleet/test_leaflet_files.py`, `docs/security/controls.md`, `docs/operations/runbook.md`
  - Verify: test des empreintes vert ; tableau de Trivy du premier passage de la CI lu
- [ ] **T7 (P1, human: ~2h / CC: ~10min)** — purge — Isoler chaque crochet de `purge_expired`, code non nul en cas d'échec
  - Surfaced by: Architecture n°7 (R7, D9) — un crochet en échec arrête les suivants
  - Files: `apps/core/management/commands/purge_expired.py`, `tests/core/test_purge.py`
  - Verify: `uv run pytest tests/core/test_purge.py` (un crochet en erreur, le suivant tourne, code non nul)
- [ ] **T8 (P1, human: ~3h / CC: ~10min)** — tracking — Lire le corps des traceurs depuis le flux, 2 049 octets au plus
  - Surfaced by: Qualité du code n°1 — lecture bornée du corps (contrat des positions)
  - Files: `apps/fleet/tracking.py`, `tests/fleet/test_tracking.py`
  - Verify: corps de 2 049 octets et corps par morceaux : 413 ; texte non UTF-8 : 400
- [ ] **T9 (P2, human: ~1h / CC: ~5min)** — rights — Tester « 403 sur chaque page », la réception répondant 404 sans le bon secret
  - Surfaced by: Qualité du code n°2 — FR-029 précisé
  - Files: `tests/fleet/test_rights.py`
  - Verify: chaque route × Direction, Bureau, technicien, non connecté
- [ ] **T10 (P1, human: ~1h / CC: ~5min)** — search — `VehicleSearch` lit le nom et la plaque seulement
  - Surfaced by: Qualité du code n°3 — FR-013 et FR-019, identifiant du traceur réservé à la Direction
  - Files: `apps/fleet/search.py`, `tests/fleet/test_search.py`
  - Verify: un identifiant de traceur ne trouve rien
- [ ] **T11 (P1, human: ~3h / CC: ~10min)** — regression — Contrat de non-régression : menu, accès rapide, CSP littérale, `working_day`, `office_week`
  - Surfaced by: Tests, règle de non-régression (R8, D10, CRITICAL)
  - Files: `tests/core/test_shell.py`, `tests/core/test_security_headers.py`, `tests/interventions/test_home_phone.py`
  - Verify: tests existants verts ; valeur littérale de la CSP des autres pages
- [ ] **T12 (P1, human: ~3h / CC: ~15min)** — tests — Garde réseau automatique et E2E fermés de la carte
  - Surfaced by: Tests (R9, D11) — aucune garde contre une sortie réseau
  - Files: `tests/conftest.py`, `tests/e2e/test_fleet.py`
  - Verify: un appel du transport réel échoue ; E2E : tuiles par `page.route`, aucune `securitypolicyviolation`
- [ ] **T13 (P2, human: ~1h / CC: ~5min)** — structure — Chaque propriétaire efface sa table, une ligne au compte rendu
  - Surfaced by: Step 0, barrière de complexité (D2) — arrangement plus petit
  - Files: `apps/fleet/tracking.py`, `apps/fleet/geocoding.py`, `apps/fleet/apps.py`, `tests/fleet/test_purge.py`
  - Verify: positions de 31 jours et adresses de 13 mois sans usage effacées, nombres au journal

_No new tasks from Performance._

Hypothèse des estimations (temps humain ÷ temps CC) : fonctionnalités ~30x, tests ~50x, architecture ~5x. Liste enregistrée pour /autoplan (`gstack-tasks add --phase eng-review`, 13 tâches) ; elle entre dans `tasks.md` par `/speckit-tasks`.

### Décisions non résolues

Aucune.

### Completion summary

- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 7 issues found
- Code Quality Review: 3 issues found
- Test Review: diagram produced, 42 gaps identified (tests still to write, all planned ; 2 findings : R8 CRITICAL, R9)
- Performance Review: 0 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex — unavailable (Codex CLI not installed ; native Claude subagent fallback stopped after five minutes without a complete report)
- Parallelization: 3 lanes, 2 parallel / 1 sequential
- Lake Score: 8/9 = answers picking a 10/10 option / answers scored for Completeness (D8 : B at 9/10)

Suppressed findings : aucun.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback gave no complete report within five minutes) | 0 findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 12 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable) ; native Claude subagent fallback (Plan, read-only) stopped when the five-minute timer finished first, without a complete report ; no outside findings and no outside coverage claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (12 findings mapped to tasks T1–T13, every decision approved by authorized auto-decision) — eng review required

NO UNRESOLVED DECISIONS
