# Tasks: Groupes de discussion

**Input**: Design documents from `specs/012-groupes-discussion/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/routes.md, quickstart.md, checklists/

**Tests**: obligatoires (constitution, principe IV) : chaque règle a son test, y compris négatif ; pour les droits, la concurrence, les non-lus, les notifications, les fichiers et le texte, les tests s'écrivent avant le code.

**Organization**: tâches groupées par story ; l'app `chat` se place sous `notifications` (point d'appel `apps/chat/notify.py`). Ne pas toucher aux écrans d'urgence de F2 ni à « Envoyer en urgence » (look-C en cours). Les numéros R1 à R9 renvoient à research.md, « revue Rn » au registre des décisions de la revue technique (plan.md), dont les tâches T1 à T11 sont reprises ici (T1 : T015, T018, T019 ; T2 : T014, T015, T017 ; T3 : T022, T024 ; T4 : T010, T011 ; T5 : T012 ; T6 : T002, T022, T024 ; T7 : T010, T011, T029, T030 ; T8 : T015, T016, T020, T021 ; T9 : T021, T033 ; T10 : T010 ; T11 : T012, T022) ; la notification d'un bon reçu (D-239) part dans une PR à part, hors de cette liste, et sa migration des notifications passe après `notifications.0002_chat`.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance)
- **[Story]** : US1 à US5 de la spec

## Phase 1: Setup

- [x] T001 Relire les points d'appui : `apps/notifications/{models,services,push,apps,views,context_processors}.py`, `apps/staff/notify.py`, `apps/interventions/{photos,attachments,views_attachments,colors}.py`, `apps/core/{uploads,sections,urls_soon,policies,audit}.py`, `apps/accounts/sessions.py`, `apps/core/static/core/field.js`, `apps/core/templates/base.html`, `apps/interventions/templates/interventions/_home_quick.html`, `tests/test_boundaries.py`, `tests/test_access_inventory.py`, `tests/test_data_intact.py`, `tests/factories.py`
- [x] T002 App `chat` (`apps/chat/__init__.py`, `apps/chat/apps.py`) ajoutée à `INSTALLED_APPS` (`config/settings.py`) ; ses adresses sont montées avec la liste des groupes (T012) ; `tests/test_boundaries.py` : `chat` sous `notifications` et au-dessus d'`interventions` (FORBIDDEN de `chat` : `apps.staff`, `apps.exports`, `apps.intake`, `apps.notifications` ; `apps.chat` interdit à `core`, `accounts`, `directory`, `interventions`, `staff`, `exports`, `intake`) ; `apps.notifications` n'importe de `apps.chat` que `apps.chat.notify` et `apps.chat.access` (revue R7) ; liste fermée `CHAT_LINKS` (`core/sections.py`, `core/templates/base.html`, `interventions/templates/interventions/_home_quick.html`)

## Phase 2: Foundational (bloque toutes les stories)

- [x] T003 Modèles `apps/chat/models.py` et migration `apps/chat/migrations/0001_initial.py` : data-model.md Group.name, Group.created_by, Group.created_at, Group.last_message_at, Group.archived_at, Group.archived_by ; Membership.group, Membership.user, Membership.added_by, Membership.added_at, Membership.muted, Membership.last_read_id, Membership.present_until ; Message.group, Message.author, Message.kind, Message.event, Message.subject, Message.text, Message.token, Message.created_at, Message.retracted_at ; MessageFile.message, MessageFile.file, MessageFile.original_name, MessageFile.content_type, MessageFile.size, MessageFile.sha256, MessageFile.position (contraintes et index du data-model) ; `tests/chat/test_models.py` (chaque contrainte refuse la ligne fautive) ; `tests/test_migration_safety.py` vert
- [x] T004 [P] Fabriques `GroupFactory`, `MembershipFactory`, `MessageFactory`, `MessageFileFactory` dans `tests/factories.py` (noms fictifs) ; `tests/chat/__init__.py`, `tests/chat/conftest.py`
- [x] T005 [P] Point d'appel `apps/chat/notify.py` (`register(event, fn)` une seule fois par auditeur ; `message_posted`, `member_added`, `group_read` appelés dans la transaction, erreurs propagées ; research.md R9) ; `tests/chat/test_notify.py` (ordre d'appel, double inscription ignorée, erreur d'un auditeur qui annule l'écriture)
- [x] T006 [P] Droits `apps/chat/access.py` (`membership_or_403` : 404 groupe inconnu, 403 non-membre, Direction comprise ; `can_manage` : membre du bureau du groupe ou Direction) ; `tests/chat/test_access.py` (unitaires)
- [x] T007 [P] Liens `apps/chat/text.py` (`linkify` : texte échappé, `http(s)://` et `www.` seulement, ponctuation finale rendue au texte, `rel="noopener noreferrer"`, `target="_blank"` ; research.md R6) ; `tests/chat/test_text.py` (balises, attributs, guillemets, `javascript:`, `data:`, adresses piégées, retours à la ligne ; TM-037)
- [x] T008 [P] Fichiers `apps/chat/files.py` : contrôle par `apps/core/uploads.check_file` (20 Mo, PDF ou image, conseil pour le HEIC), photos réduites par `apps/interventions/photos.reduce`, écriture sous `discussions/` (`generated_name`, `save_upload`), effacement des fichiers déjà écrits en cas d'échec et après la validation d'un retrait (data-model.md MessageFile.file, MessageFile.original_name, MessageFile.content_type, MessageFile.size, MessageFile.sha256, MessageFile.position ; research.md R5) ; `tests/chat/test_files.py` (PDF gardé, JPEG avec position GPS → sans métadonnées, PNG → JPEG, polyglotte, extension trompeuse, HEIC, 21 Mo, 11 fichiers ; TM-036)
- [x] T009 Non-lus `apps/chat/unread.py` (par groupe pour une liste de groupes en une requête ; total des groupes actifs en une requête ; data-model.md Membership.last_read_id) ; `tests/chat/test_unread.py` (ses messages, lignes d'information, messages retirés, groupes archivés et historique d'avant l'arrivée exclus)

## Phase 3: User Story 1 - Créer un groupe et choisir ses membres (P1)

**Goal**: le bureau crée et gère des groupes ; seuls les membres y entrent.

**Independent Test**: un compte du bureau fictif crée « Secrétariat » avec deux techniciens ; un troisième technicien reçoit 403 sur chaque adresse du groupe.

- [x] T010 [US1] Tests d'abord `tests/chat/test_access.py` et `tests/chat/test_services.py` (prévus dans un seul `test_views_groups.py`) : création (bureau ; technicien 403 ; nom vide, 61 caractères, déjà pris sans tenir compte des majuscules ; auteur membre) ; membres (non-membre 403 ; Direction non membre : page visible et changements permis ; technicien membre : page visible, changements 403 ; groupe inconnu 404 ; compte désactivé marqué « compte désactivé » ; le dernier membre du bureau peut partir, « a quitté le groupe ») ; « Tous les groupes » (Direction seule, jamais un texte de message) ; « M'ajouter » (« a rejoint le groupe ») ; deux créations du même nom au même instant : un seul groupe, l'autre voit l'erreur du formulaire (revue R8) ; lignes d'information et journal sans contenu (journal par identifiant du groupe : ni nom du groupe, ni texte, ni nom de fichier ; renommage sans l'ancien ni le nouveau nom ; revue R5). Dans `tests/chat/test_access.py`, un test paramétré parcourt **chaque** route `chat:` qui prend un groupe, un message ou un fichier (GET et POST), routes tirées de l'URLconf `apps/chat/urls.py` et non d'une liste écrite à côté : non-membre, Direction non membre (hors `chat:members` en lecture et `chat:join`) et membre retiré → 403 ; identifiant inconnu → 404 ; anonyme → connexion (SC-002, FR-020)
- [x] T011 [US1] Services de `apps/chat/services.py` : `create_group`, `rename`, `add_members`, `remove_member`, `join` (verrou de la ligne du groupe, lignes d'information, nouveau membre lu jusqu'au dernier message, `notify.member_added`, journal `chat.*` avec `object_type="chat.group"` et `object_id`, jamais le nom du groupe (revue R5) ; nom écrit dans un point de sauvegarde : violation de la contrainte unique partielle → erreur du formulaire « Ce nom est déjà pris par un groupe actif », jamais une erreur 500 (revue R8) ; data-model.md Group.name, Membership.added_by, Membership.last_read_id, Message.event, Message.subject) ; `tests/chat/test_services.py`
- [x] T012 [US1] Formulaires `apps/chat/forms.py` (nom ; membres parmi les comptes actifs, par rôle) ; vues `apps/chat/views.py` (`groups`, `all_groups`, `create`, `members`, `join`, politiques déclarées ; contracts/routes.md §Groupes) ; `apps/chat/urls.py` ; aperçu de la liste (FR-006) : début du dernier message ou de la dernière ligne d'information, sinon « Photo », « Document » ou « Message retiré », avec son heure, lu en une requête pour tous les groupes. Rubrique, en une seule fois (revue R6) : `apps/chat/urls.py` monté à `discussions/` dans `config/urls.py` ; route « Bientôt » `soon:discussions` retirée d'`apps/core/urls_soon.py` ; `apps/core/sections.py` (`discussions` sort de `SOON` et de `FOR_EVERYONE`, tuile vers `chat:groups`, routes `chat:` → rubrique `discussions`) et menus de `apps/core/templates/base.html` vers `chat:groups` ; les cinq assertions qui nommaient `soon:discussions` (`tests/core/test_shell.py`, `tests/interventions/test_home_phone.py`) nomment `chat:groups` ; `tests/core/test_coming_soon.py` : les autres pages « Bientôt », entrées du menu et tuiles inchangées ; aucune autre assertion existante modifiée (revue R10)
- [x] T013 [US1] Gabarits `apps/chat/templates/chat/{list,all,create,members}.html` (français simple, aucun script ni style en ligne)

