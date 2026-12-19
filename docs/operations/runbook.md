# Runbook — dev partagé

Le dev partagé reçoit des **données réelles durables**. Règle absolue : jamais de remise à zéro, de suppression de volume ou de données de démonstration ; une sauvegarde vérifiée précède chaque déploiement. Le nom du serveur, son adresse et les accès sont dans la fiche « Exploitation » du dossier Drive privé, jamais dans ce dépôt public. Détail des commandes et des codes de sortie : [`contracts/ops.md`](../../specs/001-v1-intervention-complete/contracts/ops.md).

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
- **Restaurer pour de vrai** : seulement avec ton accord explicite, en deux temps, jamais par un agent seul (« Restauration réelle »). Serveur perdu : « Restauration complète sur un nouveau serveur », chemin jamais répété en entier (essai proposé sur un serveur temporaire, coût à accepter).
- **Fichiers du serveur** (`deploy/`) : le déploiement (bouton ou automatique) ne livre que l'image. Après une fusion qui change `deploy/`, lancer l'étape `files` (commande en tête de `deploy/server/bootstrap.sh`), puis appliquer comme dit dans « Secrets » (dernier point). **Mise en place du déploiement sans interruption, une seule fois** : `files`, puis `fildeau compose up --detach caddy`, qui recrée Caddy avec l'aiguillage (quelques secondes de coupure : hors des heures de travail). Sans cela, `fildeau deploy` refuse (code 2) et ne touche à rien. Ensuite, une modification de Caddy se recharge sans coupure (« Modifier Caddy »).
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

Un seul déploiement à la fois, bouton et automatique confondus : celui qui tourne n'est jamais annulé ; un seul attend, et un plus récent remplace celui qui attend (le relancer s'il le faut). Si la connexion tombe, le déploiement va au bout sur le serveur ; relancer le bouton ensuite est sans risque (verrou, code 3 si le précédent tourne encore ; une bascule interrompue est défaite au déploiement suivant, qui remet d'abord la version en service seule).

## Revenir à la version précédente

Bouton « Déployer le dev partagé » avec l'action `rollback`, ou `fildeau rollback`. Même bascule sans interruption que le déploiement, après une sauvegarde vérifiée ; aucune migration arrière : les migrations restent compatibles avec la version précédente (vérifié en CI et à la répétition). Refusé après une migration incompatible (voir « Déployer », point 5). Retour à une version d'avant la double authentification (lot T2) : le temps du retour, chacun se connecte avec le seul mot de passe ; ses tables restent (rien n'est perdu) et tout reprend au déploiement suivant, codes, délais et codes de secours compris. Ensuite, ne pas relancer la CI de `main` du commit retiré : sa réussite le remettrait en ligne automatiquement (D-078) ; corriger par un nouveau commit, que sa fusion mettra en ligne. Retour à une version d'avant le bon de travail signé (lot F1) : elle termine encore les interventions sans signature (sa page de fin) ; rien n'est perdu (passages, signatures, objets, étiquettes et phrases types restent dans la base et reviennent avec la version suivante) ; les heures et le matériel saisis pendant le retour porteront « Ajouté après le dernier passage ». À éviter tant que des techniciens travaillent, sauf panne ; le compte rendu du retour le dit. Retour à une version d'avant les groupes de discussion (lot F10) : groupes, messages et fichiers restent dans la base et reviennent avec la version suivante ; le menu « Groupes de discussion » mène de nouveau à la page « Bientôt dans Fildeau » ; les notifications des groupes restent dans la cloche avec leur texte (« 3 nouveaux messages »), sans lien, et rien ne part vers les appareils (lecture tolérante des types, D-270, depuis la PR 42). Un retour plus loin, vers une version d'avant la PR 42 : la page « Notifications » d'une personne qui a reçu une notification d'un groupe depuis moins de 90 jours ne s'ouvre plus (la cloche compte toujours juste) ; redéployer une version récente dès que possible. Le compte rendu du retour le dit.

## Modifier Caddy

La configuration de Caddy est dans `/srv/fildeau/deploy/caddy/` (`Caddyfile`, `maintenance.html`), installée par l'étape `files` ; les anciens `deploy/Caddyfile` et `deploy/maintenance.html` du serveur ne servent plus. Après une étape `files` qui la change (le journal de l'étape le signale), recharger sans coupure :

```bash
sudo -iu deploy /srv/fildeau/bin/fildeau compose exec caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
```

Une configuration invalide est refusée et l'ancienne reste active. Un changement du service `caddy` dans `compose.yaml` (ports, montages, image) demande en revanche `fildeau compose up --detach caddy`, qui recrée Caddy : quelques secondes de coupure, hors des heures de travail.

## Sauvegarder et vérifier

- Sauvegarde à la demande (par exemple avant une intervention) : `fildeau backup --tag avant-intervention`. Elle est ensuite copiée hors du serveur, comme celle de la nuit : `RESULT backup ok <instantané> offsite=ok`. Copie en échec : code 9 et alerte ; l'instantané local, vérifié, reste.
- Test de restauration à la demande : `fildeau restore-test` (copie hors du serveur si elle est configurée ; `--source local` pour le dépôt du serveur). Il restaure le dernier instantané dans `/srv/fildeau/restore-test/`, le charge dans un PostgreSQL temporaire en mémoire, y démarre l'application de la version en service (réseau Docker interne, aucun port ouvert), attend `/healthz`, puis compare comptages et empreintes au manifeste. Résultat : `RESULT restore-test ok <instantané> source=<offsite|local> tables=<n> files=<n> durations=restore=…,database=…,app=…,check=…,restore-test=<total en s>`. En échec : alerte. Objectif : moins de 2 heures (SC-006) ; mesuré le 12.12.2026 sur le serveur : 12 s.
- Empreinte des fichiers (D19, D-124) : la sauvegarde de la nuit relève toujours l'empreinte complète des fichiers (chemin, taille et contenu) et note sa durée (`state/files-fingerprint-seconds` : toute la commande d'empreinte, démarrage du conteneur et comptage des tables compris ; toute sauvegarde à empreinte complète la note, déploiement compris). Si elle a pris plus de 20 s, les sauvegardes des déploiements et des retours arrière ne relèvent plus que le chemin et la taille, pour ne pas allonger la mise en ligne (journal : « empreinte des fichiers légère (chemin et taille) … ») ; le test de restauration compare selon l'empreinte de l'instantané.
- Minuteries et services : `systemctl list-timers 'fildeau-*'` ; dernier passage : `systemctl status fildeau-backup fildeau-restore-test fildeau-watch`.

