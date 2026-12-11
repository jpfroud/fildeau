# Runbook — dev partagé

Le dev partagé reçoit des **données réelles durables**. Règle absolue : jamais de remise à zéro, de suppression de volume ou de données de démonstration ; une sauvegarde vérifiée précède chaque déploiement. Le nom du serveur, son adresse et les accès sont dans la fiche « Exploitation » du dossier Drive privé, jamais dans ce dépôt public. Détail des commandes et des codes de sortie : [`contracts/ops.md`](../../specs/001-v1-intervention-complete/contracts/ops.md).

## Vue d'ensemble

| Élément | Où |
|---|---|
| Services | `deploy/compose.yaml` : Caddy (HTTPS automatique, page de maintenance), application, PostgreSQL 18 |
| Données | `/srv/fildeau/data/` (base, fichiers, certificats), montages de l'hôte : aucun volume Docker |
| Configuration et secrets | `/srv/fildeau/config/.env` et `restic-password` (0600, hors Git) |
| Version en service | `/srv/fildeau/state/current` (précédente : `state/previous`) |
| Sauvegardes | dépôt restic `/srv/fildeau/backups/restic` : chaque nuit à 02:30, avant chaque déploiement ; rétention 7 jours, 4 semaines, 12 mois |
| Test de restauration | chaque dimanche à 03:30, à part, sans toucher au service |
| Journal | `sudo journalctl -t fildeau -t deploy-entry` (`deploy-entry` : refus de la porte SSH du bouton) |

**Copie hors du serveur (D-009)** : pas encore en place. Elle est **obligatoire avant les premières données réelles** ; tant qu'elle manque, une panne du disque emporte aussi les sauvegardes.

Les commandes du serveur se lancent depuis le compte d'administration, sous l'utilisateur `deploy` :

```bash
sudo -iu deploy /srv/fildeau/bin/fildeau <commande>   # noté « fildeau <commande> » ci-dessous
```

## Déployer

1. GitHub → Actions → « Déployer le dev partagé » → Run workflow, branche `main`, action `deploy`. Commit vide : le dernier commit de `main`. Ou : `gh workflow run deploy.yml --ref main -f action=deploy`.
2. Le workflow vérifie que le commit est sur `main` et que `CI Success` est vert, retrouve l'image de la CI par son digest et vérifie son attestation de provenance.
3. Sur le serveur, `fildeau deploy` : répétition de la migration sur une copie de la base, page de maintenance, sauvegarde vérifiée, migration, contrôle des empreintes, démarrage, contrôle de santé. En cas d'échec, l'ancienne version est remise en service.
4. Le résumé du job donne la ligne `RESULT` : `RESULT deploy ok <digest> backup=<instantané> durations=…`. L'interruption du service dure normalement moins de 2 minutes.

Un seul déploiement à la fois. Si la connexion tombe, le déploiement va au bout sur le serveur ; relancer le bouton ensuite est sans risque (verrou, code 3 si le précédent tourne encore).

## Revenir à la version précédente

Bouton « Déployer le dev partagé » avec l'action `rollback`, ou `fildeau rollback`. Sauvegarde vérifiée d'abord, aucune migration arrière : les migrations restent compatibles avec la version précédente.

## Sauvegarder et vérifier

- Sauvegarde à la demande (par exemple avant une intervention) : `fildeau backup --tag avant-intervention`.
- Test de restauration à la demande : `fildeau restore-test`. Il restaure le dernier instantané dans `/srv/fildeau/restore-test/`, le charge dans une base temporaire en mémoire et compare comptages et empreintes au manifeste. Résultat : `RESULT restore-test ok <instantané> tables=<n> files=<n>`. Objectif : moins de 2 heures (SC-006).
- Minuteries : `systemctl list-timers 'fildeau-*'` ; dernier passage : `systemctl status fildeau-backup fildeau-restore-test`.
- Surveillance (facultatif) : une adresse `https://` dans `MONITOR_BACKUP_URL` (`config/.env`) reçoit la réussite ou l'échec (`/fail`) de chaque sauvegarde.

**Perte de données maximale** : depuis la dernière sauvegarde, donc au plus un jour, sauf sauvegarde faite avant une intervention.

