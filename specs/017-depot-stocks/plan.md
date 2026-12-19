# Implementation Plan: Dépôt et stocks

**Branch**: `f9-depot-stocks` (lot F9 ; dossier `specs/017-depot-stocks/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/017-depot-stocks/spec.md`

## Summary

Une nouvelle application Django `stock` porte le dépôt : familles, articles (nom, unité, stock, seuil d'alerte facultatif, emplacement facultatif, archivage), mouvements (stock de départ, prise, prise annulée, entrée, inventaire) et le réglage « Prévenir la Direction à chaque prise ». Au téléphone, « J'ai pris au dépôt » enregistre une prise en une transaction : pour une intervention, la ligne de matériel est ajoutée par le service du terrain de la V1 (`fieldwork.add_material`, même jeton d'envoi), puis l'article est verrouillé et son stock baissé ; pour un chantier, la prise est rattachée au chantier verrouillé et montrée dans un encadré de sa fiche. Le stock ne bloque jamais (il peut devenir négatif). Deux prises simultanées comptent toutes les deux (verrou de la ligne de l'article, quantité recalculée sous le verrou) ; un formulaire envoyé deux fois, même au même instant, n'enregistre qu'une prise, sans erreur. L'auteur annule sa prise le jour même ; le retrait de la ligne venue du dépôt sur l'écran « Matériel » annule aussi la prise (auditeur inscrit dans `interventions`). La Direction est prévenue après la validation : une ligne non lue par personne qui compte les prises, et une alerte « À racheter » quand un mouvement fait passer le stock du dessus du seuil au seuil ou en dessous. Aucun prix nulle part ; le terrain n'a que « J'ai pris » et ses prises du jour ; tout le reste est au bureau (403 sinon).

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; HTMX déjà présent pour la recherche des articles au téléphone (fragment rendu par le serveur, repli sans script par un formulaire GET), aucun nouveau script.

**Primary Dependencies**: aucune nouvelle. Réutilise : `apps/interventions/fieldwork.add_material` et `remove_material` (règles du terrain de la V1 : intervention affectée, « Planifiée » ou « En cours », jeton d'envoi, journal), `apps/interventions/access.interventions_assigned_to`, `apps/worksites/access.worksites_visible_to` et `apps/worksites/states.worksite_state`, `apps/core/audit.record`, `apps/interventions/colors.short_name`, notifications de F2 (`notify`, `direction_accounts`, `push.start`), verrou consultatif de transaction (`pg_advisory_xact_lock`, espace « FILD » de `apps/interventions/colors.py`, clé mnémonique comme `LOCK_PHRASES`) ; lecture des quantités de la V1, extraite en `parse_quantity` (`apps/interventions/forms_field.py`, revue R6).

**Storage**: PostgreSQL 18 ; `stock/0001_initial` (quatre tables nouvelles : familles, articles, mouvements, réglage) ; `notifications/0007_stock` (deux types de plus, contrainte refaite, colonne `stock_article` à vide permis, index unique partiel « une ligne de prises non lue par personne ») ; aucune migration dans `interventions` ni `worksites`. Journal des articles, des familles et du réglage dans `core.AuditEntry` (aucune table de plus).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : quantités (lecture « 1,5 » et « 1.5 », bornes, décimales) ; services (prise pour une intervention, un chantier ou rien ; renvoi du même formulaire ; stock négatif ; intervention ou chantier refusés ; article archivé ; annulation le jour même ; retrait de la ligne par l'écran « Matériel » ; entrée ; inventaire périmé refusé ; famille non vide) ; concurrence en vraies transactions (dix prises simultanées, prise et inventaire croisés, prise et retrait de ligne croisés sans interblocage) ; simulation de 500 mouvements au hasard (stock = somme des mouvements, SC-005) ; vues et droits (403 pour chaque adresse et chaque méthode ; « pas de prix » avec `tests.pages.assert_absent`) ; notifications (destinataires, regroupement, textes, appareil, réglage, alerte une seule fois) ; points d'extension (action du terrain, auditeur du retrait, encadré du chantier) ; nombre de lectures borné (1 000 articles, 10 000 mouvements) ; E2E au bureau et au téléphone, 320 px compris, pire cas des mots longs dans les polices de la CI. Ajouts de la revue : double appui simultané du même formulaire pour une intervention, un chantier et rien (une prise, aucune erreur) ; unité changée entre l'ouverture et l'envoi ; modification d'un article acceptée pendant une prise ; tuile unique pour une personne du bureau qui va sur le terrain ; une alerte de l'appareil par prise ; notification de prise dans sa propre transaction ; inventaire d'un article archivé sans alerte ; lectures fixes de la fiche d'un chantier et de la fiche du terrain ; dans la simulation, prise annulée ⇒ ligne retirée, et une ligne retirée sans annulation de sa prise l'a été par le bureau, pendant un retour arrière ou après un changement d'unité (FR-017).

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; aucune tâche planifiée, aucun minuteur, aucune étape serveur.

**Project Type**: application web serveur (rendu HTML).

**Performance Goals**: chaque page du dépôt (liste, fiche, mouvements, « J'ai pris », encadré du chantier) en un nombre fixe de lectures de la base, avec 1 000 articles et 10 000 mouvements comme avec 10 ; une prise en une transaction courte (deux ou trois lignes verrouillées) ; la fiche du terrain garde son budget de lectures (16, plus 1 pour les documents de F8 ; l'action du dépôt n'en ajoute aucune) ; la fiche d'un chantier a des lectures fixes quel que soit le nombre de prises (encadré du dépôt demandé pour l'onglet « Étapes » seulement) ; le groupe « Dépôt » de la recherche globale en une lecture.

**Constraints**: technicien : aucune page de gestion du dépôt (403), aucun prix ni « à facturer » ; texte vers l'appareil : le libellé du type seulement ; une notification qui échoue n'annule jamais un mouvement (envoi après la validation, erreur journalisée par son type) ; migrations compatibles (D-071) ; frontières des couches vérifiées (`tests/test_boundaries.py`) ; CSP inchangée ; français simple ; en parallèle : F6 (session F4, écrans du terrain : fusionner `main` souvent et garder les deux côtés), F8 (session look C, qui prend l'en-tête de `base.html` : une ligne de menu par branche, rien d'autre), T4 ; F14 (PR 48, fusionnée le 19.12.2026) : `notifications.0005_maintenance` avant la migration du dépôt ; F6 prévoit aussi des types de notification (revue R8).

**Scale/Scope**: une dizaine de comptes, quelques centaines d'articles ; 15 routes nouvelles ; 3 points d'extension (code seulement : action de la fiche du terrain, auditeur du retrait d'une ligne, encadré de la fiche d'un chantier) ; 1 onglet de Paramètres ; 1 tuile et 2 lignes de menu.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables, dont les critères du backlog (prise depuis une intervention : stock et ligne ; Direction notifiée ; deux prises simultanées comptées) testés en vraies transactions ; choix consignés en décisions proposées (D-290 à D-299) | OK |
| II. Simplicité et réversibilité | Une app, quatre tables, aucune dépendance, aucun service ni tâche planifiée ; journal réutilisé (`AuditEntry`) ; la ligne de matériel passe par le service existant ; un article ne se supprime jamais (archivage réversible) | OK |
| III. Sécurité et confidentialité | Pages de gestion réservées au bureau (403 pour chaque adresse), réglage à la Direction, « J'ai pris » au terrain avec les règles de la V1 par objet (intervention affectée, chantier visible) ; aucun champ de prix ; rien du contenu vers les appareils ; modèle de menaces mis à jour (TM-065 à TM-069) | OK |
| IV. Tests et CI | Quantités, services, concurrence, simulation, droits, notifications, points d'extension, lectures bornées, E2E bureau et téléphone avec axe ; aucun seuil abaissé ; contrôles « pas de prix » par `tests.pages.assert_absent` | OK |
| V. Chaîne de production sûre | Aucune dépendance ni image nouvelle ; mêmes scans ; mise en ligne du dev partagé par D-078 seulement | OK |
| VI. Exploitation et durabilité des données | Migrations additives et compatibles (R10) ; retour arrière par `fildeau rollback` seul (la version d'avant ignore les tables et la colonne nouvelles ; les notifications des nouveaux types s'affichent sans lien) ; rien n'est supprimé ; aucune donnée préremplie sur le serveur | OK |
| VII. Responsabilité humaine | Décisions proposées, à valider par le client au premier usage ; questions au client listées dans la spec ; aucune étape serveur | OK |
| VIII. Connaissances et preuves | Spec, plan, recherche, contrats et tâches dans `specs/017-depot-stocks/` ; sources de la discovery citées ([F240], [F118], B-56) ; registre des contrôles et modèle de menaces mis à jour | OK |

## Design

### Couches et points d'appel

`stock` se place au-dessus d'`interventions` et de `worksites` et sous `notifications` : il lit `core`, `accounts`, `interventions` et `worksites` ; il n'importe ni `staff`, ni `exports`, ni `intake`, ni `chat`, ni `maintenance`, ni `notifications` ; aucune autre app ne l'importe, `notifications` exceptée (`tests/test_boundaries.py`, nouvelle entrée `FORBIDDEN`, et `"apps.stock"` ajouté aux listes de toutes les autres apps, comme `"apps.maintenance"` pour F14). `notifications` ne le lit que par `apps/stock/notify.py` (`STOCK_DOORS`) ; la colonne `stock_article` des notifications nomme le modèle par sa chaîne `"stock.Article"`, sans import.

- `apps/stock/notify.py` : `register(event, fn)`, `taken(event)`, `low(event)` ; événements portés par deux petites classes de données (`Taken`, `Low` : nombres et textes déjà composés, identifiants), jamais les objets du modèle. Appelés par `transaction.on_commit` après la validation du mouvement : une erreur d'un auditeur est journalisée (son type seulement) et n'annule rien (FR-025). `NotificationsConfig.ready()` inscrit `apps/notifications/stock.py`.
- Points d'extension, code seulement (aucune migration) :
  - `apps/interventions/extensions.py` : `register_field_action(maker)` et `field_actions(request, intervention)` (liens ajoutés au menu « Saisies de l'intervention » de la fiche du terrain, juste après « Matériel ») ; `register_material_listener(listener)` et `material_removed(line, actor)`, appelé par `fieldwork.remove_material` dans sa transaction, après le retrait de la ligne (un auditeur qui lève fait échouer le retrait, comme ceux du planning). `use()` couvre aussi ces deux registres (tests).
  - `apps/worksites/boxes.py` (registre de F8, étendu après la fusion) : `register(maker, *, tabs=…)` (par défaut « Plans » et « Documents », comme les documents de F8) et `boxes(request, worksite, tab)` ; la vue de la fiche d'un chantier demande les encadrés de l'onglet affiché et les rend à la fin de cet onglet ; le dépôt s'inscrit pour l'onglet « Étapes » (encadré HTML rendu par `stock/_sheet_box.html`).
- `StockConfig.ready()` inscrit l'action « J'ai pris au dépôt » (seulement quand l'intervention est ouverte et le compte va sur le terrain), l'auditeur du retrait d'une ligne et l'encadré « Matériel pris au dépôt ».
- Liens par nom de route seulement : menu de `core/templates/base.html` (`stock:index` au bureau et `stock:take` au terrain, chacun après « Documents » de F8), tuile « Dépôt » (après « Documents ») et onglet « Dépôt » de Paramètres dans `core/sections.py` (`stock:index`, `stock:take`, `stock:settings`) : liste fermée `STOCK_LINKS` de `tests/test_boundaries.py`. La tuile du bureau et celle du terrain portent le même nom ; la tuile du terrain porte `unless="office"` (champ facultatif ajouté à `Quick`, lu par `quick_links`) : une personne du bureau qui va sur le terrain n'a qu'une tuile « Dépôt », celle de la liste du bureau, comme son menu (revue R4).

### Prise (`apps/stock/services.take`, R2, R3)

1. Quantité contrôlée par `parse_quantity` (R8, revue R6) ; article lu sans verrou (nom, unité, archivé) ; le formulaire renvoie l'unité vue à son ouverture (revue R3).
2. Une transaction, dans un bloc `atomic` interne (point de sauvegarde sous `ATOMIC_REQUESTS`) : pour une intervention, `fieldwork.add_material(intervention, actor, token, quantity, unit, label=nom)` verrouille l'intervention parmi celles affectées à la personne (sinon son 404, attrapé, donne « Cette intervention n'est pas ou plus parmi les vôtres : rien n'est enregistré. », sans dire si elle existe), décide du renvoi par son jeton (`FieldSubmission`), refuse une intervention fermée (message de la V1) et crée la ligne ; s'il rend `REPLAYED`, rien d'autre ne s'écrit et la réponse de renvoi suit (étape 4) ; pour un chantier, verrou de la ligne du chantier parmi ceux que la personne voit (`select_for_update(of=("self",))`, sans `with_progress` : PostgreSQL refuse `FOR UPDATE` avec GROUP BY ; absent : « Ce chantier n'est pas ou plus parmi les vôtres : rien n'est enregistré. »), puis état relu par une lecture d'agrégats à part (« En préparation » ou « En cours », sinon « Ce chantier n'est plus en cours : rien n'est enregistré. ») ; puis verrou de l'article (`select_for_update`) ; un mouvement porte déjà ce jeton → réponse de renvoi ; refus si l'article est archivé (« Cet article est archivé : il ne peut plus être pris. ») ou si son unité n'est plus celle du formulaire (« L'unité de l'article a changé : vérifiez la quantité. ») ; stock avant et après (refus si le stock sortait des bornes : « Cette quantité est trop grande. »), mise à jour du stock, mouvement « Prise » (quantité négative, unité et stock après, intervention et ligne, ou chantier, jeton).
3. Deux envois simultanés du même formulaire : le second attend le verrou que le premier tient (intervention, chantier ou article), puis voit son jeton ; s'ils visent deux articles différents sans verrou commun (retour arrière), la contrainte unique du jeton refuse le second : l'`IntegrityError` de cette contrainte (nom lu dans l'erreur), attrapée hors du point de sauvegarde, donne la réponse de renvoi. Jamais d'erreur 500 (revue R2).
4. Réponse de renvoi : le mouvement trouvé par le jeton est de la même personne, pour le même article, la même cible et la même quantité → réponse normale (« C'est noté », rien de plus) ; sinon « Ce formulaire a déjà servi pour un autre envoi. Rechargez la page, puis recommencez. » (message de la V1) et rien n'est enregistré : le bloc atomique est défait, une ligne créée par `add_material` dans ce même envoi comprise.
5. Après la validation : `notify.taken` si le réglage est actif ; `notify.low` si le stock passe du dessus du seuil au seuil ou en dessous (sans seuil : de 0 ou plus à moins de 0), calcul fait sous le verrou (R6).

Ordre des verrous, partout : intervention, puis chantier, puis article (le retrait d'une ligne verrouille déjà l'intervention avant que l'auditeur verrouille l'article : aucun interblocage, R2).

### Annulation (R4)

- « Mes prises du jour » : prises de la personne depuis minuit (heure suisse), non annulées.
- Prise d'une intervention : `fieldwork.remove_material(intervention, line_id, actor)` (refus de la V1 si la ligne fait partie d'un passage signé, si l'intervention n'est plus ouverte, ou si elle n'est plus affectée) ; l'auditeur inscrit (`material_removed`) trouve la prise de cette ligne, verrouille l'article et note « Prise annulée » (quantité remise, stock après). Le même auditeur sert au retrait depuis l'écran « Matériel » : un seul chemin. « Annuler » de « Mes prises du jour » vaut le jour même ; le retrait depuis l'écran « Matériel » suit les règles de la V1, sans limite de jour (le matériel revient au dépôt). La vue d'annulation répond par un message aux refus de la V1 : intervention plus affectée (le 404 de `remove_material`, attrapé : « Cette intervention n'est pas ou plus parmi les vôtres : rien ne change. »), intervention fermée (`FieldLockedError`), ligne d'un passage signé (`CoveredLineError`) ; 404 seulement pour la prise d'une autre personne (revue, constat 2.4). Avant `remove_material`, une ligne déjà retirée ou corrigée sans annulation de sa prise (bureau, retour arrière) est refusée (« Cette ligne a déjà été retirée ou corrigée : le stock ne change pas. »), de même une unité de l'article changée depuis la prise (« L'unité de l'article a changé depuis la prise : le stock ne change pas. ») ; « Mes prises du jour » n'offre « Annuler » ni pour l'une ni pour l'autre. L'auditeur ne lève jamais pour une raison du dépôt : il relit l'unité sous le verrou de l'article et, si elle a changé (retrait depuis l'écran « Matériel », ou course rare), ne note rien ; la ligne est retirée et la prise reste « Prise » (la V1 n'est jamais bloquée, FR-017) ; de même si la remise faisait sortir le stock des bornes (au-delà de 9 999 999,99). « Annuler » vérifie après `remove_material` que la prise annulée est notée ; sinon (unité changée dans la course rare, stock hors des bornes), il refuse avec le message de la raison et défait tout : la ligne reste (seconde relecture).
- Prise d'un chantier ou sans rien : verrou de l'article seulement ; « pas encore annulée » relu sous ce verrou, la contrainte unique de `cancels` en dernier rempart ; unité changée depuis la prise : refus (« L'unité de l'article a changé depuis la prise : le stock ne change pas. ») ; sinon « Prise annulée » ; permise même si le chantier a été fermé ou quitté depuis la prise (aucun verrou du chantier).
- Une prise ne s'annule qu'une fois (contrainte unique sur la prise annulée) ; les corrections du bureau (`corrections.py` : correction ou retrait d'une ligne, à tout statut) n'appellent pas l'auditeur : le stock ne change pas, la prise reste « Prise » et ne s'annule plus (D-292, FR-017).

### Entrées, inventaires, articles (R5)

- Entrée : verrou de l'article, unité vue comparée (refus si elle a changé, revue R3), stock + quantité, mouvement « Entrée » (note facultative). Jamais d'alerte (le stock monte).
- Inventaire : dernier mouvement de l'article et unité lus à l'ouverture de l'écran ; sous le verrou, un mouvement plus récent → refus « Le stock a changé pendant votre saisie » avec le nouveau stock ; une autre unité → refus « L'unité de l'article a changé : vérifiez la quantité. » (comme la prise et l'entrée) ; sinon écart = compté − stock, stock = compté, mouvement « Inventaire » (écart, compté), alerte possible (R6), jamais pour un article archivé (revue R3, R7).
- Article : création avec le mouvement « Stock de départ » ; modification avec version (+1 à chaque modification, archivage ou réactivation, jamais à un mouvement ; refus si périmée, revue R3), journal ancien et nouveau ; archivage et réactivation (jamais de suppression) ; famille : création, renommage, retrait seulement si elle ne contient aucun article. Verrous : modification, archivage et réactivation verrouillent l'article et relisent sa version sous ce verrou (une modification qui change la famille verrouille d'abord la famille d'arrivée : ordre famille puis article) ; création d'un article, renommage et retrait d'une famille verrouillent la famille (puis l'article créé) : un retrait et une création simultanés ne se croisent pas ; jamais un verrou d'intervention ou de chantier après celui d'un article. Nom, famille, unité et emplacement contenant une somme d'argent : refus (D-290, R8) ; un doublon levé par la contrainte d'unicité (création, renommage ou modification simultanés) donne le message du doublon, jamais une erreur.

### Notifications (`apps/notifications/stock.py`, R6)

- `STOCK_TAKEN` (« Prise au dépôt ») : pour chaque compte Direction actif sauf l'auteur, une ligne non lue par personne, reprise tant qu'elle n'est pas lue (nombre + 1, « 3 prises au dépôt », heure remise à maintenant), créée sinon ; `notify_stock_taken` est appelée après la validation, hors de toute transaction : elle ouvre la sienne (patron de `notify_chat_message`) et y prend le verrou consultatif `(LOCK_NAMESPACE, LOCK_STOCK_TAKEN)` (`0x53544F43`, « STOC », comme `LOCK_PHRASES`) qui sérialise les regroupements, avec un index unique partiel en filet de sûreté ; reprise et création par l'assistant commun `_regroup` (aussi pour les messages, revue R5), texte tronqué à `MAX_TEXT` ; un envoi à l'appareil par prise, à la validation de cette transaction, étiquette `fildeau-<id>-<nombre>` (types regroupés `GROUPED`, revue R5) ; lien : « Mouvements ».
- `STOCK_LOW` (« Stock à racheter ») : pour chaque compte Direction actif, auteur compris (`actor=None`) ; « À racheter : Joint 40 mm, 4 pce » ou « Stock négatif : Joint 40 mm, −2 pce » ; colonne `stock_article` ; jamais pour un article archivé (revue R7) ; lien : fiche de l'article (bureau).
- Le service des notifications reste le seul créateur (D-216) : `notify(…, stock_article=…)` et `notify_stock_taken(event)` dans `apps/notifications/services.py`.

### Écrans

- Bureau, liste (`stock/index.html`) : barre de la liste (« Dépôt », « Nouvel article », « J'ai pris » pour qui va sur le terrain, liens « Familles » et « Mouvements »), recherche en tête (la recherche du haut s'efface, comme « Employés », D-140), filtres en contrôle segmenté avec leur nombre (« Tous », « À racheter », « Stock négatif », « Archivés » ; les quatre nombres en une lecture), rangées au style « Employés » (s1-16) regroupées par famille : pastille d'icône, nom, « Famille · emplacement », stock et unité, pastille « À racheter » (`--warn`) ou « Stock négatif » (`--late`), chevron ; 50 par page ; la recherche globale du bureau a son groupe « Dépôt », même règle et même nombre (voir « Amendements après la fusion de F8 »).
- Bureau, fiche (`stock/article.html`) : carte de l'article (nom, famille, emplacement, stock en grand, unité, seuil, état), actions (« Entrée », « Inventaire », « Modifier », « Archiver » ou « Réactiver »), mouvements par pages de 50 (jour et heure, type, quantité signée, stock après, personne, intervention ou chantier, note).
- Bureau : formulaires d'article, de renommage d'une famille, d'entrée et d'inventaire (`stock/form.html`), familles (`stock/families.html`), mouvements (`stock/movements.html`, filtres par type, par chantier depuis l'encadré), Paramètres › Dépôt (`stock/settings.html`, onglet de Paramètres).
- Téléphone, « J'ai pris au dépôt » (`stock/take.html`, s1-07 et s1-08) : recherche (au moins deux lettres, résultats en cartes : nom, famille et emplacement, « Reste 8 pce »), familles en boutons quand la recherche est vide ; toucher un résultat ouvre le formulaire avec cet article (carte : nom, famille et emplacement, stock ; « Changer d'article ») ; quantité (clavier décimal) avec l'unité de l'article choisi, « Pour » (un seul choix obligatoire : interventions ouvertes de la personne, chantiers ouverts, « Rien de précis »), « Enregistrer la prise » ; puis message de confirmation et « Mes prises du jour » avec « Annuler ». Sans script, la recherche est un formulaire GET ; avec HTMX, les résultats se remplacent pendant la frappe (`hx-sync="this:replace"`).
- Fiche d'un chantier : encadré « Matériel pris au dépôt », onglet « Étapes » seulement, lectures fixes (dix dernières prises non annulées : quantité, unité, article, personne, jour ; nombre total) ; « J'ai pris au dépôt » (chantier choisi) pour qui peut y rattacher une prise, seulement si le chantier est « En préparation » ou « En cours » ; « Aucune prise pour ce chantier » sans prise ; « Voir les prises » pour le bureau (mouvements filtrés par ce chantier).
- Fiche d'une intervention au téléphone : « J'ai pris au dépôt » dans le menu des saisies, juste après « Matériel ».

### Migrations et retour arrière (R10)

- `stock.0001_initial` : tables nouvelles (clés vers `accounts.User`, `interventions.Intervention`, `interventions.MaterialLine`, `worksites.Worksite`, en `PROTECT`).
- `notifications.0007_stock` (après `0006_hours_kinds` de F6, fusionné avant le 19.12.2026 : régénérée par `makemigrations` sur le modèle fusionné, revue R8) : `AlterField kind` (choix), `RemoveConstraint` et `AddConstraint` des types valides, `AddField stock_article` (à vide permis, `SET_NULL`), `AddConstraint` unique partielle (destinataire, type « prises », non lue).
- Retour arrière : `fildeau rollback` seul ; la version d'avant ignore les tables et la colonne nouvelles ; ses écrans n'ont ni menu ni tuile « Dépôt » ; les notifications des nouveaux types s'affichent sans lien. Pendant ce retour, et pendant la mise en ligne de F9 tant que la version d'avant sert encore (remplacement progressif, D-071), retirer une ligne venue du dépôt n'annule pas la prise (stock non remis) ; à la remise en ligne, ces prises restent « Prise », « Annuler » les refuse par un message et le bureau corrige par une entrée ou un inventaire ; contrôles et simulation tolèrent ce cas (FR-017).

## Project Structure

### Documentation (this feature)

```text
specs/017-depot-stocks/
├── spec.md              # spécification clarifiée (D-290 à D-294)
├── plan.md              # ce fichier
├── research.md          # R1 à R10
├── data-model.md        # tables, colonnes, règles
├── quickstart.md        # parcours de validation
├── contracts/routes.md  # routes, points d'extension, notifications
├── checklists/          # requirements.md, securite-et-fiabilite.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
apps/stock/
├── __init__.py, apps.py          # StockConfig.ready() : action du terrain, auditeur du retrait, encadré du chantier
├── models.py                     # Family, Article, Movement, StockSettings
├── services.py                   # articles, familles, prise, annulation, entrée, inventaire, réglage
├── queries.py                    # liste, filtres et nombres, recherche, cibles du terrain, prises du jour, encadré
├── search.py                     # groupe « Dépôt » de la recherche globale (F8, D-091)
├── forms.py                      # ArticleForm, FamilyForm, EntryForm, CountForm, TakeForm, SettingsForm
├── notify.py                     # point d'appel vers notifications (Taken, Low)
├── hooks.py                      # inscriptions auprès d'interventions et de worksites
├── views.py, views_field.py, urls.py
├── migrations/0001_initial.py
└── templates/stock/              # index, _row, article, form, families, movements, settings, take, _results, _today, _sheet_box (le lien de la fiche du terrain est rendu par `interventions`)
apps/interventions/extensions.py  # field_actions, material_removed (code seulement)
apps/interventions/fieldwork.py   # remove_material appelle material_removed
apps/interventions/forms_field.py # parse_quantity extrait de MaterialFields (revue R6)
apps/interventions/views_field.py, templates/interventions/field/detail.html  # actions du terrain après « Matériel »
apps/worksites/boxes.py           # encadrés par onglet (registre de F8, paramètre tabs)
apps/worksites/views.py, templates/worksites/detail.html  # encadrés de la fiche
apps/notifications/               # models (2 types, stock_article, GROUPED), services (notify, notify_stock_taken, _regroup, link), push (étiquette des types regroupés), stock.py, apps.py, migrations/0007_stock.py
apps/core/sections.py             # tuiles « Dépôt » (Quick.unless), onglet de Paramètres, rubrique « depot »
apps/core/search.py               # ORDER : groupe « depot » après « employes »
apps/core/templates/base.html     # une ligne de menu par branche
apps/core/static/core/site.css    # section « Dépôt (F9) »
config/settings.py, config/urls.py
tests/stock/, tests/notifications/test_stock.py, tests/interventions/, tests/worksites/, tests/core/, tests/e2e/test_stock.py, tests/test_boundaries.py
docs/: decisions, threat-model, controls, architecture/overview, design/look-noir-premium.md, plans (current, backlog)
```

**Structure Decision**: monolithe Django existant, une app de plus (`apps/stock`), comme `intake`, `chat` et `maintenance`.

## Rollout

- Mise en ligne par D-078 (fusion automatique, CI verte de `main`) ; migrations additives, la version en service continue pendant la migration ; aucune étape serveur (pas de minuteur, pas de proxy).
- Séquence avec F14 (PR 48, fusionnée le 19.12.2026, `db08285`) : `notifications.0006_stock` dépend de `0005_maintenance`, déjà dans `main` ; contrainte des types : garder ceux de F5 et de F14. F6 prévoit aussi des types de notification : la migration prend le numéro libre suivant de `main` au moment de la PR ; celui des deux lots qui fusionne en second régénère la sienne par `makemigrations` sur le modèle fusionné (jamais de renommage à la main), contrainte avec les types des deux lots (revue R8). F6 a fusionné avant (PR 53, 19.12.2026) : la migration du dépôt est devenue `0007_stock`, après `0006_hours_kinds`.
- F8 : fusionné dans `main` (PR 49), puis dans la branche le 19.12.2026 (`110f41c`) ; F9 n'ajoute qu'une ligne de menu dans chaque branche de `base.html`, après « Documents » (voir « Amendements après la fusion de F8 »).
- F6 : écrans du terrain partagés (fiche de l'intervention, chantier) ; fusionner `main` souvent, garder les deux côtés.
- Retour arrière : `fildeau rollback` seul.

## Complexity Tracking

Aucune violation de la constitution à justifier.

## Amendements après la fusion de F8 (19.12.2026)

Le lot F8 (documents et recherche globale, PR 49) est entré dans `main` pendant la préparation ; fusion dans la branche : `110f41c`. Conséquences, sans question (choix recommandés, D-298 précisée) :

- Menu et accès rapide : « Documents » (F8) suit « Employés » au bureau et « Chantiers » au terrain ; « Dépôt » vient juste après « Documents », dans les deux menus et dans les tuiles (FR-028).
- Encadré du chantier : F8 a ajouté le registre `apps/worksites/boxes.py` (encadrés HTML des apps du dessus, onglets « Plans » et « Documents ») ; le dépôt le réutilise au lieu d'un second registre : paramètre `tabs` à l'inscription (par défaut ceux de F8), `boxes(request, worksite, tab)`, encadré du dépôt pour l'onglet « Étapes » (R5).
- Fiche du terrain : son budget de lectures est maintenant de 16 plus 1 (documents de F8, `DOCUMENTS_ON_DETAIL`) ; l'action du dépôt n'en ajoute aucune.
- Recherche globale (D-091 : « chaque lot ajoute sa part de la recherche » ; D-283) : groupe « Dépôt » après « Employés » (`ORDER` de `apps/core/search.py`), fournisseur `apps/stock/search.py` inscrit par `StockConfig.ready()`, bureau seulement, même règle et même nombre que la liste « Dépôt » (articles non archivés ; chaque mot tapé est un morceau du nom, de la famille ou de l'emplacement, accents et majuscules ignorés, `apps.core.search.containing`), une lecture, « Voir tout » vers `stock:index?q=` (FR-031). La recherche du téléphone suit la même règle (R7).
- Frontières : `apps.documents` rejoint la liste `FORBIDDEN` du dépôt, et `apps.stock` celle des documents.

## Amendements après la relecture de la liste de contrôle (19.12.2026)

Relecture indépendante en lecture seule (sous-agent) de `checklists/securite-et-fiabilite.md` : 20 points satisfaits, 22 corrigés dans la spec, ce plan, la recherche, le modèle, les contrats, D-290, D-292, D-297, TM-065 et la politique de sécurité. Choix faits en autonomie (option recommandée) :

- Refus d'une prise : formulaire réaffiché avec un message pour chaque cas (article archivé, intervention fermée, intervention ou chantier hors de ses listes, chantier plus en cours, stock hors des bornes), jamais une page 404 (le 404 d'`add_material` est attrapé) ; renvoi accepté seulement avec le même article, la même cible et la même quantité.
- Ligne corrigée ou retirée par le bureau (à tout statut), retirée pendant un retour arrière, ou unité changée depuis la prise : le stock ne change pas, la prise reste « Prise » et ne s'annule plus ; l'auditeur ne bloque jamais le retrait de la V1 (FR-017, D-292).
- Alertes : avec un seuil (0 compris), même un passage direct sous zéro donne « À racheter » ; déjà en dessous, devenir négatif n'envoie rien (FR-024, R6).
- Nom, famille, unité et emplacement, lus par le terrain, refusent une somme d'argent (D-290, promesse de D-068) ; l'unité ajoutée par la seconde relecture.
- Filtre « À racheter » avec les négatifs ; un article archivé ne compte que dans « Archivés », reste modifiable, et ses prises s'annulent encore.
- Verrous de la modification, de l'archivage, de la réactivation et des familles (« Entrées, inventaires, articles ») ; messages de saisie (R8) ; accessibilité (FR-032) ; conservation des données (politique de sécurité, ligne F9).

## Amendements après la seconde relecture de la liste de contrôle (19.12.2026)

Seconde relecture indépendante en lecture seule des 22 points corrigés : 20 satisfaits, CHK004 et CHK029 corrigés par le texte qu'elle proposait. Ses constats, vérifiés dans le code, sont corrigés ainsi :

- Refus d'une prise : une intervention annulée n'est plus parmi celles qu'une personne peut ouvrir (la V1 ne garde que les statuts du planning) : « … n'est pas ou plus parmi les vôtres » ; le message de la V1 ne vaut que pour une intervention encore parmi les siennes mais fermée (terminée, à poursuivre). Un chantier annulé n'est plus visible pour un technicien (« … n'est pas ou plus parmi les vôtres ») ; une personne du bureau le voit encore (« Ce chantier n'est plus en cours »). Messages ajoutés : « Choisissez un article. », « Choisissez l'intervention. », « Choisissez le chantier. ».
- FR-015, FR-016 et FR-017 reprennent toutes les exceptions de D-292 : version d'avant (retour arrière ou mise en ligne), unité changée, remise hors des bornes ; « Mes prises du jour » montre une prise sans « Annuler » avec sa raison ; intervention plus affectée lors d'une annulation : « Cette intervention n'est pas ou plus parmi les vôtres : rien ne change. ».
- Annulation : l'auditeur ne note rien non plus quand la remise ferait sortir le stock des bornes (sinon la V1 serait bloquée) ; « Annuler » vérifie après `remove_material` que la prise annulée est notée, sinon il refuse avec la raison et défait tout (course rare d'un changement d'unité, stock hors des bornes).
- Sommes d'argent : l'unité, texte libre lu par le terrain et copié sur la ligne de matériel, les refuse aussi, comme le nom d'une famille (FR-001) ; « montant » n'est plus refusé (mot du métier : montant de bâti-support, de cloison) ; une somme reste reconnue à sa monnaie ou à « .– ».
- Verrous des articles : une modification qui change la famille verrouille d'abord la famille d'arrivée ; un doublon levé par la contrainte d'unicité donne le message du doublon, jamais une erreur.
- SC-006 : pour une personne du bureau qui va sur le terrain, la fiche d'un chantier se contrôle par son seul encadré (sa fiche montre aussi le panneau du bureau).
- Simulation (T034) : prise annulée ⇒ ligne retirée ; ligne retirée sans annulation ⇒ retirée par le bureau ou après un changement d'unité ; les 500 opérations comprennent les corrections et retraits du bureau et des changements d'unité.
- Données personnelles (spec, politique de sécurité) : auteurs des familles, des articles, du réglage et du journal, nom court dans le texte des notifications ; fichiers de tests des menaces TM-065, TM-067 et TM-069 alignés sur les tâches.

## Revue technique GStack (plan-eng-review, 19.12.2026)

Cible fixe : `specs/017-depot-stocks/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`, `quickstart.md`), nommée dans l'appel de la revue ; branche `f9-depot-stocks` au commit `a8533d4`, à jour avec `main` (`db08285`, F14 comprise). Fichier de rapport : ce plan. Les constats citent les lignes relues à `a8533d4` ; le corps ci-dessus porte déjà les amendements. Consigne du lot (session parente, 19.12.2026) : JP injoignable, l'agent prend les options recommandées et les consigne ; chaque choix ci-dessous est une décision automatique autorisée, « à valider au premier usage ».

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : recherche par l'hôte, contenu des pages traité comme non fiable.
- Design doc : aucun (`No design doc found`), aucun plan CEO. **D1** (sélecteur, préférence automatique) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : la spécification clarifiée tient lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours.
- Leçons antérieures (10 chargées) : **Prior learning applied: migration-number-taken-by-sibling-branch (confidence 9/10, from 2026-12-19)** : F6 prévoit aussi le numéro suivant des migrations des notifications ; celui qui fusionne en second régénère la sienne par `makemigrations`, jamais à la main (R8). **Prior learning applied: notification-kind-read-in-four-places (confidence 9/10, from 2026-12-19)** : la lecture tolérante des types est dans `main` (`apps/notifications/models.py:145`, `:148`) ; un retour arrière ne casse ni la cloche ni l'envoi avec les deux types nouveaux. **Prior learning applied: on-commit-before-response-atomic-requests (confidence 9/10, from 2026-12-18)** : les rappels `on_commit` tournent avant la réponse ; l'envoi vers les appareils part déjà dans un fil (`apps/notifications/push.py:287`) ; la notification de prise ouvre sa propre transaction (constat 1.4). **Prior learning applied: exports-last-layer-needs-named-door (confidence 8/10, from 2026-12-19)** : `notifications` lit `stock` par une porte nommée (`STOCK_DOORS`), sans affaiblir la règle des couches. **Prior learning applied: htmx-abort-console-error (confidence 9/10, from 2026-12-19)** : la recherche du téléphone remplace ses requêtes (`hx-sync="this:replace"`) ; les requêtes annulées notées dans la console ne comptent pas comme erreurs à la QA.
- Historique des chemins existants touchés (`git log`, nombre de commits) : `apps/interventions/extensions.py` 2, `apps/interventions/fieldwork.py` 9, `apps/interventions/views_field.py` 14, `field/detail.html` 14, `apps/worksites/views.py` 2, `worksites/detail.html` 1, `apps/notifications/models.py` 11, `apps/notifications/services.py` 9, `apps/notifications/push.py` 6, `apps/core/sections.py` 13, `base.html` 31, `tests/test_boundaries.py` 16 ; aucun retour arrière (`--grep=revert` vide).
- Chevauchement : F14 fusionnée (`db08285` ; `notifications.0005_maintenance` dans `main`). F6 (branche `f6-heures`, non fusionnée) touche `apps/interventions/models.py`, `availability.py`, `schedules.py`, `timekeeping.py` et `apps/worksites/hours.py`, et prévoit des types de notification → R8. F8 (non fusionnée) touche l'en-tête de `base.html`, `core/search.html` et `core/views.py` : F9 n'ajoute qu'une ligne de menu par branche. T4 : aucun fichier commun.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Ligne de matériel par les règles du terrain (affectation, état, jeton, journal) | `add_material`, `remove_material` | `apps/interventions/fieldwork.py:424`, `apps/interventions/fieldwork.py:439` |
| Renvoi d'un formulaire du terrain | `_replayed`, `REPLAYED`, `FieldSubmission` | `apps/interventions/fieldwork.py:170`, `apps/interventions/fieldwork.py:133`, `apps/interventions/models.py:741` |
| Lecture d'une quantité (virgule, bornes, deux décimales) | `MaterialFields.clean_quantity` | `apps/interventions/forms_field.py:201` |
| Interventions d'une personne | `interventions_assigned_to` | `apps/interventions/access.py:20` |
| Chantiers qu'une personne voit, état d'un chantier | `worksites_visible_to`, `worksite_state` | `apps/worksites/access.py:20`, `apps/worksites/states.py:39` |
| Verrou d'un chantier avant chacun de ses gestes | `_locked` | `apps/worksites/services.py:67` |
| Encadrés d'une fiche, registres remis dans les tests | `Box`, `register_detail_box`, `use` | `apps/interventions/extensions.py:108`, `apps/interventions/extensions.py:119`, `apps/interventions/extensions.py:155` |
| Journal | `core.audit.record` | `apps/core/audit.py:10` |
| Nom court d'une personne | `short_name` | `apps/interventions/colors.py:172` |
| Seul créateur des notifications, comptes Direction | `notify`, `direction_accounts` | `apps/notifications/services.py:71`, `apps/notifications/services.py:62` |
| Ligne regroupée et alerte par message | `notify_chat_message`, `payload_for` | `apps/notifications/services.py:117`, `apps/notifications/push.py:90` |
| Lecture tolérante d'un type inconnu | `kind_info`, `UNKNOWN_KIND` | `apps/notifications/models.py:148`, `apps/notifications/models.py:145` |
| Réglage à une seule ligne | `NotificationSettings.load` | `apps/notifications/models.py:467` |
| Point d'appel inscrit par le dessus | `register`, `orders_received` | `apps/intake/notify.py:18`, `apps/intake/notify.py:26` |
| Verrou consultatif de transaction | `LOCK_NAMESPACE`, `LOCK_PHRASES` | `apps/interventions/colors.py:25`, `apps/interventions/phrases.py:22` |
| Politiques d'accès | `POLICIES`, `access_policy` | `apps/core/policies.py:19`, `apps/core/policies.py:22` |
| Tuiles de l'accès rapide | `QUICK`, `quick_links` | `apps/core/sections.py:170`, `apps/core/sections.py:184` |
| Pages connectées hors de tout cache | `Cache-Control: no-store` | `apps/core/middleware.py:63` |
| Contrôles « pas de prix » sans valeurs tirées au sort | `assert_absent` | `tests/pages.py:51` |

**Prémisses** (chacune lue dans le code le 19.12.2026 ; aucune non vérifiée) :

| # | Prémisse | Preuve | Verdict |
|---|---|---|---|
| P1 | `add_material` verrouille l'intervention parmi celles affectées (404 sinon), décide du renvoi, refuse une intervention fermée, crée la ligne, la journalise et garde le jeton | `apps/interventions/fieldwork.py:424`, `apps/interventions/fieldwork.py:161`, `apps/interventions/fieldwork.py:183`, `apps/interventions/fieldwork.py:434` | vrai |
| P2 | Un renvoi rend `REPLAYED`, sans ligne ; un jeton reçu pour une autre intervention ou une autre personne est refusé (« Ce formulaire a déjà servi ») | `apps/interventions/fieldwork.py:427`, `apps/interventions/fieldwork.py:170`, `apps/interventions/fieldwork.py:133` | vrai (plan.md:61 et :63 (a8533d4) l'ignorent → constat 1.1) |
| P3 | `remove_material` : auteur seulement (404 sinon), intervention ouverte, ligne d'un passage signé refusée, ligne gardée et marquée retirée | `apps/interventions/fieldwork.py:439`, `apps/interventions/fieldwork.py:452` | vrai |
| P4 | Lecture d'une quantité de la V1 : virgule ou point, apostrophes et espaces retirés, nombre fini, plus grand que 0, borné, deux décimales | `apps/interventions/forms_field.py:201` | vrai |
| P5 | Ligne de matériel : quantité à 9 chiffres dont 2 décimales, bornée à 9 999 999,99 ; unité de 20 caractères, texte libre ; libellé de 200 | `apps/interventions/models.py:673`, `apps/interventions/models.py:674`, `apps/interventions/fieldwork.py:64` | vrai |
| P6 | États ouverts du terrain : « Planifiée » et « En cours » | `apps/interventions/models.py:59` | vrai |
| P7 | Interventions d'une personne : celles qui lui sont affectées | `apps/interventions/access.py:20` | vrai |
| P8 | Chantiers visibles : tous pour le bureau ; pour le terrain, les chantiers non annulés dont elle est responsable ou membre d'une équipe | `apps/worksites/access.py:20` | vrai |
| P9 | L'état d'un chantier se calcule sur les agrégats des étapes lus par `with_progress` (GROUP BY) | `apps/worksites/states.py:39`, `apps/worksites/models.py:50` | vrai (FOR UPDATE refusé avec GROUP BY → constat 1.5) |
| P10 | Chaque geste d'un chantier verrouille d'abord la ligne du chantier | `apps/worksites/services.py:3`, `apps/worksites/services.py:67` | vrai |
| P11 | Fiche du terrain : menu des saisies rendu seulement pour une intervention ouverte, « Matériel » en tête ; encadrés en haut de la fiche | `apps/interventions/templates/interventions/field/detail.html:76`, `apps/interventions/templates/interventions/field/detail.html:79`, `apps/interventions/views_field.py:215` | vrai |
| P12 | `Box`, `register_detail_box` et `use` existent ; `use` remplace les registres le temps d'un test | `apps/interventions/extensions.py:108`, `apps/interventions/extensions.py:119`, `apps/interventions/extensions.py:155` | vrai |
| P13 | Une seule vue pour la fiche d'un chantier, au bureau et au terrain ; onglet lu dans `onglet` (« etapes » par défaut) ; fiche calculée pour chaque onglet | `apps/worksites/views.py:117`, `apps/worksites/views.py:120`, `apps/worksites/views.py:124` | vrai |
| P14 | `notify` écarte l'auteur, tronque le texte à 200 caractères et envoie vers les appareils après la validation | `apps/notifications/services.py:71`, `apps/notifications/services.py:92` | vrai |
| P15 | Ligne regroupée des messages : appelée dans la transaction de l'envoi, sous le verrou du groupe, dans son propre bloc `atomic` | `apps/notifications/services.py:117`, `apps/notifications/services.py:132` | vrai |
| P16 | Étiquette vers l'appareil : `fildeau-<id>`, le nombre ajouté pour les messages d'un groupe seulement | `apps/notifications/push.py:97`, `apps/notifications/push.py:98` | vrai (une prise suivante remplacerait l'alerte sans bruit → constat 2.2) |
| P17 | L'envoi vers les appareils part dans un fil, hors de la requête | `apps/notifications/push.py:287` | vrai |
| P18 | Type de notification sur 24 caractères, contrainte des types valides | `apps/notifications/models.py:178` | vrai |
| P19 | Lecture tolérante d'un type inconnu | `apps/notifications/models.py:145`, `apps/notifications/models.py:148` | vrai |
| P20 | Dernière migration des notifications dans `main` : `0005_maintenance` | `apps/notifications/migrations/0005_maintenance.py:1` | vrai |
| P21 | Comptes Direction actifs | `apps/notifications/services.py:62` | vrai |
| P22 | Verrous consultatifs : espace « FILD », clé 1 pour les couleurs, clé mnémonique « PHRA » pour les phrases | `apps/interventions/colors.py:25`, `apps/interventions/colors.py:26`, `apps/interventions/phrases.py:22`, `apps/interventions/phrases.py:73` | vrai |
| P23 | Politiques `office`, `direction`, `field` ; `office_or_field` épinglée aux cinq routes des fichiers | `apps/core/policies.py:19`, `tests/test_access_inventory.py:78` | vrai |
| P24 | `quick_links` garde toutes les tuiles que le compte peut ouvrir, sans rien écarter par nom | `apps/core/sections.py:184`, `apps/core/sections.py:186` | vrai (plan.md:57 et contracts/routes.md:34, a8533d4, disent le contraire → constat 1.3) |
| P25 | Onglets des rubriques affichés au bureau seulement | `apps/core/templatetags/shell.py:30` | vrai |
| P26 | Aucune page « bientôt » pour le dépôt | `apps/core/sections.py:20` | vrai |
| P27 | Menu : « Employés » au bureau, « Mon planning » pour une personne du bureau qui va sur le terrain, « Chantiers » au terrain | `apps/core/templates/base.html:50`, `apps/core/templates/base.html:49`, `apps/core/templates/base.html:58` | vrai |
| P28 | `is_field_worker` : vrai par défaut pour un technicien, modifiable : des comptes du bureau vont sur le terrain | `apps/accounts/models.py:22`, `apps/accounts/models.py:30` | vrai |
| P29 | Une transaction par requête web | `config/settings.py:152` | vrai |
| P30 | Fuseau Europe/Zurich, dates conscientes du fuseau | `config/settings.py:240`, `config/settings.py:242` | vrai |
| P31 | Réglage à une ligne créé à la première lecture (`get_or_create(pk=1)`) | `apps/notifications/models.py:467` | vrai |
| P32 | Tuiles de chaque rôle épinglées et ouvertes (200) par un test | `tests/interventions/test_home_phone.py:139` | vrai |
| P33 | Fiche du terrain : 16 lectures au plus, épinglé | `tests/interventions/test_field_screens.py:41` | vrai |
| P34 | Aucun test du nombre de lectures de la fiche d'un chantier (seulement du fournisseur du planning) | `tests/worksites/test_provider.py:39` | vrai (constat 4.1) |
| P35 | Frontières : portes nommées, listes fermées des liens, routes et portes vérifiées | `tests/test_boundaries.py:154`, `tests/test_boundaries.py:220`, `tests/test_boundaries.py:295`, `tests/test_boundaries.py:339` | vrai |
| P36 | Contrôle des migrations (`makemigrations --check`) | `tests/test_migration_safety.py:53` | vrai |
| P37 | Contrôle « pas de prix » | `tests/pages.py:51` | vrai |
| P38 | Backlog F9 : « J'ai pris » au téléphone, ligne de matériel, Direction notifiée, deux prises simultanées comptées | `docs/plans/backlog.md:294` | vrai |
| P39 | Points d'appel : une erreur d'un auditeur est journalisée par son type et n'est pas propagée | `apps/intake/notify.py:26`, `apps/intake/notify.py:32`, `apps/maintenance/notify.py:34`, `apps/maintenance/notify.py:41` | vrai |
| P40 | Pages connectées servies en `no-store` (aucun cache ne garde un fragment HTMX) | `apps/core/middleware.py:63` | vrai |
| P41 | Une ligne de matériel retirée reste, marquée ; aucune suppression d'intervention, de ligne, de chantier ni de compte dans les apps : les clés `PROTECT` ne bloquent rien | `apps/interventions/fieldwork.py:455` | vrai |
| P42 | « Stock » nomme déjà les phrases toutes faites de la V1 (`StockPhrase`) : ni le label `stock` ni les tables `stock_*` n'entrent en conflit | `apps/interventions/models.py:1141` | vrai |

**Changements minimaux** : tout le contenu est demandé par le backlog (`docs/plans/backlog.md:294`), la consigne du lot et la spécification clarifiée ; aucune coupe proposée : sans la prise, aucun critère du lot ; sans la notification, le deuxième critère tombe ; entrées et inventaires sont dans D-106 ; l'encadré du chantier porte « accès depuis la fiche de chantier ».

**Complexité** : environ 70 fichiers touchés, tests et documents compris [estimated], et plus de 8 classes nouvelles [estimated] (`Family`, `Article`, `Movement`, `StockSettings`, `StockConfig`, six formulaires, `Taken`, `Low`, `FieldAction`) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (Aside absent ; hôte, trois recherches ; résumés des résultats seulement, pages non ouvertes) :
- Verrous de ligne : ordre fixe des verrous partout, chaque chemin qui écrit le champ décisif prend le verrou, `of=("self",)` quand la requête joint d'autres tables **[Layer 1]** : ordre intervention, chantier, article confirmé (research.md R2) ; verrou du chantier sans jointure ni agrégat (constat 1.5).
- Jeton d'envoi et concurrence : la contrainte unique en base tranche, pas une lecture préalable ; sous une transaction par requête, l'`IntegrityError` s'attrape dans un bloc `atomic` interne (point de sauvegarde) ; un jeton réutilisé avec un autre contenu répond par un refus **[Layer 1]** : R2.
- Réponse complète ou fragment sur la même adresse : `Vary: HX-Request` est nécessaire quand un cache garde les réponses **[Layer 1]** ; Fildeau sert les pages connectées en `no-store` (`apps/core/middleware.py:63`) : sans objet.
- Sources (résumés de recherche) : docs.djangoproject.com/en/5.2/topics/db/transactions/, zulip.readthedocs.io/en/12.0/subsystems/database-concurrency.html, four.htmx.org/docs/security/caching, django-htmx.readthedocs.io/en/latest/middleware.html.

**TODOS** : pas de `TODOS.md` dans le dépôt ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image) ; aucune étape serveur.

**Reality rows** :

REALITY: premise-table pass 42 premises with receipts, unverified=0 apps/interventions/fieldwork.py:424
REALITY: already-done pass no stock app, depot model or F9 code on origin/main (fetched 2026-12-19 at db08285); git log --grep stock, dépôt and depot only hits intake order-slip deposits and the F1 StockPhrase commit; no Dépôt soon page apps/core/sections.py:20
REALITY: surface-check pass add_material, remove_material, REPLAYED, interventions_assigned_to, worksites_visible_to, worksite_state, Box, register_detail_box, use, notify, direction_accounts, notify_chat_message, payload_for, push.start, NotificationSettings.load, record and short_name exist with the planned signatures; apps.stock, /depot/, stock:* and notifications 0006 are free on main apps/interventions/extensions.py:155
REALITY: binding-decisions pass D-039 stale-screen versions; D-071 additive migrations; D-078 automatic rollout; D-106 no prices and no orders; D-119 quick tiles; D-140 top search hidden; D-216 single notification creator; D-221 worksite rights; D-235 grouped row with one alert per message; D-270 tolerant kind reader; D-290 to D-299 proposed; gstack-decision-search empty docs/project/decisions.md:372
REALITY: numbers pass 10 simultaneous takes [measured: SC-001] specs/017-depot-stocks/spec.md:233; 4 gestures [measured: SC-002] specs/017-depot-stocks/spec.md:234; 30 seconds [measured: SC-002] specs/017-depot-stocks/spec.md:234; 500 random operations [measured: SC-005] specs/017-depot-stocks/spec.md:237; 1000 articles [measured: SC-007] specs/017-depot-stocks/spec.md:239; 10000 movements [measured: SC-007] specs/017-depot-stocks/spec.md:239; 1 second page [measured: SC-007] specs/017-depot-stocks/spec.md:239; 20 search results [measured: FR-009] specs/017-depot-stocks/spec.md:174; 2 letters to search [estimated] specs/017-depot-stocks/research.md:43; 300 ms search delay [estimated] specs/017-depot-stocks/research.md:43; 50 rows per page [estimated] specs/017-depot-stocks/plan.md:90; 10 last takes in the worksite box [estimated] specs/017-depot-stocks/plan.md:94; 15 routes [measured: contract] specs/017-depot-stocks/plan.md:29; 10 accounts [estimated] specs/017-depot-stocks/plan.md:29; 16 field-detail queries [measured: tests] tests/interventions/test_field_screens.py:41; 9999999.99 quantity bound [measured: V1] apps/interventions/fieldwork.py:64; 2 decimals [measured: V1] apps/interventions/models.py:673; 20 characters unit [measured: V1] apps/interventions/models.py:674; 120 characters article name [estimated] specs/017-depot-stocks/research.md:49; 100 characters location [estimated] specs/017-depot-stocks/research.md:49; 200 characters note [estimated] specs/017-depot-stocks/research.md:49; 60 characters family name [estimated] specs/017-depot-stocks/research.md:49; 200 characters bell text [measured: notifications] apps/notifications/models.py:15; 24 characters notification kind [measured: notifications] apps/notifications/models.py:178; 70 files [estimated] specs/017-depot-stocks/plan.md:122; 8 new classes at least [estimated] specs/017-depot-stocks/plan.md:124
REALITY: deferred-asks pass backlog F9 fully planned; several depots or vans, alert at or below the threshold, takes without a target and purchase prices stay client questions specs/017-depot-stocks/spec.md:254
REALITY: pr-count pass no ship-policy file; one F9 PR, whose notifications migration takes the next free number on main at PR time specs/017-depot-stocks/plan.md:154
REALITY: dependency-fallback pass F6 (branch f6-heures, unmerged) plans its own notification kinds and F8 (unmerged) owns the base.html header: F9 ships alone, whoever merges second regenerates its notifications migration, one menu line per branch specs/017-depot-stocks/plan.md:155

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Aucune coupe de fonctionnalité proposée (voir « Changements minimaux »).
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement (recommended) — `services.py` (écritures : articles, familles, prise, annulation, entrée, inventaire, réglage), `queries.py` (lectures : liste et nombres, recherche, cibles du terrain, prises du jour, encadré), `hooks.py` (inscriptions auprès d'`interventions` et de `worksites`), `notify.py` (porte vers les notifications), `views.py` et `views_field.py` (bureau et terrain) ; B) Smaller arrangement — `queries.py` fondu dans les vues et `hooks.py` dans `apps.py` : deux modules de moins, mais lectures et écritures mêlées et `ready()` chargé. Pending remedies not decided here: R2–R9. Décision automatique → **A) Original arrangement** (R1).

**Scope record** : feature answers: none (aucune coupe) ; structure: A + D2 (auto-decided) ; accepted scope: US1 à US6, FR-001 à FR-030 ; pending remedies: none (R2 à R9 décidés ci-dessous).

**C. Constats du Step 0** :

1. [INFORMATIONAL] (confidence: 6/10) `specs/017-depot-stocks/plan.md:121` à `:132` (a8533d4) — douze modules dans `apps/stock`, dont `hooks.py`, `queries.py` et `quantities.py` : un arrangement plus petit est possible → R1 (D2, A) ; `quantities.py` est traité à part (constat 2.1, R6).

Dispositions : 1 accepté (R1, D2, A). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** : (A, retenue) le stock est une colonne de l'article, mise à jour sous le verrou de sa ligne avec un mouvement dans la même transaction ; (B) le stock se calcule à la lecture (somme des mouvements). A garde la liste et ses filtres en lectures fixes et donne le stock avant et après pour l'alerte ; B évite la colonne mais rend la liste de 1 000 articles et le filtre « À racheter » coûteux (research.md R1). A est retenue.

**Drapeaux** : (5) propriété partagée et (6) deux façons — lecture des quantités en double (R6), ligne regroupée et alerte par élément propres aux messages (R5), une seule version de l'article pour les mouvements et les modifications (R3) ; (7) internes importables — `notifications` ne lit `stock` que par `notify.py` (`STOCK_DOORS`, prévu), les apps du dessous ne nomment que les routes de `STOCK_LINKS` (prévu) ; (8) listes tenues à la main — tuiles épinglées par rôle (`tests/interventions/test_home_phone.py:139`), types de notification lus en quatre endroits (leçon citée), types de la contrainte des notifications : chacune étendue dans la même tâche. Aucun autre drapeau (ni module mince, ni découpage dans le temps, ni méthode qui ne fait que passer).

**Constats** :

1. [CRITICAL] (confidence: 8/10) `specs/017-depot-stocks/plan.md:61` et `:63` (a8533d4), `apps/interventions/fieldwork.py:427` — le renvoi est décidé à l'étape 1 par une lecture sans verrou, avant les verrous de l'étape 3. Deux envois simultanés du même formulaire (double appui sur un téléphone lent) passent tous deux l'étape 1. Pour une intervention, le second attend le verrou de l'intervention, puis `add_material` rend `REPLAYED` sans ligne, cas que l'étape 3 ne prévoit pas : elle écrirait un mouvement sans ligne (contrainte « ligne si et seulement si intervention ») ou lirait une ligne absente, erreur 500. Pour un chantier ou rien, le second mouvement heurte la contrainte unique du jeton : erreur 500. Les données restent justes, mais le technicien voit une page d'erreur après sa prise, la refait avec un nouveau formulaire, et le stock baisse deux fois avec deux lignes de matériel → R2.
2. [INFORMATIONAL] (confidence: 8/10) `specs/017-depot-stocks/data-model.md:25`, `specs/017-depot-stocks/plan.md:78` et `:79`, `docs/project/decisions.md:362` (a8533d4) — une seule version, +1 à chaque mouvement et à chaque modification : la modification du nom, du seuil ou de l'emplacement serait refusée chaque fois qu'une prise passe pendant la saisie (le matin, les prises se suivent), sans conflit réel ; à l'inverse, la prise ne garde rien de l'unité vue : si le bureau change « pce » en « boîte » entre l'ouverture et l'envoi, « 2 » est noté 2 boîtes au stock et sur la ligne de matériel → R3.
3. [INFORMATIONAL] (confidence: 9/10) `specs/017-depot-stocks/plan.md:57`, `specs/017-depot-stocks/contracts/routes.md:34` (a8533d4), `apps/core/sections.py:184` à `:186` — « `quick_links` n'en garde qu'une par nom » est faux : la fonction garde toutes les tuiles permises ; une personne du bureau qui va sur le terrain (`apps/accounts/models.py:30`) aurait deux tuiles « Dépôt » côte à côte → R4.
4. [INFORMATIONAL] (confidence: 7/10) `specs/017-depot-stocks/plan.md:83` (a8533d4), `apps/notifications/services.py:132` — `notify_stock_taken` est appelée après la validation (`on_commit`), donc hors de toute transaction : un `pg_advisory_xact_lock` y serait relâché à la fin de sa propre instruction et `select_for_update` lèverait `TransactionManagementError` (journalisée par la porte : la notification de prise ne serait jamais créée). Le plan ne dit pas qu'elle ouvre sa transaction → amendement sans question (patron de `notify_chat_message`) : bloc `atomic` propre, verrou et regroupement dedans, envoi vers les appareils à sa validation ; test en vraie transaction.
5. [INFORMATIONAL] (confidence: 8/10) `specs/017-depot-stocks/plan.md:63` (a8533d4), `apps/worksites/models.py:50`, `apps/worksites/states.py:39` — « verrou de la ligne du chantier, puis état relu » : l'état se calcule sur les agrégats de `with_progress` (GROUP BY), et PostgreSQL refuse `FOR UPDATE` avec GROUP BY (erreur 500 à chaque prise de chantier si les deux sont écrits ensemble) → amendement sans question : verrou de la ligne seule (`select_for_update(of=("self",))` parmi les chantiers visibles), puis lecture d'agrégats à part, sous ce verrou (les gestes des chantiers prennent le même, `apps/worksites/services.py:67`).
6. [INFORMATIONAL] (confidence: 7/10) `specs/017-depot-stocks/plan.md:83`, `specs/017-depot-stocks/research.md:37` (a8533d4), `apps/interventions/phrases.py:22` — clé 2 dans l'espace « FILD » : le numéro qui suit celui des couleurs, à deviner par chaque lot ; les phrases ont pris une clé mnémonique → amendement sans question : `LOCK_STOCK_TAKEN = 0x53544F43` (« STOC ») dans les notifications, même espace.
7. [INFORMATIONAL] (confidence: 8/10) `specs/017-depot-stocks/plan.md:99` et `:152` (a8533d4) — `notifications.0006_stock` : F6 prévoit aussi le numéro suivant de `main` pour ses types ; l'en-tête de `base.html` est à F8 → R8.
8. [INFORMATIONAL] (confidence: 8/10) `specs/017-depot-stocks/spec.md:21` et `:204`, `docs/project/decisions.md:355` (a8533d4), contre `specs/017-depot-stocks/spec.md:205` — D-290 et FR-027 disent que le terrain ne voit pas les mouvements des autres ; FR-028 montre à l'équipe d'un chantier les prises de ce chantier (quantité, personne, jour) → amendement sans question : D-290 vaut pour les pages du dépôt ; l'encadré d'un chantier montre à qui peut ouvrir ce chantier les prises qui lui sont rattachées (FR-028, sans prix).
9. [INFORMATIONAL] (confidence: 8/10) `docs/security/threat-model.md:88`, `specs/017-depot-stocks/research.md:25` (a8533d4), `apps/interventions/fieldwork.py:439` — TM-069 écrit « annulation par son auteur le jour même seulement » ; le retrait d'une ligne sur l'écran « Matériel » suit les règles de la V1, sans limite de jour, et l'auditeur annule alors la prise → amendement sans question : texte de TM-069 et de R4 (« Annuler » des prises du jour : le jour même ; retrait sur l'écran « Matériel » : règles de la V1, le matériel revient au dépôt).

Échecs réalistes (un par chemin nouveau) : prise → double appui, erreur 500 puis prise refaite (R2) ; prise de chantier → `FOR UPDATE` avec GROUP BY (constat 5) ; modification d'article → refus pendant une prise (R3) ; inventaire → prise pendant le comptage, refus attendu (research.md R2) ; notification de prise → appel hors transaction (constat 4) ; annulation → intervention retirée à la personne, page 404 (constat 2.4) ; tuile → deux « Dépôt » (R4).

Dispositions : 1 accepté (R2, D3, A) ; 2 accepté (R3, D4, A) ; 3 accepté (R4, D5, A) ; 7 accepté (R8, D9, A) ; 4, 5, 6, 8 et 9 amendements sans question.

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 7/10) `specs/017-depot-stocks/plan.md:124` (a8533d4), `apps/interventions/forms_field.py:201` — `apps/stock/quantities.py` serait une deuxième lecture des quantités à côté de celle de la V1 (virgule, apostrophes, espaces, nombre fini, deux décimales, bornes) : deux façons, et une prise lue autrement que la ligne de matériel qu'elle écrit → R6.
2. [INFORMATIONAL] (confidence: 8/10) `apps/notifications/push.py:97` à `:99`, `apps/notifications/services.py:117`, `specs/017-depot-stocks/plan.md:83` (a8533d4) — la ligne regroupée des prises recopierait la boucle de `notify_chat_message` (lignes non lues verrouillées, nombre + 1, texte, heure, création des manquantes) ; et l'étiquette de l'appareil n'ajoute le nombre que pour les messages : chaque prise suivante d'une ligne non lue garderait `fildeau-<id>` et remplacerait l'alerte de l'appareil sans bruit, contre « un envoi par prise » → R5.
3. [INFORMATIONAL] (confidence: 7/10) `specs/017-depot-stocks/plan.md:72` (a8533d4) — l'annulation d'une prise de chantier ou sans rien verrouille l'article et la prise : le verrou de l'article suffit (toute annulation d'une prise de cet article le prend), « pas encore annulée » se relit sous lui, la contrainte unique de `cancels` reste le dernier rempart → amendement sans question.
4. [INFORMATIONAL] (confidence: 7/10) `specs/017-depot-stocks/contracts/routes.md:23` (a8533d4), `apps/interventions/fieldwork.py:165` et `:441` — annuler la prise d'une intervention qui ne lui est plus affectée : `remove_material` lève `Http404` (`_lock`) et la personne verrait une page 404 sur sa propre prise → amendement sans question : la vue répond par un message (« Cette intervention ne vous est plus affectée »), et par les messages de la V1 pour `FieldLockedError` et `CoveredLineError` ; 404 seulement pour la prise d'une autre personne.
5. [INFORMATIONAL] (confidence: 6/10) `specs/017-depot-stocks/data-model.md:60` (a8533d4), `apps/notifications/models.py:467` — « créée à la première lecture » sans dire comment → amendement sans question : `StockSettings.load()` sur le patron de `NotificationSettings.load` (`get_or_create(pk=1)`, contrainte d'une seule ligne).
6. [INFORMATIONAL] (confidence: 7/10) `specs/017-depot-stocks/plan.md:78` et `:84`, `specs/017-depot-stocks/research.md:37` (a8533d4) — un inventaire d'un article archivé (stock remis à 0 avant de le ranger) enverrait « À racheter » pour un article qu'on ne rachète plus → R7.
7. [INFORMATIONAL] (confidence: 6/10) `specs/017-depot-stocks/plan.md:83` (a8533d4), `apps/notifications/services.py:92` — `notify` tronque le texte à 200 caractères ; `notify_stock_taken` compose le sien (nom de 120 caractères, quantité, unité, personne) → amendement sans question : même troncature (`MAX_TEXT`).
8. [INFORMATIONAL] (confidence: 9/10) `specs/017-depot-stocks/quickstart.md:28` (a8533d4) — « redirection de `/depot/` vers rien d'autre » ne dit rien de vérifiable → amendement sans question : 403 pour chacune des quatre adresses ; la tuile et le menu « Dépôt » du technicien mènent à `/depot/pris/`.

Dispositions : 1 accepté (R6, D7, A) ; 2 accepté (R5, D6, A) ; 6 accepté (R7, D8, A) ; 3, 4, 5, 7 et 8 amendements sans question.

### 3. Tests

Cadre : pytest + pytest-django (PostgreSQL éphémère), Playwright pour les E2E (`tests/e2e/`), contrôle des migrations (`tests/test_migration_safety.py`), frontières (`tests/test_boundaries.py`), inventaire des routes (`tests/test_access_inventory.py`), contrôles « pas de prix » (`tests/pages.py`).

```
CODE PATHS                                                         USER FLOWS
[+] stock.services.take                                            [+] Prendre (téléphone)
  ├── [GAP] intervention : ligne par add_material, stock baissé      ├── [GAP] [→E2E] depuis la fiche, quatre gestes, 390 et 320 px
  ├── [GAP] REPLAYED honoré, aucun mouvement de plus (R2)            ├── [GAP] double appui : une prise, aucune erreur (R2)
  ├── [GAP] chantier : verrou sans agrégat, état relu à part         ├── [GAP] retour arrière, autre article : « déjà servi »
  ├── [GAP] rien : prise sans cible                                  ├── [GAP] intervention fermée ou retirée entre-temps : refus
  ├── [GAP] jeton relu sous le verrou de l'article                   └── [GAP] numéro forgé : refusé, rien d'écrit
  ├── [GAP] IntegrityError du jeton → réponse de renvoi            [+] Gérer (bureau)
  ├── [GAP] article archivé ou unité changée : refus (R3)            ├── [GAP] [→E2E] article, entrée, inventaire, archivage
  ├── [GAP] stock négatif permis, bornes ±9 999 999,99               ├── [GAP] inventaire pendant une prise : refusé, nouveau stock
  └── [GAP] alerte : seuil passé, sans seuil, archivé (R7)           ├── [GAP] modification pendant une prise : acceptée (R3)
[+] stock.services.cancel                                            ├── [GAP] famille non vide : refus
  ├── [GAP] chantier ou rien : verrou de l'article seul              └── [GAP] technicien : 403 pour chaque adresse et méthode
  ├── [GAP] intervention : remove_material puis auditeur           [+] Être prévenu (Direction)
  ├── [GAP] refus de la V1 en message, 404 de _lock attrapé          ├── [GAP] [→E2E] « Prise au dépôt », puis « 2 prises »
  └── [GAP] deux annulations simultanées : une seule                 ├── [GAP] auteur Direction : aucune ligne de prise, alerte reçue
[+] interventions.extensions                                         ├── [GAP] réglage coupé : alerte seule
  ├── [GAP] field_actions : intervention ouverte seulement           └── [GAP] une alerte de l'appareil par prise (R5)
  ├── [GAP] material_removed : auditeur qui lève → rien retiré     [+] Chantier
  └── [GAP] use() remplace les deux registres                        ├── [GAP] [→E2E] encadré, « J'ai pris » pour l'équipe
[+] worksites.extensions.sheet_boxes                                 └── [GAP] « Voir les prises » au bureau
  └── [GAP] onglet « Étapes » seulement, lectures fixes            [+] Accès rapide
[+] notifications                                                    ├── [GAP] technicien : tuile vers /depot/pris/
  ├── [GAP] notify_stock_taken : transaction propre, verrou STOC     └── [GAP] bureau qui va sur le terrain : une tuile (R4)
  ├── [GAP] _regroup commun aux messages et aux prises (R5)
  ├── [GAP] GROUPED : étiquette fildeau-<id>-<nombre>
  ├── [GAP] texte tronqué à 200, appareil : libellé seul
  └── [GAP] liens : « Mouvements », fiche de l'article (bureau)
[+] parse_quantity (R6)
  └── [GAP] « 1,5 », « 1.5 », « 1'000 », trois décimales, bornes, signe par formulaire
[+] Concurrence et simulation
  ├── [GAP] dix prises simultanées (SC-001)
  ├── [GAP] prise et inventaire croisés, prise et retrait croisés
  └── [GAP] 500 opérations : stock = somme ; prise d'intervention non annulée ⇔ ligne non retirée
```

1. [CRITICAL] (risque de régression) (confidence: 9/10) `apps/interventions/fieldwork.py:439`, `apps/interventions/templates/interventions/field/detail.html:76`, `apps/worksites/views.py:117`, `apps/core/sections.py:184`, `apps/notifications/push.py:97`, `apps/interventions/forms_field.py:201` — le lot change le retrait d'une ligne de matériel (auditeurs dans sa transaction), le menu de la fiche du terrain, la fiche d'un chantier, l'accès rapide, l'étiquette de l'appareil et la lecture des quantités de la V1 ; règle de non-régression : contrat écrit, assertions existantes gardées → R9.

Exigences de test ajoutées par la revue : double appui en vraies transactions pour les trois cibles, retour arrière avec un autre article (R2) ; unité changée pour la prise, l'entrée et l'inventaire, modification acceptée pendant une prise, inventaire refusé après un mouvement (R3) ; une seule tuile pour une personne du bureau qui va sur le terrain (R4) ; une alerte de l'appareil par prise, étiquettes des messages inchangées (R5) ; `parse_quantity` et messages de la V1 inchangés (R6) ; inventaire d'un article archivé sans alerte (R7) ; notification de prise créée dans sa propre transaction (`transactional_db`, constat 1.4) ; prise de chantier en vraie transaction (constat 1.5) ; annulation par la vue : messages, 404 seulement pour la prise d'une autre personne (constat 2.4) ; simulation : prise d'intervention non annulée ⇔ ligne non retirée, sans correction du bureau ; fiche du terrain à 16 lectures au plus avec l'action inscrite ; fiche d'un chantier à lectures fixes (constats 4.1 et 4.2).

Tests à réécrire : `tests/interventions/test_home_phone.py:139` (tuiles par rôle, étendues à « Dépôt ») ; aucun test retiré. Plan de tests : écrit hors du dépôt (espace de travail GStack local), repris ici et dans `tasks.md`.

Dispositions : 1 accepté (R9, D10, A).

### 4. Performance

1. [INFORMATIONAL] (confidence: 7/10) `apps/worksites/views.py:124`, `tests/worksites/test_provider.py:39`, `specs/017-depot-stocks/plan.md:93` (a8533d4) — la fiche d'un chantier se calcule pour chaque onglet ; l'encadré ajoute deux lectures (dix dernières prises, total) ; aucun test ne borne les lectures de la fiche → amendement : encadrés appelés pour l'onglet « Étapes » seulement ; test de lectures fixes avec 0 et 30 prises.
2. [INFORMATIONAL] (confidence: 7/10) `tests/interventions/test_field_screens.py:41`, `specs/017-depot-stocks/plan.md:56` (a8533d4) — l'action du terrain se décide sur l'intervention déjà lue et sur le compte (`is_field_open`, `is_field_worker`) : aucune lecture de plus ; exigence de test : la limite de 16 lectures reste, action inscrite.
3. [INFORMATIONAL] (confidence: 6/10) `specs/017-depot-stocks/plan.md:89` (a8533d4) — quatre nombres de filtres sur la liste : une seule lecture (`aggregate` avec `Count(filter=…)`) → amendement.
4. [INFORMATIONAL] (confidence: 6/10) `specs/017-depot-stocks/research.md:43` (a8533d4) — recherche `icontains` sur le nom, la famille et l'emplacement : au plus 1 000 lignes parcourues, 21 lues ; aucun index de plus ; sans objet.

Dispositions : 1 et 3 amendements ; 2 exigence de test ; 4 sans objet.

### Outside voice

Codex absent (`CODEX_MODE: not_installed`) : relecteur natif lancé en arrière-plan (sous-agent Plan, invite de revue en cinq questions sur le corps amendé du plan et les décisions R1 à R9) avec une minuterie de cinq minutes. La minuterie a sonné la première : aucun rapport complet en cinq minutes. Le relecteur a été arrêté (arrêt confirmé), sans crédit pour un résultat tardif ; rien de son travail partiel n'est repris. Résultat consigné (`codex-plan-review` : status unavailable, source none, outside_status unavailable, raison « no complete report within five minutes »).

Outside voice unavailable: no complete report within five minutes. Fix: install the codex CLI for an outside provider, or rerun the native fallback on the plan body alone with fewer code pointers. Continuing to planning decisions and Approval readiness. (OUTSIDE_VOICE_UNAVAILABLE)

**Cross-model tension** : sans objet (aucun relecteur n'a rendu de rapport complet). Couverture extérieure manquante, signalée dans le rapport.

### Amendements de la revue (appliqués au plan, à la spec, à la recherche, au modèle, aux contrats, au guide, aux décisions et aux menaces)

- R1 : arrangement d'origine gardé, sans `apps/stock/quantities.py` (structure du plan).
- R2 : renvoi décidé sous les verrous, `REPLAYED` honoré, contrainte unique du jeton attrapée hors d'un point de sauvegarde (plan, recherche R2, contrats, guide étape 2, FR-013, D-296, TM-067).
- R3 : `version` des seules modifications ; dernier mouvement et unité pour l'inventaire ; unité vue pour la prise et l'entrée (plan, recherche R2, modèle, contrats, guide étape 6, FR-006, FR-019, cas limites, D-297, TM-067).
- R4 : champ `unless` de `Quick` (plan, contrats).
- R5 : `GROUPED` et `_regroup` (plan, recherche R6, modèle, contrats).
- R6 : `parse_quantity` dans `apps/interventions/forms_field.py` (plan, recherche R8).
- R7 : aucune alerte pour un article archivé (plan, recherche R6, modèle, contrats, FR-024, cas limite, D-291).
- R8 : numéro libre suivant de `main` au moment de la PR, migration régénérée par le lot qui fusionne en second (plan, recherche R10, « Rollout »).
- R9 : contrat de non-régression (registre, tâche T8).
- Sans question : transaction propre de `notify_stock_taken` (Architecture n°4) ; verrou du chantier `select_for_update(of=("self",))` sans `with_progress`, état lu par une lecture d'agrégats à part (n°5) ; clé « STOC » (n°6) ; D-290 et FR-027 précisés par FR-028 (n°8) ; TM-069 et recherche R4 : « Annuler » le jour même, retrait sur l'écran « Matériel » sans limite de jour (n°9) ; annulation sous le seul verrou de l'article (Qualité n°3) ; messages de la vue d'annulation (n°4) ; `StockSettings.load()` (n°5) ; texte tronqué à `MAX_TEXT` (n°7) ; guide, étape 8 (n°8) ; encadrés sur l'onglet « Étapes » et lectures fixes (Performance n°1) ; 16 lectures de la fiche du terrain gardées (n°2) ; nombres des filtres en une lecture (n°3).

## Decision ledger

Toutes les réponses ci-dessous sont des décisions automatiques autorisées (session autonome : consigne permanente de la session parente de prendre l'option recommandée sans attendre et de l'inscrire en décision) ; elles restent « à valider au premier usage ».

### R1: Arrangement d'origine du module
Finding: Step 0 n°1, INFORMATIONAL, confidence 6/10, `specs/017-depot-stocks/plan.md:121` à `:132` (a8533d4), revue principale
Plan baseline: proposition d'origine — douze modules dans `apps/stock` : écritures (`services.py`), lectures (`queries.py`), inscriptions (`hooks.py`), porte des notifications (`notify.py`), vues du bureau et du terrain, `quantities.py`
Runtime evidence: aucun code encore ; patrons existants : `apps/maintenance/services.py`, `apps/maintenance/notify.py`, `apps/maintenance/boxes.py`, `apps/intake/notify.py`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 structure | douze modules (pending) | arrangement d'origine, sans `quantities.py` | `queries.py` dans les vues, `hooks.py` dans `apps.py` |
Question D2:
D2 — Structure de l'application du dépôt. Project: Fildeau, lot F9. ELI10 : on peut ranger le code du dépôt dans plus ou moins de tiroirs ; moins de tiroirs, c'est moins de fichiers, mais les lectures et les écritures se mélangent et le démarrage de l'application en fait trop. Stakes : une prise écrite à deux endroits, ou une inscription oubliée. Recommendation: A because chaque module garde un seul rôle, comme dans `apps/maintenance`, et la revue retire déjà le seul module en trop (`quantities.py`, R6). Note: options differ in kind, not coverage — no completeness score.
Header: Structure
Options:
A) Original arrangement (recommended)
`services.py`, `queries.py`, `hooks.py`, `notify.py`, `views.py`, `views_field.py` ; effort CC ~5 min.
B) Smaller arrangement
`queries.py` fondu dans les vues et `hooks.py` dans `apps.py` : deux modules de moins, lectures et écritures mêlées.
State: approved
Actual answer: A) Original arrangement — décision automatique autorisée (19.12.2026)
Accepted scope: structure du plan (« Source Code ») ; `apps/stock/quantities.py` retiré au profit de `parse_quantity` (R6)
History: none

### R2: Renvoi décidé sous les verrous
Finding: Architecture n°1, CRITICAL, confidence 8/10, `specs/017-depot-stocks/plan.md:61` et `:63` (a8533d4), `apps/interventions/fieldwork.py:427`, revue principale
Plan baseline: proposition d'origine — étape 1 : jeton cherché sans verrou, avant la transaction ; étape 3 : `add_material` appelé sans traiter `REPLAYED`
Runtime evidence: `apps/interventions/fieldwork.py:170` à `:176` (`_replayed`), `:427` et `:428` (`if replayed: return REPLAYED`), `:133` (`REPLAYED`) ; `config/settings.py:152` (`ATOMIC_REQUESTS`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R2 renvoi | lecture avant les verrous (pending) | décidé sous les verrous, contrainte unique attrapée | verrou consultatif du jeton pris en premier |
Question D3:
D3 — Où se décide un formulaire envoyé deux fois ? Project: Fildeau, lot F9. ELI10 : sur un téléphone lent, on touche deux fois « Enregistrer » ; les deux envois arrivent ensemble, tous deux voient « pas encore enregistré », puis le second tombe sur une page d'erreur. Le technicien croit que rien n'est passé et recommence. Stakes : stock baissé deux fois et deux lignes de matériel pour un seul prélèvement. Recommendation: A because la décision se prend là où les deux envois s'attendent déjà (verrou de l'intervention, du chantier ou de l'article), et la contrainte unique tranche le seul cas sans verrou commun. Completeness: A 10/10, B 8/10.
Header: Renvoi
Options:
A) Décidé sous les verrous (recommended)
`REPLAYED` d'`add_material` honoré (aucun mouvement) ; jeton relu sous le verrou de l'article sur chaque chemin ; `IntegrityError` de la contrainte unique du jeton attrapée hors d'un point de sauvegarde ; réponse de renvoi : même personne, même article et même cible → réponse normale, sinon « Ce formulaire a déjà servi », rien d'enregistré ; étape sans verrou retirée ; effort CC ~15 min.
B) Verrou consultatif du jeton
`pg_advisory_xact_lock` sur une empreinte du jeton, pris avant tout autre : un verrou de plus dans l'ordre, collisions d'empreinte possibles, `REPLAYED` toujours à traiter.
State: approved
Actual answer: A) Décidé sous les verrous — décision automatique autorisée (19.12.2026)
Accepted scope: étapes 1 à 5 de « Prise » ; tests : envois identiques simultanés en vraies transactions pour une intervention, un chantier et rien (un mouvement, une ligne, stock baissé une fois, aucune erreur 500) ; retour arrière avec le même jeton et un autre article (refus, rien d'enregistré)
History: none

### R3: Chaque écran garde ce qui le concerne
Finding: Architecture n°2, INFORMATIONAL, confidence 8/10, `specs/017-depot-stocks/data-model.md:25`, `specs/017-depot-stocks/plan.md:78` et `:79`, `docs/project/decisions.md:362` (a8533d4), revue principale
Plan baseline: proposition d'origine — une seule `version`, +1 à chaque mouvement et à chaque modification, portée par l'inventaire et la modification ; la prise ne garde pas l'unité
Runtime evidence: `apps/interventions/models.py:674` (unité de la ligne de matériel : texte libre de 20 caractères, recopiée de l'article à la prise)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R3 gardes | une version pour tout (pending) | version des modifications ; dernier mouvement et unité pour l'inventaire ; unité pour la prise et l'entrée | version unique d'origine | la prise porte aussi la version |
Question D4:
D4 — Qu'est-ce qui rend périmé un écran du dépôt ? Project: Fildeau, lot F9. ELI10 : avec un seul compteur pour tout, chaque prise du matin ferait refuser au bureau la correction d'un nom ; et une prise envoyée juste après un changement d'unité noterait « 2 » en boîtes au lieu de pièces. Stakes : un bureau bloqué sans raison, ou un stock faux dans une autre unité. Recommendation: A because chaque écran garde exactement ce qu'il risque d'écraser, sans jamais refuser une prise faite en même temps qu'une autre (SC-001). Completeness: A 10/10, B 6/10, C 5/10.
Header: Gardes
Options:
A) Une garde par écran (recommended)
`version` +1 seulement à une modification, un archivage ou une réactivation ; l'inventaire porte le dernier mouvement vu et l'unité ; la prise et l'entrée portent l'unité vue (« L'unité de l'article a changé : vérifiez la quantité. ») ; effort CC ~15 min.
B) Version unique
Plan d'origine : modifications refusées à chaque prise, unité non gardée.
C) La prise porte aussi la version
Deux prises simultanées : la seconde serait refusée, contre SC-001.
State: approved
Actual answer: A) Une garde par écran — décision automatique autorisée (19.12.2026)
Accepted scope: modèle (`version`), contrats (champs cachés), FR-006, FR-019, cas limites, D-297, TM-067 ; tests : modification acceptée pendant une prise, inventaire refusé après un mouvement ou un changement d'unité, prise et entrée refusées après un changement d'unité
History: none

### R4: Une seule tuile « Dépôt »
Finding: Architecture n°3, INFORMATIONAL, confidence 9/10, `specs/017-depot-stocks/plan.md:57`, `specs/017-depot-stocks/contracts/routes.md:34` (a8533d4), `apps/core/sections.py:184` à `:186`, revue principale
Plan baseline: proposition d'origine — deux tuiles du même nom, en comptant sur un tri par nom qui n'existe pas
Runtime evidence: `apps/core/sections.py:184` à `:186` (toutes les tuiles permises), `apps/accounts/models.py:30` (compte du bureau qui va sur le terrain), `tests/interventions/test_home_phone.py:138` à `:147`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 tuiles | deux tuiles « Dépôt » (pending) | champ `unless` de `Quick` | tri par nom dans `quick_links` |
Question D5:
D5 — Quelle tuile voit une personne du bureau qui va aussi sur le terrain ? Project: Fildeau, lot F9. ELI10 : l'accueil du téléphone montre les raccourcis permis ; cette personne a droit au raccourci « Dépôt » du bureau et à celui du terrain, et les verrait côte à côte. Stakes : deux boutons identiques qui mènent à deux pages différentes. Recommendation: A because la règle est écrite sur la tuile elle-même, comme les branches du menu, et ne touche aucune autre tuile. Completeness: A 10/10, B 8/10.
Header: Tuiles
Options:
A) Champ `unless` (recommended)
`Quick("stock:take", "Dépôt", "i-box", "field", unless="office")` ; `quick_links` saute une tuile quand `user.allows(unless)` ; effort CC ~5 min.
B) Tri par nom
`quick_links` garde la première tuile de chaque nom : règle implicite pour toutes les tuiles.
State: approved
Actual answer: A) Champ `unless` — décision automatique autorisée (19.12.2026)
Accepted scope: `Quick.unless` (facultatif, sans effet sur les tuiles existantes) ; tests : dictionnaire attendu de `tests/interventions/test_home_phone.py` étendu (technicien + « Dépôt » vers `stock:take`, bureau et direction + « Dépôt » vers `stock:index`), nouveau test d'une personne du bureau qui va sur le terrain (une seule tuile, vers `stock:index`)
History: none

### R5: Types regroupés et assistant commun
Finding: Qualité n°2, INFORMATIONAL, confidence 8/10, `apps/notifications/push.py:97` à `:99`, `apps/notifications/services.py:117`, `specs/017-depot-stocks/plan.md:83` (a8533d4), revue principale
Plan baseline: proposition d'origine — boucle de `notify_chat_message` recopiée pour les prises ; étiquette de l'appareil sans le nombre pour `stock_taken`
Runtime evidence: `apps/notifications/push.py:97` à `:99` (nombre ajouté pour les seuls messages), `apps/notifications/services.py:117` à `:160` (`notify_chat_message`), `tests/notifications/test_chat.py:86` (`fildeau-{line.pk}-{count}`), `tests/notifications/test_push.py:83`
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R5 regroupement | boucle recopiée, étiquette sans nombre (pending) | `GROUPED` et `_regroup` | `GROUPED` seul, boucle recopiée | rien |
Question D6:
D6 — Comment regrouper les prises sans perdre une alerte ? Project: Fildeau, lot F9. ELI10 : les prises non lues se rangent sur une seule ligne de la cloche, comme les messages d'un groupe ; mais l'appareil remplace sans bruit une alerte qui porte la même étiquette, donc la deuxième prise passerait inaperçue. Stakes : la Direction n'est pas prévenue d'une prise sur deux (FR-022). Recommendation: A because une seule règle dit quels types sont regroupés et une seule fonction tient la ligne regroupée, pour les messages comme pour les prises. Completeness: A 10/10, B 9/10, C 5/10.
Header: Regroupement
Options:
A) `GROUPED` et `_regroup` (recommended)
`GROUPED = {Kind.CHAT_MESSAGE, Kind.STOCK_TAKEN}` dans `apps/notifications/models.py`, lu par `push.payload_for` (étiquette `fildeau-<id>-<nombre>`) ; assistant privé `_regroup` dans `apps/notifications/services.py`, utilisé par `notify_chat_message` et `notify_stock_taken` ; effort CC ~15 min.
B) `GROUPED` seul
Étiquette juste, boucle des lignes regroupées recopiée.
C) Rien
Plan d'origine : alertes remplacées sans bruit.
State: approved
Actual answer: A) `GROUPED` et `_regroup` — décision automatique autorisée (19.12.2026)
Accepted scope: tests des messages inchangés (R9) ; nouveaux tests : une alerte de l'appareil par prise, ligne « N prises au dépôt » sous le verrou « STOC », deux prises simultanées d'articles différents
History: none

### R6: Une seule lecture des quantités
Finding: Qualité n°1, INFORMATIONAL, confidence 7/10, `specs/017-depot-stocks/plan.md:124` (a8533d4), `apps/interventions/forms_field.py:201`, revue principale
Plan baseline: proposition d'origine — `apps/stock/quantities.py`, deuxième lecteur à côté de celui de la V1
Runtime evidence: `apps/interventions/forms_field.py:201` à `:214` (`clean_quantity`), `apps/interventions/fieldwork.py:404` à `:419` (`_check_material`)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R6 lecture | deux lecteurs (pending) | `parse_quantity` extrait de la V1 | `apps/stock/quantities.py` | sous-classe de `MaterialFields` |
Question D7:
D7 — Qui lit une quantité tapée au téléphone ? Project: Fildeau, lot F9. ELI10 : la V1 sait déjà lire « 1,5 », « 1'000 » ou « 2 » ; un deuxième lecteur pour le dépôt pourrait lire autrement la même quantité que la ligne de matériel qu'il écrit. Stakes : une prise acceptée au dépôt et une ligne de matériel qui diffère. Recommendation: A because une seule fonction pure, testée par la V1 et par le dépôt, chacun gardant sa règle de signe. Completeness: A 10/10, B 7/10, C 8/10.
Header: Quantités
Options:
A) `parse_quantity` (recommended)
Fonction pure `parse_quantity(text, *, allow_zero=False) -> Decimal` dans `apps/interventions/forms_field.py` : lecture, nombre fini, signe, borne `MAX_QUANTITY`, deux décimales, dans l'ordre et avec les messages de la V1 ; `allow_zero=True` pour l'inventaire, le stock de départ et le seuil (« La quantité doit être 0 ou plus ») ; utilisée par `MaterialFields` et par les formulaires du dépôt ; effort CC ~10 min.
B) `apps/stock/quantities.py`
Plan d'origine : deux lecteurs.
C) Sous-classe de `MaterialFields`
Le formulaire du dépôt hériterait aussi de l'unité et du libellé libres.
State: approved
Actual answer: A) `parse_quantity` — décision automatique autorisée (19.12.2026)
Accepted scope: `parse_quantity` ; messages de la V1 inchangés pour chaque entrée déjà testée du formulaire de matériel ; F6 peut toucher `forms_field.py` : garder les deux côtés à la fusion
History: none

