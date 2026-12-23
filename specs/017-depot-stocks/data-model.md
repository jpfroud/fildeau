# Data Model: Dépôt et stocks (spécification 017)

Toutes les tables sont nouvelles, dans l'app `stock` (`stock/0001_initial`). Aucune colonne n'est ajoutée à `interventions` ni à `worksites`. Les notifications gagnent deux types et une colonne (`notifications/0007_stock`). Quantités : `DecimalField(max_digits=9, decimal_places=2)`, bornes ±9 999 999,99 (R8).

## Family (famille)

| Champ | Type | Règles |
|---|---|---|
| `name` | texte, 60 au plus | non vide, espaces en trop retirés ; unique sans tenir compte des majuscules (`UniqueConstraint(Lower("name"))`) ; refuse une somme d'argent (D-290) |
| `created_at`, `created_by` | moment, compte (`PROTECT`) | à la création |

- Se retire seulement si aucun article ne s'y rattache, archivé compris (clé `PROTECT` des articles, contrôle du service avec message clair).
- Tri : par nom.

## Article

| Champ | Type | Règles |
|---|---|---|
| `family` | clé vers `Family` (`PROTECT`) | obligatoire |
| `name` | texte, 120 au plus | non vide, espaces en trop retirés ; unique dans sa famille sans tenir compte des majuscules (`UniqueConstraint("family", Lower("name"))`) ; refuse une somme d'argent (D-290) |
| `unit` | texte, 20 au plus | non vide (« pce », « m », « kg »… proposés) ; refuse une somme d'argent (D-290) |
| `quantity` | décimal signé | stock actuel ; seulement changé avec un mouvement, sous le verrou de la ligne ; contrainte de bornes |
| `threshold` | décimal ≥ 0, à vide permis | seuil d'alerte ; vide : alerte seulement au passage en négatif |
| `location` | texte, 100 au plus, vide permis | emplacement dans le dépôt ; refuse une somme d'argent (D-290) |
| `version` | entier ≥ 1 | +1 à chaque modification, archivage ou réactivation, jamais à un mouvement (écran de modification périmé, R2, revue R3) ; l'inventaire garde le dernier mouvement vu et l'unité, la prise et l'entrée l'unité vue |
| `archived_at`, `archived_by` | moment, compte, à vide permis | les deux remplis ou les deux vides (contrainte) |
| `created_at`, `created_by` | moment, compte (`PROTECT`) | |

- États montrés : « Stock négatif » si `quantity < 0` ; sinon « À racheter » si `threshold` est rempli et `quantity <= threshold` ; rien sinon. Un article archivé n'est plus proposé aux prises (recherche du terrain, recherche globale) et ne peut pas être pris (contrôle du service sous le verrou) ; il reste ouvert au bureau (fiche, modification, entrée, inventaire, réactivation), sans alerte (revue R7) ; ses prises déjà faites s'annulent encore (le stock remonte) ; il n'apparaît et ne compte que dans le filtre « Archivés » ; son nom reste pris dans sa famille ; la réactivation n'envoie aucune alerte. Filtre « À racheter » : tout article actif avec un seuil, au seuil ou en dessous, négatifs compris (sa rangée porte « Stock négatif »).
- Index : (`archived_at`, `family`, `name`) pour la liste ; aucun autre.
- Jamais de suppression (clé `PROTECT` des mouvements).

## Movement (mouvement)

| Champ | Type | Règles |
|---|---|---|
| `article` | clé vers `Article` (`PROTECT`) | |
| `kind` | choix : `start` (stock de départ), `take` (prise), `cancel` (prise annulée), `entry` (entrée), `count` (inventaire), `unit` (unité changée, D-693) | contrainte des valeurs |
| `quantity` | décimal signé | `take` < 0 ; `cancel` > 0 ; `entry` > 0 ; `start` ≥ 0 ; `count` : l'écart (signé, 0 permis) |
| `unit` | texte, 20 au plus | unité de l'article au moment du mouvement |
| `balance` | décimal signé | stock après le mouvement (inventaire et unité changée : la quantité comptée) |
| `note` | texte, 200 au plus, vide permis | entrée et inventaire ; unité changée : l'ancien stock avec son unité (« 4 m ») |
| `actor` | compte (`PROTECT`) | |
| `created_at` | moment | |
| `intervention` | clé vers `interventions.Intervention` (`PROTECT`), à vide permis | prise seulement |
| `material_line` | clé vers `interventions.MaterialLine` (`PROTECT`), à vide permis | prise d'une intervention ; unique quand remplie ; remplie si et seulement si `intervention` l'est |
| `worksite` | clé vers `worksites.Worksite` (`PROTECT`), à vide permis | prise seulement ; jamais avec `intervention` |
| `token` | UUID, à vide permis | prise seulement (obligatoire pour une prise) ; unique quand rempli (renvoi, R2) |
| `cancels` | clé vers `Movement` (`PROTECT`), à vide permis | annulation seulement (obligatoire) ; unique quand remplie : une prise s'annule une fois |