## Phase 4: User Story 2 - Écrire et lire dans un groupe (P1)

**Goal**: les membres écrivent (texte, photos, PDF) et lisent une conversation qui se met à jour seule.

**Independent Test**: deux navigateurs fictifs sur le même groupe ; un texte puis une photo de l'un apparaissent chez l'autre en 20 s au plus.

- [x] T014 [US2] Tests d'abord `tests/chat/test_send.py` : texte ; 2 000 caractères (2 001 refusés) ; espaces seuls et message vide refusés ; 10 fichiers (11 refusés) ; fichier refusé → rien d'écrit, texte rendu ; jeton déjà vu → même message, rien de créé ; violation de l'unicité (auteur, jeton) → refus, jamais 500 (revue R3) ; groupe archivé → 409 ; non-membre → 403 ; réponse JSON et redirection sans script
- [x] T015 [US2] Tests d'abord `tests/chat/test_poll.py` (requête passive : session et cookie inchangés ; `apres`, `depuis`, retraits, `writable` ; avec `actif=1` : messages rendus marqués lus et ligne de cloche lue ; avec `actif=0` : rien de marqué lu, présence non prolongée (FR-019, revue R2) ; `apres` faux (trop grand) : `last_read_id` jamais au-delà du dernier message du groupe (revue R4) ; nouveaux messages rendus avec leur séparateur de jour par rapport au message `apres` (revue R9) ; membre retiré → 403 ; anonyme → redirection ; `no-store`) et `tests/chat/test_concurrency.py` (deux envois simultanés dans le même groupe en vraies transactions : identifiants dans l'ordre de validation, rafraîchissement sans oubli ; research.md R2 ; deux envois du même jeton au même instant : un seul message, aucune erreur, fichiers du second effacés ; revue R3)
- [x] T016 [US2] Tests d'abord `tests/chat/test_conversation.py` (ouverture → tout marqué lu et présence notée (FR-019) ; 50 derniers ; précédents par 50 par `?avant=` et `chat:older` ; séparateur de jour porté par le message qui ouvre un jour, jonction des messages précédents sans séparateur manquant ni en double (revue R9) ; ses messages à droite ; fichier servi au membre seulement, `nosniff`, `no-store`, type enregistré ; 404 si retiré ou absent ; vignettes) et `tests/chat/test_performance.py` (1 000 messages avec fichiers : nombre de lectures fixe, page en moins d'une seconde ; SC-003)
- [x] T017 [US2] Service `post` de `apps/chat/services.py` (contrôles avant toute écriture, photos réduites avant le verrou, jeton contrôlé avant (raccourci) puis relu sous le verrou : doublon → message existant rendu et fichiers de ce second essai effacés ; violation (auteur, jeton) rattrapée dans un point de sauvegarde → refus (revue R3) ; verrou du groupe, heure du dernier message, auteur lu jusqu'à son message, destinataires : actifs, ni l'auteur, ni coupés, ni présents ; `notify.message_posted` ; data-model.md Message.text, Message.token, Group.last_message_at, Membership.muted, Membership.present_until)
- [x] T018 [US2] Lecture et présence dans `apps/chat/services.py` (revue R1) : `seen(membership, …)`, à l'ouverture et à chaque rafraîchissement `actif=1` seulement, dans cet ordre : ligne de la cloche lue (`notify.group_read`), messages lus, puis data-model.md Membership.last_read_id = le plus grand de l'actuel et du dernier message montré (calculé par le serveur, jamais tiré de `apres`) et Membership.present_until = maintenant + 30 s (revue R2, R4) ; `away(membership)` vide la présence ; research.md R3 ; `tests/chat/test_presence.py` (ordre, `last_read_id` ne recule jamais, `apres` faux ignoré)
- [x] T019 [US2] Vues `apps/chat/views_conversation.py` : `conversation`, `poll` et `away` (passives), `older`, `send` (JSON ou redirection), `file`, `thumb` (contracts/routes.md §Conversation et §Fichiers)
- [x] T020 [US2] Gabarits `apps/chat/templates/chat/{conversation,_messages,_message}.html` (bulles, initiales, séparateurs, vignettes, PDF avec nom et taille, zone d'écriture avec `data-reduce`)
- [x] T021 [US2] Script `apps/chat/static/chat/chat.js` (envoi par `fetch` avec `Accept: application/json`, sur l'évènement `submit` du formulaire, jamais le clic, en ignorant un évènement déjà annulé (`defaultPrevented` : garde de `field.js` pendant la préparation des photos) et avec un `FormData` construit au moment de l'envoi ; rafraîchissement toutes les 15 s si la page est visible et aussitôt au retour ; `redirect: "manual"` ; insertion par `<template>` sans doublon ; séparateur de jour en double retiré à la jonction des messages précédents (revue R9) ; retraits ; avis ; présence `actif` ; `sendBeacon` à la sortie ; « Messages précédents » ; Entrée envoie au pointeur fin) ; petit garde « pas une image → fichier tel quel » au début de la préparation de `apps/core/static/core/field.js` (économie : un PDF passe déjà tel quel par l'échec du décodage) ; avis caché à l'écran (`role="status"`) « n nouveaux messages » après un rafraîchissement qui en ajoute, focus inchangé (FR-026)

## Phase 5: User Story 3 - Être prévenu de chaque message (P1)

**Goal**: chaque autre membre est prévenu (cloche, appareil) ; les non-lus se voient au menu, sur la tuile et sur chaque groupe.

**Independent Test**: un message dans un groupe de trois crée une notification pour chacun des deux autres et met « 1 » sur leur menu ; un membre aux notifications coupées voit « 1 » sans notification.

- [x] T022 [US3] Tests d'abord `tests/notifications/test_chat.py` : une ligne par groupe (« Nouveau message », « 3 nouveaux messages », heure remise à maintenant, une seule non lue par personne et par groupe) ; auteur, notifications coupées, présents et comptes désactivés exclus ; groupe d'un seul membre ; un envoi à l'appareil par message (« Nouveau message », étiquette différente à chaque message, ni nom de groupe ni texte : SC-007) ; ouverture → conversation si membre, sinon ni lien ni nom ; « Ajout à un groupe » ; conversation lue → ligne lue ; reprise et lecture croisées en vraies transactions : aucun message ajouté à une ligne déjà lue, rien de perdu (revue R4) ; type inconnu → repli sans erreur (research.md R8). Non-régression (revue R10) : chaque type de F2 garde son texte, son lien et son étiquette `fildeau-<id>` (`tests/notifications/test_push.py` inchangé) ; `tests/notifications/test_queries.py` étendu : liste des notifications à nombre de lectures fixe avec des lignes de groupe, nom du groupe lu en une fois (`chat.access.member_group_names`, revue R7)
- [x] T023 [US3] `apps/notifications/models.py` : `Kind.CHAT_MESSAGE`, `Kind.CHAT_ADDED`, `TO_CHAT`, data-model.md Notification.chat_group et Notification.count, contrainte des types refaite, contrainte unique partielle ; migration `apps/notifications/migrations/0002_chat.py` (dépend de `chat.0001`) ; ligne `Notification` fictive dans `tests/test_data_intact.py`
- [x] T024 [US3] `apps/notifications/services.py` (`notify(..., chat_group=)`, `notify_chat_message` : mise à jour conditionnelle de la ligne non lue (`read_at` vide) puis création si aucune ligne n'a changé ; `mark_chat_read` conditionnel lui aussi (revue R4) ; `link` et `rows` pour `TO_CHAT`, nom du groupe par `chat.access.member_group_names` seulement (revue R7) ; `KINDS.get` avec repli) ; `apps/notifications/push.py` (étiquette `fildeau-<id>-<count>`) ; `apps/notifications/chat.py` (auditeurs) inscrit dans `apps/notifications/apps.py`
- [x] T025 [US3] Pastilles : `nav_chat` (paresseux, compte connecté seulement) fourni par le processeur de contexte de la cloche, `apps/notifications/context_processors.py`, et compté avec elle en une seule lecture (`services.shell_counts` : sinon l'écran du terrain dépassait son budget de 16 requêtes, D-042 ; prévu dans un `apps/chat/context_processors.py` à part) ; `nav-badge` aux deux menus de `apps/core/templates/base.html` ; `quick-badge` sur la tuile de `apps/interventions/templates/interventions/_home_quick.html` ; pastilles de la liste ; `tests/chat/test_unread.py`, `tests/notifications/test_chat.py` et `tests/core/test_shell.py` (prévus dans un seul `test_badges.py` ; SC-005 : bon nombre après envoi, lecture, notifications coupées, retrait de membre, archivage ; « 99+ » ; aucune pastille à zéro ; anonyme sans requête ; une seule requête de comptage par page, nombre de lectures fixe) ; pastilles lues « (3 non lus) » par les lecteurs d'écran, comme celle des bons (FR-026)
- [x] T026 [US3] Notifications coupées : vue `mute` (`apps/chat/views_conversation.py`), bouton de l'en-tête de la conversation, cloche barrée dans la liste ; tests (pour soi seul ; les non-lus comptent encore)

## Phase 6: User Story 4 - Retirer son message (P2)

**Goal**: l'auteur retire son message ; texte et fichiers disparaissent.

**Independent Test**: un membre retire son message avec une photo ; tous voient « Message retiré » ; la photo répond 404 et son fichier n'existe plus.

- [x] T027 [US4] Tests d'abord `tests/chat/test_retract.py` : auteur seulement (autre membre et Direction → 403) ; groupe archivé → refusé ; message d'un autre groupe → 404 ; texte vidé, lignes de fichiers effacées, fichiers effacés du stockage après la validation (rien si la transaction échoue) ; fichier → 404 ; journal sans contenu ; rafraîchissement → identifiant dans `retracted` (SC-006)
- [x] T028 [US4] Service `retract` (verrou du groupe ; data-model.md Message.retracted_at, Message.text), vue `retract`, menu « ⋯ » avec confirmation dans `apps/chat/templates/chat/_message.html` (`<details>` dont le résumé est nommé « Actions du message », FR-026)

## Phase 7: User Story 5 - Archiver un groupe (P2)

**Goal**: la Direction archive et réactive un groupe ; archivé, il reste lisible et refuse toute écriture.

**Independent Test**: la Direction archive un groupe ; ses membres le voient sous « Groupes archivés », sans zone d'écriture ; un envoi forcé est refusé.

- [x] T029 [US5] Tests d'abord `tests/chat/test_archive.py` : Direction seule (Bureau → 403) ; archivé → lecture seule (envoi, retrait, membres, nom refusés) ; non-lus hors du menu ; réactivation (nom repris par un groupe actif → refusée avec l'erreur du formulaire, jamais 500 ; revue R8) ; lignes d'information et journal ; `purge_expired` laisse groupes, messages et fichiers intacts (FR-005, D-238)
- [x] T030 [US5] Services `archive` et `reactivate` de `apps/chat/services.py` (data-model.md Group.archived_at, Group.archived_by), vues `archive` et `reactivate` de `apps/chat/views.py`, boutons ; « Groupes archivés » dans `apps/chat/templates/chat/list.html`

## Phase 8: Polish & Cross-Cutting Concerns

- [x] T031 Look : section « Groupes de discussion (F10) » à la fin de `apps/core/static/core/site.css` (classes `chat-`) ; listes au style de s1-16, téléphone au style C2, pastilles comme s1-13 et s1-16 ; aucun changement des écrans d'urgence de F2
- [x] T032 [P] Kit local `.local/kit-f10/look_seed.py` et `.local/kit-f10/capture.py` (port 8797, données fictives) ; captures aux tailles des maquettes ; planches côte à côte dans `fildeau/.local/recette-look/planches-f10/`, regardées, chemins envoyés
- [x] T033 E2E `tests/e2e/test_chat.py` : deux navigateurs (message visible en 20 s au plus, saisie gardée, aucun séparateur de jour en double), photo au téléphone (photo préparée avant l'envoi : revue, constat de qualité n°4), retrait, archivage, pastilles, session terminée, axe sans violation, 320 à 1440 px sans défilement de côté, aucune erreur CSP à la console ; nombre de gestes (SC-004 : texte en deux, photo en trois au plus)
- [x] T034 [P] Documentation : `docs/security/controls.md` (preuves de TM-035 à TM-039), `docs/operations/runbook.md` (retour arrière : notifications des groupes, research.md R8), `docs/architecture/overview.md` (app `chat`), `docs/plans/backlog.md` (F10), `docs/plans/current.md`
- [x] T035 Suite complète (`pytest`, puis E2E en série), `ruff check` et `ruff format --check`, frontières et inventaire des routes. Fait le 19.12.2026 après la revue : 3579 verts, 61 E2E à part, couverture 95,54 % ; puis les 61 E2E en série, tous verts ; ruff, `makemigrations --check`, `manage.py check --fail-level WARNING`, contrôles du socle et Bandit (commande de la CI) propres. Bandit refusait le `mark_safe` de `apps/chat/text.py` : remplacé par `format_html` et `format_html_join`, même texte rendu (tests du texte et de la conversation verts).
- [x] T036 Revue de sécurité dédiée (TM-035 à TM-039), puis `/gstack-review` (contrat vérifié) ; corrections. Revue de sécurité : aucun point élevé ni moyen, un point faible corrigé (vignettes en requête passive). `/gstack-review` en ligne, après la fusion de `main` : trois points, corrigés avec leurs tests (chacun échoue sur l'ancien code) : texte saisi perdu quand le groupe est archivé pendant l'écriture (cas limite de la spec) ; texte écrit ou fichier choisi pendant un envoi effacés quand l'envoi aboutit ; formulaire « Retirer » trafiqué en erreur 500 (refus 400). Aucun garde-fou assoupli (11 morceaux relus).
- [x] T037 Gitleaks sur un clone neuf, contrôle des noms réels, poussée avec refspec explicite, PR, CodeQL lu et corrigé, branche à jour avec `main`, `gh pr merge --auto --merge`. Fait le 19.12.2026 : PR 43, Gitleaks sans fuite (233 commits), aucun nom réel, CodeQL sans alerte, fusion automatique activée.

## Phase 9: Lot L6 - compte qui change de rôle (22.12.2026)

- [x] T046 Groupes d'un compte dans « Encore à son nom » : `apps/chat/open_work.py`, « Retirer » (`chat:take_out`), avertissement dès l'enregistrement d'un rôle qui a moins de droits (`apps/accounts/roles.py`) ; tests écrits d'abord `tests/accounts/test_role_change.py`, droits de chaque rôle compris (D-549, FR-031, TM-035)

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
