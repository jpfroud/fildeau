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

## Complément du 22.12.2026 : vidéos et pouce (lot L7, rang 19)

Demandes du client K4 et K5 (`couverture-demandes.md`), plan des manques de la recette finale (rang 19). Décisions D-510 (vidéos) et D-511 (pouce), menace TM-099.

### Vidéos (US6, FR-008, FR-027)

- `chat` ne peut pas importer `documents` (tests/test_boundaries.py). Les contrôles des vidéos (`apps/documents/video.py`) et la lecture par plages (`apps/documents/ranges.py`) passent dans le socle, sans changement de comportement : `apps/core/video.py` (types MP4 et MOV, extensions, 50 Mo) et `apps/core/ranges.py` ; `documents/files.py` prend ses constantes des vidéos dans `core.video`, ses services et sa vue importent `core.video` et `core.ranges` ; les essais des vidéos et des plages suivent (`tests/core/`).
- `chat/files.py` : `check` reconnaît une vidéo (contenu « ftyp » d'une marque vidéo, ou extension de vidéo) et la contrôle par `core.video.check` (50 Mo) ; sinon la règle de la V1 (PDF ou image, 20 Mo). `check_all` refuse en plus un envoi de plus de 200 Mo en tout (sous les 220 Mo que le serveur web accepte par requête, comme « Documents »). `prepare` garde la vidéo telle quelle. Revue du 22.12.2026 (R7, D-518) : l'aiguillage (vidéo par contenu ou extension), le contrôle, le message d'un type inconnu, le plafond de 200 Mo et son message, et l'extension du nom enregistré vivent dans `core.video`, appelés par `chat/files.py` et par `documents/services.py` : une règle et un texte pour les deux rubriques ; `core.uploads.check_file` marque son erreur de type inconnu d'un code, qui n'est plus reconnue par son texte. `write` prend l'extension d'une vidéo dans `core.video` (Q1 : `core.uploads.generated_name` lit `EXTENSIONS`, qui n'a pas les vidéos). Le script de réduction des photos (`core/field.js`) laisse passer un fichier typé qui n'est pas une image ; un fichier sans type est d'abord essayé comme photo, puis envoyé tel quel (résultat juste). La page contrôle les tailles avant l'envoi et montre « Envoi en cours… » (R10, D-516, T045).
- `chat:file` sert chaque fichier par `core.ranges.response` (200, 206 pour une plage, 416 ; sans cache, `nosniff`, `Content-Disposition` au nom assaini) au lieu de `FileResponse` : mêmes droits (`_file_of`), même 404 pour un message retiré ; `require_safe` (GET et `HEAD`, comme « Documents », D-518) ; jamais passive (ouvrir ou lire est une utilisation) : le lecteur ne la demande qu'à la lecture (R3, D-515).
- Gabarit : `video.chat-video` (`controls`, `preload="none"`, `playsinline`) dans une boîte de taille fixe de la liste des fichiers, sous lui le lien du nom et la taille ; boîte carrée à l'implémentation (22.12.2026) : les vidéos du téléphone, souvent en hauteur, y tiennent aussi bien que celles en largeur ; la liste des groupes dit « Vidéo » (`display.preview`). Revue du 22.12.2026 (R3, D-515) : avec `metadata`, le navigateur demanderait seul le début de chaque vidéo affichée, aussi celles du rafraîchissement : la session serait prolongée (FR-011) et un fil de l'application occupé par vidéo ; rien n'est demandé avant l'appui sur lecture. Champ des fichiers : types acceptés et aide complétés (vidéos MP4 et MOV, 50 Mo), limites et messages des tailles rendus par le serveur pour le contrôle de la page (R10).
- CSP : `default-src 'self'` couvre déjà les vidéos (`media-src` non défini) ; rien à changer.

### Pouce (US7, FR-028 à FR-030)

- Modèle `ThumbsUp` (data-model.md). Service `set_thumbs_up(membership, message_id, *, on)` : sous le verrou de la ligne du groupe (comme l'envoi et le retrait, donc jamais de pouce sur un message en train d'être retiré) ; groupe actif (sinon `Archived`) ; message de sorte `message` dans l'historique de la personne (sinon `Message.DoesNotExist` → 404) ; retiré entre-temps : rien n'est écrit, `Retracted` → réponse 200 `{"retracted": id}` (revue R4, D-517 : pour un sous-traitant, un 404 devient 403, D-306, et le script fermerait la conversation) ; pas le sien (`PermissionDenied` → 403) ; `on` : création dans un point de sauvegarde (la contrainte unique absorbe un double appui simultané), sinon suppression ; rend l'état du pouce du message. Le retrait d'un message (`retract`) efface ses pouces.
- Vue `chat:thumbs_up` (`POST /discussions/<pk>/messages/<id>/pouce/`, politique `authenticated`, membre seulement) : champ `pouce` = `1` ou `0` ; réponse JSON `{"thumbs": {id: état}}` pour le script (`{"retracted": id}` pour un message retiré entre-temps), sinon retour à la conversation (`#m<id>`). Le pouce n'utilise pas l'arrêt de `request()` sur 403 : tout échec dit « Le pouce n'a pas abouti : réessayez. » et remet l'état d'avant, 409 met la conversation en lecture seule ; le rafraîchissement suivant décide (revue R4, D-517). Ajoutée à la liste fermée des pages du sous-traitant (`apps/subcontractors/scope.py`).
- Affichage (`display.decorate`) : une lecture des pouces des messages montrés ; état d'un message = nombre, le sien ou non, noms courts dans l'ordre. Gabarit : sous la bulle, un formulaire `form.chat-thumb[data-thumb]` (bouton `aria-pressed`, icône, nombre) sur le message d'un autre, puis les noms écrits : deux au plus, puis « et n autres », la liste complète en `title` et en texte caché ; sur le sien, sans bouton, l'icône, le nombre et les mêmes noms quand il y en a (revue R8, D-517 : au téléphone, rien ne se survole). Les lectures ne prennent que les pouces des messages non retirés (revue A6 : une version antérieure, après un retour arrière, retire un message sans effacer ses pouces).
- Rafraîchissement (`poll`) : `thumbs` = état des messages affichés qui ont au moins un pouce (à partir de `depuis`) ; le script remet à zéro ceux qui n'y sont plus. Le script envoie l'état voulu (`aria-pressed` inversé) et met la réponse en place sans attendre le rafraîchissement ; il numérote ses appuis et ignore, pour un message, les `thumbs` d'un rafraîchissement envoyé avant le dernier appui sur lui (revue R9, D-517).
- Aucun effet sur les notifications, les non-lus, le journal ni `last_message_at` (essais négatifs).

### Essais

Contrôles des vidéos (vraie structure MP4 et MOV fabriquée, 50 Mo + 1 octet, faux MP4, extension contraire, total de 200 Mo dépassé), envoi et aperçu « Vidéo », lecture par plages et droits (non-membre, sous-traitant avant son arrivée, message retiré) ; pouce : droits (403, 404), refus (le sien, ligne d'information, retiré, archivé), demande répétée, deux connexions simultanées (vraies transactions), retrait du message, rafraîchissement, aucune notification ni non-lu, lectures en nombre fixe ; E2E : vidéo envoyée et lue, pouce mis et vu dans l'autre navigateur ; look de 320 à 1440 px sans défilement de côté. Ajouts de la revue du 22.12.2026 (G1 à G13) : nom enregistré `.mp4` ou `.mov` ; messages d'un type inconnu et du total identiques à « Documents » ; `HEAD` de `chat:file` ; `preload="none"` dans la page et dans le rafraîchissement ; pouce sur un message retiré entre-temps → 200 `retracted` ; pouces d'un message retiré (écrits en base) ni montrés ni comptés ; noms écrits sous la bulle ; `_fill` avec des pouces ; E2E : aucune demande de `chat:file` avant la lecture, vidéo de 60 Mo refusée avant l'envoi et « Envoi en cours… », échec du pouce sans fermeture de la conversation, rafraîchissement retardé qui ne défait pas un appui, noms lisibles à 320 px.

## Revue technique GStack (plan-eng-review, 22.12.2026, rangs 14 et 19)

Cible fixe, nommée par la session du lot L7 (option B/C du choix de la cible) : les changements non validés des documents (`git diff -- specs docs`) du dossier de travail du lot, branche `l7-depot-tableaux` au commit `044a348` (contient `origin/main` à `f45ce58`) : spécifications 012 (rang 19, vidéos et pouce) et 018 (rang 14, groupe de l'entreprise), `docs/project/decisions.md` (D-510 à D-514), `docs/security/threat-model.md` (TM-099). Une seule revue pour les deux rangs : cette partie porte le rang 19 et les éléments communs ; le rang 14 est dans le plan de la spécification 018, sous le même titre. Les constats citent les lignes des documents relus, avant les amendements de cette revue ; le complément du 22.12.2026 ci-dessus porte déjà les amendements.

Numéros propres à cette revue : constats S1 (Step 0), A1 à A7 (architecture), Q1 à Q8 (qualité du code), P1 à P3 (performance), G1 à G18 (essais manquants) ; décisions R1 à R10 (questions D1 à D11). Les R1 à R10 de la revue du 19.12.2026 restent plus haut ; dans `tasks.md`, « revue R… » renvoie à cette revue-ci. Personne ne pouvait répondre aux questions (JP injoignable) : chaque question a reçu l'option recommandée, par décision automatique de la revue sur consigne de la session du lot, à valider par JP au premier usage (D-514 à D-519).

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : « Search unavailable — proceeding with in-distribution knowledge only. » ; aucune recherche sur le web.
- Design doc : aucun (`No design doc found`), aucun plan CEO. **D1** (office-hours) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : les demandes du client (K4, K5, E6) et les clarifications du 22.12.2026 tiennent lieu d'énoncé du problème, et personne ne peut répondre.
- Leçons antérieures : **Prior learning applied: worksite-invoiced-by-constraint (confidence 9/10, from 2026-12-21)** : quand le schéma exige une personne sur un chemin du système, la personne est fournie et le journal reste sans auteur (R2, plan de la spec 018). **Prior learning applied: django-upload-tempfile-disk (confidence 9/10, from 2026-12-20)** : au-delà de 2,5 Mo, un envoi passe par le disque temporaire ; les vidéos des groupes suivent le même chemin que celles de « Documents » (200 Mo par envoi) : aucun constat nouveau.
- Historique des chemins touchés (`git log`) : 106 commits, aucun retour arrière ; derniers : `9984578`, `16a1174`, `256ba77`, `771e428`, `873ba06`. Rien sur `origin/main` depuis le 22.12.2026 sur ces chemins ; aucune branche n'a `core/video.py`, `ThumbsUp` ni `CompanyGroup` ; `chat` et `subcontractors` s'arrêtent à la migration `0001` : `chat.0002` et `subcontractors.0002` sont libres.
- Revues antérieures sur la branche : plan-eng-review du 22.12.2026 (rang 7, 32 constats, `8227a32`), voix extérieure alors ignorée sur consigne. Tâches antérieures : `PRIOR_TASKS: none`. Pas de `TODOS.md` ni de `.gstack/ship-policy.json`.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (rang 19, réutilisé, pas reconstruit ; rang 14 : plan de la spec 018) :

| Besoin | Existant | Preuve |
|---|---|---|
| Contrôle d'une vidéo par sa structure | `video.sniff`, `video.check` | `apps/documents/video.py:34`, `apps/documents/video.py:98` |
| Lecture par plages | `ranges.response` | `apps/documents/ranges.py:75` |
| Vidéos de 50 Mo, 200 Mo par envoi | `FileType`, `MAX_TOTAL_SIZE` | `apps/documents/files.py:39`, `apps/documents/files.py:49` |
| Aiguillage vidéo ou V1, message d'un type inconnu | `_check` | `apps/documents/services.py:56` |
| Droits d'un fichier des groupes, 404 d'un message retiré | `_file_of` | `apps/chat/views_conversation.py:245` |
| Verrou du groupe (envoi, retrait) | `_lock` | `apps/chat/services.py:191` |
| Rafraîchissement passif et retraits | `poll`, `retracted_since` | `apps/chat/views_conversation.py:106`, `apps/chat/services.py:147` |
| Nom enregistré d'un fichier | `generated_name` | `apps/core/uploads.py:173` |
| Photos préparées dans le téléphone | `reduced`, `reducedInTime` | `apps/core/static/core/field.js:122`, `apps/core/static/core/field.js:174` |
| Liste fermée des pages du sous-traitant | `scope.py` | `apps/subcontractors/scope.py:43` |

**Prémisses** (16, lues dans le code le 22.12.2026, aucune non vérifiée ; P6, P7 et P10 à P14 : plan de la spec 018) :

| # | Prémisse | Preuve | Verdict |
|---|---|---|---|
| P1 | `chat` ne peut pas importer `documents` | `tests/test_boundaries.py:201` | vrai |
| P2 | `default-src 'self'` couvre les vidéos (pas de `media-src`) | `apps/core/middleware.py:7` | vrai |
| P3 | `field.js` laisse passer tout fichier qui n'est pas une image | `apps/core/static/core/field.js:123` | en partie : un fichier sans type est d'abord essayé comme photo |
| P4 | Corps de requête : 220 Mo au plus | `deploy/caddy/Caddyfile:31` | vrai |
| P5 | `chat:file` : droits de `_file_of`, 404 pour un message retiré | `apps/chat/views_conversation.py:245` | vrai |
| P8 | En retour arrière, une vidéo s'affiche comme un document | `apps/chat/templates/chat/_message.html:20` | en partie : marquée « PDF » |
| P9 | Envoi et retrait sous le verrou du groupe | `apps/chat/services.py:191` | vrai |
| P15 | Routes de `chat` dans la liste fermée du sous-traitant | `apps/subcontractors/scope.py:43` | vrai (`chat:thumbs_up` à ajouter, `apps/subcontractors/scope.py:53`) |
| P16 | Le rafraîchissement rend `thumbs` | `specs/012-groupes-discussion/contracts/routes.md:23` | en partie : le contrat ne l'avait pas (Q8) |

**Changements minimaux** : tout est demandé par le client (K4, K5) et par la spécification ; aucune coupe proposée.

**Complexité** : pour les deux rangs, environ 27 fichiers de production et 10 fichiers d'essais [estimated] ; classes et services nouveaux : `ThumbsUp`, `CompanyGroup`, `set_thumbs_up`, `linked_archive`, `linked_reactivate`, réconciliation de l'entreprise, passage de nuit : la barrière de complexité s'applique (B).

**Recherche** : Aside absent, aucune page lue ; le préchargement des vidéos par les navigateurs vient des connaissances du modèle **[Layer 1]**, à prouver par l'essai E2E G6.

**TODOS** : pas de `TODOS.md` ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : même image, aucune unité ni commande nouvelle sur le serveur.

**Reality rows** :

REALITY: premise-table finding 16 premises checked: 12 TRUE, 4 PARTIAL (field.js tries an untyped file as a photo; the old template labels a video "PDF"; update_subcontractor returns before any reconcile when nothing changed; the poll contract lacks thumbs), unverified=0 apps/subcontractors/services.py:93
REALITY: already-done pass no commit on origin/main since 2026-12-22 touches the named paths; no branch has core/video.py, ThumbsUp or CompanyGroup; chat and subcontractors stop at migration 0001 044a348
REALITY: surface-check finding chat:file, chat:thumb and chat:poll exist (apps/chat/urls.py:29); chat:thumbs_up is new and must join the closed list (apps/subcontractors/scope.py:53); chat:file is require_GET while core.ranges answers HEAD apps/chat/views_conversation.py:259
REALITY: binding-decisions finding FR-011 and TM-039 forbid a refresh that extends the session, contradicted by preload=metadata; D-306 turns a 404 into a 403 for a subcontractor, contradicting the thumbs edge case; D-071 needs orphan thumbs handled specs/012-groupes-discussion/spec.md:198
REALITY: numbers pass 50 Mo per video [measured: apps/documents/files.py:39]; 200 Mo per send [measured: apps/documents/files.py:49]; 220MB web limit [measured: deploy/caddy/Caddyfile:31]; 3 workers x 4 threads [measured: Dockerfile:92-93]; 4 MiB open range [measured: apps/documents/ranges.py:17]; 60 characters per group name [measured: apps/chat/models.py:15]; 120 characters per company name [measured: apps/accounts/models.py:232]; upload time on a slow phone network [estimated] apps/documents/files.py:49
REALITY: deferred-asks pass no linked issue; client asks K4, K5 and E6 are summarized in the 2026-12-22 clarifications and all covered specs/018-sous-traitants/spec.md:29
REALITY: pr-count pass no .gstack/ship-policy.json; one PR per lot (project rule) specs/018-sous-traitants/tasks.md:247

`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`

**B. Barrière de complexité** (décisions automatiques sur consigne de la session du lot) :

- Aucune coupe de fonctionnalité proposée (voir « Changements minimaux »).
- **D2 — structure** (question `plan-eng-review-structure`) : porte sur le rang 14 (module du groupe de l'entreprise) → R1, plan de la spec 018 : **B) Smaller arrangement**.

**Scope record** : feature answers: none (aucune coupe) ; structure: B + D2 (auto-decided) ; accepted scope: US6 et US7 (spec 012, FR-008, FR-027 à FR-030), US9 (spec 018, FR-031 à FR-033) ; pending remedies: none (R2 à R10 décidés ci-dessous et dans le plan de la spec 018).

**C. Constats du Step 0** : un seul, au rang 14 (S1 → R1, plan de la spec 018). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** : vidéos — (A, retenue) règle des vidéos et lecture par plages dans le socle (`core.video`, `core.ranges`), appelées par « Documents » et par les groupes ; (B) `chat` importe `documents` : interdit par les frontières (`tests/test_boundaries.py:201`). Pouce — (A, retenue) table `ThumbsUp`, une ligne par personne et par message, contrainte unique ; (B) table générique de réactions de plusieurs sortes : rien ne la demande (K5 : un pouce), écartée.

**Drapeaux** : (2) fuite d'information — règle des vidéos recopiée hors de son module (R7) et limites des tailles écrites deux fois, page et serveur (R10 : rendues par le serveur) ; (8) liste tenue à la main — liste fermée des pages du sous-traitant : `chat:thumbs_up` à y ajouter (déjà au plan) ; drapeaux 1, 5, 6 et 7 : rang 14.

**Constats** (rang 19 ; A1, A4, A5 et A7 : plan de la spec 018) :

**A2.** [CRITICAL] (confidence: 8/10) `specs/012-groupes-discussion/plan.md:774` — « `video.chat-video` (`controls`, `preload="metadata"`, `playsinline`) » : le navigateur demande seul le début de chaque vidéo affichée, aussi celles que le rafraîchissement insère ; `chat:file` n'est pas passive (`apps/chat/views_conversation.py:258`) et la session est enregistrée à chaque requête (`config/settings.py:218`) : une conversation laissée ouverte reste connectée tant que des vidéos arrivent, contre FR-011 (« NE DOIT jamais prolonger la session », `specs/012-groupes-discussion/spec.md:198`) et TM-039 ; aucun essai prévu ne le verrait → R3 (D4, A).

**A3.** [INFORMATIONAL] (confidence: 9/10) `specs/012-groupes-discussion/spec.md:174` — « jamais d'erreur ni de pouce sur un message retiré », mais le plan répond 404 pour un message retiré (`specs/012-groupes-discussion/plan.md:779`) ; pour un sous-traitant, tout 404 devient 403 (`apps/subcontractors/scope.py:85`, D-306) et `chat.js` ferme la conversation sur 403 (`apps/chat/static/chat/chat.js:90`) ; même effet pendant le recouvrement d'une mise en ligne (D-071 : l'ancienne version n'a pas la route) → R4 (D5, A).

**A6.** [INFORMATIONAL] (confidence: 8/10) `specs/012-groupes-discussion/data-model.md:111` — retour arrière : l'ancienne version retire un message sans effacer ses pouces (`apps/chat/services.py:560`) ; revenue, la nouvelle les montrerait sur « Message retiré » → amendement sans question (suite directe de FR-030) : lectures sur les messages non retirés seulement (G9).

Échec réaliste par chemin nouveau : vidéo trop lourde au chantier → refus avant l'envoi (R10) ; vidéo arrivée dans une conversation laissée ouverte → rien de chargé, session non prolongée (R3) ; pouce sur un message retiré entre-temps → message retiré de l'écran (R4) ; rafraîchissement retardé → appui gardé (R9) ; retour arrière → pouces orphelins ignorés (A6) ; MOV illisible au bureau → lien du nom (spec).

Dispositions : A2 accepté (R3, D4, A) ; A3 accepté (R4, D5, A) ; A6 amendement.

### 2. Qualité du code

Constats (rang 19 ; Q3 et Q6 : plan de la spec 018) :

**Q1.** [INFORMATIONAL] (confidence: 9/10) `specs/012-groupes-discussion/data-model.md:86` — « nom enregistré `discussions/<année>/<aléatoire>.mp4` ou `.mov` » : `chat/files.py` écrit par `generated_name(FOLDER, item.checked)` (`apps/chat/files.py:77`), qui lit `EXTENSIONS[self.content_type]` (`apps/core/uploads.py:51`) ; sans les vidéos, `KeyError` : erreur 500 à chaque vidéo → amendement sans question : extension donnée par `core.video` (G1).

**Q2.** [INFORMATIONAL] (confidence: 8/10) `specs/012-groupes-discussion/plan.md:772` — « `check` reconnaît une vidéo (contenu « ftyp » d'une marque vidéo, ou extension de vidéo) et la contrôle par `core.video.check` » : l'aiguillage, le message d'un type inconnu (réécrit par recherche de texte, `apps/documents/services.py:56`–`:70`) et le plafond de 200 Mo (`apps/documents/services.py:104`) seraient recopiés dans `chat`, alors que la spécification veut le même message → R7 (D8, A).

**Q4.** [INFORMATIONAL] (confidence: 8/10) `specs/012-groupes-discussion/plan.md:781` — « noms en `title` et en texte caché » et « sur le sien, le nombre seul » ; FR-029 : « qui les a mis (au survol et pour les lecteurs d'écran) » (`specs/012-groupes-discussion/spec.md:228`) : au téléphone, rien ne se survole, et l'auteur ne sait jamais qui a mis un pouce → R8 (D9, A).

**Q5.** [INFORMATIONAL] (confidence: 7/10) `specs/012-groupes-discussion/plan.md:782` — « le script remet à zéro ceux qui n'y sont plus » : un rafraîchissement envoyé avant un appui et revenu après lui éteint le pouce qu'on vient de mettre ; un second appui le retire pour de bon → R9 (D10, A).

**Q7.** [INFORMATIONAL] (confidence: 6/10) `apps/chat/templates/chat/_message.html:20` — « `PDF, {{ item.size|filesizeformat }}` » : en retour arrière, l'ancien gabarit marque une vidéo « PDF » ; la data-model disait « comme un document » → correction de fait, risque accepté (retour arrière seulement).

**Q8.** [INFORMATIONAL] (confidence: 9/10) `specs/012-groupes-discussion/contracts/routes.md:23` — le JSON du rafraîchissement n'a pas `thumbs`, que le plan lui donne (`specs/012-groupes-discussion/plan.md:782`) ; la vignette, « 404 pour un PDF » (`specs/012-groupes-discussion/contracts/routes.md:36`), oublie la vidéo → correction du contrat.

**Code commun (R7)** : appelants `apps/documents/services.py:56` (existant) et `apps/chat/files.py:37` (proposé) ; même comportement (aiguillage, plafond, texte) ; environ 20 lignes retirées de « Documents », 30 ajoutées au socle, 25 économisées contre une copie [estimated] ; essais `tests/core/test_video.py` et ceux de chaque appelant. Extraction justifiée : une règle et un texte, prouvés une fois.

Dispositions : Q1 amendement ; Q2 accepté (R7, D8, A) ; Q4 accepté (R8, D9, A) ; Q5 accepté (R9, D10, A) ; Q7 correction de fait ; Q8 correction du contrat.

### 3. Tests

Cadre : pytest + pytest-django (PostgreSQL éphémère), Playwright et axe pour les E2E (`tests/e2e/`), contrôle des migrations (`tests/test_migration_safety.py`), frontières (`tests/test_boundaries.py`).

```
CODE PATHS                                                   USER FLOWS
[+] core.video (déplacé de documents, R7)                    [+] Envoyer une vidéo (US6)
  ├── [★★ TESTED] sniff, check (essais de « Documents »)       ├── [GAP] [→E2E] (browser) 60 Mo refusée avant l'envoi,
  ├── [GAP] nom enregistré .mp4 ou .mov (G1)                   │         « Envoi en cours… » (G13)
  ├── [GAP] message d'un type inconnu = « Documents » (G2)      └── [GAP] [→E2E] envoyée, lue, « Vidéo » dans la liste (T043)
  └── [GAP] message du total = « Documents » (G3)            [+] Conversation laissée ouverte
[+] chat:file (core.ranges)                                    └── [GAP] [→E2E] (browser) aucune demande de chat:file
  ├── [GAP] HEAD : en-têtes sans corps (G4)                              avant la lecture (G6)
  └── [GAP] preload="none", page et rafraîchissement (G5)    [+] Pouce (US7)
[+] chat.services.set_thumbs_up                                ├── [GAP] [→E2E] (browser) échec sans fermeture (G8)
  ├── [GAP] message retiré entre-temps → 200 retracted (G7)     ├── [GAP] [→E2E] (browser) rafraîchissement retardé
  └── [GAP] pouces d'un message retiré ni montrés                │         ignoré (G10)
            ni comptés (G9)                                      └── [GAP] noms écrits sous la bulle, sur le sien aussi,
[+] tests/chat/test_performance.py                                         lisibles à 320 px (G11)
  └── [GAP] _fill avec des pouces (G12)
```

Manques (rang 19 ; G14 à G18 : plan de la spec 018) : G1 à G5 → T039 ; G7, G9, G11 et G12 → T041 ; G6, G8, G10, G11 (320 px) et G13 → T043 ; G13 → T045. Tests à retirer : aucun (essais des vidéos et des plages de « Documents » déplacés sous `tests/core/`). Plan de tests : écrit hors du dépôt (état local de GStack), une fiche de valeur par cas.

Dispositions : chaque manque devient une exigence de test dans `tasks.md`.

### 4. Performance

**P1.** [INFORMATIONAL] (confidence: 7/10) `specs/012-groupes-discussion/plan.md:774` — `preload="metadata"` : à l'ouverture d'une conversation avec n vidéos, n demandes par plages, chacune jusqu'à 4 Mio (`apps/documents/ranges.py:17`), sur 12 fils (`Dockerfile:92`–`:93`) → même remède que A2 (R3).

**P2.** [INFORMATIONAL] (confidence: 7/10) `apps/chat/static/chat/chat.js:466` — envoi sans contrôle de taille ni texte d'attente : une vidéo de 50 Mo à 750 kbit/s montants (`apps/core/static/core/field.js:84`) met environ 9 minutes [estimated: 50 × 8 / 0,75 s] avant un refus éventuel, et occupe un fil de l'application pendant la réception [estimated] → R10 (D11, A).

**P3.** [INFORMATIONAL] (confidence: 7/10) `tests/chat/test_performance.py:20` — `_fill` ne met aucun pouce : « lectures en nombre fixe » ne prouverait rien pour les pouces → exigence de test (G12).

Dispositions : P1 → R3 ; P2 accepté (R10, D11, A) ; P3 exigence de test.

### Outside voice

Ignorée sur consigne de la session du lot (ni voix extérieure ni codex) : aucun constat extérieur, aucune couverture extérieure revendiquée.

### Amendements de la revue (rang 19 ; appliqués au plan, à la spec, à la data-model, au contrat, aux tâches, aux décisions et à la menace)

- R3 : lecteur `preload="none"` dans une boîte de taille fixe ; spec FR-027 et cas limite ; contrat de `chat:file` ; D-515 ; tâches T039, T040, T043.
- R4 : 200 `{"retracted": id}`, échec du pouce local au bouton, 409 en lecture seule ; spec FR-028 et cas limites ; contrat de `chat:thumbs_up` ; D-517 ; T041, T042, T043.
- R7 : `core.video` porte la règle des vidéos, le type inconnu a un code d'erreur ; `chat:file` en `require_safe` (`HEAD`) ; contrat ; D-518 ; T038, T039, T040.
- R8 : noms écrits sous la bulle, sur son propre message aussi ; spec FR-029 ; D-517 ; T041, T042, T043.
- R9 : un rafraîchissement plus ancien qu'un appui ne change pas ce message ; spec FR-029 et cas limite ; contrat du rafraîchissement ; D-517 ; T042, T043.
- R10 : tailles contrôlées par la page avant l'envoi, « Envoi en cours… » ; spec FR-008 et cas limite ; D-516 ; nouvelle tâche T045.
- Sans question : extension du nom enregistré (Q1 ; data-model ; T039, T040) ; pouces des messages retirés ignorés (A6 ; spec FR-030, data-model ; T041, T042) ; `_fill` avec des pouces (P3 ; T041) ; « PDF » en retour arrière (Q7 ; data-model) ; `thumbs` du rafraîchissement et vignette d'une vidéo (Q8 ; contrat) ; TM-099 (session, D-515) ; runbook « Documents et vidéos » (T044) ; complément du 22.12.2026 ci-dessus.

## Decision ledger (22.12.2026)

Réponses : décisions automatiques de la revue, sur consigne de la session du lot L7 (22.12.2026 : JP injoignable ; prendre l'option recommandée et l'inscrire ici) ; à valider par JP au premier usage (D-515 à D-518 de `docs/project/decisions.md`). Rang 19 ci-dessous ; R1, R2, R5 et R6 : plan de la spec 018.

### R3: Vidéo : rien chargé avant la lecture
Finding: Architecture A2, CRITICAL, confidence 8/10, `specs/012-groupes-discussion/plan.md:774` ; Performance P1
Plan baseline: lecteur `preload="metadata"` dans la page et dans le HTML du rafraîchissement ; `chat:file` non passive
Runtime evidence: `apps/chat/views_conversation.py:258` (`chat:file` non passive), `apps/chat/views_conversation.py:106` (`poll` passive), `config/settings.py:218` (`SESSION_SAVE_EVERY_REQUEST = True`), `apps/documents/templates/documents/detail.html:42` (`preload="metadata"` sur une page ouverte par un geste)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R3 lecteur vidéo | `preload="metadata"` (pending) | `preload="none"`, boîte fixe | `metadata`, `chat:file` passive | tel quel |
Question D4:
D4 — Vidéo d'un groupe : que charger avant la lecture ? Project: Fildeau, lot L7. ELI10 : quand une vidéo arrive dans une conversation ouverte, le navigateur va chercher seul le début du fichier ; pour Fildeau, c'est une utilisation : la session reste ouverte sans que personne touche l'écran, et chaque vidéo occupe un fil de l'application. Stakes : session jamais close sur un poste laissé ouvert (FR-011, TM-039) ; quelques vidéos occupent les 12 fils. Recommendation: A because rien n'est demandé avant le geste, et les droits comme la règle de la session restent simples. Note: options differ in kind, not coverage.
Header: Préchargement
Options:
A) Aucun préchargement (recommended)
`preload="none"`, boîte 16/9 de taille fixe ; durée et image viennent au premier appui ; effort CC ~5 min.
B) Préchargement, adresse passive
`chat:file` passive : ouvrir ou lire un fichier ne compterait plus comme une utilisation.
C) Tel quel
`preload="metadata"` : session prolongée par les vidéos qui arrivent.
State: approved
Actual answer: A) Aucun préchargement — décision automatique de la revue, consigne de la session du lot L7 (22.12.2026 : JP injoignable, option recommandée prise et inscrite) ; à valider par JP au premier usage (D-515)
Accepted scope: `chat/_message.html` (`preload="none"`), CSS de la boîte dans `site.css` ; essais G5 (gabarit, page et rafraîchissement) et G6 (E2E : aucune demande de `chat:file` avant la lecture) ; spec FR-027 ; T039, T040, T043
History: none

### R4: Pouce : un échec ne ferme jamais la conversation
Finding: Architecture A3, INFORMATIONAL, confidence 9/10, `specs/012-groupes-discussion/spec.md:174`, `specs/012-groupes-discussion/plan.md:779`
Plan baseline: message retiré → 404 ; le script traite la réponse comme les autres demandes (`request()`)
Runtime evidence: `apps/subcontractors/scope.py:85`, `apps/subcontractors/scope.py:93` (tout 404 devient 403 pour un sous-traitant) ; `apps/chat/static/chat/chat.js:90`–`:91` (403 → `stop(GONE)`) ; D-071 (recouvrement de deux versions pendant une mise en ligne)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 échecs du pouce | 404, conversation fermée pour un sous-traitant (pending) | 200 « retiré », échec local au bouton | tel quel |
Question D5:
D5 — Pouce sur un message retiré entre-temps, et échecs. Project: Fildeau, lot L7. ELI10 : si l'auteur retire son message juste avant qu'un sous-traitant y mette un pouce, la réponse « introuvable » devient « interdit » pour lui, et le script ferme toute la conversation comme s'il avait quitté le groupe. Stakes : conversation fermée à tort ; même effet pendant une mise en ligne. Recommendation: A because un pouce ne doit jamais fermer la conversation, et le rafraîchissement suivant dit l'état réel. Note: options differ in kind, not coverage.
Header: Échecs du pouce
Options:
A) Réponse « retiré » et échec local (recommended)
200 `{"retracted": id}` pour un message retiré ; tout autre échec : « Le pouce n'a pas abouti : réessayez. », état d'avant ; 409 → lecture seule ; effort CC ~10 min.
B) Tel quel
404 (403 pour un sous-traitant), conversation fermée.
State: approved
Actual answer: A) Réponse « retiré » et échec local — décision automatique de la revue, consigne de la session du lot L7 (22.12.2026 : JP injoignable, option recommandée prise et inscrite) ; à valider par JP au premier usage (D-517)
Accepted scope: `set_thumbs_up` lève `Retracted`, la vue répond 200 `{"retracted": id}` ; `chat.js` traite le pouce hors de l'arrêt de `request()` ; essais G7 et G8 ; spec FR-028 ; contrat ; T041, T042, T043
History: none

