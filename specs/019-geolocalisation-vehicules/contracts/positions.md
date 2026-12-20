# Contrat de la réception des positions — `POST /geolocalisation/traceurs/` (spec 019, D-316)

Construite, **coupée** tant que les deux clés ne sont pas réunies (D-311) : le secret du fournisseur posé sur le serveur (`FLEET_TRACKER_SECRET`, au moins 32 caractères, fichier `config/trackers.env`) **et** la réception activée par la Direction dans Fildeau.

## Requête

- Méthode `POST` ; aucun paramètre dans l'adresse (la moindre chaîne de requête est refusée : 400).
- En-tête `Authorization: Bearer <secret du fournisseur>`.
- Corps `application/x-www-form-urlencoded`, 2 Kio au plus (lu depuis le flux, 2 049 octets au plus, même envoyé par morceaux et sans `Content-Length` ; analysé tel quel, jamais par le formulaire de Django ; texte non UTF-8 : 400), paramètres du protocole OsmAnd (documentation de Traccar) :

| Paramètre | Obligatoire | Format | Gardé |
|---|---|---|---|
| `id` (ou `deviceid`) | oui | identifiant du traceur, 1 à 64 caractères (lettres, chiffres, `-`, `_`, `.`, `:`) | non (sert à trouver le véhicule) |
| `lat` | oui | décimal, −90 à 90 | oui |
| `lon` | oui | décimal, −180 à 180 | oui |
| `timestamp` | oui | secondes ou millisecondes depuis 1970, ISO 8601 avec fuseau, ou « aaaa-mm-jj hh:mm:ss » (tenu pour UTC) | oui (heure de la mesure) |
| autres (`speed`, `bearing`, `altitude`, `batt`…) | non | — | jamais (minimisation, D-318) |

## Réponses (corps texte court, `Cache-Control: no-store`)

| Code | Corps | Cas | Rien n'est gardé ? |
|---|---|---|---|
| 404 | — | secret absent ou trop court sur le serveur ; en-tête absent ou faux ; réception coupée par la Direction ; traceur inconnu ou d'un véhicule retiré | oui |
| 405 | — | autre méthode que POST | oui |
| 400 | `bad request` | chaîne de requête présente ; champ manquant ou invalide | oui |
| 413 | — | corps de plus de 2 Kio, quel que soit l'en-tête `Content-Length` (lecture arrêtée au 2 049e octet) | oui |
| 429 | — (`Retry-After: 10`) | une position du même véhicule a été gardée (ou remplacée) il y a moins de 10 secondes, le même jour ; un envoi ignoré ou refusé ne compte pas (convergence du 20.12.2026, T062) | oui |
| 200 | `ignored` | mesure hors des heures de travail (D-317), datée du futur (plus de 2 minutes) ou de plus de 30 jours, ou plus ancienne que la position gardée du même jour | oui |
| 200 | `ok` | position gardée (ou remplace celle du même jour) | — |

Ordre des contrôles : méthode, secret posé, en-tête (comparaison à temps constant), adresse sans paramètres, taille, réception activée, champs, traceur, date, heures de travail, fréquence. Les envois sans le bon secret ne lisent pas la base.

## Garanties

- Aucune position dans une adresse, un journal ou une réponse à un autre compte que la Direction.
- Aucune localisation de téléphone : la réception sert aux traceurs des véhicules ; aucune page de Fildeau ne demande la position de l'appareil (`Permissions-Policy: geolocation=()` sur chaque page).
- Coupure par la Direction : effet immédiat (la requête suivante reçoit 404).
- Le secret n'est jamais affiché, journalisé ni écrit dans la base ; la page de la Direction dit seulement « posé » ou « absent ».
