# Data Model: bexio (lot F13, spécification 022)

Une seule migration, `apps/bexio/migrations/0001_initial.py` : quatre tables nouvelles, aucune colonne ni contrainte changée ailleurs (compatible avec la version en service, D-071). Les identifiants de bexio sont des entiers ; ses numéros (`nr`, `document_nr`) sont du texte. Chaque ligne qui désigne un objet de bexio garde l'identifiant de l'entreprise bexio (`company_id`) : un compte relié plus tard à une autre entreprise ne réutilise jamais ces liens (R3).

## Connection (« Connexion bexio »)

Une ligne au plus (`singleton`, unique et vrai). Effacée par « Déconnecter ».

| Champ | Type | Règles |
|---|---|---|
| `singleton` | booléen | vrai, unique, contrôlé |
| `state` | texte (choix) | `connected` (relié) ou `renew` (connexion à renouveler) |
| `company_id` | entier | entreprise bexio (`/2.0/company_profile`) |
| `company_name` | texte 200 | nom montré dans l'onglet |
| `bexio_user_id` | entier | utilisateur bexio qui a donné l'accès (`/3.0/users/me`) ; `user_id` et `owner_id` des créations |
| `connected_by` | compte, nul permis | Direction qui a relié (`PROTECT`) |
| `connected_at` | date et heure | |
| `access_token` | texte | chiffré (R4), vide quand `renew` |
| `refresh_token` | texte | chiffré (R4), vide quand `renew` |
| `access_expires_at` | date et heure, nul permis | renouvellement 60 s avant (R5) |
| `scopes` | texte 500 | droits accordés, tels que bexio les rend |
| `paused_until` | date et heure, nul permis | pause après un 429 (R6) |
| `last_success_at` | date et heure, nul permis | dernier appel réussi |
| `last_sync_at` | date et heure, nul permis | dernière relecture complète réussie (R9) |
| `last_problem_at` | date et heure, nul permis | |
| `last_problem` | texte 40 (choix) | sorte de la dernière erreur (R6), jamais un texte de bexio |
| `labour_article_id` | entier, nul permis | article de main-d'œuvre (FR-008) |
| `labour_article_code` | texte 100 | lu dans bexio au choix de l'article |
| `labour_article_name` | texte 200 | idem |

