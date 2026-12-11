# Plan actif et passage de relais

Étape : **V1 spécifiée ; L0 (socle durable) livrée côté technique le 11.12.2026 : `main` protégée, serveur durci, dev partagé en HTTPS déployé deux fois par le bouton, sauvegardes et test de restauration réussis. Spec V1 validée par JP (T064). Reste une action de JP : créer le compte Direction et se connecter (T063). L1 démarrera quand JP la lancera.** Dernière mise à jour : 11.12.2026 (session Claude Code).

## Règle du dépôt public

Aucun document métier, nom de client, donnée réelle ni détail d'infrastructure (hôte, IP) dans Git. Ils sont dans le dossier Drive privé « Fildeau — documents métier » (discovery B-01 à B-80, sources, brief complet, versions complètes du cadrage et des décisions, fiche d'exploitation du VPS, sources brutes), lisible avec le connecteur Google Drive. Copies locales dans `.local/` (ignoré).

## État vérifié

- Projet généré par AI Production Starter **0.2.1** (commit `3ec0a93`), profil **production**, agent **claude**.
- **GStack 1.110.3.0** global, mode team **required** ; partage d'apprentissages entre projets désactivé. Le garde-fou des commandes destructives (`destructive_guard`) est coupé sur le poste depuis le 11.12.2026, par JP lui-même (`docs/engineering/bootstrap.md`) ; l'agent ne change jamais ce réglage.
- **Spec Kit 1.5.0** ; constitution 1.0.0 **ratifiée par JP le 11.12.2026**.
- Dépôt `https://github.com/jpfroud/fildeau` **public**, historique propre (sans document métier).
- VPS dédié à Fildeau, réinstallé le 11.12.2026 avec la clé SSH `fildeau-ovh` (poste de JP) ; accès SSH par clé vérifié. Durci (T045 : SSH par clé seulement, pare-feu, mises à jour de sécurité automatiques) et installé (T046 : Docker, restic, utilisateur `deploy`, arborescence `/srv/fildeau`, dépôt restic) ; preuves dans la fiche « Exploitation » du Drive et `.local/`. Base PostgreSQL initialisée au premier déploiement (T060). Fiche « Exploitation » à jour (section « État au 11.12.2026 » : adresse, version en service, bouton, clé CI, minuteries, certificat, création du compte Direction).

## Validations et autorisations de JP (11.12.2026)

- Validés : cadrage V1 (D-001), stack (D-002), pièces jointes (D-020), indicateur urgent (D-021), signature après V1 (D-022) ; constitution ratifiée.
- Spec V1 validée (T064).
- Autorisations données pour L0, puis étendues par JP à L1 jusqu'à L5, aux mêmes conditions : pousser et ouvrir des PR ; fusionner sur `main` avec la CI verte et une revue GStack faite, protection de `main` comprise ; modifier le VPS (Docker, SSH par clé seulement, pare-feu, mises à jour de sécurité automatiques, volumes, restic ; ne jamais supprimer de données) ; déployer sur le dev partagé (bouton, même image que la CI, sauvegarde d'abord, clé de déploiement dédiée en secret GitHub, aucun coût). Une migration destructive demande toujours son accord explicite, en deux temps.

## Spec V1 et L0