### R7: Pas d'alerte pour un article archivé
Finding: Qualité n°6, INFORMATIONAL, confidence 7/10, `specs/017-depot-stocks/plan.md:78` et `:84`, `specs/017-depot-stocks/research.md:37` (a8533d4), revue principale
Plan baseline: proposition d'origine — alerte « À racheter » calculée sans regarder l'archivage
Runtime evidence: aucun code encore ; `specs/017-depot-stocks/spec.md:140` (un article archivé reste ouvert au bureau, inventaire compris)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R7 archivé | alerte possible (pending) | jamais d'alerte pour un archivé | alerte quand même |
Question D8:
D8 — Faut-il prévenir « À racheter » pour un article qu'on ne rachète plus ? Project: Fildeau, lot F9. ELI10 : avant de ranger un article, le bureau compte le reste et met le stock à 0 ; le seuil franchi enverrait « À racheter » pour un article retiré. Stakes : une fausse alerte à la Direction, qui finit par ignorer les vraies. Recommendation: A because archiver veut dire « on ne le rachète plus ». Completeness: A 10/10, B 7/10.
Header: Archivé
Options:
A) Jamais pour un archivé (recommended)
Aucun `stock_low` pour un article archivé (l'inventaire est le seul geste qui peut encore le faire passer sous le seuil) ; effort CC ~2 min.
B) Alerte quand même
Fausse alerte possible après l'inventaire de rangement.
State: approved
Actual answer: A) Jamais pour un archivé — décision automatique autorisée (19.12.2026)
Accepted scope: FR-024, cas limite, D-291, contrats ; test : inventaire d'un article archivé à 0, aucune notification
History: none

