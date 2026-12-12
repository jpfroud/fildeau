# Contrat des commandes d'exploitation (serveur)

Une seule commande `fildeau` (Python, bibliothèque standard, compatible 3.12+) et la porte d'entrée SSH `deploy-entry`, installées par `deploy/server/bootstrap.sh` dans `/srv/fildeau/bin/`. Elles tournent sous l'utilisateur `deploy`, propriétaire de `/srv/fildeau` (0750) ; lancé en root, `fildeau` refuse toute sous-commande (code 2, `RESULT <commande> failed step=user`), car les fichiers écrits doivent rester lisibles par les services de `deploy`. Aucune valeur propre au serveur dans le dépôt : `/srv/fildeau/config/.env` (0600, hors Git) fournit le domaine et les secrets ; `config/offsite.env` (copie hors du serveur) et `config/monitor.env` (surveillance), 0600 aussi, sont écrits par `offsite-setup` et `monitor-setup` à partir de valeurs saisies au clavier sans écho. Pas d'e-mail ACME : Let's Encrypt n'envoie plus d'avis d'expiration depuis 2025 et Caddy renouvelle seul ; `FILDEAU_ACME_CA` (facultatif) choisit l'environnement de test de Let's Encrypt pour un premier essai. **Le digest en service n'est que dans `/srv/fildeau/state/current`** (le précédent dans `state/previous`) ; `fildeau` le transmet à Compose à chaque appel. Chaque sous-commande écrit un journal horodaté (`journalctl -t fildeau`), sort avec un code non nul en cas d'échec et termine par une ligne `RESULT`.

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

Empreinte M1 → `pg_dump -Fc` dans un fichier temporaire (0700), contrôlé avant l'instantané → **un seul** instantané restic : dump, fichiers `media`, `config`, manifeste M1 → empreinte M2. Si M1 ≠ M2 (écriture pendant la sauvegarde), la sauvegarde est refaite (3 essais) puis signalée en échec ; les tables volatiles (sessions, journaux d'axes) sont exclues des comparaisons. Pendant un déploiement l'application est arrêtée et M1 suffit. **Vérifiée** = restic sans erreur, `restic dump` de la base lu par `pg_restore --list`, manifeste présent dans l'instantané. Puis rétention 7/4/12 (`forget --prune`), copie hors du serveur si elle est configurée, et signal de surveillance si configuré. Sortie : `RESULT backup ok <id instantané> offsite=<ok|none> durations=backup=<s>[,offsite=<s>]` (`none` : copie pas encore configurée, rappel D-009 au journal) ; échec de la sauvegarde : code 6.

Rétention après chaque sauvegarde réussie : `restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 12 --prune` (FR-012).

**Copie hors du serveur (D-009)**, seulement si `config/offsite.env` existe, après la sauvegarde locale vérifiée de `fildeau backup` (la nuit ou à la demande ; celle d'un déploiement ou d'un retour arrière part avec la copie suivante, qui reprend tous les instantanés manquants : un stockage injoignable ne bloque jamais un déploiement) : `restic copy` du dépôt local vers le dépôt distant (S3) des instantanés étiquetés `fildeau` qui y manquent, même rétention sur le distant (`forget --prune`), puis contrôle : l'instantané du jour est présent dans le distant (`snapshots --json`, champ `original`) et `restic check` passe. Clés S3 par l'environnement de restic seulement (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION`), jamais en argument ni au journal ; même mot de passe restic que le dépôt local. Échec, ou `offsite.env` incomplet : code 9, `RESULT backup failed step=offsite`, alerte ; l'instantané local, vérifié, reste et le journal le dit.

**Signal de surveillance (FR-054)** : si `MONITOR_BACKUP_URL` (`config/monitor.env`, ou `config/.env`) est une adresse `https://`, `fildeau backup` signale sa réussite, copie comprise, ou son échec (`<adresse>/fail`) ; un signal impossible à envoyer ne fait pas échouer la sauvegarde.

## `fildeau restore-test [--source local|offsite]`

Restauration complète, à part et chronométrée (SC-006), sans toucher au service ni à ses données. Sous le verrou, comme `deploy`. Source : la copie hors du serveur si elle est configurée, sinon le dépôt local ; `--source offsite` sans copie configurée : code 2. Étapes chronométrées :

| Étape | Contenu |
|---|---|
| `restore` | Dernier instantané restauré sous `/srv/fildeau/restore-test/<horodatage>/` ; manifeste lu |
| `database` | PostgreSQL temporaire (même image, données en mémoire, réseau Docker interne), `pg_restore` |
| `app` | Image en service démarrée sur cette base (gunicorn, fichiers restaurés en lecture seule, réseau interne, aucun port publié, `DJANGO_SECRET_KEY` aléatoire) ; `/healthz` doit répondre `ok` avec la version de l'image |
| `check` | Empreintes calculées avec l'image et comparées au manifeste |

Différence, application qui ne répond pas ou aucun instantané : code 6 (code 9 si la copie hors du serveur est injoignable) et signal d'échec à la surveillance ; conteneurs, réseau et fichiers temporaires toujours supprimés (seulement sous ce répertoire). Réussite : aucun signal (seules les sauvegardes réussies l'alimentent). Sortie : `RESULT restore-test ok <id instantané> source=<offsite|local> tables=<n> files=<n> durations=restore=<s>,database=<s>,app=<s>,check=<s>,restore-test=<total>`. Objectif : total sous 2 heures.

