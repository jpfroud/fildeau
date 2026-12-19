# Research: Préproduction et mise en production (lot T4)

Choix techniques du lot, faits sans attendre (consigne de JP du 18.12.2026). Chacun est repris dans une décision proposée, de D-240 à D-249 (`docs/project/decisions.md`). Les essais ont été faits le 19.12.2026 sur le Docker du poste (Docker 29.9, Compose 5.6), avec des valeurs fictives.

## R1. Une seconde instance sur le même serveur

- **Decision** : la préproduction est un second projet Compose, `fildeau-preprod`, avec sa racine `/srv/fildeau-preprod`. Elle a sa propre base (un second conteneur PostgreSQL, son dossier de données), ses fichiers, son dépôt restic local, ses secrets, son aiguillage et ses réseaux, que Compose préfixe par le nom du projet. Elle utilise la même commande `fildeau`, avec l'option `--preprod`.
- **Rationale** : D-116 (même serveur, aucun coût, aucun domaine) ; même procédure que la production, donc la préproduction essaie aussi la sauvegarde, la répétition, la migration et le remplacement progressif. `compose.yaml` ne fixe aucun `container_name` : deux projets coexistent sans conflit de noms.
- **Alternatives** : une base de préproduction dans le PostgreSQL de la production (rôles et sauvegardes mêlés, un `DROP` de la remise à neuf à côté des données réelles) ; un second serveur (coût, D-116) ; une préproduction éphémère recréée à chaque fusion (les migrations ne seraient jamais essayées sur des données existantes, clarification 2).

## R2. Un seul `compose.yaml`, valeurs par défaut de la production

- **Decision** : les valeurs propres à l'instance deviennent des variables d'interpolation avec la valeur d'aujourd'hui par défaut :
  - `${FILDEAU_ROOT:-/srv/fildeau}` pour les montages et le fichier `push.env` (`env_file`), pour que la préproduction ne lise aucun fichier de la production ;
  - `${FILDEAU_HTTP_PUBLISH:-80}` et `${FILDEAU_HTTPS_PUBLISH:-443}` pour les ports ;
  - `${FILDEAU_APP_MEM_LIMIT:-2g}` et `${FILDEAU_DB_MEM_LIMIT:-1g}` pour la mémoire ;
  - `${FILDEAU_DATA_PROTECTED:-1}` pour la protection des données ;
  - `${FILDEAU_DB_RUNTIME_USER:-fildeau_app}` et `${FILDEAU_DB_RUNTIME_PASSWORD:-${FILDEAU_APP_DB_PASSWORD:?}}` pour le rôle d'exécution de la base ;
  - `${FILDEAU_ALLOWED_HOSTS:-${FILDEAU_DOMAIN:?}}` pour les hôtes admis ;
  - `${FILDEAU_CSRF_TRUSTED_ORIGINS-https://${FILDEAU_DOMAIN:?}}` pour les origines de confiance. Sans deux-points, une valeur vide reste vide.
- **Essai** : `docker compose config --hash '*'`, avec un `config/.env` fictif de la production :
  - fichier actuel : `app 54c458b6…`, `caddy 9d2d65e6…`, `db b00fd5f0…` ;
  - fichier paramétré : les mêmes trois empreintes.

  Compose ne voit donc aucun changement : ni recréation, ni écart entre le fichier et les conteneurs en service. Avec les valeurs de la préproduction, les montages vont sous `/srv/fildeau-preprod`, les ports sur `127.0.0.1`, et le rôle de l'application est `fildeau_runtime`.
- **Garde-fou durable** : un test (`tests/ops/test_compose_contract.py`) résout le fichier avec les valeurs de la production et compare `db` et `caddy` à leur configuration d'aujourd'hui. Toute modification future de ces deux services échoue en CI avec ce motif : recréation hors des heures de travail (D-071). Avant et après l'étape `files`, la session principale compare aussi les empreintes sur le serveur.
- **Alternatives** :
  - Un `compose.preprod.yaml` en surcharge : les listes (`ports`, `env_file`) s'y additionnent. La préproduction lirait le `push.env` de la production, et publier 80 et 443 en double est impossible. Remplacer une liste demande `!override`, absent de certaines versions 2.24.
  - Un fichier séparé : écarts inévitables avec la production.

