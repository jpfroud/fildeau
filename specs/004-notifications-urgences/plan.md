# Implementation Plan: Notifications et urgences

**Branch**: `f2-notifications-urgences` (lot F2 ; dossier `specs/004-notifications-urgences/`) | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/004-notifications-urgences/spec.md`

## Summary

Une nouvelle application Django `notifications` porte la cloche (notifications dans l'application, pastille rafraîchie), les notifications des appareils (notifications web chiffrées, envoyées par le serveur sans nouvelle dépendance), les envois d'urgence (à un intervenant désigné ou proposés à l'équipe, réponses, « Je la prends » une seule fois) et l'alerte au bureau quand personne ne répond, par une tâche du serveur chaque minute. Les changements importants du planning (affectation, retrait, jour ou heures, annulation, réouverture) et les décisions de congé (D-188) arrivent par des points d'extension enregistrés : `interventions` et `staff` n'importent jamais `notifications`. Les clés des notifications web sont créées sur le serveur par `fildeau push-setup`, sans action de JP. Décisions proposées D-210 à D-219, menaces TM-021 à TM-024.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; un peu de JavaScript sans bibliothèque (service worker, activation d'un appareil, pastille), sous la CSP stricte.

**Primary Dependencies**: aucune nouvelle. Chiffrement RFC 8291 et signature VAPID RFC 8292 avec `cryptography` (déjà là, D-160) ; envoi HTTP par `urllib.request` ; HTMX déjà chargé (research.md R1, R9).

**Storage**: PostgreSQL 18 ; migration `notifications/0001_initial` additive (quatre `CreateModel`, une table de liaison), compatible avec la version en service (D-071, `apps/core/migration_safety.py`). Aucune migration ailleurs.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : unitaires (chiffrement contre les valeurs de la RFC 8291, signature, textes envoyés), intégration (services, vues, droits, négatifs), concurrence (20 « Je la prends » en vraies transactions, deux passes de la tâche en même temps), horloge passée en paramètre (`now`) pour l'alerte ; faux service de notification en mémoire (aucun réseau) ; Playwright (bureau 1280×800, téléphone 390×844, axe) ; passage de l'agent dans le navigateur sur une instance locale fictive (port 8795) ; tests d'exploitation (`tests/ops`) pour les nouvelles sous-commandes de `fildeau`.

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; navigateurs récents ; services de notification de Google, Mozilla, Apple et Microsoft (sortie HTTPS seulement).

**Project Type**: application web serveur (rendu HTML ; script seulement là où l'API du navigateur l'exige).

**Performance Goals**: notification partie du serveur moins de 5 s après l'envoi (SC-001 : envoi parallèle, 5 s par appareil, 8 s au total) ; pastille : une requête de comptage indexée par page ; écrans des urgences sous 2 s en « 4G lente » (SC-008) ; une passe de la tâche de la minute en moins de 10 s.

**Constraints**: CSP inchangée (le service worker et les scripts viennent du site, `script-src 'self'` suffit ; aucun `unsafe-eval`) ; texte vers les appareils limité au type et au numéro (FR-006) ; aucune clé dans Git, les journaux ou l'écran ; migration compatible (D-071) ; frontières des couches vérifiées (`tests/test_boundaries.py`) ; français simple ; aucun style partagé du look modifié (nouvelle section de `site.css`).

**Scale/Scope**: une dizaine de comptes, quelques urgences par semaine ; 7 pages nouvelles (notifications, appareils, envoi d'urgence, fiche de l'urgence, délai d'alerte, service worker, fragment de la pastille), 8 retouchées (en-tête, tableau de bord, fiche du bureau, fiche du technicien, « Mon planning », planning jour, semaine et mois, Profil, onglets de Paramètres) ; 2 sous-commandes du serveur ; 2 unités systemd ; 2 commandes Django.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-210 à D-219) | OK |
| II. Simplicité et réversibilité | Une app de plus, cinq tables retirables ; pas de service permanent ni de file d'attente (minuteur et conteneur éphémère, comme la relève des bons) ; aucune dépendance nouvelle ; service worker réduit aux notifications (rien gardé hors ligne, D-041 tenu pour le reste) | OK |
| III. Sécurité et confidentialité | Texte minimal et chiffré vers les appareils ; adresses d'envoi limitées aux services connus (SSRF) ; clé privée seulement sur le serveur ; droits côté serveur et tests négatifs (proposition reçue, ouverte) ; aucune notification pour son propre geste ; effacement à 90 jours ; modèle de menaces mis à jour (TM-021 à TM-024) | OK |
| IV. Tests et CI | Valeurs de test de la RFC, concurrence, horloge, faux service de notification, négatifs, E2E avec axe ; inventaire des routes mis à jour (une route publique de plus : le service worker) ; aucun seuil abaissé | OK |
| V. Exploitation | Mise en place sur le serveur décrite au runbook (étape `files`, `push-setup`, mise en ligne de la version en service par le bouton) ; sans clés, tout marche sauf les notifications des appareils ; aucune recréation de service à la main | OK |

## Design

### Couches et points d'extension (D-214)

`notifications` est la dernière couche : elle lit `core`, `accounts`, `directory`, `interventions` et `staff` ; aucune app ne l'importe (`tests/test_boundaries.py`, nouvelle entrée). Comme `absences.register_removal_guard` et `closures.register` (F4), les apps du dessous exposent des registres, remplis par `NotificationsConfig.ready()` :

- `apps/interventions/extensions.py` (nouveau, sans dépendance) :
  - `register_planning_listener(fn)` ; `planning_changed(intervention, before, after, actor, cause=None)` appelé, avant la fin de la transaction, par le cœur de planification commun de `services.py` (celui de `plan_intervention` et de `plan_urgent`, R2) et par `billing.apply`, avec deux `PlanningSnapshot` (statut, rendez-vous, ensemble des intervenants) ; `cause` dit explicitement qu'une urgence est à l'origine du changement (`"urgent"`, R6) ; un auditeur qui lève fait échouer l'enregistrement (cohérence : pas de planning sans sa notification).
  - `register_urgent_states(fn)` ; `urgent_states(interventions) -> {pk: UrgentState}` (texte, ton, rang) pour le tableau de bord, le planning (jour, semaine, mois), « Mon planning » et les fiches (FR-023).
  - `register_detail_box(fn)` ; `detail_boxes(request, intervention) -> list[Box]` (gabarit et contexte) pour l'encadré de l'urgence et le bouton « Envoyer en urgence » sur la fiche du bureau, et pour l'encadré sur celle du technicien.
- `apps/staff/notify.py` : `register(fn)` ; `notify_leave_decision` appelle chaque auditeur et journalise une erreur sans la propager (la transaction est déjà validée, D-188).
- Gabarits : ceux du dessous nomment des routes de `notifications` seulement dans une liste fermée (`base.html` : cloche ; `profile.html` : appareils ; `core/sections.py` : onglet du délai), vérifiée comme les liens vers `staff` ; le bouton « Envoyer en urgence » vient de l'encadré inscrit, aucun gabarit d'`interventions` ne nomme une route de `notifications`.
- Absences : nouvelle lecture `absences.away_at(day, minute)` dans `apps/interventions/absences.py` (intervenants absents à une heure donnée), qui reprend la coupure de midi d'`appointments.py` ; seul endroit qui dit si une demi-journée couvre une heure.

### Notifications et pastille (D-216)

- `apps/notifications/services.py` est le seul module qui crée des notifications : `notify(recipients, kind, *, intervention=None, dispatch=None, leave=None, facts=None, actor)` écarte l'auteur (FR-009) et les comptes inactifs, compose le texte de la cloche à partir de la table `KINDS` de `models.py` (pour chaque type : libellé de la cloche, texte de l'appareil, règle du lien ; une seule table pour les deux textes), crée les lignes dans sa propre transaction (aussi quand il est appelé après une validation, comme pour les congés) et programme l'envoi aux appareils après la validation (`transaction.on_commit` → `push.start`, R12).
- Pastille : processeur de contexte `notifications.context_processors.bell` (`nav_unread`, compte paresseux, compte connecté seulement) ; dans `base.html`, la cloche mène à `notifications:list` et porte un point rouge avec le nombre (« 9+ ») et le texte caché « 3 notifications non lues ». `bell.js` relit le nombre (`notifications:bell`, réponse JSON `{"unread": n, "badge": …, "spoken": …}` : le texte du point et le texte caché viennent du serveur, comme dans `base.html`) toutes les 60 s **seulement si la page est visible**, et aussitôt quand elle redevient visible. Cette requête ne prolonge jamais la session : la vue la marque passive (`accounts.sessions.passive`) et l'intergiciel de session du projet (`apps.accounts.middleware.SessionMiddleware`, sous-classe de celui de Django, à sa place dans `MIDDLEWARE`) ne l'enregistre pas quand rien n'y a changé ; seule une vraie page compte comme une utilisation (`SESSION_SAVE_EVERY_REQUEST`, expiration après 7 jours sans utilisation, R17). Appel `fetch(…, {redirect: "manual"})` : un `XMLHttpRequest` (donc `htmx.ajax`) suit toujours une redirection (R7) ; le nombre et le texte caché changent par `textContent` ; une redirection (session expirée) ou une erreur garde l'ancienne pastille (jamais la page de connexion dans l'en-tête), la page suivante mène à la connexion.
- Liste : 50 par page, plus récentes d'abord ; chaque ligne : type, numéro, objet (ou son remplaçant), adresse courte et heure, lus à l'affichage **seulement si la personne voit encore l'intervention** (`interventions_visible_to`, ou la fiche réduite d'une proposition ouverte) ; sinon le texte gardé, sans lien (FR-013).
- Ouvrir (`/notifications/<id>/`) : marque lue, puis redirige vers la page liée si l'accès existe encore (fiche du bureau ou du technicien, fiche de l'urgence, page des congés), sinon affiche la notification seule. « Tout marquer comme lu » en `POST`.

### Envoi vers les appareils (D-210, D-218)

- `webpush.py` : `encrypt(payload, p256dh, auth, *, salt=None, server_key=None)` (RFC 8291, un enregistrement de 4096 octets), `vapid_header(endpoint, private_key, public_key, subject, now)` (RFC 8292, JWT ES256 signé de façon déterministe, RFC 6979 ; `exp` = début de l'heure en cours + 12 h : le même jeton pendant une heure dans chaque processus, car Apple demande de ne pas le renouveler plus d'une fois par heure, R8), `check_endpoint(url)` (research.md R2). Pur, sans base ni réseau ; testé contre l'annexe A de la RFC 8291.
- `push.py` : `deliver(devices, kind, number)` construit le texte par `push_text(kind, number)` depuis la table `KINDS` (type et numéro seulement : « Urgence n° 2026-0142 »), l'adresse d'ouverture (`/notifications/<id>/`), chiffre et poste en parallèle (8 fils, 5 s chacun, 8 s en tout) par un transport remplaçable dans les tests ; 404 et 410 retirent l'appareil ; met à jour `last_success_at` ou `last_failure_at` ; ne journalise que des nombres. Sans clés : rien n'est envoyé, sans erreur. `start(notification_ids)`, appelé après la validation, lance un fil d'exécution court (non démon) qui appelle `deliver` puis ferme sa connexion à la base : la réponse de la page part sans attendre les services de notification, même lents ou en panne (R12). Un processus de gunicorn attend ce fil avant de s'arrêter (arrêt propre en 120 s, Docker en 130 s, `deploy/compose.yaml:60`) ; la commande de la minute appelle `deliver` elle-même.
- Activation (page `notifications:devices`, script `devices.js`) : détection (service worker, `PushManager`, iPhone hors écran d'accueil, autorisation refusée) et inscription du service worker (`navigator.serviceWorker.register("/sw.js")`) dès l'ouverture de la page ; au toucher du bouton, `pushManager.subscribe({userVisibleOnly: true, applicationServerKey})` (clé publique en attribut de la page) est appelé tout de suite, sans attente avant lui : il demande lui-même l'autorisation, et Apple exige l'abonnement depuis le geste (R9) ; puis `POST` JSON (4 ko au plus, jeton CSRF en en-tête) vers `notifications:subscribe` : adresse et clés contrôlées, appareil créé ou repris (un abonnement = un compte), 10 appareils au plus par compte (le plus ancien est retiré), notification d'essai envoyée. Nom lisible tiré de l'en-tête `User-Agent` (« Safari sur iPhone »). La notification d'essai ne va pas dans la cloche.
- Service worker (D-213) : `/sw.js`, vue publique (seule route publique ajoutée à l'inventaire, `tests/test_access_inventory.py`), sans aucune donnée. Gestionnaires `push` (titre « Fildeau », texte reçu, étiquette, icône du site) et `notificationclick` (ouvre ou met au premier plan l'adresse reçue, refusée si elle n'est pas sur le site). Le gestionnaire `push` affiche toujours une notification, même sans texte lisible (« Nouvelle notification ») : Safari retire l'autorisation d'un site dont un envoi n'affiche rien, Chrome en montre une à sa façon. Aucun gestionnaire `fetch`, aucun cache : D-041 reste vrai pour les pages.
- Compte désactivé (FR-007, FR-022) : un récepteur `post_save` sur l'utilisateur (comme `staff/signals.py`) retire ses appareils et déclenche aussitôt l'alerte des urgences qui l'attendaient, par la fonction de la tâche de la minute (`urgent.fire_alerts`, une seule façon d'alerter). Il ne fait rien pour un compte actif (aucune requête à chaque connexion, qui enregistre `last_login`) ; pour un compte inactif, retrait et alerte sont sans effet la deuxième fois (R19).

### Clés VAPID (D-211)

- `manage.py push_keys` crée une paire P-256 et l'écrit sur sa sortie (`FILDEAU_PUSH_PUBLIC_KEY=…`, `FILDEAU_PUSH_PRIVATE_KEY=…`) ; `--check` dit seulement si l'environnement en a une paire valide.
- `fildeau push-setup` la fait créer par l'application en service (`compose exec -T app python manage.py push_keys` : la sortie d'un `exec` ne va pas au journal du conteneur, alors que celle de `compose run` passe par le pilote de journal, R10 ; sortie lue par un tube, jamais affichée ni journalisée, même en cas d'échec ; refusée pendant une opération), l'écrit dans `config/push.env` (0600, `write_private`) et refuse s'il existe déjà (changer de clé rendrait muets les appareils activés : retirer le fichier à la main d'abord, runbook) ; puis vérifie qu'un nouveau conteneur de l'application lit une paire valide (`compose run --rm --no-deps -T app python manage.py push_keys --check` → `RESULT push keys ok`, R16).
- `deploy/compose.yaml` : `env_file` de `x-app` = `/srv/fildeau/config/push.env` avec `required: false` (Docker Compose 2.24 ou plus récent) ; les deux noms ne figurent pas dans `environment` (qui l'emporterait). Chaque conteneur de l'application, quelle que soit la commande `docker compose` qui le crée (mise en ligne, tâche de la minute, relève des bons, `fildeau compose`), lit les clés lui-même : `fildeau.py` ne les transmet jamais, aucune commande ne peut les oublier, et la clé n'est jamais dans un argument (R16). Les conteneurs de répétition (`docker run` sur une base temporaire) ne les ont pas : une répétition n'envoie rien.
- Réglages Django : `FILDEAU_PUSH_*` lus à l'environnement ; sujet du JWT : la première origine `https` de `CSRF_TRUSTED_ORIGINS` (`https://<domaine>` sur le serveur, jamais écrit dans le dépôt) ; sans elle (instance locale), les notifications des appareils restent « pas encore prêtes », comme sans clés.

