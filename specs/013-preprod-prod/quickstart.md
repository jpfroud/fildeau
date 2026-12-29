# Quickstart : valider la préproduction et la mise en production

Commandes et résultats attendus. Les commandes exactes du serveur sont dans le runbook (`docs/operations/runbook.md`, section « Préproduction ») et dans la note de relais de la session principale. Contrats : [contracts/ops-preprod.md](contracts/ops-preprod.md).

## 1. Sur le poste (avant la PR)

1. Tests de l'outillage, dans le conteneur jetable du lot (Linux) : `uv run pytest tests/ops -q`. Tout passe, y compris :
   - les instances et les refus de la préproduction ;
   - `check`, `reset` et `db-mode` sur le faux serveur ;
   - la porte `--preprod` ;
   - le contrat Compose : production inchangée pour `db` et `caddy`, et aucun chemin de la production dans la configuration de la préproduction (`push.env` compris) ;
   - les routes du workflow ;
   - le verrou de l'hôte, l'hôte du contrôle de santé (`:80` jamais envoyé), le retour de `db-mode` après un échec et le nom du projet Compose dans le `.env` de la préproduction ;
   - le script de plan commun aux deux jobs (tests de l'étape actuelle, déplacés).
2. Rôles de la base sur PostgreSQL réel : `uv run pytest tests/ops/test_db_roles.py`. Attendu :
   - `INSERT` admis ;
   - `UPDATE`, `DELETE` et `TRUNCATE` du journal refusés au rôle d'exécution, et au propriétaire par les déclencheurs ;
   - SQL rejoué sans effet ;
   - retour au premier temps ;
   - code de l'application lancé sous le rôle d'exécution dans chaque mode (écritures des `seed_demo*`, lecture), migrations encore admises au propriétaire en `protected`, application qui marche encore après le retour à `single`.
3. Parcours : `uv run pytest tests/core/test_essential_journeys.py` (`live_server`, base de test).
   - Attendu : des lignes `ok <rôle>:<étape>` et le code 0 (la ligne `RESULT check` est écrite par `fildeau`, testée dans `tests/ops`).
   - Refus attendus : `FILDEAU_DATA_PROTECTED=1`, menu qui renvoie une erreur, code refusé (arrêt sans nouvel essai), mauvais mot de passe (un seul envoi).
4. Empreintes Compose : `docker compose config --hash '*'`, avec un `config/.env` fictif de la production, sur le fichier de `main` puis sur celui de la branche. On doit obtenir les mêmes empreintes pour `app`, `caddy` et `db`.
5. Contrôles habituels : `ruff check`, `ruff format --check`, `bandit` (commande du job `security`), `shellcheck deploy/server/*.sh`, Gitleaks sur un clone nu, et l'ensemble des tests (`pytest -m "not e2e"`).

## 2. CI de la PR

- `CI Success` vert, CodeQL compris.
- Le job `quality` valide `compose.yaml` et le Caddyfile avec les valeurs de la production et avec celles de la préproduction.

## 3. Après la fusion, avant la bascule

- La mise en ligne automatique de la PR du lot se fait comme aujourd'hui. Le résumé du run dit « Préproduction : non activée », et la sonde et les contrôles sont conformes (SC-007).

## 4. Installation et bascule (session principale, hors des heures de travail)

Chaque étape s'arrête au premier écart.

1. **Empreintes avant l'étape `files`** : `fildeau compose config --hash '*'`.
2. **Étape `files`**. Attendu : `RESULT files ok <commit>`, puis les mêmes empreintes pour `db` et `caddy`. La sonde extérieure de la production ne voit aucune coupure.
3. **`bootstrap.sh preprod`**. Attendu :
   - `RESULT preprod ok` ;
   - `/srv/fildeau-preprod` avec la marque `FICTITIOUS_DATA`, sans `PROTECTED_DATA` ;
   - `config/.env` et `config/demo.env` en `0600`.
4. **Premier déploiement**, base de la préproduction encore vide (dossier de données neuf) : `fildeau --preprod deploy <digest en service>`, puis `fildeau --preprod reset`, puis `fildeau --preprod check`. Attendu : trois lignes `ok`, et aucun service de la production recréé (`docker ps` : mêmes heures de démarrage pour `fildeau-caddy-1` et `fildeau-db-1`). La base neuve n'a pas encore le rôle d'exécution : les empreintes du déploiement passent par le propriétaire des tables, et l'étape `roles` crée le rôle après `migrate` (D-320 ; essai du 19.12.2026 en échec à `step=backup` avant ce correctif). Après un premier déploiement en échec, sans version en service, `fildeau --preprod compose` admet `stop`, `ps` et `logs`.
   - Puis le tour des modes de la base (US4, FR-018) : `fildeau --preprod db-mode runtime`, puis `single`, `runtime` et `protected`, chacun suivi de `fildeau --preprod check`. Attendu : quatre lignes `RESULT db-mode ok`, des parcours `ok` après chaque passage, et la modification du journal de nouveau refusée en `protected`. C'est la répétition, sur le serveur, de la procédure prévue pour la production (§5).
5. **Isolement (SC-005)** :
   - `docker version` : 28 ou plus, sans l'option de retrait `DOCKER_INSECURE_NO_IPTABLES_RAW` (TM-043) ;
   - `docker network ls` montre des réseaux distincts ;
   - `ss -ltn` montre la préproduction sur `127.0.0.1:8798` seulement ;
   - depuis le poste, sans tunnel, le port 8798 du serveur ne répond pas ;
   - `fildeau --preprod intake-fetch` et `fildeau --preprod offsite-setup --endpoint https://s3.exemple.test --region essai --bucket essai` donnent le code 2 et `RESULT <commande> failed step=<commande>`. Les arguments factices sont nécessaires : sans eux, argparse refuse `offsite-setup` avant le contrôle de l'instance, avec le même code mais sans la ligne `RESULT`.
6. **Tunnel** : `ssh -L 8798:127.0.0.1:8798 <administrateur>@<serveur>`, puis http://localhost:8798. La connexion avec `bureau.demo` passe (mot de passe et code de `config/demo.env`). Cookies acceptés.
7. **Seconde clé et environnement `preprod`** (runbook, « Préproduction : installation et bascule », étape 7). Attendu : `RESULT deploy-key ok preprod`, environnement réservé à `main`, secrets posés. Une ligne non reconnue ou en double dans `authorized_keys` : refus sans rien écrire, la regarder d'abord (runbook).
8. **Activation, puis essais** : `gh variable set PREPROD_ENABLED --body true` (le job `route` refuse `target=preprod` sans elle), puis aussitôt le bouton `target=preprod`, avec `deploy`, puis `rollback`, puis `deploy`. Attendu : trois runs verts ; le résumé montre les lignes `RESULT` de la préproduction, et la production n'est pas touchée (version inchangée). Un essai en échec : `gh variable delete PREPROD_ENABLED` (chemin d'avant), corriger, recommencer. Ensuite, le bouton `deploy` (`target=production`, commit en service), ou la fusion suivante, passe par la préproduction puis la production. Le résumé montre :
   - les deux lignes `RESULT` de la préproduction ;
   - le même digest pour la production ;
   - une sonde sans erreur (SC-001, SC-003) ;
   - une préproduction qui ajoute moins de 5 minutes (SC-004).