### R8: F9 livrée seule
Finding: Architecture n°7, INFORMATIONAL, confidence 8/10, `specs/017-depot-stocks/plan.md:99` et `:152` (a8533d4), revue principale
Plan baseline: proposition d'origine — `notifications.0006_stock` fixé ; F14 « armée »
Runtime evidence: `apps/notifications/migrations/0005_maintenance.py` (dans `main`, `db08285`) ; branche `f6-heures` (non fusionnée) : types de notification prévus au numéro libre suivant ; F8 (non fusionnée) : en-tête de `base.html`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R8 séquence | numéro fixé (pending) | F9 seule, le second régénère | attendre F6 |
Question D9:
D9 — Dans quel ordre livrer F9 et F6, qui ajoutent tous deux des types de notification ? Project: Fildeau, lot F9. ELI10 : deux lots écrivent chacun « la migration suivante » des notifications ; celui qui arrive second se retrouverait avec un numéro déjà pris et une liste des types qui oublie ceux de l'autre. Stakes : une CI rouge, ou une contrainte qui refuse les types de l'autre lot. Recommendation: A because aucun lot n'attend l'autre et la règle est déjà celle de F5 et de F14 (numéro libre suivant, migration régénérée sur le modèle fusionné). Note: options differ in kind (sequencing), not coverage — no completeness score.
Header: Séquence
Options:
A) F9 livrée seule (recommended)
Numéro libre suivant de `main` au moment de la PR ; le lot qui fusionne en second régénère sa migration par `makemigrations` (jamais de renommage à la main) ; contrainte avec les types de F5, F14, F6 et F9 ; une ligne de menu par branche dans `base.html`, fusion de `main` dès que F8 y est ; effort CC ~10 min au moment de la PR.
B) Attendre F6
F9 bloquée jusqu'à la fusion de F6.
State: approved
Actual answer: A) F9 livrée seule — décision automatique autorisée (19.12.2026)
Accepted scope: « Rollout », recherche R10 ; `manage.py makemigrations --check` après chaque fusion de `main`
History: none

