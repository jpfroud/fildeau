# ADR-0004 — Déploiement et retour arrière sans interruption (révise ADR-0002)

Statut : accepté (exigence D-071 et exception `deploy-maintenance` approuvées par JP le 13.12.2026 ; détails de mise en œuvre proposés par l'agent sur délégation, relecture de JP en attente), en service depuis le 13.12.2026 ; révise la partie « déploiement » d'ADR-0002, dont le reste est inchangé ; déclenchement complété par ADR-0005 le 14.12.2026 (D-078 : la même opération part aussi automatiquement après la CI réussie de `main`, action `deploy` seule)
Date : 2026-12-13 ; auteur : Claude (session de JP, sur délégation : « choix recommandés ») ; validateur : JP pour l'exigence et l'exception (13.12.2026, en session Claude Code)

## Contexte et contraintes

D-071 : un déploiement ou un retour arrière ne doit pas interrompre le travail (ni page de maintenance, ni saisie perdue, ni déconnexion). Jusqu'ici, `fildeau deploy` arrêtait l'application pendant la sauvegarde, la migration et le démarrage : 18 s de page de maintenance au déploiement de la PR 15, davantage avec une migration. Les règles d'ADR-0002 restent : données réelles durables, sauvegarde vérifiée avant chaque déploiement, image par digest, un seul VPS et Docker Compose, aucune commande hors de `fildeau`.

## Options et compromis (coût, exploitation, sécurité, réversibilité)

- **Deux services Compose de la même image, `app` et `app-next`, et un aiguillage de Caddy par fichiers** : aucun outil à installer, bascule pilotée par `fildeau` et testée. Retenu.
- `docker compose up --scale app=2` ou une extension comme docker-rollout : outil de plus sur le serveur, arrêt de l'ancienne version moins maîtrisé. Écarté.
- Kubernetes ou Swarm : trop lourd pour un VPS et une application. Écarté.
- Rechargement de la configuration de Caddy à chaque bascule : ouvre l'API d'administration ou ajoute une étape qui peut échouer. Écarté : les fichiers d'aiguillage sont lus à chaque requête, sans rechargement (vérifié en local).
- Empreintes de la base avant et après la migration, application en marche : impossible, les utilisateurs écrivent. Contrôle déplacé sur la répétition (copie de la base), qui passe la même migration sur les mêmes données.

## Décision et raisons

- **Bascule** : `app-next` (profil Compose `rollout`) démarre la nouvelle version à côté de l'ancienne et doit répondre à `/healthz` avec la bonne version. Puis le fichier `state/switch/next` envoie les requêtes à `app-next` ; `app` (l'ancienne version) s'arrête en terminant ses requêtes en cours (gunicorn : 120 s au plus ; Compose attend 130 s) ; `app` redémarre sur la nouvelle version et doit être saine ; le fichier est retiré et `app-next` s'arrête de la même façon.
- **Caddy** : une requête qui ne joint aucune application attend et réessaie (toutes les 250 ms, 30 s au plus) au lieu d'échouer ; envoi de formulaire compris, puisque rien n'en est parti. Une connexion par requête : aucune connexion gardée ouverte vers une version qui s'arrête. Page de maintenance seulement si `state/switch/maintenance` existe, ou si l'application reste injoignable 30 s.
- **Sauvegarde vérifiée, application en marche** : `pg_dump` donne une image cohérente de la base ; le manifeste (comptages, empreintes) est calculé sur ce dump restauré dans une base temporaire, donc il correspond exactement à l'instantané ; les fichiers sont comparés avant et après, et la sauvegarde est refaite s'ils ont changé (3 essais). Une écriture dans la base pendant la sauvegarde ne demande pas de nouvel essai.
- **Répétition sur la copie** : la nouvelle image liste les migrations à passer et celles qui ne sont pas compatibles avec la version en service (suppression, renommage ou réécriture de données, champ obligatoire sans valeur par défaut en base, colonne modifiée qui refuserait une écriture de l'ancien code : devenue obligatoire, type changé, longueur ou précision réduite, valeur unique imposée ; même règle que le contrôle de la CI, `apps/core/migration_safety.py`). Les contraintes ajoutées restent admises : dans ce projet, elles portent sur des valeurs que seule la nouvelle version écrit, et la répétition vérifie les données existantes. Puis `migrate` sur la copie, avec empreintes avant et après : une donnée perdue arrête le déploiement (code 7) avant toute action sur le service.
- **Migration** : sur la vraie base, par la nouvelle image, pendant que l'ancienne version sert ; elle doit donc rester compatible avec elle (déjà exigé pour le retour arrière, désormais vérifié aussi au déploiement).
- **Migration incompatible** : déploiement refusé (code 10), sauf choix explicite `--maintenance` (action `deploy-maintenance` du bouton), refusé en semaine de 7 h à 19 h (heure suisse). La voie normale reste la migration en deux temps ; ce choix est une exception à la constitution (principe VI : migrations compatibles avec la version en service), approuvée par JP le 13.12.2026 à une condition : son accord explicite à chaque utilisation, noté avec la date dans le relevé du déploiement (exception datée et limitée, comme l'exige la gouvernance de la constitution). Il coupe le service : page de maintenance, sauvegarde finale application arrêtée, migration, empreintes comparées sur la vraie base, démarrage. Le retour vers la version remplacée est ensuite bloqué (`state/rollback-blocked`), puisqu'elle ne fonctionne pas sur le nouveau schéma. Une image antérieure à ce lot (compatibilité inconnue) est traitée comme incompatible. Le premier déploiement, sans version en service, prend ce chemin sans contrôle d'horaire : il n'y a rien à interrompre.
- **Retour arrière** : même bascule, précédée d'une sauvegarde vérifiée application en marche, sans répétition ni migration arrière.
- **Échecs** : avant la bascule, le service n'a pas changé. Pendant la bascule, l'ancienne version est remise en service et `app-next` arrêtée. En mode maintenance, une fois la migration commencée, la page de maintenance reste (base peut-être à moitié migrée : runbook). Un aiguillage resté posé par un déploiement interrompu est défait au déploiement suivant.

## Conséquences, risques et mesures compensatoires

- Pendant quelques secondes, l'ancienne et la nouvelle version servent ensemble sur le nouveau schéma : migrations additives seulement, suppressions en deux versions (règle d'ADR-0002, contrôlée en CI et sur la copie).
- Sessions en base et même clé secrète : pas de déconnexion, jeton CSRF toujours valable.
- Mémoire : deux applications (2 Go au plus chacune) pendant la bascule, sur un VPS de 8 Go.
- Une requête de plus de 120 s en cours sur la version qui s'arrête (gros envoi sur un réseau lent) est coupée ; l'utilisateur voit une erreur et renvoie. Rare : les photos font quelques Mo.
- Fichiers statiques à nom haché : une page chargée pile au moment d'un aiguillage peut demander la feuille de style de l'autre version et s'afficher sans elle ; un rechargement suffit, aucune donnée n'est en jeu.
- Une contrainte ajoutée (`AddConstraint`) n'est pas signalée comme incompatible : à vérifier en revue quand elle porte sur des valeurs que l'ancienne version écrit encore.
- Les données écrites entre la répétition et la vraie migration ne sont pas couvertes par le contrôle des empreintes. Risque faible : quelques secondes ou minutes d'écart, et seules des migrations compatibles passent sans maintenance.
- Première mise en place : l'étape `files` puis une recréation de Caddy (`fildeau compose up --detach caddy`, quelques secondes de coupure possibles, hors des heures de travail ; le 13.12.2026, la sonde externe n'a vu aucune erreur, une réponse retardée de 1,2 s). Ensuite, une modification de `Caddyfile` se recharge sans coupure (runbook, « Modifier Caddy »).

## Validation / preuve / mécanisme de rollback

Tests de la commande `fildeau` (ordre des étapes, aiguillage, échecs, refus, signaux, mode maintenance, retour arrière) et du contrat Compose et Caddy en CI ; `caddy validate` en CI. Preuve sur une instance locale jetable, données fictives : lectures et envois continus pendant un déploiement avec migration puis un retour arrière, sans erreur ni envoi perdu (relevé dans `docs/plans/current.md`). Sur le serveur : déploiement par le bouton sondé de l'extérieur toutes les 200 ms. Revenir à l'ancien fonctionnement : étape `files` depuis un commit antérieur, puis `fildeau compose up --detach caddy` hors des heures de travail ; les données ne sont pas touchées.

## Liens vers specs et ADR associés

ADR-0002 (déploiement et durabilité), `docs/project/decisions.md` (D-071), `specs/001-v1-intervention-complete/contracts/ops.md`, `docs/operations/runbook.md`, `deploy/caddy/Caddyfile`, `deploy/compose.yaml`, `deploy/bin/fildeau.py`, `apps/core/migration_safety.py`.