### Restauration réelle

Remplacer les données en service est une opération destructive : en deux temps, **avec l'accord explicite de JP**, jamais par un agent seul. Elle n'est pas encore scriptée. Principe : application arrêtée (page de maintenance) ; sauvegarde de l'état actuel si la base répond ; instantané choisi restauré dans une **nouvelle** base à côté de l'actuelle et vérifié contre son manifeste ; bascule, fichiers remis en place, redémarrage ; l'ancienne base est gardée jusqu'à validation.

## Comptes

Premier compte Direction, puis tout compte de secours (le mot de passe est saisi au clavier, jamais transmis) :

```bash
sudo -iu deploy /srv/fildeau/bin/fildeau compose run --rm --no-deps app \
    python manage.py create_account --username <identifiant> --role direction
```

Rôles : `direction`, `bureau`, `technicien` ; `--provisional` impose un changement de mot de passe à la première connexion. Les autres comptes se créent ensuite dans l'application.

## Secrets

- **Mot de passe restic** : sans lui, les sauvegardes sont illisibles. JP le copie une fois dans son gestionnaire de mots de passe : `sudo cat /srv/fildeau/config/restic-password`. Ne jamais le coller dans une conversation ni un ticket.
- **Clé de déploiement de la CI** : secrets `DEPLOY_SSH_KEY`, `DEPLOY_HOST`, `DEPLOY_KNOWN_HOSTS` de l'environnement GitHub `dev-partage` (réservé à `main`). Côté serveur, elle ne peut lancer que `deploy sha256:…` ou `rollback`. Remplacement : nouvelle clé dans le secret, puis `bootstrap.sh deploy-key '<clé publique>'`, qui remplace l'ancienne.
- Mise à jour des fichiers d'exploitation du serveur depuis `main` : commande en tête de `deploy/server/bootstrap.sh` (étape `files`).

## Incidents

| Situation | Que faire |
|---|---|
| Déploiement en échec | Lire la ligne `RESULT … failed step=<étape>` (ou le motif `refusé : …` de la porte SSH, rien n'a alors été touché) et `sudo journalctl -t fildeau -t deploy-entry`. L'ancienne version tourne ; la sauvegarde « avant » est dans restic. Corriger, puis redéployer. |
| Service arrêté après une interruption | Si aucun déploiement ne tourne : `fildeau compose up --detach app` relance la version en service, ou `fildeau rollback`. |
| Certificat non obtenu | `fildeau compose logs --tail 100 caddy`. Premier essai conseillé avec l'environnement de test de Let's Encrypt : ajouter `FILDEAU_ACME_CA=https://acme-staging-v02.api.letsencrypt.org/directory` à `config/.env`, déployer, vérifier, retirer la ligne puis `fildeau compose up --detach caddy`. Si Let's Encrypt refuse le nom du serveur (limites), passer à un nom du domaine du client (D-010) : enregistrement DNS, `FILDEAU_DOMAIN` dans `config/.env`, puis `fildeau compose up --detach`. |
| Sauvegarde en échec | `systemctl status fildeau-backup`, `sudo journalctl -t fildeau`, place disque (`df -h /srv`). Relancer `fildeau backup`. Aucun déploiement tant qu'elle échoue. |
| Test de restauration en échec | Prévenir JP : les sauvegardes ne sont plus prouvées. Garder l'instantané en cause, ne rien supprimer. |
| Disque presque plein | Ne rien supprimer dans `data/` ni `backups/`. Agrandir le disque ou réduire la rétention avec l'accord de JP. |

## Interdits

- `docker compose down -v`, `docker volume rm` ou `prune`, `docker system prune --volumes` : `fildeau compose` les refuse ; ne pas les taper directement non plus.
- Supprimer ou modifier quoi que ce soit dans `/srv/fildeau/data/` ou `/srv/fildeau/backups/`, ou lancer `restic forget` à la main.
- Charger des données de démonstration ou vider la base : les commandes concernées refusent sur le serveur (`FILDEAU_DATA_PROTECTED=1`).
- Afficher ou interroger les données réelles depuis un agent : contrôles par comptages et empreintes seulement.
- Migration destructive sans les deux temps et l'accord explicite de JP.
