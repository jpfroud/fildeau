# Tasks: Groupes de discussion

**Input**: Design documents from `specs/012-groupes-discussion/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/routes.md, quickstart.md, checklists/

**Tests**: obligatoires (constitution, principe IV) : chaque règle a son test, y compris négatif ; pour les droits, la concurrence, les non-lus, les notifications, les fichiers et le texte, les tests s'écrivent avant le code.

**Organization**: tâches groupées par story ; l'app `chat` se place sous `notifications` (point d'appel `apps/chat/notify.py`). Ne pas toucher aux écrans d'urgence de F2 ni à « Envoyer en urgence » (look-C en cours). Les numéros R1 à R9 renvoient à research.md ; la notification d'un bon reçu (D-239) part dans une PR à part, hors de cette liste.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance)
- **[Story]** : US1 à US5 de la spec

## Phase 1: Setup

- [ ] T001 Relire les points d'appui : `apps/notifications/{models,services,push,apps,views,context_processors}.py`, `apps/staff/notify.py`, `apps/interventions/{photos,attachments,views_attachments,colors}.py`, `apps/core/{uploads,sections,urls_soon,policies,audit}.py`, `apps/accounts/sessions.py`, `apps/core/static/core/field.js`, `apps/core/templates/base.html`, `apps/interventions/templates/interventions/_home_quick.html`, `tests/test_boundaries.py`, `tests/test_access_inventory.py`, `tests/test_data_intact.py`, `tests/factories.py`
- [ ] T002 App `chat` (`apps/chat/__init__.py`, `apps/chat/apps.py`) ajoutée à `INSTALLED_APPS` (`config/settings.py`) et à `config/urls.py` (avant `apps.core.urls_soon`) ; `tests/test_boundaries.py` : `chat` sous `notifications` et au-dessus d'`interventions` (FORBIDDEN de `chat` : `apps.staff`, `apps.exports`, `apps.intake`, `apps.notifications` ; `apps.chat` interdit à `core`, `accounts`, `directory`, `interventions`, `staff`, `exports`, `intake`), liste fermée `CHAT_LINKS` (`core/sections.py`, `core/templates/base.html`, `interventions/templates/interventions/_home_quick.html`)

## Phase 2: Foundational (bloque toutes les stories)

- [ ] T003 Modèles `apps/chat/models.py` et migration `apps/chat/migrations/0001_initial.py` : data-model.md Group.name, Group.created_by, Group.created_at, Group.last_message_at, Group.archived_at, Group.archived_by ; Membership.group, Membership.user, Membership.added_by, Membership.added_at, Membership.muted, Membership.last_read_id, Membership.present_until ; Message.group, Message.author, Message.kind, Message.event, Message.subject, Message.text, Message.token, Message.created_at, Message.retracted_at ; MessageFile.message, MessageFile.file, MessageFile.original_name, MessageFile.content_type, MessageFile.size, MessageFile.sha256, MessageFile.position (contraintes et index du data-model) ; `tests/chat/test_models.py` (chaque contrainte refuse la ligne fautive) ; `tests/test_migration_safety.py` vert
- [ ] T004 [P] Fabriques `GroupFactory`, `MembershipFactory`, `MessageFactory`, `MessageFileFactory` dans `tests/factories.py` (noms fictifs) ; `tests/chat/__init__.py`, `tests/chat/conftest.py`
- [ ] T005 [P] Point d'appel `apps/chat/notify.py` (`register(event, fn)` une seule fois par auditeur ; `message_posted`, `member_added`, `group_read` appelés dans la transaction, erreurs propagées ; research.md R9) ; `tests/chat/test_notify.py` (ordre d'appel, double inscription ignorée, erreur d'un auditeur qui annule l'écriture)
- [ ] T006 [P] Droits `apps/chat/access.py` (`membership_or_403` : 404 groupe inconnu, 403 non-membre, Direction comprise ; `can_manage` : membre du bureau du groupe ou Direction) ; `tests/chat/test_access.py` (unitaires)
- [ ] T007 [P] Liens `apps/chat/text.py` (`linkify` : texte échappé, `http(s)://` et `www.` seulement, ponctuation finale rendue au texte, `rel="noopener noreferrer"`, `target="_blank"` ; research.md R6) ; `tests/chat/test_text.py` (balises, attributs, guillemets, `javascript:`, `data:`, adresses piégées, retours à la ligne ; TM-037)
- [ ] T008 [P] Fichiers `apps/chat/files.py` : contrôle par `apps/core/uploads.check_file` (20 Mo, PDF ou image, conseil pour le HEIC), photos réduites par `apps/interventions/photos.reduce`, écriture sous `discussions/` (`generated_name`, `save_upload`), effacement des fichiers déjà écrits en cas d'échec et après la validation d'un retrait (data-model.md MessageFile.file, MessageFile.original_name, MessageFile.content_type, MessageFile.size, MessageFile.sha256, MessageFile.position ; research.md R5) ; `tests/chat/test_files.py` (PDF gardé, JPEG avec position GPS → sans métadonnées, PNG → JPEG, polyglotte, extension trompeuse, HEIC, 21 Mo, 11 fichiers ; TM-036)
- [ ] T009 Non-lus `apps/chat/unread.py` (par groupe pour une liste de groupes en une requête ; total des groupes actifs en une requête ; data-model.md Membership.last_read_id) ; `tests/chat/test_unread.py` (ses messages, lignes d'information, messages retirés, groupes archivés et historique d'avant l'arrivée exclus)

## Phase 3: User Story 1 - Créer un groupe et choisir ses membres (P1)

**Goal**: le bureau crée et gère des groupes ; seuls les membres y entrent.

**Independent Test**: un compte du bureau fictif crée « Secrétariat » avec deux techniciens ; un troisième technicien reçoit 403 sur chaque adresse du groupe.

- [ ] T010 [US1] Tests d'abord `tests/chat/test_views_groups.py` : création (bureau ; technicien 403 ; nom vide, 61 caractères, déjà pris sans tenir compte des majuscules ; auteur membre) ; membres (non-membre 403 ; Direction non membre : page visible et changements permis ; technicien membre : page visible, changements 403 ; groupe inconnu 404 ; compte désactivé marqué « compte désactivé » ; le dernier membre du bureau peut partir, « a quitté le groupe ») ; « Tous les groupes » (Direction seule, jamais un texte de message) ; « M'ajouter » (« a rejoint le groupe ») ; lignes d'information et journal sans contenu. Dans `tests/chat/test_access.py`, un test paramétré parcourt **chaque** route `chat:` qui prend un groupe, un message ou un fichier (GET et POST) : non-membre, Direction non membre (hors `chat:members` en lecture et `chat:join`) et membre retiré → 403 ; identifiant inconnu → 404 ; anonyme → connexion (SC-002, FR-020)
- [ ] T011 [US1] Services de `apps/chat/services.py` : `create_group`, `rename`, `add_members`, `remove_member`, `join` (verrou de la ligne du groupe, lignes d'information, nouveau membre lu jusqu'au dernier message, `notify.member_added`, journal `chat.*` ; data-model.md Group.name, Membership.added_by, Membership.last_read_id, Message.event, Message.subject) ; `tests/chat/test_services.py`
- [ ] T012 [US1] Formulaires `apps/chat/forms.py` (nom ; membres parmi les comptes actifs, par rôle) ; vues `apps/chat/views.py` (`groups`, `all_groups`, `create`, `members`, `join`, politiques déclarées ; contracts/routes.md §Groupes) ; `apps/chat/urls.py` ; aperçu de la liste (FR-006) : début du dernier message ou de la dernière ligne d'information, sinon « Photo », « Document » ou « Message retiré », avec son heure, lu en une requête pour tous les groupes
- [ ] T013 [US1] Gabarits `apps/chat/templates/chat/{list,all,create,members}.html` (français simple, aucun script ni style en ligne)

## Phase 4: User Story 2 - Écrire et lire dans un groupe (P1)

**Goal**: les membres écrivent (texte, photos, PDF) et lisent une conversation qui se met à jour seule.

**Independent Test**: deux navigateurs fictifs sur le même groupe ; un texte puis une photo de l'un apparaissent chez l'autre en 20 s au plus.

- [ ] T014 [US2] Tests d'abord `tests/chat/test_send.py` : texte ; 2 000 caractères (2 001 refusés) ; espaces seuls et message vide refusés ; 10 fichiers (11 refusés) ; fichier refusé → rien d'écrit, texte rendu ; jeton déjà vu → même message, rien de créé ; groupe archivé → 409 ; non-membre → 403 ; réponse JSON et redirection sans script
- [ ] T015 [US2] Tests d'abord `tests/chat/test_poll.py` (requête passive : session et cookie inchangés ; `apres`, `depuis`, retraits, `writable` ; messages rendus marqués lus et ligne de cloche lue (FR-019) ; membre retiré → 403 ; anonyme → redirection ; `no-store`) et `tests/chat/test_concurrency.py` (deux envois simultanés dans le même groupe en vraies transactions : identifiants dans l'ordre de validation, rafraîchissement sans oubli ; research.md R2)
- [ ] T016 [US2] Tests d'abord `tests/chat/test_conversation.py` (ouverture → tout marqué lu et présence notée (FR-019) ; 50 derniers ; précédents par 50 par `?avant=` et `chat:older` ; séparateurs de jour ; ses messages à droite ; fichier servi au membre seulement, `nosniff`, `no-store`, type enregistré ; 404 si retiré ou absent ; vignettes) et `tests/chat/test_performance.py` (1 000 messages avec fichiers : nombre de lectures fixe, page en moins d'une seconde ; SC-003)
- [ ] T017 [US2] Service `post` de `apps/chat/services.py` (contrôles avant toute écriture, photos réduites avant le verrou, jeton, verrou du groupe, heure du dernier message, auteur lu jusqu'à son message, destinataires : actifs, ni l'auteur, ni coupés, ni présents ; `notify.message_posted` ; data-model.md Message.text, Message.token, Group.last_message_at, Membership.muted, Membership.present_until)
- [ ] T018 [US2] Présence `apps/chat/presence.py` (30 s, `actif=1`, vidée par `away` ; data-model.md Membership.present_until ; research.md R3) ; `tests/chat/test_presence.py`
- [ ] T019 [US2] Vues `apps/chat/views_conversation.py` : `conversation`, `poll` et `away` (passives), `older`, `send` (JSON ou redirection), `file`, `thumb` (contracts/routes.md §Conversation et §Fichiers)
- [ ] T020 [US2] Gabarits `apps/chat/templates/chat/{conversation,_messages,_message}.html` (bulles, initiales, séparateurs, vignettes, PDF avec nom et taille, zone d'écriture avec `data-reduce`)
- [ ] T021 [US2] Script `apps/chat/static/chat/chat.js` (envoi par `fetch` avec `Accept: application/json` ; rafraîchissement toutes les 15 s si la page est visible et aussitôt au retour ; `redirect: "manual"` ; insertion par `<template>` sans doublon ; retraits ; avis ; présence `actif` ; `sendBeacon` à la sortie ; « Messages précédents » ; Entrée envoie au pointeur fin) ; garde « pas une image → fichier tel quel » au début de la préparation de `apps/core/static/core/field.js`

## Phase 5: User Story 3 - Être prévenu de chaque message (P1)

**Goal**: chaque autre membre est prévenu (cloche, appareil) ; les non-lus se voient au menu, sur la tuile et sur chaque groupe.

**Independent Test**: un message dans un groupe de trois crée une notification pour chacun des deux autres et met « 1 » sur leur menu ; un membre aux notifications coupées voit « 1 » sans notification.

- [ ] T022 [US3] Tests d'abord `tests/notifications/test_chat.py` : une ligne par groupe (« Nouveau message », « 3 nouveaux messages », heure remise à maintenant, une seule non lue par personne et par groupe) ; auteur, notifications coupées, présents et comptes désactivés exclus ; groupe d'un seul membre ; un envoi à l'appareil par message (« Nouveau message », étiquette différente à chaque message, ni nom de groupe ni texte : SC-007) ; ouverture → conversation si membre, sinon ni lien ni nom ; « Ajout à un groupe » ; conversation lue → ligne lue ; type inconnu → repli sans erreur (research.md R8)
- [ ] T023 [US3] `apps/notifications/models.py` : `Kind.CHAT_MESSAGE`, `Kind.CHAT_ADDED`, `TO_CHAT`, data-model.md Notification.chat_group et Notification.count, contrainte des types refaite, contrainte unique partielle ; migration `apps/notifications/migrations/0002_chat.py` (dépend de `chat.0001`) ; ligne `Notification` fictive dans `tests/test_data_intact.py`
- [ ] T024 [US3] `apps/notifications/services.py` (`notify(..., chat_group=)`, `notify_chat_message`, `mark_chat_read`, `link` et `rows` pour `TO_CHAT`, `KINDS.get` avec repli) ; `apps/notifications/push.py` (étiquette `fildeau-<id>-<count>`) ; `apps/notifications/chat.py` (auditeurs) inscrit dans `apps/notifications/apps.py`
- [ ] T025 [US3] Pastilles : `apps/chat/context_processors.py` (`nav_chat`, paresseux, compte connecté seulement) dans `config/settings.py` ; `nav-badge` aux deux menus de `apps/core/templates/base.html` ; `quick-badge` sur la tuile de `apps/interventions/templates/interventions/_home_quick.html` ; pastilles de la liste ; `apps/core/sections.py` (`discussions` sort de `SOON` et de `FOR_EVERYONE`, tuile vers `chat:groups`, routes `chat:` → rubrique `discussions`) ; `tests/chat/test_badges.py` (SC-005 : bon nombre après envoi, lecture, notifications coupées, retrait de membre, archivage ; « 99+ » ; aucune pastille à zéro ; anonyme sans requête) ; `tests/core/test_coming_soon.py`, `tests/core/test_shell.py` et `tests/interventions/test_home_phone.py` mis à jour
- [ ] T026 [US3] Notifications coupées : vue `mute` (`apps/chat/views_conversation.py`), bouton de l'en-tête de la conversation, cloche barrée dans la liste ; tests (pour soi seul ; les non-lus comptent encore)

## Phase 6: User Story 4 - Retirer son message (P2)

**Goal**: l'auteur retire son message ; texte et fichiers disparaissent.

**Independent Test**: un membre retire son message avec une photo ; tous voient « Message retiré » ; la photo répond 404 et son fichier n'existe plus.

- [ ] T027 [US4] Tests d'abord `tests/chat/test_retract.py` : auteur seulement (autre membre et Direction → 403) ; groupe archivé → refusé ; message d'un autre groupe → 404 ; texte vidé, lignes de fichiers effacées, fichiers effacés du stockage après la validation (rien si la transaction échoue) ; fichier → 404 ; journal sans contenu ; rafraîchissement → identifiant dans `retracted` (SC-006)
- [ ] T028 [US4] Service `retract` (verrou du groupe ; data-model.md Message.retracted_at, Message.text), vue `retract`, menu « ⋯ » avec confirmation dans `apps/chat/templates/chat/_message.html`

## Phase 7: User Story 5 - Archiver un groupe (P2)

**Goal**: la Direction archive et réactive un groupe ; archivé, il reste lisible et refuse toute écriture.

**Independent Test**: la Direction archive un groupe ; ses membres le voient sous « Groupes archivés », sans zone d'écriture ; un envoi forcé est refusé.

- [ ] T029 [US5] Tests d'abord `tests/chat/test_archive.py` : Direction seule (Bureau → 403) ; archivé → lecture seule (envoi, retrait, membres, nom refusés) ; non-lus hors du menu ; réactivation (nom repris par un groupe actif → refusée) ; lignes d'information et journal ; `purge_expired` laisse groupes, messages et fichiers intacts (FR-005, D-238)
- [ ] T030 [US5] Services `archive` et `reactivate` de `apps/chat/services.py` (data-model.md Group.archived_at, Group.archived_by), vues `archive` et `reactivate` de `apps/chat/views.py`, boutons ; « Groupes archivés » dans `apps/chat/templates/chat/list.html`

## Phase 8: Polish & Cross-Cutting Concerns

- [ ] T031 Look : section « Groupes de discussion (F10) » à la fin de `apps/core/static/core/site.css` (classes `chat-`) ; listes au style de s1-16, téléphone au style C2, pastilles comme s1-13 et s1-16 ; aucun changement des écrans d'urgence de F2
- [ ] T032 [P] Kit local `.local/kit-f10/look_seed.py` et `.local/kit-f10/capture.py` (port 8797, données fictives) ; captures aux tailles des maquettes ; planches côte à côte dans `fildeau/.local/recette-look/planches-f10/`, regardées, chemins envoyés
- [ ] T033 E2E `tests/e2e/test_chat.py` : deux navigateurs (message visible en 20 s au plus, saisie gardée), photo au téléphone, retrait, archivage, pastilles, session terminée, axe sans violation, 320 à 1440 px sans défilement de côté, aucune erreur CSP à la console ; nombre de gestes (SC-004 : texte en deux, photo en trois au plus)
- [ ] T034 [P] Documentation : `docs/security/controls.md` (preuves de TM-035 à TM-039), `docs/operations/runbook.md` (retour arrière : notifications des groupes, research.md R8), `docs/architecture/overview.md` (app `chat`), `docs/plans/backlog.md` (F10), `docs/plans/current.md`
- [ ] T035 Suite complète (`pytest`, puis E2E en série), `ruff check` et `ruff format --check`, frontières et inventaire des routes
- [ ] T036 Revue de sécurité dédiée (TM-035 à TM-039), puis `/gstack-review` (contrat vérifié) ; corrections
- [ ] T037 Gitleaks sur un clone neuf, contrôle des noms réels, poussée avec refspec explicite, PR, CodeQL lu et corrigé, branche à jour avec `main`, `gh pr merge --auto --merge`

## Dependencies & Execution Order

- Phase 1 puis Phase 2 : bloquent tout.
- US1 (Phase 3) d'abord : sans groupe, rien d'autre.
- US2 (Phase 4) après US1 ; US3 (Phase 5) après US2 (messages) ; US4 (Phase 6) après US2 ; US5 (Phase 7) après US1 (et US2 pour « lecture seule »).
- Phase 8 après les stories ; T036 et T037 en dernier.

### Parallel Opportunities

- Phase 2 : T004, T005, T006, T007, T008 en parallèle (fichiers différents) après T003.
- US2 : T014, T015, T016 (tests) en parallèle ; puis T017, T018 avant T019.
- Phase 8 : T032 et T034 en parallèle de T033.

## Implementation Strategy

- MVP : Phases 1 et 2, puis US1 et US2 (groupes, conversation, rafraîchissement), vérifiés par leurs tests.
- Puis US3 (notifications et pastilles : critère d'acceptation du lot), US4, US5.
- Puis look, E2E, planches, revues, PR (D-078).
