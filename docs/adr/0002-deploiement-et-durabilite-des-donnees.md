# ADR-0002 — Déploiement et durabilité des données du dev partagé

Statut : accepté pour L0 (fondements validés par JP ; détails de mise en œuvre proposés par l'agent, relecture de JP en attente) ; **révisé par ADR-0004** le 13.12.2026 pour l'exigence D-071 (déploiement et retour arrière sans interruption) : la séquence de déploiement ci-dessous (arrêt des écritures, empreintes sur la vraie base) n'est plus suivie que par `fildeau deploy --maintenance` ; le reste est inchangé. **Complété par ADR-0005** le 14.12.2026 (D-078) : le déploiement par digest part aussi automatiquement après la CI réussie de `main`, avec les mêmes vérifications que le bouton
Date : 2026-12-11 ; auteur : Claude (session de JP) ; fondements : stack D-002 validée par JP le 11.12.2026, décisions D-005, D-009, D-010, D-019 et accords L0 du même jour ; détails revus le 11.12.2026 (revue technique du plan V1)

## Contexte et contraintes

Le dev partagé reçoit des données réelles durables dès le premier jour : jamais de remise à zéro, de suppression de volume ni de données de démonstration ; sauvegarde vérifiée avant chaque déploiement ou migration (AGENTS.md, constitution VI). Le déploiement refuse une version dont la CI n'est pas verte (D-005). Dépôt public : aucun détail d'infrastructure dans Git.

## Options et compromis (coût, exploitation, sécurité, réversibilité)

- Volumes nommés Docker : supprimés par `docker compose down -v` ou une purge → écartés.
- Montages de répertoires de l'hôte : insensibles à ces commandes, sauvegardables par des outils standard.
- Construire l'image sur le serveur : artefact non testé → écarté.
- Déploiement automatique à chaque fusion : contraire à la promotion humaine → écarté.

## Décision et raisons

- Une image unique par commit, construite et scannée en CI, publiée sur GHCR depuis `main` avec attestation de provenance, déployée **par digest** via un bouton (workflow manuel) qui vérifie `CI Success` et l'attestation.
- Connexion du workflow au VPS par une clé dédiée limitée à une commande forcée (`deploy-entry`).
- Données PostgreSQL, fichiers et état Caddy en montages de l'hôte sous `/srv/fildeau/data/` (PostgreSQL 18 monté sur `/var/lib/postgresql`, nouvel emplacement de l'image) ; aucun volume Docker, vérifié par un test CI du fichier Compose et avant chaque déploiement.
- Avant chaque déploiement : répétition des migrations sur une copie, arrêt des écritures, sauvegarde restic vérifiée, empreintes avant/après (comptages et SHA-256, sans lire les données), retour à la version précédente si le contrôle de santé échoue. Depuis ADR-0004 : sauvegarde application en marche, empreintes comparées sur la copie, bascule sans arrêt ; arrêt des écritures seulement pour une migration incompatible (`--maintenance`).
- Garde-fous : marqueur de données protégées ; commandes Django `flush`, `seed_demo` et migrations arrière refusées ; enveloppe `fildeau compose` ; migrations destructives ou incompatibles avec la version précédente bloquées en CI sauf accord explicite. L'exploitation passe par une seule commande `fildeau` (Python, bibliothèque standard).
- Sauvegardes : restic chiffré local en L0 ; copie hors du serveur obligatoire avant les premières données réelles (D-009).

## Conséquences, risques et mesures compensatoires

- Un retour arrière ne défait pas le schéma : les migrations doivent rester compatibles avec la version précédente (ajouts seulement ; suppressions en deux versions).
- Mot de passe restic : sans lui, les sauvegardes sont illisibles ; JP le conserve hors du serveur (gestionnaire de mots de passe).
- Jusqu'à la copie externe, une perte du VPS ferait perdre les sauvegardes : aucune donnée réelle n'est saisie avant (D-009).

## Validation / preuve / mécanisme de rollback

Tests CI des garde-fous et des scripts ; test de restauration hebdomadaire automatique ; preuve d'un déploiement avec empreintes identiques consignée dans `docs/plans/current.md`. Rollback : `fildeau rollback` (version précédente, sans migration arrière).

## Liens vers specs et ADR associés

`specs/001-v1-intervention-complete/plan.md` (L0), `contracts/ops.md`, ADR-0001, `docs/operations/runbook.md`.
