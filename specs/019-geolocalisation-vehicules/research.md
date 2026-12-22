# Recherche — Géolocalisation et véhicules (spec 019, lot F12)

Date : 19.12.2026. Sources lues ce jour-là (par l'agent ou par un agent de lecture du web), avec ce qui a été vérifié à la main. Chaque choix est une décision « proposé (agent), à valider au premier usage » (D-314 à D-319), comme le demande la consigne d'autonomie.

## R1 — Bibliothèque de carte : Leaflet 1.9.4, servie par Fildeau (D-314)

**Décision** : Leaflet 1.9.4 (licence BSD-2-Clause), fichiers copiés dans le dépôt (`apps/fleet/static/fleet/leaflet/` : `leaflet.js`, `leaflet.js.map`, `leaflet.css`, `images/`, `LICENSE`) et servis par Fildeau ; aucun script tiers, aucun CDN.

**Provenance vérifiée le 19.12.2026** :

- archive `leaflet-1.9.4.tgz` du registre npm (869 361 octets), dont l'empreinte SHA-512 est égale à l'intégrité publiée par le registre (`dist.integrity`, `sha512-nxS1ynzJ…FA74PA==`) ;
- `dist/leaflet.js` : `sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=` et `dist/leaflet.css` : `sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=`, égales aux empreintes d'intégrité publiées sur la page de téléchargement de Leaflet (leafletjs.com/download.html) : deux sources indépendantes concordent ;
- l'archive `leaflet.zip` des versions GitHub contient un `leaflet.js` construit autrement (en-tête `1.9.4+v1.d15112c`, empreinte différente) : écartée, faute de concordance avec l'empreinte publiée.

Un test épingle l'empreinte de chaque fichier copié (`tests/fleet/test_leaflet_files.py`) : toute modification devient une décision et une mise à jour du test. `leaflet.js.map` est gardé parce que le stockage des fichiers statiques (empreintes de WhiteNoise, Django 5.2) suit la référence `sourceMappingURL` du script et refuse un fichier manquant ; les images sont citées par `leaflet.css`.

**Mises à jour** : Dependabot ne suit pas un fichier copié. Procédure écrite au runbook (« Mettre à jour la bibliothèque de carte ») : même double vérification, test mis à jour, revue. Aucune faille publiée pour Leaflet (page des avis de sécurité du dépôt Leaflet, lue le 19.12.2026) ; la 2.0 est encore en bêta : écartée.

**Alternatives** : OpenLayers (plus lourd, plus complexe pour une carte de repères) ; MapLibre GL (WebGL et tuiles vectorielles : style et source à héberger) ; image statique (aucune interaction, pas de repère par lieu).

**Sous la CSP stricte** : Leaflet place ses éléments par les propriétés de style du DOM (permises par `style-src 'self'`), pas par des attributs `style` ; le drapeau de sa mention de source est un SVG à attributs `fill`. Les fenêtres et étiquettes des repères reçoivent des éléments construits avec `textContent`, jamais une chaîne HTML (aucune donnée de Fildeau interprétée comme HTML).

**Revue technique (19.12.2026, D8)** : le `package.json` de l'archive npm, réduit au nom, à la version et à la licence (l'original porte 27 dépendances de construction, que l'inventaire des dépendances de GitHub prendrait pour celles de Fildeau ; relecture de la checklist, CHK037), est copié avec la bibliothèque (épinglé par le même test) ; il nomme la bibliothèque et sa version pour l'inventaire (ligne SEC-01) et pour l'analyse de l'image par Trivy, à constater au premier passage de la CI (sinon veille manuelle au runbook).

## R2 — Fond de carte : carte nationale grise de swisstopo (D-314)

**Décision** : tuiles XYZ en EPSG:3857 de la couche `ch.swisstopo.pixelkarte-grau` (carte nationale suisse en gris), `https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.pixelkarte-grau/default/current/3857/{z}/{x}/{y}.jpeg`, mention « © swisstopo ».

**Conditions** (conditions générales d'utilisation des services de géodonnées de la Confédération, geo.admin.ch, sections 2.1 et 2.2 ; pages « fair use » et FAQ de l'API ; documentation WMTS/XYZ de docs.geo.admin.ch) : gratuit, sans inscription ni clé ; usage raisonnable (une application web de moins de 20 000 utilisateurs par jour en moyenne en fait partie) ; source citée. Une réponse 429 demande d'espacer les appels, une 403 de s'arrêter.

**Couverture vérifiée le 19.12.2026** (tuiles demandées à la main) : Genève jusqu'au niveau 19 ; France voisine (Annemasse, Saint-Julien-en-Genevois) jusqu'au niveau 16 seulement (au-delà, tuile vide de 668 octets). D'où `maxNativeZoom: 16` (les niveaux 17 et 18 agrandissent les tuiles du 16) et `maxZoom: 18` : aucune tuile vide en France voisine, moins de demandes au fournisseur.

**Look « Noir Premium »** : la carte grise est inversée et assombrie par un filtre CSS sur la couche des tuiles (feuille de style de la rubrique), les repères sont dorés ; aucune tuile sombre d'un autre fournisseur.

**Ce que voit le fournisseur** : l'adresse IP de l'appareil, la zone et le niveau de zoom demandés, le navigateur. Aucun nom, aucune adresse de lieu ni de page de Fildeau : la politique de référent est `same-origin` (réglage actuel) et la couche demande en plus `referrerPolicy: "no-referrer"`. La zone vue laisse deviner, au carré de tuile près, où sont les lieux du jour : inscrit au modèle de menaces (TM-075) et à la politique.

**Alternatives** : tuiles d'OpenStreetMap (politique d'usage restrictive, pas de garantie ; garde-fou si swisstopo cessait) ; plan de l'IGN (France seulement) ; tuiles commerciales (clé et coût : exclues).

