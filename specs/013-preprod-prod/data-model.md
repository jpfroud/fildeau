# Data Model: Préproduction et mise en production

Ce lot n'ajoute aucune table à l'application. Ses « données » sont des fichiers du serveur, des réglages, des rôles de la base et des réglages de GitHub.

## Instance

| Champ | Production | Préproduction |
|---|---|---|
| Racine | `/srv/fildeau` (`FILDEAU_ROOT`) | `/srv/fildeau-preprod` (`FILDEAU_PREPROD_ROOT`) |
| Option de `fildeau` | aucune | `--preprod` |
| Fichiers d'exploitation (`compose.yaml`, Caddyfile, `bin/`) | `/srv/fildeau/deploy`, `/srv/fildeau/bin` | les mêmes : une seule copie, celle de la production |
| Marque | `PROTECTED_DATA` | `FICTITIOUS_DATA` (et jamais `PROTECTED_DATA`) |
| Projet Compose | `fildeau` | `fildeau-preprod` |
| Volume temporaire | `fildeau_tmp` | `fildeau-preprod_tmp` |
| `FILDEAU_DATA_PROTECTED` (imposé par `fildeau`) | `1` | `0` |
| Ports de Caddy | `80`, `443`, `443/udp` | `127.0.0.1:8798`, `127.0.0.1:8799` |
| Site de Caddy (`FILDEAU_DOMAIN`) | le domaine du dev partagé | `:80` |
| Mode de la base (`FILDEAU_DB_MODE`) | `single` (jusqu'à l'accord de JP) | `protected` |
| Minuteries systemd | sauvegarde, test de restauration, relève, notifications, surveillance | aucune |
| Copie hors du serveur | oui | non (refusée) |
| Clé SSH de la CI | `deploy-entry` | `deploy-entry --preprod` |
| Environnement GitHub | `dev-partage` | `preprod` |

**Règles** :

- Une commande refuse d'agir (code 2) si l'option `--preprod` ne correspond pas à la marque, ou si les deux marques sont présentes.
- En préproduction, les commandes propres à la production sont refusées (code 2) : `offsite-setup`, `monitor-setup`, `watch`, `intake-*`, `push-setup`, `notifications-tick`, `restore-test` ; la liste est fermée : une commande non classée est refusée en préproduction, et un test exige que chaque commande soit classée.
- La production refuse `config/.env` s'il définit `FILDEAU_DATA_PROTECTED`.
- Verrou de l'hôte : `/srv/fildeau/state/host-lock`, pris en plus du verrou de l'instance par `deploy`, `rollback`, `reset`, `db-mode`, `check` et `restore-test`, chacune dans l'instance où elle est admise (FR-007).

## Réglages d'une instance (`config/.env`, lisible par `deploy` seulement)