### R7: Une seule règle des vidéos
Finding: Qualité du code Q2, INFORMATIONAL, confidence 8/10, `specs/012-groupes-discussion/plan.md:772` ; Q1 (extension du nom)
Plan baseline: aiguillage, message d'un type inconnu et plafond de 200 Mo recopiés dans `chat/files.py` ; `chat:file` en `require_GET`
Runtime evidence: `apps/documents/services.py:51` (`_V1_UNKNOWN`), `apps/documents/services.py:56` (`_check`), `apps/documents/services.py:104` (total), `apps/documents/files.py:49` (`MAX_TOTAL_SIZE`), `apps/core/uploads.py:154` (message de la V1), `apps/chat/views_conversation.py:259` (`require_GET`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R7 règle des vidéos | copie dans `chat` (pending) | `core.video` porte la règle | copie dans `chat` |
Question D8:
D8 — Où vit la règle des vidéos ? Project: Fildeau, lot L7. ELI10 : la spécification veut le même message pour une vidéo refusée dans « Documents » et dans un groupe ; deux copies du même texte et de la même règle finissent par diverger. Stakes : messages différents d'une rubrique à l'autre, plafond corrigé à un seul endroit. Recommendation: A because une règle, un texte et un essai. Note: options differ in kind, not coverage.
Header: Règle des vidéos
Options:
A) Règle dans le socle (recommended)
`core.video` : aiguillage, contrôle, message d'un type inconnu (erreur à code de `core.uploads.check_file`), plafond de l'envoi et son message, extension du nom ; `chat:file` en `require_safe` ; effort CC ~15 min.
B) Copie dans les groupes
`chat/files.py` reprend l'aiguillage et les textes de « Documents ».
State: approved
Actual answer: A) Règle dans le socle — décision automatique de la revue, consigne de la session du lot L7 (22.12.2026 : JP injoignable, option recommandée prise et inscrite) ; à valider par JP au premier usage (D-518)
Accepted scope: `apps/core/video.py`, `apps/core/uploads.py` (code d'erreur), `apps/documents/services.py`, `apps/chat/files.py`, `apps/chat/views_conversation.py` ; essais G1 à G4 ; T038, T039, T040
History: none

### R8: Noms du pouce visibles au téléphone
Finding: Qualité du code Q4, INFORMATIONAL, confidence 8/10, `specs/012-groupes-discussion/plan.md:781`, `specs/012-groupes-discussion/spec.md:228`
Plan baseline: noms en `title` et en texte caché ; sur son propre message, le nombre seul
Runtime evidence: aucun code encore ; au téléphone, un `title` ne s'affiche pas (aucun survol) ; look de 320 à 1440 px (T043)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R8 noms | `title` seulement (pending) | deux noms écrits sous la bulle, liste complète en `title` et en texte caché | tel quel |
Question D9:
D9 — Comment voir qui a mis un pouce ? Project: Fildeau, lot L7. ELI10 : au téléphone, on ne peut pas survoler : des noms cachés dans « title » ne se voient jamais, et l'auteur d'un message ne sait pas qui l'a approuvé. Stakes : la promesse de la spécification n'est pas tenue au téléphone, où travaillent les techniciens et les sous-traitants. Recommendation: A because les noms se lisent sans geste, même à 320 px. Note: options differ in kind, not coverage.
Header: Noms du pouce
Options:
A) Noms écrits (recommended)
Sous la bulle : icône, nombre, deux noms au plus, puis « et n autres » ; liste complète en `title` et en texte caché ; sur son propre message aussi, sans bouton ; effort CC ~10 min.
B) Tel quel
Noms au survol et pour les lecteurs d'écran seulement.
State: approved
Actual answer: A) Noms écrits — décision automatique de la revue, consigne de la session du lot L7 (22.12.2026 : JP injoignable, option recommandée prise et inscrite) ; à valider par JP au premier usage (D-517)
Accepted scope: `display.decorate`, `chat/_message.html`, `site.css`, `chat.js` (noms mis à jour) ; essai G11 (et E2E à 320 px) ; spec FR-029 ; T041, T042, T043
History: none

