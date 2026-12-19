# Contrat : préproduction, porte SSH, workflow et parcours

Complète `specs/001-v1-intervention-complete/contracts/ops.md`, qui reste la référence des commandes existantes. Ses règles s'appliquent à la préproduction telles quelles, sauf indication contraire ici. Ce sont les règles d'utilisateur (`deploy`, jamais root), de verrou, de sauvegarde vérifiée d'abord, des lignes `RESULT` et des refus de Compose (`down -v`, `volume rm`, `prune`).

## Commande `fildeau`

```text
fildeau [--preprod] <commande> [options]
```

**Choix de l'instance** :

- Sans `--preprod` : la racine vient de `FILDEAU_ROOT` (par défaut `/srv/fildeau`), et la marque `PROTECTED_DATA` est exigée.
- Avec `--preprod` : la racine vient de `FILDEAU_PREPROD_ROOT` (par défaut `/srv/fildeau-preprod`). La marque `FICTITIOUS_DATA` est exigée, et `PROTECTED_DATA` interdite.
- Marque absente, contraire ou double : refus avant toute action. On obtient `RESULT <commande> failed step=environment`, code 2.
- Même refus si `COMPOSE_PROJECT_NAME` ne suit pas l'instance : absente en production, `fildeau-preprod` en préproduction (revue, R11).

| Commande | Production | Préproduction | Ligne de réussite |
|---|---|---|---|
| `deploy sha256:<64 hex> [--maintenance]` | comme aujourd'hui | idem ; `--maintenance` à toute heure ; `fictitious_check` avant la sauvegarde (version en service) | `RESULT deploy ok <digest> backup=<snapshot> durations=…` |
| `rollback` | comme aujourd'hui | idem | `RESULT rollback ok <digest> backup=<snapshot> durations=…` |
| `backup [--tag]` | comme aujourd'hui | sauvegarde locale seulement (aucune copie hors du serveur) | `RESULT backup ok <snapshot> offsite=none` |
| `check` | refusé (code 2) | parcours essentiels (version en service) | `RESULT check ok steps=<n> durations=check=<s>` |
| `reset` | refusé (code 2) | base recréée, migrée, rôles posés, données fictives, application redémarrée | `RESULT reset ok accounts=<n> durations=…` |
| `db-mode <single\|runtime\|protected>` | admis (accord de JP, runbook) | admis | `RESULT db-mode ok mode=<mode> backup=<snapshot> durations=…` |
| `compose …` | comme aujourd'hui | idem (projet `fildeau-preprod`) | code de Compose ; sans version en service, dans les deux instances : `stop`, `ps` et `logs` seulement, le reste refusé (code 2, D-320) |
| `offsite-setup`, `monitor-setup`, `watch`, `intake-setup`, `intake-fetch`, `intake-off`, `push-setup`, `notifications-tick`, `restore-test` | comme aujourd'hui | refusés (code 2) ; toute commande non classée l'est aussi (liste fermée, testée) | — |

La restauration depuis la copie hors du serveur n'est pas une commande de `fildeau` (procédure du runbook) : en préproduction, elle n'a rien à lire, puisque `offsite-setup` y est refusé et qu'aucun `config/offsite.env` n'existe.

**Codes de sortie** : ceux de `ops.md`, plus `CHECK_FAILED = 14` (13 est le passage des entretiens du lot F14), pour un parcours en échec ou une commande des parcours absente de l'image.

**Échecs** :

- `RESULT check failed step=<rôle>:<étape> status=<code> durations=…` ;
- `RESULT check failed step=comptes durations=…` : un compte n'est pas fictif, code 2.

Seule la commande `fildeau` écrit ces lignes `RESULT`. Elle lit la dernière ligne des parcours (`failed <rôle>:<étape> status=<code>`) avec un motif strict sur la ligne entière (`failed [a-z]+:[a-z]+ status=([0-9]{3}|[a-z]+)`) ; toute autre sortie donne `step=inconnue`.