### Changements importants du planning (FR-010 à FR-013, D-214)

Auditeur `planning.on_change(intervention, before, after, actor, cause)` :

- intervenants ajoutés → `assigned` (jour et heures) ; retirés → `removed` (sans lien vers la fiche, FR-013) ; gardés : rendez-vous changé → `moved`, passage à « Annulée » → `cancelled` (sans motif), « Terminée » → « En cours » (`reopen`) ou « Annulée » → « À planifier » (`reactivate`) → `reopened` ;
- une notification par intervenant et par enregistrement, du type le plus fort, texte qui résume (FR-011) ; rien pour l'auteur (FR-009) ni pour les autres changements (FR-012 : `update_request`, pièces jointes, heures, statuts de facturation ne passent pas par l'auditeur ou n'y changent rien) ;
- quand `cause` vaut `"urgent"` (envoi désigné ou prise, R6), l'intervenant désigné ou le preneur ne reçoit pas `assigned`/`moved` (il reçoit l'urgence) et aucun envoi n'est fermé ; les intervenants remplacés reçoivent `removed` (FR-016, FR-018) ;
- sans cette cause, l'auditeur demande à `urgent.py` (seul module qui écrit les envois, R1) de fermer une proposition à l'équipe encore ouverte (« n'est plus proposée ») quand le bureau planifie lui-même l'intervention, un envoi désigné ou pris quand son intervenant en est retiré (D-217), et tout envoi ouvert quand le bureau l'annule ou la termine (R5).

### Envoi d'urgence (`urgent.py`, D-217)

- `send_designated(intervention, *, worker, start, duration, message, version, actor)` et `propose_to_team(intervention, *, duration, message, version, actor)` : `check_office`, puis `interventions.services.mark_urgent(intervention, version=version, actor=actor)` (nouveau) : intervention verrouillée en premier, contrôle de version de la V1 (une seule fois), statut permis (FR-014), priorité « Urgente » et `version` augmentée, journalisé ; il rend la ligne verrouillée. La version change même si la priorité était déjà « Urgente » : un formulaire de modification ouvert avant l'envoi reçoit « modifiée entre-temps » au lieu de remettre l'ancienne priorité (`update_request` écrit la priorité du formulaire, `apps/interventions/services.py:262`, R15). Puis l'envoi ouvert est verrouillé (même ordre des verrous partout, R4) et passé à `replaced` (contrainte unique : une seule ouverte), puis :
  - désigné : `interventions.services.plan_urgent(current, …)` sur la ligne déjà verrouillée (le cœur commun de `plan_intervention`, sans `check_office` ni second contrôle de version, avec `cause="urgent"` ; R2, R15) : aujourd'hui, créneau « Heures précises », début arrondi aux 5 minutes (vers le bas), fin = début + durée, au plus 23:55 (un début après 23:50 devient 23:50) ; ce seul intervenant ; notification `urgent` ; envoi à soi-même : aucune notification, état « prise en compte » aussitôt ;
  - équipe : destinataires = comptes actifs `is_field_worker` sans absence couvrant l'heure de début (`absences.away_at`, coupure de midi d'`appointments.py`), sauf l'auteur ; aucun → refusé (FR-017) ; ni rendez-vous ni intervenants touchés ; notification `urgent_offer`.
