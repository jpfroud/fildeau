# Runbook — dev partagé

Le dev partagé reçoit des **données réelles durables**. Règle absolue : jamais de remise à zéro, de suppression de volume ou de données de démonstration ; une sauvegarde vérifiée précède chaque déploiement. Le nom du serveur, son adresse et les accès sont dans la fiche « Exploitation » du dossier Drive privé, jamais dans ce dépôt public. Détail des commandes et des codes de sortie : [`contracts/ops.md`](../../specs/001-v1-intervention-complete/contracts/ops.md). La préproduction (lot T4), sur le même serveur, ne reçoit que des données fictives : « Préproduction ».

## Pour JP : l'essentiel (responsable de la maintenance)

- **Déployer** : **automatique** depuis le 14.12.2026 (D-078, ADR-0005). Une fois la PR fusionnée et la CI de `main` verte, GitHub met la nouvelle version en ligne tout seul : GitHub → Actions → « Déployer le dev partagé », run « Mise en ligne automatique après la CI de main ». Rien d'autre à faire : l'image est vérifiée, une sauvegarde vérifiée est faite avant toute migration, et l'ancienne version reste en service en cas d'échec. Le résumé du run donne les preuves : ligne `RESULT deploy ok …`, sonde extérieure (« Toutes en 200 : aucune coupure ») et contrôles (« Tout est conforme ») (détail : « Déployer »). **Sans interruption, à toute heure** (D-071, ADR-0004) : la nouvelle version démarre à côté de l'ancienne et la remplace une fois saine ; les utilisateurs ne voient rien. À la main, si besoin : même page, « Run workflow » sur `main`, action `deploy`.
- **Migration incompatible** (rare : le déploiement s'arrête avec le code 10 sans rien toucher ; la mise en ligne automatique échoue alors et le dit en clair) : action `deploy-maintenance` du bouton, jamais automatique, **avec l'accord de JP à chaque fois** (exception approuvée le 13.12.2026) et **hors des heures de travail** (en semaine avant 7 h ou après 19 h, heure suisse, ou le week-end ; refusée sinon). La page de maintenance s'affiche le temps de la migration, et le retour arrière vers l'ancienne version n'est plus possible ensuite (« Déployer », dernier point).
- **Revenir en arrière** : même bouton, action `rollback` : même remplacement sans interruption, sauvegarde d'abord, aucune migration arrière. Exercé en local sous charge ; sur le serveur, à essayer une fois, sans coût (`rollback`, puis `deploy` de la version en service).
- **Sauvegarder** : automatique chaque nuit et avant chaque déploiement, copiée hors du serveur. Une alerte par e-mail arrive si une sauvegarde échoue ou manque depuis 26 h, ou si l'application ne répond plus depuis 5 minutes. À la demande : `fildeau backup --tag <motif>`.
- **Vérifier la restauration** : automatique chaque dimanche depuis la copie hors du serveur (`restore-test`), sans toucher aux données en service. À la demande : `fildeau restore-test`.
- **Alertes et bilan** : un e-mail de Healthchecks arrive aussi, avec le motif écrit dedans, pour un disque rempli à 85 %, un certificat qui expire dans moins de 14 jours, des erreurs répétées du serveur, un contrôle de sécurité quotidien manquant ou une passe des notifications arrêtée depuis plus de 10 minutes (« Surveillance et alertes »). Un bilan du mois, en français simple, est écrit le 1er du mois dans la fiche « Exploitation » du Drive privé, onglet « Bilans mensuels » ([`bilan-mensuel.md`](bilan-mensuel.md)), jamais dans ce dépôt.
- **Exception de sécurité EXC-02** (approuvée par toi le 18.12.2026) : une faille mineure de la glibc, sans correctif de Debian pour l'instant, est tolérée par le contrôle de sécurité jusqu'au 17.01.2027. Rien à faire : la CI signale le correctif dès sa sortie, l'agent clôt alors l'exception (« Exceptions de Trivy ») ; sinon, réexamen avant cette date.
- **Double authentification** (lot T2, D-160 à D-169) : un code à 6 chiffres, donné par une application du téléphone, est demandé après le mot de passe. Obligatoire pour la Direction et le Bureau 7 jours après leur première connexion (ou leur première page, pour une session déjà ouverte) qui suit sa mise en ligne, facultative pour les techniciens. **Ton seul geste** : l'activer à ta prochaine connexion (profil → « Double authentification »), puis ranger les 10 codes de secours dans ton gestionnaire de mots de passe. Téléphone perdu : un code de secours, puis « Changer de téléphone » ; sans code de secours, la Direction réinitialise depuis la fiche du compte, et pour le dernier compte Direction, commande du serveur (« Comptes »). La clé Django protège ces secrets : ne la change qu'en suivant « Secrets ».
- **Boîte des bons** (lot F3, D-178) : le dépôt des bons à la main marche sans rien faire. Pour que les bons envoyés par e-mail arrivent seuls dans Fildeau : créer la boîte, puis sur le serveur `fildeau intake-setup` (mot de passe tapé au clavier, jamais dans une conversation), puis faire suivre les bons des régies à cette adresse (« Relève des bons »).
- **Notifications et urgences** (lot F2, D-210 à D-219) : rien à faire pour toi. La cloche marche sans rien sur le serveur ; les notifications sur les téléphones et les ordinateurs demandent des clés propres au serveur, créées une fois par la session principale (`fildeau push-setup`, jamais affichées), et l'alerte au bureau quand personne ne répond à une urgence part de la passe de la minute (« Notifications et urgences »).
- **Géolocalisation et véhicules** (lot F12, D-310 à D-319) : la carte du jour et les véhicules marchent sans rien faire (services publics gratuits, sans compte). **Les positions des véhicules restent coupées** tant que tes trois étapes ne sont pas faites : traceurs choisis avec le client, information écrite des employés et règlement, secret du fournisseur posé sur le serveur (« Positions des véhicules : activation »). Jamais de localisation des téléphones.
- **bexio** (lot F13, D-380 à D-389) : **désactivé** tant que tes étapes ne sont pas faites ; la référence de facture se saisit à la main comme aujourd'hui. Pour l'activer (« bexio : activation », dans l'ordre) : vérifier l'offre bexio du client et ses conditions, déclarer l'application dans le portail des développeurs de bexio, poser ses deux identifiants dans `config/bexio.env` (jamais collés dans une conversation), redéployer, puis la Direction du client relie bexio et choisit l'article des heures ; premier brouillon relu ensemble dans bexio.
- **Restaurer pour de vrai** : seulement avec ton accord explicite, en deux temps, jamais par un agent seul (« Restauration réelle »). Serveur perdu : « Restauration complète sur un nouveau serveur », chemin jamais répété en entier (essai proposé sur un serveur temporaire, coût à accepter).
- **Fichiers du serveur** (`deploy/`) : le déploiement (bouton ou automatique) ne livre que l'image. Après une fusion qui change `deploy/`, lancer l'étape `files` (commande en tête de `deploy/server/bootstrap.sh`), puis appliquer comme dit dans « Secrets » (dernier point). **Mise en place du déploiement sans interruption, une seule fois** : `files`, puis `fildeau compose up --detach caddy`, qui recrée Caddy avec l'aiguillage (quelques secondes de coupure : hors des heures de travail). Sans cela, `fildeau deploy` refuse (code 2) et ne touche à rien. Ensuite, une modification de Caddy se recharge sans coupure (« Modifier Caddy »).
- **Préproduction** (lot T4, D-240 à D-249) : une seconde copie de Fildeau sur le même serveur, avec sa base, ses fichiers et ses sauvegardes à part, **uniquement des données fictives**, joignable seulement par un tunnel SSH (ni domaine, ni certificat, sans coût). Une fois installée et activée par la session principale (« Préproduction : installation et bascule »), chaque mise en ligne passe d'abord par elle : même image, déploiement complet, puis les parcours essentiels de chaque rôle (connexion avec le code, menus, une demande fictive, refus du technicien, déconnexion). La production ne part que si tout passe ; sinon elle n'est pas touchée et le résumé du run le dit (« Si la préproduction bloque les mises en ligne »). Rien à faire pour toi au quotidien. **Tes décisions** : « Ce qui attend JP ».
- **Ce qu'il ne faut jamais faire** : voir « Interdits ». Nom du serveur, adresse et accès : fiche « Exploitation » du Drive privé.

## Vue d'ensemble

| Élément | Où |
|---|---|
| Services | `deploy/compose.yaml` : Caddy (HTTPS automatique, aiguillage, page de maintenance ; configuration dans `deploy/caddy/`), application (`app`, et sa copie `app-next` le temps d'une bascule), PostgreSQL 18 |
| Données | `/srv/fildeau/data/` (base, fichiers, certificats), montages de l'hôte : aucun volume Docker pour les données. Seul volume Docker : `fildeau_tmp`, le `/tmp` de l'application (fichiers temporaires des envois, sur le disque, jamais sauvegardé, D-067) |
| Configuration et secrets | `/srv/fildeau/config/.env` et `restic-password` (0600, hors Git) |
| Version en service | `/srv/fildeau/state/current` (précédente : `state/previous` ; `state/rollback-blocked` : version qui ne lit plus la base après une migration incompatible) |
| Aiguillage de Caddy (D-071) | `/srv/fildeau/state/switch/` : fichier `next` (requêtes vers `app-next` pendant une bascule), fichier `maintenance` (page de maintenance) ; posés et retirés par `fildeau`, lus à chaque requête |
| Sauvegardes | dépôt restic `/srv/fildeau/backups/restic` : chaque nuit à 02:30, avant chaque déploiement ; rétention 7 jours, 4 semaines, 12 mois |
| Copie hors du serveur (D-009) | dépôt restic sur un stockage objet S3 (OVHcloud, classe Standard, dans un autre centre de données que le serveur) : copie après chaque sauvegarde de la nuit, même rétention ; adresse et clés dans `config/offsite.env` (0600) |
| Test de restauration | chaque dimanche à 03:30 : restauration complète à part, depuis la copie hors du serveur (sinon le dépôt local) : base, fichiers, application démarrée, empreintes ; chronométrée, sans toucher au service |
| Surveillance (FR-054) | Healthchecks.io (offre gratuite) : alerte par e-mail si une sauvegarde échoue ou manque depuis plus de 26 h, ou si l'application ne répond plus depuis plus de 5 min ; motifs du contrôle « application » (disque, certificat, erreurs, contrôle quotidien, D-120) ; adresses de signal dans `config/monitor.env` (0600) ; service `fildeau-watch` |
| Relève des bons (lot F3) | minuteur `fildeau-intake.timer` toutes les 5 minutes, seulement si `config/intake.env` (0600) existe : conteneur éphémère de la version en service (« Relève des bons ») |
| Notifications et urgences (lot F2) | minuteur `fildeau-notifications.timer` chaque minute : alerte au bureau des urgences sans réponse, conteneur éphémère de la version en service ; clés des notifications web dans `config/push.env` (0600), lues par chaque conteneur de l'application (« Notifications et urgences ») |
| Préproduction (lot T4, spec 013) | `/srv/fildeau-preprod/` (marque `FICTITIOUS_DATA`) : `config/` (`.env`, `demo.env`, `restic-password`, 0600), `data/`, `state/`, `backups/` (sauvegardes locales seulement) ; projet Compose `fildeau-preprod`, mêmes fichiers d'exploitation que la production (`/srv/fildeau/deploy/`, commande `fildeau --preprod`) ; Caddy sur `127.0.0.1:8798` seulement ; aucune minuterie, aucune copie hors du serveur, aucune surveillance. Verrou commun aux deux instances : `/srv/fildeau/state/host-lock` |
| Journal | `sudo journalctl -t fildeau -t deploy-entry` (`deploy-entry` : refus de la porte SSH des déploiements) |

**Copie hors du serveur (D-009)** : **obligatoire avant les premières données réelles** ; tant qu'elle n'est pas faite (`RESULT backup ok … offsite=none`), une panne du disque emporte aussi les sauvegardes. Mise en place : section « Copie hors du serveur ».

Les commandes du serveur se lancent depuis le compte d'administration, sous l'utilisateur `deploy` :

```bash
sudo -iu deploy /srv/fildeau/bin/fildeau <commande>   # noté « fildeau <commande> » ci-dessous
```

Lancé en root (`sudo` sans `-iu deploy`), `fildeau` refuse (code 2) : les fichiers qu'il écrirait seraient illisibles par les sauvegardes et la surveillance, qui tournent sous `deploy`.

## Déployer

1. Deux départs, même suite :
   - **automatique** (D-078, ADR-0005) : à la fin de la CI d'un push vers `main` de ce dépôt (une fusion), si elle a réussi, « Déployer le dev partagé » part tout seul avec l'action `deploy` pour ce commit. Jamais pour une PR, un fork, une CI planifiée ou lancée à la main ; jamais `deploy-maintenance` ni `rollback`. Le résumé dit **« Rien à faire »** sans rien lancer si `main` a déjà avancé (le commit suivant part après sa propre CI : jamais une version plus ancienne par-dessus une plus récente) ou si cette version est déjà en service ;
   - **bouton** : GitHub → Actions → « Déployer le dev partagé » → Run workflow, branche `main`, action `deploy`. Commit vide : le dernier commit de `main`. Ou : `gh workflow run deploy.yml --ref main -f action=deploy`.
2. Le workflow vérifie que le commit est sur `main` et que `CI Success` est vert, lit la version en service (`/healthz`), retrouve l'image de la CI par son digest et vérifie son attestation de provenance.
3. Sur le serveur, `fildeau deploy`, sans interruption (D-071, ADR-0004) : sauvegarde vérifiée application en marche ; répétition sur une copie de la base (migrations compatibles avec la version en service, migration, empreintes identiques avant et après) ; migration de la vraie base pendant que l'ancienne version sert ; bascule : la nouvelle version démarre à côté (`app-next`), répond à `/healthz`, reçoit les requêtes ; l'ancienne termine ses requêtes en cours et s'arrête ; `app` repart sur la nouvelle version et reprend les requêtes. Une requête qui arrive pendant un passage attend un instant au lieu d'échouer. En cas d'échec, l'ancienne version reste ou est remise en service.
4. Le résumé du run porte ses preuves (ADR-0005), sans nom de serveur ni donnée :
   - la ligne `RESULT` du serveur : `RESULT deploy ok <digest> backup=<instantané> durations=pull=…,services=…,backup=…,rehearsal=…,migrate=…,switch=…` ;
   - « Sonde extérieure pendant l'opération » : `/healthz` interrogé depuis GitHub toutes les 0,2 s au plus, du début à la fin ; **« Toutes en 200 : aucune coupure »**, sinon la coupure vue (nombre, moment, type d'erreur) ; temps de réponse ; version avant puis après ;
   - « Contrôles après l'opération » : `/healthz` donne le commit déployé, les pages protégées renvoient vers `/connexion/`, la page de connexion répond 200 : **« Tout est conforme »**, sinon les écarts. Une coupure ou un écart fait échouer le run alors que la version est en service : vérifier, corriger ou revenir en arrière.

   Aucune coupure : mesuré en local sous charge, 0 erreur pendant un déploiement avec migration puis un retour arrière, puis sur le serveur à chaque déploiement (relevés dans `docs/plans/current.md`).
5. **Code 10** (migration incompatible avec la version en service : suppression, renommage, réécriture de données, champ rendu obligatoire, colonne rétrécie…) : rien n'a été touché. Soit la migration est refaite en deux temps (d'abord une version qui n'utilise plus la donnée, ensuite la migration, règle d'ADR-0002), soit, avec l'accord de JP, action `deploy-maintenance` hors des heures de travail : page de maintenance, sauvegarde finale application arrêtée, migration, empreintes comparées, démarrage. Après coup, **plus de retour arrière vers la version remplacée** (elle ne lit plus la base) : `fildeau` refuse le retour et le redéploiement de cette version ; en cas de problème, déployer un correctif. Ne jamais redéployer une version plus ancienne qu'elle. La mise en ligne automatique s'arrête aussi au code 10 : son run échoue et son résumé le dit en clair ; jamais de `deploy-maintenance` automatique.
6. **« Le site n'a pas répondu à GitHub »** (avant l'opération) : la mise en ligne automatique ne part pas, faute de preuve possible ; le bouton continue avec un avertissement. Motif « erreur TLS » ou « Adresse du site absente » : le secret `DEPLOY_HOST` n'est pas le nom du site (adresse IP, autre nom) ; JP pose le secret `DEPLOY_DOMAIN` (« Secrets »), puis relance le run (« Re-run all jobs ») ou lance le bouton. Autre motif : vérifier le site (« Incidents », alerte « application »).