Transitions : (aucune ligne) → `connected` (retour d'autorisation réussi) ; `connected` → `renew` (refus du renouvellement, clé illisible, 401 après renouvellement) ; `renew` → `connected` (nouvelle autorisation) ; toute ligne → (aucune ligne) par « Déconnecter ».

## ContactLink (« Lien de contact »)

| Champ | Type | Règles |
|---|---|---|
| `requester` | demandeur (`directory.Requester`) | un lien au plus par demandeur (`OneToOne`, `CASCADE`) |
| `company_id` | entier | entreprise bexio du lien |
| `contact_id` | entier | identifiant du contact dans bexio |
| `contact_nr` | texte 50 | numéro du contact dans bexio |
| `contact_name` | texte 255 | nom lu dans bexio au moment du lien |
| `linked_by` | compte | Bureau ou Direction (`PROTECT`) |
| `linked_at` | date et heure | |

Changer de contact remplace la ligne ; défaire le lien l'efface ; chaque geste est au journal (ancien et nouveau numéro).

## Draft (« Brouillon bexio »)

| Champ | Type | Règles |
|---|---|---|
| `intervention` | intervention, nul permis | exactement un des deux (`CheckConstraint`), `CASCADE` |
| `worksite` | chantier, nul permis | idem |
| `attempt` | entier positif | 1, puis +1 après une annulation ou une suppression dans bexio |
| `api_reference` | texte 50, unique | `fildeau-i<id>-<essai>` ou `fildeau-c<id>-<essai>` (R7) |
| `company_id` | entier | entreprise bexio |
| `state` | texte (choix) | `pending`, `draft`, `invoiced`, `cancelled`, `deleted` |
| `claimed_until` | date et heure, nul permis | réservation du geste en cours (60 s) |
| `bexio_id` | entier, nul permis | identifiant de la facture dans bexio |
| `document_nr` | texte 50 | numéro de la facture dans bexio |
| `contact_id` | entier, nul permis | contact visé |
| `prepared_by` | compte | `PROTECT` |
| `prepared_at` | date et heure | |
| `sent` | JSON | résumé de ce qui a été envoyé : minutes facturables, nombre et empreinte du matériel, empreinte des travaux et des acomptes, identifiant du destinataire ; jamais un prix ni un montant |
| `bexio_status` | entier, nul permis | dernier état lu dans bexio (7, 8, 9, 16, 19, 31) |
| `read_at` | date et heure, nul permis | dernière lecture |
| `invoiced_at` | date et heure, nul permis | passage à « Facturée » d'après bexio |
| `problem` | texte 40 (choix), vide permis | `cancelled`, `deleted`, `reverted`, `reference_differs`, `reference_duplicate`, `status_differs`, `contact_missing`, `duplicate` (sens : « Problèmes » plus bas) |

Contraintes : une seule ligne ouverte (`pending`, `draft`, `invoiced`) par intervention et par chantier (unique partielle) ; `api_reference` unique.

Transitions : `pending` → `draft` (créé ou retrouvé dans bexio) ; `draft` → `invoiced` (états 8, 9, 16, 31) ; `draft` → `cancelled` (19) ou `deleted` (404) ; `invoiced` reste `invoiced` (une remise en brouillon dans bexio met `problem = reverted`, D-382) ; annulée ou supprimée dans bexio, elle passe à `cancelled` ou `deleted` avec « C'est vu » ou quand une autre facture se prépare (D-888) ; `pending` dont la réservation a expiré : repris par le geste suivant, qui cherche d'abord (R7), ou par la relecture, qui cherche sa référence (revue RV3).

Problèmes (`problem`) :

- `cancelled` (19) et `deleted` (404) : signalés ; un nouvel essai est possible ;
- `reverted` : facture remise en brouillon après « Facturée » (D-382) ;
- `reference_differs` : référence saisie à la main différente du numéro bexio ; la saisie est gardée ;
- `reference_duplicate` : numéro bexio déjà référence d'une autre intervention ou d'un autre chantier ; facturée quand même et signalée, comme dans la saisie à la main (FR-031) ;
- `status_differs` : intervention annulée ou « Non facturable », ou chantier annulé, alors qu'un brouillon ouvert existe ; rien n'est changé, ni dans Fildeau ni dans bexio ;
- `contact_missing` : contact du brouillon introuvable dans bexio ;
- `duplicate` : plusieurs factures portent la même référence (revue RV3).

Les problèmes d'un objet qui a quitté « À facturer » sont listés dans son en-tête (« À vérifier dans bexio ») ; les autres, sur sa ligne.

## DepositCheck (« Rapprochement d'acompte »)

| Champ | Type | Règles |
|---|---|---|
| `deposit` | acompte (`worksites.Deposit`) | `OneToOne`, `CASCADE` |
| `company_id` | entier | |
| `outcome` | texte (choix) | `paid`, `partial`, `open`, `cancelled`, `not_found`, `several` |
| `bexio_id` | entier, nul permis | facture trouvée |
| `amount_read` | décimal 12,2, nul permis | total lu dans bexio, pour signaler une différence ; jamais montré au terrain |
| `paid_on` | date, nulle permise | date du dernier paiement lu |
| `read_at` | date et heure | |

« Montant différent » se calcule à l'affichage : `amount_read` ≠ montant de l'acompte.

## Journal (`core.AuditEntry`, existant)

Actions nouvelles, sans montant ni secret : `bexio.connect`, `bexio.disconnect`, `bexio.renew` (système), `bexio.article`, `bexio.contact_link`, `bexio.contact_unlink`, `bexio.contact_create`, `bexio.draft` (objet : intervention ou chantier ; nouvelle valeur : numéro bexio), `bexio.invoiced` (système ; nouvelle valeur : numéro de la facture). Le journal d'une intervention les nomme en français (« Brouillon bexio préparé », « Facturée d'après bexio »). Un chantier passé « Facturé » d'après bexio garde `invoiced_by` = la personne qui a préparé le brouillon (contrainte de la fiche) et un journal « Système » (revue RV2).
