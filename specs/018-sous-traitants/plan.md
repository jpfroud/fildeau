# Implementation Plan: Sous-traitants

**Branch**: `f11-sous-traitants` (lot F11 ; dossier `specs/018-sous-traitants/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/018-sous-traitants/spec.md`

## Summary

Un rôle « Sous-traitant » s'ajoute aux comptes : chaque sous-traitant a une entreprise (nouvelle table des comptes, montrée dans le Répertoire), une date de fin d'accès et une double authentification exigée tout de suite. Une nouvelle application `subcontractors`, tout en haut des couches, porte ce qui relie les autres : la liste fermée des pages ouvertes au sous-traitant (403 par défaut pour toute autre adresse), les pages du bureau (liste au style s1-16, fiche, ajout, fin d'accès, réinitialisations), l'accueil du sous-traitant au style s1-07 et le groupe de discussion du chantier, tenu à jour par un signal des chantiers. Les chantiers montrent au sous-traitant la fiche du technicien (403 au lieu de 404 hors de ses chantiers : toute réponse 404 faite au sous-traitant devient 403, adresses inconnues comprises), lui laissent ajouter photos et observations et annoncer la fin de son étape ; il ne lit le groupe d'un chantier que depuis son arrivée ; le planning du bureau lui donne une ligne ; les pages du personnel (« Employés », « Congés ») ne le comptent jamais. Trois migrations additives (comptes, chantiers, nouvelle application), aucune modification du serveur.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; gabarits serveur et HTMX 2.0.10 existants ; aucun script nouveau (CSP stricte inchangée).

**Primary Dependencies**: aucune nouvelle. Double authentification du lot T2 (`apps/accounts/two_factor.py` : `password_step`, `session_policy`, `reset`, connexion en attente) ; politiques d'accès (`apps/core/policies.py`, `User.allows`) ; intergiciels des comptes (`apps/accounts/middleware.py`) ; droits et services des chantiers (`apps/worksites/access.py`, `services.py`) ; services des groupes (`apps/chat/services.py`) ; fournisseur des étapes au planning (`apps/interventions/sites.py`, `apps/worksites/provider.py`) ; normalisation des noms (`text` et `name_key` déplacés de `apps/directory/normalize.py` dans `apps/core/normalize.py`, importés par le Répertoire et par les comptes) ; journal (`apps/core/audit.py`) ; tâche de nuit existante (`purge_expired` de chaque application).

**Storage**: PostgreSQL 18. Migrations additives, compatibles avec la version en service (D-071, `apps/core/migration_safety.py`) : `accounts.0003` (table des entreprises, trois colonnes facultatives sur les comptes, contrainte des rôles élargie, contrainte des champs du sous-traitant), `worksites.0002` (quatre colonnes facultatives de la fin annoncée sur les étapes), `subcontractors.0001` (lien entre un chantier et son groupe). Voir [data-model.md](data-model.md).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : unitaires (contraintes en base, règles de date, normalisation), intégration (vues du bureau, connexion et fin d'accès avec horloge fixée, double authentification, chantiers, groupe du chantier, planning, notifications), droits (balayage de toutes les routes avec un sous-traitant prêt : 403 hors de la liste fermée de ses pages, en GET, HEAD et POST ; objets des autres chantiers ; données piégées), frontières des couches et inventaire des routes ; E2E Playwright avec axe au bureau et au téléphone, à 320 px avec le pire cas fixe de texte, dans les polices de la CI (image `fildeau-dev-cifonts`).

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; navigateurs récents au bureau et au téléphone.

**Project Type**: application web serveur (rendu HTML).

**Performance Goals**: pages du sous-traitant en un nombre fixe de lectures (accueil : ses étapes en une lecture ; liste des chantiers : celle du technicien) ; le contrôle de la liste fermée ne lit rien (nom de la route), ni le passage de 404 à 403 ; le contrôle de la fin d'accès lit le compte déjà chargé ; la mise à jour du groupe du chantier : quelques lectures par changement d'étape ; planning : une lecture de plus au plus (entreprises des sous-traitants, avec les comptes).

**Constraints**: liste fermée des pages ouvertes, refus par défaut (TM-070) ; jamais un prix, un client, un occupant ni un mot de la facturation chez le sous-traitant (TM-071) ; fin d'accès contrôlée à chaque requête et à la connexion (TM-072) ; double authentification sans délai (TM-073) ; rôle fixé, aucun sous-traitant dans un groupe choisi à la main (TM-074) ; frontières des couches (`tests/test_boundaries.py`) ; menu de la maquette inchangé (D-144) ; tableau de bord sur 1280 × 720 (D-138, D-207) ; F6 (chantiers) et F9 (écrans du terrain, notifications `0006`) en parallèle.

**Scale/Scope**: une dizaine de comptes du bureau et du terrain, quelques dizaines de sous-traitants au plus ; 11 routes nouvelles (8 dans `subcontractors`, 2 dans `directory`, 1 dans `worksites`) ; 2 tables nouvelles, 7 colonnes nouvelles.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-300 à D-309) ; balayage de toutes les routes comme preuve du critère 403 | OK |
| II. Simplicité et réversibilité | Une application de plus, en haut des couches, qui relie sans être importée ; liste fermée par noms de routes (aucune lecture) ; aucune tâche nouvelle sur le serveur ; entreprise dans la table des comptes pour une contrainte simple en base (R1) ; groupe du chantier tenu par une réconciliation idempotente (R6) | OK |
| III. Sécurité et confidentialité | Refus par défaut et 403 pour tout objet hors de ses chantiers, toute réponse 404 devenant 403 (R3) ; fiche du terrain réutilisée (aucun client, aucun prix) ; encadrés refusés par défaut ; groupe lu depuis son arrivée ; fin d'accès à chaque requête (R4) ; double authentification immédiate (R5) ; rôle fixé et contrainte en base (sous-traitant jamais « intervient sur le terrain ») ; menaces TM-070 à TM-074 | OK |
| IV. Tests et CI | Négatifs complets (toutes les routes, trois méthodes, chaque sorte d'objet, données piégées), horloge fixée pour la fin d'accès, E2E avec axe à 320 px dans les polices de la CI ; aucun seuil abaissé, aucun contrôle retiré | OK |
| V. Chaîne de production sûre | Aucune dépendance ni image nouvelle ; même artefact et mêmes scans ; Gitleaks sur un clone nu, commande Bandit de la CI avant le premier envoi | OK |
| VI. Exploitation et durabilité des données | Migrations additives et compatibles (D-071) ; aucune donnée de démonstration sur le dev partagé ; runbook complété (sous-traitants, retour arrière avant F11) ; aucune étape serveur prévue | OK |
| VII. Responsabilité humaine | Décisions « proposé (agent), à valider au premier usage » ; questions au client (groupe par sous-traitant, gestion par le Bureau, durée maximale, étape terminée par le sous-traitant, étapes des autres) | OK |
| VIII. Connaissances et preuves | Spec, plan, recherche, modèle, routes et tâches dans `specs/018-sous-traitants/` ; conclusions de la revue technique intégrées ici | OK |

## Design

### Couches (R2, D-306)

- `accounts` (en bas) porte le rôle, l'entreprise et la fin d'accès : `Role.SOUS_TRAITANT`, table `Company`, colonnes `company`, `access_ends_on`, `phone` des comptes, propriété `is_subcontractor`, méthodes `access_open(today)` et `set_provisional_password(password)`, filtres `with_open_access(today)` et `staff()` (tout compte sauf les sous-traitants) ; écritures des entreprises par `Company.objects.for_name` et `company.update_from`. Tout le monde peut lire ces données (toutes les apps importent déjà les comptes).
- Nouvelle application `subcontractors`, au-dessus de toutes les autres (y compris `notifications`) : elle importe ce qu'il faut, personne ne l'importe. Elle porte la liste fermée et son intergiciel, les pages du bureau, l'accueil du sous-traitant, le lien chantier ↔ groupe et sa réconciliation, la tâche de nuit (appareils des accès terminés).
- Les apps du dessous ne nomment aucune route de `subcontractors`, sauf le socle (`core/sections.py` : l'onglet « Sous-traitants » de la rubrique « Chantiers »), comme pour les autres rubriques ; un test le fixe.
- `worksites` annonce ses changements par deux signaux (`team_changed`, `end_announced`), avec la personne qui a agi ; `subcontractors` s'y abonne. Aucun import des chantiers vers les groupes, ni l'inverse.

### Rôle, entreprise et comptes (R1, D-305, FR-001 à FR-008)

- Contrainte en base `accounts_user_subcontractor_fields` : un sous-traitant a une entreprise, une fin d'accès et `is_field_worker` faux ; un autre compte n'a ni entreprise ni fin d'accès. La contrainte des rôles est recréée avec le nouveau rôle.
- Entreprise : nom (120), clé du nom unique (minuscules, sans accents, espaces réduits : `core.normalize.name_key`, la règle du Répertoire déplacée dans le socle), métier, téléphone, e-mail, adresse, remarques (1 000 au plus), créée le et par. Jamais supprimée (`PROTECT`).
- Services des comptes réutilisés : mot de passe provisoire (`ProvisionalPasswordForm` et l'enregistrement de `account_password_reset`, devenu la méthode `User.set_provisional_password`), fermeture des sessions (`sessions_revoked_at`), `two_factor.reset`.
- Comptes du personnel : `User.objects.staff()` sert toutes les pages du personnel et des comptes — « Employés » (qui remplace « Comptes » depuis D-180) et son groupe de la recherche globale, « Congés », fiche d'employé et fiche de compte (404 pour un sous-traitant), choix du responsable d'un chantier ; les formulaires des comptes ne proposent pas le rôle (FR-005) ; le signal des employés ne crée pas de fiche d'employé pour un sous-traitant.
- Pages du bureau (`subcontractors`, politique `office`, Bureau et Direction : D-300) : liste (filtre « Actifs » par défaut, « Accès terminé », « Tous » ; recherche par nom ou entreprise ; pages de 50), ajout (entreprise choisie, ou nouvelle par son nom et son métier : `Company.objects.for_name` reprend une entreprise de même clé, y compris créée au même moment par un autre), fiche (coordonnées, entreprise, fin d'accès, double authentification, étapes et fins annoncées, avertissement si une étape finit après la fin d'accès), modification, « Mettre fin à l'accès », nouveau mot de passe provisoire, réinitialisation de la double authentification. Chaque geste au journal (`subcontractor.create`, `.update`, `.end_access`, `.password_reset` ; `account.2fa_reset`, l'événement de `two_factor.reset`), sans secret.
- Entreprises dans le Répertoire (`directory`, politique `office`) : fiche et modification (`company.update_from` : clé recalculée, clé prise → erreur du formulaire) ; groupe « Entreprises » de la recherche du Répertoire (début de mot du nom ou du métier, sans accents). Le bloc « Sous-traitants » de la fiche (nom vers sa fiche, fin d'accès, état ; « Ajouter un sous-traitant » vers l'ajout avec `?entreprise=<pk>`) vient de `subcontractors` par un registre du Répertoire (`history.register_company`, `history.company_blocks`), comme les blocs des fiches d'un immeuble et d'un lieu : le Répertoire ne nomme aucune route de `subcontractors` (`tests/test_boundaries.py`).

### Fin d'accès (R4, D-303, FR-011, FR-012)

- `access_open(today)` : vrai tant que `today <= access_ends_on` (jour de Genève). `User.allows` refuse toute politique à un sous-traitant dont l'accès est terminé.
- Connexion : `LoginForm.confirm_login_allowed` refuse, après un mot de passe juste seulement, avec « Votre accès a pris fin le JJ.MM.AAAA. Demandez au bureau de le prolonger. » (réponse 403 : code d'erreur `access_ended` du formulaire, que `form_invalid` sert en 403 au lieu de 200) ; la connexion en attente du code (`_valid_pending`) est refusée de même.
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

- `subcontractors/scope.py` : `OPEN_TO_SUBCONTRACTORS`, ensemble de noms de routes (voir [contracts/routes.md](contracts/routes.md)) ; `SubcontractorScopeMiddleware.process_view`, placé après `TwoFactorPolicyMiddleware` : pour un sous-traitant connecté, une vue publique passe, la route `home` redirige vers son accueil, une route de la liste passe, toute autre répond 403 (gabarit 403 existant). Une route ajoutée par un lot futur est donc fermée d'office. Le même intergiciel change toute réponse 404 faite à un sous-traitant dont l'accès court en page 403 (`__call__`) : adresse inconnue (que `process_view` ne voit jamais), objet absent ou étranger ; seule la redirection vers l'adresse avec barre oblique (`CommonMiddleware`) reste. Aucune lecture.
- Politique nouvelle `worksite` (bureau, terrain ou sous-traitant dont l'accès court) pour les trois fichiers des chantiers (`worksites:photo`, `photo_thumb`, `document_file`) ; politique nouvelle `subcontractor` pour son accueil et l'annonce de fin ; `office_or_field` ne sert plus qu'aux pièces jointes et aux documents de la rubrique.
- Objets : chaque vue ouverte garde sa règle de l'objet, la seule (branche du sous-traitant de `worksites_visible_to` : ses chantiers par les équipes d'étapes non retirées ; `field_documents` ; `membership_or_403` ; équipe de l'étape pour l'annonce) ; son 404 devient 403 pour le sous-traitant, sans révéler si l'objet existe (FR-020) ; les autres rôles gardent leurs réponses (404 du technicien hors de ses chantiers).
- Défense en profondeur : `interventions_visible_to`, `documents_visible_to` et la recherche ne rendent rien à un sous-traitant, même si une route venait à s'ouvrir.

### Chantiers (R7, D-302, D-309, FR-013 à FR-015, FR-023 à FR-026)

- Fiche et liste : celles du terrain (`office` faux) ; aucun encadré pour un sous-traitant sauf inscription explicite (`register(maker, *, subcontractors=False)` dans `worksites.boxes`) : celui des documents de l'immeuble, celui du stock (F9) et ceux des lots futurs restent cachés ; aucun n'est inscrit pour lui dans ce lot.
- `can_act_on_step` : faux pour un sous-traitant (ni « Terminer » ni « Rouvrir ») ; `can_remove` : son auteur (inchangé).
- Photos et observations : le choix de l'étape ne propose que ses étapes ; ajout et retrait fermés sur un chantier terminé ou facturé (règle et message du terrain, `files._check_open_to` sous le verrou du chantier, D-561).
- Équipe d'une étape : `step_people` propose les techniciens actifs, puis les sous-traitants dont l'accès court, libellés « Nom Prénom — Entreprise » ; un membre déjà choisi reste proposé. `field_workers` (équipe par défaut) ne change pas, et le responsable se choisit parmi les comptes du personnel (`staff()`) : un sous-traitant n'y est jamais proposé, et un POST forgé est refusé par le formulaire. Un sous-traitant ne gagne un chantier que par l'équipe d'une étape non retirée.
- Fin annoncée : colonnes `announced_end`, `announced_note`, `announced_by`, `announced_at` sur l'étape (tout ou rien, contrainte en base) ; route `worksites:step_announce` (GET formulaire, POST) pour un sous-traitant de l'équipe d'une étape non terminée d'un chantier ouvert (sinon 403 ou refus) ; date de aujourd'hui à 366 jours ; remarque de 200 caractères ; journal `worksite.step_announce` ; signal `end_announced`. L'étape montre « Fin annoncée le … par Nom Prénom (Entreprise) » à tous ceux qui voient la fiche.
- Rangée de gestes d'une étape : pour un sous-traitant, sur chacune de ses étapes non terminées (Photo, Observation, Annoncer la fin), comme la rangée du technicien sur l'étape en cours.

### Groupe du chantier (R6, D-301, D-308, FR-018, FR-027, FR-028)

- Table `subcontractors.WorksiteGroup` (chantier unique, groupe unique).
- `team_changed` est envoyé par `add_step`, `update_step` (équipe changée), `remove_step`, `cancel`, `restore`, dans la transaction du service, avec la personne du bureau qui agit ; un test en tableau vérifie chaque service, et une garde liste les fonctions publiques de `worksites.services` (une fonction nouvelle doit être classée « envoie » ou « n'envoie pas »). La réconciliation (`subcontractors/groups.py`) s'appuie sur le verrou de la ligne du chantier, déjà pris par chaque service avant le signal (elle le prend elle-même seulement quand elle est appelée hors d'un service), et calcule les sous-traitants voulus (comptes actifs au sens de `is_active`, dans l'équipe d'une étape non retirée, chantier non annulé ; la fin d'accès ne change rien : FR-026) : sans lien et au moins un voulu, elle crée le groupe (nom « numéro · nom du chantier », le nom du chantier coupé pour que « numéro · nom (n) » tienne dans les 60 caractères d'un nom de groupe ; nom pris → « (2) », « (3) »…, chaque essai dans un point de sauvegarde) avec le responsable, l'équipe par défaut et les équipes des étapes (comptes actifs seulement) et les sous-traitants ; avec un lien, elle ajoute les manquants et retire ceux qui ne sont plus voulus. Elle marche aussi sur un groupe archivé (le retrait est une règle de cloisonnement).
- Services nouveaux des groupes pour cette seule réconciliation : `linked_create`, `linked_add`, `linked_remove` (lignes d'information et notifications habituelles, sans les contrôles « gérer le groupe » ni « groupe actif ») ; un test de frontières vérifie que seule `subcontractors` les appelle.
- Les gestes à la main refusent un sous-traitant : liste des comptes proposés (`active_accounts`), `create_group`, `add_members`, `remove_member` (message clair) ; la page des membres le marque « Sous-traitant · Entreprise », sans bouton « Retirer ».
- Historique : un sous-traitant lit messages, fichiers et lignes d'information depuis la date d'ajout de son appartenance (`latest`, relève, plus anciens, aperçu de la liste des groupes, fichiers et vignettes) ; un retrait efface l'appartenance, un rajout repart de la nouvelle date ; les employés gardent toute la conversation (FR-002b du lot des groupes).
- Fin annoncée : le récepteur de `end_announced` publie, au nom du sous-traitant, un message dans le groupe du chantier s'il en est membre et que le groupe est actif : « Fin annoncée pour l'étape « libellé » : le JJ.MM.AAAA. » suivi de la remarque ; les membres sont prévenus comme pour tout message.

### Planning (R8, FR-029)

- `office_week` (semaine et tableau de bord) : après les lignes des employés, une ligne par sous-traitant qui a une étape dans la semaine (comptes lus avec leur entreprise), triées par nom ; le nom de l'entreprise sous le nom ; barres des étapes comme pour les techniciens.
- `agenda.month` et `agenda.day` : les sous-traitants y figurent déjà par leurs étapes ; ils passent après les employés, avec leur entreprise.
- Tableau de bord : la carte du planning défile dans sa carte si les lignes dépassent (D-138, D-207) ; le parcours E2E du tableau de bord ajoute un sous-traitant.

### Accueil, menus et profil du sous-traitant (R9, FR-016, FR-017, FR-030)

- `subcontractors:home` : l'accueil du technicien (s1-07) pour ses seules étapes. Salutation ; chiffres « Chantier » et « Pas terminées » (« Interventions » et « Heures du jour » ôtés : forme des données, ni intervention ni heures pour un sous-traitant) ; onglets « Aujourd'hui » et « À venir » et, sous « Aujourd'hui », « Pas encore terminées » pour ses étapes en retard (D-272), avec « Étape en retard : annoncez sa fin sur la fiche du chantier, ou prévenez le bureau. » (il ne termine aucune étape) ; mêmes cartes (`interventions/field/_site_card.html` : chantier, étape, dates, adresse, état, lien vers la fiche avec l'ancre de l'étape) et même répartition (jours ouverts, D-271) que chez le technicien, lues par `planning.site_lists(user, today)`, fonction nouvelle qui ne garde de `worker_lists` que les étapes (`_with_sites` ; aucune lecture des interventions) ; « Accès rapide » : « Chantiers » et « Groupes de discussion » (pastille des non-lus) ; message d'absence s'il n'a aucune étape ; la même page au grand écran.
- `base.html` : menu ☰ « Accueil », « Chantiers », « Groupes de discussion » ; onglets du bas « Accueil », « Chantiers », « Groupes », « Profil » ; aucune recherche. Profil : entreprise et fin d'accès, sans « Mes congés ».
- Bureau : rubrique « Chantiers » à deux onglets (`TABS["chantiers"]` : « Chantiers », « Sous-traitants »), affichés sur la liste des chantiers et les pages des sous-traitants.

### Écrans (maquettes s1-07, s1-08, s1-10, s1-16)

- Téléphone : accueil comme s1-07 (mêmes en-tête, onglets, cartes et accès rapide que l'accueil du technicien) ; fiche du chantier inchangée (s1-08, s1-10) avec la ligne « Fin annoncée » et le bouton « Annoncer la fin » ; formulaire de l'annonce comme les formulaires du terrain (cibles de 44 px).
- Bureau : liste des sous-traitants et fiche d'une entreprise au style des listes de s1-16 (barre : onglets, recherche, bouton « Ajouter un sous-traitant » ; rangées de 53 px) ; formulaires et fiches en cartes, comme les autres fiches du bureau.
- Planches côte à côte dans `.local/recette-look/planches-f11` (kit sur le port 8803).

### Journal

`subcontractor.create`, `subcontractor.update` (champs changés, sans valeur sensible), `subcontractor.end_access`, `subcontractor.password_reset`, `account.2fa_reset` (événement existant de `two_factor.reset`, lot T2), `company.create`, `company.update`, `worksite.step_announce` ; lignes d'information des groupes (F10) pour la création et les membres.

## Tranches d'implémentation

1. **Comptes** : rôle, entreprise, colonnes et contraintes, migration `accounts.0003` ; `apps/core/normalize.py` (règle des noms déplacée) ; `allows`, politique `worksite`, `access_open`, `with_open_access`, `staff()`, `set_provisional_password`, `Company.objects.for_name` et `update_from` ; connexion (403, `access_ended`), connexion en attente et session refusées après la fin ; double authentification immédiate ; formulaires et pages des comptes sans le rôle ; « Employés », « Congés », recherche et fiches du personnel sans sous-traitant ; signal des employés ; tests.
2. **Application `subcontractors` et liste fermée** : application, intergiciel (liste fermée, 404 changé en 403), `OPEN_TO_SUBCONTRACTORS`, redirection de l'accueil, balayage de toutes les routes et d'adresses inconnues (403) ; frontières (`FORBIDDEN`, noms de routes) ; inventaire des politiques.
3. **Pages du bureau** : liste, ajout, fiche, modification, fin d'accès, réinitialisations ; onglets de la rubrique « Chantiers » ; entreprises dans le Répertoire (fiche, modification, groupe de recherche) ; tests.
4. **Chantiers** : visibilité par les équipes d'étapes, fichiers en politique `worksite`, choix des étapes, pas de « Terminer », encadrés refusés par défaut, `step_people`, responsable et équipe par défaut sans sous-traitant, fin annoncée (migration `worksites.0002`, route, affichage, signaux, tableau et garde de `team_changed`) ; tests.
5. **Groupe du chantier** : services liés des groupes, refus des gestes à la main, lien et réconciliation, historique depuis l'arrivée, message de la fin annoncée ; tests (création, ajout, retrait, annulation, groupe archivé, nom de 120 caractères, nom pris, concurrence, rajout).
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
├── models.py            # Role.SOUS_TRAITANT, Company (for_name, update_from), company, access_ends_on, phone, contraintes, staff(), set_provisional_password
├── migrations/0003_subcontractors.py
├── forms.py             # LoginForm.confirm_login_allowed (fin d'accès), rôles des comptes
├── two_factor.py        # REQUIRED_ROLES, GRACE_BY_ROLE, password_step, _valid_pending
├── middleware.py        # SessionPolicyMiddleware : fin d'accès
└── views_manage.py      # sans les sous-traitants (staff()), set_provisional_password
apps/core/
├── normalize.py         # text, name_key (déplacés du Répertoire)
├── policies.py          # politique « worksite »
├── sections.py          # TABS["chantiers"], EXACT, PREFIXES
└── templates/base.html  # menu et onglets du sous-traitant
apps/directory/
├── normalize.py         # importe text et name_key du socle
├── history.py           # registre des blocs de la fiche d'une entreprise (register_company, company_blocks)
├── views.py, urls.py    # fiche et modification d'une entreprise, groupe « Entreprises »
└── templates/directory/ # company.html, company_form.html, index.html
apps/worksites/
├── models.py            # Step.announced_*
├── migrations/0003_step_announced_end.py
├── signals.py           # team_changed, end_announced
├── access.py            # sous-traitant : ses chantiers par les équipes d'étapes
├── boxes.py             # encadrés refusés par défaut au sous-traitant
├── services.py          # signaux ; announce_end
├── forms.py             # step_people ; responsable sans sous-traitant ; étapes proposées ; AnnounceForm
├── views.py, views_files.py, urls.py   # step_announce ; politique « worksite »
└── templates/worksites/ # _step.html (fin annoncée, gestes), announce.html
apps/chat/
├── forms.py             # active_accounts sans sous-traitants
├── services.py          # refus ; linked_create, linked_add, linked_remove ; historique depuis l'arrivée
├── views_conversation.py, display.py   # plus anciens, fichiers, aperçu : depuis l'arrivée
└── templates/chat/      # membres : marque « Sous-traitant »
apps/interventions/
├── planning.py          # office_week : lignes des sous-traitants ; site_lists (étapes de l'accueil du sous-traitant)
├── agenda.py            # mois et jour : ordre et entreprise
└── templates/interventions/planning/   # nom de l'entreprise
apps/notifications/
└── services.py          # destinataires dont l'accès court ; purge des appareils
apps/documents/
├── boxes.py, access.py  # rien pour un sous-traitant
apps/staff/
├── search.py, views.py  # comptes du personnel (staff())
└── signals.py           # pas de fiche d'employé
apps/subcontractors/     # NOUVELLE
├── apps.py              # récepteurs des signaux ; purge_expired ; inscription du bloc de la fiche d'une entreprise
├── boxes.py             # bloc « Sous-traitants » de la fiche d'une entreprise (registre du Répertoire)
├── models.py            # WorksiteGroup
├── migrations/0001_initial.py
├── scope.py             # OPEN_TO_SUBCONTRACTORS, SubcontractorScopeMiddleware (liste fermée, 404 → 403)
├── services.py          # créer, modifier, mettre fin, réinitialiser
├── groups.py            # réconciliation du groupe du chantier ; message de la fin annoncée
├── forms.py, views.py, urls.py
└── templates/subcontractors/   # list, form, detail, home, password, _company_block
config/settings.py       # INSTALLED_APPS, MIDDLEWARE
config/urls.py           # chantiers/sous-traitants/, sous-traitant/
tests/subcontractors/    # NOUVEAU : regression_contract, models, companies, policies, staff_pages, access_end, two_factor, scope, office, office_gestures, directory_companies, worksites, worksite_objects, boxes, pickers, gestures, announce, signals, chat_linked, groups, history, chat_scope, planning, home, notifications, depth, trapped
tests/core/test_normalize.py   # NOUVEAU : règle des noms dans le socle (tests/directory/test_normalize.py inchangé)
tests/e2e/test_subcontractors.py
```

**Structure Decision**: monolithe Django existant ; une application de plus en haut des couches ; aucune autre structure.

## Rollout

- Migrations `accounts.0003`, `worksites.0002`, `subcontractors.0001` : additives et compatibles avec la version en service (D-071) — la version en service n'écrit jamais le nouveau rôle et ignore les colonnes facultatives ; vérifiées par `tests/test_migration_safety.py` et la répétition du déploiement. Si F6 publie avant nous une migration `worksites.0002`, la nôtre est régénérée (`makemigrations`, jamais renommée à la main).
- Fusion et mise en ligne automatiques (D-078) ; aucune intervention sur le serveur : la tâche de nuit des appareils passe par la tâche `purge_expired` existante ; aucune note de relais prévue.
- Retour arrière vers une version d'avant F11 : tables et colonnes restent (aucune donnée perdue) ; mais l'ancienne version ne connaît ni la fin d'accès ni la liste fermée : un sous-traitant pourrait s'y connecter (il n'y verrait que ses groupes). Le runbook demande donc, juste après un tel retour (premier geste), de désactiver les comptes des sous-traitants depuis « Employés » (la Direction : l'ancienne version y montre tous les comptes), fiche du compte, « Désactiver », jusqu'au retour de F11 ; d'ici là, l'ancienne version accepterait leur seul mot de passe, sans second facteur.

## Complexity Tracking

| Choix | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Application `subcontractors` au-dessus de toutes | Relier chantiers, groupes et notifications sans casser les frontières (les chantiers et les groupes ne s'importent pas) | Tout dans `accounts` ou `worksites` : imports interdits, ou noms de routes d'apps du dessus |
| Liste fermée par noms de routes | Le critère « 403 sur toute adresse hors de ses chantiers » doit tenir pour les pages des lots futurs | Contrôle page par page : une page oubliée suffit à ouvrir une brèche |
| Signal des chantiers vers la réconciliation | Le groupe suit les étapes, avec la personne qui agit, dans la même transaction | Tâche périodique : groupe en retard, retrait différé (cloisonnement) |
| Services « liés » dans les groupes | La réconciliation doit pouvoir retirer d'un groupe archivé ou non géré par la personne | Réutiliser `add_members` / `remove_member` : refus « groupe archivé » et « vous ne gérez pas ce groupe » |

## Revue technique GStack (plan-eng-review, 19.12.2026)

Cible fixe : `specs/018-sous-traitants/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`, `quickstart.md`), nommée dans l'appel de la revue ; branche `f11-sous-traitants` au commit `a89df86` (partie d'`origin/main` à `f5b0959`). `origin/main` est depuis à `52d7761` (PR 51, lot T4) : `apps/accounts/two_factor.py` y gagne des fonctions après la ligne 731 et `seed_demo.py` change, sans effet sur les lignes citées ici. Fichier de rapport : ce plan. Les constats citent les lignes du plan relu (`a89df86`) ; le corps ci-dessus porte les amendements (« Amendements de la revue »).

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : recherche par l'hôte (extraits de résultats, pages non ouvertes), contenu traité comme non fiable.
- Design doc : aucun (`No design doc found`), aucun plan CEO. **D1** (sélecteur, préférence automatique) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : la spécification clarifiée tient lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours.
- Leçons antérieures : **Prior learning applied: migration-number-taken-by-sibling-branch (confidence 9/10, from 2026-12-19)** : `origin/main` a `accounts` 0001-0002, `worksites` 0001 et `chat` 0001 ; aucune branche sœur n'a de migration des comptes ni des groupes ; F6 peut prendre `worksites.0002` : la nôtre se régénère alors (Rollout). **Prior learning applied: plan-reality-number-receipts (confidence 8/10, from 2026-12-18)** : chaque nombre de la ligne `numbers` a son propre `path:line`. **Prior learning applied: quick-links-no-dedupe (confidence 9/10, from 2026-12-19)** : `quick_links` garde toute tuile que le compte peut ouvrir (`apps/core/sections.py:188`) ; un sous-traitant dont l'accès court passe toute politique « authenticated » : son accueil garde sa liste explicite de deux tuiles, et un test parcourt les liens de ses pages (Tests).
- Historique des chemins touchés (`git log`) : 59 commits, aucun retour arrière ; derniers : F8 (`9cf3a0b`, `54e00cd`), T4 (`6b1a7ba`), look E (`288fb76`).
- Chevauchement : F6 (session F4 : `core/sections.py`, `interventions/agenda.py`, services des notifications, profil, chantiers) ; F9 (session t2 : `worksites/boxes.py`, vues et fiche des chantiers, `stock.0001`, `notifications.0006`) ; T4 fusionné (PR 51). Aucune branche distante ne porte de code des sous-traitants.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Rôles et politiques d'accès | `User.allows`, `POLICIES`, `access_policy` | `apps/accounts/models.py:65`, `apps/core/policies.py:19`, `apps/core/policies.py:22` |
| Chantiers visibles, gestes d'étape, retrait par l'auteur | `worksites_visible_to`, `can_act_on_step`, `can_remove` | `apps/worksites/access.py:20`, `apps/worksites/access.py:37`, `apps/worksites/access.py:51` |
| Chantier d'une adresse (404 hors des siens) | `visible_worksite` | `apps/worksites/views.py:40` |
| Documents d'un chantier montrés à l'équipe, sans prix | `field_documents` | `apps/worksites/access.py:59` |
| Verrou de la ligne du chantier dans chaque service | `_locked`, `_locked_step` | `apps/worksites/services.py:67`, `apps/worksites/services.py:261` |
| Encadrés de la fiche d'un chantier | `boxes.register`, `boxes` | `apps/worksites/boxes.py:18`, `apps/worksites/boxes.py:25` |
| Étapes au planning | `spans` du fournisseur des chantiers | `apps/worksites/provider.py:105` |
| Mot de passe provisoire, sessions fermées | `account_password_reset` | `apps/accounts/views_manage.py:149`, `apps/accounts/views_manage.py:155` |
| Double authentification : étape du mot de passe, date limite, réinitialisation | `password_step`, `_ensure_deadline`, `reset` | `apps/accounts/two_factor.py:263`, `apps/accounts/two_factor.py:283`, `apps/accounts/two_factor.py:737` |
| Politique de session (rappel, restriction), pages permises avant l'activation | `session_policy`, `TWO_FACTOR_ALLOWED_VIEWS` | `apps/accounts/two_factor.py:444`, `apps/accounts/middleware.py:17` |
| Intergiciels des comptes | `SessionPolicyMiddleware`, `TwoFactorPolicyMiddleware` | `apps/accounts/middleware.py:54`, `apps/accounts/middleware.py:99` |
| Appartenance aux groupes (404 absent, 403 non membre) | `membership_of`, `membership_or_403` | `apps/chat/access.py:26`, `apps/chat/access.py:32` |
| Services des groupes (création, membres, lignes d'information) | `create_group`, `add_members`, `remove_member` | `apps/chat/services.py:256`, `apps/chat/services.py:295`, `apps/chat/services.py:309` |
| Lecture de la conversation | `latest`, relève après un identifiant | `apps/chat/services.py:88`, `apps/chat/services.py:109` |
| Normalisation des noms | `text`, `name_key` | `apps/directory/normalize.py:58`, `apps/directory/normalize.py:67` |
| Journal | `core.audit.record` | `apps/core/audit.py:10` |
| Contrôle des migrations | `migration_problems` | `apps/core/migration_safety.py:83` |
| Tâche de nuit de chaque application | `purge_expired` | `apps/core/management/commands/purge_expired.py:33` |
| Notifications envoyées après la validation | `transaction.on_commit` | `apps/notifications/services.py:110`, `apps/notifications/services.py:163` |
| Onglets des rubriques | `TABS` | `apps/core/sections.py:57` |
| Page 403 du site | gabarit `403.html` | `apps/core/templates/403.html:1` |

**Prémisses** (chacune lue dans le code le 19.12.2026 ; aucune non vérifiée) :

| # | Prémisse | Preuve | Verdict |
|---|---|---|---|
| P1 | Une transaction par requête | `config/settings.py:155` | vrai |
| P2 | Ordre : politique de session, connexion requise, mot de passe provisoire, double authentification | `config/settings.py:113`, `config/settings.py:114`, `config/settings.py:115`, `config/settings.py:117` | vrai |
| P3 | `process_view` ne voit que les adresses résolues : la résolution précède les intergiciels de vue ; une adresse inconnue répond 404 avant eux | `django/core/handlers/base.py:181`, `django/core/handlers/base.py:184` (Django 5.2.20, lu dans le conteneur du kit) | vrai (→ architecture n° 1) |
| P4 | `allows` : compte inactif refusé partout ; « office », « field », « office_or_field » | `apps/accounts/models.py:65`, `apps/accounts/models.py:75` | vrai |
| P5 | `worksites_visible_to` : bureau tout ; terrain : responsable, équipe par défaut ou équipe d'une étape non retirée, chantiers non annulés | `apps/worksites/access.py:20`, `apps/worksites/access.py:28` | vrai (→ architecture n° 2) |
| P6 | `can_act_on_step` est faux hors du terrain | `apps/worksites/access.py:44` | vrai |
| P7 | `field_documents` : montrés à l'équipe et sans prix pour tout compte hors du bureau | `apps/worksites/access.py:59` | vrai |
| P8 | Les trois fichiers des chantiers sont en `office_or_field` | `apps/worksites/views_files.py:27` | vrai |
| P9 | `field_workers` remplit aussi l'équipe par défaut, pas seulement l'équipe d'une étape | `apps/worksites/forms.py:119`, `apps/worksites/forms.py:210` | vrai (→ architecture n° 2) |
| P10 | Le choix du responsable propose tous les comptes actifs | `apps/worksites/forms.py:117`, `apps/worksites/forms.py:118` | vrai (→ architecture n° 2) |
| P11 | Les services des chantiers verrouillent la ligne du chantier avant d'agir | `apps/worksites/services.py:67`, `apps/worksites/services.py:197`, `apps/worksites/services.py:270` | vrai (→ qualité n° 5) |
| P12 | Les encadrés de la fiche sont tous rendus, sans filtre par rôle | `apps/worksites/boxes.py:25` | vrai (→ architecture n° 4) |
| P13 | Double authentification exigée de la Direction et du Bureau, délai de 7 jours | `apps/accounts/two_factor.py:64`, `apps/accounts/two_factor.py:66` | vrai |
| P14 | `password_step` refuse un compte exigé dont la date limite est passée | `apps/accounts/two_factor.py:263` | vrai |
| P15 | La date limite vaut maintenant plus le délai, posée une seule fois | `apps/accounts/two_factor.py:290` | vrai |
| P16 | Appareil reconnu 30 jours | `apps/accounts/two_factor.py:69` | vrai |
| P17 | Mot de passe faux et compte inactif ont le même message | `apps/accounts/forms.py:16` | vrai |
| P18 | Un formulaire de connexion refusé répond 200 (429 si limité), jamais 403 | `apps/accounts/views.py:47` | vrai (→ qualité n° 1) |
| P19 | Un refus de `password_step` répond 403 | `apps/accounts/views.py:37` | vrai |
| P20 | « Comptes » mène à « Employés » (D-180) | `apps/accounts/views_manage.py:31` | vrai (→ architecture n° 3) |
| P21 | « Employés » liste tous les comptes (les actifs pour le Bureau), recherche globale comprise | `apps/staff/search.py:20` | vrai (→ architecture n° 3) |
| P22 | Une fiche d'employé vide est montrée si elle manque | `apps/staff/employees.py:21` | vrai |
| P23 | « Congés » lit tous les comptes actifs | `apps/staff/views.py:397` | vrai (→ architecture n° 3) |
| P24 | La fiche d'employé et la fiche de compte s'ouvrent pour tout identifiant | `apps/staff/views.py:77`, `apps/accounts/views_manage.py:24` | vrai (→ architecture n° 3) |
| P25 | Le signal des employés crée une fiche à chaque compte | `apps/staff/signals.py:15` | vrai |
| P26 | Noms des groupes : 60 caractères, uniques sans tenir compte de la casse ; noms des chantiers : 120 | `apps/chat/models.py:15`, `apps/chat/models.py:53`, `apps/worksites/models.py:19` | vrai (→ qualité n° 3) |
| P27 | Un nouveau membre voit toute la conversation d'avant son arrivée | `specs/012-groupes-discussion/spec.md:142` | vrai (→ architecture n° 5) |
| P28 | L'appartenance garde sa date d'ajout | `apps/chat/models.py:95` | vrai |
| P29 | L'agenda (mois, jour) prend les intervenants des étapes par leurs étapes | `apps/interventions/agenda.py:245`, `apps/interventions/agenda.py:359` | vrai |
| P30 | La semaine du bureau n'a de lignes que pour les techniciens actifs | `apps/interventions/planning.py:428` | vrai |
| P31 | Une couleur est attribuée à tout intervenant montré | `apps/interventions/colors.py:31` | vrai |
| P32 | `accounts` n'importe pas `directory` (frontières) | `tests/test_boundaries.py:50` | vrai (→ Step 0 n° 1) |
| P33 | Le socle compare déjà trois normalisations par un test | `apps/core/search.py:10` | vrai (→ Step 0 n° 1) |
| P34 | Contrainte ajoutée admise ; champ modifié sans rétrécissement admis | `apps/core/migration_safety.py:104`, `apps/core/migration_safety.py:111` | vrai |
| P35 | Rôle : 20 caractères au plus | `apps/accounts/models.py:29` | vrai |
| P36 | `purge_expired` appelle la purge de chaque application | `apps/core/management/commands/purge_expired.py:33` | vrai |
| P37 | L'inventaire fixe la liste des routes `office_or_field` | `tests/test_access_inventory.py:82` | vrai (→ Tests) |
| P38 | `chat:away` signale une page cachée (présence), ce n'est pas « quitter le groupe » | `apps/chat/views_conversation.py:198` | vrai |
| P39 | `home`, `site_logo` et les routes des notifications de la liste ouverte existent sous ces noms | `config/urls.py:15`, `apps/notifications/urls.py:12`, `apps/notifications/urls.py:20` | vrai |
| P40 | Aucune migration des comptes ni des groupes sur `origin/main` après 0002 et 0001 | `apps/accounts/migrations/0002_two_factor.py:1` | vrai |

**Changements minimaux** : tout le contenu vient du backlog (`docs/plans/backlog.md:316`, critères `docs/plans/backlog.md:317`) et de la consigne du lot ; aucune coupe de fonctionnalité. La revue ajoute des refus et des exclusions (architecture), pas de fonctionnalité.

**Complexité** : environ 70 fichiers touchés, tests et documents compris [estimated], et 8 classes nouvelles [estimated] (`Company`, `WorksiteGroup`, `SubcontractorsConfig`, `SubcontractorScopeMiddleware`, trois formulaires, les deux signaux comptés comme un module) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (Aside absent ; hôte ; extraits de résultats consultés le 19.12.2026, pages non ouvertes) :
- Intergiciels de Django : `process_view` est appelé juste avant la vue, donc après la résolution de l'adresse ; une adresse inconnue n'y passe jamais **[Layer 1]** : architecture n° 1 (R4).
- Signaux : les récepteurs s'exécutent tout de suite, dans la transaction de l'émetteur ; les effets extérieurs passent par `transaction.on_commit` **[Layer 1]** : la réconciliation dans la transaction du service (tout ou rien), notifications déjà différées (`apps/notifications/services.py:110`).
- Second facteur : activation exigée dès la première connexion pour un compte à risque, sans délai de grâce ; après une réinitialisation par l'administrateur, nouvelle activation **[Layer 1]** : D-307 (restriction immédiate plutôt que refus).
- Sources (extraits) : docs.djangoproject.com/en/5.2/topics/http/middleware/, code.djangoproject.com/ticket/30835, github.com/aaugustin/django-transaction-signals, owasp.org/www-project-application-security-verification-standard/, cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html.

**TODOS** : pas de `TODOS.md` ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image), aucune unité ni commande sur le serveur.

**Reality rows** :

REALITY: premise-table pass 40 premises with receipts, unverified=0 config/settings.py:155
REALITY: already-done pass no subcontractor role, subcontractors app or F11 code on origin/main (fetched 2026-12-19 at 52d7761) nor on any remote branch; commits since the ask date on the touched paths are F8, T4, look E and maintenance only apps/accounts/models.py:6
REALITY: surface-check pass /sous-traitant/, /chantiers/sous-traitants/ and the step announce path are free; every allowlisted route name exists (accounts, chat, notifications, home, site_logo); password_step, reset, session_policy, worksites_visible_to, field_documents, membership_or_403 and boxes have the planned signatures config/urls.py:15
REALITY: binding-decisions pass D-071 compatible migrations docs/project/decisions.md:75; D-078 automatic rollout docs/project/decisions.md:82; D-108 subcontractor role docs/project/decisions.md:123; D-138 and D-207 one-screen office dashboard docs/project/decisions.md:163, docs/project/decisions.md:181; D-144 menu of the mockup docs/project/decisions.md:168; D-162 grace for office accounts docs/project/decisions.md:216; D-180 Employés replaces Comptes docs/project/decisions.md:248; D-300 to D-309 proposed, gstack-decision-search empty docs/project/decisions.md:368
REALITY: numbers pass 11 new routes [estimated] specs/018-sous-traitants/plan.md:29; 2 new tables [estimated] specs/018-sous-traitants/data-model.md:5; 7 new columns [estimated] specs/018-sous-traitants/data-model.md:24; 3 migrations [estimated] specs/018-sous-traitants/data-model.md:104; 366 days access [estimated] specs/018-sous-traitants/plan.md:69; 366 days announce [estimated] specs/018-sous-traitants/plan.md:93; 7 days grace [measured: code] apps/accounts/two_factor.py:66; 30 days trusted device [measured: code] apps/accounts/two_factor.py:69; 30 days session [measured: code] apps/accounts/middleware.py:15; 60 characters group name [measured: code] apps/chat/models.py:15; 120 characters worksite name [measured: code] apps/worksites/models.py:19; 20 characters role [measured: code] apps/accounts/models.py:29; 120 characters company name [estimated] specs/018-sous-traitants/plan.md:58; 1000 characters remarks [estimated] specs/018-sous-traitants/contracts/routes.md:57; 200 characters announce note [estimated] specs/018-sous-traitants/contracts/routes.md:58; 50 per page [estimated] specs/018-sous-traitants/contracts/routes.md:8; 53 px rows [measured: mockup] specs/018-sous-traitants/plan.md:119; 44 px targets [measured: spec] specs/018-sous-traitants/spec.md:261; 320 px [measured: spec] specs/018-sous-traitants/spec.md:261; 70 files [estimated] specs/018-sous-traitants/plan.md:161; 8 classes [estimated] specs/018-sous-traitants/plan.md:199
REALITY: deferred-asks pass backlog F11 fully planned; the client questions (group per subcontractor, who manages them, longest access, step finished by the subcontractor, other companies' steps) stay in the spec specs/018-sous-traitants/spec.md:289
REALITY: pr-count pass no ship-policy file; one F11 PR, after main is merged into the branch (F6 and F9 touch worksites and field screens) specs/018-sous-traitants/plan.md:138

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Aucune coupe de fonctionnalité proposée (voir « Changements minimaux »).
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement — `apps/accounts/manage.py`, nouveau module pour la seule fonction `set_provisional_password`, et la règle des noms « reprise » dans le socle pour les comptes pendant que `directory/normalize.py` garde la sienne (deux règles à tenir égales) ; B) Smaller arrangement (recommended) — `set_provisional_password` devient une méthode du compte (`apps/accounts/models.py`), sans module nouveau ; `text` et `name_key` déménagent dans `apps/core/normalize.py`, importés par `directory` (qui garde `tokens` et le reste) et par `accounts` : une seule règle. Pending remedies not decided here: R2 à R8. Décision automatique → **B** (un module de moins, une règle au lieu de deux).

**Scope record** : feature answers: none (aucune coupe) ; structure: B + D2 (auto-decided) ; accepted scope: US1 à US8, FR-001 à FR-030 (FR-013, FR-018, FR-019, FR-020 et FR-026 précisés par R2 à R6) ; pending remedies: none (R2 à R8 décidés ci-dessous).

**C. Constats du Step 0** :

1. [INFORMATIONAL] (confidence: 7/10) `specs/018-sous-traitants/plan.md:15`, `:58` et `:168` (a89df86) — la règle des noms serait recopiée dans le socle alors que `directory/normalize.py` garde la sienne (drapeau « deux façons » ; `apps/core/search.py:10` compare déjà trois normalisations) ; `accounts/manage.py` n'aurait qu'une fonction (drapeau « module peu profond ») → R1 (D2, B).

Dispositions : 1 accepté (R1, D2, B). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** :

- Refus du sous-traitant. (A, plan relu) liste fermée par noms de routes dans `process_view`, plus un contrôle de l'objet de chaque route avant la vue (chantier, photo, observation, document, étape, groupe, message, fichier, notification, appareil) ; (B, retenue, R4) la même liste fermée, et l'intergiciel change toute réponse 404 faite à un sous-traitant en page 403 : adresse inconnue, objet absent ou étranger ; chaque vue garde sa règle de l'objet, la seule. Profondeur : B cache la règle « rien révélé » derrière un seul point et ne recopie aucune règle d'objet ; A écrit chaque règle deux fois (intergiciel et vue) et laisse passer en 404 toute adresse inconnue. (C, écartée) contrôles page par page sans liste fermée : une page d'un lot futur serait ouverte.
- Tenue du groupe du chantier. (A, retenue, R6 de la recherche) signal des services des chantiers et réconciliation idempotente dans la même transaction ; (B, écartée) tâche périodique : groupe en retard et retrait différé (cloisonnement).
- Entreprise. (A, retenue, R1 de la recherche) table dans `accounts` (clé étrangère et contrainte simples), montrée par le Répertoire ; (B, écartée) table du Répertoire : les comptes ne peuvent pas la référencer (`tests/test_boundaries.py:50`).

**Drapeaux** :
- (2) fuite d'information : le choix partagé `field_workers` nourrit aussi l'équipe par défaut, et le choix du responsable propose tous les comptes → R2 ; registre des encadrés ouvert par défaut → R3.
- (5) propriété partagée : les comptes du personnel listés par `staff` à partir de tous les comptes → R6 ; entreprises écrites par deux applications → R7.
- (6) deux façons et (8) liste tenue à la main : règles des objets dans l'intergiciel et dans les vues → R4 ; liste des services qui envoient `team_changed` → qualité n° 2.
- (1) module peu profond et (6) deux façons : `accounts/manage.py`, règle des noms recopiée → R1.
- (4) méthode de passage : un service des chantiers ajouté plus tard sans `team_changed` → qualité n° 2 (test de garde).
- (7) internes importables : `linked_create`, `linked_add`, `linked_remove` réservés à `subcontractors` par un test de frontières (déjà au plan, ligne 100) ; (3) découpage dans le temps : aucun (le groupe prend les employés à sa création, puis ils se gèrent à la main : FR-027).

**Constats** :

1. [CRITICAL] (confidence: 9/10) `specs/018-sous-traitants/plan.md:82` et `:84` (a89df86) contre `django/core/handlers/base.py:181` et `:184` (Django 5.2.20) — `process_view` ne voit que les adresses résolues : une adresse inconnue (`/xyz/`, `/chantiers/abc/`) répond 404 au sous-traitant, alors que FR-019 (`specs/018-sous-traitants/spec.md:223`) et SC-001 (`:256`) exigent 403 pour « toute adresse » ; et le contrôle de l'objet avant la vue recopie dans l'intergiciel la règle de chaque vue (dix sortes d'objets), deux règles à tenir d'accord, alors que les vues répondent déjà 404 (`apps/worksites/views.py:40`) ou 403 (`apps/chat/access.py:32`) → R4.
2. [CRITICAL] (confidence: 9/10) `specs/018-sous-traitants/plan.md:92` (a89df86) contre `apps/worksites/forms.py:117`, `:118`, `:119` et `apps/worksites/access.py:28` — élargir `field_workers` aux sous-traitants les propose aussi dans l'équipe par défaut, et le choix du responsable propose déjà tous les comptes actifs ; or `worksites_visible_to` donne le chantier au responsable et à l'équipe par défaut : un sous-traitant choisi là verrait un chantier sans étape à lui (contre FR-013, TM-070) et, à la création du groupe, entrerait dans un groupe → R2.
3. [CRITICAL] (confidence: 8/10) `specs/018-sous-traitants/plan.md:60` (a89df86) contre `apps/accounts/views_manage.py:31`, `apps/staff/search.py:20`, `apps/staff/views.py:102`, `:397` et `:77` — la liste des comptes mène à « Employés » (D-180), qui liste tous les comptes avec une fiche vide s'il en manque (`apps/staff/employees.py:21`) ; « Congés » lit tous les comptes actifs ; la fiche d'employé s'ouvre pour tout identifiant : chaque sous-traitant paraîtrait comme employé (liste, présence, congés, groupe « Employés » de la recherche globale) ; ne pas créer sa fiche d'employé ne suffit pas → R6.
4. [INFORMATIONAL] (confidence: 8/10) `specs/018-sous-traitants/plan.md:89` (a89df86) contre `apps/worksites/boxes.py:25` — le registre rend chaque encadré à tout compte qui voit la fiche ; masquer celui des documents de l'immeuble ne masque pas les encadrés des autres lots (F9 inscrit un encadré du stock qui montre des noms d'employés et des sorties du dépôt) ni ceux à venir → R3.
5. [INFORMATIONAL] (confidence: 8/10) `specs/018-sous-traitants/plan.md:98` et `spec.md:219` (a89df86) contre `specs/012-groupes-discussion/spec.md:142` — un nouveau membre voit toute la conversation : un sous-traitant ajouté (ou rajouté) lirait les messages et fichiers échangés avant lui entre employés et avec d'autres entreprises, prix discutés compris (TM-071) → R5 (porte à sens unique : ce qui a été lu ne se reprend pas).
6. [INFORMATIONAL] (confidence: 7/10) `specs/018-sous-traitants/plan.md:58`, `:61` et `:62` (a89df86) — l'entreprise est créée par l'ajout d'un sous-traitant (`subcontractors`) et modifiée par le Répertoire (`directory`) : deux écrivains de la même clé unique ; deux créations simultanées du même nom répondent 500 (`IntegrityError`) → R7.

Échec réaliste par chemin nouveau : connexion après la fin → 403 et message (qualité n° 1) ; session ouverte à minuit → fermée à la requête suivante ; POST forgé qui met un sous-traitant en responsable → refus du formulaire (R2) ; deux créations de la même entreprise → une ligne (R7) ; nom de groupe pris ou trop long → suffixe et coupe (qualité n° 3) ; erreur de la réconciliation → le changement d'étape est annulé avec elle (signal dans la transaction), visible au bureau, jamais un groupe faux en silence ; sous-traitant dont l'accès a pris fin → reste dans les équipes et le groupe, sans connexion ni notification (FR-026).

Dispositions : 1 accepté (R4, D5, B) ; 2 accepté (R2, D3, B) ; 3 accepté (R6, D7, B) ; 4 accepté (R3, D4, B) ; 5 accepté (R5, D6, B) ; 6 accepté (R7, D8, B).

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 8/10) `specs/018-sous-traitants/plan.md:67` (a89df86) contre `apps/accounts/views.py:47` — `confirm_login_allowed` passe par `form_invalid`, qui répond 200 (429 si limité), pas le 403 annoncé → amendement sans question : code d'erreur `access_ended` du formulaire, que `form_invalid` sert en 403 ; test.
2. [INFORMATIONAL] (confidence: 7/10) `specs/018-sous-traitants/plan.md:99` (a89df86) — cinq services doivent envoyer `team_changed` (`add_step`, `update_step` si l'équipe change, `remove_step`, `cancel`, `restore`) ; un oubli laisse un sous-traitant dans un groupe (cloisonnement) sans aucune erreur → exigence de test : un tableau (chaque service appelle le récepteur une fois, avec le chantier et la personne) et une garde qui liste les fonctions publiques de `worksites.services` : une fonction nouvelle fait échouer le test tant qu'elle n'est pas classée « envoie » ou « n'envoie pas ».
3. [INFORMATIONAL] (confidence: 8/10) `specs/018-sous-traitants/plan.md:99` (a89df86) contre `apps/worksites/models.py:19`, `apps/chat/models.py:15` et `:53` — un nom de chantier tient 120 caractères, un nom de groupe 60, unique sans casse → amendement : le nom du chantier est coupé pour que « numéro · nom (n) » tienne en 60 ; nom pris → suffixe suivant, essai dans un point de sauvegarde ; test avec un nom de 120 caractères et un nom pris.
4. [INFORMATIONAL] (confidence: 6/10) `specs/018-sous-traitants/plan.md:99` (a89df86) — à la création du groupe, le responsable et les équipes peuvent compter un compte désactivé → amendement : seuls les comptes actifs entrent.
5. [INFORMATIONAL] (confidence: 8/10) `specs/018-sous-traitants/plan.md:99` (a89df86) contre `apps/worksites/services.py:67`, `:197`, `:270` et `specs/018-sous-traitants/research.md:53` — « verrouille le lien » : c'est le verrou de la ligne du chantier, déjà pris par chaque service avant le signal, qui sérialise ; la réconciliation le reprend seulement quand elle est appelée hors d'un service → correction de fait, sans question.
6. [INFORMATIONAL] (confidence: 7/10) `specs/018-sous-traitants/plan.md:99` (a89df86) — « actifs » veut dire `is_active`, pas « accès en cours » : la fin d'accès ne change ni les équipes (FR-026) ni le groupe, qui reste stable quand l'accès est prolongé → précision, sans question.
7. [INFORMATIONAL] (confidence: 8/10) `specs/018-sous-traitants/plan.md:220` (a89df86) contre `apps/accounts/views_manage.py:31`, `:24`, `:118` et `apps/staff/search.py:20` — « depuis « Comptes » » : la liste des comptes est « Employés » depuis D-180 ; l'ancienne version y montre tous les comptes à la Direction et désactive tout identifiant ; jusque-là, l'ancienne version laisse entrer un sous-traitant avec son seul mot de passe (`REQUIRED_ROLES` sans son rôle) → correction de fait : désactivation depuis « Employés », fiche du compte, juste après le retour arrière, premier geste de la section du runbook.

Réutilisation : la règle des noms déménage dans `apps/core/normalize.py` (R1, une seule règle) ; `set_provisional_password` devient une méthode du compte, appelée par `account_password_reset` et par les services des sous-traitants (R1) ; `two_factor.reset`, `visible_worksite`, `field_documents`, `membership_or_403` et `record` servent tels quels ; les services liés des groupes partagent les fonctions internes d'`add_members` et `remove_member` (lignes d'information, notifications) sans leurs contrôles, sans copie.

Dispositions : 1, 3, 4 amendements ; 2 exigence de test ; 5 correction de fait ; 6 précision ; 7 correction de fait.

### 3. Tests

Cadre : pytest + pytest-django (PostgreSQL éphémère), horloge fixée pour la fin d'accès, Playwright avec axe pour les E2E (`tests/e2e/`), contrôle des migrations (`tests/test_migration_safety.py`), frontières (`tests/test_boundaries.py`), inventaire des routes (`tests/test_access_inventory.py`).

```
CODE PATHS                                                          USER FLOWS
[+] accounts.models (rôle, Company, contraintes)                    [+] Bureau : gérer un sous-traitant
  ├── [GAP] contrainte du sous-traitant : entreprise, fin d'accès,    ├── [GAP] [→E2E] (browser) ajout avec entreprise nouvelle, fiche
  │         jamais « terrain » ; autres comptes sans ces champs       ├── [GAP] clé du nom : « Sanitaire  Exemple » reprend l'existante
  ├── [GAP] access_open : dernier jour ouvert, lendemain fermé        ├── [GAP] mot de passe provisoire ; double authentification remise
  │         (23:59 et 00:00, heure de Genève)                         ├── [GAP] « Mettre fin à l'accès » : sessions fermées, appareils retirés
  └── [GAP] Company.for_name : deux créations simultanées → une ligne ├── [GAP] identifiant d'un employé → 404 sur les pages des sous-traitants
[+] accounts (connexion, session, double authentification)            └── [GAP] technicien → 403 sur chaque page du bureau
  ├── [GAP] mot de passe juste après la fin → 403 et message ;      [+] Sous-traitant : première connexion
  │         mot de passe faux → message habituel                      ├── [GAP] [→E2E] (browser) mot de passe provisoire → activation → accueil
  ├── [GAP] connexion en attente du code après la fin → refusée       ├── [GAP] avant l'activation : seules activation, mot de passe, déconnexion
  ├── [GAP] session ouverte à minuit → fermée (HTMX compris)          └── [GAP] fin d'accès : session fermée, message clair
  ├── [GAP] sans application : jamais refusé, restreint d'emblée    [+] Sous-traitant : ses chantiers
  └── [REGRESSION] bureau refusé après ses 7 jours (D-162)            ├── [GAP] [→E2E] (browser) accueil s1-07, fiche, photo, observation
[+] subcontractors.scope (liste fermée, 404 → 403)                    ├── [GAP] [→E2E] (browser) annonce de fin : ligne et message du groupe
  ├── [GAP] chaque route × GET, HEAD, POST : 403 hors de la liste     ├── [GAP] responsable ou équipe par défaut seulement → 403
  ├── [GAP] adresses inconnues, nombres mal formés, objets absents    ├── [GAP] photo, document, observation, étape d'ailleurs → 403
  │         et étrangers de chaque sorte → 403, rien révélé           ├── [GAP] document à prix ou réservé au bureau → 403, absent
  ├── [GAP] barre oblique manquante → redirection gardée              └── [GAP] chantier terminé ou facturé : ajout fermé
  ├── [GAP] `home` → son accueil                                    [+] Sous-traitant : groupe du chantier
  └── [REGRESSION] bureau et terrain : 404 inchangés                  ├── [GAP] [→E2E] (browser) messages et fichiers depuis son arrivée
[+] subcontractors (pages du bureau, services)                        ├── [GAP] rajouté : l'historique repart de sa nouvelle arrivée
  ├── [GAP] chaque geste au journal, sans secret                      └── [GAP] membres en lecture seule, aucun geste
  └── [GAP] fin d'accès à hier ; nouvelle date jusqu'à 366 jours    [+] Bureau : chantiers et planning
[+] subcontractors.groups (réconciliation)                            ├── [GAP] [→E2E] (browser) équipe d'étape « Nom Prénom — Entreprise »
  ├── [GAP] premier sous-traitant → groupe (responsable, équipes      ├── [GAP] responsable, équipe par défaut : aucun ; POST forgé refusé
  │         actives, sous-traitants) ; ajout, retrait, annulation,    ├── [GAP] [→E2E] (browser) semaine : ligne du sous-traitant, entreprise
  │         rétablissement ; groupe archivé                           └── [GAP] [→E2E] (browser) 320 px, pire cas fixe, axe, polices de la CI
  ├── [GAP] nom de 120 caractères → « numéro · nom (n) » ≤ 60 ;     [+] Défense en profondeur
  │         nom pris → suffixe suivant                                ├── [GAP] données piégées (prix, client, occupant, facturation) jamais rendues
  ├── [GAP] deux changements simultanés → un seul groupe              └── [GAP] chaque lien de ses pages mène à une route ouverte
  └── [GAP] erreur de la réconciliation → changement annulé
[+] worksites (visibilité, signaux, annonce, encadrés, choix)
  ├── [GAP] branche du sous-traitant : équipes d'étapes non retirées
  ├── [GAP] team_changed : un appel par service ; garde des fonctions
  ├── [GAP] annonce : son étape non terminée, chantier ouvert ; tout ou rien
  ├── [GAP] encadrés refusés par défaut au sous-traitant (faux encadré)
  └── [REGRESSION] technicien : visibilité, encadrés, fichiers inchangés
[+] chat (services liés, refus, historique)
  ├── [GAP] linked_* appelés par `subcontractors` seulement
  ├── [GAP] gestes à la main refusent un sous-traitant
  ├── [GAP] latest, relève, plus anciens, aperçu, fichiers : depuis l'ajout
  └── [REGRESSION] employé : toute la conversation (FR-002b du lot 012)
[+] staff et accounts (comptes du personnel)
  ├── [GAP] « Employés », « Congés », groupe « Employés » : aucun sous-traitant
  ├── [GAP] fiche d'employé et fiche de compte d'un sous-traitant → 404
  └── [REGRESSION] employés : mêmes résultats
[+] interventions.planning (semaine, mois, jour)
  ├── [GAP] une ligne par sous-traitant qui a une étape dans la semaine
  └── [REGRESSION] lignes des techniciens inchangées
[+] notifications
  └── [GAP] accès terminé : rien créé ; appareils retirés la nuit
[+] migrations
  └── [GAP] accounts.0003, worksites.0002, subcontractors.0001 sûres ; makemigrations --check
```

Manques : 56 `[GAP]` et 7 `[REGRESSION]` (63). E2E (`[→E2E]`) : gestion par le bureau, première connexion, accueil et fiche au téléphone, annonce, groupe, équipe d'une étape, semaine du planning, 320 px ; le reste en intégration sur PostgreSQL, concurrence en vraies transactions.

1. [CRITICAL] (risque de régression) (confidence: 8/10) `apps/accounts/two_factor.py:64`, `apps/worksites/access.py:20`, `apps/worksites/boxes.py:25`, `apps/chat/services.py:88`, `apps/staff/search.py:20`, `apps/interventions/planning.py:428`, `apps/worksites/views_files.py:27` — le lot touche la double authentification du bureau, la visibilité des chantiers du technicien, les encadrés, la lecture des groupes, les listes du personnel, la semaine du planning et la politique des fichiers des chantiers ; règle de non-régression : contrat écrit et assertions existantes gardées → R8.

Exigences de test ajoutées par la revue : balayage complet avec adresses inconnues et objets absents ou étrangers de chaque sorte, redirection de la barre oblique gardée, 404 du bureau et du terrain inchangés (R4) ; choix du responsable et de l'équipe par défaut sans sous-traitant, POST forgé refusé, branche de visibilité par les seules équipes d'étapes (R2) ; faux encadré absent chez le sous-traitant (R3) ; historique depuis l'ajout, rajout compris (R5) ; nom piégé d'un sous-traitant absent de « Employés », « Congés » et de la recherche, 404 sur ses fiches d'employé et de compte (R6) ; deux créations simultanées d'une entreprise (R7) ; connexion en 403 (qualité n° 1) ; tableau et garde de `team_changed` (qualité n° 2) ; nom de groupe de 120 caractères et nom pris (qualité n° 3) ; liens des pages du sous-traitant (leçon `quick-links-no-dedupe`).

Tests à réécrire : `tests/test_access_inventory.py:82` (`test_mixed_policy_only_opens_files` : les trois routes des fichiers des chantiers passent à `worksite` ; un test nouveau fixe les listes `worksite` et `subcontractor`). Tests étendus sans retrait : `tests/accounts/test_models.py:58` (lignes des politiques `worksite` et `subcontractor` pour les rôles existants ; les lignes du sous-traitant vont dans `tests/subcontractors/test_policies.py`, car ce tableau crée des comptes sans entreprise ni fin d'accès, que la contrainte refuse au sous-traitant : analyse du 19.12.2026). Plan de tests : écrit hors du dépôt (espace de travail GStack local), repris ici et dans `tasks.md`.

Dispositions : 1 accepté (R8, D9, A).

### 4. Performance

1. [INFORMATIONAL] (confidence: 8/10) `specs/018-sous-traitants/plan.md:82` (a89df86) — la liste fermée lit le nom de la route, et le passage de 404 à 403 ne lit rien (R4 retire les lectures du contrôle des objets avant la vue) → exigence de test : nombre de lectures d'une page du sous-traitant égal à celui de la même page chez le technicien.
2. [INFORMATIONAL] (confidence: 7/10) `specs/018-sous-traitants/plan.md:25` et `:112` (a89df86) — accueil : ses étapes et leurs chantiers en une lecture ; planning : une lecture de plus (sous-traitants de la semaine avec leur entreprise) → exigence de test du nombre de lectures.
3. [INFORMATIONAL] (confidence: 6/10) `specs/018-sous-traitants/plan.md:99` (a89df86) — réconciliation : quelques lectures sous le verrou du chantier, à chaque changement d'étape du bureau (geste rare, une dizaine de comptes) → gardé ; borne du nombre de lectures en test.
4. [INFORMATIONAL] (confidence: 7/10) R5 — l'historique filtré par la date d'ajout lit l'appartenance déjà chargée par chaque vue (`apps/chat/access.py:32`) : aucune lecture de plus → exigence de test.

Dispositions : 1, 2, 4 exigences de test ; 3 gardé.

### Outside voice

Lancée automatiquement (étape standard ; désactivation : `gstack-config set codex_reviews disabled`). `CODEX_MODE: not_installed` : relecteur de repli dans l'hôte (sous-agent « Plan », lecture seule, plan amendé et documents du dossier), avec une minuterie de 300 secondes. La minuterie a fini la première : le sous-agent a été arrêté sans rapport (rien n'en est repris).

Outside voice unavailable: Codex CLI not installed and the native subagent fallback did not finish within the 300-second budget. Fix: install the Codex CLI so the outside voice runs out of process. Continuing to planning decisions and Approval readiness. (OUTSIDE_VOICE_UNAVAILABLE)

Journal : `codex-plan-review`, statut `unavailable`, source `none` (19.12.2026). Aucune tension entre modèles à traiter ; la revue indépendante du code (`/gstack-review`) et la QA restent prévues avant la PR.

### Amendements de la revue

Portés dans le corps du plan et dans les documents Spec Kit (19.12.2026), selon les décisions du registre ci-dessous et les amendements sans question :

- Summary et Technical Context : refus par défaut avec passage de 404 à 403 (R4) ; règle des noms dans `apps/core/normalize.py` (R1) ; lectures du contrôle retirées (performance n° 1).
- Rôle, entreprise et comptes : comptes du personnel sans sous-traitant partout (R6) ; écritures des entreprises par `accounts` seul (R7) ; `User.set_provisional_password` (R1).
- Fin d'accès : connexion refusée en 403 par le code `access_ended` (qualité n° 1).
- Liste fermée : contrôle des objets par les vues seulement, 404 → 403, redirection de la barre oblique gardée (R4).
- Chantiers : équipe d'une étape par `step_people`, responsable et équipe par défaut sans sous-traitant, visibilité par les seules équipes d'étapes (R2) ; encadrés refusés par défaut au sous-traitant (R3).
- Groupe du chantier : verrou du chantier (qualité n° 5) ; « actifs » (qualité n° 6) ; nom en 60 caractères (qualité n° 3) ; comptes actifs seulement (qualité n° 4) ; historique depuis l'ajout pour un sous-traitant (R5) ; tableau et garde de `team_changed` (qualité n° 2).
- Tranches, Project Structure : `apps/core/normalize.py`, `apps/staff/search.py` et `views.py`, `apps/chat/views_conversation.py` et `display.py`, `apps/worksites/boxes.py` ajoutés ; `apps/accounts/manage.py` retiré (R1 à R7).
- Rollout : désactivation depuis « Employés » juste après un retour arrière (qualité n° 7).
- Spécification : FR-005, FR-013, FR-018, FR-019, FR-020, FR-026 ; recherche R3, R6 ; modèle de données ; contrat des routes ; décisions D-301, D-302, D-304, D-305, D-306, D-308 ; menaces TM-070, TM-071, TM-074.

## Decision ledger

Toutes les réponses ci-dessous sont des décisions automatiques autorisées par la consigne du lot (session parente, 19.12.2026 : « Spec Kit complet », choix recommandés pris sans attendre et inscrits en décisions) ; elles restent « à valider au premier usage ».

### R1: Une méthode du compte et une seule règle des noms
Finding: Step 0 n° 1, INFORMATIONAL, confidence 7/10, `specs/018-sous-traitants/plan.md:15`, `:58`, `:168` (a89df86), relecteur natif
Plan baseline: proposition d'origine — `apps/accounts/manage.py` pour la seule fonction `set_provisional_password` ; règle des noms reprise dans le socle pour les comptes, `directory/normalize.py` gardant la sienne
Runtime evidence: `apps/core/search.py:10` compare déjà trois normalisations par un test ; `accounts` ne peut pas importer `directory` (`tests/test_boundaries.py:50`) ; l'enregistrement du mot de passe provisoire tient en quatre lignes (`apps/accounts/views_manage.py:153` à `:156`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 structure des comptes et des noms | module `manage.py`, règle recopiée (pending) | module `manage.py`, règle recopiée | méthode du compte ; `text` et `name_key` déménagés dans `apps/core/normalize.py` |
Question D2:
D2 — Structure des comptes et des noms. Project: Fildeau, lot F11. ELI10 : deux petites pièces du plan ajoutent chacune un endroit à tenir : un fichier pour une seule fonction, et une copie de la règle qui transforme « Sanitaire  Exemple » en clé « sanitaire exemple ». Deux copies de cette règle peuvent un jour diverger : le Répertoire et les comptes ne trouveraient plus la même entreprise. Stakes : une entreprise en double, ou une entreprise introuvable, sans que rien ne le signale. Recommendation: B because une seule règle sert les deux applications et aucun module ne naît pour quatre lignes. Note: options differ in kind, not coverage — mêmes écrans, mêmes contraintes.
Header: Structure
Options:
A) Original arrangement
`apps/accounts/manage.py` et une copie de la règle des noms dans le socle ; deux modules nouveaux, deux règles à tenir égales.
B) Smaller arrangement (recommended)
`User.set_provisional_password` dans `apps/accounts/models.py` ; `text` et `name_key` déménagés dans `apps/core/normalize.py`, importés par `directory` et `accounts` ; un module nouveau, une règle ; effort CC ~10 min.
State: approved
Actual answer: B) Smaller arrangement — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/core/normalize.py` porte `text` et `name_key` (déplacés de `apps/directory/normalize.py`, qui les importe et garde `tokens` et le reste) ; `accounts` importe `core.normalize.name_key` ; le test qui compare les normalisations vise `core.normalize` ; `User.set_provisional_password(password)` (mot de passe, `must_change_password`, `sessions_revoked_at`), appelé par `account_password_reset` et par les services des sous-traitants ; `apps/accounts/manage.py` retiré du plan
History: none

### R2: Les sous-traitants seulement dans l'équipe d'une étape
Finding: Architecture n° 2, CRITICAL, confidence 9/10, `specs/018-sous-traitants/plan.md:92` (a89df86) contre `apps/worksites/forms.py:117`, `:118`, `:119` et `apps/worksites/access.py:28`, relecteur natif
Plan baseline: proposition d'origine — `field_workers` élargi aux sous-traitants (équipe d'une étape et équipe par défaut) ; choix du responsable inchangé (tous les comptes actifs)
Runtime evidence: `field_workers` remplit l'équipe par défaut (`apps/worksites/forms.py:119`) et l'équipe d'une étape (`:210`) ; le responsable vient de tous les comptes actifs (`:117`, `:118`) ; responsable et équipe par défaut donnent le chantier (`apps/worksites/access.py:28`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R2 personnes proposées sur un chantier | `field_workers` élargi (pending) | `field_workers` élargi, responsable inchangé | `step_people` pour les étapes ; responsable et équipe par défaut sans sous-traitant ; visibilité par les seules équipes d'étapes |
Question D3:
D3 — Où proposer un sous-traitant sur un chantier. Project: Fildeau, lot F11. ELI10 : un chantier a un responsable, une équipe par défaut et une équipe par étape. Le plan ajoutait les sous-traitants à la liste commune des personnes, qui sert aussi l'équipe par défaut, et le choix du responsable propose déjà tout le monde. Or être responsable ou dans l'équipe par défaut donne accès à tout le chantier. Stakes : un sous-traitant voit un chantier où il n'a aucune étape, et entre dans son groupe. Recommendation: B because un sous-traitant ne gagne un chantier que par une étape, comme le veut FR-013. Note: options differ in kind, not coverage.
Header: Équipes
Options:
A) Liste commune élargie
Le plan tel quel ; un choix de moins à écrire ; brèche de cloisonnement (TM-070).
B) Choix propre aux étapes (recommended)
`step_people` pour l'équipe d'une étape ; responsable et équipe par défaut sans sous-traitant (un POST forgé est refusé par le formulaire) ; branche du sous-traitant dans `worksites_visible_to` par les seules équipes d'étapes non retirées ; effort CC ~15 min.
State: approved
Actual answer: B) Choix propre aux étapes — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/worksites/forms.py` : `step_people(keep)` (techniciens actifs par nom, puis sous-traitants dont l'accès court par nom, libellés « Nom Prénom — Entreprise » ; membres déjà choisis gardés) pour `StepForm.team` ; `field_workers` inchangé pour l'équipe par défaut ; responsable choisi parmi les comptes du personnel actifs (`User.objects.staff()`, R6) et le responsable actuel ; `apps/worksites/access.py` : pour un sous-traitant, les chantiers non annulés dont une étape non retirée l'a dans son équipe, rien d'autre ; préremplissage de l'équipe d'une étape inchangé (`apps/worksites/views.py:320`) ; tests : choix proposés, POST forgé (responsable, équipe par défaut), sous-traitant écrit en base comme responsable sans accès ; FR-013, FR-026, TM-070
History: none

### R3: Encadrés de la fiche refusés par défaut au sous-traitant
Finding: Architecture n° 4, INFORMATIONAL, confidence 8/10, `specs/018-sous-traitants/plan.md:89` (a89df86) contre `apps/worksites/boxes.py:25`, relecteur natif
Plan baseline: proposition d'origine — masquer le seul encadré des documents de l'immeuble pour un sous-traitant
Runtime evidence: `boxes()` rend chaque fabricant inscrit (`apps/worksites/boxes.py:25`) ; F9 inscrit un encadré du stock (noms d'employés, sorties du dépôt) sur l'onglet des étapes
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R3 encadrés chez le sous-traitant | un encadré masqué (pending) | un encadré masqué | aucun encadré sauf inscription explicite |
Question D4:
D4 — Encadrés de la fiche d'un chantier chez le sous-traitant. Project: Fildeau, lot F11. ELI10 : d'autres lots ajoutent des encadrés à la fiche d'un chantier (documents de l'immeuble, stock). Masquer un encadré précis laisse passer ceux qui viendront. Stakes : un encadré d'un lot futur montre au sous-traitant des noms, des quantités ou des documents du bureau. Recommendation: B because le refus par défaut suit la règle de la liste fermée : rien ne s'ouvre sans être choisi. Note: options differ in kind, not coverage.
Header: Encadrés
Options:
A) Un encadré masqué
Le plan tel quel ; chaque lot futur doit penser au sous-traitant.
B) Refus par défaut (recommended)
`register(maker, *, subcontractors=False)` ; `boxes()` ne rend au sous-traitant que les encadrés inscrits pour lui (aucun dans ce lot) ; test avec un faux encadré ; effort CC ~5 min.
State: approved
Actual answer: B) Refus par défaut — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/worksites/boxes.py` : option `subcontractors` à l'inscription (faux par défaut) ; avec la signature de F9 (`tabs=`), même option ; aucun encadré inscrit pour le sous-traitant ; tests : faux encadré absent chez le sous-traitant, présent chez le technicien ; FR-015, TM-071
History: none

### R4: Un seul chemin de refus : liste fermée et 404 changé en 403
Finding: Architecture n° 1, CRITICAL, confidence 9/10, `specs/018-sous-traitants/plan.md:82`, `:84` (a89df86) contre `django/core/handlers/base.py:181`, `:184` (Django 5.2.20), relecteur natif
Plan baseline: proposition d'origine — liste fermée dans `process_view` et contrôle de l'objet de chaque route avant la vue (403 pour un objet étranger ou absent)
Runtime evidence: la résolution de l'adresse précède les intergiciels de vue (`django/core/handlers/base.py:181`, `:184`) : une adresse inconnue répond 404 ; les vues ouvertes contrôlent déjà leur objet (`apps/worksites/views.py:40`, `apps/worksites/access.py:59`, `apps/chat/access.py:32`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 refus du sous-traitant | liste fermée et contrôle des objets avant la vue (pending) | liste fermée et contrôle des objets avant la vue ; adresse inconnue en 404 | liste fermée ; tout 404 fait au sous-traitant devient 403 ; règle de l'objet dans la vue seule |
Question D5:
D5 — Comment refuser au sous-traitant ce qui n'est pas à lui. Project: Fildeau, lot F11. ELI10 : le plan vérifiait chaque objet deux fois, dans le filtre commun puis dans la page, et une adresse qui n'existe pas répondait encore « introuvable » (404) au lieu de « interdit » (403). Changer tout « introuvable » en « interdit » pour le sous-traitant couvre d'un coup les adresses inconnues et les objets absents ou étrangers, sans recopier les règles des pages. Stakes : une règle recopiée qui diverge, et le critère du lot (« 403 sur toute adresse ») manqué pour les adresses inconnues. Recommendation: B because une seule règle par objet, et le critère tenu pour toute adresse. Note: options differ in kind, not coverage — même liste fermée.
Header: Refus
Options:
A) Contrôle des objets avant la vue
Le plan tel quel ; dix règles d'objets recopiées ; adresses inconnues en 404 (contre FR-019, SC-001).
B) 404 changé en 403 (recommended)
Liste fermée inchangée ; l'intergiciel rend la page 403 pour toute réponse 404 faite à un sous-traitant dont l'accès court, sauf la redirection de la barre oblique ; chaque vue garde sa règle ; effort CC ~10 min.
State: approved
Actual answer: B) 404 changé en 403 — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/subcontractors/scope.py` : `process_view` avec la liste fermée (aucune lecture) ; `__call__` : pour un sous-traitant connecté dont l'accès court, une réponse 404 devient la page `403.html`, sauf quand `CommonMiddleware` redirigerait vers l'adresse avec barre oblique (`should_redirect_with_slash`) ; aucune lecture d'objet dans l'intergiciel ; chaque vue ouverte garde sa règle (branche du sous-traitant de `worksites_visible_to`, `field_documents`, `membership_or_403`, équipe de l'étape pour l'annonce) ; contrat des routes : la colonne « Contrôle de l'objet » décrit la règle de la vue ; tests : chaque route en GET, HEAD et POST, adresses inconnues, nombres mal formés, objets absents et étrangers de chaque sorte, données piégées ; bureau et terrain gardent leurs 404 ; FR-019, FR-020, SC-001, TM-070
History: none

### R5: Le groupe du chantier depuis l'arrivée du sous-traitant
Finding: Architecture n° 5, INFORMATIONAL, confidence 8/10, `specs/018-sous-traitants/plan.md:98`, `spec.md:219` (a89df86) contre `specs/012-groupes-discussion/spec.md:142`, relecteur natif
Plan baseline: proposition d'origine — le sous-traitant lit et écrit « comme tout membre » : toute la conversation, celle d'avant son arrivée comprise (FR-002b du lot des groupes)
Runtime evidence: la date d'ajout existe (`apps/chat/models.py:95`) ; un retrait efface l'appartenance (`apps/chat/services.py:316`), un rajout en crée une nouvelle ; la lecture passe par `latest` et la relève (`apps/chat/services.py:88`, `:109`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R5 historique du groupe chez le sous-traitant | toute la conversation (pending) | toute la conversation | messages, fichiers et lignes d'information depuis son ajout |
Question D6:
D6 — Ce que le sous-traitant lit du groupe du chantier. Project: Fildeau, lot F11. ELI10 : le groupe d'un chantier vit souvent avant qu'un sous-traitant y entre ; les employés y ont parlé entre eux, parfois de prix, et d'autres entreprises y ont écrit. La règle actuelle des groupes montre tout à un nouveau membre. Stakes : un sous-traitant lit des échanges et des fichiers qui ne lui étaient pas destinés ; une fois lus, rien ne les reprend (porte à sens unique). Recommendation: B because il ne lit que ce qui s'écrit pendant qu'il est membre, sans migration. Note: options differ in kind, not coverage.
Header: Historique
Options:
A) Toute la conversation
La règle des groupes telle quelle ; les messages d'avant restent visibles.
B) Depuis son arrivée (recommended)
Messages, fichiers et lignes d'information depuis la date d'ajout de son appartenance ; un rajout repart de la nouvelle date ; les employés gardent toute la conversation ; effort CC ~15 min.
State: approved
Actual answer: B) Depuis son arrivée — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/chat/services.py` (`latest`, relève), `apps/chat/views_conversation.py` (plus anciens, fichiers et vignettes, `_file_of`) et `apps/chat/display.py` (aperçu de la liste des groupes) bornés par la date d'ajout quand le membre est un sous-traitant ; un fichier d'un message antérieur → 403 (par le 404 de R4) ; FR-018 « à partir de son arrivée » ; D-308 ; TM-071 ; tests : messages et fichiers d'avant invisibles, rajout, employé inchangé
History: none

### R6: Les comptes du personnel ne comptent aucun sous-traitant
Finding: Architecture n° 3, CRITICAL, confidence 8/10, `specs/018-sous-traitants/plan.md:60` (a89df86) contre `apps/accounts/views_manage.py:31`, `apps/staff/search.py:20`, `apps/staff/views.py:102`, `:397`, `:77`, relecteur natif
Plan baseline: proposition d'origine — pages « Comptes » sans sous-traitant (404 sur leur fiche) et aucune fiche d'employé créée pour un sous-traitant
Runtime evidence: « Comptes » mène à « Employés » (`apps/accounts/views_manage.py:31`) ; « Employés » liste tous les comptes (`apps/staff/search.py:20`) avec une fiche vide si elle manque (`apps/staff/employees.py:21`) ; « Congés » lit tous les comptes actifs (`apps/staff/views.py:397`) ; fiches ouvertes pour tout identifiant (`apps/staff/views.py:77`, `apps/accounts/views_manage.py:24`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R6 comptes du personnel | pages « Comptes » seules (pending) | pages « Comptes » seules | une liste des comptes du personnel pour toutes les pages du personnel et des comptes |
Question D7:
D7 — Où exclure les sous-traitants des pages du personnel. Project: Fildeau, lot F11. ELI10 : depuis D-180, la liste des comptes est la page « Employés », qui prend tous les comptes ; « Congés » et la recherche aussi. Ne pas créer de fiche d'employé ne retire pas le sous-traitant de ces listes. Stakes : chaque sous-traitant paraît comme employé, avec présence et congés, et sa « fiche d'employé » s'ouvre. Recommendation: B because une seule définition des comptes du personnel sert toutes ces pages. Note: options differ in kind, not coverage.
Header: Personnel
Options:
A) Pages « Comptes » seules
Le plan tel quel ; « Employés », « Congés » et la recherche montrent les sous-traitants.
B) Une liste du personnel (recommended)
`User.objects.staff()` (tout compte sauf les sous-traitants) pour « Employés », la recherche, « Congés », les fiches d'employé et de compte (404) et le signal des employés ; effort CC ~15 min.
State: approved
Actual answer: B) Une liste du personnel — décision automatique autorisée (19.12.2026)
Accepted scope: `FildeauUserManager.staff()` (`apps/accounts/models.py:16`) ; utilisé par `employees_for` (liste et groupe « Employés » de la recherche), `leave_overview`, `_employee_user` (404), `views_manage._account` (404), le signal des employés (aucune fiche) et le choix du responsable d'un chantier (R2) ; tests avec un nom piégé sur chaque page ; FR-005, TM-074
History: none

