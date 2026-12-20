# Tasks: Suivi financier des chantiers

**Input**: Design documents from `specs/020-suivi-financier/` (spec, plan avec sa revue technique, research, data-model, contracts/routes.md, quickstart, checklists/securite-integration.md)
**Prerequisites**: plan.md, spec.md ; branche `f7-suivi-financier`, avec `main` fusionnée après la PR 53 (`0cc0181`, 19.12.2026) ; plan revu (`1e2223c`)

**Tests**: demandés (constitution IV).

- Chaque tranche écrit ses tests avec le code, d'abord pour :
  - les calculs ;
  - les règles d'état et le verrou du chantier ;
  - la saisie des montants ;
  - les droits négatifs.
- Les éléments interdits au terrain sont cherchés dans chaque réponse qui lui est servie : mots du lot, valeurs machine des états, montants dans toutes les écritures suisses.
- Concurrence : deux connexions, pour un classement ou un acompte contre la saisie de la référence de facture, deux classements, deux premiers réglages du coût horaire.
- Migration additive, et l'état de la version en service relu.
- E2E au téléphone et au bureau, avec axe et le pire cas fixe à 320 px.

**Organization**: mise en place, fondations, puis une phase par user story dans l'ordre des priorités (US1 à US3 en P1, US4 à US6 en P2), puis finitions et livraison. Les tâches T1 à T12 de la revue technique (`plan.md`, « Implementation Tasks ») sont reprises ici ; chacune cite sa tâche d'origine.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : peut avancer en parallèle (fichiers différents, sans dépendance)
- **[Story]** : US1 à US6 de la spec

## Phase 1: Setup

- [X] T001 Relire le code touché :
  - `apps/worksites` : `models.py`, `services.py` (`_locked`, `update_worksite`, `WORKSITE_FIELDS`, `remove_step`, `step_has_photo`), `files.py` (`add_photos`, `remove_photo`, `remove_observation`), `access.py` (`can_remove`), `states.py` (`summary`), `sheets.py` (`sheet`, `office_panel`, `history`, `history_text`, `FIELD_NAMES`), `provider.py` (`office`), `forms.py` (`WorksiteForm`, `PhotosMixin`, `ObservationForm`), `views.py`, `views_files.py`, `urls.py`, `hours.py`, `seed_demo_worksites.py` ;
  - gabarits `detail.html`, `_office_panel.html`, `_observation.html`, `observation_form.html`, `_step.html`, `_to_invoice_box.html` ;
  - ailleurs : `apps/timesheets/sites.py`, `apps/core/sections.py` (`TABS`, `EXACT`), `apps/core/static/core/shell.js` et `site.css` (icônes, `@media print`), `apps/notifications/urgent.py` (`set_alert_delay`) ;
  - tests : `tests/worksites/make.py` (`QUOTE_AMOUNT_TEXTS`), `tests/worksites/test_views_field.py`, `tests/test_boundaries.py`, `tests/test_access_inventory.py`, `tests/test_data_intact.py`.
- [X] T002 Kit local `.local/recette-look/outils-f7/` dans la copie `fildeau`, hors Git : copie de `outils-f6`, port 8805, conteneurs `fildeau-f7-*`, réseau `fildeau-f7`, `FILDEAU_REPO` vers `fildeau-f7`, sa propre copie du mot de passe de test.
- [X] T003 [P] Relevé des mises en ligne D-078 dans `docs/plans/current.md`, avant T037 :
  - fusion de `main` après la PR 55, avec sa note « PR 53 fusionnée, déploiement sauté, mise en ligne avec le correctif de la PR 55 » ;
  - la mise en ligne de la PR 55, qui met aussi en ligne le lot F6, avec les preuves envoyées par la session principale (run, sonde, version, pages protégées).

## Phase 2: Foundational (bloque toutes les stories)

