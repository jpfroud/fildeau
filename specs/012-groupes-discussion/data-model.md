# Data Model: Groupes de discussion

Nouvelle app `chat`, migration `chat/0001_initial` additive (quatre `CreateModel`) ; `notifications/0002_chat` additive (deux champs, choix élargis, contraintes) ; compatibles avec la version en service (D-071). Comme ailleurs, les comptes ne sont jamais effacés (désactivés) : les liens vers un auteur sont `PROTECT`.

## Group (`chat_group`) : un groupe de discussion

| Champ | Type | Règle |
|---|---|---|
| `name` | texte 60 | 1 à 60 caractères, espaces de bord retirés ; unique parmi les groupes actifs sans tenir compte des majuscules (contrainte unique sur `Lower(name)`, partielle : `archived_at IS NULL`) |
| `created_by` | → `accounts.User`, PROTECT | compte du bureau qui l'a créé |
| `created_at` | date et heure | défaut maintenant |
| `last_message_at` | date et heure, nulle | heure du dernier message (lignes d'information comprises) : ordre de la liste ; vide : la création compte |
| `archived_at` | date et heure, nulle | archivé le (Direction) ; vide : actif |
| `archived_by` | → `accounts.User`, nul, PROTECT | |

États : **actif** (on y écrit) → **archivé** (lecture seule, FR-004) → **actif** (réactivé). Aucune suppression dans ce lot (FR-005, D-238).

## Membership (`chat_membership`) : un compte membre d'un groupe

| Champ | Type | Règle |
|---|---|---|
| `group` | → `Group`, CASCADE | |
| `user` | → `accounts.User`, PROTECT | unique avec `group` |
| `added_by` | → `accounts.User`, nul, PROTECT | qui l'a ajouté (vide : la personne a créé le groupe) |
| `added_at` | date et heure | défaut maintenant |
| `muted` | booléen | notifications coupées pour ce groupe (FR-016) ; défaut faux |
| `last_read_id` | entier long | identifiant du dernier message lu ; à l'ajout : le dernier message du groupe (FR-002b) ; ne recule jamais |
| `present_until` | date et heure, nulle | conversation ouverte et utilisée jusqu'à (research.md R3) |

Retirer un membre efface sa ligne (la ligne d'information et le journal gardent la trace) ; l'ajouter de nouveau crée une ligne neuve. Index : `(user)` pour la liste et la pastille.

## Message (`chat_message`) : ce qu'un membre écrit, ou une ligne d'information

| Champ | Type | Règle |
|---|---|---|
| `group` | → `Group`, CASCADE | |
| `author` | → `accounts.User`, PROTECT | auteur, ou personne qui a fait le geste d'une ligne d'information |
| `kind` | texte 8, choix `message` / `event` | contrainte de valeurs |
| `event` | texte 12, choix (ci-dessous), vide pour un message | contrainte : vide si et seulement si `kind = message` |
| `subject` | → `accounts.User`, nul, PROTECT | personne ajoutée ou retirée (lignes `added`, `removed`) |
| `text` | texte long | 2 000 caractères au plus pour un message (contrôlé par le service) ; nouveau nom pour `renamed` ; vide une fois retiré |
| `token` | uuid, nul | jeton d'envoi (research.md R7) ; unique avec `author` |
| `created_at` | date et heure | défaut maintenant |
| `retracted_at` | date et heure, nulle | retiré le (FR-012) ; seulement pour `kind = message` |

Événements (`event`) et texte affiché : `created` « Camille R. a créé le groupe », `added` « Camille R. a ajouté Lou F. » (« Camille R. a rejoint le groupe » quand la personne s'ajoute elle-même), `removed` « Camille R. a retiré Lou F. » (« Camille R. a quitté le groupe » quand elle se retire), `renamed` « Camille R. a renommé le groupe : Chantier Dupont », `archived` « Camille R. a archivé le groupe », `reactivated` « Camille R. a réactivé le groupe ».

Index : `(group, id)` : chaque lecture (derniers messages, précédents, nouveaux après n, non-lus) est une plage d'identifiants dans un groupe. Ordre d'affichage : `id` (research.md R2).

Non-lu pour un membre : `kind = message`, `id > last_read_id`, `author ≠ lui`, `retracted_at` vide, groupe actif (pour la pastille du menu).

## MessageFile (`chat_messagefile`) : une photo ou un PDF d'un message

| Champ | Type | Règle |
|---|---|---|
| `message` | → `Message`, CASCADE | |
| `file` | fichier | `discussions/<année>/<nom aléatoire>.<extension du contenu>` (`generated_name`) |
| `original_name` | texte 100 | nom affiché, assaini (`safe_name`) ; `.jpg` pour une photo réenregistrée |
| `content_type` | texte 40 | `image/jpeg` (photo réduite) ou `application/pdf` |
| `size` | entier | octets |
| `sha256` | texte 64 | empreinte (clé de la vignette) |
| `position` | petit entier | ordre dans le message (0 à 9) |

Retrait du message : lignes effacées, fichiers effacés du stockage après la validation (SC-006).

## Notification (`notifications_notification`, F2) : ajouts

| Champ | Type | Règle |
|---|---|---|
| `chat_group` | → `chat.Group`, nul, CASCADE | groupe lié (types `chat_message` et `chat_added`) |
| `count` | entier positif, défaut 1 (`db_default` = 1) | messages regroupés dans la ligne (`chat_message`) ; 1 pour les autres types |

Types ajoutés (texte de la cloche ; texte de l'appareil) :

| Valeur | Pour | Cloche | Appareil |
|---|---|---|---|
| `chat_message` | membres prévenus (FR-013) | « Nouveau message », « 3 nouveaux messages » ; nom du groupe lu à l'affichage pour un membre | « Nouveau message » |
| `chat_added` | personne ajoutée (FR-017) | « Ajout à un groupe » ; nom du groupe lu à l'affichage pour un membre | « Ajout à un groupe » |

Contraintes : la contrainte des types (`notifications_notification_kind_valid`) est refaite avec les deux valeurs ; contrainte unique partielle `(recipient, chat_group)` pour `kind = chat_message` et `read_at IS NULL` (une seule ligne non lue par personne et par groupe, D-235). Effacement : 90 jours après `created_at` (FR-008 de F2), comme les autres ; une ligne reprise remonte à l'heure du dernier message.

## Compléments du 22.12.2026 (lot L7, rang 19 ; et rang 14, spec 018)

### MessageFile : vidéos (D-510)

`content_type` reçoit aussi `video/mp4` et `video/quicktime` : vidéo gardée telle quelle (ni réduite ni convertie), nom enregistré `discussions/<année>/<aléatoire>.mp4` ou `.mov` (extension du contenu reconnu, donnée par `core.video` : `core.uploads.EXTENSIONS` n'a pas les vidéos et ne change pas, `CheckedFile.extension` lèverait `KeyError` ; revue du 22.12.2026, Q1, D-518) ; `size` jusqu'à 50 Mo. La contrainte `chat_messagefile_type_valid` est refaite avec les quatre types. Propriété `is_video` (MP4 ou MOV) à côté de `is_photo`.

### Group : archivé par Fildeau (spec 018, groupe de l'entreprise, D-513)

`archived_by` peut rester vide pour un groupe archivé : le groupe d'une entreprise fermé la nuit par Fildeau (date de fin atteinte d'elle-même) n'a pas d'auteur. La contrainte `chat_group_archived_by_set` (les deux vides ou les deux remplis) est remplacée par `chat_group_archived_by_only_archived` : une personne seulement pour un groupe archivé (`archived_by IS NULL OR archived_at IS NOT NULL`). Rien ne lit `archived_by` hors des services d'archivage.

### ThumbsUp (`chat_thumbsup`) : un pouce (D-511)

| Champ | Type | Règle |
|---|---|---|
| `message` | → `Message`, CASCADE | un message (sorte `message`, non retiré : contrôlé par le service, sous le verrou du groupe) |
| `user` | → `accounts.User`, PROTECT | le membre qui l'a mis ; jamais l'auteur du message (service) |
| `created_at` | date et heure | défaut maintenant ; ordre des noms affichés |

Contrainte unique `chat_thumbsup_unique` sur `(message, user)` : un seul pouce par personne et par message, même pour deux demandes simultanées. Le retrait d'un message efface ses pouces dans la même transaction. Ni notification, ni non-lu, ni journal, ni `Group.last_message_at`.

### Lectures

- Page, « Messages précédents », envoi et rafraîchissement : une lecture de plus, les pouces des messages montrés avec leurs comptes (index de la contrainte unique, sur `message`) ; nombre de lectures fixe quel que soit le nombre de messages ou de pouces. Seuls les pouces des messages non retirés sont lus (revue A6 : l'ancienne version retire un message sans effacer ses pouces).
- Rafraîchissement : les pouces des messages d'identifiant au moins égal au plus ancien affiché (`depuis`, comme les retraits, research.md R2), dans l'historique de la personne (sous-traitant : depuis son arrivée).

### Migration `chat.0002_videos_thumbs`

| Contenu | Compatibilité (D-071) |
|---|---|
| contrainte des types des fichiers refaite (quatre types) ; contrainte d'`archived_by` relâchée ; table `ThumbsUp` | l'ancienne version n'écrit que des photos et des PDF, archive toujours avec une personne, ignore la table nouvelle. En retour arrière, une vidéo s'affiche comme un document marqué « PDF » (gabarit de l'ancienne version : lien vers le fichier, servi en entier), les pouces ne se voient plus, et un message retiré par l'ancienne version garde ses pouces en base : la nouvelle version ne les montre ni ne les compte (Lectures) ; rien ne casse. |
