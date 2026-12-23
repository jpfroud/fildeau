# Modèle de données : Bon de travail signé

Migration additive `apps/interventions/migrations/0008_visits.py` (D-071, `apps/core/migration_safety.py`) : `AddField` avec `null` ou `db_default`, `CreateModel`, `AddConstraint`, `AddIndex` ; aucun `RunSQL`, aucun `RunPython`, aucune donnée réécrite. Les interventions existantes n'ont ni objet, ni passage, ni étiquette (FR-033).

## Intervention (modifiée)

| Champ | Type | Règle |
|---|---|---|
| `subject` | texte (80) | facultatif, `db_default=""` ; espaces réduits à la saisie, une valeur faite d'espaces compte comme vide ; saisi et modifié par le bureau à tout statut, journalisé comme les autres champs |

Propriété `title` : `subject`, sinon `text.headline(description, 80)` (R6 : première phrase de la première ligne, coupée au dernier mot entier, « … »). Aucune colonne : calculée.

## Attachment (modifiée)

| Champ | Type | Règle |
|---|---|---|
| `label` | texte (10), choix `PhotoLabel` : `avant` « Avant », `pendant` « Pendant », `apres` « Après » | facultatif, `db_default=""` ; seulement pour une photo (contrainte `label = '' OR kind = 'photo'`) |
| `visit` | clé vers `Visit`, `PROTECT`, `null` | posée une fois, à l'enregistrement du passage qui la compte ; photo visible par le terrain seulement |

## TimeEntry et MaterialLine (modifiées)

| Champ | Type | Règle |
|---|---|---|
| `visit` | clé vers `Visit`, `PROTECT`, `null` | posée à l'enregistrement du passage qui la compte (R1) ; une ligne qui remplace une ligne couverte (correction du bureau) reprend le passage de l'ancienne |

Index : `(intervention, visit)` sur les deux tables (lignes sans passage d'une intervention).

## Visit (nouvelle)

Un passage = la fin d'une visite au téléphone, avec la preuve du client. Ajout seul (FR-015).

| Champ | Type | Règle |
|---|---|---|
| `intervention` | clé, `PROTECT` | |
| `recorded_by` | clé vers l'utilisateur, `PROTECT` | l'intervenant qui termine |
| `recorded_at` | date et heure | celle de l'enregistrement |
| `outcome` | texte (15), choix `VisitOutcome` : `terminee` « Intervention terminée », `a_poursuivre` « À poursuivre » | |
| `proof` | texte (10), choix `VisitProof` : `signature` « Signature du client », `absent` « Client absent », `refus` « Refus de signer » | |
| `signer_name` | texte (100) | non vide pour `signature`, vide sinon |
| `remark` | texte (300) | vide pour `signature` ; facultative pour `absent` et `refus` |
| `summary` | texte | texte JSON canonique exact du récapitulatif (`visits.Summary`, version 1, D-193, R8, R17) : partie attestée, contexte, issue et date |
| `continue_reason_kind`, `continue_reason`, `continue_access` | textes | copie du motif de « À poursuivre » au moment du passage (bureau seulement) ; vides pour `terminee` |

Aucune colonne modifiable (R13). Contraintes : valeurs des choix ; nom ⇔ signature ; remarque vide pour la signature ; motif vide pour `terminee`. Index : `(intervention, recorded_at)`. Ordre : `recorded_at`, puis `id` ; « Passage 1, 2… » se calcule à l'affichage.

Garde du modèle (FR-015), ajout seul strict : `save()` refuse toute modification d'une ligne existante, `delete()` refuse ; le gestionnaire refuse `update()`, `delete()` et `bulk_update()` ; aucune exception. La base ne l'impose pas encore (TODO D14, avec D-070) ; les empreintes du journal (R2) font voir un changement d'une seule des deux tables.

Marques calculées à la lecture (aucune colonne) :

- « corrigé par le bureau après la signature » (R13) : une ligne d'heures ou de matériel couverte par le passage est retirée ; date et auteur : `removed_at` et `removed_by` du premier retrait.
- « ajouté après la signature », ou « après le dernier passage » si ce passage n'est pas signé (R14, D-809) : ligne d'heures ou de matériel active sans passage, dans une intervention qui a au moins un passage ; de même une photo du rapport sans passage, ajoutée depuis le dernier.

## VisitSignature (nouvelle)

Une par passage signé ; table à part pour ne jamais charger l'image avec la liste des passages ni par une jointure depuis les lignes (R19).

| Champ | Type | Règle |
|---|---|---|
| `visit` | clé unique (clé primaire) vers `Visit`, `PROTECT` | exactement pour `proof = signature` (seul écrivain : `record_visit` ; test) |
| `image` | octets | PNG 500 × 200 en niveaux de gris dessiné par le serveur ; 100 Ko au plus (contrainte de la base sur la longueur) |

Les traits reçus ne sont pas gardés (R16). Même garde d'ajout seul que `Visit`.

## StockPhrase (nouvelle)

| Champ | Type | Règle |
|---|---|---|
| `text` | texte (200) | non vide (espaces réduits) |
| `rank` | entier positif | ordre d'affichage ; monter et descendre échangent deux rangs |
| `active` | booléen | 100 phrases actives au plus (contrôle du service, sous verrou) |

Aucune phrase fournie d'avance ; données fictives locales seulement (`seed_demo`).

## Journal (`apps/core`, existant)

| Action | Détails (jamais de nom de signataire, de remarque ni de traits) |
|---|---|
| `visit.record` | intervention, passage, issue, preuve, SHA-256 du texte du récapitulatif enregistré et de l'image (R2, R16, R17) |
| corrections du bureau | entrées existantes de la V1 (la marque du passage se calcule) |
| `attachment.label` | pièce jointe, ancienne et nouvelle étiquette |
| `phrase.create`, `phrase.update`, `phrase.move`, `phrase.deactivate`, `phrase.reactivate` | phrase |
| changement de l'objet | entrée existante de la modification de la demande (champ `subject`) |

## Récapitulatif (`visits.Summary`, JSON version 1)

Partie attestée : `hours` (jour, intervenant, plage ou durée en minutes), `totals` (par intervenant et total, en minutes), `material` (quantité écrite en texte, unité, libellé), `photos` (nombre), `report` (texte entier). Contexte : `version`, `number`, `title`, `address`, `workers` (intervenants affectés sans heures). À l'enregistrement s'y ajoutent `outcome` et `recorded_at`. Empreinte du formulaire : SHA-256 du JSON canonique (clés triées, séparateurs sans espaces, UTF-8) de la partie attestée seulement (R20). Texte enregistré : JSON canonique exact du tout (R17), son SHA-256 au journal. Jamais : prix, facturation, motif, journal, coordonnées de personnes (FR-006). Une version inconnue est refusée à la lecture.
