# Research: Dépôt et stocks (spécification 017)

Recherche du plan, 19.12.2026. Chaque point : décision, raison, alternatives écartées. Les décisions D-290 à D-294 viennent de la clarification ; D-295 à D-299 de ce plan (`docs/project/decisions.md`).

## R1 — Le stock et ses mouvements (D-296)

- **Decision** : une table `Movement` pour tout ce qui change un stock : stock de départ, prise, prise annulée, entrée, inventaire. Chaque mouvement porte une quantité signée (négative pour une prise), l'unité du moment, le stock après, la personne, le moment et une note ; une prise porte aussi son intervention et sa ligne de matériel, ou son chantier, et son jeton d'envoi ; une annulation porte la prise annulée. L'article garde son stock dans une colonne, mise à jour sous le verrou de sa ligne dans la même transaction que le mouvement : le stock vaut toujours la somme des mouvements de l'article (test de la simulation, SC-005).
- **Rationale** : une seule source pour la fiche, la liste « Mouvements », l'encadré du chantier et « Mes prises du jour » ; le stock en colonne garde la liste rapide (aucune somme à la lecture) ; le stock après chaque mouvement se lit sans recalcul.
- **Alternatives** : stock calculé à la lecture (somme) : liste de 1 000 articles plus lente, filtres « À racheter » coûteux ; tables séparées pour les prises et les autres mouvements : deux journaux à fusionner pour la fiche ; mise à jour par `F("quantity") - q` sans verrou explicite : correcte pour la somme, mais le passage sous le seuil (R6) a besoin du stock avant et après dans la même transaction.

## R2 — Verrous, renvois et écrans périmés (D-296, D-297)

