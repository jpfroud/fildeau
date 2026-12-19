# Data Model: Documents et recherche globale (lot F8)

Une seule table nouvelle : `documents_document` (migration `documents/0001_initial`, additive). Les pièces jointes de la V1 (`interventions.Attachment`) et les fichiers des chantiers (`worksites.Document`, `worksites.Photo`) restent tels quels : la rubrique les lit (R2), sans migration dans leurs apps.

## Document (documents de la rubrique)

| Champ | Type | Règle |
|---|---|---|
| `file` | fichier, 200 caractères | nom généré `documents/<année>/<aléatoire>.<ext>` par `documents/files.py` (extension tirée de `CONTENT_TYPES`, D-286), écrit par `core.uploads.save_upload` ; jamais le nom envoyé |
| `original_name` | texte, 120 | nom envoyé, assaini (`core.uploads.safe_name`), pour l'affichage et le téléchargement |
| `content_type` | texte, 30 | `application/pdf`, `image/jpeg`, `image/png`, `image/webp`, `video/mp4`, `video/quicktime` (contrainte tirée de `CONTENT_TYPES` de `documents/files.py`, jamais de `core.uploads.EXTENSIONS`, qui fixe les contraintes des autres apps : D-286) ; reconnu sur le contenu (V1 pour PDF et images, R4 pour les vidéos) |
| `size` | entier positif | 20 Mio au plus, 50 Mio pour une vidéo (contrainte selon le type, même table) |
| `sha256` | texte, 64 | empreinte du contenu (preuve, jamais de fusion de doublons) |
| `label` | texte, 120, vide permis | libellé ; vide : le nom d'origine le remplace partout (`title`) |
| `is_plan` | booléen, faux | « C'est un plan » ; seulement pour un PDF ou une image (contrainte : jamais pour une vidéo) |
| `building` | → `directory.Building`, PROTECT, facultatif | rattachement « immeuble » |
| `location` | → `directory.Location`, PROTECT, facultatif | rattachement « lieu » (logement ou partie commune) |
| `intervention` | → `interventions.Intervention`, PROTECT, facultatif | rattachement « intervention » |
| `team_visible` | booléen, faux | « Montré à l'équipe » ; faux = « Bureau seulement » (D-104) |
| `has_prices` | booléen, faux | « Contient des prix » |
| `uploaded_by` | → compte, PROTECT | auteur |
| `uploaded_at` | date et heure, index | ajout ; tri de la liste et « Documents récents » |
| `removed_at`, `removed_by` | facultatifs | retrait (le fichier est effacé après l'enregistrement, la ligne reste) |

Contraintes en base (noms préfixés `documents_document_`) :

- `one_target` : au plus un des trois rattachements (immeuble, lieu, intervention) est rempli ; aucun = « Entreprise » ; aucune clé vers les chantiers (D-289 : leurs fichiers restent dans F5 ; la migration ne dépend pas de F5) ;
- `prices_never_shown` : jamais `team_visible` et `has_prices` ensemble (D-280, comme `worksites_document_prices_never_shown`) ;
- `content_type_valid`, `size_valid` (selon le type), `plan_not_video`, `label_valid` (sans espace seul ni retour à la ligne), `removal_complete` (`removed_at` et `removed_by` ensemble).

Propriétés : `title` (libellé ou nom d'origine), `nature` (`video` pour une vidéo ; `plan` si `is_plan` ; `photo` pour une image ; `document` pour un PDF), `target_kind` (`company`, `building`, `location`, `intervention`), `is_removed`.

Cycle de vie : ajouté (bureau) → modifié (libellé, plan, rattachement, visibilité, prix ; journal avant et après) → retiré (bureau ; fichier effacé à la validation de la transaction ; ligne et journal gardés, comme le retrait d'une pièce jointe de la V1 ; FR-008, FR-027). Pas de suppression de ligne ; pas d'effacement automatique.

## Rangée de la liste réunie (lecture seule, R2)

Colonnes communes des quatre requêtes réunies, construites par une seule fonction depuis une seule liste (toutes en annotations nommées, mêmes types, même ordre : revue technique) ; tri par `at`, `source`, `pk` décroissants ; nombre total = somme des comptages des branches, avec les mêmes filtres ; avant la fusion de F5, les deux branches des chantiers manquent :

| Colonne | Rubrique | Pièce jointe (V1) | Plan ou document de chantier | Photo de chantier |
|---|---|---|---|---|
| `source` | `doc` | `att` | `wsdoc` | `wsphoto` |
| `pk` | id | id | id | id |
| `title` | libellé ou nom | nom (le libellé d'une pièce jointe de la V1 est l'étiquette de la photo, pas un titre) | libellé ou nom | nom |
| `number` (adresse de la rangée sans lecture de plus) | — | numéro de l'intervention | numéro du chantier | numéro du chantier |
| `nature` | selon le type et `is_plan` | `bon`, `photo` ou `document` (selon `kind`) | `plan` ou `document` (selon `kind`) | `photo` |
| `type` (type du fichier, pour l'icône du bloc « Documents récents » : PDF, vidéo ou image) | `content_type` | `content_type` | `content_type` | `image/*` |
| `at` | `uploaded_at` | `uploaded_at` | `uploaded_at` | `uploaded_at` |
| `author_id` | `uploaded_by` | `uploaded_by` | `uploaded_by` | `uploaded_by` |
| `intervention_id` | rattachement | intervention | — | — |
| `worksite_id` | — (jamais, D-289) | — | chantier | chantier |
| `building_id`, `location_id` | rattachement | — | — | — |
| `team_visible` | `team_visible` | `visible_to_field` | `team_visible` | vrai (visible par l'équipe du chantier) |
| `has_prices` | `has_prices` | faux (pas de case en V1) | `has_prices` | faux |
| `filed` (document rangé, D-281) | vrai | `kind = document` | vrai | faux |

Filtres (appliqués à chaque requête avant la réunion) : vue (`filed` seulement, ou tout), nature, rattachement (entreprise : rubrique sans rattachement ; immeubles et lieux ; chantiers ; interventions), période (`at` ≥ maintenant − 7 ou 30 jours), texte (mots au début des mots du titre ou du nom, R7). Droits : R3.

## Résultat de recherche (lecture seule, R6)

- `Group` : `key` (une clé de `ORDER`, `core/search.py` ; l'ordre des groupes vient de cette liste, pas d'un rang porté par chaque fournisseur), `title` (« Interventions »), `total` (nombre de résultats, celui de la liste « Voir tout »), `hits` (dix au plus), `more_url` (liste filtrée, ou vide).
- `Hit` : `title`, `detail` (ligne secondaire : adresse, date, rattachement…), `url`, `icon` (classe d'icône).

## Tableau de bord (lecture seule, R8)

- `OfficeLibrary` : `recent` (documents rangés des sept derniers jours, D-281), `recent_url` (vue « Documents » filtrée), `recent_box` (encadré « Documents récents » : trois rangées), `active`.
