# Tasks: Notifications et urgences

**Input**: Design documents from `specs/004-notifications-urgences/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/routes.md

**Tests**: obligatoires (constitution, principe IV) : chaque règle a son test, y compris négatif.

**Organization**: tâches groupées par story ; l'app `notifications` est la dernière couche. F1 (PR 32) est fusionnée sur `main` et dans la branche (`209021f`) : l'ordre ci-dessous reste celui du travail (app `notifications` d'abord, crochets du planning et urgences ensuite), sans attente. Les numéros R1 à R21 renvoient au registre des décisions de la revue technique (plan.md, « Decision ledger »).

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance)
- **[Story]** : US1 à US7 de la spec

## Phase 1: Setup

- [x] T001 App `notifications` ajoutée à `INSTALLED_APPS` et à `tests/test_boundaries.py` (dernière couche : aucune app ne l'importe ; liste fermée des gabarits du dessous qui nomment ses routes : `base.html`, `profile.html`, `core/sections.py`) ; réglages `FILDEAU_PUSH_PUBLIC_KEY` et `FILDEAU_PUSH_PRIVATE_KEY` lus à l'environnement (vides par défaut) ; sujet du JWT = première origine `https` de `CSRF_TRUSTED_ORIGINS`, sinon notifications des appareils « pas encore prêtes »
- [x] T002 Relire `apps/interventions/{services,billing,planning,absences,access,appointments}.py`, `views_planning.home`, `apps/staff/{notify,leave}.py`, `base.html`, `profile.html`, `apps/core/{sections,urls_soon,policies}.py`, `purge_expired`, `deploy/bin/fildeau.py`, `tests/ops/fakes.py`

## Phase 2: Foundational (bloque toutes les stories)

- [x] T003 Modèles `Notification`, `Device`, `UrgentDispatch`, `NotificationSettings` (data-model.md : contraintes, index) et table `KINDS` (libellé de la cloche, texte de l'appareil, règle du lien, pour chaque type), migration `0001_initial` ; `tests/test_migration_safety.py` et `tests/test_data_intact.py` verts
- [x] T004 [P] `webpush.py` : chiffrement RFC 8291 (test : en-tête et texte chiffré de l'annexe A, octet par octet ; déchiffrement aller-retour), en-tête VAPID RFC 8292 (tests : signature vérifiée avec la clé publique, `aud`, `exp` = début de l'heure + 12 h, même jeton pendant l'heure et nouveau à l'heure suivante, `sub` ; R8), `check_endpoint` (tests : hôtes connus et sous-domaines de `.push.apple.com` et `.notify.windows.com` acceptés ; `http`, IP, port, identifiant, hôte inconnu, `evil-push.apple.com`, `push.apple.com.exemple.net`, longueur refusés ; R3)
- [x] T005 [P] `push.py` : `push_text` (texte de l'appareil lu dans `KINDS`), envoi parallèle borné, transport remplaçable, 201 → succès noté, 404/410 → appareil retiré, autre → échec noté, délai dépassé → échec, redirection → échec ; sans clés : rien n'est envoyé ; journal sans adresse ni texte ; `start` (fil court non démon, connexion à la base fermée à la fin, R12) : test en vraie transaction avec un faux service qui attend, la réponse de la vue part avant la fin des envois et le fil, attendu, a noté le résultat ; test SC-004 : le texte chiffré, déchiffré avec la clé de l'abonnement de test, ne contient que le type et le numéro (tests avec un faux service)
- [x] T006 `services.notify` (seul créateur de notifications : auteur et comptes inactifs écartés, texte de la cloche depuis `KINDS`, lignes créées dans sa propre transaction, envoi après validation) ; `unread_count`, liste paginée, lecture à l'affichage selon les droits du moment (nombre de requêtes fixe pour 50 notifications) ; purge à 90 jours (crochet `purge_expired`, test avec dates passées)
- [x] T007 Commande `push_keys` (paire créée, `--check` : ok, absente, invalide ; rien d'autre sur la sortie)

## Phase 3: User Story 5 - La cloche (P2)

- [x] T008 [US5] Processeur de contexte `bell` ; cloche de `base.html` vers `notifications:list` avec point rouge, nombre, « 9+ », texte caché ; page « bientôt » des notifications retirée (`urls_soon`, `sections`, test des pages « bientôt »)
- [x] T009 [US5] Vues `list` (50 par page), `bell` (JSON `{"unread": n, "badge": …, "spoken": …}`, `no-store`, requête passive), `open` (marque lue, redirection si l'accès existe encore, sinon sans lien), `read_all` (POST) ; tests : pastille 3 → 2 → aucune, notification d'un autre → 404, intervention plus visible → affichée sans lien
- [x] T009b [US5] Session non prolongée par une requête passive (R17) : `apps/accounts/sessions.py` (`passive`), `apps.accounts.middleware.SessionMiddleware` (sous-classe de celle de Django, à sa place dans `MIDDLEWARE`) ; tests `tests/accounts/test_passive_session.py` : la pastille laisse l'expiration de la session et le cookie inchangés, une vraie page les repousse, une session vidée par la politique (30 jours, révocation) est quand même supprimée
- [x] T010 [P] [US5] `bell.js` : `fetch` sans suivre de redirection, toutes les 60 s seulement si la page est visible, et au retour de la visibilité ; affichage par `textContent` (R7) ; tests E2E : la pastille change sans recharger la page ; session terminée → l'ancienne pastille reste, aucune page de connexion dans l'en-tête

## Phase 4: User Story 6 - Activer les notifications sur son appareil (P2)

- [x] T011 [US6] Vue publique `/sw.js` (inventaire des routes mis à jour) et `static/notifications/sw.js` (`push` qui affiche toujours une notification, même sans texte lisible ; `notificationclick` limité au site ; aucun `fetch`, aucun cache) ; test dans Chromium par le protocole de l'outil de développement (`ServiceWorker.deliverPushMessage`) : texte reçu affiché, texte illisible → « Nouvelle notification » (R9)
- [x] T012 [US6] Page `devices` (liste, explications : iPhone, autorisation refusée, navigateur incapable, clés absentes), `subscribe` (JSON borné, adresse et clés contrôlées, reprise d'un abonnement par un autre compte, 10 appareils au plus, nom lisible, notification d'essai), `test`, `remove` ; `devices.js` (service worker inscrit à l'ouverture de la page ; au toucher, `pushManager.subscribe({userVisibleOnly: true, …})` sans attente avant lui, R9) ; lien depuis Profil ; tests négatifs (appareil d'un autre → 404, adresse refusée → 400)
- [x] T013 [US6] Compte désactivé : récepteur `post_save` (rien pour un compte actif ; pour un compte inactif : appareils retirés, alerte aussitôt par `urgent.fire_alerts`, la fonction de la tâche de la minute, sans effet la deuxième fois ; R19) ; tests : connexion d'un compte actif sans requête de plus, désactivation → alerte une seule fois ; purge des appareils des comptes inactifs

## Phase 5: Congés (D-188, D-215)

- [x] T014 Registre dans `apps/staff/notify.py` (`register`, erreurs journalisées sans être propagées) et auditeur `notifications/leave.py` : demande et annulation → Direction ; saisie directe, acceptation, refus, retrait → l'employé ; jamais l'auteur ; tests par événement

## Phase 6: Crochets du planning (US4)

- [x] T015 `apps/interventions/extensions.py` (registres, `PlanningSnapshot`, `cause`) ; cœur de planification commun dans `services.py` (`plan_intervention` = contrôle du bureau + version + cœur ; R2) ; appels de `planning_changed` dans le cœur et dans `billing.apply` ; `absences.away_at(day, minute)` (coupure de midi d'`appointments.py`) ; contrat de non-régression (R11) : tests existants du planning et de la facturation inchangés et verts, nouveaux tests des appels, un auditeur qui lève annule l'enregistrement
- [x] T016 [US4] Auditeur `notifications/planning.py` : affecté, retiré, déplacé, annulé (sans motif), rouvert (réouverture et réactivation) ; une notification par intervenant et par enregistrement, du type le plus fort ; rien pour l'auteur ; rien pour description, pièce jointe, heures, facturation (un test par type, SC-005) ; avec `cause="urgent"` : rien pour l'urgent, aucun envoi fermé (R6) ; sans elle : fermetures demandées à `urgent.py` (R1, R5)

## Phase 7: User Story 1 et 2 - Envoi d'urgence (P1)

- [x] T017 [US1] `interventions.services.mark_urgent` (verrou, contrôle de version unique, priorité, `version` augmentée, rend la ligne verrouillée ; R15) et `plan_urgent` (le cœur commun sans contrôle du bureau ni de version, appelé seulement par `urgent.py` : test des frontières), avec leurs tests dans `tests/interventions` (un formulaire de modification ouvert avant l'envoi reçoit « modifiée entre-temps » et ne remet pas l'ancienne priorité ; l'envoi désigné ne lève jamais `StaleVersionError` sur sa propre version) ; `urgent.send_designated` : statuts permis, intervention verrouillée avant l'envoi (R4), urgence précédente remplacée, priorité, rendez-vous aujourd'hui arrondi et borné à 23:55, intervenants remplacés notifiés du retrait, notification `urgent`, envoi à soi-même, journal
- [x] T018 [US2] `urgent.propose_to_team` (destinataires : `absences.away_at`, aucun → refusé) et `take` (intervention puis envoi verrouillés, « Déjà prise par », « n'est plus proposée ») ; tests de concurrence : 20 prises simultanées, une seule retenue (SC-002) ; prise et renvoi, prise et retrait, prise et nouvel envoi du bureau en même temps : aucun interblocage, chaque requête finit par un résultat ou un message (R4)
- [x] T019 [US1] `answer` (une fois ; prise en compte → qui a envoyé ; refus → tout le bureau), `resend` (délai relancé), `withdraw` ; fermetures : proposition planifiée par le bureau, intervenant retiré (D-217), annulation et fin par le bureau (R5)
- [x] T020 [US1] Formulaire et vue `dispatch` (absences, occupation, appareil actif, téléphone, rappel du rendez-vous remplacé, avertissements sans blocage) ; vues `card`, `answer`, `take`, `resend`, `withdraw` ; droits et tests négatifs (SC-006)

## Phase 8: User Story 3 - Alerte au bureau (P1)

- [x] T021 [US3] `urgent.fire_due_alerts(now)` (R1) et commande `notifications_tick` ; tests à horloge passée en paramètre : une alerte à l'échéance, aucune après une réponse, délai de l'envoi gardé, renvoi relancé, intervenant désactivé → aussitôt, deux passes en même temps → une seule alerte (SC-003) ; envoi encore ouvert d'une intervention terminée par le technicien → fermé par la passe et plus affiché (R5)
- [x] T022 [US3] Délai d'alerte : `NotificationSettings`, page `settings` (Direction, 5 à 60), onglet « Notifications » des Paramètres ; tests (hors bornes refusé, technicien et Bureau → 403)

## Phase 9: User Story 7 - État visible (P2)

- [x] T023 [US7] `urgent_states` enregistré (une requête par page, seulement les interventions de `services.PLANNABLE`, R5) ; tableau de bord (bloc « Interventions urgentes », ordre FR-024), planning jour, semaine, mois, « Mon planning », fiche du bureau (encadré inscrit avec « Envoyer en urgence » et les actions), fiche du technicien (réponses) ; propositions ouvertes en tête de « Mon planning » ; nombre de requêtes fixe sur ces pages
- [x] T024 [US7] Styles « Notifications et urgences (F2) » (`site.css`) ; écrans du téléphone au style C2 ; aucun défilement horizontal ; cibles de 44 px

## Phase 10: Serveur et exploitation

- [x] T025 `fildeau push-setup` (clés par `compose exec -T app python manage.py push_keys`, R10 ; jamais affichées ; `config/push.env` 0600 ; refus si présent ou pendant une opération ; vérification par `push_keys --check` dans un nouveau conteneur, R16), `fildeau notifications-tick` (passe aussi pendant une sauvegarde ou une mise en ligne, `skipped` seulement pendant la page de maintenance, R13 ; heure notée dans `state/notifications-tick`), motif « notifications » de `fildeau watch` et `--essai notifications` (R14) ; `compose.yaml` : `env_file` facultatif dans `x-app`, aucun nom de clé dans `environment` (R16) ; unités `fildeau-notifications.{service,timer}` ; `bootstrap.sh files` active le minuteur ; tests `tests/ops/test_notifications.py` (dont : aucune clé dans la sortie, le journal ou les arguments ; passe pendant une opération, remise pendant la maintenance ; motif après 10 minutes, rien sans heure notée) et `tests/ops/test_compose_contract.py` (clés seulement par `env_file`, jamais pour les conteneurs de répétition)
- [x] T026 Runbook « Notifications » (mise en place par la session principale avec `docker compose version` 2.24 ou plus récent, changement de clés, panne d'un service de notification, alerte « notifications » de la surveillance, arrêt, retour arrière : purge des congés de l'ancienne version, R18), `docs/operations` ; procédure envoyée à la session principale

## Phase 11: Polish

- [x] T027 Données fictives du kit local (urgences dans chaque état, notifications, appareils de test) ; parcours E2E (`tests/e2e/test_notifications.py` : cloche, envoi désigné en trois gestes au plus et sous 30 s depuis la fiche (SC-001), réponse, proposition et prise, droits du technicien, axe, écrans des urgences sous 2 s en « 4G lente », SC-008)
- [x] T028 Passage dans le navigateur (instance locale, port 8795) ; planches côte à côte avec s1-13 et s1-07
- [x] T029 Documentation : décisions D-210 à D-219, menaces TM-021 à TM-024, contrôles, `docs/plans/current.md`, backlog (suites : changement d'abonnement par le navigateur, R20 ; alerte de la surveillance quand la relève des bons s'arrête, lot T3, R21) ; revue de sécurité dédiée ; revue GStack du diff ; Gitleaks ; PR ; CodeQL ; fusion automatique
- [x] T030 (lot L6, 22.12.2026) Cloche d'un compte qui quitte la Direction ou le Bureau : `services.forget_reserved`, chaque type rangé (`OFFICE_KINDS`, `DIRECTION_KINDS`, ou la personne) ; tests écrits d'abord `tests/notifications/test_role_change.py` (D-549, FR-031)

## Phase 12: Lot L4b (plan des manques)

- [x] T031 N-G1 (D-484, FR-015) : la journée de chacun sous son nom dans « Envoyer en urgence » (`apps/interventions/workday.py`, `apps/notifications/forms.py`, `notifications/dispatch.html`), appareil qui reçoit et lien d'appel ; essais `tests/notifications/test_dispatch_day.py`