### R9: Contrat de non-régression
Finding: Tests n°1, CRITICAL (risque de régression), confidence 9/10, `apps/interventions/fieldwork.py:439`, `apps/interventions/templates/interventions/field/detail.html:76`, `apps/worksites/views.py:117`, `apps/core/sections.py:184`, `apps/notifications/push.py:97`, `apps/interventions/forms_field.py:201`, revue principale
Plan baseline: retrait d'une ligne de matériel de la V1, menu de la fiche du terrain, fiche d'un chantier, accès rapide, étiquette de l'appareil, lecture des quantités
Runtime evidence: `tests/interventions/test_field_screens.py:41` (`MAX_QUERIES = 16`), `tests/interventions/test_fieldwork_service.py:312` (ajout et retrait de matériel), `tests/interventions/test_home_phone.py:138` à `:147`, `tests/notifications/test_chat.py:86`, `tests/notifications/test_push.py:83`, `tests/worksites/test_views_field.py:44`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R9 non-régression | non dite (pending) | contrat écrit, assertions gardées | tests existants seulement |
Question D10:
D10 — Contrat de non-régression. Project: Fildeau, lot F9. ELI10 : le lot touche des gestes de tous les jours (retirer une ligne de matériel, la fiche du terrain, l'accueil du téléphone, les alertes des messages) ; il faut écrire ce qui ne doit pas bouger et le prouver avec les tests qui existent déjà. Stakes : une ligne de matériel qui ne se retire plus, une fiche du terrain plus lente, une alerte de message perdue. Recommendation: A because les assertions existantes prouvent l'ancien comportement, les nouvelles seulement l'ajout. Completeness: A 10/10, B 7/10.
Header: Non-régression
Options:
A) Contrat écrit (recommended)
(1) retrait d'une ligne sans prise du dépôt : même résultat, mêmes refus (`tests/interventions/test_fieldwork_service.py:312`) ; (2) fiche du terrain : 16 lectures au plus, action du dépôt inscrite (`tests/interventions/test_field_screens.py:41`) ; (3) accueil du téléphone : tuiles existantes inchangées, dictionnaire attendu étendu, jamais remplacé ; (4) étiquettes de l'appareil inchangées (`fildeau-<id>-<nombre>` pour les messages, `fildeau-<id>` pour les autres types) ; (5) lecture des quantités : messages de la V1 inchangés ; (6) fiche d'un chantier : contenus et refus existants inchangés ; effort CC ~15 min.
B) Tests existants
Compter sur la suite actuelle sans contrat écrit.
State: approved
Actual answer: A) Contrat écrit — décision automatique autorisée (19.12.2026)
Accepted scope: les six points ci-dessus, vérifiés par T8 ; aucune assertion existante retirée ni affaiblie
History: none

