# Contrats : routes, points d'extension et notifications (spécification 017)

Toutes les routes sont sous `/depot/` (`apps/stock/urls.py`, espace de noms `stock`). Un visiteur non connecté est renvoyé vers la page de connexion, pour chaque adresse et chaque méthode (fragment de recherche compris) : aucune adresse du dépôt n'est publique. Chaque vue déclare sa politique (`apps/core/policies.access_policy`) ; un compte qui n'a pas la politique reçoit 403, pour chaque méthode ; une méthode non prévue reçoit 405. Les formulaires portent le jeton CSRF ; les POST du bureau répondent par une redirection (PRG) ; les erreurs de saisie réaffichent le formulaire (200) avec les messages.

## Routes

| Nom | Adresse | Méthodes | Politique | Contenu |
|---|---|---|---|---|
| `stock:index` | `/depot/` | GET | office | Liste des articles par famille ; `q` (recherche), `filtre` (`tous`, `a-racheter`, `negatif`, `archives`), `page` |
| `stock:article_new` | `/depot/articles/nouveau/` | GET, POST | office | Nouvel article : famille, nom, unité, stock de départ, seuil, emplacement ; `famille` préchoisie par GET |
| `stock:article` | `/depot/articles/<int:pk>/` | GET | office | Fiche et mouvements de l'article ; `page` |
| `stock:article_edit` | `/depot/articles/<int:pk>/modifier/` | GET, POST | office | Famille, nom, unité, seuil, emplacement, `seen` caché (refus si une autre personne a changé la fiche, D-661) ; unité changée : `stock` et `counted_in`, demandés par un GET HTMX de la page avec `unit` (D-693) |
| `stock:entry` | `/depot/articles/<int:pk>/entree/` | GET, POST | office | Quantité (> 0), note, `unit` cachée (refus si l'unité a changé), `token` caché (un formulaire renvoyé ne compte qu'une fois : « Déjà enregistré », D-562) |
| `stock:count` | `/depot/articles/<int:pk>/inventaire/` | GET, POST | office | Quantité comptée (≥ 0), note, `last_movement` et `unit` cachés (refus si un mouvement est passé ou si l'unité a changé) |
| `stock:archive` | `/depot/articles/<int:pk>/archiver/` | POST | office | Archive (sans effet s'il l'est déjà) |
| `stock:reactivate` | `/depot/articles/<int:pk>/reactiver/` | POST | office | Réactive (sans effet s'il est actif) |
| `stock:families` | `/depot/familles/` | GET, POST | office | Liste des familles avec leur nombre d'articles ; POST : nouvelle famille |
| `stock:family_rename` | `/depot/familles/<int:pk>/renommer/` | GET, POST | office | Nouveau nom |
| `stock:family_remove` | `/depot/familles/<int:pk>/retirer/` | POST | office | Retrait d'une famille vide ; sinon message et rien ne change |
| `stock:movements` | `/depot/mouvements/` | GET | office | Tous les mouvements ; `type` (`prises`, `annulations`, `entrees`, `inventaires`, `depart`), `chantier` (numéro), `page` |
| `stock:settings` | `/depot/reglages/` | GET, POST | direction | Paramètres › Dépôt : « Prévenir la Direction à chaque prise » |
| `stock:take` | `/depot/pris/` | GET, POST | field | « J'ai pris au dépôt » ; GET : `q` (dans tout le dépôt), sinon `famille` et `page` (tous ses articles, 50 par page, D-695), `article` (identifiant : formulaire de la prise avec cet article et son unité, s'il n'est pas archivé), `intervention` (numéro), `chantier` (numéro) ; requête HTMX (`HX-Request`) avec `q` ou `famille` : fragment des résultats seulement ; POST : `token`, `article`, `unit` (unité vue), `quantity`, `pour` (`rien`, `intervention-<numéro>` ou `chantier-<numéro>`, un seul choix) ; un renvoi, même simultané, donne la réponse normale ou « Ce formulaire a déjà servi », jamais une erreur |
| `stock:take_cancel` | `/depot/pris/<int:pk>/annuler/` | POST | field | Annule une prise de la personne, du jour ; refus par un message sinon (déjà annulée : « Cette prise est déjà annulée. » ; plus du jour : « Seules les prises du jour s'annulent : rien ne change. » (textes de l'implémentation, 19.12.2026) ; ligne déjà retirée ou corrigée, unité de l'article changée depuis la prise, stock qui sortirait des bornes ; intervention plus affectée : « Cette intervention n'est pas ou plus parmi les vôtres : rien ne change. » ; intervention fermée, ligne d'un passage signé : messages de la V1) ; 404 seulement pour une prise d'une autre personne |

Règles communes :

- Aucune page ne montre de prix, de montant, de statut de facturation ni « à facturer » (contrôlé par `tests.pages.assert_absent` sans tenir compte des majuscules, mots « prix », « montant », « CHF » et « factur », pour chaque rôle, SC-006).
- Le terrain ne voit que `stock:take` et `stock:take_cancel` ; la liste des interventions proposées est celle des interventions qui lui sont affectées et « Planifiées » ou « En cours » (numéro, objet, rue, rendez-vous, comme son planning) ; celle des chantiers, les chantiers « En préparation » ou « En cours » qu'il peut ouvrir (nom, rue).
- Un numéro d'intervention ou de chantier passé par GET qui n'est pas dans ces listes est ignoré (rien de préchoisi, aucune erreur, aucune information sur son existence) ; envoyé par POST, le formulaire est réaffiché avec « Cette intervention n'est pas ou plus parmi les vôtres : rien n'est enregistré. » (ou « Ce chantier n'est pas ou plus parmi les vôtres : rien n'est enregistré. »), sans dire s'il existe, jamais une page 404 (le 404 d'`add_material` est attrapé, comme dans l'annulation) ; une intervention encore parmi les siennes mais plus « Planifiée » ni « En cours » : message de la V1 (« L'intervention <n°> est « <état> » : vous ne pouvez plus la modifier. ») ; un chantier visible mais plus « En préparation » ni « En cours » : « Ce chantier n'est plus en cours : rien n'est enregistré. »
- Les pages du bureau cachent la recherche du haut (bloc `top_search`, comme « Employés », D-140) quand elles ont la leur (`stock:index`, `stock:movements`).

## Rubriques, menu et tuile

- `core/sections.py` : `PREFIXES` gagne `("stock:", "depot")` ; `EXACT` : `stock:settings` → `settings` ; `TABS["settings"]` gagne `Tab("stock:settings", "Dépôt")` après « Notifications » ; `QUICK` gagne, après « Documents » (F8), `Quick("stock:index", "Dépôt", "i-box", "office")` et `Quick("stock:take", "Dépôt", "i-box", "field", unless="office")` ; `Quick` gagne le champ facultatif `unless` (politique qui cache la tuile), lu par `quick_links` : une personne du bureau qui va sur le terrain n'a que la tuile du bureau (revue R4).
- `core/templates/base.html` : au bureau, `stock:index` après « Documents » ; au terrain, `stock:take` après « Documents » pour qui va sur le terrain ; `aria-current` quand la rubrique est `depot`.
- `tests/test_boundaries.py` : `STOCK_LINKS = {"core/sections.py": ["stock:index", "stock:settings", "stock:take"], "core/templates/base.html": ["stock:index", "stock:take"]}`.

## Recherche globale (lot F8, D-091, D-283)

- `apps/core/search.py` : `ORDER` gagne `"depot"` après `"employes"` (`tests/core/test_search.py` étendu, jamais réduit).
- `apps/stock/search.py` : `ArticleSearch` (titre « Dépôt »), inscrit par `StockConfig.ready()` sous la clé `depot` ; bureau seulement (aucun groupe pour un autre compte) ; articles non archivés trouvés par la règle de `stock:index` (`q`, filtre « Tous ») : chaque mot tapé est un morceau du nom, de la famille ou de l'emplacement (`apps.core.search.containing`) ; dix résultats et le nombre total en une lecture ; un résultat : le nom, « Famille · emplacement · 8 pce », le lien `stock:article`, l'icône `i-box` ; « Voir tout » vers `stock:index?q=`.

## Points d'extension (code seulement)

### `apps/interventions/extensions.py`

- `FieldAction(label: str, url: str, icon: str)` ; `register_field_action(maker)` ; `field_actions(request, intervention) -> list[FieldAction]` : appelé par la fiche du terrain (`field:detail`) seulement quand l'intervention est ouverte ; chaque lien s'affiche dans le menu « Saisies de l'intervention », juste après « Matériel ».
- `register_material_listener(listener)` ; `material_removed(line, actor)` : appelé par `fieldwork.remove_material` dans sa transaction, après que la ligne est marquée retirée ; un auditeur qui lève fait échouer le retrait (rien n'est retiré) ; l'auditeur du dépôt ne lève jamais pour une raison du dépôt : ligne sans prise, prise déjà annulée, unité changée depuis la prise ou remise qui ferait sortir le stock des bornes → rien n'est noté, la ligne est retirée (FR-017).
- `use(…, actions=(), material_listeners=())` remplace aussi ces registres le temps d'un bloc (tests).

### `apps/worksites/boxes.py` (registre de F8, étendu)

- `register(maker, *, tabs=PAPERS)` (`PAPERS = ("plans", "documents")`, les onglets des documents de F8) ; `boxes(request, worksite, tab) -> list[SafeString]` : encadrés HTML des apps inscrites pour cet onglet, rendus par `worksites/detail.html` à la fin de l'onglet affiché, au bureau et au terrain ; le dépôt s'inscrit pour `etapes` (encadré « Matériel pris au dépôt » : à qui peut ouvrir la fiche, les dix dernières prises non annulées et leur nombre total, ou « Aucune prise pour ce chantier » ; « J'ai pris au dépôt » à qui peut y rattacher une prise, chantier « En préparation » ou « En cours » ; « Voir les prises » au bureau seulement) ; `use(makers=())` pour les tests.

### `apps/stock/notify.py`

- `Taken(actor_id: int, text: str)` : texte composé « 2 pce Joint 40 mm (Lou F.) » ; `Low(article_id: int)` : `alert(article_id)` lit l'article à la livraison et rend « À racheter : Joint 40 mm, il en reste 4 (seuil 5) » ou « Stock négatif : Joint 40 mm, −2 pce » ; jamais émis pour un article archivé (revue R7). Depuis D-686 et D-687 : `Taken` porte aussi `take_id` ; `Cancelled(take_id, text)` et `Changed(article_id)` mettent à jour la ligne déjà reçue, sans envoi.
- `register(event, listener)` (`event` : `taken`, `low`) ; `taken(event)`, `low(event)` : appelés après la validation (`transaction.on_commit`) ; une erreur d'un auditeur est journalisée (son type seulement) et n'est jamais propagée.

## Notifications (`apps/notifications`)

- `Kind.STOCK_TAKEN = "stock_taken"` : `KindInfo("{facts}", "Prise au dépôt", TO_STOCK_MOVEMENTS)` ; `Kind.STOCK_LOW = "stock_low"` : `KindInfo("{facts}", "Stock à racheter", TO_STOCK_ARTICLE)`.
- `GROUPED = {Kind.CHAT_MESSAGE, Kind.STOCK_TAKEN}` (models) : `push.payload_for` ajoute le nombre à l'étiquette de ces types (`fildeau-<id>-<nombre>`), chaque élément alerte (revue R5).
- `services.notify(…, stock_article=None)` ; `services.notify_stock_taken(event)` : comptes Direction actifs sauf l'auteur, une ligne non lue par personne (reprise : nombre + 1, « 3 prises au dépôt », heure remise), transaction propre (appelée après la validation), verrou consultatif `(LOCK_NAMESPACE, LOCK_STOCK_TAKEN)` (« STOC »), assistant `_regroup` commun avec `notify_chat_message`, texte tronqué à `MAX_TEXT`, envoi à l'appareil à la validation de cette transaction.
- `apps/notifications/stock.py` : `on_taken(event)` → `notify_stock_taken` ; `on_low(event)` → `notify(direction_accounts(), Kind.STOCK_LOW, actor=None, stock_article_id=…, facts=event.text)` ; `register()` appelé par `NotificationsConfig.ready()`.
- `link()` : `TO_STOCK_MOVEMENTS` → `stock:movements` pour un compte du bureau ; `TO_STOCK_ARTICLE` → `stock:article` pour un compte du bureau quand l'article existe ; sinon pas de lien.
- `tests/test_boundaries.py` : `STOCK_DOORS = ("apps.stock.notify",)` ; les notifications ne lisent rien d'autre de `stock`.
