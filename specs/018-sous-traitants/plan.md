# Implementation Plan: Sous-traitants

**Branch**: `f11-sous-traitants` (lot F11 ; dossier `specs/018-sous-traitants/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/018-sous-traitants/spec.md`

## Summary

Un rôle « Sous-traitant » s'ajoute aux comptes : chaque sous-traitant a une entreprise (nouvelle table des comptes, montrée dans le Répertoire), une date de fin d'accès et une double authentification exigée tout de suite. Une nouvelle application `subcontractors`, tout en haut des couches, porte ce qui relie les autres : la liste fermée des pages ouvertes au sous-traitant (403 par défaut pour toute autre adresse), les pages du bureau (liste au style s1-16, fiche, ajout, fin d'accès, réinitialisations), l'accueil du sous-traitant au style s1-07 et le groupe de discussion du chantier, tenu à jour par un signal des chantiers. Les chantiers montrent au sous-traitant la fiche du technicien (403 au lieu de 404 hors de ses chantiers), lui laissent ajouter photos et observations et annoncer la fin de son étape ; le planning du bureau lui donne une ligne. Trois migrations additives (comptes, chantiers, nouvelle application), aucune modification du serveur.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; gabarits serveur et HTMX 2.0.10 existants ; aucun script nouveau (CSP stricte inchangée).

**Primary Dependencies**: aucune nouvelle. Double authentification du lot T2 (`apps/accounts/two_factor.py` : `password_step`, `session_policy`, `reset`, connexion en attente) ; politiques d'accès (`apps/core/policies.py`, `User.allows`) ; intergiciels des comptes (`apps/accounts/middleware.py`) ; droits et services des chantiers (`apps/worksites/access.py`, `services.py`) ; services des groupes (`apps/chat/services.py`) ; fournisseur des étapes au planning (`apps/interventions/sites.py`, `apps/worksites/provider.py`) ; normalisation des noms (`apps/directory/normalize.py`, règle reprise dans le socle pour les comptes) ; journal (`apps/core/audit.py`) ; tâche de nuit existante (`purge_expired` de chaque application).

**Storage**: PostgreSQL 18. Migrations additives, compatibles avec la version en service (D-071, `apps/core/migration_safety.py`) : `accounts.0003` (table des entreprises, trois colonnes facultatives sur les comptes, contrainte des rôles élargie, contrainte des champs du sous-traitant), `worksites.0002` (quatre colonnes facultatives de la fin annoncée sur les étapes), `subcontractors.0001` (lien entre un chantier et son groupe). Voir [data-model.md](data-model.md).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : unitaires (contraintes en base, règles de date, normalisation), intégration (vues du bureau, connexion et fin d'accès avec horloge fixée, double authentification, chantiers, groupe du chantier, planning, notifications), droits (balayage de toutes les routes avec un sous-traitant prêt : 403 hors de la liste ouverte, en GET, HEAD et POST ; objets des autres chantiers ; données piégées), frontières des couches et inventaire des routes ; E2E Playwright avec axe au bureau et au téléphone, à 320 px avec le pire cas fixe de texte, dans les polices de la CI (image `fildeau-dev-cifonts`).

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; navigateurs récents au bureau et au téléphone.

**Project Type**: application web serveur (rendu HTML).

**Performance Goals**: pages du sous-traitant en un nombre fixe de lectures (accueil : ses étapes en une lecture ; liste des chantiers : celle du technicien) ; le contrôle de la liste fermée ne lit rien (nom de la route) ; le contrôle de la fin d'accès lit le compte déjà chargé ; la mise à jour du groupe du chantier : quelques lectures par changement d'étape ; planning : une lecture de plus au plus (entreprises des sous-traitants, avec les comptes).

**Constraints**: liste fermée des pages ouvertes, refus par défaut (TM-070) ; jamais un prix, un client, un occupant ni un mot de la facturation chez le sous-traitant (TM-071) ; fin d'accès contrôlée à chaque requête et à la connexion (TM-072) ; double authentification sans délai (TM-073) ; rôle fixé, aucun sous-traitant dans un groupe choisi à la main (TM-074) ; frontières des couches (`tests/test_boundaries.py`) ; menu de la maquette inchangé (D-144) ; tableau de bord sur 1280 × 720 (D-138, D-207) ; F6 (chantiers) et F9 (écrans du terrain, notifications `0006`) en parallèle.

**Scale/Scope**: une dizaine de comptes du bureau et du terrain, quelques dizaines de sous-traitants au plus ; 11 routes nouvelles (8 dans `subcontractors`, 2 dans `directory`, 1 dans `worksites`) ; 2 tables nouvelles, 7 colonnes nouvelles.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-300 à D-309) ; balayage de toutes les routes comme preuve du critère 403 | OK |
| II. Simplicité et réversibilité | Une application de plus, en haut des couches, qui relie sans être importée ; liste fermée par noms de routes (aucune lecture) ; aucune tâche nouvelle sur le serveur ; entreprise dans la table des comptes pour une contrainte simple en base (R1) ; groupe du chantier tenu par une réconciliation idempotente (R6) | OK |
| III. Sécurité et confidentialité | Refus par défaut et 403 pour tout objet hors de ses chantiers (R3) ; fiche du terrain réutilisée (aucun client, aucun prix) ; documents de l'immeuble masqués ; fin d'accès à chaque requête (R4) ; double authentification immédiate (R5) ; rôle fixé et contrainte en base (sous-traitant jamais « intervient sur le terrain ») ; menaces TM-070 à TM-074 | OK |
| IV. Tests et CI | Négatifs complets (toutes les routes, trois méthodes, chaque sorte d'objet, données piégées), horloge fixée pour la fin d'accès, E2E avec axe à 320 px dans les polices de la CI ; aucun seuil abaissé, aucun contrôle retiré | OK |
| V. Chaîne de production sûre | Aucune dépendance ni image nouvelle ; même artefact et mêmes scans ; Gitleaks sur un clone nu, commande Bandit de la CI avant le premier envoi | OK |
| VI. Exploitation et durabilité des données | Migrations additives et compatibles (D-071) ; aucune donnée de démonstration sur le dev partagé ; runbook complété (sous-traitants, retour arrière avant F11) ; aucune étape serveur prévue | OK |
| VII. Responsabilité humaine | Décisions « proposé (agent), à valider au premier usage » ; questions au client (groupe par sous-traitant, gestion par le Bureau, durée maximale, étape terminée par le sous-traitant, étapes des autres) | OK |
| VIII. Connaissances et preuves | Spec, plan, recherche, modèle, routes et tâches dans `specs/018-sous-traitants/` ; conclusions de la revue technique intégrées ici | OK |

## Design

### Couches (R2, D-306)

- `accounts` (en bas) porte le rôle, l'entreprise et la fin d'accès : `Role.SOUS_TRAITANT`, table `Company`, colonnes `company`, `access_ends_on`, `phone` des comptes, propriété `is_subcontractor`, méthode `access_open(today)`, filtre `with_open_access(today)`. Tout le monde peut lire ces données (toutes les apps importent déjà les comptes).
- Nouvelle application `subcontractors`, au-dessus de toutes les autres (y compris `notifications`) : elle importe ce qu'il faut, personne ne l'importe. Elle porte la liste fermée et son intergiciel, les pages du bureau, l'accueil du sous-traitant, le lien chantier ↔ groupe et sa réconciliation, la tâche de nuit (appareils des accès terminés).
- Les apps du dessous ne nomment aucune route de `subcontractors`, sauf le socle (`core/sections.py` : l'onglet « Sous-traitants » de la rubrique « Chantiers »), comme pour les autres rubriques ; un test le fixe.
- `worksites` annonce ses changements par deux signaux (`team_changed`, `end_announced`), avec la personne qui a agi ; `subcontractors` s'y abonne. Aucun import des chantiers vers les groupes, ni l'inverse.

### Rôle, entreprise et comptes (R1, D-305, FR-001 à FR-008)

- Contrainte en base `accounts_user_subcontractor_fields` : un sous-traitant a une entreprise, une fin d'accès et `is_field_worker` faux ; un autre compte n'a ni entreprise ni fin d'accès. La contrainte des rôles est recréée avec le nouveau rôle.
- Entreprise : nom (120), clé du nom unique (minuscules, sans accents, espaces réduits : même règle que `directory/normalize.text`), métier, téléphone, e-mail, adresse, remarques (1 000 au plus), créée le et par. Jamais supprimée (`PROTECT`).
- Services des comptes réutilisés : mot de passe provisoire (`ProvisionalPasswordForm` et l'enregistrement de `account_password_reset`, extrait en une fonction `set_provisional_password`), fermeture des sessions (`sessions_revoked_at`), `two_factor.reset`.
- Les pages « Comptes » de la Direction ne montrent pas les sous-traitants (404 sur leur fiche) et ne proposent pas leur rôle (FR-005) ; le signal des employés ne crée pas de fiche d'employé pour un sous-traitant.
- Pages du bureau (`subcontractors`, politique `office`, Bureau et Direction : D-300) : liste (filtre « Actifs » par défaut, « Accès terminé », « Tous » ; recherche par nom ou entreprise ; pages de 50), ajout (entreprise choisie, ou nouvelle par son nom et son métier : la clé du nom reprend une entreprise existante), fiche (coordonnées, entreprise, fin d'accès, double authentification, étapes et fins annoncées, avertissement si une étape finit après la fin d'accès), modification, « Mettre fin à l'accès », nouveau mot de passe provisoire, réinitialisation de la double authentification. Chaque geste au journal (`subcontractor.create`, `.update`, `.end_access`, `.password_reset`, `.2fa_reset`), sans secret.
- Entreprises dans le Répertoire (`directory`, politique `office`) : fiche et modification ; groupe « Entreprises » de la recherche du Répertoire (début de mot du nom ou du métier, sans accents).

### Fin d'accès (R4, D-303, FR-011, FR-012)

- `access_open(today)` : vrai tant que `today <= access_ends_on` (jour de Genève). `User.allows` refuse toute politique à un sous-traitant dont l'accès est terminé.
- Connexion : `LoginForm.confirm_login_allowed` refuse, après un mot de passe juste seulement, avec « Votre accès a pris fin le JJ.MM.AAAA. Demandez au bureau de le prolonger. » (réponse 403) ; la connexion en attente du code (`_valid_pending`) est refusée de même.
- Session ouverte : `SessionPolicyMiddleware` ferme la session d'un sous-traitant dont l'accès est terminé, avec ce message, à sa requête suivante (y compris une requête HTMX, comme une session révoquée).
- « Mettre fin à l'accès » : fin d'accès à hier, `sessions_revoked_at` maintenant, appareils de notifications supprimés, journal ; une nouvelle date (aujourd'hui à 366 jours) rouvre l'accès.
- Notifications : `notify`, `notify_chat_message` et `notify_chat_added` ne créent rien pour un compte dont l'accès est terminé ; la tâche de nuit supprime les appareils des accès terminés.
- Le compte reste actif (`is_active`) : la fin d'accès suffit, et le message clair reste possible. Retour arrière vers une version d'avant F11 : voir Rollout.

### Double authentification immédiate (R5, D-307, FR-009, FR-010)

- `REQUIRED_ROLES` reçoit le rôle des sous-traitants ; délai nul pour ce rôle (`GRACE_BY_ROLE`).
- `password_step` : un sous-traitant sans application active n'est jamais « refusé » ; il entre avec une date limite déjà passée, donc `session_policy` répond « restrict » dès la première page : seules l'activation, le changement de mot de passe et la déconnexion restent ouverts (`TWO_FACTOR_ALLOWED_VIEWS`) ; le rappel dit « Activez la double authentification pour continuer. »
- L'ordre des intergiciels donne : mot de passe provisoire à changer, puis activation, puis liste fermée.
- Après l'activation : code à chaque connexion (ou appareil reconnu 30 jours, règle de T2). Réinitialisation par le bureau : `two_factor.reset` (sessions fermées), activation de nouveau à la connexion suivante.

### Liste fermée des pages ouvertes (R3, D-306, FR-019, FR-020)

- `subcontractors/scope.py` : `OPEN_TO_SUBCONTRACTORS`, ensemble de noms de routes (voir [contracts/routes.md](contracts/routes.md)) ; `SubcontractorScopeMiddleware.process_view`, placé après `TwoFactorPolicyMiddleware` : pour un sous-traitant connecté, une vue publique passe, la route `home` redirige vers son accueil, une route de la liste passe, toute autre répond 403 (gabarit 403 existant). Une route ajoutée par un lot futur est donc fermée d'office.
- Politique nouvelle `worksite` (bureau, terrain ou sous-traitant dont l'accès court) pour les trois fichiers des chantiers (`worksites:photo`, `photo_thumb`, `document_file`) ; politique nouvelle `subcontractor` pour son accueil et l'annonce de fin ; `office_or_field` ne sert plus qu'aux pièces jointes et aux documents de la rubrique.
- Objets : `worksites_visible_to` donne au sous-traitant ses chantiers seulement ; la liste fermée contrôle l'objet de chaque route qui en a un (chantier, photo, observation, document, étape, groupe, message, fichier de groupe, notification, appareil) avant la vue, et répond 403 pour un objet étranger ou absent ; les vues gardent leurs contrôles, et les autres rôles leurs réponses (404 du technicien hors de ses chantiers).
- Défense en profondeur : `interventions_visible_to`, `documents_visible_to` et la recherche ne rendent rien à un sous-traitant, même si une route venait à s'ouvrir.

### Chantiers (R7, D-302, D-309, FR-013 à FR-015, FR-023 à FR-026)

- Fiche et liste : celles du terrain (`office` faux) ; aucun encadré des documents de l'immeuble pour un sous-traitant (`worksites.boxes`).
- `can_act_on_step` : faux pour un sous-traitant (ni « Terminer » ni « Rouvrir ») ; `can_remove` : son auteur (inchangé).
- Photos et observations : le choix de l'étape ne propose que ses étapes ; ajout fermé sur un chantier terminé ou facturé (règle et message du terrain).
- Équipe d'une étape : `field_workers` propose aussi les sous-traitants dont l'accès court, après les employés, libellés « Nom Prénom — Entreprise » ; un membre déjà choisi reste proposé.
- Fin annoncée : colonnes `announced_end`, `announced_note`, `announced_by`, `announced_at` sur l'étape (tout ou rien, contrainte en base) ; route `worksites:step_announce` (GET formulaire, POST) pour un sous-traitant de l'équipe d'une étape non terminée d'un chantier ouvert (sinon 403 ou refus) ; date de aujourd'hui à 366 jours ; remarque de 200 caractères ; journal `worksite.step_announce` ; signal `end_announced`. L'étape montre « Fin annoncée le … par Nom Prénom (Entreprise) » à tous ceux qui voient la fiche.
- Rangée de gestes d'une étape : pour un sous-traitant, sur chacune de ses étapes non terminées (Photo, Observation, Annoncer la fin), comme la rangée du technicien sur l'étape en cours.

### Groupe du chantier (R6, D-301, D-308, FR-018, FR-027, FR-028)

- Table `subcontractors.WorksiteGroup` (chantier unique, groupe unique).
- `team_changed` est envoyé par `add_step`, `update_step` (équipe changée), `remove_step`, `cancel`, `restore`, dans la transaction du service, avec la personne du bureau qui agit. La réconciliation (`subcontractors/groups.py`) verrouille le lien et calcule les sous-traitants voulus (actifs, dans l'équipe d'une étape non retirée, chantier non annulé) : sans lien et au moins un voulu, elle crée le groupe (nom « numéro · nom du chantier », coupé à la longueur permise, « (2) », « (3) »… si le nom est pris) avec le responsable, l'équipe par défaut, les équipes des étapes et les sous-traitants ; avec un lien, elle ajoute les manquants et retire ceux qui ne sont plus voulus. Elle marche aussi sur un groupe archivé (le retrait est une règle de cloisonnement).
- Services nouveaux des groupes pour cette seule réconciliation : `linked_create`, `linked_add`, `linked_remove` (lignes d'information et notifications habituelles, sans les contrôles « gérer le groupe » ni « groupe actif ») ; un test de frontières vérifie que seule `subcontractors` les appelle.
- Les gestes à la main refusent un sous-traitant : liste des comptes proposés (`active_accounts`), `create_group`, `add_members`, `remove_member` (message clair) ; la page des membres le marque « Sous-traitant · Entreprise », sans bouton « Retirer ».
- Fin annoncée : le récepteur de `end_announced` publie, au nom du sous-traitant, un message dans le groupe du chantier s'il en est membre et que le groupe est actif : « Fin annoncée pour l'étape « libellé » : le JJ.MM.AAAA. » suivi de la remarque ; les membres sont prévenus comme pour tout message.

### Planning (R8, FR-029)

- `office_week` (semaine et tableau de bord) : après les lignes des employés, une ligne par sous-traitant qui a une étape dans la semaine (comptes lus avec leur entreprise), triées par nom ; le nom de l'entreprise sous le nom ; barres des étapes comme pour les techniciens.
- `agenda.month` et `agenda.day` : les sous-traitants y figurent déjà par leurs étapes ; ils passent après les employés, avec leur entreprise.
- Tableau de bord : la carte du planning défile dans sa carte si les lignes dépassent (D-138, D-207) ; le parcours E2E du tableau de bord ajoute un sous-traitant.

### Accueil, menus et profil du sous-traitant (R9, FR-016, FR-017, FR-030)

- `subcontractors:home` : salutation, onglets « Aujourd'hui » (étapes non terminées dont les dates contiennent aujourd'hui) et « À venir » (étapes non terminées qui commencent après aujourd'hui), cartes au style de l'accueil du technicien (s1-07) : chantier, étape, dates, adresse, état, lien vers la fiche (ancre de l'étape) ; « Accès rapide » : « Chantiers » et « Groupes de discussion » (pastille des non-lus) ; message d'absence s'il n'a aucune étape.
- `base.html` : menu ☰ « Accueil », « Chantiers », « Groupes de discussion » ; onglets du bas « Accueil », « Chantiers », « Groupes », « Profil » ; aucune recherche. Profil : entreprise et fin d'accès, sans « Mes congés ».
- Bureau : rubrique « Chantiers » à deux onglets (`TABS["chantiers"]` : « Chantiers », « Sous-traitants »), affichés sur la liste des chantiers et les pages des sous-traitants.

### Écrans (maquettes s1-07, s1-08, s1-10, s1-16)

- Téléphone : accueil comme s1-07 (mêmes en-tête, onglets, cartes et accès rapide que l'accueil du technicien) ; fiche du chantier inchangée (s1-08, s1-10) avec la ligne « Fin annoncée » et le bouton « Annoncer la fin » ; formulaire de l'annonce comme les formulaires du terrain (cibles de 44 px).
- Bureau : liste des sous-traitants et fiche d'une entreprise au style des listes de s1-16 (barre : onglets, recherche, bouton « Ajouter un sous-traitant » ; rangées de 53 px) ; formulaires et fiches en cartes, comme les autres fiches du bureau.
- Planches côte à côte dans `.local/recette-look/planches-f11` (kit sur le port 8803).

### Journal

`subcontractor.create`, `subcontractor.update` (champs changés, sans valeur sensible), `subcontractor.end_access`, `subcontractor.password_reset`, `subcontractor.2fa_reset` (par `two_factor.reset`), `company.create`, `company.update`, `worksite.step_announce` ; lignes d'information des groupes (F10) pour la création et les membres.

## Tranches d'implémentation

1. **Comptes** : rôle, entreprise, colonnes et contraintes, migration `accounts.0003` ; `allows`, politique `worksite`, `access_open`, `with_open_access` ; connexion, connexion en attente et session refusées après la fin ; double authentification immédiate ; formulaires et pages des comptes sans le rôle ; signal des employés ; tests.
2. **Application `subcontractors` et liste fermée** : application, intergiciel, `OPEN_TO_SUBCONTRACTORS`, redirection de l'accueil, balayage de toutes les routes (403) ; frontières (`FORBIDDEN`, noms de routes) ; inventaire des politiques.
3. **Pages du bureau** : liste, ajout, fiche, modification, fin d'accès, réinitialisations ; onglets de la rubrique « Chantiers » ; entreprises dans le Répertoire (fiche, modification, groupe de recherche) ; tests.
4. **Chantiers** : visibilité et 403, fichiers en politique `worksite`, choix des étapes, pas de « Terminer », encadré de l'immeuble masqué, équipe avec les sous-traitants, fin annoncée (migration `worksites.0002`, route, affichage, signaux) ; tests.
5. **Groupe du chantier** : services liés des groupes, refus des gestes à la main, lien et réconciliation, message de la fin annoncée ; tests (création, ajout, retrait, annulation, groupe archivé, nom pris, concurrence).
6. **Planning** : lignes de la semaine et du tableau de bord, mois et jour ; tests.
7. **Accueil, menus, profil, notifications, défense en profondeur** : accueil s1-07, menus, profil ; filtres des notifications et tâche de nuit ; interventions, documents et recherche vides pour un sous-traitant ; données piégées ; tests.
8. **E2E et look** : parcours du bureau et du sous-traitant (téléphone, 320 px, pire cas, axe), page 403, fin d'accès ; planches côte à côte avec s1-07, s1-08 et s1-16.
9. **Documents** : modèle de menaces (TM-070 à TM-074), contrôles, runbook, `docs/plans/current.md`.

Les tranches 1 et 2 posent le refus par défaut avant toute page nouvelle ; `main` est fusionnée dans la branche avant les tranches 4 et 6 (F6 touche les chantiers, F9 les écrans du terrain).

## Project Structure

### Documentation (this feature)

```text
specs/018-sous-traitants/
├── spec.md              # spécification clarifiée (D-300 à D-304)
├── plan.md              # ce fichier
├── research.md          # R1 à R10
├── data-model.md        # tables, colonnes, contraintes, migrations
├── quickstart.md        # guide de validation
├── contracts/
│   └── routes.md        # routes nouvelles, politiques, liste fermée
├── checklists/
│   ├── requirements.md
│   └── securite-et-droits.md   # /speckit-checklist
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
apps/accounts/
├── models.py            # Role.SOUS_TRAITANT, Company, company, access_ends_on, phone, contraintes
├── migrations/0003_subcontractors.py
├── forms.py             # LoginForm.confirm_login_allowed (fin d'accès), rôles des comptes
├── two_factor.py        # REQUIRED_ROLES, GRACE_BY_ROLE, password_step, _valid_pending
├── middleware.py        # SessionPolicyMiddleware : fin d'accès
├── manage.py            # set_provisional_password (extrait de views_manage)
└── views_manage.py      # sans les sous-traitants
apps/core/
├── policies.py          # politique « worksite »
├── sections.py          # TABS["chantiers"], EXACT, PREFIXES
└── templates/base.html  # menu et onglets du sous-traitant
apps/directory/
├── views.py, urls.py    # fiche et modification d'une entreprise, groupe « Entreprises »
└── templates/directory/ # company.html, company_form.html, index.html
apps/worksites/
├── models.py            # Step.announced_*
├── migrations/0002_step_announced_end.py
├── signals.py           # team_changed, end_announced
├── access.py            # sous-traitant : ses chantiers ; 403
├── services.py          # signaux ; announce_end
├── forms.py             # équipe avec les sous-traitants ; étapes proposées ; AnnounceForm
├── views.py, views_files.py, urls.py   # step_announce ; politique « worksite »
└── templates/worksites/ # _step.html (fin annoncée, gestes), announce.html
apps/chat/
├── forms.py             # active_accounts sans sous-traitants
├── services.py          # refus ; linked_create, linked_add, linked_remove
└── templates/chat/      # membres : marque « Sous-traitant »
apps/interventions/
├── planning.py          # office_week : lignes des sous-traitants
├── agenda.py            # mois et jour : ordre et entreprise
└── templates/interventions/planning/   # nom de l'entreprise
apps/notifications/
└── services.py          # destinataires dont l'accès court ; purge des appareils
apps/documents/
├── boxes.py, access.py  # rien pour un sous-traitant
apps/staff/signals.py    # pas de fiche d'employé
apps/subcontractors/     # NOUVELLE
├── apps.py              # récepteurs des signaux ; purge_expired
├── models.py            # WorksiteGroup
├── migrations/0001_initial.py
├── scope.py             # OPEN_TO_SUBCONTRACTORS, SubcontractorScopeMiddleware
├── services.py          # créer, modifier, mettre fin, réinitialiser
├── groups.py            # réconciliation du groupe du chantier ; message de la fin annoncée
├── forms.py, views.py, urls.py
└── templates/subcontractors/   # list, form, detail, home, password
config/settings.py       # INSTALLED_APPS, MIDDLEWARE
config/urls.py           # chantiers/sous-traitants/, sous-traitant/
tests/subcontractors/    # NOUVEAU : scope, office, access_end, two_factor, groups, home, trapped
tests/e2e/test_subcontractors.py
```

**Structure Decision**: monolithe Django existant ; une application de plus en haut des couches ; aucune autre structure.

## Rollout

- Migrations `accounts.0003`, `worksites.0002`, `subcontractors.0001` : additives et compatibles avec la version en service (D-071) — la version en service n'écrit jamais le nouveau rôle et ignore les colonnes facultatives ; vérifiées par `tests/test_migration_safety.py` et la répétition du déploiement. Si F6 publie avant nous une migration `worksites.0002`, la nôtre est régénérée (`makemigrations`, jamais renommée à la main).
- Fusion et mise en ligne automatiques (D-078) ; aucune intervention sur le serveur : la tâche de nuit des appareils passe par la tâche `purge_expired` existante ; aucune note de relais prévue.
- Retour arrière vers une version d'avant F11 : tables et colonnes restent (aucune donnée perdue) ; mais l'ancienne version ne connaît ni la fin d'accès ni la liste fermée : un sous-traitant pourrait s'y connecter (il n'y verrait que ses groupes). Le runbook demande donc, après un tel retour, de désactiver les comptes des sous-traitants depuis « Comptes » (la Direction), jusqu'au retour de F11.

## Complexity Tracking

| Choix | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Application `subcontractors` au-dessus de toutes | Relier chantiers, groupes et notifications sans casser les frontières (les chantiers et les groupes ne s'importent pas) | Tout dans `accounts` ou `worksites` : imports interdits, ou noms de routes d'apps du dessus |
| Liste fermée par noms de routes | Le critère « 403 sur toute adresse hors de ses chantiers » doit tenir pour les pages des lots futurs | Contrôle page par page : une page oubliée suffit à ouvrir une brèche |
| Signal des chantiers vers la réconciliation | Le groupe suit les étapes, avec la personne qui agit, dans la même transaction | Tâche périodique : groupe en retard, retrait différé (cloisonnement) |
| Services « liés » dans les groupes | La réconciliation doit pouvoir retirer d'un groupe archivé ou non géré par la personne | Réutiliser `add_members` / `remove_member` : refus « groupe archivé » et « vous ne gérez pas ce groupe » |