### R7: Les entreprises écrites par les comptes seulement
Finding: Architecture n° 6, INFORMATIONAL, confidence 7/10, `specs/018-sous-traitants/plan.md:58`, `:61`, `:62` (a89df86), relecteur natif
Plan baseline: proposition d'origine — l'ajout d'un sous-traitant crée l'entreprise (`subcontractors`), le Répertoire la modifie (`directory`)
Runtime evidence: la clé du nom est unique (modèle de données) ; aucune fonction commune d'écriture ; deux créations simultanées lèvent `IntegrityError` (500)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R7 écriture des entreprises | deux applications écrivent (pending) | deux applications écrivent | fonctions de `accounts` appelées par les deux vues |
Question D8:
D8 — Qui écrit une entreprise. Project: Fildeau, lot F11. ELI10 : une entreprise naît quand le bureau ajoute un sous-traitant, et se modifie dans le Répertoire ; chaque endroit calculerait la clé du nom et gérerait le doublon à sa façon. Stakes : une erreur 500 quand deux personnes créent la même entreprise en même temps, ou deux règles du doublon. Recommendation: B because la table, sa clé et son journal ont un seul propriétaire. Note: options differ in kind, not coverage.
Header: Entreprises
Options:
A) Deux écrivains
Le plan tel quel ; chaque vue écrit la table.
B) Les comptes écrivent (recommended)
`Company.objects.for_name(name, trade, actor)` (crée ou reprend par la clé ; doublon simultané relu dans un point de sauvegarde) et `company.update_from(data, actor)` (clé recalculée ; clé prise → erreur du formulaire), journal `company.create` et `company.update` ; effort CC ~10 min.
State: approved
Actual answer: B) Les comptes écrivent — décision automatique autorisée (19.12.2026)
Accepted scope: fonctions du gestionnaire et du modèle `Company` (`apps/accounts/models.py`) ; vues de `subcontractors` et de `directory` les appellent ; tests : deux créations simultanées en vraies transactions → une ligne ; nom changé vers une clé prise → erreur ; D-305
History: none