## R3 — Conversion des adresses suisses : SearchServer de swisstopo (D-315)

**Décision** : `https://api3.geo.admin.ch/rest/services/ech/SearchServer?type=locations&origins=address&sr=4326&limit=5&searchText=<rue numéro NPA localité>`, appelé par le serveur seulement, pour un NPA à 4 chiffres.

**Réponse vérifiée le 19.12.2026** (« Rue du Rhône 1 1204 Genève ») : `results[].attrs` porte `origin` (« address »), `num` (numéro), `detail` (« rue du rhone 1 1204 geneve 6621 geneve ch ge »), `lat`, `lon`, et `weight` (100 pour le premier). Le deuxième résultat était « Rue du Rhône 11 » : une réponse peut proposer un autre numéro.

**Contrôles** (une réponse qui n'y satisfait pas est « introuvable ») : premier résultat d'origine « address » dont le numéro (chiffres et lettre éventuelle) et le NPA sont ceux de l'adresse, puis coordonnées dans la boîte de la Suisse (latitude 45,8 à 47,9 ; longitude 5,9 à 10,6). Chaque service ne connaît que les adresses de son pays : la boîte est un contrôle de vraisemblance.

**User-Agent** : la documentation demande le nom de l'application et un contact. Par défaut, un nom générique sans contact (`geocodage/1.0`) ; réglable par l'environnement (`FLEET_GEOCODER_USER_AGENT`) : ajout d'un contact à la décision de JP (« Pour JP »).

## R4 — Conversion des adresses françaises : Géoplateforme de l'IGN (D-310, D-315)

**Décision** : `https://data.geopf.fr/geocodage/search?q=<numéro rue NPA localité>&index=address&limit=5`, pour un NPA à 5 chiffres.

**Conditions** (CGU de cartes.gouv.fr, annexe 2 ; pages « limites d'usage » et « géocodage » ; documentation OpenAPI du service) : gratuit, sans clé pour l'appel unitaire ; 50 requêtes par seconde et par adresse IP, 429 avec délai à respecter ; données sous Licence Ouverte (Etalab).

**Réponse vérifiée le 19.12.2026** (« 1 place de l'Hôtel de Ville 74100 Annemasse ») : `features[].geometry.coordinates` = `[longitude, latitude]` (`[6.234064, 46.193173]`), `properties` : `type` (« housenumber »), `score` (0,96), `postcode`, `housenumber`, `city`.

**Contrôles** : première entité de type « housenumber » dont le NPA et le numéro sont ceux de l'adresse, `score` d'au moins 0,5, coordonnées dans la boîte de la France métropolitaine (latitude 41,3 à 51,1 ; longitude −5,2 à 9,6).

## R5 — Cache, bornes et nouveaux essais (FR-009, FR-011, SC-001, SC-002)

- **Clé** : l'adresse normalisée (minuscules, sans accents ni ponctuation, espaces réduits) « rue | numéro | NPA | localité » ; jamais un nom, jamais l'identifiant d'un immeuble. Une adresse corrigée donne une autre clé (cas limite « adresse modifiée »).
- **Pays** : déduit du NPA (4 chiffres : Suisse ; 5 : France) ; autre forme : non convertie, « Pas placé sur la carte ».
- **Où** : seulement dans la réponse des données de la carte (`fleet:map_data`), jamais dans la page : la liste du jour ne dépend d'aucun service extérieur (FR-011, SC-010).
- **Bornes par ouverture** : au plus 25 adresses nouvelles (SC-001 : 20 lieux placés dès la première ouverture), 3 s par appel, 8 s en tout ; au-delà, les adresses restantes attendent l'ouverture suivante (la page refait une seule demande après 5 s).
- **Durée réelle au pire** (convergence du 20.12.2026, T061) : les 3 s bornent chaque attente du réseau, pas l'appel entier. Résolution du nom (DNS) : hors de ce délai, celui du résolveur du système ; connexion : 3 s par adresse essayée ; poignée de main TLS : 3 s ; envoi : 3 s ; en-têtes de la réponse : 3 s par lecture, sans total ; corps : coupé à l'échéance de l'appel, plus la lecture en cours (3 s au plus). Une ouverture peut donc dépasser 8 s : la dernière conversion part s'il reste au moins 0,5 s et dure jusqu'à son propre délai, ou plus. Pas de plafond du serveur web : ses processus ont des fils (gthread, 3 processus de 8 fils, D-028 et D-550) et son délai de 60 s ne coupe pas une requête. Un fournisseur lent retient un fil sur 24 par ouverture en cours, pour la seule demande des données de la carte, jamais la liste du jour (FR-011, SC-010) ; seules les adresses nouvelles ou à réessayer provoquent un appel (cache). Les deux hôtes sont fixes et en HTTPS : des en-têtes envoyés au compte-gouttes demanderaient un fournisseur malveillant ou un intermédiaire ; risque accepté (TM-079).
- **Nouveaux essais** : introuvable, ambiguë ou hors du pays : après 7 jours ; fournisseur injoignable, lent ou en erreur : après 15 minutes ; 429 : pause du fournisseur (délai annoncé, sinon 10 minutes) ; 403 : pause de 24 heures et une ligne au journal du serveur (type et code seulement).
- **Dernier usage** : noté au plus une fois par jour et par adresse (une mise à jour groupée) ; adresse effacée après 13 mois sans servir (FR-034).
- **Appels** : `http.client.HTTPSConnection` vers deux hôtes fixes, sans dépendance nouvelle ; réponse lue sur 256 Kio au plus ; aucune redirection suivie.

- **Écritures** (revue technique, 19.12.2026, D3) : appels hors de toute transaction (la vue des données de la carte travaille hors de la transaction de la requête) ; puis une transaction courte écrit tous les résultats d'une ouverture en une instruction, sur la contrainte d'unicité simple de la clé (`bulk_create` avec `update_conflicts`) ; deux ouvertures simultanées ne s'attendent pas et ne se gênent pas.

## R6 — Lieux du jour : exactement le planning (FR-002, D-313)

`apps/interventions/planning.py` reçoit une fonction publique `team_day(day)` qui applique les règles d'`office_week` à un seul jour : affectations des interventions dans un état du planning (`IN_PLANNING`, jamais annulée) dont le rendez-vous couvre le jour ; étapes de chantier du fournisseur inscrit (`sites.provider()`) qui occupent ce jour ouvré (`working_days`, jours fériés et fermetures exclus) sur la ligne d'un intervenant montré (intervenants actifs du terrain, plus ceux affectés dans la semaine). Les lieux sont regroupés par adresse convertie : un repère par adresse (FR-004). Les adresses des étapes viennent de l'immeuble de leur chantier (lecture des étapes par leur clé).

## R7 — Positions des traceurs : format OsmAnd, deux clés, minimisation (D-311, D-316, D-317, D-318)

**Format** (page « OsmAnd » de la documentation de Traccar, lue le 19.12.2026) : paramètres `id` (ou `deviceid`), `lat`, `lon`, `timestamp` (secondes ou millisecondes depuis 1970, ISO 8601, ou « aaaa-mm-jj hh:mm:ss ») ; la vitesse (`speed`, en nœuds par défaut), le cap, la batterie et les autres paramètres existent mais ne sont **pas gardés** (minimisation). Le protocole accepte les paramètres dans l'adresse ou dans le corps d'un POST : Fildeau n'accepte que le **corps** (`application/x-www-form-urlencoded`), pour qu'aucune position ne passe dans une adresse (journaux, intermédiaires). Le secret voyage dans l'en-tête `Authorization: Bearer <secret>`, jamais dans l'adresse.

**Compatibilité** (même documentation, pages « configuration » et « forward ») : un serveur Traccar relaie les positions vers une adresse (`forward.type` : `url`, `json`…) et peut ajouter un en-tête d'autorisation (`forward.header`). Le relais `url` met les données dans l'adresse et le contenu exact du relais `json` n'est pas documenté sur ces pages : aucun des deux n'est accepté pour l'instant ; l'adaptation au fournisseur choisi par le client est un point « Pour JP ». La licence de Traccar n'est pas indiquée sur les pages lues : rien n'en dépend ici.

**Deux clés (D-311)** : le secret du fournisseur `FLEET_TRACKER_SECRET` (au moins 32 caractères ; plus court, il est tenu pour absent), lu de l'environnement, posé par JP dans `config/trackers.env` sur le serveur (fichier lu s'il existe, comme `config/push.env`) ; et l'activation par la Direction dans Fildeau, qui exige la date de l'information écrite des employés et la confirmation du règlement.

**Ordre des contrôles** (les envois sans le bon secret ne lisent pas la base) : méthode POST ; secret posé ; en-tête égal au secret (`hmac.compare_digest`) ; aucune donnée dans l'adresse ; corps de 2 Kio au plus ; réception activée ; champs valides ; traceur d'un véhicule du parc ; mesure ni future (2 minutes de marge) ni de plus de 30 jours ; heures de travail ; fréquence. Réponses : 404 pour tout refus d'accès (secret absent, faux ou manquant, réception coupée, traceur inconnu), 400 (données dans l'adresse ou champs invalides), 413 (trop gros), 429 avec `Retry-After: 10` (même véhicule reçu il y a moins de 10 s), 200 « ignored » (hors des heures de travail, trop vieille ou plus ancienne que la position gardée), 200 « ok » (gardée).

**Heures de travail (D-317)** : heure de la mesure, en heure suisse : jour ouvert de l'entreprise (Paramètres, horaires), hors jour férié et fermeture, dans la plage du matin ou de l'après-midi de ce jour ; sans horaires saisis, du lundi au vendredi de 7 h à 19 h. La pause de midi n'est donc pas couverte.

**Minimisation (D-318)** : une seule ligne par véhicule et par jour, la dernière mesure (une mesure plus ancienne que celle gardée est ignorée) ; ni vitesse, ni cap, ni trajet ; effacée après 30 jours par l'effacement de la nuit. La Direction voit la dernière position du jour de chaque véhicule équipé, seulement tant que la réception est activée. Aucun autre rôle ne reçoit de position, ni dans les pages ni dans les données de la carte.

## R8 — Alertes des échéances (D-312, FR-020 à FR-022)

Dans la passe des notifications (minuteur de la minute, commande `notifications_tick`), après le contrôle des retards des chantiers : à partir de 7 h (heure suisse), les jours ouvrés seulement (une alerte due un jour fermé part le jour ouvré suivant). Échéance dans 30 jours ou moins : « Échéance proche » ; dépassée (dès le lendemain de la date) : « Échéance dépassée », seule quand la date saisie est déjà passée. Une ligne `DeadlineNotice` par véhicule, échéance, date et seuil (contrainte d'unicité) : jamais deux fois ; une date reportée relance les alertes. Destinataires : comptes actifs de la Direction. Texte : nom, plaque, échéance et date ; vers l'appareil, « Échéance proche d'un véhicule » ou « Échéance dépassée d'un véhicule » seulement (sans deux-points, règle FR-006 de la spec 004).

**Échec** : un échec de ce contrôle n'arrête ni les urgences ni les retards des chantiers, ne change pas le code de sortie de la commande (aucune modification de la commande `fildeau` du serveur, aucun nouveau motif de surveillance) ; il est écrit sur la sortie d'erreur (type seulement) et dans la ligne `RESULT fleet …`. Pour ne pas le cacher : l'heure du dernier contrôle réussi est gardée (notée au plus une fois par heure) et la page « Véhicules » de la Direction avertit quand elle a plus de 26 heures, un jour ouvré dès 8 h seulement : le contrôle ne tourne que les jours ouvrés dès 7 h, la nuit, un jour fermé ou une fermeture de l'entreprise ne font donc pas de fausse alerte (précision de l'implémentation, 19.12.2026).

**Écritures** (revue technique, 19.12.2026, D4) : `fleet.deadlines.claim_due` réserve les alertes (une par seuil et par date, contrainte d'unicité, un point de sauvegarde par alerte) et note l'heure du contrôle ; la passe des notifications notifie seulement les alertes réservées par elle.

## R9 — Droits et menu (FR-026, FR-029)

Politique `office` (Direction et Bureau) pour la carte, ses données et les véhicules ; `direction` pour la réception des positions et pour l'identifiant du traceur (champ absent du formulaire du Bureau, ignoré s'il est envoyé) ; publique pour la réception des traceurs (secret). Un technicien reçoit 403 partout (politique déclarée sur chaque vue, inventaire des routes), la rubrique n'est pas dans son menu ni dans son « Accès rapide ». La politique d'autorisations du navigateur garde `geolocation=()` sur chaque page, celle de la carte comprise (FR-012).

## R10 — Politique de sécurité du contenu (FR-008, D-319)

La politique de chaque page reste celle du socle. Seule la page de la carte reçoit sa propre politique, identique sauf `img-src 'self' data: https://wmts.geo.admin.ch` (en-tête posé par la vue ; le middleware ne remplace pas un en-tête déjà posé). Les liens du menu ne passent pas par `hx-boost` (vérifié : seuls six formulaires du téléphone l'utilisent), donc la page de la carte est toujours chargée entière avec sa politique. Aucun `script-src`, `style-src` ni `connect-src` n'est élargi : les données de la carte viennent de Fildeau.

**Une seule écriture** (revue technique, 19.12.2026, D6) : l'hôte des tuiles vient de la constante `TILES` de la vue, qui sert à la fois la page (attributs `data-`) et la politique ; un test compare les deux.

## R11 — Recherche de l'en-tête (FR-019)

Fournisseur « vehicules » inscrit au registre de la recherche (`apps/core/search.py`, clé ajoutée en fin d'`ORDER`) : bureau et Direction seulement, véhicules du parc, nom ou plaque (plaque comparée sans espaces).

## R12 — Exploitation : aucun geste urgent sur le serveur pour ce lot

- Sortie vers swisstopo et l'IGN : permise (pare-feu `default allow outgoing` ; réseau `frontend` de l'application non interne).
- `deploy/compose.yaml` lit `config/trackers.env` s'il existe (`required: false`) : sans ce fichier, la réception reste coupée. Le fichier n'est utile qu'à l'activation des positions (runbook, « Pour JP ») ; l'étape `files` après la fusion (sans service recréé, à toute heure, sans urgence) installe ce `compose.yaml` et le `deploy/bin/fildeau.py` dont `DEMO_SEEDS` gagne `seed_demo_fleet` (véhicules fictifs de la préproduction) ; amendé le 19.12.2026 (analyse de cohérence).
- Effacement de la nuit : crochet `purge_expired` de l'app ; passe des notifications : commande existante ; aucun minuteur, aucun code de sortie nouveau (le code 15 réservé reste libre).
