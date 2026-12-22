# Data Model: Notifications et urgences

Nouvelle app `notifications`, migration `notifications/0001_initial` additive (quatre `CreateModel` et une table de liaison), compatible avec la version en service (D-071). Aucune colonne ajoutée ailleurs : `apps/interventions`, `apps/accounts`, `apps/core` et `apps/staff` sans migration (D-219 pour le réglage du délai).

## Notification (`notifications_notification`) : un message de Fildeau à une personne

| Champ | Type | Règle |
|---|---|---|
| `recipient` | → `accounts.User`, CASCADE | destinataire ; jamais l'auteur du geste (FR-009) |
| `kind` | texte 24, choix (ci-dessous) | type |
| `intervention` | → `interventions.Intervention`, nul, CASCADE | intervention liée |
| `dispatch` | → `UrgentDispatch`, nul, CASCADE | envoi d'urgence lié |
| `leave` | → congé de `staff`, nul, SET_NULL | congé lié (D-188, D-215) ; vide si le congé a été effacé |
| `text` | texte 200 | texte de la cloche : type, numéro, au besoin jour et heure ou prénom et initiale d'un employé ; jamais de prix, de facturation, de motif d'annulation ou d'« À poursuivre » (FR-027), ni d'adresse ou d'objet (lus à l'affichage, selon les droits du moment) |
| `title` | texte 200, vide par défaut | titre que la personne connaissait à l'envoi : objet de l'intervention, titre du rendez-vous ou nom du chantier ; la cloche le montre tel quel, même après un changement ou un retrait ; jamais vers l'appareil (D-625, migration d'ajouts `0012_snapshot`) |
| `place` | texte 200, vide par défaut | rue (et logement) connue à l'envoi, même règle (D-625) |
| `created_at` | date et heure | défaut maintenant |
| `read_at` | date et heure, nulle | lue le |

Types (`kind`) et texte envoyé à l'appareil (seulement le type et le numéro, FR-006) ; dans le code, une seule table `KINDS` de `models.py` donne pour chaque type le libellé de la cloche, le texte de l'appareil et la règle du lien (revue technique) :

| Valeur | Pour | Texte de l'appareil |
|---|---|---|
| `assigned` | intervenant affecté | « Nouvelle intervention n° 2026-0142 » (« Affectation » jusqu'au 22.12.2026, relecture du Safari d'iPhone, R-106) |
| `removed` | intervenant retiré | « Retrait n° 2026-0142 » |
| `moved` | intervenant affecté, jour ou heures changés | « Intervention déplacée n° 2026-0142 » |
| `cancelled` | intervenants affectés | « Intervention annulée n° 2026-0142 » |
| `reopened` | intervenants affectés | « Intervention rouverte n° 2026-0142 » |
| `urgent` | intervenant désigné | « Urgence n° 2026-0142 » |
| `urgent_offer` | intervenants qui reçoivent une proposition | « Urgence à prendre n° 2026-0142 » |
| `urgent_ack` | personne du bureau qui a envoyé | « Urgence prise en compte n° 2026-0142 » |
| `urgent_taken` | personne du bureau qui a proposé | « Urgence prise n° 2026-0142 » |
| `urgent_declined` | tout le bureau | « Urgence refusée n° 2026-0142 » |
| `urgent_unanswered` | tout le bureau | « Urgence sans réponse n° 2026-0142 » |
| `leave_request` | Direction | « Nouvelle demande de congé » |
| `leave_cancelled` | Direction | « Congé annulé » |
| `leave_decision` | employé | selon le geste (D-641) : « Réponse à votre demande de congé » (acceptée, refusée), « Un congé vous a été ajouté », « Votre congé a été retiré » ; absence notée au planning (D-642) : « Absence ajoutée », « Absence retirée » |
| `order_received` | bureau et Direction, sauf qui a déposé (spécification 009, FR-031, D-239) | « Bon reçu » |

Plusieurs changements dans un même enregistrement : une seule notification par intervenant (FR-011), du type le plus fort (`removed` > `cancelled` > `assigned` > `reopened` > `moved`), dont le texte résume le reste (« Intervention n° 2026-0142 déplacée et rouverte : jeudi 24, 14:00 »).

Index : `(recipient, -created_at)` pour la liste ; `(recipient)` partiel sur `read_at IS NULL` pour la pastille ; `(created_at)` pour l'effacement. Effacement : 90 jours après `created_at` (FR-008), par le crochet `purge_expired`.

## Device (`notifications_device`) : un appareil qui reçoit les notifications

| Champ | Type | Règle |
|---|---|---|
| `user` | → `accounts.User`, CASCADE | propriétaire |
| `endpoint` | texte 1000, unique | adresse du service de notification ; `https`, hôte de la liste connue (research.md R2) |
| `p256dh` | texte 100 | clé publique de l'abonnement (65 octets en base64url) |
| `auth` | texte 40 | secret d'authentification (16 octets en base64url) |
| `name` | texte 60 | nom lisible tiré du navigateur (« Chrome sur Android », « Safari sur iPhone ») |
| `activated_at` | date et heure | défaut maintenant |
| `last_success_at` | date et heure, nulle | dernier envoi réussi |
| `last_failure_at` | date et heure, nulle | dernier envoi en échec |