## R3. Caddy de la préproduction : site `:80`, interface locale

- **Decision** : `FILDEAU_DOMAIN=:80` dans le `config/.env` de la préproduction, et le Caddyfile de la production sans aucun changement. Ports `127.0.0.1:8798` (HTTP) et `127.0.0.1:8799` (443, inutilisé). Django reçoit `DJANGO_ALLOWED_HOSTS=localhost` par `FILDEAU_ALLOWED_HOSTS`, et une liste vide d'origines de confiance : la vérification de l'origine passe, puisque l'origine est celle de la page.
- **Essai** : l'image épinglée de Caddy (`caddy:2.11.9-alpine@sha256:003a9780…`), le Caddyfile du dépôt et une fausse application. Résultats :
  - Caddy écrit « server is listening only on the HTTP port, so no automatic HTTPS will be applied » ;
  - `GET /` avec l'hôte `localhost:8798` donne 200, l'hôte est transmis tel quel, avec `X-Forwarded-Proto: http` ;
  - avec `state/switch/maintenance`, la réponse est 503 (page de maintenance).
- **Cookies** : `SESSION_COOKIE_SECURE` et `CSRF_COOKIE_SECURE` restent vrais (`DEBUG` faux). Chromium et Firefox acceptent les cookies sécurisés sur http://localhost (contexte sûr), à vérifier à l'installation (spec, hypothèses). Le client des parcours gère ses cookies lui-même : `http.cookiejar` n'enverrait pas un cookie sécurisé sur HTTP. Pas d'en-tête HSTS : Django ne l'envoie que sur une requête sécurisée.
- **Exposition** : un port publié sur `127.0.0.1` n'est pas joignable depuis Internet. Docker 28 durcit aussi le réseau des conteneurs par des règles `iptables` (table `raw`) : selon un fil du forum des développeurs NVIDIA, qui cite l'option de retrait `DOCKER_INSECURE_NO_IPTABLES_RAW=1`, ces règles empêchent les machines du même réseau local d'atteindre un port publié sur `127.0.0.1`. Ce n'est pas une documentation officielle (lu le 19.12.2026) :
  - billet de Docker : https://www.docker.com/blog/docker-engine-28-hardening-container-networking-by-default/ ;
  - notes de version : https://docs.docker.com/engine/release-notes/28/ ;
  - fil du forum : https://forums.developer.nvidia.com/t/problems-with-docker-version-28-0-1-on-jetson-orin-nx/325541/26.

  Le cas de `127.0.0.1` n'est pas confirmé par une source officielle de Docker. À l'installation, la version du serveur est relevée et doit être 28 ou plus, et l'absence de l'option de retrait est vérifiée (TM-043). Si la version est plus ancienne, la préproduction n'est pas installée : Docker est d'abord mis à jour, hors des heures de travail (étape du serveur).
- **Alternatives** :
  - Domaine et certificat publics : coût, exposition, D-116.
  - Accès par le port 80 public sous un autre nom : préproduction ouverte sur Internet.
  - `localhost:80` comme site : aucun gain sur `:80`, qui sert déjà tout hôte (essai ci-dessus). Django, lui, admet `localhost:8798` dès que `localhost` est dans ses hôtes admis, mais refuse l'hôte `:80` (essai du 19.12.2026, Django 5.2.20) : le contrôle de santé de `fildeau` prend donc le premier hôte admis par l'application (revue, R2).

## R4. Workflow : route, préproduction, production

