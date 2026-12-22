# Modèle de données : rendez-vous simples (spécification 025)

## Meeting (app `interventions`, table `interventions_meeting`)

| Champ | Type | Règle |
|---|---|---|
| `title` | texte, 120 au plus | obligatoire, espaces de tête et de fin ôtés |
| `kind` | choix `MeetingKind` | `visite` « Visite », `seance` « Séance », `atelier` « Atelier ou dépôt », `offre` « Offre à rendre », `autre` « Autre » |
| `start_date`, `end_date` | dates | `end_date >= start_date` ; 31 jours au plus (`appointments.MAX_DAYS`) |
| `slot` | choix `AppointmentSlot` ou vide | vide pour une offre seulement |
| `start_time`, `end_time` | heures, facultatives | seulement avec « Heures précises » ; fin après début |
| `place` | texte, 200 au plus | facultatif, texte libre |
| `note` | texte, 1 000 au plus | facultatif |
| `people` | plusieurs-à-plusieurs vers le compte (`related_name="meetings"`) | au moins une personne, sauf une offre (aucune) ; comptes actifs du personnel à l'ajout |
| `handed_at`, `handed_by` | date-heure et compte, facultatifs | offre seulement ; les deux ou aucun |
| `version` | entier positif | 1 à la création, +1 à chaque enregistrement |
| `created_by`, `created_at`, `updated_at` | compte et dates | posés par le service |
| `removed_by`, `removed_at` | compte et date-heure | retrait ; les deux ou aucun (`REMOVAL_COMPLETE`) |

Contraintes en base (noms préfixés `interventions_meeting_`) : dates dans l'ordre ; sorte valide ;
créneau valide ; forme d'une offre (`kind = offre` ⇔ `slot` vide, et alors un seul jour et aucune
heure) ; heures seulement avec « Heures précises », fin après début ; « Rendue » seulement pour une
offre et complète ; retrait complet. Index sur `(start_date, end_date)`.

Le nombre de personnes et leur sorte (personnel actif, jamais un sous-traitant) sont vérifiés par le
service, dans la transaction, car une contrainte ne lit pas une autre table.

`span()` rend le créneau (`appointments.Appointment`) ; une offre n'en a pas (vide).

États : **à venir / en cours / passé** (selon les jours, sans champ) ; **retiré** (`removed_at`) ;
pour une offre, **rendue** (`handed_at`). Un rendez-vous retiré ne revient pas.

## Notification (app `notifications`)

- Sortes de plus : `meeting_added` « Rendez-vous », `meeting_moved` « Rendez-vous déplacé »,
  `meeting_removed` « Rendez-vous retiré » ; contrainte `notifications_notification_kind_valid`
  élargie.
- Colonne facultative `meeting` vers `interventions.Meeting` (`CASCADE`, le rendez-vous n'est jamais
  effacé, seulement retiré). Texte gardé : la sorte, le jour et le moment, jamais le titre, le
  lieu ni un prix (R7).

## Journal (`core.AuditEntry`)

`object_type = "meeting"`, `object_id` = identifiant ; actions `meeting.create`,
`meeting.update` (champ, ancienne et nouvelle valeur ; personnes par leurs identifiants),
`meeting.remove`, `meeting.hand`, `meeting.unhand` (une offre devenue un rendez-vous perd
« Rendue » : `meeting.unhand` aussi). Changé à la réalisation (research.md R14) : la forme
`objet.geste` est celle de tout le journal (`absence.add`, `intervention.plan`…), et les
personnes y sont nommées par leurs identifiants, comme les absences, jamais par leur nom.
