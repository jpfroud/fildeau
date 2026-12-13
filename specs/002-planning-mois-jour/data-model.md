# Data Model: Planning par mois et par jour

Trois tables nouvelles, une colonne nouvelle ; rien n'est modifié ni effacé dans les tables existantes. Toutes les migrations sont additives (D-071).

## `interventions.Absence` (nouvelle)

| Champ | Type | Règles |
|---|---|---|
| `worker` | FK → `accounts.User`, `PROTECT`, `related_name="absences"` | intervenant actif du terrain à la saisie |
| `start_date` | date | de 2000 à 2100 |
| `end_date` | date | ≥ `start_date` ; 366 jours au plus après (formulaire) |
| `period` | texte, choix `journee` (Toute la journée), `matin` (Matin), `apres_midi` (Après-midi) : ceux d'`AppointmentSlot`, sans « Heures précises » | vaut chaque jour de l'absence ; `Absence.span()` rend un `Appointment` |
| `reason` | texte, choix `conge` (Congé), `formation` (Formation), `autre` (Autre) | aucun champ libre, jamais de motif de santé |
| `created_by` | FK → `User`, `PROTECT`, `related_name="+"` | |
| `created_at` | horodatage, `auto_now_add` | |
| `removed_by` | FK → `User`, `PROTECT`, nul, `related_name="+"` | avec `removed_at` |
| `removed_at` | horodatage nul | vide = en vigueur |

- Contraintes en base : `end_date >= start_date` ; `period` et `reason` parmi les choix ; `removed_by` et `removed_at` nuls ou renseignés ensemble.
- Index : `(start_date, end_date)` ; les recherches par intervenant passent par la clé étrangère.
- Cycle de vie : en vigueur → retirée (définitif, sous `select_for_update` de la ligne ; une correction = retrait puis nouvelle saisie). Jamais supprimée dans ce lot ; durée de conservation à fixer avec le client (question 6 de la spec), effacement des absences anciennes au backlog.
- Chevauchement (même intervenant, en vigueur) : `overlapping_days` sur les deux `span()` (`journee` chevauche tout ; `matin` et `apres_midi` ne se chevauchent pas), comme les rendez-vous.

## `interventions.WorkerColor` (nouvelle)

| Champ | Type | Règles |
|---|---|---|
| `worker` | OneToOne → `accounts.User`, `CASCADE`, clé primaire, `related_name="planning_color"` | |
| `color` | texte, choix des 12 clés de la palette (`apps/interventions/colors.py`) | contrainte en base sur les choix |

- Créée à la première lecture d'un planning qui montre l'intervenant ; jamais modifiée par l'application dans ce lot (choix manuel : plus tard). L'attribution automatique n'est pas journalisée (aucune décision humaine, aucune donnée personnelle). Sauvegardée comme le reste.

## `core.WorkingDay` (nouvelle)

| Champ | Type | Règles |
|---|---|---|
| `weekday` | petit entier, clé primaire | 0 (lundi) à 6 (dimanche) |
| `morning_start`, `morning_end` | heure nulle | ensemble ou aucune ; début < fin |
| `afternoon_start`, `afternoon_end` | heure nulle | ensemble ou aucune ; début < fin ; si le matin existe, début ≥ fin du matin |

- Les sept lignes sont créées au premier enregistrement du formulaire ; avant, « horaires non renseignés ». Un jour sans plage est fermé.

## `core.SiteSettings.absences_tracked` (colonne nouvelle)

- Booléen, `default=False`, `db_default=False` : l'ancienne version, qui ignore la colonne, peut toujours créer la ligne des réglages.
- Vrai quand la Direction confirme que les absences de l'équipe sont saisies dans Fildeau (condition de « Disponible »).

## Journal (`core.AuditEntry`, existant)

| Action | Objet | Valeurs |
|---|---|---|
| `absence.add` | `absence`, identifiant | `new_value` : `worker=<id> <AAAA-MM-JJ>..<AAAA-MM-JJ> <period> <reason>` |
| `absence.remove` | `absence`, identifiant | `old_value` : même texte |
| `settings.update` | `settings`, 1 | champ `working_hours` (texte compact des 7 jours) ou `absences_tracked` (`oui`/`non`) |

## Lecture (aucune donnée stockée)

- **Repère** : intervenant, clé de couleur, initiales (distinctes parmi les personnes affichées), nom complet, mention (`compte désactivé`, `n'intervient plus sur le terrain`).
- **Ligne de disponibilité** : type (`absent`, `intervention`, `available`, `full`, `nothing`, `closed`), texte, plages.
