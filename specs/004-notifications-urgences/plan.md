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
  - `register_planning_listener(fn)` ; `planning_changed(intervention, before, after, actor)` appelé par `services.plan_intervention` et `billing.apply` avant la fin de leur transaction, avec deux `PlanningSnapshot` (statut, rendez-vous, ensemble des intervenants) ; un auditeur qui lève fait échouer l'enregistrement (cohérence : pas de planning sans sa notification).
  - `register_urgent_states(fn)` ; `urgent_states(interventions) -> {pk: UrgentState}` (texte, ton, rang) pour le tableau de bord, le planning (jour, semaine, mois), « Mon planning » et les fiches (FR-023).
  - `register_detail_box(fn)` ; `detail_boxes(request, intervention) -> list[Box]` (gabarit et contexte) pour l'encadré de l'urgence sur la fiche du bureau et sur celle du technicien.
- `apps/staff/notify.py` : `register(fn)` ; `notify_leave_decision` appelle chaque auditeur et journalise une erreur sans la propager (la transaction est déjà validée, D-188).
- Gabarits : ceux du dessous nomment des routes de `notifications` seulement dans une liste fermée (`base.html` : cloche ; `profile.html` : appareils ; `detail.html` : « Envoyer en urgence » ; `core/sections.py` : onglet du délai), vérifiée comme les liens vers `staff`.

### Notifications et pastille (D-216)

- `apps/notifications/services.py` est le seul module qui crée des notifications : `notify(recipients, kind, *, intervention=None, dispatch=None, leave=None, text, actor)` écarte l'auteur (FR-009) et les comptes inactifs, crée les lignes et programme l'envoi aux appareils après la validation (`transaction.on_commit`).
- Pastille : processeur de contexte `notifications.context_processors.bell` (`nav_unread`, compte paresseux, compte connecté seulement) ; dans `base.html`, la cloche mène à `notifications:list` et porte un point rouge avec le nombre (« 9+ ») et le texte caché « 3 notifications non lues ». `bell.js` recharge le fragment `notifications:bell` toutes les 60 s **seulement si la page est visible**, et aussitôt quand elle redevient visible : une page cachée ne prolonge pas la session (`SESSION_SAVE_EVERY_REQUEST`, expiration après 7 jours sans utilisation). Requête sans suivre de redirection : une session expirée garde l'ancienne pastille (jamais la page de connexion dans l'en-tête), la page suivante mène à la connexion.
- Liste : 50 par page, plus récentes d'abord ; chaque ligne : type, numéro, objet (ou son remplaçant), adresse courte et heure, lus à l'affichage **seulement si la personne voit encore l'intervention** (`interventions_visible_to`, ou la fiche réduite d'une proposition ouverte) ; sinon le texte gardé, sans lien (FR-013).
- Ouvrir (`/notifications/<id>/`) : marque lue, puis redirige vers la page liée si l'accès existe encore (fiche du bureau ou du technicien, fiche de l'urgence, page des congés), sinon affiche la notification seule. « Tout marquer comme lu » en `POST`.

### Envoi vers les appareils (D-210, D-218)