### R9: Un rafraîchissement plus ancien ne défait pas un appui
Finding: Qualité du code Q5, INFORMATIONAL, confidence 7/10, `specs/012-groupes-discussion/plan.md:782`
Plan baseline: chaque rafraîchissement remplace l'état affiché des pouces
Runtime evidence: `apps/chat/static/chat/chat.js:79` (`request`) ; rafraîchissement toutes les 15 s ; sur un réseau lent, une réponse partie avant l'appui peut arriver après lui
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R9 ordre des réponses | la dernière arrivée gagne (pending) | l'appui le plus récent gagne pour ce message | tel quel |
Question D10:
D10 — Rafraîchissement et appui croisés. Project: Fildeau, lot L7. ELI10 : je mets un pouce ; un rafraîchissement parti une seconde avant revient ensuite et l'éteint ; je crois que mon appui n'a pas marché, j'appuie encore, et le pouce est retiré. Stakes : état faux jusqu'à 15 s, appui qui défait ce qu'on voulait. Recommendation: A because l'appui est la source la plus récente. Note: options differ in kind, not coverage.
Header: Ordre des réponses
Options:
A) L'appui le plus récent gagne (recommended)
Le script numérote ses appuis et ignore les `thumbs` d'un rafraîchissement envoyé avant le dernier appui sur ce message ; effort CC ~5 min.
B) Tel quel
Le dernier rafraîchissement arrivé remplace l'état.
State: approved
Actual answer: A) L'appui le plus récent gagne — décision automatique de la revue, consigne de la session du lot L7 (22.12.2026 : JP injoignable, option recommandée prise et inscrite) ; à valider par JP au premier usage (D-517)
Accepted scope: `chat.js` ; essai G10 (E2E, réponse retardée) ; spec FR-029 ; contrat du rafraîchissement ; T042, T043
History: none

