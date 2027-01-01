# ADR-0005 — Fusion et mise en ligne automatiques du dev partagé (complète ADR-0004)

Statut : accepté (décision D-078 de JP du 14.12.2026 ; mise en œuvre proposée par l'agent, sur délégation : « choix recommandés »), en service à la fusion de la PR 20 ; complète ADR-0004 (même remplacement sans interruption) et ADR-0002 (image désignée par son digest et vérifiée), sans rien changer sur le serveur
Date : 2026-12-14 ; auteur : Claude (session du lot, lancée par la session principale de JP) ; validateur : JP pour la décision (14.12.2026, en session Claude Code, par la session principale)

## Contexte et contraintes

Jusqu'ici, une livraison demandait deux attentes : la CI de la PR avant la fusion, puis la CI de `main` avant le bouton « Déployer le dev partagé ». Aucune session ne surveille la CI en boucle et l'application de bureau ne réveille une session que si un test échoue : chaque mise en ligne attendait une relance (environ un quart d'heure perdu avec la PR 19). Le 14.12.2026, JP a répondu « oui et oui » à deux questions : GitHub fusionne lui-même une PR dès que ses tests passent, une fois la revue faite ; GitHub met lui-même la nouvelle version en ligne sur le dev partagé dès que les tests de la version principale passent, la sauvegarde passant toujours d'abord, sans coupure, et une migration risquée attendant toujours son accord (D-078). Contraintes inchangées : données réelles durables, même image que la CI (digest et attestation), aucune interruption (D-071), dépôt et journaux publics (aucun hôte, adresse ni donnée).

## Options et compromis (coût, exploitation, sécurité, réversibilité)

- **Déclenchement `workflow_run` à la fin de la CI** : le fichier du workflow est toujours lu depuis `main`, jamais depuis une PR ; le run de la CI donne son événement, son résultat, sa branche et son dépôt, filtrés au niveau du job. Retenu.
- Déploiement appelé par la CI elle-même (`workflow_call` ou dernier job de `ci.yml`) : la CI des PR exécuterait le fichier qui porte l'environnement des secrets ; un oubli de condition suffirait à déployer depuis une PR. Écarté.
- Fusion automatique seule, bouton à la main : ne supprime qu'une attente sur deux ; JP a dit oui aux deux. Écarté.
- Service ou robot externe : coût, compte de plus, secrets ailleurs. Écarté.

## Décision et raisons

- **Fusion** : réglage « Allow auto-merge » du dépôt activé le 14.12.2026. La session d'un lot active la fusion automatique de sa PR (commit de fusion : `gh pr merge --auto --merge`) **seulement après une revue GStack propre**, puis termine son tour sans attendre la CI ; GitHub fusionne quand `CI Success` est vert. Protection de `main` inchangée (PR obligatoire, gate `CI Success`, branche à jour, administrateurs compris) ; la branche durable n'est pas supprimée à la fusion. Catégorie approuvée : la PR d'un lot ; une mise à jour de dépendance reste fusionnée à la main.
- **Mise en ligne** : `deploy.yml` part aussi à la fin du workflow « CI » sur `main` (`workflow_run`), avec l'action `deploy` seulement, si le run de la CI vient d'un `push`, a réussi, porte sur `main` et vient de ce dépôt : jamais pour une PR, un fork, une CI planifiée ou lancée à la main, ni un autre dépôt. Les entrées du bouton sont ignorées : jamais `deploy-maintenance` ni `rollback` automatiquement. Le bouton reste pour `deploy`, `rollback` et `deploy-maintenance`.
- **Mêmes contrôles qu'au bouton** : commit sur `main` et `CI Success` de GitHub Actions vert pour lui ; image retrouvée par son digest, attestation de provenance vérifiée ; sur le serveur, `fildeau deploy` : sauvegarde vérifiée d'abord, répétition, remplacement sans coupure (ADR-0004).
- **Jamais une version plus ancienne par-dessus une plus récente** : la mise en ligne automatique ne part que si son commit est encore la tête de `main` ; sinon, le résumé dit « Rien à faire » et le commit suivant part après sa propre CI. Version déjà en service (`/healthz`) : « Rien à faire » aussi.
- **Un seul déploiement à la fois** : groupe de concurrence `deploy-dev-partage` au niveau du job, commun au bouton et à la mise en ligne automatique, sans annuler celui qui tourne ; un run écarté par la condition (CI planifiée ou en échec) n'y entre pas. GitHub ne garde qu'un run en attente : un plus récent le remplace. **Remplacé le 01.01.2027 (D-874)** : depuis l'accord demandé avant la production (D-861), un job en attente gardait ce tour ; le verrou du serveur assure seul « une opération à la fois ».
- **Migration incompatible** : le serveur répond code 10 sans rien toucher ; le run échoue et son résumé le dit en clair (refaire la migration en deux temps, ou `deploy-maintenance` par le bouton, avec l'accord de JP et hors des heures de travail).
- **Site injoignable avant l'opération** : la mise en ligne automatique ne part pas, faute de preuve possible, et le résumé dit pourquoi ; le bouton continue avec un avertissement, comme avant.
- **Preuves dans le résumé du run** (aucune session ne le regarde en direct) : ligne `RESULT` du serveur ; sonde extérieure depuis GitHub (`/healthz` toutes les 200 ms au plus pendant l'opération : nombre de requêtes, toutes en 200 ou la coupure vue, temps de réponse, changement de version) ; contrôles après l'opération : `/healthz` donne le commit déployé, les pages protégées renvoient vers `/connexion/`, la page de connexion répond 200. Script sans dépendance : `scripts/deploy_probe.py`.
- **Dépôt et journaux publics** : le nom du site vient des secrets (`DEPLOY_DOMAIN`, facultatif, sinon `DEPLOY_HOST`) et n'est jamais écrit (secrets masqués par GitHub, sortie de la sonde jetée, erreurs nommées par leur seul type) ; aucune donnée lue, seulement des codes HTTP, des redirections et la version.
- **CI de `main` jamais remplacée** : le groupe de concurrence de la CI distingue désormais l'événement ; une CI planifiée ou lancée à la main ne peut plus annuler la CI en attente d'un push sur `main`, ce qui perdrait sa mise en ligne.

## Conséquences, risques et mesures compensatoires

- Toute fusion sur `main` part en ligne, mise à jour de dépendance comprise : la protection de `main` et la revue sont le seul filtre avant le dev partagé ; les garde-fous des données (sauvegarde, répétition, code 10) restent sur le serveur.
- Après chaque fusion, `main` porte un commit de fusion absent de la branche durable : avec la protection stricte, une PR en retard n'est jamais fusionnée, sans échec ni réveil. La session met donc la branche à jour (fusion de `origin/main`) avant d'activer la fusion automatique.
- La fusion automatique s'active avec le compte de JP (le `gh` des sessions), jamais avec le jeton `GITHUB_TOKEN` d'un workflow : une fusion faite avec ce jeton ne lance pas la CI de `main`, donc aucune mise en ligne.
- Une PR dont la fusion automatique est activée fusionne seule dès que `CI Success` est vert : l'activer seulement une fois la revue faite et ses points traités ; pousser ensuite un changement non revu demande de la désactiver d'abord (`gh pr merge --disable-auto`).
- Après un retour arrière, relancer la CI de `main` du commit retiré le remettrait en ligne : ne pas la relancer ; corriger par un nouveau commit.
- Le relevé d'un déploiement (run, `RESULT`, sonde, contrôles) n'est plus écrit par la session du lot, qui ne l'attend pas : il est fait au début du lot suivant, depuis le résumé du run (`docs/plans/current.md`, « Économie de crédits »). D'ici là, `LAST_DEPLOYED` peut être en retard : sans risque, le harnais migre alors depuis un état plus ancien.
- Nom du site : si `DEPLOY_HOST` est une adresse IP ou un autre nom que celui du certificat, la vérification TLS échoue et la mise en ligne automatique ne part pas (le résumé le dit) : JP pose alors le secret `DEPLOY_DOMAIN`.
- Échec en cours d'opération : comme au bouton, l'ancienne version reste ou est remise en service ; après correction, relancer le run ou utiliser le bouton.
- Un contrôle d'après coup en échec fait échouer le run alors que la version est en service : le tableau du résumé dit l'écart ; vérifier, corriger ou revenir en arrière.
- L'étiquette `dev-partage` (scan quotidien de l'image en service, SEC-08) est posée par la mise en ligne automatique comme par le bouton.

## Validation / preuve / mécanisme de rollback

Tests en CI : `tests/ops/test_deploy_workflow.py` (scripts des étapes avec `gh` et `ssh` simulés : choix de l'action, refus d'une version plus ancienne, version déjà en service, site injoignable, code 10, aucune donnée sensible dans le journal), `tests/ops/test_deploy_probe.py` (sonde et contrôles contre un faux site local) et `tests/ops/test_compose_contract.py` (déclencheurs, condition exacte du job, concurrence, permissions). Première mise en ligne automatique : la fusion de la PR 20, relue par la session principale dans le résumé de son run. Revenir au bouton seul : retirer le déclencheur `workflow_run` de `deploy.yml` par une PR et désactiver « Allow auto-merge » dans les réglages du dépôt ; rien ne change sur le serveur.

## Liens vers specs et ADR associés

D-078 et D-071 (`docs/project/decisions.md`), ADR-0004, ADR-0002, `docs/operations/runbook.md` (« Déployer »), `.github/workflows/deploy.yml`, `.github/workflows/ci.yml`, `scripts/deploy_probe.py`, `docs/plans/current.md`.
