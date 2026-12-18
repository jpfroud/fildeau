# ADR-0006 — Relève des bons par une tâche du serveur et lecture isolée des fichiers reçus

Statut : proposé (décisions D-170, D-171, D-178 et D-179, prises par l'agent du lot F3 sans attendre, sur consigne de la session principale du 18.12.2026 ; à valider au premier usage)
Date : 2026-12-18 ; auteur : Claude (session du lot F3, lancée par la session principale de JP) ; validateur : à compléter (JP, au premier usage)

## Contexte et contraintes

Le lot F3 fait entrer dans Fildeau des fichiers et des e-mails qui viennent de l'extérieur : bons de travail des régies, en PDF ou en photo, déposés par le bureau ou envoyés à une boîte dédiée. Ce sont des données non fiables (taille, structure, en-têtes, contenu). Contraintes : image d'application distroless (ni shell, ni `cron`), plusieurs processus et fils gunicorn, déploiements sans interruption (D-071, ADR-0004), aucun secret dans le dépôt ni dans les conteneurs web, aucun service ou compte de plus à exploiter, la boîte peut ne pas exister encore (création et mot de passe par JP plus tard).

## Options et compromis (coût, exploitation, sécurité, réversibilité)

- **Relève par un minuteur systemd qui lance un conteneur éphémère de la version en service** (`compose run`, comme la purge de nuit et le test de restauration) : rien de permanent, toujours le code en service, arrêt par un fichier retiré. Retenu.
- Service permanent qui écoute la boîte (IMAP IDLE) : un conteneur de plus à remplacer à chaque déploiement (D-071), état réseau à surveiller. Écarté.
- Tâche lancée dans le processus web : plusieurs processus gunicorn, aucune garantie d'exécution unique ni de fin. Écarté.
- `cron` dans le conteneur : absent de l'image distroless. Écarté.
- **Lecture des PDF dans un processus enfant Python isolé et borné** : une boucle, une bombe de décompression ou une exception de la bibliothèque ne touche que l'enfant ; limites du noyau (mémoire, processeur, aucun fichier écrit), délai, sortie JSON bornée. Retenu.
- Lecture dans le processus web : aucune limite de temps possible dans un fil, mémoire partagée avec l'application. Écarté.
- Service de lecture séparé : un conteneur de plus. Écarté.

## Décision et raisons

- `deploy/systemd/fildeau-intake.timer` (toutes les 5 minutes, décalage aléatoire de 30 s, sans rattrapage) lance `fildeau intake-fetch` (`fildeau-intake.service`, compte deploy, 4 minutes au plus) seulement si `config/intake.env` existe. Le script lance `manage.py intake_fetch` dans un conteneur éphémère de l'image en service ; les valeurs de la boîte passent par l'environnement du seul processus `docker compose run` (`-e NOM` sans valeur).
- Un déploiement, une sauvegarde ou une restauration en cours tient le verrou des opérations : la relève le sonde sans attendre et saute son passage ; elle ne retarde jamais une opération.
- La relève est en lecture seule sur la boîte (`EXAMINE`, `BODY.PEEK[]`), suit les UID, garde la clé de chaque e-mail (jamais de doublon), ne garde jamais le corps (D-172) et se borne (D-171). Un verrou de base de données empêche deux relèves simultanées.
- Codes de sortie de la commande (0 réussi, 3 pas activée, 4 refus d'identification, 5 connexion, 6 limite du jour, 7 relève déjà en cours, 1 autre) ; le script du serveur répond code 11 (`INTAKE_FAILED`) pour un échec et journalise une ligne `RESULT` sans donnée (ni texte du serveur, ni identifiant).
- Lecture des PDF : D-170 ; photos : chaîne existante des photos (même tour de décodage, réduction, métadonnées retirées).

## Conséquences, risques et mesures compensatoires

- Un e-mail arrive dans Fildeau 5 minutes après réception au plus, plus le temps de la relève ; le dépôt à la main reste possible, avec ou sans boîte.
- La relève peut écrire un fichier pendant une sauvegarde lancée juste après sa sonde : la sauvegarde réessaie (trois fois) et la sonde réduit ce cas ; aucun fichier n'est perdu (fichier sans ligne effacé après 2 jours, e-mail relu au passage suivant).
- Le mot de passe de la boîte est sur le serveur (`config/intake.env`, 0600) : même protection que les autres secrets du serveur (`config/.env`, surveillance, copie hors site).
- Microsoft 365 refuse la connexion IMAP par mot de passe : OAuth demande une application inscrite par l'administrateur du client ; suite inscrite au backlog.
- Arrêt : `fildeau intake-off` retire le fichier et éteint la relève ; le minuteur ne lance plus rien.

## Validation / preuve / mécanisme de rollback

- Tests : `tests/intake/test_mailbox.py` (boîte IMAP simulée locale : lecture seule, doublons, e-mail poison, limites, en-têtes piégés, mot de passe jamais journalisé), `tests/intake/test_reading.py` (lecteur isolé, limites, PDF piégés), `tests/ops/test_intake.py` (script du serveur, verrou, codes, unités systemd).
- Rollback : `fildeau intake-off` ; un retour arrière de version garde les tables (migration additive, D-071).

## Liens vers specs et ADR associés

- `specs/009-bons-regie/` (spec, plan, research R1 à R7, contrats) ; décisions D-170 à D-179.
- ADR-0002 (image et données), ADR-0004 (déploiement sans interruption), ADR-0005 (fusion et mise en ligne automatiques).
