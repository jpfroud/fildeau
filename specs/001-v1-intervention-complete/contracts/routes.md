# Contrat des écrans et politique d'accès

Chaque route déclare une politique ; un test échoue si une route n'en a pas. Refus : page « Accès refusé » (403) pour un utilisateur connecté, redirection vers la connexion sinon. Politiques : `public` (sans connexion), `authenticated`, `office` (Direction ou Bureau), `direction`, `field` (intervenant, et seulement pour ses interventions).

## L0

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/connexion/` | GET, POST | public | Formulaire identifiant + mot de passe ; message générique en cas d'échec ; blocage après 5 échecs (15 min) avec message dédié |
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

## L1 à L5 (prévisionnel, précisé à chaque livraison)

| Route | Politique | Livraison |
|---|---|---|
| `/interventions/nouvelle/`, `/interventions/<numéro>/modifier/` | office | L1 |
| `/repertoire/…` (immeubles, logements, demandeurs, personnes, historique) | office | L1 |
| `/suggestions/…` (fragments HTMX) | office | L1 |
| `/pieces-jointes/<id>/` | office, ou field si affecté et visible | L1 |
| `/planning/`, `/a-planifier/` | office | L2 |
| `/mes-interventions/`, `/mes-interventions/<numéro>/` (+ heures, matériel, photos, compte rendu, fin) | field (affecté uniquement) | L3 |
| `/a-facturer/`, `/a-reprogrammer/`, `/suivi/`, `/interventions/<numéro>/journal/` | office | L4 |
| `/exports/liste.xlsx`, `/exports/liste.csv`, `/interventions/<numéro>/rapport.pdf` | office | L5 |
| `/reglages/` | direction | L1 |

Tests négatifs exigés pour chaque route `office` et `direction` avec un compte technicien, et pour chaque route `field` avec un intervenant non affecté (CA-4).
