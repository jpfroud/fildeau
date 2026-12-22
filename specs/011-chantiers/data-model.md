# Data Model: Chantiers (lot F5)

**Date**: 2026-12-19 | **Spec**: [spec.md](spec.md) | **Research**: [research.md](research.md)

Nouvelle app `apps/worksites`, migration `worksites/0001_initial` (créations seulement). Une migration `notifications/0004` (régénérée après `0002_chat` du lot F10 et `0003_order_received` des bons reçus, fusionnés d'abord) ajoute le type de notification des retards. Aucune migration dans `interventions`, `directory`, `accounts`, `core` ni `staff`. Identifiants de code en anglais, libellés en français. Rien n'est supprimé par l'application (B-77) : les retraits sont « doux » (`removed_at`).

## WorksiteCounter

Compteur des numéros, une ligne par année (comme `InterventionCounter`).

| Champ | Type | Règle |
|---|---|---|
| `year` | entier positif, clé primaire | année du jour de création, à Zurich |
| `last_number` | entier positif | dernier numéro donné ; verrouillé (`select_for_update`) à chaque attribution |

## Worksite (chantier)

| Champ | Type | Règle |
|---|---|---|
| `number` | texte (20), unique, non modifiable | « CH-AAAA-NNN » (D-222), attribué à la création, jamais réutilisé |
| `name` | texte (120) | obligatoire ; peut se répéter (le numéro distingue) |
| `requester` | → `directory.Requester` (PROTECT) | client, obligatoire |
| `building` | → `directory.Building` (PROTECT) | lieu, obligatoire |
| `quote_reference` | texte (50), vide permis | bureau seulement (jamais dans le contexte d'une page du terrain) |
| `quote_amount` | décimal (12, 2), vide permis, ≥ 0 | bureau seulement ; contrainte `quote_amount >= 0` |
| `manager` | → compte (PROTECT), facultatif | responsable : tout compte actif |
| `team` | plusieurs → comptes (`worksite_teams`) | équipe par défaut : comptes actifs qui interviennent sur le terrain |
| `cover` | → `Photo` (SET_NULL), facultatif | photo du chantier, choisie parmi ses photos ou envoyée avec la fiche ; vidée quand cette photo est retirée ; à défaut la plus récente des photos non retirées, puis l'illustration |
| `cancelled_at`, `cancelled_by` | date et heure, → compte (PROTECT) ; vides permis | annulation par le bureau ; vides = non annulé ; contrainte : les deux vides ou les deux remplis |
| `invoice_reference` | texte (50), vide permis | référence de facture bexio ; remplie = « Facturé » |
| `invoiced_at`, `invoiced_by` | date et heure, → compte ; vides permis | dernière saisie de la référence ; contrainte : remplis si et seulement si la référence l'est |
| `created_at`, `created_by` | date et heure, → compte (PROTECT) | |
| `updated_at` | date et heure | |

Contraintes : pas annulé et facturé à la fois (`cancelled_at` vide ou `invoice_reference` vide).

### Valeurs calculées (`WorksiteQuerySet.with_progress(today)`, jamais stockées)

Sur les étapes actives (`removed_at` vide) :

- `steps_total` (nombre), `steps_done` (terminées), `first_day` (plus petit début), `last_day` (plus grande fin), `last_done_at` (dernière fin) ;
- `progress` = `steps_done * 100 // steps_total` (0 sans étape) ;
- `finished` = `steps_total > 0 et steps_done == steps_total`.

Un seul juge (revue du plan, R4) : `apps/worksites/states.py` dit l'état d'un chantier et d'une étape, et le retard. La liste, ses filtres (`?etat=`), les compteurs et les blocs prennent les lignes de `with_progress(today)` (une requête) et filtrent en Python ; aucune autre écriture de ces règles. La prise des retards (`late.py`) doit choisir ses étapes en SQL, sous verrou : un test de parité la compare à `states.step_state`.

### État (FR-004, D-224)

```text
annulé ─────────────────────────────── « Annulé »        (cancelled_at rempli)
terminé et référence de facture ────── « Facturé »       (bureau seulement ; le terrain lit « Terminé »)
terminé sans référence ─────────────── « Terminé »       (bureau : « À facturer »)
une étape terminée ou commencée ────── « En cours »      (steps_done > 0 ou first_day <= today)
sinon ──────────────────────────────── « En préparation » (aucune étape, ou toutes à venir)
```

Transitions : la fin de la dernière étape rend le chantier « Terminé » (il entre dans « À facturer ») ; une réouverture ou une nouvelle étape le rend « En cours » ; la référence de facture le rend « Facturé » ; effacée, il redevient « Terminé » ; l'annulation (refusée s'il est facturé) le sort de tout sauf de la liste « Annulés » ; la réactivation le rend tel qu'il était.

Gestes refusés sur un chantier facturé (D-224) : ajouter, modifier, retirer une étape ; terminer ou rouvrir une étape ; changer le numéro ou le montant du devis, ou le budget d'heures (D-674). Gestes refusés sur un chantier annulé : tous, sauf la réactivation (bureau).

## Step (étape)

| Champ | Type | Règle |
|---|---|---|
| `worksite` | → `Worksite` (PROTECT), `steps` | |
| `label` | texte (120) | obligatoire |
| `start_date`, `end_date` | dates | obligatoires ; contrainte `end_date >= start_date` |
| `team` | plusieurs → comptes (`worksite_steps`) | copiée de l'équipe par défaut à l'ajout, modifiable ; vide permis |
| `done_at`, `done_by` | date et heure, → compte (PROTECT) ; vides permis | fin de l'étape ; contrainte : les deux vides ou les deux remplis |
| `late_notice_end` | date, vide permis | date de fin déjà signalée à la Direction (D-223) |
| `removed_at`, `removed_by` | date et heure, → compte ; vides permis | retrait doux : seulement par le bureau, étape non terminée, sans photo ni observation non retirées |
| `created_at` | date et heure | |

Index : (`start_date`, `end_date`) pour le planning ; (`end_date`) partiel sur les étapes non terminées et actives pour les retards et les échéances.

Numérotation (calculée) : rang parmi les étapes actives du chantier, ordonnées par (`start_date`, `end_date`, `id`) ; « Étape n sur N ».

Jours occupés (calculés, D-271) : les jours d'ouverture de l'entreprise entre `start_date` et `end_date`, moins les jours fériés et les fermetures (`apps/interventions/planning.py`, `site_days`, à partir des jours ouvrés de la période lus une fois par page). Planning, cartes et compteur « Chantier » ne montrent une étape que ses jours occupés ; une étape sans jour occupé dans la période, ou sans personne dans son équipe, n'y paraît pas (fiche, liste et échéances seulement). Le retard, lui, compte en jours de calendrier (`end_date < today`).

État calculé d'une étape (jour `today`) :

```text
done_at rempli ─────────────────── « Terminée »
end_date < today ───────────────── « En retard » (rouge et écrit)
start_date <= today ────────────── « En cours »
sinon ──────────────────────────── « À venir »
```

Segments d'une carte « Étape n sur N » : un par étape active, dans l'ordre, chacun « done », « late », « current » ou « todo » selon cet état.

## Photo (photo de chantier)

| Champ | Type | Règle |
|---|---|---|
| `worksite` | → `Worksite` (PROTECT), `photos` | |
| `step` | → `Step` (PROTECT), facultatif | photo de l'étape ; vide = photo du chantier |
| `observation` | → `Observation` (PROTECT), facultatif | photo jointe à une observation |
| `file` | fichier (`chantiers/photos/…`) | image réduite (JPEG, 2048 px au plus, `apps/interventions/photos.py`) |
| `original_name` | texte (120, comme les pièces jointes) | nom nettoyé de 100 caractères au plus (`apps/core/uploads.py`, `safe_name`) |
| `size` | entier positif | octets du fichier gardé |
| `uploaded_at`, `uploaded_by` | date et heure, → compte (PROTECT) | |
| `removed_at`, `removed_by` | vides permis | retrait doux par l'auteur ou le bureau ; fichier effacé après la validation |

Contrainte : l'étape et l'observation, si elles sont remplies, appartiennent au même chantier (contrôlé par le service ; la base garde `worksite` obligatoire). Une photo jointe à l'observation d'une étape porte aussi cette étape : le rappel « sans photo » (FR-012) compte les photos non retirées de l'étape.

## Observation

| Champ | Type | Règle |
|---|---|---|
| `worksite` | → `Worksite` (PROTECT), `observations` | |
| `step` | → `Step` (PROTECT), facultatif | |
| `text` | texte (2000) | obligatoire, nettoyé des blancs ; jamais envoyé en notification ([F146]) |
| `created_at`, `author` | date et heure, → compte (PROTECT) | |
| `removed_at`, `removed_by` | vides permis | retrait doux par l'auteur ou le bureau |

## Document (plan ou document)

| Champ | Type | Règle |
|---|---|---|
| `worksite` | → `Worksite` (PROTECT), `documents` | |
| `kind` | choix « plan » ou « document » | onglet Plans ou Documents |
| `label` | texte (120), vide permis | à défaut, le nom du fichier |
| `file` | fichier (`chantiers/documents/…`) | les fichiers de la rubrique « Documents » (`apps/core/office_files.py`, D-694) |
| `original_name`, `content_type`, `size` | | comme la rubrique ; contraintes : type connu, taille selon le type, jamais un plan pour une vidéo ou un tableur, un tableur jamais montré à l'équipe |
| `has_prices` | booléen | « Contient des prix » |
| `team_visible` | booléen | « Visible par l'équipe » ; contrainte de la base : jamais avec `has_prices` |
| `uploaded_at`, `uploaded_by` | date et heure, → compte (PROTECT) | |
| `removed_at`, `removed_by` | vides permis | retrait doux par le bureau ; fichier effacé après la validation |

Visible au terrain : `team_visible` vrai, `has_prices` faux, non retiré, chantier visible. Une seule fonction le décide, `access.field_documents(user, worksite)`, lue par les onglets, leurs nombres et l'adresse du fichier (revue du plan, R4).

## Notification (app `notifications`, migration 0002)

- Valeur nouvelle `worksite_late` du champ `kind` (« Chantier en retard ») : cloche « Chantier n° {number} : étape(s) … en retard (fin prévue le …) », appareil « Chantier en retard n° {number} » ; jamais de nom, d'adresse ni de prix.
- Champ nouveau `worksite` → `Worksite` (SET_NULL), facultatif.
- Contrainte du type (`notifications_notification_kind_valid`) refaite avec la nouvelle valeur.
- Lecture d'un type inconnu (D-270, livrée avant ce lot) : les quatre lectures du type (`Notification.info`, `services.link`, `push.push_text`, `push.deliver`) passent par une seule fonction tolérante ; la version précédente montre le texte enregistré, sans lien ni erreur, jamais urgent, rien vers les appareils ; un retour arrière ne casse donc pas la liste des notifications. `notify()` reste stricte.
- Conservation : la purge des notifications existante (D-177).

## Journal (`core.AuditEntry`, sans migration)

| `object_type` | `object_id` | actions |
|---|---|---|
| `worksite` | pk du chantier | `worksite.create`, `worksite.update` (un élément par champ changé, avant et après), `worksite.cancel`, `worksite.restore`, `worksite.invoice`, `worksite.photo_add`, `worksite.photo_remove`, `worksite.observation_add`, `worksite.observation_remove`, `worksite.document_add`, `worksite.document_update`, `worksite.document_remove` |
| `worksite_step` | pk de l'étape | `worksite.step_add`, `worksite.step_update`, `worksite.step_remove`, `worksite.step_done`, `worksite.step_reopen` |

Le journal n'est lu que par le bureau (fiche du chantier) ; il ne contient jamais de mot de passe ni de secret.

## Conservation (règle commune du backlog)

| Donnée | Durée |
|---|---|
| Chantier, étapes, observations, équipes | conservés avec le dossier, sans limite, comme les interventions (D-199, B-77) |
| Photos et documents | conservés avec le chantier ; fichier effacé seulement quand une personne autorisée le retire |
| Notifications de retard | purge des notifications (D-177) |
| Journal | celui de l'application (inchangé) |