- [X] T004 [P] Modèles `apps/worksites/models.py` et migration `apps/worksites/migrations/0002_finance.py`, seulement des ajouts, avec les contraintes de data-model.md :
  - data-model.md `ExtraWork.worksite`, `ExtraWork.step`, `ExtraWork.text`, `ExtraWork.author`, `ExtraWork.created_at`, `ExtraWork.state`, `ExtraWork.classified_at`, `ExtraWork.classified_by`, `ExtraWork.after_invoice`, `ExtraWork.removed_at`, `ExtraWork.removed_by` ;
  - data-model.md `Deposit.worksite`, `Deposit.amount`, `Deposit.date`, `Deposit.reference`, `Deposit.created_at`, `Deposit.created_by`, `Deposit.removed_at`, `Deposit.removed_by` ;
  - data-model.md `LabourCost.id`, `LabourCost.hourly_rate`, `LabourCost.updated_at`, `LabourCost.updated_by` ;
  - data-model.md `Worksite.hours_budget` et `Photo.extra_work` ;
  - numéro de la migration choisi après avoir relu les migrations de `worksites` sur les branches sœurs ;
  - tests `tests/worksites/test_models.py` : chaque contrainte refuse sa valeur interdite ; `tests/test_migration_safety.py` passe.
- [X] T005 [P] Calculs purs dans `apps/worksites/finance.py` (research.md R4, D-338), en `Decimal`, arrondi `ROUND_HALF_UP`. Tests d'abord dans `tests/worksites/test_finance_rules.py` :
  - reste à facturer sur le devis, jamais négatif ; excédent des acomptes ; devis absent ; devis à 0 ;
  - main-d'œuvre au centime ; rentabilité ; part du devis au dixième (aucune pour un devis à 0) ; perte ; coût absent ;
  - budget consommé en pour cent entier ; dépassement ;
  - minutes à `None` : rien de calculé ;
  - arrondis à la moitié ;
  - cas du critère SC-001 : CHF 6 272,50, CHF 5 727,50, 47,7 % ; CHF 5 500,00 d'acomptes et CHF 6 500,00 de reste.
- [X] T006 [P] Champ `AmountField` dans `apps/worksites/forms.py` (research.md R4 ; tâche T3 de la revue) :
  - champ texte `inputmode="decimal"`, `autocomplete="off"`, lecture sur le serveur, bornes données par chaque champ ;
  - tests d'abord dans `tests/worksites/test_amounts.py` : formes admises (« 12'500.50 », « 12 500,50 », « 12’500 », espaces insécables), formes refusées (point et virgule mêlés, plus de deux décimales, nul, négatif, au-delà de la borne), chacune avec son message.
- [X] T007 [P] Registre des heures du lot F6 (D-337 ; tâche T6 de la revue) :
  - data-model.md `WorksiteHours.minutes` dans `apps/worksites/hours.py`, `None` par défaut ;
  - rempli par `apps/timesheets/sites.py` avec le total arrondi qu'écrit déjà `total` ;
  - tests `tests/worksites/test_hours_registry.py` (sans fournisseur : `None`) et `tests/timesheets/test_sites.py` (minutes égales au total affiché) ;
  - pages du lot F6 inchangées.
- [X] T008 [P] Relecture des réponses du terrain dans `tests/worksites/test_finance_access.py` (research.md R9 ; tâche T12 de la revue) :
  - liste des éléments interdits : mots du lot, valeurs machine `to_classify`, `billable`, `not_billable`, `after_invoice`, classes `fin-` d'état, montants distinctifs écrits de toutes les manières suisses comme `QUOTE_AMOUNT_TEXTS` ;
  - aide `_field_pages`, que chaque story complète.

## Phase 3: User Story 1 - L'intervenant note un travail supplémentaire (P1) 🎯 MVP

**Goal**: la tuile « Travaux supplémentaires », le formulaire et la liste de l'onglet « Étapes », sans aucun état pour le terrain.
**Independent Test**: spec §US1 (« Remplacement d'une vanne d'arrêt », étape 2, deux photos ; vu par l'équipe et par le bureau ; aucune page du technicien ne contient d'état).