### R8: Contrat de non-régression
Finding: Tests n° 1, CRITICAL (risque de régression), confidence 8/10, `apps/accounts/two_factor.py:64`, `apps/worksites/access.py:20`, `apps/worksites/boxes.py:25`, `apps/chat/services.py:88`, `apps/staff/search.py:20`, `apps/interventions/planning.py:428`, `apps/worksites/views_files.py:27`, relecteur natif
Plan baseline: proposition d'origine — « aucun seuil abaissé, aucun contrôle retiré » (Constitution Check IV), sans liste des comportements à garder
Runtime evidence: tests existants de T2 (date limite du bureau), des chantiers (visibilité du technicien), des groupes (FR-002b), du personnel et du planning ; `tests/test_access_inventory.py:82` fixe la politique des fichiers
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R8 non-régression | aucun contrat écrit (pending) | contrat écrit, tests d'intégration nouveaux | contrat écrit, et un E2E par comportement |
Question D9:
D9 — Comment protéger ce qui marche déjà. Project: Fildeau, lot F11. ELI10 : le lot touche des règles que d'autres écrans utilisent : double authentification du bureau, chantiers du technicien, encadrés, groupes, listes du personnel, planning. Il faut écrire ce qui ne doit pas changer et le vérifier. Stakes : un technicien perd un chantier, un compte du bureau entre sans second facteur, un employé perd l'historique d'un groupe, sans qu'un test ne le dise. Recommendation: A because des tests d'intégration couvrent des règles du serveur, plus vite et plus sûrement que des E2E. Note: options differ in kind, not coverage.
Header: Régression
Options:
A) Contrat et tests d'intégration (recommended)
Assertions existantes gardées ; une seule réécriture nommée ; sept comportements protégés par des tests nouveaux ; effort CC ~20 min.
B) Contrat et un E2E par comportement
Même contrat ; sept parcours de navigateur de plus, lents, sans protection de plus pour des règles du serveur.
State: approved
Actual answer: A) Contrat et tests d'intégration — décision automatique autorisée (19.12.2026)
Accepted scope: comportements gardés : (1) un compte du bureau refusé après ses 7 jours (D-162), tests de T2 inchangés ; (2) technicien : chantiers visibles (responsable, équipe par défaut, équipe d'étape), 404 ailleurs, encadrés et fichiers inchangés (mêmes réponses sous `worksite`) ; (3) employé : toute la conversation (FR-002b), gestes à la main inchangés ; (4) « Employés », « Congés », groupe « Employés » : mêmes résultats pour le personnel ; (5) lignes des techniciens au planning inchangées ; (6) 404 du bureau et du terrain inchangés par l'intergiciel ; (7) liste des groupes et membres d'un groupe inchangés pour le personnel. Changements voulus : liste de `test_mixed_policy_only_opens_files` ; ordre de l'agenda (employés puis sous-traitants). Acceptation : le diff des tests existants ne montre que cette réécriture et des lignes ajoutées aux tableaux
History: none

Approval readiness: PASS — R1 (D2, B, décision automatique du 19.12.2026), R2 (D3, B), R3 (D4, B), R4 (D5, B), R5 (D6, B), R6 (D7, B), R7 (D8, B), R8 (D9, A), toutes « décision automatique autorisée (19.12.2026) » par la consigne du lot ; amendements sans question (connexion en 403, nom du groupe, comptes actifs, verrou, « actifs », runbook, tableau et garde de `team_changed`) : corrections de faits et exigences de test, sans comportement nouveau à choisir ; aucun report, aucune décision en attente.

## Revue : sorties

### NOT in scope

- Un groupe par sous-traitant en plus du groupe du chantier (B-59) : question posée au client (D-301).
- Gestion des sous-traitants par d'autres que le Bureau et la Direction (responsables de chantier, sous-traitant chef d'équipe) : question au client (D-300).
- Fin d'étape décidée par le sous-traitant : il annonce, le bureau termine (D-302, D-309) ; question au client.
- Encadrés de la fiche ouverts au sous-traitant : aucun dans ce lot ; un lot futur l'inscrit expressément s'il le faut (R3).
- Historique d'avant son arrivée dans le groupe : jamais montré au sous-traitant (R5) ; un employé le garde.
- Désactivation par une tâche de nuit : la date contrôlée à chaque requête suffit (D-303) ; aucune unité ni commande sur le serveur.
- Démonstration d'un sous-traitant dans `seed_demo` : territoire de T4, suite proposée hors de ce lot.
- Changement de Caddy, de l'image ou du serveur : aucun.

