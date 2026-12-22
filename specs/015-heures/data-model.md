# Data Model: Heures (lot F6)

Tous les comptes sont des `accounts.User`. Clés étrangères en `PROTECT`, sauf mention. Rien ne s'efface (B-77) : retraits doux et lignes gardées. Chaque geste va au journal (`core.audit.record`) dans la même transaction.

## Champs ajoutés à `interventions` (migration `0010`, après `0009_kind_due_date` du lot F14)

### `Intervention.counted_minutes`

- Type : `PositiveIntegerField("durée comptée (minutes)", null=True, blank=True)`.
- Contrainte `interventions_intervention_counted_valid` : vide, ou de 5 à 5995 et multiple de 5 (FR-018 : de 5 min à 99 h 55, par 5 min).
- Changée seulement par `corrections.set_counted` : Bureau ou Direction, version contrôlée, refus si le statut est « Facturée ». Journal `intervention.counted`, champ `counted_minutes`, ancien et nouveau libellé (« 2 h 30 », « — »).

### `TimeEntry.outside_hours`

- Type : `BooleanField("en dehors des heures de travail", default=False, db_default=False)`.
- Contrainte `interventions_timeentry_outside_duration_only` : `outside_hours` faux, ou `start_time` vide (une marque sur une durée sans heures seulement).
- Posée par `fieldwork.record_hours`, `corrections.add_hours` et `corrections.correct_hours`, et proposée par « Terminer » passé minuit.
- Le libellé de la ligne (`TimeEntry.label`, journal et pages) ajoute « (en dehors des heures) ».

### Chronomètre commun (aucun champ)

Règle sur `Assignment.started_at` : au plus un démarrage par intervention, posé par le premier « Démarrer » sous le verrou de l'intervention. Il est remis à zéro par l'enregistrement de « Terminer » qui porte sa référence (`timer` = clé de l'affectation et heure du démarrage). Des démarrages multiples d'avant le lot restent terminables un par un. Un intervenant affecté ou le bureau peut aussi l'arrêter sans heures : journal `assignment.stop` (objet `intervention` ; qui l'avait démarré, et quand).

## `staff.WorkSchedule` (migration `0002`)

Jours de travail d'une personne à partir d'une date (FR-030, D-268).

| Champ | Type | Règle |
|---|---|---|
| `employee` | FK `User`, `related_name="work_schedules"` | personne |
| `valid_from` | `DateField("à partir du")` | |
| `monday_morning` … `sunday_afternoon` | 14 × `BooleanField(default=True)` | demi-journées travaillées |
| `created_by` | FK `User` | Direction |
| `created_at` | `DateTimeField(default=now)` | |
| `updated_by`, `updated_at` | FK `User` et date, facultatifs | dernier changement de cette ligne |

- Contrainte `staff_workschedule_one_per_date` : unique (`employee`, `valid_from`).
- Ordre : `employee`, `-valid_from`.
- Lecture : le réglage d'un jour est la ligne de plus grand `valid_from` ≤ jour. Sans ligne : les quatorze demi-journées.
- Une demi-journée ne compte que si l'entreprise a une plage ce jour-là (horaires).
- Journal `work_schedule.set` : objet `work_schedule`, champ `half_days`, ancien et nouveau résumé (« lun.–jeu., journées entières, à partir du 04.01.2027 »).

## `timesheets.Overtime` — heure supplémentaire notée (US4)

| Champ | Type | Règle |
|---|---|---|
| `worker` | FK `User`, `related_name="overtime_entries"` | personne suivie |
| `day` | `DateField` | ≤ aujourd'hui ; ≥ date d'entrée si elle est connue ; semaine non validée |
| `minutes` | `PositiveSmallIntegerField` | de 5 à 720, multiple de 5 |
| `worksite` | FK `worksites.Worksite`, facultatif | une étape gardée de ce chantier non annulé occupe ce jour (D-271) avec la personne dans son équipe |
| `note` | `CharField(max_length=200, blank=True)` | |
| `entered_by` | FK `User` | la personne elle-même, ou le bureau |
| `created_at` | `DateTimeField(default=now)` | |
| `removed_at`, `removed_by` | date et FK `User`, facultatifs | retrait doux, par l'auteur ou le bureau |