Approval readiness: PASS — R1 (D2, A), R2 (D3, A), R3 (D4, A), R4 (D5, A), R5 (D6, A), R6 (D7, A), R7 (D8, A), R8 (D9, A), R9 (D10, A) : décisions automatiques autorisées du 19.12.2026. Amendements sans question rattachés à leur contrat : transaction propre, clé « STOC » et `MAX_TEXT` de `notify_stock_taken` (plan, « Notifications » ; contrats), verrou du chantier sans agrégats (plan, « Prise »), annulation sous le verrou de l'article et messages de la vue (plan, « Annulation » ; contrats), `StockSettings.load()` (modèle), D-290 et FR-027 précisés par FR-028 (spec), TM-069 (menaces), guide étape 8, encadrés sur « Étapes », lectures fixes et nombres des filtres en une lecture (plan, « Écrans » et « Performance Goals »)

## Revue : sorties

### NOT in scope
- Prix, valeur du stock et prix d'achat (D-106) : jamais dans F9 ; question au client pour les prix d'achat (spec, « Questions pour le client »).
- Commandes et fournisseurs ([F118], D-106) : hors du lot.
- Plusieurs dépôts ou camionnettes : question au client (spec).
- Codes-barres et lecture par la caméra : aucune exigence ; la recherche par nom suffit pour quelques centaines d'articles.
- Import d'une liste d'articles existante : lot F15.
- Corrections du bureau qui changent le stock d'une prise (D-292) : une prise ne se modifie pas au bureau ; l'inventaire corrige le stock.
- Valorisation du stock : sans prix, rien à valoriser.