### What already exists

Le tableau « A. Ce qui existe déjà » du Step 0 liste les 20 pièces réutilisées, chacune avec sa preuve. Réutilisé tel quel : `allows` et `POLICIES`, `worksites_visible_to` (branche ajoutée), `can_act_on_step`, `field_documents`, `visible_worksite`, les verrous des services des chantiers, `password_step`, `_ensure_deadline`, `two_factor.reset`, `session_policy`, `membership_or_403`, `create_group`, `core.audit.record`, `migration_problems`, `purge_expired`, `transaction.on_commit` des notifications, `TABS`, la page `403.html`. Déplacé sans copie : `text` et `name_key` du Répertoire vers `apps/core/normalize.py` (R1). Extrait sans copie : l'enregistrement du mot de passe provisoire devient `User.set_provisional_password` (R1). Non réutilisé, avec la raison : `add_members` et `remove_member` (refus « groupe archivé » et « vous ne gérez pas ce groupe » : services liés, qui partagent leurs fonctions internes) ; `field_workers` pour l'équipe d'une étape (il remplit aussi l'équipe par défaut : `step_people`, R2) ; `employees_for` tel quel (il lit tous les comptes : `staff()`, R6).

### Diagrams

Requête d'un sous-traitant connecté (R4) :

```
requête
  ├─ SessionPolicy : accès terminé ? ─────────────────────────► session fermée, « Votre accès a pris fin le … »
  ├─ LoginRequired → PasswordChangeRequired → TwoFactorPolicy (activation tant qu'elle manque)
  ├─ résolution de l'adresse (Django) : inconnue ─► 404 ─────────────┐
  ├─ SubcontractorScope.process_view (nom de la route, aucune lecture)│
  │    ├─ vue publique ─► passe                                      │
  │    ├─ home ─► redirection vers /sous-traitant/                   │
  │    └─ nom hors de OPEN_TO_SUBCONTRACTORS ─► 403                  │
  ├─ vue ouverte : sa règle de l'objet, la seule                     │
  │    (visible_worksite, field_documents, membership_or_403,        │
  │     équipe de l'étape) ── objet absent ou étranger ─► 404 ───────┤
  └─ SubcontractorScope.__call__ : réponse 404 ◄─────────────────────┘
       ├─ CommonMiddleware ajouterait la barre oblique ─► 404 laissé, redirection 301
       └─ sinon ─► page 403, rien révélé
```