**Perte de données maximale** : depuis la dernière sauvegarde, donc au plus un jour, sauf sauvegarde faite avant une intervention.

### Effacement de la nuit (durées de conservation)

`purge_expired` passe avant la sauvegarde de la nuit (`fildeau-backup.service`, `ExecStartPre=-` : un échec n'empêche pas la sauvegarde ; il ne se voit que dans le journal du service, alerte prévue avec T3, R21). Une ligne par application : `journalctl -u fildeau-backup --since today`.

- Sessions expirées et traces de connexion de plus de 90 jours.
- Notifications (spec 004, D-212) : celles de plus de 90 jours, lues ou non, et les appareils des comptes désactivés (nombres au journal).
- Employés (D-075, D-186) : sans durée choisie par la Direction (page « Congés / Vacances »), seules les photos des comptes désactivés sont effacées (« aucune durée de conservation choisie, aucune absence ni demande effacée ») ; avec une durée (2, 3, 5 ou 10 ans après le dernier jour) : demandes de congé, absences du planning et droits annuels plus anciens, nombres au journal (`staff.purge`). Le journal garde les dates des absences et des congés effacés (TM-020, R20).
- Groupes de discussion (spec 012, D-238) : rien n'est effacé ; messages et fichiers sont gardés tant que le groupe existe, même archivé (fichiers dans `media/discussions/`, sauvegardés comme les autres). Un message retiré par son auteur perd tout de suite son texte et ses fichiers.
- Documents de la rubrique (spec 016, FR-027) : aucune durée de conservation, rien n'est effacé la nuit. Un document retiré par le bureau garde sa ligne et son journal (qui, quand, quel document) ; son fichier est effacé juste après l'enregistrement du retrait. Un effacement impossible ne fait pas échouer le retrait : il reste noté au journal de l'application (« Fichier d'un document retiré non effacé », avec le chemin interne seulement).
- Rien d'autre : aucune donnée métier n'est effacée sans une règle écrite et sa décision.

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

**Suivi** : `systemctl list-timers fildeau-intake.timer`, `systemctl status fildeau-intake`, `sudo journalctl -t fildeau | grep intake`. Une ligne par passage, sans adresse, objet ni texte : `RESULT intake-fetch ok emails=<n> bons=<n> lignes=<n>`. Pendant un déploiement, une sauvegarde ou une restauration, le passage est sauté (`skipped`) et le suivant reprend les e-mails. Limites : 50 e-mails par passage, 300 par jour, 30 Mo par e-mail ; un e-mail qui fait échouer la relève trois fois devient une ligne « à lire dans la boîte des bons » et la relève continue.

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