- Réponses : `answer(dispatch, *, actor, accept, reason)` (désigné seulement, une fois ; `urgent_ack` à qui a envoyé, `urgent_declined` à tout le bureau) ; `take(dispatch, *, actor)` : intervention verrouillée d'abord, puis l'envoi (`select_for_update`, R4), état relu, destinataire vérifié, puis `interventions.services.plan_urgent` (le même cœur commun, sans `check_office` ni contrôle de version, avec `cause="urgent"` ; appelé seulement par `urgent.py`, après ses contrôles, ce que vérifie le test des frontières ; R2), `urgent_taken` à qui a proposé ; sinon « Déjà prise par <nom> » ou « n'est plus proposée », sans rien changer (FR-018, SC-002).
- Bureau : `resend` (envoi ou proposition en attente : mêmes destinataires, ou pour l'équipe les disponibles du moment ; délai relancé, `alerted_at` vidé), `withdraw` (proposition ouverte), « Envoyer à quelqu'un d'autre » = nouvel envoi désigné (FR-020). Tout est journalisé (`core.audit.record`, actions `urgence.*`).
- Formulaire (FR-015) : mode, intervenant (pour chacun : absences du jour, interventions à cette heure, appareil actif, téléphone professionnel de `staff.Employee` en lien d'appel), début (maintenant arrondi), durée (30 min, 1 h, 1 h 30, 2 h, 3 h, 4 h, 6 h ou 8 h ; 1 h par défaut), message (200) ; rappel du rendez-vous et des intervenants qui seront remplacés ; « Proposer à l'équipe » absent pour une « Planifiée » (FR-014).
- État affiché (FR-023, `urgent_states`) : « Envoyée à <nom> · 14:02 », « Proposée à l'équipe · 14:02 », « Prise en compte par <nom> à 14:05 », « Prise par <nom> à 14:05 », « Refusée par <nom> », « Sans réponse » (attente au-delà de `alert_due_at`, calculé) ; seulement tant que l'intervention est dans `services.PLANNABLE` (R5) ; un mot, pas une couleur seule. Ordre du bloc du tableau de bord (FR-024) : sans réponse et refusées, puis en attente, puis urgentes sans envoi, puis prises.
- Délai d'alerte (D-219) : `NotificationSettings` (une ligne, 10 minutes par défaut), page `notifications:settings` (Direction), onglet « Notifications » des Paramètres ; chaque envoi garde le délai de son départ.

### Alerte au bureau (`urgent.py`, D-212)

`urgent.fire_due_alerts(now)` (R1 : `urgent.py` est le seul module qui écrit les envois) : envois en attente (`sent`, `proposed`), sans alerte, échus (`alert_due_at ≤ now`) ou dont l'intervenant désigné est inactif, dont l'intervention est encore « À planifier », « Planifiée » ou « À poursuivre » (une « En cours » a quelqu'un sur place) ; chacun dans sa transaction, verrouillé avec `skip_locked`, `alerted_at` noté avec la création des notifications `urgent_unanswered` pour chaque compte actif du bureau (FR-021), par `fire_alerts(dispatches, now)`, que le récepteur de désactivation appelle aussi (FR-022). La même passe ferme, avec `skip_locked`, les envois encore ouverts d'une intervention sortie de `services.PLANNABLE` (terminée par le technicien, par exemple : ce passage ne touche pas l'auditeur, R5). Appelée par `manage.py notifications_tick` (une ligne `RESULT`), lancé chaque minute par `fildeau-notifications.timer` (`fildeau notifications-tick`, conteneur éphémère de la version en service ; une version en service sans la commande, après un retour arrière, donne `absent` sans échec).

- Pendant une sauvegarde, une mise en ligne ou un retour arrière, la passe a lieu comme d'habitude (R13) : la version en service lit une base dont les migrations lui restent compatibles (D-071), chaque envoi a sa transaction et `skip_locked`, et la sauvegarde ne compare que les fichiers avant et après (le dump est cohérent par lui-même, `deploy/bin/fildeau.py:1114`) ; seule la page de maintenance (`state/switch/maintenance` : mise en ligne avec maintenance, première mise en ligne en échec, restauration réelle du runbook) la remet à la minute suivante (`skipped`). Contrairement à la relève des bons, une alerte urgente ne peut pas attendre la fin d'une opération.
- Chaque passe faite, remise pour la maintenance ou `absent` note son heure dans `state/notifications-tick` ; la surveillance (`fildeau watch`, D-120, D-121) gagne un motif « notifications » : alerte quand cette heure a plus de 10 minutes (minuteur arrêté, commande en échec à chaque passe), rien tant que le minuteur n'a jamais tourné (R14).

### Congés (D-215)

Auditeur de `staff.notify` : `request` et `cancel` (par l'employé) → la Direction active ; `add`, `accept`, `refuse`, `withdraw` → l'employé ; jamais l'auteur. Texte de la cloche : type, prénom et initiale de l'employé pour la Direction, dates ; vers l'appareil : le type seulement.

### Droits (FR-026, SC-006)

- Pages `office` : envoi, renvoi, retrait ; `direction` : délai ; tout le reste : compte connecté, et seulement ses propres notifications et appareils (404 sinon).
- Fiche de l'urgence (`/urgences/<id>/`) : seulement pour un destinataire de l'envoi (`recipients`) ; ouverte → fiche réduite (numéro, objet, adresse, description, début, durée, message), sans prix, facturation, contacts, pièces jointes ni journal ; fermée → « Prise par <nom> » ou « n'est plus proposée » ; 404 pour les autres. Le bureau y est renvoyé vers la fiche complète.
- Réponses : `answer` pour l'intervenant désigné, `take` pour un destinataire d'une proposition, chacun contrôlé par le serveur ; tests négatifs pour chaque cas.

### Écrans (système de design des parties C1 et C2)

- En-tête : point rouge de la cloche (maquettes s1-13 et s1-07), au bureau comme au téléphone.
- Tableau de bord : le bloc « Interventions urgentes (n) » existant garde sa forme (M4) ; la pastille « Urgent » laisse la place à l'état de l'urgence quand il y a un envoi.
- Téléphone (style C2) : cartes pour la liste des notifications, la fiche de l'urgence (boutons pleine largeur « J'ai pris connaissance », « Je ne peux pas », « Je la prends »), l'encadré en tête de « Mon planning ».
- Bureau : formulaire d'envoi en cartes (choix de l'intervenant en rangées), page des appareils, page du délai.
- Nouvelles règles dans une section « Notifications et urgences (F2) » à la fin de `site.css`, classes préfixées `ntf-` et `urg-`.

### Conservation (FR-008)

`NotificationsConfig.purge_expired()` efface les notifications de plus de 90 jours et les appareils des comptes inactifs ; appelé par la purge de nuit (D-177). Les envois d'urgence restent avec l'intervention.

## Project Structure

### Documentation (this feature)

```text
specs/004-notifications-urgences/
├── spec.md
├── plan.md              # ce fichier
├── research.md          # R1 à R9 : envoi, adresses, moment, clés, tâche, iPhone, service worker, concurrence, pastille
├── data-model.md
├── quickstart.md
├── contracts/routes.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
apps/notifications/
├── apps.py                  # NotificationsConfig : registres, purge_expired, récepteur post_save
├── models.py                # Notification, Device, UrgentDispatch, NotificationSettings ; table KINDS
├── migrations/0001_initial.py
├── services.py              # seul à créer des notifications ; lecture de la liste et de la pastille
├── webpush.py               # RFC 8291, RFC 8292, contrôle des adresses
├── push.py                  # envoi parallèle, transport remplaçable, textes vers les appareils
├── planning.py              # auditeur des changements importants (appelle urgent.py pour les envois)
├── urgent.py                # seul à écrire les envois : envois, réponses, prise, renvoi, retrait, alerte, fermeture, états affichés
├── leave.py                 # auditeur des congés
├── context_processors.py, forms.py, views.py, urls.py
├── management/commands/notifications_tick.py, push_keys.py
├── static/notifications/    # sw.js (servi à la racine par une vue), devices.js, bell.js
└── templates/notifications/ # liste, pastille, appareils, envoi, fiche de l'urgence, délai, encadrés
apps/interventions/extensions.py                  # registres (nouveau)
apps/interventions/services.py, billing.py         # cœur de planification commun, appels des auditeurs ; mark_urgent, plan_urgent
apps/interventions/absences.py                     # away_at (absents à une heure donnée)
apps/interventions/planning.py, views*.py          # états des urgences au tableau de bord, au planning, sur les fiches
apps/interventions/templates/interventions/        # home, detail, field/detail, field/_entry, planning (marques et encadrés inscrits, sans route de notifications)
apps/staff/notify.py                               # register, appel des auditeurs
apps/core/templates/base.html, core/sections.py, core/urls_soon.py   # cloche, onglet, page « bientôt » retirée
apps/accounts/templates/accounts/profile.html       # lien vers les appareils
apps/accounts/middleware.py, apps/accounts/sessions.py   # session non prolongée par une requête passive (R17)
config/settings.py, config/urls.py                  # app, processeur de contexte, routes, réglages FILDEAU_PUSH_*, intergiciel de session
deploy/bin/fildeau.py, deploy/compose.yaml, deploy/server/bootstrap.sh
deploy/systemd/fildeau-notifications.{service,timer}
tests/notifications/          # chiffrement, envoi, services, urgences, alertes, droits, vues, concurrence
tests/ops/test_notifications.py
tests/e2e/test_notifications.py
```

**Structure Decision**: nouvelle app `notifications` en dernière couche ; les apps du dessous l'ignorent et l'appellent par des registres (D-214), comme `staff` pour les absences. L'envoi d'urgence vit dans `notifications` (backlog : ne pas migrer `interventions` en même temps que F1) ; `interventions` reçoit deux services (`mark_urgent`, `plan_urgent`), la lecture `absences.away_at` et ses registres, sans migration.

## Rollout

1. Fusion et mise en ligne automatiques (D-078) : la migration crée cinq tables (compatible, D-071) ; la cloche, les changements importants, les urgences et leurs états marchent aussitôt ; l'alerte au bureau attend le minuteur, les notifications des appareils attendent les clés.
2. Étape sur le serveur, par la session principale (runbook, « Notifications ») : `docker compose version` (2.24 ou plus récent, pour l'`env_file` facultatif, R16) ; `bootstrap.sh files` (nouvelles unités et commande `fildeau`, minuteur activé, aucun service recréé) ; `fildeau push-setup` (avec sa vérification) ; puis le bouton « Déployer le dev partagé », action `deploy` de la version en service (remplacement progressif, sans coupure) pour que l'application lise les clés. Possible pendant les heures de travail : aucune recréation à la main.
3. Retour arrière : une version précédente ne lit ni n'écrit les cinq tables, mais leurs clés étrangères restent dans la base (Django 5.2 ne pose pas d'action de suppression en base : il l'applique lui-même). Seule conséquence connue : la purge de nuit des congés de cette version échouerait sur un congé encore nommé par une notification (congé fini depuis plus que la durée de conservation choisie, donc rare), sans effet pour les utilisateurs ; elle reprend avec la version suivante (runbook, R18). `systemctl disable --now fildeau-notifications.timer` arrête l'alerte ; retirer `config/push.env` arrête les notifications des appareils à la mise en ligne suivante.

## Complexity Tracking

| Écart | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Chiffrement et signature écrits sur `cryptography` | Le protocole impose ce chiffrement ; une centaine de lignes vérifiées par les valeurs de la RFC évitent quatre dépendances (dont `aiohttp`) | `pywebpush` (dépendances lourdes) ; `http-ece` et `py-vapid` (deux dépendances, dont une publiée la veille) |
| Registres dans `interventions` et `staff` | Les notifications doivent connaître le planning sans que le planning importe `notifications` (frontières des couches) | Importer `notifications` depuis `interventions` : dépendance circulaire refusée par `tests/test_boundaries.py` |
| Une route publique de plus (`/sw.js`) | Le navigateur relit le service worker sans session (mise à jour), une redirection vers la connexion le casserait | Fichier statique sous `/static/` : portée limitée à `/static/`, les notifications n'ouvriraient pas les pages |
| Minuteur chaque minute | L'alerte au bureau doit partir même quand personne n'a l'application ouverte | Calcul à l'affichage seulement : aucune alerte sans page ouverte |
| Fil d'exécution court après la validation (R12) | Une page du planning ne doit pas attendre jusqu'à 8 s un service de notification lent ou en panne | Envoi dans la requête : attente sur chaque enregistrement qui notifie ; file d'attente et service permanent : un conteneur de plus à remplacer à chaque mise en ligne |
| Intergiciel de session du projet (R17) | La pastille relue chaque minute ne doit pas garder une session ouverte sans fin | Garder celui de Django : une page laissée visible repousserait l'expiration après 7 jours sans utilisation jusqu'à la limite de 30 jours |

## Revue technique GStack (plan-eng-review, 18.12.2026)

Cible fixe : `specs/004-notifications-urgences/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`, `tasks.md`), nommée dans l'appel de la revue ; branche `f2-notifications-urgences`, F1 déjà fusionné dedans (`209021f`). Fichier de rapport : ce plan. Consigne du lot (session parente, 18.12.2026) : JP injoignable, l'agent prend les options recommandées et les consigne ; chaque choix ci-dessous est une décision automatique autorisée, « à valider au premier usage ».

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : recherche par l'hôte. La page d'Apple sur les notifications web, illisible pendant la recherche, a été lue pendant la revue (version Markdown de la documentation d'Apple, 18.12.2026) ; contenu traité comme non fiable, repris en research.md R2, R3, R4 et R6.
- Design doc : aucun (`No design doc found`), aucun plan CEO. **D1** (sélecteur, préférence automatique) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : la spécification et ses clarifications tranchées tiennent lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours.
- Leçons antérieures (10 chargées) : **Prior learning applied: half-day-rule-vs-company-hours (confidence 8/10, from 2026-12-13)** : les destinataires d'une proposition passent par `absences.away_at`, qui reprend la coupure de midi des rendez-vous (`NOON`, `apps/interventions/appointments.py:18`) ; aucune règle de demi-journée nouvelle. **Prior learning applied: plan-reality-number-receipts (confidence 8/10, from 2026-12-18)** : chaque nombre de la ligne `numbers` a son propre `path:line`.
- Historique des chemins touchés (`git log`) : 49 commits sur `services.py`, `billing.py`, `absences.py`, `fildeau.py`, `compose.yaml`, `base.html` et `staff/notify.py`, aucun retour arrière. `main` a avancé pendant la revue (PR 38, look D-201 et D-202 ; PR 39, tests E2E de T1) sans toucher les fichiers du plan, sauf `docs/project/decisions.md` et `docs/plans/current.md` : `origin/main` est fusionné avant le code.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Registre inscrit par une couche du dessus | `absences.register_removal_guard`, `closures.register` (F4) | `apps/interventions/absences.py:40`, `apps/interventions/closures.py:37` |
| Point d'appel des congés (D-188) | `notify_leave_decision`, appelé après la validation | `apps/staff/notify.py:15`, `apps/staff/leave.py:104` |
| Planification : droits, verrou, version | `plan_intervention` | `apps/interventions/services.py:301`, `apps/interventions/services.py:312`, `apps/interventions/services.py:314` |
| Statuts planifiables | `PLANNABLE` | `apps/interventions/services.py:56` |
| Annulation, reprise, réouverture | `billing.apply` | `apps/interventions/billing.py:215` |
| Droits du bureau, visibilité | `check_office`, `interventions_visible_to` | `apps/interventions/access.py:14`, `apps/interventions/access.py:37` |
| Absences d'un jour, coupure de midi | `away_on`, `NOON` | `apps/interventions/absences.py:68`, `apps/interventions/appointments.py:18` |
| Bloc « Interventions urgentes (n) » | `urgent_open`, gabarit du tableau de bord | `apps/interventions/planning.py:559`, `apps/interventions/templates/interventions/home.html:24` |
| Téléphone professionnel | `Employee.work_phone` | `apps/staff/models.py:33` |
| Journal | `core.audit.record` | `apps/core/audit.py:10` |
| Chiffrement | `cryptography` (D-160) | `pyproject.toml:10` |
| Purge de la nuit par crochets | `purge_expired` des configurations | `apps/core/management/commands/purge_expired.py:32` |
| Tâche périodique en conteneur éphémère | relève des bons | `deploy/bin/fildeau.py:1541` |
| Fichier privé du serveur | `write_private` (0600) | `deploy/bin/fildeau.py:399` |
| Surveillance et alertes d'essai | `watch_once`, `alert_lines`, `TRIALS` | `deploy/bin/fildeau.py:1431`, `deploy/bin/fildeau.py:1399`, `deploy/bin/fildeau.py:103` |

**Prémisses** (chacune lue dans le code le 18.12.2026 ; aucune non vérifiée) :

| # | Prémisse | Preuve | Verdict |
|---|---|---|---|
| P1 | Une transaction par requête : `on_commit` s'exécute avant l'envoi de la réponse | `config/settings.py:133` | vrai |
| P2 | Session : 7 jours sans utilisation, enregistrée à chaque requête | `config/settings.py:170`, `config/settings.py:171` | vrai |
| P3 | Session : 30 jours au plus | `apps/accounts/middleware.py:13` | vrai |
| P4 | Connexion exigée par défaut (redirection) | `config/settings.py:94` | vrai |
| P5 | Intergiciel de session de Django en place | `config/settings.py:86` | vrai |
| P6 | CSP `default-src 'self'` | `apps/core/middleware.py:3` | vrai |
| P7 | Manifeste sans service worker (D-041) | `apps/core/templates/base.html:11` | vrai |
| P8 | La cloche mène à une page « bientôt » | `apps/core/templates/base.html:81`, `apps/core/urls_soon.py:15` | vrai |
| P9 | Rubrique « notifications » ouverte à tous | `apps/core/sections.py:63` | vrai |
| P10 | Inventaire des routes publiques | `tests/test_access_inventory.py:13` | vrai |
| P11 | `plan_intervention` contrôle le bureau, puis verrouille | `apps/interventions/services.py:312`, `apps/interventions/services.py:314` | vrai |
| P12 | `plan_intervention` contrôle la version | `apps/interventions/services.py:315` | vrai |
| P13 | `update_request` contrôle la version et écrit la priorité du formulaire | `apps/interventions/services.py:254`, `apps/interventions/services.py:262` | vrai |
| P14 | Statuts planifiables | `apps/interventions/services.py:56` | vrai |
| P15 | Reprise et réouverture par `billing.apply` | `apps/interventions/billing.py:48`, `apps/interventions/billing.py:50`, `apps/interventions/billing.py:215` | vrai |
| P16 | « Terminée » par le technicien sans `plan_intervention` ni `billing.apply` | `apps/interventions/fieldwork.py:836` | vrai |
| P17 | Version de l'intervention | `apps/interventions/models.py:144` | vrai |
| P18 | Priorité « Urgente » lue par `is_urgent` | `apps/interventions/models.py:307` | vrai |
| P19 | Bloc urgent du tableau de bord : 4 lignes | `apps/interventions/planning.py:508` | vrai |
| P20 | Registres inscrits par le dessus | `apps/interventions/absences.py:40`, `apps/interventions/closures.py:37` | vrai |
| P21 | Point d'appel des congés après la validation | `apps/staff/leave.py:104` | vrai |
| P22 | Frontières des couches et liens permis | `tests/test_boundaries.py:19`, `tests/test_boundaries.py:60`, `tests/test_boundaries.py:61` | vrai |
| P23 | Politiques d'accès | `apps/core/policies.py:22`, `apps/accounts/models.py:65` | vrai |
| P24 | Désactivation d'un compte par la Direction | `apps/accounts/views_manage.py:118` | vrai |
| P25 | Crochets de purge (précédents F3 et F4) | `apps/intake/apps.py:11`, `apps/staff/apps.py:22` | vrai |
| P26 | Purge de la nuit sans bloquer la sauvegarde | `deploy/systemd/fildeau-backup.service:15` | vrai |
| P27 | La purge des congés efface des lignes | `apps/staff/purge.py:69` | vrai |
| P28 | Gunicorn : 3 processus de 4 fils, arrêt propre en 120 s | `Dockerfile:92`, `Dockerfile:94` | vrai |
| P29 | Docker attend 130 s à l'arrêt | `deploy/compose.yaml:60` | vrai |
| P30 | La relève des bons saute pendant une opération | `deploy/bin/fildeau.py:1546` | vrai |
| P31 | La sauvegarde ne fige pas la base (dump cohérent par lui-même) | `deploy/bin/fildeau.py:1114` | vrai |
| P32 | Page de maintenance | `deploy/bin/fildeau.py:56` | vrai |
| P33 | Environnement de `docker compose` bâti à trois endroits ; répétitions par `docker run` | `deploy/bin/fildeau.py:624`, `deploy/bin/fildeau.py:1532`, `deploy/bin/fildeau.py:1975`, `deploy/bin/fildeau.py:975`, `deploy/bin/fildeau.py:1021` | vrai |
| P34 | Minuteurs activés par `bootstrap.sh files` | `deploy/server/bootstrap.sh:361` | vrai |

**Changements minimaux** : tout le contenu est demandé par le backlog (`docs/plans/backlog.md:219`) et la spécification ; aucune coupe proposée : cloche, notifications des appareils et urgences forment un seul parcours (une urgence sans notification sur l'appareil ne trouve personne à temps, SC-001).

**Complexité** : environ 70 fichiers touchés, tests et documents compris [estimated], et 11 classes nouvelles [estimated] (quatre modèles, `NotificationsConfig`, `PlanningSnapshot`, `UrgentState`, `Box`, `SessionMiddleware`, deux formulaires) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (Aside absent ; hôte) :
- Notifications web sans bibliothèque : RFC 8291 (chiffrement) et RFC 8292 (VAPID) **[Layer 1]** ; `pywebpush` et ses dépendances écartés (research.md R1).
- Apple, page lue pendant la revue **[Layer 1]** : services sous `*.push.apple.com`, jeton VAPID renouvelé au plus une fois par heure, `TTL` obligatoire, 4 ko au plus, 410 pour un abonnement expiré, abonnement depuis le geste, une notification affichée pour chaque envoi : repris par R3, R8, R9 et dans le plan.
- « Je la prends » à plusieurs : verrou de ligne (`select_for_update`) et état relu **[Layer 1]**, un seul ordre des verrous (R4).
- Tâche de la minute : minuteur systemd et conteneur éphémère, comme la relève des bons **[Layer 1]**.

**TODOS** : pas de `TODOS.md` dans le dépôt ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image) ; deux unités systemd et un changement de `deploy/compose.yaml`, installés par `bootstrap.sh files` (runbook).

**Reality rows** :

REALITY: premise-table pass 34 premises with receipts, unverified=0 apps/interventions/services.py:312
REALITY: already-done pass no notifications app nor F2 code on origin/main (fetched 2026-12-18 at b2b9629) or on this branch; the bell still points to the soon page apps/core/urls_soon.py:15
REALITY: surface-check pass fildeau push-setup and notifications-tick are free subcommand names; watch --essai exists with TRIALS as choices; /notifications/ replaces a soon route; /urgences/ and /sw.js are free deploy/bin/fildeau.py:2044
REALITY: binding-decisions pass D-041 kept for pages (service worker without fetch handler); D-071 additive migration; D-078 automatic rollout; D-095 and D-096 urgent flows; D-188 leave call point; D-160 cryptography; D-177 purge hooks; D-120 monitor motifs; gstack-decision-search empty docs/project/decisions.md:248
REALITY: numbers pass 12 request threads [measured: gunicorn flags] Dockerfile:92; 120 s graceful stop [measured: gunicorn flags] Dockerfile:94; 130 s stop grace [measured: compose] deploy/compose.yaml:60; 7 days idle session [measured: settings] config/settings.py:170; 30 days session cap [measured: middleware] apps/accounts/middleware.py:13; 4 urgent rows [measured: planning] apps/interventions/planning.py:508; 8 send threads [estimated] specs/004-notifications-urgences/plan.md:67; 5 s per device [estimated] specs/004-notifications-urgences/plan.md:67; 8 s per batch [estimated] specs/004-notifications-urgences/plan.md:67; 60 s bell refresh [estimated] specs/004-notifications-urgences/plan.md:60; 10 min alert delay [estimated] specs/004-notifications-urgences/plan.md:97; 10 min monitor threshold [estimated] specs/004-notifications-urgences/plan.md:104; 4096 bytes record [measured: RFC 8291] specs/004-notifications-urgences/plan.md:66; 4 kB subscribe body [estimated] specs/004-notifications-urgences/plan.md:68; 10 devices per account [estimated] specs/004-notifications-urgences/plan.md:68; 50 per page [estimated] specs/004-notifications-urgences/plan.md:61; 90 days retention [measured: FR-008] specs/004-notifications-urgences/spec.md:181; 20 simultaneous takes [measured: SC-002] specs/004-notifications-urgences/spec.md:229; 1440 tick containers per day [estimated] specs/004-notifications-urgences/plan.md:101; 70 files [estimated] specs/004-notifications-urgences/plan.md:128; 11 new classes [estimated] specs/004-notifications-urgences/plan.md:128
REALITY: deferred-asks pass backlog F2 fully planned; JP's part stays real phones at first use and the parent session runs the server step docs/plans/backlog.md:219
REALITY: pr-count pass no ship-policy file; one PR specs/004-notifications-urgences/tasks.md:1

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Aucune coupe de fonctionnalité proposée (voir « Changements minimaux »).
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement — `urgent.py` (envois, réponses, prise, renvoi, retrait) et `alerts.py` (alerte au bureau, fermeture), qui écrivent tous deux les états des envois ; B) Smaller arrangement (recommended) — `alerts.py` fondu dans `urgent.py`, seul module qui écrit les envois : un module de moins, un seul ordre des verrous, une seule règle par état. Pending remedies not decided here: R2–R11. Décision automatique → **B) Smaller arrangement** (R1).

**Scope record** : feature answers: none (aucune coupe) ; structure: B + D2 (auto-decided) ; accepted scope: US1 à US7, FR-001 à FR-030 ; pending remedies: none (R2 à R11 décidés ci-dessous).

**C. Constats du Step 0** :

1. [INFORMATIONAL] (confidence: 8/10) plan d'origine, « Project Structure » — `alerts.py` et `urgent.py` écrivaient tous deux `UrgentDispatch` (drapeau « propriété partagée ») → R1 (D2, B).

Dispositions : 1 accepté (R1, D2, B). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** : (A, retenue) application `notifications` en dernière couche, appelée par des registres inscrits au démarrage (`extensions.py` d'`interventions`, `staff.notify`) ; (B) appels directs de `notifications` depuis `interventions` et `staff`. B est refusée par les frontières des couches (`tests/test_boundaries.py:19`) et lierait la V1 aux notifications ; A garde derrière trois registres (`planning_changed`, `urgent_states`, `detail_boxes`) tout ce que le planning doit savoir des urgences : interface petite pour beaucoup de comportement.

**Drapeaux** : (2) fuite d'information — textes de la cloche et de l'appareil tirés d'une seule table `KINDS` ; (5) propriété partagée — R1 ; (6) deux façons — R2 (planification), `fire_alerts` (une seule façon d'alerter) ; (7) internes importables — `plan_urgent` appelé seulement par `urgent.py`, vérifié par le test des frontières ; (8) liste tenue à la main — routes de `notifications` nommées par les gabarits du dessous dans une liste fermée (cloche, appareils, onglet), plus courte une fois le bouton « Envoyer en urgence » passé dans l'encadré inscrit. Aucun autre drapeau.

**Constats** :

1. [INFORMATIONAL] (confidence: 9/10) `apps/interventions/services.py:312` — `check_office(actor)` : un technicien qui prend une urgence ne passe pas ce contrôle ; une seconde fonction de planification recopierait créneau, intervenants et journal (drapeau « deux façons ») → R2.
2. [INFORMATIONAL] (confidence: 9/10) research.md R2 (liste d'origine) — un seul hôte d'Apple dans la liste des services : Apple demande d'autoriser `*.push.apple.com` ; un iPhone serait refusé → R3.
3. [CRITICAL] (confidence: 8/10) plan d'origine, « Réponses » — `take` verrouillait l'envoi puis l'intervention, alors que l'envoi, le renvoi et le retrait verrouillent l'intervention (`apps/interventions/services.py:314`) puis l'envoi : deux ordres opposés, interblocage possible, une des deux requêtes en erreur → R4.
4. [INFORMATIONAL] (confidence: 8/10) `apps/interventions/fieldwork.py:836` — `_set_status(current, Status.TERMINEE, actor)` : la fin d'une intervention par le technicien ne passe ni par `plan_intervention` ni par `billing.apply` ; l'envoi resterait ouvert et la fiche montrerait encore « Envoyée à … » → R5.
5. [INFORMATIONAL] (confidence: 7/10) plan d'origine, « Changements importants » — l'auditeur devinait qu'un changement venait d'une urgence par l'envoi ouvert de l'intervention, ce qui dépend de l'ordre des écritures → R6.
6. [INFORMATIONAL] (confidence: 8/10) `deploy/compose.yaml:16` — `driver: local` : la sortie d'un conteneur lancé par `compose run` passe par le pilote de journal ; la clé privée y passerait → R10.

Échec réaliste par chemin nouveau : service de notification lent → la page n'attend pas (R12) ; deux « Je la prends » → une seule prise (test) ; intervention terminée par le technicien → envoi fermé par la passe de la minute (test) ; passe de la minute en échec → motif « notifications » de la surveillance (R14) ; clés absentes → la cloche et les urgences marchent, les appareils restent « pas encore prêts » (test).

Dispositions : 1 accepté (R2, D3, A) ; 2 accepté (R3, D4, A) ; 3 accepté (R4, D5, A) ; 4 accepté (R5, D6, A) ; 5 accepté (R6, D7, A) ; 6 accepté (R10, D11, A).

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 8/10) `config/settings.py:94` — `LoginRequiredMiddleware` : après expiration de la session, la pastille relue par `htmx.ajax` (un `XMLHttpRequest`, qui suit toujours les redirections) mettrait la page de connexion dans l'en-tête → R7.
2. [INFORMATIONAL] (confidence: 8/10) page d'Apple (lue le 18.12.2026) — un jeton VAPID signé à chaque envoi (signature ECDSA aléatoire) contredit « pas plus d'un renouvellement par heure » → R8.
3. [INFORMATIONAL] (confidence: 8/10) page d'Apple — l'abonnement doit partir du gestionnaire du geste ; le plan d'origine attendait l'autorisation et la clé avant `subscribe` → R9.

Réutilisation : aucune extraction de code commun hors R2 (le cœur de planification a deux appelants réels). Amendements sans question (corrections de fait ou suites directes d'une décision) : le service worker affiche toujours une notification (Apple, Safari) ; `fire_alerts` partagé par la passe et la désactivation ; `absences.away_at` (leçon antérieure) ; bouton « Envoyer en urgence » dans l'encadré inscrit ; table `KINDS` ; `notify` dans sa propre transaction ; sujet du JWT tiré de `CSRF_TRUSTED_ORIGINS` (`config/settings.py:55`), sans lui pas d'envoi ; liste fermée des routes nommées par le dessous raccourcie.

Dispositions : 1 accepté (R7, D8, A) ; 2 accepté (R8, D9, A) ; 3 accepté (R9, D10, A).

### 3. Tests

Cadre : pytest + pytest-django (PostgreSQL éphémère), Playwright pour les E2E (`pyproject.toml`, `tests/e2e/`), tests d'exploitation (`tests/ops/`).

```
CODE PATHS                                                  USER FLOWS
[+] notifications.webpush                                   [+] Urgence désignée
  ├── [GAP] RFC 8291 annexe A octet par octet, aller-retour   ├── [GAP] [→E2E] (browser) trois gestes, « J'ai pris connaissance » (SC-001)
  ├── [GAP] JWT vérifié, même jeton pendant l'heure (R8)      └── [GAP] refus → tout le bureau
  └── [GAP] adresses : services connus, suffixe Apple (R3)  [+] Proposition à l'équipe
[+] notifications.push                                        └── [GAP] [→E2E] (browser) « Je la prends », « Déjà prise par »
  ├── [GAP] 201, 404, 410, autre ; délais ; sans clés       [+] Cloche
  ├── [GAP] texte reçu = type et numéro (SC-004)              ├── [GAP] 3 → 2 → aucune ; 404 sur celle d'un autre
  └── [GAP] start : la page part avant la fin (R12)           └── [GAP] [→E2E] (browser) session expirée : ancienne pastille gardée
[+] notifications.services.notify                           [+] Appareil
  └── [GAP] auteur et inactifs écartés, KINDS                 └── [GAP] [→E2E] (browser) envoi reçu par le service worker (CDP), notification affichée
[+] notifications.urgent                                    [+] Droits
  ├── [GAP] envoi désigné : statuts, version, remplacés       └── [GAP] 403 technicien (envoi, renvoi, retrait) ; 404 fiche réduite
  ├── [GAP] proposition : away_at, aucun destinataire       [+] Congés
  ├── [GAP] 20 « Je la prends » simultanés (SC-002)           └── [GAP] demande → Direction ; décision → employé
  ├── [GAP] prise contre renvoi, retrait, envoi (R4)        [+] Conservation
  ├── [GAP] alerte échue, une seule fois, horloge `now`       └── [GAP] 90 jours ; appareils des comptes inactifs
  ├── [GAP] terminée par le technicien : envoi fermé (R5)
  └── [GAP] compte désactivé : alerte aussitôt, une fois (R19)
[+] notifications.planning (auditeur)
  ├── [GAP] affecté, retiré, déplacé, annulé, rouvert
  └── [GAP] cause « urgent » (R6)
[+] interventions (cœur commun, billing.apply, tableau de bord)
  └── [★★★ TESTED] règles de la V1 et de 002 — tests/interventions/ (contrat R11)
[+] accounts.SessionMiddleware
  └── [GAP] pastille passive, vraie page qui prolonge (R17)
[+] fildeau push-setup, notifications-tick, watch
  ├── [GAP] clés jamais affichées ; exec ; --check (R10, R16)
  ├── [GAP] passe pendant une opération ; remise en maintenance (R13)
  └── [GAP] motif « notifications » après 10 minutes (R14)

COVERAGE: 1/30 paths tested (3 %) | Code paths: 1/21 | User flows: 0/9
QUALITY: ★★★:1 | GAPS: 29 (4 E2E)
```

Constat de la section :

1. [CRITICAL] (confidence: 8/10, risque de régression) `apps/interventions/services.py:301` — `def plan_intervention(…)` : le cœur commun en est extrait, `billing.apply` appelle l'auditeur, le tableau de bord et le planning affichent les états ; les règles de la V1 et de 002 doivent rester exactement les mêmes → contrat R11.

Exigences (chacune avec sa carte de valeur, toutes dans le périmètre approuvé) :

- `tests/notifications/test_webpush.py` — Value: protects=chiffrement RFC 8291 octet par octet, JWT vérifié et stable pendant l'heure, adresses refusées hors des services ; fails_when=un octet, la liste ou la règle de l'heure change ; why_new=code de chiffrement nouveau ; seam=none ; no_claim=acceptation par les vrais services (faux service en mémoire).
- `tests/notifications/test_push.py` — Value: protects=201, 404 et 410, autre réponse, délais, rien sans clés, texte = type et numéro, page non retenue par `start` ; fails_when=un appareil expiré reste ou un texte s'allonge ; why_new=envoi nouveau ; seam=transport ; no_claim=réseau réel (transport remplacé par un faux service).
- `tests/notifications/test_services.py` — Value: protects=auteur et comptes inactifs écartés, textes tirés de `KINDS` ; fails_when=l'auteur reçoit sa propre notification ; why_new=règle nouvelle ; seam=none ; no_claim=none beyond protects.
- `tests/notifications/test_urgent.py` — Value: protects=envois, réponses, renvoi, retrait, fermetures, version augmentée ; fails_when=un état ou une version saute ; why_new=règle nouvelle ; seam=none ; no_claim=none beyond protects.
- `tests/notifications/test_concurrency.py` — Value: protects=une seule prise sur 20, aucun interblocage entre prise, renvoi et retrait, deux passes ensemble ; fails_when=un verrou saute ou change d'ordre ; why_new=SC-002 ; seam=none ; no_claim=charge du serveur réel.
- `tests/notifications/test_alerts.py` — Value: protects=alerte échue une seule fois, désigné inactif, statuts, envoi fermé d'une intervention terminée ; fails_when=une alerte part deux fois ou jamais ; why_new=règle nouvelle ; seam=clock ; no_claim=minuteur systemd (commande appelée directement).
- `tests/notifications/test_planning.py` — Value: protects=types des changements, une notification par intervenant, cause « urgent » ; fails_when=un changement mineur notifie ou un retrait se tait ; why_new=auditeur nouveau ; seam=none ; no_claim=none beyond protects.
- `tests/notifications/test_rights.py` et `test_views.py` — Value: protects=403 et 404 sur chaque route, pastille JSON, liste, lien perdu sans accès ; fails_when=une politique ou un contrôle d'objet saute ; why_new=routes nouvelles ; seam=none ; no_claim=none beyond protects.
- `tests/accounts/test_passive_session.py` — Value: protects=la pastille ne prolonge pas la session, une vraie page la prolonge ; fails_when=la vue n'est plus passive ou l'intergiciel enregistre toujours ; why_new=R17 ; seam=none ; no_claim=expiration réelle après 7 jours (dates de session comparées).
- `tests/interventions/` (contrat R11) et nouveaux tests de `mark_urgent` et `plan_urgent` — Value: protects=règles de la V1 et de 002 inchangées, version augmentée par l'envoi ; fails_when=un message, un contrôle ou une ligne du journal change ; why_new=R11 et R15 ; seam=none ; no_claim=none beyond protects.
- `tests/ops/test_notifications.py` et `tests/ops/test_compose_contract.py` — Value: protects=clés jamais affichées, `exec`, `--check`, passe pendant une opération, motif après 10 minutes, clés seulement par `env_file` ; fails_when=une commande transmet ou affiche une clé ; why_new=sous-commandes nouvelles ; seam=docker ; no_claim=serveur réel (faux docker des tests d'exploitation).
- `tests/test_boundaries.py` et `tests/test_access_inventory.py` (ajouts) — Value: protects=aucune app n'importe `notifications`, `plan_urgent` réservé à `urgent.py`, `/sw.js` seule route publique ajoutée ; fails_when=une importation ou une route publique apparaît ; why_new=app nouvelle ; seam=none ; no_claim=none beyond protects.
- `tests/e2e/test_notifications.py` — Value: protects=envoi désigné en trois gestes, prise au téléphone, pastille après expiration, service worker qui affiche ; fails_when=une page ou un script du parcours casse ; why_new=aucun parcours d'urgence ; seam=none ; no_claim=vrais téléphones (Chromium, envoi simulé par CDP).
- Nombre de requêtes fixe pour le tableau de bord, le planning et la liste des notifications (`django_assert_num_queries`, N puis 2N envois) — Value: protects=une lecture des états par page ; fails_when=une lecture par ligne est ajoutée ; why_new=registre nouveau ; seam=none ; no_claim=temps réel au serveur.

Tests rendus obsolètes : aucun retiré ; la ligne `("soon:notifications", "")` de `tests/core/test_coming_soon.py:102` devient `("notifications:list", "")` (réécrite). Artefact de plan de tests : `~/.gstack/projects/jpfroud-fildeau/` (fichier `…-f2-notifications-urgences-eng-review-test-plan-…`).

Dispositions : exigences intégrées aux tâches ; R11 (D12, A) fixe le contrat de non-régression.

### 4. Performance

1. [INFORMATIONAL] (confidence: 7/10) `config/settings.py:133` — `"ATOMIC_REQUESTS": True` : l'envoi après la validation, dans le plan d'origine, gardait la requête jusqu'à la fin des envois (8 s au plus [estimated]) ; jugé borné à la revue, rouvert par le relecteur extérieur → R12.
2. [INFORMATIONAL] (confidence: 7/10) plan, « Alerte au bureau » — un conteneur éphémère par minute, environ 1440 par jour [estimated] : gardé, même modèle que la relève des bons et aucun service permanent à remplacer à chaque mise en ligne.

États des urgences : une lecture par page (registre `urgent_states`) ; pastille : un comptage indexé par page ; exigence de test ci-dessus. Dispositions : 1 → R12 ; 2 gardé, sans question.

### Amendements de la revue (appliqués au plan)

- R1 : `alerts.py` retiré ; `urgent.py` écrit seul les envois (alerte et fermetures comprises).
- R2 : cœur de planification commun dans `services.py`, appelé par `plan_intervention` (bureau, version) et `plan_urgent` (réservé à `urgent.py`).
- R3 : `check_endpoint` admet le suffixe `.push.apple.com` (https, port par défaut).
- R4 : un seul ordre des verrous : intervention, puis envoi.
- R5 : états affichés seulement dans `PLANNABLE` ; envois ouverts d'une intervention qui en sort fermés par la passe de la minute.
- R6 : paramètre `cause` de `planning_changed`.
- R7 : pastille par `fetch` sans suivre les redirections, réponse JSON, `textContent`.
- R8 : JWT signé de façon déterministe, `exp` = début de l'heure + 12 h.
- R9 : service worker inscrit à l'ouverture, clé dans la page, `subscribe` aussitôt dans le geste.
- R10 : `push_keys` par `compose exec -T app`.
- R11 : contrat de non-régression (ledger).
- R12 : `push.start`, fil court après la validation.
- R13 : passe pendant les opérations, remise seulement pendant la page de maintenance.
- R14 : heure de la dernière passe dans `state/notifications-tick`, motif « notifications » de la surveillance.
- R15 : `mark_urgent` augmente la version et rend la ligne verrouillée ; l'envoi désigné appelle `plan_urgent` (ex-`plan_urgent_taker`).
- R16 : `env_file` facultatif dans `x-app`, vérification `push_keys --check`.
- R17 : requête passive, intergiciel de session du projet.
- R18 : « Rollout », point 3, corrigé ; note au runbook.
- R19 : récepteur sans effet pour un compte actif, alerte par `fire_alerts`.

## Decision ledger

Toutes les réponses ci-dessous sont des décisions automatiques autorisées par la consigne du lot (session parente, 18.12.2026 : « prends les options recommandées et consigne-les ») ; elles restent « à valider au premier usage ».

### R1: Un seul module écrit les envois
Finding: Step 0 n°1, INFORMATIONAL, confidence 8/10, plan d'origine (« Project Structure »), relecteur natif
Plan baseline: proposition d'origine — `alerts.py` (alerte, fermeture) et `urgent.py` (le reste) écrivent les états des envois
Runtime evidence: une seule table `UrgentDispatch`, mêmes verrous, mêmes états (data-model.md, « Transitions »)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 écriture des envois | deux modules (pending) | deux modules | `urgent.py` seul |
Question D2:
D2 — Structure de l'app `notifications`. Project: Fildeau, lot F2. ELI10 : deux fichiers qui changent les mêmes lignes doivent s'accorder sur l'ordre des verrous et sur chaque état ; un seul fichier n'a pas à s'accorder avec lui-même. Stakes : un état écrit de deux façons. Recommendation: B because un seul écrivain garde une règle par état et un ordre des verrous. Note: options differ in kind, not coverage — no completeness score.
Header: Structure
Options:
A) Original arrangement
`urgent.py` et `alerts.py` ; deux modules plus courts ; deux écrivains.
B) Smaller arrangement (recommended)
`urgent.py` seul (alerte et fermetures comprises) ; un module de moins ; effort CC ~5 min.
State: approved
Actual answer: B) Smaller arrangement — décision automatique autorisée (18.12.2026)
Accepted scope: `alerts.py` retiré du plan ; `fire_due_alerts`, `fire_alerts` et fermetures dans `urgent.py`
History: none

### R2: Cœur de planification commun
Finding: Architecture n°1, INFORMATIONAL, confidence 9/10, `apps/interventions/services.py:312`, relecteur natif
Plan baseline: proposition d'origine — `plan_urgent_taker`, seconde fonction de planification pour la prise
Runtime evidence: `plan_intervention` contrôle le bureau (`apps/interventions/services.py:312`), verrouille (`apps/interventions/services.py:314`) et contrôle la version (`apps/interventions/services.py:315`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R2 planification d'une prise | seconde fonction (pending) | cœur commun appelé par `plan_intervention` et `plan_urgent` | seconde fonction qui recopie les règles |
Question D3:
D3 — Une seule façon de planifier ? Project: Fildeau, lot F2. ELI10 : quand un technicien prend une urgence, l'intervention est planifiée comme par le bureau, sans les contrôles réservés au bureau. Recopier les règles ferait deux planifications qui divergent. Stakes : un rendez-vous pris par « Je la prends » qui ne suit plus les règles de la V1. Recommendation: A because les règles restent à un endroit ; seuls les contrôles de l'appelant changent. Pros / cons: A ✅ une règle ❌ `plan_intervention` touché (contrat R11) ; B ✅ V1 intacte ❌ deux copies. Net: A. Completeness: A 10/10, B 6/10.
Header: Cœur commun
Options:
A) Cœur commun (recommended)
Extraire créneau, intervenants, journal et auditeur ; `plan_intervention` garde ses contrôles ; `plan_urgent` réservé à `urgent.py` ; effort CC ~15 min.
B) Fonction séparée
Écrire la planification de la prise à part ; aucun changement de `plan_intervention`.
State: approved
Actual answer: A) Cœur commun — décision automatique autorisée (18.12.2026)
Accepted scope: cœur commun, `plan_urgent` réservé à `urgent.py` (test des frontières), contrat R11
History: R15 (18.12.2026) : `plan_urgent_taker` devient `plan_urgent`, appelé aussi par l'envoi désigné.

