# Implementation Plan: Groupes de discussion

**Branch**: `f10-groupes-discussion` (lot F10 ; dossier `specs/012-groupes-discussion/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/012-groupes-discussion/spec.md`

## Summary

Une nouvelle application Django `chat` porte les groupes de discussion : groupes et membres gérés par le bureau, conversation (texte, photos, PDF), retrait d'un message par son auteur, archivage par la Direction, non-lus par membre et rafraîchissement de la conversation ouverte toutes les 15 s par un fichier de script (CSP inchangée), en requêtes passives qui ne prolongent pas la session. Elle se place sous les notifications : chaque message part par un point d'appel (`apps/chat/notify.py`) où l'application `notifications` s'inscrit au démarrage, comme les congés (D-188) ; la cloche garde une ligne par groupe tant qu'elle n'est pas lue, l'appareil sonne à chaque message avec le seul texte « Nouveau message ». Les fichiers reprennent les contrôles de la V1 (`apps/core/uploads.py`) et la chaîne des photos du terrain (réduites, sans métadonnées, D-038). La rubrique « Groupes de discussion » du menu et la tuile de l'« Accès rapide » mènent à la liste au lieu de la page « Bientôt », avec la pastille rouge des non-lus. Décisions proposées D-230 à D-238, menaces TM-035 à TM-039.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; un fichier de script sans bibliothèque (`chat.js` : envoi, rafraîchissement, messages précédents, présence), sous la CSP stricte.

**Primary Dependencies**: aucune nouvelle. Fichiers : `apps/core/uploads.py` (contrôles de la V1) et `apps/interventions/photos.py` (réduction et vignettes des photos du terrain) ; préparation des photos au téléphone par `core/field.js` (`data-reduce`, T1) ; notifications de F2 (`apps/notifications`).

**Storage**: PostgreSQL 18 ; migration `chat/0001_initial` (quatre tables nouvelles) et `notifications/0002` (un lien facultatif vers le groupe, un nombre avec sa valeur par défaut en base, deux types de plus, une contrainte unique partielle), toutes additives et compatibles avec la version en service (D-071, `apps/core/migration_safety.py`). Fichiers sous `MEDIA_ROOT/discussions/<année>/<nom aléatoire>`, servis seulement par une vue qui contrôle l'appartenance au groupe.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : unitaires (non-lus, liens dans le texte, présence, ordre des messages), intégration (services, vues, droits, négatifs pour chaque adresse), concurrence (deux envois simultanés dans le même groupe en vraies transactions : ordre et aucun oubli au rafraîchissement), nombre de lectures borné quel que soit le nombre de messages (1 000), notifications (une ligne par groupe, coupure, présence) ; Playwright (bureau 1280×800, téléphone 390×844, axe ; deux navigateurs pour le rafraîchissement) ; passage de l'agent dans le navigateur sur une instance locale fictive (port 8797).

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; navigateurs récents, au bureau et au téléphone.

**Project Type**: application web serveur (rendu HTML ; script pour l'envoi sans rechargement et le rafraîchissement).

**Performance Goals**: conversation ouverte en moins d'une seconde avec 1 000 messages (SC-003), nombre fixe de lectures de la base par page et par rafraîchissement ; rafraîchissement : une requête toutes les 15 s par conversation visible, réponse vide de quelques centaines d'octets quand rien n'a changé ; pastille du menu : une requête de comptage indexée par page.

**Constraints**: CSP inchangée (`script-src 'self'`, aucun style en ligne, `img-src 'self' data:`) ; texte vers les appareils : « Nouveau message » ou « Ajout à un groupe » seulement (FR-015) ; aucun texte de message au journal ; migrations compatibles (D-071) ; frontières des couches vérifiées (`tests/test_boundaries.py`) ; ne pas toucher aux écrans d'urgence de F2 ni à « Envoyer en urgence » (look-C en cours) ; français simple ; nouvelles règles de style dans une section à part de `site.css` (classes `chat-`) ; accessibilité (FR-026) : un avis caché à l'écran (`role="status"`) annonce « 2 nouveaux messages » quand le rafraîchissement en ajoute, sans déplacer le focus ; pastilles lues « (3 non lus) » comme celle des bons au menu ; menu « ⋯ » d'un message en `<details>` dont le résumé est nommé « Actions du message ».

**Scale/Scope**: une dizaine de comptes, quelques groupes, quelques dizaines de messages par jour ; 16 routes nouvelles (liste, tous les groupes, création, conversation, rafraîchissement, messages précédents, envoi, présence, notifications coupées, membres, rejoindre, retrait, archivage, réactivation, fichier, vignette) ; 3 gabarits du socle retouchés (menu, rubriques, tuiles de l'accueil du téléphone) ; 4 fichiers des notifications retouchés.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-230 à D-238) | OK |
| II. Simplicité et réversibilité | Une app de plus, quatre tables retirables ; pas de WebSocket ni de service permanent (rafraîchissement par requêtes courtes, research.md R1) ; aucune dépendance nouvelle ; réutilise les contrôles de fichiers, la chaîne des photos et les notifications existants | OK |
| III. Sécurité et confidentialité | Lecture réservée aux membres, Direction comprise (403, tests négatifs pour chaque adresse) ; fichiers servis après contrôle, `nosniff`, sans cache ; photos sans métadonnées ; texte échappé, liens `http(s)` seulement ; rien du contenu dans le journal ni vers les appareils ; modèle de menaces mis à jour (TM-035 à TM-039) | OK |
| IV. Tests et CI | Négatifs pour chaque adresse, concurrence, nombre de lectures borné, E2E à deux navigateurs avec axe ; inventaire des routes (aucune route publique ajoutée) ; aucun seuil abaissé, aucun contrôle retiré | OK |
| V. Chaîne de production sûre | Aucune dépendance ni image nouvelle ; même artefact, mêmes scans (CodeQL, Gitleaks, Trivy) ; mise en ligne du dev partagé par D-078 seulement, jamais en production | OK |
| VI. Exploitation et durabilité des données | Migrations additives et compatibles (D-071), vérifiées en CI et à la répétition ; retour arrière décrit (research.md R8, runbook) ; messages et fichiers gardés tant que le groupe existe (D-238), fichiers sur le volume persistant des pièces jointes ; seule suppression : le retrait d'un message par son auteur (FR-012), journalisé sans contenu ; journal sans texte de message | OK |
| VII. Responsabilité humaine | Décisions D-230 à D-238 « proposé (agent), à valider au premier usage » ; conservation, nom du groupe sur l'écran verrouillé et vidéos portés au client (spec, « Questions pour le client ») ; aucune validation humaine remplie par l'agent | OK |
| VIII. Connaissances et preuves | Spec, plan, recherche et tâches dans `specs/012-groupes-discussion/` ; conclusions de la revue technique intégrées au plan ; sources de la discovery citées par leur repère ([F220], [F227], [E]) ; compatibilité de `renotify` notée avec sa source et sa date (research.md R4) | OK |

## Design

### Couches et point d'appel (D-231)

`chat` se place au-dessus d'`interventions` (il reprend la chaîne des photos) et sous `notifications` : il lit `core`, `accounts` et `interventions` ; il n'importe ni `staff`, ni `exports`, ni `intake`, ni `notifications` ; aucune app du dessous ne l'importe (`tests/test_boundaries.py`, nouvelles entrées). `notifications` ne lit `chat` que par deux portes : `apps/chat/notify.py` (inscription des auditeurs) et `apps/chat/access.py` (`member_group_names(user, group_ids)` : parmi ces groupes, ceux dont la personne est membre, avec leur nom) ; le test des frontières refuse tout autre import de `chat` par `notifications` (revue, R7). La clé étrangère `Notification.chat_group` et la migration nomment le modèle par sa chaîne (`"chat.Group"`), sans import.

- `apps/chat/notify.py` (nouveau, sans dépendance) : `register(event, fn)` et trois appels, faits **dans la transaction** de l'enregistrement (un auditeur qui lève fait échouer l'envoi : pas de message sans sa notification, comme le planning de F2) :
  - `message_posted(message, recipients, actor)` : `recipients` = membres à prévenir, déjà triés par `chat` (comptes actifs, ni l'auteur, ni les notifications coupées, ni les présents ; research.md R3) ;
  - `member_added(group, user, actor)` ;
  - `group_read(group, user)` : la personne a lu la conversation (ouverture, rafraîchissement actif) ; appelé avant la lecture des messages (voir « Présence et lecture »).
- `NotificationsConfig.ready()` inscrit `apps/notifications/chat.py` (nouveau) ; sans auditeur, `chat` marche seul (ses tests le vérifient).
- Liens par nom de route seulement : `core/templates/base.html` (menu), `core/sections.py` (tuile, rubrique) et `interventions/templates/interventions/_home_quick.html` (pastille de la tuile) nomment `chat:groups` ; liste fermée `CHAT_LINKS` vérifiée comme `STAFF_LINKS`.

### Modèle (data-model.md)

`Group` (nom, auteur, création, archivage, heure du dernier message), `Membership` (groupe, compte, ajouté par et quand, notifications coupées, dernier message lu, présence), `Message` (groupe, auteur, heure, texte, jeton d'envoi, retrait ; ou ligne d'information avec son événement et la personne concernée), `MessageFile` (message, fichier, nom d'origine, type, taille, empreinte). Index `(group, id)` : chaque lecture d'une conversation est une plage d'identifiants dans un groupe.

### Envoyer un message (`apps/chat/services.py`, D-234)

`post(group, *, author, text, files, token)` :

1. Contrôles avant toute écriture : membre, groupe actif, texte de 2 000 caractères au plus (espaces seuls = vide), 10 fichiers au plus, au moins un texte ou un fichier ; chaque fichier contrôlé comme une pièce jointe de la V1 (`check_file`, 20 Mo, PDF ou image reconnue sur le contenu, extension cohérente, conseil pour le HEIC) ; une photo est ensuite réduite par `interventions.photos.reduce` (tournée, 2048 px, JPEG sans métadonnées, tour de décodage partagé) **avant** le verrou du groupe.
2. Jeton d'envoi (uuid de la page) : un message de cet auteur avec ce jeton existe déjà → il est rendu tel quel, rien n'est créé (nouvel essai sur un réseau faible, comme le jeton du terrain). Ce premier contrôle n'est qu'un raccourci : le jeton est relu sous le verrou du groupe (étape 3) ; un doublon trouvé là rend le message existant et efface les fichiers de ce second essai ; une violation de l'unicité (auteur, jeton), rattrapée dans un point de sauvegarde (`transaction.atomic` imbriqué), devient un refus, jamais une erreur 500 (revue, R3).
3. Fichiers écrits sous un nom généré (`save_upload`) ; puis, dans la transaction : verrou de la ligne du groupe (`select_for_update`), contrôle « actif » et jeton relus, création du message et de ses fichiers, `last_message_at`, auteur marqué comme ayant lu jusqu'à son message, choix des destinataires, `notify.message_posted`. Un échec efface les fichiers déjà écrits (comme `attachments.add_all`).
4. Le verrou du groupe sérialise les écritures d'un groupe : les identifiants d'un groupe sont validés dans leur ordre, si bien que « les messages après n » n'oublie jamais un message validé plus tard avec un identifiant plus petit (research.md R2). Les lignes d'information et le retrait prennent le même verrou.

Journal (`core.audit.record`) : création, renommage, ajout et retrait de membre, archivage, réactivation, retrait d'un message (`chat.*`), avec l'identifiant du groupe (`object_type="chat.group"`, `object_id`) et la personne concernée ; jamais le nom du groupe, le texte d'un message ni le nom d'un fichier (FR-022, SC-007) : un renommage est journalisé sans l'ancien ni le nouveau nom (revue, R5). L'envoi d'un message n'est pas journalisé (il est lui-même la trace).

Noms des groupes (FR-001) : création, renommage et réactivation contrôlent le nom (1 à 60 caractères, unique parmi les groupes actifs sans tenir compte des majuscules) puis écrivent dans un point de sauvegarde ; si deux personnes prennent le même nom au même instant, la violation de la contrainte unique partielle devient l'erreur du formulaire (« Ce nom est déjà pris par un groupe actif »), jamais une erreur 500 (revue, R8).

### Conversation et rafraîchissement (`chat.js`, D-236)

- Page : les 50 derniers messages (`Message` + auteur en une lecture, fichiers en une lecture), séparateurs de jour, ses messages à droite ; « Messages précédents » charge les 50 d'avant (`?avant=<id>`, en script ou en page sans script). Le séparateur de jour est porté par le message qui ouvre un jour ; à la jonction avec les messages déjà affichés, le script retire le séparateur en double (revue, R9). À l'ouverture : `services.seen` lit tout (voir « Présence et lecture »).
- Rafraîchissement : toutes les 15 s **seulement si la page est visible**, aussitôt au retour sur l'onglet ; `fetch(…, {redirect: "manual"})` vers `chat:poll` (`?apres=<dernier id affiché>&depuis=<plus ancien id affiché>&actif=0|1`) ; réponse JSON : HTML des nouveaux messages (rendu par le même gabarit, échappé par le serveur), dernier identifiant, identifiants des messages retirés depuis le plus ancien affiché, état « on peut écrire » et texte d'avis. Le script insère le HTML par un élément `<template>` et ignore un message déjà présent (aucun doublon, même avec un envoi en cours) ; il ne touche jamais la zone d'écriture. Les nouveaux messages sont rendus avec leur séparateur par rapport au message `apres` (R9). Un rafraîchissement `actif=1` passe par `services.seen` (lus, présence, cloche) ; `actif=0` ne marque rien comme lu (revue, R2).
- La vue est passive (`accounts.sessions.passive_view`) : ni elle ni le rappel de la double authentification ne prolongent la session (R17 de F2). Redirection (session terminée) : le rafraîchissement s'arrête et la page propose de se reconnecter ; 403 : « Vous ne faites plus partie de ce groupe », zone d'écriture fermée ; erreur réseau : nouvel essai au tour suivant, avis après trois échecs.
- Envoi : le script écoute l'évènement `submit` du formulaire, jamais le clic, et ignore un évènement déjà annulé (`defaultPrevented`) : pendant la préparation des photos, la garde de `field.js` (phase de capture, `apps/core/static/core/field.js:249`) arrête l'envoi avant lui ; le `FormData` est construit au moment de l'envoi, avec les photos déjà réduites. Il poste le formulaire avec l'en-tête `Accept: application/json` ; succès → messages insérés, champ vidé, nouveau jeton ; refus → messages d'erreur du serveur, texte et fichiers gardés ; réseau → « Votre message est gardé : réessayez » (même jeton : rien n'est créé deux fois). Sans script : formulaire classique, redirection vers la conversation.
- Retrait : menu « ⋯ » du message (`<details>`), confirmation, `POST` ; le message devient « Message retiré » chez tous au rafraîchissement suivant.

### Présence et lecture (D-236, research.md R3)

Une seule fonction de `apps/chat/services.py` lit une conversation pour quelqu'un (revue, R1) : `seen(membership, …)`, à l'ouverture de la page et à chaque rafraîchissement marqué `actif=1` (une interaction avec la page dans les 2 dernières minutes : touche, clic, toucher, défilement), fait dans cet ordre :

1. ligne de la cloche du groupe lue (`notify.group_read`, mise à jour conditionnelle) ;
2. messages lus dans la base (les 50 derniers, ou ceux d'après `apres`) ;
3. `Membership.last_read_id` = le plus grand de l'actuel et du dernier message montré (jamais en arrière, jamais au-delà de ce qui a été montré), `present_until` = maintenant + 30 s (revue, R4). Le « dernier message montré » est le plus grand identifiant rendu par cette lecture, sinon le dernier message du groupe à ce moment-là ; jamais l'identifiant envoyé par la page (`apres`), qui peut être faux.

Cet ordre garantit qu'une ligne de la cloche n'est jamais marquée lue pour un message que la page n'a pas montré ; au pire, une ligne reste non lue jusqu'au rafraîchissement suivant. Un rafraîchissement `actif=0` (page visible mais laissée de côté) lit les messages sans rien marquer ni prolonger la présence (revue, R2). `services.away(membership)` vide la présence quand la page est cachée (`navigator.sendBeacon` vers `chat:away`, jeton CSRF dans le corps). Un membre présent ne reçoit pas de notification pour ce groupe ; le rafraîchissement lui montre le message et le marque lu.

### Non-lus (D-237)

- `Membership.last_read_id` : à l'ajout, le dernier message du groupe (l'historique est visible mais pas « non lu », FR-002b) ; à l'ouverture et au rafraîchissement actif, le plus grand de l'actuel et du dernier message montré (`seen`) ; à l'envoi, le sien ; il ne recule jamais.
- Non-lus d'un groupe : messages d'identifiant plus grand, ni à soi, ni lignes d'information, ni retirés. Une requête groupée pour la liste ; pour la pastille du menu et de la tuile, le comptage des groupes actifs (`chat.access.menu_unread`, mis en forme par `menu_badge`) est lu avec celui de la cloche, en une seule requête, par le processeur de contexte paresseux de la cloche (`notifications.context_processors.bell` : `nav_bell` et `nav_chat`, compte connecté seulement ; `notifications.services.shell_counts`), affiché « 99+ » au-delà de 99. Mise en œuvre (19.12.2026) : un processeur `chat.context_processors` à part ajoutait une requête et faisait passer l'écran du terrain à 17 requêtes pour un budget de 16 (D-042) ; le budget n'a pas été changé.

### Notifications (D-235, `apps/notifications/chat.py`)

- Deux types : `chat_message` (« Nouveau message », « n nouveaux messages ») et `chat_added` (« Ajout à un groupe ») ; cible `TO_CHAT` : la conversation si la personne en est encore membre, sinon rien (FR-014) ; le nom du groupe s'affiche dans la liste de la cloche seulement pour un membre, lu à l'affichage comme l'objet d'une intervention (`chat.access.member_group_names`, une lecture pour toute la page).
- `services.notify_chat_message(group, recipients, actor)` (seul créateur, D-216) : pour chaque destinataire, la ligne non lue de ce groupe est reprise par une mise à jour conditionnelle (`read_at IS NULL` ; `count` + 1, texte « n nouveaux messages », heure remise à maintenant : elle remonte en haut), puis créée si aucune ligne n'a changé ; le verrou du groupe sérialise les envois et la contrainte unique partielle (un seul `chat_message` non lu par personne et par groupe) reste le filet (revue, R4). Une lecture concurrente (`group_read`) ne perd rien : si elle passe d'abord, la reprise ne trouve plus de ligne non lue et en crée une nouvelle. Puis `push.start` après la validation, pour chaque ligne reprise ou créée.
- Appareil : `payload_for` envoie « Nouveau message », l'adresse `/notifications/<id>/` et une étiquette propre à chaque message (`fildeau-<id>-<count>`) : chaque message alerte, sur tous les navigateurs (une étiquette répétée remplacerait la notification sans alerte, et `renotify`, expérimental, n'est pas pris en charge partout : research.md R4). L'étiquette est lue à la remise : deux messages remis au même instant peuvent partager une alerte. Le service worker ne change pas.
- `group_read` marque lue, par une mise à jour conditionnelle (`read_at IS NULL`), la ligne `chat_message` non lue de ce groupe pour cette personne (revue, R4).
- Robustesse : `KINDS.get` avec un type de repli (« Notification », sans lien) partout où un type est lu, pour qu'une version future ne casse plus la liste après un retour arrière (research.md R8). Remplacé à la fusion de `main` par la lecture tolérante D-270 (PR 42) : texte enregistré, aucun lien, rien vers les appareils.

### Droits (FR-020, SC-002)

- `apps/chat/access.py` : `membership_or_403(user, group_id)` (404 si le groupe n'existe pas, 403 si la personne n'en est pas membre, Direction comprise), `can_manage(user, group)` (membre du bureau du groupe, ou Direction) ; utilisés par chaque vue, jamais un masquage de l'interface seul.
- Création : `office` ; « Tous les groupes », « M'ajouter », archivage et réactivation : `direction` ; le reste : `authenticated` puis appartenance ou `can_manage` contrôlés dans la vue. Un technicien ne crée ni ne gère aucun groupe (403).
- Fichier et vignette : appartenance au groupe du message ; fichier retiré : 404 ; `FileResponse` avec le type reconnu à l'envoi, `nosniff`, `no-store`, nom d'origine assaini. Les vignettes vont dans le cache `vignettes` (24 h en mémoire, `config/settings.py:249`) sous une clé propre aux groupes (`vignette-chat:<id>:<empreinte>`) ; la vue contrôle l'appartenance et le retrait avant de lire le cache, si bien qu'une vignette gardée n'est jamais servie après le retrait de son message.

### Écrans (style des maquettes : listes de s1-16, téléphone C2)

- Liste « Groupes de discussion » : rangées comme la liste des employés (s1-16) au bureau, cartes au téléphone (C2) ; pastille ronde aux initiales du groupe, nom, aperçu du dernier message, heure, pastille rouge des non-lus, cloche barrée si coupé ; « Nouveau groupe » (bureau) ; « Tous les groupes » (Direction) ; « Groupes archivés » repliés.
- Conversation : en-tête (retour, nom, membres, notifications coupées ou non, gérer, archiver), bulles (les siennes à droite), vignettes des photos (ouvertes en grand au toucher), PDF avec nom et taille, séparateurs de jour, « Messages précédents », zone d'écriture collée en bas (texte, « Joindre », « Envoyer »).
- Pastille rouge du menu (`nav-badge`, comme « Bons régie / Demandes » de s1-13 et s1-16) et de la tuile de l'accueil du téléphone (`quick-badge`, D-119).
- Section « Groupes de discussion (F10) » à la fin de `site.css`, classes `chat-` ; aucune règle partagée du look modifiée.

### Rubrique « Bientôt »

`discussions` sort de `SOON` et de `FOR_EVERYONE` ; la route `soon:discussions` est retirée de `apps/core/urls_soon.py` (comme la cloche en F2) et `chat` est monté à `/discussions/` : l'adresse est gardée (D-144 : « son lot remplace la vue, pas le lien »), sans deux routes pour un même chemin (revue, R6). Les gabarits et les tests qui nommaient `soon:discussions` nomment `chat:groups` ; `section_of` marque la rubrique `discussions` pour toutes les routes `chat:`.

### Conservation (D-238)

Rien n'est effacé automatiquement : messages et fichiers restent tant que le groupe existe, archivé ou non ; aucun crochet de purge dans ce lot ; durée et suppression d'un groupe à décider avec le client. Un message retiré disparaît de la base et ses fichiers du stockage, mais reste dans les sauvegardes jusqu'à leur rotation (12 mois au plus, `docs/operations/runbook.md:30`) ; la spécification le dit et la question est portée au client.

## Project Structure

### Documentation (this feature)

```text
specs/012-groupes-discussion/
├── spec.md
├── plan.md              # ce fichier
├── research.md          # R1 à R9
├── data-model.md
├── quickstart.md
├── contracts/routes.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
apps/chat/
├── __init__.py
├── apps.py                  # ChatConfig
├── models.py                # Group, Membership, Message, MessageFile
├── access.py                # appartenance (404/403), droits de gestion, member_group_names
├── services.py              # créer, renommer, membres, envoyer, retirer, archiver ; seen et away
├── files.py                 # contrôle, réduction, écriture et effacement des fichiers
├── unread.py                # non-lus par groupe, total du menu
├── text.py                  # liens dans le texte (échappé, http(s) seulement)
├── notify.py                # point d'appel (D-231)
├── display.py               # auteur, initiales, jours, lignes d'information, aperçu
├── templatetags/chat.py     # filtres des gabarits (initiales, heures, liens)
├── forms.py
├── urls.py
├── views.py                 # liste, tous, création, membres, archivage
├── views_conversation.py    # conversation, rafraîchissement, précédents, envoi, présence, retrait, fichiers
├── migrations/0001_initial.py
├── static/chat/chat.js
└── templates/chat/          # list.html, _group_row.html, all.html, create.html,
                             # conversation.html, _messages.html, _message.html, members.html
apps/notifications/
├── models.py                # Kind.CHAT_MESSAGE, Kind.CHAT_ADDED, TO_CHAT, chat_group, count, contrainte
├── services.py              # notify(chat_group=…), notify_chat_message, mark_chat_read, link, rows,
│                            # shell_counts (cloche et pastille des groupes en une lecture)
├── context_processors.py    # bell : nav_bell et nav_chat
├── chat.py                  # auditeurs inscrits dans chat.notify
├── push.py                  # étiquette propre à chaque message regroupé
├── apps.py                  # inscription
└── migrations/0002_chat.py
apps/core/sections.py, apps/core/templates/base.html, apps/core/static/core/site.css,
apps/interventions/templates/interventions/_home_quick.html, config/settings.py, config/urls.py
tests/chat/                  # test_models, test_services, test_access, test_notify, test_send,
                             # test_poll, test_conversation, test_unread, test_presence (seen,
                             # away), test_retract, test_archive, test_text, test_files,
                             # test_concurrency, test_performance
tests/notifications/test_chat.py, tests/e2e/test_chat.py, tests/test_boundaries.py
```

**Structure Decision**: une app Django de plus, comme `staff`, `intake` et `notifications` ; les vues de la conversation dans leur propre module (comme `views_urgent.py` de F2) ; aucun changement des écrans d'urgence.

## Rollout

- Migration `chat.0001` (tables nouvelles) et `notifications.0002` (lien facultatif, nombre avec `db_default` = 1, choix élargis, contrainte des types refaite et contrainte unique partielle sur des lignes que seule la nouvelle version écrit) : compatibles avec la version en service (D-071), vérifiées par `tests/test_migration_safety.py` et par la répétition du déploiement.
- Fusion et mise en ligne automatiques (D-078) ; rien à faire sur le serveur ; les groupes marchent dès la mise en ligne.
- PR à part, facultative, de la notification d'un bon reçu (D-239) : sa migration des notifications dépend de `notifications.0002_chat` et passe après la fusion de F10 (revue, constat d'architecture n°7).
- Retour arrière vers une version d'avant F10 : les tables restent (aucune donnée perdue) ; la liste des notifications de la version F2 ne connaît pas les deux types nouveaux et échoue pour qui en a reçu, jusqu'à la remise en ligne d'une version F10 ou plus récente (research.md R8, runbook). Depuis la PR 42 (D-270), la version d'avant F10 lit ces types sans erreur : seul un retour avant la PR 42 garde ce défaut.

## Complexity Tracking

| Choix | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Présence (30 s, vidée à la sortie) | Sans elle, le téléphone sonne à chaque message pendant qu'on lit la conversation | Toujours notifier : bruit continu pendant une discussion |
| Verrou de la ligne du groupe à chaque écriture | Ordre des identifiants = ordre de validation : le rafraîchissement par « après n » ne perd aucun message | Horodatage ou séquence par groupe : plus de code, même verrou au fond |
| Ligne de cloche reprise par groupe | Une conversation animée ne noie pas la cloche (D-235) | Une ligne par message : cloche illisible |

## Revue technique GStack (plan-eng-review, 19.12.2026)

Cible fixe : `specs/012-groupes-discussion/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`, `tasks.md`), nommée dans l'appel de la revue ; branche `f10-groupes-discussion` au commit `cd6e3e8` (partie d'`origin/main` à `d9effb4`). Fichier de rapport : ce plan. Les constats citent les lignes du plan relu (`cd6e3e8`) ; le corps ci-dessus porte déjà les amendements. Consigne du lot (session parente, 19.12.2026) : JP injoignable, l'agent prend les options recommandées et les consigne ; chaque choix ci-dessous est une décision automatique autorisée, « à valider au premier usage ».

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : recherche par l'hôte, contenu des pages traité comme non fiable.
- Design doc : aucun (`No design doc found`), aucun plan CEO. **D1** (sélecteur, préférence automatique) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : la spécification clarifiée tient lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours.
- Leçons antérieures (10 chargées) : **Prior learning applied: plan-reality-number-receipts (confidence 8/10, from 2026-12-18)** : chaque nombre de la ligne `numbers` a son propre `path:line`. **Prior learning applied: polling-endpoint-keeps-session-alive (confidence 8/10, from 2026-12-18)** : `chat:poll` et `chat:away` sont passives (`passive_view`). **Prior learning applied: on-commit-before-response-atomic-requests (confidence 9/10, from 2026-12-18)** : l'envoi vers les appareils passe par `push.start` (fil court après la validation), jamais dans la requête.
- Historique des chemins existants touchés (`git log`) : 71 commits, aucun retour arrière ; derniers : F2 (`d257a0e`) et la préparation des photos (`field.js`).
- Chevauchement : la branche locale `look-d-urgences` touche `site.css`, des gabarits des notifications (`boxes/field.html`, `card.html`, `dispatch.html`, `settings.html`) et `views_urgent.py` : F10 ne touche pas ces fichiers des notifications ; dans `site.css`, sa section s'ajoute à la fin (conflit éventuel : garder les deux côtés).

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Point d'appel inscrit par la couche du dessus (D-188) | `register`, `notify_leave_decision` | `apps/staff/notify.py:21`, `apps/staff/notify.py:28` |
| Inscription des auditeurs au démarrage | `NotificationsConfig.ready` | `apps/notifications/apps.py:16` |
| Seul créateur des notifications (D-216) | `services.notify` | `apps/notifications/services.py:60` |
| Envoi vers les appareils hors de la requête | `push.start` | `apps/notifications/push.py:274` |
| Lien selon l'accès qui reste | `link`, `rows` | `apps/notifications/services.py:132`, `apps/notifications/services.py:150` |
| Requête passive | `passive_view` | `apps/accounts/sessions.py:30` |
| Contrôle et écriture des fichiers | `check_file`, `generated_name`, `save_upload` | `apps/core/uploads.py:130`, `apps/core/uploads.py:172`, `apps/core/uploads.py:177` |
| Fichiers écrits effacés en cas d'échec | `add_all` | `apps/interventions/attachments.py:80` |
| Photos réduites, tour de décodage | `reduce`, `decoding_turn` | `apps/interventions/photos.py:249`, `apps/interventions/photos.py:217` |
| Vignettes en cache | `thumbnail`, cache `vignettes` | `apps/interventions/photos.py:300`, `config/settings.py:249` |
| Fichier servi après contrôle | `serve`, `thumb` | `apps/interventions/views_attachments.py:55`, `apps/interventions/views_attachments.py:73` |
| Photos préparées dans le téléphone (D-150) | `field.js` | `apps/core/static/core/field.js:83` |
| Journal | `core.audit.record` | `apps/core/audit.py:10` |
| Politiques d'accès | `POLICIES`, `access_policy` | `apps/core/policies.py:19`, `apps/core/policies.py:22` |
| Pastilles rouges du menu et des tuiles | `nav-badge`, `quick-badge` | `apps/core/templates/base.html:45`, `apps/interventions/templates/interventions/_home_quick.html:7` |
| Contrôle des migrations | `migration_safety` | `apps/core/migration_safety.py:21` |

