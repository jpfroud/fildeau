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
- Fuites : chaque page servie au terrain relue pour les mots du lot et des montants distinctifs écrits de toutes les manières suisses ; contexte du Bureau sans rentabilité ni coût horaire ; historique du chantier sans coût horaire.
- Concurrence : classement ou acompte contre saisie de la référence de facture ; deux classements ; double retrait.
- Migrations, et l'état de la version en service relu (`tests/test_data_intact.py`).
- Nombre de requêtes épinglé : fiche avec 50 travaux et 20 acomptes, récapitulatif, « À facturer » avec 20 chantiers terminés.

Playwright au téléphone (390 × 844) et au bureau (1280 × 800), avec axe. Aucun défilement horizontal à 320 px, avec le pire cas fixe : un mot de 30 lettres (« W » puis 29 « m ») dans une description, une référence d'acompte et un nom, en polices de la CI (image `fildeau-dev-cifonts`).

**Target Platform**: serveur Linux (image distroless) ; navigateurs de bureau et mobiles récents.

**Project Type**: application web serveur (rendu HTML, HTMX seulement là où il sert déjà).

**Performance Goals**:

- Fiche d'un chantier : un nombre fixe de requêtes de plus pour les travaux supplémentaires, leurs photos, les acomptes et le coût horaire, quel que soit leur nombre ; les heures viennent du calcul que le panneau fait déjà (lot F6).
- « À facturer » : une requête groupée de plus pour les nombres de travaux de tous les chantiers terminés.
- Fiche avec 50 travaux et 20 acomptes, récapitulatif, « À facturer » avec 20 chantiers terminés : chacun en moins de 2 s sur l'instance locale (SC-008).

**Constraints**:

