# Routes et commandes : Notifications et urgences

Pages rendues par le serveur sous la CSP stricte ; seule l'activation d'un appareil demande du script (API des navigateurs). `connecté` : tout compte actif ; `office` : Direction et Bureau ; `direction` : Direction seule ; un technicien reçoit 403 sur les adresses `office` et `direction` (SC-006). Toute action modifiante est un `POST` avec jeton CSRF ; chaque envoi, renvoi, retrait, réponse et réglage va au journal.

## Notifications (cloche)

| Méthode | Adresse | Nom | Droit | Rôle |
|---|---|---|---|---|
| GET | `/notifications/` | `notifications:list` | connecté | liste des siennes, plus récentes d'abord, 50 par page (`?page=`) ; remplace la page « bientôt » à la même adresse (D-144) |
| GET | `/notifications/pastille/` | `notifications:bell` | connecté | JSON `{"unread": n, "badge": "3" ou "9+", "spoken": "3 notifications non lues"}` (nombre, texte du point rouge et texte caché, calculés par le serveur comme dans `base.html`), relu toutes les 60 s par `bell.js` (`fetch` sans suivre de redirection, R7) ; `Cache-Control: no-store` ; anonyme : redirection vers la connexion, gardée par le script comme un échec |
| GET | `/notifications/<id>/` | `notifications:open` | connecté, destinataire | marque lue, puis redirige vers la page liée si la personne y a encore accès, sinon affiche la notification sans lien (FR-003, FR-013) ; 404 pour la notification d'un autre |
| POST | `/notifications/tout-lu/` | `notifications:read_all` | connecté | « Tout marquer comme lu » |

## Appareils (Profil)