Contraintes :

- `timesheets_overtime_minutes_valid` : minutes entre 5 et 720, multiple de 5.
- `timesheets_overtime_removed_pair` : `removed_at` et `removed_by` vides ensemble.

Index (`worker`, `day`) ; index (`worksite`, `day`). Journal `overtime.add` et `overtime.remove` : objet `overtime`, ancien ou nouveau libellé (« 1 h 30 le 15.12.2026, chantier CH-2026-001 »).

## `timesheets.WeekValidation` — semaine validée (US2, D-261, D-266)

| Champ | Type | Règle |
|---|---|---|
| `worker` | FK `User`, `related_name="week_validations"` | |
| `monday` | `DateField` | un lundi (contrainte `timesheets_weekvalidation_monday`) |
| `validated_by` | FK `User` | Direction |
| `validated_at` | `DateTimeField` | |
| `snapshot` | `JSONField` | relevé, schéma ci-dessous |
| `reopened_at`, `reopened_by` | date et FK `User`, facultatifs | réouverture par la Direction |

Contraintes :

- `timesheets_one_active_validation` : unique (`worker`, `monday`) quand `reopened_at` est vide.
- `timesheets_weekvalidation_reopened_pair` : `reopened_at` et `reopened_by` vides ensemble.

États :

```text
(aucune) ──valider──▶ active ──rouvrir──▶ rouverte (ligne gardée)
                           ▲                    │
                           └──── valider ◀──────┘   (nouvelle ligne)
```

La réouverture est refusée pour un compte désactivé ou hors du terrain (la semaine ne pourrait plus être validée).

Journal :

- `timesheet.validate` : objet `timesheet_week`, l'identifiant de la ligne ; nouvelle valeur = « <nom>, semaine du 14.12.2026 : 27 h, dont 3 h en plus ».
- `timesheet.reopen` : même objet ; ancienne valeur = ces totaux.

Historique de la semaine (fiche des heures) : les lignes gardées de la personne pour ce lundi, de la plus ancienne à la plus récente (validée le … par …, rouverte le … par …).

### Relevé (`snapshot`, version 1)

```json
{
  "version": 1,
  "holidays_known": true,
  "hours_set": true,
  "days": [
    {
      "day": "2026-12-15",
      "kind": "work",
      "label": "Travail",
      "base": 480,
      "inside": 90,
      "outside": 0,
      "overtime": 0,
      "total": 480,
      "surplus": 0,
      "items": [{"number": "2026-0123", "text": "10:00–11:30"}]
    }
  ],
  "totals": {"base": 1440, "outside": 180, "overtime": 0, "total": 1620, "extra": 180, "surplus": 0}
}
```

- `kind` vaut `before_start`, `holiday`, `closure`, `off`, `absence` ou `work`.
- `label` est le texte affiché : « Férié · Noël », « Congé », « Travail · absence le matin ».
- D'une absence, seul son type entre dans le relevé, jamais sa remarque.
- `items` donne les interventions et les heures supplémentaires du jour, en texte affiché.
- Toujours sept jours, du lundi au dimanche ; minutes entières.
- Le relevé est lu entier : affichage, export, écart, heures d'un chantier.
- `version` vaut 1 ; une version future devra lire les précédentes.

## `timesheets.CorrectionRequest` — demande de correction (US5)

| Champ | Type | Règle |
|---|---|---|
| `worker` | FK `User`, `related_name="hours_requests"` | personne suivie, auteur de la demande |
| `day` | `DateField` | ≤ aujourd'hui |
| `message` | `CharField(max_length=500)` | 1 à 500 caractères, espaces retirés aux bords |
| `status` | `CharField(max_length=10)` | `pending`, `withdrawn` ou `answered` |
| `created_at` | `DateTimeField(default=now)` | |
| `withdrawn_at` | `DateTimeField`, facultatif | retrait par la personne |
| `answered_at`, `answered_by` | date et FK `User`, facultatifs | Direction |
| `answer` | `CharField(max_length=500, blank=True)` | 0 à 500 caractères |