- Contraintes de cohérence par type (une contrainte par règle, noms `stock_movement_*`) : seules les prises ont un jeton, une intervention, une ligne ou un chantier ; seules les annulations ont `cancels` ; signe de la quantité selon le type.
- Index : (`article`, `-created_at`) pour la fiche ; (`-created_at`) pour « Mouvements » ; (`actor`, `kind`, `-created_at`) pour « Mes prises du jour » ; (`worksite`, `-created_at`) partiel (chantier rempli) pour l'encadré.
- Invariant (test de la simulation, SC-005) : pour chaque article, `quantity` = somme des `quantity` de ses mouvements, et `balance` du dernier mouvement = `quantity`.
- « Annulée » se lit par l'existence d'un mouvement `cancel` qui la vise (une lecture par page, `Exists`).

## StockSettings (réglage du dépôt)

| Champ | Type | Règles |
|---|---|---|
| `id` | entier, toujours 1 | une seule ligne (contrainte), créée à la première lecture par `StockSettings.load()` (`get_or_create(pk=1)`, patron de `NotificationSettings.load`) |
| `notify_each_take` | booléen | vrai par défaut (D-293) |
| `updated_at`, `updated_by` | moment, compte, à vide permis | |

## Notification (app `notifications`, migration `0007_stock`)

- Deux types : `stock_taken` (« Prise au dépôt », cible « Mouvements ») et `stock_low` (« Stock à racheter », cible la fiche de l'article).
- Colonne `stock_article` : clé vers `stock.Article`, à vide permis, `SET_NULL`, sans nom inverse.
- Index unique partiel : (`recipient`) quand `kind = stock_taken` et `read_at` vide (une ligne de prises non lue par personne, D-293).
- Étiquette de l'appareil : `fildeau-<id>-<nombre>` pour `stock_taken`, comme pour les messages d'un groupe (types regroupés `GROUPED`) : chaque prise alerte (revue R5).
- Textes de la cloche (enregistrés à la création, ni prix ni adresse) : « Prise au dépôt : 2 pce Joint 40 mm (Lou F.) », « 3 prises au dépôt », « 3 prises au dépôt, et 2 annulées » (D-686 ; table de liens `stock_takes` vers les prises annoncées) ; « À racheter : Joint 40 mm, il en reste 4 (seuil 5) », « Stock négatif : Joint 40 mm, −2 pce », tenus à jour tant que la ligne n'est pas lue (D-687). Appareil : « Prise au dépôt », « Stock à racheter ».

## Journal (`core.AuditEntry`, aucune table de plus)

- `stock.family.create` (nom), `stock.family.rename` (ancien, nouveau), `stock.family.remove` (nom) ;
- `stock.article.create` (stock de départ), `stock.article.update` (un enregistrement par champ changé : ancien, nouveau), `stock.article.archive`, `stock.article.reactivate` ;
- `stock.settings.update` (ancien, nouveau) ;
- les mouvements sont eux-mêmes le journal du stock (personne, moment, quantité, stock après) ; la ligne de matériel garde son propre journal « material.add » et « material.remove » (V1).

## Transitions

- Article : actif ⇄ archivé (archiver, réactiver) ; jamais supprimé.
- Prise : enregistrée → annulée (par son auteur le jour même, ou par le retrait de sa ligne par son auteur sur l'écran « Matériel », règles de la V1, le jour même aussi, D-689) ; une seule fois. Une prise peut aussi rester « Prise » avec sa ligne retirée (ligne corrigée ou retirée par le bureau, retirée par la version d'avant pendant un retour arrière ou la mise en ligne, unité de l'article changée depuis la prise, remise qui ferait sortir le stock des bornes) : elle ne s'annule plus (FR-017).