**Verrous** : en plus du verrou de l'instance, `deploy`, `rollback`, `reset`, `db-mode`, `check` et `restore-test`, chacune dans l'instance où elle est admise, prennent le verrou de l'hôte (`/srv/fildeau/state/host-lock`), d'abord. S'il est pris, la commande échoue avec le code 3, comme pour le verrou de l'instance ; le détenteur (`<instance> <commande> depuis <jj.mm hh:mm>`) est écrit dans le fichier pendant l'opération et repris au journal dans le motif du refus, jamais dans la ligne `RESULT`. Seule exception, `restore-test` (minuterie de la nuit, revue de sécurité du lot T4) : elle attend chaque verrou au plus 30 minutes (essai toutes les 30 secondes), puis échoue avec le code 3 et alerte (`/fail`), comme ses autres échecs.

**Réglages et conteneurs contrôlés avant toute action** (revue de sécurité du lot T4, `step=environment`, code 2) : en préproduction, `FILDEAU_HTTP_PUBLISH` et `FILDEAU_HTTPS_PUBLISH` valent `127.0.0.1:<port>` ; dans les deux instances, chaque montage de l'hôte des conteneurs du projet a sa source dans la racine de l'instance ou dans les fichiers d'exploitation (`deploy/`), sinon refus (conteneur d'une autre instance). `fildeau compose` refuse toute option placée avant la sous-commande (`-p`, `-f`, `--env-file`, `--project-directory`, `--`...).

**Contrôle de santé** : `/healthz` est appelé depuis le conteneur avec le premier nom de son propre `DJANGO_ALLOWED_HOSTS` (préproduction : `localhost`).

### `deploy` en préproduction : ordre

Les étapes sont `pull`, `services`, `fictitious`, `backup`, `rehearsal`, `migrate`, `roles`, `switch` :

- `fictitious` est sautée au premier déploiement, car aucune version n'est en service ;
- `roles` n'a lieu qu'en mode `runtime` ou `protected` ; en échec, code 7 (`RESULT deploy failed step=roles`), la version en service reste (T011, proposé (agent), à valider au premier usage) ;
- les empreintes de la vraie base (sauvegarde, et après `migrate` en maintenance) se connectent en propriétaire des tables en `runtime` et `protected`, identifiants passés par leur nom : un premier déploiement sur une base neuve n'attend pas le rôle d'exécution, que l'étape `roles` crée (D-320).

En production, les étapes restent celles d'aujourd'hui, avec `roles` après `migrate` seulement en mode `runtime` ou `protected`.

### `reset` : garde-fous

`reset` agit seulement si :

- l'option `--preprod` est donnée ;
- la marque `FICTITIOUS_DATA` est présente, sans `PROTECTED_DATA` ;
- le projet est `fildeau-preprod` ;
- une version est en service.

Ce qu'elle fait :

1. Prendre le verrou.
2. Arrêter `app` et `app-next`.
3. En `postgres`, dans le conteneur `db` du projet : `DROP DATABASE IF EXISTS fildeau WITH (FORCE)`, puis `CREATE DATABASE fildeau OWNER fildeau_app` et `REVOKE ALL ON DATABASE fildeau FROM PUBLIC`, comme `deploy/db-init/10-app-role.sh` (`IF EXISTS` : un `reset` interrompu entre les deux se relance ; T016, proposé (agent), à valider au premier usage).
4. `migrate` avec les identifiants du propriétaire.
5. Poser les rôles.
6. `seed_demo`, avec le mot de passe et les secrets des codes de `config/demo.env`, puis `seed_demo_staff`, `seed_demo_planning` et `seed_demo_worksites` (liste comparée par un test aux commandes `seed_demo*` de `apps/`).
7. Démarrer `app` et attendre qu'elle soit saine.

Les fichiers joints fictifs restent : ce sont des données fictives sans ligne en base.

