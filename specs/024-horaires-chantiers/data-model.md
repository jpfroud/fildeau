# Data Model: Moment des étapes de chantier et ouvriers prévenus

Phase 1 du plan ([plan.md](plan.md), [research.md](research.md)). Ajouts seulement ; aucune donnée existante réécrite.

## Step (`apps/worksites/models.py`, existante) — champs ajoutés

| Champ | Type | Règles |
|---|---|---|
| `slot` | texte, 10 caractères, choix `AppointmentSlot` (`journee`, `matin`, `apres_midi`, `heure`) | défaut et `db_default` « journee » ; libellé « moment » |
| `start_time` | heure, vide | renseignée si et seulement si `slot` = `heure` |
| `end_time` | heure, vide | renseignée si et seulement si `slot` = `heure` ; après `start_time` |

Contraintes (même forme que `interventions.Intervention`) :

- `worksites_step_slot_known` : `slot` parmi les quatre valeurs ;
- `worksites_step_slot_times` : (`slot` = `heure` ET les deux heures présentes ET `end_time` > `start_time`) OU (`slot` ≠ `heure` ET les deux heures vides).

Validation de saisie : `appointments.slot_errors` (R2), erreurs par champ (`slot`, `start_time`, `end_time`), appelée par `Step.clean`, `StepForm` et `PlannedStepForm`. Les dates et les autres contraintes de l'étape ne changent pas.

Migration `worksites/00NN_step_moment` (numéro suivant le dernier de `main` au développement, après ceux du lot L5) : `AddField` × 3 (avec `db_default` pour `slot`), `AddConstraint` × 2. Les étapes existantes valent « journee » sans heures : les contraintes sont vraies pour elles. La version en service, qui ignore ces colonnes, crée des étapes « journee » (D-071).

Journal : `worksite.step_add` écrit le moment avec les dates quand ce n'est pas « Toute la journée » (« Gros œuvre (Du 14.12.2026 au 18.12.2026, le matin) », dates au format de D-393) ; `worksite.step_update` reçoit le champ `moment` (ancien et nouveau en toutes lettres : « toute la journée », « le matin », « l'après-midi », « de 10:00 à 15:30 »). Historique de la fiche : « Moment de l'étape « … » modifié : toute la journée → le matin ».

## StepMoment (`apps/interventions/appointments.py`, valeur, sans table)

Le moment d'une étape tel que le planning le lit, sans importer `worksites`, à côté du vocabulaire des créneaux dont il tire ses mots (`SHORT`, `IN_A_SENTENCE`, heures écrites comme `Appointment.when()`) ; les horaires lui arrivent en valeurs (revue technique, RV5, RV8) :

| Élément | Sens |
|---|---|
| `slot`, `start_time`, `end_time` | copiés de l'étape |
| `all_day` | vrai pour « journee » |
| `window(day_hours)` | (début, fin) en minutes couvertes ce jour (R3 : séparation à la fin de la plage du matin de l'entreprise, sinon au début de celle de l'après-midi, sinon à midi) |
| `occupies(day_hours)` | faux pour « matin » sans plage du matin ce jour de la semaine, « apres_midi » sans plage de l'après-midi ; vrai sinon et sans horaires (R4) |
| `when` | « Matin », « Après-midi », « 10:00–15:30 » ; vide pour « Toute la journée » |
| `in_a_sentence` | « le matin », « l'après-midi », « de 10:00 à 15:30 » ; vide pour « Toute la journée » |

## SiteSpan et DaySite (registre `apps/interventions/sites.py` et `availability.py`, existants)

- `SiteSpan` reçoit `moment: StepMoment` (défaut « Toute la journée », pour les fournisseurs vides et les essais existants). Le fournisseur des chantiers (`apps/worksites/provider.py`) le remplit depuis l'étape déjà lue (`select_related`) : aucune requête de plus.
- `DaySite` reçoit `moment` et la fenêtre du jour (début, fin) ; les lignes « Sur chantier » l'écrivent et les plages libres la retirent (R6).

## DayCount (`apps/timesheets/rules.py`, existant) — champ ajouté

| Champ | Sens |
|---|---|
| `free` | plages de base du jour (arrêtées à l'instant pour aujourd'hui) moins les heures d'intervention saisies, en minutes ; vide si aucune base |

`base`, `inside` et `total` ne changent pas. Une journée tirée d'une semaine validée garde ses valeurs ; sa répartition entre chantiers lit `live.free` (R8).

## Notification (`apps/notifications/models.py`, existante) — sortes ajoutées

| Valeur (≤ 24) | Libellé | Appareil | Cible |
|---|---|---|---|
| `crew_added` | Ajout à une étape | « Ajout à une étape, chantier n° {number} » | fiche du chantier |
| `crew_removed` | Retrait d'une étape | « Retrait d'une étape, chantier n° {number} » | fiche du chantier |
| `crew_moved` | Étape déplacée | « Étape déplacée, chantier n° {number} » | fiche du chantier |
| `site_cancelled` | Chantier annulé | « Chantier annulé n° {number} » | fiche du chantier |
| `site_restored` | Chantier réactivé | « Chantier réactivé n° {number} » | fiche du chantier |

Cloche : le texte de l'appareil, « : », puis les faits composés par `worksites` (R11), 200 caractères au plus (`MAX_TEXT`). `worksite` renseigné ; aucun autre lien. Sortes admises pour un sous-traitant (avec celles des groupes). Effacement après 90 jours comme les autres (D-095). Migration `notifications/00NN_crew_kinds` : choix du champ `kind` seulement.

## CrewChange (`apps/worksites/notify.py`, en mémoire)

Ce qu'un enregistrement change pour une personne d'un chantier, calculé à la validation, après l'arrivée des relevés de l'enregistrement (revue technique, RV2), puis passé aux auditeurs :

| Élément | Sens |
|---|---|
| `person_id` | la personne prévenue (jamais l'auteur) |
| `worksite` | le chantier (numéro lu pour les textes) |
| `kind` | le plus fort : `site_cancelled` > `site_restored` > `crew_removed` > `crew_added` > `crew_moved` |
| `facts` | texte de la cloche : chaque étape concernée (rang, libellé, dates, moment), chaque changement précédé de son mot s'il y en a plusieurs |
| `short` | le même en nombres d'étapes (« retrait : 1 étape ; ajout : 2 étapes ») : la cloche le prend quand `facts` ne tient pas dans ses 200 caractères (revue technique, RV6) |

Transitions relevées par étape et par personne (R10) : absente → présente (ajout) ; présente → absente ou étape retirée (retrait) ; présente des deux côtés avec début, fin ou moment changé (déplacée) ; chantier annulé ou réactivé (chaque personne des étapes actives). Écartées : étape terminée au moment du geste ; fin avant aujourd'hui avant et après ; l'auteur.