### R10: Tailles vérifiées avant l'envoi
Finding: Performance P2, INFORMATIONAL, confidence 7/10, `apps/chat/static/chat/chat.js:466`, `specs/012-groupes-discussion/plan.md:772`
Plan baseline: contrôles au serveur seulement ; une vidéo trop lourde part en entier avant le refus ; le bouton grisé seul pendant l'envoi
Runtime evidence: `apps/core/static/core/field.js:84` (« 4G lente » : 750 kbit/s montants), `apps/documents/files.py:39`, `apps/documents/files.py:49`, `deploy/caddy/Caddyfile:31` ; 50 Mo ≈ 9 min [estimated: 50 × 8 / 0,75 s]
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R10 tailles | serveur seul (pending) | page avant l'envoi et « Envoi en cours… », serveur inchangé | serveur seul |
Question D11:
D11 — Refuser une vidéo trop lourde avant de l'envoyer ? Project: Fildeau, lot L7. ELI10 : au chantier, une vidéo de 80 Mo met de longues minutes à partir, puis le serveur la refuse ; et rien ne dit que l'envoi est en cours. Stakes : minutes et données perdues, envois répétés. Recommendation: A because le refus vient avant l'envoi, avec le texte du serveur. Note: options differ in kind, not coverage.
Header: Contrôle avant l'envoi
Options:
A) Contrôle de la page (recommended)
Limites et messages rendus par le serveur dans le champ (attributs `data-`) ; refus avant l'envoi (vidéo de plus de 50 Mo, autre fichier de plus de 20 Mo, plus de 200 Mo en tout) ; « Envoi en cours… » jusqu'à la réponse ; le serveur garde tous ses contrôles ; effort CC ~15 min.
B) Serveur seul
Le fichier part en entier, le refus vient après.
State: approved
Actual answer: A) Contrôle de la page — décision automatique de la revue, consigne de la session du lot L7 (22.12.2026 : JP injoignable, option recommandée prise et inscrite) ; à valider par JP au premier usage (D-516)
Accepted scope: `apps/chat/forms.py`, gabarit de la conversation, `chat.js` ; essai G13 (E2E) ; spec FR-008 ; nouvelle tâche T045, E2E dans T043
History: none