Contraintes :

- `timesheets_one_pending_request_per_day` : unique (`worker`, `day`) quand `status` vaut `pending`.
- `timesheets_correctionrequest_status_valid` : `status` parmi les trois valeurs.
- `timesheets_correctionrequest_state_fields` : `withdrawn_at` rempli si et seulement si `status` = `withdrawn` ; `answered_at` et `answered_by` remplis si et seulement si `status` = `answered`.

États :

```text
pending ──retirer (la personne)──▶ withdrawn
pending ──répondre (Direction)───▶ answered
```

Au plus cinq demandes créées par personne et par jour, retirées comprises (vérifié à l'envoi).

Journal `hours_request.add`, `hours_request.withdraw` et `hours_request.answer`, objet `hours_request`. Le message et la réponse ne vont pas au journal : seulement le jour et l'état.

## `notifications` (migration `0005`, ou `0006` si le lot F14 fusionne avant)

Le champ `Notification.kind` (choix `Kind`, `CharField(24)`) reçoit deux valeurs. Contrainte `notifications_notification_kind_valid` refaite (RemoveConstraint, AlterField, AddConstraint, comme `0004`).

| Valeur | Libellé | Cloche | Appareil | Cible |
|---|---|---|---|---|
| `hours_request` | Demande de correction des heures | « Demande de correction des heures{facts} » (nom, jour) | « Demande de correction des heures » | `hours_review` → `timesheets:requests` (Direction) |
| `hours_answer` | Réponse sur les heures | « Réponse à votre demande de correction{facts} » (jour) | « Réponse à votre demande de correction » | `my_hours` → `timesheets:mine` (personne qui intervient encore) |

Jamais urgentes. Aucun champ nouveau dans `Notification`.

Lot L6 (22.12.2026, D-543, migration `0010_hours_changed`) : une valeur et un champ facultatif de plus.

| Valeur | Libellé | Cloche | Appareil | Cible |
|---|---|---|---|---|
| `hours_changed` | Heures changées par le bureau | le dernier geste et son jour (« Heures du 22.12.2026 corrigées par le bureau »), puis « (et 2 autres changements) » | « Vos heures ont changé » | `my_hours` → `timesheets:mine?semaine=<lundi>` |

`hours_day` (date, facultatif) : le jour dont « Mes heures » ouvre la semaine. `count` compte les changements du jour de calendrier : une ligne par destinataire et par jour, reprise sous le verrou de son compte.

## Valeurs calculées (jamais stockées, sauf dans le relevé)

### `DayCount` (`apps/timesheets/rules.py`)

`day`, `kind`, `label`, `base`, `inside`, `outside`, `overtime`, `total`, `surplus`, `extra` (= `total` − `base`), `items`, plus deux propriétés :

- `validated`, et alors qui et quand ;
- `live`, le calcul du moment, seulement pour une journée tirée d'un relevé, pour l'écart.

### `WeekRow`

`person`, sept `DayCount`, totaux, état (`running`, `to_validate`, `validated`), validation active, écart (jours), demandes en attente.

### `MonthHours` (`apps/staff/hours.py`)

`title` (« Heures – décembre 2026 »), `worked` (« 96 h »), `extra` (« + 6 h »), `url`. Mois en cours, du 1er à l'instant.

### `WorksiteHours` (`apps/worksites/hours.py`)

`total` (« 22 h 30 »), `people` : (nom, libellé) par personne, par nom.

### `HomeHours` (`apps/interventions/timekeeping.py`)

`label` (« 2 h 30 »), `url` (vide sans fournisseur).

### `Billable` (`apps/interventions/counted.py`)

`entered`, `counted` (ou rien), `billable`, `overrun` (0 si aucun), en minutes, avec leurs libellés.

## Personne suivie

Compte actif avec `is_field_worker`. Les autres comptes n'ont pas de feuille d'heures. Sans date d'entrée, aucune journée de base avant la création du compte. Les heures d'un compte désactivé ou sorti du terrain restent lisibles depuis sa fiche des heures, si des heures, des heures supplémentaires ou un relevé existent ; sans journée de base hors des semaines validées.
