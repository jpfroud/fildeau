# Data Model: Sous-traitants (lot F11)

Trois migrations additives, compatibles avec la version en service (D-071, `apps/core/migration_safety.py`) : colonnes nouvelles facultatives ou avec `db_default`, tables nouvelles, contraintes remplacées ou ajoutées sur des valeurs que seule la nouvelle version écrit.

## accounts.Company (nouvelle table `accounts_company`)

Entreprise d'un ou de plusieurs sous-traitants, montrée dans le Répertoire (R1, D-305).

| Champ | Type | Règles |
|---|---|---|
| `name` | texte, 120 | obligatoire ; espaces de début et de fin retirés |
| `name_key` | texte, 255 | calculé à l'enregistrement par `core.normalize.name_key` (règle du Répertoire déplacée dans le socle, revue technique R1 : minuscules, sans accents, ligatures développées, ponctuation et espaces réduites à une espace, coupée à 255 caractères comme les clés du Répertoire : un nom de 120 caractères peut s'allonger, « œ » devient « oe ») ; **unique** (`accounts_company_name_key_unique`) ; jamais vide (`accounts_company_name_key_not_empty`) |
| `trade` | texte, 80 | « Métier » ; facultatif |
| `phone` | texte, 30 | facultatif |
| `email` | e-mail, 254 | facultatif |
| `address` | texte, 200 | facultatif |
| `notes` | texte long | facultatif, 1 000 caractères au plus (formulaire) |
| `created_at` | date et heure | posée à la création |
| `created_by` | lien vers un compte | `PROTECT` ; la personne du bureau qui a créé l'entreprise |