### R3: Services d'Apple
Finding: Architecture n°2, INFORMATIONAL, confidence 9/10, research.md R2 (liste d'origine), relecteur natif
Plan baseline: liste fermée d'hôtes, un seul hôte d'Apple
Runtime evidence: page d'Apple lue le 18.12.2026 : autoriser `*.push.apple.com`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R3 hôtes d'Apple | un hôte (pending) | suffixe `.push.apple.com`, https, port par défaut | un hôte |
Question D4:
D4 — Quels hôtes d'Apple accepter ? Project: Fildeau, lot F2. ELI10 : Apple peut donner aux iPhone des adresses d'envoi sur plusieurs hôtes de son domaine ; une liste trop étroite refuserait l'appareil. Stakes : iPhone jamais activés. Recommendation: A because c'est la règle publiée par Apple, et le suffixe reste fermé (aucune adresse choisie par un tiers). Completeness: A 10/10, B 5/10.
Header: Hôtes d'Apple
Options:
A) Suffixe d'Apple (recommended)
Accepter tout hôte qui finit par `.push.apple.com` ; test (accepté, hôte voisin refusé) ; effort CC ~5 min.
B) Un hôte
Garder la liste d'origine.
State: approved
Actual answer: A) Suffixe d'Apple — décision automatique autorisée (18.12.2026)
Accepted scope: règle dans `check_endpoint`, tests, research.md R2, TM-021
History: none