**Prémisses** (chacune lue dans le code le 19.12.2026 ; aucune non vérifiée) :

| # | Prémisse | Preuve | Verdict |
|---|---|---|---|
| P1 | Une transaction par requête : `on_commit` s'exécute avant l'envoi de la réponse | `config/settings.py:143` | vrai |
| P2 | Session : 7 jours sans utilisation, enregistrée à chaque requête | `config/settings.py:180`, `config/settings.py:181` | vrai |
| P3 | Session : 30 jours au plus | `apps/accounts/middleware.py:15` | vrai |
| P4 | Requête passive : la session n'est pas enregistrée | `apps/accounts/sessions.py:30`, `apps/accounts/middleware.py:42` | vrai |
| P5 | Intergiciel de session du projet | `config/settings.py:95` | vrai |
| P6 | Connexion exigée par défaut (redirection) | `config/settings.py:103` | vrai |
| P7 | CSP `default-src 'self'` | `apps/core/middleware.py:3` | vrai |
| P8 | `field.js` chargé sur chaque page | `apps/core/templates/base.html:22` | vrai |
| P9 | Garde de soumission de `field.js` en phase de capture | `apps/core/static/core/field.js:249`, `apps/core/static/core/field.js:252` | vrai |
| P10 | Le menu mène à la page « Bientôt » des groupes | `apps/core/templates/base.html:52`, `apps/core/urls_soon.py:14` | vrai |
| P11 | Tuile « Groupes de discussion » de l'accès rapide | `apps/core/sections.py:182` | vrai |
| P12 | Rubrique « Bientôt » des groupes | `apps/core/sections.py:42` | vrai |
| P13 | Pastilles du menu et des tuiles | `apps/core/templates/base.html:45`, `apps/interventions/templates/interventions/_home_quick.html:7` | vrai |
| P14 | Seul créateur des notifications, texte tiré de `KINDS` | `apps/notifications/services.py:60`, `apps/notifications/services.py:69` | vrai |
| P15 | Envoi vers les appareils après la validation, dans un fil court | `apps/notifications/services.py:85`, `apps/notifications/push.py:274` | vrai |
| P16 | Lien lu par `KINDS[...]` : un type inconnu lève | `apps/notifications/services.py:134` | vrai |
| P17 | Étiquette `fildeau-<id>` envoyée à l'appareil | `apps/notifications/push.py:94` | vrai |
| P18 | Contrainte des types de notification | `apps/notifications/models.py:174` | vrai |
| P19 | Auditeurs inscrits au démarrage | `apps/notifications/apps.py:16` | vrai |
| P20 | Point d'appel inscrit par le dessus (congés) | `apps/staff/notify.py:21` | vrai |
| P21 | Frontières des couches et listes fermées de liens | `tests/test_boundaries.py:21`, `tests/test_boundaries.py:61`, `tests/test_boundaries.py:98` | vrai |
| P22 | Inventaire des routes publiques | `tests/test_access_inventory.py:15` | vrai |
| P23 | Pièces jointes : 20 Mo, contenu reconnu | `apps/interventions/models.py:16`, `apps/core/uploads.py:130` | vrai |
| P24 | Photos : 2048 px, attente du tour de décodage, vignettes 480 px | `apps/interventions/photos.py:40`, `apps/interventions/photos.py:74`, `apps/interventions/photos.py:292` | vrai |
| P25 | Cache des vignettes : 24 h, 300 entrées, clé avec l'empreinte | `config/settings.py:249`, `config/settings.py:250`, `apps/interventions/views_attachments.py:80` | vrai |
| P26 | Fichiers écrits effacés si l'enregistrement échoue | `apps/interventions/attachments.py:80` | vrai |
| P27 | Migrations : champ ajouté facultatif ou avec `db_default` ; contrainte ajoutée admise | `apps/core/migration_safety.py:102`, `apps/core/migration_safety.py:111` | vrai |
| P28 | Gunicorn : 3 processus de 4 fils, délai de 60 s | `Dockerfile:92`, `Dockerfile:93`, `Dockerfile:94` | vrai |
| P29 | Corps de requête : 220 Mo au plus | `deploy/caddy/Caddyfile:31` | vrai |
| P30 | Sauvegardes gardées jusqu'à 12 mois | `docs/operations/runbook.md:30` | vrai |
| P31 | Purge de la nuit par crochets des applications | `apps/core/management/commands/purge_expired.py:33` | vrai |
| P32 | Journal : seulement les champs donnés | `apps/core/audit.py:10` | vrai |