Un abonnement appartient à un seul compte : activé par un autre compte sur le même navigateur, il passe à ce compte (l'ancien ne reçoit plus rien sur cet appareil, D-218). Retiré sur une réponse 404 ou 410 du service et quand le compte est désactivé (FR-007). Rien n'est envoyé à un compte inactif.

## UrgentDispatch (`notifications_urgentdispatch`) : un envoi d'urgence

Gardé avec l'intervention, jamais effacé (B-77). Chaque envoi, renvoi, réponse, retrait et alerte va aussi au journal (`core.AuditEntry`).

| Champ | Type | Règle |
|---|---|---|
| `intervention` | → `interventions.Intervention`, PROTECT | |
| `mode` | texte 10 : `designated`, `team` | |
| `state` | texte 12 (ci-dessous) | |
| `sent_by` | → `accounts.User`, PROTECT | personne du bureau |
| `sent_at` | date et heure | défaut maintenant |
| `worker` | → `accounts.User`, nul, PROTECT | intervenant désigné ; pour l'équipe, le preneur après la prise |
| `starts_at` | date et heure, nulle | début demandé (désigné) ; début réel après la prise (équipe : heure de la réponse arrondie aux 5 minutes) |
| `duration_minutes` | entier positif | durée estimée, 30 à 480 (choix du formulaire, D-217), défaut 60 |
| `message` | texte 200 | facultatif ; dans l'application seulement |
| `recipients` | ↔ `accounts.User` | ceux qui ont reçu l'envoi (le désigné, ou chaque intervenant de la proposition) : seuls eux peuvent répondre ou voir la fiche réduite (FR-026) |
| `alert_delay` | entier, 5 à 60 | délai en vigueur à l'envoi, en minutes (FR-021) |
| `alert_due_at` | date et heure | envoi ou dernier renvoi + délai |
| `alerted_at` | date et heure, nulle | alerte au bureau envoyée ; remise à vide par un renvoi |
| `resent_at` | date et heure, nulle | dernier renvoi |
| `answered_at` | date et heure, nulle | réponse ou prise |
| `answer_reason` | texte 200 | raison facultative de « Je ne peux pas » |
| `closed_at` | date et heure, nulle | retrait, remplacement ou fermeture |
| `closed_by` | → `accounts.User`, nul, PROTECT | auteur du retrait ou du remplacement |

États (`state`) :

```text
designated : sent ──► acknowledged ──┐
              │  └──► declined ──────┤──► replaced (nouvel envoi) / closed (intervention terminée ou annulée)
              └────────────────────────┘
team       : proposed ──► taken ──────► replaced / closed
              └──► withdrawn (retirée par le bureau) / replaced / closed
```

- Ouverts (au tableau de bord, au planning, sur la fiche) : `sent`, `proposed`, `acknowledged`, `declined`, `taken`. Fermés : `withdrawn`, `replaced`, `closed`. Seul `urgent.py` écrit ces états (revue technique, R1) ; un envoi ouvert d'une intervention terminée par le technicien (passage qui ne touche pas le planning) est fermé par la passe de la minute et n'est plus affiché dès que l'intervention sort des statuts planifiables (R5).
- « Sans réponse » n'est pas un état enregistré : c'est `sent` ou `proposed` avec `alert_due_at` dépassé, calculé à l'affichage ; l'alerte, elle, est notée dans `alerted_at` (une seule par envoi ou renvoi).
- En attente de réponse : `sent`, `proposed` ; seuls ces deux états déclenchent l'alerte et acceptent un renvoi.

Contraintes :

- `UniqueConstraint(intervention)` partielle sur les états ouverts : une seule urgence ouverte par intervention ; deux envois en même temps : un seul passe (cas limite, en plus du contrôle de version de la V1).
- `CheckConstraint` : `mode = designated` ⇒ `worker` non nul ; `5 ≤ alert_delay ≤ 60` ; `30 ≤ duration_minutes ≤ 480`.
- Index `(state, alert_due_at)` partiel sur `alerted_at IS NULL` pour la tâche de la minute.

## NotificationSettings (`notifications_notificationsettings`) : réglage du délai d'alerte

Une seule ligne (`id = 1`, `CheckConstraint`), créée à la première lecture avec la valeur par défaut.

| Champ | Type | Règle |
|---|---|---|
| `alert_delay` | entier, 5 à 60 | défaut 10 ; réglé par la Direction (FR-021) |
| `updated_at` | date et heure, nulle | |
| `updated_by` | → `accounts.User`, nul, PROTECT | |

## Ce qui n'est pas enregistré

- Le texte envoyé à l'appareil : recalculé depuis `kind` et le numéro (FR-006), jamais gardé.
- Les clés VAPID : dans l'environnement du serveur (research.md R4), jamais dans la base.
- La raison d'un « Je ne peux pas » ne part jamais vers un appareil ; elle se lit sur la fiche du bureau.
