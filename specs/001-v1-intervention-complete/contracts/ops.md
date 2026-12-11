# Contrat des commandes d'exploitation (serveur)

Une seule commande `fildeau` (Python, bibliothèque standard, compatible 3.12+) et la porte d'entrée SSH `deploy-entry`, installées par `deploy/server/bootstrap.sh` dans `/srv/fildeau/bin/`. Elles tournent sous l'utilisateur `deploy`, propriétaire de `/srv/fildeau` (0750). Aucune valeur propre au serveur dans le dépôt : `/srv/fildeau/config/.env` (0600, hors Git) fournit le domaine et les secrets. Pas d'e-mail ACME : Let's Encrypt n'envoie plus d'avis d'expiration depuis 2025 et Caddy renouvelle seul ; `FILDEAU_ACME_CA` (facultatif) choisit l'environnement de test de Let's Encrypt pour un premier essai. **Le digest en service n'est que dans `/srv/fildeau/state/current`** (le précédent dans `state/previous`) ; `fildeau` le transmet à Compose à chaque appel. Chaque sous-commande écrit un journal horodaté (`journalctl -t fildeau`), sort avec un code non nul en cas d'échec et termine par une ligne `RESULT`.

## Données protégées

- Fichier `/srv/fildeau/PROTECTED_DATA` présent, sinon `fildeau` refuse `deploy`, `rollback` et `backup` (environnement non reconnu, code 2).
- `FILDEAU_DATA_PROTECTED=1` est fixé dans `deploy/compose.yaml` pour l'application (pas dans le `.env`) : les garde-fous applicatifs (FR-018) sont toujours actifs sur le serveur.
- Données en montages de l'hôte sous `/srv/fildeau/data/` : PostgreSQL 18 sur `/var/lib/postgresql`, fichiers `media`, certificats Caddy sur `/data`. `fildeau` refuse de continuer si un conteneur du projet utilise un volume Docker, nommé ou anonyme (code 2).

## `fildeau deploy sha256:<digest>`

| Étape | Échec |
|---|---|
| Contrôles : marqueur, digest (`sha256:` + 64 caractères hexadécimaux) de `ghcr.io/jpfroud/fildeau`, aucun volume Docker | Code 2, rien n'est fait |
| Verrou exclusif (un seul déploiement à la fois) | Code 3 |
| Tire l'image par digest (déjà présente sur le serveur : aucun tirage) ; révision OCI lue dans l'image | Code 4 |
| Répétition : dump pris à l'instant → PostgreSQL temporaire → `migrate` avec la nouvelle image | Code 5, service intact |
| Arrêt de `app` ; Caddy sert la page de maintenance (`handle_errors`, aucune bascule) | — |
| Sauvegarde vérifiée (`fildeau backup`) + empreinte « avant » | Code 6, ancienne version redémarrée |
| `migrate` + empreinte « après » + comparaison | Code 7, ancienne version redémarrée, sauvegarde « avant » disponible |
| Démarrage de la nouvelle version, `/healthz` = version attendue | Code 8, version précédente remise en service ; au premier déploiement (aucune version précédente), le service reste en maintenance |
| Mise à jour de `state/current` et `state/previous` (seulement en cas de succès) | — |

Sortie finale : `RESULT deploy ok <digest> backup=<id instantané> durations=<étape>=<s>,…` ou `RESULT deploy failed step=<n> durations=…`.

Si la connexion SSH tombe, `fildeau` ignore la coupure (SIGHUP) et va au bout. Un arrêt demandé (SIGTERM) donne le code 143 et remet la version en service en marche, comme un échec.

## `fildeau rollback`

Redémarre le digest de `state/previous` sans migration arrière (les migrations restent compatibles avec la version précédente, vérifié en CI). Sauvegarde vérifiée avant, comme un déploiement ; `current` et `previous` sont échangés en cas de succès.

## `fildeau backup [--tag <étiquette>]`

Empreinte M1 → `pg_dump -Fc` dans un fichier temporaire (0700), contrôlé avant l'instantané → **un seul** instantané restic : dump, fichiers `media`, `config`, manifeste M1 → empreinte M2. Si M1 ≠ M2 (écriture pendant la sauvegarde), la sauvegarde est refaite (3 essais) puis signalée en échec ; les tables volatiles (sessions, journaux d'axes) sont exclues des comparaisons. Pendant un déploiement l'application est arrêtée et M1 suffit. **Vérifiée** = restic sans erreur, `restic dump` de la base lu par `pg_restore --list`, manifeste présent dans l'instantané. Puis rétention 7/4/12 (`forget --prune`) et signal de surveillance si configuré. Sortie : `RESULT backup ok <id instantané>` ; échec : code 6.

Rétention après chaque sauvegarde réussie : `restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 12 --prune` (FR-012). Signal de surveillance facultatif : si `MONITOR_BACKUP_URL` est renseigné dans la configuration du serveur, `fildeau backup` signale sa réussite ou son échec ; un signal impossible à envoyer ne fait pas échouer la sauvegarde (FR-054).

## `fildeau restore-test`

Sous le verrou, comme `deploy`. Restaure le dernier instantané sous `/srv/fildeau/restore-test/<horodatage>/`, démarre un PostgreSQL temporaire (même image, données en mémoire, réseau Docker interne), `pg_restore`, calcule les empreintes avec l'image de l'application (fichiers restaurés montés en lecture seule) et les compare au manifeste ; différence ou aucun instantané : code 6 ; nettoie uniquement sous ce répertoire. Sortie : `RESULT restore-test ok <id instantané> tables=<n> files=<n>`.

## `fildeau compose <arguments docker compose>`

Enveloppe de `docker compose` pour l'exploitation manuelle (projet, fichier et image en service fixés) ; refuse `down -v`, `down --volumes`, `rm -v` (aussi en options groupées, comme `rm -fsv`), `volume rm`, `volume prune` et tout `prune` (code 2) ; sans version en service, code 2. Les données sont des montages de l'hôte : même tapées directement, ces commandes ne les effacent pas.

## `deploy-entry` (commande forcée SSH de l'utilisateur `deploy`)

Entrée `authorized_keys` : `restrict,command="/srv/fildeau/bin/deploy-entry" <clé publique>`. Lit `SSH_ORIGINAL_COMMAND` ; accepte uniquement `deploy sha256:<64 caractères hexadécimaux>` ou `rollback` ; lit sur l'entrée standard deux lignes, l'utilisateur puis le jeton de registre (jeton opaque : ASCII imprimable sans espace, 20 à 2048 caractères, les jetons d'installation GitHub `ghs_` faisant environ 520 caractères depuis octobre 2026 ; jamais en argument ; 4 Ko au plus ; rien pour `rollback`), puis `docker login --password-stdin` dans une configuration Docker temporaire supprimée à la fin (échec : code 4) ; appelle `fildeau` sans shell. Tout autre texte : refus, code 2, avec un motif fixe qui ne répète aucune valeur reçue, sur la sortie d'erreur (affiché par le bouton) et dans le journal (`journalctl -t deploy-entry`).

## Codes de sortie

| Code | Sens |
|---|---|
| 0 | Succès |
| 2 | Refus : environnement non reconnu, entrée invalide ou volume Docker |
| 3 | Verrou déjà pris |
| 4 | Image introuvable |
| 5 | Répétition de la migration en échec |
| 6 | Sauvegarde en échec ou non vérifiée |
| 7 | Migration ou comparaison des empreintes en échec |
| 8 | Nouvelle version en mauvaise santé |
| 143 | Arrêt demandé (SIGTERM) : version en service remise en marche |