Tenue du groupe du chantier (D-308) :

```
service des chantiers (add_step, update_step si l'équipe change, remove_step, cancel, restore)
  ├─ verrou de la ligne du chantier (_locked, _locked_step)
  ├─ écriture de l'étape ou du chantier
  └─ team_changed(worksite, actor) ── même transaction
        └─ subcontractors.groups.reconcile
             ├─ voulus : comptes actifs, équipe d'une étape non retirée, chantier non annulé
             ├─ aucun lien et ≥ 1 voulu ─► linked_create (nom ≤ 60 avec « (n) », essai par point de sauvegarde)
             ├─ manquants ─► linked_add (ligne d'information ; notification après validation)
             ├─ en trop ─► linked_remove (ligne d'information)
             └─ erreur ─► transaction annulée : le changement d'étape aussi (visible, jamais un groupe faux)
```

Connexion et fin d'accès (D-303, D-307) :

```
connexion, mot de passe juste
  ├─ accès terminé ─► 403 « Votre accès a pris fin le … » (code access_ended)
  ├─ mot de passe provisoire ─► changement d'abord
  ├─ double authentification absente ─► session limitée à l'activation (jamais refusée)
  └─ active ─► code ou code de secours (appareil reconnu 30 jours)
requête suivante après 0 h (Genève) le lendemain de la fin ─► session fermée
```