### R4: Ordre des verrous
Finding: Architecture n°3, CRITICAL, confidence 8/10, plan d'origine (« Réponses »), relecteur natif
Plan baseline: `take` : envoi puis intervention ; envoi, renvoi, retrait : intervention puis envoi
Runtime evidence: verrou de l'intervention dans la planification (`apps/interventions/services.py:314`) ; deux ordres opposés = interblocage, PostgreSQL annule une des deux transactions
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 ordre des verrous | deux ordres (pending) | intervention puis envoi partout, tests en vraies transactions | ordres actuels, nouvel essai sur interblocage |
Question D5:
D5 — Un seul ordre des verrous ? Project: Fildeau, lot F2. ELI10 : si une personne verrouille A puis B pendant qu'une autre verrouille B puis A, elles s'attendent l'une l'autre et la base en arrête une avec une erreur. Stakes : « Je la prends » en erreur au pire moment. Recommendation: A because un seul ordre supprime le cas au lieu de le rattraper. Completeness: A 10/10, B 6/10.
Header: Ordre des verrous
Options:
A) Un seul ordre (recommended)
Intervention, puis envoi, dans `send_designated`, `propose_to_team`, `take`, `answer`, `resend`, `withdraw` et la passe ; tests prise contre renvoi, retrait et nouvel envoi ; effort CC ~10 min.
B) Rattraper l'erreur
Garder les ordres et rejouer la transaction annulée.
State: approved
Actual answer: A) Un seul ordre — décision automatique autorisée (18.12.2026)
Accepted scope: ordre écrit dans le plan (« Envoi d'urgence ») et research.md R8, tests de concurrence
History: none

### R5: Interventions terminées par le technicien
Finding: Architecture n°4, INFORMATIONAL, confidence 8/10, `apps/interventions/fieldwork.py:836`, relecteur natif
Plan baseline: les envois se ferment par l'auditeur du planning (bureau : planification, annulation)
Runtime evidence: `_set_status(current, Status.TERMINEE, actor)` ne passe ni par `plan_intervention` ni par `billing.apply` : l'auditeur n'est pas appelé
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R5 envoi d'une intervention terminée | reste ouvert (pending) | états affichés seulement dans `PLANNABLE`, fermeture par la passe de la minute | auditeur appelé depuis `fieldwork` |
Question D6:
D6 — Fermer l'urgence d'une intervention terminée sur place ? Project: Fildeau, lot F2. ELI10 : le technicien termine l'intervention depuis son téléphone ; l'urgence doit disparaître du tableau de bord sans que le bureau fasse rien. Stakes : une urgence « en attente » pour un travail fini. Recommendation: A because ni `fieldwork` ni la V1 ne changent, et l'affichage ignore aussitôt l'intervention sortie de `PLANNABLE`. Completeness: A 10/10, B 9/10.
Header: Intervention terminée
Options:
A) Filtre et passe (recommended)
États seulement dans `PLANNABLE` ; la passe de la minute ferme les envois restés ouverts ; test ; effort CC ~10 min.
B) Auditeur dans `fieldwork`
Appeler l'auditeur depuis le passage à « Terminée » ; touche le parcours du technicien de la V1.
State: approved
Actual answer: A) Filtre et passe — décision automatique autorisée (18.12.2026)
Accepted scope: filtre des états, fermeture dans `fire_due_alerts`, test « terminée par le technicien », data-model.md
History: none

