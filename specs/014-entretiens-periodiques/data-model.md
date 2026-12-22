# Data Model: Entretiens périodiques (spécification 014)

Toutes les migrations sont additives et compatibles avec la version en service (D-071, `apps/core/migration_safety.py`) : tables nouvelles, colonnes avec valeur par défaut posée dans la base ou vide permis.

## maintenance.MaintenanceRule (« Entretien »)

| Champ | Type | Règles |
|---|---|---|
| `location` | FK `directory.Location`, PROTECT, `related_name="+"` | obligatoire |
| `requester` | FK `directory.Requester`, PROTECT, `related_name="+"` | obligatoire ; proposé d'après la régie de l'immeuble du lieu (`Building.managing_agency`) quand elle existe |
| `subject` | texte, 80 caractères au plus (`MAX_SUBJECT` de la V1) | obligatoire, espaces retirés |
| `description` | texte long | obligatoire, mêmes contrôles que la demande de la V1 |
| `every` | entier positif | 1 à 999 (contrainte en base) |
| `unit` | choix `day`, `week`, `month`, `year` | contrainte en base |
| `first_due` | date | première échéance de la série (R1) ; aujourd'hui ou plus tard à l'enregistrement et à chaque changement du rythme (contrôle du formulaire, D-250) |
| `ends_on` | date, vide permis | jamais avant `first_due` (contrainte en base) ; le formulaire la compare à la prochaine échéance effective, nouvelle comprise (revue technique, R13) : jamais une erreur de la base |
| `lead_days` | entier positif, 30 par défaut | 0 à 365 (contrainte en base) |
| `usual_workers` | plusieurs comptes (`accounts.User`), facultatif | comptes actifs du terrain au choix (D-258) |
| `state` | choix `active`, `suspended`, `stopped`, `active` par défaut | contrainte en base ; transitions ci-dessous |
| `counts_from` | date | jour à partir duquel les échéances comptent (R2) : enregistrement, reprise, changement du rythme ou de la prochaine échéance |
| `created_by` | FK `accounts.User`, PROTECT, `related_name="+"` | auteur de l'entretien, auteur des demandes créées (D-253) |
| `created_at`, `updated_at` | date et heure | |
| `version` | entier positif, 1 par défaut | augmentée à chaque enregistrement ; un formulaire ou une action périmés sont refusés sans rien écraser (comme FR-047 de la V1) |

Index : `(state, location)`. Tri de la liste : prochaine échéance calculée (R2), puis objet.

### Transitions de `state`

```text
active ──suspendre──▶ suspended ──reprendre (counts_from = aujourd'hui)──▶ active
active ──arrêter──▶ stopped (définitif)
suspended ──arrêter──▶ stopped (définitif)
```

- Modifier : possible en `active` et `suspended`. Le formulaire montre la « prochaine échéance » (champ `next_due` : la prochaine non servie, calculée), jamais `first_due` tel quel. Si le bureau change le rythme (`every`, `unit`) ou cette prochaine échéance, la nouvelle valeur (aujourd'hui ou plus tard) devient `first_due` et `counts_from = aujourd'hui` ; une fin antérieure à cette nouvelle valeur est refusée par le formulaire (R13). Sinon `first_due` et `counts_from` ne changent pas : réenregistrer une échéance déjà ramenée au dernier jour du mois ferait glisser la série (R1).
- `stopped` : plus aucune modification ni action ; lisible avec son historique.
- État affiché « Terminé » (sans colonne) : `active` dont la prochaine échéance non servie dépasse `ends_on`.

## maintenance.Occurrence (« Échéance servie »)

| Champ | Type | Règles |
|---|---|---|
| `rule` | FK `MaintenanceRule`, PROTECT, `related_name="occurrences"` | |
| `due_date` | date | unique avec `rule` (contrainte en base, R3) |
| `intervention` | OneToOne `interventions.Intervention`, PROTECT, `related_name="+"` | la demande créée pour cette échéance |
| `created_at` | date et heure | jour de création affiché dans l'historique |

Créée dans la même transaction que la demande (R3) : jamais l'une sans l'autre.

## Journal de l'entretien (table existante `core.AuditEntry`)

Pas de table nouvelle : `apps.core.audit.record(action, actor=…, object_type="maintenance_rule", object_id=<pk>, field=…, old_value=…, new_value=…)`, lu par l'index `core_audit_object_idx`.

| Action | Auteur | Contenu |
|---|---|---|
| `maintenance.create` | la personne du bureau | — |
| `maintenance.update` | la personne du bureau | une entrée par champ changé : `field`, ancienne et nouvelle valeur affichées (lieu, demandeur, objet, rythme, prochaine échéance, fin, délai, intervenants ; description : « modifiée », sans le texte) |
| `maintenance.suspend`, `maintenance.resume`, `maintenance.stop` | la personne du bureau | — |
| `maintenance.failed` | aucun (« Système ») | `field="due_date"`, `new_value` = l'échéance (AAAA-MM-JJ) ; une seule fois par échéance (FR-018) |

Le journal de la demande créée reçoit `intervention.create` (sans auteur, « Système », par `create_intervention(by_system=True)` : D-779) puis `intervention.maintenance` sans auteur (« Créée par l'entretien périodique », R4).

## interventions.Intervention (table existante, migration `interventions.0009`)

| Champ nouveau | Type | Règles |
|---|---|---|
| `kind` | choix `depannage` (« Dépannage »), `entretien` (« Entretien »), 12 caractères | `default` et `db_default` « depannage » ; contrainte en base sur les valeurs |
| `due_date` | date, vide permis | échéance d'une demande d'entretien ; vide pour un dépannage |

- `kind_label` devient une propriété : le libellé de `kind`. Dans la même tâche, `apps/interventions/planning.py` cesse de lire `Intervention.kind_label` sur la classe (`KIND_LABEL`, qui deviendrait un objet `property`) et lit la nature de chaque demande (revue technique, R2).
- `create_intervention` reçoit `kind` et `due_date` (facultatifs, « depannage » et vide par défaut) ; le formulaire de la V1 ne les montre pas.

## notifications.Notification (table existante, migration `notifications.000N_maintenance`)

- Deux types de plus, après le dernier type de `main` (`worksite_late` si F5 est fusionné) : `maintenance_due` (« Entretien à planifier ») et `maintenance_failed` (« Entretien non créé ») ; contrainte des types refaite avec tous les types de `main` (retrait, nouveaux choix, ajout) ; numéro de la migration : le numéro libre suivant de `main` au moment de la PR (plan, « Rollout »).
- Deux cibles de lien nouvelles, réservées au bureau (revue technique, R3) : `TO_TO_PLAN` pour `maintenance_due` (la fiche de la demande si la notification en porte une et qu'elle est visible, sinon « À planifier ») et `TO_MAINTENANCE` pour `maintenance_failed` (la liste des entretiens, où l'entretien concerné est signalé) ; un compte du terrain n'a aucun lien.