## `fildeau offsite-setup --endpoint https://<adresse S3> --region <région> --bucket <nom>` (D-009)

Lancée une fois par JP sur le serveur, avec un terminal. Contrôle l'adresse (`https://`, nom d'hôte seul ; une barre finale est retirée), la région (minuscules, chiffres, tirets) et le nom du bucket (règles S3) avant de rien demander : sinon code 2. Demande la clé d'accès et la clé secrète sans écho (ASCII imprimable sans espace ; sinon code 2, rien d'enregistré). Sous le verrou : dernier instantané local (aucun : code 6) ; accès au dépôt distant `s3:<adresse>/<bucket>/fildeau` (`restic cat config`) ; dépôt absent : `restic init` avec le mot de passe et les paramètres de découpage du dépôt local (`--copy-chunker-params`, la copie déduplique) ; refus ou stockage injoignable : code 9, rien d'enregistré. Puis écrit `config/offsite.env` (0600) et fait la première copie avec son contrôle. Relancée avec de nouvelles clés : les remplace. Sortie : `RESULT offsite-setup ok snapshots=<n> durations=offsite=<s>`.

## `fildeau monitor-setup` (FR-054)

Lancée une fois par JP sur le serveur, avec un terminal. Demande sans écho l'adresse de signal des sauvegardes puis celle de l'application (`https://`, sans espace, différentes ; sinon code 2, rien d'enregistré), écrit `config/monitor.env` (0600 : `MONITOR_BACKUP_URL`, `MONITOR_APP_URL`) et envoie tout de suite un premier signal de l'application si elle répond. Sortie : `RESULT monitor-setup ok app=<ok|down>`.

## `fildeau watch [--once]` (FR-054)

Lancée en continu par le service systemd `fildeau-watch` (utilisateur `deploy`, relancé s'il s'arrête). Chaque minute : `GET https://<FILDEAU_DOMAIN>/healthz` (certificat vérifié, 15 s au plus) ; seulement si la réponse est `{"status": "ok", …}`, signal à `MONITOR_APP_URL`. Le service externe alerte par e-mail après 5 minutes sans signal (application, Caddy, base ou serveur en panne). Journal : seulement les changements (« application joignable », « injoignable », « surveillance non configurée ») ; un signal impossible à envoyer ne l'arrête pas. Sans `MONITOR_APP_URL` : ne contrôle rien. `--once` : un seul contrôle, `RESULT watch <ok|down|off>`. Arrêt (SIGTERM) : code 143.

## `fildeau compose <arguments docker compose>`

Enveloppe de `docker compose` pour l'exploitation manuelle (projet, fichier et image en service fixés) ; refuse `down -v`, `down --volumes`, `rm -v` (aussi en options groupées, comme `rm -fsv`), `volume rm`, `volume prune` et tout `prune` (code 2) ; sans version en service, code 2. Les données sont des montages de l'hôte : même tapées directement, ces commandes ne les effacent pas.

## `deploy-entry` (commande forcée SSH de l'utilisateur `deploy`)

Entrée `authorized_keys` : `restrict,command="/srv/fildeau/bin/deploy-entry" <clé publique>`. Lit `SSH_ORIGINAL_COMMAND` ; accepte uniquement `deploy sha256:<64 caractères hexadécimaux>` ou `rollback` ; lit sur l'entrée standard deux lignes, l'utilisateur puis le jeton de registre (jeton opaque : ASCII imprimable sans espace, 20 à 2048 caractères, les jetons d'installation GitHub `ghs_` faisant environ 520 caractères depuis octobre 2026 ; jamais en argument ; 4 Ko au plus ; rien pour `rollback`), puis `docker login --password-stdin` dans une configuration Docker temporaire supprimée à la fin (échec : code 4) ; appelle `fildeau` sans shell. Tout autre texte : refus, code 2, avec un motif fixe qui ne répète aucune valeur reçue, sur la sortie d'erreur (affiché par le bouton) et dans le journal (`journalctl -t deploy-entry`).

## Codes de sortie

| Code | Sens |
|---|---|
| 0 | Succès |
| 2 | Refus : environnement non reconnu, entrée invalide (digest, adresse, clé, région, bucket), volume Docker ou lancement en root |
| 3 | Verrou déjà pris |
| 4 | Image introuvable |
| 5 | Répétition de la migration en échec |
| 6 | Sauvegarde en échec ou non vérifiée |
| 7 | Migration ou comparaison des empreintes en échec |
| 8 | Nouvelle version en mauvaise santé |
| 9 | Copie hors du serveur en échec ou mal configurée (la sauvegarde locale vérifiée reste) |
| 143 | Arrêt demandé (SIGTERM) : version en service remise en marche |