### R6: Cause explicite d'un changement
Finding: Architecture n°5, INFORMATIONAL, confidence 7/10, plan d'origine (« Changements importants »), relecteur natif
Plan baseline: l'auditeur déduit une urgence de l'envoi ouvert de l'intervention
Runtime evidence: pendant un envoi désigné, l'envoi précédent passe à `replaced` et le nouveau est créé dans la même transaction : la déduction dépend de l'ordre des écritures
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R6 cause | déduite (pending) | paramètre `cause="urgent"` passé par `plan_urgent` | déduite de l'envoi |
Question D7:
D7 — Dire explicitement qu'un changement vient d'une urgence ? Project: Fildeau, lot F2. ELI10 : l'intervenant désigné doit recevoir l'urgence, pas en plus « Vous êtes affecté ». Stakes : deux notifications pour le même geste, ou un envoi fermé juste après sa création. Recommendation: A because un paramètre se teste seul et ne dépend d'aucun ordre. Completeness: A 10/10, B 6/10.
Header: Cause
Options:
A) Paramètre explicite (recommended)
`planning_changed(…, cause=None)` ; `plan_urgent` passe `"urgent"` ; tests ; effort CC ~5 min.
B) Déduction
Garder la lecture de l'envoi ouvert.
State: approved
Actual answer: A) Paramètre explicite — décision automatique autorisée (18.12.2026)
Accepted scope: paramètre dans `extensions.py` et l'auditeur, tests (désigné sans `assigned`, remplacés avec `removed`)
History: none

### R7: Pastille par `fetch`
Finding: Qualité du code n°1, INFORMATIONAL, confidence 8/10, `config/settings.py:94`, relecteur natif
Plan baseline: fragment HTML relu par `htmx.ajax` toutes les 60 s
Runtime evidence: après expiration, la connexion est exigée par redirection (`config/settings.py:94`) ; un `XMLHttpRequest` suit toujours une redirection
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R7 pastille | htmx, HTML (pending) | `fetch` sans suivre les redirections, JSON, `textContent` | htmx et contrôle de l'adresse finale |
Question D8:
D8 — Comment relire la pastille ? Project: Fildeau, lot F2. ELI10 : quand la session a expiré, la relecture reçoit la page de connexion ; elle ne doit jamais l'afficher dans l'en-tête. Stakes : un en-tête cassé sur un poste resté ouvert. Recommendation: A because une redirection ne peut pas entrer dans la page et le JSON ne porte aucun HTML. Completeness: A 10/10, B 7/10.
Header: Pastille
Options:
A) `fetch` et JSON (recommended)
Route JSON `no-store`, `bell.js` (`redirect: "manual"`), ancienne pastille gardée sur redirection ou erreur ; E2E ; effort CC ~10 min.
B) htmx contrôlé
Garder htmx et vérifier l'adresse finale avant de remplacer.
State: approved
Actual answer: A) `fetch` et JSON — décision automatique autorisée (18.12.2026)
Accepted scope: route JSON, `bell.js`, E2E session expirée, contrat des routes
History: étendu par R17 (18.12.2026) : la requête de la pastille ne prolonge pas la session.

### R8: Jeton VAPID stable pendant l'heure
Finding: Qualité du code n°2, INFORMATIONAL, confidence 8/10, page d'Apple (lue le 18.12.2026), relecteur natif
Plan baseline: jeton signé à chaque envoi, `exp` = maintenant + 12 h
Runtime evidence: Apple : ne pas renouveler le jeton plus d'une fois par heure ; `cryptography` 51.0.1 signe de façon déterministe (RFC 6979), essayé le 18.12.2026
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R8 jeton | nouveau à chaque envoi (pending) | signature déterministe, `exp` = début de l'heure + 12 h | jeton gardé en mémoire par processus |
Question D9:
D9 — Quel jeton pour Apple ? Project: Fildeau, lot F2. ELI10 : Apple refuse un expéditeur qui change de jeton trop souvent ; trois processus doivent présenter le même jeton pendant une heure sans se parler. Stakes : envois vers les iPhone refusés. Recommendation: A because le même calcul donne le même jeton partout, sans cache partagé. Completeness: A 10/10, B 8/10.
Header: Jeton VAPID
Options:
A) Jeton de l'heure (recommended)
`vapid_header(…, now)` déterministe ; test « même jeton pendant l'heure, autre l'heure suivante » ; effort CC ~5 min.
B) Cache par processus
Un jeton par processus, gardé une heure ; trois jetons différents en même temps.
State: approved
Actual answer: A) Jeton de l'heure — décision automatique autorisée (18.12.2026)
Accepted scope: `webpush.vapid_header`, tests, research.md R4
History: none

### R9: Abonnement depuis le geste
Finding: Qualité du code n°3, INFORMATIONAL, confidence 8/10, page d'Apple, relecteur natif
Plan baseline: au toucher : autorisation, lecture de la clé, puis `subscribe`
Runtime evidence: Apple : l'abonnement doit partir du gestionnaire du geste
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R9 activation | attentes avant `subscribe` (pending) | service worker inscrit à l'ouverture, clé dans la page, `subscribe` aussitôt | ordre d'origine |
Question D10:
D10 — Activer depuis le geste ? Project: Fildeau, lot F2. ELI10 : Safari n'accepte l'abonnement que s'il part directement du toucher ; toute attente avant lui le fait refuser. Stakes : iPhone impossibles à activer. Recommendation: A because tout ce qui peut être prêt avant le toucher l'est. Completeness: A 10/10, B 4/10.
Header: Activation
Options:
A) Depuis le geste (recommended)
`devices.js` : inscription à l'ouverture, `subscribe` en premier au toucher (il demande lui-même l'autorisation) ; effort CC ~5 min.
B) Ordre d'origine
Autorisation et clé d'abord.
State: approved
Actual answer: A) Depuis le geste — décision automatique autorisée (18.12.2026)
Accepted scope: `devices.js`, E2E (Chromium), vrai iPhone au premier usage
History: none

### R10: Clés créées par `exec`
Finding: Architecture n°6, INFORMATIONAL, confidence 8/10, `deploy/compose.yaml:16`, relecteur natif
Plan baseline: `fildeau push-setup` lance `compose run --rm app python manage.py push_keys`
Runtime evidence: pilote de journal `local` pour les conteneurs de l'application (`deploy/compose.yaml:16`) ; la sortie d'un `exec` n'y passe pas
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R10 création des clés | `compose run` (pending) | `compose exec -T app`, sortie lue par un tube | `compose run` |
Question D11:
D11 — Où créer les clés ? Project: Fildeau, lot F2. ELI10 : la clé privée ne doit jamais être écrite dans un journal ; un conteneur lancé à part écrit sa sortie dans le journal de Docker. Stakes : clé privée lisible dans les journaux du serveur. Recommendation: A because la sortie d'un `exec` va seulement au programme qui l'a lancé. Completeness: A 10/10, B 6/10.
Header: Création des clés
Options:
A) `exec` (recommended)
Application en service, sortie jamais affichée, refus pendant une opération ; test (rien dans la sortie, le journal ou les arguments) ; effort CC ~10 min.
B) `compose run`
Conteneur à part.
State: approved
Actual answer: A) `exec` — décision automatique autorisée (18.12.2026)
Accepted scope: `push-setup`, tests d'exploitation, research.md R4, TM-024
History: étendu par R16 (18.12.2026) : vérification par `push_keys --check` dans un nouveau conteneur.

### R11: Contrat de non-régression de la V1 et de 002
Finding: Tests n°1, CRITICAL (risque de régression), confidence 8/10, `apps/interventions/services.py:301`, relecteur natif
Plan baseline: cœur commun extrait de `plan_intervention`, auditeur dans `billing.apply`, états au tableau de bord et au planning
Runtime evidence: `tests/interventions/` couvre la planification, la facturation, le tableau de bord et le planning de la V1 et de 002
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R11 non-régression | non dite (pending) | contrat écrit, tests existants inchangés, nombre de requêtes fixe | tests existants seulement |
Question D12:
D12 — Contrat de non-régression. Project: Fildeau, lot F2. ELI10 : le lot touche la planification et les pages de la V1 ; il faut dire ce qui ne doit pas bouger et le prouver. Stakes : un planning qui change de comportement sans que personne l'ait voulu. Recommendation: A because les assertions existantes prouvent la V1, les nouvelles prouvent seulement l'ajout. Completeness: A 10/10, B 7/10.
Header: Non-régression
Options:
A) Contrat écrit (recommended)
Préserver tous les messages, contrôles (bureau, version, statuts) et lignes du journal de `plan_intervention` et `billing.apply` ; sans envoi, tableau de bord et planning identiques à avant ; un auditeur qui lève annule l'enregistrement ; aucune assertion de `tests/interventions/` modifiée ; effort CC ~15 min.
B) Tests existants
Compter sur la suite actuelle sans contrat écrit.
State: approved
Actual answer: A) Contrat écrit — décision automatique autorisée (18.12.2026)
Accepted scope: assertions : (1) planifier, annuler, reprendre et rouvrir donnent les mêmes messages, contrôles et lignes du journal qu'avant ; (2) sans envoi, la pastille « Urgent » et le bloc « Interventions urgentes (n) » restent ceux de la V1 ; (3) une lecture de plus au plus par page (états des urgences)
History: none

### Outside voice

Running the outside voice automatically (standard step). Disable: `gstack-config set codex_reviews disabled`. Préflight : `CODEX_MODE: not_installed` (CLI codex absente) → relecteur natif de secours (sous-agent Plan, en arrière-plan, minuterie de cinq minutes) ; rapport complet reçu en 218 s, avant la minuterie, qui a fini seule (son arrêt, `TaskStop`, a répondu « No task found »). Couverture : native seulement, pas de couverture extérieure revendiquée.

OUTSIDE VOICE (Claude subagent):

> 1. **Medium** — les envois vers les appareils retiennent la requête : avec `ATOMIC_REQUESTS` (`config/settings.py:133`), `on_commit` passe avant la réponse ; chaque enregistrement du planning, annulation, envoi d'urgence et « Je la prends » attend jusqu'à 8 s les services extérieurs, et occupe un des 12 fils de requête ; proposition : un fil court en arrière-plan après la validation.
> 2. **Medium** — la passe de la minute sautée pendant les sauvegardes et les mises en ligne (copiée de la relève, `deploy/bin/fildeau.py:1546`) éteint l'alerte P1 à chaque mise en ligne automatique et chaque nuit ; la passe est sûre pendant ces opérations (migrations compatibles, `skip_locked`) ; proposition : ne sauter que pendant une restauration.
> 3. **Medium** — rien ne signale une passe en échec : `watch_once` (`deploy/bin/fildeau.py:1431`) ne lit pas les unités en échec ; US3 serait éteinte sans bruit ; proposition : le signaler par la surveillance existante.
> 4. **Medium** — l'ordre `mark_urgent` puis planification casse dans les deux cas : sans version augmentée, un formulaire ouvert avant l'envoi remet l'ancienne priorité (`apps/interventions/services.py:254`, ligne 262) ; avec, `plan_intervention(version=version)` lève `StaleVersionError` (`services.py:315`) ; R2 ne couvre que la prise ; proposition : version augmentée et cœur commun sur la ligne déjà verrouillée.
> 5. **Medium** — les clés peuvent disparaître sans bruit : chaque chemin de `docker compose` de `fildeau.py` doit injecter `config/push.env`, or `run_intake` bâtit son propre environnement (`fildeau.py:1524-1533`), et peut-être `passthrough`, `run_app`, `serve_app` ; proposition : `env_file` facultatif dans `x-app` et `push_keys --check` dans les contrôles.
> 6. **Low** — la pastille garde une session ouverte sans fin sur une page visible (`config/settings.py:170-171`) ; proposition : la route de la pastille ne compte pas comme une utilisation.
> 7. **Low** — « une version précédente ignore les cinq tables » est inexact : Django crée les clés étrangères sans action en base ; la purge des congés (`apps/staff/purge.py:69`) d'une ancienne version échouerait sur un congé encore nommé par une notification (rare) ; proposition : `db_constraint=False` sur `leave`, ou une note au runbook.
> 8. **Low** — deux chemins pour l'alerte d'un intervenant désactivé (complexité) : le récepteur `post_save` passe aussi à chaque connexion (`last_login`) ; la passe de la minute alerte déjà dans la minute ; proposition : laisser l'alerte à la passe seule.
>
> Recommendation: fix findings 1 to 5 in the plan before writing `tasks.md`. Two of them silently weaken the only safety net for urgent jobs: the alert is blanked out during deploys and nothing reports a failing task. Two can silently corrupt or disable a core flow: the reset "Urgente" priority and the empty push keys. One ties planning response times to outside services.
>
> VERDICT: FINDINGS

(Rapport du relecteur résumé fidèlement, constat par constat, dans l'ordre et avec ses sévérités ; sa recommandation et son verdict sont cités tels quels.)

**Vérifications faites pendant la tension** : la sauvegarde ne fige pas la base (`deploy/bin/fildeau.py:1114`, le dump est cohérent par lui-même ; seule l'empreinte des fichiers est comparée avant et après) ; la page de maintenance (`deploy/bin/fildeau.py:56`) couvre la restauration réelle du runbook, la première mise en ligne en échec et `deploy-maintenance` ; `check_errors` (`deploy/bin/fildeau.py:1301`) ne lit que les journaux d'`app` et `app-next` ; les conteneurs de répétition (`deploy/bin/fildeau.py:975`, `deploy/bin/fildeau.py:1021`) passent par `docker run`.

**Cross-model tension** (décisions R12 à R19 ci-dessous, menus à quatre options) :

| Constat | Décision | Réponse |
|---|---|---|
| 1 envois dans la requête | R12 | A) Apply (fil court après la validation) |
| 2 passe sautée pendant les opérations | R13 | A) Apply, remise seulement pendant la page de maintenance (qui couvre la restauration) |
| 3 passe en échec sans alerte | R14 | A) Apply (heure notée, motif de la surveillance) |
| 4 envoi désigné et versions | R15 | A) Apply |
| 5 clés qui disparaissent | R16 | A) Apply (`env_file` et vérification) |
| 6 pastille et session | R17 | A) Apply (requête passive) |
| 7 retour arrière et clés étrangères | R18 | A) Apply, variante « note au runbook » (phrase du plan corrigée) |
| 8 deux chemins pour l'alerte | R19 | B) Keep (FR-022 : « aussitôt ») ; récepteur sans effet pour un compte actif |