**Changements minimaux** : tout le contenu est demandé par le backlog (`docs/plans/backlog.md:304`) et la spécification ; aucune coupe proposée : sans notifications ni pastilles, le critère du lot (« un message arrive chez chaque membre ») n'est pas rempli. L'alternative du backlog, un simple lien vers les groupes WhatsApp (`docs/plans/backlog.md:308`), reste une question au client (spec, Assumptions).

**Complexité** : environ 60 fichiers touchés, tests et documents compris [estimated], et 8 classes nouvelles [estimated] (quatre modèles, `ChatConfig`, trois formulaires) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (Aside absent ; hôte) :
- Rafraîchissement par « après n » : dans PostgreSQL, l'ordre des identifiants (séquence) n'est pas l'ordre de validation ; une lecture `id > n` peut sauter une ligne validée plus tard avec un identifiant plus petit (fils de la liste de diffusion de PostgreSQL, lus le 19.12.2026) **[Layer 1]** : le verrou de la ligne du groupe (research.md R2) est confirmé.
- Page Visibility API (MDN, W3C, web.dev, lus le 19.12.2026) : suspendre le rafraîchissement d'une page cachée et relire au retour **[Layer 1]** : repris par `chat.js`.
- Mise à jour conditionnelle (`UPDATE … WHERE read_at IS NULL`) : en lecture validée, PostgreSQL réévalue la condition sur la ligne après l'attente d'une écriture concurrente ; connaissance du modèle, page de documentation non relue pendant la revue **[Layer 1]** : R4.
- Point de sauvegarde autour d'une violation d'unicité (`transaction.atomic` imbriqué) : usage documenté de Django ; connaissance du modèle, non relue **[Layer 1]** : R3, R8.
- Sources lues : postgresql.org/message-id/AANLkTinNbThWs_jVRXS3Fcvjk0qU9Non_71E8MHn2Bpq%40mail.gmail.com, postgresql.org/message-id/4CCB4344.3010602@squeakycode.net, developer.mozilla.org/en-US/docs/Web/API/Page_Visibility_API, w3.org/TR/page-visibility-2/, web.dev/articles/pagevisibility-intro.

