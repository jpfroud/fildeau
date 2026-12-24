# ADR-0007 — Préproduction sur le même serveur et mise en ligne en deux étapes

Statut : proposé (décisions D-240 à D-249, prises par l'agent du lot T4 sans attendre, sur consigne de la session principale du 18.12.2026 ; à valider au premier usage). Écart au principe V de la constitution en attente de la décision de JP (voir « Conséquences »).
Date : 2026-12-19 ; auteur : Claude (session du lot T4, lancée par la session principale de JP) ; validateur : à compléter (JP, au premier usage)

## Contexte et contraintes

Depuis D-078 (ADR-0005), chaque fusion sur `main` part seule sur le dev partagé, sans interruption (ADR-0004), avec ses preuves. Le dev partagé contient des données réelles durables. Avant d'en faire la production du client (D-116), chaque version doit être essayée ailleurs, avec la même image (`AGENTS.md` : même artefact en préproduction et en production), sans données réelles. Contraintes : aucun coût engagé sans JP ; un seul serveur de 8 Go (ADR-0004) ; dépôt public (aucun hôte, aucune adresse) ; chemin actuel de mise en ligne intact à chaque fusion jusqu'à la bascule ; aucune coupure (D-071) ; journal modifiable par le rôle de l'application (D-070, EXC-01), à corriger avant la production, avec l'accord de JP.

## Options et compromis (coût, exploitation, sécurité, réversibilité)

- **Seconde instance Compose sur le même serveur** : aucun coût, mêmes fichiers d'exploitation et même commande, isolement par une racine, un projet Compose, des réseaux et des marques à part ; partage de la mémoire et du disque, d'où des limites basses et un verrou commun. Retenu (D-240).
- Serveur séparé pour la préproduction : isolement complet, mais un coût mensuel et une seconde machine à tenir. Écarté (« sans coût », D-116).
- Préproduction joignable par un domaine public : pratique, mais coût ou nom à gérer, certificat, et une application de plus exposée, avec des comptes dont les secrets sont connus. Écarté : interface locale et tunnel SSH (D-241).
- **Une clé SSH et un environnement GitHub par instance** : la clé de la préproduction ne peut rien sur la production, ni contourner une approbation de la production. Retenu (D-245).
- Une seule clé pour les deux instances : plus simple, mais la préproduction pourrait viser la production. Écarté.
- **Un seul `compose.yaml` paramétré**, valeurs par défaut de la production : aucune dérive entre les deux ; empreintes de `db`, `caddy` et `app` inchangées pour la production. Retenu (D-241). Un second fichier : dérive. Écarté.
- **Rôles de la base en deux temps par une commande** (`db-mode`) : un rôle d'exécution qui n'est pas propriétaire, puis le journal protégé par des déclencheurs ; aucun changement de propriétaire des tables. Retenu (D-246). Changer le propriétaire de toutes les tables : migration lourde de la base réelle. Écarté. Déclencheur seul : le propriétaire peut le retirer. Écarté.

## Décision et raisons

- Préproduction : `/srv/fildeau-preprod`, projet `fildeau-preprod`, marque `FICTITIOUS_DATA`, données fictives seulement (`seed_demo*`), Caddy en HTTP sur `127.0.0.1:8798`, sauvegardes locales seulement, ni minuterie ni copie hors du serveur ni surveillance ; installée par `bootstrap.sh preprod` (D-240, D-241, D-242, D-248).
- Mise en ligne en deux étapes, active par la variable du dépôt `PREPROD_ENABLED` : job `route` sans secret, job `preprod` (déploiement complet, puis parcours essentiels de chaque rôle par `fildeau --preprod check`), puis job de la production avec le même digest ; une préproduction en échec arrête tout, la production n'est pas touchée (D-243, D-244).
- Garde-fous : marque et projet vérifiés par chaque commande ; comptes fictifs vérifiés avant chaque déploiement de la préproduction (avant sa sauvegarde), avant ses parcours et à chaque remise à neuf ; liste fermée des commandes admises en préproduction ; verrou de l'hôte commun ; remise à neuf à la main seulement (D-242, D-247).
- Rôles de la base en deux temps préparés (`fildeau db-mode`) : la préproduction s'installe en `protected` ; la production attend l'accord de JP (D-246, EXC-01).
- Bascule (installation, seconde clé, activation, retour arrière exercé) : étape à part, faite par la session principale hors des heures de travail (runbook, « Préproduction : installation et bascule »).

- **Changement du 24.12.2026** (D-861, D-862, décidés par JP) : la production attend son approbation, ce qui lève l'écart au principe V ci-dessous ; la préproduction est joignable en ligne, sous son propre nom, par le Caddy de la production, et chaque page porte sa marque. L'option « domaine public » écartée plus haut est donc reprise, avec les mesures de TM-156. Le tunnel reste possible. Aucun code n'y est demandé à la connexion (D-863).

## Conséquences, risques et mesures compensatoires

- Chaque mise en ligne prend quelques minutes de plus (cible : moins de 5 minutes) ; une préproduction abîmée bloque la production jusqu'à sa remise à neuf, ou, en urgence et avec l'accord de JP, jusqu'à l'effacement de la variable le temps d'un déploiement (runbook).
- Mémoire partagée : 6,25 Go de limites sur 8 Go avec la production en plein remplacement ; mémoire réelle relevée à l'installation ; préproduction arrêtée et serveur plus grand proposé si elle manque.
- Le dev partagé devient la production avec ses données ; il prend le domaine du client quand JP l'y fait pointer (D-010, runbook).
- **Écart au principe V** (« pas de déploiement automatique en production ») : après la mise en production, la production continuerait de partir seule après une préproduction réussie (D-078, D-116). JP choisit alors de garder l'automatique (la constitution est modifiée, décision écrite) ou d'exiger son approbation, par un simple réglage de l'environnement `dev-partage` (FR-024), sans changer le code.
- Une migration de données qui modifierait le journal est refusée en `protected` dès la répétition de la préproduction : procédure du runbook (« Journal protégé et migration de données »).

## Validation / preuve / mécanisme de rollback

- Tests : `tests/ops/test_preprod_instance.py`, `tests/ops/test_preprod_check_reset.py`, `tests/ops/test_bootstrap_preprod.py`, `tests/ops/test_bootstrap_keys.py`, `tests/ops/test_deploy_entry.py`, `tests/ops/test_compose_contract.py`, `tests/ops/test_deploy_workflow.py`, `tests/ops/test_db_mode.py`, `tests/ops/test_db_roles.py` (PostgreSQL 18 réel), `tests/core/test_fictitious_check.py`, `tests/core/test_essential_journeys.py`, `tests/accounts/test_commands.py` ; contrat R9 : production inchangée tant que la variable n'est pas posée (tests de l'étape actuelle conservés, empreintes Compose identiques).
- Sur le serveur : relevés de l'installation et de la bascule dans `docs/plans/current.md` (empreintes, `RESULT`, sonde, isolement, mémoire, retour arrière exercé).
- Rollback : `gh variable delete PREPROD_ENABLED` remet le chemin d'avant ; la préproduction peut rester arrêtée (`fildeau --preprod compose stop`) ; l'environnement `preprod` et sa clé se retirent sans toucher à la production ; `db-mode` revient d'un pas à la fois jusqu'à `single`.
