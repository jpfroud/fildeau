# Contrat des commandes d'exploitation (serveur)

Une seule commande `fildeau` (Python, bibliothèque standard, compatible 3.12+) et la porte d'entrée SSH `deploy-entry`, installées par `deploy/server/bootstrap.sh` dans `/srv/fildeau/bin/`. Elles tournent sous l'utilisateur `deploy`, propriétaire de `/srv/fildeau` (0750) ; lancé en root, `fildeau` refuse toute sous-commande (code 2, `RESULT <commande> failed step=user`), car les fichiers écrits doivent rester lisibles par les services de `deploy`. Aucune valeur propre au serveur dans le dépôt : `/srv/fildeau/config/.env` (0600, hors Git) fournit le domaine et les secrets ; `config/offsite.env` (copie hors du serveur) et `config/monitor.env` (surveillance), 0600 aussi, sont écrits par `offsite-setup` et `monitor-setup` à partir de valeurs saisies au clavier sans écho. Pas d'e-mail ACME : Let's Encrypt n'envoie plus d'avis d'expiration depuis 2025 et Caddy renouvelle seul ; `FILDEAU_ACME_CA` (facultatif) choisit l'environnement de test de Let's Encrypt pour un premier essai. **Le digest en service n'est que dans `/srv/fildeau/state/current`** (le précédent dans `state/previous`) ; `fildeau` le transmet à Compose à chaque appel. Chaque sous-commande écrit un journal horodaté (`journalctl -t fildeau`), sort avec un code non nul en cas d'échec et termine par une ligne `RESULT`.

Préproduction (spec 013, lot T4) : la même commande sert une seconde instance, avec l'option `--preprod` (racine `/srv/fildeau-preprod`, marque `FICTITIOUS_DATA`, projet Compose `fildeau-preprod`), et ajoute `check`, `reset` et `db-mode`. Contrat complet : [`specs/013-preprod-prod/contracts/ops-preprod.md`](../../013-preprod-prod/contracts/ops-preprod.md). Ce qui change pour la production : chaque commande refuse une marque contraire ou double et un `COMPOSE_PROJECT_NAME` posé (code 2, `step=environment`) ; `deploy`, `rollback`, `db-mode` et `restore-test` prennent aussi le verrou de l'hôte (`/srv/fildeau/state/host-lock`, commun aux deux instances ; pris ailleurs, code 3) ; `deploy` ajoute l'étape `roles` après `migrate` quand le mode de la base est `runtime` ou `protected` (code 7 en échec, la version en service reste) ; `/healthz` est appelé depuis le conteneur avec le premier nom de son `DJANGO_ALLOWED_HOSTS` ; `db-mode <single|runtime|protected>` (rôles de la base en deux temps, D-070) n'est lancée sur la production qu'avec l'accord de JP (runbook, « Rôles de la base en deux temps »).

## Données protégées

- Fichier `/srv/fildeau/PROTECTED_DATA` présent, sinon `fildeau` refuse `deploy`, `rollback` et `backup` (environnement non reconnu, code 2).
- `FILDEAU_DATA_PROTECTED=1` est fixé dans `deploy/compose.yaml` pour l'application (pas dans le `.env`) : les garde-fous applicatifs (FR-018) sont toujours actifs sur le serveur.
- Données en montages de l'hôte sous `/srv/fildeau/data/` : PostgreSQL 18 sur `/var/lib/postgresql`, fichiers `media`, certificats Caddy sur `/data`. `fildeau` refuse de continuer si un conteneur du projet utilise un volume Docker, nommé ou anonyme (code 2).

## `fildeau deploy sha256:<digest> [--maintenance]`

Sans interruption (D-071, ADR-0004) : la nouvelle version démarre à côté de l'ancienne et ne reçoit des requêtes qu'une fois saine ; l'ancienne s'arrête ensuite après ses requêtes en cours. Deux services Compose de la même définition : `app` et `app-next` (profil `rollout`, démarré seulement pendant une bascule). Caddy aiguille par fichiers, lus à chaque requête : `state/switch/next` (requêtes vers `app-next`, `app` en secours) et `state/switch/maintenance` (page de maintenance). Une requête qui ne joint aucune application est retenue et renvoyée (toutes les 250 ms, 30 s au plus).

