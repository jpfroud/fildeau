# Modèle de données : Suivi financier des chantiers (lot F7)

**Date** : 2026-12-19 · **Spécification** : [spec.md](spec.md) · **Recherche** : [research.md](research.md) (R2)

Une migration, `worksites/0002`, seulement des ajouts (contrôle `apps/core/migration_safety.py`) : trois tables, deux champs facultatifs, des contraintes. Aucune migration dans `interventions`, `notifications`, `timesheets` ni `core`. Les noms de contraintes suivent ceux du lot F5 (`worksites_<modèle>_<règle>`).

## ExtraWork — travail supplémentaire

| Champ | Type | Règles |
|---|---|---|
| `worksite` | lien vers `Worksite`, `PROTECT`, `related_name="extra_works"` | obligatoire |
| `step` | lien vers `Step`, `PROTECT`, facultatif | une étape non retirée de ce chantier au moment de la saisie (formulaire) |
| `text` | texte, 2 000 caractères au plus (`MAX_OBSERVATION`) | non vide après retrait des espaces (formulaire et contrainte `worksites_extrawork_text_present`) ; jamais modifié (D-330) |
| `author` | lien vers le compte, `PROTECT` | obligatoire |
| `created_at` | date et heure | par défaut maintenant |
| `state` | texte court, choix `to_classify`, `billable`, `not_billable` | par défaut `to_classify` (`db_default`) ; contrainte `worksites_extrawork_state_valid` |
| `classified_at`, `classified_by` | date et heure, lien vers le compte, facultatifs | tous deux vides si `to_classify`, tous deux remplis sinon (contrainte `worksites_extrawork_classification_complete`) |
| `after_invoice` | booléen | « pas compris dans la facture » (D-673) : vrai si noté ou classé sur un chantier facturé (D-331), faux dès que le bureau le dit « Compris dans la facture » ou qu'une nouvelle facture est notée ; par défaut faux (`db_default`) ; jamais montré au terrain |
| `removed_at`, `removed_by` | date et heure, lien vers le compte, facultatifs | ensemble ou aucun (`_removal_complete("extrawork")`) |

Libellés des états : « À classer », « À facturer », « Non facturable ».

Transitions (chantier verrouillé avant la lecture de son état, R8) :

- création : par toute personne qui voit le chantier non annulé ; `after_invoice` = chantier facturé à cet instant ;
- `to_classify | billable | not_billable` → `billable | not_billable` : Bureau ou Direction, chantier pas annulé et travail pas figé avec la facture (classé avant elle ; `extras.settled`, D-673) ; sur un chantier facturé, aussi « Compris dans la facture » (`billable`, `after_invoice` faux) ; même état : rien n'est écrit ; travail retiré : refusé avec un message ;
- retrait : l'auteur si `to_classify` (chantier non annulé ; refusé ensuite avec un message sans état, D-330) ; le Bureau ou la Direction si le chantier n'est pas annulé et que la facture ne l'a pas figé (D-673) ; ses photos restent photos du chantier (onglet « Photos », vignettes de son étape), chacune retirable seule par son auteur ou le bureau, comme celles d'une observation retirée ; le retrait du travail n'efface aucun fichier (revue technique, R1).

Journal (`object_type="worksite"`, `object_id` = le chantier, `field` = `extra:<id>`, comme les photos et les observations ; revue, constat 1.1) : `worksite.extra_add` (`new_value` : début de la description), `worksite.extra_classify` (`old_value`, `new_value` : libellés des états), `worksite.extra_remove`.

## Deposit — acompte

| Champ | Type | Règles |
|---|---|---|
| `worksite` | lien vers `Worksite`, `PROTECT`, `related_name="deposits"` | obligatoire |
| `amount` | `Decimal(12, 2)` | de 0.01 à 9 999 999 999.99 (formulaire `AmountField`, contrainte `worksites_deposit_amount_positive`) |
| `date` | date | obligatoire ; ni après aujourd'hui (Zurich) ni avant le 01.01.2000 (formulaire, D-332) |
| `reference` | texte, 50 caractères au plus (`MAX_REFERENCE`) | facultatif, espaces de bord retirés |
| `created_at`, `created_by` | date et heure, lien vers le compte | obligatoires |
| `removed_at`, `removed_by` | facultatifs | ensemble ou aucun (`_removal_complete("deposit")`) |