**TODOS** : pas de `TODOS.md` dans le dépôt ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image), aucune unité ni commande sur le serveur.

**Reality rows** :

REALITY: premise-table pass 32 premises with receipts, unverified=0 config/settings.py:143
REALITY: already-done pass no chat app, discussion route or F10 code on origin/main (fetched 2026-12-19 at d9effb4) nor on other remote branches; the menu still points to the soon page apps/core/urls_soon.py:14
REALITY: surface-check pass /discussions/ is freed by removing the soon route; passive_view, record, save_upload, check_file, reduce, thumbnail, push.start and notify exist with the planned signatures apps/accounts/sessions.py:30
REALITY: binding-decisions pass D-038 and D-150 photo chain; D-071 additive migrations; D-078 automatic rollout; D-107 discussion groups; D-119 quick-access badge; D-144 address kept; D-188 call point; D-216 single notification creator; D-230 to D-238 proposed; gstack-decision-search empty docs/project/decisions.md:293
REALITY: numbers pass 15 s refresh [measured: backlog] docs/plans/backlog.md:304; 30 s presence [estimated] specs/012-groupes-discussion/plan.md:90; 2 min activity window [estimated] specs/012-groupes-discussion/plan.md:86; 1000 messages [measured: SC-003] specs/012-groupes-discussion/spec.md:194; 1 s open [measured: SC-003] specs/012-groupes-discussion/spec.md:194; 50 per page [estimated] specs/012-groupes-discussion/plan.md:78; 2000 characters [measured: FR-008] specs/012-groupes-discussion/spec.md:151; 10 files [measured: FR-008] specs/012-groupes-discussion/spec.md:151; 20 MB per file [measured: V1] apps/interventions/models.py:16; 2048 px photos [measured: photos] apps/interventions/photos.py:40; 480 px thumbnails [measured: photos] apps/interventions/photos.py:292; 30 s decoding wait [measured: photos] apps/interventions/photos.py:74; 60 characters name [measured: FR-001] specs/012-groupes-discussion/spec.md:139; 99 badge cap [estimated] specs/012-groupes-discussion/plan.md:97; 20 s delivery [measured: SC-001] specs/012-groupes-discussion/spec.md:192; 3 workers [measured: gunicorn flags] Dockerfile:92; 4 threads [measured: gunicorn flags] Dockerfile:93; 60 s request timeout [measured: gunicorn flags] Dockerfile:94; 220 MB request body [measured: Caddy] deploy/caddy/Caddyfile:31; 24 h thumbnail cache [measured: settings] config/settings.py:249; 300 cached thumbnails [measured: settings] config/settings.py:250; 7 days idle session [measured: settings] config/settings.py:180; 30 days session cap [measured: middleware] apps/accounts/middleware.py:15; 64 characters tag [measured: service worker] apps/notifications/static/notifications/sw.js:42; 3600 s urgent TTL [measured: push] apps/notifications/push.py:43; 86400 s normal TTL [measured: push] apps/notifications/push.py:44; 12 months backup retention [measured: runbook] docs/operations/runbook.md:30; 16 routes [measured: contract] specs/012-groupes-discussion/contracts/routes.md:9; 10 accounts [estimated] specs/012-groupes-discussion/plan.md:29; 4 tables [measured: data model] specs/012-groupes-discussion/data-model.md:3; 60 files [estimated] specs/012-groupes-discussion/plan.md:272; 8 new classes [estimated] specs/012-groupes-discussion/plan.md:272
REALITY: deferred-asks pass backlog F10 fully planned; the WhatsApp-link alternative and the worksite groups of F11 stay with the client and with F11 specs/012-groupes-discussion/spec.md:203
REALITY: pr-count pass no ship-policy file; one F10 PR plus the optional separate D-239 PR, whose notifications migration follows 0002_chat specs/012-groupes-discussion/tasks.md:9

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Aucune coupe de fonctionnalité proposée (voir « Changements minimaux »).
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement — `presence.py` (présence) à part de `services.py` et de la vue du rafraîchissement, qui écrivent tous deux la ligne `Membership` ; B) Smaller arrangement (recommended) — `presence.py` fondu dans `services.py` : une seule fonction `seen` lit une conversation (dernier lu, présence, ligne de la cloche), `away` vide la présence ; un module de moins, un seul écrivain. Pending remedies not decided here: R2–R10. Décision automatique → **B) Smaller arrangement** (R1).

**Scope record** : feature answers: none (aucune coupe) ; structure: B + D2 (auto-decided) ; accepted scope: US1 à US5, FR-001 à FR-022 ; pending remedies: none (R2 à R10 décidés ci-dessous).

**C. Constats du Step 0** :

1. [INFORMATIONAL] (confidence: 7/10) `specs/012-groupes-discussion/plan.md:147` (cd6e3e8) — `presence.py` ne fait qu'écrire `present_until`, pendant que l'ouverture et le rafraîchissement écrivent `last_read_id` de la même ligne ailleurs (drapeaux « module mince » et « propriété partagée ») → R1 (D2, B).

