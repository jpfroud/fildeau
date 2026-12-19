# Tasks: Dépôt et stocks

**Input**: Design documents from `specs/017-depot-stocks/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/routes.md, quickstart.md, checklists/

**Tests**: obligatoires (constitution, principe IV) : chaque règle a son test, y compris négatif ; pour la prise, le renvoi, la concurrence, les gardes des écrans, l'annulation, les droits et les notifications, les tests s'écrivent avant le code.

**Organization**: tâches groupées par story ; l'app `stock` se place au-dessus d'`interventions` et de `worksites`, sous `notifications` (point d'appel `apps/stock/notify.py`). Les numéros R1 à R10 renvoient à research.md ; « revue Tn » et « revue Rn » aux tâches et aux décisions de la revue technique (plan.md). En-tête de `base.html` réservé à F8 : une seule ligne de menu par branche, fusion de `main` dès que F8 y est. En parallèle : F6 (fiches du terrain, `forms_field.py`, types de notification), F8 (en-tête) ; conflits de documents : garder les deux côtés.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, sans dépendance)
- **[Story]** : US1 à US6 de la spec

## Phase 1: Setup

- [ ] T001 Relire les points d'appui : `apps/interventions/{fieldwork,models,forms_field,extensions,views_field,access}.py`, gabarit `interventions/field/detail.html`, `apps/worksites/{models,access,states,services,views,boxes}.py`, gabarit `worksites/detail.html`, `apps/core/{policies,sections,audit,middleware,search}.py`, `core/templates/base.html`, `apps/notifications/{models,services,push,apps,maintenance}.py`, `apps/intake/notify.py`, `tests/test_boundaries.py`, `tests/test_access_inventory.py`, `tests/pages.py`
- [x] T002 Fusionner `refs/remotes/origin/main` dans la branche (F8 fusionné le 19.12.2026 : `110f41c`, conséquences dans plan.md « Amendements après la fusion de F8 » ; F6 pas encore) ; refaire la fusion à chaque tranche et juste avant la PR (T047, revue R8)
- [ ] T003 App `stock` (`apps/stock/__init__.py`, `apps/stock/apps.py`, `apps/stock/urls.py` avec l'espace de noms `stock`) ajoutée à `INSTALLED_APPS` (`config/settings.py`) et incluse sous `depot/` dans `config/urls.py` ; `tests/test_boundaries.py` : nouvelle entrée `FORBIDDEN` de `apps.stock` (`apps.staff`, `apps.exports`, `apps.intake`, `apps.chat`, `apps.maintenance`, `apps.documents`, `apps.notifications`), `apps.stock` ajouté aux listes de toutes les autres apps sauf `notifications`, `STOCK_DOORS = ("apps.stock.notify",)` et liste fermée `STOCK_LINKS` (contracts/routes.md §Rubriques)

## Phase 2: Foundational (bloque toutes les stories)

- [ ] T004 Modèles `apps/stock/models.py` et migration `apps/stock/migrations/0001_initial.py` : data-model.md Family.name, Family.created_at, Family.created_by ; Article.family, Article.name, Article.unit, Article.quantity, Article.threshold, Article.location, Article.version, Article.archived_at, Article.archived_by, Article.created_at, Article.created_by ; Movement.article, Movement.kind, Movement.quantity, Movement.unit, Movement.balance, Movement.note, Movement.actor, Movement.created_at, Movement.intervention, Movement.material_line, Movement.worksite, Movement.token, Movement.cancels ; StockSettings.id, StockSettings.notify_each_take, StockSettings.updated_at, StockSettings.updated_by ; contraintes `stock_movement_*` et index de data-model.md ; `StockSettings.load()` (`get_or_create(pk=1)`, revue T2) ; tests d'abord dans `tests/stock/test_models.py` : chaque contrainte refuse sa ligne fautive (signe selon le type, jeton, intervention, ligne ou chantier hors d'une prise, `cancels` hors d'une annulation ou deux fois, ligne sans intervention, chantier avec intervention, archivage à moitié rempli, noms en double aux majuscules près, bornes) ; migration additive (R10), contrôlée par `tests/test_migration_safety.py`
- [ ] T005 [P] Fabriques `FamilyFactory`, `ArticleFactory`, `MovementFactory` dans `tests/factories.py` (noms fictifs : « Raccords », « Joint 40 mm », « Tube cuivre 15 mm ») ; `tests/stock/__init__.py`, `tests/stock/conftest.py` (comptes Bureau, Direction, technicien, personne du bureau qui va sur le terrain ; intervention « Planifiée » affectée ; chantier « En cours » avec son équipe)
- [ ] T006 [P] Lecture des quantités partagée (revue T5, R6 ; research.md R8) : `parse_quantity(text, *, allow_zero=False)` dans `apps/interventions/forms_field.py`, dans l'ordre et avec les messages de la V1 ; `allow_zero=True` : « La quantité doit être 0 ou plus » ; `MaterialFields.clean_quantity` l'appelle ; tests d'abord dans `tests/interventions/test_parse_quantity.py` (« 1,5 », « 1.5 », « 1'000 », espaces, 0, négatif, trois décimales, trop grand, texte) ; tests existants du formulaire de matériel inchangés (revue R9, point 5)
- [ ] T007 [P] Points d'extension du terrain (R5) dans `apps/interventions/extensions.py` : `FieldAction`, `register_field_action`, `field_actions(request, intervention)` (intervention ouverte seulement), `register_material_listener`, `material_removed(line, actor)` ; `fieldwork.remove_material` (`apps/interventions/fieldwork.py`) appelle `material_removed` dans sa transaction après le retrait (un auditeur qui lève fait échouer le retrait) ; `field:detail` (`apps/interventions/views_field.py`) lit `field_actions` et le menu « Saisies de l'intervention » de `interventions/field/detail.html` les affiche juste après « Matériel » ; `use(…, actions=(), material_listeners=())` ; tests dans `tests/interventions/test_field_actions.py` (sans inscription : fiche et retrait inchangés ; auditeur appelé une fois dans la transaction ; auditeur qui lève : rien n'est retiré) ; `tests/interventions/test_fieldwork_service.py` et budget de la fiche de `tests/interventions/test_field_screens.py` (`MAX_QUERIES` plus `DOCUMENTS_ON_DETAIL` de F8) inchangés (revue R9, points 1 et 2)
- [ ] T008 [P] Encadrés de la fiche d'un chantier (R5) : registre de F8 `apps/worksites/boxes.py` étendu (`register(maker, *, tabs=PAPERS)`, `boxes(request, worksite, tab)`, `use(makers=())`) ; `apps/worksites/views.py` demande les encadrés de l'onglet affiché et `worksites/detail.html` les rend à la fin de l'onglet « Étapes » comme de « Plans » et « Documents » (revue T6) ; tests dans `tests/worksites/test_boxes.py` (sans inscription : page inchangée ; encadré de l'onglet « Étapes » absent des autres onglets ; documents de F8 toujours sous « Plans » et « Documents », `tests/documents/test_boxes.py` inchangé) ; tests existants de `tests/worksites/test_views_office.py` et `tests/worksites/test_views_field.py` inchangés (revue R9, point 6)
- [ ] T009 [P] Point d'appel `apps/stock/notify.py` (`Taken`, `Low`, `register(event, listener)`, `taken(event)`, `low(event)` ; erreur d'un auditeur journalisée par son type seulement, jamais propagée ; contracts/routes.md §`apps/stock/notify.py`) ; tests dans `tests/stock/test_notify.py`

**Checkpoint** : modèles, lecture des quantités et points d'extension prêts ; aucune page encore.

## Phase 3: User Story 1 - Signaler ce qu'on prend au dépôt depuis le téléphone (P1) 🎯 MVP

**Goal**: le technicien signale une prise depuis le téléphone ; le stock baisse et la ligne de matériel de la V1 s'ajoute à l'intervention, ou la prise s'affiche sur la fiche du chantier.

**Independent Test**: avec « Joint 40 mm » à 10 pce et une intervention « Planifiée » affectée à Lou F., une prise de 2 pce laisse 8 pce, une ligne « 2 pce Joint 40 mm » à son nom et un mouvement « Prise » ; le même formulaire envoyé deux fois au même instant n'en laisse qu'une.

- [ ] T010 [P] [US1] Tests des droits du terrain d'abord, `tests/stock/test_rights.py` (partie terrain) : `stock:take` (GET, POST, fragment HTMX) et `stock:take_cancel` (POST) : technicien et personne du bureau qui va sur le terrain admis, compte du bureau seul et Direction seule 403, visiteur renvoyé à la connexion, GET sur `stock:take_cancel` 405 ; `tests.pages.assert_absent` (prix, montant, « factur ») sur chaque page du terrain (FR-008, FR-027, SC-006, TM-065) ; inventaire des routes `tests/test_access_inventory.py` vert
- [ ] T011 [P] [US1] Tests du service de prise d'abord, `tests/stock/test_take.py` : intervention (stock 10 → 8, ligne « 2 pce Joint 40 mm » à son nom, journal `material.add`, mouvement avec unité, stock après et jeton) ; chantier « En cours » de son équipe ; sans cible ; stock qui devient négatif (1 → −2) ; refus sans rien enregistrer : unité changée depuis l'ouverture (« L'unité de l'article a changé : vérifiez la quantité », revue R3), article archivé, intervention signée, annulée ou retirée, chantier terminé, annulé ou quitté, intervention ou chantier forgés hors des listes (contracts/routes.md, règles communes) ; renvoi du même jeton pour le même article et la même cible : réponse normale, aucun second mouvement ; pour un autre article : « Ce formulaire a déjà servi », rien d'enregistré (revue R2) ; nom de l'article tronqué à 200 caractères pour la ligne (R3) ; `notify.taken` et `notify.low` appelés après la validation seulement
- [ ] T012 [P] [US1] Tests de concurrence d'abord, `tests/stock/test_concurrency.py` (vraies transactions, fils parallèles) : dix prises simultanées de 1 pce sur un article à 10 pce, pour une intervention, un chantier et sans cible : 0 pce, dix mouvements, dix lignes pour l'intervention (SC-001) ; le même formulaire envoyé deux fois au même instant, pour une intervention, un chantier et sans cible : un mouvement, une ligne, stock baissé une fois, aucune erreur 500 (SC-003, revue T1)
- [ ] T013 [US1] Service `take` de `apps/stock/services.py` (étapes 1 à 5 de plan.md « Prise » ; R2, R3 ; revue T1, T2 pour l'unité, T6 pour le chantier) : `parse_quantity` ; bloc `atomic` interne ; `fieldwork.add_material` et son `REPLAYED` ; verrou du chantier `select_for_update(of=("self",))` parmi `worksites_visible_to`, sans `with_progress`, état lu par une lecture d'agrégats à part ; verrou de l'article ; jeton relu sous ce verrou ; refus archivé ou unité changée ; data-model.md Movement.token, Movement.intervention, Movement.material_line, Movement.worksite, Movement.unit, Movement.balance, Article.quantity ; `IntegrityError` de la contrainte unique du jeton attrapée hors du point de sauvegarde (réponse de renvoi) ; diagramme des étapes et de l'ordre des verrous en commentaire
- [ ] T014 [US1] Lectures du terrain `apps/stock/queries.py` : recherche (deux lettres au moins, au plus 20 résultats, jamais d'article archivé ; famille, nom, stock, unité, emplacement ; R7), familles, interventions proposées (affectées, « Planifiées » ou « En cours » : numéro, objet, rue, rendez-vous), chantiers proposés (visibles, « En préparation » ou « En cours » : nom, rue), « Mes prises du jour » (prises du jour suisse de la personne, non annulées : `~Exists` de l'annulation) ; tests dans `tests/stock/test_queries.py`
- [ ] T015 [US1] Formulaire, vue et gabarits de la prise : `TakeForm` dans `apps/stock/forms.py` (jeton UUID neuf à chaque affichage, article, unité vue cachée, quantité, « pour », intervention, chantier), `stock:take` dans `apps/stock/views_field.py` (politique `field` ; préchoix par GET ignoré s'il n'est pas dans les listes ; cible revalidée à l'envoi contre les listes du moment, refus avec un message et rien d'enregistré, le 404 de `add_material` dans la course restante changé en ce même message ; fragment des résultats pour une requête HTMX), `apps/stock/templates/stock/take.html`, `stock/_results.html` et `stock/_today.html` (écran du téléphone comme s1-07 et s1-08, « Mes prises du jour ») ; tests dans `tests/stock/test_take_views.py` (préchoix, fragment, messages de refus, « C'est noté »)
- [ ] T016 [US1] Inscriptions `apps/stock/hooks.py` appelées par `StockConfig.ready()` : action « J'ai pris au dépôt » de la fiche du terrain (intervention ouverte, compte qui va sur le terrain, vers `stock:take?intervention=<numéro>`) ; encadré « Matériel pris au dépôt » de la fiche d'un chantier (inscrit pour l'onglet « Étapes », `stock/_sheet_box.html` : dix dernières prises non annulées : quantité, unité, article, personne, jour ; « J'ai pris au dépôt » pour l'équipe ; « Voir les prises » vers `stock:movements` filtré pour le bureau) ; tests dans `tests/stock/test_hooks.py` : fiche du terrain dans son budget de lectures avec l'action inscrite (revue R9, point 2), fiche d'un chantier à lectures fixes avec 0 et 30 prises (revue T6)

**Checkpoint** : US1 utilisable seule (prise, renvoi, concurrence, fiche du terrain, encadré du chantier).

## Phase 4: User Story 2 - Tenir la liste des articles du dépôt (P1)

**Goal**: le bureau gère les familles et les articles et retrouve chacun par la recherche et les filtres.

**Independent Test**: Camille R. crée « Raccords » puis « Joint 40 mm » (pce, 10, seuil 5, « Étagère 3 ») ; à 4 pce, l'article porte « À racheter » et le filtre le montre ; archivé, il n'est plus proposé au téléphone ; un technicien reçoit 403 sur chaque page du bureau.

- [ ] T017 [P] [US2] Tests des droits du bureau d'abord, `tests/stock/test_rights.py` (partie bureau) : chaque adresse et chaque méthode du bureau de contracts/routes.md (liste, nouvel article GET et POST, fiche, modification GET et POST, entrée GET et POST, inventaire GET et POST, archiver, réactiver, familles GET et POST, renommer GET et POST, retirer, mouvements) : technicien 403, visiteur renvoyé à la connexion, Bureau et Direction admis, GET sur une action POST 405 ; `tests.pages.assert_absent` sur chaque page pour chaque rôle (FR-026, FR-027, SC-006, TM-065)
- [ ] T018 [P] [US2] Tests des familles et des articles d'abord, `tests/stock/test_articles.py` : famille unique aux majuscules et aux espaces près, renommée, retirée seulement vide (archivés compris, message clair) ; article unique dans sa famille, stock de départ noté comme mouvement « stock de départ » ; modification refusée sur un écran périmé (autre modification, archivage, réactivation) mais acceptée pendant une prise (revue R3) ; archiver et réactiver sans effet en double ; un enregistrement de journal par champ changé (FR-021) ; article renommé ou changé d'unité : mouvements et lignes de matériel passés inchangés (cas limite) ; longueurs et seuil ≥ 0 (data-model.md)
- [ ] T019 [P] [US2] Tests de la liste d'abord, `tests/stock/test_list.py` : par famille, recherche (chaque mot est un morceau du nom, de la famille ou de l'emplacement, accents ignorés), « À racheter » (stock au seuil ou en dessous), « Stock négatif », archivés dans leur seul filtre, nombres des quatre filtres en une lecture (revue T6), pages de 50, recherche du haut cachée (D-140) ; groupe « Dépôt » de la recherche globale dans `tests/stock/test_search.py` (même règle et même nombre que la liste, archivés exclus, « Voir tout » vers la liste filtrée, aucun groupe pour un autre compte que le bureau, une lecture ; FR-031) et `tests/core/test_search.py` étendu (ordre des groupes avec `depot`, « Dépôt » dans la page, budget de lectures)
- [ ] T020 [US2] Services des familles et des articles dans `apps/stock/services.py` : `create_family`, `rename_family`, `remove_family`, `create_article` (mouvement « stock de départ »), `update_article` (verrou de l'article, version comparée), `archive`, `reactivate` ; data-model.md Family.name, Article.name, Article.unit, Article.threshold, Article.location, Article.version, Article.archived_at, Article.archived_by ; journal `stock.family.*` et `stock.article.*` (data-model.md §Journal)
- [ ] T021 [US2] Lectures du bureau dans `apps/stock/queries.py` : liste par famille avec les nombres des filtres en un seul `aggregate` (`Count(filter=…)`), fiche et mouvements de l'article par pages de 50 ; règle de recherche commune à la liste, au téléphone et à la recherche globale (`apps.core.search.containing`) ; `apps/stock/search.py` (`ArticleSearch`, inscrit par `StockConfig.ready()` sous `depot`) et `ORDER` de `apps/core/search.py` (`depot` après `employes`, FR-031)
- [ ] T022 [US2] Vues, formulaires et gabarits du bureau : `apps/stock/views.py`, `apps/stock/forms.py` (article, famille ; quantités par `parse_quantity`, `allow_zero=True` pour le stock de départ et le seuil), `stock/index.html` et `stock/_row.html` (barre de la liste avec « J'ai pris » pour qui va sur le terrain), `stock/article.html`, `stock/form.html` (article, renommage d'une famille), `stock/families.html` (listes comme s1-16) ; routes `stock:index`, `stock:article_new`, `stock:article`, `stock:article_edit`, `stock:archive`, `stock:reactivate`, `stock:families`, `stock:family_rename`, `stock:family_remove` (politique `office`, PRG)

**Checkpoint** : US1 et US2 marchent chacune seule.

## Phase 5: User Story 3 - Être prévenu de ce qui sort et de ce qui manque (P1)

**Goal**: la Direction est prévenue de chaque prise (ligne regroupée, une alerte de l'appareil par prise) et une fois quand un article passe sous son seuil.

**Independent Test**: deux comptes Direction actifs ; une prise donne à chacun « Prise au dépôt : 2 pce Joint 40 mm (Lou F.) », l'appareil « Prise au dépôt » ; une seconde prise donne « 2 prises au dépôt » sur la même ligne et une seconde alerte ; deux prises de 1 pce sur un article à 6 pce avec un seuil de 5 donnent une seule alerte « À racheter ».

- [ ] T023 [P] [US3] Tests des notifications d'abord, `tests/notifications/test_stock.py` : comptes Direction actifs sauf l'auteur ; textes de la cloche et de l'appareil (data-model.md §Notification) ; ligne non lue reprise (« 2 prises au dépôt », heure remise) et une alerte de l'appareil par prise, étiquette `fildeau-<id>-<nombre>` (revue R5) ; deux prises simultanées d'articles différents en vraies transactions : une ligne, nombre 2, aucune erreur ; réglage coupé : aucune notification de prise, alerte de seuil envoyée ; ni technicien ni Bureau ; alerte de seuil une fois, à nouveau après une remontée (SC-004), auteur du mouvement compris (D-291) ; seuil changé alors que l'article est déjà en dessous : aucune alerte (cas limite) ; « Stock négatif » sans seuil ; aucune alerte pour un article archivé (revue R7) ; aucune Direction active ou appareil injoignable : prise gardée (FR-025) ; texte tronqué à `MAX_TEXT` ; liens (bureau : mouvements, fiche ; sinon aucun lien) ; `tests/notifications/test_chat.py` et `tests/notifications/test_push.py` inchangés (revue R9, point 4)
- [ ] T024 [P] [US3] Tests du réglage d'abord, `tests/stock/test_settings.py` : `stock:settings` réservé à la Direction (403 pour les autres, chaque méthode), activé par défaut, journal `stock.settings.update` ; onglet « Dépôt » de Paramètres après « Notifications » dans `tests/core/test_section_tabs.py`
- [ ] T025 [US3] Notifications (revue T4 ; R6) : data-model.md Notification.kind (`stock_taken`, `stock_low`) et Notification.stock_article dans `apps/notifications/models.py`, index unique partiel, `GROUPED`, cibles `TO_STOCK_MOVEMENTS` et `TO_STOCK_ARTICLE` ; `apps/notifications/services.py` : assistant `_regroup` extrait de `notify_chat_message`, `notify_stock_taken` (transaction propre, verrou `(LOCK_NAMESPACE, LOCK_STOCK_TAKEN)`, `MAX_TEXT`), `notify(…, stock_article=None)`, `link()` ; `apps/notifications/push.py` : étiquette des types `GROUPED` ; `apps/notifications/stock.py` inscrit par `NotificationsConfig.ready()` ; migration `apps/notifications/migrations/000N_stock.py` au numéro libre suivant de `main` au moment de la PR (`0006` après `0005_maintenance`, revue R8), contrôlée par `tests/test_migration_safety.py`
- [ ] T026 [US3] Émission dans `apps/stock/services.py` : `Taken` après chaque prise si data-model.md StockSettings.notify_each_take est vrai ; `Low` au passage à son seuil ou en dessous depuis au-dessus, ou sous zéro sans seuil (FR-024), après une prise ou un inventaire, jamais pour un article archivé ; textes composés sans prix
- [ ] T027 [US3] Réglage : service `update_settings` (journal), vue `stock:settings` (politique `direction`, `apps/stock/views.py`), gabarit `stock/settings.html` ; `apps/core/sections.py` : `EXACT` `stock:settings` → `settings`, `TABS["settings"]` gagne « Dépôt » après « Notifications »

**Checkpoint** : critère d'acceptation « la Direction est notifiée » couvert.

## Phase 6: User Story 4 - Enregistrer les entrées et les inventaires, et suivre le journal (P2)

**Goal**: le bureau enregistre les entrées et les inventaires et suit tous les mouvements.

**Independent Test**: entrée de 20 pce « Livraison » sur un article à 3 pce : 23 ; inventaire à 21 : écart −2 ; un inventaire ouvert à 23 puis une prise de 2 avant l'enregistrement : refusé, 21 affiché ; « Mouvements » filtré « Prises » ne montre que les prises.

- [ ] T028 [P] [US4] Tests des entrées et des inventaires d'abord, `tests/stock/test_inventory.py` : entrée (+20, note, stock après) ; entrée refusée si l'unité a changé ; inventaire (stock remplacé, écart signé, quantité comptée) ; inventaire refusé si un mouvement est passé ou si l'unité a changé depuis l'ouverture, nouveau stock affiché (revue R3) ; quantité comptée ≥ 0 ; inventaire d'un article archivé permis, sans alerte (revue R7)
- [ ] T029 [P] [US4] Tests des mouvements d'abord, `tests/stock/test_movements.py` : du plus récent au plus ancien, pages de 50, filtres par type et par chantier, colonnes de FR-020, lectures fixes
- [ ] T030 [P] [US4] Tests de concurrence d'abord, `tests/stock/test_concurrency_office.py` (vraies transactions) : prise et inventaire simultanés, entrée et inventaire simultanés : rien de perdu (l'inventaire est refusé ou passe après), stock égal à la somme des mouvements (FR-014)
- [ ] T031 [US4] Services `entry` et `count` dans `apps/stock/services.py` (verrou de l'article ; unité vue ; dernier mouvement vu pour l'inventaire ; data-model.md Movement.note, Movement.kind, Movement.balance ; revue T2)
- [ ] T032 [US4] Vues et gabarits `stock/form.html` (entrée, inventaire), `stock/movements.html` (routes `stock:entry`, `stock:count`, `stock:movements`, politique `office`, champs cachés `unit` et `last_movement`, recherche du haut cachée sur « Mouvements »)

## Phase 7: User Story 5 - Corriger une prise faite par erreur (P2)

**Goal**: l'auteur d'une prise l'annule le jour même, ou retire sa ligne de l'écran « Matériel » ; le matériel revient au dépôt.

**Independent Test**: une prise du jour annulée remonte le stock, retire la ligne de l'intervention et note « Prise annulée » ; une prise dont la ligne fait partie d'un passage signé reste, avec la raison de la V1.

- [ ] T033 [P] [US5] Tests de l'annulation d'abord, `tests/stock/test_cancel.py` : « Annuler » d'une prise d'intervention du jour (stock remonté, ligne retirée par la V1, « Prise annulée ») ; retrait sur l'écran « Matériel » d'une ligne venue du dépôt, même d'un autre jour (revue T7) ; prise de chantier et sans cible annulées sous le seul verrou de l'article ; refus avec un message et rien ne change : ligne d'un passage signé, intervention fermée, intervention plus affectée (« Cette intervention ne vous est plus affectée »), prise d'un autre jour, déjà annulée ; prise d'une autre personne : 404 ; deux annulations simultanées en vraies transactions : une seule ; prise et retrait d'une ligne venue du dépôt simultanés sur la même intervention et le même article : aucun interblocage (ordre intervention puis article, R2) ; prise de chantier annulée le jour même après la fermeture du chantier ou le départ de la personne : permise (cas limite) ; correction du bureau sur un passage signé (`apps/interventions/corrections.py`) : stock inchangé (FR-017, D-292)
- [ ] T034 [P] [US5] Simulation d'abord, `tests/stock/test_simulation.py` : 500 opérations au hasard (prises pour une intervention, un chantier ou rien, annulations, retraits sur « Matériel », entrées, inventaires) ; pour chaque article, stock = somme des mouvements et stock après du dernier mouvement = stock (SC-005) ; prise d'intervention non annulée si et seulement si sa ligne n'est pas retirée (revue T7)
- [ ] T035 [US5] Service `cancel_take` de `apps/stock/services.py` (intervention : `fieldwork.remove_material`, puis l'auditeur ; chantier ou rien : verrou de l'article, « pas encore annulée » relu, contrainte unique de data-model.md Movement.cancels en dernier rempart) et auditeur `on_material_removed` inscrit dans `apps/stock/hooks.py` (prise de la ligne non annulée, verrou de l'article, « Prise annulée » ; R4)
- [ ] T036 [US5] Vue `stock:take_cancel` de `apps/stock/views_field.py` (politique `field`, POST ; 404 pour la prise d'une autre personne ; refus de la V1 attrapés et changés en messages) et boutons « Annuler » de « Mes prises du jour » dans `stock/take.html`

## Phase 8: User Story 6 - Reconnaître le dépôt sur tous les écrans (P3)

**Goal**: « Dépôt » au menu et à l'accès rapide de chacun, look « Noir Premium », jusqu'à 320 px.

**Independent Test**: menu du bureau avec « Dépôt » après « Documents » ; accueil du technicien avec la tuile « Dépôt » vers « J'ai pris au dépôt » ; une personne du bureau qui va sur le terrain n'a qu'une tuile « Dépôt » ; à 320 px, rien ne défile de côté.

- [ ] T037 [P] [US6] Tests de l'accès d'abord : `tests/interventions/test_home_phone.py` (dictionnaire attendu étendu, jamais remplacé : « Dépôt » après « Documents », vers `stock:take` pour le technicien et vers `stock:index` pour le Bureau et la Direction ; nouveau test : personne du bureau qui va sur le terrain, une seule tuile « Dépôt » vers `stock:index` ; revue T3, R4, R9 point 3) ; `tests/core/test_shell.py` (menu du bureau et menu du terrain : « Dépôt » après « Documents », `aria-current` pour la rubrique `depot`)
- [ ] T038 [US6] `apps/core/sections.py` : `PREFIXES` gagne `("stock:", "depot")`, `QUICK` gagne les deux tuiles « Dépôt » (`i-box`) après « Documents », champ facultatif `unless` de `Quick` lu par `quick_links` ; `core/templates/base.html` : une ligne de menu par branche (`stock:index` et `stock:take`, chacun après « Documents »)
- [ ] T039 [US6] Look : section « Dépôt (F9) » à la fin de `apps/core/static/core/site.css` (classes `stock-`) : listes comme s1-16, écrans du téléphone comme s1-07 et s1-08, pastilles « À racheter » et « Stock négatif », retour à la ligne des noms longs (R9)
- [ ] T040 [US6] E2E `tests/e2e/test_stock.py` : bureau (famille, article, liste et filtres, entrée, inventaire refusé après une prise, mouvements) à 1280 × 800 et 1024 ; téléphone (prise depuis la fiche d'une intervention en quatre gestes au plus : ouvrir, choisir l'article, écrire la quantité, enregistrer, SC-002 ; double appui : une seule prise, annulation dans « Mes prises du jour », encadré du chantier) à 390 × 844 et 320 px avec le pire cas fixe (« W » puis 29 « m ») dans les polices de la CI (image `fildeau-dev-cifonts`) ; axe sans violation, clavier seul, aucune erreur CSP à la console, aucun défilement de côté
- [ ] T041 [US6] Kit local `.local/kit-f9/` (port 8802, données fictives : `look_seed_f9.py`, captures aux tailles des maquettes) ; planches côte à côte dans `fildeau/.local/recette-look/planches-f9/`, regardées avant d'écrire au parent, envoyées

## Phase 9: Polish & Cross-Cutting Concerns

- [ ] T042 [P] Lectures bornées (SC-007, FR-030) dans `tests/stock/test_performance.py` : 1 000 articles et 10 000 mouvements ; liste, fiche, mouvements, recherche du téléphone, « Mes prises du jour » et encadré du chantier à lectures fixes, chacun en moins d'une seconde
- [ ] T043 [P] Documentation : `docs/security/controls.md` (preuves de TM-065 à TM-069), `docs/architecture/overview.md` (app `stock`, points d'extension), `docs/design/look-noir-premium.md` (écrans du dépôt), `docs/plans/backlog.md` (F9), `docs/plans/current.md` (F9, relevé de l'étape serveur de F14 du 19.12.2026)
- [ ] T044 Suite complète (`pytest -m "not e2e"`, puis E2E en série dans les polices de la CI), `ruff check` et `ruff format --check`, `makemigrations --check`, `manage.py check --fail-level WARNING`, Bandit (commande de la CI), frontières et inventaire des routes
- [ ] T045 Revue de sécurité dédiée (TM-065 à TM-069), puis `/gstack-review` (contrat vérifié) ; corrections avec leurs tests
- [ ] T046 QA dans le navigateur (`/gstack-qa`) sur le kit local, bureau et téléphone
- [ ] T047 Fusion de `refs/remotes/origin/main` juste avant la PR, numéro de la migration des notifications vérifié (`makemigrations --check`, revue T8, R8) ; Gitleaks sur un clone nu, contrôle des noms réels, poussée avec refspec explicite, PR, CodeQL lu et corrigé, branche à jour avec `main`, `gh pr merge --auto --merge` ; rapport avec « Pour JP »

## Dependencies & Execution Order

- Phase 1 puis Phase 2 : bloquent tout (T004 avant le reste ; T007, T008, T009 avant T013 et T016).
- US1 (Phase 3) d'abord : c'est le critère d'acceptation principal. US2 (Phase 4) indépendante d'US1 pour ses écrans (les articles de US1 viennent des fabriques).
- US3 après T013 (la prise émet `Taken` et `Low`) ; US4 après US2 (fiche de l'article) ; US5 après US1 ; US6 après US1 et US2 (routes `stock:index` et `stock:take`).
- Phase 9 après les stories ; T045 à T047 en dernier.

### Parallel Opportunities

- Phase 2 : T005, T006, T007, T008, T009 en parallèle après T004.
- US1 : T010, T011, T012 (tests) en parallèle ; puis T013 avant T014, T015 et T016.
- US2 : T017, T018, T019 en parallèle ; puis T020 et T021 avant T022.
- US3 : T023 et T024 en parallèle ; T025 avant T026.
- US4 : T028, T029, T030 en parallèle ; US5 : T033 et T034 en parallèle.
- Phase 9 : T042 et T043 en parallèle.

### Tâches de la revue technique (plan.md, « Implementation Tasks »)

| Revue | Tâches |
|---|---|
| T1 renvoi sous les verrous | T011, T012, T013 |
| T2 gardes et `StockSettings.load()` | T004, T011, T013, T018, T020, T028, T031 |
| T3 `Quick.unless` | T037, T038 |
| T4 notifications | T023, T025, T026 |
| T5 `parse_quantity` | T006 |
| T6 lectures bornées | T008, T013, T016, T019, T021 |
| T7 annulation | T033, T034, T035, T036 |
| T8 non-régression et séquence | T006, T007, T008, T016, T023, T037, T047 |

## Implementation Strategy

- MVP : Phases 1 et 2, puis US1 (prise, renvoi, concurrence, fiche du terrain, encadré du chantier) et US2 (articles), vérifiés par leurs tests : c'est le premier critère d'acceptation.
- Puis US3 (notifications : deuxième critère), US4, US5, US6.
- Puis lectures bornées, look, E2E, planches, revues, PR (D-078).
