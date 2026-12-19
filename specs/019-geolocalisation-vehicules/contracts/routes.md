# Contrat des routes — Géolocalisation et véhicules (spec 019)

Espace de noms `fleet`, sous `/geolocalisation/` (adresse de l'ancienne page « bientôt », qui disparaît : `soon:geolocalisation`). Chaque vue déclare sa politique (`apps/core/policies.py`) ; l'inventaire des routes le vérifie. HEAD se comporte comme GET (D-152) ; une route POST seule refuse GET et HEAD (405).

| Nom | Méthodes | Adresse | Politique | Rôle |
|---|---|---|---|---|
| `fleet:map` | GET | `/geolocalisation/` | `office` | carte et liste des lieux du jour ; politique de contenu propre (img-src + tuiles) |
| `fleet:map_data` | GET | `/geolocalisation/carte.json` | `office` | données de la carte (ci-dessous) ; conversion bornée des adresses nouvelles |
| `fleet:vehicles` | GET | `/geolocalisation/vehicules/` | `office` | tuiles et liste des véhicules du parc ; `?retires=1` : véhicules retirés |
| `fleet:vehicle_add` | GET, POST | `/geolocalisation/vehicules/nouveau/` | `office` | ajout |
| `fleet:vehicle` | GET | `/geolocalisation/vehicules/<int:pk>/` | `office` | fiche du véhicule |
| `fleet:vehicle_edit` | GET, POST | `/geolocalisation/vehicules/<int:pk>/modifier/` | `office` | modification (identifiant du traceur : Direction seulement) |
| `fleet:vehicle_retire` | POST | `/geolocalisation/vehicules/<int:pk>/retirer/` | `office` | retrait du parc |
| `fleet:vehicle_restore` | POST | `/geolocalisation/vehicules/<int:pk>/remettre/` | `office` | remise au parc (refusée si la plaque ou le traceur est repris) |
| `fleet:reception` | GET | `/geolocalisation/positions/` | `direction` | état et réglage de la réception des positions |
| `fleet:reception_on` | POST | `/geolocalisation/positions/activer/` | `direction` | activation (date de l'information, règlement) |
| `fleet:reception_off` | POST | `/geolocalisation/positions/couper/` | `direction` | coupure |
| `fleet:tracker` | POST | `/geolocalisation/traceurs/` | publique (secret du fournisseur) | réception des positions (`positions.md`) |

Refus : personne non connectée → redirection vers la connexion (sauf `fleet:tracker`) ; technicien → 403 sur chaque page (FR-029 ; `fleet:tracker` : 404 sans le bon secret, pour tous) ; Bureau → 403 sur les trois routes de la réception. Un véhicule inconnu → 404.

## Données de la carte (`fleet:map_data`)

Réponse JSON, `Cache-Control: no-store`. Aucun nom de personne, de client, de chantier ni aucune adresse : seulement des coordonnées, l'heure des positions et les identifiants des lieux et des véhicules de la page (`lieu-i-<numéro>` pour une intervention, `lieu-s-<étape>` pour une étape de chantier, `vehicule-<numéro>` pour un véhicule), dont la page porte le texte (aucun texte saisi, TM-078).

```json
{
  "markers": [{"lat": 46.20448, "lon": 6.14403, "places": ["lieu-i-1234", "lieu-s-56"]}],
  "unplaced": ["lieu-i-1250"],
  "waiting": 0,
  "vehicles": [{"id": "vehicule-7", "time": "09:42", "lat": 46.2, "lon": 6.14}]
}
```

- `markers` : un repère par adresse convertie (FR-004), avec les lieux qui la partagent.
- `unplaced` : lieux dont l'adresse n'a pas pu être placée (FR-006).
- `waiting` : adresses laissées pour l'ouverture suivante (bornes atteintes ou fournisseur en pause) ; la page redemande une seule fois après 5 s.
- `vehicles` : présent seulement pour la Direction, quand la réception est activée et le secret posé ; dernière position du jour de chaque véhicule du parc (FR-026) : identifiant, heure de la mesure et coordonnées ; le nom et la plaque sont dans la liste « Véhicules (positions du jour) » de la page. Pour tout autre compte, la clé n'existe pas.

## Page de la carte (`fleet:map`)

- La liste des lieux du jour est dans la page, rendue par le serveur, sans attendre la conversion ni le fond de carte (FR-011, SC-010) ; sans script, elle suffit.
- Chaque lieu : identifiant `lieu-…`, adresse, plage horaire (ou « Journée »), titre ou chantier et étape, intervenants prévus, état en mots, lien vers la fiche (`interventions:detail` ou l'adresse du chantier donnée par le fournisseur des chantiers).
- Les lieux dont l'adresse est déjà connue comme introuvable portent « Pas placé sur la carte » dès la page ; les autres le reçoivent des données de la carte.
- En-tête `Content-Security-Policy` : celui du socle, `img-src 'self' data: https://wmts.geo.admin.ch`. `Permissions-Policy` inchangée (`geolocation=()`).
