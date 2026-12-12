# Plan actif et passage de relais

Étape : **L0 (socle durable) livrée le 11.12.2026. L1 (saisir une demande et alimenter le répertoire, avec pièces jointes et réglages de l'entreprise) fusionnée sur `main` et déployée par le bouton sur le dev partagé le 12.12.2026, après une sauvegarde vérifiée. Préparatifs avant les premières données réelles (PR 7 : copie des sauvegardes hors du serveur, alertes, restauration complète chronométrée) fusionnés et déployés le 12.12.2026 ; revue de sécurité et QA faites (T110) ; corrections de sécurité T111 (PR 8, sur délégation de JP) fusionnées et déployées le 12.12.2026 ; image d'exécution minimale (T112, PR 9 : plus aucune faille élevée ou critique) fusionnée et déployée le 12.12.2026. Copie des sauvegardes chez OVHcloud et alertes Healthchecks.io en place le 12.12.2026 (T108) ; restauration complète depuis la copie réussie et alerte d'essai reçue par JP (T109). Demande de JP le 12.12.2026 : ne donner l'application au client qu'avec un scénario métier de bout en bout (L2 à L5, puis clôture L6), livré en autonomie (section « Objectif : scénario de bout en bout »). L2 (planifier les interventions) livrée par la PR 10 le 12.12.2026, avant sa fusion et son déploiement par le bouton.** Dernière mise à jour : 12.12.2026 (session Claude Code).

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

## L1 : saisir une demande et alimenter le répertoire (12.12.2026)

- Lancée à la demande de JP. Tâches détaillées (T065) ; analyse de cohérence (`/speckit-analyze`, US2) : aucun point critique ; corrections appliquées aux tâches, à la spec et au plan.
- **PR 5 fusionnée** (L1.1, commit de fusion `4c82658`) : répertoire (demandeurs, immeubles, lieux, personnes, occupants), saisie d'une demande sur un seul écran avec suggestions pendant la frappe, numéros `AAAA-NNNN`, liste « Demandes » (urgentes d'abord), historiques d'un immeuble et d'un logement, fiches corrigeables ; le technicien est refusé partout. Revue GStack : 1 point critique corrigé (deux appels simultanés pour un logement vide pouvaient remplacer l'occupant juste enregistré : logement verrouillé avant la vérification, test à deux connexions), 3 mineurs corrigés, 1 accepté (homonymes permis, D-023). CI verte sur la PR (run 48903245158) puis sur `main` (run 48903506509).
- **PR 6 fusionnée** (L1.2, commit de fusion `eee928c`) : pièces jointes (bon, photos, documents ; PDF, JPEG, PNG ou WebP, type reconnu sur le contenu ; 20 Mo au plus, 10 par envoi ; servies seulement après contrôle des droits), bon ajouté plus tard avec sa référence, case « visible par le technicien », retrait journalisé ; réglages de l'entreprise (nom et logo, Direction seulement, affichés après la connexion). gunicorn en fils d'exécution pour les envois lents (D-028). Revue GStack : aucun point critique ; 3 mineurs corrigés avec tests (dès L2, un non-bureau ne verra que les pièces visibles et non retirées ; fichier à moitié écrit effacé si le disque est plein ; code inutilisé) ; 1 reporté (plafond de taille des requêtes, voir « Prochaines étapes »). CI verte sur la PR (run 48907246157, 7 contrôles sur 7) puis sur `main` (run 48907531197).
- Preuves locales (conteneur Linux, PostgreSQL 18) : 552 tests verts, couverture 96,26 % ; 12 parcours E2E (téléphone et bureau, contrôle d'accessibilité axe) ; ruff, Bandit et pip-audit propres ; un PDF fictif envoyé dans un vrai navigateur s'affiche malgré la politique de sécurité du contenu. QA réelle des parcours touchés (constitution) sans `qa` GStack, prévu en L3 et L6 : ces E2E, le parcours de l'agent dans un navigateur en local et le premier usage réel par le client (T092) la remplacent.
- **T091 fait** : déploiement par le bouton (run 48907741740), `RESULT deploy ok` sur le digest `sha256:c471a2d8…` (commit `eee928c`, provenance vérifiée) ; sauvegarde vérifiée avant (`b11c9ac9…`), répétition de la migration sur une copie, empreintes identiques avant et après ; durées en secondes : téléchargement 5, répétition 8, maintenance 1, sauvegarde 8, migration 6, démarrage 5 (interruption du service : 20 s). Étiquette `dev-partage` posée sur ce digest. Vérifié depuis le poste, sans lire de données : `/healthz` répond 200 avec la version `eee928c` ; les nouveaux écrans (demandes, nouvelle demande, répertoire, suggestions, réglages, logo, pièces jointes) renvoient vers la connexion et une adresse inconnue donne 404 ; `/connexion/` répond 200. `LAST_DEPLOYED` passé à l'état de L1 dans `tests/test_data_intact.py`.

## Objectif : scénario de bout en bout (demande de JP, 12.12.2026)

JP : « je veux lui donner une version qui va vraiment lui servir de bout en bout, pas un bout de fonctionnalité dont il ne fera rien […] je veux un scénario métier de bout en bout qu'il peut mener avec l'app donc stp travaille en autonomie jusqu'à arriver à ce résultat, merge les pr toi même si ok, crée les sessions intermédiaires nécessaires et ne me pose pas de question sauf si vraiment tu ne peux pas avancer sans moi ».

- Scénario visé : une demande arrive (L1) ; le bureau la planifie sur un ou deux techniciens (L2) ; le technicien la traite sur son téléphone : heures, matériel, photos, compte rendu, « Terminée » ou « À poursuivre » (L3) ; le bureau contrôle le dossier, le passe « Facturée » avec la référence bexio ou « Non facturable », reprogramme ce qui est « À poursuivre » (L4) ; il exporte la liste et le rapport PDF à joindre à la facture ou à envoyer à la régie (L5). Clôture (L6) : le parcours complet vérifié et un guide du scénario pour le client.
- Conséquence : T092 (premier usage réel par le client) attend la fin de L6. Rien n'est saisi sur le dev partagé d'ici là.
- Organisation : une session par livraison, l'une après l'autre (L2, L3, L4, L5, puis L6), pilotée par la session « préparatifs ». Chaque livraison va jusqu'au bout : tâches détaillées, tests d'abord, PR, CI verte, revue GStack dans un contexte indépendant, fusion par l'agent, déploiement par le bouton, relevé.
- Autorisations : celles de L1 à L5 (section ci-dessous), étendues à L6 par cette demande ; fusion par l'agent avec la CI verte et une revue GStack faite. Toujours exclus sans l'accord explicite de JP : une migration destructive (en deux temps), tout coût, `--launch`.

## Premiers essais (T092)

**Aucune donnée inventée sur le dev partagé** (règle de JP : jamais de données de démonstration). Ce qui y est saisi y reste pour toujours : répertoire, numéros des demandes, futurs exports bexio. Tant que T108, T109 et T111 ne sont pas faits, on n'y saisit rien. Ensuite, le client y saisit directement ses vraies demandes : ce premier usage réel tient lieu d'essai (T092). Pour essayer plus tôt, seulement une instance locale jetable, avec des données fictives.

Points à observer pendant ces premières vraies saisies :

1. « Nouvelle demande » : un appel pour un immeuble et un occupant encore inconnus, sur un seul écran ; **chronométrer** la saisie (cible : moins de 2 minutes, SC-001).
2. Une deuxième demande au même logement : régie, immeuble, logement et occupant proposés dès les premières lettres.
3. Une demande pour une partie commune (buanderie, cave…), avec un destinataire de la facture autre que le demandeur.
4. Une demande urgente : badge « Urgent », en tête de la liste « Demandes ».
5. Pièces jointes : un PDF de bon et une photo ; un fichier refusé (plus de 20 Mo, ou d'un autre type) ; le bon ajouté plus tard avec sa référence ; une pièce montrée puis masquée au technicien ; une pièce retirée.
6. Répertoire : historique de l'immeuble et du logement ; « Nouvel occupant » sur la fiche du logement.
7. « Réglages de l'entreprise » : nom et logo, visibles en haut des pages après la connexion (la page de connexion reste neutre).
8. Les mêmes saisies sur le téléphone.

Noter ce qui gêne ou manque. Les choix D-023 à D-029 (`docs/project/decisions.md`) seront revus avec JP après ces premiers essais ; ce ne sont pas des préalables.

## Préparatifs avant les premières données réelles (12.12.2026, PR 7)

- Décidés par JP le 12.12.2026 (« Oui, enchaîne ») ; tâches T103 à T110 (`tasks.md`).
- **Copie des sauvegardes hors du serveur (D-009, OVHcloud Object Storage)**, prête dans le code : `fildeau offsite-setup` (clés S3 saisies sans écho sur le serveur, jamais dans une conversation), puis copie après chaque sauvegarde vérifiée, même rétention, `restic check` ; restauration depuis la copie. **En place le 12.12.2026 (T108)** : conteneur S3 Standard 1-AZ dans un autre centre de données que le serveur, versionnement, règle de cycle de vie (anciennes versions effacées après 30 jours, versions en cours jamais touchées) ; `RESULT offsite-setup ok snapshots=3`.
- **Alertes par e-mail (FR-054, D-030)** : Healthchecks.io, offre gratuite ; `fildeau monitor-setup` et service `fildeau-watch` (`/healthz` vu de l'extérieur chaque minute). **En place le 12.12.2026 (T108)** : compte créé avec l'adresse choisie par JP (hors Git) ; contrôles « Fildeau sauvegarde » (1 jour, grâce 2 h) et « Fildeau application » (1 minute, grâce 5 min), reliés à l'alerte e-mail.
- **Restauration complète chronométrée (SC-006)** : `fildeau restore-test` restaure la dernière sauvegarde à part, démarre l'application dessus (aucun port ouvert), vérifie `/healthz` et les empreintes, et chronomètre chaque étape ; depuis la copie hors du serveur dès qu'elle est configurée. Essai sur le serveur le 12.12.2026 avec la commande de la branche (dépôt local) : `restore-test ok`, 12 s au total. Depuis la copie hors du serveur, le 12.12.2026 (T109) : `restore-test ok b5534ce3… source=offsite tables=15 files=0`, 10 s. Serveur perdu : marche à suivre dans le runbook.
- Plafond des envois dans Caddy : 220 Mo (D-028) ; essai local avec Caddy 2.11.9 : envoi sous la limite transmis, envoi trop gros refusé (413) avant l'application.
- **T107 fait : PR 7 fusionnée et déployée (12.12.2026)** : https://github.com/jpfroud/fildeau/pull/7, commit de fusion `03ca3ed`. Une seule revue GStack (5 points mineurs, corrigés). CI verte sur la PR (run 48912434352), après un premier échec de Gitleaks sur les fausses clés S3 des tests, corrigé (SEC-03), puis sur `main` (run 48912853920).
  - Bouton (run 48913421308) : `RESULT deploy ok` sur `sha256:fabf6b75…`, provenance vérifiée ; sauvegarde vérifiée avant (`dcc537bd…`). Durées en secondes : téléchargement 4, répétition 7, maintenance 1, sauvegarde 9, migration 6, démarrage 5.
  - Étape `files` (`RESULT files ok 03ca3ed…`), puis redémarrage de Caddy.
  - Vérifié sur le serveur :
    - `/healthz` répond 200 avec la version `03ca3ed` ;
    - le service `fildeau-watch` est actif ; il journalise « surveillance non configurée » jusqu'à `monitor-setup` ;
    - les minuteries sont actives ;
    - une commande `fildeau` lancée en root est refusée (code 2) ;
    - un envoi annoncé de 230 Mo est refusé par Caddy (413) en quelques millisecondes, alors qu'un envoi normal atteint l'application.
- Sauvegarde de la nuit du 12.12.2026 (02:30, encore avec l'ancienne commande) : `RESULT backup ok d8e08fc7…`, 9 s.
- **T110 fait (12.12.2026), sur la version déployée** :
  - **Revue de sécurité.** `/gstack-cso` n'est fourni par aucun pack de la version de GStack installée. Revue dédiée à la place (AGENTS.md : « cso si disponible ou revue dédiée ») : lecture seule, par un agent indépendant, selon les phases 2 à 11 de `cso` ; les constats ont été vérifiés dans le code. **Aucun constat critique ni élevé.**
    - Un moyen : la connexion n'est limitée que par le couple compte + adresse (5 échecs, 15 minutes). Un attaquant qui change d'adresse essaie sans limite. Beaucoup d'identifiants essayés depuis une même adresse font calculer autant de hachages Argon2 au serveur.
    - Bas : le mot de passe provisoire peut être gardé au changement imposé ; le journal reste modifiable par le rôle de l'application, propriétaire des tables ; Trivy tourne avec `--ignore-unfixed` sans exception écrite, contrairement à la politique ; les pages connectées ne portent pas `Cache-Control: no-store` ; le conteneur `app` n'a ni limites ni `cap_drop`.
    - Points prioritaires sans constat : isolement du technicien, pièces jointes, IDOR, CSRF et sessions, commande forcée SSH, commande `fildeau`. Le domaine n'a pas d'adresse IPv6 : les clients arrivent tous en IPv4, avec leur propre adresse. Détail : SEC-06.
  - **QA locale** (`/gstack-qa`, instance jetable, données fictives) : score 98/100, aucun problème critique ni élevé. Quatre points bas reportés : les pages refusent HEAD (405) ; un logo dont le fichier manque s'affiche comme une image cassée ; pas d'icône d'onglet ; « --------- » comme choix vide du rôle. Rapport hors Git, dans `.local/qa/`.
- **T111 fait : PR 8 fusionnée et déployée (12.12.2026), sur délégation de JP** (« fais les choix recommandés », « ne bloque pas sur des questions ») : https://github.com/jpfroud/fildeau/pull/8, commit de fusion `2a8dd3e`. Une seule revue GStack (un point mineur : limites connues, documentées). CI verte sur la PR (run 48919842703) puis sur `main` (run 48920153122) ; déploiement par le bouton (run 48920317982) : image vérifiée par son attestation, sauvegarde vérifiée avant tout changement (`8cb058af`), aucune nouvelle migration ; `/healthz` répond « ok » avec la version `2a8dd3e` ; la page de connexion et l'accueil envoient `no-store` ; étiquette `dev-partage` posée sur l'image en service.
  - Connexion : en plus du couple compte + adresse (5 échecs), deux limites plus larges, sur les échecs des 15 dernières minutes : 10 par compte, toutes adresses confondues, et 30 par adresse, tous comptes confondus (le bureau partage sans doute une adresse publique). Au-delà, refus sans vérifier le mot de passe, jusqu'à 15 minutes après le dernier échec : un ralentissement, jamais un blocage définitif. Un navigateur où le compte s'est déjà connecté n'est pas concerné (cookie signé, 90 jours, envoyé à la seule page de connexion) : un attaquant ne peut pas empêcher la personne de se connecter depuis ses appareils habituels. Fermer les sessions du compte ou réinitialiser son mot de passe annule ce cookie. Limite connue : un cookie copié depuis le navigateur ne laisse plus que la limite d'axes pour ce compte. En IPv6, une adresse compte pour son bloc /64.
  - Le mot de passe actuel, provisoire compris, est refusé comme nouveau mot de passe.
  - Pages produites par l'application : `Cache-Control: no-store` (le logo garde son cache de 24 heures).
  - Trivy : relevé visible et non bloquant sans `--ignore-unfixed`, dans le résumé du job `build`. Sur l'image déployée (`dev-partage`, 12.12.2026) : aucune faille critique ; 11 failles élevées, toutes dans des paquets système de l'image de base Debian 13, sans correctif publié et que l'application n'utilise pas. Plutôt que de faire accepter des exceptions par JP, l'image d'exécution minimale (T112, PR 9) retire ces paquets : plus aucune faille élevée ou critique, et le contrôle bloquant n'utilise plus `--ignore-unfixed`.
  - Reportés à L2 ou plus tard, comme prévu : limites et `cap_drop` du conteneur `app` ; rôle de base qui ne peut pas modifier le journal ; points bas de la QA.
- **T112 fait : PR 9 fusionnée et déployée (12.12.2026)**, à la demande de JP (moins de travail pour lui : pas d'exceptions à lui faire accepter) : https://github.com/jpfroud/fildeau/pull/9, commit de fusion `63972ad`.
  - Image d'exécution minimale : base distroless Debian 13, sans shell ni gestionnaire de paquets ; 17 paquets système au lieu de 87 ; 206 Mo au lieu de 337.
  - Une seule revue GStack : un point mineur, corrigé (l'exception Trivy décrite n'était pas branchée dans la CI).
  - CI verte sur la PR (run 48961505287) : contrôle Trivy bloquant sans `--ignore-unfixed`, aucune faille élevée ou critique ; test de fumée sans shell, 67 modules compilés chargés ; 634 tests, couverture 96,55 % ; 12 parcours E2E.
  - CI verte sur `main` (run 48961684253) : image publiée, même contrôle Trivy strict passé, attestation de provenance.
  - Déploiement par le bouton (run 48961903439) : image vérifiée par son attestation (`81ed39b1…`), sauvegarde vérifiée avant tout changement (`702d5bd5`), répétition puis bascule, aucune nouvelle migration. Vu de l'extérieur : `/healthz` répond « ok » avec la version `63972ad` ; en-têtes de sécurité et `no-store` présents. Étiquette `dev-partage` posée sur l'image en service.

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
- **T061 fait** : sauvegarde à la demande (`RESULT backup ok 41870863…`, 9 s), puis `restore-test` : dernier instantané chargé dans une base temporaire, comptages et empreintes identiques au manifeste (`RESULT restore-test ok`, 6 tables, 7 s). Mot de passe restic copié par JP dans son gestionnaire de mots de passe le 11.12.2026 (runbook, « Secrets »).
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
- Connexion en HTTPS : page, cookie sécurisé et jeton CSRF vérifiés au premier déploiement ; vraie connexion réussie par JP le 11.12.2026 avec le compte Direction (T063), donc contrôle d'origine CSRF passé à l'envoi du formulaire. Seuls l'accueil, la gestion des comptes et le changement de mot de passe existent à ce stade, comme prévu pour L0.

## Prochaines étapes

1. Préparatifs avant les premières données réelles (section ci-dessus).
   - Faits : PR 7 fusionnée et déployée (T107) ; `cso`, par une revue dédiée, et `qa` (T110) ; corrections de sécurité (T111, PR 8, fusionnée et déployée) ; image d'exécution minimale (T112, PR 9, fusionnée et déployée).
   - T108 fait le 12.12.2026 (D-009 et FR-054) : JP a activé le projet OVHcloud (moyen de paiement du compte) ; à sa demande, l'agent a rempli les formulaires dans son navigateur sans jamais voir les clés ; JP les a collées dans le script préparé, hors Git (`.local/preparatifs/sauvegarde-et-alertes.ps1`), qui a configuré le serveur et fait la première copie.
   - T109 fait le 12.12.2026 : restauration complète depuis la copie réussie (10 s) ; alerte d'essai : e-mails DOWN puis UP reçus par JP. Premier test planifié depuis la copie le dimanche 13.12.2026 à 03:30 : à vérifier avec le scan SEC-08.
   - Fiche « Exploitation » du Drive complétée le 12.12.2026 (section « État au 12.12.2026 ») : nom, région et adresse S3 du conteneur, réglages, accès, alertes, version en service et ce qu'il faut si le serveur est perdu.
   - Les 11 failles sans correctif de l'image (SEC-08) : supprimées par l'image d'exécution minimale (T112, PR 9 : base distroless Debian 13, sans shell ni outils système), déployée le 12.12.2026 ; aucune décision à demander à JP. Le contrôle Trivy bloquant n'utilise plus `--ignore-unfixed`.
   - Scan planifié de la version en service (SEC-08) : GitHub n'a pas déclenché le premier, prévu le 12.12.2026 à 03:23 UTC. Vérifier que celui du 13.12.2026 a tourné : il scanne désormais l'image minimale, avec le contrôle strict. D'ici là, le dernier scan du digest en service est celui de la CI de `main`, juste avant son déploiement (12.12.2026, run 48961684253).
   - Le relevé du déploiement de la PR 8 est entré sur `main` avec la PR 9 ; celui de la PR 9, de T108 et de T109 y entrera avec la prochaine PR.
2. Scénario de bout en bout (section « Objectif ») : L2, L3, L4, L5 puis L6, une session par livraison.
3. L2 (planifier les interventions), lancée le 12.12.2026 : détailler ses tâches au début de la livraison, comme T065. Le technicien verra alors ses interventions, et seulement les pièces jointes visibles et non retirées : c'est déjà appliqué côté serveur et testé.
4. Premiers essais (T092) après L6 : le client mène le scénario avec ses vraies demandes ; D-023 à D-029 revus avec JP après ces essais.

Avant les premières données réelles : copie hors du VPS et restauration testée depuis elle (D-009, SC-006), alertes (FR-054), corrections de sécurité T111 déployées. Tout est fait le 12.12.2026. Premier renouvellement du certificat (vers février 2027) à surveiller : s'il échoue sur le nom OVH, repli sur un nom du domaine du client (D-010).

## Économie de crédits et style (demandes de JP)

- Pas d'`office-hours` ni d'`autoplan` ; une seule revue de plan pour V1 (faite).
- `review` sur chaque PR ; `qa` aux jalons L3 et L6 ; `cso` une fois avant d'ouvrir le dev partagé au client.
- Relevé du déploiement d'une livraison (L2 à L5) : pas de PR à part ; il entre sur `main` avec la première PR du travail suivant, et `LAST_DEPLOYED` dans son premier commit (sa CI teste la migration depuis l'état réellement déployé). D'ici là, la branche poussée garde l'état réel.
- Lire les documents utiles à la tâche, pas tout le dépôt ni les sources brutes (synthèse dans la discovery du Drive).
- Réponses courtes et directes ; ne demander à JP que ce qui exige sa confirmation ou sa validation, en un seul message groupé.
- Éviter les commandes qui demandent une confirmation à JP (voir `AGENTS.md`, « Cycle de travail »).

## Décisions et bloquants

Décidé par JP le 11.12.2026 (`decisions.md`) : dépôt public sans GitHub Pro (D-005) ; rester chez OVH, en France (D-008) ; nom OVH du VPS en attendant le domaine du client (D-010) ; stockage externe des sauvegardes obligatoire avant les premières données réelles (D-009 ; le 12.12.2026, JP choisit OVHcloud Object Storage) ; JP responsable de maintenance pendant le développement et le pilote (D-013) ; VPS dédié et clé SSH dédiée (D-019) ; partage GStack entre projets désactivé (D-004).

Proposés par l'agent en L1 (12.12.2026), à revoir avec JP après les premiers essais du client : D-023 (doublons du répertoire), D-024 (changement d'occupant), D-025 (régie d'un nouvel immeuble), D-026 (formats des pièces jointes), D-027 (journal des coordonnées des personnes), D-028 (envois longs de fichiers), D-029 (nom et logo seulement après la connexion). Choisi par l'agent sur délégation de JP (12.12.2026) : D-030 (alertes par Healthchecks.io, gratuit).

Attendu de JP : rien. Feu vert donné le 12.12.2026 pour aller jusqu'au scénario de bout en bout (L2 à L6), sans questions. Après les premiers essais du client : revue de D-023 à D-029. Hors Fildeau, la correction de la factory (garde-fou GStack laissé au choix de la personne) est publiée avec l'accord de JP : PR 1 d'`ai-production-starter`, CI verte, fusionnée le 11.12.2026 ; la même correction est déjà dans ce dépôt (`AGENTS.md`, `docs/engineering/bootstrap.md`).

## État des tests et CI

- Workflows : `Starter checks` (socle) et `CI` (`.github/workflows/ci.yml` : `quality`, `unit-integration`, `e2e`, `security`, `build`, gate `CI Success`).
- PR 2, preuves locales (conteneur Linux) : 301 tests verts, couverture 96 % (`apps` et `deploy/bin` ; `fildeau.py` 93 %) ; ruff, Bandit, shellcheck propres ; `docker compose config` et `caddy validate` (image épinglée) valides ; `gh attestation verify` accepte l'image de `main` et refuse un autre commit.
- PR 3, preuves locales : 312 tests verts, couverture 96,11 % ; ruff et Bandit propres ; CI verte sur la PR (7 contrôles sur 7) puis sur `main` (run 48879939912).
- PR 4 (documentation seulement) : CI verte sur la PR (7 contrôles sur 7) puis sur `main` (run 48884973288).
- PR 5 (L1.1) : 486 tests verts, couverture 96 %, 8 parcours E2E en local ; CI verte sur la PR (run 48903245158) puis sur `main` (run 48903506509).
- PR 6 (L1.2) : 552 tests verts, couverture 96,26 %, 12 parcours E2E en local ; CI verte sur la PR (run 48907246157) puis sur `main` (run 48907531197). Le job `e2e` lance gunicorn en fils d'exécution, comme l'image (D-028).
- PR 7 (préparatifs avant les données réelles) : 599 tests verts, 12 ignorés, couverture 96,40 % (`fildeau.py` 94 %) ; ruff, Bandit, shellcheck et Gitleaks (local) propres ; CI verte sur la PR (run 48912434352) puis sur `main` (run 48912853920).
- PR 8 (T111) : 634 tests verts, 12 ignorés, couverture 96,55 % ; ruff et Bandit propres ; CI verte sur la PR (run 48919842703) puis sur `main` (run 48920153122) ; relevé Trivy visible (job `build`) : 47 lignes, 11 failles distinctes, toutes élevées et sans correctif.
- PR 9 (T112, image minimale) : 634 tests verts, 12 ignorés, couverture 96,55 %, 12 parcours E2E ; ruff et Bandit propres ; CI verte sur la PR (run 48961505287) puis sur `main` (run 48961684253) ; contrôle Trivy bloquant sans `--ignore-unfixed` : relevé vide, aucune faille élevée ou critique ; test de fumée sans shell : 22 contrôles, 67 modules compilés chargés.
- Contrôles du socle sous Windows : les lancer avec `PYTHONUTF8=1` (sinon `test_preflight_has_no_uncaught_error` échoue sur l'encodage de la console : défaut de la factory).

Mettre à jour avant fin de session et compaction. Ne pas y copier de données ou de secrets.
