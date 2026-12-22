# Implementation Plan: Suivi financier des chantiers

**Branch**: `f7-suivi-financier` (lot F7 ; dossier `specs/020-suivi-financier/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/020-suivi-financier/spec.md` (clarifiée : D-330 à D-334)

## Summary

Le lot ajoute à l'app `worksites` ce qu'il faut pour savoir ce que rapporte un chantier et ce qu'il reste à facturer :

- les travaux supplémentaires, notés par l'équipe (description dictée ou écrite, étape, photos) et classés par le bureau « À facturer » ou « Non facturable » ;
- les acomptes (montant, date, référence bexio en simple texte) et le reste à facturer sur le devis ;
- un budget d'heures facultatif, comparé aux heures du chantier du lot F6 ;
- la rentabilité, pour la Direction seulement, avec un coût horaire moyen réglé dans Paramètres ;
- un récapitulatif de fin de chantier, imprimable, et des nombres de travaux supplémentaires dans « À facturer ».

Tout reste dans `apps/worksites` (D-335) : une migration additive `worksites/0002` (D-336), un champ `minutes` ajouté au registre des heures du lot F6 (D-337), des calculs purs en `Decimal` (D-338), un seul fournisseur enrichi pour « À facturer » (D-339). Aucune notification, aucune migration dans les autres apps, aucune tâche ni aucun réglage du serveur : rien à faire sur le serveur pour ce lot.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: aucune nouvelle.

**Storage**: PostgreSQL 18. Une migration, compatible avec la version en service (D-071 ; contrôle partagé `apps/core/migration_safety.py`) :

- `worksites/0002` : trois tables (`ExtraWork`, `Deposit`, `LabourCost`), deux champs facultatifs (`Worksite.hours_budget`, `Photo.extra_work`), des contraintes de contrôle ;
- aucune autre branche en cours ne touche aux migrations de `worksites` (vérifié le 19.12.2026 sur toutes les branches : seule `0001_initial` existe) ; si une autre arrive avant, la nôtre est régénérée par `makemigrations` sur le modèle fusionné, jamais renommée à la main.

Aucune migration dans `notifications` (la place `0008` reste libre, aucun type nouveau : D-330), `interventions`, `timesheets` ni `core`.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère.

- Calculs purs, dont les cas fictifs du critère SC-001 et les arrondis.
- Saisie suisse des montants : formes admises et refusées.
- Intégration : noter, classer, retirer, acomptes, budget, coût horaire, récapitulatif, « À facturer ».
- Refus de droits par rôle et par adresse ; objets d'un autre chantier (404).
- Fuites : chaque page servie au terrain relue pour les mots du lot, les valeurs machine des états (`to_classify`, `billable`, `not_billable`, `after_invoice`, classes `fin-` d'état) et des montants distinctifs écrits de toutes les manières suisses ; contexte du Bureau sans rentabilité ni coût horaire ; historique du chantier sans coût horaire.
- Concurrence : classement ou acompte contre saisie de la référence de facture ; deux classements ; double retrait ; deux premiers réglages du coût horaire.
- Migrations, et l'état de la version en service relu (`tests/test_data_intact.py`).
- Nombre de requêtes épinglé : fiche avec 50 travaux et 20 acomptes, récapitulatif, « À facturer » avec 20 chantiers terminés ; tableau de bord inchangé.

Playwright au téléphone (390 × 844) et au bureau (1280 × 800), avec axe. Aucun défilement horizontal à 320 px, avec le pire cas fixe : un mot de 30 lettres (« W » puis 29 « m ») dans une description, une référence d'acompte et un nom, en polices de la CI (image `fildeau-dev-cifonts`).

**Target Platform**: serveur Linux (image distroless) ; navigateurs de bureau et mobiles récents.

**Project Type**: application web serveur (rendu HTML, HTMX seulement là où il sert déjà).

**Performance Goals**:

- Fiche d'un chantier : un nombre fixe de requêtes de plus pour les travaux supplémentaires, leurs photos, les acomptes et le coût horaire, quel que soit leur nombre ; les heures viennent du calcul que le panneau fait déjà (lot F6).
- « À facturer » : une requête groupée de plus pour les nombres de travaux de tous les chantiers terminés, calculée au rendu de sa boîte : le tableau de bord, qui appelle le même fournisseur, n'en paie pas la requête (revue, constat 4.1).
- Fiche avec 50 travaux et 20 acomptes, récapitulatif, « À facturer » avec 20 chantiers terminés : chacun en moins de 2 s sur l'instance locale (SC-008).

**Constraints**:

- CSP stricte : aucun style ni script en ligne (le bouton « Imprimer » passe par un gestionnaire nouveau `[data-print]` de `core/shell.js`).
- Classes nouvelles préfixées `fin-` ; aucune classe partagée renommée ; `site.css` partagé, ajouts groupés sous les classes `fin-`.
- Lots en parallèle : en-tête de `base.html` intouché (défauts confiés au lot look-c) ; F9 touche aussi `apps/worksites/views.py`, `detail.html` (onglet « Étapes ») et `apps/core/sections.py` : conflits attendus, résolus par le dernier arrivé.
- Déploiement sans coupure (D-071).
- Aucune donnée réelle ni nom du client dans le dépôt, les tests ou les captures.
- Un technicien ne reçoit jamais de montant, de prix, d'acompte, de budget, de classement, de rentabilité, de coût horaire ni « À facturer » (FR-020) ; le Bureau jamais la rentabilité ni le coût horaire (FR-019).

**Scale/Scope**:

- Quelques dizaines de chantiers par an, quelques travaux supplémentaires et acomptes chacun.
- 7 adresses nouvelles ([contracts/routes.md](contracts/routes.md)).
- 6 pages existantes retouchées : fiche d'un chantier (rangée d'actions, onglet « Étapes », panneau du bureau), modification de la fiche, « À facturer », onglets de Paramètres, retrait d'une étape, photos d'un chantier.

## Constitution Check

- **I. Produit vérifiable** : chaque histoire a son test indépendant ; les critères du lot (travail « À facturer » dans le récapitulatif et dans « À facturer », rentabilité exacte sur un cas fictif, droits du technicien et du Bureau) sont des tests automatiques ; planches côte à côte regardées avant d'en parler. ✅
- **II. Simplicité et réversibilité** : tout dans l'app des chantiers, aucune app nouvelle ; aucun total stocké, tout se calcule ; migration additive que la version précédente ignore ; aucune tâche ni aucun réglage du serveur. ✅
- **III. Sécurité et confidentialité** :
  - chaque vue déclare sa politique ; objets filtrés par chantier visible (404 ailleurs) ; geste interdit : 403 ;
  - contexte du terrain sans état, montant, acompte ni budget ; rentabilité calculée seulement pour la Direction ; journal du coût horaire à part ;
  - montants validés par le formulaire et par la base ; calculs en `Decimal` ;
  - photos : mêmes contrôles que celles du chantier (D-227) ;
  - menaces TM-080 à TM-084. ✅
- **IV. Tests et CI** : tests d'abord pour les calculs, les règles d'état et les droits ; négatifs pour chaque adresse ; pire cas fixe à 320 px ; Gitleaks, Bandit, ruff, recherche des noms réels et contrôles du socle avant le premier envoi. ✅
- **V. Chaîne de production** : aucune dépendance nouvelle ; une PR, fusion automatique après revue GStack et CodeQL lu (D-078). ✅
- **VI. Exploitation et données** :
  - rien ne s'efface (B-77) : retraits doux, tout au journal ; conservation comme le dossier du chantier (D-199) ;
  - aucune donnée de démonstration sur le dev partagé (les données fictives vont à la préproduction et à l'instance locale) ;
  - aucune étape du serveur. ✅
- **VII. Responsabilité humaine** : décisions D-330 à D-339 « à valider au premier usage » ; aucun appel à bexio, aucune facture dans Fildeau ([F200]). ✅
- **VIII. Connaissances versionnées** : décisions, menaces, contrôles, look, backlog, architecture et `current.md` mis à jour, avec le relevé de la mise en ligne D-078 de la PR 53. ✅

## Design

### Couches (D-335, research.md R1)

- `apps/worksites/models.py` : `ExtraWork`, `Deposit`, `LabourCost` ; `Worksite.hours_budget` ; `Photo.extra_work`.
- `apps/worksites/extras.py` : noter un travail avec ses photos (réduction des photos du lot F5), classer, retirer ; chaque geste verrouille le chantier puis lit son état.
- `apps/worksites/finance.py` : acomptes (ajouter, retirer), coût horaire (lire, régler), calculs purs (R4), construction de la carte « Suivi financier » et du récapitulatif.
- `apps/worksites/forms.py` : champ `AmountField` (saisie suisse, champ texte `inputmode="decimal"`), commun aux acomptes, au coût horaire et au montant du devis ; aucun `money.py` (revue, D2). Les montants s'écrivent « CHF » suivi de `floatformat:"2g"`, comme le devis du lot F5 : « CHF 12 000,00 » (revue, R3).
- `apps/worksites/views_finance.py` : les sept adresses ; `urls.py` et `urls_cost.py`.
- Lu sans changement de frontière : `apps.interventions.models.duration_label` (écriture des heures), `apps.worksites.hours` (heures du lot F6, avec `minutes` en plus, D-337).

### Travaux supplémentaires (US1, US2 ; D-330, D-331)

- **Noter** : formulaire d'une observation (`PhotosMixin`, étape facultative, description de 2 000 caractères au plus) ; `extras.add` crée le travail, puis ses photos (`Photo.extra_work`, étape du travail), et l'inscrit au journal (type `worksite` du chantier, champ `extra:<id>`, comme ses photos et observations : revue, constat 1.1) ; `after_invoice` vrai si le chantier est facturé à cet instant.
- **Liste** : `sheets.sheet` lit les travaux non retirés (une requête) et range leurs photos (déjà lues avec celles du chantier) ; pour le terrain, une vue réduite `ExtraWorkView` sans état ; pour le bureau, `OfficeExtraWorkView` avec état, « Noté après la facture » et gestes permis.
- **Classer** : POST `state=billable|not_billable` ; `extras.classify` refuse sur un chantier annulé ou facturé (message qui explique comment rouvrir la facturation) ; même état : rien.
- **Retirer** : son auteur si « À classer » et le chantier non annulé (ensuite, « Ce travail ne peut plus être retiré : demandez au bureau. », sans état : D-330), le bureau si le chantier n'est ni annulé ni facturé ; ses photos restent photos du chantier (onglet « Photos », vignettes de son étape), retirables une par une, comme celles d'une observation retirée (`files.remove_observation`) : le retrait du travail n'efface aucun fichier (revue, R1).
- **Étape** : `services.remove_step` refuse aussi une étape qui a un travail non retiré (`STEP_USED` élargi). Les photos d'un travail portent son étape : elles comptent comme photos de l'étape (`step_has_photo`) et s'affichent dans ses vignettes.
- **Aucune notification** (D-330) : la carte du bureau compte les travaux « À classer ».

### Acomptes, reste à facturer, budget (US4, US5 ; D-332, D-333)

- **Acompte** : formulaire `DepositForm` (`AmountField` de 0.01 à 9 999 999 999.99, date proposée aujourd'hui, ni future ni avant 2000, référence de 50 caractères) ; `finance.add_deposit` et `finance.remove_deposit` refusent sur un chantier annulé ou facturé ; journal au type `worksite` du chantier, champ `deposit:<id>` (revue, constat 1.1).
- **Budget** : champ « Budget d'heures (facultatif) » de `WorksiteForm` (entier de 1 à 99 999) ; `services.update_worksite` le suit au journal comme les autres champs (`WORKSITE_FIELDS`, `FIELD_NAMES`).
- **Montant du devis** : `quote_amount` passe à `AmountField`, avec le contrat de non-régression de R2 (revue) : vide, « 0 », « 48763.20 » et « 48763 » admis comme avant ; mêmes bornes (0 à 9 999 999 999.99, deux décimales au plus) ; « -1 » refusé avec « Le montant du devis ne peut pas être négatif. » ; la fiche réaffiche le montant enregistré ; journal du champ inchangé.

### Rentabilité et coût horaire (US6 ; D-334, D-337, D-338)

- `finance.profitability(quote, minutes, rate)` (R4) ; appelée seulement si `user.allows("direction")` ; sinon la carte reçoit `profit=None` et aucun montant du coût horaire. Heures absentes (relevé ou `minutes` à `None`) : « Heures pas disponibles », ni rentabilité ni comparaison au budget (revue, constat 1.4).
- Onglet « Coût horaire » (`/reglages/cout-horaire/`, politique `direction`) : montant actuel, dernier réglage, changements passés (journal `labour_cost`, lu seulement ici) ; ajouté à `TABS["settings"]` et à `EXACT` dans `apps/core/sections.py`, et vérifié par `COST_LINKS` dans `tests/test_boundaries.py` (revue, constat 1.6). Réglage : `get_or_create(pk=1, defaults=…)` au premier, sinon `select_for_update().get(pk=1)` avant de lire l'ancien montant ; journal seulement d'un changement (revue, constat 1.3).
- `WorksiteHours.minutes` (`int | None`, `None` par défaut) : rempli par `apps/timesheets/sites.py` avec le total arrondi déjà calculé, le même que `total`.

### Récapitulatif et « À facturer » (US3 ; D-331, D-339)

- `/chantiers/<numéro>/recapitulatif/`, politique `office` : servi pour un chantier « Terminé » ou « Facturé » (`states.summary`) ; sinon retour à la fiche avec « Le récapitulatif se fait à la fin du chantier : toutes ses étapes doivent être terminées. »
- Contenu : chantier (numéro, nom, lieu, client, période, devis), travaux « À facturer » (description, date, auteur, étape, photos), « Non facturable », « À classer » signalés (« Noté après la facture » s'il y a lieu), acomptes, total, reste à facturer sur le devis ; jamais la rentabilité.
- Impression : la feuille `@media print` commune ; bouton « Imprimer » (`data-print`, gestionnaire nouveau de `core/shell.js` ; sans JavaScript, l'impression du navigateur suffit).
- « À facturer » : `provider.Provider.office` lit les nombres par état pour les chantiers terminés en une requête groupée et les passe aux cartes de `_to_invoice_box.html` (« 1 travail supplémentaire à facturer », « 2 à classer ») ; nombres calculés au rendu de la boîte seulement (le tableau de bord appelle le même fournisseur sans l'afficher, constat 4.1) ; la ligne mène toujours à la fiche et le lien « Récapitulatif » la suit dans le même élément de liste, jamais dedans (constat 2.3).
- **Notés après la facture** (analyse de cohérence, D-331) : « À facturer » montre à part les chantiers facturés qui ont un travail noté après la facture encore « À classer », lus dans la même requête groupée, au rendu de la boîte ; chacun mène à sa fiche ; le compteur du tableau de bord ne les compte pas.

### Écrans (research.md R7)

- **Fiche** : quatrième tuile « Travaux supplémentaires » (bleue, icône nouvelle `i-plus-square` « plus dans un carré », maquette s1-10 ; libellé coupé par un trait d'union conditionnel, « supplé\u00admentaires », pour tenir à 320 px : constat 2.5), au téléphone et au bureau, sauf chantier annulé ; bloc « Travaux supplémentaires (n) » dans l'onglet « Étapes », après les observations du chantier.
- **Panneau du bureau** : sous-bloc « Suivi financier » après « Heures jusqu'à maintenant » : devis ; acomptes (liste, total, « Ajouter un acompte », « Retirer ») ; reste à facturer ; budget (si fixé) ; nombres de travaux par état ; lien « Récapitulatif » ; pour la Direction : rentabilité et son détail, ou ce qui manque, avec un lien vers « Coût horaire ».
- **Pages nouvelles** : formulaire d'un travail supplémentaire (comme une observation), formulaire d'un acompte, récapitulatif, onglet « Coût horaire » ; style « Noir Premium » des pages déjà faites ; classes `fin-`.
- **Accessibilité** : états écrits, jamais la couleur seule ; cibles de 44 px au téléphone ; libellés des boutons explicites (« Classer « À facturer » : <début de la description> » pour les lecteurs d'écran).

### Droits et menaces (TM-080 à TM-084)

| Menace | Parade | Preuve |
|---|---|---|
| TM-080 Fuite au terrain : état d'un travail, montants, acomptes, budget, « À facturer » | contexte du terrain construit sans ces valeurs ; adresses du bureau à politique `office` | tests de fuite sur chaque page servie au terrain (mots du lot, montants distinctifs, valeurs machine des états), 403 sur chaque adresse du bureau |
| TM-081 Fuite au Bureau : rentabilité, coût horaire | calcul seulement pour la Direction ; journal `labour_cost` lu seulement par l'onglet de la Direction ; récapitulatif sans rentabilité | test du contexte du Bureau, test de l'historique, 403 sur l'onglet |
| TM-082 Gestes interdits et objets d'un autre chantier | politique par vue ; objets lus dans le chantier visible | tests 403 et 404 par rôle, travail et acompte d'un autre chantier |
| TM-083 Montants faux : négatif, nul, énorme, trois décimales, forme ambiguë | `AmountField` (champ texte, lecture sur le serveur), bornes, contraintes de la base ; `Decimal` et arrondi écrit | tests des formes admises et refusées, test de la base (contrainte) |
| TM-084 Course avec la facture, double envoi | verrou du chantier avant la lecture de son état ; gestes idempotents | tests de concurrence (deux connexions) et de répétition |

## Project Structure

### Documentation (this feature)

```text
specs/020-suivi-financier/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/routes.md
├── checklists/requirements.md
└── tasks.md            (/speckit-tasks)
```

### Source Code (repository root)

```text
apps/worksites/
├── models.py              ExtraWork, Deposit, LabourCost ; Worksite.hours_budget ; Photo.extra_work
├── migrations/0002_finance.py
├── extras.py              nouveau : noter, classer, retirer
├── finance.py             nouveau : acomptes, coût horaire, calculs, carte, récapitulatif
├── forms.py               AmountField, ExtraWorkForm, DepositForm, LabourCostForm ; hours_budget ; quote_amount
├── services.py            remove_step élargi ; hours_budget au journal
├── sheets.py              travaux de la fiche, carte du panneau, historique élargi
├── provider.py            nombres de « À facturer »
├── hours.py               WorksiteHours.minutes
├── views.py               contexte de la fiche
├── views_finance.py       nouveau : les sept adresses
├── urls.py, urls_cost.py  adresses (urls_cost.py nouveau)
├── management/commands/seed_demo_worksites.py   données fictives du lot
└── templates/worksites/   detail.html, _office_panel.html, _to_invoice_box.html,
                           _extras.html, _finance_card.html, extra_form.html,
                           deposit_form.html, recap.html, cost_settings.html (nouveaux)
apps/timesheets/sites.py   minutes du total
apps/core/sections.py      onglet « Coût horaire »
apps/core/static/core/     site.css (classes fin-, icône i-plus-square), shell.js (gestionnaire du bouton « Imprimer »)
config/urls.py             inclusion de urls_cost
tests/worksites/           test_finance_rules.py, test_amounts.py, test_extras.py,
                           test_deposits.py, test_finance_views.py, test_finance_access.py,
                           test_recap.py, test_labour_cost.py (nouveaux) ; test_billing.py, test_steps.py,
                           test_provider.py, test_views_office.py, test_office_gestures.py retouchés
tests/timesheets/          minutes du total
tests/test_boundaries.py   COST_LINKS (onglet « Coût horaire »)
tests/e2e/test_finance.py  parcours au téléphone et au bureau, 320 px, axe
```

## Rollout

- **Migration** : `worksites/0002`, additive, contrôlée en CI et à la répétition du déploiement (code 10 si elle ne l'était pas).
- **Données** : aucune reprise ; aucun coût horaire réglé au départ (la rentabilité le dit) ; aucun budget ; les chantiers existants n'ont ni travail ni acompte.
- **Serveur** : aucune étape (aucune tâche, aucun minuteur, aucun réglage).
- **Préproduction** : `seed_demo_worksites` y ajoute les données fictives du lot à la prochaine remise à neuf.
- **Retour arrière** : la version précédente ignore les tables et colonnes nouvelles ; les travaux et acomptes saisis restent en base et réapparaissent avec la version suivante ; pendant un retour arrière, l'ancienne version peut retirer une étape qui porte un travail : le travail garde son étape retirée, écrite comme telle (analyse de cohérence).
- **Livraison** : une PR, revue GStack propre, CodeQL lu, branche à jour avec `main`, fusion automatique en commit de fusion (D-078), mise en ligne automatique après la CI de `main`.

## Complexity Tracking

Aucune exception à la constitution.

## Revue technique GStack (plan-eng-review, 19.12.2026)

Cible fixe : `specs/020-suivi-financier/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md` et `quickstart.md`), nommée dans l'appel de la revue. Fichier de rapport : ce plan. Le code du lot F6 se lit sur la branche elle-même depuis la fusion de `main` (`0cc0181`, PR 53 fusionnée en `811a4c4`). Consigne du lot (session principale, 19.12.2026) : JP injoignable, l'agent prend les options recommandées sans poser de question et les consigne ici ; chaque choix ci-dessous est une décision automatique autorisée, « à valider au premier usage ».

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : recherches par l'outil WebSearch de l'hôte (deux requêtes, résultats traités comme non fiables, sources citées au Step 0).
- Design doc et plan CEO : aucun (`No design doc found`, `No CEO plan found`). **D1** (offre de /office-hours) : A) lancer /office-hours, B) passer. Décision automatique autorisée → **B) Skip** : la spécification, ses clarifications (D-330 à D-334) et le message de la session principale tiennent lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours.
- Leçons antérieures (10 chargées), appliquées plus bas :
  - **Prior learning applied: tile-grid-column-shift-overflow (confidence 9/10, from 2026-12-19)** : constat 2.5 ;
  - **Prior learning applied: migration-number-taken-by-sibling-branch (confidence 9/10, from 2026-12-19)** : prémisse P1, `worksites/0002` libre sur toutes les branches.
  - Sans effet ici : `quick-links-no-dedupe` (aucune tuile d'accès rapide nouvelle), `shared-extensions-feeds-db-constraints` (aucun type de fichier nouveau), `notification-kind-read-in-four-places` (aucun type de notification, D-330).
- Historique des chemins touchés : chantiers (`5211e76`, `2a13c2c`, lot F5), heures d'un chantier (`fa42a20`, lot F6), look du tableau de bord (`288fb76`) ; aucun retour arrière (`git log --grep=revert`). Chemins futurs (`extras.py`, `finance.py`, `views_finance.py`, `urls_cost.py`, gabarits nouveaux) : `not available`. `origin/main` relu le 19.12.2026 : `811a4c4`, la base de la branche.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Verrou du chantier avant la lecture de son état | `_locked` (`select_for_update`) | `apps/worksites/services.py:67` |
| Photos réduites, rattachées, retirées en douceur, fichiers effacés après la validation | `reduce_all`, `add_photos`, `remove_photo`, `_delete_later` | `apps/worksites/files.py:58`, `apps/worksites/files.py:48` |
| Formulaire d'une observation avec photos et étape | `PhotosMixin`, `add_observation`, `remove_observation` | `apps/worksites/files.py:146` |
| Retrait d'une étape refusé si elle sert | `remove_step`, `STEP_USED` | `apps/worksites/services.py:315`, `apps/worksites/services.py:30` |
| Droit de retirer : l'auteur ou le bureau | `can_remove` | `apps/worksites/access.py:51` |
| Chantiers visibles par personne (404 ailleurs) | `worksites_visible_to` | `apps/worksites/access.py:20` |
| Journal libre (type et action sans choix) | `core.AuditEntry`, `record` | `apps/core/models.py:9` |
| Historique du chantier, au bureau | `history`, `history_text` | `apps/worksites/sheets.py:337`, `apps/worksites/sheets.py:301` |
| Panneau du bureau, construit pour le bureau seulement | `office_panel`, `office = user.allows("office")` | `apps/worksites/sheets.py:365`, `apps/worksites/sheets.py:401` |
| Écriture d'un montant au bureau | `floatformat:"2g"` (rend « 48 763,20 ») | `apps/worksites/templates/worksites/_office_panel.html:9` |
| Saisie suisse d'un nombre, champ texte au clavier décimal | `MaterialFields.quantity`, `clean_quantity` | `apps/interventions/forms_field.py:199`, `apps/interventions/forms_field.py:217` |
| Réglage d'une seule ligne, créé puis verrouillé, journal du changement | `SiteSettings` (`get_or_create`), `set_alert_delay` | `apps/core/site_settings.py:87`, `apps/notifications/urgent.py:506` |
| Heures d'un chantier (lot F6) | registre `hours.of`, `WorksiteHours`, `timesheets.sites.worksite_hours` | `apps/worksites/hours.py:18`, `apps/timesheets/sites.py:131` |
| Chantiers terminés dans « À facturer » | `Provider.office`, `_to_invoice_box.html` | `apps/worksites/provider.py:147`, `apps/worksites/templates/worksites/_to_invoice_box.html:7` |
| Onglets de Paramètres, Direction seulement | `TABS["settings"]`, `section_tabs` | `apps/core/sections.py:64` |
| Mots longs dans les tuiles étroites | trait d'union conditionnel (`\u00ad`) | `apps/core/sections.py:174` |
| Contrôle des migrations et de leur dérive | `migration_problems`, `makemigrations --check` | `apps/core/migration_safety.py:83` |
| Inventaire des adresses, refus par défaut | `tests/test_access_inventory.py` (numéros `CH-AAAA-NNN`) | `tests/test_access_inventory.py:39` |
| Frontières vérifiées | `WORKSITE_LINKS`, `_named` | `tests/test_boundaries.py:265`, `tests/test_boundaries.py:374` |

**Changements minimaux** : tout le contenu est demandé par le backlog (§ F7, D-103) et par la session principale ; aucune coupe proposée. Le passage du montant du devis à la saisie suisse (`plan.md:113`) n'est pas demandé par la spécification (FR-012 et FR-017 ne visent que les acomptes et le coût horaire) : il est traité comme un choix (R2), avec son contrat de non-régression.

**Complexité** : environ 41 fichiers touchés [estimated, liste du plan `specs/020-suivi-financier/plan.md:163`] et une dizaine de classes nouvelles [estimated] (`ExtraWork`, `Deposit`, `LabourCost`, `AmountField`, trois formulaires, deux vues de travail, la carte) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (WebSearch, deux requêtes ; résultats non fiables) :

- Saisie d'un montant : un `input type="number"` garde le point comme séparateur et refuse ou déforme selon le navigateur les formes à virgule et à apostrophe ; la pratique courante est un champ texte avec `inputmode="decimal"` et la lecture sur le serveur **[Layer 1]**. Sources : https://developer.mozilla.org/en-US/docs/Web/HTML/Element/input/number, https://developer.mozilla.org/en/docs/Web/HTML/Global_attributes/inputmode, https://dev.to/igadii/beyond-basics-handling-numeric-inputs-like-a-pro-with--40bf
- Lecture localisée de Django (`localize`, `sanitize_separators`) : seulement si la localisation du champ est active, et des pièges connus sur les séparateurs de milliers ; une normalisation explicite des séparateurs suisses, comme `clean_quantity`, reste plus sûre **[Layer 1]**. Sources : https://code.djangoproject.com/ticket/22171, https://code.djangoproject.com/ticket/22654, https://docs.djangoproject.com/it/5.2//topics/i18n/formatting/

**TODOS** : pas de `TODOS.md` dans le dépôt ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image, même déploiement), aucune étape du serveur (`specs/020-suivi-financier/plan.md:197`).

**Prémisses du plan** :

| Prémisse | Affirmation | Preuve | Verdict |
|---|---|---|---|
| P1 | `worksites/0002` libre (plan.md:28) | `git log --all -- apps/worksites/migrations` : seule `0001_initial` | vrai |
| P2 | aucune migration de `notifications` (plan.md:30) | aucun type nouveau (D-330) | vrai |
| P3 | migration admise par le contrôle partagé (plan.md:25) | `apps/core/migration_safety.py:83` (création de tables, champs facultatifs, contraintes) | vrai |
| P4 | la version précédente ignore les tables et colonnes nouvelles (plan.md:199) | colonnes nouvelles facultatives ; `ExtraWork.state` et `after_invoice` en `db_default` | vrai |
| P5 | `WorksiteHours.minutes` vaut 0 sans fournisseur (data-model.md:74) | `apps/worksites/hours.py:28` (le registre vide rend `None`) | faux (constat 1.4) |
| P6 | photos retirées avec le travail « comme `files.remove_observation` » (plan.md:105) | `apps/worksites/files.py:147` (« ses photos restent sur le chantier ») | faux (constat 1.2, R1) |
| P7 | écriture « CHF 12 000.00 », espace fine, « comme `floatformat:"2g"` » (plan.md:96) | essai dans le kit : `floatformat:"2g"` rend `'48\xa0763,20'` (`config/settings.py:245`, `LANGUAGE_CODE = "fr"`) | faux (constat 2.1, R3) |
| P8 | le bouton « Imprimer » passe par `core/shell.js` (plan.md:57) | aucun `data-print` ni `window.print` dans `apps` | incomplet : gestionnaire nouveau (constat 2.6) |
| P9 | le coût horaire hors de `core.SiteSettings` parce que la page « Entreprise » se lit avec le reste (research.md:26) | `apps/core/context_processors.py:14` (`site_settings` dans le contexte de chaque page, terrain compris) | incomplet : la vraie raison est le contexte commun (constat 1.5) |
| P10 | `core/sections.py` peut nommer l'onglet (plan.md:118) | `tests/test_boundaries.py:374` ne relit que `worksites:\w+` | incomplet : un espace de noms nouveau échappe au contrôle (constat 1.6) |
| P11 | une étape avec un travail non retiré ne se retire pas (plan.md:106) | `apps/worksites/services.py:324` (photos et observations seulement aujourd'hui) | vrai, à étendre (prévu) |
| P12 | une requête groupée de plus pour « À facturer » (plan.md:52) | `apps/interventions/views_planning.py:62` (le tableau de bord appelle le même fournisseur, boîtes comprises) | incomplet (constat 4.1) |
| P13 | une transaction par requête, verrou du chantier avant son état (plan.md:143) | `config/settings.py:158`, `apps/worksites/services.py:67` | vrai |
| P14 | le terrain ne reçoit jamais le panneau du bureau | `apps/worksites/sheets.py:401` | vrai |
| P15 | historique « élargi » aux types `worksite_extra` et `worksite_deposit` (research.md:83) | `apps/worksites/sheets.py:342` (types `worksite` et `worksite_step` seulement) ; `apps/worksites/files.py:90` (photos au type `worksite`) | vrai mais deux façons de faire (constat 1.1) |
| P16 | 7 adresses nouvelles (plan.md:67) | `specs/020-suivi-financier/contracts/routes.md:15` | vrai (7) |
| P17 | 6 pages existantes retouchées (plan.md:68) | liste du plan | vrai |
| P18 | cas SC-001 : 47,7 % (research.md:68) | recalcul : 5 790 × 65 ÷ 60 = 6 272.50 ; 12 000 − 6 272.50 = 5 727.50 ; 5 727.50 ÷ 12 000 = 47,73 % | vrai |
| P19 | `AmountField` accepte « 12'500.50 » et « 12 500,50 » (research.md:70) | essai dans le kit : `forms.DecimalField` rend un `NumberInput` et refuse « 12500,50 » (« Saisissez un nombre. ») | incomplet : champ texte nécessaire (constat 2.2) |
| P20 | chaque adresse nouvelle déclare sa politique | `tests/test_access_inventory.py:39` (inventaire automatique) | vrai |
| P21 | quelques dizaines de chantiers par an (plan.md:66) | aucune mesure | non vérifié (sans effet sur les choix en dessous de quelques milliers) |
| P22 | devis : « mêmes bornes qu'aujourd'hui » (plan.md:113) | `apps/worksites/forms.py:86` (0 admis, 12 chiffres, 2 décimales) | vrai |
| P23 | la ligne de « À facturer » « mène à son récapitulatif » (contracts/routes.md:31) | `apps/worksites/templates/worksites/_to_invoice_box.html:7` (la ligne entière est déjà un lien vers la fiche) | incomplet : lien imbriqué (constat 2.3) |
| P24 | classes `fin-` nouvelles (plan.md:58) | aucune classe `.fin-` dans `site.css` | vrai |
| P25 | tuile « plus dans un carré » (research.md:102) | `apps/core/static/core/site.css:71` (seuls `i-plus` et `i-plus-circle`) | vrai, icône nouvelle (constat 2.5) |
| P26 | la branche part de `main` après la PR 53 (plan.md:87) | `git merge-base HEAD origin/main` = `811a4c4` | vrai |

Note : les affirmations P5 à P10, P12, P15, P19 et P23 citent le texte d'avant la revue ; les lignes citées portent depuis le texte corrigé (amendements plus bas).

**Reality rows** :

REALITY: premise-table finding 26 premises with receipts: 3 false (P5, P6, P7), 6 incomplete (P8, P9, P10, P12, P19, P23), unverified=1 (P21) specs/020-suivi-financier/data-model.md:74
REALITY: already-done pass origin/main fetched 2026-12-19 at 811a4c4 (PR 53 merged), the branch's merge base: no ExtraWork, Deposit, LabourCost or hours_budget on main or on any branch (git log --all -S), worksites migrations hold only 0001_initial apps/worksites/migrations/0001_initial.py:1
REALITY: surface-check finding existing names verified: worksites:detail apps/worksites/urls.py:16, worksites:edit apps/worksites/urls.py:17, worksites:step_remove apps/worksites/urls.py:23, worksites:photo apps/worksites/urls.py:28, billing:to_invoice apps/interventions/urls_billing.py:10, settings tabs apps/core/sections.py:64, ATOMIC_REQUESTS config/settings.py:158, migration_problems apps/core/migration_safety.py:83; the print handler the plan names does not exist (no data-print or window.print in apps) specs/020-suivi-financier/plan.md:57; the 7 new routes are new specs/020-suivi-financier/contracts/routes.md:15
REALITY: binding-decisions pass gstack-decision-search --scope branch returned no record; D-071, D-078, D-103, D-199, D-227 and D-330 to D-339 honored; parent rules kept (notifications 0008 and interventions 0011 unused, base.html header left to look-c, F9 conflicts resolved by the last to land) specs/020-suivi-financier/plan.md:59
REALITY: numbers finding 7 routes [measured: routes table] specs/020-suivi-financier/contracts/routes.md:15; 6 pages [measured: plan list] specs/020-suivi-financier/plan.md:68; 3 tables and 2 fields [measured: plan] specs/020-suivi-financier/plan.md:27; SC-001 re-derived 5 790 min x 65 / 60 = 6 272.50, 12 000 - 6 272.50 = 5 727.50, 47.73 % [measured: arithmetic] specs/020-suivi-financier/research.md:68; quickstart deposits 3 000 + 2 500 = 5 500, rest 6 500 [measured] specs/020-suivi-financier/quickstart.md:18; deposit bounds fit Decimal(12, 2) and rate bounds fit Decimal(5, 2) [measured] specs/020-suivi-financier/data-model.md:36; about 41 files and 10 classes [estimated] specs/020-suivi-financier/plan.md:163; one more grouped query holds for the invoicing page but the same provider runs on the dashboard [measured: caller] apps/interventions/views_planning.py:62; 50 extras and 20 deposits under 2 s [re-measure before gate] specs/020-suivi-financier/spec.md:218
REALITY: deferred-asks pass no linked issue; parent asks covered (extras with description and photos by the worker, office classification never shown to the field, automatic end-of-site recap, deposits with amount, date and bexio reference as plain text, optional hours budget, Direction-only profitability with the hourly cost in Settings, technician and Bureau rights, look and boards, migration numbering); no server step specs/020-suivi-financier/plan.md:197
REALITY: pr-count pass no ship-policy file; one PR; PR 53 merged, no dependency left specs/020-suivi-financier/plan.md:200
REALITY: transaction-semantics finding ATOMIC_REQUESTS holds every lock until the response config/settings.py:158: gestures lock the worksite before reading its state apps/worksites/services.py:67; the first hourly-cost save must not create() blindly (an IntegrityError breaks the request) and must lock the row before reading the old value (constat 1.3)
REALITY: units pass hours budget in whole hours against the F6 total in integer minutes (budget x 60) specs/020-suivi-financier/data-model.md:58; rate in CHF per hour, labour = minutes x rate / 60 rounded to the centime once specs/020-suivi-financier/research.md:68; local dates in Europe/Zurich config/settings.py:246
REALITY: perf-table pass the only timing claim is SC-008 (under 2 s on the local instance) specs/020-suivi-financier/spec.md:218 [re-measure before gate]; query counts pinned by tests at 50 extras, 20 deposits and 20 finished worksites specs/020-suivi-financier/plan.md:41

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Coupes : aucune proposée (A ci-dessus) ; aucune question de coupe.
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement — cinq modules nouveaux (`extras.py`, `finance.py`, `money.py`, `views_finance.py`, `urls_cost.py`), `money.py` ne portant que `AmountField` et l'écriture des montants ; B) Smaller arrangement (recommended) — quatre modules nouveaux : `AmountField` dans `apps/worksites/forms.py`, à côté des formulaires qui s'en servent (acompte, coût horaire, fiche), et toute écriture d'un montant dans `finance.py` ou les gabarits : un module mince de moins (drapeau 1), mêmes fonctions, contrats et corrections. Pending remedies not decided here: R1 à R3. Note: options differ in kind, not coverage — no completeness score. Décision automatique → **B) Smaller arrangement**.

**Scope record** : feature answers: none (aucune coupe) ; structure: B + D2 (auto-decided) ; accepted scope: US1 à US6, FR-001 à FR-023 et SC-001 à SC-008 de la spécification, avec quatre modules nouveaux (`extras.py`, `finance.py`, `views_finance.py`, `urls_cost.py`), `AmountField` dans `apps/worksites/forms.py` et aucun `money.py` ; pending remedies: R1 à R3 (décidés ci-dessous).

**C. Constats du Step 0** : No issues found (les écarts relevés par les prémisses sont traités dans les sections 1 à 4). Scope Challenge : **scope accepted as-is** (l'arrangement plus petit garde tout le contenu).

### 1. Architecture

**Deux formes** : (A, retenue) tout dans `apps/worksites` (D-335, backlog § F7) : modèles, gestes (`extras.py`, `finance.py`), vues et adresses ; les photos d'un travail réutilisent la table et le parcours des photos du chantier (`Photo.extra_work`) ; la règle d'une étape qui sert reste locale (`remove_step`) ; seul le registre des heures du lot F6 gagne un champ. (B) une app `finance` au-dessus de `worksites` et `timesheets`, propriétaire de `ExtraWork`, `Deposit` et `LabourCost`, inscrite dans des registres de `worksites` (tuile, bloc de l'onglet « Étapes », carte du panneau, ligne de « À facturer », refus du retrait d'une étape). Esquisse de B : `finance/registry.py` : `register(provider)` ; `worksites/finance_slot.py` : `extras_of(worksite, user) -> tuple`, `card(worksite, user) -> Box | None`, `step_used(step) -> bool`, `invoice_counts(ids) -> dict` (corps `not implemented`). B ferait pointer `Photo.extra_work` vers une app du dessus (cycle refusé par `tests/test_boundaries.py`) : il faudrait une table de photos à part et refaire la réduction, le retrait et l'effacement. A cache le suivi financier derrière deux modules et un champ du registre, sans cinq registres nouveaux. Retenue : A (interface plus profonde, aucune duplication des photos).

**Drapeaux** : (1) module mince — `money.py` (un seul champ) : retiré par D2 (B) ; (2) fuite d'information — l'écriture d'un montant en deux endroits (`floatformat:"2g"` du lot F5 et l'écriture prévue) → R3 ; le coût horaire lu seulement par `finance.py`, la rentabilité construite seulement par la carte (`plan.md:117`), jamais par le récapitulatif : une seule porte, couverte par les tests de TM-081 ; (6) deux façons — types du journal → constat 1.1 ; lecture d'un montant saisi (devis en `DecimalField`, acomptes en `AmountField`) → R2 ; (7) internes importables — l'onglet nommé sous un espace de noms nouveau, hors du contrôle des liens → constat 1.6 ; (8) liste tenue à la main — `COST_LINKS` vérifiée par le test des frontières (constat 1.6) ; (3), (4), (5) : rien.

**Constats** (les plus graves d'abord) :

1. [INFORMATIONAL] (confidence: 9/10) specs/020-suivi-financier/research.md:83 — Le journal prévoit deux types nouveaux (`worksite_extra`, `worksite_deposit`), alors que le lot F5 inscrit ce qui vit dans un chantier au type `worksite`, avec l'identifiant du chantier (`apps/worksites/files.py:85`–`90` : `record(` … `field=f"step:{step.pk}" if step else ""`), et que l'historique ne lit que `Q(object_type="worksite", object_id=str(worksite.pk))` et `Q(object_type="worksite_step", object_id__in=step_ids)` (`apps/worksites/sheets.py:342`–`343`) : deux façons d'inscrire et une requête de l'historique à changer. Correction : travaux et acomptes au type `worksite`, `object_id` = le chantier, `field` = `extra:<id>` ou `deposit:<id>` ; textes ajoutés à `history_text` (sans eux, l'action brute s'affiche : `return texts.get(action, action)`, `apps/worksites/sheets.py:334`) ; `labour_cost` reste à part (TM-081).
2. [INFORMATIONAL] (confidence: 9/10) specs/020-suivi-financier/data-model.md:27 — « ses photos sont retirées avec lui (… comme le lot F5) » est faux : `remove_observation` garde les photos (`apps/worksites/files.py:147` : « Retrait doux d'une observation ; ses photos restent sur le chantier. »). Le choix change ce que voit l'équipe et ce qui s'efface → R1.
3. [INFORMATIONAL] (confidence: 8/10) specs/020-suivi-financier/data-model.md:52 — Écriture du coût horaire non dite (« Aucune ligne : coût pas encore réglé »). Un `create()` au premier réglage fait par deux personnes à la fois casse la seconde requête (`IntegrityError` dans la transaction de la requête : `"ATOMIC_REQUESTS": True,`, `config/settings.py:158`) ; une lecture puis une écriture sans verrou inscrit un ancien montant faux au journal. Patrons existants : `SiteSettings.objects.get_or_create(pk=1, …)` (`apps/core/site_settings.py:87`) et `set_alert_delay` (`NotificationSettings.load()` puis `select_for_update().get(pk=1)`, `apps/notifications/urgent.py:508`–`509`). Correction : `get_or_create(pk=1, defaults=…)` avec le montant (journal « pas encore réglé » → montant) ; sinon `select_for_update().get(pk=1)`, comparaison, écriture et journal seulement si le montant change ; lecture par `filter(pk=1).first()` (`None` : pas encore réglé), comme `current_settings` (`apps/core/site_settings.py:28`–`29`).
4. [INFORMATIONAL] (confidence: 9/10) specs/020-suivi-financier/data-model.md:74 — `minutes` « par défaut 0 (fournisseur absent ou ancien) » : sans fournisseur, le registre rend `None` pour tout le relevé (`apps/worksites/hours.py:28`–`29` : `def of(self, worksite, now: datetime) -> WorksiteHours | None:` puis `return None`) ; et un fournisseur qui oublierait `minutes` donnerait, avec 0 par défaut, une rentabilité égale au devis entier, sans alerte (TM-083). Correction : `minutes: int | None = None`, après `people` (`apps/worksites/hours.py:22`) ; relevé ou `minutes` absents : « Heures pas disponibles », ni comparaison au budget ni rentabilité ; un test de `tests/timesheets/test_sites.py` vérifie que `worksite_hours` remplit `minutes` avec le total arrondi qu'écrit `total` (`apps/timesheets/sites.py:131`–`132`).
5. [INFORMATIONAL] (confidence: 8/10) specs/020-suivi-financier/research.md:26 — Raison incomplète : le coût horaire ne va pas dans `core.SiteSettings` d'abord parce que `site_settings` est placé dans le contexte de chaque page connectée, terrain compris (`apps/core/context_processors.py:14` : `return {"site_settings": current_settings()}`) : n'importe quel gabarit pourrait l'écrire. Correction factuelle.
6. [INFORMATIONAL] (confidence: 8/10) tests/test_boundaries.py:374 — L'onglet « Coût horaire » nommera `hourly_cost:settings` dans `apps/core/sections.py`, mais le contrôle des liens ne relit que les espaces de noms connus (`assert _named(others, r"worksites:\w+") == WORKSITE_LINKS`) : une adresse des chantiers sous un espace de noms nouveau échapperait au contrôle. Correction : `COST_LINKS = {"core/sections.py": ["hourly_cost:settings"]}` à côté de `WORKSITE_LINKS` (`tests/test_boundaries.py:265`) et `assert _named(others, r"hourly_cost:\w+") == COST_LINKS`.

Dispositions: 1 accepté (correction du mécanisme, même historique visible) ; 2 → R1 (D3) ; 3 accepté (preuve requise par la parade de TM-084, `plan.md:143`) ; 4 accepté (preuve requise par SC-001 et TM-083) ; 5 accepté (correction factuelle, aucun changement de comportement) ; 6 accepté (contrat des frontières vérifiées, AGENTS.md).

### 2. Qualité du code

**Constats** (les plus graves d'abord) :

1. [INFORMATIONAL] (confidence: 9/10) specs/020-suivi-financier/plan.md:96 — Écriture des montants contradictoire : « CHF 12 000.00 (séparateur de milliers : espace insécable fine, comme `floatformat:"2g"` aujourd'hui) », alors que `floatformat:"2g"`, déjà utilisé pour le devis du panneau (`apps/worksites/templates/worksites/_office_panel.html:9`), rend `'48\xa0763,20'` sous `LANGUAGE_CODE = "fr"` (`config/settings.py:245` ; essai dans le kit, 19.12.2026) : virgule décimale et espace insécable ordinaire. Le choix se voit sur tous les écrans à montants → R3.
2. [INFORMATIONAL] (confidence: 9/10) specs/020-suivi-financier/research.md:70 — Un `forms.DecimalField` rend par défaut un `NumberInput` (`type="number"`, essai dans le kit) : le navigateur refuse ou déforme « 12'500.50 » et « 12 500,50 », et la saisie suisse de FR-012 et FR-017 n'arriverait jamais au serveur. Correction : `AmountField` rend un champ texte `inputmode="decimal"` et `autocomplete="off"`, comme la quantité du matériel (`apps/interventions/forms_field.py:199`–`202` : `widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"})`), et lit sur le serveur ; un test vérifie le champ rendu.
3. [INFORMATIONAL] (confidence: 8/10) specs/020-suivi-financier/contracts/routes.md:31 — Dans « À facturer », chaque chantier terminé est déjà un lien entier vers sa fiche (`<li><a class="dash-row" href="{{ card.url }}">`, `apps/worksites/templates/worksites/_to_invoice_box.html:7`) : un lien « Récapitulatif » à l'intérieur serait imbriqué (HTML invalide, focus du clavier cassé). Correction : la ligne garde son lien vers la fiche (comportement du lot F5) et écrit les nombres (« 1 travail supplémentaire à facturer », « 2 à classer ») ; le lien « Récapitulatif » suit la ligne dans le même `<li>`, avec un nom explicite pour les lecteurs d'écran (« Récapitulatif du chantier CH-… »).
4. [INFORMATIONAL] (confidence: 7/10) specs/020-suivi-financier/plan.md:113 — Le montant du devis du lot F5 (`quote_amount = forms.DecimalField(`, `apps/worksites/forms.py:86`) passerait à `AmountField` sans contrat de non-régression (règle de non-régression : comportement existant à protéger) → R2.
5. [INFORMATIONAL] (confidence: 7/10) apps/core/static/core/site.css:3827 — Quatrième tuile : `.ws-actions { display: grid; grid-template-columns: repeat(auto-fit, minmax(6.4rem, 1fr)); … }` ; à 320 px, deux colonnes, et « supplémentaires » (15 lettres, graisse 600, 0.9rem) remplit à peu près la largeur intérieure d'une colonne en DejaVu Sans (polices de la CI). **Prior learning applied: tile-grid-column-shift-overflow (confidence 9/10, from 2026-12-19)**. Correction : « Travaux supplé\u00admentaires » (trait d'union conditionnel, comme les tuiles `QUICK`, `apps/core/sections.py:174`) ; E2E à 320 px avec trois tuiles (terrain) et quatre (bureau), en polices de la CI ; icône `i-plus-square` nouvelle (seules `i-plus` et `i-plus-circle` existent, `apps/core/static/core/site.css:71`–`72`).
6. [INFORMATIONAL] (confidence: 7/10) specs/020-suivi-financier/plan.md:57 — « le bouton « Imprimer » passe par `core/shell.js` » : aucun gestionnaire d'impression n'existe (ni `data-print` ni `window.print` dans `apps`). Correction : gestionnaire nouveau `[data-print]` dans `apps/core/static/core/shell.js` (quelques lignes, sans script en ligne) ; sans JavaScript, l'impression du navigateur garde la feuille `@media print` commune.

**Code partagé examiné** : lecture suisse d'un nombre dans `clean_quantity` (`apps/interventions/forms_field.py:217` : `.replace(",", ".").replace("'", "")`) et `AmountField` (proposé, trois appelants : acompte, coût horaire, devis selon R2). Contrats différents (bornes, messages, quantité plus grande que 0 contre devis à 0 admis ; apostrophe typographique et espaces insécables en plus pour les montants) ; partie commune d'environ trois lignes [estimated] ; une extraction toucherait le formulaire du matériel (lot F3) sans gain de fiabilité : rejetée, rien ne change dans `interventions`.

Dispositions: 1 → R3 (D5) ; 2 accepté (preuve requise par FR-012 et FR-017) ; 3 accepté (FR-010 et accessibilité de la constitution) ; 4 → R2 (D4) ; 5 accepté (pire cas fixe à 320 px exigé par le plan, `plan.md:43`) ; 6 accepté (correction factuelle : code nouveau nommé).

### 3. Tests

Cadre : Django avec pytest et pytest-django sur PostgreSQL éphémère (`manage.py`, `pyproject.toml`), Playwright pour les parcours (`tests/e2e/`). Tests existants qui couvrent déjà une partie : `tests/worksites/test_provider.py:108` (fournisseur sans boîtes : une requête), `tests/worksites/test_steps.py` (étape qui sert), `tests/worksites/test_billing.py` (« À facturer »), `tests/worksites/test_office_gestures.py` (montant du devis), `tests/worksites/test_hours_registry.py` (registre des heures), `tests/timesheets/test_sites.py` (heures d'un chantier), `tests/test_access_inventory.py:39` (politique de chaque adresse, refus par défaut), `tests/test_boundaries.py:374` (liens vers les chantiers), `tests/test_migration_safety.py` et `tests/test_data_intact.py`.

```
CODE PATHS (proposés)                                    USER FLOWS
[+] apps/worksites/extras.py                             [+] Noter un travail (téléphone)
  ├── add()                                                ├── [GAP] [→E2E] (browser) tuile → formulaire → liste, 320 px, 3 tuiles
  │   ├── [GAP] chantier annulé : refus                    ├── [GAP] collègue de l'équipe : voit, sans classement
  │   ├── [GAP] chantier facturé : after_invoice           └── [TEST] double envoi : un seul travail (D-562)
  │   └── [GAP] étape d'un autre chantier : refus        [+] Classer et facturer (bureau)
  ├── classify()                                           ├── [GAP] [→E2E] (browser) « À facturer » → récapitulatif → impression
  │   ├── [GAP] même état : rien écrit                     └── [GAP] course : classement contre référence de facture
  │   ├── [GAP] facturé ou annulé : refus et message     [+] Acomptes (bureau)
  │   └── [GAP] terrain : 403                              ├── [GAP] « 3'000 », « 2 500,00 » admis ; « -1 », « 0 », « 1.234 » refusés
  └── remove()                                             └── [GAP] reste à facturer, excédent, devis absent
      ├── [GAP] auteur, À classer : oui ; classé : 403   [+] Coût horaire (Direction)
      ├── [GAP] bureau, chantier facturé : refus           ├── [GAP] Bureau et terrain : 403
      └── [GAP] photos gardées (R1)                        └── [GAP] premier réglage à deux : pas d'erreur, journal juste
[+] apps/worksites/finance.py                            [+] Rentabilité (Direction)
  ├── profitability()   [GAP] SC-001, arrondi, devis ou coût absent, heures absentes (constat 1.4)
  ├── add/remove_deposit() [GAP] bornes, chantier facturé, acompte d'un autre chantier (404)
  ├── coût horaire       [GAP] get_or_create puis verrou, journal d'un changement seulement (constat 1.3)
  └── card(), recap()    [GAP] Bureau sans rentabilité ni coût ; terrain jamais
[+] apps/worksites/forms.py AmountField  [GAP] formes suisses, champ texte (constat 2.2), devis (R2)
[+] apps/worksites/provider.py           [GAP] nombres au rendu de la boîte seulement (constat 4.1)
[+] apps/worksites/services.py remove_step [★★★ TESTED photos, observations — test_steps.py] [GAP] travail non retiré
[+] apps/worksites/sheets.py history     [GAP] textes des travaux et acomptes, jamais le coût (constat 1.1)
[+] apps/timesheets/sites.py             [GAP] minutes = total arrondi (constat 1.4)
[+] tests/test_boundaries.py             [GAP] COST_LINKS (constat 1.6)
[+] pages servies au terrain             [GAP] fuites : mots, montants, valeurs machine

COVERAGE: 1/30 paths tested (3%)  |  Code paths: 1/22 (5%)  |  User flows: 0/8 (0%)
QUALITY: ★★★:1 ★★:0 ★:0  |  GAPS: 29 (2 E2E, 0 eval)
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

Les manques viennent de code encore à écrire : les tests de `plan.md:34`–`43` et des tâches les couvrent ; la revue ajoute ou précise ceux qui suivent (chacun avec sa carte de valeur dans le plan de test) :

1. Photos d'un travail retiré gardées (R1) — `tests/worksites/test_extras.py` : après `extras.remove`, ses photos sont non retirées, servies au bureau et à l'équipe ; aucun fichier effacé. Unitaire.
2. Contrat du devis (R2) — `tests/worksites/test_amounts.py` et `tests/worksites/test_office_gestures.py` : vide, « 0 », « 48763.20 », « 48763 » admis ; « -1 » refusé avec son message ; « 48'763.20 », « 48’763.20 », « 48 763,20 » admis ; la fiche réaffiche le montant. Unitaire.
3. Écriture des montants (R3) — `tests/worksites/test_finance_views.py` : carte, récapitulatif et « À facturer » écrivent « CHF 12 000,00 » (espace insécable). Unitaire.
4. Coût horaire à deux (constat 1.3) — `tests/worksites/test_labour_cost.py` (nouveau) : deux premiers réglages concurrents (deux connexions, `tests/locks.py`) : aucune erreur, une ligne, journal « pas encore réglé » → a, puis a → b ; même montant : rien au journal. Unitaire avec course.
5. Heures absentes (constat 1.4) — `tests/worksites/test_finance_views.py` : registre vide, carte « Heures pas disponibles », ni budget comparé ni rentabilité ; `tests/timesheets/test_sites.py` : `minutes` égal au total arrondi écrit par `total`. Unitaire.
6. Lien de l'onglet (constat 1.6) — `tests/test_boundaries.py` : `COST_LINKS`. Unitaire.
7. Champ texte au clavier décimal (constat 2.2) — `tests/worksites/test_amounts.py` : `type="text"`, `inputmode="decimal"`. Unitaire.
8. Ligne de « À facturer » (constat 2.3) — `tests/worksites/test_billing.py` (étendu) : la ligne mène à la fiche, le lien « Récapitulatif » est à côté, aucun lien dans un lien. Unitaire.
9. Fuites par les valeurs machine — `tests/worksites/test_finance_access.py` : sur chaque page servie au terrain (fiche à tous les onglets, formulaire d'un travail, photos), ni `to_classify`, `billable`, `not_billable`, `after_invoice`, ni classe `fin-` qui porte un état, en plus des mots du lot et des montants sous toutes les formes suisses. Unitaire.
10. Requêtes du tableau de bord (constat 4.1) — `tests/worksites/test_provider.py` (étendu) : `office(today)` sans rendu de la boîte « À facturer » garde son nombre de requêtes ; rendu de la boîte : une de plus. Unitaire.
11. Historique (constat 1.1) — `tests/worksites/test_views_office.py` (étendu) : ajout, classement et retrait d'un travail, ajout et retrait d'un acompte lus en phrases (jamais l'action brute) ; aucun réglage du coût horaire. Unitaire.
12. Tuiles à 320 px (constat 2.5) — `tests/e2e/test_finance.py` : trois tuiles (terrain) et quatre (bureau), pire cas fixe, polices de la CI. E2E (navigateur).

Tests rendus inutiles par ce plan : aucun. Aucun choix de test nouveau : R1 à R3 ont leur réponse, le contrat de non-régression du devis est celui de R2. Plan de test écrit pour /qa : `~/.gstack/projects/jpfroud-fildeau/jpfro-f7-suivi-financier-eng-review-test-plan-20261219-154710.md`.

Dispositions: manques 1 à 3 (R1 à R3, approuvés) ; manques 4 à 12 acceptés comme preuves requises des constats 1.1, 1.3, 1.4, 1.6, 2.2, 2.3, 2.5 et 4.1 et des exigences FR-010, FR-019 et FR-020.

### 4. Performance

1. [INFORMATIONAL] (confidence: 8/10) apps/interventions/views_planning.py:62 — `context["sites"] = sites.provider().office(today)` : le tableau de bord appelle le fournisseur avec ses boîtes, alors que seule « À facturer » affiche `invoice_box` (`{% include sites.invoice_box.template … %}`, `apps/interventions/templates/interventions/billing/to_invoice.html:12`) ; la requête groupée des nombres de travaux (`research.md:93`) tournerait à chaque ouverture du tableau de bord, pour rien. Échelle : une requête par ouverture du tableau de bord du bureau [estimated : quelques dizaines par jour], sur quelques dizaines de lignes. Correction : nombres calculés au rendu de la boîte (contexte paresseux, par exemple `SimpleLazyObject`) ; `office(today, boxes=False)` reste à une requête (`tests/worksites/test_provider.py:108`–`110`) ; le fournisseur sans rendu de la boîte garde son nombre de requêtes ; « À facturer » : une de plus.

Fiche et récapitulatif : un nombre fixe de requêtes (travaux, acomptes, coût horaire pour la Direction ; photos déjà lues avec celles du chantier), épinglé par test à 50 travaux et 20 acomptes (`plan.md:41`) : rien d'autre.

Dispositions: 1 accepté (objectif du plan lui-même, `plan.md:52`).

### Amendements de la revue (appliqués au plan)

- Constat 1.1 : `plan.md` (Noter, Acompte), research.md R5, data-model.md (journaux des travaux et des acomptes) ; D-336 et D-338 (précisions).
- Constat 1.3 : `plan.md` (coût horaire), research.md R2, data-model.md (`LabourCost`) ; D-336.
- Constat 1.4 : `plan.md` (rentabilité, `WorksiteHours.minutes`), data-model.md (`WorksiteHours`) ; D-337.
- Constat 1.5 : research.md R1 (raison corrigée).
- Constat 1.6 : `plan.md` (onglet, structure), contracts/routes.md (en-tête).
- Constat 2.2 : research.md R4 (saisie), `plan.md` (Couches, TM-083) ; D-338.
- Constat 2.3 : `plan.md` (« À facturer »), research.md R6, data-model.md (vues calculées), contracts/routes.md ; D-339.
- Constat 2.5 : `plan.md` (Écrans), research.md R7.
- Constat 2.6 : `plan.md` (contraintes, impression, structure), research.md R6 ; D-339.
- Constat 4.1 : `plan.md` (objectifs, « À facturer », tests), research.md R6, contracts/routes.md ; D-339.
- R1 (A) : `plan.md` (Retirer), data-model.md (retrait) ; D-336.
- R2 (A) : `plan.md` (Montant du devis), research.md R4 ; D-338.
- R3 (A) : `plan.md` (Couches), research.md R4 (Écriture, cas SC-001), data-model.md (journal des acomptes) ; exemples de spec.md et quickstart.md réécrits à la virgule (« CHF 12 000,00 »), comme les montants de D-332 à D-334 ; D-338.
- D2 (B) : `plan.md` (Couches et structure : aucun `money.py`, `AmountField` dans `forms.py`, `test_amounts.py`), research.md R4 ; D-335.
- Tests (manques 1 à 12) : `plan.md` (Testing ; structure : `test_labour_cost.py`, tests retouchés, `tests/test_boundaries.py`) ; plan de test pour /qa.
- Décisions : précisions de la revue dans D-335 à D-339, sans numéro nouveau.

## Decision ledger

Chaque choix ci-dessous est une décision automatique autorisée par la consigne du lot (session principale, 19.12.2026) : l'option recommandée est prise et consignée, « à valider au premier usage ».

### R1: Photos d'un travail supplémentaire retiré
Finding: Section 1 n°2, INFORMATIONAL, confidence 9/10, `specs/020-suivi-financier/data-model.md:27`, relecteur natif
Plan baseline: proposition d'origine — « ses photos sont retirées avec lui (fichiers effacés après la validation, comme le lot F5) » (`data-model.md:27`, `plan.md:105`)
Runtime evidence: `apps/worksites/files.py:146`–`147` (une observation retirée garde ses photos) ; `apps/worksites/files.py:48` (`_delete_later` efface le fichier d'une photo retirée après la validation) ; le retrait d'un travail est futur
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 photos d'un travail retiré | retirées avec lui, fichiers effacés (plan) | restent photos du chantier (onglet « Photos », vignettes de son étape), chacune retirable seule par son auteur ou le bureau, comme celles d'une observation retirée | retirées avec lui, fichiers effacés après la validation (plan) |
| Effort | — | humain ~30 min / CC ~5 min (aucun retrait groupé ; un test) | humain ~1 h / CC ~10 min (retrait groupé, effacement, test) |
| Retour arrière | — | rien d'effacé | fichiers perdus sans retour |
Question D3:
D3 — Que deviennent les photos d'un travail supplémentaire retiré ?
Project/branch/task: Fildeau, branche f7-suivi-financier, revue du plan du lot F7 (suivi financier des chantiers).
ELI10: un technicien note un travail avec deux photos, puis voit une faute dans la description. La règle dit : on retire le travail et on le note de nouveau. Si les photos partent avec le travail, leurs fichiers sont effacés et il doit les reprendre, alors qu'il ne le peut peut-être plus (travail fini, chantier quitté).
Stakes if we pick wrong: B efface des photos prises chez le client, preuves d'un travail à facturer, et rien ne les ramène ; A laisse sur le chantier les photos d'un travail retiré, que leur auteur ou le bureau retire une par une si elles ne servent plus.
Recommendation: A, parce que rien ne doit s'effacer sans geste explicite (B-77) et que c'est déjà la règle des observations (lot F5).
Completeness: A=9/10, B=7/10
Pros / cons:
A) Garder les photos sur le chantier (recommended)
  ✅ Aucune photo perdue quand on corrige une faute de description.
  ✅ Même règle que les observations ; aucun retrait groupé à écrire.
  ❌ Les photos d'un travail retiré restent dans l'onglet « Photos » jusqu'à ce qu'on les retire une par une.
B) Retirer les photos avec le travail
  ✅ Le chantier ne garde que les photos des travaux actifs.
  ✅ Un seul geste retire tout.
  ❌ Fichiers effacés après la validation : un retrait par erreur perd des preuves.
Net: une petite gêne visible contre une perte de photos sans retour.
Header: Photos d'un travail retiré
Options:
A) Garder les photos sur le chantier (recommended)
Un travail retiré sort des listes et du récapitulatif ; ses photos restent photos du chantier (onglet « Photos », vignettes de son étape), chacune retirable seule par son auteur ou le bureau (`can_remove`, `remove_photo`), comme celles d'une observation retirée (`apps/worksites/files.py:147`) ; le retrait du travail n'efface aucun fichier ; `data-model.md`, `plan.md` et `research.md` corrigés ; un test le vérifie ; effort humain ~30 min / CC ~5 min ; risque faible.
B) Retirer les photos avec le travail
Plan actuel : le retrait du travail retire aussi ses photos (retrait doux, journal) et efface leurs fichiers après la validation (`_delete_later`) ; effort humain ~1 h / CC ~10 min ; fichiers perdus sans retour si le retrait était une erreur.

State: approved
Actual answer: A) Garder les photos sur le chantier — décision automatique autorisée (19.12.2026)
Accepted scope: `extras.remove` retire le travail seul (retrait doux, journal) ; ses photos restent photos du chantier, montrées dans l'onglet « Photos » et dans les vignettes de son étape, chacune retirable seule par son auteur ou le bureau (`can_remove`, `files.remove_photo`), comme celles d'une observation retirée ; le retrait du travail n'efface aucun fichier ; un travail retiré sort des listes du terrain et du bureau et du récapitulatif ; `data-model.md` (retrait, conservation), `plan.md` (Retirer) et `research.md` précisés ; test dans `tests/worksites/test_extras.py` (photos non retirées après le retrait du travail, toujours servies au bureau et à l'équipe)
History: —

### R2: Saisie suisse du montant du devis
Finding: Section 2 n°4, INFORMATIONAL, confidence 7/10, `specs/020-suivi-financier/plan.md:113`, relecteur natif
Plan baseline: proposition d'origine — « `quote_amount` passe à `AmountField` (même saisie suisse, mêmes bornes qu'aujourd'hui) » (`plan.md:113`) ; la spécification ne le demande pas (FR-012 et FR-017 visent les acomptes et le coût horaire)
Runtime evidence: `apps/worksites/forms.py:86`–`92` (`forms.DecimalField`, `required=False`, `min_value=0`, `max_digits=12`, `decimal_places=2`, message « Le montant du devis ne peut pas être négatif. ») ; champ rendu en `type="number"` (essai dans le kit : `NumberInput`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R2 saisie du montant du devis | `DecimalField`, champ `type="number"`, point seulement | `AmountField` (champ texte, clavier décimal), formes suisses admises, avec le contrat de non-régression ci-dessous | inchangé (lot F5) ; formes suisses seulement pour les acomptes et le coût horaire |
| Contrat de non-régression | — | vide (aucun devis), « 0 », « 48763.20 » et « 48763 » admis comme avant ; bornes 0 à 9 999 999 999.99, deux décimales au plus ; « -1 » refusé avec « Le montant du devis ne peut pas être négatif. » ; la fiche réaffiche le montant enregistré sans perte ; journal du champ inchangé ; en plus : « 48'763.20 », « 48’763.20 », « 48 763,20 » admis | — |
| Effort | — | humain ~1 h / CC ~10 min (champ, tests) | nul |
Question D4:
D4 — Le montant du devis accepte-t-il aussi la saisie suisse ?
Project/branch/task: Fildeau, branche f7-suivi-financier, revue du plan du lot F7 (suivi financier des chantiers).
ELI10: le bureau tapera les acomptes à la suisse (« 12'500.50 » ou « 12 500,50 »). Le montant du devis, sur la fiche du chantier, n'accepte aujourd'hui que « 12500.50 ». Le plan propose la même saisie partout ; changer un champ qui marche demande d'écrire ce qu'il doit continuer à faire.
Stakes if we pick wrong: un changement mal protégé casserait la saisie d'un devis (montant refusé ou arrondi) ; ne rien changer laisse deux façons de taper un montant sur les écrans des chantiers, l'une refusant ce que l'autre accepte.
Recommendation: A, parce qu'une seule façon de taper un montant évite des refus incompréhensibles, et que le contrat protège ce que le lot F5 fait déjà.
Completeness: A=9/10, B=7/10
Pros / cons:
A) Saisie suisse, avec contrat (recommended)
  ✅ La même saisie pour le devis, les acomptes et le coût horaire.
  ✅ Le contrat garde les formes et les refus d'aujourd'hui, testés.
  ❌ Un champ du lot F5 change : tests et une ligne du journal de bord à relire.
B) Garder le devis du lot F5
  ✅ Aucun changement d'un écran déjà accepté.
  ✅ Aucun travail.
  ❌ « 12'500 » accepté pour un acompte et refusé pour le devis, sur la même fiche.
Net: un peu de travail testé contre deux règles de saisie sur la même fiche.
Header: Saisie du montant du devis
Options:
A) Saisie suisse, avec contrat (recommended)
`quote_amount` passe à `AmountField` (champ texte, `inputmode="decimal"`) ; contrat de non-régression : vide (aucun devis), « 0 », « 48763.20 » et « 48763 » admis comme avant ; mêmes bornes (0 à 9 999 999 999.99, deux décimales au plus) ; « -1 » refusé avec « Le montant du devis ne peut pas être négatif. » ; la fiche réaffiche le montant enregistré sans perte ; journal du champ inchangé ; en plus : « 48'763.20 », « 48’763.20 » et « 48 763,20 » admis ; tests dans `tests/worksites/test_amounts.py` et dans les tests du formulaire de la fiche ; effort humain ~1 h / CC ~10 min ; risque faible, couvert par le contrat.
B) Garder le devis du lot F5
Le montant du devis reste un `DecimalField` (champ `type="number"`, point seulement) ; la saisie suisse vaut pour les acomptes et le coût horaire ; la ligne `plan.md:113` est retirée ; effort nul ; deux façons de taper un montant sur les écrans des chantiers.

State: approved
Actual answer: A) Saisie suisse, avec contrat — décision automatique autorisée (19.12.2026)
Accepted scope: `quote_amount` de `WorksiteForm` passe à `AmountField` (champ texte, `inputmode="decimal"`, `autocomplete="off"`, défini dans `apps/worksites/forms.py`) ; contrat de non-régression : vide (aucun devis), « 0 », « 48763.20 » et « 48763 » admis comme avant ; mêmes bornes (0 à 9 999 999 999.99, deux décimales au plus) ; « -1 » refusé avec « Le montant du devis ne peut pas être négatif. » ; la fiche réaffiche le montant enregistré sans perte ; journal du champ (`worksite.update`, « Montant du devis ») inchangé ; en plus « 48'763.20 », « 48’763.20 » et « 48 763,20 » admis ; tests dans `tests/worksites/test_amounts.py` (formes admises et refusées, champ rendu) et dans les tests du formulaire de la fiche (`tests/worksites/test_office_gestures.py`) ; `plan.md:113` précisé
History: —

### R3: Écriture des montants en francs
Finding: Section 2 n°1, INFORMATIONAL, confidence 9/10, `specs/020-suivi-financier/plan.md:96`, relecteur natif
Plan baseline: proposition d'origine — « écriture « CHF 12 000.00 » (séparateur de milliers : espace insécable fine, comme `floatformat:"2g"` aujourd'hui) » (`plan.md:96`) ; exemples de la spécification et du plan au point (« CHF 12 000.00 »), pourcentage à la virgule (« 47,7 % »)
Runtime evidence: `apps/worksites/templates/worksites/_office_panel.html:9` (`floatformat:"2g"` pour le devis) ; essai dans le kit (19.12.2026) : `'48\xa0763,20'` sous `LANGUAGE_CODE = "fr"` (`config/settings.py:245`)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R3 écriture d'un montant | lot F5 : « CHF 48 763,20 » (virgule, espace insécable) ; plan : « CHF 12 000.00 » (point, espace fine) | partout `floatformat:"2g"`, comme le lot F5 : « CHF 12 000,00 » ; exemples corrigés | écriture nouvelle « CHF 12 000.00 » pour le lot F7 et le devis du lot F5 | écriture nouvelle pour le lot F7 seulement ; le devis garde « 48 763,20 » |
| Effort | — | humain ~30 min / CC ~5 min (exemples, tests des écrans) | humain ~2 h / CC ~15 min (fonction, panneau du lot F5, tests de non-régression, planches) | humain ~1 h / CC ~10 min (fonction, tests) |
| Cohérence | — | une seule écriture | une seule écriture, lot F5 changé | deux écritures sur la même carte |
Question D5:
D5 — Comment écrire un montant en francs dans les écrans du lot ?
Project/branch/task: Fildeau, branche f7-suivi-financier, revue du plan du lot F7 (suivi financier des chantiers).
ELI10: le panneau du bureau écrit déjà le devis « CHF 48 763,20 ». Le plan voulait écrire les acomptes « CHF 12 000.00 », avec un point, en croyant faire pareil. Il faut une seule écriture.
Stakes if we pick wrong: deux écritures sur la même carte (devis à virgule, acomptes à point) se lisent mal et font douter d'un montant ; changer celle du lot F5 retouche un écran déjà accepté.
Recommendation: A, parce que l'écriture existe déjà, s'accorde avec « 47,7 % » et ne demande aucun code.
Completeness: A=9/10, B=8/10, C=4/10
Pros / cons:
A) Comme le lot F5 (recommended)
  ✅ Une seule écriture dans toute l'application, déjà acceptée au lot F5.
  ✅ Aucune fonction nouvelle ; virgule comme dans « 47,7 % ».
  ❌ Les exemples de la spécification et du plan sont à réécrire.
B) Point décimal partout
  ✅ Une seule écriture, au point, d'usage courant pour les francs.
  ✅ Les exemples de la spécification restent justes.
  ❌ Le panneau du lot F5 change, avec ses tests et ses planches.
C) Point pour le lot F7 seulement
  ✅ Les exemples de la spécification restent justes.
  ✅ Le lot F5 ne change pas.
  ❌ Deux écritures sur la même carte.
Net: réécrire des exemples contre retoucher un écran accepté ou mélanger deux écritures.
Header: Écriture des montants
Options:
A) Comme le lot F5 (recommended)
Tous les montants du lot (devis, acomptes, total, reste à facturer, excédent, coût horaire, main-d'œuvre, rentabilité, lignes du journal) s'écrivent « CHF » suivi de `floatformat:"2g"` : « CHF 12 000,00 » (virgule décimale, espace insécable entre les milliers), dans les gabarits et, pour le journal, par la même fonction `floatformat` de Django ; aucune fonction d'écriture nouvelle ; exemples de `spec.md`, `plan.md`, `research.md`, `data-model.md` et `quickstart.md` corrigés ; tests des écrans sur cette forme ; effort humain ~30 min / CC ~5 min.
B) Point décimal partout
Une écriture nouvelle « CHF 12 000.00 » (point décimal, espace fine) dans `finance.py`, utilisée aussi par le devis du panneau du lot F5 ; panneau du lot F5 retouché, avec ses tests et ses planches ; effort humain ~2 h / CC ~15 min.
C) Point pour le lot F7 seulement
L'écriture nouvelle pour les montants du lot ; le devis garde « 48 763,20 » ; deux écritures sur la même carte ; effort humain ~1 h / CC ~10 min.

State: approved
Actual answer: A) Comme le lot F5 — décision automatique autorisée (19.12.2026)
Accepted scope: chaque montant du lot (devis, acomptes, total, reste à facturer, excédent, coût horaire, main-d'œuvre, rentabilité) s'écrit « CHF » suivi de `floatformat:"2g"` dans les gabarits (« CHF 12 000,00 », virgule décimale, espace insécable entre les milliers), et les lignes du journal par la même fonction `floatformat` de Django (`django.template.defaultfilters`) ; aucune fonction d'écriture nouvelle (aucun `money.py`, D2) ; exemples corrigés dans `spec.md`, `plan.md`, `research.md`, `data-model.md` et `quickstart.md` ; tests des écrans (carte, récapitulatif, « À facturer », onglet « Coût horaire ») sur cette forme ; les tests de fuite cherchent les montants sous toutes les formes suisses (point, virgule, apostrophes, espaces)
History: —

### Outside voice

Running the outside voice automatically (standard step). Disable: `gstack-config set codex_reviews disabled`. Préflight : `CODEX_MODE: not_installed` (CLI codex absente) → relecteur natif de secours (sous-agent Plan, en arrière-plan, minuteur de cinq minutes ; le plan lui est donné par son chemin et ses lignes 1 à 206, à lire en entier, avec les décisions prises, les règles du projet et la liste des constats déjà trouvés).

Outside voice unavailable: no complete report within five minutes (the timer ended first; the reviewer was stopped, stop confirmed). Fix: install and log in to the Codex CLI so the outside voice runs in the foreground, or give the native reviewer a shorter excerpt of the plan. Continuing to planning decisions and Approval readiness. (OUTSIDE_VOICE_UNAVAILABLE)

Aucun constat extérieur, donc aucune tension entre modèles ; couverture extérieure manquante, consignée au journal des revues (`codex-plan-review`, `unavailable`). La revue de ce plan reste celle d'un seul relecteur ; la revue du code (`/gstack-review`) et la QA viendront avant la fusion.

### Suites (TODO)

Le dépôt n'a pas de `TODOS.md` : les suites vont au backlog (`docs/plans/backlog.md`) et au suivi (`docs/plans/current.md`), où Spec Kit et le projet les tiennent (AGENTS.md). Aucune suite proposée par cette revue : chaque constat est traité dans le lot (sections 1 à 4, R1 à R3) ; les limites que la spécification écrit déjà restent hors du lot (« NOT in scope » ci-dessous).

Approval readiness: PASS — R1 (D3, A), R2 (D4, A), R3 (D5, A) : chacune avec sa réponse « décision automatique autorisée (19.12.2026) » ci-dessus ; R2 porte le contrat de non-régression du montant du devis (vide, « 0 », « 48763.20 » et « 48763 » admis, bornes, refus de « -1 » avec son message, réaffichage, journal inchangé), repris tel quel dans le plan ; sélecteurs D1 (B) et D2 (B), décisions automatiques autorisées, qui n'approuvent aucun remède à eux seuls ; repris sans nouvelle question sous une approbation existante, comme preuves ou précisions de contrats déjà approuvés : constat 1.1 (journal, D-338), constat 1.3 (écriture du coût horaire, D-336), constat 1.4 (heures absentes, D-337), constat 1.6 (frontières vérifiées mécaniquement, AGENTS.md), constat 2.2 (champ de la saisie suisse, D-338), constat 2.3 (lien du récapitulatif, D-339), constat 2.5 (pire cas à 320 px, consigne de la session principale), constat 2.6 (bouton « Imprimer », D-339), constat 4.1 (objectif de performance du plan) ; correction factuelle sans changement de comportement : constat 1.5 ; manques de tests 1 à 12 : preuves requises de ces réponses et constats.

## Revue : sorties

### NOT in scope

- Appel à bexio et factures : lot F13 ; la référence d'un acompte reste un simple texte.
- Prix des travaux supplémentaires : le bureau facture dans bexio ; Fildeau ne porte que le classement.
- Prix d'achat du matériel et coût des sous-traitants : aucun prix d'achat dans Fildeau ; sous-traitants au lot F11.
- Statistiques sur plusieurs chantiers : lot F15.
- Coût horaire daté ou propre à chaque personne : un seul montant actuel (D-334).
- PDF du récapitulatif : le navigateur imprime la page (D-339).
- Compteur des travaux supplémentaires au tableau de bord : absent de la maquette s1-13 (D-339).
- Notification au bureau d'un travail noté : aucune (D-330).
- Lecture commune de `clean_quantity` et de `AmountField` : refusée (section 2, code partagé examiné : bornes, messages et formes différents).

### What already exists

- Verrou du chantier : `services._locked` (`apps/worksites/services.py:67`), repris par chaque geste du lot (research.md R8).
- Photos : `files.add_photos` (`apps/worksites/files.py:58`), `files.remove_photo` et `access.can_remove` (`apps/worksites/access.py:51`) servent aux photos des travaux ; un travail retiré garde les siennes, comme une observation retirée (`files.py:146`, R1).
- Historique : `sheets.history` (`apps/worksites/sheets.py:337`) lit déjà le type `worksite` ; `history_text` (`sheets.py:301`) reçoit les phrases des travaux et des acomptes (constat 1.1).
- Panneau du bureau : `sheets.office_panel` (`sheets.py:365`) reçoit la carte « Suivi financier ».
- « À facturer » : `provider.Provider.office` (`apps/worksites/provider.py:147`) et `_to_invoice_box.html:7`, enrichis (constats 2.3 et 4.1).
- Heures d'un chantier : registre `apps/worksites/hours.py:18` rempli par `apps/timesheets/sites.py:131` ; `minutes` ajouté (constat 1.4).
- Écriture des montants : `floatformat:"2g"` du devis (`_office_panel.html:9`), reprise telle quelle (R3).
- Réglage à une ligne : lecture comme `current_settings()` (`filter(pk=1).first()`), écriture comme `set_alert_delay` (`apps/notifications/urgent.py:506`, constat 1.3).
- Droits : `User.allows` et `access_policy` ; onglet de Paramètres par `TABS["settings"]` (`apps/core/sections.py:64`).
- Migration additive : `migration_problems` (`apps/core/migration_safety.py:83`).
- Nouveau (rien d'équivalent à réutiliser) : `extras.py`, `finance.py`, `views_finance.py`, `urls_cost.py`, `AmountField`, le gestionnaire `[data-print]`, l'icône `i-plus-square`, les classes `fin-`.

### Diagrams

Vie d'un travail supplémentaire (`apps/worksites/extras.py`, à reprendre dans sa docstring) :

```
 noter (équipe ou bureau) ──▶ À classer ──classer──▶ À facturer
                                │  ▲                   │  ▲
                                │  └──── classer ──────┘  │
                                └──classer──▶ Non facturable ──classer──┘
 classement : bureau seulement, reclassable tant que le chantier n'est pas facturé
 retirer (doux) : l'auteur tant que « À classer », le bureau tant que rien n'est figé (chantier
                  ni annulé ni facturé) ; ses photos restent photos du chantier (R1)
 chantier facturé (D-673) : ce qui a été classé avant la facture est figé avec elle ; le reste
                  (after_invoice) se classe ou se retire encore, en un geste
```

Calculs de la carte (`apps/worksites/finance.py`, à reprendre dans sa docstring) :

```
 timesheets.sites ──WorksiteHours(total, minutes | None)──▶ registre worksites.hours
 Worksite.quote_amount ──┐                                      │
 Deposit non retirés ────┼──▶ reste à facturer, excédent        │
 LabourCost (pk=1) ──────┴──▶ main-d'œuvre, rentabilité ◀───────┘ minutes
                               │ minutes None : « Heures pas disponibles », rien de calculé
                               ▼
 office_panel ──▶ Direction : tout ; Bureau : sans rentabilité ni coût ; terrain : jamais la carte
```

Nombres de « À facturer » (constat 4.1) :

```
 tableau de bord ──▶ provider.office(today) ──▶ boîtes ; invoice_box jamais rendue : aucune requête
 « À facturer »  ──▶ provider.office(today) ──▶ invoice_box rendue ──▶ une requête groupée
```

### Failure modes

| Chemin | Panne réaliste | Test ou traitement | Ce que voit la personne |
|---|---|---|---|
| Noter un travail | chantier annulé entre l'ouverture et l'envoi | refus sous verrou, test | message écrit |
| Noter un travail | double envoi du formulaire | jeton d'envoi : un seul travail (D-562, 22.12.2026), test | « Déjà enregistré », et quoi faire si la saisie avait changé (D-566) |
| Classer | référence de facture saisie au même moment | verrou avant la lecture de l'état, test de concurrence | refus écrit |
| Retirer un travail | photos perdues avec lui | photos gardées, test (R1) | photos toujours au chantier |
| Acompte | saisie suisse mal lue | `AmountField`, tests des formes et des refus | message du champ |
| Coût horaire | deux premiers réglages en même temps | `get_or_create` puis verrou, test de concurrence | aucune erreur, journal juste |
| Rentabilité | relevé des heures absent | `minutes` à `None`, test | « Heures pas disponibles » |
| « À facturer » | requête des nombres en échec | erreur du serveur, visible | page d'erreur, pas de chiffre faux |
| Pages du terrain | état ou montant glissé dans un gabarit | test de fuite (mots, montants, valeurs machine) | rien |
| Impression | JavaScript absent | l'impression du navigateur imprime la même page | bouton sans effet |

Aucune panne sans test, sans traitement et silencieuse : 0 critical gap.

### Worktree parallelization strategy

Sequential implementation, no parallelization opportunity. Un seul module principal (`apps/worksites`), écrit par une seule session (règle du programme). **Conflict flags** : `apps/core/static/core/site.css` et `apps/core/sections.py` (autres lots : ajouts groupés sous les classes `fin-`), `docs/project/decisions.md` et `docs/plans/current.md` (garder les deux côtés), `apps/worksites/migrations` (relire les branches sœurs avant de numéroter `0002`).

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports ajustés à un code existant à lire d'abord (environ 6x à 12x au lieu des 20x à 50x par défaut).

- [ ] **T1 (P1, human: ~1 h / CC: ~10min)** — worksites (journal) — Journaliser travaux et acomptes sous le chantier et les écrire en phrases dans l'historique
  - Surfaced by: Architecture n°1 ; Test review, manque 11
  - Files: `apps/worksites/extras.py`, `apps/worksites/finance.py`, `apps/worksites/sheets.py`, `tests/worksites/test_views_office.py`
  - Verify: `uv run pytest tests/worksites/test_views_office.py -q`
- [ ] **T2 (P1, human: ~1 h / CC: ~10min)** — worksites (travaux) — Retirer un travail sans retirer ses photos
  - Surfaced by: R1 (D3) ; Test review, manque 1
  - Files: `apps/worksites/extras.py`, `tests/worksites/test_extras.py`
  - Verify: `uv run pytest tests/worksites/test_extras.py -q`
- [ ] **T3 (P1, human: ~2 h / CC: ~15min)** — worksites (formulaires) — `AmountField` en champ texte au clavier décimal, et montant du devis avec son contrat de non-régression
  - Surfaced by: R2 (D4) ; Code Quality n°2 ; Test review, manques 2 et 7
  - Files: `apps/worksites/forms.py`, `tests/worksites/test_amounts.py`, `tests/worksites/test_office_gestures.py`
  - Verify: `uv run pytest tests/worksites/test_amounts.py tests/worksites/test_office_gestures.py -q`
- [ ] **T4 (P1, human: ~1 h / CC: ~10min)** — gabarits — Écrire chaque montant « CHF » suivi de `floatformat:"2g"`
  - Surfaced by: R3 (D5) ; Code Quality n°1 ; Test review, manque 3
  - Files: `apps/worksites/templates/worksites/_finance_card.html`, `recap.html`, `_to_invoice_box.html`, `tests/worksites/test_finance_views.py`
  - Verify: `uv run pytest tests/worksites/test_finance_views.py -q`
- [ ] **T5 (P1, human: ~1 h / CC: ~10min)** — worksites (coût horaire) — Premier réglage par `get_or_create`, les suivants sous verrou, journal d'un changement seulement
  - Surfaced by: Architecture n°3 ; Test review, manque 4
  - Files: `apps/worksites/finance.py`, `apps/worksites/views_finance.py`, `tests/worksites/test_labour_cost.py`
  - Verify: `uv run pytest tests/worksites/test_labour_cost.py -q`
- [ ] **T6 (P1, human: ~1 h / CC: ~10min)** — registre des heures — `minutes` à `None` par défaut et « Heures pas disponibles »
  - Surfaced by: Architecture n°4 ; Test review, manque 5
  - Files: `apps/worksites/hours.py`, `apps/timesheets/sites.py`, `apps/worksites/finance.py`, `tests/timesheets/test_sites.py`, `tests/worksites/test_finance_views.py`
  - Verify: `uv run pytest tests/timesheets/test_sites.py tests/worksites/test_finance_views.py -q`
- [ ] **T7 (P2, human: ~15 min / CC: ~3min)** — frontières — `COST_LINKS` pour `hourly_cost:settings`
  - Surfaced by: Architecture n°6 ; Test review, manque 6
  - Files: `tests/test_boundaries.py`
  - Verify: `uv run pytest tests/test_boundaries.py -q`
- [ ] **T8 (P1, human: ~1 h / CC: ~10min)** — « À facturer » — Lien « Récapitulatif » à côté de la ligne du chantier, jamais dedans
  - Surfaced by: Code Quality n°3 ; Test review, manque 8
  - Files: `apps/worksites/templates/worksites/_to_invoice_box.html`, `tests/worksites/test_billing.py`
  - Verify: `uv run pytest tests/worksites/test_billing.py -q`
- [ ] **T9 (P2, human: ~1 h / CC: ~10min)** — fiche (tuile) — Trait d'union conditionnel, icône `i-plus-square` et parcours à 320 px avec trois et quatre tuiles
  - Surfaced by: Code Quality n°5 ; Test review, manque 12
  - Files: `apps/core/static/core/site.css`, `apps/worksites/templates/worksites/detail.html`, `tests/e2e/test_finance.py`
  - Verify: parcours E2E à 320 px dans les polices de la CI (image `fildeau-dev-cifonts`)
- [ ] **T10 (P2, human: ~30 min / CC: ~5min)** — impression — Gestionnaire `[data-print]` dans `core/shell.js`
  - Surfaced by: Code Quality n°6
  - Files: `apps/core/static/core/shell.js`, `apps/worksites/templates/worksites/recap.html`
  - Verify: `tests/e2e/test_finance.py` (le bouton appelle l'impression), en-tête CSP inchangée
- [ ] **T11 (P1, human: ~1 h / CC: ~10min)** — fournisseur des chantiers — Nombres de « À facturer » calculés au rendu de la boîte seulement
  - Surfaced by: Performance n°1 ; Test review, manque 10
  - Files: `apps/worksites/provider.py`, `tests/worksites/test_provider.py`
  - Verify: `uv run pytest tests/worksites/test_provider.py -q`
- [ ] **T12 (P1, human: ~1 h / CC: ~10min)** — droits — Test de fuite des valeurs machine des états sur les pages servies au terrain
  - Surfaced by: Test review, manque 9
  - Files: `tests/worksites/test_finance_access.py`
  - Verify: `uv run pytest tests/worksites/test_finance_access.py -q`

Ces tâches seront reprises dans `tasks.md` par `/speckit-tasks` (Spec Kit possède la liste ; cette liste en donne l'origine). Le constat 1.5 (raison de research.md) est déjà corrigé dans les documents : aucune tâche.

### Unresolved decisions
Aucune : chaque choix de cette revue a une réponse (décisions automatiques autorisées).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=1 verdict=complete`), 1 unverified premises
- Architecture Review: 6 issues found
- Code Quality Review: 6 issues found
- Test Review: diagram produced, 12 gaps identified
- Performance Review: 1 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de `TODOS.md` ; aucune suite : chaque constat est traité dans le lot)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback started, no complete report within five minutes (stopped) ; outside coverage unavailable
- Parallelization: 1 lanes, 0 parallel / 1 sequential
- Lake Score: 0/3 = answers picking a 10/10 option / answers scored for Completeness (D3, D4 et D5 : l'option retenue vaut 9/10, la plus complète de chaque question)

Suppressed findings: none.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback: no complete report within five minutes) | — |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 25 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback started, then stopped by the five-minute timer without a complete report; no outside findings, no outside coverage claimed.
- **VERDICT:** no review CLEAR yet — Eng Review ISSUES OPEN (25 findings applied to the plan or mapped to tasks T1–T12, 0 critical gaps, every decision approved by authorized auto-decision); eng review required

NO UNRESOLVED DECISIONS