Approval readiness: PASS — R1 à R10 vérifiés (décisions automatiques D2 à D11 du 22.12.2026, consigne de la session du lot ; R1, R2, R5 et R6 dans le plan de la spec 018) ; amendements sans question nécessaires à un contrat approuvé (A6, A7, Q1, Q3, P3) ou corrections de faits (Q6, Q7, Q8).

## Revue du 22.12.2026 : sorties

### NOT in scope
- Conversion, compression ou vignette des vidéos : gardées telles quelles (FR-027).
- Autres réactions que le pouce : non demandées (K5).
- Notification d'un pouce : écartée (FR-030).
- Lecture d'un MOV dans un navigateur du bureau qui ne sait pas le lire : le lien du nom reste (cas limite de la spec).
- Reprise d'un envoi coupé (envoi par morceaux) : hors du lot ; le contrôle avant l'envoi limite la perte (R10).

### What already exists
Voir le Step 0 (tableau des réutilisations). Une seule extraction de code commun : la règle des vidéos, déplacée dans le socle avec la lecture par plages, appelée par « Documents » et par les groupes (R7).

### Diagrams
```
Envoi (chat:send) avec une vidéo                     Lecture (chat:file, require_safe : GET et HEAD)
  page : tailles contrôlées avant l'envoi (R10)        lecteur preload="none" : rien avant l'appui (R3)
  « Envoi en cours… » jusqu'à la réponse               appui ─► GET Range ─► _file_of (droits ; retiré → 404)
  serveur : core.video (aiguillage, 50 Mo,             core.ranges.response : 200, 206, 416 ; HEAD sans corps
    structure), 200 Mo en tout, extension (R7, Q1)
Pouce (chat:thumbs_up)                               Rafraîchissement (chat:poll, passif)
  verrou du groupe ; archivé ─► 409 (lecture seule)    thumbs des messages non retirés (A6)
  retiré entre-temps ─► 200 {"retracted": id} (R4)     le script ignore un message dont l'appui
  le sien ─► 403 ; hors historique ─► 404 (403 s-t)      est plus récent que ce rafraîchissement (R9)
  mettre : point de sauvegarde ; retirer : suppression
  script : échec ─► « Le pouce n'a pas abouti »,
    conversation jamais fermée (R4)
```
Diagramme en commentaire dans le code : `apps/chat/services.py` (`set_thumbs_up` : verrou, message retiré, point de sauvegarde).