Échec en cours de route : `RESULT reset failed step=<étape>`, et la préproduction reste arrêtée. Rien n'est perdu (données fictives seulement) ; les parcours suivants échouent, donc la production attend. Reprise : relancer `reset`, qui repart de l'étape 1.

### `db-mode` : contrôles

- Préalables : le verrou, une version en service et une sauvegarde vérifiée. Le passage demandé doit être voisin du mode actuel (`single` ↔ `runtime` ↔ `protected`).
- `runtime` : `fildeau_runtime` doit avoir au moins une connexion après le remplacement progressif, et `fildeau_app` aucune connexion venant de l'application.
- `protected` : `SET ROLE fildeau_runtime; UPDATE core_auditentry SET at = at WHERE false;` doit être refusé (droit). Les deux déclencheurs doivent être présents et actifs (`pg_trigger`).
- Retour : le même contrôle, inversé.
- Échec après la réécriture de `config/.env` : l'ancien fichier est remis (remplacement atomique), puis l'application remise par un remplacement progressif si ses identifiants avaient changé (entre `single` et `runtime`), sinon le SQL du mode précédent rejoué (entre `runtime` et `protected`) ; le rôle posé par `single` → `runtime` reste, sans connexion, comme après `runtime` → `single`. Puis `RESULT db-mode failed step=<étape>` : étapes `backup`, `roles`, `settings`, `switch` (entre `single` et `runtime`) et `controls`, contrôles repris pendant 30 s, code 14 s'ils restent en écart, sortie de psql jamais recopiée (T037, proposé (agent), à valider au premier usage).

## Porte SSH `deploy-entry`

| Ligne `authorized_keys` | Commandes admises (`SSH_ORIGINAL_COMMAND`) | Appel |
|---|---|---|
| `restrict,command="/srv/fildeau/bin/deploy-entry" <clé de la production>` | `deploy sha256:<64 hex>`, `deploy sha256:<64 hex> --maintenance`, `rollback` | `fildeau <commande>` |
| `restrict,command="/srv/fildeau/bin/deploy-entry --preprod" <clé de la préproduction>` | les mêmes, plus `check` | `fildeau --preprod <commande>` |

Tout le reste est refusé (code 2), avec le motif `refusé : …` dans le journal du serveur. Les identifiants du registre arrivent sur l'entrée standard pour `deploy` et `rollback`, comme aujourd'hui (`deploy.yml` les envoie pour chaque action) ; `check` n'en reçoit pas, l'image en service étant déjà sur le serveur. La porte n'accepte aucune autre option que `--preprod`.

`bootstrap.sh deploy-key [--preprod] '<clé publique ed25519>'` écrit la ligne de l'instance visée. La ligne de l'autre instance est gardée.

## Workflow `deploy.yml`

**Entrées du bouton** :

- `action` (`deploy`, `deploy-maintenance`, `rollback`) et `commit` : comme aujourd'hui ;
- `target` (`production`, `preprod`, défaut `production`) : nouveau.

**Variable du dépôt** : `PREPROD_ENABLED`. La valeur `true` active la préproduction ; absente, vide ou `false` : non activée ; toute autre valeur (`TRUE`, `1`, espace en trop...) : refus, rien n'est fait, même pour une mise en ligne automatique (revue de sécurité du lot T4 : une faute de frappe ne fait pas passer une version en production sans ses essais).