| Clé | Production | Préproduction | Rôle |
|---|---|---|---|
| `FILDEAU_DOMAIN` | domaine (un ou plusieurs noms) | `:80` | site de Caddy ; hôtes admis par défaut ; jamais pris tel quel comme hôte du contrôle de santé |
| `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, `FILDEAU_APP_DB_PASSWORD` | tirés à l'installation | tirés à l'installation (autres valeurs) | secrets |
| `FILDEAU_ROOT` | absente (défaut) | `/srv/fildeau-preprod` | montages (aussi imposée par `fildeau`) |
| `COMPOSE_PROJECT_NAME` | absente (`name: fildeau` du fichier) | `fildeau-preprod` | projet d'un `docker compose` lancé à la main avec ce fichier ; `fildeau` impose de toute façon `--project-name` |
| `FILDEAU_HTTP_PUBLISH`, `FILDEAU_HTTPS_PUBLISH` | absentes | `127.0.0.1:8798`, `127.0.0.1:8799` | ports publiés |
| `FILDEAU_APP_MEM_LIMIT`, `FILDEAU_DB_MEM_LIMIT` | absentes (2g, 1g) | `768m`, `512m` | mémoire |
| `FILDEAU_ALLOWED_HOSTS` | absente | `localhost` | hôtes admis par Django |
| `FILDEAU_CSRF_TRUSTED_ORIGINS` | absente (puis explicite au passage au domaine du client) | vide | origines de confiance |
| `FILDEAU_DB_MODE` | absente (`single`) | `protected` | mode de la base |
| `FILDEAU_DB_RUNTIME_USER`, `FILDEAU_DB_RUNTIME_PASSWORD` | absentes en `single` | `fildeau_runtime`, tiré à l'installation (ASCII imprimable, sans espace) | rôle de l'application ; la base n'en reçoit que l'empreinte SCRAM |

**Cohérence**, vérifiée par `fildeau` avant toute action :

- en production, `COMPOSE_PROJECT_NAME` est absente ; en préproduction, elle vaut `fildeau-preprod` ;
- en `single`, les clés `FILDEAU_DB_RUNTIME_*` sont absentes ;
- en `runtime` ou `protected`, elles sont présentes, et l'utilisateur est `fildeau_runtime`.

## Secrets des comptes fictifs (`config/demo.env`, préproduction seulement)

| Clé | Contenu |
|---|---|
| `FILDEAU_DEMO_PASSWORD` | mot de passe commun des comptes `*.demo` |
| `FILDEAU_DEMO_TOTP_DIRECTION`, `FILDEAU_DEMO_TOTP_BUREAU` | secrets (base 32) des codes à usage unique de `direction.demo` et `bureau.demo` |

Ces secrets sont tirés par `bootstrap.sh preprod`, jamais régénérés s'ils existent, et lisibles par `deploy` seulement. Ils passent par leur nom aux conteneurs jetables de `reset` et de `check`. Le résumé public du run n'en contient aucun.

## Rôles de la base

| Rôle | `single` | `runtime` | `protected` |
|---|---|---|---|
| `fildeau_app` (propriétaire) | application et migrations | migrations et empreintes de la base (D-320), déploiement | migrations et empreintes de la base (D-320), déploiement |
| `fildeau_runtime` | absent | application : `SELECT`, `INSERT`, `UPDATE`, `DELETE` sur les tables, usage des séquences, droits par défaut pour les tables à venir | idem, sans `UPDATE`, `DELETE` ni `TRUNCATE` sur `core_auditentry` |
| Déclencheurs `fildeau_journal_no_update`, `fildeau_journal_no_truncate` | absents | absents | présents : refusent `UPDATE`, `DELETE` et `TRUNCATE` du journal à tous |

**Passages** (`fildeau db-mode`, un temps à la fois, sauvegarde vérifiée d'abord) :

| Passage | Effet sur la base | Effet sur l'application |
|---|---|---|
| `single` → `runtime` | rôle `fildeau_runtime` créé, droits posés | identifiants changés dans `config/.env`, puis remplacement progressif |
| `runtime` → `protected` | `REVOKE`, puis déclencheurs | aucun redémarrage |
| `protected` → `runtime` | déclencheurs retirés, droits rendus | aucun redémarrage |
| `runtime` → `single` | aucun (le rôle reste, sans connexion) | identifiants retirés de `config/.env`, puis remplacement progressif |

Tout autre passage est refusé, comme le passage vers le mode actuel. Si une étape échoue après la réécriture de `config/.env`, l'ancien fichier est remis en place, puis l'application remise (entre `single` et `runtime`) ou le SQL du mode précédent rejoué (entre `runtime` et `protected`) : le mode écrit suit toujours l'application en service (contracts/ops-preprod.md, `db-mode` : contrôles).

## Route d'une mise en ligne (`deploy.yml`)

| Déclenchement | Action | `target` | `PREPROD_ENABLED` | Étapes |
|---|---|---|---|---|
| automatique (CI de `main`) | `deploy` | `production` | absent ou faux | production (aujourd'hui) |
| automatique | `deploy` | `production` | `true` | préproduction (`deploy`, `check`), puis production |
| bouton | `deploy`, `deploy-maintenance` | `production` | `true` | préproduction, puis production |
| bouton | `deploy`, `deploy-maintenance` | `production` | absent ou faux | production |
| bouton | `rollback` | `production` | indifférent | production |
| bouton | `deploy`, `deploy-maintenance`, `rollback` | `preprod` | `true` | préproduction seule |
| bouton | toute action | `preprod` | absent ou faux | refus, rien n'est envoyé |
| tout déclenchement | toute action | toute cible | autre valeur que `true`, `false` ou vide | refus, rien n'est envoyé |

**Sorties du job de préproduction** :

- `digest` : l'image déployée ;
- `passed` : `true` seulement si les lignes `RESULT` du déploiement (ou du retour arrière) et des parcours sont `ok`.

La production exige `passed=true` et le même digest dès que la route passe par la préproduction.

## Ligne `RESULT` des parcours

- `RESULT check ok steps=<n> durations=check=<s>`
- `RESULT check failed step=<rôle>:<étape> status=<code HTTP ou motif court> durations=…`
- `RESULT check failed step=comptes durations=…` : un compte n'est pas fictif.

Ces lignes sont écrites par `fildeau` seulement, d'après la dernière ligne de `essential_journeys` (`ok <rôle>:<étape>` ou `failed <rôle>:<étape> status=<code>`), lue avec des motifs stricts sur la ligne entière (`ok [a-z]+:[a-z]+`, `failed [a-z]+:[a-z]+ status=([0-9]{3}|[a-z]+)`). Les noms d'étapes (`comptes`, `connexion`, `code`, `accueil`, `menu`, `ressources`, `ecriture`, `relecture`, `refus`, `deconnexion`) appartiennent à la commande des parcours : `fildeau` n'en tient aucune liste, et une sortie inattendue donne `step=inconnue`. Jamais de contenu de page.