### Failure modes
| Chemin | Échec réaliste | Test | Traitement | Visible |
|---|---|---|---|---|
| Envoi | vidéo trop lourde au chantier | `tests/e2e/test_chat.py` (G13), `tests/chat/test_send.py` | refus avant l'envoi (R10), contrôles du serveur | message du serveur, texte gardé |
| Envoi | nom enregistré d'une vidéo | `tests/chat/test_files.py` (G1) | extension donnée par `core.video` (Q1) | sans objet (avant : erreur 500) |
| Conversation | vidéo arrivée sur un poste laissé ouvert | `tests/chat/test_poll.py` (G5), `tests/e2e/test_chat.py` (G6) | `preload="none"` (R3) | session non prolongée |
| Pouce | message retiré entre-temps (sous-traitant) | `tests/chat/test_thumbs.py` (G7) | 200 `retracted` (R4) | « Message retiré » |
| Pouce | réseau faible ou mise en ligne | `tests/e2e/test_chat.py` (G8) | échec local au bouton (R4) | « Le pouce n'a pas abouti : réessayez. » |
| Pouce | rafraîchissement retardé | `tests/e2e/test_chat.py` (G10) | l'appui le plus récent gagne (R9) | pouce gardé |
| Retour arrière | pouces d'un message retiré par l'ancienne version | `tests/chat/test_thumbs.py` (G9) | lectures des messages non retirés (A6) | rien |
| Lecture | MOV illisible au bureau | — (navigateur) | lien du nom | lecteur vide, lien |