### What already exists
Voir Step 0 (tableau « Ce qui existe déjà »). Code commun extrait, chacun avec un comportement réellement commun et des tests gardés (R9) : `parse_quantity` (lecture des quantités de la V1, R6) et `_regroup` (ligne regroupée des messages, R5). Ajouts aux couches du dessous : champ facultatif `unless` de `Quick` (R4), ensemble `GROUPED` (R5), trois points d'extension (action de la fiche du terrain, auditeur du retrait d'une ligne de matériel appelé par `remove_material`, encadré de la fiche d'un chantier), deux types et une cible de notification, colonne `stock_article`.

### Diagrams
```
« J'ai pris au dépôt » (POST /depot/pris/, politique field)
  formulaire : jeton, article, unité vue, quantité, pour (intervention | chantier | rien)
  parse_quantity (V1) ─► erreur du champ si refus
  atomic interne (point de sauvegarde sous ATOMIC_REQUESTS) :
    intervention ─► fieldwork.add_material(intervention, actor, token, quantité, unité, label=nom)
                     ├ verrou de l'intervention parmi les siennes (404 sinon, V1)
                     ├ jeton (FieldSubmission) : REPLAYED ─► réponse de renvoi, rien d'autre
                     ├ intervention fermée ─► refus (V1)
                     └ ligne de matériel + journal
    chantier ─► verrou du chantier parmi les visibles (of=self, sans with_progress)
                état relu par une lecture d'agrégats à part : préparation ou en cours, sinon refus
    verrou de l'article (select_for_update)
      jeton déjà porté par un mouvement ─► réponse de renvoi
      archivé ─► refus ; unité changée ─► « L'unité de l'article a changé : vérifiez la quantité. »
      stock avant/après, stock mis à jour, Movement « Prise » (jeton unique)
  IntegrityError du jeton (deux envois sans verrou commun) ─► réponse de renvoi
  réponse de renvoi : même personne, même article, même cible ─► « C'est noté »
                      sinon ─► « Ce formulaire a déjà servi », rien d'enregistré
  on_commit (après la validation, avant la réponse) :
    notify.taken ─► notifications.stock.notify_stock_taken : atomic propre,
                     pg_advisory_xact_lock(FILD, STOC), _regroup (une ligne non lue par personne),
                     on_commit ─► push.start (étiquette fildeau-<id>-<nombre>)
    notify.low (seuil franchi, article non archivé) ─► notify(Direction, stock_low)

Annulation (POST /depot/pris/<pk>/annuler/)
  prise d'une autre personne ─► 404
  intervention ─► fieldwork.remove_material(...) ─► auditeur du retrait (même transaction) :
                   verrou de l'article, « pas encore annulée », Movement « Annulation »
                   refus de la V1 (404 attrapé, FieldLockedError, CoveredLineError) ─► message
  chantier ou rien ─► verrou de l'article, « pas encore annulée » relu,
                      Movement « Annulation » (contrainte unique de cancels en dernier rempart)

Ordre des verrous : intervention → ligne → article ; chantier → article ; article seul
(entrée, inventaire, modification) ; regroupement des notifications : transaction à part, après.
```
Diagrammes en commentaire dans le code : `apps/stock/services.py` (étapes de la prise, ordre des verrous, réponse de renvoi), `apps/notifications/services.py` (`_regroup`).

