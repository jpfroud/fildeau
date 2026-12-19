# Implementation Plan: Dépôt et stocks

**Branch**: `f9-depot-stocks` (lot F9 ; dossier `specs/017-depot-stocks/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/017-depot-stocks/spec.md`

## Summary

Une nouvelle application Django `stock` porte le dépôt : familles, articles (nom, unité, stock, seuil d'alerte facultatif, emplacement facultatif, archivage), mouvements (stock de départ, prise, prise annulée, entrée, inventaire) et le réglage « Prévenir la Direction à chaque prise ». Au téléphone, « J'ai pris au dépôt » enregistre une prise en une transaction : pour une intervention, la ligne de matériel est ajoutée par le service du terrain de la V1 (`fieldwork.add_material`, même jeton d'envoi), puis l'article est verrouillé et son stock baissé ; pour un chantier, la prise est rattachée au chantier verrouillé et montrée dans un encadré de sa fiche. Le stock ne bloque jamais (il peut devenir négatif). Deux prises simultanées comptent toutes les deux (verrou de la ligne de l'article, quantité recalculée sous le verrou). L'auteur annule sa prise le jour même ; le retrait de la ligne venue du dépôt sur l'écran « Matériel » annule aussi la prise (auditeur inscrit dans `interventions`). La Direction est prévenue après la validation : une ligne non lue par personne qui compte les prises, et une alerte « À racheter » quand un mouvement fait passer le stock du dessus du seuil au seuil ou en dessous. Aucun prix nulle part ; le terrain n'a que « J'ai pris » et ses prises du jour ; tout le reste est au bureau (403 sinon).

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; HTMX déjà présent pour la recherche des articles au téléphone (fragment rendu par le serveur, repli sans script par un formulaire GET), aucun nouveau script.

**Primary Dependencies**: aucune nouvelle. Réutilise : `apps/interventions/fieldwork.add_material` et `remove_material` (règles du terrain de la V1 : intervention affectée, « Planifiée » ou « En cours », jeton d'envoi, journal), `apps/interventions/access.interventions_assigned_to`, `apps/worksites/access.worksites_visible_to` et `apps/worksites/states.worksite_state`, `apps/core/audit.record`, `apps/interventions/colors.short_name`, notifications de F2 (`notify`, `direction_accounts`, `push.start`), verrou consultatif de transaction (`pg_advisory_xact_lock`, espace « FILD » de `apps/interventions/colors.py`).

**Storage**: PostgreSQL 18 ; `stock/0001_initial` (quatre tables nouvelles : familles, articles, mouvements, réglage) ; `notifications/0006_stock` (deux types de plus, contrainte refaite, colonne `stock_article` à vide permis, index unique partiel « une ligne de prises non lue par personne ») ; aucune migration dans `interventions` ni `worksites`. Journal des articles, des familles et du réglage dans `core.AuditEntry` (aucune table de plus).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : quantités (lecture « 1,5 » et « 1.5 », bornes, décimales) ; services (prise pour une intervention, un chantier ou rien ; renvoi du même formulaire ; stock négatif ; intervention ou chantier refusés ; article archivé ; annulation le jour même ; retrait de la ligne par l'écran « Matériel » ; entrée ; inventaire périmé refusé ; famille non vide) ; concurrence en vraies transactions (dix prises simultanées, prise et inventaire croisés, prise et retrait de ligne croisés sans interblocage) ; simulation de 500 mouvements au hasard (stock = somme des mouvements, SC-005) ; vues et droits (403 pour chaque adresse et chaque méthode ; « pas de prix » avec `tests.pages.assert_absent`) ; notifications (destinataires, regroupement, textes, appareil, réglage, alerte une seule fois) ; points d'extension (action du terrain, auditeur du retrait, encadré du chantier) ; nombre de lectures borné (1 000 articles, 10 000 mouvements) ; E2E au bureau et au téléphone, 320 px compris, pire cas des mots longs dans les polices de la CI.

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; aucune tâche planifiée, aucun minuteur, aucune étape serveur.

**Project Type**: application web serveur (rendu HTML).

**Performance Goals**: chaque page du dépôt (liste, fiche, mouvements, « J'ai pris », encadré du chantier) en un nombre fixe de lectures de la base, avec 1 000 articles et 10 000 mouvements comme avec 10 ; une prise en une transaction courte (deux ou trois lignes verrouillées).

**Constraints**: technicien : aucune page de gestion du dépôt (403), aucun prix ni « à facturer » ; texte vers l'appareil : le libellé du type seulement ; une notification qui échoue n'annule jamais un mouvement (envoi après la validation, erreur journalisée par son type) ; migrations compatibles (D-071) ; frontières des couches vérifiées (`tests/test_boundaries.py`) ; CSP inchangée ; français simple ; en parallèle : F6 (session F4, écrans du terrain : fusionner `main` souvent et garder les deux côtés), F8 (session look C, qui prend l'en-tête de `base.html` : une ligne de menu par branche, rien d'autre), T4 ; F14 (PR 48) : `notifications.0005_maintenance` avant `0006_stock`.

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

`stock` se place au-dessus d'`interventions` et de `worksites` et sous `notifications` : il lit `core`, `accounts`, `interventions` et `worksites` ; il n'importe ni `staff`, ni `exports`, ni `intake`, ni `chat`, ni `maintenance`, ni `notifications` ; aucune app du dessous ne l'importe (`tests/test_boundaries.py`, nouvelle entrée `FORBIDDEN`, et `"apps.stock"` ajouté aux listes des apps du dessous). `notifications` ne le lit que par `apps/stock/notify.py` (`STOCK_DOORS`) ; la colonne `stock_article` des notifications nomme le modèle par sa chaîne `"stock.Article"`, sans import.

- `apps/stock/notify.py` : `register(event, fn)`, `taken(event)`, `low(event)` ; événements portés par deux petites classes de données (`Taken`, `Low` : nombres et textes déjà composés, identifiants), jamais les objets du modèle. Appelés par `transaction.on_commit` après la validation du mouvement : une erreur d'un auditeur est journalisée (son type seulement) et n'annule rien (FR-025). `NotificationsConfig.ready()` inscrit `apps/notifications/stock.py`.
- Points d'extension, code seulement (aucune migration) :
  - `apps/interventions/extensions.py` : `register_field_action(maker)` et `field_actions(request, intervention)` (liens ajoutés au menu « Saisies de l'intervention » de la fiche du terrain, juste après « Matériel ») ; `register_material_listener(listener)` et `material_removed(line, actor)`, appelé par `fieldwork.remove_material` dans sa transaction, après le retrait de la ligne (un auditeur qui lève fait échouer le retrait, comme ceux du planning). `use()` couvre aussi ces deux registres (tests).
  - `apps/worksites/extensions.py` (nouveau) : `register_sheet_box(maker)` et `sheet_boxes(request, worksite, *, office)` ; la vue de la fiche d'un chantier les rend à la fin de l'onglet « Étapes » (classe `Box` réutilisée d'`interventions.extensions`).
- `StockConfig.ready()` inscrit l'action « J'ai pris au dépôt » (seulement quand l'intervention est ouverte et le compte va sur le terrain), l'auditeur du retrait d'une ligne et l'encadré « Matériel pris au dépôt ».
- Liens par nom de route seulement : menu de `core/templates/base.html` (`stock:index` au bureau, après « Employés » ; `stock:take` au terrain, après « Chantiers »), tuile « Dépôt » et onglet « Dépôt » de Paramètres dans `core/sections.py` (`stock:index`, `stock:take`, `stock:settings`) : liste fermée `STOCK_LINKS` de `tests/test_boundaries.py`. La tuile du bureau et celle du terrain portent le même nom : `quick_links` n'en garde qu'une par nom, la première (la liste du bureau pour qui fait les deux).

### Prise (`apps/stock/services.take`, R2, R3)

1. Renvoi : un mouvement porte déjà ce jeton → rien de plus (même personne et même article), sinon refus « Ce formulaire a déjà servi » (message de la V1).
2. Quantité contrôlée (R8) ; article lu sans verrou (nom, unité, archivé).
3. Une transaction : pour une intervention, `fieldwork.add_material(intervention, actor, token, quantity, unit, label=nom)` verrouille l'intervention parmi celles affectées à la personne (sinon 404), refuse une intervention fermée et crée la ligne ; pour un chantier, verrou de la ligne du chantier parmi ceux que la personne voit, puis état relu (« En préparation » ou « En cours », sinon refus) ; puis verrou de l'article (`select_for_update`), refus s'il est archivé, stock avant et après, mise à jour du stock et de la version, mouvement « Prise » (quantité négative, unité et stock après, intervention et ligne, ou chantier, jeton).
4. Après la validation : `notify.taken` si le réglage est actif ; `notify.low` si le stock passe du dessus du seuil au seuil ou en dessous (sans seuil : de 0 ou plus à moins de 0), calcul fait sous le verrou (R6).

Ordre des verrous, partout : intervention, puis chantier, puis article (le retrait d'une ligne verrouille déjà l'intervention avant que l'auditeur verrouille l'article : aucun interblocage, R2).

### Annulation (R4)

- « Mes prises du jour » : prises de la personne depuis minuit (heure suisse), non annulées.
- Prise d'une intervention : `fieldwork.remove_material(intervention, line_id, actor)` (refus de la V1 si la ligne fait partie d'un passage signé, si l'intervention n'est plus ouverte, ou si elle n'est plus affectée) ; l'auditeur inscrit (`material_removed`) trouve la prise de cette ligne, verrouille l'article et note « Prise annulée » (quantité remise, stock après). Le même auditeur sert au retrait depuis l'écran « Matériel » : un seul chemin.
- Prise d'un chantier ou sans rien : verrou de l'article et de la prise, « Prise annulée ».
- Une prise ne s'annule qu'une fois (contrainte unique sur la prise annulée) ; les corrections du bureau (`corrections.py`) n'appellent pas l'auditeur : le stock ne change pas (D-292).

### Entrées, inventaires, articles (R5)

- Entrée : verrou de l'article, stock + quantité, mouvement « Entrée » (note facultative). Jamais d'alerte (le stock monte).
- Inventaire : version de l'article lue à l'ouverture de l'écran ; sous le verrou, version différente → refus « Le stock a changé pendant votre saisie » avec le nouveau stock ; sinon écart = compté − stock, stock = compté, mouvement « Inventaire » (écart, compté), alerte possible (R6).
- Article : création avec le mouvement « Stock de départ » ; modification avec version (refus si périmée), journal ancien et nouveau ; archivage et réactivation (jamais de suppression) ; famille : création, renommage, retrait seulement si elle ne contient aucun article.

### Notifications (`apps/notifications/stock.py`, R6)

- `STOCK_TAKEN` (« Prise au dépôt ») : pour chaque compte Direction actif sauf l'auteur, une ligne non lue par personne, reprise tant qu'elle n'est pas lue (nombre + 1, « 3 prises au dépôt », heure remise à maintenant), créée sinon ; sous un verrou consultatif de transaction (`LOCK_NAMESPACE`, 2) qui sérialise les regroupements, avec un index unique partiel en filet de sûreté ; un envoi à l'appareil par prise, après la validation ; lien : « Mouvements ».
- `STOCK_LOW` (« Stock à racheter ») : pour chaque compte Direction actif, auteur compris (`actor=None`) ; « À racheter : Joint 40 mm, 4 pce » ou « Stock négatif : Joint 40 mm, −2 pce » ; colonne `stock_article` ; lien : fiche de l'article (bureau).
- Le service des notifications reste le seul créateur (D-216) : `notify(…, stock_article=…)` et `notify_stock_taken(event)` dans `apps/notifications/services.py`.

### Écrans

- Bureau, liste (`stock/index.html`) : barre de la liste (« Dépôt », « Nouvel article », « J'ai pris » pour qui va sur le terrain, liens « Familles » et « Mouvements »), recherche en tête (la recherche du haut s'efface, comme « Employés », D-140), filtres en contrôle segmenté avec leur nombre (« Tous », « À racheter », « Stock négatif », « Archivés »), rangées au style « Employés » (s1-16) regroupées par famille : pastille d'icône, nom, « Famille · emplacement », stock et unité, pastille « À racheter » (`--warn`) ou « Stock négatif » (`--late`), chevron ; 50 par page.
- Bureau, fiche (`stock/article.html`) : carte de l'article (nom, famille, emplacement, stock en grand, unité, seuil, état), actions (« Entrée », « Inventaire », « Modifier », « Archiver » ou « Réactiver »), mouvements par pages de 50 (jour et heure, type, quantité signée, stock après, personne, intervention ou chantier, note).
- Bureau : formulaires d'article, d'entrée et d'inventaire (`stock/form.html`), familles (`stock/families.html`), mouvements (`stock/movements.html`, filtres par type, par chantier depuis l'encadré), Paramètres › Dépôt (`stock/settings.html`, onglet de Paramètres).
- Téléphone, « J'ai pris au dépôt » (`stock/take.html`, s1-07 et s1-08) : recherche (au moins deux lettres, résultats en cartes : nom, famille et emplacement, « Reste 8 pce »), familles en boutons quand la recherche est vide, quantité (clavier décimal) avec l'unité de l'article choisi, « Pour » (interventions ouvertes de la personne, chantiers ouverts, « Rien de précis »), « Enregistrer la prise » ; puis message de confirmation et « Mes prises du jour » avec « Annuler ». Sans script, la recherche est un formulaire GET ; avec HTMX, les résultats se remplacent pendant la frappe (`hx-sync="this:replace"`).
- Fiche d'un chantier : encadré « Matériel pris au dépôt » (dix dernières prises non annulées : quantité, unité, article, personne, jour ; nombre total) ; « J'ai pris au dépôt » pour l'équipe ; « Voir les prises » pour le bureau (mouvements filtrés par ce chantier).
- Fiche d'une intervention au téléphone : « J'ai pris au dépôt » dans le menu des saisies, juste après « Matériel ».

### Migrations et retour arrière (R10)

- `stock.0001_initial` : tables nouvelles (clés vers `accounts.User`, `interventions.Intervention`, `interventions.MaterialLine`, `worksites.Worksite`, en `PROTECT`).
- `notifications.0006_stock` (après `0005_maintenance` de F14) : `AlterField kind` (choix), `RemoveConstraint` et `AddConstraint` des types valides, `AddField stock_article` (à vide permis, `SET_NULL`), `AddConstraint` unique partielle (destinataire, type « prises », non lue).
- Retour arrière : `fildeau rollback` seul ; la version d'avant ignore les tables et la colonne nouvelles ; ses écrans n'ont ni menu ni tuile « Dépôt » ; les notifications des nouveaux types s'affichent sans lien.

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
├── quantities.py                 # lecture et contrôle des quantités (R8)
├── services.py                   # articles, familles, prise, annulation, entrée, inventaire, réglage
├── queries.py                    # liste, filtres et nombres, recherche, cibles du terrain, prises du jour, encadré
├── forms.py                      # ArticleForm, FamilyForm, EntryForm, CountForm, TakeForm, SettingsForm
├── notify.py                     # point d'appel vers notifications (Taken, Low)
├── hooks.py                      # inscriptions auprès d'interventions et de worksites
├── views.py, views_field.py, urls.py
├── migrations/0001_initial.py
└── templates/stock/              # index, _row, article, form, families, movements, settings, take, _results, _today, _sheet_box, _field_action
apps/interventions/extensions.py  # field_actions, material_removed (code seulement)
apps/interventions/fieldwork.py   # remove_material appelle material_removed
apps/interventions/views_field.py, templates/interventions/field/detail.html  # actions du terrain après « Matériel »
apps/worksites/extensions.py      # sheet_boxes (nouveau)
apps/worksites/views.py, templates/worksites/detail.html  # encadrés de la fiche
apps/notifications/               # models (2 types, stock_article), services (notify, notify_stock_taken, link), stock.py, apps.py, migrations/0006_stock.py
apps/core/sections.py             # tuile « Dépôt », onglet de Paramètres, rubrique « depot »
apps/core/templates/base.html     # une ligne de menu par branche
apps/core/static/core/site.css    # section « Dépôt (F9) »
config/settings.py, config/urls.py
tests/stock/, tests/notifications/test_stock.py, tests/interventions/, tests/worksites/, tests/core/, tests/e2e/test_stock.py, tests/test_boundaries.py
docs/: decisions, threat-model, controls, architecture/overview, design/look-noir-premium.md, plans (current, backlog)
```

**Structure Decision**: monolithe Django existant, une app de plus (`apps/stock`), comme `intake`, `chat` et `maintenance`.

## Rollout

- Mise en ligne par D-078 (fusion automatique, CI verte de `main`) ; migrations additives, la version en service continue pendant la migration ; aucune étape serveur (pas de minuteur, pas de proxy).
- Séquence avec F14 (PR 48, armée le 19.12.2026) : `notifications.0006_stock` dépend de `0005_maintenance` ; la migration des notifications s'écrit après la fusion de `main` qui contient F14. Si F14 n'était pas encore fusionnée au moment de la PR, F9 attend sa fusion (le parent l'a ordonné ainsi) ; contrainte des types : garder ceux de F5 et de F14.
- F8 : l'en-tête de `base.html` lui est réservé ; F9 n'ajoute qu'une ligne de menu dans chaque branche et fusionne `main` dès que F8 y est (garder les deux côtés : « Documents » puis « Dépôt »).
- F6 : écrans du terrain partagés (fiche de l'intervention, chantier) ; fusionner `main` souvent, garder les deux côtés.
- Retour arrière : `fildeau rollback` seul.

## Complexity Tracking

Aucune violation de la constitution à justifier.