- Spec : `specs/001-v1-intervention-complete/` (specify, clarify, plan, revue `plan-eng-review`, checklist, tasks, analyze).
- **L0.1 faite et fusionnée (T001 à T042)**, PR 1 : https://github.com/jpfroud/fildeau/pull/1, commit de fusion `36d2e33` ; CI de `main` verte, image `sha-36d2e33…` publiée avec son attestation de provenance.
- **`main` protégée (T043)** : PR obligatoire, `CI Success` (GitHub Actions) exigé et à jour, administrateurs compris, ni force push ni suppression ; vérifié par l'API : `{"admins":true,"approvals":0,"checks":[{"app_id":15368,"context":"CI Success"}],"deletions":false,"force_push":false,"pr_required":true,"strict":true}`.
- **PR 2 (T047 à T057)**, exploitation : `deploy/compose.yaml`, Caddy et page de maintenance, commande `fildeau` (deploy, rollback, backup, restore-test, compose), porte SSH `deploy-entry`, minuteries systemd, `bootstrap.sh` (étapes `files` et `deploy-key`), `deploy.yml` (bouton), runbook réécrit.
- Revue GStack de la PR 2 (11.12.2026) : 1 point bloquant et 2 mineurs, corrigés. Bloquant : après `migrate`, Django ajoute le type de contenu et les permissions d'un nouveau modèle ; ces métadonnées faisaient échouer la comparaison des empreintes (code 7) au premier déploiement d'un nouveau modèle. Elles sont exclues des empreintes (`DERIVED_TABLES`), test ajouté. Mineurs : le journal public du bouton ne montre plus que la ligne `RESULT` (pas de chemins de fichiers ni d'adresse) ; horodatages restic réalistes dans les tests. Second avis externe (Codex) : non installé.
- **PR 2 fusionnée** (commit de fusion `435f551`) ; CI de `main` verte, image `sha-435f551…` publiée et attestée.
- **T059 fait (11.12.2026)** : fichiers d'exploitation installés depuis `main` (`RESULT files ok 435f551…`) ; minuteries actives (sauvegarde chaque nuit à 02:30, test de restauration le dimanche à 03:30) ; environnement GitHub `dev-partage` limité à la branche `main`, secrets `DEPLOY_SSH_KEY`, `DEPLOY_HOST` et `DEPLOY_KNOWN_HOSTS` ; clé CI dédiée ed25519 (empreinte `SHA256:wW2hYpj5j/DsOgYy0JysmBLlyGJC3Q1FPo8llUbT17c`), installée en `restrict,command=` : une commande injectée est refusée (code 2, vérifié) ; clé privée supprimée du poste après envoi dans le secret.
- **Premier essai du bouton (run 48877992894) : refusé par `deploy-entry` (code 2) avant toute action sur le serveur.** Cause : depuis le 2 octobre 2026, les jetons d'installation GitHub `ghs_` (le `GITHUB_TOKEN` d'Actions en est un) font environ 520 caractères au lieu de 40 (changelog GitHub « Stateless GitHub App installation tokens rolled out ») ; la règle de `deploy-entry` s'arrêtait à 255. Établie par élimination (commande et digest valides, code 2 sans ligne `RESULT`, donc refus de l'entrée standard) ; le motif n'apparaissait pas (journal public réduit à `RESULT`). Correctif en PR 3 : jeton opaque accepté (ASCII imprimable, jamais en argument), motif de refus journalisé (`journalctl -t deploy-entry`) et affiché dans le job.
- **PR 3 fusionnée** (commit de fusion `942a7f8`) : revue GStack, 1 point mineur (documentation) corrigé ; CI verte sur la PR (7 contrôles sur 7) puis sur `main` (run 48879939912). Fichiers réinstallés sur le serveur (`RESULT files ok 942a7f8…`).
- **T060 fait** : premier déploiement par le bouton (run 48880240706), `RESULT deploy ok` sur le digest `sha256:a44ba6e8…` (commit `942a7f8`) ; durées en secondes : téléchargement 7, répétition 23, maintenance 0, sauvegarde 8, migration 6, démarrage 5. Certificat obtenu d'abord en test (Let's Encrypt staging), puis en production pour le nom OVH du VPS, sans repli (D-010) : émetteur « Let's Encrypt YE2 », valable jusqu'au 11.03.2027, renouvelé automatiquement par Caddy. Vérifié depuis le poste : HTTP redirigé vers HTTPS (308) ; `/connexion/` répond 200 (titre « Connexion · Fildeau », jeton CSRF) ; en-têtes HSTS, CSP, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy` et COOP présents ; cookie CSRF `Secure; SameSite=Lax` ; `/` renvoie vers la connexion ; `/healthz` répond 200 avec la version `942a7f8`. Sous Windows, Python 3.11 avec le magasin de certificats du système refuse cette chaîne (« certificate has expired ») alors qu'OpenSSL (bundle de Git) et PowerShell l'acceptent : particularité du client, vérifier avec l'un de ces deux.
- **T061 fait** : sauvegarde à la demande (`RESULT backup ok 41870863…`, 9 s), puis `restore-test` : dernier instantané chargé dans une base temporaire, comptages et empreintes identiques au manifeste (`RESULT restore-test ok`, 6 tables, 7 s).
- **T062 fait** : second déploiement par le bouton (run 48882089966), même digest : sauvegarde vérifiée avant (`356e35d4…`), répétition de la migration sur une copie, empreintes identiques avant et après (le déploiement s'arrête sinon, code 7 : CA-10) ; interruption du service 21 s (maintenance 1, sauvegarde 9, migration 6, démarrage 5), sous la cible de 2 minutes (SC-012). Étiquette `dev-partage` posée sur le digest en service (scan quotidien).
- Contenu de L0.1 : application Django (comptes, rôles, sessions, journal de sécurité, garde-fous contre toute remise à zéro, empreintes de données, purge), image unique, test de fumée, CI complète, Dependabot.
- Revue GStack de la PR 1 (11.12.2026) : aucun point bloquant ; 3 points mineurs corrigés (valeur de `FILDEAU_DATA_PROTECTED` vérifiée strictement, tests des réglages protégés, `create_account` vérifie le compte avant le mot de passe).
- Preuves locales (conteneur Linux, PostgreSQL 18) : 195 tests verts, couverture 98,9 % (seuil 85 %) ; 4 parcours E2E (téléphone et bureau) ; image construite, test de fumée 21/21 ; Trivy sans vulnérabilité HIGH ou CRITICAL corrigeable ; pip-audit sans vulnérabilité connue ; Bandit, ruff, shellcheck et Gitleaks propres. **CI GitHub verte sur la PR 1** (7 contrôles sur 7, avant les corrections de la revue).

Relevé par la revue de la PR 1, traité dans la PR 2 ; le dernier point est vérifié en partie au premier déploiement :

- `deploy.yml` ne déploie qu'un digest dont l'attestation de provenance est vérifiée et dont « CI Success » a réussi pour le commit : l'image de `main` est publiée avant ses contrôles.
- Empreintes avant et après un déploiement prises application arrêtée : le journal grandit à chaque connexion.
- Port de l'application non publié sur l'hôte : seul Caddy l'atteint (l'adresse d'origine vient de X-Forwarded-For posé par Caddy).
- `POSTGRES_DB` laissé à sa valeur par défaut (script `deploy/db-init`).
- Dependabot `docker-compose` étendu à `/deploy`. Paquet GHCR : le serveur le tire avec le jeton du job, qu'il soit public ou privé.
- Connexion en HTTPS : page, cookie sécurisé et jeton CSRF vérifiés au premier déploiement ; une vraie connexion (contrôle d'origine CSRF à l'envoi du formulaire) reste à faire avec le compte Direction (T063).

## Prochaines étapes

1. JP crée le compte Direction et se connecte au dev partagé (T063) : commande dans le runbook (« Comptes ») et dans la fiche « Exploitation » du Drive. Il copie aussi le mot de passe restic dans son gestionnaire de mots de passe (runbook, « Secrets »).
2. L1, quand JP la lance (il a répondu « pas maintenant » le 11.12.2026) : T065, détailler ses tâches au début de la livraison. C'est la première livraison qui donne au client un écran utile ; avant qu'il y saisisse de vraies données, faire les points ci-dessous.

Avant les premières données réelles : stockage des sauvegardes hors du VPS (D-009), alertes (FR-054), restauration réelle scriptée et exercice chronométré (SC-006 : moins de 2 heures ; aujourd'hui seulement décrite dans le runbook), `cso` et `qa`. Premier renouvellement du certificat (vers février 2027) à surveiller : s'il échoue sur le nom OVH, repli sur un nom du domaine du client (D-010).

## Économie de crédits et style (demandes de JP)

- Pas d'`office-hours` ni d'`autoplan` ; une seule revue de plan pour V1 (faite).
- `review` sur chaque PR ; `qa` aux jalons L3 et L6 ; `cso` une fois avant d'ouvrir le dev partagé au client.
- Lire les documents utiles à la tâche, pas tout le dépôt ni les sources brutes (synthèse dans la discovery du Drive).
- Réponses courtes et directes ; ne demander à JP que ce qui exige sa confirmation ou sa validation, en un seul message groupé.
- Éviter les commandes qui demandent une confirmation à JP (voir `AGENTS.md`, « Cycle de travail »).

## Décisions et bloquants

Décidé par JP le 11.12.2026 (`decisions.md`) : dépôt public sans GitHub Pro (D-005) ; rester chez OVH, en France (D-008) ; nom OVH du VPS en attendant le domaine du client (D-010) ; stockage externe des sauvegardes reporté, mais obligatoire avant les premières données réelles (D-009) ; JP responsable de maintenance pendant le développement et le pilote (D-013) ; VPS dédié et clé SSH dédiée (D-019) ; partage GStack entre projets désactivé (D-004).

Attendu de JP : compte Direction et première connexion (T063), copie du mot de passe restic, feu vert pour lancer L1. Hors Fildeau, la correction de la factory (garde-fou GStack laissé au choix de la personne) est publiée avec l'accord de JP : PR 1 d'`ai-production-starter`, CI verte, fusionnée le 11.12.2026 ; la même correction est déjà dans ce dépôt (`AGENTS.md`, `docs/engineering/bootstrap.md`).

## État des tests et CI

- Workflows : `Starter checks` (socle) et `CI` (`.github/workflows/ci.yml` : `quality`, `unit-integration`, `e2e`, `security`, `build`, gate `CI Success`).
- PR 2, preuves locales (conteneur Linux) : 301 tests verts, couverture 96 % (`apps` et `deploy/bin` ; `fildeau.py` 93 %) ; ruff, Bandit, shellcheck propres ; `docker compose config` et `caddy validate` (image épinglée) valides ; `gh attestation verify` accepte l'image de `main` et refuse un autre commit.
- PR 3, preuves locales : 312 tests verts, couverture 96,11 % ; ruff et Bandit propres ; CI verte sur la PR (7 contrôles sur 7) puis sur `main` (run 48879939912).
- PR 4 (documentation seulement) : CI verte sur la PR (7 contrôles sur 7) puis sur `main` (run 48884973288).
- Contrôles du socle sous Windows : les lancer avec `PYTHONUTF8=1` (sinon `test_preflight_has_no_uncaught_error` échoue sur l'encodage de la console : défaut de la factory).

Mettre à jour avant fin de session et compaction. Ne pas y copier de données ou de secrets.