- **Decision** : un job `route`, sans environnement ni secret, décide des étapes d'après les entrées et `vars.PREPROD_ENABLED`. Puis viennent `preprod` (environnement `preprod`) et `deploy` (la production, environnement `dev-partage`). Les deux jobs partagent le groupe de concurrence `deploy-dev-partage`, et chacun refait ses contrôles au moment où il part :
  - commit sur `main` et `CI Success` vert ;
  - en automatique, « Rien à faire » si `main` a avancé ;
  - en automatique, « Rien à faire » si la version est déjà en service en production : le job de la préproduction lit lui aussi la version de la production, par la sonde publique, avant de rien toucher (revue, R3).

  Ces contrôles sont un seul script, `scripts/deploy_plan.sh`, appelé par les deux jobs (revue, R7).

  La production part seulement si la route ne passe pas par la préproduction, ou si celle-ci a réussi (`passed=true` : déploiement et parcours `ok`), et avec le même digest.
- **Rationale** :
  - Approbation possible sur la seule production (FR-024) : il faut deux jobs et deux environnements.
  - Le refus « préproduction non activée » doit arriver sans créer d'environnement : GitHub crée un environnement absent au premier job qui le nomme, sans règle.
  - Entrelacement de deux runs : le premier job d'un run plus récent peut passer avant le second job d'un run plus ancien, et la file de GitHub peut annuler un job en attente. Chaque job relit `main` en partant, donc jamais une version plus ancienne par-dessus une plus récente. La plus récente passe par les deux étapes.
  - La production d'un run plus ancien, en attente, se termine par « Rien à faire », ou bien elle est annulée.
- **Alternatives** :
  - Un seul job pour les deux étapes : pas d'approbation possible sur la seule production.
  - Un workflow à part pour la préproduction, avec `workflow_run` en chaîne : deux déclenchements à garder cohérents, preuves dispersées.

## R5. Parcours essentiels : commande de l'image, HTTP réel par Caddy

- **Decision** : `manage.py essential_journeys --base-url http://caddy --host localhost`, livrée dans l'image et lancée par `fildeau --preprod check` dans un conteneur jetable de la version en service, sur les réseaux de la préproduction.
  - Client : `urllib` avec cookies gérés à la main ; redirections suivies une à une, pour garder les cookies de chaque réponse ; jeton CSRF lu dans le formulaire.
  - Code à usage unique calculé avec la bibliothèque déjà utilisée par l'application (pyotp, compteur RFC 6238 calculé par le client), sans importer `apps.accounts`.
  - Liens : tous les `<a href>` des éléments `<nav>` de l'accueil (`site-nav`, barre du haut, barre du téléphone, et ceux de la page), même origine, sans `tel:`, `mailto:`, ancre ni chemin de déconnexion. Feuilles de style et scripts des pages visitées, chacun une seule fois par rôle.
  - Écriture : une demande fictive créée par le Bureau, puis sa page relue.
  - Refus : le suivi des interventions par le Technicien (403).
  - Sortie : une ligne `ok <rôle>:<étape>` par étape réussie, puis `failed <rôle>:<étape> status=<code>` au premier échec ; des noms d'étapes et des codes seulement. La ligne `RESULT check` est écrite par `fildeau` (revue, R6).
- **Rationale** :
  - La commande change avec le code, et un test CI la lance contre `live_server`. Un lot qui change le formulaire de demande ou le menu la met à jour dans la même PR.
  - Elle passe par Caddy, les cookies, la sécurité de Django, les fichiers statiques et le rôle d'exécution de la base.
  - Un écran ajouté au menu est essayé sans changer les parcours (FR-014). Le menu est dans `<nav id="site-nav" aria-label="Navigation principale">` (`apps/core/templates/base.html`).
- **Alternatives** :
  - Les E2E Playwright sur le serveur : navigateur et image lourde sur un VPS de 8 Go (`docs/adr/0004-deploiement-sans-interruption.md`, ligne 33). Ce sont les scénarios du lot R, depuis un poste, par le tunnel.
  - Un script de la bibliothèque standard dans `deploy/bin/` : il ne suivrait pas les versions de l'application, et son installation passerait par l'étape `files`.
  - Le client de test de Django : il ne passerait ni par Caddy ni par la configuration du serveur.

## R6. Rôles de la base en deux temps