Fichiers qui méritent un schéma en commentaire : `apps/subcontractors/scope.py` (ordre des contrôles, passage de 404 à 403), `apps/subcontractors/groups.py` (réconciliation), `apps/worksites/access.py` (branche du sous-traitant).

### Failure modes

| Chemin | Échec réaliste en production | Test ou traitement | Ce que voit la personne |
|---|---|---|---|
| Connexion | mot de passe juste après la fin d'accès | code `access_ended` servi en 403 ; horloge fixée à 23:59 et 00:00 | message clair |
| Session | session ouverte à minuit | contrôle à chaque requête ; test | déconnecté avec le message |
| Liste fermée | adresse inconnue qui répondrait 404 | 404 changé en 403 ; balayage d'adresses inconnues | 403 |
| Liste fermée | page ajoutée par un lot futur | refus par défaut ; inventaire des politiques | 403 |
| Chantier | POST forgé : sous-traitant responsable ou dans l'équipe par défaut | formulaire refusé ; visibilité par les équipes d'étapes ; tests | erreur du formulaire (bureau) |
| Entreprise | deux créations simultanées du même nom | `for_name` relit l'erreur d'unicité ; test en vraies transactions | une seule fiche |
| Groupe | nom pris ou nom de chantier long | coupe à 60 avec suffixe, essai par point de sauvegarde ; tests | « numéro · nom (2) » |
| Groupe | erreur de la réconciliation | même transaction : changement d'étape annulé ; erreur journalisée | erreur visible au bureau, rien d'écrit |
| Groupe | service des chantiers sans `team_changed` | garde des fonctions publiques ; tableau des services | aucun (test rouge en CI) |
| Groupe | messages d'avant son arrivée montrés | filtre par date d'ajout ; tests de chaque lecture | rien d'avant son arrivée |
| Fiche | encadré d'un lot futur montré | refus par défaut ; faux encadré en test | aucun encadré |
| Personnel | sous-traitant compté comme employé | `staff()` ; nom piégé sur chaque page | absent ; fiche 404 |
| Fin d'accès | sous-traitant resté dans les équipes | voulu (FR-026) : ni connexion ni notification ; test | nom gardé dans l'équipe (bureau) |
| Retour arrière | l'ancienne version accepte son seul mot de passe | runbook : désactivation depuis « Employés », premier geste | connexion possible jusqu'au geste (risque résiduel noté) |

Lacunes critiques (sans test, sans traitement et silencieuses) : aucune.

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| A. Comptes | `accounts/`, `core/` (normalize, policies), `directory/` (normalize), `staff/` | — |
| B. Liste fermée | `subcontractors/` (scope), `config/`, `tests/test_boundaries.py`, `tests/test_access_inventory.py` | A |
| C. Pages du bureau | `subcontractors/`, `directory/`, `core/` (rubriques) | A, B |
| D. Chantiers | `worksites/` (access, forms, boxes, services, signaux, fin annoncée) | A, B ; fusion de `main` (F6, F9) |
| E. Groupe du chantier | `chat/`, `subcontractors/` (groups) | B, D |
| F. Planning | `interventions/` (planning, agenda, colors) | A, D ; fusion de `main` (F6) |
| G. Accueil, menus, notifications | `subcontractors/`, `core/templates/`, `notifications/` | B |
| H. E2E et look | `tests/e2e/`, `core/static/` | tout |

**Parallel lanes :** Lane A : comptes → liste fermée → pages du bureau ; Lane B : chantiers → groupe du chantier → planning (`worksites/`, `chat/`, `interventions/`) ; Lane C : accueil et notifications, après la liste fermée.
**Execution order :** A et B se suivent (la liste fermée précède toute page nouvelle) ; dans cette session, un seul écrivain tient le lot (`base.html`, `site.css`, `config/settings.py`, `tests/test_boundaries.py` sont partagés), donc l'ordre des tranches du plan est suivi : 1 à 9, `main` fusionnée avant les tranches 4 et 6.
**Conflict flags :** `apps/worksites/` (D, et les lots F6 et F9 en parallèle) ; `apps/core/templates/base.html` et `apps/core/static/core/site.css` (C, G, H) ; `tests/test_boundaries.py` (B, E).

## Implementation Tasks

Synthesized from this review's findings. Each task derives from a specific finding above. Run with Claude Code or Codex; checkbox as you ship. Estimations : rapport humain ÷ CC d'environ 12× (fonctionnalités avec leurs tests, sur un code déjà relu).

- [ ] **T1 (P1, human: ~4h / CC: ~20min)** — subcontractors.scope — Refuser par la liste fermée et changer toute réponse 404 du sous-traitant en 403, redirection de la barre oblique gardée
  - Surfaced by: Architecture — constat n° 1 [CRITICAL] (R4, D5 B)
  - Files: `apps/subcontractors/scope.py`, `config/settings.py`, `tests/subcontractors/test_scope.py`, `tests/test_access_inventory.py`
  - Verify: `pytest tests/subcontractors/test_scope.py` (chaque route en GET, HEAD et POST ; adresses inconnues et mal formées ; objets absents et étrangers de chaque sorte → 403 ; 404 du bureau et du terrain inchangés ; 301 de la barre oblique gardé)
- [ ] **T2 (P1, human: ~3h / CC: ~15min)** — worksites.forms — Proposer les sous-traitants dans l'équipe d'une étape seulement et limiter leur visibilité aux équipes d'étapes
  - Surfaced by: Architecture — constat n° 2 [CRITICAL] (R2, D3 B)
  - Files: `apps/worksites/forms.py`, `apps/worksites/access.py`, `tests/subcontractors/test_pickers.py`, `tests/subcontractors/test_worksites.py`
  - Verify: `pytest tests/subcontractors/test_pickers.py` (responsable et équipe par défaut sans sous-traitant ; POST forgé refusé ; sous-traitant responsable en base : aucun chantier)
- [ ] **T3 (P1, human: ~3h / CC: ~15min)** — accounts.models — Ajouter `User.objects.staff()` et en servir « Employés », « Congés », la recherche, les fiches et le signal des employés
  - Surfaced by: Architecture — constat n° 3 [CRITICAL] (R6, D7 B)
  - Files: `apps/accounts/models.py`, `apps/accounts/views_manage.py`, `apps/staff/search.py`, `apps/staff/views.py`, `apps/staff/signals.py`, `tests/subcontractors/test_staff_pages.py`
  - Verify: `pytest tests/subcontractors/test_staff_pages.py` (nom piégé absent de chaque page ; fiches 404)
- [ ] **T4 (P1, human: ~2h / CC: ~10min)** — non-régression — Écrire le contrat de non-régression et garder les assertions existantes, une seule réécriture nommée
  - Surfaced by: Tests — constat n° 1 [CRITICAL] (R8, D9 A)
  - Files: `tests/test_access_inventory.py`, `tests/accounts/test_models.py`, tests existants de `accounts`, `worksites`, `chat`, `staff`, `interventions`
  - Verify: le diff des tests existants ne montre que la réécriture de `test_mixed_policy_only_opens_files` et des lignes ajoutées aux tableaux ; `pytest` complet vert
- [ ] **T5 (P1, human: ~3h / CC: ~15min)** — chat — Montrer au sous-traitant messages, fichiers et lignes d'information depuis son arrivée dans le groupe
  - Surfaced by: Architecture — constat n° 5 (R5, D6 B)
  - Files: `apps/chat/services.py`, `apps/chat/views_conversation.py`, `apps/chat/display.py`, `tests/subcontractors/test_history.py`
  - Verify: `pytest tests/subcontractors/test_history.py` (avant son arrivée : invisible et fichier 403 ; rajout ; employé inchangé)
- [ ] **T6 (P1, human: ~1h / CC: ~5min)** — accounts.views — Servir le refus de connexion après la fin d'accès en 403 par le code `access_ended`
  - Surfaced by: Qualité — constat n° 1
  - Files: `apps/accounts/forms.py`, `apps/accounts/views.py`, `tests/subcontractors/test_access_end.py`
  - Verify: `pytest tests/subcontractors/test_access_end.py` (403 et message après un mot de passe juste ; 200 et message habituel après un faux)
- [ ] **T7 (P1, human: ~2h / CC: ~10min)** — worksites.services — Tester l'envoi de `team_changed` par chaque service et garder la liste des fonctions publiques
  - Surfaced by: Qualité — constat n° 2
  - Files: `apps/worksites/services.py`, `apps/worksites/signals.py`, `tests/subcontractors/test_signals.py`
  - Verify: `pytest tests/subcontractors/test_signals.py` (un appel par service, avec le chantier et la personne ; fonction publique nouvelle non classée → échec)