| Job | Environnement | Secrets | Concurrence | Part si |
|---|---|---|---|---|
| `route` | aucun | aucun | aucune | toujours (bouton sur `main`, ou CI réussie d'un push vers `main`) |
| `preprod` | `preprod` (réservé à `main`) | `DEPLOY_HOST`, `DEPLOY_KNOWN_HOSTS`, `DEPLOY_SSH_KEY` (clé de la préproduction) ; `DEPLOY_DOMAIN` facultatif, comme la production | `deploy-dev-partage` | la route le demande |
| `deploy` (production) | `dev-partage` | comme aujourd'hui | `deploy-dev-partage` | la route le demande, et la préproduction n'est pas sur la route ou a réussi (`passed=true`) |
| `tag` | aucun | jeton du dépôt | `deploy-dev-partage-tag` | comme aujourd'hui (après la production) |

Les deux jobs lancent le même script de plan, `scripts/deploy_plan.sh` : commit sur `main`, `CI Success`, `main` avancé, version de la production par la sonde publique. En automatique, une version déjà en production donne « Rien à faire » dès le job `preprod`, sans rien toucher (revue, R3, R7).

**Résumé du run** :

- une section « Préproduction », avec le commit, la ligne `RESULT` du serveur et la ligne `RESULT check` ;
- la section de la production, telle qu'aujourd'hui (ligne `RESULT`, sonde, contrôles) ;
- une ligne « Préproduction : non activée » quand la variable est absente ;
- un refus, un « Rien à faire » ou un échec : une ligne en clair avec l'étape et le motif, comme aujourd'hui ; quand la préproduction échoue, la production est dite « non essayée ».

Ni hôte, ni adresse, ni secret.

**Refus du job `route`**, sans rien envoyer : `target=preprod` avec la préproduction non activée ; action inconnue.

**Refus du job de production** : un digest différent de celui que la préproduction a essayé. Les étapes « image » et « serveur » du job `preprod` sont celles de la production, recopiées à l'identique, ce qu'un test vérifie : seuls les secrets de l'environnement `preprod` (sa clé, donc sa commande forcée) changent, et la production reste telle quelle jusqu'à la bascule (contrat R9 (d)).

## Commande `manage.py essential_journeys`

```text
python manage.py essential_journeys --base-url <url> [--host <hôte>]
```

- **Environnement** : `FILDEAU_DEMO_PASSWORD`, `FILDEAU_DEMO_TOTP_DIRECTION` et `FILDEAU_DEMO_TOTP_BUREAU`.
- **Refus** (code 2, sans requête HTTP) :
  - `FILDEAU_DATA_PROTECTED` vaut 1 ;
  - un compte ne se termine pas par `.demo` ;
  - une variable manque.
- **Sortie standard** : une ligne par étape réussie, au format `ok <rôle>:<étape>` ; au premier échec, une dernière ligne `failed <rôle>:<étape> status=<code>`, le code de la réponse HTTP ou un motif court : `refuse` (formulaire réaffiché : mot de passe, code ou demande refusés), `absent` (page, formulaire, jeton, lien ou demande attendus absents, aucun code demandé compris), `injoignable` (aucune réponse), `redirections` (trop de redirections, ou hors du site) (T021, proposé (agent), à valider au premier usage). Jamais de ligne `RESULT` : `fildeau` l'écrit (revue, R6).
- **Connexion** : un seul envoi par mot de passe et par code ; le premier code est saisi au début d'une nouvelle période de 30 s ; arrêt au premier refus, jamais de nouvel essai (revue, R8).
- **Liens** : les `<a href>` de même origine de tous les `<nav>` de l'accueil (menu, barre du haut, onglets du téléphone et ceux de la page : un menu renommé n'échappe pas au contrôle), chacun une seule fois, sans `tel:`, `mailto:`, ancre ni chemin de déconnexion, au moins un (sinon `absent`) ; feuilles de style et scripts des pages visitées, chacun une seule fois par rôle ; déconnexion par le formulaire (POST).
- **Code** : 0 si tout passe, 14 au premier échec (comme `fildeau check`).

Rien d'autre n'est imprimé : ni contenu de page, ni identifiant, ni adresse, ni chemin ; seulement le rôle, l'étape et le code.

## Commande `manage.py fictitious_check`

- Refus si `FILDEAU_DATA_PROTECTED` vaut 1 (code 2).
- Sinon, compte les comptes dont le nom ne se termine pas par `.demo`. Code 0 s'il n'y en a aucun ; code 2 sinon, avec seulement leur nombre.
