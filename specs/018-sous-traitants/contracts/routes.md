# Contrat des routes : sous-traitants (lot F11)

## Routes nouvelles

| Route | Adresse | Méthodes | Politique | Rôle |
|---|---|---|---|---|
| `subcontractors:home` | `/sous-traitant/` | GET, HEAD | `subcontractor` | accueil du sous-traitant (s1-07) |
| `subcontractors:list` | `/chantiers/sous-traitants/` | GET, HEAD | `office` | liste ; `etat=actifs` (défaut), `termines`, `tous` ; `q` (nom, prénom, entreprise ; début de mot, sans accents) ; `page` (50 par page) |
| `subcontractors:create` | `/chantiers/sous-traitants/nouveau/` | GET, HEAD, POST | `office` | ajout ; `?entreprise=<pk>` préchoisit l'entreprise |
| `subcontractors:detail` | `/chantiers/sous-traitants/<pk>/` | GET, HEAD | `office` | fiche ; 404 si le compte n'est pas un sous-traitant (et, à l'inverse, `staff:detail` et la fiche d'un compte de la Direction répondent 404 pour un sous-traitant, revue technique R6) |
| `subcontractors:edit` | `/chantiers/sous-traitants/<pk>/modifier/` | GET, HEAD, POST | `office` | noms, coordonnées, entreprise, fin d'accès (une nouvelle date rétablit l'accès) |
| `subcontractors:end_access` | `/chantiers/sous-traitants/<pk>/fin-acces/` | POST | `office` | « Mettre fin à l'accès » |
| `subcontractors:password` | `/chantiers/sous-traitants/<pk>/mot-de-passe/` | GET, HEAD, POST | `office` | nouveau mot de passe provisoire ; sessions fermées, connexion débloquée (D-712), appareils retirés des notifications (D-541) |
| `subcontractors:unlock` | `/chantiers/sous-traitants/<pk>/debloquer/` | POST | `office` | « Débloquer » après trop de mots de passe faux (D-713) |
| `subcontractors:two_factor_reset` | `/chantiers/sous-traitants/<pk>/double-authentification/` | POST | `office` | réinitialisation (`two_factor.reset`) |
| `directory:company` | `/repertoire/entreprises/<pk>/` | GET, HEAD | `office` | fiche d'une entreprise et ses sous-traitants |
| `directory:company_update` | `/repertoire/entreprises/<pk>/modifier/` | GET, HEAD, POST | `office` | modification |
| `worksites:step_announce` | `/chantiers/<numéro>/etapes/<step_id>/fin-annoncee/` | GET, HEAD, POST | `subcontractor` | annonce de fin d'une de ses étapes |

Les routes du bureau répondent 404 pour un compte qui n'est pas un sous-traitant (`pk` d'un employé), sans révéler qu'il existe.

## Politiques changées

- Politique nouvelle `worksite` : bureau, terrain, ou sous-traitant dont l'accès court. Elle remplace `office_or_field` sur `worksites:photo`, `worksites:photo_thumb` et `worksites:document_file` ; chaque vue garde son contrôle de l'objet (`worksites_visible_to`, `field_documents`).
- Politique nouvelle `subcontractor` : `subcontractors:home`, `worksites:step_announce`.
- `tests/test_access_inventory.py` : `office_or_field` ne garde que `attachments:serve`, `attachments:thumb`, `documents:file` ; un test nouveau fixe la liste exacte des routes `worksite` et `subcontractor`.

## Pages ouvertes au sous-traitant (`subcontractors/scope.py`)

Toute route absente de ce tableau répond **403** au sous-traitant connecté, en GET, HEAD et POST (y compris les routes des lots futurs). Toute réponse 404 qui lui est faite devient **403** : adresse inconnue, objet absent, objet qui n'est pas l'un des siens ; seule la redirection vers l'adresse avec barre oblique (`CommonMiddleware`) reste (FR-019, FR-020 ; revue technique R4). La règle de l'objet est celle de la vue, la seule : l'intergiciel ne lit aucun objet.