| Étape (`durations`) | Contenu | Échec |
|---|---|---|
| Contrôles | Marqueur, digest (`sha256:` + 64 caractères hexadécimaux) de `ghcr.io/jpfroud/fildeau`, aucun volume Docker ; digest bloqué par une migration incompatible (`state/rollback-blocked`, voir `--maintenance`) refusé ; avec `--maintenance`, refus en semaine de 7 h à 19 h, heure suisse (fuseau introuvable : refus), sauf si la page de maintenance est déjà affichée (service déjà coupé) | Code 2, rien n'est fait |
| Verrou | Un seul déploiement à la fois | Code 3 |
| `pull` | Image par digest (déjà présente : aucun tirage) ; révision OCI lue dans l'image | Code 4 |
| `services` | Base et Caddy démarrés s'ils ne tournent pas, jamais recréés ; Caddy doit lire l'aiguillage (montage `/srv/switch`), sinon refus : étape `files` puis `fildeau compose up --detach caddy` (runbook) ; page de maintenance restée posée : refus sans `--maintenance` ; aiguillage `next` resté posé (bascule interrompue) : version en service remise seule d'abord | Code 2 ou 8, service intact |
| `backup` | Sauvegarde vérifiée application en marche (voir `fildeau backup`) ; la base temporaire restaurée du dump sert ensuite à la répétition | Code 6, service intact |
| `rehearsal` | Sur cette copie, avec la nouvelle image : migrations en attente et celles incompatibles avec la version en service (`manage.py pending_migrations`, même règle que la CI : suppression, renommage ou réécriture de données, champ obligatoire sans `db_default`, colonne modifiée qui refuserait une écriture de l'ancien code (devenue obligatoire, type changé hors élargissement, longueur ou précision réduite, valeur unique imposée), opérations d'un `SeparateDatabaseAndState` comprises ; image sans cette commande : compatibilité inconnue, donc incompatible), empreintes avant, `migrate`, empreintes après, comparaison | Code 10 si incompatible sans `--maintenance`, code 5 si `migrate` échoue, code 7 si une donnée manque ; service intact |
| `migrate` | `migrate` sur la vraie base, par la nouvelle image, pendant que l'ancienne version sert ; un verrou de la base n'est pas attendu plus de 10 s | Code 7, ancienne version toujours en service, sauvegarde « avant » disponible |
| `switch` | `app-next` démarre la nouvelle version, `/healthz` = version attendue ; aiguillage `next` ; 2 s ; arrêt de `app` (gunicorn finit ses requêtes, 120 s au plus ; Compose attend 130 s) ; `app` recréée sur la nouvelle version, saine ; aiguillage retiré ; 2 s ; arrêt de `app-next` | Code 8 : version en service remise sur `app`, aiguillage retiré, `app-next` arrêtée |
| État | `state/current` et `state/previous`, écrits à côté avant la bascule, mis en place seulement en cas de succès ; en production, images de Fildeau inutiles retirées ensuite (restent la version en service et la précédente de chaque instance) ; redéploiement du digest en service : `previous` inchangé | — |

**`--maintenance`** (action `deploy-maintenance` du bouton) : obligatoire pour une migration incompatible, hors des heures de travail. Après `rehearsal` : `maintenance` (aiguillage `maintenance`, arrêt de `app` et `app-next`), `final-backup` (sauvegarde vérifiée application arrêtée), `migrate` (puis empreintes de la vraie base comparées au manifeste de cette sauvegarde : code 7), `start` (`app` sur la nouvelle version, saine ; aiguillages retirés). Échec avant `migrate` : version en service remise, page retirée. Échec à partir de `migrate` : la page de maintenance reste (base peut-être migrée ; runbook). Succès avec une migration incompatible : `state/rollback-blocked` reçoit la version remplacée, qui ne lit plus la base (ni retour arrière ni redéploiement vers elle). Le premier déploiement (aucune version en service) suit ce chemin, sans contrôle d'horaire.