### Décisions de la tension (R12 à R19)

Format commun : Finding (constat du relecteur, sévérité, source) ; Plan baseline ; Runtime evidence ; grille ; question avec le menu à quatre options (A Apply / B Keep current / C Investigate / D Defer) ; réponse automatique autorisée (consigne du lot, 18.12.2026) ; périmètre accepté.

### R12: Envois hors de la requête
Finding: outside n°1, Medium, relecteur natif de secours ; Plan baseline: `on_commit` → envoi dans la requête (8 s au plus) ; Runtime evidence: `config/settings.py:133` (une transaction par requête), `Dockerfile:92` (3 processus de 4 fils)
Comparison grid: | R12 envoi | Actuel : dans la requête | A : fil court non démon après la validation, connexion fermée à la fin | B : dans la requête | C : enquête | D : reporté |
Question D13: D13 — La page doit-elle attendre les services de notification ? ELI10 : quand le bureau enregistre le planning, Fildeau prévient les téléphones ; si un service est lent, la page attend avec lui. Stakes : planning lent pour tous quand un service extérieur l'est. Recommendation: A because la réponse part aussitôt ; gunicorn attend le fil à l'arrêt (120 s) et Docker 130 s, rien n'est perdu à une mise en ligne. Completeness: A 10/10, B 6/10.
Header: Envois
Options: A) Apply this change (recommended) — `push.start` ; B) Keep this row's current value ; C) Investigate before choosing ; D) Defer this proposed change only.
State: approved — Actual answer: A) Apply — Accepted scope: `push.start`, test en vraie transaction, ligne de « Complexity Tracking », research.md R3

### R13: Passe de la minute pendant les opérations
Finding: outside n°2, Medium ; Plan baseline: passe sautée pendant une opération (`deploy/bin/fildeau.py:1546`, copié de la relève) ; Runtime evidence: `deploy/bin/fildeau.py:1114` (sauvegarde sans arrêt), D-071 (migrations compatibles), `skip_locked`
Comparison grid: | R13 passe | Actuel : sautée pendant sauvegarde, mise en ligne, retour arrière | A : faite toujours, remise seulement pendant la page de maintenance | B : sautée | C | D |
Question D14: D14 — L'alerte peut-elle attendre la fin d'une opération ? ELI10 : chaque fusion déclenche une mise en ligne avec sauvegarde ; pendant ce temps, personne ne serait alerté. Stakes : une urgence sans réponse pas signalée. Recommendation: A because l'application reste servie pendant ces opérations et la passe n'y gêne rien ; seule la page de maintenance arrête tout, et elle couvre la restauration proposée par le relecteur. Completeness: A 10/10, B 5/10.
Header: Passe et opérations
Options: A) Apply this change (recommended) ; B) Keep this row's current value ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: `notifications-tick` (`skipped` seulement en maintenance), tests d'exploitation, contrat des routes, research.md R5, D-212

### R14: Passe en échec sans alerte
Finding: outside n°3, Medium ; Plan baseline: rien ; Runtime evidence: `deploy/bin/fildeau.py:1431` (`watch_once`), `deploy/bin/fildeau.py:1301` (`check_errors` : `app` et `app-next` seulement)
Comparison grid: | R14 surveillance | Actuel : aucune | A : heure de la dernière passe dans `state/notifications-tick`, motif « notifications » après 10 minutes, essai `--essai notifications` | B : aucune | C | D |
Question D15: D15 — Signaler une passe arrêtée ? ELI10 : la passe de la minute est le seul chemin de l'alerte au bureau ; si elle échoue chaque fois, rien ne le dit. Stakes : alerte éteinte sans bruit. Recommendation: A because la surveillance existe déjà ; un motif de plus suffit, et rien n'est dit tant que le minuteur n'a jamais tourné. Completeness: A 10/10, B 4/10.
Header: Surveillance de la passe
Options: A) Apply this change (recommended) ; B) Keep this row's current value ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: heure notée, `check_notifications` dans `alert_lines`, `TRIALS`, tests, D-212

### R15: Envoi désigné et versions
Finding: outside n°4, Medium ; Plan baseline: `mark_urgent`, puis `plan_intervention(version=version)` ; Runtime evidence: `apps/interventions/services.py:254`, `apps/interventions/services.py:262`, `apps/interventions/services.py:315`
Comparison grid: | R15 | Actuel : priorité remise ou `StaleVersionError` | A : `mark_urgent` verrouille, contrôle la version une fois, augmente la version et rend la ligne ; l'envoi désigné appelle `plan_urgent` sur cette ligne | B | C | D |
Question D16: D16 — Comment l'envoi désigné change-t-il la version ? ELI10 : un formulaire ouvert avant l'envoi ne doit pas remettre l'ancienne priorité, et l'envoi ne doit pas se refuser lui-même. Stakes : « Urgente » effacée sans bruit, ou envoi impossible. Recommendation: A because un seul contrôle de version, au début, couvre les deux cas. Completeness: A 10/10, B 3/10.
Header: Versions
Options: A) Apply this change (recommended) ; B) Keep this row's current value ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: `mark_urgent`, `plan_urgent` (renommé de `plan_urgent_taker`), tests (formulaire ancien → « modifiée entre-temps » ; envoi sans `StaleVersionError`), D-217

### R16: Clés lues par `env_file`
Finding: outside n°5, Medium ; Plan baseline: clés injectées par `fildeau.py` dans l'environnement de `docker compose` ; Runtime evidence: environnement bâti à trois endroits (`deploy/bin/fildeau.py:624`, `deploy/bin/fildeau.py:1532`, `deploy/bin/fildeau.py:1975`) ; répétitions par `docker run` (`deploy/bin/fildeau.py:975`, `deploy/bin/fildeau.py:1021`)
Comparison grid: | R16 | Actuel : injection | A : `env_file` facultatif dans `x-app` (Docker Compose 2.24 ou plus récent), aucun nom de clé dans `environment`, `push_keys --check` après la création | B | C | D |
Question D17: D17 — Qui donne les clés aux conteneurs ? ELI10 : si une seule commande oublie les clés, l'application les perd en silence et tous les téléphones se taisent. Stakes : notifications éteintes sans erreur. Recommendation: A because chaque conteneur lit le même fichier lui-même ; aucune commande ne peut l'oublier et la clé n'est jamais un argument. Completeness: A 10/10, B 5/10.
Header: Clés et conteneurs
Options: A) Apply this change (recommended) ; B) Keep this row's current value ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: `deploy/compose.yaml`, vérification dans `push-setup`, `tests/ops/test_compose_contract.py`, `docker compose version` dans le runbook, D-211, TM-024

### R17: Pastille et session
Finding: outside n°6, Low ; Plan baseline: relecture seulement si la page est visible ; Runtime evidence: `config/settings.py:170`, `config/settings.py:171`, `apps/accounts/middleware.py:13`
Comparison grid: | R17 | Actuel : chaque relecture prolonge la session | A : requête passive, session non enregistrée quand rien n'a changé | B : risque accepté | C | D |
Question D18: D18 — La pastille garde-t-elle la session ouverte ? ELI10 : un poste du bureau laissé sur Fildeau resterait connecté jusqu'à 30 jours, même sans personne devant. Stakes : session ouverte sur un poste partagé. Recommendation: A because seule une vraie page compte comme une utilisation, comme prévu par les 7 jours. Completeness: A 10/10, B 6/10.
Header: Session
Options: A) Apply this change (recommended) ; B) Keep this row's current value ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: `accounts.sessions.passive`, `apps.accounts.middleware.SessionMiddleware`, `tests/accounts/test_passive_session.py`, D-216, TM-022, ligne de « Complexity Tracking »

### R18: Retour arrière et clés étrangères
Finding: outside n°7, Low ; Plan baseline: « une version précédente ignore les cinq tables » ; Runtime evidence: Django 5.2 pose les clés étrangères sans action de suppression en base ; `apps/staff/purge.py:69`
Comparison grid: | R18 | Actuel : phrase inexacte | A : phrase corrigée et note au runbook (variante retenue) ; `db_constraint=False` écarté | B : phrase inchangée | C | D |
Question D19: D19 — Que dire du retour arrière ? ELI10 : après un retour à l'ancienne version, la purge de nuit des congés pourrait échouer sur un congé encore cité par une notification ; c'est rare et sans effet pour les utilisateurs. Stakes : une purge en échec jusqu'à la version suivante. Recommendation: A because la note suffit pour un cas rare, et la contrainte en base reste une garantie. Note: options differ in kind, not coverage — no completeness score.
Header: Retour arrière
Options: A) Apply this change (recommended), variante « note au runbook » ; B) Keep this row's current value ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply (note au runbook) — Accepted scope: « Rollout », point 3, corrigé ; note au runbook (T026)

### R19: Deux chemins pour l'alerte d'un compte désactivé
Finding: outside n°8, Low ; Plan baseline: récepteur `post_save` (retrait des appareils et alerte) et passe de la minute ; Runtime evidence: FR-022 (« aussitôt », `specs/004-notifications-urgences/spec.md:201`) ; le récepteur passe à chaque connexion (`last_login`)
Comparison grid: | R19 | Actuel : récepteur et passe | A : alerte laissée à la passe seule | B : récepteur gardé, sans effet pour un compte actif, alerte par `fire_alerts` (une seule façon) | C | D |
Question D20: D20 — Alerter aussitôt à la désactivation ? ELI10 : la spécification demande l'alerte « aussitôt » ; la passe de la minute la donnerait jusqu'à une minute plus tard. Stakes : une minute de plus pour une urgence sans intervenant. Recommendation: B because FR-022 le demande, la fonction d'alerte est la même, et le récepteur ne fait rien (aucune requête) pour un compte actif. Note: options differ in kind, not coverage — no completeness score.
Header: Compte désactivé
Options: A) Apply this change ; B) Keep this row's current value (recommended) ; C) Investigate ; D) Defer.
State: approved — Actual answer: B) Keep — Accepted scope: récepteur sans effet pour un compte actif, idempotent pour un compte inactif ; tests (connexion sans requête de plus, alerte une seule fois)

### Suites possibles (TODO, R20 et R21)

Le dépôt n'a pas de `TODOS.md` : les suites vont au backlog (`docs/plans/backlog.md`) et au suivi (`docs/plans/current.md`), où Spec Kit et le projet les tiennent (AGENTS.md). Options de chaque suite : A) l'ajouter au backlog ; B) ne pas la garder ; C) la faire dans cette PR.

### R20: Changement d'abonnement par le navigateur
What: gérer l'événement `pushsubscriptionchange` du service worker (envoyer le nouvel abonnement). Why: un navigateur peut changer l'abonnement d'un appareil ; sans cela, l'appareil reste muet jusqu'à sa réactivation (l'ancien est retiré au 410). Pros: moins d'appareils muets. Cons: événement inégal selon les navigateurs, envoi sans session à sécuriser ; à essayer sur de vrais appareils. Context: plan, « Service worker » ; R9. Effort: S. Priority: P3. Depends on: premiers usages sur de vrais téléphones.
Question D21: D21 — Garder cette suite ? Recommendation: A because le besoin se verra au premier usage, et la page des appareils permet déjà de réactiver. Note: options differ in kind, not coverage — no completeness score.
Header: Changement d'abonnement
State: approved — Actual answer: A) Ajouter au backlog — décision automatique autorisée (18.12.2026)
Accepted scope: une ligne dans les suites de F2 au backlog

### R21: Alerte quand la relève des bons s'arrête
What: même trou que R14 pour `fildeau intake-fetch` (`deploy/bin/fildeau.py:1541`) : une relève en échec à chaque passage ne se voit pas. Why: un bon reçu peut attendre sans que personne le sache. Pros: surveillance tenue pour les deux tâches de la minute. Cons: hors du lot (relève de F3). Context: R14 ; même ligne que la suite R21 de F4 (alerte de la purge). Effort: S. Priority: P2. Depends on: lot T3 (« Surveillance et maintenance »).
Question D22: D22 — Garder cette suite ? Recommendation: A because le motif de R14 se réutilise tel quel. Note: options differ in kind, not coverage — no completeness score.
Header: Relève des bons
State: approved — Actual answer: A) Ajouter au backlog (lot T3) — décision automatique autorisée (18.12.2026)
Accepted scope: une ligne dans T3 du backlog

Approval readiness: PASS — R1 (D2, B), R2 à R11 (D3 à D12, A), R12 à R18 (D13 à D19, A), R19 (D20, B), R20 (D21, A), R21 (D22, A) ; sélecteur D1 (B) ; toutes des décisions automatiques autorisées par la consigne du lot (18.12.2026). Contrat de non-régression de la V1 et de 002 : R11.

## Revue : sorties

### NOT in scope
- SMS et e-mail : écartés par la spécification (coût, données personnelles chez un tiers).
- Heures de silence et service de piquet : non gérés (spécification, Assumptions).
- Notifications des lots suivants (chantiers, dépôt, groupes) : même modèle, dans leurs lots.
- Changement d'abonnement par le navigateur : suite R20.
- Alerte quand la relève des bons s'arrête : lot T3 (R21).
- Pages gardées hors ligne : D-041 reste vrai, le service worker n'a pas de gestionnaire `fetch`.
- Essais sur de vrais téléphones (iPhone, Android) : au premier usage, avec JP.

