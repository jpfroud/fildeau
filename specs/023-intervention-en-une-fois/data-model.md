# Data Model: Intervention en une fois

À l'origine, aucune table, aucune colonne, aucune migration ; depuis, le concierge de l'immeuble (D-616) et les contacts sur place après le premier (`OnsiteContact`, D-872 : intervention, personne, rôle, ordre ; migration `interventions.0014`, une table d'ajout). Les entités ci-dessous existent ; cette spécification les écrit dans un seul envoi.

## Intervention (`apps/interventions/models.py`, existante)

Champs écrits par l'envoi, dans cet ordre :

| Étape | Champs | Source |
|---|---|---|
| Création | numéro, demandeur, lieu, contact, facture, référence, objet, description, priorité, `created_by` | `services.submit_request` (inchangé) |
| Rendez-vous | `appointment_start_date`, `appointment_end_date`, `appointment_slot`, `start_time`, `end_time`, `status`, `version` | `services.plan_intervention` (cœur `_plan_locked`) |
| Durée comptée | `counted_minutes`, `version` | `corrections.set_counted` (D-262) |
| Travail déjà fait | `status` = « Terminée », `version` | `billing.apply(COMPLETE)` |

Transitions dans un même envoi : (création) « À planifier » → « Planifiée » (jour et au moins un intervenant) → « Terminée » (« Travail déjà fait »). Sans jour ni intervenant : « À planifier », comme avant.

Contraintes reprises de « Planifier » : rendez-vous valide (`Appointment.validate`), intervenants nouveaux actifs et du terrain. Contraintes propres à « Travail déjà fait » : un jour, dernier jour au plus aujourd'hui (heure de Genève), au moins un intervenant (D-461).

## Assignment (existante)

Une ligne par intervenant choisi, `assigned_by` = l'auteur de l'envoi.

## FieldSubmission (existante, D-040)

`token` (UUID, clé primaire), `intervention`, `actor`, `created_at`. Écrite en dernier par l'envoi ; un jeton ne crée qu'une intervention (D-463). Sens élargi : jeton d'un formulaire qui écrit une intervention, du terrain ou du bureau (le libellé « envoi du terrain » reste, sans migration).

## Journal (`record`, existant)

Ordre garanti (FR-006) : `intervention.create` ; `intervention.appointment`, `assignment.add` (un par intervenant), `intervention.status` (À planifier → Planifiée) ; `intervention.counted` ; `intervention.status` (Planifiée → Terminée). Même auteur partout.

## Notification (existante)

Planification ordinaire : « affecté » pour chaque intervenant, comme « Planifier ». « Travail déjà fait » : aucune (cause `already_done`, D-461).

## Journée d'un intervenant (lue, jamais enregistrée)

`agenda.worker_lines(day, reasons=False)` → `{identifiant du compte: [Line]}` ; chaque `Line` a un genre (absent, en intervention, sur un chantier, disponible, complet, fermé, rien de prévu, ne travaille pas) et un texte. Absences sans motif (D-462).