Sortie finale : `RESULT deploy ok <digest> backup=<id instantané> files=<commit des fichiers d'exploitation du serveur, ou « inconnue »> durations=<étape>=<s>,…` (avec `--maintenance`, l'instantané de `final-backup`) ou `RESULT deploy failed step=<étape> durations=…`.

Si la connexion SSH tombe, `fildeau` ignore la coupure (SIGHUP) et va au bout. Un arrêt demandé (SIGTERM) donne le code 143 et se traite comme un échec à l'étape en cours.

## `fildeau rollback`

Remet la version de `state/previous` par la même bascule (`switch`), après une sauvegarde vérifiée application en marche ; ni répétition ni migration arrière (les migrations restent compatibles avec la version précédente, vérifié en CI et à la répétition). Étapes : `pull`, `services`, `backup`, `switch`. Refus (code 2) : aucune version précédente ; version précédente bloquée (`state/rollback-blocked`) ; page de maintenance posée. Échec de la bascule : version en service remise (code 8). `current` et `previous` échangés en cas de succès : `RESULT rollback ok <digest> backup=<id instantané> durations=…`.

## `fildeau backup [--tag <étiquette>]`

Application en marche (D-071) : empreinte F1 des fichiers `media` → `pg_dump -Fc` dans un fichier temporaire (0700), image cohérente de la base, contrôlée par `pg_restore --list` → dump restauré dans un PostgreSQL temporaire, où l'image en service calcule les empreintes des tables (le manifeste correspond donc exactement au dump, et le dump se restaure) → manifeste (tables de la copie, fichiers F1, version) → **un seul** instantané restic : dump, fichiers `media`, `config`, manifeste → empreinte F2 des fichiers. Si F1 ≠ F2 (pièce jointe ajoutée ou supprimée pendant la sauvegarde), l'instantané est oublié et la sauvegarde refaite (3 essais) puis signalée en échec ; une écriture dans la base pendant la sauvegarde ne demande pas de nouvel essai. Les tables volatiles (sessions, journaux d'axes) sont exclues des comparaisons d'empreintes. **Vérifiée** = restic sans erreur, `restic dump` de la base lu par `pg_restore --list`, manifeste présent dans l'instantané. Puis rétention 7/4/12 (`forget --prune`), copie hors du serveur si elle est configurée, et signal de surveillance si configuré. Sortie : `RESULT backup ok <id instantané> offsite=<ok|none> durations=backup=<s>[,offsite=<s>]` (`none` : copie pas encore configurée, rappel D-009 au journal) ; échec de la sauvegarde : code 6.

Empreinte des fichiers (D19, D-124) : complète (chemin, taille et contenu) pour `fildeau backup` (nuit et à la demande), qui note sa durée dans `state/files-fingerprint-seconds` (toute la commande `data_fingerprint` : démarrage du conteneur, tables et fichiers ; notée par toute sauvegarde à empreinte complète, déploiement compris). Si cette durée dépasse 20 s, les sauvegardes prises par `deploy` (y compris `--maintenance`) et `rollback` relèvent seulement le chemin et la taille (manifeste `mode: light`) et comparent de même ; `restore-test` compare selon le mode de l'instantané restauré. Valeur absente ou illisible : empreinte complète.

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

Différence, application qui ne répond pas ou aucun instantané : code 6 (code 9 si la copie hors du serveur est injoignable) et signal d'échec à la surveillance ; conteneurs, réseau et fichiers temporaires toujours supprimés (seulement sous ce répertoire). Réussite : aucun signal (seules les sauvegardes réussies l'alimentent), heure notée dans `state/restore-test` (motif `restauration`). Verrou pris (une opération en cours, y compris de la préproduction, spec 013) : attente de 30 minutes au plus, puis code 3 et signal d'échec, l'essai de la semaine n'ayant pas eu lieu. Sortie : `RESULT restore-test ok <id instantané> source=<offsite|local> tables=<n> files=<n> durations=restore=<s>,database=<s>,app=<s>,check=<s>,restore-test=<total>`. Objectif : total sous 2 heures.

## `fildeau offsite-setup --endpoint https://<adresse S3> --region <région> --bucket <nom>` (D-009)

Lancée une fois par JP sur le serveur, avec un terminal. Contrôle l'adresse (`https://`, nom d'hôte seul ; une barre finale est retirée), la région (minuscules, chiffres, tirets) et le nom du bucket (règles S3) avant de rien demander : sinon code 2. Demande la clé d'accès et la clé secrète sans écho (ASCII imprimable sans espace ; sinon code 2, rien d'enregistré). Sous le verrou : dernier instantané local (aucun : code 6) ; accès au dépôt distant `s3:<adresse>/<bucket>/fildeau` (`restic cat config`) ; dépôt absent : `restic init` avec le mot de passe et les paramètres de découpage du dépôt local (`--copy-chunker-params`, la copie déduplique) ; refus ou stockage injoignable : code 9, rien d'enregistré. Puis écrit `config/offsite.env` (0600) et fait la première copie avec son contrôle. Relancée avec de nouvelles clés : les remplace. Sortie : `RESULT offsite-setup ok snapshots=<n> durations=offsite=<s>`.

