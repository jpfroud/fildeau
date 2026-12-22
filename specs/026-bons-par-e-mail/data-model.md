# Data Model: Bons par e-mail (spéc. 026)

Une seule table change : `intake_receivedorder` (modèle `ReceivedOrder`, spéc. 009). Aucune nouvelle table, aucune donnée transformée. Migration `apps/intake/migrations/0002_message_text.py`, compatible avec la version en service (D-071, R8).

## ReceivedOrder : colonnes ajoutées

| Champ | Type | Défaut (base et Django) | Règle |
|---|---|---|---|
| `ReceivedOrder.proposed_contact_name` | `CharField(200)`, blank | `""` | Nom du contact sur place lu (R4), comme `Intervention.contact_name` (200). Effacé au traitement. |
| `ReceivedOrder.proposed_contact_role` | `CharField(20)`, blank, choix de `ContactRole` (spéc. 001) | `""` | `occupant` ou `concierge` selon le mot lu, vide sinon (le formulaire garde « Occupant »). Effacé au traitement. |
| `ReceivedOrder.proposed_contact_phone` | `CharField(50)`, blank | `""` | Un ou deux numéros tels qu'écrits, « / » entre eux, 50 caractères au plus (`Intervention.contact_phone`). Effacé au traitement. |
| `ReceivedOrder.proposed_floor` | `CharField(50)`, blank | `""` | Étage tel qu'écrit (« 3e », « rez-de-chaussée »), comme `Location.floor` (50). Gardé, comme l'adresse. |
| `ReceivedOrder.proposed_problem` | `TextField`, blank | `""` | Passages « Problème : », « Travaux : »… joints, 5 000 caractères au plus (description de la demande). Effacé au traitement. |
| `ReceivedOrder.contact_read_from` | `CharField(5)`, blank, choix `ReadFrom` | `""` | Provenance du nom et du rôle. Effacée avec eux. |
| `ReceivedOrder.phone_read_from` | `CharField(5)`, blank, choix `ReadFrom` | `""` | Provenance du téléphone. Effacée avec lui. |
| `ReceivedOrder.floor_read_from` | `CharField(5)`, blank, choix `ReadFrom` | `""` | Provenance de l'étage. |
| `ReceivedOrder.problem_read_from` | `CharField(5)`, blank, choix `ReadFrom` | `""` | Provenance du problème. Effacée avec lui. |
| `ReceivedOrder.message_text` | `TextField`, blank | `""` | Texte du message d'une ligne « aucune pièce jointe » (R2, D-449) : texte seul, nettoyé, 5 000 caractères au plus. Vide pour tout bon avec fichier, tout dépôt, toute ligne dont une pièce a été écartée et tout e-mail non lu (trop grand, illisible). Effacé au traitement. |
| `ReceivedOrder.message_cut` | `BooleanField` | `False` | Vrai si le texte a été coupé à 5 000 caractères. Remis à faux avec l'effacement du texte. |

Nouveau choix `ReadFrom(models.TextChoices)` : `pdf` « lu dans le PDF », `email` « lu dans l'e-mail ».

Choix modifié : `ProposedFrom.TEXT` garde sa valeur `text`, son libellé devient « Nom de la régie lu dans le texte » (le PDF ou l'e-mail) ; changement d'état seul, sans effet sur la base.

Toutes les colonnes ajoutées ont un `db_default` : une ligne écrite par la version encore en service (qui ne les connaît pas) reçoit la valeur vide de la base (R8). Aucun index : ces colonnes ne sont jamais cherchées (la recherche de « Bons reçus » reste celle de la spéc. 009). La liste « Bons reçus » ne lit pas `message_text` ni `proposed_problem` (`defer`).

## Cycle de vie (D-446)

| État du bon | Texte du message | Nom, rôle, téléphone, problème | Étage, régie, référence, adresse |
|---|---|---|---|
| À traiter (reçu) | gardé (ligne « aucune pièce jointe », D-449) | gardés | gardés |
| Sans suite (« Classer sans suite ») | gardé | gardés | gardés |
| Remis à traiter (« Remettre à traiter ») | gardé | gardés | gardés |
| Demande créée (« Créer l'intervention ») | effacé | effacés | gardés |
| Rattaché (« Rattacher », bon avec fichier seulement) | — (pas de texte) | effacés | gardés |
| Détaché après traitement (« Détacher ce bon », D-442) | — | restent effacés | gardés |
| Sans suite depuis plus de 90 jours | ligne effacée par la purge de nuit (009/FR-023) | ligne effacée | ligne effacée |

Effacement : `services.create_request` et `services.attach`, dans leur transaction ; la purge de nuit efface en plus ces champs de tout bon « Demande créée » ou « Rattaché » qui en aurait encore (R7). Les champs effacés forment une seule liste, `ReceivedOrder.PERSONAL_FIELDS` (`message_text`, `message_cut`, `proposed_contact_name`, `proposed_contact_role`, `proposed_contact_phone`, `proposed_problem`, `contact_read_from`, `phone_read_from`, `problem_read_from`), vidée par `services._close` vers « Demande créée » ou « Rattaché » et lue par la purge (revue technique, R3). La longueur de 5 000 caractères (texte gardé, problème proposé) est `body.KEPT`, égale à celle de la description de la demande, ce qu'un essai vérifie (revue technique, R5).

## Règles de validation

- Écrits seulement par `proposals.propose` (propositions) et `services.store_problem` (texte) ; jamais par un formulaire. Longueurs coupées avant l'écriture (`fields()`), comme les propositions de la spéc. 009.
- Jamais copiés dans le journal (`AuditEntry`), les notifications, les exports ou les messages d'erreur ; jamais servis à un technicien (vues `@office`, 403).
- `message_text` n'est affiché qu'échappé, en texte (`white-space: pre-wrap`) : aucun lien actif, aucune image, aucun HTML.

## Formulaire préremplie (`intake.views.initial_for`)

| Champ du formulaire (`RequestForm`) | Source |
|---|---|
| `contact_name` | `proposed_contact_name` |
| `contact_role` | `proposed_contact_role` s'il est rempli, sinon le défaut « Occupant » |
| `contact_phone` | `proposed_contact_phone` |
| `floor` | `proposed_floor` |
| `description` | `proposed_problem`, sinon, pour un bon sans fichier, `body.message_part(message_text)` (5 000 caractères au plus) |
| `requester_id`, `building_id` ou adresse, `work_order_ref` | inchangés (spéc. 009) |