- [ ] **T8 (P1, human: ~2h / CC: ~10min)** — core.normalize — Déplacer `text` et `name_key` dans le socle et faire du mot de passe provisoire une méthode du compte
  - Surfaced by: Step 0 — constat n° 1 (R1, D2 B)
  - Files: `apps/core/normalize.py`, `apps/directory/normalize.py`, `apps/accounts/models.py`, `apps/accounts/views_manage.py`, `tests/core/test_normalize.py` (`tests/directory/test_normalize.py` inchangé)
  - Verify: `pytest tests/directory tests/accounts tests/core` (mêmes clés qu'avant ; `account_password_reset` inchangé pour la Direction)
- [ ] **T9 (P2, human: ~2h / CC: ~10min)** — accounts.Company — Écrire les entreprises par `for_name` et `update_from` seulement, deux créations simultanées donnant une ligne
  - Surfaced by: Architecture — constat n° 6 (R7, D8 B)
  - Files: `apps/accounts/models.py`, `apps/subcontractors/views.py`, `apps/directory/views.py`, `tests/subcontractors/test_companies.py`
  - Verify: `pytest tests/subcontractors/test_companies.py` (vraies transactions : une ligne ; clé prise → erreur du formulaire)
- [ ] **T10 (P2, human: ~1h / CC: ~5min)** — worksites.boxes — Refuser par défaut au sous-traitant tout encadré de la fiche d'un chantier
  - Surfaced by: Architecture — constat n° 4 (R3, D4 B)
  - Files: `apps/worksites/boxes.py`, `tests/subcontractors/test_boxes.py`
  - Verify: `pytest tests/subcontractors/test_boxes.py` (faux encadré absent chez le sous-traitant, présent chez le technicien)
- [ ] **T11 (P2, human: ~2h / CC: ~10min)** — subcontractors.groups — Couper le nom du groupe à 60 caractères avec son suffixe, réessayer un nom pris, n'ajouter que les comptes actifs
  - Surfaced by: Qualité — constats n° 3 et n° 4
  - Files: `apps/subcontractors/groups.py`, `tests/subcontractors/test_groups.py`
  - Verify: `pytest tests/subcontractors/test_groups.py` (nom de chantier de 120 caractères ; nom pris avec une autre casse ; compte désactivé absent)
- [ ] **T12 (P2, human: ~2h / CC: ~10min)** — nombre de lectures — Borner les lectures des pages du sous-traitant, de l'accueil, du planning et de la conversation
  - Surfaced by: Performance — constats n° 1, n° 2 et n° 4
  - Files: `tests/subcontractors/test_home.py`, `test_worksites.py`, `test_office.py`, `test_planning.py`, `test_history.py`, `test_groups.py` (fichiers nouveaux : les tests existants ne changent pas, T4)
  - Verify: `django_assert_max_num_queries` sur chaque page (même nombre que chez le technicien ; planning : une lecture de plus)
- [ ] **T13 (P2, human: ~30min / CC: ~5min)** — runbook — Écrire la désactivation des sous-traitants depuis « Employés » juste après un retour arrière
  - Surfaced by: Qualité — constat n° 7
  - Files: `docs/operations/runbook.md`
  - Verify: relecture : premier geste de la section du retour arrière, chemin « Employés » → fiche du compte → « Désactiver »

_No new tasks from Outside Voice._ (relecteur indisponible)

### Unresolved decisions

Aucune : R1 à R8 sont approuvées (décisions automatiques autorisées du 19.12.2026) ; aucune TODO proposée.

### Completion summary

- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 6 issues found
- Code Quality Review: 7 issues found
- Test Review: diagram produced, 63 gaps identified (56 `[GAP]`, 7 `[REGRESSION]`)
- Performance Review: 4 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de `TODOS.md` ; les suites et questions au client sont dans la spec et le backlog)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback launched, no report before the five-minute timer (unavailable) ; outside coverage unavailable
- Parallelization: 3 lanes, 1 parallel / 2 sequential (exécutées dans l'ordre des tranches : un seul écrivain par lot)
- Lake Score: 0/0 = answers picking a 10/10 option / answers scored for Completeness (les options du registre diffèrent par leur nature, aucune n'est notée sur la complétude)

Suppressed findings: none.

## Analyse de cohérence Spec Kit (19.12.2026)

`/speckit-analyze` après `tasks.md` : aucune contradiction avec la constitution ; 38 exigences sur 38 couvertes ; les 20 champs contraints de `data-model.md` cités ; 60 des 61 éléments du schéma des tests couverts (le balayage des liens de ses pages ne l'était que sur l'accueil). 16 constats (1 élevé, 10 moyens, 5 faibles), corrigés ici, dans la spécification et dans `tasks.md`, sauf A1 (textes des refus de l'annonce et des gestes à la main : erreurs des formulaires en français simple, écrites à l'implémentation ; les tests vérifient l'erreur du champ).

- Spécification : FR-011 renvoie au texte de US4, scénario 1 ; FR-016 et US2 reprennent tout l'accueil du technicien (chiffres « Chantier » et « Pas terminées », étapes en retard sous « Pas encore terminées », D-272) ; « liste fermée » partout.
- Plan : journal `account.2fa_reset` (événement de `two_factor.reset`, comme le contrat et le code) ; accueil lu par `planning.site_lists` ; bloc « Sous-traitants » de la fiche d'une entreprise par un registre du Répertoire (frontières des couches) ; lignes du sous-traitant du tableau des politiques dans `tests/subcontractors/test_policies.py` ; fichiers de tests nouveaux pour T2, T8 et T12 (contrat de non-régression, T4) ; liste des tests.
- Tâches : POST forgé (rôle, « intervient sur le terrain », droits d'administration) sans effet à l'ajout et à la modification (TM-074, T018) ; « Mettre fin à l'accès » rend caducs les appareils reconnus (FR-010, T022, T023) ; envoi arrivé après 0 h refusé sans rien enregistrer (TM-072, T013) ; membres employés gérés à la main laissés par la réconciliation (FR-027, T039) ; liens et formulaires de toutes ses pages vers des routes ouvertes (T050) ; accueil complet et grand écran (T046) ; entreprise du moment sur ses photos (T033) ; bloc de la fiche d'une entreprise (T024, T025).

## Mesures, convergence et planches (T059, T062, 19.12.2026)

- **SC-004** (le bureau crée un sous-traitant et le met sur une étape en moins de deux minutes) :
  16 gestes (7 champs saisis et une entreprise choisie, puis une étape avec 3 champs et la case
  de son nom, 4 boutons) ; parcours joué par le navigateur sur l'instance fictive du kit (port
  8803) en 0,6 s, donc le temps est celui de la saisie : une minute environ à la main, sous les
  deux minutes.
- **SC-005** (au téléphone, ouvrir un de ses chantiers et y ajouter une photo en moins d'une
  minute) : 9 gestes depuis la page de connexion (identifiant, mot de passe, code, carte du
  chantier, « Ajouter des photos », étape, photo, envoi) ; parcours joué en 1,3 s ; à la main,
  la connexion et le choix de la photo dominent, environ 40 s.
- **Convergence** (`/speckit-converge`) : les 30 exigences et les 8 critères ont leurs tests ou
  leurs relevés ; deux écarts trouvés et corrigés avec leur test (T065, T066 de `tasks.md`) :
  ligne vide d'un sous-traitant à la semaine quand son étape n'occupe que des jours cachés ; nom
  ou entreprise sans coupure possible qui débordait à 320 px dans l'équipe d'une étape, aux
  plannings de la semaine et du jour et dans la légende du mois (trouvé par l'E2E du pire cas des
  chantiers, lancé après celui du lot dans la même base, comme en CI).
- **Planches** (T059, SC-007) : six planches côte à côte, vues par l'agent puis envoyées à JP ;
  écarts justifiés dans `tasks.md` (T059) ; fiche d'une entreprise en cartes et rangées de s1-16,
  barre de la liste sur une ligne comme s1-16.

## Complément du 22.12.2026 : groupe de l'entreprise (lot L7, rang 14)

Réponse du client E6 (`couverture-demandes.md`), plan des manques de la recette finale (rang 14). Décisions D-512 à D-514, menace TM-099.

- Dans `apps/subcontractors/groups.py`, à côté du groupe du chantier (revue du 22.12.2026, R1, D-519 : pas de module `companies.py` de deux fonctions qui importerait un interne) : `reconcile_company(company, *, actor, today=None)` et `nightly(today=None)`. Mêmes outils que le groupe du chantier : `chat.linked_create`, `linked_add`, `linked_remove`, plus `linked_archive` et `linked_reactivate` (acteur facultatif : sans acteur, aucune ligne d'information, journal au nom de Fildeau) ; le nom unique par essais dans des points de sauvegarde (`_create`, généralisé, privé au module). `linked_create` a aussi un acteur facultatif : sans acteur (création de nuit), lignes et « créé par » au nom de la personne passée, aucune notification, journal sans auteur, cette personne membre seulement si son compte est actif (revue R2, D-514).
- Gestes qui réconcilient, dans leur transaction : `create_subcontractor` (entreprise du compte), `update_subcontractor` (ancienne et nouvelle entreprise ; aussi sans changement : enregistrer la fiche répare un écart), `end_access`. La réconciliation verrouille la ligne de l'entreprise, puis le groupe (dans les services de `chat`) ; un geste qui touche deux entreprises les verrouille ensemble, en une lecture, dans l'ordre des identifiants (revue R5, D-519 : deux changements croisés ne se bloquent pas). `update_subcontractor` réconcilie avant son retour `if not changed` (revue Q3 : aujourd'hui, il rend la main avant tout appel quand rien ne change).
- Règle : comptes voulus = sous-traitants actifs de l'entreprise ; accès ouvert = l'un d'eux a un accès qui court aujourd'hui (`access_open`). Sans groupe : créé seulement si l'accès est ouvert. Avec groupe : voulus absents ajoutés, sous-traitants membres qui ne sont plus voulus retirés ; si `access_open` du lien diffère de l'accès vu : archivé (accès fermé, groupe actif) ou réactivé (accès ouvert, groupe archivé ; nom repris → renommé avec un suffixe), puis le lien prend la nouvelle valeur.
- Passage de la nuit : crochet `purge_expired` de l'app (déjà là pour les appareils des accès terminés). Pour chaque entreprise qui a un compte sous-traitant, dans sa propre transaction : crée le groupe manquant si l'accès est ouvert (entreprises d'avant ce lot : `linked_create` sans acteur, lignes au nom de `Company.created_by`, sans notification, journal au nom de Fildeau, `created_by` membre seulement si son compte est actif ; revue R2, D-514) ; archive ou réactive sans acteur quand l'accès a changé ; ne change pas les membres (une ligne d'information porte toujours une personne). Une entreprise en erreur n'arrête pas les autres ; le compte rendu donne des nombres ; s'il y a eu une erreur, le crochet finit en échec après les autres : `purge_expired` sort avec le code 3 et l'alerte de l'effacement part (revue R6, D-519 ; journal : application et type d'erreur, D-273). Les appareils des accès terminés passent d'abord.
- `chat` : contrainte d'`archived_by` relâchée (spec 012 data-model.md) ; `linked_archive`, `linked_reactivate` ; l'essai de frontière « seuls les sous-traitants appellent les services des groupes liés » couvre les deux nouveaux, par le motif `\blinked_\w+\(` au lieu de la liste des noms (revue A7).
- Aucun nouvel écran : le groupe paraît dans « Groupes de discussion » de chacun ; le sous-traitant y a déjà accès (liste fermée de ses pages).

Essais (`tests/subcontractors/test_company_groups.py`) : création au premier compte (membres exacts, aucun technicien), deuxième compte, changement d'entreprise, compte désactivé, fin d'accès du dernier compte (archivé, ligne), nouvelle date (réactivé ; nom repris → suffixe), passage de nuit (date atteinte, archivé sans auteur ni ligne, journal sans auteur ; entreprise d'avant le lot → groupe au nom de `created_by` ; archivage à la main respecté), deux créations simultanées de comptes de la même entreprise (vraies transactions, un seul groupe), cloisonnement (403 pour un sous-traitant d'une autre entreprise et un technicien), lectures en nombre borné du passage de nuit. Ajouts de la revue du 22.12.2026 (G14 à G18) : création de nuit sans notification ni envoi au téléphone, journal sans auteur, `created_by` désactivé non membre ; deux changements d'entreprise croisés en vraies transactions, les deux aboutissent ; fiche enregistrée sans changement qui remet un membre manquant ; une entreprise en échec la nuit : les autres traitées, crochet en échec, code 3 ; motif des frontières.

## Revue technique GStack (plan-eng-review, 22.12.2026, rangs 14 et 19)

Cible fixe, nommée par la session du lot L7 (option B/C du choix de la cible) : les changements non validés des documents (`git diff -- specs docs`) du dossier de travail du lot, branche `l7-depot-tableaux` au commit `044a348` (contient `origin/main` à `f45ce58`) : spécifications 012 (rang 19, vidéos et pouce) et 018 (rang 14, groupe de l'entreprise), `docs/project/decisions.md` (D-510 à D-514), `docs/security/threat-model.md` (TM-099). Une seule revue pour les deux rangs : cette partie porte le rang 14 ; le rang 19 et le détail des éléments communs (préparation, réutilisations et prémisses du rang 19) sont dans le plan de la spécification 012, sous le même titre. Les constats citent les lignes des documents relus, avant les amendements de cette revue ; le complément du 22.12.2026 ci-dessus porte déjà les amendements.

Numéros propres à cette revue : constats S1 (Step 0), A1 à A7 (architecture), Q1 à Q8 (qualité du code), P1 à P3 (performance), G1 à G18 (essais manquants) ; décisions R1 à R10 (questions D1 à D11). Les R1 à R8 de la revue du 19.12.2026 restent plus haut ; dans `tasks.md`, « revue R… » renvoie à cette revue-ci. Personne ne pouvait répondre aux questions (JP injoignable) : chaque question a reçu l'option recommandée, par décision automatique de la revue sur consigne de la session du lot, à valider par JP au premier usage (D-514 à D-519).

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : « Search unavailable — proceeding with in-distribution knowledge only. » Design doc : aucun ; **D1** (office-hours) → **B) Skip**, décision automatique (détail : plan de la spec 012).
- Leçon antérieure : **Prior learning applied: worksite-invoiced-by-constraint (confidence 9/10, from 2026-12-21)** : quand le schéma exige une personne sur un chemin du système, la personne est fournie et le journal reste sans auteur → R2.
- Historique (`git log`) : 106 commits sur les chemins touchés, aucun retour arrière ; rien sur `origin/main` depuis le 22.12.2026 ; aucune branche n'a `CompanyGroup` ; `subcontractors` s'arrête à la migration `0001` : `subcontractors.0002` est libre. Tâches antérieures : `PRIOR_TASKS: none`. Pas de `TODOS.md` ni de `.gstack/ship-policy.json`.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (rang 14, réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Groupe lié au chantier, nom unique par essais | `reconcile`, `_create` | `apps/subcontractors/groups.py:86`, `apps/subcontractors/groups.py:72` |
| Services des groupes liés | `linked_create`, `linked_add`, `linked_remove` | `apps/chat/services.py:407`, `apps/chat/services.py:425`, `apps/chat/services.py:437` |
| Archivage et réactivation d'un groupe | `archive`, `reactivate` | `apps/chat/services.py:367`, `apps/chat/services.py:382` |
| Accès qui court | `access_open`, `with_open_access` | `apps/accounts/models.py:145`, `apps/accounts/models.py:48` |
| Crochet de la nuit, code 3 en cas d'échec | `purge_expired` | `apps/subcontractors/apps.py:33`, `apps/core/management/commands/purge_expired.py:37` |
| Gestes du bureau sur un compte | `create_subcontractor`, `update_subcontractor`, `end_access` | `apps/subcontractors/services.py:54`, `apps/subcontractors/services.py:84`, `apps/subcontractors/services.py:111` |
| Journal sans auteur | `core.audit.record` | `apps/core/audit.py:10` |

**Prémisses** (16 en tout, lues dans le code le 22.12.2026, aucune non vérifiée ; P1 à P5, P8, P9, P15 et P16 : plan de la spec 012) :

| # | Prémisse | Preuve | Verdict |
|---|---|---|---|
| P6 | Rien ne lit `archived_by` hors des services d'archivage | `apps/chat/services.py:375` | vrai |
| P7 | L'ancienne version archive toujours avec une personne | `apps/chat/services.py:375` | vrai |
| P10 | `update_subcontractor` réconcilie aussi sans changement | `apps/subcontractors/services.py:93` | en partie : il rend la main avant tout appel (Q3) |
| P11 | Le crochet `purge_expired` des sous-traitants existe | `apps/subcontractors/apps.py:33` | vrai |
| P12 | `Company.created_by` existe et n'est jamais vide | `apps/accounts/models.py:240` | vrai |
| P13 | Une ligne d'information porte toujours une personne | `apps/chat/models.py:138` | vrai |
| P14 | Le journal accepte une ligne sans auteur | `apps/core/audit.py:10` | vrai |

**Changements minimaux** : tout est demandé par le client (E6) et par la spécification ; aucune coupe proposée.

**Complexité** : pour les deux rangs, environ 27 fichiers de production et 10 fichiers d'essais [estimated] ; classes et services nouveaux : `ThumbsUp`, `CompanyGroup`, `set_thumbs_up`, `linked_archive`, `linked_reactivate`, réconciliation de l'entreprise, passage de nuit : la barrière de complexité s'applique (B).

**Reality rows** :

REALITY: premise-table finding 16 premises checked: 12 TRUE, 4 PARTIAL (field.js tries an untyped file as a photo; the old template labels a video "PDF"; update_subcontractor returns before any reconcile when nothing changed; the poll contract lacks thumbs), unverified=0 apps/subcontractors/services.py:93
REALITY: already-done pass no commit on origin/main since 2026-12-22 touches the named paths; no branch has core/video.py, ThumbsUp or CompanyGroup; chat and subcontractors stop at migration 0001 044a348
REALITY: surface-check finding chat:file, chat:thumb and chat:poll exist (apps/chat/urls.py:29); chat:thumbs_up is new and must join the closed list (apps/subcontractors/scope.py:53); chat:file is require_GET while core.ranges answers HEAD apps/chat/views_conversation.py:259
REALITY: binding-decisions finding FR-011 and TM-039 forbid a refresh that extends the session, contradicted by preload=metadata; D-306 turns a 404 into a 403 for a subcontractor, contradicting the thumbs edge case; D-071 needs orphan thumbs handled specs/012-groupes-discussion/spec.md:198
REALITY: numbers pass 50 Mo per video [measured: apps/documents/files.py:39]; 200 Mo per send [measured: apps/documents/files.py:49]; 220MB web limit [measured: deploy/caddy/Caddyfile:31]; 3 workers x 4 threads [measured: Dockerfile:92-93]; 4 MiB open range [measured: apps/documents/ranges.py:17]; 60 characters per group name [measured: apps/chat/models.py:15]; 120 characters per company name [measured: apps/accounts/models.py:232]; upload time on a slow phone network [estimated] apps/documents/files.py:49
REALITY: deferred-asks pass no linked issue; client asks K4, K5 and E6 are summarized in the 2026-12-22 clarifications and all covered specs/018-sous-traitants/spec.md:29
REALITY: pr-count pass no .gstack/ship-policy.json; one PR per lot (project rule) specs/018-sous-traitants/tasks.md:247

`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`

**B. Barrière de complexité** (décisions automatiques sur consigne de la session du lot) :

- Aucune coupe de fonctionnalité proposée (voir « Changements minimaux »).
- **D2 — structure** (question `plan-eng-review-structure`) : A) Original arrangement — module `companies.py` de deux fonctions à côté de `groups.py`, `unique_name` exporté par `groups.py` ; B) Smaller arrangement (recommended) — réconciliation de l'entreprise et passage de nuit dans `groups.py`, `_create` généralisé et privé. Décision automatique → **B) Smaller arrangement** (R1).

**Scope record** : feature answers: none (aucune coupe) ; structure: B + D2 (auto-decided) ; accepted scope: US6 et US7 (spec 012, FR-008, FR-027 à FR-030), US9 (spec 018, FR-031 à FR-033) ; pending remedies: none (R2 à R10 décidés ci-dessous et dans le plan de la spec 012).

**C. Constats du Step 0** :

**S1.** [INFORMATIONAL] (confidence: 7/10) `specs/018-sous-traitants/plan.md:898` — « Module `apps/subcontractors/companies.py`, à côté de `groups.py` » et « partagé avec `groups.py` (`unique_name`) » : module mince de deux fonctions qui importe un interne du groupe du chantier (drapeaux 1 et 7) → R1 (D2, B).

Dispositions : S1 accepté (R1, D2, B). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** : (A, retenue) lien `CompanyGroup` qui garde `access_open` : Fildeau ne change l'état du groupe qu'au changement de l'accès, et l'archivage à la main de la Direction tient (D-513) ; (B) passage de nuit sans état qui recalcule tout : il déferait chaque nuit un archivage à la main, contraire à D-513.

**Drapeaux** : (1) module mince et (7) interne importable — `companies.py` et `unique_name` (R1) ; (5) propriété partagée de l'état « archivé » (la Direction à la main, Fildeau au geste et la nuit) : voulue, réglée par `access_open`, notée ; (6) deux façons d'archiver (`archive` et `linked_archive`) : l'essai de frontière les sépare (A7) ; (8) liste tenue à la main — motif des frontières (A7) ; drapeau 2 : rang 19.

**Constats** (rang 14 ; A2, A3 et A6 : plan de la spec 012) :

**A1.** [CRITICAL] (confidence: 9/10) `specs/018-sous-traitants/plan.md:901` — « crée le groupe manquant si l'accès est ouvert (au nom de `Company.created_by`, entreprises d'avant ce lot) » : par `linked_create`, chaque membre ajouté est prévenu (`apps/chat/services.py:268`–`:269` : `if user.pk != actor.pk:` puis `notify.member_added(group, user, actor)`), avec envoi au téléphone après la validation (`apps/notifications/services.py:133`, fils non démons, `apps/notifications/push.py:282`) : la nuit qui suit la mise en ligne, une fois par entreprise ; le journal inscrit `chat.create` et `chat.member_add` au nom d'une personne qui n'a rien fait (`apps/chat/services.py:414`) ; `linked_create` fait membre l'acteur sans regarder si son compte est actif (`apps/chat/services.py:413`) ; aucun essai prévu ne le verrait → R2 (D3, A).

**A4.** [INFORMATIONAL] (confidence: 8/10) `specs/018-sous-traitants/plan.md:899` — « `update_subcontractor` (ancienne et nouvelle entreprise » et « La réconciliation verrouille la ligne de l'entreprise, puis le groupe » : deux changements croisés au même instant (de A vers B et de B vers A) prennent les verrous des entreprises dans l'ordre inverse : interblocage, PostgreSQL arrête l'un des gestes (erreur pour une personne) → R5 (D6, A).

**A5.** [INFORMATIONAL] (confidence: 7/10) `specs/018-sous-traitants/plan.md:901` — « Une entreprise en erreur n'arrête pas les autres ; le compte rendu donne des nombres » : l'erreur est comptée, le crochet réussit, aucune alerte ne part (`apps/core/management/commands/purge_expired.py:37`) ; le groupe reste ouvert ou fermé à tort sans que personne le sache → R6 (D7, A).

**A7.** [INFORMATIONAL] (confidence: 8/10) `specs/018-sous-traitants/plan.md:902` — « l'essai de frontière … couvre les deux nouveaux » : le motif est une liste tenue à la main (`tests/test_boundaries.py:719`, `\blinked_(create|add|remove)\(`) ; un service lié ajouté plus tard y échapperait → amendement sans question : motif `\blinked_\w+\(` (G18).

Échec réaliste par chemin nouveau : deux comptes de la même entreprise créés ensemble → un seul groupe (déjà au plan) ; changements croisés → les deux aboutissent (R5) ; erreur de la nuit → alerte (R6) ; création de nuit → silencieuse, journal juste (R2) ; fiche enregistrée sans changement → membres réparés (Q3).

Dispositions : A1 accepté (R2, D3, A) ; A4 accepté (R5, D6, A) ; A5 accepté (R6, D7, A) ; A7 amendement.

### 2. Qualité du code

Constats (rang 14 ; Q1, Q2, Q4, Q5, Q7 et Q8 : plan de la spec 012) :

**Q3.** [INFORMATIONAL] (confidence: 9/10) `specs/018-sous-traitants/plan.md:899` — « aussi sans changement : enregistrer la fiche répare un écart », mais `update_subcontractor` rend la main avant tout appel quand rien ne change (`apps/subcontractors/services.py:93`–`:94` : `if not changed:` puis `return []`) → amendement sans question : réconcilier avant ce retour (T070), essai G16.

**Q6.** [INFORMATIONAL] (confidence: 8/10) `specs/018-sous-traitants/spec.md:224` — « Le dernier compte de l'entreprise est désactivé depuis la page des comptes » : impossible, les pages des comptes ne montrent que le personnel (`apps/accounts/views_manage.py:24`–`:25` : 404 pour un sous-traitant) → correction de fait : seulement après un retour arrière vers une version d'avant F11.

**Code commun** : `_create` du groupe du chantier, généralisé pour l'entreprise (R1) : un appelant de plus dans le même module, rien d'exporté.

Dispositions : Q3 amendement ; Q6 correction de fait.

### 3. Tests

Cadre : pytest + pytest-django (PostgreSQL éphémère), vraies transactions pour la concurrence, Playwright pour les E2E, frontières (`tests/test_boundaries.py`).

```
CODE PATHS                                                     USER FLOWS
[+] groups.reconcile_company (geste du bureau)                 [+] Groupe de l'entreprise (US9)
  ├── [GAP] deux changements croisés, vraies transactions,       ├── [GAP] fiche enregistrée sans changement :
  │         les deux aboutissent (G15)                           │         membre manquant remis (G16)
  └── [GAP] update_subcontractor sans changement (G16)           └── [GAP] nuit après la mise en ligne : groupe créé
[+] groups.nightly (crochet purge_expired)                                 sans notification (G14)
  ├── [GAP] création sans notification ni envoi, journal sans auteur,
  │         created_by désactivé non membre (G14)
  └── [GAP] une entreprise en échec : autres traitées, crochet en échec, code 3 (G17)
[+] tests/test_boundaries.py
  └── [GAP] motif \blinked_\w+\( (G18)
```

Manques (rang 14 ; G1 à G13 : plan de la spec 012) : G14 à G18 → T067 (essais d'abord), dans `tests/subcontractors/test_company_groups.py` et `tests/test_boundaries.py`. Tests à retirer : aucun. Plan de tests : écrit hors du dépôt (état local de GStack), une fiche de valeur par cas.

Dispositions : chaque manque devient une exigence de test dans `tasks.md`.

### 4. Performance

Aucun constat propre au rang 14 : le passage de nuit lit un nombre borné de lignes par entreprise (essai déjà au plan). P1 à P3 : plan de la spec 012.

### Outside voice

Ignorée sur consigne de la session du lot (ni voix extérieure ni codex) : aucun constat extérieur, aucune couverture extérieure revendiquée.

### Amendements de la revue (rang 14 ; appliqués au plan, à la spec, à la data-model, aux tâches, aux décisions et à la menace)

- R1 : réconciliation de l'entreprise et passage de nuit dans `groups.py`, `_create` privé ; complément ci-dessus ; D-519 ; tâche T070.
- R2 : création de nuit silencieuse, journal au nom de Fildeau, `created_by` membre seulement si actif ; spec (clarification, scénario 6 de US9, FR-033) ; data-model ; D-514 ; TM-099 ; T067, T069, T070.
- R5 : entreprises d'un geste verrouillées ensemble dans l'ordre des identifiants ; spec (cas limite) ; data-model ; D-519 ; T067, T070.
- R6 : échec de la nuit signalé par le crochet (code 3, alerte) ; spec (cas limite, FR-033) ; data-model ; D-519 ; TM-099 ; T067, T070.
- Sans question : `update_subcontractor` réconcilie avant son retour (Q3 ; spec FR-032 et cas limite ; T070) ; motif des frontières (A7 ; T067) ; cas limite du compte désactivé corrigé (Q6 ; spec).

## Decision ledger (22.12.2026)

Réponses : décisions automatiques de la revue, sur consigne de la session du lot L7 (22.12.2026 : JP injoignable ; prendre l'option recommandée et l'inscrire ici) ; à valider par JP au premier usage (D-514 et D-519 de `docs/project/decisions.md`). Rang 14 ci-dessous ; R3, R4 et R7 à R10 : plan de la spec 012.

### R1: Groupe de l'entreprise dans le module du groupe du chantier
Finding: Step 0 S1, INFORMATIONAL, confidence 7/10, `specs/018-sous-traitants/plan.md:898`
Plan baseline: module `apps/subcontractors/companies.py` de deux fonctions (`reconcile`, `nightly`), `unique_name` importé de `groups.py`
Runtime evidence: `apps/subcontractors/groups.py:72` (`_create` : essais de noms dans des points de sauvegarde, privé), `apps/subcontractors/groups.py:36` (`NAME_TRIES = 50`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 module du groupe de l'entreprise | `companies.py` et `unique_name` exporté (pending) | `companies.py` à part | dans `groups.py`, `_create` généralisé et privé |
Question D2:
D2 — Structure du groupe de l'entreprise. Project: Fildeau, lot L7. ELI10 : le groupe du chantier et celui de l'entreprise se créent de la même façon (nom unique par essais) ; deux fichiers obligent à rendre public ce qui est interne, un seul garde la règle au même endroit. Stakes : un module mince et un interne importé ; rien de visible pour l'utilisateur. Recommendation: B because une seule place pour la création par essais de noms, et rien d'interne exporté. Note: options differ in kind, not coverage.
Header: Structure
Options:
A) Original arrangement
`companies.py` (deux fonctions) à côté de `groups.py` ; `unique_name` exporté par `groups.py`.
B) Smaller arrangement (recommended)
Réconciliation de l'entreprise et passage de nuit dans `groups.py` ; `_create` généralisé, privé ; un module de moins ; effort CC ~5 min.
State: approved
Actual answer: B) Smaller arrangement — décision automatique de la revue, consigne de la session du lot L7 (22.12.2026 : JP injoignable, option recommandée prise et inscrite) ; à valider par JP au premier usage (D-519)
Accepted scope: `reconcile_company(company, *, actor, today=None)` et `nightly(today=None)` dans `apps/subcontractors/groups.py` ; pas de `companies.py` ; T070
History: none

### R2: Groupes d'entreprise créés la nuit sans prévenir personne
Finding: Architecture A1, CRITICAL, confidence 9/10, `specs/018-sous-traitants/plan.md:901`
Plan baseline: la nuit, `linked_create(…)` au nom de `Company.created_by` : chaque membre ajouté prévenu (cloche et téléphone), journal `chat.create` et `chat.member_add` au nom de cette personne, membre même si son compte est désactivé
Runtime evidence: `apps/chat/services.py:258` (`_add` : ligne, appartenance, journal, notification), `apps/chat/services.py:411`–`:414` (`linked_create`), `apps/notifications/services.py:133` (`on_commit(push.start)`), `apps/notifications/push.py:282` (`daemon=False`)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R2 création de nuit | notifications et journal au nom d'une personne (pending) | sans notification, journal Fildeau, membre si actif | telle quelle | aucune création la nuit |
Question D3:
D3 — Groupe d'entreprise créé la nuit. Project: Fildeau, lot L7. ELI10 : la nuit après la mise en ligne, Fildeau crée d'un coup le groupe de chaque entreprise déjà enregistrée ; tel que prévu, chaque membre reçoit une notification sur son téléphone en pleine nuit, et le journal dit qu'une personne du bureau l'a fait pendant qu'elle dormait. Stakes : téléphones qui sonnent la nuit, journal faux (répudiation, TM-099), compte désactivé remis dans un groupe. Recommendation: A because rien ne prévient personne la nuit et le journal dit vrai, sans changer le schéma. Note: options differ in kind, not coverage.
Header: Création de nuit
Options:
A) Création silencieuse (recommended)
`linked_create` sans acteur : lignes et « créé par » au nom de `Company.created_by` (le schéma exige une personne), aucune notification, journal sans auteur, `created_by` membre seulement si son compte est actif ; effort CC ~10 min.
B) Telle quelle
Notifications la nuit, journal au nom de `created_by`.
C) Aucune création la nuit
Groupe au premier geste sur un compte de l'entreprise ; les entreprises d'avant le lot restent sans groupe jusque-là (contraire à D-514).
State: approved
Actual answer: A) Création silencieuse — décision automatique de la revue, consigne de la session du lot L7 (22.12.2026 : JP injoignable, option recommandée prise et inscrite) ; à valider par JP au premier usage (D-514)
Accepted scope: `linked_create` à acteur facultatif (`apps/chat/services.py`) ; création de nuit dans `nightly` ; essai G14 dans `tests/subcontractors/test_company_groups.py` ; spec (clarification, scénario 6, FR-033) ; T067, T069, T070
History: none