## `fildeau monitor-setup` (FR-054)

Lancée une fois par JP sur le serveur, avec un terminal. Demande sans écho l'adresse de signal des sauvegardes puis celle de l'application (`https://`, sans espace, différentes ; sinon code 2, rien d'enregistré), écrit `config/monitor.env` (0600 : `MONITOR_BACKUP_URL`, `MONITOR_APP_URL`) et envoie tout de suite un premier signal de l'application si elle répond. Sortie : `RESULT monitor-setup ok app=<ok|down>`.

## `fildeau watch [--once | --essai <motif>…]` (FR-054)

Lancée en continu par le service systemd `fildeau-watch` (utilisateur `deploy`, relancé s'il s'arrête). Chaque minute : `GET https://<FILDEAU_DOMAIN>/healthz` (certificat vérifié, 15 s au plus) ; seulement si la réponse est `{"status": "ok", …}`, signal à `MONITOR_APP_URL` : simple (`GET`) sans motif ; échec (`POST <adresse>/fail`, texte en français, UTF-8) avec motif (D-120, D-121) :

| Motif | Mesure | Alerte |
|---|---|---|
| `disque` | le plus rempli des systèmes de fichiers de `/srv/fildeau`, `/var/lib/docker` et `/` (comme `df`) | dès 85 %, jusqu'à moins de 83 % |
| `certificat` | fin de validité du certificat présenté par `FILDEAU_DOMAIN` (vérifié) | moins de 14 jours |
| `erreurs` | lignes `ERROR django.request` (format de Django) ou `WORKER TIMEOUT` (format de gunicorn), reconnues en début de ligne, des journaux de `app` et `app-next` des 5 dernières minutes ; comptées, jamais transmises | 3 ou plus |
| `scan` | API publique de GitHub, sans jeton, lue chaque heure (nouvel essai 10 min après un échec de lecture) : dernier run planifié de `ci.yml` sur `main` réussi, ou dont le job `build` a réussi | aucun ni hier ni aujourd'hui (jours UTC) |
| `restauration` | heure du dernier `restore-test` réussi (`state/restore-test`) | plus de 8 jours |
| `redemarrages` | nombre de redémarrages et heure de départ des conteneurs de la production | relancé par Docker depuis moins de 15 minutes |
| `isolement` | connexion aux ports de la préproduction par l'adresse du site | un port répond |
| `notifications` | heure de la dernière passe de la minute des notifications, notée dans `state/notifications-tick` (spec 004, R14) ; rien tant que le minuteur n'a jamais tourné | plus de 10 minutes |
| `chantiers` | heure du dernier contrôle réussi des retards des chantiers, notée dans `state/worksites-check` (spec 011, D-273) ; rien tant qu'il n'a jamais tourné ; silencieux quand le motif `notifications` alerte (ou que sa mesure est impossible) | plus de 10 minutes |

Signal accepté : réponse 200 qui commence par « OK ». Une mesure impossible ne donne pas d'alerte : journalisée une fois, puis son retour. Le service externe alerte par e-mail au premier échec, puis après 5 minutes sans signal (application, Caddy, base ou serveur en panne), et une fois revenu à la normale. Journal : seulement les changements (« application joignable », « alerte envoyée : <motifs> », « application injoignable de l'extérieur (/healthz) », « surveillance non configurée ») ; un signal impossible à envoyer ne l'arrête pas. Sans `MONITOR_APP_URL` : ne contrôle rien. `--once` : un seul contrôle, `RESULT watch <ok|alert|down|off>`. Arrêt (SIGTERM) : code 143.