| Route | Règle de l'objet (dans la vue ; son 404 devient 403) |
|---|---|
| `accounts:login`, `login_code`, `login_recovery`, `healthz`, `notifications:service_worker` | publiques (non concernées par la liste) |
| `accounts:logout`, `password_change`, `profile`, `two_factor`, `two_factor_replace`, `two_factor_recovery_codes` | aucun objet |
| `home` | redirection vers `subcontractors:home` |
| `subcontractors:home`, `site_logo` | aucun objet |
| `worksites:list` | aucun objet (liste limitée à ses chantiers) |
| `worksites:detail`, `photo_add`, `observation_add` | chantier `number` parmi les siens |
| `worksites:photo`, `photo_thumb`, `photo_remove` | photo `photo_id` du chantier `number`, parmi les siens (la vue vérifie l'auteur pour le retrait ; chantier terminé ou facturé : message, rien n'est retiré, D-561) |
| `worksites:observation_remove` | observation `observation_id` du chantier `number`, parmi les siens (la vue vérifie l'auteur ; chantier terminé ou facturé : message, rien n'est retiré, D-561) |
| `worksites:document_file` | document `document_id` du chantier `number`, parmi les siens, non retiré, montré à l'équipe et sans prix |
| `worksites:step_announce` | étape `step_id` du chantier `number`, non retirée, dont il est dans l'équipe |
| `worksites:document_send` | chantier `number` parmi les siens, avec une étape non retirée dont il est dans l'équipe (403 sinon) ; chantier terminé : message, rien n'est ajouté (lot L5, rang 17, D-488) |
| `chat:groups` | aucun objet (ses groupes) |
| `chat:conversation`, `poll`, `older`, `send`, `away`, `mute`, `retract`, `members` | groupe `pk` dont il est membre (`members` en lecture seule : la vue refuse ses POST) ; messages et lignes d'information depuis son arrivée dans le groupe (revue technique R5) ; `retract` : son propre message `message_id` de ce groupe (la vue vérifie l'auteur) |
| `chat:file`, `chat:thumb` | fichier `pk` d'un message envoyé depuis son arrivée dans un groupe dont il est membre (R5) |
| `notifications:list`, `bell`, `read_all`, `devices`, `subscribe` | aucun objet |
| `notifications:open` | notification `pk` qui lui est adressée |
| `notifications:test`, `notifications:remove` | appareil `pk` à lui |

Refusées en particulier (403) : `search`, toutes les routes `interventions`, `attachments`, planning, facturation, `documents`, `directory`, `staff`, `exports`, `intake`, `maintenance`, réglages et pages « bientôt » ; `chat:all`, `create`, `join`, `archive`, `reactivate` ; `worksites:create`, `edit`, `cancel`, `restore`, `invoice`, `step_add`, `step_edit`, `step_remove`, `step_done`, `step_reopen`, `document_add`, `document_edit`, `document_remove` ; les routes `accounts` de la Direction ; `notifications:dispatch`, `card`, `resend`, `withdraw`, `answer`, `take`, `settings` ; les routes du bureau de `subcontractors`.

Ordre des contrôles pour un sous-traitant : session (fin d'accès, ou mot de passe provisoire de plus de 30 jours (D-556) : session fermée) → connexion requise → mot de passe provisoire → double authentification → liste fermée → vue (règle de l'objet) → réponse 404 changée en 403.

## Formulaires

- **Sous-traitant** (`subcontractors:create`, `edit`) : `prenom`, `nom` (obligatoires), `identifiant` (création seulement), `telephone`, `email` (facultatifs), `entreprise` (liste des entreprises) ou `nouvelle_entreprise` et `metier` (`Company.objects.for_name` : une clé de nom existante, même créée au même moment par un autre, reprend l'entreprise existante), `fin_acces` (de aujourd'hui à 366 jours), `mot_de_passe1` et `mot_de_passe2` (création seulement ; règles des mots de passe provisoires des comptes).
- **Entreprise** (`directory:company_update`) : `nom`, `metier`, `telephone`, `email`, `adresse`, `remarques` (1 000 caractères) ; enregistrée par `company.update_from` (un nom dont la clé est celle d'une autre entreprise est refusé avec un message du formulaire).
- **Fin annoncée** (`worksites:step_announce`) : `fin` (de aujourd'hui à 366 jours), `remarque` (200 caractères, facultative).
- **Chantier** (`worksites:create`, `edit`, bureau) : le responsable se choisit parmi les comptes du personnel actifs (`User.objects.staff()`), l'équipe par défaut parmi les techniciens (`field_workers`) : un sous-traitant envoyé dans l'un ou l'autre est refusé par le formulaire. **Étape** (`step_add`, `step_edit`) : l'équipe se choisit dans `step_people` (techniciens actifs, puis sous-traitants dont l'accès court, « Nom Prénom — Entreprise » ; membres déjà choisis gardés) (revue technique R2).
- Toute valeur d'identifiant tapée dans une adresse (`page`, `entreprise`) n'est lue que si elle est faite de chiffres ASCII (règle de `directory/pickers.py`) ; sinon elle est ignorée (jamais d'erreur 500).

## Journal

| Événement | Quand | Valeurs |
|---|---|---|
| `subcontractor.create` | ajout | compte, entreprise, fin d'accès |
| `subcontractor.update` | modification | noms des champs changés, ancienne et nouvelle fin d'accès |
| `subcontractor.end_access` | « Mettre fin à l'accès » | ancienne fin d'accès |
| `subcontractor.password_reset` | nouveau mot de passe provisoire | aucune valeur (jamais le mot de passe) |
| `account.2fa_reset` | réinitialisation (service de T2) | — |
| `company.create`, `company.update` | entreprise | champs changés |
| `worksite.step_announce` | annonce | étape, ancienne et nouvelle date, remarque |
| lignes d'information des groupes (F10) | création du groupe, ajout et retrait d'un sous-traitant | — |