- `webpush.py` : `encrypt(payload, p256dh, auth, *, salt=None, server_key=None)` (RFC 8291, un enregistrement de 4096 octets), `vapid_header(endpoint, private_key, public_key, subject, now)` (RFC 8292, JWT ES256, 12 h de validité), `check_endpoint(url)` (research.md R2). Pur, sans base ni réseau ; testé contre l'annexe A de la RFC 8291.
- `push.py` : `deliver(devices, kind, number)` construit le texte (`push_text`, seul endroit qui le compose : « Urgence n° 2026-0142 »), l'adresse d'ouverture (`/notifications/<id>/`), chiffre et poste en parallèle (8 fils, 5 s chacun, 8 s en tout) par un transport remplaçable dans les tests ; 404 et 410 retirent l'appareil ; met à jour `last_success_at` ou `last_failure_at` ; ne journalise que des nombres. Sans clés : rien n'est envoyé, sans erreur.
- Activation (page `notifications:devices`, script `devices.js`) : détection (service worker, `PushManager`, iPhone hors écran d'accueil, autorisation refusée), puis `Notification.requestPermission`, `navigator.serviceWorker.register("/sw.js")`, `pushManager.subscribe` avec la clé publique (attribut de la page), et `POST` JSON (4 ko au plus, jeton CSRF en en-tête) vers `notifications:subscribe` : adresse et clés contrôlées, appareil créé ou repris (un abonnement = un compte), 10 appareils au plus par compte (le plus ancien est retiré), notification d'essai envoyée. Nom lisible tiré de l'en-tête `User-Agent` (« Safari sur iPhone »). La notification d'essai ne va pas dans la cloche.
- Service worker (D-213) : `/sw.js`, vue publique (seule route publique ajoutée à l'inventaire, `tests/test_access_inventory.py`), sans aucune donnée. Gestionnaires `push` (titre « Fildeau », texte reçu, étiquette, icône du site) et `notificationclick` (ouvre ou met au premier plan l'adresse reçue, refusée si elle n'est pas sur le site). Aucun gestionnaire `fetch`, aucun cache : D-041 reste vrai pour les pages.
- Compte désactivé (FR-007, FR-022) : un récepteur `post_save` sur l'utilisateur (comme `staff/signals.py`) retire ses appareils et déclenche aussitôt l'alerte des urgences qui l'attendaient.

### Clés VAPID (D-211)

- `manage.py push_keys` crée une paire P-256 et l'écrit sur sa sortie (`FILDEAU_PUSH_PUBLIC_KEY=…`, `FILDEAU_PUSH_PRIVATE_KEY=…`) ; `--check` dit seulement si l'environnement en a une paire valide.
- `fildeau push-setup` la fait créer par l'image en service (`compose run --rm --no-deps -T app python manage.py push_keys`, sortie lue par un tube, jamais affichée ni journalisée, même en cas d'échec), l'écrit dans `config/push.env` (0600, `write_private`) et refuse s'il existe déjà (changer de clé rendrait muets les appareils activés : retirer le fichier à la main d'abord, runbook).
- `deploy/compose.yaml` : `FILDEAU_PUSH_PUBLIC_KEY: ${FILDEAU_PUSH_PUBLIC_KEY:-}` et `FILDEAU_PUSH_PRIVATE_KEY: ${FILDEAU_PUSH_PRIVATE_KEY:-}` dans `x-app` (vides par défaut). `fildeau.py` ajoute les valeurs de `config/push.env` à l'environnement de chaque `docker compose` (`compose()` et la tâche de la minute) : la clé n'est jamais dans un argument.
- Réglages Django : `FILDEAU_PUSH_*` lus à l'environnement ; sujet du JWT : la première origine de `CSRF_TRUSTED_ORIGINS` (`https://<domaine>` sur le serveur, jamais écrit dans le dépôt).

### Changements importants du planning (FR-010 à FR-013, D-214)

Auditeur `planning.on_change(intervention, before, after, actor)` :

- intervenants ajoutés → `assigned` (jour et heures) ; retirés → `removed` (sans lien vers la fiche, FR-013) ; gardés : rendez-vous changé → `moved`, passage à « Annulée » → `cancelled` (sans motif), « Terminée » → « En cours » (`reopen`) ou « Annulée » → « À planifier » (`reactivate`) → `reopened` ;
- une notification par intervenant et par enregistrement, du type le plus fort, texte qui résume (FR-011) ; rien pour l'auteur (FR-009) ni pour les autres changements (FR-012 : `update_request`, pièces jointes, heures, statuts de facturation ne passent pas par l'auditeur ou n'y changent rien) ;
- pendant un envoi d'urgence (variable de contexte posée par `urgent.py`), l'intervenant désigné ou le preneur ne reçoit pas `assigned`/`moved` (il reçoit l'urgence) ; les intervenants remplacés reçoivent `removed` (FR-016, FR-018) ;
- une proposition à l'équipe encore ouverte est fermée (« n'est plus proposée ») quand le bureau planifie lui-même l'intervention ou l'annule ; une annulation ferme aussi un envoi désigné.

### Envoi d'urgence (`urgent.py`, D-217)

- `send_designated(intervention, *, worker, start, duration, message, version, actor)` et `propose_to_team(intervention, *, duration, message, version, actor)` : `check_office`, intervention verrouillée (contrôle de version de la V1), statut permis (FR-014), urgence ouverte précédente passée à `replaced` (contrainte unique : une seule ouverte), priorité « Urgente » par `interventions.services.mark_urgent` (nouveau, journalisé), puis :
  - désigné : `plan_intervention` aujourd'hui, créneau « Heures précises », début arrondi aux 5 minutes (vers le bas), fin = début + durée, au plus 23:55 (un début après 23:50 devient 23:50) ; ce seul intervenant ; notification `urgent` ; envoi à soi-même : aucune notification, état « prise en compte » aussitôt ;
  - équipe : destinataires = comptes actifs `is_field_worker` sans absence couvrant l'heure de début (`absences.in_force` et la demi-journée de l'absence), sauf l'auteur ; aucun → refusé (FR-017) ; ni rendez-vous ni intervenants touchés ; notification `urgent_offer`.
- Réponses : `answer(dispatch, *, actor, accept, reason)` (désigné seulement, une fois ; `urgent_ack` à qui a envoyé, `urgent_declined` à tout le bureau) ; `take(dispatch, *, actor)` : envoi verrouillé (`select_for_update`), état relu, destinataire vérifié, puis `interventions.services.plan_urgent_taker` (nouveau : même logique que `plan_intervention`, sans `check_office`, pour ce seul usage, après les contrôles de `urgent.py`), `urgent_taken` à qui a proposé ; sinon « Déjà prise par <nom> » ou « n'est plus proposée », sans rien changer (FR-018, SC-002).
- Bureau : `resend` (envoi ou proposition en attente : mêmes destinataires, ou pour l'équipe les disponibles du moment ; délai relancé, `alerted_at` vidé), `withdraw` (proposition ouverte), « Envoyer à quelqu'un d'autre » = nouvel envoi désigné (FR-020). Tout est journalisé (`core.audit.record`, actions `urgence.*`).
- Formulaire (FR-015) : mode, intervenant (pour chacun : absences du jour, interventions à cette heure, appareil actif, téléphone professionnel de `staff.Employee` en lien d'appel), début (maintenant arrondi), durée (30 min, 1 h, 1 h 30, 2 h, 3 h, 4 h, 6 h ou 8 h ; 1 h par défaut), message (200) ; rappel du rendez-vous et des intervenants qui seront remplacés ; « Proposer à l'équipe » absent pour une « Planifiée » (FR-014).
- État affiché (FR-023, `urgent_states`) : « Envoyée à <nom> · 14:02 », « Proposée à l'équipe · 14:02 », « Prise en compte par <nom> à 14:05 », « Prise par <nom> à 14:05 », « Refusée par <nom> », « Sans réponse » (attente au-delà de `alert_due_at`, calculé) ; un mot, pas une couleur seule. Ordre du bloc du tableau de bord (FR-024) : sans réponse et refusées, puis en attente, puis urgentes sans envoi, puis prises.
- Délai d'alerte (D-219) : `NotificationSettings` (une ligne, 10 minutes par défaut), page `notifications:settings` (Direction), onglet « Notifications » des Paramètres ; chaque envoi garde le délai de son départ.

### Alerte au bureau (`alerts.py`, D-212)

`fire_due_alerts(now)` : envois en attente (`sent`, `proposed`), sans alerte, échus (`alert_due_at ≤ now`) ou dont l'intervenant désigné est inactif, dont l'intervention est encore « À planifier », « Planifiée » ou « À poursuivre » (une « En cours » a quelqu'un sur place) ; chacun dans sa transaction, verrouillé avec `skip_locked`, `alerted_at` noté avec la création des notifications `urgent_unanswered` pour chaque compte actif du bureau (FR-021). Appelée par `manage.py notifications_tick` (une ligne `RESULT`), lancé chaque minute par `fildeau-notifications.timer` (`fildeau notifications-tick`, conteneur éphémère de la version en service, remis à la minute suivante pendant une sauvegarde ou une mise en ligne ; une version en service sans la commande, après un retour arrière, donne `absent` sans échec).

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
├── models.py                # Notification, Device, UrgentDispatch, NotificationSettings
├── migrations/0001_initial.py
├── services.py              # seul à créer des notifications ; lecture de la liste et de la pastille
├── webpush.py               # RFC 8291, RFC 8292, contrôle des adresses
├── push.py                  # envoi parallèle, transport remplaçable, textes vers les appareils
├── planning.py              # auditeur des changements importants
├── urgent.py                # envois, réponses, prise, renvoi, retrait, états affichés
├── alerts.py                # alerte au bureau
├── leave.py                 # auditeur des congés
├── context_processors.py, forms.py, views.py, urls.py
├── management/commands/notifications_tick.py, push_keys.py
├── static/notifications/    # sw.js (servi à la racine par une vue), devices.js, bell.js
└── templates/notifications/ # liste, pastille, appareils, envoi, fiche de l'urgence, délai, encadrés
apps/interventions/extensions.py                  # registres (nouveau)
apps/interventions/services.py, billing.py         # appels des auditeurs ; mark_urgent, plan_urgent_taker
apps/interventions/planning.py, views*.py          # états des urgences au tableau de bord, au planning, sur les fiches
apps/interventions/templates/interventions/        # home, detail, field/detail, field/_entry, planning (marques)
apps/staff/notify.py                               # register, appel des auditeurs
apps/core/templates/base.html, core/sections.py, core/urls_soon.py   # cloche, onglet, page « bientôt » retirée
apps/accounts/templates/accounts/profile.html       # lien vers les appareils
config/settings.py, config/urls.py                  # app, processeur de contexte, routes, réglages FILDEAU_PUSH_*
deploy/bin/fildeau.py, deploy/compose.yaml, deploy/server/bootstrap.sh
deploy/systemd/fildeau-notifications.{service,timer}
tests/notifications/          # chiffrement, envoi, services, urgences, alertes, droits, vues, concurrence
tests/ops/test_notifications.py
tests/e2e/test_notifications.py
```

**Structure Decision**: nouvelle app `notifications` en dernière couche ; les apps du dessous l'ignorent et l'appellent par des registres (D-214), comme `staff` pour les absences. L'envoi d'urgence vit dans `notifications` (backlog : ne pas migrer `interventions` en même temps que F1) ; `interventions` reçoit deux services (`mark_urgent`, `plan_urgent_taker`) et ses registres, sans migration.

## Rollout

1. Fusion et mise en ligne automatiques (D-078) : la migration crée cinq tables (compatible, D-071) ; la cloche, les changements importants, les urgences et leurs états marchent aussitôt ; l'alerte au bureau attend le minuteur, les notifications des appareils attendent les clés.
2. Étape sur le serveur, par la session principale (runbook, « Notifications ») : `bootstrap.sh files` (nouvelles unités et commande `fildeau`, minuteur activé, aucun service recréé) ; `fildeau push-setup` ; puis le bouton « Déployer le dev partagé », action `deploy` de la version en service (remplacement progressif, sans coupure) pour que l'application lise les clés. Possible pendant les heures de travail : aucune recréation à la main.
3. Retour arrière : une version précédente ignore les cinq tables ; `systemctl disable --now fildeau-notifications.timer` arrête l'alerte ; retirer `config/push.env` arrête les notifications des appareils à la mise en ligne suivante.

## Complexity Tracking

| Écart | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Chiffrement et signature écrits sur `cryptography` | Le protocole impose ce chiffrement ; une centaine de lignes vérifiées par les valeurs de la RFC évitent quatre dépendances (dont `aiohttp`) | `pywebpush` (dépendances lourdes) ; `http-ece` et `py-vapid` (deux dépendances, dont une publiée la veille) |
| Registres dans `interventions` et `staff` | Les notifications doivent connaître le planning sans que le planning importe `notifications` (frontières des couches) | Importer `notifications` depuis `interventions` : dépendance circulaire refusée par `tests/test_boundaries.py` |
| Une route publique de plus (`/sw.js`) | Le navigateur relit le service worker sans session (mise à jour), une redirection vers la connexion le casserait | Fichier statique sous `/static/` : portée limitée à `/static/`, les notifications n'ouvriraient pas les pages |
| Minuteur chaque minute | L'alerte au bureau doit partir même quand personne n'a l'application ouverte | Calcul à l'affichage seulement : aucune alerte sans page ouverte |