- **Decision** :
  - Propriétaire : `fildeau_app`, comme aujourd'hui (migrations, commande de déploiement).
  - Exécution : `fildeau_runtime` (`LOGIN`, sans autre attribut), avec `SELECT`, `INSERT`, `UPDATE` et `DELETE` sur les tables et l'usage des séquences, plus les droits par défaut `FOR ROLE fildeau_app` pour les tables à venir.
  - En `protected` : `REVOKE UPDATE, DELETE, TRUNCATE ON core_auditentry` pour `fildeau_runtime`, et deux déclencheurs, `BEFORE UPDATE OR DELETE … FOR EACH ROW` et `BEFORE TRUNCATE … FOR EACH STATEMENT`, qui refusent à tous.
  - Le SQL est produit par `fildeau.py`, rejoué sans effet après chaque migration, et envoyé à `psql` dans le conteneur de la base. Le mot de passe n'y va qu'en empreinte SCRAM (`FILDEAU_DB_RUNTIME_VERIFIER`, calculée par `fildeau.py` d'après `config/.env`, nouveau sel à chaque passage), lue par `\getenv`, jamais en argument, ni dans un fichier, ni en clair dans le SQL ou les journaux de PostgreSQL (affiné à l'implémentation, T010, proposé (agent), à valider au premier usage).
- **Rationale** :
  - D-070 et EXC-01 : un rôle d'exécution qui n'est pas propriétaire ne peut ni modifier le journal, ni retirer les déclencheurs, ni se redonner des droits.
  - Pas de déclencheur dans une migration de Django : `flush` et les tests transactionnels vident les tables par `TRUNCATE`, que le déclencheur refuserait.
  - Aucun changement de propriétaire des tables : le premier temps ne fait qu'ajouter un rôle.
  - La purge de nuit n'efface rien du journal (`purge_expired.py`). `AuditEntry.actor` est `PROTECT` : aucune cascade n'y efface ni n'y modifie de ligne.
  - La répétition tourne sur une copie restaurée en `postgres`, avec les déclencheurs, qui refuseraient une migration qui modifie le journal.
- **Essai prévu** : SQL appliqué sur PostgreSQL 18 réel, dans un test (`tests/ops`), avec des rôles et une base tirés au hasard :
  - `INSERT` admis pour le rôle d'exécution ;
  - `UPDATE`, `DELETE` et `TRUNCATE` refusés ;
  - déclencheurs refusant le propriétaire ;
  - SQL rejoué sans effet ;
  - retour au premier temps.
- **Alternatives** :
  - Changer le propriétaire de toutes les tables : migration lourde de la base réelle.
  - Le seul déclencheur, sans rôle séparé : le propriétaire peut le retirer.
  - Une extension d'audit : une dépendance de plus.

## R7. Seconde clé SSH, limitée à la préproduction

