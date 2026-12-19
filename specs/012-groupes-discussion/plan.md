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

**Constraints**: CSP inchangée (`script-src 'self'`, aucun style en ligne, `img-src 'self' data:`) ; texte vers les appareils : « Nouveau message » ou « Ajout à un groupe » seulement (FR-015) ; aucun texte de message au journal ; migrations compatibles (D-071) ; frontières des couches vérifiées (`tests/test_boundaries.py`) ; ne pas toucher aux écrans d'urgence de F2 ni à « Envoyer en urgence » (look-C en cours) ; français simple ; nouvelles règles de style dans une section à part de `site.css` (classes `chat-`).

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

`chat` se place au-dessus d'`interventions` (il reprend la chaîne des photos) et sous `notifications` : il lit `core`, `accounts` et `interventions` ; il n'importe ni `staff`, ni `exports`, ni `intake`, ni `notifications` ; aucune app du dessous ne l'importe (`tests/test_boundaries.py`, nouvelles entrées). `notifications` peut lire `chat` (modèles, appartenance).

- `apps/chat/notify.py` (nouveau, sans dépendance) : `register(event, fn)` et trois appels, faits **dans la transaction** de l'enregistrement (un auditeur qui lève fait échouer l'envoi : pas de message sans sa notification, comme le planning de F2) :
  - `message_posted(message, recipients, actor)` : `recipients` = membres à prévenir, déjà triés par `chat` (comptes actifs, ni l'auteur, ni les notifications coupées, ni les présents ; research.md R3) ;
  - `member_added(group, user, actor)` ;
  - `group_read(group, user)` : la personne a lu toute la conversation (ouverture, rafraîchissement).
- `NotificationsConfig.ready()` inscrit `apps/notifications/chat.py` (nouveau) ; sans auditeur, `chat` marche seul (ses tests le vérifient).
- Liens par nom de route seulement : `core/templates/base.html` (menu), `core/sections.py` (tuile, rubrique) et `interventions/templates/interventions/_home_quick.html` (pastille de la tuile) nomment `chat:groups` ; liste fermée `CHAT_LINKS` vérifiée comme `STAFF_LINKS`.

### Modèle (data-model.md)

`Group` (nom, auteur, création, archivage, heure du dernier message), `Membership` (groupe, compte, ajouté par et quand, notifications coupées, dernier message lu, présence), `Message` (groupe, auteur, heure, texte, jeton d'envoi, retrait ; ou ligne d'information avec son événement et la personne concernée), `MessageFile` (message, fichier, nom d'origine, type, taille, empreinte). Index `(group, id)` : chaque lecture d'une conversation est une plage d'identifiants dans un groupe.

### Envoyer un message (`apps/chat/services.py`, D-234)

`post(group, *, author, text, files, token)` :

1. Contrôles avant toute écriture : membre, groupe actif, texte de 2 000 caractères au plus (espaces seuls = vide), 10 fichiers au plus, au moins un texte ou un fichier ; chaque fichier contrôlé comme une pièce jointe de la V1 (`check_file`, 20 Mo, PDF ou image reconnue sur le contenu, extension cohérente, conseil pour le HEIC) ; une photo est ensuite réduite par `interventions.photos.reduce` (tournée, 2048 px, JPEG sans métadonnées, tour de décodage partagé) **avant** le verrou du groupe.
2. Jeton d'envoi (uuid de la page) : un message de cet auteur avec ce jeton existe déjà → il est rendu tel quel, rien n'est créé (nouvel essai sur un réseau faible, comme le jeton du terrain).
3. Fichiers écrits sous un nom généré (`save_upload`) ; puis, dans la transaction : verrou de la ligne du groupe (`select_for_update`), contrôle « actif » relu, création du message et de ses fichiers, `last_message_at`, auteur marqué comme ayant lu jusqu'à son message, choix des destinataires, `notify.message_posted`. Un échec efface les fichiers déjà écrits (comme `attachments.add_all`).
4. Le verrou du groupe sérialise les écritures d'un groupe : les identifiants d'un groupe sont validés dans leur ordre, si bien que « les messages après n » n'oublie jamais un message validé plus tard avec un identifiant plus petit (research.md R2). Les lignes d'information et le retrait prennent le même verrou.

Journal (`core.audit.record`) : création, renommage, ajout et retrait de membre, archivage, réactivation, retrait d'un message (`chat.*`), avec le groupe et la personne concernée ; jamais le texte d'un message ni le nom d'un fichier (FR-022). L'envoi d'un message n'est pas journalisé (il est lui-même la trace).

### Conversation et rafraîchissement (`chat.js`, D-236)

- Page : les 50 derniers messages (`Message` + auteur en une lecture, fichiers en une lecture), séparateurs de jour, ses messages à droite ; « Messages précédents » charge les 50 d'avant (`?avant=<id>`, en script ou en page sans script). À l'ouverture : tout est lu (`last_read_id` = dernier message, ligne de la cloche lue par `group_read`), présence notée.
- Rafraîchissement : toutes les 15 s **seulement si la page est visible**, aussitôt au retour sur l'onglet ; `fetch(…, {redirect: "manual"})` vers `chat:poll` (`?apres=<dernier id affiché>&depuis=<plus ancien id affiché>&actif=0|1`) ; réponse JSON : HTML des nouveaux messages (rendu par le même gabarit, échappé par le serveur), dernier identifiant, identifiants des messages retirés depuis le plus ancien affiché, état « on peut écrire » et texte d'avis. Le script insère le HTML par un élément `<template>` et ignore un message déjà présent (aucun doublon, même avec un envoi en cours) ; il ne touche jamais la zone d'écriture.
- La vue est passive (`accounts.sessions.passive_view`) : ni elle ni le rappel de la double authentification ne prolongent la session (R17 de F2). Redirection (session terminée) : le rafraîchissement s'arrête et la page propose de se reconnecter ; 403 : « Vous ne faites plus partie de ce groupe », zone d'écriture fermée ; erreur réseau : nouvel essai au tour suivant, avis après trois échecs.
- Envoi : le script poste le formulaire (`FormData`, fichiers déjà préparés par `field.js`) avec l'en-tête `Accept: application/json` ; succès → messages insérés, champ vidé, nouveau jeton ; refus → messages d'erreur du serveur, texte et fichiers gardés ; réseau → « Votre message est gardé : réessayez » (même jeton : rien n'est créé deux fois). Sans script : formulaire classique, redirection vers la conversation.
- Retrait : menu « ⋯ » du message (`<details>`), confirmation, `POST` ; le message devient « Message retiré » chez tous au rafraîchissement suivant.

### Présence (D-236, research.md R3)

`Membership.present_until` = maintenant + 30 s à l'ouverture de la page et à chaque rafraîchissement marqué `actif=1` (une interaction avec la page dans les 2 dernières minutes : touche, clic, toucher, défilement) ; vidé quand la page est cachée (`navigator.sendBeacon` vers `chat:away`, jeton CSRF dans le corps). Un membre présent ne reçoit pas de notification pour ce groupe ; le rafraîchissement lui montre le message et le marque lu.

### Non-lus (D-237)

- `Membership.last_read_id` : à l'ajout, le dernier message du groupe (l'historique est visible mais pas « non lu », FR-002b) ; à l'ouverture et au rafraîchissement, le dernier message montré ; à l'envoi, le sien.
- Non-lus d'un groupe : messages d'identifiant plus grand, ni à soi, ni lignes d'information, ni retirés. Une requête groupée pour la liste ; une requête de comptage (groupes actifs) pour la pastille du menu et de la tuile, par le processeur de contexte paresseux `chat.context_processors.shell` (`nav_chat`, compte connecté seulement), affichée « 99+ » au-delà de 99.

### Notifications (D-235, `apps/notifications/chat.py`)

- Deux types : `chat_message` (« Nouveau message », « n nouveaux messages ») et `chat_added` (« Ajout à un groupe ») ; cible `TO_CHAT` : la conversation si la personne en est encore membre, sinon rien (FR-014) ; le nom du groupe s'affiche dans la liste de la cloche seulement pour un membre, lu à l'affichage comme l'objet d'une intervention.
- `services.notify_chat_message(group, recipients, actor)` (seul créateur, D-216) : pour chaque destinataire, la ligne non lue de ce groupe est reprise (`count` + 1, texte « n nouveaux messages », heure remise à maintenant : elle remonte en haut) ou créée ; une contrainte unique partielle (un seul `chat_message` non lu par personne et par groupe) le garantit, le verrou du groupe sérialisant déjà les envois. Puis `push.start` après la validation, pour chaque ligne reprise ou créée.
- Appareil : `payload_for` envoie « Nouveau message », l'adresse `/notifications/<id>/` et une étiquette propre à chaque message (`fildeau-<id>-<count>`) : chaque message alerte, sur tous les navigateurs (une étiquette répétée remplacerait la notification sans alerte, et `renotify`, expérimental, n'est pas pris en charge partout : research.md R4). Le service worker ne change pas.
- `group_read` marque lue la ligne `chat_message` non lue de ce groupe pour cette personne.
- Robustesse : `KINDS.get` avec un type de repli (« Notification », sans lien) partout où un type est lu, pour qu'une version future ne casse plus la liste après un retour arrière (research.md R8).

### Droits (FR-020, SC-002)

- `apps/chat/access.py` : `membership_or_403(user, group_id)` (404 si le groupe n'existe pas, 403 si la personne n'en est pas membre, Direction comprise), `can_manage(user, group)` (membre du bureau du groupe, ou Direction) ; utilisés par chaque vue, jamais un masquage de l'interface seul.
- Création : `office` ; « Tous les groupes », « M'ajouter », archivage et réactivation : `direction` ; le reste : `authenticated` puis appartenance ou `can_manage` contrôlés dans la vue. Un technicien ne crée ni ne gère aucun groupe (403).
- Fichier et vignette : appartenance au groupe du message ; fichier retiré : 404 ; `FileResponse` avec le type reconnu à l'envoi, `nosniff`, `no-store`, nom d'origine assaini.

### Écrans (style des maquettes : listes de s1-16, téléphone C2)

- Liste « Groupes de discussion » : rangées comme la liste des employés (s1-16) au bureau, cartes au téléphone (C2) ; pastille ronde aux initiales du groupe, nom, aperçu du dernier message, heure, pastille rouge des non-lus, cloche barrée si coupé ; « Nouveau groupe » (bureau) ; « Tous les groupes » (Direction) ; « Groupes archivés » repliés.
- Conversation : en-tête (retour, nom, membres, notifications coupées ou non, gérer, archiver), bulles (les siennes à droite), vignettes des photos (ouvertes en grand au toucher), PDF avec nom et taille, séparateurs de jour, « Messages précédents », zone d'écriture collée en bas (texte, « Joindre », « Envoyer »).
- Pastille rouge du menu (`nav-badge`, comme « Bons régie / Demandes » de s1-13 et s1-16) et de la tuile de l'accueil du téléphone (`quick-badge`, D-119).
- Section « Groupes de discussion (F10) » à la fin de `site.css`, classes `chat-` ; aucune règle partagée du look modifiée.

### Rubrique « Bientôt »

`discussions` sort de `SOON` et de `FOR_EVERYONE` ; l'adresse `/discussions/` est gardée (D-144 : « son lot remplace la vue, pas le lien ») ; `section_of` marque la rubrique `discussions` pour toutes les routes `chat:`.

### Conservation (D-238)

Rien n'est effacé automatiquement : messages et fichiers restent tant que le groupe existe, archivé ou non ; aucun crochet de purge dans ce lot ; durée et suppression d'un groupe à décider avec le client.

## Project Structure

### Documentation (this feature)

```text
specs/012-groupes-discussion/
├── spec.md
├── plan.md              # ce fichier
├── research.md          # R1 à R8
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
├── access.py                # appartenance (404/403), droits de gestion
├── services.py              # créer, renommer, membres, envoyer, retirer, archiver, lire
├── files.py                 # contrôle, réduction, écriture et effacement des fichiers
├── unread.py                # non-lus par groupe, total du menu
├── presence.py              # présence sur la conversation ouverte
├── text.py                  # liens dans le texte (échappé, http(s) seulement)
├── notify.py                # point d'appel (D-231)
├── context_processors.py    # nav_chat (pastille du menu et de la tuile)
├── forms.py
├── urls.py
├── views.py                 # liste, tous, création, membres, archivage
├── views_conversation.py    # conversation, rafraîchissement, précédents, envoi, présence, retrait, fichiers
├── migrations/0001_initial.py
├── static/chat/chat.js
└── templates/chat/          # list.html, all.html, create.html, conversation.html,
                             # _messages.html, _message.html, members.html
apps/notifications/
├── models.py                # Kind.CHAT_MESSAGE, Kind.CHAT_ADDED, TO_CHAT, chat_group, count, contrainte
├── services.py              # notify(chat_group=…), notify_chat_message, mark_chat_read, link, rows
├── chat.py                  # auditeurs inscrits dans chat.notify
├── push.py                  # étiquette propre à chaque message regroupé
├── apps.py                  # inscription
└── migrations/0002_chat.py
apps/core/sections.py, apps/core/templates/base.html, apps/core/static/core/site.css,
apps/interventions/templates/interventions/_home_quick.html, config/settings.py, config/urls.py
tests/chat/                  # test_models, test_services, test_access, test_views, test_poll,
                             # test_unread, test_presence, test_text, test_files, test_performance
tests/notifications/test_chat.py, tests/e2e/test_chat.py, tests/test_boundaries.py
```

**Structure Decision**: une app Django de plus, comme `staff`, `intake` et `notifications` ; les vues de la conversation dans leur propre module (comme `views_urgent.py` de F2) ; aucun changement des écrans d'urgence.

## Rollout

- Migration `chat.0001` (tables nouvelles) et `notifications.0002` (lien facultatif, nombre avec `db_default` = 1, choix élargis, contrainte des types refaite et contrainte unique partielle sur des lignes que seule la nouvelle version écrit) : compatibles avec la version en service (D-071), vérifiées par `tests/test_migration_safety.py` et par la répétition du déploiement.
- Fusion et mise en ligne automatiques (D-078) ; rien à faire sur le serveur ; les groupes marchent dès la mise en ligne.
- Retour arrière vers une version d'avant F10 : les tables restent (aucune donnée perdue) ; la liste des notifications de la version F2 ne connaît pas les deux types nouveaux et échoue pour qui en a reçu, jusqu'à la remise en ligne d'une version F10 ou plus récente (research.md R8, runbook).

## Complexity Tracking

| Choix | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Présence (30 s, vidée à la sortie) | Sans elle, le téléphone sonne à chaque message pendant qu'on lit la conversation | Toujours notifier : bruit continu pendant une discussion |
| Verrou de la ligne du groupe à chaque écriture | Ordre des identifiants = ordre de validation : le rafraîchissement par « après n » ne perd aucun message | Horodatage ou séquence par groupe : plus de code, même verrou au fond |
| Ligne de cloche reprise par groupe | Une conversation animée ne noie pas la cloche (D-235) | Une ligne par message : cloche illisible |