| Méthode | Adresse | Nom | Droit | Rôle |
|---|---|---|---|---|
| GET | `/profil/notifications/` | `notifications:devices` | connecté | ses appareils (nom, date d'activation), activation, explications (iPhone, autorisation refusée, navigateur incapable, clés absentes du serveur) |
| POST | `/profil/notifications/activer/` | `notifications:subscribe` | connecté | JSON `{endpoint, keys: {p256dh, auth}}` envoyé par le script de la page (jeton CSRF en en-tête) ; contrôle de l'adresse (research.md R2) et des clés ; crée ou reprend l'appareil, puis envoie la notification d'essai ; 400 si refusé, sans détail technique |
| POST | `/profil/notifications/<id>/essai/` | `notifications:test` | connecté, propriétaire | notification d'essai vers cet appareil ; 404 pour l'appareil d'un autre |
| POST | `/profil/notifications/<id>/retirer/` | `notifications:remove` | connecté, propriétaire | retire l'appareil ; 404 pour l'appareil d'un autre |
| GET | `/sw.js` | `notifications:service_worker` | public | service worker (portée `/`), `text/javascript` ; aucune donnée ; seule route publique ajoutée à l'inventaire (`tests/test_access_inventory.py`) |

Le manifeste d'application web existe déjà (`core/manifest.webmanifest`, `display: standalone`, D-041) : rien à ajouter pour l'écran d'accueil.

## Urgences

| Méthode | Adresse | Nom | Droit | Rôle |
|---|---|---|---|---|
| GET, POST | `/urgences/<numéro>/envoyer/` | `notifications:dispatch` | office | formulaire d'envoi (FR-015) : mode, intervenant, début, durée, message ; pour chaque intervenant : absences du jour, interventions à cette heure, appareil actif, lien d'appel ; rappel du rendez-vous et des intervenants remplacés ; 409 avec l'état à jour si une autre urgence vient d'être ouverte |
| POST | `/urgences/<id>/renvoyer/` | `notifications:resend` | office | renvoi aux mêmes destinataires (ou, pour l'équipe, aux intervenants disponibles à ce moment) ; relance le délai |
| POST | `/urgences/<id>/retirer/` | `notifications:withdraw` | office | retire une proposition à l'équipe encore ouverte |
| GET | `/urgences/<id>/` | `notifications:card` | destinataire | fiche de l'urgence pour qui l'a reçue : envoi désigné → réponse ; proposition ouverte → fiche réduite (FR-026) et « Je la prends » ; proposition fermée → « Prise par <nom> » ou « n'est plus proposée », sans détail ; 404 pour qui ne l'a pas reçue |
| POST | `/urgences/<id>/repondre/` | `notifications:answer` | intervenant désigné | `answer=ack` ou `answer=decline` (+ `reason`, 200 caractères) ; une seule réponse |
| POST | `/urgences/<id>/prendre/` | `notifications:take` | destinataire de la proposition | « Je la prends » ; « Déjà prise par <nom> » ou « n'est plus proposée » sans rien changer |
| GET, POST | `/reglages/notifications/` | `notifications:settings` | direction | délai d'alerte (5 à 60 minutes) |

Réponses communes : intervention ou envoi inconnu → 404 ; intervention dans un statut qui ne permet pas l'envoi (FR-014) → message et retour à la fiche ; deuxième réponse → message « Vous avez déjà répondu » sans rien changer.

## Menu, en-tête et autres écrans

- En-tête (bureau et téléphone) : cloche vers `notifications:list` avec pastille rouge et nombre non lu ; texte caché « 3 notifications non lues » (FR-002).
- Profil : carte « Notifications » avec le lien « Notifications de mes appareils » (`notifications:devices`).
- Onglets de « Paramètres » : « Notifications » (Direction).
- Fiche du bureau : « Envoyer en urgence » (lien vers `notifications:dispatch`, dans l'encadré inscrit par `notifications` : le gabarit de la fiche ne nomme pas la route) et l'état de l'urgence ouverte, avec ses actions.
- Fiche du technicien et « Mon planning » : état de l'urgence, réponses, propositions ouvertes en tête.
- Tableau de bord : bloc « Interventions urgentes (n) » avec l'état de chaque urgence (FR-024).

## Commande Django : `python manage.py notifications_tick`

Une passe : alertes au bureau des envois arrivés à échéance sans réponse (et des envois dont l'intervenant désigné a été désactivé), une seule fois chacun ; fermeture des envois encore ouverts d'une intervention terminée, facturée, non facturable ou annulée (R5) ; puis envoi des notifications créées. Sortie : une ligne `RESULT notifications alerts=<n> pushed=<n> failed=<n>` (jamais de nom, d'adresse ni de texte). Code de sortie 0 même sans rien à faire.

## Commande Django : `python manage.py push_keys`

Crée une paire de clés VAPID et l'écrit sur la sortie standard, au format `NOM=valeur` (deux lignes), pour `fildeau push-setup` seulement ; ne lit ni n'écrit la base. Avec `--check` : dit seulement si les clés de l'environnement sont présentes et forment une paire valide (`RESULT push keys ok|missing|invalid`), sans les afficher.

## Commandes du serveur (`deploy/bin/fildeau.py`, compte deploy)

| Commande | Effet |
|---|---|
| `fildeau push-setup` | fait créer les clés par l'application en service (`compose exec -T app python manage.py push_keys`, sortie lue par un tube et jamais écrite au journal du conteneur, R10), les écrit dans `config/push.env` (0600) sans les afficher ; refuse si le fichier existe ou pendant une opération ; vérifie ensuite qu'un nouveau conteneur lit une paire valide (`compose run --rm --no-deps -T app python manage.py push_keys --check`, R16) ; servies à la mise en ligne suivante (D-211). Sortie : `RESULT push-setup created` |
| `fildeau notifications-tick` | une passe de `notifications_tick` avec la version en service (`compose run --rm --no-deps -T app python manage.py notifications_tick`), aussi pendant une sauvegarde, une mise en ligne ou un retour arrière ; `skipped` seulement pendant la page de maintenance (`state/switch/maintenance`, R13) ; `absent` si la version en service n'a pas la commande (retour arrière) ; sinon l'état de sa ligne `RESULT` ; note l'heure de la passe dans `state/notifications-tick` (sauf échec) |
| `fildeau watch` (existant) | nouveau motif « notifications » : alerte quand `state/notifications-tick` a plus de 10 minutes ; rien tant que le minuteur n'a jamais tourné (R14) ; essai avec `fildeau watch --essai notifications` comme les autres motifs (`TRIALS`) |

`compose.yaml` fait lire `config/push.env` par chaque conteneur de l'application (`env_file` de `x-app`, `required: false`) : aucune commande du script ne transmet les clés (R16) ; les conteneurs de répétition (`docker run`) ne les ont pas.

Minuteur : `fildeau-notifications.timer` (chaque minute) lance `fildeau-notifications.service` (`Type=oneshot`, `User=deploy`, `TimeoutStartSec=50s`). Installés et activés par `bootstrap.sh files`.