- **Decision** : la ligne `authorized_keys` de la seconde clé est `restrict,command="/srv/fildeau/bin/deploy-entry --preprod" ssh-ed25519 …`. `bootstrap.sh deploy-key [--preprod] '<clé>'` remplace seulement la ligne de l'instance visée. La clé privée est générée sur le poste de JP par la session principale, et ne va que dans l'environnement GitHub `preprod`.
- **Rationale** : la clé de la préproduction ne peut pas toucher la production (TM-042, FR-024). GitHub ne rend jamais un secret : copier la clé de la production serait impossible, de toute façon.
- **Alternatives** : une seule clé, avec des verbes `preprod-*` (contournement d'une approbation possible).

## R8. Marques et intention

- **Decision** : `PROTECTED_DATA`, comme aujourd'hui, dans la racine de la production, et `FICTITIOUS_DATA` dans celle de la préproduction. `fildeau` exige que l'option `--preprod` corresponde à la marque. Il impose `FILDEAU_DATA_PROTECTED` d'après elle (1 ou 0). Le contrôle `fictitious_check` compte les comptes qui ne se terminent pas par `.demo` : `seed_demo`, `seed_demo_planning` et `seed_demo_staff` n'en créent pas d'autres.
- **Rationale** : deux protections indépendantes contre la confusion d'instance (TM-041) : la marque du disque, et l'intention de l'appelant. Le comptage repère une copie de la production (TM-040), sans rien écrire dans la base réelle.
- **Alternatives** : une marque dans la base (écriture dans la base réelle, et une copie de la production l'emporterait avec elle) ; le seul nom du dossier (implicite).

## R9. Mémoire

- **Decision** : préproduction avec l'application à 768 Mo et la base à 512 Mo. Calcul de FR-007 : la production en plein remplacement tient 2 Go + 2 Go + 1 Go de limites (`deploy/compose.yaml`), et la préproduction au repos 768 Mo + 512 Mo. Les deux Caddy n'ont pas de limite : en ajouter une à celui de la production le recréerait. On arrive à 6,25 Go de limites sur 8 Go (`docs/adr/0004-deploiement-sans-interruption.md`, ligne 33). La mémoire réelle est relevée à l'installation.
- **Alternatives** : moins de processus gunicorn en préproduction (la commande de l'image changerait : la préproduction ne serait plus la production) ; un serveur plus grand (coût, seulement si la mesure le demande).

## R10. Ce qui attend JP : options et coûts

- **Decision** : le runbook décrit chaque procédure, sans rien engager.
  - **Domaine du client** : `FILDEAU_DOMAIN` à deux noms, et `FILDEAU_CSRF_TRUSTED_ORIGINS` explicite. Caddy est recréé hors des heures de travail. Le secret `DEPLOY_DOMAIN` passe au nouveau nom, dans les deux environnements (`dev-partage` et `preprod`, qui lisent tous deux la version de la production). `watch` vise le premier nom et contrôle le certificat de chacun (revue, R10). Les téléphones réactivent les notifications : un abonnement est lié à son adresse.
  - **Verrouillage des copies** : deux options, d'abord une clé du serveur sans droit d'effacer les versions (avec le versionnage et le cycle de vie déjà en place), puis l'Object Lock d'un nouveau compartiment. Pour chacune : ce qu'elle protège, ses effets sur `forget`/`prune`, comment l'essayer, et un coût estimé d'après la page publique des prix du fournisseur, avec sa date.
  - **Serveur temporaire** : une instance louée à l'heure, une restauration depuis la copie hors du serveur, puis la suppression de l'instance.

  Les prix sont lus sur les pages publiques du fournisseur au moment d'écrire la procédure, avec leur date, pour donner un coût estimé (FR-019, SC-008). Si une page ne permet pas d'estimer, le compte rendu « Pour JP » le dit, avec la page à consulter : SC-008 n'est alors pas rempli pour ce point.
- **Rationale** : constitution VII ; consigne du lot (« tout préparer, s'arrêter là, aucun coût engagé »).

## Correspondances : décisions et menaces

Correspondance des décisions : D-240 (R1, R9 : seconde instance sur le même serveur, mémoire) ; D-241 (R2, R3 : un seul `compose.yaml`, Caddy sur l'interface locale) ; D-242 (R8 : marques et intention) ; D-243 (R4 : route, préproduction, production, script de plan commun) ; D-244 (R5 : parcours essentiels) ; D-245 (R7 : seconde clé et environnement `preprod`) ; D-246 (R6 : rôles de la base) ; D-247 (remise à neuf, à la main seulement, clarification 2) ; D-248 (données fictives et secrets des comptes fictifs, plan) ; D-249 (R10 et principe V : ce qui attend JP).

Menaces : TM-040, copie de la production restaurée en préproduction (FR-005 : comptage, R8) ; TM-041, commande lancée sur la mauvaise instance (FR-005 : marques et intention, R8 ; projet Compose fixé, revue R11) ; TM-042, clé de la préproduction qui toucherait la production ou contournerait une approbation (FR-024, R7) ; TM-043, préproduction joignable depuis un réseau (FR-002, R3) ; TM-044, fuite dans le résumé public du run ou dans la sortie des parcours : adresse, secret, contenu de page (FR-012, FR-015, R5 ; motif strict de la ligne `RESULT check`, revue R6).
