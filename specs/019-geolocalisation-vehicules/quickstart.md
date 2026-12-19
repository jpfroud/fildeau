# Quickstart : valider le lot F12 (géolocalisation et véhicules)

Sur une instance locale fictive seulement (jamais le dev partagé, qui contient des données réelles). Les comptes et le mot de passe de démonstration viennent du kit local (`.local/`), jamais du dépôt. Aucun traceur réel, aucun secret réel : le secret d'essai est une valeur fictive de l'instance locale.

## Prérequis

- Base PostgreSQL éphémère et environnement Python du dépôt (`uv sync --frozen`) ; comptes fictifs de `seed_demo` (véhicules et lieux du jour compris, dont un en France voisine).
- Branche `f12-geolocalisation-vehicules`, `main` fusionnée.
- Pour la carte réelle : accès sortant vers `wmts.geo.admin.ch`, `api3.geo.admin.ch` et `data.geopf.fr` (les tests automatiques n'y vont jamais : services simulés et tuiles interceptées).

## Tests automatiques

```text
pytest -m "not e2e" tests/fleet tests/notifications tests/core tests/test_boundaries.py tests/test_access_inventory.py tests/test_migration_safety.py tests/test_data_intact.py
pytest -m "not e2e"
pytest -m e2e tests/e2e/test_fleet.py
```

Attendu : tout passe. En particulier : chaque route du lot × Direction, Bureau, technicien, personne non connectée (technicien : 403 sur chaque page ; réception des traceurs : 404 sans le bon secret) ; chaque demande aux fournisseurs de conversion ne contient que l'adresse (SC-003) ; une adresse inchangée n'est convertie qu'une fois (SC-002) ; réception coupée (secret absent, réception non activée, coupée) : 0 position gardée (SC-004) ; positions d'essai gardées pendant les heures de travail, montrées à la Direction seulement, effacées à 30 jours (SC-005) ; une alerte « proche » et une « dépassée » au plus par date (SC-007) ; empreintes des fichiers de Leaflet ; politique de contenu propre à la seule page de la carte.

## Parcours à la main (kit du look, port 8804)

1. Bureau, grand écran : menu → « Géolocalisation » : liste des lieux du jour à côté de la carte ; un lieu de la liste → son repère ; un repère → ses lieux ; un lieu en France voisine a son repère.
2. Onglet « Véhicules » : tuiles (parc, échéances proches, dépassées) ; ajouter « Fourgon 1 », plaque fictive « GE 000001 », expertise dans 20 jours → « Échéance proche » ; reporter d'un an → « À jour » ; retirer puis remettre au parc.
3. Recherche de l'en-tête : « fourgon » ou « GE 000001 » → groupe « Véhicules ».
4. Direction : « Positions des véhicules » (depuis la page des véhicules) : « Secret du fournisseur : absent » → activation impossible, raison dite. Avec le secret d'essai posé dans l'environnement local : activation (date de l'information, règlement) ; puis un envoi d'essai :

   ```text
   curl -i -X POST http://localhost:8804/geolocalisation/traceurs/ \
     -H "Authorization: Bearer $SECRET_ESSAI" \
     --data-urlencode "id=essai-1" --data-urlencode "lat=46.2044" \
     --data-urlencode "lon=6.1432" --data-urlencode "timestamp=$(date -u +%s)"
   ```

   Attendu : `200 ok` pendant les heures de travail (sinon `200 ignored`) ; le véhicule dont le traceur est « essai-1 » apparaît sur la carte de la Direction avec l'heure ; le Bureau ne voit aucune position ; « Couper la réception » → le même envoi reçoit 404.
5. Technicien, téléphone (390 × 844 puis 320 px) : aucune rubrique « Géolocalisation » au menu ni dans l'« Accès rapide » ; `/geolocalisation/` et `/geolocalisation/vehicules/` répondent 403.

## Planches du look

`look.sh` du kit sur le port 8804 ; planches côte à côte (maquette | Fildeau) dans `.local/recette-look/planches-f12` : s1-16 (menu, liste) et s1-13 (tuiles, liste du jour), ordinateur et téléphone ; regardées avant le compte rendu.
