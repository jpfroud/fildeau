# Contrat des écrans et politique d'accès

Chaque route déclare une politique ; un test échoue si une route n'en a pas. Refus : page « Accès refusé » (403) pour un utilisateur connecté, redirection vers la connexion sinon. Politiques : `public` (sans connexion), `authenticated`, `office` (Direction ou Bureau), `direction`, `field` (intervenant, et seulement pour ses interventions).

## L0

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/connexion/` | GET, POST | public | Formulaire identifiant + mot de passe ; message générique en cas d'échec ; blocage après 5 échecs (15 min) avec message dédié ; au-delà de 10 échecs par compte ou de 30 par adresse, refus 429 avec message dédié, sauf depuis un appareil déjà connu (cookie `fildeau_appareil`, signé, chemin `/connexion/`) |
| `/deconnexion/` | POST | authenticated | Ferme la session, retour à la connexion |
| `/mot-de-passe/` | GET, POST | authenticated | Changement de mot de passe ; imposé tant que `must_change_password` est vrai |
| `/` | GET | authenticated | Accueil selon le rôle (L0 : page d'accueil simple avec nom et rôle ; L2 : résumé + planning ; intervenant : « Aujourd'hui ») |
| `/comptes/` | GET | direction | Liste des comptes (nom, rôle, terrain, actif, dernière connexion) |
| `/comptes/nouveau/` | GET, POST | direction | Création avec mot de passe provisoire |
| `/comptes/<id>/` | GET, POST | direction | Modifier rôle, nom, « intervient sur le terrain » |
| `/comptes/<id>/desactiver/`, `/comptes/<id>/reactiver/` | POST | direction | Une Direction ne peut pas se désactiver elle-même |
| `/comptes/<id>/mot-de-passe/` | GET, POST | direction | GET : formulaire. POST : mot de passe provisoire, `must_change_password` vrai, sessions fermées |
| `/comptes/<id>/fermer-sessions/` | POST | direction | Pose `sessions_revoked_at` : toute session ouverte avant est refusée (revue D6) |
| `/healthz` | GET | public | Voir `health.md` |
| `/static/…` | GET | public | Fichiers statiques (whitenoise) |

Toutes les actions de `/comptes/…` écrivent une entrée de journal. Les formulaires sont protégés contre la falsification de requête (CSRF).

## L1 (détaillé le 12.12.2026)

`<numéro>` : numéro de l'intervention, `AAAA-NNNN`. En L1, aucune route n'est ouverte au technicien : toutes sont `office`, sauf les réglages (`direction`) et le logo (`authenticated`).

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/interventions/` | GET | office | « Demandes » : badge « Urgent », urgentes d'abord puis les plus anciennes (FR-030) |
| `/interventions/nouvelle/` | GET, POST | office | Saisie sur un seul écran ; éléments inconnus créés à l'enregistrement (FR-021, FR-024) |
| `/interventions/<numéro>/` | GET | office | Fiche de la demande et de ses pièces jointes |
| `/interventions/<numéro>/modifier/` | GET, POST | office | Correction de la demande, journalisée ; refus d'une modification simultanée (FR-047) |
| `/interventions/<numéro>/pieces-jointes/` | POST | office | Joindre un bon (et sa référence) ou des documents (FR-025, FR-026) |
| `/pieces-jointes/<id>/` | GET | office (L2 : field, affecté et pièce visible) | Fichier servi après contrôle ; retiré → 404 (FR-027) |
| `/pieces-jointes/<id>/visibilite/` | POST | office | Case « visible par le technicien », journalisée (D-020) |
| `/pieces-jointes/<id>/retirer/` | GET, POST | office | Confirmation, puis retrait journalisé (FR-028) |
| `/repertoire/` | GET | office | Recherche dans les demandeurs, immeubles et personnes |
| `/repertoire/demandeurs/<id>/` | GET, POST | office | Fiche et correction d'un demandeur |
| `/repertoire/immeubles/<id>/` | GET | office | Fiche, logements et parties communes, historique (FR-029) |
| `/repertoire/immeubles/<id>/modifier/` | GET, POST | office | Correction de l'adresse ou de la régie ; adresse déjà connue refusée |
| `/repertoire/lieux/<id>/` | GET | office | Fiche d'un logement ou d'une partie commune, occupants successifs, historique (FR-029, CA-9) |
| `/repertoire/lieux/<id>/modifier/` | GET, POST | office | Correction de l'étage ou de la désignation |
| `/repertoire/lieux/<id>/occupant/` | GET, POST | office | Nouvel occupant ; l'occupation courante est close (D-024) |
| `/repertoire/personnes/<id>/` | GET, POST | office | Fiche et correction des coordonnées (FR-053) |
| `/repertoire/personnes/<id>/effacer/` | POST | office | Effacement des coordonnées (téléphone, e-mail, notes), journalisé sans valeurs (D-027) |
| `/suggestions/<type>/` | GET | office | Fragment HTMX : propositions pendant la frappe (demandeurs, immeubles, lieux, personnes) |
| `/suggestions/<type>/choix/` | GET | office | Fragment HTMX : sélecteur avec l'élément choisi, ou vide |
| `/reglages/` | GET, POST | direction | Nom et logo de l'entreprise (FR-052) |
| `/reglages/logo/` | GET | authenticated | Logo affiché en tête des pages |

Les fichiers ne sont jamais servis par une adresse sous `/media/`. Les fiches de l'immeuble et du lieu sont des vues du répertoire ; leur historique est fourni par l'app `interventions`, qui s'enregistre au démarrage auprès du répertoire : `directory` n'importe ni n'appelle jamais `interventions` (frontière vérifiée par `tests/test_boundaries.py`).

## L2 à L5 (prévisionnel, précisé à chaque livraison)

| Route | Politique | Livraison |
|---|---|---|
| `/planning/`, `/a-planifier/` | office | L2 |
| `/mes-interventions/`, `/mes-interventions/<numéro>/` (+ heures, matériel, photos, compte rendu, fin) | field (affecté uniquement) | L3 |
| `/a-facturer/`, `/a-reprogrammer/`, `/suivi/`, `/interventions/<numéro>/journal/` | office | L4 |
| `/exports/liste.xlsx`, `/exports/liste.csv`, `/interventions/<numéro>/rapport.pdf` | office | L5 |

Tests négatifs exigés pour chaque route `office` et `direction` avec un compte technicien, et pour chaque route `field` avec un intervenant non affecté (CA-4).