- Jamais supprimée : `User.company` est en `PROTECT` et aucune vue ne supprime.
- Ordre par défaut : `name_key`.
- Écritures par les comptes seulement (revue technique R7) : `Company.objects.for_name(name, trade, actor)` crée l'entreprise ou reprend celle de même clé, y compris quand une création simultanée fait échouer l'unicité (erreur relue dans un point de sauvegarde) ; `company.update_from(data, actor)` modifie et recalcule la clé (clé d'une autre entreprise → erreur du formulaire) ; journal `company.create` et `company.update`.

## accounts.User (colonnes nouvelles)

| Champ | Type | Règles |
|---|---|---|
| `role` | choix | valeur nouvelle `sous_traitant` (« Sous-traitant ») ; contrainte `accounts_user_role_valid` recréée avec elle |
| `company` | lien vers `Company`, facultatif | `PROTECT`, `related_name="subcontractors"` |
| `access_ends_on` | date, facultative | dernier jour d'accès, inclus (jour de `Europe/Zurich`) |
| `phone` | texte, 30 | `default=""`, `db_default=""` ; utilisé pour les sous-traitants (les employés ont le leur sur leur fiche, `staff`) |

Contrainte `accounts_user_subcontractor_fields` :

```text
(role = 'sous_traitant' AND company IS NOT NULL AND access_ends_on IS NOT NULL AND NOT is_field_worker)
OR (role <> 'sous_traitant' AND company IS NULL AND access_ends_on IS NULL)
```

Règles des formulaires (pas en base) :

- prénom et nom obligatoires pour un sous-traitant ;
- `access_ends_on` saisie : de aujourd'hui à aujourd'hui + 366 jours (FR-004) ; seul le service « Mettre fin à l'accès » écrit hier ;
- identifiant : règles existantes (minuscules, unique, `normalize_username`) ;
- le rôle n'est jamais modifiable (FR-005) : aucun formulaire ne propose `sous_traitant` aux comptes des employés, et le formulaire d'un sous-traitant n'a pas de champ « rôle ».

Méthodes et filtres (aucune colonne) :

- `is_subcontractor` : `role == "sous_traitant"` ;
- `access_open(today)` : vrai pour un compte qui n'est pas sous-traitant ; pour un sous-traitant, `today <= access_ends_on` ;
- `allows(policy)` : faux pour toute politique quand `access_open` est faux ; politique nouvelle `subcontractor` (sous-traitant dont l'accès court) ; politique nouvelle `worksite` (bureau, terrain, ou sous-traitant dont l'accès court) ;
- `User.objects.reachable(today)` : comptes actifs, sans les sous-traitants dont l'accès est terminé (notifications) ;
- `User.objects.staff()` : tous les comptes sauf les sous-traitants ; sert « Employés » et son groupe de la recherche globale, « Congés », les fiches d'employé et de compte (404 pour un sous-traitant), le signal des employés et le choix du responsable d'un chantier (revue technique R6) ;
- `set_provisional_password(password)` : mot de passe, `must_change_password` vrai, `provisional_since` et `sessions_revoked_at` à maintenant, attente du mot de passe actuel levée (D-555, D-556) ; l'enregistrement de `account_password_reset`, devenu méthode du compte (revue technique R1).

### Cycle de vie d'un compte sous-traitant

```text
créé (mot de passe provisoire, sans double authentification)
  → 1re connexion : changement du mot de passe → activation de la double authentification
  → actif (aujourd'hui ≤ fin d'accès)
  → terminé (le lendemain de la fin d'accès, ou « Mettre fin à l'accès » : fin = hier)
  → actif de nouveau (nouvelle date de aujourd'hui à 366 jours ; double authentification gardée)
double authentification réinitialisée par le bureau → actif sans application → réactivation à la connexion suivante
```

Le compte reste `is_active` : la fin d'accès suffit (R4) ; les pages du personnel (« Employés », qui remplace « Comptes » depuis D-180, et « Congés ») ne les comptent jamais (`staff()`).

## worksites.Step (colonnes nouvelles)

Dernière fin annoncée par un sous-traitant de l'équipe (R7, D-309).

| Champ | Type | Règles |
|---|---|---|
| `announced_end` | date, facultative | de aujourd'hui à aujourd'hui + 366 jours (formulaire) |
| `announced_note` | texte, 200 | `default=""`, `db_default=""` ; facultatif |
| `announced_by` | lien vers un compte, facultatif | `PROTECT`, `related_name="+"` |
| `announced_at` | date et heure, facultative | posée par le service |

Contrainte `worksites_step_announce_complete` : soit les quatre sont vides (`announced_note = ''`), soit `announced_end`, `announced_by` et `announced_at` sont remplis.

Une nouvelle annonce remplace la précédente ; l'historique est au journal (`worksite.step_announce`, ancienne et nouvelle date, remarque).

## subcontractors.WorksiteGroup (nouvelle table `subcontractors_worksitegroup`)

Lien entre un chantier et son groupe de discussion (R6, D-308).

| Champ | Type | Règles |
|---|---|---|
| `worksite` | lien unique vers `worksites.Worksite` | `PROTECT` ; un chantier a au plus un groupe |
| `group` | lien unique vers `chat.Group` | `PROTECT` ; un groupe a au plus un chantier |
| `created_at` | date et heure | posée à la création |

Le lien n'est jamais retiré : un chantier annulé garde son groupe (ses sous-traitants en sont retirés) ; le même groupe resservira si le chantier est rétabli.

Groupe créé par la réconciliation : nom « numéro · nom du chantier », le nom du chantier (120 caractères au plus) coupé pour que le nom, suffixe « (n) » compris, tienne dans les 60 caractères de `chat.Group.name` ; nom pris sans tenir compte de la casse (`chat_group_name_unique`) → suffixe suivant, chaque essai dans un point de sauvegarde. Membres à la création : responsable, équipe par défaut et équipes des étapes (comptes actifs seulement) et sous-traitants voulus (revue technique, qualité n° 3 et n° 4).

## subcontractors.CompanyGroup (nouvelle table `subcontractors_companygroup`, 22.12.2026)

Lien entre une entreprise et son groupe de discussion (US9, D-512 à D-514).

| Champ | Type | Règles |
|---|---|---|
| `company` | lien unique vers `accounts.Company` | `PROTECT` ; une entreprise a au plus un groupe |
| `group` | lien unique vers `chat.Group` | `PROTECT` ; un groupe a au plus une entreprise |
| `access_open` | booléen | vrai à la création : l'accès de l'entreprise (un compte actif dont l'accès court) vu au dernier passage ; Fildeau n'archive ou ne réactive le groupe que quand cette valeur change |
| `created_at` | date et heure | posée à la création |

Le lien n'est jamais retiré. Groupe créé : nom de l'entreprise (120 caractères au plus) coupé pour que le nom, suffixe « (n) » compris, tienne dans les 60 caractères de `chat.Group.name`, suffixe au besoin (même règle que le groupe du chantier) ; archivé par Fildeau la nuit sans auteur (`chat.Group.archived_by` vide, spec 012 data-model.md).

Réconciliation d'une entreprise : sous le verrou de la ligne de l'entreprise (deux gestes simultanés sur deux comptes de la même entreprise : un seul groupe), dans la transaction du geste ; ordre des verrous : compte, entreprise, groupe. Un geste qui touche deux entreprises (changement d'entreprise) les verrouille ensemble, en une seule lecture, dans l'ordre des identifiants, avant tout groupe : deux changements croisés ne se bloquent pas (revue du 22.12.2026, R5, D-519).

Création de nuit (entreprises d'avant le lot, D-514) : `chat.linked_create` sans acteur ; lignes d'information, `Membership.added_by` et `chat.Group.created_by` au nom de `Company.created_by` (le schéma exige une personne) ; aucune notification ; journal sans auteur ; `Company.created_by` membre seulement si son compte est actif. Passage de nuit : une transaction par entreprise ; s'il y a eu une erreur, le crochet finit en échec après les autres (revue R6, D-519).

## Lectures et index

- `User.company` et `Step.announced_by` : index des liens (automatiques).
- Aucun index sur `access_ends_on` : quelques dizaines de comptes.
- Liste des sous-traitants : une lecture (comptes et entreprises), plus une pour le nombre de leurs chantiers (agrégat par compte) et une pour l'état de la double authentification.
- Groupe d'un chantier lu par un sous-traitant : messages et fichiers depuis `Membership.added_at` (`Message.created_at` au moins égal), appartenance déjà lue par chaque vue : aucune lecture de plus ; l'index `chat_message_group_id` sert toujours la page et la relève (revue technique R5).

## Migrations

| Migration | Contenu | Compatibilité |
|---|---|---|
| `accounts.0003_subcontractors` | table `Company` ; `User.company`, `User.access_ends_on`, `User.phone` (`db_default`) ; contrainte des rôles recréée ; contrainte `accounts_user_subcontractor_fields` | l'ancienne version ignore les colonnes ; ses comptes (rôles connus) respectent la contrainte |
| `worksites.0003_step_announced_end` | quatre colonnes de `Step` ; contrainte `worksites_step_announce_complete` | l'ancienne version crée des étapes sans annonce : contrainte respectée. Si F6 publie avant nous une `worksites.0002`, la nôtre est régénérée (`makemigrations`), jamais renommée à la main |
| `subcontractors.0001_initial` | table `WorksiteGroup` | table nouvelle |
| `subcontractors.0002_companygroup` (22.12.2026) | table `CompanyGroup` | table nouvelle ; l'ancienne version l'ignore et ne crée plus de groupe d'entreprise ; les groupes déjà créés restent des groupes ordinaires |
