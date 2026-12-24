# Tasks: Sous-traitants

**Input**: Design documents from `specs/018-sous-traitants/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/routes.md, quickstart.md, checklists/ (requirements.md, securite-et-droits.md)

**Tests**: obligatoires (constitution, principe IV ; FR-019 à FR-021, SC-001 à SC-003, SC-008). Les tests s'écrivent avant le code pour : les droits (balayage de toutes les routes en GET, HEAD et POST, adresses inconnues ou mal formées, objets absents ou étrangers de chaque sorte, données piégées), la fin d'accès (horloge fixée, jour de Genève), la double authentification, le groupe du chantier (réconciliation, historique depuis l'arrivée, concurrence en vraies transactions) et les pages du personnel. Le contrat de non-régression (revue R8) s'écrit avant toute modification du code. Aucune assertion existante n'est retirée ni affaiblie : un test existant ne change que par la réécriture nommée de `test_mixed_policy_only_opens_files` et par des ajouts (lignes de tableaux, tests nouveaux) ; les tests du lot vont dans des fichiers nouveaux. E2E au bureau et au téléphone (390 × 844 et 320 px, pire cas « W » suivi de 29 « m », polices de la CI de l'image du kit `fildeau-dev-cifonts`), avec axe.

**Organization**: tâches dans l'ordre des neuf tranches du plan (« Tranches d'implémentation »), à la demande de la session principale ; chaque tâche d'une tranche porte l'histoire qu'elle sert (US1 à US8 de la spec). Les tranches 1 et 2 (comptes, liste fermée) posent le refus par défaut avant toute page nouvelle ; `main` est fusionnée dans la branche avant les tranches 4 (chantiers : F6) et 6 (planning : F6 et F9). « T1 » à « T13 » renvoient aux tâches de la revue technique du plan (« Implementation Tasks »), « R1 » à « R10 » à research.md, « revue Rn » au registre de décisions du plan. Migrations : `accounts.0003`, `worksites.0002` et `subcontractors.0001` seulement, régénérées par `makemigrations` si un autre lot publie le même numéro avant nous (jamais renommées à la main). Noms fictifs partout (« Exemple »), jamais un nom tiré des maquettes.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance sur une tâche inachevée)
- **[Story]** : US1 à US8 de la spec

## Phase 1: Setup

- [X] T001 Relire les points d'appui et noter les assertions existantes qui doivent rester vraies (revue R8) : `apps/accounts/{models,forms,views,views_manage,two_factor,middleware}.py`, `apps/core/{policies,sections,audit,search,migration_safety}.py`, `apps/core/templates/base.html`, `apps/directory/{normalize,search,views,pickers,history}.py`, `apps/worksites/{access,boxes,forms,services,views,views_files,provider}.py`, `apps/chat/{access,forms,services,views,views_conversation,display}.py`, `apps/interventions/{access,planning,agenda,sites}.py`, `apps/notifications/services.py`, `apps/documents/access.py`, `apps/staff/{search,views,signals}.py`, `tests/test_boundaries.py`, `tests/test_access_inventory.py`, `tests/e2e/shell.py`
- [X] T002 Fusionner `origin/main` dans la branche avant tout code (PR 51 de T4 comprise), suite de tests verte ; relevé D-078 de la PR 50 au début de `docs/plans/current.md` (fusion f5b0959, CI de `main` et mise en ligne réussies, sonde et version, page protégée redirigée vers la connexion), sans hôte ni donnée réelle
- [X] T003 [P] Paquet `tests/subcontractors/` (`__init__.py`, `conftest.py` avec l'horloge fixée sur un jour et une heure de Genève, `Europe/Zurich`)
- [X] T004 Contrat de non-régression d'abord (T4, revue R8) : `tests/subcontractors/test_regression_contract.py`, écrit et vert sur le code d'avant le lot, données fictives : (1) compte du bureau sans application refusé après ses 7 jours (D-162) ; (2) technicien : chantiers visibles comme responsable, équipe par défaut et équipe d'étape, 404 ailleurs, encadrés de la fiche, photo, vignette et document avec les mêmes réponses ; (3) employé : toute la conversation d'un groupe (FR-002b du lot 012) et gestes à la main inchangés ; (4) « Employés », « Congés » et groupe « Employés » de la recherche globale : mêmes résultats ; (5) lignes des techniciens au planning de la semaine inchangées ; (6) 404 du bureau et du terrain sur une adresse inconnue et sur un objet absent ; (7) liste des groupes et membres d'un groupe inchangés pour le personnel. Ce fichier reste vert, sans changement, jusqu'à la fin du lot

---

## Phase 2: Foundational — tranche 1 « Comptes » (bloque toutes les histoires)

**Purpose**: rôle, entreprise, fin d'accès, double authentification immédiate et comptes du personnel. Aucun compte sous-traitant ne peut exister, ni servir, sans ces règles.

- [X] T005 [P] Règle des noms dans le socle (T8, revue R1) : test d'abord `tests/core/test_normalize.py` (mêmes clés qu'avant pour des noms accentués, des ligatures, de la ponctuation et 255 caractères ; `apps.directory.normalize.text is apps.core.normalize.text`, de même pour `name_key`), puis `apps/core/normalize.py` (`text`, `name_key`, `_LIGATURES`, `NAME_KEY_LENGTH`) et `apps/directory/normalize.py` qui les importe et les réexporte ; `tests/directory/test_normalize.py` inchangé et vert
- [X] T006 [P] Tests d'abord `tests/subcontractors/test_models.py` : contrainte `accounts_user_subcontractor_fields` (sous-traitant sans entreprise, sans fin d'accès ou « intervient sur le terrain » → refus en base ; employé avec une entreprise ou une fin d'accès → refus) ; contrainte des rôles avec `sous_traitant` ; clé du nom d'entreprise unique et jamais vide ; entreprise d'un sous-traitant jamais supprimée (`PROTECT`) ; `access_open` (dernier jour ouvert à 23:59, lendemain fermé à 0:00, heure de Genève, changement d'heure compris) ; `is_subcontractor`, `with_open_access`, `reachable`, `staff()`
- [X] T007 Modèle et migration (R1, D-305 ; FR-001, FR-002) : dans `apps/accounts/models.py`, `Role.SOUS_TRAITANT` ; table `Company` pour data-model.md Company.name, Company.name_key, Company.trade, Company.phone, Company.email, Company.address, Company.notes, Company.created_at et Company.created_by (clé par `core.normalize.name_key`, contraintes `accounts_company_name_key_unique` et `accounts_company_name_key_not_empty`, ordre `name_key`) ; colonnes pour data-model.md User.role, User.company, User.access_ends_on et User.phone ; contrainte `accounts_user_role_valid` recréée et `accounts_user_subcontractor_fields` ; `is_subcontractor`, `access_open(today)`, filtres `with_open_access(today)`, `reachable(today)` et `staff()` ; migration `apps/accounts/migrations/0003_subcontractors.py` ; `tests/test_migration_safety.py` et T006 verts
- [X] T008 Fabriques `company` et `subcontractor` dans `tests/factories.py` (fonctions, comme le reste du fichier : le projet n'utilise pas factory_boy ; noms fictifs) ; fixtures de `tests/subcontractors/conftest.py` : sous-traitant prêt (mot de passe changé, application active, accès ouvert) avec son client connecté, technicien, bureau, Direction
- [X] T009 Écritures des entreprises (T9, revue R7 ; FR-006) : tests d'abord `tests/subcontractors/test_companies.py` (deux créations simultanées du même nom en vraies transactions → une seule ligne, reprise par les deux ; « Sanitaire  Exemple » reprend « sanitaire exemple » ; clé d'une autre entreprise à la modification → erreur ; journal `company.create` et `company.update` avec les champs changés), puis `Company.objects.for_name(name, trade, actor)` (crée ou reprend par la clé ; erreur d'unicité relue dans un point de sauvegarde) et `company.update_from(data, actor)` (clé recalculée) dans `apps/accounts/models.py`
- [X] T010 Mot de passe provisoire, méthode du compte (T8, revue R1) : test d'abord dans `tests/subcontractors/test_models.py` (mot de passe, `must_change_password` vrai, `sessions_revoked_at` à maintenant), puis `User.set_provisional_password(password)` dans `apps/accounts/models.py`, appelée par `account_password_reset` de `apps/accounts/views_manage.py` ; `tests/accounts/test_account_management.py` inchangé et vert
- [X] T011 [P] Politiques (R3, R4, D-306) : tests d'abord `tests/subcontractors/test_policies.py` (tableau du sous-traitant : `subcontractor`, `worksite` et `authenticated` ouvertes tant que l'accès court ; `office`, `field`, `direction` et `office_or_field` fermées ; accès terminé → toute politique fermée), puis politiques `worksite` (bureau, terrain, ou sous-traitant dont l'accès court) et `subcontractor` dans `apps/core/policies.py` et `User.allows` dans `apps/accounts/models.py` ; lignes ajoutées au tableau existant de `tests/accounts/test_models.py` pour les rôles existants (`worksite` répond comme `office_or_field`, `subcontractor` fermée), ses lignes existantes inchangées (ce tableau crée des comptes sans entreprise, que la contrainte refuse au sous-traitant : ses lignes à lui restent dans `tests/subcontractors/test_policies.py`)
- [X] T012 [P] Comptes du personnel (T3, revue R6 ; FR-001, FR-005) : tests d'abord `tests/subcontractors/test_staff_pages.py` (sous-traitant au nom piégé absent de « Employés », liste et présence, de « Congés » et du groupe « Employés » de la recherche globale ; sa fiche d'employé, ses congés, ses absences et sa fiche de compte de la Direction → 404 ; aucune fiche d'employé créée pour lui ; formulaires des comptes de la Direction sans le rôle « Sous-traitant », POST forgé refusé), puis `User.objects.staff()` dans `employees_for` (`apps/staff/search.py`), `leave_overview` et `_employee_user` (`apps/staff/views.py`), `_account` (`apps/accounts/views_manage.py`) et le signal `create_employee` (`apps/staff/signals.py`) ; choix des rôles de `apps/accounts/forms.py` et `--role` de la commande `create_account` (`apps/accounts/management/commands/create_account.py`) sans `sous_traitant`, test de la commande compris
- [X] T013 Connexion refusée après la fin d'accès (T6, R4, D-303 ; FR-011, SC-003) : tests d'abord `tests/subcontractors/test_access_end.py` avec l'horloge fixée (fin au 31.12.2026 : le 31 à 23:59 il entre ; le 1er janvier à 0:00, réponse 403 et « Votre accès a pris fin le 31.12.2026. Demandez au bureau de le prolonger. » après un mot de passe juste ; mot de passe faux → 200 et message habituel ; connexion en attente du code refusée de même ; session ouverte fermée à la requête suivante, requête HTMX comprise, avec le même message ; envoi d'une photo arrivé à 0 h 00 refusé, rien d'enregistré, TM-072), puis `LoginForm.confirm_login_allowed` (code `access_ended`) dans `apps/accounts/forms.py`, `LimitedLoginView.form_invalid` en 403 pour ce code dans `apps/accounts/views.py`, `_valid_pending` dans `apps/accounts/two_factor.py` et `SessionPolicyMiddleware` dans `apps/accounts/middleware.py`
- [X] T014 Double authentification sans délai (R5, D-307 ; FR-009, FR-010) : tests d'abord `tests/subcontractors/test_two_factor.py` (sans application : jamais refusé à la connexion, restreint dès la première page, avec « Activez la double authentification pour continuer. » ; seules l'activation, le changement du mot de passe et la déconnexion restent ouverts ; ordre : mot de passe provisoire, puis activation ; après l'activation, code ou code de secours à chaque connexion ; réinitialisation par `two_factor.reset` : sessions fermées, appareils reconnus caducs, réactivation à la connexion suivante), puis `REQUIRED_ROLES`, `GRACE_BY_ROLE` (délai nul pour le rôle) et `password_step` dans `apps/accounts/two_factor.py`

**Checkpoint**: aucun compte sous-traitant sans entreprise ni fin d'accès (garanti en base) ; son accès s'éteint seul à 0 h ; il n'entre nulle part sans double authentification ; les pages du personnel ne le comptent jamais.

---

## Phase 3: Tranche 2 « Liste fermée » — User Story 3 : rien d'autre que ses chantiers (Priority: P1)

**Goal**: refus par défaut : toute adresse hors de la liste fermée répond 403 au sous-traitant, adresses inconnues comprises, avant qu'une seule page nouvelle n'existe.

**Independent Test**: balayage de toutes les routes avec un sous-traitant prêt, en GET, HEAD et POST : 403 hors de la liste ; adresses inventées ou mal formées → 403 ; adresse sans barre oblique finale → redirection gardée ; bureau et technicien gardent leurs 404.

- [X] T015 [P] [US3] Tests d'abord `tests/subcontractors/test_scope.py` (T1, revue R4 ; FR-019, FR-020, SC-001) : chaque route de l'inventaire (`ROUTES` et `SAMPLE_VALUES` de `tests/test_access_inventory.py`) hors de `OPEN_TO_SUBCONTRACTORS` → 403 en GET, HEAD et POST, routes des autres lots comprises ; adresses inventées, numéros mal formés (lettres, chiffres non ASCII) et objets absents → 403, même page que pour un objet étranger ; adresse sans barre oblique finale → redirection gardée ; `home` → accueil du sous-traitant ; vues publiques inchangées ; mêmes adresses : 404 du bureau et du technicien inchangés ; chaque nom de la liste fermée est une route existante
- [X] T016 [US3] Application `apps/subcontractors/` (`__init__.py`, `apps.py` avec `SubcontractorsConfig`, `urls.py`, `views.py`, `templates/subcontractors/`) ajoutée à `INSTALLED_APPS` (`config/settings.py`) et à `config/urls.py` (`chantiers/sous-traitants/`, `sous-traitant/`) ; frontières dans `tests/test_boundaries.py` : `subcontractors` peut lire toutes les apps, aucune ne l'importe, et aucune app du dessous ne nomme ses routes sauf `core/sections.py` (lignes de `FORBIDDEN` et tableau des liens permis)
- [X] T017 [US3] `apps/subcontractors/scope.py` (R3, D-306) : `OPEN_TO_SUBCONTRACTORS` selon contracts/routes.md (routes existantes ; `worksites:step_announce` y entre avec sa route, T035) ; `SubcontractorScopeMiddleware` placé après `TwoFactorPolicyMiddleware` dans `MIDDLEWARE` (`config/settings.py`) : `process_view` (vue publique → passe ; `home` → redirection vers son accueil ; route de la liste → passe ; toute autre → page `403.html`) et `__call__` (réponse 404 faite à un sous-traitant dont l'accès court → page 403, sauf la redirection de la barre oblique de `CommonMiddleware`) ; aucune lecture ; accueil minimal `subcontractors:home` (politique `subcontractor`, message « Aucun chantier pour l'instant : le bureau vous ajoutera à une étape. »), complété en tranche 7 (T046) ; T015 vert

**Checkpoint**: refus par défaut en place ; les pages nouvelles peuvent venir.

---

## Phase 4: Tranche 3 « Pages du bureau » — US1, US4, US8

**Goal**: Bureau et Direction créent et gèrent les sous-traitants ; les entreprises entrent au Répertoire.

**Independent Test**: le bureau crée un sous-traitant d'une entreprise nouvelle ; la liste le montre « Actif jusqu'au … » ; la fiche de l'entreprise le liste ; « Mettre fin à l'accès » ferme ses sessions ; un technicien ou un sous-traitant reçoit 403.

- [X] T018 [US1] Tests d'abord `tests/subcontractors/test_office.py` (FR-003, FR-004, FR-007, FR-008) : liste (filtre « Actifs » par défaut, « Accès terminé », « Tous » ; recherche par nom, prénom ou entreprise, début de mot sans accents ; pages de 50 ; `page` et `entreprise` faits d'autre chose que de chiffres ASCII ignorés ; nom, entreprise et métier, « Actif jusqu'au JJ.MM.AAAA » ou « Accès terminé le JJ.MM.AAAA », double authentification, nombre de chantiers) ; ajout (entreprise du répertoire, ou nouvelle par son nom et son métier, une clé déjà présente reprenant l'existante ; fin d'accès absente, passée ou à plus de 366 jours refusée avec la règle ; mot de passe provisoire à changer ; journal `subcontractor.create` sans secret) ; fiche (coordonnées, entreprise, fin d'accès, double authentification, étapes, avertissement si une étape finit après la fin d'accès) ; modification (journal `subcontractor.update` : noms des champs, ancienne et nouvelle fin d'accès) ; identifiant d'un employé → 404 sur chaque page ; POST forgé avec `role`, `is_field_worker`, `is_staff` ou `is_superuser` sans effet à l'ajout et à la modification : le compte reste un sous-traitant sans droit de plus (TM-074) ; technicien et sous-traitant → 403 ; lectures de la liste bornées (data-model.md, « Lectures et index »)
- [X] T019 [US1] Services `create_subcontractor` et `update_subcontractor` dans `apps/subcontractors/services.py` (une transaction ; entreprise par `Company.objects.for_name` ; journal), pour data-model.md User.access_ends_on (de aujourd'hui à 366 jours, règle du formulaire), User.company et User.phone
- [X] T020 [US1] Formulaires `apps/subcontractors/forms.py` (prénom, nom, identifiant à la création, téléphone, e-mail, entreprise ou nouvelle entreprise et métier, fin d'accès, mots de passe provisoires selon les règles des comptes) ; vues `list`, `create` (`?entreprise=<pk>` préchoisit l'entreprise), `detail` et `edit` (politique `office`) dans `apps/subcontractors/views.py` et `apps/subcontractors/urls.py` ; gabarits `apps/subcontractors/templates/subcontractors/{list,form,detail}.html` au style des listes de s1-16 (barre : onglets, recherche, « Ajouter un sous-traitant » ; rangées de 53 px), fiches et formulaires en cartes ; lien de la fiche vers l'entreprise (`directory:company`) ; T018 vert
- [X] T021 [US1] Onglets de la rubrique « Chantiers » (FR-007, D-304) : `TABS["chantiers"]` (« Chantiers », « Sous-traitants »), `EXACT` et `PREFIXES` dans `apps/core/sections.py`, montrés sur la liste des chantiers et sur les pages des sous-traitants ; menu de la maquette inchangé (D-144) ; tests dans `tests/subcontractors/test_office.py`
- [X] T022 [P] [US4] Tests d'abord `tests/subcontractors/test_office_gestures.py` (FR-003, FR-004, FR-010, FR-012) : « Mettre fin à l'accès » (POST seulement ; fin d'accès à hier, sessions fermées et appareils reconnus caducs par `sessions_revoked_at` (D-164), appareils de notifications supprimés, journal `subcontractor.end_access` avec l'ancienne fin) ; nouvelle date de aujourd'hui à 366 jours → accès rouvert, double authentification gardée ; deux changements simultanés de la même fin d'accès : la dernière gagne, le journal garde les deux ; nouveau mot de passe provisoire (sessions fermées, journal `subcontractor.password_reset` sans valeur) ; réinitialisation de la double authentification (`two_factor.reset`, journal `account.2fa_reset`) ; identifiant d'un employé → 404 ; technicien et sous-traitant → 403
- [X] T023 [US4] Services `end_access` (fin d'accès à hier, `sessions_revoked_at` à maintenant, appareils des notifications supprimés) et `reset_password` (`User.set_provisional_password`) dans `apps/subcontractors/services.py`, réinitialisation par `two_factor.reset` ; vues `end_access`, `password` et `two_factor_reset` (politique `office`) dans `apps/subcontractors/views.py` et `apps/subcontractors/urls.py` ; gabarit `apps/subcontractors/templates/subcontractors/password.html` ; boutons de la fiche ; T022 vert
- [X] T024 [P] [US8] Tests d'abord `tests/subcontractors/test_directory_companies.py` (FR-006) : fiche d'une entreprise (coordonnées ; bloc « Sous-traitants » fourni par `subcontractors` : nom vers sa fiche, fin d'accès, état, « Ajouter un sous-traitant » vers l'ajout avec `?entreprise=<pk>` ; le Répertoire ne nomme aucune route de `subcontractors`) ; modification par `company.update_from` (nom d'une autre entreprise refusé avec un message ; journal) ; groupe « Entreprises » de la recherche du Répertoire (début de mot du nom ou du métier, sans accents ni majuscules) ; `pk` mal formé ignoré ; technicien et sous-traitant → 403 ; libellé piégé rendu comme du texte
- [X] T025 [US8] Vues `company` et `company_update` (politique `office`) dans `apps/directory/views.py` et `apps/directory/urls.py` ; gabarits `apps/directory/templates/directory/{company,company_form}.html` au style des fiches du Répertoire ; formulaire pour data-model.md Company.name, Company.trade, Company.phone, Company.email, Company.address et Company.notes (1 000 caractères au plus, règle du formulaire) ; groupe « Entreprises » dans `apps/directory/search.py` et `apps/directory/templates/directory/index.html` ; registre des blocs de la fiche d'une entreprise (`register_company`, `company_blocks`) dans `apps/directory/history.py`, bloc « Sous-traitants » dans `apps/subcontractors/boxes.py` et `apps/subcontractors/templates/subcontractors/_company_block.html`, inscrit par `apps/subcontractors/apps.py` ; T024 vert

**Checkpoint**: le bureau gère un sous-traitant de bout en bout (US1 sans l'équipe d'une étape, qui vient en tranche 4 ; US4 côté bureau ; US8).

---

## Phase 5: Tranche 4 « Chantiers » — US2, US3, US1, US5

**Goal**: le sous-traitant voit ses chantiers (fiche du technicien), y ajoute photos et observations et annonce la fin de son étape ; le bureau le met dans l'équipe d'une étape.

**Independent Test**: un sous-traitant placé sur une étape de deux chantiers voit ces deux-là seulement ; un objet d'un troisième lui répond 403 ; il ajoute une photo à son étape et annonce sa fin ; le bureau voit « Fin annoncée le … par … ».

- [X] T026 [US2] Fusionner `origin/main` dans la branche avant de toucher aux chantiers (F6) et aux écrans du terrain (F9) : garder les deux côtés ; migration en double : la dernière arrivée renumérote par `makemigrations` ; relire `apps/worksites/{access,boxes,forms,services,views,views_files}.py` ; suite de tests et contrat R8 verts
- [X] T027 [P] [US2] Tests d'abord `tests/subcontractors/test_worksites.py` (T2, revue R2 ; FR-013, FR-014, FR-015) : ses chantiers par l'équipe d'une étape non retirée d'un chantier non annulé, étape terminée comprise ; responsable ou équipe par défaut seulement (posés en base) → aucun chantier ; étape retirée ou chantier annulé → chantier perdu ; liste du technicien sans « Annulés », sans client ni montant ; fiche du technicien sans panneau du bureau, sans documents de l'immeuble ni occupant ; aucune étape → « Aucun chantier pour l'instant : le bureau vous ajoutera à une étape. » ; lectures de la liste et de la fiche égales à celles du technicien (T12)
- [X] T028 [US2] Branche du sous-traitant dans `worksites_visible_to` (`apps/worksites/access.py`) : équipes d'étapes non retirées de chantiers non annulés seulement ; liste et fiche du terrain (`office` faux) dans `apps/worksites/views.py` ; T027 et contrat R8 verts
- [X] T029 [P] [US3] Tests d'abord `tests/subcontractors/test_worksite_objects.py` (FR-020, SC-001) : pour chaque route ouverte des chantiers (`detail`, `photo_add`, `observation_add`, `photo`, `photo_thumb`, `photo_remove`, `observation_remove`, `document_file`, `step_announce`) : objet de son chantier → permis ; objet d'un autre chantier, absent, d'un chantier annulé ou dont son étape est retirée → 403, sans rien révéler ; document « bureau seulement » ou « contient des prix » → 403, compté nulle part chez lui ; mêmes adresses : technicien et bureau gardent leurs réponses (404 du technicien hors de ses chantiers)
- [X] T030 [US3] Politique `worksite` sur `worksites:photo`, `photo_thumb` et `document_file` (`apps/worksites/views_files.py`), chaque vue gardant son contrôle de l'objet (`worksites_visible_to`, `field_documents`) ; réécrire `test_mixed_policy_only_opens_files` de `tests/test_access_inventory.py` (seule réécriture du contrat R8 : `office_or_field` ne garde que `attachments:serve`, `attachments:thumb` et `documents:file`) et y ajouter le test de la liste exacte des routes `worksite` et `subcontractor` ; T029 vert
- [X] T031 [P] [US3] Encadrés de la fiche refusés par défaut au sous-traitant (T10, revue R3 ; FR-015) : tests d'abord `tests/subcontractors/test_boxes.py` (faux encadré inscrit pour l'essai : absent chez le sous-traitant, présent chez le technicien ; inscrit avec `subcontractors=True` : présent), puis `register(maker, *, subcontractors=False)` dans `apps/worksites/boxes.py`, accordé à la signature `tabs=` de F9 si elle est fusionnée ; aucun encadré inscrit pour lui dans ce lot
- [X] T032 [P] [US1] Choix des équipes (T2, revue R2 ; FR-026) : tests d'abord `tests/subcontractors/test_pickers.py` (équipe d'une étape : techniciens actifs puis sous-traitants dont l'accès court, « Nom Prénom — Entreprise » ; membre déjà choisi gardé ; accès terminé : plus proposé mais gardé dans l'équipe ; responsable parmi les comptes actifs de `User.objects.staff()` et équipe par défaut parmi les techniciens : aucun sous-traitant ; POST forgé qui en met un → erreur du formulaire), puis `step_people(keep)` pour `StepForm` et le responsable par `staff()` pour `WorksiteForm` dans `apps/worksites/forms.py` (`field_workers` inchangé)
- [X] T033 [US5] Gestes du sous-traitant (FR-023, FR-024) : tests d'abord `tests/subcontractors/test_gestures.py` (photo et observation au chantier ou à une de ses étapes, seules ses étapes proposées, nom et entreprise de l'auteur montrés (après un changement d'entreprise, la nouvelle) ; retrait de la sienne, 403 pour celle d'un autre ; chantier terminé ou facturé : rien ne s'ajoute, message du technicien sans un mot de la facturation ; ni « Terminer » ni « Rouvrir », ni plan, ni document, ni modification), puis `can_act_on_step` faux pour un sous-traitant (`apps/worksites/access.py`), choix des étapes des formulaires de photo et d'observation (`apps/worksites/forms.py`) et rangée de gestes sur chacune de ses étapes non terminées (`apps/worksites/templates/worksites/_step.html`)
- [X] T034 [US5] Fin annoncée, modèle (R7, D-309) : test d'abord dans `tests/subcontractors/test_announce.py` (contrainte `worksites_step_announce_complete` : tout ou rien), puis colonnes pour data-model.md Step.announced_end, Step.announced_note, Step.announced_by et Step.announced_at dans `apps/worksites/models.py` et migration `apps/worksites/migrations/0003_step_announced_end.py` ; `tests/test_migration_safety.py` vert
- [X] T035 [US5] Fin annoncée, service, route et affichage (FR-025) : tests d'abord dans `tests/subcontractors/test_announce.py` (son étape non terminée d'un chantier ni terminé ni facturé ; une nouvelle annonce remplace la précédente ; journal `worksite.step_announce` avec l'ancienne et la nouvelle date et la remarque ; date passée ou étape terminée → refus avec un message clair ; étape d'un autre → 403 ; technicien et bureau → 403 ; « Fin annoncée le JJ.MM.AAAA par Nom Prénom (Entreprise) » sur la fiche pour tous ceux qui la voient), puis `announce_end` dans `apps/worksites/services.py`, `AnnounceForm` pour data-model.md Step.announced_end (de aujourd'hui à 366 jours, règle du formulaire) et Step.announced_note (200 caractères) dans `apps/worksites/forms.py`, vue `step_announce` (politique `subcontractor`) dans `apps/worksites/views.py` et `apps/worksites/urls.py`, gabarit `apps/worksites/templates/worksites/announce.html` (formulaire du terrain, cibles de 44 px), ligne « Fin annoncée » et bouton « Annoncer la fin » dans `_step.html` ; `worksites:step_announce` entre dans `OPEN_TO_SUBCONTRACTORS` ; fins annoncées sur la fiche du sous-traitant au bureau (`apps/subcontractors/templates/subcontractors/detail.html`)
- [X] T036 [US6] Signaux des chantiers (T7 ; R6, D-308) : tests d'abord `tests/subcontractors/test_signals.py` (tableau : `add_step`, `update_step` avec l'équipe changée, `remove_step`, `cancel` et `restore` envoient `team_changed` une fois, avec le chantier et la personne, dans la transaction du service ; `update_step` sans changement d'équipe n'envoie rien ; garde : chaque fonction publique de `apps/worksites/services.py` est classée « envoie » ou « n'envoie pas », une fonction nouvelle non classée fait échouer le test ; `announce_end` envoie `end_announced`), puis `apps/worksites/signals.py` (`team_changed`, `end_announced`) et les envois dans `apps/worksites/services.py`

**Checkpoint**: US2 sans l'accueil s1-07 (tranche 7) ; US3 sur les chantiers ; US5 sans le message du groupe (tranche 5) ; US1 complète.

---

## Phase 6: Tranche 5 « Groupe du chantier » — User Story 6 (Priority: P2)

**Goal**: le groupe du chantier suit les étapes : créé avec le premier sous-traitant, il gagne et perd ses sous-traitants ; un sous-traitant ne lit que depuis son arrivée.

**Independent Test**: le bureau met un sous-traitant sur une étape : le groupe du chantier apparaît chez le bureau et chez le sous-traitant, sans rien d'avant son arrivée ; retiré de l'étape, le sous-traitant le quitte.

- [X] T037 [P] [US6] Services liés et refus des gestes à la main (FR-028) : tests d'abord `tests/subcontractors/test_chat_linked.py` (`linked_create`, `linked_add` et `linked_remove` avec les lignes d'information et notifications habituelles, sans les contrôles « gérer le groupe » ni « groupe actif » ; groupe archivé : ajout et retrait permis ; `active_accounts`, `create_group`, `add_members` et `remove_member` refusent un sous-traitant avec un message clair ; page des membres : « Sous-traitant · Entreprise », sans bouton « Retirer »), puis `apps/chat/services.py`, `apps/chat/forms.py` et `apps/chat/templates/chat/members.html` ; frontières dans `tests/test_boundaries.py` : seule `subcontractors` appelle les services liés
- [X] T038 [P] [US6] Lien entre un chantier et son groupe (R6) : `WorksiteGroup` dans `apps/subcontractors/models.py` pour data-model.md WorksiteGroup.worksite, WorksiteGroup.group et WorksiteGroup.created_at ; migration `apps/subcontractors/migrations/0001_initial.py` ; `tests/test_migration_safety.py` vert
- [X] T039 [US6] Réconciliation (T11 ; D-301, D-308 ; FR-026, FR-027) : tests d'abord `tests/subcontractors/test_groups.py` (premier sous-traitant → groupe créé avec le responsable, l'équipe par défaut, les équipes des étapes (comptes actifs seulement) et les sous-traitants, avec sa ligne d'information ; autre sous-traitant ajouté et prévenu ; retrait de sa dernière étape, étape retirée ou chantier annulé → retiré ; chantier rétabli → rajouté au même groupe ; groupe archivé : ajout et retrait, lecture seule ; chantier au nom de 120 caractères → « numéro · nom (n) » de 60 caractères au plus ; nom pris avec une autre casse → « (2) », chaque essai dans un point de sauvegarde ; compte désactivé absent ; accès terminé : gardé ; membres employés gérés à la main après la création : un employé retiré n'est pas rajouté, un employé ajouté n'est pas retiré par les changements d'équipe suivants (FR-027) ; deux changements d'équipe simultanés en vraies transactions → un seul groupe, avec les sous-traitants voulus par le dernier état ; erreur de la réconciliation → changement d'étape annulé ; lectures bornées, T12), puis `apps/subcontractors/groups.py` (verrou du chantier déjà pris par le service, ou pris par elle hors d'un service) et le récepteur de `team_changed` dans `apps/subcontractors/apps.py`
- [X] T040 [US6] Historique depuis l'arrivée (T5, revue R5 ; FR-018, SC-008) : tests d'abord `tests/subcontractors/test_history.py` (sous-traitant ajouté à un groupe qui a déjà messages, fichiers et lignes d'information : dernière page, relève, plus anciens, aperçu de la liste des groupes et nombre de non-lus n'en montrent aucun ; fichier et vignette d'avant → 403 ; retiré puis rajouté → repart de la nouvelle arrivée ; employé : toute la conversation ; aucune lecture de plus, T12), puis le filtre `Message.created_at >= Membership.added_at` pour un sous-traitant dans `apps/chat/services.py`, `apps/chat/views_conversation.py` (dernière page, `poll`, `older`, `_file_of`, `thumb`) et `apps/chat/display.py`
- [X] T041 [US6] Message de la fin annoncée (FR-025) : tests d'abord dans `tests/subcontractors/test_groups.py` (récepteur de `end_announced` : message au nom du sous-traitant « Fin annoncée pour l'étape « libellé » : le JJ.MM.AAAA. » suivi de la remarque, s'il est membre et que le groupe est actif ; membres prévenus comme pour tout message ; groupe archivé → aucun message), puis le récepteur dans `apps/subcontractors/groups.py` et `apps/subcontractors/apps.py`
- [X] T042 [US6] Groupes vus par le sous-traitant (US6 scénario 5 ; FR-018, FR-020) : tests d'abord `tests/subcontractors/test_chat_scope.py` (« Groupes de discussion » : les groupes de ses chantiers seulement ; tout autre groupe, son fichier ou son message → 403 ; `members` en lecture seule, POST → 403 ; `retract` : son propre message seulement ; `chat:all`, `create`, `join`, `archive`, `reactivate` → 403), puis le refus des POST de `members` pour un sous-traitant dans `apps/chat/views.py` s'il manque (déjà refusés : `can_manage` est faux pour lui ; tests ajoutés)

**Checkpoint**: US6 complète ; US5 complète (ligne du groupe).

---

## Phase 7: Tranche 6 « Planning » — User Story 7 (Priority: P2)

**Goal**: le planning du bureau montre chaque sous-traitant qui a une étape dans la période, après les employés, avec son entreprise.

**Independent Test**: un sous-traitant sur une étape de cette semaine a sa ligne et sa barre aux bons jours ; la semaine suivante, sans étape, aucune ligne.

- [X] T043 [US7] Fusionner `origin/main` dans la branche avant le planning (F6, F9 : écrans et notifications) ; suite de tests et contrat R8 verts (19.12.2026 : `main` n'a pas bougé depuis la fusion de T026, `23af2a1` ; suite complète relancée sur la tranche 5)
- [X] T044 [US7] Tests d'abord `tests/subcontractors/test_planning.py` (R8 ; FR-029) : semaine et tableau de bord (`office_week`) : une ligne par sous-traitant qui a une étape dans la semaine, après les employés, triée par nom, entreprise sous le nom, barre aux bons jours ; semaine sans étape → aucune ligne ; mois et jour : sous-traitants après les employés, avec leur entreprise ; une lecture de plus au plus (T12) ; lignes des techniciens inchangées
- [X] T045 [US7] `office_week` dans `apps/interventions/planning.py`, `agenda.month` et `agenda.day` dans `apps/interventions/agenda.py`, gabarits `apps/interventions/templates/interventions/planning/{_week,month,day}.html` (nom de l'entreprise) ; carte du planning du tableau de bord qui défile dans sa carte si les lignes dépassent (D-138, D-207) ; T044 vert

**Checkpoint**: US7 complète.

---

## Phase 8: Tranche 7 « Accueil, menus, profil, notifications, défense en profondeur » — US2, US4, US3

**Goal**: l'accueil du sous-traitant comme s1-07, ses menus et son profil ; aucune notification après la fin d'accès ; rien d'autre que ses chantiers par aucun chemin.

**Independent Test**: au téléphone, son accueil montre « Aujourd'hui » et « À venir » et un « Accès rapide » à deux tuiles ; chaque lien mène à une page ouverte ; un sous-traitant dont l'accès a pris fin ne reçoit rien ; aucune page ouverte ne montre une donnée piégée.

- [X] T046 [US2] Accueil s1-07 (R9 ; FR-016) : tests d'abord `tests/subcontractors/test_home.py` (salutation ; chiffres « Chantier » et « Pas terminées », sans « Interventions » ni « Heures du jour » ; « Aujourd'hui » et « À venir » : mêmes étapes et même répartition que l'accueil du technicien pour la même équipe (jours ouverts, D-271) ; « Pas encore terminées » : ses étapes en retard (D-272), avec « Étape en retard : annoncez sa fin sur la fiche du chantier, ou prévenez le bureau. » ; carte : chantier, étape, dates, adresse, état, lien vers la fiche avec l'ancre de l'étape ; « Accès rapide » : « Chantiers » et « Groupes de discussion » avec la pastille des non-lus, rien d'autre ; aucune étape → message d'absence ; même page au grand écran ; lectures de l'accueil du technicien pour ses étapes et aucune des interventions, T12 ; chaque lien de la page mène à une route de la liste fermée), puis `planning.site_lists(user, today)` dans `apps/interventions/planning.py` (les seules étapes de `worker_lists`, par `_with_sites`), la vue `home` dans `apps/subcontractors/views.py` et `apps/subcontractors/templates/subcontractors/home.html` (cartes `interventions/field/_site_card.html`, classes de l'accueil du technicien)
- [X] T047 [US2] Menus et profil (FR-017) : tests d'abord dans `tests/subcontractors/test_home.py` (menu ☰ : « Accueil », « Chantiers », « Groupes de discussion » ; onglets du bas : « Accueil », « Chantiers », « Groupes », « Profil » ; aucun champ de recherche ; profil : nom, entreprise, fin d'accès, mot de passe, double authentification et appareils, sans « Mes congés » ni fiche d'employé), puis `apps/core/templates/base.html` et `apps/accounts/templates/accounts/profile.html`
- [X] T048 [P] [US4] Notifications (R10 ; FR-012, FR-022) : tests d'abord `tests/subcontractors/test_notifications.py` (accès terminé : `notify`, `notify_chat_message` et `notify_chat_added` ne créent rien ; tâche de nuit : appareils des accès terminés supprimés ; accès ouvert : seulement les notifications des groupes de ses chantiers, aucune sur un dépannage, un entretien, un congé, un bon reçu ou la facturation), puis `User.objects.reachable(today)` dans `apps/notifications/services.py` et `purge_expired` dans `apps/subcontractors/apps.py` (19.12.2026 : à un sous-traitant, `notify` ne crée que les sortes des groupes, `GROUP_KINDS` ; tâche de nuit : `services.remove_ended_devices`)
- [X] T049 [P] [US3] Défense en profondeur (R10) : tests d'abord `tests/subcontractors/test_depth.py` (`interventions_visible_to`, `documents_visible_to` et chaque fournisseur de la recherche globale ne rendent rien à un sous-traitant, même si une route s'ouvrait), puis, s'il le faut, `apps/interventions/access.py`, `apps/documents/access.py` et `apps/core/search.py` (19.12.2026 : il a fallu fermer la liste réunie, `catalog._branches`, et le groupe « Chantiers » de la recherche, `worksites/search.py`, à tout compte ni du bureau ni du terrain : ils lui rendaient les fichiers et le nom de ses chantiers)
- [X] T050 [US3] Données piégées (SC-002 ; FR-021) : `tests/subcontractors/test_trapped.py` : prix, montants, client (demandeur), occupant et mots de la facturation (« à facturer », « facturé », devis, facture) posés sur le chantier, ses étapes, ses documents à prix et réservés au bureau, son immeuble, les interventions du même immeuble et les messages du groupe d'avant son arrivée ; aucune page ni aucun fichier ouvert au sous-traitant n'en montre un seul (accueil, liste et fiche des chantiers, formulaires, annonce, groupes, notifications, profil, page 403) ; chaque lien et chaque formulaire de ces pages (`href`, `action`, `hx-get`, `hx-post`) mène à une route de la liste fermée ; corrections des gabarits concernés s'il le faut (19.12.2026 : aucune correction nécessaire ; les quatre onglets de la fiche, les fichiers à prix et réservés au bureau, la page 403 et la facture vérifiés ; contrôle : le bureau voit bien les pièges)

**Checkpoint**: toutes les histoires sont complètes côté serveur ; US4 complète (notifications).

---

## Phase 9: Tranche 8 « E2E » — parcours par histoire

**Goal**: chaque parcours critique joué dans un navigateur, avec axe, dans `tests/e2e/test_subcontractors.py` (un seul fichier : tâches l'une après l'autre).

- [X] T051 [US1] E2E (`tests/e2e/test_subcontractors.py`) bureau : onglet « Sous-traitants » (liste au style de s1-16), ajout avec une entreprise nouvelle, fiche, équipe d'une étape avec « Nom Prénom — Entreprise », groupe du chantier créé ; axe sans violation
- [X] T052 [US2] E2E (`tests/e2e/test_subcontractors.py`) première connexion au téléphone (390 × 844) : mot de passe provisoire → activation de la double authentification (une autre page renvoie à l'étape à faire) → accueil s1-07 (« Aujourd'hui », « À venir », « Accès rapide ») → fiche du chantier s1-08 ; axe
- [X] T053 [US5] E2E (`tests/e2e/test_subcontractors.py`) photo et observation sur son étape, « Annoncer la fin » : ligne sur l'étape, message dans le groupe ; axe
- [X] T054 [US6] E2E (`tests/e2e/test_subcontractors.py`) groupe du chantier : rien d'avant son arrivée ; il écrit un message ; membres en lecture seule
- [X] T055 [US3] E2E (`tests/e2e/test_subcontractors.py`) adresses tapées par le sous-traitant → page 403 : `/interventions/`, `/recherche/`, `/documents/`, `/planning/`, `/employes/`, la fiche d'un autre chantier, un numéro qui n'existe pas, une adresse inventée, un autre groupe
- [X] T056 [US4] E2E (`tests/e2e/test_subcontractors.py`) fin d'accès : le bureau « met fin à l'accès » → page suivante du sous-traitant : connexion avec « Votre accès a pris fin le … » ; nouvelle date → il se reconnecte
- [X] T057 [US7] E2E (`tests/e2e/test_subcontractors.py`) planning : semaine (ligne après les employés, entreprise, barre de l'étape) et tableau de bord avec un sous-traitant, toujours sur 1280 × 720 (D-138, D-207) (19.12.2026 : la semaine cherchée est la première où sa ligne porte la barre : une étape qui commence un samedi n'occupe aucun jour montré de sa première semaine)

---

## Phase 10: Polish & Cross-Cutting Concerns — look, tranche 9 « Documents » et livraison

- [X] T058 Pire cas à 320 px (FR-030, SC-006) sur chaque écran nouveau ou changé (accueil, liste et fiche des chantiers du sous-traitant, annonce, groupe, liste, ajout et fiche des sous-traitants, fiche et modification d'une entreprise, semaine du planning, page 403) : texte « W » suivi de 29 « m » dans `tests/e2e/test_subcontractors.py`, joué dans les polices de la CI (image du kit `fildeau-dev-cifonts`) ; cibles de 44 px au téléphone ; aucun défilement de côté ; axe sans violation (19.12.2026 : deux débordements trouvés et corrigés : fiche du sous-traitant au bureau, pastille de l'accès sous le nom et étapes à la ligne ; profil, colonne du nom et de l'entreprise à la ligne)
- [x] T059 [P] Planches côte à côte (FR-030, SC-007) : kit `.local/recette-look/outils-f11` sur le port 8803 (adapter `look.sh` et `serve.sh`), captures à l'échelle des maquettes, planches dans `.local/recette-look/planches-f11` : accueil (s1-07), fiche d'un chantier (s1-08, s1-10), liste des sous-traitants et fiche d'une entreprise (s1-16) ; chaque écart justifié (WCAG AA, règle de sécurité, forme des données réelles) ; planches vues par l'agent puis envoyées à JP ; rien dans Git. Fait le 19.12.2026 (six planches : s1-07, s1-08, s1-10, s1-16 deux fois, s1-13). Retouches trouvées sur les planches : fiche d'une entreprise en cartes comme la fiche d'un sous-traitant et ses sous-traitants en rangées de la liste (gabarit `subcontractors/_row.html` partagé) ; barre de la liste sur une ligne comme s1-16 dès que la place suffit. Écarts justifiés : accueil à deux compteurs (« Chantier », « Pas terminées ») et barre du bas à quatre onglets (Accueil, Chantiers, Groupes, Profil) au lieu des quatre compteurs et de « Planning » et « Rapports » de s1-07 (ni dépannage, ni heures, ni rapport pour un sous-traitant : liste fermée, FR-013) ; liste avec les onglets de la rubrique et les filtres « Actifs », « Accès terminé », « Tous » devant la recherche (un accès terminé doit se retrouver, FR-007), initiales à la place de la photo et colonne « chantiers · double authentification » (forme des données) ; fiche d'une entreprise sans maquette propre (cartes de s1-08, rangées de s1-16) ; vignettes des photos du kit en dessin d'attente (données fictives).
- [X] T060 [P] Runbook `docs/operations/runbook.md` (T13 ; plan, « Rollout ») : section « Sous-traitants » (création, fin d'accès, réinitialisations ; rien sur le serveur, tâche de nuit existante) ; retour arrière vers une version d'avant F11 : premier geste, désactiver les comptes des sous-traitants depuis « Employés » → fiche du compte → « Désactiver », jusqu'au retour de F11 (risque restant : leur seul mot de passe d'ici là)
- [X] T061 [P] Preuves des contrôles TM-070 à TM-074 (tests nommés) dans `docs/security/controls.md` ; relire `docs/security/threat-model.md` et D-300 à D-309 de `docs/project/decisions.md`
- [X] T062 Exécuter `specs/018-sous-traitants/quickstart.md` (parcours à la main sur l'instance fictive du kit, port 8803, jamais le dev partagé ; durées de SC-004 et SC-005 chronométrées) ; `/speckit-converge` ; contrôles locaux : `ruff`, commande Bandit exacte de la CI (aucun `mark_safe`), `pytest` complet, E2E dans les polices de la CI, `manage.py check`, `makemigrations --check --dry-run` ; état réel dans `docs/plans/current.md` — fait le 20.12.2026 après la fusion de `main` (4cda791) : contrôles propres, tests hors E2E verts, E2E complets verts dans les polices de la CI (traceurs de F12 avec les réglages fictifs de la CI) ; parcours du guide couverts par les E2E du lot, les captures et le chronométrage du kit (T059).
- [X] T063 Revue GStack en ligne du diff (`/gstack-review`), revue de sécurité dédiée (cloisonnement, fin d'accès, double authentification, groupe du chantier ; skill `security-review`), QA dans le navigateur sur l'instance fictive (`/gstack-qa`, port 8803) ; chaque point corrigé avec son test ; résultats dans `specs/018-sous-traitants/plan.md` — fait le 20.12.2026 : revue GStack en ligne et revue de sécurité sans défaut ouvert ; défaut de la fusion (travaux supplémentaires de F7 sur la fiche du sous-traitant) corrigé avec son test ; QA du navigateur par les E2E et les captures du kit, le pilote de `/gstack-qa` ne tapant aucun mot de passe.
- [X] T064 PR et livraison (D-078) : `main` fusionnée, Gitleaks sur un clone nu (nombre de commits lus vérifié), recherche des noms (aucun nom du client, aucun nom tiré des maquettes), CodeQL lu et chaque correction poussée avant d'armer la fusion automatique (`gh pr merge --auto --merge`) ; message à la session principale à chaque jalon (PR fusionnée et en ligne, lot fini ou bloqué) — fait le 20.12.2026 : Gitleaks sur un clone de la branche (417 commits lus, aucune fuite), noms vérifiés, CodeQL lu (0 alerte), PR 61, fusion automatique armée sur une branche à jour avec `main`.

---

## Dependencies & Execution Order

### Phase Dependencies

- Phase 1 (Setup) : T001 et T002 d'abord ; T004 (contrat R8) avant toute modification du code.
- Phase 2 (tranche 1) dépend de la phase 1 et bloque tout le reste : T005 et T006 avant T007 ; T008 après T007 ; T009 puis T010 (même fichier `apps/accounts/models.py`) ; T011 et T012 ensuite ; T013 après T012 (`apps/accounts/forms.py`) ; T014 après T013 (`apps/accounts/two_factor.py`).
- Phase 3 (tranche 2, US3) dépend de la phase 2 et précède toute page nouvelle : T016 avant T017 ; T015 en même temps que T016.
- Phase 4 (tranche 3) dépend de la phase 3 ; T025 après T020 (le bloc de la fiche d'une entreprise nomme les routes des sous-traitants).
- Phase 5 (tranche 4) commence par T026 (fusion de `main`) ; T028 après T027 ; T030 après T029 ; T033 après T028 (`apps/worksites/access.py`) et T032 (`apps/worksites/forms.py`) ; T035 après T033 et T034 ; T036 après T035 (`apps/worksites/services.py`).
- Phase 6 (tranche 5) dépend de T036 (signaux) : T039 après T037 et T038 ; T040 après T037 (`apps/chat/services.py`) ; T041 après T039 ; T042 après T040.
- Phase 7 (tranche 6) commence par T043 (fusion de `main`) ; dépend de la phase 5 (étapes des sous-traitants).
- Phase 8 (tranche 7) dépend des phases 3 à 6 (T050 lit toutes les pages ouvertes).
- Phase 9 (E2E) dépend des phases 4 à 8.
- Phase 10 : T058 après la phase 9 (même fichier) ; T059 à T061 dès que leurs écrans ou textes existent ; T062, T063 puis T064 en dernier.

### User Story Dependencies

- **US3 (P1)** : son cœur (liste fermée) vient juste après les fondations ; ses contrôles d'objets suivent chaque tranche (T029, T042, T049, T050).
- **US1 (P1)** : pages du bureau (phase 4), puis l'équipe d'une étape (T032, phase 5).
- **US2 (P1)** : chantiers (phase 5), puis l'accueil, les menus et le profil (phase 8) ; la double authentification est dans les fondations (T014).
- **US4 (P1)** : fin d'accès dans les fondations (T013), gestes du bureau (phase 4), notifications (T048).
- **US5 (P2)** : après la visibilité des chantiers (T028) ; la ligne du groupe vient avec US6 (T041).
- **US6 (P2)** : après les signaux des chantiers (T036).
- **US7 (P2)** : après les étapes des sous-traitants (phase 5).
- **US8 (P3)** : après les écritures des entreprises (T009) ; indépendante des autres pages du bureau.

### Within Each Story

- Tests d'abord, rouges, puis le code ; modèles avant services, services avant vues, vues avant gabarits.
- Chaque tranche verte (suite complète et contrat R8) avant la suivante.

### Parallel Opportunities

- Phase 1 : T003 en même temps que T001.
- Phase 2 : T005 et T006 ; puis T011 et T012.
- Phase 3 : T015 et T016.
- Phase 4 : T022 et T024 en même temps que T018 à T021 ; T025 après T020, en même temps que T021 à T023.
- Phase 5 : après T026, T027, T029, T031 et T032 ensemble.
- Phase 6 : T037 et T038.
- Phase 8 : T048 et T049 en même temps que T046 et T047.
- Phase 10 : T059, T060 et T061.

---

## Parallel Example: tranche 4 (US2, US3, US1)

```text
# Après la fusion de main (T026), lancer ensemble les tests d'abord :
Task: "Tests d'abord tests/subcontractors/test_worksites.py (visibilité, liste, fiche, lectures)"     # T027
Task: "Tests d'abord tests/subcontractors/test_worksite_objects.py (objets de chaque sorte, 403)"     # T029
Task: "Tests d'abord tests/subcontractors/test_boxes.py puis apps/worksites/boxes.py"                # T031
Task: "Tests d'abord tests/subcontractors/test_pickers.py puis apps/worksites/forms.py"              # T032
```

## Parallel Example: tranche 3 (US1, US4, US8)

```text
Task: "Tests d'abord tests/subcontractors/test_office.py"                 # T018
Task: "Tests d'abord tests/subcontractors/test_office_gestures.py"        # T022
Task: "Tests d'abord tests/subcontractors/test_directory_companies.py"    # T024
```

## Parallel Example: tranche 5 (US6)

```text
Task: "Tests d'abord tests/subcontractors/test_chat_linked.py puis apps/chat/services.py"     # T037
Task: "WorksiteGroup dans apps/subcontractors/models.py et sa migration"                      # T038
```

---

## Implementation Strategy

### Une seule PR, tranche par tranche

Une seule PR pour le lot (consigne de la session principale), construite dans l'ordre des tranches, chaque tranche verte avant la suivante : fondations (phase 2), liste fermée (phase 3), pages du bureau (phase 4), chantiers (phase 5), groupe (phase 6), planning (phase 7), accueil, notifications et défense en profondeur (phase 8), E2E (phase 9), look, documents et livraison (phase 10).

### Points d'arrêt sûrs

1. Après la phase 3 : refus par défaut en place, aucun sous-traitant ne peut encore être créé.
2. Après la phase 5 (MVP des histoires P1 sans l'accueil s1-07) : le bureau crée un sous-traitant et le met sur une étape ; le sous-traitant voit ses chantiers seulement, avec double authentification et fin d'accès.
3. Après la phase 8 : tout le lot côté serveur ; restent E2E, look et livraison.

### Si `main` bouge

`main` fusionnée avant les tranches 4 et 6 (T026, T043) et avant la PR (T064) ; pour une migration en double, la dernière arrivée renumérote par `makemigrations`. Si F6 ou F9 changent `apps/worksites/boxes.py` ou les écrans du terrain, garder les deux côtés et rejouer T031 et le contrat R8.

---

## Notes

- [P] = fichiers différents, sans dépendance sur une tâche inachevée ; [USn] = histoire de la spec.
- Cocher chaque tâche faite (`[X]`) ; une tâche n'est faite que si ses tests passent.
- Données fictives seulement ; aucune donnée du dev partagé n'est lue ni affichée.
- Aucun nom du client ni tiré des maquettes dans Git, les tests, les captures ou les prompts.

## Phase 11: Convergence

- [x] T065 Ne plus montrer de ligne vide d'un sous-traitant à la semaine du bureau (et au tableau de bord) quand son étape n'occupe que des jours cachés (samedi, jour férié) per FR-029 (partial) — fait le 19.12.2026 : `apps/interventions/planning.py` ne garde la ligne d'un sous-traitant que si elle porte une barre ; test `tests/subcontractors/test_planning.py::test_a_step_on_hidden_days_only_gives_him_no_line`, vu en échec avant la correction.
- [x] T066 Faire revenir à la ligne le nom ou l'entreprise d'un sous-traitant sans coupure possible dans l'équipe d'une étape, aux plannings de la semaine et du jour et dans la légende du mois per SC-006 (partial) — fait le 19.12.2026 : `apps/core/static/core/site.css` ; trouvé par `tests/e2e/test_worksites.py::test_long_words_never_scroll_sideways` lancé après l'E2E du lot dans la même base (ordre de la CI), vert après la correction.

## Phase 12: Groupe de l'entreprise (lot L7, rang 14, 22.12.2026)

**Purpose**: réponse du client E6 (`couverture-demandes.md`) ; plan.md « Complément du 22.12.2026 » ; D-512 à D-514 ; TM-099 ; revue technique du 22.12.2026 (plan.md, R1, R2, R5, R6 ; D-514, D-519).

- [x] T067 [US9] Essais d'abord `tests/subcontractors/test_company_groups.py` (voir plan.md, complément du 22.12.2026) et frontières (`linked_archive`, `linked_reactivate` appelés seulement par les sous-traitants ; motif `\blinked_\w+\(` dans `tests/test_boundaries.py` : tout service lié, présent ou futur, revue A7) ; création de nuit sans notification ni envoi, journal sans auteur, `created_by` désactivé non membre (revue R2) ; deux changements d'entreprise croisés en vraies transactions, les deux aboutissent (revue R5) ; fiche enregistrée sans changement qui remet un membre manquant (revue Q3) ; une entreprise en échec la nuit : les autres traitées, crochet en échec, `purge_expired` code 3 (revue R6)
- [x] T068 [US9] `CompanyGroup.company`, `CompanyGroup.group`, `CompanyGroup.access_open` et `CompanyGroup.created_at` per data-model.md, migration `subcontractors.0002_companygroup`
- [x] T069 [US9] `apps/chat/services.py` : `linked_archive` et `linked_reactivate` (acteur facultatif) ; `linked_create` à acteur facultatif aussi : sans acteur, lignes au nom de la personne passée (`Company.created_by`), aucune notification, journal sans auteur, cette personne membre seulement si son compte est actif (revue R2, D-514) ; contrainte de `chat.Group.archived_by` per spec 012 data-model.md (migration `chat.0002`)
- [x] T070 [US9] `apps/subcontractors/groups.py`, à côté du groupe du chantier (revue R1 : pas de module `companies.py`) : réconciliation de l'entreprise sous le verrou des entreprises concernées, prises ensemble dans l'ordre des identifiants (revue R5), passage de nuit qui finit en échec après les autres si une entreprise échoue (revue R6), création par essais de noms (`_create`) généralisée et privée au module ; appels depuis `services.py` (création, modification, fin d'accès ; `update_subcontractor` réconcilie avant son retour `if not changed`, revue Q3) et `apps.py` (`purge_expired`)
- [x] T071 Documents : `docs/project/decisions.md` (D-512 à D-514 et D-519 ; D-301 remplacée sur ce point), `docs/security/threat-model.md` (TM-099), `docs/operations/runbook.md` (ligne du compte rendu de la nuit), `docs/plans/current.md`