Dispositions : 1 accepté (R1, D2, B). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** : (A, retenue) `chat` choisit les destinataires (actifs, ni l'auteur, ni les notifications coupées, ni les présents) et passe la liste par `notify.message_posted(message, recipients, actor)` ; (B) un seul évènement `message_posted(message)`, et `notifications` calcule les destinataires en lisant la coupure et la présence dans `chat`. A cache derrière une interface de trois appels toute la règle « qui prévenir » ; B la ferait vivre dans deux apps et obligerait `notifications` à lire les internes de `chat` (drapeaux 2 et 7). A est retenue.

**Drapeaux** : (1) module mince et (5) propriété partagée — `presence.py`, R1 ; (2) fuite d'information et (7) internes importables — `notifications` libre de lire `chat`, R7 ; (6) deux façons — l'ouverture et le rafraîchissement marquaient lu chacun à sa manière, réunis dans `seen` (R1, R2) ; (8) liste tenue à la main — les tests des 403 (SC-002) tirent les routes de `apps/chat/urls.py` au lieu d'une liste écrite à côté. Aucun autre drapeau (ni découpage dans le temps, ni méthode qui ne fait que passer).

**Constats** :

1. [INFORMATIONAL] (confidence: 7/10) `specs/012-groupes-discussion/plan.md:77` et `:88` (cd6e3e8), `specs/012-groupes-discussion/spec.md:164` (cd6e3e8) — chaque rafraîchissement d'une page visible marquait lus les messages rendus, même sur un poste laissé de côté avec la conversation ouverte : messages jamais lus, mais ni non-lus ni notification → R2.
2. [INFORMATIONAL] (confidence: 8/10) `specs/012-groupes-discussion/plan.md:68` (cd6e3e8), `specs/012-groupes-discussion/data-model.md:42` — jeton contrôlé avant le verrou seulement : deux essais simultanés du même envoi passent tous deux le contrôle ; le second heurte l'unicité (auteur, jeton) : erreur 500 et fichiers écrits laissés → R3.
3. [INFORMATIONAL] (confidence: 8/10) `specs/012-groupes-discussion/plan.md:94` et `:96` (cd6e3e8) — reprise de la ligne de cloche par « lire puis écrire », `group_read` sans condition : un envoi qui croise une lecture peut ajouter son message à une ligne déjà lue (message noyé), et `last_read_id` reculer quand une ouverture et un rafraîchissement se croisent → R4.
4. [INFORMATIONAL] (confidence: 8/10) `specs/012-groupes-discussion/plan.md:72` (cd6e3e8) contre `specs/012-groupes-discussion/spec.md:198` — journal « avec le groupe » : son nom au journal contredirait SC-007 → R5 (approbation antérieure exacte).
5. [INFORMATIONAL] (confidence: 7/10) `apps/core/urls_soon.py:14` — la route « Bientôt » `discussions/` restait déclarée et `chat` passait « avant » elle (T002) : deux routes pour un chemin, l'ordre des inclusions décide en silence → R6.
6. [INFORMATIONAL] (confidence: 7/10) `specs/012-groupes-discussion/plan.md:50` (cd6e3e8) — « `notifications` peut lire `chat` (modèles, appartenance) » : la règle d'appartenance s'écrirait deux fois → R7.
7. [INFORMATIONAL] (confidence: 8/10) `specs/012-groupes-discussion/tasks.md:9` — la PR facultative D-239 ajoute un type et un lien aux notifications : sa migration doit suivre `0002_chat` → note au « Rollout », sans question (séquence).
8. [INFORMATIONAL] (confidence: 8/10) `docs/operations/runbook.md:30` — FR-012 efface les fichiers d'un message retiré du stockage, mais les sauvegardes les gardent jusqu'à 12 mois → correction de fait (spec, D-232, question au client), sans question.

Échec réaliste par chemin nouveau : deux essais du même envoi → un seul message (R3) ; poste laissé ouvert → messages non lus et notifiés (R2) ; lecture et envoi croisés → aucune ligne de cloche lue avant son message (R4) ; session terminée pendant la conversation → rafraîchissement arrêté, proposition de se reconnecter (test E2E) ; membre retiré → 403 au rafraîchissement suivant, zone d'écriture fermée (test).

Dispositions : 1 accepté (R2, D3, A) ; 2 accepté (R3, D4, A) ; 3 accepté (R4, D5, A) ; 4 accepté (R5, approbation antérieure SC-007) ; 5 accepté (R6, D6, A) ; 6 accepté (R7, D7, A) ; 7 note de séquence ; 8 correction de fait.

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 8/10) `specs/012-groupes-discussion/spec.md:139`, `specs/012-groupes-discussion/data-model.md:9`, `specs/012-groupes-discussion/contracts/routes.md:16` — nom unique contrôlé par le formulaire puis par la contrainte : deux créations du même nom au même instant passent le formulaire, la seconde tombe en erreur 500 → R8.
2. [INFORMATIONAL] (confidence: 7/10) `specs/012-groupes-discussion/plan.md:76` et `:77` (cd6e3e8) — séparateurs de jour calculés dans chaque morceau rendu : le rafraîchissement et « Messages précédents » ignorent le jour du voisin, d'où un séparateur manquant ou en double à la jonction → R9.
3. [INFORMATIONAL] (confidence: 6/10) `apps/interventions/attachments.py:80` — fichiers écrits puis transaction de la requête annulée après `post` (erreur plus loin dans la même requête) : fichiers orphelins, comme pour les pièces jointes de la V1 ; cas rare, comportement de la V1 gardé, sans question.
4. [INFORMATIONAL] (confidence: 7/10) `apps/core/static/core/field.js:249` — la garde de `field.js` arrête la soumission pendant la préparation des photos ; un script qui enverrait au clic du bouton passerait outre et posterait les photos d'origine → `chat.js` écoute `submit` et respecte `defaultPrevented` (amendement sous D-150 et D-234, sans question).

Réutilisation : aucune extraction de code commun ; `chat` appelle les fonctions existantes (contrôles, réduction, vignettes, journal, notifications). Amendements sans question (corrections de fait ou suites directes d'un contrat) : clé de cache propre aux vignettes des groupes (`vignette-chat:`), la vue contrôlant l'accès avant le cache ; « deux messages remis au même instant peuvent partager une alerte » (research.md R4) ; la garde « pas une image → fichier tel quel » de T021 est une économie (un PDF passe déjà par l'échec du décodage, `apps/core/static/core/field.js:163`) ; « dernier message montré » calculé par le serveur, jamais lu dans `apres` (R4).

Dispositions : 1 accepté (R8, D8, A) ; 2 accepté (R9, D9, A) ; 3 gardé (V1) ; 4 amendement.

### 3. Tests

Cadre : pytest + pytest-django (PostgreSQL éphémère), Playwright pour les E2E (`tests/e2e/`), contrôle des migrations (`tests/test_migration_safety.py`), frontières (`tests/test_boundaries.py`), inventaire des routes (`tests/test_access_inventory.py`).

```
CODE PATHS                                                      USER FLOWS
[+] chat.access                                                 [+] Créer un groupe (bureau)
  ├── [GAP] 404 inconnu, 403 non-membre, Direction comprise       ├── [GAP] [→E2E] création, membres, « a rejoint le groupe »
  └── [GAP] can_manage, member_group_names (R7)                   └── [GAP] technicien → 403
[+] chat.services                                               [+] Écrire et lire
  ├── [GAP] post : contrôles avant écriture (2 000, 10, vide)     ├── [GAP] [→E2E] (browser) deux navigateurs, message en 20 s (SC-001)
  ├── [GAP] jeton relu sous le verrou, doublon, refus (R3)        ├── [GAP] [→E2E] (browser) photo au téléphone, PDF
  ├── [GAP] noms : course → erreur du formulaire (R8)             └── [GAP] [→E2E] saisie gardée pendant le rafraîchissement
  ├── [GAP] seen : ordre, actif seulement, jamais en arrière (R2, R4)  [+] Être prévenu
  ├── [GAP] retract : fichiers effacés après la validation        ├── [GAP] une ligne par groupe, « n nouveaux messages »
  └── [GAP] archive, reactivate (nom repris → refus)              ├── [GAP] coupé, présent, auteur, désactivé : rien
[+] chat.files                                                    └── [GAP] [→E2E] pastille du menu et de la tuile
  ├── [GAP] contrôles de la V1 (PDF, GPS, PNG, polyglotte, HEIC, 21 Mo, 11)  [+] Retirer, archiver
  └── [GAP] échec → fichiers écrits effacés                       ├── [GAP] [→E2E] « Message retiré » chez l'autre
[+] chat.text                                                     └── [GAP] [→E2E] groupe archivé en lecture seule
  └── [GAP] liens : texte échappé, http(s) et www seulement     [+] Session et droits
[+] chat.unread et nav_chat                                       ├── [GAP] [→E2E] session terminée : rafraîchissement arrêté
  ├── [GAP] exclusions (soi, informations, retirés, archivés, avant l'arrivée)  └── [GAP] 403 pour chaque route chat: (tirées de l'URLconf)
  └── [GAP] un comptage indexé, « 99+ », anonyme sans requête
[+] vues de la conversation
  ├── [GAP] poll et away passifs : session et cookie inchangés
  ├── [GAP] séparateurs aux jonctions (R9)
  ├── [GAP] fichier et vignette : nosniff, no-store, 404 si retiré
  └── [GAP] 1 000 messages : lectures fixes, moins d'une seconde (SC-003)
[+] chat.js
  └── [GAP] [→E2E] page visible seulement, aucun doublon, envoi par submit
[+] notifications (groupes)
  ├── [GAP] reprise et group_read croisés (R4)
  ├── [GAP] étiquette fildeau-<id>-<count>, texte sans nom ni contenu (SC-007)
  ├── [GAP] lien : la conversation si membre, sinon rien
  ├── [GAP] type inconnu → repli (research.md R8)
  ├── [GAP] liste à lectures fixes avec des lignes de groupe
  └── [GAP] imports de chat limités à deux portes (R7)
[+] core (rubrique, menu, tuile)
  ├── [GAP] route « Bientôt » retirée, /discussions/ → liste (R6)
  └── [REGRESSION] autres pages « Bientôt », menus et tuiles inchangés (R10)
[+] migrations
  └── [GAP] chat.0001 et notifications.0002 sûres
[+] journal
  └── [GAP] chat.* sans nom de groupe, texte ni nom de fichier (R5)
```

Manques : 39 `[GAP]` et 1 `[REGRESSION]` (40). E2E (`[→E2E]`) : parcours à deux navigateurs, téléphone, pastilles, session terminée ; le reste en intégration sur PostgreSQL, concurrence en vraies transactions.

1. [CRITICAL] (risque de régression) (confidence: 8/10) `apps/notifications/services.py:134` et `apps/core/urls_soon.py:14` — le lot change la cloche de F2, le menu et l'accueil du téléphone ; règle de non-régression : contrat écrit et assertions existantes gardées → R10.

Exigences de test ajoutées par la revue : course du jeton (R3) ; reprise et lecture croisées (R4) ; lecture avec et sans `actif` (R2) ; `apres` faux (trop grand) plafonné au dernier message du groupe (R4) ; journal sans nom de groupe (R5) ; route « Bientôt » retirée (R6) ; imports de `chat` par `notifications` limités (R7) ; noms pris au même instant (R8) ; séparateurs aux jonctions (R9) ; 403 tirés de l'URLconf (drapeau 8) ; liste des notifications et processeur de contexte à nombre de lectures fixe ; 1 000 messages (nombre de lectures et borne de temps généreuse, précédent `tests/interventions/test_title.py:80`).

Tests à réécrire (ils nomment `soon:discussions`) : `tests/core/test_shell.py:41`, `tests/core/test_shell.py:79`, `tests/interventions/test_home_phone.py:39`, `tests/interventions/test_home_phone.py:47`, `tests/interventions/test_home_phone.py:57`, avec `chat:groups`. Plan de tests : écrit hors du dépôt (espace de travail GStack local), repris ici et dans `tasks.md`.

Dispositions : 1 accepté (R10, D10, A).

### 4. Performance

1. [INFORMATIONAL] (confidence: 7/10) `specs/012-groupes-discussion/plan.md:89` (cd6e3e8) — pastille du menu : un comptage par page pour chaque compte connecté, borné par l'index `(group, id)` et quelques groupes par personne ; exigence de test du nombre de lectures, sans question.
2. [INFORMATIONAL] (confidence: 7/10) `specs/012-groupes-discussion/plan.md:77` (cd6e3e8) — une requête toutes les 15 s par conversation visible : pour une dizaine de comptes, moins d'une requête par seconde sur 12 fils (`Dockerfile:92`, `Dockerfile:93`) ; sans objet.
3. [INFORMATIONAL] (confidence: 6/10) `apps/interventions/photos.py:74` — jusqu'à 10 photos réduites par le serveur dans un envoi, chacune pouvant attendre son tour de décodage, sous le délai de 60 s de gunicorn (`Dockerfile:94`) : les photos arrivent déjà réduites par `field.js` (D-150), la réduction du serveur est alors courte ; même borne que les pièces jointes de la V1, gardé sans question.

Dispositions : 1 exigence de test ; 2 sans objet ; 3 gardé (V1).

### Outside voice

Codex absent (`CODEX_MODE: not_installed`) : relecteur natif lancé en arrière-plan (sous-agent Plan, même invite de revue) avec une minuterie de cinq minutes. La minuterie a fini la première ; le relecteur a été arrêté (arrêt confirmé), sans rapport complet. Outside voice unavailable: no complete report within five minutes (OUTSIDE_VOICE_UNAVAILABLE). Aucun constat extérieur, aucune tension entre relecteurs ; résultat consigné (`codex-plan-review` : status unavailable, source none, outside_status unavailable). Couverture extérieure manquante, jamais comptée comme propre : la revue de sécurité dédiée et `/gstack-review` du diff restent à faire avant la PR (T036).

### Amendements de la revue (appliqués au plan, à la spec, à la recherche, aux tâches et aux décisions)

- R1 : `presence.py` retiré ; `seen` et `away` dans `apps/chat/services.py`.
- R2 : lecture au rafraîchissement seulement avec `actif=1` (FR-019, research.md R3, D-236).
- R3 : jeton relu sous le verrou du groupe, doublon rendu, violation rattrapée (research.md R7).
- R4 : reprise et lecture de la cloche par mises à jour conditionnelles ; ordre de `seen` ; `last_read_id` ne recule jamais ; « dernier montré » calculé par le serveur.
- R5 : journal par identifiant du groupe, renommage sans les noms.
- R6 : route `soon:discussions` retirée, `chat` à `/discussions/`, en une seule fois avec les liens du menu et de la tuile (tâche T012 de `tasks.md`).
- R7 : deux portes de `chat` pour `notifications`, test des frontières.
- R8 : noms dans un point de sauvegarde, erreur du formulaire ; cas limite de la réactivation dans la spec.
- R9 : séparateurs portés par le message, doublon retiré à la jonction.
- R10 : contrat de non-régression (ledger).
- Sans question : séquence de la migration D-239 (« Rollout ») ; sauvegardes et retrait (spec FR-012 et « Questions pour le client », D-232) ; clé de cache des vignettes ; écoute de `submit` dans `chat.js` ; formulation de research.md R4 ; garde de `field.js` notée comme économie (T021).

## Decision ledger

Toutes les réponses ci-dessous sont des décisions automatiques autorisées par la consigne du lot (session parente, 19.12.2026 : « clarify par toi-même (choix recommandés, consignés comme décisions « proposé (agent), à valider au premier usage ») ») ; elles restent « à valider au premier usage ».

### R1: Une seule fonction lit une conversation
Finding: Step 0 n°1, INFORMATIONAL, confidence 7/10, `specs/012-groupes-discussion/plan.md:147` (cd6e3e8), relecteur natif
Plan baseline: proposition d'origine — `presence.py` écrit `present_until` ; l'ouverture (`services.py`) et la vue du rafraîchissement écrivent `last_read_id` et appellent `group_read`
Runtime evidence: aucun code encore ; `Membership.last_read_id` et `Membership.present_until` sur la même ligne, écrits au même moment (data-model.md)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 lecture d'une conversation | `presence.py` à part (pending) | `presence.py` à part | `seen` et `away` dans `services.py` |
Question D2:
D2 — Structure de la lecture d'une conversation. Project: Fildeau, lot F10. ELI10 : lire une conversation change trois choses ensemble (dernier message lu, présence, ligne de la cloche) ; deux fichiers qui écrivent la même ligne doivent s'accorder, un seul n'a pas à le faire. Stakes : une ouverture qui marque lu sans noter la présence, ou l'inverse. Recommendation: B because une seule fonction tient l'ordre et la règle des trois écritures. Note: options differ in kind, not coverage — no completeness score.
Header: Structure
Options:
A) Original arrangement
`presence.py` (présence) et `services.py` (lecture) ; deux petits modules ; deux écrivains de `Membership`.
B) Smaller arrangement (recommended)
`services.seen` et `services.away` ; un module de moins ; un seul écrivain ; effort CC ~5 min.
State: approved
Actual answer: B) Smaller arrangement — décision automatique autorisée (19.12.2026)
Accepted scope: `presence.py` retiré du plan ; `seen(membership, …)` et `away(membership)` dans `apps/chat/services.py` ; tests dans `tests/chat/test_presence.py`
History: none