Critical gaps: 2 dans le plan relu (A2 ici, A1 dans le plan de la spec 018 : sans essai, sans traitement, silencieux) ; fermés par R3 et R2, avec les essais G5, G6 et G14.

### Worktree parallelization strategy

| Étape | Modules touchés | Dépend de |
|---|---|---|
| Rang 19 : vidéos (T038 à T040, T045) | `apps/core`, `apps/documents`, `apps/chat` (fichiers, vue, gabarits, `chat.js`) | — |
| Rang 19 : pouce (T041, T042) | `apps/chat` (modèles, services, affichage, vues, `chat.js`) | migration `chat.0002` |
| Rang 14 : groupe de l'entreprise (T067 à T070) | `apps/subcontractors`, `apps/chat/services.py` | migration `chat.0002` |

Lane A : rang 19 (vidéos puis pouce). Lane B : rang 14. Conflits : `apps/chat/services.py` et la seule migration `chat.0002` (types des fichiers, `archived_by`, `ThumbsUp`) touchés par les deux. Ordre : une seule session écrit pour le lot ; A puis B, ou B après la migration de A.

## Implementation Tasks (22.12.2026)
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports par défaut (fonctionnalité ~30x, tests ~50x, architecture ~5x). Rang 19 ici (T1 à T7) ; rang 14 (T8 à T12) : plan de la spec 018.