`--essai <motif>…` (D-122 ; `disque`, `certificat`, `erreurs`, `scan`, `notifications`, `chantiers`, `entretiens`, `effacement`, `restauration`, `redemarrages`, `isolement`) : vraies mesures, seuil d'essai (toujours en alerte), un seul signal d'échec précédé de « ESSAI (aucune panne) » ; ne change rien sur le serveur, le signal suivant du service termine l'alerte. Sortie : `RESULT watch essai <motifs> accepted` ; code 2 si la surveillance n'est pas configurée ; code 8 si une mesure demandée est impossible ou si le signal est refusé.

## `fildeau intake-setup --address <adresse> --server <serveur IMAP> [--port 993]` (spec 009, D-178)

Lancée par la personne qui gère Fildeau sur le serveur, avec un terminal, une fois la boîte des bons créée. Contrôle l'adresse (identifiant de la boîte), le nom du serveur (un nom, sans `https://`) et le port avant de rien demander : sinon code 2. Demande le mot de passe sans écho (espaces de bord retirés ; vide, ou avec un caractère de contrôle ou un séparateur de ligne Unicode (U+0085, U+2028, U+2029), que le fichier relu couperait : code 2, rien d'enregistré). Essai de connexion en lecture seule par la version en service (`manage.py intake_fetch --check`, conteneur éphémère) : refus ou boîte injoignable, code 11, rien d'enregistré. Puis écrit `config/intake.env` (0600) et fait une première relève. Relancée : remplace l'adresse ou le mot de passe. Sortie : `RESULT intake-setup ok first=<état>`.

## `fildeau intake-fetch` (spec 009, D-179)

Lancée toutes les 5 minutes par le minuteur `fildeau-intake.timer` (service `fildeau-intake`, utilisateur `deploy`, seulement si `config/intake.env` existe, 4 minutes au plus). Sans `config/intake.env` : `RESULT intake-fetch off`. Un déploiement, une sauvegarde ou une restauration en cours (verrou des opérations, sonde sans attente) : passage sauté, `RESULT intake-fetch skipped`. Sinon, `manage.py intake_fetch` dans un conteneur éphémère de la version en service ; les valeurs de la boîte passent par l'environnement du seul `docker compose run` (`-e NOM` sans valeur), jamais en argument. Seule la ligne `RESULT intake …` du conteneur est lue (état et nombres, jamais d'adresse, d'objet ni de texte du serveur). Relève réussie ou déjà en cours : `RESULT intake-fetch <ok|busy> emails=<n> bons=<n> lignes=<n>` ; échec : code 11 avec l'état (`auth`, `connection`, `certificate`, `limit`, `other`).

## `fildeau intake-off` (spec 009)

Retire `config/intake.env`, puis note la relève « pas activée » dans l'application (`manage.py intake_fetch --disable`) : la page des réglages le dit et le minuteur ne lance plus rien. Sortie : `RESULT intake-off ok <removed|already-off>` ; si l'application n'a pas pu le noter, code 11 (fichier déjà retiré : relancer la commande).

## `fildeau push-setup` (spec 004, D-211)