- **Decision** : une prise verrouille dans l'ordre l'intervention (par `fieldwork.add_material`, qui la lit parmi celles affectées à la personne), ou le chantier (parmi ceux que la personne voit), puis l'article (`select_for_update`), et recalcule tout sous le verrou ; le retrait d'une ligne verrouille déjà l'intervention avant que l'auditeur verrouille l'article : même ordre partout, aucun interblocage. Le jeton d'envoi du formulaire (UUID neuf à chaque affichage, comme les formulaires du terrain de la V1) est unique parmi les mouvements et passe aussi à `add_material` (table `FieldSubmission`) : un renvoi n'enregistre rien. Les écrans qui remplacent une valeur (inventaire, modification d'un article) portent la version de l'article : une version changée entre-temps refuse l'enregistrement sans rien écraser (patron de la V1, D-039).
- **Rationale** : deux prises simultanées attendent l'une l'autre sur la ligne de l'article et comptent toutes les deux ; l'inventaire ne peut pas effacer une prise arrivée pendant le comptage ; la règle des renvois est celle que les techniciens connaissent déjà.
- **Alternatives** : verrou de l'article d'abord (avant l'intervention) : interblocage possible avec le retrait d'une ligne ; inventaire sans version (le compté écrase) : une prise faite pendant le comptage serait perdue ; mise à jour optimiste avec nouvelle tentative : plus de code pour le même résultat.

## R3 — La ligne de matériel passe par la V1 (D-295)

- **Decision** : la prise rattachée à une intervention appelle `fieldwork.add_material` avec la quantité, l'unité de l'article et son nom comme libellé (tronqué à 200 caractères, la limite de la ligne) ; la ligne est à son nom, journalisée « material.add », et suit toutes les règles de la V1 (récapitulatif signé, corrections du bureau, rapport, export). Aucune colonne ni migration dans `interventions`. La prise garde la clé de sa ligne (`Movement.material_line`, unique quand elle est remplie).
- **Rationale** : consigne du lot (« sans migration dans `interventions` ») ; une seule façon d'écrire une ligne de matériel ; la fiche du bureau, le passage signé et la facturation voient la ligne comme si le technicien l'avait écrite.
- **Alternatives** : créer la ligne directement (`MaterialLine.objects.create`) : contournerait le contrôle d'affectation, d'état et de renvoi de la V1 ; ajouter une colonne « article » à la ligne : migration dans `interventions`, interdite.

## R4 — Annuler une prise (D-292)

- **Decision** : nouvel auditeur dans `apps/interventions/extensions.py` : `material_removed(line, actor)`, appelé par `fieldwork.remove_material` dans sa transaction, après le retrait de la ligne. `stock` s'y inscrit : il trouve la prise de cette ligne (non annulée), verrouille l'article et note « Prise annulée ». « Annuler » dans « Mes prises du jour » appelle `remove_material` pour une prise d'intervention (même chemin, mêmes refus) et annule directement les autres (chantier, rien), le jour même seulement. Une contrainte unique empêche deux annulations d'une prise. Les corrections du bureau (`corrections.remove_material`, `correct_material`) n'appellent pas l'auditeur.
- **Rationale** : le technicien qui retire une ligne de l'écran « Matériel » s'attend à remettre le matériel au dépôt ; un seul chemin d'annulation pour les prises d'intervention ; les corrections du bureau portent sur la facturation d'un passage signé, pas sur le dépôt.
- **Alternatives** : pas d'annulation (entrée du bureau) : stock faux à chaque erreur de saisie ; annulation sans limite de jour pour les chantiers : une prise ancienne annulée fausserait les inventaires passés ; refuser le retrait d'une ligne venue du dépôt sur l'écran « Matériel » : il faudrait que la V1 connaisse le dépôt.

## R5 — Points d'extension du terrain et des chantiers (D-295, D-298)

- **Decision** : `register_field_action(maker)` / `field_actions(request, intervention)` dans `interventions.extensions` : la fiche du terrain rend ces liens dans son menu des saisies, juste après « Matériel », seulement quand l'intervention est ouverte ; `register_sheet_box(maker)` / `sheet_boxes(request, worksite, office=…)` dans un nouveau `worksites/extensions.py` : la fiche d'un chantier rend ces encadrés à la fin de l'onglet « Étapes ». Les gabarits d'`interventions` et de `worksites` ne nomment aucune route de `stock` (test des frontières).
- **Rationale** : « J'ai pris au dépôt » se place à côté du matériel, là où le technicien saisit ; même patron que les encadrés de la fiche (F2) et le registre des chantiers du planning (F5) ; aucune dépendance d'une app du dessous vers `stock`.
- **Alternatives** : encadré en tête de la fiche du terrain (`detail_boxes`) : loin du matériel, au-dessus de l'intervention, mêlé aux urgences ; un 5e onglet « Matériel » sur la fiche du chantier : la barre d'onglets de F5 est fixe, l'étendre coûte plus qu'un encadré.

## R6 — Notifications de prise et alerte « À racheter » (D-291, D-293)

- **Decision** : le service de prise décide sous le verrou de l'article (stock avant et après) et appelle le point d'appel après la validation (`transaction.on_commit`). Alerte : avec un seuil, quand avant > seuil et après ≤ seuil ; sans seuil, quand avant ≥ 0 et après < 0 ; seules les baisses (prise, inventaire) peuvent alerter ; aucun état « déjà prévenu » à garder : une nouvelle alerte suppose de repasser au-dessus. Notification de prise : une ligne non lue par compte Direction (sauf l'auteur), reprise tant qu'elle n'est pas lue (nombre + 1), sous `pg_advisory_xact_lock(LOCK_NAMESPACE, 2)` (deux prises d'articles différents ne se verrouillent pas entre elles : sans ce verrou, deux créations simultanées de la ligne se heurteraient à l'index unique) ; index unique partiel en filet de sûreté ; un envoi à l'appareil par prise, texte « Prise au dépôt » seulement. Le réglage « à chaque prise » est lu par `stock` (aucune lecture de `stock` par les notifications, sauf la porte).
- **Rationale** : la Direction voit tout ce qui sort sans que la cloche se remplisse ; l'alerte est un rappel de racheter, sans répétition ; une notification qui échoue n'annule jamais une prise (FR-025).
- **Alternatives** : une notification par prise : cloche pleine en une matinée ; résumé quotidien : demande une tâche planifiée et une étape serveur ; état « déjà prévenu » sur l'article : une colonne et des cas de plus (seuil modifié, inventaire) pour le même comportement.

## R7 — Recherche des articles au téléphone (D-298)

- **Decision** : la page « J'ai pris au dépôt » porte un champ de recherche (formulaire GET, au moins deux lettres) ; avec HTMX, `hx-get` vers la même adresse remplace la liste des résultats pendant la frappe (`hx-trigger="input changed delay:300ms, search"`, `hx-sync="this:replace"`, fragment rendu par le serveur) ; sans recherche, les familles s'affichent en boutons (GET `?famille=`). Résultats : articles non archivés dont le nom, la famille ou l'emplacement contient le texte (sans tenir compte des majuscules), triés par famille puis nom, 20 au plus (un 21e lu dit « Précisez votre recherche »). Choisir un résultat le coche dans le formulaire de la prise (bouton radio), avec son unité.
- **Rationale** : quatre gestes au plus depuis la fiche de l'intervention (SC-002) ; aucun script de plus (CSP) ; la page marche sans HTMX.
- **Alternatives** : liste déroulante de tous les articles : inutilisable avec des centaines d'articles au téléphone ; recherche côté navigateur : demanderait un script et l'envoi de tout le dépôt.

## R8 — Quantités, noms et unités (D-299)

- **Decision** : quantités en décimal à deux chiffres après la virgule, « 1,5 » et « 1.5 » acceptés, espaces et apostrophes de milliers retirés ; une prise ou une entrée est > 0 ; un inventaire, un stock de départ et un seuil sont ≥ 0 ; chaque quantité et chaque stock restent entre −9 999 999,99 et 9 999 999,99 (bornes de la ligne de matériel de la V1) : un mouvement qui sortirait des bornes est refusé. Nom d'article de 120 caractères au plus, unique dans sa famille sans tenir compte des majuscules ni des espaces en trop ; unité de 20 caractères au plus (« pce », « m », « kg », « l », « boîte », « rouleau », « sac » proposés) ; emplacement de 100 caractères au plus ; note de 200 caractères au plus ; nom de famille de 60 caractères au plus, unique de la même façon.
- **Rationale** : même règles que la ligne de matériel qu'une prise produit (aucun refus de la V1 au moment de la prise) ; noms reconnaissables au téléphone.
- **Alternatives** : quantités entières seulement : le tube se coupe au mètre près, le câble aussi ; nom unique dans tout le dépôt : « Coude 90° » existe en cuivre et en PVC.

## R9 — Look (D-298)

- **Decision** : aucune maquette du dépôt ; la liste du bureau reprend les rangées de la liste « Employés » (s1-16 : pastille d'icône, nom en gras, ligne secondaire, pastille d'état, chevron), regroupées par famille sous un petit titre ; la fiche reprend la carte de la fiche d'un employé ; le téléphone reprend les cartes et le bouton principal de l'accueil et de la fiche (s1-07, s1-08) ; pastilles « À racheter » (orange, famille `--warn`) et « Stock négatif » (rouge, famille `--late`), texte toujours écrit ; icône `i-box` (déjà celle de l'écran « Matériel »). Menu : « Dépôt » après « Employés » au bureau (place du backlog, avant « Géolocalisation »), après « Chantiers » au téléphone ; tuile « Dépôt » dans l'accès rapide ; onglet « Dépôt » de Paramètres, après « Notifications ». Planches côte à côte : les écrans du dépôt face à s1-16 (liste), s1-14 (fiche), s1-07 et s1-08 (téléphone).
- **Rationale** : consigne du lot (« rangées comme s1-16, terrain comme s1-07 et s1-08 ») ; les quatre maquettes de référence priment.
- **Alternatives** : tableau à colonnes au bureau : s'écarte de la maquette « Employés » ; pastille de couleur seule : illisible pour les personnes qui distinguent mal les couleurs.

## R10 — Migrations et retour arrière (D-071)

- **Decision** : `stock.0001_initial` crée quatre tables (clés en `PROTECT` vers les comptes, les interventions, les lignes de matériel et les chantiers) ; `notifications.0006_stock` (après `0005_maintenance`) : choix des types, contrainte des types valides refaite (types de F5 et de F14 gardés), colonne `stock_article` à vide permis (`SET_NULL`), index unique partiel des prises non lues. La version encore en service n'écrit ni les nouveaux types ni la colonne : rien ne casse pendant la migration. Retour arrière : `fildeau rollback` seul.
- **Rationale** : migrations additives seulement ; aucune donnée transformée.
- **Alternatives** : une table de notifications du dépôt à part : deux cloches à fusionner ; un type unique pour les prises et les alertes : textes et liens différents mêlés.