- [X] T009 [US1] Noter un travail : `extras.add` dans `apps/worksites/extras.py`, avec dans sa docstring le schéma de vie d'un travail (plan, « Diagrams »). Tests d'abord dans `tests/worksites/test_extras.py`.
  - Verrou du chantier (`services._locked`) avant la lecture de son état.
  - Travail créé, puis ses photos par `files.add_photos` (data-model.md `Photo.extra_work`, étape du travail).
  - data-model.md `ExtraWork.after_invoice` vrai sur un chantier facturé.
  - Journal `worksite.extra_add`, champ `extra:<id>`.
  - `ExtraWorkForm` dans `apps/worksites/forms.py`, comme `ObservationForm` :
    - data-model.md `ExtraWork.text` : description obligatoire, pas seulement des espaces ;
    - data-model.md `ExtraWork.step` : étape facultative parmi les étapes non retirées du chantier ; `?etape=` ne préchoisit qu'une étape de ce chantier.
  - Vue `extra_add` dans `apps/worksites/views_finance.py` : politique `authenticated`, puis le chantier visible (404 sinon). Adresse `worksites:extra_add` dans `apps/worksites/urls.py`. Gabarit `apps/worksites/templates/worksites/extra_form.html`. Retour à l'onglet « Étapes ».
  - Politique inscrite dans l'inventaire `tests/test_access_inventory.py`.
  - Cas testés :
    - l'équipe et le bureau notent ;
    - un technicien hors de l'équipe reçoit 404 ;
    - chantier annulé refusé ;
    - étape d'un autre chantier ou retirée refusée ;
    - photos aux règles du lot F5 ;
    - aucune notification créée.
- [X] T010 [US1] Fiche du chantier, testée dans `tests/worksites/test_views_field.py` et `tests/worksites/test_views_office.py` :
  - Tuile « Travaux supplémentaires » dans `apps/worksites/templates/worksites/detail.html` (research.md R7 ; tâche T9 de la revue) :
    - bleue, libellé « Travaux supplé&shy;mentaires » ;
    - icône nouvelle `i-plus-square` dans `apps/core/static/core/site.css` ;
    - trois tuiles au téléphone d'un technicien, quatre au bureau ;
    - absente d'un chantier annulé.
  - Bloc « Travaux supplémentaires (n) » de l'onglet « Étapes » (`apps/worksites/templates/worksites/_extras.html`), après les observations, du plus récent au plus ancien.
  - Vue réduite `ExtraWorkView` pour le terrain dans `apps/worksites/sheets.py` : description, auteur, date, étape, vignettes, retrait permis, sans aucun état.
- [X] T011 [US1] Étapes (data-model.md « Step »), tests dans `tests/worksites/test_steps.py` :
  - `services.remove_step` refuse une étape qui a un travail non retiré (`STEP_USED` élargi) ;
  - les photos d'un travail comptent pour `step_has_photo` et s'affichent dans les vignettes de son étape.
- [X] T012 [US1] Retrait par l'auteur, tant que son travail est « À classer » et le chantier non annulé (`extras.remove` ; tâche T2 de la revue) :
  - vue `extra_remove` : politique `authenticated`, puis le chantier visible ; 403 pour qui n'en a pas le droit ;
  - le travail retiré sort des listes ; ses photos restent photos du chantier, aucun fichier effacé ;
  - retrait déjà fait : rien ne change, avec un message ;
  - une fois le travail classé, le retrait de l'auteur est refusé avec « Ce travail ne peut plus être retiré : demandez au bureau. », sans état (D-330) ;
  - journal `worksite.extra_remove` ;
  - tests dans `tests/worksites/test_extras.py`.
- [X] T013 [US1] Pages du terrain ajoutées à `tests/worksites/test_finance_access.py` :
  - fiche du chantier avec des travaux de chaque état, dont un noté après la facture ;
  - formulaire, et sa réponse refusée (POST invalide) ;
  - photo et vignette d'un travail ;
  - aucun élément interdit trouvé.

## Phase 4: User Story 2 - Le bureau classe les travaux supplémentaires (P1)

