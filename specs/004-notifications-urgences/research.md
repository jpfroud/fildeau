# Research: Notifications et urgences

Choix faits sans attendre (consigne du 18.12.2026), consignés en décisions proposées D-210 à D-219. Sources lues le 18.12.2026 : fiches PyPI (JSON) de `pywebpush`, `py-vapid` et `http-ece` ; RFC 8291 et RFC 8292 (texte de l'IETF). La page d'Apple sur les notifications web n'a pas pu être lue (page rendue par script) : ses exigences sont traitées comme non vérifiées (R6).

## R1. Envoi des notifications web sans nouvelle dépendance (D-210)

- **Retenu** : chiffrement « aes128gcm » de la RFC 8291 (ECDH P-256, HKDF-SHA-256, AES-128-GCM, un seul enregistrement de 4096 octets) et en-tête `Authorization: vapid t=<JWT ES256>, k=<clé publique>` de la RFC 8292, écrits avec `cryptography` (déjà une dépendance de l'application depuis T2, D-160) et envoyés par `urllib.request` (bibliothèque standard, TLS vérifié). Environ 120 lignes, vérifiées par les valeurs de test de l'annexe A de la RFC 8291 (en-tête et texte chiffré attendus octet par octet) et par la vérification de la signature VAPID avec la clé publique.
- **Écartés** : `pywebpush` 2.5.0 (MPL-2.0 ; tire `aiohttp`, `requests`, `http-ece` et `py-vapid` : quatre dépendances d'exécution de plus pour un envoi) ; `http-ece` 1.2.3 (MIT, publiée le 17.12.2026) et `py-vapid` 1.9.6 (MPL-2.0) seules : deux dépendances pour une centaine de lignes, dont une publiée la veille du lot. Les deux reposent elles-mêmes sur `cryptography`.
- La cryptographie elle-même reste celle de `cryptography` ; le code de l'application ne fait qu'assembler les étapes décrites par la RFC, et les valeurs de test empêchent un assemblage faux.

## R2. Adresses des services de notification (D-210, TM-021)

L'adresse d'envoi (« endpoint ») vient du navigateur, donc d'une personne connectée : sans contrôle, le serveur pourrait être poussé à envoyer des requêtes vers une adresse interne (SSRF).

- Acceptées seulement : `https`, port par défaut, sans identifiant ni fragment, 1 000 caractères au plus, et un hôte de la liste des services connus : `fcm.googleapis.com` (Chrome, Edge sur Android, Samsung Internet, Opera), `updates.push.services.mozilla.com` (Firefox), `web.push.apple.com` (Safari, iPhone), et les hôtes en `.notify.windows.com` (Edge sur Windows). Une adresse IP, un autre hôte ou un autre port sont refusés à l'activation, et de nouveau à l'envoi. Les redirections ne sont jamais suivies (une réponse 3xx compte comme un échec) : un service ne peut pas renvoyer le serveur vers une autre adresse.
- Clés de l'abonnement contrôlées : `p256dh` = point P-256 non compressé de 65 octets (vérifié par `cryptography`), `auth` = 16 octets.
- Réponse 404 ou 410 du service : appareil retiré (FR-007). 413, 400 ou 403 : compté en échec, appareil gardé (une clé VAPID changée ou un JWT refusé ne doit pas vider la liste de tout le monde).

## R3. Moment et durée de l'envoi (D-210)

- Après la validation de la transaction (`transaction.on_commit`), dans le processus de la requête, en parallèle (8 envois à la fois au plus), avec 5 s de délai par envoi et 8 s pour l'ensemble : la notification part en moins de 5 s (SC-001) sans file d'attente ni service permanent.
- Pas de nouvel essai : la cloche reste la référence (FR-002) et l'alerte au bureau couvre une urgence sans réponse (US3). Chaque échec est compté sur l'appareil (date du dernier échec) ; les journaux ne contiennent ni adresse d'envoi ni texte.
- En-têtes : `TTL` 3600 s pour une urgence et 86 400 s pour le reste ; `Urgency: high` pour les urgences et leurs alertes, `normal` sinon ; `Content-Encoding: aes128gcm`.
- **Écartés** : file d'attente en base vidée par la tâche périodique (jusqu'à une minute de retard, contraire à SC-001) ; fil d'exécution en arrière-plan dans gunicorn (perdu lors d'un remplacement progressif de l'application, D-071).

## R4. Clés VAPID créées sur le serveur (D-211, FR-029)

- `fildeau push-setup` (sous-commande du script du serveur, comme `intake-setup`) fait créer une paire P-256 par l'image en service (`python manage.py push_keys`), récupère les deux valeurs par un tube (jamais affichées, jamais dans les arguments d'une commande, jamais dans un journal) et les écrit dans `config/push.env` (droits 0600, compte `deploy`), à côté de `config/intake.env`. Elle refuse d'écraser des clés existantes : changer la clé rendrait muets tous les appareils déjà activés.
- Le script ajoute les valeurs de ce fichier à l'environnement de chacune de ses commandes `docker compose` (comme le mot de passe de la relève, jamais en argument) ; `compose.yaml` les passe à l'application par `${FILDEAU_PUSH_PUBLIC_KEY:-}` et `${FILDEAU_PUSH_PRIVATE_KEY:-}`, vides tant que le fichier n'existe pas. Un fichier à part plutôt que `config/.env` : la commande n'écrit jamais dans le fichier des secrets principaux, et retirer `push.env` suffit pour arrêter les notifications des appareils.
- La clé publique est publique par nature (le navigateur la reçoit pour s'abonner) ; la clé privée ne quitte jamais le serveur.
- Les clés sont lues par l'application au démarrage : elles servent à partir de la mise en ligne suivante, automatique à la fusion suivante ou lancée par le bouton (action `deploy` de la version déjà en service, que le serveur accepte : remplacement progressif, sans coupure, à toute heure). Aucun service n'est recréé à la main. Sans clés, tout le reste marche (cloche, urgences, alertes dans l'application) et Profil dit que les notifications de l'appareil ne sont pas encore prêtes.
- Champ `sub` du JWT : l'adresse du site (`https://…`, réglage existant du serveur), jamais une adresse e-mail.

## R5. Tâche périodique (D-212)

- Alerte au bureau : `manage.py notifications_tick`, toutes les minutes, par un minuteur systemd (`fildeau-notifications.timer`) qui lance un conteneur éphémère de la version en service, comme la relève des bons (D-179). Une alerte en retard d'une minute au plus ; un serveur arrêté rattrape au passage suivant (cas limite de la spécification).
- Exactement une fois : la ligne d'envoi est verrouillée (`select_for_update(skip_locked=True)`), l'alerte n'est créée que si `alerted_at` est vide, puis `alerted_at` est noté dans la même transaction. Deux passages en même temps ne doublent rien (test).
- « Sans réponse » se calcule aussi à l'affichage (délai dépassé sans réponse) : le tableau de bord est juste même si la tâche du serveur n'est pas encore installée ou en retard.
- Effacement des notifications de plus de 90 jours : crochet `purge_expired()` de l'application, appelé par la purge de nuit existante (D-177, comme les bons sans suite).
- **Écartés** : service permanent (un conteneur de plus à remplacer à chaque mise en ligne) ; calcul seulement à l'affichage (aucune notification ne partirait si personne n'ouvre l'application).

## R6. iPhone et navigateurs (FR-005)

- Non vérifié auprès d'Apple (page non lisible par l'agent) : notifications web seulement pour une application ajoutée à l'écran d'accueil, sur un système récent. Profil le traite par détection : `PushManager` absent ou page hors écran d'accueil sur iPhone → explication de l'ajout ; autorisation refusée → comment la redonner ; navigateur sans service worker → la cloche seule.
- Le manifeste d'application web existe déjà (`core/manifest.webmanifest`, `display: standalone`, D-041) : l'ajout à l'écran d'accueil donne une application, condition des notifications sur iPhone.
- À vérifier au premier usage sur de vrais téléphones (backlog : « vrais téléphones au premier usage »).

## R7. Service worker (D-213)

- `/sw.js` servi par une vue publique à la racine (portée `/` ; un fichier sous `/static/` n'aurait que la portée `/static/`), `Content-Type: text/javascript`, sans aucune donnée. Publique parce que le navigateur relit le service worker de lui-même, parfois après la fin de la session : une redirection vers la connexion ferait échouer la mise à jour. Il affiche le titre « Fildeau » et le texte reçu (« Urgence n° 2026-0142 ») avec une étiquette par notification, puis, au toucher, ouvre ou met au premier plan l'adresse reçue, seulement si elle est sur le même site.
- Aucune mise en cache de pages : le service worker ne sert qu'aux notifications (pas d'usage hors ligne, pas de données gardées sur le téléphone).

## R8. « Je la prends » à plusieurs en même temps (SC-002)

- Une transaction par réponse : ligne de l'envoi verrouillée (`select_for_update`), état relu, puis planification par le service de planning existant, sous le même verrou que les autres écritures de l'intervention. La deuxième réponse attend le verrou, relit « prise » et reçoit « Déjà prise par <nom> » sans rien changer.
- Test de concurrence : 20 fils, chacun avec sa connexion et une vraie transaction (comme les tests de concurrence de la V1).

## R9. Pastille et rafraîchissement (FR-002)

- Le nombre vient d'un processeur de contexte (une requête de comptage indexée, seulement pour un compte connecté) et d'un fragment rechargé toutes les 60 s par un petit script (`bell.js`, appel `htmx.ajax`), sans expression évaluée (CSP stricte : pas de `unsafe-eval`, `allowEval:false`).
- Seulement quand la page est visible (API de visibilité de la page), et aussitôt quand elle le redevient : chaque requête prolonge la session (`SESSION_SAVE_EVERY_REQUEST`, expiration après 7 jours sans utilisation) ; un onglet caché ne doit pas la garder ouverte. Une page laissée visible la prolonge comme une utilisation, dans la limite absolue de 30 jours (`MAX_SESSION_AGE`) : risque résiduel accepté (TM-022).
- « 9+ » au-delà de 9 ; texte caché pour les lecteurs d'écran : « 3 notifications non lues ».