Ajout et retrait : Bureau ou Direction, chantier ni annulé ni facturé. Journal (`object_type="worksite"`, `object_id` = le chantier, `field` = `deposit:<id>` ; revue, constat 1.1) : `worksite.deposit_add`, `worksite.deposit_remove` (`new_value` ou `old_value` : « CHF 3 000,00 du 05.12.2026, réf. … », montant écrit par `floatformat` comme à l'écran, R3).

## LabourCost — coût horaire moyen

| Champ | Type | Règles |
|---|---|---|
| `id` | clé | toujours 1 (contrainte `worksites_labourcost_single_row`, comme `core.SiteSettings`) |
| `hourly_rate` | `Decimal(5, 2)` | de 0.01 à 999.99 (formulaire `AmountField`, contrainte `worksites_labourcost_rate_range`) |
| `updated_at`, `updated_by` | date et heure, lien vers le compte | obligatoires |

Aucune ligne : coût « pas encore réglé » (lecture par `filter(pk=1).first()`). Réglage : Direction seulement ; premier réglage par `get_or_create(pk=1, defaults=…)`, les suivants sous verrou (`select_for_update().get(pk=1)`) avant de lire l'ancien montant ; journal seulement d'un changement, le premier réglage compris, avec un ancien montant vide (revue, constat 1.3). Journal (`object_type="labour_cost"`, `object_id=1`) : `labour_cost.update` avec l'ancien et le nouveau montant ; lu seulement par l'onglet « Coût horaire ».

## Worksite — champ ajouté

| Champ | Type | Règles |
|---|---|---|
| `hours_budget` | entier positif, facultatif | de 1 à 99 999 (formulaire de la fiche, contrainte `worksites_worksite_hours_budget_range`) ; suivi au journal comme les autres champs de la fiche (`worksite.update`, champ « budget d'heures ») |

## Photo — champ ajouté

| Champ | Type | Règles |
|---|---|---|
| `extra_work` | lien vers `ExtraWork`, `PROTECT`, facultatif, `related_name="photos"` | même chantier que la photo ; jamais avec `observation` (contrainte `worksites_photo_one_owner`) ; `step` = l'étape du travail |

## Step — règle étendue (sans migration)

Une étape qui a un travail supplémentaire non retiré ne se retire pas, comme une étape qui a des photos ou des observations (`services.remove_step`, message `STEP_USED` élargi).

## WorksiteHours — registre du lot F6 (sans migration)

| Champ | Type | Règles |
|---|---|---|
| `minutes` | entier ou `None` | total arrondi des heures du chantier jusqu'à maintenant, le même que celui qu'écrit `total` ; `None` par défaut ; sans fournisseur, tout le relevé vaut `None` : la carte dit « Heures pas disponibles », sans comparaison au budget ni rentabilité (revue, constat 1.4) |

## Vues calculées (rien de stocké)

- **Carte « Suivi financier »** : devis, acomptes non retirés (liste par date, puis par saisie, et total), reste à facturer sur le devis ou ce qui manque, excédent des acomptes, budget et part consommée ou dépassement, nombres de travaux à décider, à facturer et compris dans la facture (D-673) ; pour la Direction seulement : main-d'œuvre, rentabilité, part du devis, ou ce qui manque.
- **Récapitulatif** : chantier terminé ou facturé ; travaux non retirés groupés par état, ceux de la facture à part (D-673), du plus ancien au plus récent (avec photos), acomptes par date, total, reste à facturer ; jamais la rentabilité.
- **Ligne de « À facturer »** : nombres non nuls de travaux « À facturer » et « À classer » du chantier terminé ; la ligne mène à la fiche, le lien vers le récapitulatif la suit (revue, constat 2.3).
- **Bloc « Travaux pas compris dans la facture »** de « À facturer » : chantiers facturés, non annulés, qui ont un travail « À décider » ou « À facturer » en plus de la facture (D-673), avec leurs nombres, chacun menant à sa fiche ; lus dans la même requête groupée, au rendu de la boîte seulement ; le compteur du tableau de bord ne les compte pas (D-331, analyse de cohérence).

## Conservation

Comme le dossier du chantier (lot F5, D-199) : aucune tâche d'effacement ; retraits doux ; seuls les fichiers des photos retirées s'effacent.