Lancée une fois par la session principale sur le serveur (runbook, « Notifications »). Refusée (code 2) sans version en service, si `config/push.env` existe déjà (de nouvelles clés rendraient muets les appareils déjà activés : le retirer à la main d'abord, runbook) ou pendant une opération (verrou regardé, jamais pris). Fait créer une paire de clés VAPID par l'application en service (`compose exec -T app python manage.py push_keys` : la sortie d'un `exec` ne va pas au journal du conteneur), la lit par un tube et contrôle sa forme (deux lignes `NOM=valeur`) ; elle n'est jamais affichée, journalisée ni passée en argument, même en cas d'échec. Puis écrit `config/push.env` (0600) et vérifie qu'un nouveau conteneur de l'application y lit une paire valide (`compose run --rm --no-deps -T app python manage.py push_keys --check` → `RESULT push keys ok`) ; sinon (Docker Compose antérieur à 2.24, par exemple), le fichier est retiré : code 12, rien n'est gardé. Les clés sont servies à la mise en ligne suivante. Sortie : `RESULT push-setup created durations=keys=<s>,check=<s>`.

`compose.yaml` fait lire `config/push.env` par chaque conteneur de l'application (`env_file` de `x-app`, `required: false`) : aucune commande ne transmet les clés ; les conteneurs de répétition (`docker run` sur une base temporaire) ne les ont pas.

## `fildeau notifications-tick` (spec 004, D-212)

Lancée chaque minute par le minuteur `fildeau-notifications.timer` (service `fildeau-notifications`, utilisateur `deploy`, 50 s au plus). `manage.py notifications_tick` dans un conteneur éphémère de la version en service : fermeture des envois d'urgence d'interventions sorties du planning, alerte au bureau des envois sans réponse à l'échéance, envoi aux appareils. Passe aussi pendant une sauvegarde, une mise en ligne ou un retour arrière (ils supportent des écritures) ; seulement remise pendant la page de maintenance (`state/switch/maintenance`) : `RESULT notifications-tick skipped`. Version en service sans la commande (retour arrière avant le lot F2) : `RESULT notifications-tick absent`. Seule la ligne `RESULT notifications …` du conteneur est lue (des nombres) : `RESULT notifications-tick ok alerts=<n> pushed=<n> failed=<n>` ; sinon code 12 avec le seul code de sortie du conteneur. L'heure de la passe (faite, remise ou `absent`) est notée dans `state/notifications-tick` pour le motif `notifications` de `watch` ; jamais après un échec. Depuis le lot F5 (spec 011, D-273), la commande contrôle aussi les retards des chantiers après les urgences et écrit une seconde ligne, `RESULT worksites late=<n> pushed=<n> failed=<n>`, jamais lue par le script (la ligne des urgences est cherchée en partant de la fin). Code 0 : l'heure du contrôle des retards est notée aussi, dans `state/worksites-check` (de même pour `skipped` et `absent`). Code 3 avec la ligne des urgences : seules les urgences ont réussi (contrôle des retards ou envoi de ses notifications en échec) ; `RESULT notifications-tick ok alerts=<n> pushed=<n> failed=<n> late=failed`, code 0, journal `contrôle des retards en échec : code=3` ; `state/notifications-tick` est notée, `state/worksites-check` seulement s'il manque (pour que le motif `chantiers` parte aussi d'une panne dès le premier contrôle). Code 3 sans cette ligne, ou tout autre code : code 12 comme avant, rien n'est noté.

## `fildeau compose <arguments docker compose>`

Enveloppe de `docker compose` pour l'exploitation manuelle (projet, fichier et image en service fixés) ; refuse `down -v`, `down --volumes`, `rm -v` (aussi en options groupées, comme `rm -fsv`), `volume rm`, `volume prune` et tout `prune` (code 2), ainsi que toute option placée avant la sous-commande (`-p`, `-f`, `--env-file`, `--project-directory`, `--`... : elles changeraient de projet ou de réglages, spec 013) ; sans version en service, code 2. Les données sont des montages de l'hôte : même tapées directement, ces commandes ne les effacent pas.

## `deploy-entry` (commande forcée SSH de l'utilisateur `deploy`)

Entrée `authorized_keys` : `restrict,command="/srv/fildeau/bin/deploy-entry" <clé publique>` ; depuis la spec 013, une seconde entrée `restrict,command="/srv/fildeau/bin/deploy-entry --preprod" <autre clé>` envoie les mêmes commandes, plus `check`, à `fildeau --preprod` (une clé par instance, `bootstrap.sh deploy-key [--preprod]`). Lit `SSH_ORIGINAL_COMMAND` ; accepte uniquement `deploy sha256:<64 caractères hexadécimaux>`, la même suivie de ` --maintenance`, ou `rollback` ; lit sur l'entrée standard deux lignes, l'utilisateur puis le jeton de registre (jeton opaque : ASCII imprimable sans espace, 20 à 2048 caractères, les jetons d'installation GitHub `ghs_` faisant environ 520 caractères depuis octobre 2026 ; jamais en argument ; 4 Ko au plus ; rien pour `rollback`), puis `docker login --password-stdin` dans une configuration Docker temporaire supprimée à la fin (échec : code 4) ; appelle `fildeau` sans shell, avec un environnement fixe (chemin des programmes du système, `HOME`, `USER`, `LOGNAME`, `LANG=C.UTF-8`, la configuration Docker temporaire), jamais celui de la session SSH. `deploy-key` refuse, sans rien écrire, un fichier qui contient une autre ligne ou une ligne d'instance en double. Tout autre texte : refus, code 2, avec un motif fixe qui ne répète aucune valeur reçue, sur la sortie d'erreur (affiché par le bouton) et dans le journal (`journalctl -t deploy-entry`).

## Codes de sortie

| Code | Sens |
|---|---|
| 0 | Succès |
| 2 | Refus : environnement non reconnu, entrée invalide (digest, adresse, clé, région, bucket), volume Docker, lancement en root, Caddy sans aiguillage, page de maintenance posée, `--maintenance` pendant les heures de travail, version bloquée par une migration incompatible |
| 3 | Verrou déjà pris |
| 4 | Image introuvable |
| 5 | Répétition de la migration en échec |
| 6 | Sauvegarde en échec ou non vérifiée |
| 7 | Migration ou comparaison des empreintes en échec |
| 8 | Nouvelle version en mauvaise santé |
| 9 | Copie hors du serveur en échec ou mal configurée (la sauvegarde locale vérifiée reste) |
| 10 | Migration incompatible avec la version en service (ou image qui ne sait pas le dire) : déployer avec `--maintenance`, hors des heures de travail |
| 11 | Relève des bons en échec (`intake-fetch`), boîte refusée ou injoignable (`intake-setup`, rien d'enregistré), `config/intake.env` incomplet, ou arrêt non noté par l'application (`intake-off`) |
| 12 | Notifications : passe de la minute en échec (`notifications-tick`), clés non créées ou non lues par un nouveau conteneur (`push-setup`, rien n'est gardé) |
| 13 | Passage des entretiens périodiques en échec (`recurring-requests`, lot F14) |
| 14 | Contrôle en échec (spec 013) : parcours essentiels (`check` de la préproduction, `RESULT check failed step=<rôle>:<étape>`) ou contrôles d'un mode de la base encore en écart après 30 s (`db-mode`) |
| 15 | Effacement de la nuit en échec (`purge`, revue de sécurité du lot F12) : une application au moins ; la sauvegarde qui suit n'est pas empêchée |
| 16 | Relecture de nuit des factures dans bexio en échec (`bexio-sync`, lot F13) : plantage ou sortie sans ligne `RESULT` ; une panne de bexio n'en est pas une (`RESULT bexio-sync ok read=…`, code 0) |
| 17 | Erreur du système : disque plein, fichier illisible. Signal d'échec pour `backup` et `restore-test` ; pendant une bascule, version en service remise (D-875) |
| 143 | Arrêt demandé (SIGTERM) : version en service remise en marche |