### R2: Le rafraîchissement lit seulement une page utilisée
Finding: Architecture n°1, INFORMATIONAL, confidence 7/10, `specs/012-groupes-discussion/plan.md:77` et `:88` (cd6e3e8), `specs/012-groupes-discussion/spec.md:164` (cd6e3e8), relecteur natif
Plan baseline: proposition d'origine (FR-019, D-236) — chaque rafraîchissement d'une page visible marque lus les messages rendus et la ligne de la cloche
Runtime evidence: aucun code ; la présence suivait déjà `actif=1` (`specs/012-groupes-discussion/plan.md:84`, cd6e3e8)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R2 lecture au rafraîchissement | page visible (pending) | page visible et utilisée (`actif=1`) | page visible |
| R1 structure | `seen` (approuvé, D2) | inchangé | inchangé |
Question D3:
D3 — Quand un message affiché compte-t-il comme lu ? Project: Fildeau, lot F10. ELI10 : un poste du bureau laisse souvent la conversation ouverte ; si l'écran seul suffit, les messages arrivés pendant l'absence ne sont jamais « non lus » et personne n'est prévenu. Stakes : des messages manqués sans pastille ni notification. Recommendation: A because la même règle que la présence (une interaction dans les 2 minutes) dit qu'une personne est là. Note: options differ in kind, not coverage — no completeness score.
Header: Lecture
Options:
A) Page utilisée (recommended)
Lus seulement par un rafraîchissement `actif=1` ; l'ouverture lit toujours tout ; FR-019, R3 et D-236 précisés ; effort CC ~5 min.
B) Page visible
Tout rafraîchissement d'une page visible marque lu (plan d'origine).
State: approved
Actual answer: A) Page utilisée — décision automatique autorisée (19.12.2026)
Accepted scope: FR-019, research.md R3, D-236 et ce plan : un message reçu pendant que la conversation est ouverte, visible et utilisée (une interaction dans les 2 dernières minutes) est marqué lu ; `actif=0` ne marque rien ; tests avec et sans `actif`
History: none

### R3: Jeton relu sous le verrou
Finding: Architecture n°2, INFORMATIONAL, confidence 8/10, `specs/012-groupes-discussion/plan.md:68` (cd6e3e8), `specs/012-groupes-discussion/data-model.md:42`, relecteur natif
Plan baseline: proposition d'origine — jeton contrôlé avant le verrou seulement
Runtime evidence: aucun code ; unicité (auteur, jeton) au modèle de données
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R3 jeton d'envoi | avant le verrou (pending) | avant (raccourci) et relu sous le verrou ; violation → refus | avant le verrou seulement |
Question D4:
D4 — Deux essais du même envoi en même temps. Project: Fildeau, lot F10. ELI10 : sur un réseau faible, le téléphone peut renvoyer le même message pendant que le premier envoi attend son tour ; les deux passent le premier contrôle. Stakes : une erreur 500 et des fichiers orphelins. Recommendation: A because seul un contrôle fait sous le verrou voit le premier envoi. Completeness: A 10/10, B 6/10.
Header: Jeton
Options:
A) Relu sous le verrou (recommended)
Doublon trouvé sous le verrou : message existant rendu, fichiers du second essai effacés ; violation de l'unicité rattrapée dans un point de sauvegarde → refus, jamais 500 ; test en vraies transactions ; effort CC ~10 min.
B) Contrôle d'avant seulement
Plan d'origine ; la contrainte reste le seul filet (erreur 500).
State: approved
Actual answer: A) Relu sous le verrou — décision automatique autorisée (19.12.2026)
Accepted scope: plan « Envoyer un message », research.md R7 ; `tests/chat/test_concurrency.py` (deux envois du même jeton : un message, aucune erreur, fichiers du second effacés)
History: none

### R4: Cloche et lecture sans course
Finding: Architecture n°3, INFORMATIONAL, confidence 8/10, `specs/012-groupes-discussion/plan.md:94` et `:96` (cd6e3e8), relecteur natif
Plan baseline: proposition d'origine — ligne reprise ou créée sous le verrou du groupe, `group_read` sans condition ; `last_read_id` = dernier message montré
Runtime evidence: aucun code ; F2 écrit `read_at` sans condition (`apps/notifications/services.py:93`, `apps/notifications/services.py:181`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 reprise et lecture | lire puis écrire (pending) | mises à jour conditionnelles (`read_at IS NULL`), création si rien n'a changé ; dans `seen`, cloche d'abord, messages ensuite ; `last_read_id` = plus grand de l'actuel et du dernier montré | verrou du groupe aussi dans `seen` |
| R2 lecture | page utilisée (approuvé, D3) | inchangé | inchangé |
Question D5:
D5 — Ligne de la cloche et lecture en même temps. Project: Fildeau, lot F10. ELI10 : quelqu'un lit la conversation au moment où un autre écrit ; sans précaution, le nouveau message peut s'ajouter à une ligne déjà lue (il passe inaperçu dans la cloche), ou le « dernier lu » reculer. Stakes : un message noyé dans une ligne lue. Recommendation: A because la base tranche chaque ligne sans faire attendre les lecteurs, et l'ordre de `seen` ne lit jamais une ligne avant ses messages. Note: options differ in kind, not coverage — no completeness score.
Header: Cloche
Options:
A) Mises à jour conditionnelles (recommended)
Reprise : mise à jour `WHERE read_at IS NULL`, puis création si aucune ligne ; `group_read` conditionnel, appelé avant la lecture des messages ; `last_read_id` ne recule jamais ; test de concurrence ; effort CC ~15 min.
B) Verrou du groupe dans `seen`
Chaque rafraîchissement actif prend le verrou du groupe : exact aussi, mais les lectures attendent les envois et inversement.
State: approved
Actual answer: A) Mises à jour conditionnelles — décision automatique autorisée (19.12.2026)
Accepted scope: plan « Présence et lecture », « Non-lus » et « Notifications » ; `tests/notifications/test_chat.py` (reprise et lecture croisées en vraies transactions) ; `tests/chat/test_presence.py` (`last_read_id` ne recule pas, jamais au-delà du dernier message du groupe, `apres` faux ignoré)
History: précisé en écrivant ce registre, même option A : ordre de `seen` (cloche, messages, puis `last_read_id`) et « dernier montré » calculé par le serveur, jamais lu dans `apres`