### What already exists
Voir Step 0 (tableau des réutilisations). Ajouts de la tension : le motif « notifications » (R14) reprend `alert_lines` et `TRIALS` ; `push-setup` (R10, R16) reprend `write_private` et le refus pendant une opération (`operation_running`) ; la requête passive (R17) garde l'intergiciel de Django et n'en change que l'enregistrement. Aucune extraction de code commun hors R2.

### Diagrams
```
Envoi désigné (bureau)                          Proposition à l'équipe (bureau)
  check_office                                    check_office
  services.mark_urgent : intervention verrouillée, version +1, « Urgente »  (ordre : intervention → envoi, R4)
  envoi ouvert verrouillé → replaced
  services.plan_urgent(cause="urgent")            destinataires = absences.away_at(début) ; aucun → refus
    auditeur : « removed » aux remplacés          notify(urgent_offer)
  notify(urgent) ─ on_commit ─► push.start        proposed ──take (intervention puis envoi verrouillés)──► taken
  sent ──answer──► acknowledged | declined                    plan_urgent(cause="urgent")
                    (→ qui a envoyé) (→ bureau)               sinon « Déjà prise par … » / « n'est plus proposée »

Passe de la minute : fildeau-notifications.timer → fildeau notifications-tick → manage.py notifications_tick
  page de maintenance ? ─► skipped                (passe aussi pendant sauvegarde, mise en ligne, retour arrière : R13)
  urgent.fire_due_alerts(now)
    sent/proposed échus ou désigné inactif, intervention À planifier/Planifiée/À poursuivre
      ─ skip_locked ─► fire_alerts : alerted_at + urgent_unanswered à tout le bureau
    envois ouverts d'une intervention hors PLANNABLE ─► closed (R5)
  heure notée : state/notifications-tick ──► fildeau watch : motif « notifications » après 10 minutes (R14)

Pastille : bell.js (page visible, 60 s) ─ fetch(redirect: "manual") ─► /notifications/pastille/
  JSON {"unread": n, "badge", "spoken"}, requête passive : session non prolongée (R17) ; redirection ou erreur : ancienne pastille (R7)
```
Diagrammes en commentaire dans le code : `apps/notifications/urgent.py` (états d'un envoi, ordre des verrous), `apps/interventions/extensions.py` (registres et contrat de `cause`).

### Failure modes
| Chemin | Échec réaliste | Test | Traitement | Visible |
|---|---|---|---|---|
| Envoi vers l'appareil | service lent ou en panne | `tests/notifications/test_push.py` | fil court, délais bornés, échec noté sur l'appareil | page des appareils (dernier succès ou échec) |
| Envoi vers l'appareil | abonnement expiré (404, 410) | `tests/notifications/test_push.py` | appareil retiré | page des appareils |
| « Je la prends » | deux prises en même temps | `tests/notifications/test_concurrency.py` | verrous, état relu, « Déjà prise par » | oui |
| Prise contre renvoi ou retrait | interblocage | `tests/notifications/test_concurrency.py` | un seul ordre des verrous (R4) | sans objet |
| Intervention terminée sur place | envoi resté ouvert | `tests/notifications/test_alerts.py` | filtre `PLANNABLE`, fermeture par la passe (R5) | oui |
| Passe de la minute | échec à chaque passage | `tests/ops/test_notifications.py` | motif « notifications » de la surveillance (R14) | alerte de la surveillance |
| Clés | absentes ou invalides | `tests/ops/test_notifications.py`, `tests/notifications/test_push.py` | `push_keys --check` ; sans clés, rien n'est envoyé, appareils « pas encore prêts » | page des appareils, sortie de `push-setup` |
| Pastille | session expirée | `tests/e2e/test_notifications.py` | ancienne pastille gardée, page suivante vers la connexion | oui |
| Retour arrière | purge des congés de l'ancienne version | aucun (cas rare) | note au runbook (R18) | journal du service |

Critical gaps: 0.

### Worktree parallelization strategy
Sequential implementation, no parallelization opportunity : un module principal (`apps/notifications`) dont dépendent les petits changements d'`interventions`, `accounts`, `core` et `deploy`, dans une seule session de lot.

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports par défaut (fonctionnalité ~30x, tests ~50x, architecture ~5x).

- [x] **T1 (P1, human: ~1 j / CC: ~40min)** — interventions (planification) — Cœur commun, `mark_urgent`, `plan_urgent`, `cause`, sans changer la V1
  - Surfaced by: Architecture n°1 et n°5 (R2, R6), Tests n°1 (R11), outside n°4 (R15)
  - Files: `apps/interventions/services.py`, `apps/interventions/billing.py`, `apps/interventions/extensions.py`, `tests/interventions/`, `tests/test_boundaries.py`
  - Verify: `pytest tests/interventions tests/test_boundaries.py -q` (assertions existantes inchangées)
- [x] **T2 (P1, human: ~1 j / CC: ~40min)** — notifications (urgences) — `urgent.py` seul écrivain, ordre des verrous, fermeture des interventions terminées
  - Surfaced by: Step 0 n°1 (R1), Architecture n°3 et n°4 (R4, R5)
  - Files: `apps/notifications/urgent.py`, `tests/notifications/test_urgent.py`, `tests/notifications/test_concurrency.py`, `tests/notifications/test_alerts.py`
  - Verify: `pytest tests/notifications -q`
- [x] **T3 (P1, human: ~1 j / CC: ~30min)** — notifications (envoi) — Chiffrement, suffixe d'Apple, jeton de l'heure, envoi hors de la requête
  - Surfaced by: Architecture n°2 (R3), Qualité du code n°2 (R8), outside n°1 (R12)
  - Files: `apps/notifications/webpush.py`, `apps/notifications/push.py`, `tests/notifications/test_webpush.py`, `tests/notifications/test_push.py`
  - Verify: `pytest tests/notifications/test_webpush.py tests/notifications/test_push.py -q`
- [x] **T4 (P1, human: ~6 h / CC: ~25min)** — notifications (navigateur) — Pastille par `fetch`, activation depuis le geste, service worker qui affiche toujours
  - Surfaced by: Qualité du code n°1 et n°3 (R7, R9), amendement du service worker
  - Files: `apps/notifications/static/notifications/`, `apps/notifications/views.py`, `tests/e2e/test_notifications.py`
  - Verify: `pytest tests/e2e/test_notifications.py`
- [x] **T5 (P2, human: ~3 h / CC: ~15min)** — accounts (session) — Requête passive de la pastille
  - Surfaced by: outside n°6 (R17)
  - Files: `apps/accounts/middleware.py`, `apps/accounts/sessions.py`, `config/settings.py`, `tests/accounts/test_passive_session.py`
  - Verify: `pytest tests/accounts -q`
- [x] **T6 (P1, human: ~4 h / CC: ~20min)** — deploy (clés) — `push-setup` par `exec`, `env_file`, vérification
  - Surfaced by: Architecture n°6 (R10), outside n°5 (R16)
  - Files: `deploy/bin/fildeau.py`, `deploy/compose.yaml`, `apps/notifications/management/commands/push_keys.py`, `tests/ops/test_notifications.py`, `tests/ops/test_compose_contract.py`
  - Verify: `pytest tests/ops -q`
- [x] **T7 (P1, human: ~4 h / CC: ~20min)** — deploy (passe de la minute) — Passe pendant les opérations, heure notée, motif « notifications »
  - Surfaced by: outside n°2 et n°3 (R13, R14)
  - Files: `deploy/bin/fildeau.py`, `deploy/systemd/fildeau-notifications.service`, `deploy/systemd/fildeau-notifications.timer`, `deploy/server/bootstrap.sh`, `tests/ops/test_notifications.py`
  - Verify: `pytest tests/ops -q`
- [x] **T8 (P2, human: ~2 h / CC: ~10min)** — notifications (comptes) — Récepteur de désactivation sans effet pour un compte actif
  - Surfaced by: outside n°8 (R19)
  - Files: `apps/notifications/apps.py`, `tests/notifications/test_alerts.py`
  - Verify: `pytest tests/notifications/test_alerts.py -q`
- [x] **T9 (P2, human: ~2 h / CC: ~10min)** — docs (exploitation) — Runbook « Notifications » : version de Docker Compose, retour arrière
  - Surfaced by: outside n°5 et n°7 (R16, R18)
  - Files: `docs/operations/runbook.md`
  - Verify: relecture
- [x] **T10 (P2, human: ~2 h / CC: ~10min)** — tests (performance) — Nombre de requêtes fixe (tableau de bord, planning, notifications)
  - Surfaced by: Performance (états des urgences en une lecture), Tests (exigence)
  - Files: `tests/notifications/test_queries.py`
  - Verify: `pytest tests/notifications/test_queries.py -q`
- [x] **T11 (P1, human: ~1 j / CC: ~40min)** — notifications (parcours) — Tests des règles, des droits et parcours E2E
  - Surfaced by: Test review (29 manques, dont 4 E2E)
  - Files: `tests/notifications/`, `tests/e2e/test_notifications.py`, `tests/test_access_inventory.py`, `tests/core/test_coming_soon.py`
  - Verify: `pytest tests/notifications -q` ; `pytest tests/e2e/test_notifications.py`
- [x] **T12 (P3, human: ~30min / CC: ~5min)** — docs (backlog) — Suites R20 et R21
  - Surfaced by: TODO R20, R21
  - Files: `docs/plans/backlog.md`
  - Verify: relecture

Ces tâches sont reprises dans `tasks.md` (Spec Kit possède la liste ; ce tableau en donne l'origine).

### Unresolved decisions
Aucune : chaque choix de cette revue a une réponse (décisions automatiques autorisées).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 6 issues found
- Code Quality Review: 3 issues found
- Test Review: diagram produced, 29 gaps identified
- Performance Review: 2 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 2 items proposed to user (R20, R21 ; backlog du projet, pas de TODOS.md)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback completed (8 findings, resolved R12–R19) ; outside coverage unavailable
- Parallelization: 1 lanes, 0 parallel / 1 sequential
- Lake Score: 16/16 = answers picking a 10/10 option / answers scored for Completeness

Suppressed findings: none.

## Mise en œuvre (19.12.2026)

Choix faits en construisant le lot, dans le cadre de la spécification et de cette revue :

- Tests regroupés : la concurrence (`test_concurrency.py` du plan) et les alertes (`test_alerts.py`) sont dans `tests/notifications/test_urgent.py` (vingt prises simultanées ; prise et action du bureau en même temps, sans interblocage ni réponse perdue) ; le compte désactivé, dans `test_services.py` et `test_urgent.py` ; le nombre de requêtes fixe des pages (T10), dans `test_queries.py`.
- Un compte du bureau qui intervient aussi sur le terrain reçoit la carte réduite d'une urgence qui lui est envoyée ou proposée, et peut la prendre, comme un technicien.
- « Je la prends » après une autre prise : « Déjà prise par Tom T. » (`urgent.taken_by`, un seul point après l'initiale). Une demande changée entre l'ouverture du formulaire d'envoi et l'envoi : rien n'est envoyé, message `STALE_DISPATCH` (même contrôle de version que la V1).
- Passe de la minute : aussi pendant une sauvegarde, une mise en ligne ou un retour arrière (R13), remise seulement pendant la page de maintenance ; heure de la dernière passe réussie notée pour le motif « notifications ».
- `fildeau push-setup` : paire créée par `compose exec` dans l'application en service (R10), fichier relu par un nouveau conteneur de l'application ; si ce contrôle échoue, le fichier est retiré et la commande rend le code 12. Docker Compose 2.24 ou plus récent est exigé (`env_file` facultatif) : `bootstrap.sh` refuse avant toute installation.
- Écrans, après les planches côte à côte : pastille du tableau de bord qui porte l'état court de l'urgence (« Sans réponse », « Prise »…), texte complet pour les lecteurs d'écran ; au planning du jour, état court avec le texte complet en info-bulle (la ligne débordait à 1024 et 1280 px) ; encadré compact « Urgences à traiter » sur l'accueil du téléphone ; titre court « Envoyer en urgence » (il tient dans la barre du haut dès 1024 px) ; « Tout marquer comme lu » au-dessus de la liste, comme « Ajouter un employé » (s1-16).
- Correctif du service worker, trouvé par le parcours E2E du protocole de Chromium : un message illisible, `null` ou sans lien valable ouvrait « /undefined » ; il ouvre désormais la liste des notifications, avec le texte par défaut.
- Revue de sécurité dédiée et revue `/gstack-review` du diff : quatre corrections, chacune avec son test de régression.
  - Fiche réduite (`views_urgent.card`) : le détail ne se lit que pour une proposition encore ouverte, ou pour l'urgence ouverte de la personne qui l'a reçue ou prise tant que l'intervention est à elle au planning (`interventions_assigned_to`). Avant, celui qui avait pris une urgence d'équipe la lisait encore après qu'elle lui avait été retirée, annulée ou remplacée (`tests/notifications/test_views.py`).
  - « Rouverte » (`planning.changes`) : seulement un retour au planning (statut hors de `PLANNABLE` vers `PLANNABLE`). Avant, « Facturée » et « Non facturable » envoyaient « Intervention rouverte » au technicien (`tests/notifications/test_planning.py`).
  - Pastille : vue décorée par `sessions.passive_view`, connue comme passive dès `process_view` ; le rappel du jour de la double authentification attend une vraie page. Avant, il écrivait dans la session, qui était prolongée une fois par jour (`tests/accounts/test_passive_session.py`).
  - Activation d'un appareil (`devices.js`) : seuls les messages écrits pour la personne s'affichent ; une erreur du navigateur ou une page d'erreur reçue à la place du JSON laisse place au message général (`tests/e2e/test_notifications.py`, navigateur simulé).

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback completed, issues_found) | 8 findings, all resolved (R12–R19) |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 40 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback completed with 8 findings (5 Medium, 3 Low), each resolved through the decision ledger (R12–R19); no outside coverage claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (40 findings mapped to tasks T1–T12, every decision approved by authorized auto-decision) — eng review required

NO UNRESOLVED DECISIONS