9. **Échec provoqué (SC-002)**, fait le 23.12.2026 ; ne se refait plus ainsi depuis D-869 :
   1. Créer un compte non fictif en préproduction (`fildeau --preprod compose run --rm app python manage.py create_account …`, nom sans `.demo`).
   2. Lancer le bouton `deploy` (`target=production`). Attendu : la préproduction refuse à l'étape `fictitious` (code 2), le run échoue, et la production n'est pas touchée (version et heures de démarrage inchangées).
   3. Puis `fildeau --preprod reset` et `check` : `ok`.
10. **Retour arrière exercé en production (SC-006)** : bouton `rollback` (`target=production`), puis `deploy` du commit en service. La sonde ne voit aucune erreur, la version change puis revient, et le relevé est écrit dans `docs/plans/current.md`.
11. **Mémoire (FR-007)** : `free -m` et `docker stats --no-stream`, pendant le remplacement de la production. Au moins 1 Go doit rester libre pour le système.

## 5. Rôle de la base en deux temps (production, seulement avec l'accord de JP)

Le runbook, section « Rôles de la base en deux temps », décrit la procédure, en semaine hors des heures de travail.

1. `fildeau db-mode runtime`. Attendu :
   - `RESULT db-mode ok mode=runtime` ;
   - une sonde sans erreur ;
   - l'application connectée en `fildeau_runtime`.
2. Un jour plus tard, sans incident : `fildeau db-mode protected`. Attendu : `RESULT db-mode ok mode=protected`, modification du journal refusée, déclencheurs présents.
3. Retour, à chaque temps : `fildeau db-mode runtime`, puis `fildeau db-mode single`.