- CSP stricte : aucun style ni script en ligne (le bouton « Imprimer » passe par `core/shell.js`).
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
- `apps/worksites/money.py` : champ de formulaire `AmountField` (saisie suisse) et écriture « CHF 12 000.00 » (séparateur de milliers : espace insécable fine, comme `floatformat:"2g"` aujourd'hui).
- `apps/worksites/views_finance.py` : les sept adresses ; `urls.py` et `urls_cost.py`.
- Lu sans changement de frontière : `apps.interventions.models.duration_label` (écriture des heures), `apps.worksites.hours` (heures du lot F6, avec `minutes` en plus, D-337).

### Travaux supplémentaires (US1, US2 ; D-330, D-331)

- **Noter** : formulaire d'une observation (`PhotosMixin`, étape facultative, description de 2 000 caractères au plus) ; `extras.add` crée le travail, puis ses photos (`Photo.extra_work`, étape du travail), et l'inscrit au journal ; `after_invoice` vrai si le chantier est facturé à cet instant.
- **Liste** : `sheets.sheet` lit les travaux non retirés (une requête) et range leurs photos (déjà lues avec celles du chantier) ; pour le terrain, une vue réduite `ExtraWorkView` sans état ; pour le bureau, `OfficeExtraWorkView` avec état, « Noté après la facture » et gestes permis.
- **Classer** : POST `state=billable|not_billable` ; `extras.classify` refuse sur un chantier annulé ou facturé (message qui explique comment rouvrir la facturation) ; même état : rien.
- **Retirer** : son auteur si « À classer », le bureau si le chantier n'est ni annulé ni facturé ; photos retirées avec lui ; fichiers effacés après la validation (comme `files.remove_observation`).
- **Étape** : `services.remove_step` refuse aussi une étape qui a un travail non retiré (`STEP_USED` élargi).
- **Aucune notification** (D-330) : la carte du bureau compte les travaux « À classer ».

### Acomptes, reste à facturer, budget (US4, US5 ; D-332, D-333)

- **Acompte** : formulaire `DepositForm` (`AmountField` de 0.01 à 9 999 999 999.99, date proposée aujourd'hui, ni future ni avant 2000, référence de 50 caractères) ; `finance.add_deposit` et `finance.remove_deposit` refusent sur un chantier annulé ou facturé.
- **Budget** : champ « Budget d'heures (facultatif) » de `WorksiteForm` (entier de 1 à 99 999) ; `services.update_worksite` le suit au journal comme les autres champs (`WORKSITE_FIELDS`, `FIELD_NAMES`).
- **Montant du devis** : `quote_amount` passe à `AmountField` (même saisie suisse, mêmes bornes qu'aujourd'hui).

### Rentabilité et coût horaire (US6 ; D-334, D-337, D-338)

- `finance.profitability(quote, minutes, rate)` (R4) ; appelée seulement si `user.allows("direction")` ; sinon la carte reçoit `profit=None` et aucun montant du coût horaire.
- Onglet « Coût horaire » (`/reglages/cout-horaire/`, politique `direction`) : montant actuel, dernier réglage, changements passés (journal `labour_cost`, lu seulement ici) ; ajouté à `TABS["settings"]` et à `EXACT` dans `apps/core/sections.py`.
- `WorksiteHours.minutes` : rempli par `apps/timesheets/sites.py` avec le total arrondi déjà calculé.

### Récapitulatif et « À facturer » (US3 ; D-331, D-339)

- `/chantiers/<numéro>/recapitulatif/`, politique `office` : servi pour un chantier « Terminé » ou « Facturé » (`states.summary`) ; sinon retour à la fiche avec « Le récapitulatif se fait à la fin du chantier : toutes ses étapes doivent être terminées. »
- Contenu : chantier (numéro, nom, lieu, client, période, devis), travaux « À facturer » (description, date, auteur, étape, photos), « Non facturable », « À classer » signalés (« Noté après la facture » s'il y a lieu), acomptes, total, reste à facturer sur le devis ; jamais la rentabilité.
- Impression : la feuille `@media print` commune ; bouton « Imprimer » (`data-print`, `core/shell.js`).
- « À facturer » : `provider.Provider.office` lit les nombres par état pour les chantiers terminés en une requête groupée et les passe aux cartes de `_to_invoice_box.html` (« 1 travail supplémentaire à facturer », « 2 à classer », lien « Récapitulatif »).

### Écrans (research.md R7)

- **Fiche** : quatrième tuile « Travaux supplémentaires » (bleue, icône « plus dans un carré », maquette s1-10), au téléphone et au bureau, sauf chantier annulé ; bloc « Travaux supplémentaires (n) » dans l'onglet « Étapes », après les observations du chantier.
- **Panneau du bureau** : sous-bloc « Suivi financier » après « Heures jusqu'à maintenant » : devis ; acomptes (liste, total, « Ajouter un acompte », « Retirer ») ; reste à facturer ; budget (si fixé) ; nombres de travaux par état ; lien « Récapitulatif » ; pour la Direction : rentabilité et son détail, ou ce qui manque, avec un lien vers « Coût horaire ».
- **Pages nouvelles** : formulaire d'un travail supplémentaire (comme une observation), formulaire d'un acompte, récapitulatif, onglet « Coût horaire » ; style « Noir Premium » des pages déjà faites ; classes `fin-`.
- **Accessibilité** : états écrits, jamais la couleur seule ; cibles de 44 px au téléphone ; libellés des boutons explicites (« Classer « À facturer » : <début de la description> » pour les lecteurs d'écran).

### Droits et menaces (TM-080 à TM-084)

| Menace | Parade | Preuve |
|---|---|---|
| TM-080 Fuite au terrain : état d'un travail, montants, acomptes, budget, « À facturer » | contexte du terrain construit sans ces valeurs ; adresses du bureau à politique `office` | tests de fuite sur chaque page servie au terrain (mots du lot, montants distinctifs), 403 sur chaque adresse du bureau |
| TM-081 Fuite au Bureau : rentabilité, coût horaire | calcul seulement pour la Direction ; journal `labour_cost` lu seulement par l'onglet de la Direction ; récapitulatif sans rentabilité | test du contexte du Bureau, test de l'historique, 403 sur l'onglet |
| TM-082 Gestes interdits et objets d'un autre chantier | politique par vue ; objets lus dans le chantier visible | tests 403 et 404 par rôle, travail et acompte d'un autre chantier |
| TM-083 Montants faux : négatif, nul, énorme, trois décimales, forme ambiguë | `AmountField`, bornes, contraintes de la base ; `Decimal` et arrondi écrit | tests des formes admises et refusées, test de la base (contrainte) |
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
├── money.py               nouveau : AmountField, écriture des montants
├── forms.py               ExtraWorkForm, DepositForm, LabourCostForm ; hours_budget ; quote_amount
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
apps/core/static/core/     site.css (classes fin-), shell.js (bouton « Imprimer »)
config/urls.py             inclusion de urls_cost
tests/worksites/           test_finance_rules.py, test_money.py, test_extras.py,
                           test_deposits.py, test_finance_views.py, test_finance_access.py,
                           test_recap.py (nouveaux) ; test_billing.py, test_steps.py retouchés
tests/timesheets/          minutes du total
tests/e2e/test_finance.py  parcours au téléphone et au bureau, 320 px, axe
```

## Rollout

- **Migration** : `worksites/0002`, additive, contrôlée en CI et à la répétition du déploiement (code 10 si elle ne l'était pas).
- **Données** : aucune reprise ; aucun coût horaire réglé au départ (la rentabilité le dit) ; aucun budget ; les chantiers existants n'ont ni travail ni acompte.
- **Serveur** : aucune étape (aucune tâche, aucun minuteur, aucun réglage).
- **Préproduction** : `seed_demo_worksites` y ajoute les données fictives du lot à la prochaine remise à neuf.
- **Retour arrière** : la version précédente ignore les tables et colonnes nouvelles ; les travaux et acomptes saisis restent en base et réapparaissent avec la version suivante.
- **Livraison** : une PR, revue GStack propre, CodeQL lu, branche à jour avec `main`, fusion automatique en commit de fusion (D-078), mise en ligne automatique après la CI de `main`.

## Complexity Tracking

Aucune exception à la constitution.