### Failure modes
| Chemin | Échec réaliste | Test | Traitement | Visible |
|---|---|---|---|---|
| Prise | double appui sur un téléphone lent | `tests/stock/test_concurrency.py` | renvoi sous les verrous, contrainte unique attrapée (R2) | une prise, « C'est noté » |
| Prise | retour arrière, même formulaire pour un autre article | `tests/stock/test_take.py` | jeton relu sous le verrou (R2) | « Ce formulaire a déjà servi » |
| Prise | dix prises simultanées du même article | `tests/stock/test_concurrency.py` | verrou de l'article, stock recalculé sous le verrou | toutes comptent (SC-001) |
| Prise | unité changée par le bureau pendant la saisie | `tests/stock/test_take.py` | unité vue comparée sous le verrou (R3) | message, rien d'enregistré |
| Prise | article archivé pendant la saisie | `tests/stock/test_take.py` | relu sous le verrou | message, rien d'enregistré |
| Prise | chantier annulé ou terminé pendant la saisie | `tests/stock/test_take.py` | état relu sous le verrou du chantier, sans GROUP BY | message |
| Prise | intervention fermée ou retirée pendant la saisie | `tests/stock/test_take.py` | `add_material` (V1) | message ou 404 de la V1 |
| Prise | stock qui passe sous zéro | `tests/stock/test_take.py` | jamais bloquant | « Stock négatif » au bureau et à la Direction |
| Notification | aucune Direction active, appareil injoignable | `tests/notifications/test_stock.py` | prise gardée, erreur journalisée sans données | notification manquante seulement |
| Notification | deux prises simultanées d'articles différents | `tests/notifications/test_stock.py` | verrou « STOC », index unique partiel (R5) | « 2 prises au dépôt », deux alertes |
| Notification | inventaire d'un article archivé | `tests/stock/test_inventory.py` | aucune alerte (R7) | sans objet |
| Annulation | prise d'une autre personne | `tests/stock/test_rights.py` | 404 | page introuvable |
| Annulation | intervention plus affectée, fermée, ou ligne d'un passage signé | `tests/stock/test_cancel.py` | refus de la V1 attrapés | message |
| Annulation | deux annulations simultanées | `tests/stock/test_concurrency.py` | relu sous le verrou de l'article, contrainte unique de `cancels` | une seule annulation |
| Inventaire | mouvement pendant la saisie | `tests/stock/test_inventory.py` | dernier mouvement comparé (R3) | « Le stock a changé pendant votre saisie » |
| Modification | autre modification pendant la saisie | `tests/stock/test_articles.py` | `version` (R3) | message, rien d'écrasé |
| Droits | technicien sur une page du bureau | `tests/stock/test_rights.py` | 403 | page de refus |
| Droits | prix | `tests/stock/test_rights.py` (`tests.pages.assert_absent`) | aucun champ de prix | sans objet |
| Écrans | mot long à 320 px | `tests/e2e/test_stock.py` | retour à la ligne | aucun défilement de côté |
| Retour arrière | image d'avant F9 avec des notifications du dépôt | `tests/notifications/test_unknown_kind.py` | lecteur tolérant (D-270, `UNKNOWN_KIND`) | ligne générique |