**Goal**: classer, reclasser et retirer au bureau, avec l'historique ; le terrain ne voit toujours rien.
**Independent Test**: spec §US2 (« À facturer », « Non facturable », puis « À facturer » ; trois lignes dans l'historique ; aucun état chez le technicien).

- [X] T014 [US2] Classer : `extras.classify`. Tests d'abord dans `tests/worksites/test_extras.py`.
  - Verrou du chantier, puis l'état lu.
  - data-model.md `ExtraWork.state`, `ExtraWork.classified_at`, `ExtraWork.classified_by`.
  - Même état : rien n'est écrit.
  - Chantier annulé ou facturé : refus, avec le message qui dit comment rouvrir la facturation.
  - Journal `worksite.extra_classify`, avec l'ancien et le nouveau libellé.
  - Vue `extra_classify` : politique `office`, puis l'objet du chantier. Adresse `worksites:extra_classify`.
  - Cas testés :
    - le technicien reçoit 403 ;
    - un travail d'un autre chantier reçoit 404 ;
    - un travail retiré : retour à la fiche avec un message, rien ne change ;
    - deux classements en même temps (deux connexions) : le dernier compte, les deux au journal ;
    - classement pendant la saisie de la référence de facture.
- [X] T015 [US2] Retrait par le Bureau ou la Direction, tant que le chantier n'est ni annulé ni facturé (`extras.remove`), testé dans `tests/worksites/test_extras.py`. Cas testés :
  - l'auteur ne retire plus son travail une fois classé : refus avec le message sans état de T012 ;
  - retrait double : rien ne change ;
  - retrait pendant un classement.
- [X] T016 [US2] Vue du bureau `OfficeExtraWorkView` dans `apps/worksites/sheets.py`, rendue par `_extras.html` :
  - état écrit dans une pastille, « Noté après la facture » ;
  - boutons « À facturer » et « Non facturable », avec un nom accessible (« Classer « À facturer » : <début de la description> ») ;
  - sur un chantier facturé, le refus écrit à la place des boutons ;
  - tests dans `tests/worksites/test_views_office.py`, dont un test du contexte : la vue du terrain n'a aucun de ces champs.
- [X] T017 [US2] Phrases de `worksite.extra_add`, `worksite.extra_classify` et `worksite.extra_remove` dans `sheets.history_text` (constat 1.1 ; tâche T1 de la revue), testées dans `tests/worksites/test_views_office.py` : l'historique du bureau les lit, le terrain ne reçoit jamais l'historique.

## Phase 5: User Story 3 - Récapitulatif automatique en fin de chantier et « À facturer » (P1)

**Goal**: le récapitulatif d'un chantier terminé ou facturé, imprimable ; les nombres de travaux et le lien dans « À facturer ».
**Independent Test**: spec §US3 (dernière étape terminée ; « 1 travail supplémentaire à facturer » dans « À facturer » ; le récapitulatif liste le travail avec ses photos, pas les non facturables parmi ceux à facturer).

- [X] T018 [US3] Récapitulatif : contenu construit par `finance.recap` dans `apps/worksites/finance.py`. Tests d'abord dans `tests/worksites/test_recap.py`.
  - Vue `recap` : politique `office`, puis l'objet du chantier. Adresse `worksites:recap`. Gabarit `apps/worksites/templates/worksites/recap.html`.
  - Servi pour un chantier « Terminé » ou « Facturé » ; sinon retour à la fiche avec le message du plan.
  - Contenu :
    - travaux à facturer, avec description, date, auteur, étape et photos ;
    - non facturables à part ;
    - travaux à classer signalés, avec « Noté après la facture » s'il y a lieu ;
    - acomptes, total, reste à facturer ;
    - jamais la rentabilité, même pour la Direction.
  - Feuille `@media print` commune.
  - Politique inscrite dans l'inventaire.
  - Le technicien reçoit 403.
  - Nombre de requêtes du récapitulatif épinglé, avec 50 travaux et 20 acomptes.
- [X] T019 [P] [US3] Gestionnaire `[data-print]` dans `apps/core/static/core/shell.js` (tâche T10 de la revue) : bouton « Imprimer » du récapitulatif, aucun script en ligne, en-tête CSP inchangée.
- [X] T020 [US3] « À facturer » (tâches T8 et T11 de la revue) :
  - `provider.Provider.office` lit en une requête groupée, au rendu de la boîte seulement, le nombre de travaux non retirés par état des chantiers terminés ;
  - la ligne de `apps/worksites/templates/worksites/_to_invoice_box.html` montre « 1 travail supplémentaire à facturer » et « 2 à classer », avec les pluriels ;
  - la ligne mène toujours à la fiche ; le lien « Récapitulatif » la suit dans le même élément de liste, jamais dedans ;
  - bloc à part « Notés après la facture » : chantiers facturés qui ont un travail noté après la facture encore « À classer », chacun menant à sa fiche, lus dans la même requête groupée, hors du compteur du tableau de bord (D-331) ;
  - tests dans `tests/worksites/test_provider.py` : tableau de bord toujours à une requête, page « À facturer » à une requête de plus ;
  - tests dans `tests/worksites/test_billing.py` : contenu de la ligne, place du lien ; un travail non facturable ou retiré n'est jamais compté à facturer (SC-002) ; un chantier facturé paraît dans « Notés après la facture » tant que son travail noté après la facture est « À classer », puis en sort.

## Phase 6: User Story 4 - Acomptes et reste à facturer (P2)

**Goal**: ajouter et retirer des acomptes ; la carte « Suivi financier » avec le devis, les acomptes et le reste à facturer.
**Independent Test**: spec §US4 (devis CHF 12 000,00 ; acomptes de CHF 3 000,00 et CHF 2 500,00 : total CHF 5 500,00, reste CHF 6 500,00 ; un acompte retiré sort des totaux et reste au journal).

- [X] T021 [US4] Acomptes : `finance.add_deposit` et `finance.remove_deposit` (verrou du chantier, puis son état lu). Tests d'abord dans `tests/worksites/test_deposits.py`.
  - `DepositForm` dans `apps/worksites/forms.py` :
    - data-model.md `Deposit.amount` par `AmountField` ;
    - data-model.md `Deposit.date` : aujourd'hui (Zurich) proposé ;
    - data-model.md `Deposit.reference` : espaces de bord retirés.
  - Vues `deposit_add` et `deposit_remove` : politique `office`, puis l'objet du chantier. Adresses de contracts/routes.md. Gabarit `apps/worksites/templates/worksites/deposit_form.html`. Politiques inscrites dans l'inventaire.
  - Journal `worksite.deposit_add` et `worksite.deposit_remove`, champ `deposit:<id>`, montant écrit comme à l'écran (« CHF 3 000,00 du 05.12.2026, réf. … »).
  - Cas testés :
    - chantier annulé ou facturé refusé avec un message ;
    - retrait double : rien ne change ;
    - le technicien reçoit 403 ;
    - un acompte d'un autre chantier reçoit 404 ;
    - acompte pendant la saisie de la référence de facture ;
    - date future ou avant 2000 refusée ;
    - formes du quickstart refusées (« 0 », « -5 », « 12.345 », « 1.000,50 »).
- [X] T022 [US4] Carte « Suivi financier », construite par `finance.card` et passée par `sheets.office_panel`, rendue par `apps/worksites/templates/worksites/_finance_card.html` dans `_office_panel.html`, après « Heures jusqu'à maintenant ». Tests dans `tests/worksites/test_finance_views.py`, qui épinglent l'écriture exacte (« CHF 12 000,00 ») et chaque cas.
  - Contenu :
    - devis ;
    - acomptes : liste, total, « Ajouter un acompte », « Retirer » ;
    - reste à facturer, ou ce qui manque pour le calculer ;
    - excédent écrit en mots et en couleur (« Acomptes au-delà du devis de CHF … ») ;
    - nombres de travaux par état, et « noté après la facture » ;
    - lien « Récapitulatif » pour un chantier terminé ou facturé.
  - Chaque montant s'écrit « CHF » suivi de `floatformat:"2g"` (research.md R4 ; tâche T4 de la revue).
  - Nombre de requêtes de la fiche épinglé avec 50 travaux et 20 acomptes, au bureau et au terrain (plan, « Testing »).
- [X] T023 [US4] Montant du devis par `AmountField` dans `WorksiteForm`, avec le contrat de non-régression (research.md R2 et R4 ; tâche T3 de la revue). Tests dans `tests/worksites/test_office_gestures.py` :
  - vide, « 0 », « 48763.20 » et « 48763 » admis comme avant ;
  - « 12'500.50 » admis ;
  - « -1 » refusé avec « Le montant du devis ne peut pas être négatif. » ;
  - le montant réaffiché se relit sans erreur ;
  - journal du champ inchangé.
- [X] T024 [US4] Adresses des acomptes ajoutées aux refus du terrain dans `tests/worksites/test_finance_access.py` : 403 sur chaque adresse du bureau du lot, rien n'est changé.

## Phase 7: User Story 5 - Budget d'heures facultatif (P2)

**Goal**: le budget sur la fiche, comparé aux heures du chantier dans la carte.
**Independent Test**: spec §US5 (80 h et 96 h 30 : « 96 h 30 sur 80 h », « Dépassé de 16 h 30 » ; sans budget, aucune ligne).

- [X] T025 [US5] data-model.md `Worksite.hours_budget` : champ « Budget d'heures (facultatif) » de `WorksiteForm`, saisi, changé et effacé par le bureau. Gabarit `apps/worksites/templates/worksites/form.html`.
  - Suivi au journal par `services.update_worksite` (`WORKSITE_FIELDS`), avec son nom dans `sheets.FIELD_NAMES`.
  - Tests dans `tests/worksites/test_office_gestures.py` : bornes, nombre entier, effacement, journal.
- [X] T026 [US5] Ligne du budget dans la carte (`finance.card`, `_finance_card.html`). Tests dans `tests/worksites/test_finance_views.py` :
  - heures du chantier, budget, part consommée ;
  - au-delà, le dépassement en mots, avec une icône et une couleur ; écart écrit par `duration_label` ;
  - sans budget, aucune ligne ;
  - minutes à `None` : « Heures pas disponibles », sans comparaison.

## Phase 8: User Story 6 - Rentabilité pour la Direction (P2)

**Goal**: le coût horaire dans Paramètres, la rentabilité dans la carte, pour la Direction seulement.
**Independent Test**: spec §US6 (devis CHF 12 000,00, 96 h 30, CHF 65,00 de l'heure : CHF 6 272,50, CHF 5 727,50, 47,7 % ; le Bureau et le technicien n'en voient rien).

- [X] T027 [US6] Coût horaire (data-model.md `LabourCost.hourly_rate` par `AmountField`). Tests d'abord dans `tests/worksites/test_labour_cost.py` et `tests/test_boundaries.py`.
  - Lecture : `finance.current_rate`, par `filter(pk=1).first()`.
  - Réglage : `finance.set_rate`. Le premier réglage passe par `get_or_create(pk=1, defaults=…)`, les suivants par `select_for_update().get(pk=1)` avant de lire l'ancien montant. Le journal `labour_cost.update` (ancien et nouveau montant) n'a une ligne que si le montant change, le premier réglage compris, avec un ancien montant vide (tâche T5 de la revue).
  - `LabourCostForm`.
  - Vue `hourly_cost:settings`, politique `direction`. Fichier `apps/worksites/urls_cost.py` (`app_name = "hourly_cost"`), inclus dans `config/urls.py`. Gabarit `apps/worksites/templates/worksites/cost_settings.html` : montant actuel, dernier réglage, changements passés.
  - Onglet « Coût horaire » dans `apps/core/sections.py` (`TABS["settings"]`, `EXACT`).
  - `COST_LINKS` dans `tests/test_boundaries.py` (tâche T7 de la revue).
  - Politique inscrite dans l'inventaire.
  - Cas testés :
    - deux premiers réglages en même temps (deux connexions) : aucune erreur, journal juste ;
    - même montant : aucune ligne au journal ;
    - le Bureau et le technicien reçoivent 403, sans onglet ni lien ;
    - l'historique d'un chantier ne montre jamais le coût horaire.
- [X] T028 [US6] Rentabilité dans la carte, calculée seulement si `user.allows("direction")` ; sinon la carte reçoit `profit=None` et aucun coût horaire.
  - Contenu : détail (devis, heures, main-d'œuvre) ; part du devis ; « Perte de CHF … » en mots et en couleur ; mention des semaines pas encore validées ; ce qui manque, avec un lien vers « Coût horaire » ; « Heures pas disponibles » sans chiffre.
  - Tests dans `tests/worksites/test_finance_views.py` : SC-001 exact.
  - Tests dans `tests/worksites/test_finance_access.py` : contexte et texte du Bureau sans rentabilité ni coût horaire.

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T029 Données fictives dans `apps/worksites/management/commands/seed_demo_worksites.py` (research.md R9) : travaux supplémentaires dans les trois états, dont un noté après la facture ; deux acomptes ; un budget ; un coût horaire. Tests `tests/worksites/test_seed.py` : refus sur une base protégée, relance sans doublon.
- [X] T030 E2E `tests/e2e/test_finance.py`, en polices de la CI :
  - au téléphone, un technicien note un travail avec des photos ;
  - au bureau : classement, acomptes, budget ;
  - la Direction règle le coût horaire et lit la rentabilité ;
  - fin du chantier ; « À facturer » et récapitulatif ; « Imprimer » appelle l'impression ;
  - le technicien ne reçoit aucun élément interdit ;
  - axe au téléphone (390 × 844) et au bureau (1280 × 800) ;
  - aucun défilement horizontal à 320 px avec le pire cas fixe (« W » puis 29 « m ») dans une description, une référence d'acompte et un nom, sur chaque écran, avec trois et quatre tuiles (tâche T9 de la revue).
- [X] T031 `tests/test_data_intact.py` : `LAST_DEPLOYED` passé à la version en service, relevée comme le dit sa docstring (têtes des migrations de `main` mise en ligne par la PR 55) ; relu à la livraison (T037).
- [X] T032 Converge (`/speckit-converge`) : le code comparé à la spec, au plan et aux tâches ; tâches ajoutées à `specs/020-suivi-financier/tasks.md` si un écart reste.
- [X] T033 Documentation dans `docs/` :
  - `docs/project/decisions.md` (D-330 à D-339) ;
  - `docs/security/threat-model.md` (TM-080 à TM-084) et `docs/security/controls.md` ;
  - `docs/design/look-noir-premium.md` (classes `fin-`, icône `i-plus-square`) ;
  - `docs/operations/runbook.md` : classer, rouvrir la facturation, acomptes, coût horaire ; aucune étape du serveur ;
  - `docs/architecture/overview.md` (`extras.py`, `finance.py`, `views_finance.py`, `urls_cost.py`, `WorksiteHours.minutes`) ;
  - `docs/plans/backlog.md` (F7) et `docs/plans/current.md` (section du lot, état des tests et de la CI).
- [X] T034 Look, avec le kit `.local/recette-look/outils-f7/` (port 8805) :
  - données de la recette et captures reprises pour les écrans du lot ;
  - planches côte à côte : s1-10 (rangée d'actions de la fiche au téléphone, technicien et bureau) ; formulaire, carte « Suivi financier », récapitulatif, onglet « Coût horaire » et ligne de « À facturer », au style des écrans déjà faits ;
  - planches dans `.local/recette-look/planches-f7/`, regardées une à une avant d'en parler, chemins envoyés à la session principale ;
  - conteneurs du kit arrêtés.
- [X] T035 Contrôles complets, résultats dans `docs/plans/current.md` :
  - `ruff check`, `ruff format --check` ; suite complète et couverture ; E2E dans les polices de la CI ;
  - Bandit (commande de la CI) ; `makemigrations --check` ; contrôle des migrations ; contrôles du socle (`PYTHONUTF8=1`) ;
  - SC-008 mesuré au kit : 50 travaux, 20 acomptes, 20 chantiers terminés, données fictives ;
  - recherche des noms réels (comptes seulement) ;
  - Gitleaks sur un clone nu avant le premier envoi.
- [X] T036 Revue GStack (`/gstack-review`, en ligne) jusqu'à une revue propre ; QA au navigateur sur le kit `.local/recette-look/outils-f7/`, avec SC-004 chronométré (une description et deux photos en moins d'une minute) ; résultats dans `docs/plans/current.md`.
- [X] T037 Livraison (D-078) de la branche `f7-suivi-financier`, PR et run notés dans `docs/plans/current.md` :
  - envoi de la branche, puis PR ;
  - CodeQL en analyse complète : la CI lancée à la main sur la branche, puisque l'analyse incrémentale d'une PR peut manquer une alerte ;
  - commentaires lus une fois et corrigés ;
  - branche à jour avec `main` (migration régénérée si son numéro est pris, `LAST_DEPLOYED` relu), puis `gh pr merge --auto --merge` ;
  - message de jalon à la session principale ;
  - aucune étape du serveur, donc pas de note de relais.
- [X] T038 Correctif après la mise en ligne (planche f7-6) : libellés français des acomptes dans l'historique du chantier (« Acompte ajouté », « Acompte retiré »), phrase de secours pour une action inconnue, dans `apps/worksites/sheets.py` ; `tests/worksites/test_history_labels.py` relit toutes les actions « worksite.… » du code et échoue si l'une n'a pas son libellé ; même contrôle et deux libellés ajoutés au journal d'une intervention (`apps/interventions/views_billing.py`, `tests/interventions/test_journal_labels.py`).

## Dependencies & Execution Order

### Phase Dependencies

- Setup (T001–T003), puis fondations (T004–T008), puis stories. T003 attend la fusion de la PR 55 et les preuves de sa mise en ligne ; il passe avant T037.
- T005, T006, T007 et T008 ne dépendent que de T001 ; T004 aussi.
- Finitions après les stories ; T037 en dernier.

### User Story Dependencies

- US1 : fondations (T004, T008).
- US2 : US1 (`extras.py`, `_extras.html`).
- US3 : US2 (états des travaux), T004 et T005 (acomptes lus et reste calculé, avant même les gestes de l'US4).
- US4 : T005 et T006 ; la carte (T022) montre aussi les nombres de travaux de l'US2.
- US5 : T007 et la carte (T022).
- US6 : T005, T006, T007 et la carte (T022).

### Within Each User Story

- Tests d'abord, puis modèles et services, puis vues et gabarits, puis intégration.

### Parallel Opportunities

- T003 à T008 (fichiers différents).
- T019 (`shell.js`) à tout moment de l'US3.
- T027 (coût horaire, Paramètres) pendant l'US5 ; T028 après T026, sur la même carte.
- T033 pendant T034.

## Parallel Example: Foundational

```text
T004 modèles et migration worksites 0002 (apps/worksites/models.py)
T005 calculs purs (apps/worksites/finance.py)
T006 AmountField (apps/worksites/forms.py)
T007 minutes du registre des heures (apps/worksites/hours.py, apps/timesheets/sites.py)
T008 relecture des réponses du terrain (tests/worksites/test_finance_access.py)
```

## Implementation Strategy

### MVP First (User Story 1 Only)

US1 seule donne déjà le geste du terrain, la liste et la tuile. Les critères du lot demandent aussi :

- US2 et US3 : un travail « À facturer » dans le récapitulatif et dans « À facturer » ;
- US6 : la rentabilité exacte, refusée au Bureau et au terrain.

### Incremental Delivery

Une PR pour tout le lot (règle du programme), construite tranche par tranche. Chaque tranche laisse la suite verte.

### Parallel Team Strategy

Une seule session écrit ce lot. Conflits possibles :

- avec F9, sur `apps/worksites/views.py`, `detail.html` (onglet « Étapes ») et `apps/core/sections.py` : le dernier arrivé résout ;
- sur `apps/worksites/migrations` : relire les branches sœurs avant de numéroter ;
- sur `site.css` : ajouts groupés sous les classes `fin-` ;
- sur les documents partagés : garder les deux côtés.

## Notes

- Tâches cochées au fil du lot ; les cases de `checklists/securite-integration.md` appartiennent au relecteur.
- L'analyse de cohérence (`/speckit-analyze`) est passée le 19.12.2026, avant T004 : ses corrections sont dans la spécification, le plan, research.md, data-model.md, le contrat des adresses, les décisions D-330, D-331 et D-339 et ces tâches.
