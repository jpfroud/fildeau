# Data Model: Employés, congés et jours fériés

Nouvelle application `staff` (couche au-dessus de `interventions`, D-180). Une seule migration additive (`staff/0001_initial`) : cinq `CreateModel` et la création des fiches des comptes existants (`CreateRowsForEach`, research.md R3). Aucune migration ailleurs : l'absence et la couleur de planning restent celles de 002.

## Employee (`staff_employee`) — fiche d'un employé

| Champ | Type | Règle |
|---|---|---|
| `user` | OneToOne → compte, clé primaire, `CASCADE`, `related_name="employee"` | une fiche par compte |
| `job_title` | texte 60, vide par défaut | « Installateur sanitaire » |
| `work_phone` | texte 30, vide par défaut | chiffres, espaces, `+`, `(`, `)`, `-`, `.` seulement (formulaire) |
| `start_date` | date, facultative | entrée en fonction |
| `activity_rate` | entier, 100 par défaut | contrainte : de 5 à 100 et multiple de 5 |
| `photo` | texte 200, vide par défaut | nom du fichier enregistré (`staff-photos/…`), jamais une adresse |

Lecture tolérante : `employee_of(user)` rend la fiche, ou une fiche vide non enregistrée si elle manque (compte créé par l'ancienne version pendant un déploiement).

## StaffSettings (`staff_staffsettings`) — une seule ligne (pk = 1)

| Champ | Type | Règle |
|---|---|---|
| `canton` | texte 2, vide par défaut | code d'un des 26 cantons ; vide = jours fériés inconnus |
| `worked_holidays` | JSON, liste vide par défaut | codes des jours fériés que l'entreprise travaille (connus du catalogue) |
| `retention_years` | entier, facultatif | 2, 3, 5 ou 10 ; vide = rien n'est effacé (D-075) |

Lue par `settings()` sans écrire ; écrite par la page « Jours fériés et fermetures » et par la page « Congés / Vacances » (conservation), `get_or_create(pk=1)` sous verrou.

## Closure (`staff_closure`) — fermeture de l'entreprise

| Champ | Type | Règle |
|---|---|---|
| `start_date`, `end_date` | dates | contrainte : fin ≥ début ; 366 jours au plus (formulaire) |
| `label` | texte 60 | « Fermeture de fin d'année » |
| `created_by` | → compte, `PROTECT` | |
| `created_at` | date et heure | |

Ajout et retrait au journal (`closure.add`, `closure.remove`) ; un retrait efface la ligne (donnée de l'entreprise, pas d'une personne).

## LeaveEntitlement (`staff_leaveentitlement`) — droit annuel

| Champ | Type | Règle |
|---|---|---|
| `employee` | → compte, `CASCADE`, `related_name="leave_entitlements"` | |
| `year` | entier | de 2000 à 2100 |
| `days` | décimal (5, 1) | de 0 à 365, par demi-journée |
| `carryover` | décimal (5, 1), 0 par défaut | de −365 à 365, par demi-journée |
| `updated_by` | → compte, `PROTECT` | |
| `updated_at` | date et heure | |

Contraintes : unique (`employee`, `year`) ; bornes ; demi-journées (`days * 2` entier). Journal `leave.entitlement` (année, valeurs).

## LeaveRequest (`staff_leaverequest`) — demande de congé

| Champ | Type | Règle |
|---|---|---|
| `employee` | → compte, `PROTECT`, `related_name="leave_requests"` | la personne qui part |
| `kind` | texte 10 | `vacances` (compte dans le solde) ou `conge` |
| `start_date`, `end_date` | dates | fin ≥ début ; 366 jours au plus |
| `period` | texte 10 | `journee`, `matin`, `apres_midi` (valeurs des absences de 002) ; vaut chaque jour |
| `note` | texte 200, vide par défaut | remarque de l'employé ; jamais au journal |
| `status` | texte 10 | `pending`, `accepted`, `refused`, `cancelled`, `withdrawn` |
| `created_by` | → compte, `PROTECT` | l'employé, ou la Direction pour une saisie directe |
| `created_at` | date et heure | |
| `decided_by` | → compte, facultatif, `PROTECT` | dernière décision (acceptation, refus, annulation, retrait) |
| `decided_at` | date et heure, facultative | |
| `decision_note` | texte 200, vide par défaut | motif du refus ; jamais au journal ; lu, comme la remarque, par l'employé et la Direction seulement (D-560) |
| `absence` | → `interventions.Absence`, facultative, `SET_NULL`, `related_name="+"` | absence créée à l'acceptation (intervenant) ; le planning refuse de la retirer tant que le congé est accepté (garde inscrite par `staff`, R9) ; une purge qui efface l'absence laisse la demande sans lien (R14) |

Contraintes : fin ≥ début ; valeurs de `kind`, `period`, `status` ; `decided_at` vide si et seulement si `pending` ; `absence` vide si `pending`, `refused` ou `cancelled`. Index : (`employee`, `start_date`), (`status`, `start_date`).

Transitions (ligne verrouillée par `select_for_update`) :

```
pending ──accept──▶ accepted ──withdraw──▶ withdrawn
   │ ├──refuse──▶ refused
   │ └──cancel (l'employé)──▶ cancelled
(saisie directe par la Direction) ──▶ accepted
```

Journal (`leave.request`, `leave.add`, `leave.accept`, `leave.refuse`, `leave.cancel`, `leave.withdraw`) : identifiants, type, jours et moment, jamais la remarque ni le motif.

## Lectures d'autres applications (sans migration)

- `interventions.Absence` : créée par `absences.add_absence` (motif « Congé ») à l'acceptation, retirée par `absences.remove_absence` au retrait ; effacée par `absences.purge_ended_before` (conservation).
- `interventions.WorkerColor` : écrite par `colors.choose_color` (choix de la Direction).
- `interventions.Assignment` : rendez-vous du jour pour l'état « En intervention ».

## Conservation (D-186)

Avec une durée de N ans : limite = aujourd'hui moins N ans ; effacés chaque nuit : demandes dont le dernier jour est avant la limite, absences du planning dont le dernier jour est avant la limite (retirées ou non), droits annuels des années terminées avant la limite. Les photos des comptes désactivés sont effacées chaque nuit, quelle que soit la durée.
