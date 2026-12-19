# Modèle de données — Géolocalisation et véhicules (spec 019, lot F12)

Nouvelle app `fleet` (étiquette `fleet`) ; migration `fleet/0001_initial`, additive (cinq tables nouvelles), compatible avec la version en service (D-071). Une migration des notifications ajoute deux types et une colonne facultative (numérotée après celles de F6 et F9 : regénérée par `makemigrations` après leur fusion, jamais renommée à la main).

Les « lieux du jour » ne sont pas enregistrés : ils sont calculés à chaque ouverture depuis le planning (research.md R6).

## Vehicle (véhicule)

| Champ | Type | Règles |
|---|---|---|
| `name` | texte, 60 | obligatoire ; « Fourgon 1 » |
| `plate` | texte, 12 | obligatoire ; format suisse : code du canton (2 lettres) puis 1 à 6 chiffres, enregistré « GE 123456 » (majuscules, une espace) ; unique parmi les véhicules du parc (FR-014) |
| `driver` | compte (FK `accounts.User`), facultatif | conducteur habituel ; un compte actif au choix du formulaire ; `PROTECT` (les comptes ne sont jamais effacés, seulement désactivés) |
| `service_due` | date, facultative | prochaine échéance de service |
| `inspection_due` | date, facultative | prochaine échéance d'expertise |
| `tracker_id` | texte, 64, vide permis | identifiant du traceur ; lettres, chiffres, `-`, `_`, `.`, `:` ; unique parmi les véhicules du parc quand il est saisi ; lu et modifié par la Direction seulement (FR-013) |
| `retired_at` | date et heure, facultative | retiré du parc (vide : au parc) |
| `created_at`, `updated_at` | date et heure | |

Contraintes en base : `fleet_vehicle_plate_in_fleet` (plaque unique là où `retired_at` est vide) ; `fleet_vehicle_tracker_in_fleet` (identifiant unique là où `retired_at` est vide et l'identifiant n'est pas vide). Jamais effacé (FR-017, FR-034).

**État des échéances** (calculé, FR-015) : pour chaque échéance saisie, « dépassée » si la date est passée (dès le lendemain), « proche » si elle tombe dans 30 jours ou moins, sinon « à jour » ; l'état du véhicule est le plus grave des deux, avec la date la plus proche ; aucune date : « Aucune échéance saisie ».

## DeadlineNotice (alerte d'échéance envoyée)

| Champ | Type | Règles |
|---|---|---|
| `vehicle` | FK `Vehicle`, `PROTECT` | |
| `deadline` | choix | `service`, `inspection` |
| `due` | date | date de l'échéance au moment de l'alerte |
| `stage` | choix | `soon` (30 jours ou moins), `overdue` (dépassée) |
| `created_at` | date et heure | |

Contrainte d'unicité `(vehicle, deadline, due, stage)` : une alerte par seuil et par date (FR-020, SC-007) ; une date reportée donne une autre ligne (FR-021). Gardée (FR-034).

## GeocodedAddress (adresse convertie)

| Champ | Type | Règles |
|---|---|---|
| `key` | texte, unique (contrainte simple, sans condition : l'écriture groupée du cache s'y appuie, revue D3) | clé normalisée de l'immeuble (`Building.normalized_key` : rue, numéro, NPA, localité) ; aucun nom, aucun identifiant de Fildeau |
| `country` | texte, 2 | `CH` (NPA à 4 chiffres) ou `FR` (5 chiffres) |
| `outcome` | choix | `placed`, `not_found` (introuvable, ambiguë ou hors du pays), `failed` (fournisseur injoignable, lent ou en erreur) |
| `latitude`, `longitude` | nombre décimal, facultatif | remplis seulement si `placed` ; dans la boîte du pays |
| `retry_after` | date et heure, facultative | prochain essai d'une conversion en échec (7 jours ou 15 minutes, research.md R5) |
| `converted_at` | date et heure | dernier essai |
| `last_used` | date | dernier jour où un lieu l'a utilisée (noté au plus une fois par jour) |

Contrainte : coordonnées présentes si et seulement si `outcome = placed`. Effacée par l'effacement de la nuit après 13 mois sans servir (FR-034).

## Position (dernière position du jour d'un véhicule)

| Champ | Type | Règles |
|---|---|---|
| `vehicle` | FK `Vehicle`, `PROTECT` | véhicule du parc au moment de la réception |
| `day` | date | jour suisse de la mesure |
| `measured_at` | date et heure | heure de la mesure envoyée par le traceur |
| `latitude`, `longitude` | nombre décimal | latitude −90 à 90, longitude −180 à 180 |
| `received_at` | date et heure | heure de réception (limite de fréquence) |

Contrainte d'unicité `(vehicle, day)` : une ligne par véhicule et par jour, remplacée par une mesure plus récente du même jour (D-318). Ni vitesse, ni cap, ni trajet. Effacée après 30 jours (FR-027).

## FleetSettings (réglage de la rubrique, une seule ligne)

| Champ | Type | Règles |
|---|---|---|
| `reception_on` | booléen | réception des positions activée par la Direction (D-311) ; faux par défaut |
| `informed_on` | date, facultative | date de l'information écrite des employés, exigée pour activer ; jamais dans le futur |
| `rules_confirmed` | booléen | règlement confirmé, exigé pour activer |
| `changed_at`, `changed_by` | date et heure, compte (`PROTECT`), facultatifs | dernière activation ou coupure |
| `deadlines_checked_at` | date et heure, facultative | dernier contrôle réussi des échéances (écrit au plus une fois par heure) ; avertissement après 26 heures (research.md R8) |

Contrainte : une seule ligne (`pk = 1`), créée au premier geste ; contrainte « activée ⇒ date d'information et règlement confirmé ». Gardé (FR-034).

## Notification (app `notifications`, existante)

- Types nouveaux : `vehicle_soon` (« Échéance proche ») et `vehicle_overdue` (« Échéance dépassée »), cible « fiche du véhicule » pour qui a encore le droit de l'ouvrir.
- Colonne nouvelle : `vehicle` (FK `fleet.Vehicle`, facultative, `SET_NULL`).
- Texte de la cloche : « Échéance proche : Fourgon 1 (GE 123456), expertise le 15.01.2027 » ; vers l'appareil : « Échéance proche d'un véhicule » ou « Échéance dépassée d'un véhicule » (aucun nom ; sans deux-points, règle des textes vers l'appareil de la spec 004, FR-006).

## Journal (`AuditEntry`, existant)

`fleet.vehicle.create`, `fleet.vehicle.update` (une ligne par champ changé, avant et après), `fleet.vehicle.retire`, `fleet.vehicle.restore`, `fleet.reception.on` (date de l'information), `fleet.reception.off`. Aucune position n'est écrite au journal.

## Conservation (FR-034, B-77)

| Donnée | Durée | Effacée par |
|---|---|---|
| Position | 30 jours après le jour de la mesure | crochet `purge_expired` de `fleet`, chaque nuit (toute position de plus de 30 jours : une nuit manquée se rattrape la suivante) |
| Adresse convertie | 13 mois sans servir | même crochet |
| Véhicule, alerte envoyée, réglage | gardés | — |

Le crochet rend la ligne « Géolocalisation : N position(s) et M adresse(s) convertie(s) effacée(s). » (rien quand les deux nombres sont nuls). Les sauvegardes chiffrées, faites après l'effacement, gardent ces données jusqu'à leur rotation (12 mois au plus : `RETENTION` de `deploy/bin/fildeau.py`), pour une restauration seulement (FR-034).