Critical gaps: 0.

### Worktree parallelization strategy
Sequential implementation, no parallelization opportunity : un module principal (`apps/stock`) dont dépendent les petits changements d'`interventions`, de `worksites`, de `notifications` et du socle, dans une seule session de lot.

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports par défaut (fonctionnalité ~30x, tests ~50x, architecture ~5x).

- [ ] **T1 (P1, human: ~3h / CC: ~15min)** — stock (prise) — renvoi décidé sous les verrous, contrainte unique du jeton attrapée, tests de concurrence en vraies transactions
  - Surfaced by: Architecture n°1 (R2)
  - Files: `apps/stock/services.py`, `apps/stock/views_field.py`, `tests/stock/test_take.py`, `tests/stock/test_concurrency.py`
  - Verify: `pytest tests/stock/test_take.py tests/stock/test_concurrency.py -q`
- [ ] **T2 (P1, human: ~3h / CC: ~15min)** — stock (gardes) — `version` des modifications, dernier mouvement et unité pour l'inventaire, unité pour la prise et l'entrée ; `StockSettings.load()`
  - Surfaced by: Architecture n°2 (R3), Qualité n°5
  - Files: `apps/stock/models.py`, `apps/stock/forms.py`, `apps/stock/services.py`, `tests/stock/test_articles.py`, `tests/stock/test_inventory.py`, `tests/stock/test_take.py`
  - Verify: `pytest tests/stock -q`
- [ ] **T3 (P2, human: ~1h / CC: ~5min)** — socle (accès rapide) — `Quick.unless`, une seule tuile « Dépôt »
  - Surfaced by: Architecture n°3 (R4)
  - Files: `apps/core/sections.py`, `tests/interventions/test_home_phone.py`
  - Verify: `pytest tests/interventions/test_home_phone.py tests/core -q`
- [ ] **T4 (P1, human: ~3h / CC: ~15min)** — notifications — `GROUPED`, `_regroup`, transaction propre, verrou « STOC », `MAX_TEXT`, aucune alerte pour un article archivé
  - Surfaced by: Qualité n°2 (R5), n°6 (R7) et n°7 ; Architecture n°4 et n°6
  - Files: `apps/notifications/models.py`, `apps/notifications/services.py`, `apps/notifications/push.py`, `apps/notifications/stock.py`, `apps/stock/notify.py`, `tests/notifications/test_stock.py`, `tests/notifications/test_chat.py`, `tests/notifications/test_push.py`
  - Verify: `pytest tests/notifications -q`
- [ ] **T5 (P2, human: ~1h / CC: ~10min)** — interventions (quantités) — `parse_quantity` extrait de `MaterialFields`
  - Surfaced by: Qualité n°1 (R6)
  - Files: `apps/interventions/forms_field.py`, `apps/stock/forms.py`, `tests/interventions/`, `tests/stock/test_forms.py`
  - Verify: `pytest tests/interventions tests/stock/test_forms.py -q`
- [ ] **T6 (P2, human: ~2h / CC: ~10min)** — lectures bornées — verrou du chantier sans agrégats, encadrés sur l'onglet « Étapes », nombres des filtres en une lecture, tests de lectures
  - Surfaced by: Architecture n°5, Performance n°1, n°2 et n°3
  - Files: `apps/stock/services.py`, `apps/stock/queries.py`, `apps/stock/hooks.py`, `apps/worksites/views.py`, `tests/stock/test_performance.py`, `tests/worksites/test_views_office.py`, `tests/worksites/test_views_field.py`, `tests/interventions/test_field_screens.py`
  - Verify: `pytest tests/stock/test_performance.py tests/worksites tests/interventions/test_field_screens.py -q`
- [ ] **T7 (P2, human: ~2h / CC: ~10min)** — stock (annulation) — verrou de l'article seul, messages de la vue, retrait sur l'écran « Matériel » sans limite de jour, invariant de la simulation
  - Surfaced by: Qualité n°3 et n°4, Architecture n°9
  - Files: `apps/stock/services.py`, `apps/stock/views_field.py`, `apps/interventions/fieldwork.py`, `tests/stock/test_cancel.py`, `tests/stock/test_simulation.py`
  - Verify: `pytest tests/stock/test_cancel.py tests/stock/test_simulation.py -q`
- [ ] **T8 (P1, human: ~1h / CC: ~10min)** — non-régression et séquence — contrat R9 ; fusion de `main` et numéro de la migration des notifications juste avant la PR (R8)
  - Surfaced by: Tests n°1 (R9), Architecture n°7 (R8)
  - Files: `tests/interventions/`, `tests/worksites/`, `tests/notifications/`, `tests/core/`, `apps/notifications/migrations/`
  - Verify: `pytest -m "not e2e" -q`, puis `manage.py makemigrations --check`

Constats appliqués aux documents seulement (aucune tâche de code) : Architecture n°8 (D-290, FR-027 et FR-028), Qualité n°8 (guide, étape 8) ; Performance n°4 : sans objet (recherche sur quelques centaines d'articles). _No new tasks from Outside voice (unavailable)._

Ces tâches seront reprises dans `tasks.md` (Spec Kit possède la liste ; ce tableau en donne l'origine).

### Unresolved decisions
Aucune : chaque choix de cette revue a une réponse (décisions automatiques autorisées).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises ; tier-2 dependency-fallback row emitted (F6, F8)
- Architecture Review: 9 issues found
- Code Quality Review: 8 issues found
- Test Review: diagram produced, 44 gaps identified
- Performance Review: 4 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de TODOS.md ; les suites sont dans « NOT in scope », les questions au client dans la spec)
- Failure modes: 0 critical gaps flagged
- Outside voice: codex not installed → native Claude subagent fallback launched with the five-minute timer; no complete report within five minutes, stopped (stop confirmed), no late-result credit; recorded unavailable (reason: no complete report within five minutes); outside coverage unavailable
- Unresolved decisions: 0 in this review
- Parallelization: 1 lanes, 0 parallel / 1 sequential
- Lake Score: 7/7 = answers picking a 10/10 option / answers scored for Completeness

Suppressed findings: none.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback: no complete report within five minutes) | — |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 65 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback launched with the five-minute timer, no complete report before the timer, stopped (stop confirmed), no findings credited; outside coverage unavailable, none claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (65 findings from the four review sections, plus 1 Scope Challenge finding reported separately, all mapped to tasks T1–T8 or applied to the documents, every decision approved by authorized auto-decision) — eng review required

NO UNRESOLVED DECISIONS