### R5: Deux entreprises verrouillées dans le même ordre
Finding: Architecture A4, INFORMATIONAL, confidence 8/10, `specs/018-sous-traitants/plan.md:899`
Plan baseline: ancienne puis nouvelle entreprise verrouillées l'une après l'autre
Runtime evidence: `apps/subcontractors/services.py:84` (`update_subcontractor`, compte verrouillé d'abord) ; deux transactions qui prennent A puis B et B puis A : interblocage, PostgreSQL en arrête une
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R5 verrous des entreprises | ancienne puis nouvelle (pending) | ensemble, dans l'ordre des identifiants | tel quel |
Question D6:
D6 — Ordre des verrous des entreprises. Project: Fildeau, lot L7. ELI10 : deux personnes du bureau déplacent au même instant un compte de A vers B et un autre de B vers A ; chacune tient une entreprise et attend l'autre ; la base en arrête une, qui voit une erreur. Stakes : rare, mais erreur et geste à refaire. Recommendation: A because le même ordre partout empêche l'interblocage, et un essai le prouve. Note: options differ in kind, not coverage.
Header: Verrous
Options:
A) Verrou commun ordonné (recommended)
Les entreprises du geste verrouillées en une lecture (`select_for_update`, ordre des identifiants), avant tout groupe ; effort CC ~5 min.
B) Tel quel
Ancienne puis nouvelle entreprise.
State: approved
Actual answer: A) Verrou commun ordonné — décision automatique de la revue, consigne de la session du lot L7 (22.12.2026 : JP injoignable, option recommandée prise et inscrite) ; à valider par JP au premier usage (D-519)
Accepted scope: `reconcile_company` (R1) et `update_subcontractor` ; essai G15 (vraies transactions) ; spec (cas limite) ; data-model ; T067, T070
History: none

### R6: Échec de la nuit signalé par l'alerte
Finding: Architecture A5, INFORMATIONAL, confidence 7/10, `specs/018-sous-traitants/plan.md:901`
Plan baseline: erreurs comptées au compte rendu, crochet réussi
Runtime evidence: `apps/core/management/commands/purge_expired.py:37`–`:59` (crochet en échec → code 3, alerte ; journal : application et type d'erreur, D-273), `deploy/systemd/fildeau-backup.service:16` (échec de la purge sans effet sur la sauvegarde), `apps/subcontractors/apps.py:33` (crochet actuel : appareils des accès terminés)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R6 erreur de la nuit | comptée, aucune alerte (pending) | crochet en échec après les autres, alerte | tel quel |
Question D7:
D7 — Une erreur de la nuit doit-elle alerter ? Project: Fildeau, lot L7. ELI10 : si le passage de la nuit échoue pour une entreprise, personne ne le sait : son groupe reste ouvert ou fermé à tort. Stakes : état faux du groupe, découvert par hasard. Recommendation: A because l'alerte de l'effacement existe déjà (code 3) et les autres entreprises sont quand même traitées. Note: options differ in kind, not coverage.
Header: Alerte de la nuit
Options:
A) Échec signalé (recommended)
Chaque entreprise dans sa transaction ; après toutes, le crochet lève si l'une a échoué : `purge_expired` sort avec le code 3, l'alerte part ; les appareils des accès terminés passent d'abord ; effort CC ~5 min.
B) Tel quel
Nombres au compte rendu seulement.
State: approved
Actual answer: A) Échec signalé — décision automatique de la revue, consigne de la session du lot L7 (22.12.2026 : JP injoignable, option recommandée prise et inscrite) ; à valider par JP au premier usage (D-519)
Accepted scope: `nightly` (`groups.py`) et crochet de `apps/subcontractors/apps.py` ; essai G17 ; spec (cas limite, FR-033) ; data-model ; runbook (T071) ; T067, T070
History: none

Approval readiness: PASS — R1 à R10 vérifiés (décisions automatiques D2 à D11 du 22.12.2026, consigne de la session du lot ; R3, R4 et R7 à R10 dans le plan de la spec 012) ; amendements sans question nécessaires à un contrat approuvé (A6, A7, Q1, Q3, P3) ou corrections de faits (Q6, Q7, Q8).

## Revue du 22.12.2026 : sorties

### NOT in scope
- Gestion à la main des comptes sous-traitants du groupe de l'entreprise : automatique (FR-032) ; les employés s'y gèrent à la main.
- Nom du groupe qui suivrait un renommage de l'entreprise : non (FR-031).
- Nouvel écran : aucun ; le groupe paraît dans « Groupes de discussion ».

### What already exists
Voir le Step 0 (tableau des réutilisations). Aucune extraction de code commun hors du module : la création par essais de noms du groupe du chantier sert aussi l'entreprise (R1).

### Diagrams
```
Geste du bureau (création, fiche, fin d'accès)         Nuit (purge_expired, crochet de subcontractors)
  compte verrouillé                                       appareils des accès terminés
  entreprises du geste verrouillées ensemble,             pour chaque entreprise qui a un sous-traitant,
    ordre des identifiants (R5)                             dans sa transaction :
  reconcile_company :                                       sans groupe, accès ouvert ─► création silencieuse
    voulus = sous-traitants actifs de l'entreprise            (lignes au nom de created_by, journal Fildeau, R2)
    sans groupe, accès ouvert ─► création (acteur)          accès changé ─► archivé ou réactivé sans acteur
    voulus ajoutés, partis retirés                          membres inchangés
    accès changé ─► archivé (ligne) ou réactivé            erreur ─► notée, suite ; à la fin, crochet en échec
    lien.access_open = accès vu                               ─► code 3, alerte de l'effacement (R6)
  update_subcontractor : réconcilie avant if not changed (Q3)
```
Diagramme en commentaire dans le code : `apps/subcontractors/groups.py` (ordre des verrous, création de nuit).

### Failure modes
| Chemin | Échec réaliste | Test | Traitement | Visible |
|---|---|---|---|---|
| Nuit | groupe d'une entreprise d'avant le lot | `tests/subcontractors/test_company_groups.py` (G14) | création silencieuse (R2) | groupe dans la liste, sans notification |
| Geste | changements d'entreprise croisés | `tests/subcontractors/test_company_groups.py` (G15) | verrous ordonnés (R5) | sans objet (avant : erreur pour une personne) |
| Nuit | erreur pour une entreprise | `tests/subcontractors/test_company_groups.py` (G17) | crochet en échec après les autres (R6) | alerte de l'effacement |
| Geste | fiche enregistrée sans changement | `tests/subcontractors/test_company_groups.py` (G16) | réconciliation avant le retour (Q3) | membre remis |
| Geste | deux comptes de la même entreprise créés ensemble | `tests/subcontractors/test_company_groups.py` (déjà au plan) | verrou de l'entreprise | un seul groupe |

Critical gaps: 2 dans le plan relu (A1 ici, A2 dans le plan de la spec 012 : sans essai, sans traitement, silencieux) ; fermés par R2 et R3, avec les essais G14, G5 et G6.

### Worktree parallelization strategy
Deux lanes pour le lot : A, rang 19 (vidéos puis pouce) ; B, rang 14 (groupe de l'entreprise). Conflits : `apps/chat/services.py` et la seule migration `chat.0002` (types des fichiers, `archived_by`, `ThumbsUp`). Ordre : une seule session écrit pour le lot ; B après la migration de A (tableau des dépendances : plan de la spec 012).

## Implementation Tasks (22.12.2026)
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports par défaut (fonctionnalité ~30x, tests ~50x, architecture ~5x). Rang 14 ici (T8 à T12) ; rang 19 (T1 à T7) : plan de la spec 012.

- [ ] **T8 (P1, human: ~3h / CC: ~15min)** — chat et sous-traitants (nuit) — Création de nuit silencieuse, journal au nom de Fildeau
  - Surfaced by: Architecture A1 (R2)
  - Files: `apps/chat/services.py`, `apps/subcontractors/groups.py`, `tests/subcontractors/test_company_groups.py`
  - Verify: `pytest tests/subcontractors/test_company_groups.py -q`
- [ ] **T9 (P1, human: ~2h / CC: ~10min)** — sous-traitants (verrous) — Entreprises d'un geste verrouillées ensemble, dans l'ordre des identifiants
  - Surfaced by: Architecture A4 (R5)
  - Files: `apps/subcontractors/groups.py`, `apps/subcontractors/services.py`, `tests/subcontractors/test_company_groups.py`
  - Verify: `pytest tests/subcontractors/test_company_groups.py -q` (vraies transactions)
- [ ] **T10 (P1, human: ~1h / CC: ~5min)** — sous-traitants (nuit) — Échec signalé par le crochet, code 3
  - Surfaced by: Architecture A5 (R6)
  - Files: `apps/subcontractors/apps.py`, `apps/subcontractors/groups.py`, `tests/subcontractors/test_company_groups.py`
  - Verify: `pytest tests/subcontractors/test_company_groups.py -q`
- [ ] **T11 (P2, human: ~1h / CC: ~5min)** — sous-traitants (module) — Réconciliation dans `groups.py`, appel avant `if not changed`
  - Surfaced by: Step 0 S1 (R1), Qualité du code Q3
  - Files: `apps/subcontractors/groups.py`, `apps/subcontractors/services.py`, `tests/subcontractors/test_company_groups.py`
  - Verify: `pytest tests/subcontractors -q`
- [ ] **T12 (P2, human: ~30min / CC: ~5min)** — frontières — Motif `\blinked_\w+\(`
  - Surfaced by: Architecture A7
  - Files: `tests/test_boundaries.py`
  - Verify: `pytest tests/test_boundaries.py -q`

Ces tâches sont reprises dans `tasks.md` (Spec Kit possède la liste ; ce tableau en donne l'origine) : T8 → T067, T069, T070 ; T9 → T067, T070 ; T10 → T067, T070 ; T11 → T070 ; T12 → T067. Liste JSONL des tâches pour `/autoplan` : not persisted (la consigne de la session du lot ne permet d'écrire que les documents nommés).

### Unresolved decisions
Aucune : chaque question de cette revue a une réponse (décisions automatiques de la revue sur consigne de la session du lot, à valider par JP au premier usage).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 7 issues found (rangs 14 et 19 ; A1, A4, A5 et A7 ici)
- Code Quality Review: 8 issues found (Q3 et Q6 ici)
- Test Review: diagram produced, 18 gaps identified (G14 à G18 ici)
- Performance Review: 3 issues found (tous au rang 19)
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de `TODOS.md` ; aucune suite nouvelle)
- Failure modes: 2 critical gaps flagged (fermés par R2 et R3)
- Unresolved decisions: 0 in this review
- Outside voice: skipped (forbidden by the calling session) ; outside coverage none
- Parallelization: 2 lanes, 0 parallel / 2 sequential
- Lake Score: 0/0 = answers picking a 10/10 option / answers scored for Completeness (options différentes par nature, aucune notée en complétude)

Suppressed findings: none au rang 14 (un constat écarté au rang 19 : plan de la spec 012).

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex / native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 2 | skipped (22.12.2026, forbidden by the calling session) ; unavailable (19.12.2026, native fallback stopped when the five-minute timer finished first) | 0 findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 2 | ISSUES OPEN | 36 issues, 2 critical gaps (22.12.2026, ranks 14 and 19, both closed in the plan by R2 and R3) ; 80 issues, 0 critical gaps (19.12.2026) |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** 22.12.2026 — outside voice and codex skipped on the calling session's instruction; no outside findings and no outside coverage claimed. 19.12.2026 — codex, plan-review phase — not installed (unavailable); native Claude subagent fallback launched in the background and stopped when the five-minute timer finished first, without a report; no outside findings and no outside coverage claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (22.12.2026: 36 findings for ranks 14 and 19, 2 critical gaps closed in the plan by R2 and R3, decisions R1 to R10 taken by auto-decision of the reviewer on the lot session's instruction, to be validated by JP at first use (D-514 to D-519); 19.12.2026: 80 findings, decisions R1 to R8 and test gaps tied to tasks T1–T13) — eng review required

- **Revue du code avant la PR (`/gstack-review` en ligne, 20.12.2026, branche fusionnée avec `main` 4cda791 en 67a94e1)** : aucun défaut ouvert. Fusion vérifiée : dans `apps/worksites/files.py`, le contrôle du sous-traitant (chantier terminé ou facturé) vient après `locked_open` et avant `check_step` de F7 ; l'historique de la fiche n'est construit que pour le bureau (`office_panel`) ; les alertes des véhicules de F12 vont à la Direction seule ; migrations `worksites.0002_finance` puis `0003_step_announced_end` puis `subcontractors.0001` (aucune migration manquante). Défaut trouvé à la fusion et corrigé avant la revue (test vu en échec d'abord) : les travaux supplémentaires de F7 (texte et lien d'ajout) paraissaient sur la fiche du sous-traitant ; ils lui sont cachés, l'ajout reste refusé par la liste fermée (403). Audit des cas limites en ligne : rien de neuf. Voix extérieure : codex absent. Le contrôle du contrat de la revue n'a pas retrouvé les deux lignes du rapport dans le journal de la session (texte non conservé par l'application de bureau après un résultat d'outil) : conclusion reportée ici.
- **Revue de sécurité dédiée (`/security-review`, 20.12.2026, code de production depuis 4cda791)** : aucune vulnérabilité au-dessus du seuil de confiance (aucun constat à filtrer). Chemins suivis : liste fermée après la double authentification (403 identique pour une adresse inconnue, un objet absent ou étranger) ; contrôle de l'objet dans chaque route ouverte (chantiers, étapes, retraits, documents montrés à l'équipe sans prix, rien d'ajouté sur un chantier terminé ou facturé) ; groupe lu depuis l'arrivée sur tous les chemins de lecture et pour les fichiers ; fin d'accès à chaque requête, à la connexion et sur la connexion en attente du code ; double authentification due dès la première page ; aucun rôle ni droit pris d'un formulaire, contrainte en base ; notifications des seuls groupes ; aucun `mark_safe`, SQL brut ni sous-processus ajouté. Remarques sans défaut : les photos d'un travail supplémentaire restent dans l'onglet « Photos » du sous-traitant (le travail fait, sans prix ni texte du travail, comme chez le technicien) ; le bureau peut réinitialiser mot de passe et double authentification (prévu par la spécification, au journal).

NO UNRESOLVED DECISIONS