## Restauration complète sur un nouveau serveur (serveur perdu, SC-006)

Objectif : service rendu en moins de 2 heures. La partie données (récupérer la sauvegarde, recharger la base et les fichiers, démarrer l'application, vérifier) est répétée chaque dimanche par `restore-test`, depuis la copie hors du serveur. **Le chemin complet ci-dessous n'a pas encore été répété** : le faire une fois sur un serveur temporaire (quelques heures de VPS, accord de JP pour le coût).

Il faut : la clé SSH de JP, le mot de passe restic et les clés S3 (gestionnaire de mots de passe de JP ; à défaut, de nouvelles clés S3 dans l'espace client), le nom, la région et l'adresse S3 du bucket (fiche « Exploitation » du Drive), et le digest de la version en service avant la panne (dernière ligne `RESULT deploy ok` de l'action GitHub « Déployer le dev partagé »).

1. Nouveau VPS (JP, espace client OVHcloud, avec sa clé SSH), puis `bootstrap.sh harden`, `bootstrap.sh install --domain <nom du nouveau serveur>` et l'étape `files` (en tête de `deploy/server/bootstrap.sh`).
2. Sous l'utilisateur `deploy`, récupérer la dernière sauvegarde à part : `read -rs AWS_ACCESS_KEY_ID`, `read -rs AWS_SECRET_ACCESS_KEY` (rien ne s'affiche), `export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION=<région>`, puis `restic --repo s3:https://<adresse S3>/<bucket>/fildeau restore latest --target /srv/fildeau/restore-test/recuperation` (mot de passe restic demandé au clavier).
3. En administrateur, dans `/srv/fildeau` : remplacer les fichiers de `config/` (`.env`, `restic-password`, `offsite.env`, `monitor.env`) par ceux récupérés (0600, propriétaire `deploy`) : la clé Django de `.env` doit rester l'ancienne, sinon chaque compte équipé de la double authentification est à réinitialiser (« Secrets ») ; puis remettre `FILDEAU_DOMAIN` au nom du nouveau serveur dans `config/.env` ; copier les fichiers de `data/media/` récupérés (propriétaire `10001:deploy`, comme le dossier). Le dépôt restic local créé par l'installation porte le mot de passe généré à l'installation : le mettre de côté (`mv backups/restic backups/restic-installation`) et en créer un, sous `deploy`, avec l'ancien : `restic init --repo /srv/fildeau/backups/restic --password-file /srv/fildeau/config/restic-password`.
4. Base, sous `deploy` : écrire le digest dans `state/current` (`sha256:<64 caractères>`), puis `fildeau compose up --detach db` (base vide ; rôle applicatif créé avec l'ancien mot de passe) et `fildeau compose exec -T db pg_restore --username postgres --dbname fildeau --exit-on-error < /srv/fildeau/restore-test/recuperation/srv/fildeau/backups/staging/fildeau.dump`.
5. Bouton de déploiement : nouvelle clé de déploiement (`bootstrap.sh deploy-key`), secrets `DEPLOY_HOST` et `DEPLOY_KNOWN_HOSTS` de l'environnement GitHub `dev-partage` mis à jour (et `DEPLOY_DOMAIN`, s'il existe : nom du nouveau serveur) ; puis « Déployer le dev partagé » sur le commit de ce digest (sauvegarde, empreintes, démarrage de l'application et de Caddy, certificat).
6. Contrôles : `/healthz`, `fildeau backup` (copie hors du serveur comprise), `fildeau restore-test`, connexion de JP. Garder `restore-test/recuperation` jusqu'à la validation de JP, puis le supprimer (il contient des données et des secrets).

## Comptes

Premier compte Direction, puis tout compte de secours (le mot de passe est saisi au clavier, jamais transmis) :

```bash
sudo -iu deploy /srv/fildeau/bin/fildeau compose run --rm --no-deps app \
    python manage.py create_account --username <identifiant> --role direction
```

Rôles : `direction`, `bureau`, `technicien` ; `--provisional` impose un changement de mot de passe à la première connexion. Les autres comptes se créent ensuite dans l'application : « Employés », « Ajouter un employé » ; le compte d'un employé s'ouvre depuis sa fiche, bouton « Compte et accès » (lot F4, D-180).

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
- **Clés S3 de la copie hors du serveur** (`config/offsite.env`) et **adresses de signal** (`config/monitor.env`) : saisies au clavier par `offsite-setup` et `monitor-setup`, jamais collées dans une conversation. Perdues : en créer de nouvelles (espace client OVHcloud, Healthchecks.io) et relancer la commande.
- Mise à jour des fichiers d'exploitation du serveur depuis `main` : commande en tête de `deploy/server/bootstrap.sh` (étape `files`). **Le déploiement (bouton ou automatique) ne livre que l'image** : cette étape suit toute modification de `deploy/` fusionnée sur `main` (`compose.yaml`, `caddy/`, commande `fildeau`, timers). Si la configuration de Caddy a changé : la recharger sans coupure (« Modifier Caddy »). Si le service `app` de `compose.yaml` a changé (par exemple ses limites de mémoire et ses droits, D-067) : le prochain déploiement par le bouton recrée l'application avec les nouveaux réglages, sans interruption (redéployer la version en service suffit) ; `fildeau compose up --detach app` le fait aussi, mais coupe quelques secondes : hors des heures de travail. Si le service `db` a changé (par exemple sa limite de mémoire de 1 Go, D-158, lot T1) : `fildeau compose up --detach db`, **hors des heures de travail seulement** : la base redémarre avec les mêmes données (montage de l'hôte), quelques secondes de coupure ; l'application vérifie ses connexions avant de les réutiliser (`CONN_HEALTH_CHECKS`) et se reconnecte seule ; contrôler ensuite `fildeau compose ps` (base « healthy ») et `/healthz`. Le déploiement ne recrée jamais `db`. Le volume `fildeau_tmp`, monté sur `/tmp` (sur le disque, hors de la limite de mémoire), est le seul volume Docker admis par la commande `fildeau`.

## Incidents

| Situation | Que faire |
|---|---|
| Déploiement en échec | Lire la ligne `RESULT … failed step=<étape>` (ou le motif `refusé : …` de la porte SSH, rien n'a alors été touché) et `sudo journalctl -t fildeau -t deploy-entry`. L'ancienne version tourne ; la sauvegarde « avant » est dans restic. Corriger, puis redéployer. |
| Mise en ligne automatique en échec (run rouge après une fusion) | Lire le résumé du run : ligne « Serveur » (comme au bouton, ci-dessus), « Le site n'a pas répondu à GitHub » (rien n'a été fait : « Déployer », point 6), code 10 (« Déployer », point 5), « Coupure » de la sonde ou « écart(s) » des contrôles (la version est en service : vérifier, corriger ou revenir en arrière). Une fois corrigé : relancer le run si son commit est encore le dernier de `main`, sinon la fusion suivante part d'elle-même ; ou le bouton. |
| Résumé « Rien à faire » | Normal : `main` a avancé (le commit suivant part après sa propre CI) ou cette version est déjà en service. Si la CI du commit suivant échoue, rien ne part : la corriger, ou déployer par le bouton le commit voulu. |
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
| « Votre double authentification ne peut plus être vérifiée » (« application illisible » au journal) | La clé Django a changé sans garder l'ancienne : « Secrets », clé Django ; sinon, réinitialiser le compte. |
| Disque presque plein (alerte dès 85 %) | `df -h /srv/fildeau /var/lib/docker /` pour voir lequel. Ne rien supprimer dans `data/` ni `backups/`. Agrandir le disque ou réduire la rétention avec l'accord de JP. |
| Diagnostic dans le conteneur de l'application | L'image n'a ni shell ni outils système (T112) : pas de `sh`. Utiliser `fildeau compose exec app python manage.py shell -c "…"` ou `fildeau compose exec app python -c "…"`, `fildeau compose logs --tail 100 app` pour les journaux et `fildeau compose cp` pour copier un fichier. |

## Interdits

- `docker compose down -v`, `docker volume rm` ou `prune`, `docker system prune --volumes` : `fildeau compose` les refuse ; ne pas les taper directement non plus.
- Supprimer ou modifier quoi que ce soit dans `/srv/fildeau/data/` ou `/srv/fildeau/backups/`, ou lancer `restic forget` à la main.
- Charger des données de démonstration ou vider la base : les commandes concernées refusent sur le serveur (`FILDEAU_DATA_PROTECTED=1`).
- Afficher ou interroger les données réelles depuis un agent : contrôles par comptages et empreintes seulement.
- Migration destructive sans les deux temps et l'accord explicite de JP.
- Recréer `app`, `caddy` ou `db` à la main (`fildeau compose up --detach …`, `restart`) pendant les heures de travail : cela coupe le service ; le déploiement (bouton ou automatique) remplace l'application sans coupure. Poser ou retirer à la main les fichiers de `state/switch/` : seule la commande `fildeau` les gère.
