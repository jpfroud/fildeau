# Tasks: Notifications et urgences

**Input**: Design documents from `specs/004-notifications-urgences/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/routes.md

**Tests**: obligatoires (constitution, principe IV) : chaque règle a son test, y compris négatif.

**Organization**: tâches groupées par story ; l'app `notifications` est la dernière couche. Ordre imposé par F1 (PR 32, qui modifie `apps/interventions`) : d'abord tout ce qui ne touche pas `apps/interventions` (phases 1 et 2, US5, US6), puis, après la fusion de F1 sur `main` et de `main` dans la branche, les crochets du planning et les urgences.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance)
- **[Story]** : US1 à US7 de la spec

## Phase 1: Setup

- [ ] T001 App `notifications` ajoutée à `INSTALLED_APPS` et à `tests/test_boundaries.py` (dernière couche : aucune app ne l'importe ; liste fermée des gabarits du dessous qui nomment ses routes) ; réglages `FILDEAU_PUSH_PUBLIC_KEY` et `FILDEAU_PUSH_PRIVATE_KEY` lus à l'environnement (vides par défaut)
- [ ] T002 Relire `apps/interventions/{services,billing,planning,absences,access,appointments}.py`, `views_planning.home`, `apps/staff/{notify,leave}.py`, `base.html`, `profile.html`, `apps/core/{sections,urls_soon,policies}.py`, `purge_expired`, `deploy/bin/fildeau.py`, `tests/ops/fakes.py`

## Phase 2: Foundational (bloque toutes les stories)

- [ ] T003 Modèles `Notification`, `Device`, `UrgentDispatch`, `NotificationSettings` (data-model.md : contraintes, index), migration `0001_initial` ; `tests/test_migration_safety.py` et `tests/test_data_intact.py` verts
- [ ] T004 [P] `webpush.py` : chiffrement RFC 8291 (test : en-tête et texte chiffré de l'annexe A, octet par octet ; déchiffrement aller-retour), en-tête VAPID RFC 8292 (test : signature vérifiée avec la clé publique, `aud`, `exp` ≤ 24 h, `sub`), `check_endpoint` (tests : hôtes connus acceptés ; `http`, IP, port, identifiant, hôte inconnu, sous-domaine piégé, longueur refusés)
- [ ] T005 [P] `push.py` : `push_text` (seul endroit du texte vers l'appareil), envoi parallèle borné, transport remplaçable, 201 → succès noté, 404/410 → appareil retiré, autre → échec noté, délai dépassé → échec ; sans clés : rien n'est envoyé ; journal sans adresse ni texte (tests avec un faux service)
- [ ] T006 `services.notify` (seul créateur de notifications : auteur et comptes inactifs écartés, envoi après validation) ; `unread_count`, liste paginée, lecture à l'affichage selon les droits du moment ; purge à 90 jours (crochet `purge_expired`, test avec dates passées)
- [ ] T007 Commande `push_keys` (paire créée, `--check` : ok, absente, invalide ; rien d'autre sur la sortie)

## Phase 3: User Story 5 - La cloche (P2)

- [ ] T008 [US5] Processeur de contexte `bell` ; cloche de `base.html` vers `notifications:list` avec point rouge, nombre, « 9+ », texte caché ; page « bientôt » des notifications retirée (`urls_soon`, `sections`, test des pages « bientôt »)
- [ ] T009 [US5] Vues `list` (50 par page), `bell` (fragment, `no-store`), `open` (marque lue, redirection si l'accès existe encore, sinon sans lien), `read_all` (POST) ; tests : pastille 3 → 2 → aucune, notification d'un autre → 404, intervention plus visible → affichée sans lien
- [ ] T010 [P] [US5] `bell.js` : rechargement toutes les 60 s seulement si la page est visible, et au retour de la visibilité (test E2E : la pastille change sans recharger la page)

## Phase 4: User Story 6 - Activer les notifications sur son appareil (P2)

- [ ] T011 [US6] Vue publique `/sw.js` (inventaire des routes mis à jour) et `static/notifications/sw.js` (`push`, `notificationclick` limité au site, aucun `fetch`, aucun cache)
- [ ] T012 [US6] Page `devices` (liste, explications : iPhone, autorisation refusée, navigateur incapable, clés absentes), `subscribe` (JSON borné, adresse et clés contrôlées, reprise d'un abonnement par un autre compte, 10 appareils au plus, nom lisible, notification d'essai), `test`, `remove` ; `devices.js` ; lien depuis Profil ; tests négatifs (appareil d'un autre → 404, adresse refusée → 400)
- [ ] T013 [US6] Compte désactivé : récepteur `post_save` (appareils retirés ; rien n'est plus envoyé) ; purge des appareils des comptes inactifs

## Phase 5: Congés (D-188, D-215)

- [ ] T014 Registre dans `apps/staff/notify.py` (`register`, erreurs journalisées sans être propagées) et auditeur `notifications/leave.py` : demande et annulation → Direction ; saisie directe, acceptation, refus, retrait → l'employé ; jamais l'auteur ; tests par événement

## Phase 6: Après la fusion de F1 — crochets du planning (US4)

- [ ] T015 Fusionner `origin/main` (F1) ; `apps/interventions/extensions.py` (registres, `PlanningSnapshot`) ; appels dans `services.plan_intervention` et `billing.apply` ; tests des registres dans `tests/interventions`
- [ ] T016 [US4] Auditeur `notifications/planning.py` : affecté, retiré, déplacé, annulé (sans motif), rouvert (réouverture et réactivation) ; une notification par intervenant et par enregistrement, du type le plus fort ; rien pour l'auteur ; rien pour description, pièce jointe, heures, facturation (un test par type, SC-005)

## Phase 7: User Story 1 et 2 - Envoi d'urgence (P1)

- [ ] T017 [US1] `interventions.services.mark_urgent` et `plan_urgent_taker` (avec leurs tests dans `tests/interventions`) ; `urgent.send_designated` : statuts permis, version, urgence précédente remplacée, priorité, rendez-vous aujourd'hui arrondi et borné à 23:55, intervenants remplacés notifiés du retrait, notification `urgent`, envoi à soi-même, journal
- [ ] T018 [US2] `urgent.propose_to_team` (destinataires sans absence couvrant l'heure de début, aucun → refusé) et `take` (verrou, « Déjà prise par », « n'est plus proposée ») ; test de concurrence : 20 prises simultanées, une seule retenue (SC-002)
- [ ] T019 [US1] `answer` (une fois ; prise en compte → qui a envoyé ; refus → tout le bureau), `resend` (délai relancé), `withdraw` ; fermeture par le planning et l'annulation
- [ ] T020 [US1] Formulaire et vue `dispatch` (absences, occupation, appareil actif, téléphone, rappel du rendez-vous remplacé, avertissements sans blocage) ; vues `card`, `answer`, `take`, `resend`, `withdraw` ; droits et tests négatifs (SC-006)

## Phase 8: User Story 3 - Alerte au bureau (P1)

- [ ] T021 [US3] `alerts.fire_due_alerts(now)` et commande `notifications_tick` ; tests à horloge passée en paramètre : une alerte à l'échéance, aucune après une réponse, délai de l'envoi gardé, renvoi relancé, intervenant désactivé → aussitôt, deux passes en même temps → une seule alerte (SC-003)
- [ ] T022 [US3] Délai d'alerte : `NotificationSettings`, page `settings` (Direction, 5 à 60), onglet « Notifications » des Paramètres ; tests (hors bornes refusé, technicien et Bureau → 403)

## Phase 9: User Story 7 - État visible (P2)

- [ ] T023 [US7] `urgent_states` enregistré ; tableau de bord (bloc « Interventions urgentes », ordre FR-024), planning jour, semaine, mois, « Mon planning », fiche du bureau (« Envoyer en urgence », encadré, actions), fiche du technicien (réponses) ; propositions ouvertes en tête de « Mon planning »
- [ ] T024 [US7] Styles « Notifications et urgences (F2) » (`site.css`) ; écrans du téléphone au style C2 ; aucun défilement horizontal ; cibles de 44 px

## Phase 10: Serveur et exploitation

- [ ] T025 `fildeau push-setup` (clés par l'image en service, jamais affichées, `config/push.env` 0600, refus si présent), `fildeau notifications-tick`, valeurs de `push.env` passées à `docker compose` ; `compose.yaml` ; unités `fildeau-notifications.{service,timer}` ; `bootstrap.sh files` active le minuteur ; tests `tests/ops/test_notifications.py`
- [ ] T026 Runbook « Notifications » (mise en place par la session principale, changement de clés, panne d'un service de notification, arrêt), `docs/operations` ; procédure envoyée à la session principale

## Phase 11: Polish

- [ ] T027 Données fictives du kit local (urgences dans chaque état, notifications, appareils de test) ; parcours E2E (`tests/e2e/test_notifications.py` : cloche, envoi désigné en trois gestes au plus et sous 30 s depuis la fiche (SC-001), réponse, proposition et prise, droits du technicien, axe, écrans des urgences sous 2 s en « 4G lente », SC-008)
- [ ] T028 Passage dans le navigateur (instance locale, port 8795) ; planches côte à côte avec s1-13 et s1-07
- [ ] T029 Documentation : décisions D-210 à D-219, menaces TM-021 à TM-024, contrôles, `docs/plans/current.md`, backlog ; revue de sécurité dédiée ; revue GStack du diff ; Gitleaks ; PR ; CodeQL ; fusion automatique