### R5: Journal sans le nom du groupe
Finding: Architecture n°4, INFORMATIONAL, confidence 8/10, `specs/012-groupes-discussion/plan.md:72` (cd6e3e8) contre `specs/012-groupes-discussion/spec.md:198`, relecteur natif
Plan baseline: SC-007, approuvé avec la spécification (« nom du groupe » ni vers les appareils ni au journal)
Runtime evidence: `apps/core/audit.py:10` écrit les champs donnés, rien d'autre
Comparison grid: sans objet (correction sous un contrat approuvé)
Question: aucune — approbation antérieure exacte (SC-007)
State: approved
Actual answer: approbation antérieure exacte : SC-007 (`specs/012-groupes-discussion/spec.md:198`)
Accepted scope: journal `chat.*` avec `object_type="chat.group"`, `object_id` et la personne concernée ; renommage sans l'ancien ni le nouveau nom ; test « journal sans nom de groupe, texte ni nom de fichier »
History: none

### R6: Route « Bientôt » retirée
Finding: Architecture n°5, INFORMATIONAL, confidence 7/10, `apps/core/urls_soon.py:14`, tâche T002 (cd6e3e8), relecteur natif
Plan baseline: proposition d'origine — `chat` monté avant `apps.core.urls_soon`, la route « Bientôt » reste déclarée
Runtime evidence: `apps/core/urls_soon.py:14` (`discussions/`, nom `soon:discussions`) ; cinq assertions la nomment (`tests/core/test_shell.py:41`, `tests/core/test_shell.py:79`, `tests/interventions/test_home_phone.py:39`, `tests/interventions/test_home_phone.py:47`, `tests/interventions/test_home_phone.py:57`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R6 route « Bientôt » | gardée, masquée par l'ordre (pending) | retirée, `chat` à `/discussions/` | gardée, masquée par l'ordre |
Question D6:
D6 — Que devient la page « Bientôt » des groupes ? Project: Fildeau, lot F10. ELI10 : deux routes pour une même adresse, c'est l'ordre des fichiers qui décide sans que rien ne le dise ; un changement d'ordre rouvrirait la page « Bientôt ». Stakes : une rubrique qui redevient « Bientôt » en silence. Recommendation: A because F2 a fait de même pour la cloche et l'adresse reste la même (D-144). Completeness: A 10/10, B 6/10.
Header: Page Bientôt
Options:
A) Route retirée (recommended)
`soon:discussions` retirée ; liens et tests vers `chat:groups` ; effort CC ~5 min.
B) Route masquée
`chat` monté avant ; la route « Bientôt » reste, inutile.
State: approved
Actual answer: A) Route retirée — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/core/urls_soon.py`, `config/urls.py`, `apps/core/sections.py`, `apps/core/templates/base.html` ; les cinq assertions réécrites avec `chat:groups` ; tâche T012 de `tasks.md`, en une seule fois avec les liens du menu et de la tuile (aucun lien ne nomme une route retirée)
History: none

### R7: Deux portes de `chat` pour les notifications
Finding: Architecture n°6, INFORMATIONAL, confidence 7/10, `specs/012-groupes-discussion/plan.md:50` (cd6e3e8), relecteur natif (drapeaux 2 et 7)
Plan baseline: proposition d'origine — « `notifications` peut lire `chat` (modèles, appartenance) »
Runtime evidence: `tests/test_boundaries.py:61` (`notifications` n'interdit que `apps.exports` et `apps.intake`) ; liste fermée `NOTIFICATION_LINKS` (`tests/test_boundaries.py:98`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R7 imports de `chat` par `notifications` | libres (pending) | `apps.chat.notify` et `apps.chat.access` seulement, vérifié par le test des frontières | libres |
Question D7:
D7 — Que peut lire `notifications` de `chat` ? Project: Fildeau, lot F10. ELI10 : si `notifications` lit les tables de `chat` directement, la règle « seuls les membres voient le groupe » s'écrit deux fois, et un changement d'un côté ne se voit pas de l'autre. Stakes : un nom de groupe montré à un ancien membre. Recommendation: A because une seule fonction d'appartenance sert la cloche et les vues, et le test fait échouer tout autre import. Completeness: A 10/10, B 6/10.
Header: Frontière
Options:
A) Deux portes (recommended)
`member_group_names(user, group_ids)` dans `apps/chat/access.py`, inscription par `apps/chat/notify.py` ; test des frontières ; effort CC ~10 min.
B) Imports libres
`notifications` lit les modèles de `chat` à sa guise.
State: approved
Actual answer: A) Deux portes — décision automatique autorisée (19.12.2026)
Accepted scope: plan « Couches et point d'appel » et « Notifications » ; `tests/test_boundaries.py` (imports de `apps.chat` par `apps.notifications` limités à `apps.chat.notify` et `apps.chat.access`)
History: none

### R8: Noms pris au même instant
Finding: Qualité du code n°1, INFORMATIONAL, confidence 8/10, `specs/012-groupes-discussion/spec.md:139`, `specs/012-groupes-discussion/data-model.md:9`, `specs/012-groupes-discussion/contracts/routes.md:16`, relecteur natif
Plan baseline: FR-001 (nom unique parmi les groupes actifs, sans tenir compte des majuscules) ; contrainte unique partielle ; réactivation refusée si le nom est repris
Runtime evidence: aucun code
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R8 course sur un nom | erreur 500 (pending) | point de sauvegarde, erreur du formulaire | erreur 500 |
Question D8:
D8 — Deux groupes nommés pareil au même instant. Project: Fildeau, lot F10. ELI10 : deux personnes créent « Secrétariat » en même temps ; le formulaire laisse passer les deux, la base refuse la seconde. Stakes : une page d'erreur au lieu d'un message clair. Recommendation: A because la règle reste celle de FR-001 et le refus devient lisible. Completeness: A 10/10, B 5/10.
Header: Noms
Options:
A) Erreur du formulaire (recommended)
Création, renommage, réactivation dans un point de sauvegarde ; violation → « Ce nom est déjà pris par un groupe actif » ; tests ; effort CC ~10 min.
B) Rien de plus
La contrainte refuse, la page tombe en erreur 500.
State: approved
Actual answer: A) Erreur du formulaire — décision automatique autorisée (19.12.2026)
Accepted scope: plan « Envoyer un message » (paragraphe « Noms des groupes ») ; cas limite de la spec (réactivation refusée) ; `tests/chat/test_views_groups.py` (création, renommage, réactivation)
History: none

### R9: Séparateurs de jour aux jonctions
Finding: Qualité du code n°2, INFORMATIONAL, confidence 7/10, `specs/012-groupes-discussion/plan.md:76` et `:77` (cd6e3e8), relecteur natif
Plan baseline: séparateurs de jour dans la page ; rafraîchissement et « Messages précédents » rendus par le même gabarit
Runtime evidence: aucun code
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R9 séparateurs | calculés dans chaque morceau (pending) | portés par le message, relatifs au voisin (`apres`), doublon retiré par le script à la jonction | calculés par le script, à l'heure de l'appareil |
Question D9:
D9 — Séparateurs de jour quand des messages s'ajoutent. Project: Fildeau, lot F10. ELI10 : un morceau de conversation ajouté en haut ou en bas ne sait pas quel jour portait son voisin ; sans règle, « Aujourd'hui » apparaît deux fois ou manque. Stakes : une conversation mal datée. Recommendation: A because le serveur garde l'heure de Genève et le script n'a qu'un doublon à retirer. Completeness: A 10/10, B 7/10.
Header: Séparateurs
Options:
A) Portés par le message (recommended)
Le serveur marque le message qui ouvre un jour (par rapport à `apres` au rafraîchissement) ; le script retire le séparateur en double après « Messages précédents » ; tests ; effort CC ~10 min.
B) Calculés par le script
Le script recalcule tous les séparateurs avec l'heure de l'appareil.
State: approved
Actual answer: A) Portés par le message — décision automatique autorisée (19.12.2026)
Accepted scope: plan « Conversation et rafraîchissement » ; `tests/chat/test_conversation.py` (jonctions du rafraîchissement et des messages précédents) ; E2E (aucun séparateur en double)
History: none

### R10: Contrat de non-régression de F2 et du socle
Finding: Tests n°1, CRITICAL (risque de régression), confidence 8/10, `apps/notifications/services.py:134`, `apps/core/urls_soon.py:14`, relecteur natif
Plan baseline: types, liens et étiquettes de F2 ; pages « Bientôt », menus et tuiles du socle
Runtime evidence: `tests/notifications/test_push.py:83` (étiquette `fildeau-<id>`) ; `tests/notifications/test_queries.py` ; `tests/core/test_shell.py`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R10 non-régression | non dite (pending) | contrat écrit, assertions existantes gardées | tests existants seulement |
Question D10:
D10 — Contrat de non-régression. Project: Fildeau, lot F10. ELI10 : le lot touche la cloche de F2, le menu et l'accueil du téléphone ; il faut dire ce qui ne doit pas bouger et le prouver. Stakes : une notification d'urgence qui change de texte ou d'étiquette sans que personne l'ait voulu. Recommendation: A because les assertions existantes prouvent l'ancien comportement, les nouvelles seulement l'ajout. Completeness: A 10/10, B 7/10.
Header: Non-régression
Options:
A) Contrat écrit (recommended)
Types de F2 : même texte de cloche et d'appareil, même lien, même étiquette `fildeau-<id>` ; liste des notifications à nombre de lectures fixe, lignes de groupe comprises ; autres pages « Bientôt », menus et tuiles inchangés ; aucune assertion existante modifiée hors des cinq qui nomment `soon:discussions` ; effort CC ~15 min.
B) Tests existants
Compter sur la suite actuelle sans contrat écrit.
State: approved
Actual answer: A) Contrat écrit — décision automatique autorisée (19.12.2026)
Accepted scope: assertions : (1) chaque type de F2 garde son texte, son lien et son étiquette `fildeau-<id>` (`tests/notifications/test_push.py:83` inchangé) ; (2) la liste des notifications garde un nombre fixe de lectures avec des lignes de groupe (`tests/notifications/test_queries.py` étendu) ; (3) les autres pages « Bientôt », les entrées du menu et les tuiles restent identiques ; (4) seules les cinq assertions qui nomment `soon:discussions` changent, pour `chat:groups`
History: none

Approval readiness: PASS — R1 (D2, B), R2 (D3, A), R3 (D4, A), R4 (D5, A), R6 (D6, A), R7 (D7, A), R8 (D8, A), R9 (D9, A), R10 (D10, A) : décisions automatiques autorisées du 19.12.2026 ; R5 : approbation antérieure exacte (SC-007). Amendements sans question rattachés à leur contrat : SC-002 (403 tirés de l'URLconf), D-150 et D-234 (`chat.js` écoute `submit`), FR-012 et D-232 (sauvegardes), D-078 (séquence de la PR D-239). Aucune réponse en attente.

## Revue : sorties

### NOT in scope
- Suppression d'un groupe et durée de conservation : D-238, à fixer avec le client.
- Simple lien vers les groupes WhatsApp : alternative du backlog, au choix du client (spec, Assumptions).
- Groupes de chantier et sous-traitants : lot F11.
- Modification d'un message : non demandée (retrait seulement, D-232).
- Vidéos : refusées par les contrôles de la V1 ; question au client.
- WebSocket ou service permanent : écartés (research.md R1).
- Nom du groupe sur l'écran verrouillé : écarté (FR-015) ; question au client.

### What already exists
Voir Step 0 (tableau des réutilisations). Aucune extraction de code commun : `chat` appelle les contrôles de fichiers, la réduction des photos, les vignettes, le journal, la requête passive et les notifications tels qu'ils sont ; seul ajout côté notifications : un type, un lien facultatif et un nombre (data-model.md), derrière le même créateur unique (D-216).

### Diagrams
```
Envoi (chat:send)                                     Rafraîchissement (chat:poll, passif, page visible, toutes les 15 s)
  membre, groupe actif, texte, fichiers contrôlés       membership_or_403 (404 inconnu, 403 non-membre)
  photos réduites (reduce, tour de décodage)            actif=1 ─► services.seen :
  jeton déjà vu ? ─► message rendu (raccourci)              1. notify.group_read (UPDATE … WHERE read_at IS NULL)
  save_upload (noms générés)                                2. messages id > apres (index group, id)
  atomic :                                                  3. last_read_id = max(actuel, dernier montré), présence + 30 s
    groupe verrouillé (select_for_update)               actif=0 ─► messages seulement, rien n'est lu
    actif et jeton relus ─► doublon : message rendu,    JSON : html (séparateurs par rapport à apres), dernier id,
        fichiers du second essai effacés                       retirés depuis le plus ancien affiché, writable, avis
    Message + MessageFile, last_message_at
    auteur lu jusqu'à son message
    destinataires = actifs − auteur − coupés − présents
    notify.message_posted ─► notifications.chat :
        UPDATE ligne non lue (count + 1, texte, heure) ; 0 ligne ─► INSERT
        on_commit ─► push.start (« Nouveau message », étiquette fildeau-<id>-<count>)
  échec ─► fichiers écrits effacés ; violation (auteur, jeton) ─► refus
