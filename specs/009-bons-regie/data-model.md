# Data Model: Bons régie et demandes reçues

Nouvelle app `intake`, migration `intake/0001_initial` additive (trois `CreateModel`), compatible avec la version en service (D-071). Aucune colonne ajoutée ailleurs ; `apps/interventions` sans migration.

## ReceivedOrder (`intake_receivedorder`) : un bon reçu

Une ligne par fichier reçu (dépôt ou pièce jointe d'un e-mail), ou une ligne sans fichier pour un e-mail sans pièce jointe utilisable.

| Champ | Type | Règle |
|---|---|---|
| `source` | texte 10 : `depot`, `email` | obligatoire |
| `status` | texte 12 : `a_traiter`, `demande`, `rattache`, `sans_suite` | défaut `a_traiter` |
| `received_at` | date et heure | défaut maintenant ; tri de la liste |
| `file` | fichier (200) | `bons-recus/<année>/<uuid>.<ext>` ; vide pour une ligne sans fichier et après traitement (le fichier devient la pièce jointe) |
| `original_name` | texte 255 | nom assaini, affiché seulement |
| `content_type` | texte 50 | type reconnu sur le contenu (`application/pdf`, `image/jpeg`) |
| `size` | entier positif | octets du fichier gardé |
| `sha256` | texte 64, indexé | empreinte du contenu reçu (avant réduction d'une photo) ; vide sans fichier |
| `problem` | texte 20 | ligne sans fichier : `no_attachment`, `unsupported`, `too_large`, `heic`, `too_many`, `message_too_large`, `unreadable_message` ; sinon vide |
| `sender` | texte 254 | adresse de l'expéditeur, en minuscules ; vide pour un dépôt ou une adresse invalide |
| `sender_name` | texte 200 | nom affiché, nettoyé |
| `subject` | texte 300 | objet, nettoyé et coupé |
| `sent_at` | date et heure, nulle | en-tête `Date` valide et plausible, du 1.1.2000 à un jour après la relève (D-553) ; sinon nulle, « Date inconnue » |
| `message_key` | texte 64 | SHA-256 du `Message-ID`, à défaut de `<UIDVALIDITY>:<UID>` ; vide pour un dépôt |
| `uploaded_by` | → `accounts.User`, nul, PROTECT | auteur du dépôt |
| `reading` | texte 12 : `none`, `found`, `no_text`, `unreadable` | `none` : photo ou ligne sans fichier |
| `proposed_requester` | → `directory.Requester`, nul, SET_NULL | régie proposée |
| `proposed_from` | texte 10 : `sender`, `email`, `domain`, `text`, vide | provenance de la proposition |
| `proposed_reference` | texte 100 | référence du bon lue |
| `proposed_street`, `proposed_number`, `proposed_postal_code`, `proposed_city` | textes 200, 20, 5, 100 | adresse lue (mêmes longueurs que `Building`) |
| `proposed_building` | → `directory.Building`, nul, SET_NULL | immeuble connu de même clé |
| `intervention` | → `interventions.Intervention`, nul, PROTECT | demande créée ou choisie |
| `attachment` | → `interventions.Attachment`, nul, SET_NULL | pièce jointe produite (retirable depuis la demande) |
| `dismiss_reason` | texte 200 | motif du classement sans suite |
| `no_answer_on`, `message_left_on` | dates, nulles | « Contact avec le client » (D-870) : dernière date de chaque sorte ; case cochée = date présente ; jamais à venir |
| `contact_note` | texte, 2 000 à la saisie | note libre du bureau (D-870) ; hors de `PERSONAL_FIELDS` : gardée après le traitement, effacée avec le bon |
| `processed_at` | date et heure, nulle | traitement ou classement |
| `processed_by` | → `accounts.User`, nul, PROTECT | auteur du traitement |

Contraintes et index :

- `UniqueConstraint(message_key, sha256)` si `message_key` n'est pas vide : un même e-mail relevé deux fois ne recrée rien (FR-006) ; une seule ligne sans fichier par e-mail.
- `CheckConstraint` : `status = a_traiter` ou `processed_at` non nul ; `status = sans_suite` ⇒ motif non vide ; `status ∈ {demande, rattache}` ⇒ `intervention` non nulle.
- `Index(status, received_at)` (liste et pastille du menu) ; `sha256` indexé (doublons).
- Doublon (FR-020) : calculé, sans colonne : la plus ancienne autre ligne de même `sha256` non vide.

Transitions (toutes sous verrou de la ligne, `select_for_update`) :

```text
a_traiter ──Créer la demande──▶ demande
a_traiter ──Rattacher──────────▶ rattache
a_traiter ──Classer sans suite─▶ sans_suite ──Remettre à traiter──▶ a_traiter
sans_suite, classé depuis plus de 90 jours ──purge de nuit──▶ (effacé, ligne et fichier)
```

Une ligne sans fichier ne peut que être classée sans suite (ou remise à traiter). Après « Créer la demande » ou « Rattacher », le fichier du bon est copié en pièce jointe « Bon de travail » (non visible par le technicien), puis effacé de `bons-recus/` après la validation de la transaction (une seule copie, FR-022).

## SenderMemory (`intake_sendermemory`) : expéditeur retenu

| Champ | Type | Règle |
|---|---|---|
| `address` | texte 254, unique | adresse e-mail en minuscules |
| `requester` | → `directory.Requester`, CASCADE | régie choisie pour cette adresse |
| `ambiguous` | booléen | vrai dès que l'adresse a servi pour deux régies différentes (adresse de transfert, par exemple) : plus de proposition par l'expéditeur |
| `updated_at` | date et heure | mise à jour |

Mise à jour à chaque « Créer la demande » ou « Rattacher » depuis un bon reçu par e-mail, si le demandeur choisi est une régie.

## DeletedEmail (`intake_deletedemail`) : e-mail dont un bon a été supprimé (D-867)

| Champ | Type | Règle |
|---|---|---|
| `message_key` | texte 64, unique | même empreinte que `ReceivedOrder.message_key` ; ni personne, ni objet, ni texte |
| `deleted_at` | date et heure | purge de nuit après 90 jours (la relève ne relit jamais plus de 30 jours) |

Lu par la relève avant de recevoir un e-mail. Migration `0006_deleted_email`, une table de plus : la version en service l'ignore (D-071).

## MailboxState (`intake_mailboxstate`) : état de la relève

Une seule ligne (`id = 1`, contrainte), écrite par la relève seulement (`intake_fetch`) ; lue par « Paramètres », « Bons régie » et par le bandeau de « Bons reçus ».

| Champ | Type | Règle |
|---|---|---|
| `enabled` | booléen | vrai après chaque relève configurée ; faux après `fildeau intake-off` |
| `address` | texte 254 | adresse de la boîte relevée |
| `uidvalidity` | entier, nul | numéro de la boîte (IMAP) |
| `last_uid` | entier | dernier e-mail relevé |
| `pending_uid` | entier, nul | e-mail en cours de lecture, noté et validé avant sa lecture (research.md R3, plan R4) |
| `pending_tries` | entier | essais sur cet e-mail ; au troisième manqué (panne ou processus tué), il devient une ligne `unreadable_message` et la relève passe au suivant ; un e-mail illisible le devient dès le premier essai (D-553) |
| `last_run_at` | date et heure, nulle | dernière relève (réussie ou non) |
| `last_success_at` | date et heure, nulle | dernière relève réussie |
| `problem` | texte 12 : vide, `auth`, `connection`, `certificate`, `limit`, `other` | panne en cours |
| `problem_since` | date et heure, nulle | début de la panne en cours |

État affiché : « pas activée » (aucune ligne, ou `enabled` faux) ; « en panne » (`problem` non vide, ou aucune relève depuis 20 minutes) ; sinon « active ». Bandeau de « Bons reçus » : panne depuis plus d'une heure.

## Journal (`core.AuditEntry`, objet `received_order`)

| Action | Quand | Valeurs |
|---|---|---|
| `bon.receive` | bon reçu (dépôt ou relève) | nouvelle : source et nom du fichier (ou raison) ; auteur du dépôt, sinon « Système » |
| `bon.demand` | demande créée depuis le bon | nouvelle : numéro de la demande |
| `bon.attach` | bon rattaché | nouvelle : numéro de la demande |
| `bon.dismiss` | classé sans suite | nouvelle : motif |
| `bon.delete` | supprimé par le bureau (D-867) | ancienne : provenance (« E-mail » ou « Dépôt »), jamais un nom ni un texte |
| `bon.restore` | remis à traiter | ancienne : motif |
| `bon.contact` | « Contact avec le client » enregistré et changé (D-870) | ancienne et nouvelle : les dates ; « note changée », jamais son texte |
| `bon.purge` | purge de nuit | nouvelle : nombre effacé (objet vide) |

La demande garde son propre journal (D-051) : « Demande créée », « Pièce jointe ajoutée » (bon de travail), « Modification » de la référence. Jamais de texte lu, de corps d'e-mail ni de mot de passe au journal.
