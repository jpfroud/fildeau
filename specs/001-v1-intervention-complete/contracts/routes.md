# Contrat des écrans et politique d'accès

Chaque route déclare une politique ; un test échoue si une route n'en a pas. Refus : page « Accès refusé » (403) pour un utilisateur connecté, redirection vers la connexion sinon. Politiques : `public` (sans connexion), `authenticated`, `office` (Direction ou Bureau), `direction`, `field` (intervenant, et seulement pour ses interventions), `office_or_field` (Direction, Bureau ou intervenant, avec un contrôle par objet : depuis L2, pour les pièces jointes).

## L0

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/connexion/` | GET, POST | public | Formulaire identifiant + mot de passe ; message générique en cas d'échec ; blocage après 5 échecs (15 min) avec message dédié ; au-delà de 10 échecs par compte ou de 30 par adresse, refus 429 avec message dédié, sauf depuis un appareil déjà connu (cookie `fildeau_appareil`, signé, chemin `/connexion/`) |
| `/deconnexion/` | POST | authenticated | Ferme la session, retour à la connexion |
| `/mot-de-passe/` | GET, POST | authenticated | Changement de mot de passe ; imposé tant que `must_change_password` est vrai |
| `/` | GET | authenticated | Accueil selon le rôle (L0 : page d'accueil simple avec nom et rôle ; depuis L2 : résumé et planning pour le bureau, « Mon planning » pour un intervenant ; voir L2) |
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
| `/pieces-jointes/<id>/` | GET | office (depuis L2 : `office_or_field`, voir L2) | Fichier servi après contrôle ; retiré → 404 (FR-027) |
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

## L2 (détaillé le 12.12.2026)

Un intervenant est un compte qui « intervient sur le terrain » (technicien, ou Direction et Bureau qui interviennent). Il ne voit que ses interventions **planifiées** (statuts Planifiée et suivants, hors Annulée ; « Facturée » et « Non facturable » montrées « Terminée ») et en lecture seule jusqu'à L3 (D-031). Une intervention non affectée, ou affectée mais pas encore planifiée, donne 404 : le refus ne dit pas si elle existe.

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/` | GET | authenticated | Bureau et Direction : résumé (à planifier, urgentes, aujourd'hui, à reprogrammer, à facturer ; ces deux derniers sans lien avant L4) puis planning de la semaine (D-034). Intervenant du terrain qui n'est pas du bureau : « Mon planning ». Autre compte : accueil simple |
| `/planning/` | GET | office | Planning de la semaine par intervenant, du lundi au dimanche ; `?semaine=AAAA-MM-JJ` (un jour quelconque de la semaine ; valeur invalide → semaine courante) ; semaines précédente et suivante (FR-032) |
| `/a-planifier/` | GET | office | Interventions « À planifier » : urgentes d'abord, puis les plus anciennes ; pages de 50 ; planification partielle affichée (US3-5) |
| `/interventions/<numéro>/planifier/` | GET, POST | office | Rendez-vous (jours, créneau ou heures) et intervenants ; « Planifiée » dès qu'il y a une date et un intervenant, « À planifier » sinon ; journalisé ; modification simultanée refusée (FR-047) ; chevauchement signalé sans bloquer (FR-033) ; seulement « À planifier » ou « Planifiée » en L2 (D-032) |
| `/mes-interventions/` | GET | field | « Mon planning » : ses interventions planifiées de la semaine, jour par jour ; `?semaine=` comme le planning (US3-3) |
| `/mes-interventions/<numéro>/` | GET | field (affecté, intervention planifiée) | Fiche en lecture seule : rendez-vous, adresse et lieu, contact sur place, description, collègues affectés, pièces jointes visibles ; ni demandeur, ni facture, ni référence du bon (D-031) |
| `/pieces-jointes/<id>/` | GET | office_or_field | Bureau et Direction : toutes les pièces non retirées. Intervenant : seulement une pièce visible et non retirée d'une intervention planifiée qui lui est affectée ; sinon 404 (FR-027, D-020) |

Les autres routes des pièces jointes (`visibilite/`, `retirer/`) et toutes celles de L1 restent `office`.

## L3 à L5 (prévisionnel, précisé à chaque livraison)

| Route | Politique | Livraison |
|---|---|---|
| `/mes-interventions/`, `/mes-interventions/<numéro>/` (+ heures, matériel, photos, compte rendu, fin ; « Aujourd'hui » et « À venir ») | field (affecté uniquement) | L3, sur les routes en lecture seule de L2 |
| `/a-facturer/`, `/a-reprogrammer/`, `/suivi/`, `/interventions/<numéro>/journal/` | office | L4 |
| `/exports/liste.xlsx`, `/exports/liste.csv`, `/interventions/<numéro>/rapport.pdf` | office | L5 |

Tests négatifs exigés pour chaque route `office` et `direction` avec un compte technicien, et pour chaque route `field` avec un intervenant non affecté (CA-4).
