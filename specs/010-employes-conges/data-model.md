# Data Model: Employés, congés et jours fériés

Nouvelle application `staff` (couche au-dessus de `interventions`, D-180). Une seule migration additive (`staff/0001_initial`) : cinq `CreateModel` et la création des fiches des comptes existants (`CreateRowsForEach`, research.md R3). Aucune migration ailleurs : l'absence et la couleur de planning restent celles de 002.

Complément du lot L6 (22.12.2026) : `staff/0003`, additive elle aussi (deux colonnes de `Employee`, la table `EmployeeDocument`), compatible avec la version en service (D-071).

## Employee (`staff_employee`) — fiche d'un employé

| Champ | Type | Règle |
|---|---|---|
| `user` | OneToOne → compte, clé primaire, `CASCADE`, `related_name="employee"` | une fiche par compte |
| `job_title` | texte 60, vide par défaut | « Installateur sanitaire » |
| `work_phone` | texte 30, vide par défaut | chiffres, espaces, `+`, `(`, `)`, `-`, `.` seulement (formulaire) |
| `start_date` | date, facultative | entrée en fonction |
| `activity_rate` | entier, 100 par défaut | contrainte : de 5 à 100 et multiple de 5 |
| `photo` | texte 200, vide par défaut | nom du fichier enregistré (`staff-photos/…`), jamais une adresse |
| `work_email` | adresse e-mail (254), vide par défaut, aussi dans la base | e-mail professionnel (FR-025) ; montré au bureau seulement ; jamais au journal |
| `inactive_since` | date, facultative | premier jour hors de l'entreprise : le lendemain de la date de sortie (`User.last_day`, D-868), sinon le premier passage de la purge qui a vu le compte désactivé ; vidée quand il est actif de nouveau (FR-032) |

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
| `taken_before` | décimal (5, 1), 0 par défaut, aussi dans la base | de 0 à 365, par demi-journée ; « Déjà pris avant Fildeau », compté dans « Pris » (D-790, migration d'ajout `0004_taken_before`) |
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

## EmployeeDocument (`staff_employeedocument`) — document d'un employé (lot L6)

| Champ | Type | Règle |
|---|---|---|
| `employee` | → compte, `PROTECT`, sans relation inverse | la personne concernée |
| `kind` | texte 12 | `contrat`, `permis`, `attestation`, `formation`, `salaire` (D-864) |
| `period` | date, facultative | premier jour du mois d'une fiche de salaire ; vide pour les autres (`staff/0005`, additive) |
| `file` | fichier (200) | `staff-documents/<année>/<aléatoire><extension>` ; jamais servi par son adresse de fichier |
| `original_name` | texte 120 | nom d'origine assaini ; affichage et téléchargement seulement, jamais au journal |
| `content_type` | texte 30 | type reconnu sur le contenu : PDF, JPEG, PNG, WebP |
| `size` | entier | de 1 octet à 20 Mo |
| `sha256` | texte 64 | empreinte |
| `uploaded_by` | → compte, `PROTECT` | la Direction ; le Bureau aussi pour une fiche de salaire |
| `uploaded_at` | date et heure | |

Contraintes : valeurs de `kind` et de `content_type`, bornes de `size` ; une fiche de salaire a un mois (son premier jour) et est un PDF, un autre document n'a pas de mois. Ordre : le plus récent d'abord. Pas d'état : un retrait efface la ligne (le journal garde qui, quand, de qui et quelle sorte).

Journal (`employee_document.add`, `.open`, `.remove`) : objet `employee_document`, valeur `employee=<compte> kind=<sorte>`, puis `period=<année-mois>` pour une fiche de salaire.

## Lectures d'autres applications (sans migration)

- `interventions.Absence` : créée par `absences.add_absence` (motif « Congé ») à l'acceptation, retirée par `absences.remove_absence` au retrait ; effacée par `absences.purge_ended_before` (conservation).
- `interventions.WorkerColor` : écrite par `colors.choose_color` (choix de la Direction).
- `interventions.Assignment` : rendez-vous du jour pour l'état « En intervention ».

## Conservation (D-186)

Avec une durée de N ans : limite = aujourd'hui moins N ans ; effacés chaque nuit : demandes dont le dernier jour est avant la limite, absences du planning dont le dernier jour est avant la limite (retirées ou non), droits annuels des années terminées avant la limite. Les photos des comptes désactivés sont effacées chaque nuit, quelle que soit la durée.

Documents d'un employé (D-423) : effacés, ligne et fichier, quand le compte est désactivé depuis avant la limite (`inactive_since`) et que le document a été ajouté avant elle. Sans durée choisie, ou compte actif : jamais.

## Date de sortie (D-868)

`accounts.User.last_day` : date facultative, dernier jour compris (migration `accounts/0005_last_day`, d'ajout). Contrainte `accounts_user_last_day_staff` : jamais pour un sous-traitant, qui a `access_ends_on`. Elle est sur le compte, où l'accès se contrôle à chaque requête ; `accounts` ne dépend pas de `staff`. « Entre encore » s'écrit une seule fois : `User.still_here`, et `here_q` en base.

Journal (`object_type` = `account`) : `employee.archive`, `employee.departure` (date changée), `employee.reinstate`, avec les dates ; `account.deactivate` et `account.reactivate` quand l'accès change, sans auteur la nuit.