Un seul déploiement à la fois, bouton et automatique confondus : celui qui tourne n'est jamais annulé ; un seul attend, et un plus récent remplace celui qui attend (le relancer s'il le faut). Si la connexion tombe, le déploiement va au bout sur le serveur ; relancer le bouton ensuite est sans risque (verrou, code 3 si le précédent tourne encore ; une bascule interrompue est défaite au déploiement suivant, qui remet d'abord la version en service seule). Préproduction activée : ses déploiements et ceux de la production partagent ce tour (`deploy-dev-partage`) ; un run plus ancien ne remet jamais une version plus ancienne par-dessus une plus récente (contrôle « `main` a avancé » au début de chaque étape). Si une fusion n'a pas été mise en ligne (run annulé ou remplacé) et qu'aucune fusion plus récente ne l'a emportée, relancer le bouton.

## Revenir à la version précédente

Bouton « Déployer le dev partagé » avec l'action `rollback`, ou `fildeau rollback`. Même bascule sans interruption que le déploiement, après une sauvegarde vérifiée ; aucune migration arrière : les migrations restent compatibles avec la version précédente (vérifié en CI et à la répétition). Refusé après une migration incompatible (voir « Déployer », point 5). Retour à une version d'avant la double authentification (lot T2) : le temps du retour, chacun se connecte avec le seul mot de passe ; ses tables restent (rien n'est perdu) et tout reprend au déploiement suivant, codes, délais et codes de secours compris. Ensuite, ne pas relancer la CI de `main` du commit retiré : sa réussite le remettrait en ligne automatiquement (D-078) ; corriger par un nouveau commit, que sa fusion mettra en ligne. Retour à une version d'avant le bon de travail signé (lot F1) : elle termine encore les interventions sans signature (sa page de fin) ; rien n'est perdu (passages, signatures, objets, étiquettes et phrases types restent dans la base et reviennent avec la version suivante) ; les heures et le matériel saisis pendant le retour porteront « Ajouté après le dernier passage ». À éviter tant que des techniciens travaillent, sauf panne ; le compte rendu du retour le dit. Retour à une version d'avant les groupes de discussion (lot F10) : groupes, messages et fichiers restent dans la base et reviennent avec la version suivante ; le menu « Groupes de discussion » mène de nouveau à la page « Bientôt dans Fildeau » ; les notifications des groupes restent dans la cloche avec leur texte (« 3 nouveaux messages »), sans lien, et rien ne part vers les appareils (lecture tolérante des types, D-270, depuis la PR 42). Un retour plus loin, vers une version d'avant la PR 42 : la page « Notifications » d'une personne qui a reçu une notification d'un groupe depuis moins de 90 jours ne s'ouvre plus (la cloche compte toujours juste) ; redéployer une version récente dès que possible. Le compte rendu du retour le dit.

### Retour arrière exercé : préproduction, puis production (lot T4)

- **En préproduction, sans risque** (une fois la préproduction installée) : bouton « Déployer le dev partagé », action `rollback`, cible `preprod` (`gh workflow run deploy.yml --ref main -f action=rollback -f target=preprod`). Seul le job de la préproduction tourne : sauvegarde vérifiée, version précédente remise sans interruption, pas de parcours après un retour arrière. La production n'est pas touchée : sa version, dans le résumé, ne change pas. Puis `deploy` avec la même cible, pour revenir à la version de `main`. Comme en production, le retour vers une version remplacée par une migration incompatible est refusé.
- **En production** : cible `production` (par défaut). Le retour arrière va **directement** en production, sans passer par la préproduction (réparer au plus vite), que la préproduction soit activée ou non. Jamais automatique.
- **Exercice en production**, une fois, par la session principale, hors des heures de travail (la version précédente peut ne pas avoir les écrans du dernier lot) : `rollback`, puis `deploy` du commit en service. Preuves de tout déploiement (D-071) : sonde « Toutes en 200 : aucune coupure », version qui change puis revient, contrôles « Tout est conforme ». Relevé daté dans `docs/plans/current.md` ; jusque-là, la mention « à essayer une fois » de « Pour JP : l'essentiel » reste.

## Préproduction (lot T4, spec 013, D-240 à D-249)

Seconde instance de Fildeau sur le même serveur, pour essayer chaque version avant la production : **données fictives seulement**, joignable par un tunnel SSH seulement. Même commande que la production, avec l'option `--preprod` (notée « fildeau --preprod <commande> » ci-dessous) :

```bash
sudo -iu deploy /srv/fildeau/bin/fildeau --preprod <commande>
```

- **Admises** : `deploy` (maintenance comprise, à toute heure : personne n'y travaille), `rollback`, `backup` (locale seulement, `offsite=none`), `compose`, `db-mode`, et deux commandes propres à la préproduction, refusées en production : `check` (parcours essentiels de chaque rôle : `RESULT check ok steps=<n> durations=check=<s>`) et `reset` (« Remettre la préproduction à neuf »). Toutes les autres (`offsite-setup`, `monitor-setup`, `watch`, `intake-*`, `push-setup`, `notifications-tick`, `restore-test`, `recurring-requests`) sont refusées (code 2).
- **Garde-fous** : chaque commande exige la bonne marque (`PROTECTED_DATA` en production, `FICTITIOUS_DATA` en préproduction, jamais les deux) et le bon projet Compose ; sinon `RESULT … failed step=environment`, code 2, rien n'est fait. Chaque déploiement de la préproduction vérifie d'abord, dans la version en service, que tous les comptes sont fictifs (nom en `.demo`) : sinon `RESULT deploy failed step=fictitious`, code 2, avant toute sauvegarde.
- **Un remplacement à la fois sur le serveur** : `deploy`, `rollback`, `reset`, `db-mode`, `check` et `restore-test` prennent un verrou commun aux deux instances. Pris ailleurs : code 3, rien n'est fait ; attendre la fin de l'autre opération, puis relancer.
- **Mémoire** : application limitée à 768 Mo et base à 512 Mo ; avec la production en plein remplacement, 6,25 Go de limites sur les 8 Go du serveur (mémoire réelle relevée à l'installation, étape 10).
- **Parcours essentiels** (`check`, après chaque déploiement de la préproduction) : connexion de la Direction, du Bureau et d'un technicien (mot de passe, puis code à 6 chiffres), chaque lien des menus de l'accueil, feuilles de style et scripts, une demande fictive créée puis relue (Bureau), refus du suivi des interventions au technicien, déconnexion. Échec : `RESULT check failed step=<rôle>:<étape> status=<code>`, code 14. Rien d'autre n'est écrit : ni contenu de page, ni identifiant, ni adresse.

### Préproduction : installation et bascule

Étapes du serveur, faites par la session principale **hors des heures de travail** (en semaine avant 7 h ou après 19 h, heure suisse, ou le week-end ; relever l'heure d'abord : `TZ=Europe/Zurich date` sur le serveur). Chaque étape s'arrête au premier écart. La production reste servie pendant toute l'installation : aucun de ses services n'est recréé. Contrôles détaillés : [`quickstart.md`](../../specs/013-preprod-prod/quickstart.md), §4.

1. **Empreintes, puis étape `files`** : d'abord `sudo grep -cE '^(COMPOSE_PROJECT_NAME|FILDEAU_DATA_PROTECTED|FILDEAU_DB_RUNTIME_)' /srv/fildeau/config/.env` doit afficher `0` (un compte, aucune valeur : sinon, après l'étape `files`, chaque commande de la production, minuteries comprises, serait refusée à `step=environment` ; retirer ces lignes d'abord). Puis `fildeau compose config --hash '*'` (noter les lignes de `db` et `caddy`), étape `files` (commande en tête de `deploy/server/bootstrap.sh`) : `RESULT files ok <commit>` ; puis de nouveau `fildeau compose config --hash '*'` : mêmes empreintes pour `db` et `caddy`. La sonde extérieure de la production ne voit aucune coupure. Puis `fildeau backup` : `RESULT backup ok` (les contrôles que chaque commande fait désormais, réglages et montages des conteneurs, acceptent la production ; un refus `step=environment`, code 2, bloquerait aussi la sauvegarde de la nuit et les mises en ligne). Retour : l'étape `files` du commit précédent, mêmes empreintes contrôlées.
2. **`bootstrap.sh preprod`** : même commande que l'étape `files`, avec `preprod` à la place de `files "$d/deploy" <commit>`. Attendu : `RESULT preprod ok` ; `/srv/fildeau-preprod` avec `FICTITIOUS_DATA`, sans `PROTECTED_DATA` ; `config/.env` et `config/demo.env` en 0600 (secrets tirés sur le serveur, jamais affichés). Refus si Docker est plus ancien que 28 ou si `DOCKER_INSECURE_NO_IPTABLES_RAW` est posée : le port local de la préproduction serait joignable depuis le réseau. Mettre Docker à jour redémarre tous les conteneurs, donc coupe le service : hors des heures de travail, sauvegarde vérifiée d'abord, et le compte rendu le dit. Retour : `fildeau --preprod compose stop` ; rien de la production n'est touché (avant le premier déploiement, seuls `stop`, `ps` et `logs` sont admis par `fildeau compose` : D-320).
3. **Premier déploiement**, base de la préproduction encore vide : `fildeau --preprod deploy <digest en service>` (le digest est dans `/srv/fildeau/state/current`), puis `fildeau --preprod reset`, puis `fildeau --preprod check`. Attendu : trois lignes `RESULT … ok`, et `docker ps` donne les mêmes heures de démarrage qu'avant pour `fildeau-caddy-1` et `fildeau-db-1`. Un premier déploiement en échec laisse la base et Caddy de la préproduction démarrés, sans version en service : `fildeau --preprod compose ps`, `logs` et `stop` restent possibles ; après la correction, relancer la même commande : elle reprend depuis le début (sauvegarde, répétition, puis les migrations qui restent). Essai du 19.12.2026 : échec à `step=backup` (code 6), les empreintes se connectaient sous le rôle d'exécution, encore absent de la base neuve ; corrigé par D-320 (elles passent par le propriétaire des tables).
4. **Tour des modes de la base**, répétition de la procédure prévue pour la production (« Rôles de la base en deux temps ») : la préproduction s'installe en `protected` ; `fildeau --preprod db-mode runtime`, puis `single`, `runtime` et `protected`, chacun suivi de `fildeau --preprod check`. Attendu : quatre `RESULT db-mode ok mode=<mode> …` et des parcours `ok` après chaque passage.
5. **Isolement** : `ss -ltn` montre la préproduction sur `127.0.0.1:8798` seulement ; depuis le poste, sans tunnel, le port 8798 du serveur ne répond pas ; `docker network ls` montre des réseaux distincts ; `fildeau --preprod intake-fetch` et `fildeau --preprod offsite-setup --endpoint https://s3.exemple.test --region essai --bucket essai` donnent le code 2 et `RESULT <commande> failed step=<commande>` (arguments factices : sans eux, argparse refuse `offsite-setup` avant le contrôle de l'instance, avec le même code mais sans la ligne `RESULT`).
6. **Tunnel** : « Ouvrir la préproduction », connexion de `bureau.demo` avec son code.
7. **Seconde clé de déploiement et environnement `preprod`**, depuis le poste de JP, par la session principale :
   - clé générée sur le poste, sans phrase de passe : `ssh-keygen -t ed25519 -N '' -C fildeau-preprod -f <dossier temporaire>/fildeau-preprod` ;
   - environnement GitHub `preprod`, réservé à `main`, sans approbation (la préproduction n'attend jamais) : `echo '{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}' | gh api -X PUT 'repos/{owner}/{repo}/environments/preprod' --input -`, puis `gh api -X POST 'repos/{owner}/{repo}/environments/preprod/deployment-branch-policies' -f name=main -f type=branch` ;
   - secrets de l'environnement `preprod` : `DEPLOY_SSH_KEY`, la clé privée (`gh secret set DEPLOY_SSH_KEY --env preprod < <dossier temporaire>/fildeau-preprod`) ; `DEPLOY_HOST` et `DEPLOY_KNOWN_HOSTS`, mêmes valeurs que dans `dev-partage` (fiche « Exploitation », `known_hosts` déjà vérifié) ; `DEPLOY_DOMAIN` seulement s'il existe dans `dev-partage` ;
   - sur le serveur, même commande que l'étape `files`, avec `deploy-key --preprod '<clé publique>'` : `RESULT deploy-key ok preprod`. La ligne de la production est gardée ; la nouvelle ne lance que `deploy-entry --preprod` (préproduction seulement : `deploy`, `rollback` et `check`). Une même clé pour les deux instances est refusée. Une ligne non reconnue ou en double dans `authorized_keys` (fin de ligne Windows, commentaire de deux mots, autre clé) arrête la commande sans rien écrire (`ligne(s) non reconnue(s) ou en double`, puis `clé non installée`) : regarder le fichier (`sudo cat ~deploy/.ssh/authorized_keys`, des clés publiques seulement), remettre la ligne de la production dans sa forme (`restrict,command="/srv/fildeau/bin/deploy-entry" ssh-ed25519 <clé> <commentaire d'un mot>`), puis relancer ;
   - puis effacer la clé privée du poste : elle ne sert que dans GitHub.

   Retour : environnement `preprod` supprimé dans GitHub (la ligne du serveur, limitée à la préproduction, ne sert plus), ou `deploy-key --preprod` avec une nouvelle clé.
8. **Activation, puis essais** : `gh variable set PREPROD_ENABLED --body true` (`true` exactement : `false` ou une variable absente laissent la production seule et le bouton refuse la cible `preprod` ; toute autre valeur arrête chaque mise en ligne, « Valeur de PREPROD_ENABLED non reconnue »). Aussitôt, essais par le bouton, cible `preprod` : `deploy`, puis `rollback`, puis `deploy` (`gh workflow run deploy.yml --ref main -f action=<action> -f target=preprod`). Attendu : trois runs verts, les lignes `RESULT` de la préproduction dans le résumé, la version de la production inchangée. Un essai en échec : `gh variable delete PREPROD_ENABLED` tout de suite (les fusions reprennent le chemin d'avant), corriger, puis recommencer cette étape. Ensuite, la mise en ligne suivante (fusion, ou bouton `deploy` du commit en service) passe par la préproduction, puis par la production. Le résumé montre la route (« préproduction (déploiement, parcours essentiels), puis production »), les lignes `RESULT` et `RESULT check` de la préproduction, « Même image que celle essayée en préproduction », puis la production comme aujourd'hui, avec une sonde sans erreur. Durée ajoutée attendue : moins de 5 minutes.
9. **Échec provoqué** : un compte non fictif créé en préproduction (`fildeau --preprod compose run --rm --no-deps app python manage.py create_account --username essai --role bureau`, mot de passe tapé au clavier), puis bouton `deploy`. Attendu : refus de la préproduction à l'étape `fictitious` (code 2), run en échec, « Production : non essayée », version de la production inchangée. Puis `fildeau --preprod reset` et `check` : `ok`.
10. **Retour arrière exercé en production et mémoire** : « Retour arrière exercé » ; pendant un remplacement de la production, `free -m` et `docker stats --no-stream` : au moins 1 Go doit rester libre pour le système, sinon « Serveur plus grand ».

**Après une mise à jour de Docker** (sauvegarde vérifiée d'abord, hors des heures de travail : elle redémarre les conteneurs) : refaire le contrôle de l'étape 5 (`ss -ltn`, essai du port 8798 depuis le poste sans tunnel) ; la version et les options du démon ne sont vérifiées qu'à l'installation.

**Retour en arrière de la bascule** : `gh variable delete PREPROD_ENABLED`. La mise en ligne reprend le chemin d'avant (production seule, « Préproduction : non activée » dans le résumé). La préproduction peut rester arrêtée (`fildeau --preprod compose stop`) sans gêner la production.

### Ouvrir la préproduction

1. Depuis le poste, avec le compte d'administration du serveur (nom et compte : fiche « Exploitation » du Drive privé) : `ssh -N -L 8798:127.0.0.1:8798 <administrateur>@<serveur>`. Le tunnel reste ouvert tant que la commande tourne.
2. Navigateur du même poste : http://localhost:8798. Il doit accepter les cookies, « sécurisés » compris (les navigateurs courants les acceptent sur `localhost`).
3. Comptes fictifs : `direction.demo`, `bureau.demo`, `technicien.demo`, etc. Mot de passe commun et secrets des codes à 6 chiffres (Direction et Bureau) : `sudo cat /srv/fildeau-preprod/config/demo.env` sur le serveur ; saisir le secret à la main dans une application d'authentification (« clé de configuration »). Ne jamais les coller dans une conversation ni un ticket : ils ouvrent la préproduction.

On n'y voit que des données fictives ; ce qu'on y saisit disparaît à la remise à neuf suivante.

### Remettre la préproduction à neuf

`fildeau --preprod reset`, **à la main seulement**, jamais automatique : arrête l'application, recrée la base de la préproduction, la migre, pose les rôles du mode en cours, recharge les données fictives (`seed_demo` avec les secrets de `config/demo.env`, puis `seed_demo_staff`, `seed_demo_planning`, `seed_demo_worksites` et `seed_demo_hours`) et redémarre l'application. Attendu : `RESULT reset ok accounts=<n> durations=…`, puis `fildeau --preprod check` : `ok`. Refusée sans `--preprod`, sans la marque `FICTITIOUS_DATA` ou avec `PROTECTED_DATA`, hors du projet `fildeau-preprod`, ou sans version en service (premier déploiement d'abord).

Quand : après l'échec provoqué, un compte non fictif signalé (`step=fictitious`, ou `RESULT check failed step=comptes`), ou des données fictives abîmées par un essai. Les fichiers joints fictifs restent, sans ligne en base.

Échec en cours de route : `RESULT reset failed step=<étape>`. La préproduction reste arrêtée ; rien n'est perdu (données fictives) ; les mises en ligne échouent à ses parcours, donc la production attend. Relancer `reset`, qui repart du début. Code 3 : une autre opération tient le verrou de l'hôte ; attendre, puis relancer.

### Si la préproduction bloque les mises en ligne

Une préproduction en échec arrête la mise en ligne : la production n'est pas touchée, et le résumé du run dit « Production : non essayée ». Lire la section « Préproduction » du résumé :

- `RESULT deploy failed step=<étape>` : comme pour la production (« Incidents »). `step=fictitious` : un compte non fictif, « Remettre la préproduction à neuf ». Code 10 à `step=rehearsal` : migration incompatible, comme en production (« Déployer », point 5). Refus sur le journal en mode `protected` : « Journal protégé et migration de données » ;
- `RESULT check failed step=<rôle>:<étape> status=<code>` (par exemple `bureau:demande status=500`) : un parcours essentiel échoue, c'est le rôle de la préproduction. La version a un défaut : la corriger par un nouveau commit, que sa fusion mettra en ligne. Si la version n'est pas en cause (préproduction abîmée) : « Remettre la préproduction à neuf », puis relancer le run ;
- code 3 : une autre opération tenait le verrou de l'hôte (son nom est au journal du serveur : `journalctl -t fildeau --since today | grep 'en cours sur le serveur'`) ; relancer le run après sa fin ;
- « Image différente de celle essayée en préproduction » : relancer le bouton ; les deux étapes repartent avec la même image.

**En urgence**, quand un correctif doit partir en production alors que la préproduction échoue pour une raison qui ne tient pas à la version, **avec l'accord de JP** : `gh variable delete PREPROD_ENABLED`, bouton `deploy` (production seule, comme avant la bascule, mêmes preuves), puis `gh variable set PREPROD_ENABLED --body true` dès la fin du run, et relevé dans `docs/plans/current.md` (date, motif, run). Jamais pour faire passer une version dont les parcours échouent.

## Modifier Caddy

La configuration de Caddy est dans `/srv/fildeau/deploy/caddy/` (`Caddyfile`, `maintenance.html`), installée par l'étape `files` ; les anciens `deploy/Caddyfile` et `deploy/maintenance.html` du serveur ne servent plus. Après une étape `files` qui la change (le journal de l'étape le signale), recharger sans coupure :

```bash
sudo -iu deploy /srv/fildeau/bin/fildeau compose exec caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
```

Une configuration invalide est refusée et l'ancienne reste active. Les envois en cours continuent pendant le rechargement (essai local du 22.12.2026, Caddy 2.11.9). Un changement du service `caddy` dans `compose.yaml` (ports, montages, image) demande en revanche `fildeau compose up --detach caddy`, qui recrée Caddy : quelques secondes de coupure, hors des heures de travail.

## Sauvegarder et vérifier

- Sauvegarde à la demande (par exemple avant une intervention) : `fildeau backup --tag avant-intervention`. Elle est ensuite copiée hors du serveur, comme celle de la nuit : `RESULT backup ok <instantané> offsite=ok`. Copie en échec : code 9 et alerte ; l'instantané local, vérifié, reste.
- Test de restauration à la demande : `fildeau restore-test` (copie hors du serveur si elle est configurée ; `--source local` pour le dépôt du serveur). Il restaure le dernier instantané dans `/srv/fildeau/restore-test/`, le charge dans un PostgreSQL temporaire en mémoire, y démarre l'application de la version en service (réseau Docker interne, aucun port ouvert), attend `/healthz`, puis compare comptages et empreintes au manifeste. Résultat : `RESULT restore-test ok <instantané> source=<offsite|local> tables=<n> files=<n> durations=restore=…,database=…,app=…,check=…,restore-test=<total en s>`. En échec : alerte. Objectif : moins de 2 heures (SC-006) ; mesuré le 12.12.2026 sur le serveur : 12 s.
- Empreinte des fichiers (D19, D-124) : la sauvegarde de la nuit relève toujours l'empreinte complète des fichiers (chemin, taille et contenu) et note sa durée (`state/files-fingerprint-seconds` : toute la commande d'empreinte, démarrage du conteneur et comptage des tables compris ; toute sauvegarde à empreinte complète la note, déploiement compris). Si elle a pris plus de 20 s, les sauvegardes des déploiements et des retours arrière ne relèvent plus que le chemin et la taille, pour ne pas allonger la mise en ligne (journal : « empreinte des fichiers légère (chemin et taille) … ») ; le test de restauration compare selon l'empreinte de l'instantané.
- Minuteries et services : `systemctl list-timers 'fildeau-*'` ; dernier passage : `systemctl status fildeau-backup fildeau-restore-test fildeau-watch`.

**Perte de données maximale** : depuis la dernière sauvegarde, donc au plus un jour, sauf sauvegarde faite avant une intervention.

### Effacement de la nuit (durées de conservation)

`purge_expired` passe avant la sauvegarde de la nuit (`fildeau-backup.service` lance `fildeau purge`, `ExecStartPre=-` : un échec n'empêche pas la sauvegarde ; `fildeau purge` sort alors en code 15 avec les applications en cause au journal, et le motif « effacement » de la surveillance alerte quand le dernier effacement réussi a plus de 50 heures, soit deux nuits manquées, revue de sécurité du lot F12). Une ligne par application : `journalctl -u fildeau-backup --since today`.

- Sessions expirées et traces de connexion (`django-axes`) de plus de 90 jours : « Sessions expirées supprimées ; <n> trace(s) ancienne(s) supprimée(s). »
- Notifications (spec 004, D-212) : celles de plus de 90 jours, lues ou non, et les appareils des comptes désactivés : « Notifications effacées : <n> ; appareils retirés : <n>. »
- Employés (D-075, D-186) : sans durée choisie par la Direction (page « Congés / Vacances »), seules les photos des comptes désactivés sont effacées (« aucune durée de conservation choisie, aucune absence ni demande effacée ») ; avec une durée (2, 3, 5 ou 10 ans après le dernier jour) : demandes de congé, absences du planning et droits annuels plus anciens, nombres au journal (`staff.purge`). Le journal garde les dates des absences et des congés effacés (TM-020, R20).
- Bons reçus (lot F3, spec 009, D-177) : les bons classés « Sans suite » depuis plus de 90 jours, avec leur fichier (effacé une fois la suppression enregistrée), et les fichiers de `media/bons-recus/` de plus de 2 jours qu'aucun bon ne nomme (écrits juste avant une interruption). Les autres bons restent (« À traiter », « Demande créée », « Rattaché »). « Bons reçus : <n> bon(s) sans suite de plus de 90 jours effacé(s) ; <n> fichier(s) sans ligne effacé(s). » (aucune ligne quand rien n'est effacé) ; au journal de l'application, `bon.purge` avec le nombre de bons.
- Groupes de discussion (spec 012, D-238) : rien n'est effacé ; messages et fichiers sont gardés tant que le groupe existe, même archivé (fichiers dans `media/discussions/`, sauvegardés comme les autres). Un message retiré par son auteur perd tout de suite son texte et ses fichiers.
- Entretiens périodiques (lot F14) : rien n'est effacé.
- Documents de la rubrique (spec 016, FR-027) : aucune durée de conservation, rien n'est effacé la nuit. Un document retiré par le bureau garde sa ligne et son journal (qui, quand, quel document) ; son fichier est effacé juste après l'enregistrement du retrait. Un effacement impossible ne fait pas échouer le retrait : il reste noté au journal de l'application (« Fichier d'un document retiré non effacé », avec le chemin interne seulement).
- Géolocalisation (lot F12, D-318, FR-027, FR-034) : les positions des véhicules d'un jour de plus de 30 jours (une nuit manquée est rattrapée la suivante ; une position restaurée de plus de 30 jours n'est jamais montrée et s'efface la nuit suivante) et les adresses converties en coordonnées qui n'ont servi à aucun lieu depuis 13 mois (aucun nom) : « Géolocalisation : <n> position(s) et <n> adresse(s) convertie(s) effacée(s). » (aucune ligne quand les deux nombres sont nuls). Véhicules, traces de leurs alertes et réglage de la réception : gardés, jamais effacés.
- Rien d'autre : aucune donnée métier n'est effacée sans une règle écrite et sa décision. Liste relue le 19.12.2026 (lot F12) contre `apps/core/management/commands/purge_expired.py` et les crochets `purge_expired()` des applications (`apps/intake`, `apps/notifications`, `apps/staff`, `apps/fleet`, seuls à en avoir un). La préproduction (données fictives) n'a pas de sauvegarde de nuit, donc pas d'effacement de la nuit.

### Restauration réelle

Remplacer les données en service est une opération destructive : en deux temps, **avec l'accord explicite de JP**, jamais par un agent seul. Elle n'est pas encore scriptée. Principe : application arrêtée (page de maintenance) ; sauvegarde de l'état actuel si la base répond ; instantané choisi restauré dans une **nouvelle** base à côté de l'actuelle et vérifié contre son manifeste ; bascule, fichiers remis en place, redémarrage ; l'ancienne base est gardée jusqu'à validation. Manifeste d'un instantané pris par un déploiement avec l'empreinte légère (`"mode": "light"`, D-124) : ses fichiers se vérifient par chemin et taille seulement (`light_files` de `deploy/bin/fildeau.py`) ; préférer un instantané de la nuit, à empreinte complète, s'il convient.

## Copie hors du serveur (D-009)

Mise en place, une fois, par JP (aucune clé ne passe par une conversation) :

1. Espace client OVHcloud, Public Cloud, Object Storage : créer un conteneur d'objets S3, classe **Standard**, déploiement **1-AZ**, dans une région en France **autre que celle du serveur** ; activer le versionnement (un fichier effacé reste récupérable) et, dans l'onglet « Lifecycle » du conteneur, une règle sur tous les objets : expiration des versions non courantes après 30 jours, suppression des marqueurs de suppression expirés et des envois incomplets après 7 jours, **aucune opération sur les versions courantes**. Sans cette règle, les données élaguées chaque nuit par restic resteraient stockées et facturées sans fin, données personnelles comprises. Noter son nom, sa région et son adresse S3 (endpoint), affichés sur sa page.
2. Créer un utilisateur Object Storage avec le droit de lecture et d'écriture sur ce conteneur, et ses clés (clé d'accès, clé secrète).
3. Sur le serveur : `sudo -iu deploy /srv/fildeau/bin/fildeau offsite-setup --endpoint https://<adresse S3> --region <région> --bucket <nom>`. Les deux clés sont demandées au clavier ; rien ne s'affiche. La commande vérifie l'accès, crée le dépôt restic distant (même mot de passe restic, même découpage que le dépôt local), copie les instantanés et vérifie la copie : `RESULT offsite-setup ok snapshots=<n>`. Clés refusées ou stockage injoignable : rien n'est enregistré, code 9.
4. Puis `fildeau restore-test` : restauration complète depuis la copie.

Changer de clés : relancer `offsite-setup` avec les nouvelles. Coût : moins de 1 € HT par mois pour ces volumes (stockage facturé au Go, trafic sortant et requêtes gratuits).

Limite connue : les clés sont sur le serveur. Un serveur compromis pourrait effacer la copie ; le versionnement protège d'un effacement simple, pas d'un attaquant qui supprime aussi les anciennes versions. Mesure plus forte, à étudier : verrouillage des objets (Object Lock) ou clé sans droit d'effacement.

## Surveillance et alertes (FR-054)

Service externe : Healthchecks.io, offre gratuite (20 contrôles). Les alertes partent par e-mail vers l'adresse choisie par JP, responsable de maintenance (D-013) ; elle n'est pas dans Git. Deux contrôles :

| Contrôle | Réglage | Alerte |
|---|---|---|
| Fildeau sauvegarde | période 1 jour, délai de grâce 2 heures | aucune sauvegarde réussie depuis plus de 26 h ; tout de suite si une sauvegarde, sa copie hors du serveur ou un test de restauration échouent (signal `/fail`) |
| Fildeau application | période 1 minute, délai de grâce 5 minutes | l'application ne répond plus depuis plus de 5 min, ou le serveur est arrêté (plus aucun signal) |

Mise en place, une fois, par JP : créer le compte et les deux contrôles, puis sur le serveur `sudo -iu deploy /srv/fildeau/bin/fildeau monitor-setup`. Les deux adresses de signal (`https://hc-ping.com/…`) sont demandées au clavier, rien ne s'affiche, et sont rangées dans `config/monitor.env` (0600) : `RESULT monitor-setup ok app=ok`. Le contrôle des sauvegardes reçoit son premier signal à la sauvegarde de la nuit suivante.

Le service `fildeau-watch` interroge chaque minute `https://<domaine>/healthz` depuis le serveur (HTTPS, certificat et Caddy compris) et n'envoie le signal que si l'application répond « ok ». Le journal ne note que les changements (« application joignable », « injoignable »). Limite : une panne du seul réseau entrant du serveur, rare, n'est pas vue. Un serveur arrêté l'est : il n'envoie plus aucun signal.

### Motifs d'alerte du contrôle « application » (D-120, D-121)

Sans nouveau contrôle ni coût, `fildeau-watch` signale aussi les motifs ci-dessous dans ce même contrôle. L'application répond, mais le signal de la minute devient un échec (`/fail`) dont le texte, en français, donne chaque motif et sa mesure ; l'e-mail « DOWN » de Healthchecks le montre (« Last Ping Body »). Healthchecks n'écrit qu'au changement d'état : un motif qui dure ne renvoie pas d'e-mail, et l'e-mail « UP » arrive quand plus aucun motif n'est constaté. Le journal note les motifs à chaque changement (`alerte envoyée : disque, …`). Tant qu'un motif dure, le contrôle reste « down » : une panne de l'application pendant ce temps ne renvoie pas d'e-mail ; traiter le motif sans attendre.

| Motif | Alerte | Mesure | Que faire |
|---|---|---|---|
| Disque | dès 85 % (fin sous 83 %) | le plus rempli des disques de `/srv/fildeau`, de Docker et de la racine, calculé comme `df` | « Disque presque plein » (« Incidents ») |
| Certificat | moins de 14 jours de validité | certificat présenté par le site, vérifié comme par un navigateur | Caddy le renouvelle seul vers 30 jours : `fildeau compose logs --tail 100 caddy`, puis « Certificat non obtenu » |
| Erreurs du serveur | 3 ou plus en 5 minutes | lignes `ERROR django.request` (Django) et `WORKER TIMEOUT` (gunicorn) des journaux de `app` et `app-next`, reconnues à leur début de ligne (une adresse demandée qui contient ces mots ne compte pas), comptées, jamais affichées ni transmises | `fildeau compose logs --tail 200 app` ; nouvelle version en cause : `fildeau rollback` |
| Contrôle de sécurité quotidien | aucun réussi hier ni aujourd'hui (jours UTC) | API publique de GitHub, sans jeton, lue toutes les heures : derniers runs planifiés de la CI sur `main` ; un run compte si son job `build` (Trivy sur la version en service, SEC-08) a réussi | GitHub → Actions → CI, événement `schedule` : en retard (GitHub décale parfois de 20 h), en échec (lire le job `build`) ou absent (workflow désactivé après 60 jours sans activité du dépôt : le réactiver) |
| Notifications (lot F2) | dernière passe de la minute il y a plus de 10 minutes ; rien tant que le minuteur n'a jamais tourné | heure notée par chaque passe dans `state/notifications-tick` | L'alerte au bureau des urgences sans réponse ne part plus : « Notifications et urgences », panne « notifications » |
| Chantiers (lot F5) | dernier contrôle des retards des chantiers réussi il y a plus de 10 minutes, alors que la passe de la minute tourne ; rien tant qu'il n'a jamais tourné ; silencieux quand le motif « notifications » alerte déjà | heure notée par chaque contrôle réussi dans `state/worksites-check` | Les urgences partent, mais plus les avis de retard à la Direction : « Chantiers : contrôle des retards », panne « chantiers » |
| Entretiens (lot F14) | dernière passe des entretiens avec au moins un entretien en erreur, ou plus de 26 heures sans passe ; rien tant que le minuteur n'a jamais tourné | heure et nombre d'entretiens en erreur notés par chaque passe dans `state/recurring-requests` | Des demandes d'entretien ne sont pas créées : « Entretiens périodiques », pannes |
| Effacement (revue de sécurité du lot F12) | dernier effacement de la nuit réussi il y a plus de 50 heures (deux nuits manquées, 2 heures de marge) ; rien tant que `fildeau purge` n'a jamais tourné | heure notée par chaque effacement réussi dans `state/nightly-purge` (le premier échec la note aussi si elle manque) | Des données dont la durée de conservation est écoulée restent (positions des véhicules de plus de 30 jours, adresses converties, traces de connexion) : « Effacement de la nuit (durées de conservation) » ; `journalctl -t fildeau` donne le code et les applications en échec ; l'erreur elle-même ne va plus au journal : la personne qui gère Fildeau la voit en relançant `fildeau compose run --rm --no-deps -T app python manage.py purge_expired` (sortie à ne pas copier : elle peut contenir des valeurs de la base) |

Une mesure impossible (GitHub ou Docker injoignable) ne déclenche pas d'alerte : le journal la note une fois, puis son retour. Limite (D-121) : avec des runs très tardifs, un jour manqué entre deux peut passer inaperçu.

**Essai sans risque** (D-122) : `fildeau watch --essai disque certificat erreurs scan notifications chantiers` (un motif ou plusieurs ; `notifications` seulement après une première passe, `chantiers` après un premier contrôle des retards) envoie tout de suite un échec d'essai avec les vraies mesures, précédé de « ESSAI (aucune panne) » ; le signal normal de la minute suivante remet le contrôle à « up ». Healthchecks envoie donc un e-mail DOWN puis UP, si le contrôle était « up » (pendant une alerte, l'essai est accepté sans nouvel e-mail). `RESULT watch essai <motifs> accepted` : signal accepté ; code 8 : mesure impossible ou signal refusé ; code 2 : surveillance non configurée. Fait le 18.12.2026 avec les quatre motifs, en lançant le code de la branche sans l'installer : e-mails DOWN puis UP reçus, 48 s d'écart.

**Mise en service** : le code de `fildeau-watch` change avec l'étape `files` (« Fichiers du serveur »), qui ne relance que ce service, sans coupure. Les motifs ne tournent qu'après elle.

### Analyse du code (CodeQL, D-123)

Job `codeql` de la CI (Python et workflows), à chaque PR, push sur `main` et chaque nuit. Seuil : aucune alerte, vérifié sur les fichiers SARIF par `scripts/codeql_threshold.py` (tableau dans le résumé du job). Bloquant depuis le 19.12.2026 : requis par `CI Success`, donc par la fusion et la mise en ligne automatiques, après avoir réussi sur une PR lancée par Dependabot (PR 27, D17). Une alerte sur une PR : la fusion attend sa correction. Un échec sur `main` : la mise en ligne automatique de ce commit est sautée ; une alerte se corrige par une PR, dont la fusion remet la mise en ligne en route ; une panne passagère de GitHub se relance une fois (job échoué seulement), en le notant. Une alerte : la corriger ; une exception seulement écrite, datée et approuvée, dans `.github/codeql/codeql-config.yml` et `docs/security/controls.md`.

### Exceptions de Trivy (EXC-02, D-135)

Le contrôle bloquant de l'image (job `build` de la CI : chaque PR, `main`, et chaque nuit la version en service) lit `.trivyignore.yaml` : une entrée par exception approuvée par JP (`docs/security/controls.md`, « Exceptions »), limitée à une faille et à ses paquets, avec une date d'expiration. Rien d'autre n'est ignoré. En cours : EXC-02 (CVE-2026-146838, glibc, paquet `libc6`), jusqu'au 17.01.2027.

L'étape « Exceptions de Trivy : correctif publié ? » du même job, non bloquante, écrit un tableau dans le résumé du job, et un avertissement quand il faut agir :

| Avertissement | Que faire |
|---|---|
| « correctif publié » | Debian a publié la version corrigée : « Clore une exception » ci-dessous |
| « absente de l'image » | l'image ne contient plus la faille (base mise à jour) : « Clore une exception », à partir du point 2 |
| « plus ignorée » | l'exception a expiré (dès le jour d'expiration, 00:00 UTC) ou ne couvre plus le paquet. Faille élevée ou critique (« bloque ») : elle bloque la CI, donc les fusions et la mise en ligne, et le scan de nuit échoue (alerte « Contrôle de sécurité quotidien » le lendemain). Réexamen : correctif, autre mitigation ou nouvelle exception approuvée par JP, avec une nouvelle date ; si la faille ne bloque plus (gravité baissée), retirer l'entrée |

**Clore une exception** (EXC-02 : dès que Debian 13 a une glibc corrigée) :

1. Reconstruire avec le correctif : nouveau digest de la base `gcr.io/distroless/cc-debian13` dans le `Dockerfile` (PR de Dependabot, ou à la main avec `docker buildx imagetools inspect gcr.io/distroless/cc-debian13:latest`). Dans la CI de cette PR, l'étape doit dire « absente de l'image ».
2. Dans la même PR, retirer l'entrée de `.trivyignore.yaml`, en gardant le fichier (`vulnerabilities: []` s'il est vide : la CI le monte, et Trivy échoue sans lui). Pour EXC-02, retirer aussi l'étape du `Dockerfile` qui retire les modules gconv et le contrôle « EXC-02 » du test de fumée (`scripts/smoke_image.py`). Le contrôle bloquant doit passer sans l'entrée.
3. Clore l'exception : ligne EXC-02 et titre de la section dans `docs/security/controls.md` (« close le JJ.MM.AAAA », PR), D-135 dans `docs/project/decisions.md`, une ligne datée dans `docs/plans/current.md`.
4. Après la mise en ligne automatique, le scan de nuit de la version en service passe sans l'exception.

### Exceptions de pip-audit (EXC-03, D-358)

Le contrôle bloquant des dépendances (étape pip-audit du job `security` de la CI : chaque PR, `main`, et chaque nuit) ne reçoit que les entrées en vigueur de `.pip-audit-ignore.yaml`, en options `--ignore-vuln` (`scripts/pip_audit_exceptions.py`) : une entrée par exception approuvée par JP (`docs/security/controls.md`, « Exceptions »), limitée à une faille, avec une date d'expiration. Un fichier mal formé fait échouer le contrôle. Rien d'autre n'est ignoré. En cours : EXC-03 (GHSA-rr9w-vmjp-9cg9, Pillow, `ImageMath`), jusqu'au 12.01.2027.

L'étape « Exceptions de pip-audit : correctif publié ? » du même job, non bloquante, relance pip-audit sans exception, écrit un tableau dans le résumé du job, et un avertissement quand il faut agir :

| Avertissement | Que faire |
|---|---|
| « correctif publié » | la version corrigée est sur PyPI : « Clore une exception » ci-dessous |
| « absente du relevé » | pip-audit ne signale plus la faille (paquet déjà mis à jour, ou avis retiré) : « Clore une exception », à partir du point 2 |
| « exception expirée » | dès le jour d'expiration (00:00 UTC), la faille bloque la CI, donc les fusions et la mise en ligne, et la CI de nuit échoue. Réexamen : correctif, autre mitigation ou nouvelle exception approuvée par JP, avec une nouvelle date |

**Clore une exception** (EXC-03 : dès la sortie de Pillow 13.1.0) :

1. Mettre à jour le paquet : `uv lock --upgrade-package pillow` (ou la PR de Dependabot), puis la suite des essais. Dans la CI de cette PR, l'étape doit dire « absente du relevé ».
2. Dans la même PR, retirer l'entrée de `.pip-audit-ignore.yaml`, en gardant le fichier (`vulnerabilities: []` s'il est vide). Pour EXC-03, retirer aussi l'étape du `Dockerfile` qui retire `_imagingmath`, le contrôle « EXC-03 » du test de fumée (`scripts/smoke_image.py`) et l'interdiction de `PIL.ImageMath` dans `pyproject.toml` (`banned-api`, et `TID251` de `select`). Le contrôle bloquant doit passer sans l'entrée.
3. Clore l'exception : ligne EXC-03 et titre de la section dans `docs/security/controls.md` (« close le JJ.MM.AAAA », PR), D-358 dans `docs/project/decisions.md`, une ligne datée dans `docs/plans/current.md`.

### Registre des images (D18, D-125)

Les images de l'application sont dans le registre de GitHub (`ghcr.io`). Gratuit à ce jour : GitHub dit leur stockage « currently free » et promet au moins un mois de préavis avant toute facturation (vérifié le 18.12.2026 ; revu chaque mois par le bilan). Rien n'est supprimé. Si une facturation est annoncée, avec l'accord de JP seulement, jamais par un agent seul : supprimer dans GitHub → Packages → `fildeau` les versions de plus de 3 mois, en gardant toujours celle en service (étiquette `dev-partage`) et la précédente (retour arrière).

### Bilan mensuel (D-115, D-126)

Écrit le 1er du mois dans la fiche « Exploitation » du Drive privé, onglet « Bilans mensuels » : [`bilan-mensuel.md`](bilan-mensuel.md).

## Relève des bons (lot F3, D-171, D-178, D-179, ADR-0006)

Les régies envoient leurs bons de travail à une boîte e-mail réservée ; Fildeau la relève toutes les 5 minutes, en lecture seule (rien n'y est effacé, déplacé ni marqué comme lu), et garde les pièces jointes PDF ou photo, l'expéditeur, l'objet et la date, **jamais le texte des e-mails**. Sans boîte, le dépôt à la main marche déjà (« Bons régie / Demandes » → « Déposer un bon », au bureau comme au téléphone). La page Paramètres → « Bons régie » (Direction) dit si la relève est active, sa dernière relève et sa panne éventuelle.

**Mise en place, une fois, par JP** (aucun mot de passe ne passe par une conversation ni par l'application) :

1. Créer chez le fournisseur de messagerie de l'entreprise une adresse réservée aux bons (par exemple `bons@` suivi du domaine), avec l'accès IMAP activé ; noter le nom de son serveur IMAP (donné par le fournisseur, par exemple dans son aide « IMAP »). **Microsoft 365** refuse la connexion IMAP par mot de passe : une autorisation OAuth est alors nécessaire (application inscrite par l'administrateur de la messagerie) ; elle n'est pas encore construite (suite au backlog) : choisir pour cette boîte un fournisseur qui accepte un mot de passe (ou un mot de passe d'application), ou demander cette suite.
2. Après l'étape `files` qui suit la fusion du lot F3 (elle installe et démarre le minuteur `fildeau-intake.timer`, qui ne lance rien tant que la boîte n'est pas enregistrée) : `sudo -iu deploy /srv/fildeau/bin/fildeau intake-setup --address <adresse de la boîte> --server <serveur IMAP>` (`--port` si ce n'est pas 993). Le mot de passe est demandé au clavier ; rien ne s'affiche. La commande essaie la connexion avant de rien enregistrer, puis range l'adresse et le mot de passe dans `config/intake.env` (0600) et fait une première relève : `RESULT intake-setup ok first=ok,emails=<n>,bons=<n>,lignes=<n>`. Boîte refusée ou injoignable : code 11, rien n'est enregistré (le motif dit `auth`, `connection` ou `certificate`).
3. Demander aux régies d'envoyer leurs bons à cette adresse, ou les y faire suivre depuis la boîte habituelle de l'entreprise. Le premier passage relève les e-mails des 30 derniers jours.

**Changer le mot de passe** : relancer `intake-setup` avec la même adresse. **Arrêter la relève** : `fildeau intake-off` (le fichier est retiré, la page dit « pas activée », les bons déjà reçus restent).

**Suivi** : `systemctl list-timers fildeau-intake.timer`, `systemctl status fildeau-intake`, `sudo journalctl -t fildeau | grep intake`. Une ligne par passage, sans adresse, objet ni texte : `RESULT intake-fetch ok emails=<n> bons=<n> lignes=<n>`. Pendant un déploiement, une sauvegarde ou une restauration, le passage est sauté (`skipped`) et le suivant reprend les e-mails. Limites : 50 e-mails par passage, 300 par jour, 30 Mo par e-mail. Un e-mail que Fildeau ne sait pas lire devient tout de suite une ligne « à lire dans la boîte des bons », et les suivants arrivent dans la même relève (D-553) ; le type de l'erreur suit l'état, par exemple `RESULT intake-fetch ok (DataError) emails=2 bons=1 lignes=1` : le signaler pour correction s'il revient. Une panne (tableau ci-dessous) arrête la relève ; l'e-mail en cours est relu au passage suivant, trois fois au plus, puis devient la même ligne.

| Panne (page « Bons régie » ou code 11 au journal) | Que faire |
|---|---|
| `auth` : identifiant ou mot de passe refusé | Mot de passe changé ou expiré chez le fournisseur : `intake-setup` avec le nouveau. Microsoft 365 : voir le point 1. |
| `connection` ou `certificate` : boîte injoignable | Passager le plus souvent (la relève suivante réessaie) ; si cela dure, vérifier le nom du serveur IMAP et le port, puis `intake-setup`. |
| `limit` : 300 e-mails relevés aujourd'hui | La relève reprend le lendemain ; une boîte qui reçoit autant d'e-mails reçoit sans doute autre chose que des bons. |
| `other` ou `config/intake.env incomplet` | `sudo journalctl -t fildeau -n 50`, puis `intake-setup` ; si cela continue, le signaler pour correction. |

## Notifications et urgences (lot F2, D-210 à D-219)

La cloche (nombre de notifications non lues, liste, envoi d'urgence et réponses) marche sans rien sur le serveur. Deux pièces vivent sur le serveur :

- la **passe de la minute** (`fildeau-notifications.timer` → `fildeau notifications-tick` → `manage.py notifications_tick`, conteneur éphémère de la version en service) : alerte au bureau des urgences restées sans réponse à l'échéance, fermeture des urgences d'une intervention terminée, envoi aux appareils de ce qu'elle a créé. Elle passe aussi pendant une sauvegarde, une mise en ligne ou un retour arrière ; elle est seulement remise pendant la page de maintenance ;
- les **clés des notifications web** (`config/push.env`, 0600), qui permettent d'envoyer aux téléphones et aux ordinateurs. Créées sur le serveur, jamais affichées, jamais dans Git, une conversation, un argument ou le journal ; lues par chaque conteneur de l'application lui-même (`env_file` de `compose.yaml`). Sans elles, tout marche sauf les notifications des appareils, et la page « Notifications sur mes appareils » (Profil) le dit.

**Mise en place, une fois, par la session principale** (possible pendant les heures de travail : aucun service n'est recréé à la main) :

1. `docker compose version` : 2.24 ou plus récent (l'étape `files` le vérifie aussi et refuse sinon, sans rien installer).
2. Étape `files` de la fusion du lot F2 (« Fichiers du serveur ») : nouvelle commande `fildeau`, `compose.yaml` qui lit `config/push.env` s'il existe, unités `fildeau-notifications.service` et `.timer` ; le minuteur démarre aussitôt. Vérifier : `systemctl list-timers fildeau-notifications.timer`, puis `sudo journalctl -t fildeau --since "-3 min" | grep notifications-tick` : `RESULT notifications-tick ok alerts=0 pushed=0 failed=0` (ou `absent` si la version en service est antérieure au lot).
3. `fildeau push-setup` : `RESULT push-setup created durations=keys=<s>,check=<s>`. La paire est créée par l'application en service, rangée dans `config/push.env`, puis un nouveau conteneur de l'application doit la lire (sinon code 12 et rien n'est gardé). Refusée (code 2) si le fichier existe déjà ou pendant une opération (la relancer après).
4. Bouton « Déployer le dev partagé », action `deploy` avec le digest en service (dernière ligne `RESULT deploy ok` du run automatique) : remplacement progressif, sans coupure ; l'application lit alors les clés. Vérifier sur la page « Notifications sur mes appareils » d'un compte : « Activer sur cet appareil » est proposé, et une notification d'essai arrive après l'activation.

**Suivi** : une ligne par minute au journal, des nombres seulement : `RESULT notifications-tick ok alerts=<n> pushed=<n> failed=<n>` (`sudo journalctl -t fildeau --since "-10 min" | grep notifications-tick`). `failed` compte les envois refusés par un service de notification (Google, Mozilla, Apple, Microsoft) : la cloche reste la référence, un appareil refusé est marqué « le dernier envoi n'est pas arrivé » sur sa page, un appareil retiré par son service (404 ou 410) disparaît de la liste. Le délai de l'alerte au bureau se règle dans Paramètres (Direction).

| Panne | Que faire |
|---|---|
| Motif « notifications » de la surveillance (aucune passe depuis 10 minutes) ou code 12 au journal | `systemctl status fildeau-notifications.timer fildeau-notifications` ; minuteur arrêté : `sudo systemctl enable --now fildeau-notifications.timer`. Passe en échec à chaque minute (`passe des notifications en échec : code=<n>`) : `fildeau compose run --rm --no-deps app python manage.py notifications_tick` montre l'erreur dans le terminal ; nouvelle version en cause : `fildeau rollback`. |
| Plus aucune notification sur les appareils, la cloche marche | `failed` qui monte au journal : service de notification en panne, rien à faire (les urgences restent dans la cloche et l'alerte au bureau part quand même). `pushed=0` partout : `test -f /srv/fildeau/config/push.env` ; absent : étapes 3 et 4. |
| Clé privée exposée (seule raison de changer de clés) | Retirer `config/push.env` (`rm`, sous `deploy`), `fildeau push-setup`, puis l'étape 4. Les appareils déjà activés ne reçoivent plus rien : chacun réactive les notifications sur sa page « Notifications sur mes appareils ». |

**Arrêter** : `sudo systemctl disable --now fildeau-notifications.timer` arrête l'alerte au bureau et la fermeture des urgences d'interventions terminées (le motif « notifications » de la surveillance alerte alors après 10 minutes : le dire au destinataire des alertes) ; retirer `config/push.env` arrête les notifications des appareils à la mise en ligne suivante.

**Retour arrière vers une version d'avant le lot F2** : la passe répond `absent`, sans panne ; les tables des notifications restent dans la base, inutilisées. Seule conséquence connue : la purge de nuit des congés de cette version peut échouer sur un congé encore nommé par une notification (rare, journal de `fildeau-backup`) ; elle reprend avec la version suivante (R18).

**Déploiement avec la page de maintenance** (`deploy-maintenance`) : la passe est remise tant que la page est affichée. Une passe déjà commencée se termine en quelques secondes ; si elle écrivait pendant la sauvegarde finale (une alerte au bureau échue à cet instant précis, la nuit), la comparaison des empreintes s'arrêterait (code 7, page gardée) : suivre « Page de maintenance restée affichée » (« Incidents »).

## Chantiers : contrôle des retards (lot F5, D-223, D-271, D-273, D-274)

Rien de nouveau ne tourne sur le serveur : la **passe de la minute** du lot F2 (même minuteur, même commande) contrôle aussi les retards des chantiers, après les urgences. Chaque jour ouvré de l'entreprise (ses horaires, du lundi au vendredi par défaut, hors jours fériés et fermetures), à partir de 7 h, heure suisse, une étape non terminée après sa date de fin devient « En retard » et chaque compte actif de la Direction reçoit un avis (cloche et appareils), une seule fois par étape et par date de fin : le numéro du chantier, les numéros des étapes et leurs dates de fin, jamais un nom, une adresse ou un prix. Sans compte actif de la Direction, rien n'est marqué : l'avis part dès qu'un compte de la Direction est réactivé (D-274).

**Mise en place, une fois, par la session principale** (possible pendant les heures de travail : aucun service n'est recréé à la main) : après la mise en ligne de la version du lot F5, étape `files` de sa fusion (« Fichiers du serveur ») : nouvelle commande `fildeau`, qui comprend le code 3 et le motif « chantiers » ; elle ne relance que `fildeau-watch`, sans coupure. Vérifier : `sudo journalctl -t fildeau --since "-3 min" | grep notifications-tick` montre toujours `RESULT notifications-tick ok alerts=<n> pushed=<n> failed=<n>`, puis `test -f /srv/fildeau/state/worksites-check` (créé par le premier contrôle réussi), puis `fildeau watch --essai chantiers` : `RESULT watch essai chantiers accepted`. Avant cette étape, l'ancienne commande accepte la passe normale ; seul un échec du contrôle des retards y devient un échec de la passe (code 12, motif « notifications » après 10 minutes).

**Suivi** : au journal, la ligne de la passe reste `RESULT notifications-tick ok alerts=<n> pushed=<n> failed=<n>` quand tout a réussi. Quand le contrôle des retards échoue (l'envoi de ses notifications aux appareils compris), les urgences sont quand même envoyées : la ligne devient `RESULT notifications-tick ok alerts=<n> pushed=<n> failed=<n> late=failed`, précédée de `contrôle des retards en échec : code=3`, et l'heure du dernier contrôle réussi n'avance plus. Lancée à la main (`fildeau compose run --rm --no-deps app python manage.py notifications_tick`), la commande écrit deux lignes, des nombres seulement : `RESULT notifications alerts=<n> pushed=<n> failed=<n>`, puis `RESULT worksites late=<étapes signalées> pushed=<n> failed=<n>` ; en échec du contrôle, la seconde manque, le type de l'erreur s'affiche (jamais un nom ni une adresse) et le code est 3.

| Panne | Que faire |
|---|---|
| Motif « chantiers » de la surveillance, ou `late=failed` à chaque minute | Lancer la commande à la main (ci-dessus) pour lire le type de l'erreur ; nouvelle version en cause : `fildeau rollback`. Les urgences continuent de partir ; les retards restent rouges dans l'application et seront signalés au premier contrôle réussi (une seule fois). |
| La Direction ne reçoit pas un avis de retard attendu | Le contrôle ne signale qu'en jour ouvré, à partir de 7 h, et une seule fois par étape et par date de fin (une réouverture sans nouvelle date ne refait pas d'avis) ; sans compte actif de la Direction, rien n'est envoyé. L'étape est de toute façon rouge sur la fiche, la liste, les échéances et le planning. |

**Retour arrière vers une version d'avant le lot F5** : la passe redevient celle du lot F2 et l'heure de `state/worksites-check` est notée à chaque passe réussie (aucune fausse alerte « chantiers ») ; les tables des chantiers restent dans la base, inutilisées ; les avis de retard déjà envoyés restent lisibles dans la cloche, sans lien (D-270).

## Entretiens périodiques (lot F14, D-250 à D-259)

Chaque matin à 7 h (heure suisse), le minuteur `fildeau-recurring.timer` lance `fildeau recurring-requests`, qui lance `manage.py create_maintenance_requests` dans un conteneur jetable de la version en service. Pour chaque entretien actif, la commande crée la demande de chaque échéance dont le jour de création est arrivé (30 jours avant l'échéance par défaut, réglable par entretien), une seule fois, dans « À planifier », marquée « Entretien » ; le bureau et la Direction reçoivent une notification par passage (« Entretien à planifier »). Le minuteur est `Persistent=true` : serveur arrêté à 7 h, le passage est fait au démarrage. Un passage en double ne crée rien de plus (une échéance n'a qu'une demande : contrainte de la base et verrou de l'entretien). Au plus 50 demandes par entretien et par passage, le reste au passage suivant (seulement après une longue panne avec un rythme de quelques jours).

**Mise en place, une fois, par la personne qui gère Fildeau** (possible pendant les heures de travail : aucun service n'est recréé à la main ; note de relais du lot) : après la mise en ligne de la version du lot F14, sauvegarde (`fildeau backup`), puis étape `files` de sa fusion (« Fichiers du serveur ») : nouvelle commande `fildeau` (sous-commande `recurring-requests`, code 13, motif « entretiens »), unités `fildeau-recurring.service` et `.timer`, activées aussitôt ; elle relance `fildeau-watch`, sans coupure. Vérifier : `systemctl list-timers fildeau-recurring.timer` (prochain passage demain à 07:00), puis un premier passage à la main, `fildeau recurring-requests` : `RESULT recurring-requests ok created=<n> deferred=<n> errors=0` (il crée les demandes déjà dues), puis `fildeau watch --essai entretiens` : `RESULT watch essai entretiens accepted` (e-mails « DOWN » puis « UP »). Tant que cette étape n'est pas faite, aucune demande d'entretien n'est créée et la liste « Entretiens » le montre (« Demande en retard ») ; le premier passage crée ensuite les échéances dues depuis l'enregistrement de chaque entretien.

**Suivi** : une ligne par jour au journal, des nombres seulement (jamais un objet, un lieu ou un demandeur) : `RESULT recurring-requests ok created=<demandes créées> deferred=<échéances remises au passage suivant> errors=0` (`sudo journalctl -t fildeau --since "-1 day" | grep recurring-requests`). `skipped` : page de maintenance active à 7 h, le passage du lendemain crée les demandes en attente (ou relancer `fildeau recurring-requests` une fois la page retirée). `absent` : la version en service est antérieure au lot (retour arrière), rien n'est en panne. Lancée à la main (`fildeau compose run --rm --no-deps app python manage.py create_maintenance_requests --dry-run`), la commande liste ce qu'elle créerait (numéros d'entretien et dates seulement) sans rien écrire ; `--date AAAA-MM-JJ` traite un autre jour (au plus demain).

| Panne | Que faire |
|---|---|
| Motif « entretiens » avec des entretiens en erreur (`RESULT recurring-requests failed`, code 13, `passage des entretiens avec erreurs : created=… errors=<n>`) | Les autres entretiens ont été traités. Le journal donne le numéro de l'entretien, l'échéance et le type de l'erreur (`journalctl -t fildeau`, ou `fildeau compose logs` du conteneur jetable), jamais son texte ; la liste « Entretiens » le montre « Demande en retard » et le bureau a reçu « Entretien non créé ». Relancer `fildeau recurring-requests` : une erreur passagère (base occupée) disparaît ; sinon, nouvelle version en cause : `fildeau rollback`. Le passage suivant réessaie de lui-même ; l'alerte cesse au premier passage sans erreur. |
| Motif « entretiens » sans erreur : plus de 26 heures sans passe | Minuteur arrêté (`systemctl list-timers fildeau-recurring.timer`, puis `sudo systemctl enable --now fildeau-recurring.timer`) ou passage qui plante sans ligne `RESULT` (`passage des entretiens en échec : code=<n>` au journal) : relancer `fildeau recurring-requests` pour lire le code ; les demandes manquées sont créées au premier passage réussi (au plus 50 par entretien). |
| Une demande attendue n'est pas dans « À planifier » | Fiche de l'entretien : « Prochaines échéances » donne le jour de création prévu ; un entretien suspendu ou arrêté ne crée rien ; une échéance déjà servie (même par une demande annulée) n'en reçoit jamais une deuxième. |

**Retour arrière vers une version d'avant le lot F14** : `fildeau rollback` seul. La passe répond `absent` (heure notée, aucune fausse alerte « entretiens ») ; entretiens, échéances servies et demandes restent dans la base (la nature « Entretien » et l'échéance des demandes aussi, simplement non affichées) et reviennent avec la version suivante. Les notifications des entretiens restent dans la cloche avec leur texte, sans lien, et rien ne part vers les appareils (lecture tolérante des types, D-270).

## Documents et vidéos (lot F8, D-280 à D-289)

Rien de nouveau ne tourne sur le serveur et Caddy ne change pas : un envoi de la rubrique « Documents » compte 10 fichiers et 200 Mo au plus, sous les 220 Mo par requête que Caddy accepte déjà.

- **Où** : `media/documents/<année>/` sous `/srv/fildeau/data/`, sauvegardés et copiés hors du serveur comme les autres fichiers (aucun réglage). Chaque fichier a un nom tiré au hasard, jamais le nom envoyé.
- **Ce que les vidéos ajoutent** : MP4 et MOV de 50 Mo au plus chacune (PDF et images : 20 Mo). Une minute filmée au téléphone pèse de 30 à 100 Mo selon l'appareil : quelques vidéos par semaine ajoutent de l'ordre d'un à quelques Go par an au disque, puis autant à chaque copie de sauvegarde qui les garde. Les sauvegardes ne recopient que les fichiers nouveaux ; une vidéo retirée quitte le disque tout de suite et les sauvegardes à la fin de leur rétention.
- **Comment ils sont servis** : par l'application, après le contrôle des droits à chaque demande, sans compression ni transformation (`Cache-Control: no-store, no-transform`), jamais gardés par le navigateur ni par un intermédiaire. Les vidéos sont servies par morceaux (`Range`, réponse 206) pour démarrer vite au téléphone et avancer dans la vidéo ; une demande sans fin précisée reçoit 4 Mio au plus, et chaque morceau occupe un fil de l'application le temps de l'envoyer (quelques secondes sur un réseau mobile faible). Si les vidéos deviennent nombreuses, la suite possible est que Caddy serve les fichiers après le contrôle des droits (recherche R5 de la spécification 016) : nouvelle décision, pas un réglage.
- **Si le disque monte** (alerte « Disque » dès 85 %) : suivre la ligne « Disque presque plein » d'« Incidents » ; `du -sh /srv/fildeau/data/media/documents` donne la place prise par la rubrique (une taille, aucun nom). Le bureau peut retirer les vidéos devenues inutiles (le fichier quitte le disque aussitôt) ; ne jamais supprimer un fichier à la main dans `data/` ni `backups/`. Agrandir le disque reste le geste normal, avec l'accord de JP.

## Sous-traitants (lot F11, D-300 à D-309)

Rien de nouveau ne tourne sur le serveur : ni service, ni réglage, ni minuterie. La tâche de nuit existante (`purge_expired`) retire en plus les appareils des accès terminés.

- **Création** : « Chantiers » → onglet « Sous-traitants » → « Ajouter un sous-traitant », par le Bureau ou la Direction : nom, prénom, entreprise du répertoire (ou une entreprise nouvelle par son nom et son métier), date de fin d'accès (au plus 366 jours) et mot de passe provisoire à lui transmettre, valable 30 jours (D-556 ; sa fiche dit jusqu'à quand). À sa première connexion, il change ce mot de passe puis active la double authentification ; aucune autre page ne s'ouvre avant. Il voit ses chantiers dès qu'il est dans l'équipe d'une étape ; le groupe du chantier le suit tout seul.
- **Fin d'accès** : à la date choisie, son accès se ferme le lendemain à 0 h (heure de Genève) : connexion refusée avec « Votre accès a pris fin le … », session fermée à la requête suivante, plus aucune notification. « Mettre fin à l'accès » sur sa fiche le fait tout de suite et retire ses appareils. Pour le rouvrir, donner une nouvelle date sur sa fiche.
- **Réinitialisations** : sur sa fiche, « Nouveau mot de passe provisoire » ou « Réinitialiser la double authentification » (ses sessions sont fermées, son appareil reconnu oublié) ; chaque geste va au journal, sans mot de passe ni secret.
- **Retour arrière vers une version d'avant F11** : premier geste, désactiver chaque compte de sous-traitant depuis « Employés » → fiche du compte → « Désactiver le compte » (une version d'avant F11 les montre dans cette liste), jusqu'au retour de F11. Une version d'avant F11 ne connaît pas ce rôle : leurs comptes resteraient ouverts sans la liste fermée de leurs pages. Risque restant d'ici là : leur seul mot de passe. Les données (entreprises, fins d'accès, groupes des chantiers) restent en base ; la migration de F11 est additive et compatible avec la version précédente (D-071).

## Heures (lot F6, D-260 à D-269)

Rien de nouveau ne tourne sur le serveur : aucune tâche, aucun minuteur, aucune étape de fichiers. Les heures se calculent à la lecture, depuis les horaires de l'entreprise, les jours fériés du canton, les fermetures, les absences, les jours de travail de chacun, les heures saisies et les heures supplémentaires notées. Une semaine validée garde son relevé figé dans la base.

**Premier usage, par la Direction** (gestes dans l'application, aucune commande) :

1. Vérifier les **horaires de l'entreprise** (« Paramètres › Horaires ») et le **canton** des jours fériés (« Paramètres › Jours fériés ») : sans eux, la validation d'une semaine est refusée et le dit, avec le lien.
2. Pour chaque temps partiel : fiche de l'employé › « Jours de travail », cocher les demi-journées travaillées « à partir du » jour voulu. Le planning du jour n'affiche plus « Disponible » une demi-journée non travaillée, et « Employés » montre « Ne travaille pas ».
3. Si besoin, la date d'entrée en fonction (fiche › « Modifier la fiche ») : avant elle, rien n'est compté ni demandé.
4. Valider les semaines passées : « Employés › Heures » (la semaine passée par défaut), « Valider » par personne ou « Valider la semaine pour tous ».

**Valider, rouvrir, corriger** : une semaine se valide une fois terminée, sans chronomètre démarré cette semaine-là qui tourne encore (le refus nomme l'intervention, avec le lien pour l'arrêter). Validée, elle est figée : plus aucune heure de la personne n'y change, même par le bureau, et chaque écriture refusée le dit. Pour corriger : fiche des heures de la personne › « Rouvrir la semaine » (Direction, au journal), corriger les heures de l'intervention ou les heures supplémentaires, puis « Valider la semaine » de nouveau. La personne demande une correction depuis « Mes heures » ; la Direction répond depuis « Employés › Heures › Demandes de correction » (notification dans la cloche, ni nom ni message vers les appareils).

**Lire une semaine** : la fiche des heures montre chaque jour (type, interventions, heures supplémentaires, total, en plus de la journée de base, au-delà de 16 h), l'« Historique de la semaine » (« Validée le … par … », « Rouverte le … par … ») et, pour une semaine validée dont le calcul du moment diffère (horaires ou jours fériés changés après coup), la ligne « Écart avec le calcul du moment » : le relevé validé reste ce qui est affiché et exporté.

**Exporter un mois** : fiche des heures › carte « Heures – <mois> » › « Exporter en tableur (.xlsx) » ou « Exporter en CSV » (fichier `heures-AAAA-MM`, sans le nom de la personne ; vraies dates ; au journal `export.hours`).

**Chronomètre oublié** : fiche de l'intervention au bureau › « Chronomètre démarré par … à … » › « Arrêter le chronomètre sans enregistrer » (au journal), puis « Corriger les heures » pour saisir les vraies heures. Au téléphone, chaque intervenant affecté a « Arrêter sans enregistrer » sur la page « Terminer ».

| Panne | Que faire |
|---|---|
| « Les horaires de l'entreprise ne sont pas saisis » ou « Le canton n'est pas choisi » à la validation | Saisir les horaires ou le canton dans « Paramètres », puis valider de nouveau. |
| Une heure ne s'enregistre pas : « La semaine … est validée : rien n'est enregistré » | Normal : la Direction rouvre la semaine, la correction est faite, puis la semaine est validée de nouveau. |
| Un total semble faux | Lire le jour sur la fiche des heures (type du jour, plages, marque « en dehors des heures ») ; vérifier les jours de travail, l'entrée en fonction, les absences et les jours fériés. Les règles sont dans la spécification 015 (D-260). |

**Retour arrière vers une version d'avant le lot F6** : `fildeau rollback` seul. L'ancienne version ignore les tables des heures (heures supplémentaires, semaines validées, demandes, jours de travail) et la durée comptée, qui restent dans la base et reviennent avec la version suivante ; ses saisies d'heures reçoivent la marque « en dehors des heures » fausse par défaut (posée par la base). Les notifications des demandes restent dans la cloche avec leur texte, sans lien (lecture tolérante des types, D-270). Pendant la mise en ligne, l'ancienne version peut encore créer un second démarrage sur une intervention : ils se terminent ensuite un par un.

## Géolocalisation et véhicules (lot F12, D-310 à D-319)

Rien de nouveau ne tourne sur le serveur : aucun minuteur. La carte du jour lit le planning ; le navigateur du bureau demande les tuiles de la carte nationale à swisstopo (sans référent) ; le serveur convertit les adresses des lieux chez swisstopo (NPA suisse) ou la Géoplateforme de l'IGN (NPA français), adresse seule, jamais un nom, une seule fois par adresse (cache). Les positions des véhicules restent **coupées** : deux clés, le secret du fournisseur des traceurs posé sur le serveur et l'activation par la Direction (D-311). Aucune page ne demande la position d'un téléphone ou d'un ordinateur.

**Étape `files` après la fusion du lot** (session principale, sans coupure) : `compose.yaml` lit désormais `config/trackers.env` s'il existe (facultatif, comme `config/push.env`) et la commande `fildeau` connaît le jeu de données fictives `seed_demo_fleet` (préproduction). Le service `app` change : le prochain déploiement le recrée sans interruption (redéployer la version en service suffit, « Secrets », dernier point). Tant que `config/trackers.env` n'existe pas, rien ne change pour les utilisateurs.

### Positions des véhicules : activation

Dans l'ordre ; chaque étape a son responsable. Rien ne coûte avant l'étape 1, et la réception reste coupée tant que les étapes 1 à 6 ne sont pas faites.

1. **Traceurs et fournisseur** (JP avec le client ; achat et abonnement : coût à accepter par le client) : des traceurs de véhicule dont le fournisseur sait renvoyer les positions en HTTP au format OsmAnd (`id`, `lat`, `lon`, `timestamp`, en POST), avec l'en-tête `Authorization: Bearer <secret>` (`specs/019-geolocalisation-vehicules/contracts/positions.md`). Le fournisseur reçoit toutes les positions avant Fildeau : il est **sous-traitant** au sens de la nLPD (art. 9) ; contrat écrit avec le client avant l'activation (pays où ses données sont gardées, durée de conservation chez lui, sécurité, fin du contrat).
2. **Information écrite des employés et règlement** (le client, employeur ; JP prépare le texte) : chaque employé concerné reçoit une information écrite avant l'activation (OLT 3, art. 26 : la surveillance du comportement est interdite ; les positions servent à l'organisation du travail et à retrouver les véhicules). Points à y écrire :
   - données gardées : pour chaque véhicule équipé, une seule position par jour, la plus récente (latitude, longitude, heure de la mesure) : elle est remplacée au fil de la journée, au plus toutes les 10 secondes, et la Direction voit à tout moment la dernière reçue ; ni vitesse, ni cap, ni trajet ; jamais la position d'un téléphone ;
   - à trancher avant l'activation (revue de sécurité du lot F12) : ce remplacement permet de suivre un véhicule presque en direct ; on peut le réduire (une mise à jour au plus toutes les N minutes, ou seulement les mesures du jour même : un traceur resté hors réseau renvoie aussi les jours passés, gardés 30 jours sans être montrés) ; l'information écrite dit le choix retenu ;
   - but : organiser la journée et savoir où sont les véhicules de l'entreprise ;
   - heures : seulement pendant les heures de travail de l'entreprise (horaires des Paramètres, hors pause de midi, jours fériés et fermetures) ; les envois hors de ces heures ne sont pas gardés ;
   - durées : 30 jours dans Fildeau, puis effacement automatique la nuit ; les sauvegardes chiffrées gardent ces données jusqu'à leur rotation (12 mois au plus), pour une restauration seulement ; chez le fournisseur des traceurs : la durée de son contrat ;
   - qui les voit : la Direction seulement (ni le Bureau, ni les techniciens) ;
   - droits : chacun peut demander à la Direction les données qui le concernent (nLPD, art. 25) ; la Direction peut couper la réception à tout moment.
   Le règlement d'utilisation des véhicules reprend ces points ; la date de l'information est saisie à l'étape 6.
3. **Secret du fournisseur** (JP, sur le serveur ; jamais affiché, jamais collé dans une conversation ni un ticket) :

   ```bash
   sudo sh -c 'umask 077; printf "FLEET_TRACKER_SECRET=%s\n" "$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")" > /srv/fildeau/config/trackers.env'
   sudo chown deploy:deploy /srv/fildeau/config/trackers.env
   ```

   Fichier en 0600 à `deploy`, mêmes droits que `config/push.env` : Compose le lit avec les droits de `deploy` (posé à `root`, chaque commande `fildeau` le refuse et dit quoi faire). Sauvegardé avec `config/`. Contrôle : `sudo stat -c '%a %U:%G' /srv/fildeau/config/trackers.env` répond `600 deploy:deploy`. Moins de 32 caractères : Fildeau le tient pour absent. JP le transmet au fournisseur par son portail (copié depuis le fichier, `sudo cat`), une seule fois.
4. **Mise en ligne** (JP) : après l'étape `files` du lot, redéployer la version en service (bouton, action `deploy`, sans interruption) : le nouveau conteneur lit `config/trackers.env`. La page « Positions des véhicules » dit alors « Secret du fournisseur : posé sur le serveur ».
5. **Identifiants des traceurs** (Direction, dans Fildeau) : fiche de chaque véhicule équipé › « Modifier » › « Identifiant du traceur » (celui que le fournisseur donne au traceur ; champ vu par la Direction seulement).
6. **Activation** (Direction) : « Géolocalisation › Véhicules › Positions des véhicules » : date de l'information écrite des employés, case « Le règlement d'utilisation des traceurs est en vigueur. », « Activer la réception » (au journal : qui, quand, date de l'information).
7. **Essai** (Direction, pendant les heures de travail) : un véhicule roule ou le fournisseur envoie une position ; la page dit « Dernière position reçue : <véhicule>, le … » et la carte du jour montre le véhicule avec l'heure de sa position (Direction seulement).
8. **Couper** (Direction, à tout moment) : « Couper la réception » : effet immédiat, chaque envoi suivant reçoit 404 et la carte ne montre plus de position. **Retour à l'état coupé complet** (JP) : couper dans Fildeau, puis retirer `config/trackers.env` (`sudo rm /srv/fildeau/config/trackers.env`, le fichier de ce seul secret) et redéployer la version en service ; dire au fournisseur d'arrêter ses envois. Les positions déjà gardées s'effacent d'elles-mêmes à 30 jours.

### Changer le secret du fournisseur

Fuite soupçonnée (le secret volé permet d'envoyer de fausses positions, TM-076) ou fin de contrat : d'abord « Couper la réception » si une fuite est soupçonnée. Puis récrire `config/trackers.env` avec la commande de l'étape 3, redéployer la version en service (sans interruption) et donner le nouveau secret au fournisseur : entre les deux, ses envois reçoivent 404 (rien n'est gardé). Réactiver ensuite si la réception avait été coupée.

### Mettre à jour la bibliothèque de carte

Leaflet 1.9.4 est copié dans `apps/fleet/static/fleet/leaflet/` (licence, script, feuille de style, images, `package.json` réduit au nom, à la version et à la licence) et chaque fichier est épinglé par son empreinte (`tests/fleet/test_leaflet_files.py`) : Dependabot ne le suit pas. **Veille** : au bilan du mois, regarder les versions et les avis de sécurité de Leaflet (page des versions du projet et base d'avis de GitHub) ; Trivy lit le `package.json` réduit de l'image (relevé le 20.12.2026 : deux cibles `node-pkg`, le dossier de l'application et `staticfiles`, dans le résumé de l'étape « Vulnérabilités et secrets de l'image (Trivy) » du job `build` ; SEC-01), mais ne compter que sur lui n'est pas assez ; à chaque lot qui touche la carte, vérifier que ces deux lignes y sont encore. **Mise à jour** (une PR, décision écrite) : télécharger l'archive de la nouvelle version depuis le registre npm, vérifier son intégrité (`dist.integrity` du registre) et les empreintes publiées sur la page de téléchargement de Leaflet (seconde source), copier les mêmes fichiers, mettre à jour les empreintes du test, lancer les tests de la carte (`tests/fleet`, `tests/e2e/test_fleet.py`) et regarder la carte au téléphone et au poste.

### Fond de carte ou conversion indisponible

| Panne | Ce que voient les utilisateurs | Que faire |
|---|---|---|
| Tuiles de swisstopo indisponibles | « La carte ne s'affiche pas ; la liste reste complète. » La liste des lieux du jour reste entière. | Rien : la carte revient avec le service. Si cela dure, vérifier depuis le poste la page d'état de geo.admin.ch. |
| Conversion des adresses lente ou en panne (swisstopo ou IGN) | Des lieux sont dits « Pas placé sur la carte » ; les autres repères restent. | Rien : nouvel essai 15 minutes après un échec, 7 jours après une adresse introuvable ; pause de 10 minutes (24 heures sur un refus) du fournisseur qui répond « trop de demandes » ou « interdit ». Une adresse mal écrite se corrige sur la fiche de l'immeuble. |
| Un lieu est faux sur la carte | Le repère n'est pas au bon endroit. | Corriger l'adresse de l'immeuble ; la nouvelle adresse est convertie à la prochaine ouverture de la carte. |

**Retour arrière vers une version d'avant le lot F12** : `fildeau rollback` seul. L'ancienne version ignore les tables de la rubrique (véhicules, positions, adresses converties, réglage), qui restent dans la base et reviennent avec la version suivante ; la rubrique disparaît du menu le temps du retour arrière.
## Suivi financier des chantiers (lot F7, D-330 à D-339)

Rien de nouveau ne tourne sur le serveur : aucune tâche, aucun minuteur, aucune étape de fichiers, aucune notification. La migration `worksites/0002` n'ajoute que des tables et des champs facultatifs (compatible avec la version en service, D-071). Les totaux, le reste à facturer, le budget consommé et la rentabilité se calculent à la lecture.

**Premier usage, par la Direction** (gestes dans l'application, aucune commande) : « Paramètres › Coût horaire », saisir le coût horaire moyen (salaire et charges d'une heure, le même pour tous). Sans lui, la carte « Suivi financier » écrit ce qui manque, avec le lien vers cet onglet.

**Classer un travail supplémentaire** : fiche du chantier › onglet « Étapes » › bloc « Travaux supplémentaires » : « À facturer » ou « Non facturable » ; le classement se change jusqu'à la facture. Un travail ne se modifie pas : on le retire et on le note de nouveau.

**Rouvrir la facturation** (classer un travail noté après la facture, retirer un acompte d'un chantier facturé) : effacer la référence de la facture sur la fiche (le chantier revient dans « À facturer »), faire le geste, puis saisir de nouveau la référence. Chaque geste reste au journal et dans l'historique du chantier.

**Acomptes** : carte « Suivi financier » › « Ajouter un acompte » (montant en saisie suisse, date, référence bexio en simple texte, sans échange avec bexio) ; « Retirer » le sort des totaux, il reste au journal.

| Panne | Que faire |
|---|---|
| « Ce chantier est facturé : … ne changent plus » | Normal : rouvrir la facturation (ci-dessus). |
| « Heures pas disponibles » dans la carte | Les heures du chantier ne sont pas lues (app des heures absente ou ancienne version) : rien à faire sur le serveur ; la carte se remplit avec la version qui les donne. |
| La rentabilité manque pour la Direction | La carte nomme ce qui manque : le montant du devis (« Modifier la fiche ») ou le coût horaire (« Paramètres › Coût horaire »). |

**Retour arrière vers une version d'avant le lot F7** : `fildeau rollback` seul. L'ancienne version ignore les tables et les champs du lot (travaux supplémentaires, acomptes, coût horaire, budget d'heures, lien des photos aux travaux), qui restent dans la base et reviennent avec la version suivante ; les photos des travaux supplémentaires restent sur le chantier, lisibles dans l'onglet « Photos ».

## Tableaux, statistiques et import (lot F15, D-340 à D-349)

Rien de nouveau ne tourne sur le serveur : aucune tâche, aucun minuteur, aucune migration, aucune notification. La bibliothèque defusedxml entre dans l'image avec la version du lot. Les tableaux et les statistiques lisent les données existantes ; seul l'import écrit (clients et lieux, chantiers, articles du dépôt avec leur stock de départ comme mouvement).

**Importer un fichier, par la Direction** (gestes dans l'application, aucune commande ; aucun agent ne voit ces fichiers) : « Tableaux › Import », télécharger le modèle de la sorte, remplacer sa ligne d'exemple par les vraies lignes, puis « Vérifier ». L'aperçu donne les lignes à créer, les lignes déjà présentes et chaque erreur (ligne, colonne, raison). « Importer » n'apparaît que sans erreur ; tout est créé, ou rien. Ordre : le répertoire d'abord, puis les chantiers et les articles. Limites annoncées sur la page : .xlsx ou CSV, 5 Mo et 5 000 lignes au plus.

| Panne | Que faire |
|---|---|
| L'aperçu montre des erreurs | Corriger le fichier aux lignes indiquées et le vérifier de nouveau ; rien n'a été importé. |
| « Colonne inconnue » ou colonne manquante | Repartir du modèle de la sorte : les titres des colonnes restent ceux du modèle (majuscules et accents n'importent pas). |
| « Client inconnu : importez d'abord le répertoire. » | Importer le répertoire, puis de nouveau le fichier des chantiers. |
| La ligne d'exemple est refusée | Normal : elle doit être remplacée par une vraie ligne (aucune donnée fictive dans les données réelles). |
| Fichier trop grand ou plus de 5 000 lignes | Le couper en plusieurs fichiers, importés l'un après l'autre. |
| L'aperçu revient au lieu du résumé | Quelque chose a changé depuis la vérification (une ligne créée entre-temps, un autre fichier envoyé) : relire l'aperçu, puis « Importer ». |
| Déploiement ou page fermée pendant un import | Rien n'est importé à moitié : renvoyer le même fichier ; ce qui avait déjà été importé compte « déjà présent ». |
| Un chantier créé à la main tarde à s'enregistrer | Pendant un import de chantiers, il attend la fin de l'import (numéros sans trou) ; l'aperçu le dit. |

**Exports** : chaque tableau s'exporte en .xlsx ou CSV, jusqu'à 10 000 lignes (au-delà, un message demande de filtrer) ; chaque export est noté au journal, sans le contenu des lignes.

**Retour arrière vers une version d'avant le lot F15** : `fildeau rollback` seul. Le lot n'a pas de migration : l'ancienne version n'a simplement pas la rubrique « Tableaux » ; ce qui a été importé reste, comme une saisie ordinaire.

## bexio (lot F13, D-380 à D-389)

**Désactivé d'office** : sans `config/bexio.env` sur le serveur, rien de bexio n'existe (adresses en 404, aucun élément à l'écran, aucune requête) et la référence de facture se saisit à la main comme aujourd'hui ; elle le reste aussi une fois bexio relié. Fildeau ne crée dans bexio que des brouillons de facture et, sur demande, un contact ; bexio garde les devis, les factures et la comptabilité. Aucun nom d'employé ni prix venant de Fildeau n'y est envoyé. Chaque nuit à 05:30, le minuteur `fildeau-bexio.timer` lance `fildeau bexio-sync`, qui lance `manage.py bexio_sync` dans un conteneur jetable de la version en service : relecture des brouillons ouverts, des factures « Facturée » depuis moins de 60 jours, puis des acomptes à référence (300 lectures et 10 minutes au plus). La surveillance ne suit pas cette passe : une panne de bexio n'est pas une panne du serveur, et l'application montre la dernière relecture réussie. La migration `bexio/0001` ne crée que les tables de l'app (compatible avec la version en service, D-071).

**Étape `files` après la fusion du lot** (session principale ; possible pendant les heures de travail : aucun service n'est recréé à la main) : `compose.yaml` lit `config/bexio.env` s'il existe (facultatif, comme `config/trackers.env`) ; nouvelle commande `fildeau` (sous-commande `bexio-sync`, code 16) ; unités `fildeau-bexio.service` et `.timer`, activées aussitôt. Le service `app` change : le prochain déploiement le recrée sans interruption (redéployer la version en service suffit). Vérifier : `systemctl list-timers fildeau-bexio.timer` (prochain passage à 05:30). Tant que `config/bexio.env` n'existe pas, la passe écrit `RESULT bexio-sync ok off` et rien ne change pour les utilisateurs.

### bexio : activation

Dans l'ordre ; chaque étape a son responsable. Aucun secret dans ce document, une conversation, un ticket ou une capture. Rien ne change pour les utilisateurs avant l'étape 5. Les numéros H-01 à H-12 renvoient aux hypothèses de `specs/022-bexio/research.md` (ce que la documentation publique de bexio, lue le 22.12.2026, ne dit pas clairement) : un écart ne se corrige jamais par un réglage, il est écrit et une PR le corrige.

1. **Offre et conditions** (JP avec le client ; coût éventuel à accepter par le client ; H-01) : vérifier dans l'offre bexio du client que l'accès à l'API est compris, et à quel prix ; lire la section 4.4 des conditions d'utilisation de l'API (usage commercial). Aucune donnée nouvelle ne part chez bexio : les factures y sont déjà faites à la main.
2. **Utilisateur bexio qui donnera l'accès** (le client) : l'API agit avec les droits de cet utilisateur bexio. Un compte nominatif de la Direction, qui a dans bexio les droits sur les contacts, les factures, les devis et les articles ; jamais un compte partagé. Contrôle : à l'étape 6, l'onglet dit « Relié à » et le nom de l'entreprise ; un droit qui manque à cet utilisateur se voit au premier geste qui le demande (« bexio refuse ce geste : l'utilisateur bexio qui a relié le compte n'a pas ce droit »), et se corrige dans bexio.
3. **Application déclarée chez bexio** (JP, portail des développeurs de bexio, developer.bexio.com) : nom « Fildeau » ; une seule adresse de retour, exactement `https://<domaine du client>/reglages/bexio/retour/` (barre finale comprise ; le domaine du certificat, D-010). Si le portail demande des droits, cocher ceux-là seulement : `openid`, `offline_access`, `company_profile`, `contact_edit`, `kb_invoice_edit`, `kb_offer_show`, `article_show` (la liste est aussi dans l'onglet « bexio »). Le portail donne l'identifiant et le secret de l'application : ils ne vont nulle part ailleurs qu'à l'étape 4. Dans le même temps (H-08, H-09), lire la page publique `https://auth.bexio.com/realms/bexio/.well-known/openid-configuration` : `revocation_endpoint` doit valoir `https://auth.bexio.com/realms/bexio/protocol/openid-connect/revoke` et `code_challenge_methods_supported` contenir `S256`. Sinon, l'écrire : à chaque déconnexion, l'accès sera aussi retiré dans bexio à la main. Enfin (H-13), dans la référence de l'API, lire la description du champ `text` des positions (lignes de texte et d'article) : si elle parle de HTML, ne pas aller au-delà de l'étape 7 et l'écrire : une PR échappera les textes avant le premier brouillon.
4. **Identifiants sur le serveur** (JP ; jamais affichés, jamais collés dans une conversation ni un ticket) : créer le fichier vide en 0600, puis l'ouvrir dans l'éditeur, pour que les valeurs ne passent ni par la ligne de commande ni par l'historique :

   ```bash
   sudo install -m 600 -o deploy -g deploy /dev/null /srv/fildeau/config/bexio.env
   sudoedit /srv/fildeau/config/bexio.env
   ```

   Deux lignes, sans guillemets ni espaces : `BEXIO_CLIENT_ID=` suivi de l'identifiant, `BEXIO_CLIENT_SECRET=` suivi du secret. Compose le lit avec les droits de `deploy` : posé à `root`, chaque commande `fildeau` le refuse et dit quoi faire. **Ce fichier n'entre jamais dans les sauvegardes** (la sauvegarde l'exclut : avec la base et la clé Django, une sauvegarde volée suffirait sinon à renouveler les jetons de bexio) ; après une restauration du serveur, le reposer de la même façon. Rien d'autre dans ce fichier : `BEXIO_KIT_ORIGIN` et `BEXIO_KIT_BROWSER_ORIGIN` servent au faux bexio du kit local et sont refusés sur le serveur (l'application ne démarrerait pas, le déploiement serait refusé). Contrôle, sans rien afficher des valeurs : `sudo stat -c '%a %U:%G' /srv/fildeau/config/bexio.env` répond `600 deploy:deploy`, et `sudo grep -c '^BEXIO_CLIENT_\(ID\|SECRET\)=.' /srv/fildeau/config/bexio.env` répond `2`.
5. **Mise en ligne** (JP) : après l'étape `files` du lot, redéployer la version en service (bouton, action `deploy`, sans interruption) : le nouveau conteneur lit `config/bexio.env`. « Paramètres » montre alors l'onglet « bexio » à la Direction seulement, « Non relié ».
6. **Connexion** (la Direction du client, avec le compte bexio de l'étape 2 ; H-05, H-09) : « Paramètres › bexio › Relier bexio » ; bexio demande de se connecter, puis d'autoriser Fildeau ; au retour, l'onglet dit « Relié à » et le nom de l'entreprise dans bexio, par qui et depuis quand. Un refus dans bexio, plus de 10 minutes d'attente ou des droits incomplets ne relient rien et le disent : recommencer.
7. **Article de main-d'œuvre** (Direction, même onglet) : chercher l'article des heures par son nom ou son code dans bexio, puis « Choisir cet article ». Contrôle : l'onglet montre alors le code et le nom de l'article choisi. Sans lui, « Préparer dans bexio » refuse les interventions et le dit.
8. **Premier brouillon, relu dans bexio** (le bureau, avec JP ; H-02, H-03, H-04, H-11, H-13) : fiche d'un demandeur › « Relier à un contact bexio » (choisir le contact, « Relier à ce contact » ; jamais de choix automatique entre deux homonymes) ; puis « À facturer » › « Préparer dans bexio » pour une intervention terminée : relire ce qui sera envoyé, puis « Préparer dans bexio ». Dans bexio, ouvrir le brouillon : contact, titre et référence ; ligne d'heures sur l'article choisi, avec son prix et sa TVA ; lignes de rappel et de matériel en texte, entières et telles qu'elles ont été saisies ; langue, monnaie, TVA et conditions de l'entreprise ; même numéro que celui montré dans « À facturer ». Un écart : ne pas envoyer ce brouillon, le corriger ou le supprimer dans bexio, et l'écrire. Le bureau termine et envoie la facture depuis bexio, comme aujourd'hui.
9. **Pas de doublon** (bureau ; H-06) : la même ligne préparée deux fois (deux onglets ouverts, puis « Préparer dans bexio » dans chacun) : un seul brouillon dans bexio.
10. **Facture envoyée, relue** (bureau) : la facture envoyée depuis bexio, « Relire bexio maintenant » dans « À facturer » : l'intervention passe « Facturée » avec le numéro de la facture bexio (journal « Facturée d'après bexio »).
11. **Devis et acomptes** (bureau, au premier usage ; H-10) : « Nouveau chantier » propose les devis acceptés dans bexio ; le montant repris est celui du devis, relu avant d'enregistrer. Les acomptes d'un chantier qui portent une référence bexio montrent l'état de leur facture (lecture seule).
12. **Une journée d'usage, puis une nuit** (JP, le lendemain ; H-07) : l'onglet ne dit pas « Connexion à renouveler » et sa « Dernière relecture réussie » est de la nuit ; au journal du serveur, `sudo journalctl -t fildeau --since "-1 day" | grep bexio-sync` montre `RESULT bexio-sync ok read=<lectures> invoiced=<passées « Facturée »> problems=<objets signalés>`.
13. **Couper** (Direction, à tout moment) : « Déconnecter » dans l'onglet : Fildeau essaie de retirer son accès chez bexio (5 secondes au plus), puis efface la connexion et ses jetons quoi qu'il arrive ; plus aucune demande à bexio ; la référence de facture se saisit à la main. Si bexio montre encore Fildeau parmi les applications autorisées de ce compte, l'y retirer (H-08). **Retour à l'état désactivé complet** (JP) : déconnecter dans Fildeau, retirer `config/bexio.env` (`sudo rm /srv/fildeau/config/bexio.env`, le fichier de ces seuls identifiants), redéployer la version en service ; l'onglet et tous les éléments de bexio disparaissent. Les brouillons déjà préparés restent dans bexio, les numéros lus restent dans Fildeau.

### Changer le secret de l'application bexio

Fuite soupçonnée : d'abord « Déconnecter » dans l'onglet ; demander un nouveau secret dans le portail des développeurs de bexio ; récrire `config/bexio.env` (`sudoedit`, étape 4) ; redéployer la version en service ; la Direction relie bexio de nouveau (étape 6). **Clé Django changée** (« Secrets ») : les jetons de bexio, scellés avec elle comme les secrets de la double authentification, sont rescellés avec la nouvelle clé à leur premier usage ou à la relecture de la nuit ; attendre une nuit avant de retirer l'ancienne clé des clés de repli, sinon l'onglet dit « Connexion à renouveler » et la Direction relie bexio de nouveau.

| Ce que voient les utilisateurs | Que faire |
|---|---|
| « bexio ne répond pas pour l'instant », « répond trop lentement » ou « est en maintenance » (15 secondes au plus) | Rien n'a été changé ; les autres pages marchent. Réessayer plus tard ; si cela dure, la page d'état de bexio le dit. |
| « bexio demande d'attendre avant de nouvelles demandes. Réessayez après … » | Attendre l'heure dite : Fildeau n'envoie plus rien à bexio d'ici là (bexio bloque un compte qui insiste). |
| « Connexion à renouveler » ou « bexio est à reconnecter par la Direction » | La Direction : « Relier bexio » de nouveau (accès retiré ou expiré dans bexio, un an sans usage, clé Django changée). |
| « bexio refuse ce geste : l'utilisateur bexio qui a relié le compte n'a pas ce droit » | Donner ce droit à cet utilisateur dans bexio, ou relier bexio avec un utilisateur qui l'a (étape 2). |
| « Contact à relier d'abord » ou plusieurs contacts du même nom | Relier le bon contact sur la fiche du demandeur ; ou « Créer le contact dans bexio » depuis la fiche. |
| « Dernière relecture il y a plus d'un jour » | Au journal : `sudo journalctl -t fildeau --since "-2 days" \| grep bexio-sync`. `renew` : la Direction relie bexio de nouveau ; `paused` : pause demandée par bexio, la nuit suivante relit ; code 16 : relancer `fildeau bexio-sync` une fois, puis ouvrir un ticket si cela recommence. |
| Une ligne dit « Brouillon supprimé dans bexio » ou « Facture annulée dans bexio » | Elle reste à facturer : préparer un nouveau brouillon, ou saisir la référence à la main. |
| Une facture remise en brouillon dans bexio après « Facturée » | Fildeau garde « Facturée » et le signale : corriger dans bexio ; la référence de la fiche se modifie à la main si besoin. |

**Retour arrière vers une version d'avant le lot F13** : `fildeau rollback` seul. L'ancienne version ignore les tables de bexio, qui restent dans la base et reviennent avec la version suivante ; elle ignore aussi `config/bexio.env` ; la passe de la nuit écrit `absent` (rien n'est en panne) ; la référence de facture se saisit à la main.

## Restauration complète sur un nouveau serveur (serveur perdu, SC-006)

Objectif : service rendu en moins de 2 heures. La partie données (récupérer la sauvegarde, recharger la base et les fichiers, démarrer l'application, vérifier) est répétée chaque dimanche par `restore-test`, depuis la copie hors du serveur. **Le chemin complet ci-dessous n'a pas encore été répété** : le faire une fois sur un serveur temporaire (quelques heures de VPS, accord de JP pour le coût).

Il faut : la clé SSH de JP, le mot de passe restic et les clés S3 (gestionnaire de mots de passe de JP ; à défaut, de nouvelles clés S3 dans l'espace client), le nom, la région et l'adresse S3 du bucket (fiche « Exploitation » du Drive), et le digest de la version en service avant la panne (dernière ligne `RESULT deploy ok` de l'action GitHub « Déployer le dev partagé »).

1. Nouveau VPS (JP, espace client OVHcloud, avec sa clé SSH), puis `bootstrap.sh harden`, `bootstrap.sh install --domain <nom du nouveau serveur>` et l'étape `files` (en tête de `deploy/server/bootstrap.sh`).
2. Sous l'utilisateur `deploy`, récupérer la dernière sauvegarde à part : `read -rs AWS_ACCESS_KEY_ID`, `read -rs AWS_SECRET_ACCESS_KEY` (rien ne s'affiche), `export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION=<région>`, puis `restic --repo s3:https://<adresse S3>/<bucket>/fildeau restore latest --target /srv/fildeau/restore-test/recuperation` (mot de passe restic demandé au clavier).
3. En administrateur, dans `/srv/fildeau` : remplacer les fichiers de `config/` (`.env`, `restic-password`, `offsite.env`, `monitor.env`) par ceux récupérés (0600, propriétaire `deploy`) ; `config/bexio.env` n'est dans aucune sauvegarde : le reposer (« bexio : activation », étape 4), sinon bexio reste désactivé : la clé Django de `.env` doit rester l'ancienne, sinon chaque compte équipé de la double authentification est à réinitialiser (« Secrets ») ; puis remettre `FILDEAU_DOMAIN` au nom du nouveau serveur dans `config/.env` ; copier les fichiers de `data/media/` récupérés (propriétaire `10001:deploy`, comme le dossier). Le dépôt restic local créé par l'installation porte le mot de passe généré à l'installation : le mettre de côté (`mv backups/restic backups/restic-installation`) et en créer un, sous `deploy`, avec l'ancien : `restic init --repo /srv/fildeau/backups/restic --password-file /srv/fildeau/config/restic-password`.
4. Base, sous `deploy` : écrire le digest dans `state/current` (`sha256:<64 caractères>`), puis `fildeau compose up --detach db` (base vide ; rôle applicatif créé avec l'ancien mot de passe) et `fildeau compose exec -T db pg_restore --username postgres --dbname fildeau --exit-on-error < /srv/fildeau/restore-test/recuperation/srv/fildeau/backups/staging/fildeau.dump`.
5. Bouton de déploiement : nouvelle clé de déploiement (`bootstrap.sh deploy-key`), secrets `DEPLOY_HOST` et `DEPLOY_KNOWN_HOSTS` de l'environnement GitHub `dev-partage` mis à jour (et `DEPLOY_DOMAIN`, s'il existe : nom du nouveau serveur) ; puis « Déployer le dev partagé » sur le commit de ce digest (sauvegarde, empreintes, démarrage de l'application et de Caddy, certificat).
6. Contrôles : `/healthz`, `fildeau backup` (copie hors du serveur comprise), `fildeau restore-test`, connexion de JP. Garder `restore-test/recuperation` jusqu'à la validation de JP, puis le supprimer (il contient des données et des secrets).

## Ce qui attend JP (lot T4, spec 013)

Procédures prêtes ; rien n'est engagé, chacune attend ta réponse (compte rendu du lot T4, « Pour JP »). Prix lus le 19.12.2026 sur les pages publiques d'OVHcloud, hors taxes (sources en fin de section) ; à revoir au moment de commander.

### Rôles de la base en deux temps (D-070, EXC-01)

But : que l'application ne puisse plus modifier ni effacer le journal des actions (`core_auditentry`), même si quelqu'un en prend le contrôle. Aujourd'hui, elle se connecte avec le rôle propriétaire des tables (`fildeau_app`) : la protection du journal n'existe que dans son code (exception EXC-01, réexamen à la mise en production, ou le 31.03.2027 au plus tard).

Trois modes, un pas à la fois (`fildeau db-mode <mode>`, `single` ↔ `runtime` ↔ `protected`) :

- `single` : aujourd'hui, un seul rôle ;
- `runtime` (premier temps) : l'application se connecte avec un rôle d'exécution, `fildeau_runtime`, qui n'est pas propriétaire ; `fildeau_app` ne sert plus qu'aux migrations et aux empreintes de la base (des comptages de lignes, D-320) ; aucun changement de propriétaire des tables ;
- `protected` (second temps) : en plus, `fildeau_runtime` perd `UPDATE`, `DELETE` et `TRUNCATE` sur le journal, et deux déclencheurs refusent toute modification et tout effacement du journal, à tous, propriétaire compris.

Chaque passage : verrou, sauvegarde vérifiée d'abord, réglages de `config/.env` réécrits d'un coup, rôles posés, application remplacée sans interruption (entre `single` et `runtime`), puis contrôles : en `runtime`, au moins une connexion de `fildeau_runtime` et aucune de `fildeau_app` venant de l'application ; en `protected`, modification du journal refusée et deux déclencheurs actifs. Échec : ancien `config/.env` remis, application remise, `RESULT db-mode failed step=<étape>` ; contrôles encore en écart après 30 s : code 14.

Procédure sur la production, **avec l'accord de JP**, en semaine hors des heures de travail :

1. Répétée d'abord en préproduction (installation, étape 4) : quatre passages réussis, parcours `ok` après chacun.
2. `fildeau db-mode runtime` : `RESULT db-mode ok mode=runtime backup=<instantané> …`, sonde extérieure sans erreur (bouton `deploy` du commit en service pour les preuves). Puis une journée d'usage normal.
3. Sans incident : `fildeau db-mode protected` : `RESULT db-mode ok mode=protected …`.
4. Retour, à chaque temps : `fildeau db-mode runtime`, puis `fildeau db-mode single` (mêmes contrôles, inversés ; le rôle `fildeau_runtime` reste, sans connexion).
5. Relevé dans `docs/plans/current.md` ; EXC-01 est levée au second temps (`docs/security/controls.md`).

Les déploiements suivent le mode : après chaque migration, les droits du rôle d'exécution sont reposés (étape `roles` ; en échec, code 7, la version en service reste). Après une restauration sur un nouveau serveur, l'installation repart en `single` : refaire chaque temps (points 2 et 3).

**Journal protégé et migration de données** : en `protected`, une migration qui modifierait des lignes du journal est refusée par les déclencheurs, dès la répétition de la préproduction (la production n'est alors pas essayée). Aucune migration ne doit le faire, et la CI signale déjà toute migration `RunSQL` ou `RunPython`. Si l'une en a vraiment besoin : avec l'accord de JP, `db-mode runtime` (préproduction, puis production), déployer, puis revenir en `protected`.

### Domaine du client (D-010)

But : servir Fildeau sous un nom du domaine du client, au lieu du nom du serveur. Coût prévu : aucun (un enregistrement dans la zone DNS d'un domaine qui existe déjà), à confirmer chez le registraire du client, dont la page n'a pas été lue.

1. JP : enregistrement DNS (`A`, et `AAAA` si le serveur a une adresse IPv6) du nouveau nom vers l'adresse du serveur (fiche « Exploitation »), chez le registraire du client.
2. Hors des heures de travail, dans `/srv/fildeau/config/.env` : `FILDEAU_DOMAIN=<nouveau nom>, <ancien nom>` (une virgule **et** une espace entre les deux : Caddy refuse une virgule seule, et l'application lit la liste de ses noms à la virgule ; le premier nom est celui de la surveillance) et `FILDEAU_CSRF_TRUSTED_ORIGINS=https://<nouveau nom>,https://<ancien nom>`. Valider d'abord, sans rien recréer : `fildeau compose run --rm --no-deps caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile`. Puis `fildeau compose up --detach caddy` (Caddy recréé : quelques secondes de coupure), puis le bouton `deploy` du commit en service : l'application relit ses réglages, sans interruption.
3. Vérifier le certificat du nouveau nom (`https://<nouveau nom>/healthz` depuis le poste) **avant** de l'annoncer. La surveillance sonde le premier nom et contrôle le certificat de chacun.
4. Secret `DEPLOY_DOMAIN` mis au nouveau nom dans les environnements GitHub `dev-partage` et `preprod`.
5. Prévenir les utilisateurs de la nouvelle adresse ; les notifications des téléphones et des ordinateurs sont à réactiver (un abonnement est lié à son adresse).
6. L'ancien nom reste servi jusqu'à ce que JP le retire (même procédure, avec un seul nom).

Retour : anciennes valeurs des deux réglages, `fildeau compose up --detach caddy`, bouton `deploy`, `DEPLOY_DOMAIN` remis.

### Verrouillage des copies (D-063)

Aujourd'hui, la copie hors du serveur garde les versions effacées ou remplacées 30 jours (versionnement et règle de cycle de vie), mais les clés du serveur peuvent effacer ces versions : un serveur compromis pourrait effacer la copie. Deux options, la première d'abord :

1. **Clé du serveur sans droit d'effacer les versions** (recommandée).
   - Protège : un serveur compromis, ou une erreur, peut encore marquer des objets comme effacés ou les remplacer, mais leurs versions précédentes restent 30 jours, donc la copie des 30 derniers jours se récupère. Ne protège pas d'une personne qui aurait la main sur le compte OVHcloud de JP.
   - Mise en place : espace client, Object Storage, nouvel utilisateur pour le serveur, avec une règle d'accès (JSON) qui permet de lire, écrire, lister et effacer les objets courants du conteneur, mais refuse l'effacement des versions (`s3:DeleteObjectVersion`), le changement du versionnement et du cycle de vie, et la suppression du conteneur (noms exacts des droits à relire dans le guide du fournisseur ce jour-là). Puis `fildeau offsite-setup` avec les nouvelles clés (tapées au clavier), et suppression de l'ancien utilisateur.
   - Effets : `forget` et `prune` inchangés (ils effacent des objets courants : permis ; les versions restent 30 jours, comme aujourd'hui) ; sauvegarde de la nuit et sa copie inchangées.
   - Essai : avec les nouvelles clés, l'effacement d'une version d'un objet d'essai est refusé ; puis `fildeau backup` (`offsite=ok`) et `fildeau restore-test`.
   - Coût : aucun de plus (les versions sont déjà gardées 30 jours) ; stockage « Standard » à 0,0071 € HT par Gio et par mois, trafic sortant et requêtes gratuits : toujours moins de 1 € HT par mois aux volumes actuels.
2. **Verrouillage des objets (Object Lock) dans un nouveau conteneur**.
   - Protège en plus d'une personne qui aurait tous les droits sur le conteneur : aucune version verrouillée ne s'efface avant la fin de sa durée (par exemple 30 jours), même par le titulaire du compte en mode « conformité ».
   - Mise en place : nouveau conteneur créé avec le verrouillage (il ne s'active qu'à la création), durée par défaut de 30 jours, même règle de cycle de vie ; `fildeau offsite-setup --bucket <nouveau>` (copie les instantanés), `fildeau restore-test` depuis la nouvelle copie, puis suppression de l'ancien conteneur après validation de JP.
   - Effets : `forget` et `prune` marchent encore (ils posent des marques d'effacement) ; les versions verrouillées restent jusqu'à la fin de leur durée, puis la règle de cycle de vie les retire : à peu près le volume d'aujourd'hui. Risque : restic doit savoir écrire dans un conteneur verrouillé ; essayer d'abord sur un conteneur d'essai (`init`, `backup`, `forget`, `prune`, `check`) ; en cas d'échec, rester à l'option 1.
   - Coût : aucun supplément affiché pour le verrouillage sur les pages du produit et des prix ; même stockage « Standard » (0,0071 € HT par Gio et par mois) : moins de 1 € HT par mois aux volumes actuels.

### Restauration sur un serveur temporaire (SC-006)

But : répéter une fois tout le chemin « Restauration complète sur un nouveau serveur », chronométré (objectif : moins de 2 heures), sans toucher à la production.

- Serveur : instance Public Cloud facturée à l'heure, par exemple `b3-8` (8 Go, 2 vCores) à 0,0512 € HT de l'heure, plus 100 Go de stockage local à 0,0146 € HT de l'heure : environ 0,07 € HT de l'heure, soit environ 0,40 € HT pour une demi-journée (6 h). Autre choix : `b2-7` (7 Go, 50 Go de SSD compris) à 0,0709 € HT de l'heure.
- Nom : un enregistrement DNS provisoire dans le domaine du client (D-010), retiré après l'essai ; sans lui, l'essai s'arrête avant HTTPS.
- Étapes de « Restauration complète sur un nouveau serveur », avec ces différences, pour que rien ne touche la production :
  1. instance créée par JP (espace client, avec sa clé SSH) ; `harden`, `install --domain <nom provisoire>`, `files` ; puis `sudo systemctl stop 'fildeau-*.timer' fildeau-watch.service` (minuteries arrêtées jusqu'au redémarrage : ne pas redémarrer l'instance) ;
  2. clé S3 en lecture seule, créée pour l'essai (jamais celles du serveur) ;
  3. de `config/`, copier seulement `.env` et `restic-password` : jamais `offsite.env`, `monitor.env`, `intake.env` ni `push.env` (le serveur d'essai écrirait dans la copie, enverrait des alertes, lirait la boîte des bons ou notifierait les téléphones) ;
  4. base restaurée comme décrit ;
  5. au lieu du bouton : `docker login ghcr.io` avec un jeton de JP en lecture seule des paquets, tapé au clavier, puis `fildeau deploy <digest>` ; ne jamais changer les secrets des environnements GitHub ;
  6. contrôles : `/healthz` et certificat du nom provisoire, connexion de JP ; chaque étape chronométrée.
- Ensuite, le jour même : instance et son disque supprimés (ils contiennent des données réelles et des secrets), enregistrement DNS retiré, clé en lecture seule et jeton supprimés ; durées relevées dans `docs/plans/current.md`, et la mention « jamais répété en entier » mise à jour.

### Approbation de la production (constitution, principe V ; FR-024)

Aujourd'hui, et après la bascule, la production part toute seule après une préproduction réussie (D-078, D-116). La constitution demande « pas de déploiement automatique en production » : à la mise en production, JP choisit de garder l'automatique (la constitution est alors modifiée, décision écrite) ou d'exiger son approbation.

- Réglage, gratuit pour un dépôt public : GitHub → Settings → Environments → `dev-partage` → « Required reviewers » : JP. Le job de la production attend alors son approbation dans le run (« Review deployments ») ; la préproduction (environnement `preprod`, sans approbation) n'attend jamais. Aucun changement de code ; retirer la personne pour revenir à l'automatique. Le bouton (`rollback`, `deploy-maintenance`) passe aussi par `dev-partage` : il attendra aussi l'approbation.
- À vérifier ce jour-là : la préproduction et la production partagent le tour `deploy-dev-partage` ; un job de production qui attend l'approbation garde peut-être ce tour, et la préproduction de la fusion suivante attendrait alors l'approbation ou le refus. L'essayer avec deux fusions rapprochées ; approuver ou refuser sans tarder.

### Serveur plus grand

Seulement si la mémoire relevée l'exige (installation, étape 10 : moins de 1 Go libre pendant un remplacement de la production). Sinon, rien à faire ; en attendant une décision, la préproduction peut rester arrêtée (`gh variable delete PREPROD_ENABLED`, puis `fildeau --preprod compose stop`), sans coût. Gamme VPS d'OVHcloud (« à partir de », HT par mois) : 8 Go (4 vCores, 75 Go) 7,21 € ; 12 Go (6 vCores, 100 Go) 10,40 € ; 24 Go (8 vCores, 200 Go) 19,96 €. La différence dépend de l'offre en cours (espace client). Passage : montée en gamme sur place si l'espace client la propose (redémarrage, donc hors des heures de travail), sinon nouveau serveur (« Restauration complète sur un nouveau serveur »).

### Sources des prix (lues le 19.12.2026)

- https://www.ovhcloud.com/fr/public-cloud/prices/ : Object Storage « Standard », 0,00000972 € HT par Gio et par heure (environ 0,0071 € HT par Gio et par mois), trafic sortant, trafic entrant et requêtes gratuits ; instances `b3-8` (0,0512 € HT de l'heure) et `b2-7` (0,0709 € HT de l'heure) ; stockage local, 0,0001458 € HT par Go et par heure.
- https://www.ovhcloud.com/fr/public-cloud/object-storage/ : verrouillage des objets (modèle WORM) proposé, sans prix à part.
- https://www.ovhcloud.com/fr/vps/ : gamme VPS.
- Domaine : page du registraire du client non lue ; coût prévu nul, à confirmer.

## Comptes

Premier compte Direction, puis tout compte de secours (le mot de passe est saisi au clavier, jamais transmis) :

```bash
sudo -iu deploy /srv/fildeau/bin/fildeau compose run --rm --no-deps app \
    python manage.py create_account --username <identifiant> --role direction
```

Rôles : `direction`, `bureau`, `technicien` ; `--provisional` impose un changement de mot de passe à la première connexion, dans les 30 jours. Les autres comptes se créent ensuite dans l'application : « Employés », « Ajouter un employé » ; le compte d'un employé s'ouvre depuis sa fiche, bouton « Compte et accès » (lot F4, D-180).

**Mot de passe provisoire** (D-556) : valable 30 jours ; la fiche du compte dit jusqu'à quand, ou qu'il en faut un nouveau (« Réinitialiser le mot de passe »). Pour les comptes créés avant la mise en ligne de cette règle, les 30 jours partent de la mise en ligne. **Rôle changé** pour Bureau ou Direction (D-551) : la personne est déconnectée et se reconnecte ; sans double authentification, elle a alors 7 jours pour l'activer.

**Double authentification** (D-166) : la Direction la réinitialise depuis la fiche du compte (« Réinitialiser la double authentification »), jamais pour son propre compte. Sans autre compte Direction (le seul a perdu son téléphone et ses codes de secours), sur le serveur :

```bash
sudo -iu deploy /srv/fildeau/bin/fildeau compose run --rm --no-deps app \
    python manage.py reset_two_factor --username <identifiant>
```

Les deux ferment les sessions du compte, oublient ses appareils reconnus et ouvrent un nouveau délai de 7 jours à sa connexion suivante ; le journal garde qui a réinitialisé (« commande du serveur » pour la commande). Ne pas s'en servir pour quelqu'un dont l'identité n'est pas vérifiée de vive voix.

## Secrets

- **Clé Django** (`DJANGO_SECRET_KEY`, dans `config/.env`, générée à l'installation) : elle signe les sessions et, depuis le lot T2, protège les secrets de la double authentification (chiffrés avec une clé qui en est tirée) et les codes de secours (D-161). Elle est dans les sauvegardes avec `config/`. **La changer** (fuite soupçonnée seulement), dans cet ordre :
  1. dans `config/.env`, recopier la clé actuelle dans `DJANGO_SECRET_KEY_FALLBACKS=` et mettre une nouvelle clé dans `DJANGO_SECRET_KEY=` (`python3 -c 'import secrets; print(secrets.token_urlsafe(50))'`, jamais affichée ailleurs ni collée dans une conversation) ; l'étape `files` doit avoir livré le `compose.yaml` qui transmet cette variable (lot T2) ;
  2. redéployer la version en service par le bouton (sans interruption) ; les sessions ouvertes continuent ;
  3. `fildeau compose run --rm --no-deps app python manage.py rekey_two_factor` : rechiffre chaque secret avec la nouvelle clé. S'il nomme des comptes illisibles, les réinitialiser (« Comptes ») ; une activation commencée mais pas encore confirmée affichera un nouveau code QR à scanner ;
  4. les codes de secours ne peuvent pas être rechiffrés : tant que l'ancienne clé reste en secours, ils marchent ; demander à chaque compte équipé d'en refaire (profil → « Double authentification » → « Nouveaux codes de secours ») ;
  5. retirer l'ancienne clé de `DJANGO_SECRET_KEY_FALLBACKS`, puis redéployer. Les appareils reconnus redemandent alors le code ; un code de secours resté de l'ancienne clé ne marche plus (réinitialisation par la Direction en cas de besoin).

  Une clé changée sans garder l'ancienne rend chaque secret illisible : la connexion le dit (« application illisible » au journal) ; remettre l'ancienne clé en secours, ou réinitialiser les comptes concernés.
- **Mot de passe restic** : sans lui, les sauvegardes sont illisibles. JP le copie une fois dans son gestionnaire de mots de passe : `sudo cat /srv/fildeau/config/restic-password`. Ne jamais le coller dans une conversation ni un ticket.
- **Clé de déploiement de la CI** : secrets `DEPLOY_SSH_KEY`, `DEPLOY_HOST`, `DEPLOY_KNOWN_HOSTS` de l'environnement GitHub `dev-partage` (réservé à `main`). Secret facultatif `DEPLOY_DOMAIN` : le nom du site (celui du certificat), seulement si `DEPLOY_HOST` n'est pas ce nom ; la sonde et les contrôles du run l'utilisent (sinon `DEPLOY_HOST`) et ne l'écrivent jamais. Côté serveur, elle ne peut lancer que `deploy sha256:…` ou `rollback`. Remplacement : nouvelle clé dans le secret, puis `bootstrap.sh deploy-key '<clé publique>'`, qui remplace l'ancienne.
- **Mot de passe de la boîte des bons** (`config/intake.env`, lot F3) : saisi au clavier par `intake-setup`, jamais collé dans une conversation ; transmis au seul conteneur éphémère de la relève, jamais à l'application web. Changé chez le fournisseur : relancer `intake-setup`.
- **Identifiants de l'application bexio** (`config/bexio.env`, lot F13) : absents tant que bexio n'est pas activé ; posés par JP (« bexio : activation », étape 4), 0600 à `deploy`, jamais affichés. **Jamais dans les sauvegardes** : sans eux, un jeton de bexio lu dans une sauvegarde volée ne peut pas être renouvelé. Après une restauration : les reposer ; changés dans le portail de bexio : « Changer le secret de l'application bexio ».
- **Secret du fournisseur des traceurs** (`config/trackers.env`, lot F12, D-311) : absent tant que les positions des véhicules restent coupées ; tiré au hasard sur le serveur par JP (« Positions des véhicules : activation », étape 3), jamais affiché ni collé dans une conversation ; lu par chaque conteneur de l'application (`env_file` facultatif). Changement : « Changer le secret du fournisseur ».
- **Identifiants de l'application bexio** (`config/bexio.env`, lot F13, D-386) : absents tant que bexio reste désactivé ; donnés par le portail des développeurs de bexio et posés par JP avec `sudoedit` (« bexio : activation », étape 4), jamais affichés ni collés dans une conversation ; lus par chaque conteneur de l'application (`env_file` facultatif). Les jetons du compte relié sont dans la base, scellés avec la clé Django : changer la clé, puis attendre une nuit avant de retirer l'ancienne (« Changer le secret de l'application bexio »).
- **Clés S3 de la copie hors du serveur** (`config/offsite.env`) et **adresses de signal** (`config/monitor.env`) : saisies au clavier par `offsite-setup` et `monitor-setup`, jamais collées dans une conversation. Perdues : en créer de nouvelles (espace client OVHcloud, Healthchecks.io) et relancer la commande.
- Mise à jour des fichiers d'exploitation du serveur depuis `main` : commande en tête de `deploy/server/bootstrap.sh` (étape `files`). **Le déploiement (bouton ou automatique) ne livre que l'image** : cette étape suit toute modification de `deploy/` fusionnée sur `main` (`compose.yaml`, `caddy/`, commande `fildeau`, timers). Si la configuration de Caddy a changé : la recharger sans coupure (« Modifier Caddy »). Si le service `app` de `compose.yaml` a changé (par exemple ses limites de mémoire et ses droits, D-067) : le prochain déploiement par le bouton recrée l'application avec les nouveaux réglages, sans interruption (redéployer la version en service suffit) ; `fildeau compose up --detach app` le fait aussi, mais coupe quelques secondes : hors des heures de travail. Si le service `db` a changé (par exemple sa limite de mémoire de 1 Go, D-158, lot T1) : `fildeau compose up --detach db`, **hors des heures de travail seulement** : la base redémarre avec les mêmes données (montage de l'hôte), quelques secondes de coupure ; l'application vérifie ses connexions avant de les réutiliser (`CONN_HEALTH_CHECKS`) et se reconnecte seule ; contrôler ensuite `fildeau compose ps` (base « healthy ») et `/healthz`. Le déploiement ne recrée jamais `db`. Le volume `fildeau_tmp`, monté sur `/tmp` (sur le disque, hors de la limite de mémoire), est le seul volume Docker admis par la commande `fildeau`.

## Incidents

| Situation | Que faire |
|---|---|
| Déploiement en échec | Lire la ligne `RESULT … failed step=<étape>` (ou le motif `refusé : …` de la porte SSH, rien n'a alors été touché) et `sudo journalctl -t fildeau -t deploy-entry`. L'ancienne version tourne ; la sauvegarde « avant » est dans restic. Corriger, puis redéployer. |
| Mise en ligne automatique en échec (run rouge après une fusion) | Lire le résumé du run : ligne « Serveur » (comme au bouton, ci-dessus), « Le site n'a pas répondu à GitHub » (rien n'a été fait : « Déployer », point 6), code 10 (« Déployer », point 5), « Coupure » de la sonde ou « écart(s) » des contrôles (la version est en service : vérifier, corriger ou revenir en arrière). Une fois corrigé : relancer le run si son commit est encore le dernier de `main`, sinon la fusion suivante part d'elle-même ; ou le bouton. |
| Résumé « Rien à faire » | Normal : `main` a avancé (le commit suivant part après sa propre CI) ou cette version est déjà en service. Si la CI du commit suivant échoue, rien ne part : la corriger, ou déployer par le bouton le commit voulu. |
| Mise en ligne arrêtée par la préproduction (« Production : non essayée ») | La production n'a pas été touchée : « Si la préproduction bloque les mises en ligne ». |
| Code 3 (verrou de l'hôte) sur une commande de la production ou de la préproduction | Une autre opération tourne sur le serveur (déploiement, `check`, `reset`, `db-mode`, test de restauration) : son instance, sa commande et son heure de départ sont au journal (`journalctl -t fildeau --since today`, ligne « une autre opération est en cours sur le serveur (… depuis …) »). Attendre sa fin, puis relancer. Le test de restauration de la nuit attend lui-même 30 minutes, puis alerte (motif « sauvegarde »). Des `check` de la préproduction à la suite, sans run GitHub ni session qui les explique : la clé de la préproduction est peut-être volée ; retirer sa ligne (`sudo sed -i '/deploy-entry --preprod/d' ~deploy/.ssh/authorized_keys`, la ligne de la production reste), supprimer le secret `DEPLOY_SSH_KEY` de l'environnement `preprod`, puis `gh variable delete PREPROD_ENABLED`. |
| Service arrêté après une interruption | Si aucun déploiement ne tourne : `fildeau compose up --detach app` relance la version en service, ou `fildeau rollback`. |
| Déploiement refusé, code 10 (migration incompatible) | Rien n'a été touché : « Déployer », point 5. |
| Déploiement refusé : Caddy sans aiguillage | L'étape `files` ou la recréation de Caddy manque : « Pour JP : l'essentiel », « Fichiers du serveur ». |
| Page de maintenance restée affichée (`deploy-maintenance` en échec après le début de la migration, `RESULT … failed step=migrate` ou `step=start`) | La base est peut-être à moitié migrée : ne pas relancer l'ancienne version dessus, ne pas retirer le fichier `state/switch/maintenance` à la main. Lire `sudo journalctl -t fildeau`, corriger, puis déployer le correctif avec `deploy-maintenance`, avec l'accord de JP (admis à toute heure dans ce cas, le service étant déjà coupé) ; la sauvegarde `final-backup`, prise application arrêtée, contient l'état d'avant la migration. Si rien ne va : restauration réelle (« Sauvegarder et vérifier »), avec l'accord de JP. |
| Certificat non obtenu | `fildeau compose logs --tail 100 caddy`. Premier essai conseillé avec l'environnement de test de Let's Encrypt : ajouter `FILDEAU_ACME_CA=https://acme-staging-v02.api.letsencrypt.org/directory` à `config/.env`, déployer, vérifier, retirer la ligne puis `fildeau compose up --detach caddy`. Si Let's Encrypt refuse le nom du serveur (limites), passer à un nom du domaine du client (D-010) : enregistrement DNS, `FILDEAU_DOMAIN` dans `config/.env`, puis `fildeau compose up --detach`. |
| Sauvegarde en échec | `systemctl status fildeau-backup`, `sudo journalctl -t fildeau`, place disque (`df -h /srv`). Relancer `fildeau backup`. Aucun déploiement tant qu'elle échoue. |
| Test de restauration en échec | Prévenir JP : les sauvegardes ne sont plus prouvées. Garder l'instantané en cause, ne rien supprimer. |
| Copie hors du serveur en échec (`step=offsite`, code 9, alerte) | La sauvegarde locale du jour est faite et vérifiée (le journal le dit). `sudo journalctl -t fildeau` : clés refusées ou expirées, en créer de nouvelles dans l'espace client puis `fildeau offsite-setup` ; stockage injoignable, relancer `fildeau backup` plus tard (la copie reprend tous les instantanés manquants). |
| Alerte « sauvegarde » sans échec signalé (rien depuis 26 h) | Serveur éteint ou minuterie arrêtée : `systemctl list-timers 'fildeau-*'`, `systemctl status fildeau-backup`, puis `fildeau backup`. |
| Alerte « application » (injoignable depuis 5 min) | Depuis le poste : `https://<domaine>/healthz`. Sur le serveur : `fildeau compose ps`, `fildeau compose logs --tail 100 app caddy`, `sudo journalctl -t fildeau -n 50`. Application arrêtée : `fildeau compose up --detach app` ; nouvelle version en cause : `fildeau rollback`. Serveur injoignable : console et redémarrage depuis l'espace client OVHcloud. |
| Alerte « application » avec un motif (texte « Fildeau, surveillance du serveur : … ») | Le texte donne chaque motif et sa mesure : « Surveillance et alertes », tableau des motifs. Texte qui commence par « ESSAI (aucune panne) » : un essai, rien à faire. |
| Alerte CodeQL (étape « Seuil » du job `codeql` en échec, tableau dans son résumé) | « Analyse du code (CodeQL) ». |
| Téléphone perdu ou changé (double authentification) | Avec un code de secours : se connecter avec lui, puis profil → « Double authentification » → « Changer de téléphone ». Sans code de secours : réinitialisation par la Direction, ou par la commande pour le dernier compte Direction (« Comptes »). |
| « Connexion refusée : la double authentification n'a pas été activée dans les 7 jours » | Normal pour un compte de la Direction ou du Bureau qui ne l'a pas activée à temps : la Direction réinitialise (« Comptes »), un nouveau délai de 7 jours s'ouvre. |
| « Trop de codes faux. Pour votre sécurité, réessayez après le … » | Attente croissante après 5 codes faux, 24 h au plus (D-165) ; elle se lève seule. Si quelqu'un d'autre envoie des codes faux, changer le mot de passe du compte ; le journal garde chaque code faux et chaque attente. |
| « Votre mot de passe provisoire n'est plus valable… » | Mot de passe provisoire donné il y a plus de 30 jours et jamais changé (D-556) : en donner un nouveau depuis la fiche du compte (Direction), ou celle du sous-traitant (bureau). |
| « Trop d'essais avec un mauvais mot de passe actuel… » | Page « Changer mon mot de passe » : même attente que pour les codes (D-555), qui se lève seule ; la connexion n'est pas touchée. Mot de passe oublié : la Direction en donne un provisoire, ce qui lève l'attente. |
| « Votre double authentification ne peut plus être vérifiée » (« application illisible » au journal) | La clé Django a changé sans garder l'ancienne : « Secrets », clé Django ; sinon, réinitialiser le compte. |
| Disque presque plein (alerte dès 85 %) | `df -h /srv/fildeau /var/lib/docker /` pour voir lequel. Ne rien supprimer dans `data/` ni `backups/`. Agrandir le disque ou réduire la rétention avec l'accord de JP. |
| Diagnostic dans le conteneur de l'application | L'image n'a ni shell ni outils système (T112) : pas de `sh`. Utiliser `fildeau compose exec app python manage.py shell -c "…"` ou `fildeau compose exec app python -c "…"`, `fildeau compose logs --tail 100 app` pour les journaux et `fildeau compose cp` pour copier un fichier. |

## Interdits

- `docker compose down -v`, `docker volume rm` ou `prune`, `docker system prune --volumes` : `fildeau compose` les refuse ; ne pas les taper directement non plus.
- Supprimer ou modifier quoi que ce soit dans `/srv/fildeau/data/` ou `/srv/fildeau/backups/`, ou lancer `restic forget` à la main.
- Charger des données de démonstration ou vider la base : les commandes concernées refusent sur le serveur (`FILDEAU_DATA_PROTECTED=1`).
- Afficher ou interroger les données réelles depuis un agent : contrôles par comptages et empreintes seulement.
- Mettre des données réelles dans la préproduction (restaurer une sauvegarde de la production, y importer une base ou des fichiers), poser `PROTECTED_DATA` dans `/srv/fildeau-preprod` ou y retirer `FICTITIOUS_DATA` : la préproduction ne reçoit que des données fictives (contrôle des comptes à chaque déploiement).
- Lancer à la main une commande sur la préproduction (`deploy`, `rollback`, `reset`, `db-mode`) pendant une mise en ligne en cours (run « Déployer le dev partagé » dans GitHub) : ses parcours essentiels porteraient sur une autre version que celle essayée. Attendre la fin du run.
- Migration destructive sans les deux temps et l'accord explicite de JP.
- Recréer `app`, `caddy` ou `db` à la main (`fildeau compose up --detach …`, `restart`) pendant les heures de travail : cela coupe le service ; le déploiement (bouton ou automatique) remplace l'application sans coupure. Poser ou retirer à la main les fichiers de `state/switch/` : seule la commande `fildeau` les gère.