- [ ] **T1 (P1, human: ~2h / CC: ~10min)** — chat (vidéo) — Lecteur sans préchargement dans une boîte fixe, `chat:file` en `require_safe`
  - Surfaced by: Architecture A2 (R3), Performance P1
  - Files: `apps/chat/templates/chat/_message.html`, `apps/core/static/core/site.css`, `apps/chat/views_conversation.py`, `tests/chat/test_poll.py`, `tests/e2e/test_chat.py`
  - Verify: `pytest tests/chat/test_poll.py tests/chat/test_files.py -q` puis l'E2E G6
- [ ] **T2 (P1, human: ~3h / CC: ~15min)** — chat (pouce) — Réponse « retiré », échec local au bouton, 409 en lecture seule
  - Surfaced by: Architecture A3 (R4)
  - Files: `apps/chat/services.py`, `apps/chat/views_conversation.py`, `apps/chat/static/chat/chat.js`, `tests/chat/test_thumbs.py`, `tests/e2e/test_chat.py`
  - Verify: `pytest tests/chat/test_thumbs.py -q` puis l'E2E G8
- [ ] **T3 (P1, human: ~4h / CC: ~20min)** — core (vidéo) — Une seule règle des vidéos dans `core.video`, extension du nom, `HEAD`
  - Surfaced by: Qualité du code Q1, Q2 (R7)
  - Files: `apps/core/video.py`, `apps/core/uploads.py`, `apps/documents/services.py`, `apps/chat/files.py`, `apps/chat/views_conversation.py`, `tests/core/test_video.py`, `tests/chat/test_files.py`, `tests/chat/test_send.py`
  - Verify: `pytest tests/core tests/documents tests/chat -q`
- [ ] **T4 (P2, human: ~2h / CC: ~10min)** — chat (pouce) — Noms écrits sous la bulle, sur son propre message aussi
  - Surfaced by: Qualité du code Q4 (R8)
  - Files: `apps/chat/display.py`, `apps/chat/templates/chat/_message.html`, `apps/core/static/core/site.css`, `apps/chat/static/chat/chat.js`, `tests/chat/test_thumbs.py`
  - Verify: `pytest tests/chat/test_thumbs.py -q` puis l'E2E à 320 px
- [ ] **T5 (P2, human: ~1h / CC: ~5min)** — chat (script) — Un rafraîchissement plus ancien qu'un appui ne change pas ce message
  - Surfaced by: Qualité du code Q5 (R9)
  - Files: `apps/chat/static/chat/chat.js`, `tests/e2e/test_chat.py`
  - Verify: l'E2E G10 (réponse du rafraîchissement retardée)
- [ ] **T6 (P2, human: ~3h / CC: ~15min)** — chat (envoi) — Tailles contrôlées avant l'envoi, « Envoi en cours… »
  - Surfaced by: Performance P2 (R10)
  - Files: `apps/chat/forms.py`, gabarit de la conversation, `apps/chat/static/chat/chat.js`, `tests/e2e/test_chat.py`
  - Verify: l'E2E G13 (vidéo de 60 Mo refusée, rien n'est envoyé)
- [ ] **T7 (P2, human: ~1h / CC: ~5min)** — chat (pouce) — Pouces des messages retirés ignorés, `_fill` avec des pouces
  - Surfaced by: Architecture A6, Performance P3
  - Files: `apps/chat/display.py`, `apps/chat/views_conversation.py`, `tests/chat/test_thumbs.py`, `tests/chat/test_performance.py`
  - Verify: `pytest tests/chat/test_thumbs.py tests/chat/test_performance.py -q`

Ces tâches sont reprises dans `tasks.md` (Spec Kit possède la liste ; ce tableau en donne l'origine) : T1 → T039, T040, T043 ; T2 → T041, T042, T043 ; T3 → T038, T039, T040 ; T4 → T041, T042, T043 ; T5 → T042, T043 ; T6 → T045, T043 ; T7 → T041, T042. Liste JSONL des tâches pour `/autoplan` : not persisted (la consigne de la session du lot ne permet d'écrire que les documents nommés).

### Unresolved decisions
Aucune : chaque question de cette revue a une réponse (décisions automatiques de la revue sur consigne de la session du lot, à valider par JP au premier usage).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 7 issues found (rangs 14 et 19 ; A2, A3 et A6 ici)
- Code Quality Review: 8 issues found (Q1, Q2, Q4, Q5, Q7 et Q8 ici)
- Test Review: diagram produced, 18 gaps identified (G1 à G13 ici)
- Performance Review: 3 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de `TODOS.md` ; aucune suite nouvelle)
- Failure modes: 2 critical gaps flagged (fermés par R2 et R3)
- Unresolved decisions: 0 in this review
- Outside voice: skipped (forbidden by the calling session) ; outside coverage none
- Parallelization: 2 lanes, 0 parallel / 2 sequential
- Lake Score: 0/0 = answers picking a 10/10 option / answers scored for Completeness (options différentes par nature, aucune notée en complétude)

Suppressed findings: `apps/core/static/core/field.js:123` — une vidéo sans type serait d'abord lue comme une photo (confidence 4/10 ; résultat juste, seulement du temps et de la mémoire au téléphone) : correction de la prémisse P3 dans le complément ci-dessus.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex / native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 2 | skipped (22.12.2026, forbidden by the calling session) ; unavailable (19.12.2026, native fallback gave no complete report within five minutes) | 0 findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 2 | ISSUES OPEN | 36 issues, 2 critical gaps (22.12.2026, ranks 14 and 19, both closed in the plan by R2 and R3) ; 55 issues, 0 critical gaps (19.12.2026) |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** 22.12.2026 — outside voice and codex skipped on the calling session's instruction; no outside findings and no outside coverage claimed. 19.12.2026 — codex, plan-review phase — not installed (unavailable); native Claude subagent fallback launched in the background and stopped when the five-minute timer finished first, without a complete report; no outside findings and no outside coverage claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (22.12.2026: 36 findings for ranks 14 and 19, 2 critical gaps closed in the plan by R2 and R3, decisions R1 to R10 taken by auto-decision of the reviewer on the lot session's instruction, to be validated by JP at first use (D-514 to D-519); 19.12.2026: 55 findings mapped to tasks T1–T11) — eng review required

NO UNRESOLVED DECISIONS