```
Diagrammes en commentaire dans le code : `apps/chat/services.py` (verrou et jeton de `post`, ordre de `seen`), `apps/notifications/chat.py` (reprise conditionnelle).

### Failure modes
| Chemin | Échec réaliste | Test | Traitement | Visible |
|---|---|---|---|---|
| Envoi | deux essais du même envoi | `tests/chat/test_concurrency.py` | jeton relu sous le verrou (R3) | un seul message, aucune erreur |
| Envoi | fichier refusé | `tests/chat/test_send.py` | contrôles avant toute écriture | message d'erreur, texte gardé |
| Envoi | échec après l'écriture des fichiers | `tests/chat/test_files.py` | fichiers écrits effacés | message d'erreur |
| Envoi | deux envois dans le même groupe | `tests/chat/test_concurrency.py` | verrou du groupe : identifiants dans l'ordre de validation | sans objet |
| Rafraîchissement | session terminée | `tests/e2e/test_chat.py` | `redirect: "manual"`, rafraîchissement arrêté | proposition de se reconnecter |
| Rafraîchissement | membre retiré | `tests/chat/test_poll.py` | 403, zone d'écriture fermée | « Vous ne faites plus partie de ce groupe » |
| Rafraîchissement | réseau coupé | `tests/e2e/test_chat.py` | nouvel essai au tour suivant | avis après trois échecs |
| Cloche | lecture et envoi croisés | `tests/notifications/test_chat.py` | mises à jour conditionnelles, ordre de `seen` (R4) | sans objet |
| Appareil | service lent ou en panne | `tests/notifications/test_push.py` | `push.start` hors de la requête | page des appareils |
| Nom | deux créations du même nom | `tests/chat/test_views_groups.py` | point de sauvegarde (R8) | erreur du formulaire |
| Retrait | transaction annulée | `tests/chat/test_retract.py` | fichiers effacés après la validation seulement | message gardé |
| Retour arrière | types de notification inconnus de la version F2 | `tests/notifications/test_unknown_kind.py` (D-270, PR 42) | note au runbook (research.md R8) ; lecture tolérante depuis la PR 42 | liste en erreur seulement pour un retour avant la PR 42 |

Critical gaps: 0.

### Worktree parallelization strategy
Sequential implementation, no parallelization opportunity : un module principal (`apps/chat`) dont dépendent les changements de `notifications` et du socle, dans une seule session de lot.

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports par défaut (fonctionnalité ~30x, tests ~50x, architecture ~5x).

- [ ] **T1 (P1, human: ~4h / CC: ~20min)** — chat (lecture) — `seen` et `away` dans `services.py` : ordre, `actif` seulement, `last_read_id` qui ne recule pas
  - Surfaced by: Step 0 n°1 (R1), Architecture n°1 et n°3 (R2, R4)
  - Files: `apps/chat/services.py`, `apps/chat/views_conversation.py`, `tests/chat/test_presence.py`, `tests/chat/test_poll.py`
  - Verify: `pytest tests/chat/test_presence.py tests/chat/test_poll.py -q`
- [ ] **T2 (P1, human: ~3h / CC: ~15min)** — chat (envoi) — Jeton relu sous le verrou, doublon rendu, violation rattrapée
  - Surfaced by: Architecture n°2 (R3)
  - Files: `apps/chat/services.py`, `apps/chat/files.py`, `tests/chat/test_send.py`, `tests/chat/test_concurrency.py`
  - Verify: `pytest tests/chat/test_send.py tests/chat/test_concurrency.py -q`
- [ ] **T3 (P1, human: ~4h / CC: ~20min)** — notifications (groupes) — Reprise et lecture conditionnelles, test de concurrence
  - Surfaced by: Architecture n°3 (R4)
  - Files: `apps/notifications/services.py`, `apps/notifications/chat.py`, `tests/notifications/test_chat.py`
  - Verify: `pytest tests/notifications/test_chat.py -q`
- [ ] **T4 (P1, human: ~1h / CC: ~5min)** — chat (journal) — Journal par identifiant du groupe, renommage sans les noms
  - Surfaced by: Architecture n°4 (R5)
  - Files: `apps/chat/services.py`, `tests/chat/test_services.py`
  - Verify: `pytest tests/chat/test_services.py -q`
- [ ] **T5 (P1, human: ~2h / CC: ~10min)** — core (rubrique) — Route `soon:discussions` retirée, `chat` à `/discussions/`, assertions réécrites
  - Surfaced by: Architecture n°5 (R6)
  - Files: `apps/core/urls_soon.py`, `config/urls.py`, `apps/core/sections.py`, `apps/core/templates/base.html`, `tests/core/test_shell.py`, `tests/interventions/test_home_phone.py`
  - Verify: `pytest tests/core tests/interventions/test_home_phone.py -q`
- [ ] **T6 (P1, human: ~2h / CC: ~10min)** — chat et notifications (frontière) — Deux portes, test des frontières
  - Surfaced by: Architecture n°6 (R7)
  - Files: `apps/chat/access.py`, `apps/notifications/chat.py`, `tests/test_boundaries.py`
  - Verify: `pytest tests/test_boundaries.py -q`
- [ ] **T7 (P2, human: ~2h / CC: ~10min)** — chat (groupes) — Noms dans un point de sauvegarde, erreur du formulaire
  - Surfaced by: Qualité du code n°1 (R8)
  - Files: `apps/chat/services.py`, `apps/chat/forms.py`, `tests/chat/test_views_groups.py`
  - Verify: `pytest tests/chat/test_views_groups.py -q`
- [ ] **T8 (P2, human: ~3h / CC: ~15min)** — chat (conversation) — Séparateurs portés par le message, doublon retiré à la jonction
  - Surfaced by: Qualité du code n°2 (R9)
  - Files: `apps/chat/templates/chat/_message.html`, `apps/chat/static/chat/chat.js`, `tests/chat/test_conversation.py`
  - Verify: `pytest tests/chat/test_conversation.py -q`
- [ ] **T9 (P2, human: ~1h / CC: ~5min)** — chat (script) — Envoi par `submit`, `defaultPrevented` respecté
  - Surfaced by: Qualité du code n°4
  - Files: `apps/chat/static/chat/chat.js`, `tests/e2e/test_chat.py`
  - Verify: `pytest tests/e2e/test_chat.py` (photo au téléphone)
- [ ] **T10 (P1, human: ~2h / CC: ~10min)** — chat (droits) — 403 pour chaque route tirée de l'URLconf
  - Surfaced by: Architecture, drapeau 8 (liste tenue à la main)
  - Files: `tests/chat/test_access.py`
  - Verify: `pytest tests/chat/test_access.py -q`
- [ ] **T11 (P1, human: ~3h / CC: ~15min)** — notifications et core (non-régression) — Contrat de F2 et du socle
  - Surfaced by: Tests n°1 (R10)
  - Files: `tests/notifications/test_push.py`, `tests/notifications/test_queries.py`, `tests/core/test_shell.py`, `tests/core/test_coming_soon.py`
  - Verify: `pytest tests/notifications tests/core -q` (assertions existantes inchangées)

_No new tasks from Performance._ (exigence de test reprise par T11 et par `tests/chat/test_performance.py` de `tasks.md`)

Ces tâches sont reprises dans `tasks.md` (Spec Kit possède la liste ; ce tableau en donne l'origine).

### Unresolved decisions
Aucune : chaque choix de cette revue a une réponse (décisions automatiques autorisées, ou approbation antérieure exacte pour R5).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 8 issues found
- Code Quality Review: 4 issues found
- Test Review: diagram produced, 40 gaps identified
- Performance Review: 3 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de TODOS.md ; aucune suite nouvelle, les questions au client sont dans la spec)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback launched, no complete report within five minutes (unavailable) ; outside coverage unavailable
- Parallelization: 1 lanes, 0 parallel / 1 sequential
- Lake Score: 6/6 = answers picking a 10/10 option / answers scored for Completeness

Suppressed findings: none.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback gave no complete report within five minutes) | 0 findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 55 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback launched in the background and stopped when the five-minute timer finished first, without a complete report; no outside findings and no outside coverage claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (55 findings mapped to tasks T1–T11, every decision approved by authorized auto-decision or exact prior approval) — eng review required

NO UNRESOLVED DECISIONS
