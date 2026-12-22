# Implementation Plan: Chantiers

**Branch**: `f5-chantiers` (lot F5 ; dossier `specs/011-chantiers/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/011-chantiers/spec.md` (clarifiée : D-220 à D-224)

## Summary

Une application `worksites` au-dessus du planning tient les chantiers : fiche (client et lieu du répertoire, devis réservé au bureau, responsable, équipe par défaut, photo), étapes numérotées et datées avec leur équipe, fin et réouverture avec historique, photos par étape, observations, plans et documents choisis par le bureau (jamais ceux qui portent des prix), annulation et référence de facture. Dates, état et avancement se calculent des étapes. Le planning, l'accueil, le tableau de bord et « À facturer » lisent les chantiers par un seul fournisseur inscrit au démarrage dans `apps/interventions/sites.py` (barres vertes, « Sur chantier », cartes « Étape n sur N », compteurs et blocs), sans migration dans `interventions`. Les retards se calculent à l'affichage ; la Direction en est notifiée une fois par étape et par date de fin, par un contrôle ajouté à la passe de la minute du lot F2 (type `worksite_late`, migration `notifications/0004` compatible), sans nouvelle tâche du serveur.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: aucune nouvelle (Pillow et la chaîne des photos déjà là, `apps/interventions/photos.py`).

**Storage**: PostgreSQL 18 ; migration `worksites/0001_initial` (créations seulement) et `notifications/0004` (champ facultatif, choix, contrainte du type refaite), compatibles avec la version en service (D-071 ; contrôle partagé `apps/core/migration_safety.py`). Aucune migration dans `interventions`, `directory`, `accounts`, `core` ni `staff`. Fichiers sous `MEDIA_ROOT/chantiers/photos/` et `MEDIA_ROOT/chantiers/documents/`.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère (règles pures ; intégration ; droits négatifs par rôle et par adresse ; fuite du devis cherchée dans chaque réponse du terrain ; concurrence de deux fins et de deux passes ; migration) ; Playwright pour trois des cinq critères du lot (planning et onglet de chaque intervenant, rappel sans photo, « À facturer » ; retard et prix par les tests d'intégration), axe (bureau 1280 × 800, téléphone 390 × 844) et aucun défilement horizontal à 320 px.

**Target Platform**: serveur Linux (image distroless) ; navigateurs de bureau et mobiles récents.

**Project Type**: application web serveur (rendu HTML, HTMX seulement là où il sert déjà).

**Performance Goals**: liste et compteurs en nombre fixe de requêtes, quel que soit le nombre de chantiers (une requête annotée) ; deux requêtes de plus par page du planning et de l'accueil (étapes de la période avec leurs équipes ; étapes actives de leurs chantiers pour « Étape n sur N »), quel que soit leur nombre, et, pour la semaine et l'accueil du technicien, trois de plus (horaires et jours fermés) seulement s'il a une étape dans la période ; pastilles du menu : une seule requête pour « À planifier » et « À reprogrammer » ; passe de la minute : aucune requête avant 7 h, sinon une seule quand aucune étape n'est à signaler (le jour ouvré ne se lit qu'ensuite) (revue du plan).

**Constraints**: CSP stricte (aucun style ni script en ligne ; barre d'avancement en `<progress>`) ; classes nouvelles préfixées `ws-`, aucune classe partagée renommée ; déploiement sans coupure (D-071) ; la ligne `RESULT notifications …` de la passe ne change pas (`deploy/bin/fildeau.py`) ; aucune donnée réelle ni nom du client dans le dépôt, les tests ou les captures ; un technicien ne voit jamais le devis, un document à prix, l'état de facturation ni le journal.

**Scale/Scope**: quelques dizaines de chantiers par an, une dizaine d'intervenants ; 22 adresses nouvelles (`contracts/routes.md`) ; 9 pages existantes retouchées (accueil et tableau de bord, semaine, jour, mois, planning et semaine du terrain, « À facturer », notifications, menu).

## Constitution Check

- **Sécurité par défaut** : chaque vue déclare sa politique ; filtre par objet sur toute page et tout fichier d'un chantier (404) ; geste visible mais interdit : 403 ; devis, documents à prix ou non choisis, facturation et journal jamais dans le contexte d'une page du terrain ; notification sans nom, adresse ni prix. ✅
- **Données réelles et migrations** : migrations additives vérifiées par le contrôle partagé CI/déploiement ; rien de supprimé (retraits doux) ; seuls les fichiers retirés sont effacés, comme les pièces jointes. ✅
- **Frontières** : `worksites` lit `interventions`, `directory`, `accounts`, `core` ; aucune couche du dessous ne l'importe ; `notifications` (dernière couche) l'importe ; `tests/test_boundaries.py` étendu. ✅
- **Tests d'abord pour les règles** : état, avancement, segments, jour ouvré, numéro, retard une seule fois ; négatifs pour les droits et les fuites. ✅
- **Exploitation** : aucune nouvelle tâche du serveur ; une erreur du contrôle des retards fait sortir la passe avec le code 3, après les urgences ; le script du serveur garde à part l'heure du dernier contrôle réussi et `watch` alerte sous le motif « chantiers » après 10 minutes, sans fausser le motif « notifications » (D-273 ; étape « fichiers » faite par la session principale) ; procédures dans le runbook. ✅
- **Look** : s1-13, s1-07 (maquettes qui priment), s1-16 pour les listes, s1-10 dessinée comme s1-08 ; planches côte à côte. ✅
- **Simplicité** : pas d'état stocké, pas de table d'historique (le journal), un seul registre, pas de tâche du serveur. ✅

## Design

### Couches et registre (D-225, research.md R1)

`apps/interventions/sites.py` (nouveau) définit ce que le planning sait d'un chantier, sans importer `worksites` :

- `SiteSpan` : une étape active, non annulée, sur la ligne d'un intervenant (clé, intervenant, début, fin, titre « Chantier <nom> – <étape> », rue, adresse de la fiche, numéro, position et total, segments, retard) ;
- `OfficeSites` : nombre de chantiers en cours et adresse de la liste filtrée, nombre de chantiers à facturer, et les blocs (`extensions.Box`) « Échéances chantiers », « Chantiers en cours (n) » et « Chantiers terminés (n) » ;
- `FieldSites` : nombre de chantiers de la personne avec une étape aujourd'hui et adresse de sa liste ;
- `register(provider)`, `provider()`, `use(provider)` (tests) ; sans fournisseur, un fournisseur vide : rien ne change pour 002.

`apps/worksites/apps.py` inscrit son fournisseur (`apps/worksites/provider.py`) au démarrage.

### Chantiers (`apps/worksites`, data-model.md)

- `models.py` : `WorksiteCounter`, `Worksite`, `Step`, `Photo`, `Observation`, `Document` ; `WorksiteQuerySet.with_progress(today)` et `StepQuerySet.active()`.
- `states.py` (règles pures) : état du chantier et de l'étape, avancement, segments, libellés (« Étape 2 sur 3 », « Dates à fixer ») ; seul juge de l'état et du retard : liste, filtres, compteurs et blocs filtrent en Python (revue, R4).
- `access.py` : `worksites_visible_to(user)`, `can_act_on_step(user, step)`, `can_remove(user, item)` (D-221), `field_documents(user, worksite)` (seul choix des documents du terrain : onglets, nombres, fichier ; revue, R4).
- `services.py` : création (numéro « CH-AAAA-NNN », D-222), modification, étapes (ajout avec l'équipe par défaut copiée, modification, retrait doux), fin (une seule, sous verrou de l'étape) et réouverture, annulation et réactivation, référence de facture (D-224) ; chaque geste au journal dans la même transaction.
- `files.py` : photos (contrôle, réduction, vignette), documents (contrôle, drapeaux), retrait doux et effacement du fichier après la validation ; photo du chantier. Réponses des fichiers par `apps/core/uploads.py` `private_file` et `apps/interventions/photos.py` `thumbnail_response`, aussi utilisées par les pièces jointes (revue, R5).
- `late.py` : retard d'une étape, `claim_newly_late(today)` (research.md R4), comparé à `states.step_state` par un test de parité.
- `provider.py` : étapes d'une période (une requête, équipes préchargées), chiffres et blocs du bureau, compteur du terrain.
- `forms.py`, `views.py`, `views_files.py`, `urls.py`, `converters.py` ; gabarits `templates/worksites/…`.
- `management/commands/seed_demo_worksites.py` (research.md R9).

### Planning, accueil, tableau de bord (interventions, sans migration ; research.md R5, R6)

- `planning.py` : `site_days(start, end, open_days)` (jours occupés d'une étape, D-271 : jours d'ouverture moins jours fermés, à partir des jours ouvrés de la période lus une fois par page) ; `Bar.site` (facultatif) ; `_bars` place les barres des interventions et des étapes ensemble ; `office_week` lit les étapes de la semaine ; `worker_week` ajoute les étapes du jour (`Day.sites`) et les jours qui n'ont que des étapes ; `worker_lists` : étapes d'aujourd'hui, à venir (prochain jour occupé) et en retard (en tête de « Pas encore terminées », D-272).
- `availability.py` : `lines_for(…, sites=())` ; une ligne « Sur chantier · titre » par étape et plus jamais « Disponible » ce jour-là.
- `agenda.py` : `MonthDay.on_site` (repères et phrase) ; `day()` passe les étapes du jour à `lines_for`.
- `absences.py` : `planning_alerts` ajoute, après « Planifier », une alerte sans blocage par intervenant affecté et par étape qui occupe un jour du rendez-vous (jours occupés, registre `sites` ; D-275, revue R7).
- `views_planning.py` : l'accueil du bureau prend `OfficeSites` (compteurs D-220, blocs) ; l'accueil du terrain prend `FieldSites` et les étapes d'aujourd'hui et à venir ; `views_field.py` : semaine du terrain ; `views_billing.py` : bloc « Chantiers terminés (n) » de « À facturer ».
- `context_processors.py` : `nav_to_reschedule` (objet paresseux, bureau seulement) pour le nombre rouge de « Interventions » ; les deux pastilles viennent d'une seule agrégation paresseuse : une requête par page du bureau, comme aujourd'hui (`tests/core/test_shell.py:185`).
- Gabarits : `home.html`, `_home_phone.html`, `planning/_week.html`, `planning/day.html`, `planning/month.html`, `field/_week.html`, `billing/to_invoice.html`, et un gabarit de carte verte (`interventions/field/_site_card.html`) qui ne lit qu'un `SiteSpan`.

### Retards et notification (D-223, research.md R4)

- `apps/notifications/models.py` : `Kind.WORKSITE_LATE`, `KINDS` (cible `TO_WORKSITE`), champ `worksite` ; migration `0002`.
- `apps/notifications/services.py` : `notify(…, worksite=None)` (numéro du chantier dans le texte) ; `link` vers la fiche si elle est encore visible ; `rows` sans détail pour un chantier non visible ; `apps/notifications/push.py` : numéro du chantier dans la charge des appareils.
- Lecteurs d'abord (D-270) : PR préparatoire, avant ce lot, qui fait passer les quatre lectures directes du type (`Notification.info`, `link`, `push_text`, `deliver`) par une seule fonction tolérante : texte enregistré, aucun lien, jamais urgent, rien vers les appareils ; `notify()` reste stricte.
- `apps/notifications/worksites.py` (nouveau) : `notify_late_steps(now)` ; ordre : heure, étapes à signaler (`exists()`), jour ouvré, comptes de la Direction (aucun : rien de marqué, D-274), prise et messages dans une transaction à l'intérieur du `push.deferred()` de la commande.
- `notifications_tick` : second bloc après celui du lot F2 ; ligne `RESULT worksites …` ; code 3 si le contrôle échoue (D-273).
- `deploy/bin/fildeau.py` (D-273) : code 3 avec la ligne des urgences = passe des urgences notée ; heure `worksites-check` notée à chaque code 0 et créée si elle manque ; motif « chantiers » de `watch` après 10 minutes ; étape « fichiers » de la session principale.

### Écrans (D-229, research.md R8)

- Liste `/chantiers/` (s1-16) : bureau (recherche, filtres, « Nouveau chantier ») et terrain (ses chantiers) dans le même gabarit.
- Fiche (s1-10 dessinée comme s1-08) : même gabarit au bureau et au téléphone ; panneau du bureau rendu seulement pour le bureau, à partir d'un contexte construit seulement pour lui.
- Formulaires : chantier, étape, photos, observation, document ; page de rappel « sans photo ».
- Menu, onglet « Chantiers » du téléphone, tuiles « Chantiers » de l'accès rapide : `worksites:list` (FR-073) ; `apps/core/sections.py` (section « chantiers » retirée de `SOON` et de `FOR_EVERYONE`, `TAB_COUNTS` de `billing:to_reschedule`) ; route « Bientôt » des chantiers retirée de `apps/core/urls_soon.py`.

### Droits (D-221, D-228, research.md R3)

Politiques par adresse dans `contracts/routes.md`. Les tests négatifs couvrent, pour chaque adresse nouvelle : anonyme (302), technicien hors équipe (404), technicien de l'équipe sur un geste du bureau (403), technicien d'une autre étape sur « Terminer » (403), et la recherche, dans chaque réponse servie au technicien, du montant, de la référence du devis, du nom d'un document à prix et des mots « À facturer » et « Facturé ».

## Project Structure

### Documentation (this feature)

```text
specs/011-chantiers/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md, tasks.md
├── contracts/routes.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
apps/worksites/
├── apps.py            # ready() : fournisseur des chantiers pour le planning
├── models.py          # WorksiteCounter, Worksite, Step, Photo, Observation, Document
├── migrations/0001_initial.py
├── states.py          # règles pures : état, avancement, segments, libellés
├── access.py          # visibilité et gestes permis
├── services.py        # gestes du bureau et du terrain, journal
├── files.py           # photos, documents, photo du chantier
├── late.py            # retards, prise des étapes à signaler
├── provider.py        # SiteSpan, OfficeSites, FieldSites
├── converters.py, forms.py, views.py, views_files.py, urls.py
├── management/commands/seed_demo_worksites.py
└── templates/worksites/…
apps/interventions/sites.py (nouveau), planning.py, agenda.py, availability.py, views_planning.py, views_field.py, views_billing.py, context_processors.py, gabarits de l'accueil, du planning, du terrain et de « À facturer »
apps/notifications/models.py, migrations/0002_…, services.py, worksites.py (nouveau), management/commands/notifications_tick.py, gabarits de la liste
apps/core/sections.py, urls_soon.py, uploads.py (`private_file`), policies.py (docstring), templates/base.html, static/core/site.css
apps/interventions/photos.py (`thumbnail_response`), views_attachments.py (aides partagées)
deploy/bin/fildeau.py (code 3, heure `worksites-check`, motif « chantiers »)
config/settings.py, config/urls.py
tests/worksites/…, tests/interventions/…, tests/notifications/…, tests/core/…, tests/ops/test_notifications.py, tests/e2e/test_worksites.py, tests/test_boundaries.py, tests/test_access_inventory.py
docs/project/decisions.md, docs/security/threat-model.md, docs/security/controls.md, docs/design/look-noir-premium.md, docs/operations/runbook.md, docs/plans/backlog.md, docs/plans/current.md, docs/architecture/overview.md
```

**Structure Decision**: monolithe Django existant ; une app de plus, au niveau de `staff`, `intake` et `exports`.

## Rollout

Deux PR, dans l'ordre (D-270) : d'abord la PR préparatoire des notifications (lecture tolérante d'un type inconnu), fusionnée et mise en ligne ; puis la PR du lot, branche mise à jour avec `main`. Fusion automatique (D-078) puis déploiement sans coupure : la migration crée les tables ; l'ancienne version les ignore ; la contrainte du type de notification accepte les anciens types. Avant d'activer la fusion automatique du lot, une seule lecture (`gh run list`) confirme que le déploiement de `main` qui contient la PR préparatoire a réussi. Le contrôle des retards démarre avec la passe de la minute de la nouvelle version (même minuteur) ; le motif « chantiers » de la surveillance arrive par une étape « fichiers » de la session principale (D-273), avant ou après la mise en ligne : sans lui, une panne des retards allume le motif « notifications » (texte imprécis, jamais muet) ; les procédures (lecture de `RESULT worksites …`, code 3, motif, étape « fichiers ») vont dans le runbook et à la session principale. Retour arrière : l'ancienne version (tolérante une fois la PR préparatoire en service) ignore les tables nouvelles et montre une notification de retard avec son texte enregistré, sans lien ; la cloche ne compte que des lignes et ne lit pas le type.

## Complexity Tracking

| Ajout | Pourquoi | Plus simple écarté parce que |
|---|---|---|
| Registre `apps/interventions/sites.py` | le planning ne peut pas importer `worksites` | importer `worksites` dans `interventions` : frontières cassées |
| Modèles `Photo` et `Document` propres | `Attachment` exige une intervention | le réutiliser : migration de `interventions` |
| Migration `notifications/0004` | type nouveau et lien vers le chantier | texte seul sans lien : notification inutilisable au téléphone |
| PR préparatoire des notifications (D-270) | la version précédente doit lire le type nouveau après un retour arrière (D-071) | une seule PR : la version précédente, intolérante, échouerait sur la liste des notifications |

## Revue technique GStack (plan-eng-review, 19.12.2026)

Cible fixe : `specs/011-chantiers/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md` et `tasks.md`), nommée dans l'appel de la revue. Fichier de rapport : ce plan. Consigne du lot (session principale, 19.12.2026) : JP injoignable, l'agent prend les options recommandées et les consigne ; chaque choix ci-dessous est une décision automatique autorisée, « à valider au premier usage ».

### Préparation

- Contexte du « brain » : vide (aucun résumé produit ni décision récente). Aside absent (`NEEDS_ASIDE`) : recherches par l'outil WebSearch de l'hôte (trois requêtes, résultats traités comme non fiables, sources citées au Step 0).
- Design doc et plan CEO : aucun (`No design doc found`, `No CEO plan found`). **D1** (offre de /office-hours, préférence automatique) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : la spécification, ses cinq clarifications (D-220 à D-224), le backlog et le message de la session principale tiennent lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours.
- Leçons antérieures (10 chargées) : **Prior learning applied: plan-reality-number-receipts (confidence 8/10, from 2026-12-18)** : chaque nombre des lignes `REALITY` porte sa propre preuve.
- Historique des chemins touchés : F2 (`d257a0e`, `68952f3`), accueil du téléphone par rôle (`7d9ac86`, D-119), look D des urgences (`39a17bf`, `a6f0d4c`, fusionné dans `main` en `e5bd495` pendant la revue) ; aucun retour arrière. La branche part de `d9effb4` : `main` sera fusionné avant le code (conflits attendus seulement dans `site.css` et `decisions.md`, deux côtés gardés).

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Une couche du dessus lue par le planning | registre des jours fermés (`register`, `closed_days`, `use`) | `apps/interventions/closures.py:37`, `apps/interventions/closures.py:44`, `apps/interventions/closures.py:57` |
| Encadrés d'une page du planning | `extensions.Box`, `register_detail_box` | `apps/interventions/extensions.py:106`, `apps/interventions/extensions.py:117` |
| Barres continues de plusieurs jours, jours montrés | `_bars`, `office_week` | `apps/interventions/planning.py:243`, `apps/interventions/planning.py:387` |
| Lignes du jour (« Fermé », « Disponible ») | `availability.lines_for` | `apps/interventions/availability.py:129` |
| Repères du mois, jour | `agenda.month`, `agenda.day` | `apps/interventions/agenda.py:203`, `apps/interventions/agenda.py:309` |
| Listes de l'accueil du technicien | `worker_lists` (aujourd'hui, à venir, pas terminées) | `apps/interventions/planning.py:468` |
| Chiffres du bureau | `summary()` | `apps/interventions/planning.py:494` |
| Pastille paresseuse du menu | `shell()` | `apps/interventions/context_processors.py:18` |
| Photo contrôlée, réduite sans EXIF ni GPS, vignette | `check_file`, `photos.reduce`, `photos.thumbnail` | `apps/core/uploads.py:130`, `apps/interventions/photos.py:249`, `apps/interventions/photos.py:300` |
| Fichier privé servi après contrôle | `views_attachments.serve`, `thumb` | `apps/interventions/views_attachments.py:55`, `apps/interventions/views_attachments.py:73` |
| Notification, envoi différé de la passe | `services.notify`, `push.deferred` | `apps/notifications/services.py:60`, `apps/notifications/push.py:232` |
| Comptes de la Direction | `direction_accounts()` | `apps/notifications/services.py:51` |
| Passe de la minute et sa surveillance | `notifications_tick`, `check_notifications` | `apps/notifications/management/commands/notifications_tick.py:27`, `deploy/bin/fildeau.py:1730`, `deploy/bin/fildeau.py:1436` |
| Contrôle des migrations | `migration_problems` | `apps/core/migration_safety.py:83` |
| Base protégée pour les données fictives | `refuse_if_protected` | `apps/core/guards.py:23` |

**Changements minimaux** : tout le contenu du lot est demandé par le backlog (`docs/plans/backlog.md:253`) et par la session principale (écrans des maquettes qui priment, règles du lot) ; aucune coupe proposée.

**Complexité** : environ 70 fichiers touchés [estimated] et au moins 14 classes nouvelles [estimated] (six modèles, `SiteSpan`, `OfficeSites`, `FieldSites`, formulaires) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (WebSearch, trois requêtes) :
- Prise unique sous verrou : `select_for_update(skip_locked=True)` dans une transaction **[Layer 1]** ; pièges relevés : verrou seulement dans un bloc atomique, une seconde prise ne voit pas les lignes verrouillées (c'est le but). Sources : https://d3banjan.github.io/blog/2025-09-06-django-queue-pessimistic-locking, https://code.djangoproject.com/ticket/33516, https://lukeplant.me.uk/blog/posts/double-checked-locking-with-django-orm/
- Nouveau choix d'un champ, contrainte refaite, retour arrière : développer puis contracter ; une version ancienne qui lit une valeur inconnue empêche le retour arrière **[Layer 1]**, d'où D-270. Sources : https://adamj.eu/tech/2025/05/03/django-choices-change-without-migration/, https://posthog.com/handbook/engineering/safe-django-migrations.md, https://dev.to/codereviewdoctor/22-of-django-websites-can-t-roll-back-prod-thanks-to-these-2-mistakes-4cln
- Inscription au démarrage : `AppConfig.ready()` peut tourner plus d'une fois (tests) : inscription idempotente, aucune requête dans `ready()` **[Layer 1]**. Source : https://docs.djangoproject.com/en/5.2/ref/applications/

**TODOS** : pas de `TODOS.md` dans le dépôt ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image, même déploiement) ; le script du serveur change si R3 l'accepte (étape « fichiers » de la session principale).

**Prémisses du plan** :

| Prémisse | Affirmation | Preuve | Verdict |
|---|---|---|---|
| P1 | le planning lit un registre sans migration dans `interventions` | `apps/interventions/closures.py:37` | vrai |
| P2 | `notifications` peut importer `worksites` | `tests/test_boundaries.py:61` | vrai |
| P3 | la ligne `RESULT notifications …` lue par le serveur ne change pas avec une ligne de plus | `deploy/bin/fildeau.py:1748` | vrai |
| P4 | une erreur du contrôle des retards fait échouer la passe et `watch` alerte (plan.md:37) | `deploy/bin/fildeau.py:1752` | vrai, mais avec un texte faux (constat 1.3) |
| P5 | « rien avant 7 h ni un jour fermé, sinon une requête » (plan.md:25) | `apps/core/working_hours.py:44` | faux dans l'ordre de research.md (constat 4.1) |
| P6 | « une requête de plus par page du planning » (plan.md:25) | `specs/011-chantiers/data-model.md:76` | faux [estimated] : deux (constat 4.2) |
| P7 | liste et compteurs en une requête annotée | `specs/011-chantiers/data-model.md:37` | vrai |
| P8 | migration `notifications/0004` admise et compatible | `apps/core/migration_safety.py:83` | vrai |
| P9 | la version en service lit le type par `KINDS[...]` en deux endroits (research.md:54) | `apps/notifications/push.py:209` | incomplet : quatre (constat 1.4) |
| P10 | la cloche compte des lignes sans lire le type | `apps/notifications/services.py:90` | vrai |
| P11 | « l'ancienne version (déjà tolérante) » au retour arrière (plan.md:136) | `docs/project/decisions.md:303` | vrai seulement après la mise en ligne de T004 (constat 1.5) |
| P12 | photos réduites, sans EXIF ni GPS, par la chaîne existante | `apps/interventions/photos.py:276` | vrai |
| P13 | fichier retiré effacé après la validation, comme les pièces jointes | `apps/interventions/attachments.py:162` | vrai |
| P14 | les en-têtes des fichiers servis : « cache privé » (routes.md:44) | `apps/interventions/views_attachments.py:66` | faux : `no-store` (constat 2.2) |
| P15 | 22 adresses nouvelles | `specs/011-chantiers/contracts/routes.md:7` | vrai (lignes 7 à 28) |
| P16 | 9 pages existantes retouchées | `specs/011-chantiers/plan.md:29` | vrai (liste du plan) |
| P17 | « Intervient sur le terrain » vit dans `accounts` (équipes sans `staff`) | `apps/accounts/models.py:30` | vrai |
| P18 | une passe ne bloque pas l'autre (verrou sans attente) | `apps/notifications/urgent.py:6` | vrai (patron de F2) |
| P19 | l'accueil du technicien a déjà « Pas encore terminées » | `apps/interventions/templates/interventions/_home_phone.html:52` | vrai |
| P20 | `/chantiers/` est aujourd'hui la page « Bientôt » | `apps/core/urls_soon.py:13` | vrai |
| P21 | fuseau horaire de la règle des 7 h | `config/settings.py:231` | vrai (Europe/Zurich) |
| P22 | quelques dizaines de chantiers par an | `specs/011-chantiers/plan.md:29` | non vérifié (aucune mesure ; sans effet sur les choix en dessous de quelques milliers) |

Note : les affirmations P4, P5, P6, P9, P11 et P14 citent le texte d'avant la revue ; les lignes citées portent depuis le texte corrigé (amendements R1 à R6 et corrections sans question, plus bas).

**Reality rows** :

REALITY: premise-table finding 22 premises with receipts: 3 false (P5, P6, P14), 2 incomplete (P4, P9), 1 conditional (P11), unverified=1 (P22) specs/011-chantiers/plan.md:25
REALITY: already-done pass origin/main fetched 2026-12-19 at e5bd495: no worksites app, no F5 work; since the branch point only look-D urgent screens (39a17bf, a6f0d4c) touched site.css, notification templates and decisions.md e5bd495
REALITY: surface-check pass notifications_tick command apps/notifications/management/commands/notifications_tick.py:26; /chantiers/ soon route to replace apps/core/urls_soon.py:13; billing:to_reschedule apps/interventions/urls_billing.py:11; field:planning apps/interventions/urls_field.py:17; gh pr merge --auto --merge listed by gh pr merge --help; seed_demo_worksites and worksites routes are new apps/core/guards.py:23
REALITY: binding-decisions pass no branch decision recorded by gstack-decision-search; D-071 migrations compatible, D-078 auto-merge, D-101 worksites, D-119 phone home, D-220 to D-229 and D-270 honored; D-223 A' kept (minute pass, no new server task) docs/project/decisions.md:296
REALITY: numbers finding 22 routes [measured: routes table] specs/011-chantiers/contracts/routes.md:7; 9 pages [measured: plan list] specs/011-chantiers/plan.md:29; 1 badge query per office page [measured: test] tests/core/test_shell.py:194; 600 s watch threshold [measured] deploy/bin/fildeau.py:160; 7 h start [measured: decision] docs/project/decisions.md:296; 1280 px desktop [measured] tests/e2e/test_access.py:28; 390 px phone [measured] tests/e2e/test_access.py:24; 20 MB files [measured] apps/interventions/models.py:16; 2048 px photos [measured] apps/interventions/photos.py:40; 480 px thumbnails [measured] apps/interventions/photos.py:292; 2 planning queries instead of 1 [estimated] specs/011-chantiers/data-model.md:76; 2 tick queries on a closed day instead of 0 [estimated] apps/core/working_hours.py:44; 70 files [estimated] specs/011-chantiers/plan.md:108; 14 classes [estimated] specs/011-chantiers/plan.md:111; tens of worksites a year [estimated] specs/011-chantiers/plan.md:29
REALITY: deferred-asks pass no linked issue; parent asks covered: daily check in the minute pass with its runbook procedure sent to the main session (server step only if R3 needs one), look boards, negative rights tests, one notice per delay; Documents récents stays for F8 docs/plans/backlog.md:258
REALITY: pr-count pass no ship-policy file; two PRs by D-270 (preparatory notifications PR, then the lot), each with its own CI and review gate specs/011-chantiers/tasks.md:20
REALITY: transaction-semantics finding the minute pass is a management command, outside ATOMIC_REQUESTS config/settings.py:143: notify_late_steps must be its own atomic block inside push.deferred() like the urgent alerts apps/notifications/urgent.py:188, else on_commit starts a thread after deferred() ends and the pass reports pushed=0 apps/notifications/push.py:274
REALITY: units pass watch threshold in seconds (600 s = 10 minutes) deploy/bin/fildeau.py:160; 7 h in Swiss local time config/settings.py:231; dates are local calendar days apps/interventions/planning.py:97
REALITY: perf-table pass no timing claim in the plan, query counts only, each pinned by a test [re-measure before gate] tests/core/test_shell.py:194

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Coupes : aucune proposée (A ci-dessus) ; aucune question de coupe.
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement (recommended) — `apps/worksites` en modules par savoir (`models`, `states`, `access`, `services`, `files`, `late`, `provider`, `forms`, `views`, `views_files`, `urls`, `converters`), `apps/interventions/sites.py`, `apps/notifications/worksites.py` : chaque module se teste seul, comme les lots F2 et F4 ; B) Smaller arrangement — `late` et `provider` dans `services`, `views_files` dans `views` : environ trois fichiers de moins, mêmes fonctions, contrats et corrections, mais des modules plus longs qui mêlent droits, requêtes et règles. Pending remedies not decided here: R1 à R6. Note: options differ in kind, not coverage — no completeness score. Décision automatique → **A) Original arrangement**.

**Scope record** : feature answers: none (aucune coupe) ; structure: A + D2 (auto-decided) ; accepted scope: US1 à US7, FR-001 à FR-075 de la spécification ; pending remedies: R1 à R6 (décidés ci-dessous).

**C. Constats du Step 0** : No issues found (les écarts relevés par les prémisses sont traités dans les sections 1 à 4). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** : (A, retenue) un registre dans `interventions` (`sites.py` : `SiteSpan`, `OfficeSites`, `FieldSites`, un fournisseur inscrit par `worksites`) ; (B) un protocole générique d'éléments de calendrier, sans que le planning sache ce qu'est une étape. Esquisse de B : `CalendarItem(worker, start, end, label, url, css, template)`, `register_items(source)`, `items(start, end, worker=None) -> list[CalendarItem]`, `register_home_box(maker)` (corps `not implemented`). B cache moins : la carte « Étape n sur N » et ses segments (s1-07), le compteur « Chantier » et les blocs du tableau de bord reviendraient par des gabarits et des options du protocole ; A cache les requêtes, les états et les droits des chantiers derrière trois appels. Retenue : A (interface plus profonde pour ce besoin ; un second fournisseur, s'il vient, pourra généraliser).

**Drapeaux** : (2) fuite d'information — les jours d'une étape décidés par chaque écran → R1 ; (8) liste tenue à la main — état et retard écrits deux fois → R4, et `FOR_EVERYONE` qui doit rester inclus dans `SOON` → constat 2.3 ; (6) deux façons — en-têtes des fichiers privés → R5 ; (7) internes importables — `tests/test_boundaries.py` interdit aux couches du dessous d'importer `worksites` (T002) ; (1), (3), (4), (5) : rien.

**Constats** :

1. [CRITICAL] (confidence: 8/10) `specs/011-chantiers/research.md:65` — « une étape couvre ses jours entiers montrés ; un jour fermé n'est jamais ajouté » contre `specs/011-chantiers/spec.md:150` « le jour reste « Fermé » » : un jour férié d'un jour ouvert est montré (`apps/interventions/planning.py:387`, `week.shown = [day for day in week.days if day.weekday() in opened or day in busy]`) et rien ne dit si le jour, le mois, la semaine du technicien et le compteur « Chantier » le comptent ; cinq écrans, cinq lectures possibles → R1.
2. [INFORMATIONAL] (confidence: 8/10) `apps/interventions/planning.py:473` — `current = mine.filter(appointment_start_date__lte=day, appointment_end_date__gte=day)` : le patron que reprend l'accueil (FR-023) ne garde que le jour et la suite ; une étape finie hier et non terminée disparaît de l'accueil, alors que FR-030 veut « En retard » sur les cartes du technicien → R2.
3. [INFORMATIONAL] (confidence: 8/10) `deploy/bin/fildeau.py:1752` — `if result.returncode != OK or not outcome:` : toute sortie en erreur de la passe empêche sa note (`deploy/bin/fildeau.py:1757`) ; un échec du contrôle des retards allume le motif « notifications » avec le texte « l'alerte au bureau des urgences sans réponse ne part plus » (`deploy/bin/fildeau.py:1456`) et le garde allumé, alors que les urgences sont parties → R3.
4. [INFORMATIONAL] (confidence: 9/10) `apps/notifications/push.py:209` — `(device, payload_for(note), KINDS[note.kind].urgent)` : la PR préparatoire (D-270, T004) nomme trois lectures directes du type (`apps/notifications/models.py:183`, `apps/notifications/services.py:134`, `apps/notifications/push.py:82`), pas cette quatrième, alors que D-270 promet « jamais urgent, rien vers les appareils » (`docs/project/decisions.md:303`). Correction factuelle, sans question : une seule fonction tolérante lue par les quatre ; `notify()` (`apps/notifications/services.py:69`) reste stricte ; preuve à la vraie frontière (ligne d'un type inconnu insérée après retrait de la contrainte du type dans la transaction du test : liste, page, appareils).
5. [INFORMATIONAL] (confidence: 7/10) `specs/011-chantiers/plan.md:136` — « l'ancienne version (déjà tolérante) » n'est vrai qu'une fois T004 en service : avant la fusion automatique du lot, lire une fois le déploiement de `main` qui contient la PR préparatoire (`gh run list --workflow deploy.yml --branch main --limit 3`), sans surveillance en boucle. Précision de T047, sans question.

Échec réaliste par chemin nouveau : fournisseur des chantiers en erreur → page en erreur 500 journalisée, comme toute lecture, jamais muette ; contrôle des retards en erreur → R3 ; deux passes en même temps → `skip_locked`, un seul message (T029) ; retour arrière après le lot → T004 et R3 (sans ligne `RESULT worksites`, rien d'allumé) ; photo abîmée ou trop lourde → message clair, rien gardé (T019) ; F10 fusionne d'abord sa migration de notifications → `0002` renumérotée (T047).

Dispositions : 1 → R1 (D3) ; 2 → R2 (D4) ; 3 → R3 (D5) ; 4 et 5 intégrés aux tâches (T004, T047), corrections sans question.

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 8/10) `specs/011-chantiers/data-model.md:47` — l'état est écrit pour `states.py`, mais la liste filtre par état (`specs/011-chantiers/contracts/routes.md:7`, `?etat=en-cours`, « cible du compteur du tableau de bord ») et `late.py` choisit les retards en SQL (`specs/011-chantiers/research.md:50`) : deux écritures possibles de chaque règle → R4.
2. [INFORMATIONAL] (confidence: 8/10) `apps/interventions/views_attachments.py:66` — `response["Cache-Control"] = "no-store"` (et `apps/interventions/views_attachments.py:89`) : les en-têtes des fichiers privés sont écrits dans chaque vue ; les chantiers en ajouteraient trois copies → R5. Même contrat : `specs/011-chantiers/contracts/routes.md:44` dit « cache privé » alors que les pièces jointes servent en `no-store` (correction).
3. [INFORMATIONAL] (confidence: 8/10) `apps/core/sections.py:58` — `FOR_EVERYONE = frozenset({"chantiers", "discussions"})` : retirer « chantiers » de `SOON` sans le retirer d'ici fait échouer `tests/core/test_coming_soon.py:42` ; T002 le retire aussi, avec un test `FOR_EVERYONE <= set(SOON)` ; F10 retire « discussions » (deux côtés gardés).

Réutilisation : une extraction proposée (fichiers privés, grille complète en R5) ; les autres réutilisations sont directes (Step 0). Dispositions : 1 → R4 (D6) ; 2 → R5 (D7) ; 3 intégré à T002, sans question.

### 3. Tests

Cadre : pytest + pytest-django sur PostgreSQL éphémère, Playwright pour les E2E (`pyproject.toml`, `tests/e2e/`). Rien n'est encore écrit : `[PLANNED Tnnn]` marque un test prévu par `tasks.md`, `[GAP]` un manque trouvé par cette revue.

```
CODE PATHS                                               USER FLOWS
[+] worksites.states, late                               [+] Bureau : chantier de trois étapes
  ├── [PLANNED T006] états, avancement, segments           ├── [PLANNED T010] création, étapes, recherche, filtres
  └── [GAP]          parité retard SQL / Python (R4)       └── [PLANNED T041] [→E2E] (browser) planning et onglet de chaque intervenant
[+] worksites.access, services                           [+] Terrain : terminer, photos, observations
  ├── [PLANNED T007] matrice des droits                    ├── [PLANNED T017] fin sans photo : rappel, rien changé
  ├── [PLANNED T009] numéro, attributions simultanées      ├── [PLANNED T017] deux fins en même temps
  └── [PLANNED T018] fin unique sous verrou, réouverture   └── [PLANNED T041] [→E2E] (browser) rappel sans photo
[+] worksites.files                                      [+] Retards
  ├── [PLANNED T019] taille, format, fichier abîmé         ├── [PLANNED T029] une fois par étape et par date de fin
  ├── [PLANNED T033] document à prix jamais à l'équipe     ├── [GAP]          aucun compte actif de la Direction (R6)
  └── [GAP]          réponse commune des fichiers (R5)     └── [GAP]          étape en retard sur l'accueil du technicien (R2)
[+] interventions.planning, agenda, availability         [+] Droits et fuites
  ├── [PLANNED T023] barres, « Sur chantier », mois        ├── [PLANNED T016] inventaire des adresses (T022 fichiers)
  ├── [GAP]          jours occupés, une table (R1)         └── [PLANNED T017] devis, documents à prix, « À facturer » cherchés dans chaque réponse (T033)
  └── [PLANNED T023] non-régression FR-025 (002 inchangé)[+] Tableau de bord, menu, « À facturer »
[+] notifications : worksite_late, passe de la minute      ├── [PLANNED T035] compteurs D-220 et pastilles
  ├── [PLANNED T029] jour ouvré, 7 h, un message            ├── [PLANNED T037] pastilles : une requête pour deux (valeur fixée par la revue)
  ├── [GAP]          code 3 après la ligne des urgences (R3)└── [PLANNED T041] [→E2E] (browser) chantier terminé dans « À facturer » (T038)
  ├── [GAP]          requêtes de la passe : 0 avant 7 h, 1 sinon
  ├── [PLANNED T004] type inconnu : liste, page (à élargir : appareils, `deliver`)
  └── [PLANNED T045] migration 0002 admise par le contrôle
[+] deploy/bin/fildeau.py
  └── [GAP]          code 3 : passe des urgences notée, motif « chantiers » (R3)
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

COVERAGE: 0/30 paths tested (0 %) — nothing written yet  |  Code paths: 0/17 (11 planned, 6 gaps)  |  User flows: 0/13 (11 planned, 2 gaps)
QUALITY: ★★★:0 ★★:0 ★:0  |  GAPS: 8 (0 E2E), plus 2 planned tests to widen (T004, T037)

Exigences (chacune avec sa carte de valeur) :

- Jours occupés (R1), `tests/interventions/test_planning_sites.py`, une table partagée (férié au milieu, samedi fermé, fermeture, étape d'un seul jour fermé) lue par la semaine, le jour, le mois et l'accueil — Value: protects=une étape n'occupe que ses jours ouvrés, pareil sur chaque écran ; fails_when=un écran recalcule les jours ou un jour férié dit « Sur chantier » ; why_new=aucun test ne fixe la règle ; seam=none ; no_claim=jours fériés réels d'un canton (lecteur de jours fermés de test).
- Retard sur l'accueil du technicien (R2), même fichier — Value: protects=une étape en retard de son équipe reste visible avec « En retard » écrit ; fails_when=la liste ne prend que le jour et la suite ; why_new=règle nouvelle ; seam=none ; no_claim=look (planches).
- Code 3 (R3), `tests/notifications/test_commands.py` — Value: protects=les urgences partent et leur ligne s'écrit avant l'échec du contrôle des retards, sortie en code 3 ; fails_when=l'ordre change ou l'erreur est avalée ; why_new=second bloc nouveau ; seam=none ; no_claim=minuteur systemd.
- Script du serveur (R3), `tests/ops/test_notifications.py` (faux système de `tests/ops/fakes.py`) — Value: protects=code 3 note la passe des urgences et pas celle des retards, motif « chantiers » après 10 minutes, version sans ligne `RESULT worksites` : les deux notées ; fails_when=un code ≠ 0 empêche encore la note des urgences ; why_new=motif nouveau ; seam=none ; no_claim=service d'alerte externe.
- Requêtes de la passe (constat 4.1), `tests/notifications/test_worksite_late.py` — Value: protects=aucune requête avant 7 h, une seule quand rien n'est à signaler ; fails_when=le jour ouvré se lit avant `exists()` ; why_new=promesse du plan ; seam=none ; no_claim=temps réel au serveur.
- Parité du retard (R4), `tests/worksites/test_late.py` — Value: protects=le retard du verrou (SQL) et celui de l'affichage (Python) disent la même chose ; fails_when=une des deux règles change seule ; why_new=règle écrite deux fois ; seam=none ; no_claim=none beyond protects.
- Sans compte de la Direction (R6), `tests/notifications/test_worksite_late.py` — Value: protects=rien de marqué sans destinataire ; fails_when=la prise précède la recherche des destinataires ; why_new=cas limite nouveau ; seam=none ; no_claim=none beyond protects.
- Fichiers privés (R5), `tests/core/test_uploads.py` (contrat de l'aide) et tests existants des pièces jointes inchangés — Value: protects=`no-store`, `nosniff` et 404 sur les cinq adresses de fichiers ; fails_when=une adresse sert un fichier sans ces en-têtes ; why_new=aide nouvelle ; seam=none ; no_claim=cache réel d'un navigateur.
- Type inconnu (constat 1.4), `tests/notifications/test_unknown_kind.py` — Value: protects=une ligne d'un type inconnu se lit (liste, page, appareils) sans erreur, texte enregistré, sans lien, rien vers les appareils ; fails_when=une lecture `KINDS[...]` directe revient ; why_new=retour arrière jamais testé ; seam=none (contrainte retirée dans la transaction du test) ; no_claim=version réellement précédente (même code, ligne insérée).
- Pastilles (constat 4.3), `tests/core/test_shell.py:185` élargi — Value: protects=une requête pour les deux pastilles ; fails_when=chaque pastille lance la sienne ; why_new=pastille nouvelle ; seam=none ; no_claim=none beyond protects.

Contrat de non-régression : FR-025 (T023, les tests de 002 passent sans changement de sortie) est une exigence du plan, reprise telle quelle. Tests rendus obsolètes (lignes « chantiers » seulement, remplacées, pas supprimées à l'aveugle) : `tests/core/test_coming_soon.py:54`, `tests/core/test_coming_soon.py:67`, `tests/core/test_coming_soon.py:101` (page « Bientôt » retirée), les assertions « Bientôt » des blocs chantiers dans `tests/interventions/test_home_phone.py` et `tests/core/test_shell.py`. Artefact de plan de tests : voir « Test Plan Artifact » ci-dessous.

Dispositions : exigences de R1 à R6 selon leurs réponses ; les autres intégrées aux tâches (preuves d'un comportement déjà décidé, sans question). Après les réponses (R1 à R6, toutes A), chaque `[GAP]` est une tâche : jours occupés et retard à l'accueil → T023 ; code 3, requêtes de la passe, parité et Direction absente → T029 ; script du serveur → T048 ; fichiers privés → T020 ; tests élargis → T004 et T037.

**Test Plan Artifact** : `~/.gstack/projects/jpfroud-fildeau/jpfro-f5-chantiers-eng-review-test-plan-20261219-030850.md` (pages, gestes, cas limites et parcours critiques avec leurs cartes de valeur, tests à retirer ; lu par `/gstack-qa`).

### 4. Performance

1. [INFORMATIONAL] (confidence: 8/10) `specs/011-chantiers/plan.md:25` — « rien avant 7 h ni un jour fermé, sinon une requête quand il n'y a rien à signaler » : dans l'ordre de `specs/011-chantiers/research.md:51`, le jour ouvré se lit d'abord, ce qui coûte à chaque minute une lecture des horaires (`apps/core/working_hours.py:44`, `return list(WorkingDay.objects.order_by("weekday"))`) et une par lecteur de jours fermés (`apps/interventions/closures.py:49`). Ordre corrigé sans changer le comportement : heure (aucune requête) → `exists()` des étapes à signaler (une requête) → jour ouvré → comptes de la Direction (R6) → prise et messages dans une transaction. Échelle : une passe par minute (`deploy/bin/fildeau.py:1731`).
2. [INFORMATIONAL] (confidence: 7/10) `specs/011-chantiers/data-model.md:76` — « Étape n sur N » et les segments demandent toutes les étapes actives de chaque chantier montré : « une requête de plus par page du planning » devient deux [estimated] (étapes de la période avec chantier et intervenant, par la table des équipes ; étapes actives de ces chantiers), quel que soit le nombre d'étapes ; la semaine et l'accueil du technicien lisent en plus les horaires et les jours fermés (trois requêtes, `apps/staff/holidays.py:511`), seulement s'il y a une étape dans la période (R1) ; T028 fixe les nombres.
3. [INFORMATIONAL] (confidence: 8/10) `apps/interventions/context_processors.py:22` — `return {"nav_to_plan": SimpleLazyObject(lambda: _to_plan(user))}` : une seconde pastille paresseuse (`nav_to_reschedule`, T037) ajouterait une requête à chaque page du bureau alors que `tests/core/test_shell.py:194` en fixe une ; une seule agrégation donne les deux nombres, comme `apps/interventions/planning.py:506` et `apps/interventions/planning.py:511`. Contrat existant gardé, sans question.

Mémoire et cache : vignettes des chantiers dans le cache `vignettes` existant, aucun fichier entier lu hors de l'envoi. Dispositions : 1, 2 et 3 intégrés aux tâches (T029, T031, T024, T028, T037), sans question (comportement inchangé).

### Amendements de la revue (appliqués au plan)

- R1 (D-271) : `site_days(start, end, open_days)` dans `apps/interventions/planning.py` ; les jours ouvrés de la période (jours d'ouverture moins `closures.closed_days`) se lisent une fois par page et servent à la semaine, au jour, au mois, à la semaine et à l'accueil du technicien ; spec FR-020 à FR-023 et cas limites, research.md R5 et data-model.md (`SiteSpan.days`) précisés.
- R2 (D-272) : étapes en retard des équipes du technicien en tête de « Pas encore terminées », comptées dans « Pas terminées » ; spec FR-023 et FR-030 précisés.
- R3 (D-273) : code 3 de `notifications_tick` ; `deploy/bin/fildeau.py` (heure `worksites-check`, motif « chantiers ») ; spec FR-033, research.md R4, « Exploitation » et « Rollout » ci-dessus, T047 et nouvelle tâche T048 ; une étape serveur « fichiers » pour la session principale.
- R4 : `states.py` seul juge ; filtres et compteurs en Python ; test de parité ; `access.field_documents` ; data-model.md et contracts/routes.md précisés.
- R5 : `private_file` et `thumbnail_response` ; pièces jointes migrées ; contracts/routes.md : `no-store`.
- R6 (D-274) : comptes de la Direction lus avant la prise ; cas limite de la spec.
- R7 (D-275, suite faite dans ce lot) : alerte de « Planifier » quand un intervenant affecté est sur un chantier (`planning_alerts`) ; spec FR-026 ; tâche T049.
- Corrections sans question : quatre lectures du type tolérantes (D-270, T004) ; ordre de la passe et nombre de requêtes (« Performance Goals », research.md R4) ; deux requêtes pour les étapes d'une période (T028) ; une requête pour les deux pastilles (T037) ; `FOR_EVERYONE` (T002) ; lecture unique du déploiement de la PR préparatoire avant la fusion automatique (T047) ; renumérotation de `notifications/0002` si F10 fusionne d'abord (T047 ; fait : F10 puis les bons reçus ont fusionné d'abord, `0004_worksite_late`) ; passe des retards atomique à l'intérieur de `push.deferred()` (T031).

## Decision ledger

Toutes les réponses ci-dessous sont des décisions automatiques autorisées par la consigne du lot (session principale, 19.12.2026 : JP injoignable, « options recommandées ») ; elles restent « à valider au premier usage ».

### R1: Jours occupés par une étape
Finding: Section 1 n°1, CRITICAL, confidence 8/10, `specs/011-chantiers/research.md:65`, relecteur natif
Plan baseline: proposition d'origine — research.md R5 (« une étape couvre ses jours entiers montrés ; un jour fermé n'est jamais ajouté ») ; jour : une ligne par « étape du jour » ; mois : « chaque jour de ses étapes » ; compteur « Chantier » : étape qui « couvre aujourd'hui » (FR-023) ; spec.md:150 : « le jour reste « Fermé » »
Runtime evidence: `apps/interventions/planning.py:387` (un jour férié d'un jour ouvert reste montré) ; `apps/interventions/availability.py:150` (« Fermé · nom » seulement sans autre ligne) ; `apps/interventions/planning.py:255` (une barre va de sa première à sa dernière colonne)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R1 jours occupés par une étape | non définis (chaque écran décide) | jours ouvrés entre début et fin (jours d'ouverture moins fériés et fermetures), un seul calcul dans `planning`, lu par semaine, jour, mois et terrain | tous les jours entre début et fin | non définis |
| Barre de la semaine | continue sur les jours montrés | continue du premier au dernier jour montré occupé | continue sur les jours montrés | au choix de l'écran |
| Jour férié dans l'étape | indéfini | « Fermé », jamais « Sur chantier » | « Sur chantier » au jour et au mois | indéfini |
| « À venir » du technicien | « prochaines étapes » (FR-023) | étapes qui n'occupent pas aujourd'hui, par leur prochain jour occupé | étapes qui commencent après aujourd'hui | au choix de l'écran |
| Étape sans jour occupé ou sans personne dans son équipe | indéfini | fiche, liste et échéances seulement | jours fermés montrés au jour et au mois ; sans équipe, aucune barre | indéfini |
| Effort | — | humain ~2 h / CC ~15 min | humain ~1 h / CC ~10 min | nul |
Question D3:
D3 — Quels jours une étape occupe-t-elle au planning ?
Project/branch/task: Fildeau, branche f5-chantiers, revue du plan du lot F5 (chantiers).
ELI10: une étape va du lundi au vendredi, mais le mercredi est férié. Le plan ne dit pas si ce mercredi compte : la semaine, le jour, le mois et l'accueil du technicien pourraient chacun répondre autrement, alors que la spécification dit que le jour férié reste « Fermé ».
Stakes if we pick wrong: un même jour se lit « Fermé » à un endroit et « Sur chantier » à un autre ; réparable (affichage seulement, rien d'enregistré), mais la recette échoue.
Recommendation: A, parce qu'un seul calcul, conforme à la spécification, ne laisse aucun écran décider seul.
Completeness: A=10/10, B=7/10, C=3/10
Pros / cons:
A) Jours ouvrés, un calcul (recommended)
  ✅ Tous les écrans disent la même chose un jour férié, un samedi fermé ou un jour de fermeture.
  ✅ Le calcul reprend les jours d'ouverture et les jours fermés que la semaine, le jour et le mois du bureau lisent déjà ; le technicien ne les lit que s'il a une étape dans la période.
  ❌ Une étape posée seulement sur des jours fermés n'apparaît qu'à sa fiche, à sa liste et aux échéances.
B) Tous les jours de l'étape
  ✅ Règle la plus simple : chaque jour entre le début et la fin compte, sans rien lire d'autre.
  ✅ Une étape exceptionnelle un samedi se verrait au jour et au mois du planning.
  ❌ Contraire à la spécification (le férié reste « Fermé ») et la semaine, sans colonne pour ce jour, ne le montre pas.
C) Laisser chaque écran décider
  ✅ Aucun travail maintenant : chaque écran fait au plus simple au moment où il est codé.
  ✅ Aucune fonction partagée de plus entre les écrans du planning.
  ❌ Cinq lectures possibles de la même étape ; un agent qui modifie un écran ne voit pas les autres.
Net: un calcul partagé contre des écrans qui se contredisent.
Header: Jours d'une étape
Options:
A) Jours ouvrés, un calcul (recommended)
Une étape occupe les jours d'ouverture de l'entreprise entre son début et sa fin, moins les jours fériés et les fermetures ; un seul calcul dans `apps/interventions/planning.py`, à partir des jours ouvrés de la période lus une fois par page ; la barre de la semaine va, continue, de son premier à son dernier jour montré occupé ; « Sur chantier », repères du mois, cartes et compteur « Chantier » seulement ces jours-là, « À venir » par le prochain jour occupé ; un jour férié reste « Fermé » ; une étape sans jour occupé ou sans personne dans son équipe : fiche, liste et échéances seulement ; effort humain ~2 h / CC ~15 min ; risque faible ; un seul endroit à maintenir.
B) Tous les jours de l'étape
Chaque jour entre début et fin compte, jours fermés compris ; effort humain ~1 h / CC ~10 min ; contraire à spec.md:150 ; la semaine ne montre pas ces jours (FR-020) alors que le jour et le mois disent « Sur chantier ».
C) Laisser chaque écran décider
Aucune règle écrite ; effort nul maintenant ; désaccords probables entre semaine, jour, mois et accueil, découverts à la recette.
State: approved
Actual answer: A) Jours ouvrés, un calcul — décision automatique autorisée (19.12.2026)
Accepted scope: `site_days` dans `apps/interventions/planning.py` (jours d'ouverture entre début et fin, moins `closures.closed_days`, lus une fois par page) lu par la semaine du bureau et le « Planning des équipes », le jour, le mois, la semaine et l'accueil du technicien ; barre continue du premier au dernier jour occupé montré ; « Sur chantier », repères du mois, cartes et compteur « Chantier » seulement les jours occupés ; « À venir » : étapes qui n'occupent pas aujourd'hui, par leur prochain jour occupé ; jour férié ou fermé : « Fermé » ; étape sans jour occupé (ou sans personne dans son équipe) : fiche, liste et échéances seulement ; table de test partagée (T023) ; FR-020 à FR-023, cas limites, research.md R5 et data-model.md précisés ; décision D-271
History: option A et grille précisées le 19.12.2026, avant la lecture de contrôle (« À venir » par le prochain jour occupé ; étape sans jour occupé ou sans équipe) : conséquences du même calcul, même choix. Avantage corrigé le même jour : « sans requête en plus » était faux pour la semaine et l'accueil du technicien (`apps/interventions/planning.py:432` et `apps/interventions/planning.py:468` ne lisent ni les horaires ni les jours fermés ; lecteur des jours fermés : deux requêtes, `apps/staff/holidays.py:511`) ; ils les lisent seulement s'il y a une étape dans la période (trois requêtes) ; même choix.

### R2: Étapes en retard sur l'accueil du technicien
Finding: Section 1 n°2, INFORMATIONAL, confidence 8/10, `apps/interventions/planning.py:473`, relecteur natif
Plan baseline: proposition d'origine — FR-023 (« Aujourd'hui » : étapes du jour ; « À venir » : prochaines étapes) ; FR-030 (« En retard » sur les cartes du technicien) ; rien pour une étape finie avant aujourd'hui
Runtime evidence: `apps/interventions/planning.py:473` (« aujourd'hui » = début ≤ jour ≤ fin) ; `apps/interventions/templates/interventions/_home_phone.html:52` (section « Pas encore terminées » des interventions passées non finies) ; `apps/interventions/templates/interventions/_home_phone.html:16` (mini-tuile « Pas terminées »)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R2 étape en retard de son équipe | absente de l'accueil | en tête de « Pas encore terminées », carte verte avec « En retard » écrit, comptée dans « Pas terminées » | en tête de « Aujourd'hui », comptée dans « Chantier » | absente (fiche et liste seulement) |
| « Aujourd'hui » et compteur « Chantier » | FR-023 | inchangés | changés | inchangés |
| Effort | — | humain ~2 h / CC ~10 min | humain ~2 h / CC ~10 min | nul |
Question D4:
D4 — Où le technicien voit-il une étape de son équipe en retard ?
Project/branch/task: Fildeau, branche f5-chantiers, revue du plan du lot F5 (chantiers).
ELI10: une étape devait finir hier et n'est pas terminée. Elle n'est plus « aujourd'hui » ni « à venir », donc l'accueil du technicien ne la montre nulle part, alors que la spécification veut « En retard » sur ses cartes.
Stakes if we pick wrong: le technicien ne voit pas qu'il doit terminer l'étape ; la Direction est prévenue, pas lui ; réparable (affichage seulement).
Recommendation: A, parce que l'accueil range déjà les interventions passées non finies dans « Pas encore terminées ».
Completeness: A=10/10, B=9/10, C=6/10
Pros / cons:
A) « Pas encore terminées » (recommended)
  ✅ Même place que les interventions en retard : tout ce qui reste à finir se trouve au même endroit.
  ✅ « Aujourd'hui » et le compteur « Chantier » gardent la définition de FR-023, sans exception.
  ❌ La section, aujourd'hui propre aux interventions, prend une phrase d'aide pour les étapes.
B) En tête de « Aujourd'hui »
  ✅ Le retard se voit au premier regard, sans descendre dans la page du téléphone.
  ✅ Aucune section de plus à afficher ou à expliquer sur l'accueil du technicien.
  ❌ « Aujourd'hui » mêlerait des étapes finies hier, et « Chantier » ne compterait plus le seul jour.
C) Rien sur l'accueil
  ✅ Aucun travail : la fiche et la liste du technicien montrent déjà l'étape en rouge.
  ✅ L'accueil reste exactement celui que la spécification décrit aujourd'hui.
  ❌ FR-030 n'est pas tenu pour les cartes, et le technicien doit penser à ouvrir sa liste.
Net: une section déjà connue contre un oubli possible du technicien.
Header: Retards du technicien
Options:
A) « Pas encore terminées » (recommended)
Les étapes non terminées de son équipe dont la date de fin est passée (chantier ni annulé ni facturé, étape active) vont en tête de « Pas encore terminées », cartes vertes avec « En retard » écrit, par date de fin, et comptent dans la mini-tuile « Pas terminées » ; phrase d'aide propre aux étapes ; FR-023 et FR-030 précisés, décision D-272 ; effort humain ~2 h / CC ~10 min ; risque faible.
B) En tête de « Aujourd'hui »
Les étapes en retard de son équipe en tête de « Aujourd'hui », comptées dans « Chantier » ; FR-023 changé ; effort humain ~2 h / CC ~10 min.
C) Rien sur l'accueil
Aucun changement ; le retard ne se lit qu'à la fiche, à la liste et à la semaine du technicien ; FR-030 à corriger.
State: approved
Actual answer: A) « Pas encore terminées » — décision automatique autorisée (19.12.2026)
Accepted scope: étapes « En retard » (règle unique de `states.py`, R4) des équipes dont il fait partie en tête de « Pas encore terminées », cartes vertes avec « En retard » écrit, par date de fin, comptées dans la mini-tuile « Pas terminées » ; phrase d'aide propre aux étapes ; « Aujourd'hui » et compteur « Chantier » inchangés ; FR-023 et FR-030 précisés ; test (T024) ; décision D-272
History: none

### R3: Échec du contrôle des retards et surveillance du serveur
Finding: Section 1 n°3, INFORMATIONAL, confidence 8/10, `deploy/bin/fildeau.py:1752`, relecteur natif
Plan baseline: D-223 A' (contrôle dans la passe de la minute, aucune nouvelle tâche du serveur, `docs/project/decisions.md:296`) ; research.md:53 (sortie en erreur après les urgences ; passe marquée en échec ; `watch` alerte) ; T047 (« aucune étape serveur »)
Runtime evidence: `deploy/bin/fildeau.py:1752` (tout code ≠ 0 lève `NOTIFICATIONS_FAILED` sans noter la passe) ; `deploy/bin/fildeau.py:1757` (note seulement en cas de succès) ; `deploy/bin/fildeau.py:1456` (texte « l'alerte au bureau des urgences sans réponse ne part plus ») ; `deploy/bin/fildeau.py:1498` (un e-mail au début d'une alerte, un au retour)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R3 code de sortie d'un échec des retards | 1 (erreur générique) | 3, après la ligne des urgences | 3, après la ligne des urgences | 1 |
| Script du serveur | code ≠ 0 = passe des urgences en échec | code 3 : passe des urgences notée ; heure du dernier contrôle des retards réussi gardée à part, créée si elle manque | inchangé | inchangé |
| Motif de `watch` | « notifications » (texte faux dans ce cas) | « chantiers » à part (texte juste), « notifications » reste juste | « notifications » (texte faux) et une ligne du runbook | « notifications » (texte faux) |
| Étape serveur | aucune | « fichiers », par la session principale (aucun service recréé) | aucune | aucune |
| Effort | — | humain ~1 jour / CC ~30 min | humain ~1 h / CC ~5 min | nul |
Question D5:
D5 — Comment signaler une panne du contrôle des retards sans fausser l'alerte des urgences ?
Project/branch/task: Fildeau, branche f5-chantiers, revue du plan du lot F5 (chantiers).
ELI10: chaque minute, le serveur lance une passe qui envoie les alertes d'urgence puis, avec ce lot, cherche les étapes en retard. Si la recherche des retards plante, le serveur croit que toute la passe a planté et alerte « l'alerte des urgences ne part plus », ce qui est faux ; tant que ça dure, cette alerte reste allumée et ne dit plus rien des urgences.
Stakes if we pick wrong: une alerte fausse envoie la personne au mauvais endroit, et une vraie panne des urgences ne change rien à l'alerte déjà allumée ; réparable, à condition de comprendre l'alerte.
Recommendation: A, parce que chaque panne garde son motif et son texte, pour une étape serveur que la session principale a proposé de faire.
Completeness: A=10/10, B=7/10, C=5/10
Pros / cons:
A) Signal séparé (recommended)
  ✅ Le motif « notifications » ne s'allume que si les urgences ne partent plus ; il reste juste pendant une panne des retards.
  ✅ Le motif « chantiers » dit précisément ce qui ne marche pas, avec son propre texte et sa propre heure.
  ❌ Le script du serveur change : une étape « fichiers » de plus, faite par la session principale.
B) Code 3 et runbook
  ✅ Aucune étape serveur : le code 3 se lit au journal du serveur et le runbook dit ce qu'il signifie.
  ✅ Quelques lignes dans la commande seulement, sans toucher au script du serveur.
  ❌ L'alerte reçue dit toujours que les urgences ne partent plus, et reste allumée tant que les retards plantent.
C) Tel quel
  ✅ Aucun travail : l'échec n'est jamais muet, la surveillance alerte de toute façon.
  ✅ Le plan et la décision D-223 restent exactement comme ils sont écrits.
  ❌ Rien ne distingue une panne des retards d'une panne des urgences, ni au journal ni dans l'alerte.
Net: une étape serveur contre une alerte d'urgence qui ment.
Header: Panne des retards
Options:
A) Signal séparé (recommended)
`notifications_tick` livre les urgences et écrit leur ligne, puis, si le contrôle des retards échoue, journalise l'erreur et sort avec le code 3 (rien de marqué) ; `deploy/bin/fildeau.py` : code 3 avec la ligne des urgences = passe des urgences notée, heure du dernier contrôle des retards réussi gardée à part (notée aussi quand la version en service n'écrit aucune ligne `RESULT worksites`, et créée si elle manque à la première passe en code 3, pour que le motif s'allume même si le contrôle échoue dès sa première passe) ; `watch` : motif « chantiers » après 10 minutes sans contrôle réussi (« le contrôle des retards des chantiers ne tourne plus ; les alertes d'urgence partent ») ; tant que le nouveau script n'est pas posé, le code 3 reste un échec de la passe (alerte au texte imprécis, jamais muette) ; procédure de l'étape « fichiers » au runbook, envoyée à la session principale ; tests `tests/notifications/test_commands.py` et `tests/ops/test_notifications.py` ; décision D-273 ; effort humain ~1 jour / CC ~30 min.
B) Code 3 et runbook
Même code 3 ; script du serveur inchangé ; le runbook dit que « code=3 » au journal veut dire « retards en échec, urgences livrées » ; texte faux et motif bloqué restent ; effort humain ~1 h / CC ~5 min.
C) Tel quel
Code 1 générique ; aucun changement ; une panne des retards se lit comme une panne des urgences.
State: approved
Actual answer: A) Signal séparé — décision automatique autorisée (19.12.2026)
Accepted scope: `notifications_tick` sort avec le code 3 après la ligne des urgences quand le contrôle des retards échoue (erreur journalisée, rien de marqué) ; `deploy/bin/fildeau.py` : code 3 avec la ligne des urgences = passe des urgences notée ; heure du dernier contrôle des retards réussi gardée à part (`worksites-check`), notée à chaque code 0 (avec ou sans ligne `RESULT worksites`), créée si elle manque à la première passe en code 3 ; motif « chantiers » de `watch` (essai compris) après 10 minutes sans contrôle réussi ; tests `tests/notifications/test_commands.py` et `tests/ops/test_notifications.py` ; runbook (code 3, motif, étape « fichiers ») et procédure envoyée à la session principale ; FR-033, plan, research.md R4 et T047 précisés, nouvelle tâche T048 ; décision D-273
History: option A et grille précisées le 19.12.2026, avant la lecture de contrôle (heure créée si elle manque à la première passe en code 3) : nécessaire pour tenir « jamais muet » quand le script est posé après la mise en ligne, même choix.

### R4: Un seul juge de l'état d'un chantier et du retard
Finding: Section 2 n°1, INFORMATIONAL, confidence 8/10, `specs/011-chantiers/data-model.md:47`, relecteur natif
Plan baseline: proposition d'origine — data-model.md:37 (valeurs annotées par `with_progress(today)`) ; data-model.md:47 (état écrit pour `states.py`) ; `late.py` choisit les retards en SQL (research.md:50) ; liste filtrée par `?etat=` (contracts/routes.md:7)
Runtime evidence: inconnu (code à écrire) ; échelle : quelques dizaines de chantiers par an [estimated] (`specs/011-chantiers/plan.md:29`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 état du chantier (liste, filtres, compteurs, blocs) | règles possibles en SQL et en Python | `states.py` seul ; filtres et compteurs en Python sur les lignes d'une requête annotée | filtres en SQL, affichage en Python |
| Retard d'une étape | SQL (`late.py`) et Python (`states.py`) | les deux, avec un test de parité | les deux, sans test |
| Documents visibles au terrain | non dit | une fonction de `access.py` lue par onglets, comptes et fichier | chaque vue filtre |
| Effort | — | humain ~3 h / CC ~15 min | humain ~2 h / CC ~10 min |
Question D6:
D6 — Où vit la règle de l'état d'un chantier ?
Project/branch/task: Fildeau, branche f5-chantiers, revue du plan du lot F5 (chantiers).
ELI10: « En cours », « Terminé », « En retard » se calculent à partir des étapes. Le plan les calcule en Python pour l'affichage, mais la liste filtrée et les compteurs du tableau de bord pourraient les recalculer autrement dans la base : deux écritures de la même règle qui peuvent diverger.
Stakes if we pick wrong: un chantier compté « en cours » au tableau de bord manque dans la liste « En cours » ouverte au clic ; réparable, mais la confiance dans les chiffres en souffre.
Recommendation: A, parce qu'à quelques dizaines de chantiers par an, filtrer en Python une seule requête coûte moins qu'une règle écrite deux fois.
Completeness: A=10/10, B=6/10
Pros / cons:
A) Une seule règle (recommended)
  ✅ Le compteur du tableau de bord et la liste qu'il ouvre disent toujours la même chose.
  ✅ Le test de parité casse la construction si le retard de la base et le retard affiché divergent.
  ❌ Filtrer en Python lit tous les chantiers de la liste : à revoir au-delà de quelques milliers.
B) SQL et Python
  ✅ La base filtre elle-même : la page ne lit que les chantiers montrés.
  ✅ Habitude courante des listes Django, facile à lire pour quelqu'un qui découvre le code.
  ❌ Deux écritures de chaque état ; en changer une seule fausse compteurs ou listes sans qu'un test le voie.
Net: un peu de lecture en trop contre deux règles qui dérivent.
Header: Règle de l'état
Options:
A) Une seule règle (recommended)
`apps/worksites/states.py` juge seul l'état d'un chantier et d'une étape ; liste, filtres `?etat=`, compteurs et blocs prennent les lignes de `with_progress(today)` (une requête) et filtrent en Python ; le retard en SQL de `late.py` (nécessaire au verrou) est comparé à `states.step_state` par un test de parité ; une seule fonction de `access.py` dit quels documents le terrain voit (onglets, comptes, fichier) ; effort humain ~3 h / CC ~15 min.
B) SQL et Python
Filtres et compteurs en SQL, affichage en Python ; aucun test de parité ; effort humain ~2 h / CC ~10 min.
State: approved
Actual answer: A) Une seule règle — décision automatique autorisée (19.12.2026)
Accepted scope: `states.py` seul juge de l'état et du retard ; liste, filtres `?etat=`, compteurs et blocs filtrent en Python les lignes de `with_progress(today)` ; test de parité du retard SQL de `late.py` contre `states.step_state` (`tests/worksites/test_late.py`) ; `access.field_documents(user, worksite)` seul choix des documents visibles au terrain (onglets, comptes, fichier) ; data-model.md, contracts/routes.md et tâches précisés
History: none

### R5: Réponse commune des fichiers privés
Finding: Section 2 n°2, INFORMATIONAL, confidence 8/10, `apps/interventions/views_attachments.py:66`, relecteur natif
Plan baseline: proposition d'origine — `views_files.py` des chantiers sert photos, vignettes et documents « comme les pièces jointes » (T020, T034) ; contracts/routes.md:44 dit « cache privé »
Runtime evidence: `apps/interventions/views_attachments.py:66` et `apps/interventions/views_attachments.py:89` (en-têtes `no-store` et `nosniff` écrits deux fois) ; `apps/interventions/views_attachments.py:80` (clé `vignette:{pk}:{sha256}`). Grille du partage : appelants existants `views_attachments.serve` (`apps/interventions/views_attachments.py:55`) et `views_attachments.thumb` (`apps/interventions/views_attachments.py:73`) ; appelants proposés (hypothèse : mêmes règles) `worksites:photo`, `worksites:photo_thumb`, `worksites:document_file` ; lignes d'implémentation retirées ≈ 20 [estimated], ajoutées ≈ 40 (deux aides ≈ 30, cinq appels ≈ 10) [estimated], économisées ≈ 20 par rapport à trois copies dans `worksites` [estimated] ; un test du contrat de l'aide en plus, le total peut grandir ; panne de l'aide : les cinq adresses de fichiers, couvertes par les tests des pièces jointes et des chantiers
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R5 réponse d'un fichier privé | deux copies (pièces jointes) | `private_file` dans `apps/core/uploads.py` et `thumbnail_response` dans `apps/interventions/photos.py`, cinq appelants | trois copies de plus dans `worksites` |
| Clé de vignette des chantiers | non dite | `vignette-chantier:{pk}` (une photo ne change jamais de fichier) | `vignette-chantier:{pk}` |
| En-tête de cache du contrat (routes.md:44) | « cache privé » (faux) | `no-store` (correction) | `no-store` (correction) |
| Effort | — | humain ~2 h / CC ~10 min | humain ~1 h / CC ~5 min |
Question D7:
D7 — Faut-il une seule façon de servir les fichiers privés ?
Project/branch/task: Fildeau, branche f5-chantiers, revue du plan du lot F5 (chantiers).
ELI10: les pièces jointes sont servies avec deux en-têtes de sécurité (jamais en cache, type jamais deviné par le navigateur). Les chantiers ajoutent trois adresses de fichiers. Recopier ces lignes trois fois, c'est risquer d'en oublier une.
Stakes if we pick wrong: un document de chantier servi sans `no-store` pourrait rester dans le cache d'un navigateur partagé ; une fuite de document ne se rattrape pas.
Recommendation: A, parce que les en-têtes de sécurité vivent alors à un seul endroit pour cinq adresses.
Note: options differ in kind, not coverage — no completeness score.
Pros / cons:
A) Deux petites aides (recommended)
  ✅ Les deux en-têtes de sécurité et les règles du 404 sont écrits une fois pour les cinq adresses de fichiers.
  ✅ Environ vingt lignes de moins que trois copies, et les pièces jointes gardent leur comportement.
  ❌ Les pièces jointes changent aussi : un défaut de l'aide toucherait leurs deux adresses.
B) Copier dans `worksites`
  ✅ Aucun changement des pièces jointes, déjà testées et en service sur le dev partagé.
  ✅ Chaque vue des chantiers se lit seule, sans aller chercher une aide ailleurs.
  ❌ Cinq copies des mêmes en-têtes ; un oubli dans une seule copie ne se voit qu'au test de cette adresse.
Net: un petit changement des pièces jointes contre cinq copies d'en-têtes de sécurité.
Header: Fichiers privés
Options:
A) Deux petites aides (recommended)
`apps/core/uploads.py` : `private_file(stored, *, content_type, filename)` (ouverture, 404 si le fichier manque, `no-store`, `nosniff`) ; `apps/interventions/photos.py` : `thumbnail_response(stored, key)` (cache `vignettes`, 404 si la vignette échoue, mêmes en-têtes) ; `views_attachments.serve` et `thumb` les utilisent, puis les trois vues des chantiers ; clé `vignette-chantier:{pk}` ; routes.md corrigé ; test du contrat de l'aide ; effort humain ~2 h / CC ~10 min.
B) Copier dans `worksites`
Les trois vues des chantiers recopient ouverture, 404 et en-têtes ; pièces jointes inchangées ; clé `vignette-chantier:{pk}` ; routes.md corrigé ; effort humain ~1 h / CC ~5 min.
State: approved
Actual answer: A) Deux petites aides — décision automatique autorisée (19.12.2026)
Accepted scope: `private_file` (`apps/core/uploads.py`) et `thumbnail_response` (`apps/interventions/photos.py`) ; `views_attachments.serve` et `thumb` les utilisent sans changement de comportement (leurs tests inchangés) ; trois vues des chantiers ; clé `vignette-chantier:{pk}` ; contracts/routes.md corrigé (`no-store`) ; test du contrat (`tests/core/test_uploads.py`)
History: none

### R6: Contrôle des retards sans compte actif de la Direction
Finding: Section 3 (cas limite), INFORMATIONAL, confidence 7/10, `apps/notifications/services.py:51`, relecteur natif
Plan baseline: proposition d'origine — research.md:51 (une notification par chantier à chaque compte actif de la Direction, dans la même transaction que la prise) ; FR-031 muet quand il n'y a aucun destinataire
Runtime evidence: `apps/notifications/services.py:51` (`direction_accounts()` : comptes actifs du rôle Direction ; liste vide possible)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R6 prise sans destinataire | indéfini (la prise marquerait les étapes) | rien de marqué tant qu'aucun compte actif de la Direction n'existe | étapes marquées, aucun message |
| Effort | — | humain ~30 min / CC ~5 min | nul |
Question D8:
D8 — Que faire d'un retard quand aucun compte de la Direction n'est actif ?
Project/branch/task: Fildeau, branche f5-chantiers, revue du plan du lot F5 (chantiers).
ELI10: le contrôle marque chaque retard « signalé » au moment où il prévient la Direction. S'il n'y a personne à prévenir, le retard serait marqué signalé sans que personne ne l'ait reçu, et ne partirait jamais ensuite.
Stakes if we pick wrong: un retard jamais signalé ; rare, mais impossible à rattraper sans intervention dans la base.
Recommendation: A, parce que ne rien marquer laisse la passe suivante prévenir dès qu'un compte de la Direction existe.
Completeness: A=10/10, B=7/10
Pros / cons:
A) Ne rien marquer (recommended)
  ✅ Aucun retard n'est perdu : il part dès qu'un compte actif de la Direction existe à nouveau.
  ✅ Même règle que l'échec d'écriture : rien n'est marqué tant que personne n'a reçu le message.
  ❌ Une lecture des comptes de plus, seulement quand il y a des étapes à signaler (rare).
B) Marquer quand même
  ✅ La passe se comporte de la même façon qu'il y ait des destinataires ou non.
  ✅ Aucune lecture de plus dans la passe de la minute, même les jours de retard.
  ❌ Les retards de cette période ne seront jamais signalés, sans que personne le sache.
Net: une lecture rare contre un retard perdu.
Header: Sans Direction
Options:
A) Ne rien marquer (recommended)
`notify_late_steps` cherche les comptes actifs de la Direction avant la prise ; sans aucun, ni prise ni message, la passe suivante recommence ; test dans `tests/notifications/test_worksite_late.py` ; décision D-274 ; effort humain ~30 min / CC ~5 min.
B) Marquer quand même
La prise marque les étapes, aucun message ; rien à ajouter.
State: approved
Actual answer: A) Ne rien marquer — décision automatique autorisée (19.12.2026)
Accepted scope: `notify_late_steps` lit les comptes actifs de la Direction avant la prise ; aucun : ni prise ni message, la passe suivante recommence ; cas limite de la spec ; test (`tests/notifications/test_worksite_late.py`) ; décision D-274
History: none

### Outside voice

Running the outside voice automatically (standard step). Disable: `gstack-config set codex_reviews disabled`. Préflight : `CODEX_MODE: not_installed` (CLI codex absente) → relecteur natif de secours (sous-agent Plan, en arrière-plan, minuteur de cinq minutes ; le plan de 78 Ko lui est donné par son chemin, à lire en entier, plutôt que tronqué à 30 Ko).

Outside voice unavailable: no complete report within five minutes (the timer ended first; the reviewer was stopped, stop confirmed). Fix: install and log in to the Codex CLI so the outside voice runs in the foreground, or give the reviewer a shorter plan. (OUTSIDE_VOICE_UNAVAILABLE)

Aucun constat extérieur, donc aucune tension entre modèles ; couverture extérieure manquante, consignée au journal des revues (`codex-plan-review`, `unavailable`). La revue de ce plan reste celle d'un seul relecteur ; la revue du code (`/gstack-review`, T046) et la QA viendront avant la fusion.

### Suite possible (TODO, R7)

Le dépôt n'a pas de `TODOS.md` : les suites vont au backlog (`docs/plans/backlog.md`) et au suivi (`docs/plans/current.md`), où Spec Kit et le projet les tiennent (AGENTS.md). Options : A) l'ajouter au backlog ; B) ne pas la garder ; C) la faire dans cette PR.

### R7: Alerte de « Planifier » quand un intervenant est sur un chantier
What: après « Planifier », une alerte sans blocage pour chaque intervenant affecté qu'une étape occupe un jour du rendez-vous (« Attention : <nom> est sur le chantier <numéro> … »), comme celles des jours fermés et des absences (`apps/interventions/absences.py:217`, `planning_alerts`). Why: le planning dira « Sur chantier », mais la page où le bureau planifie une intervention ne prévient de rien, alors qu'elle prévient d'une absence. Pros: même retour que pour une absence ; aucune migration ; jours occupés et registre déjà prévus (D-271, T008). Cons: une lecture de plus (deux requêtes) à chaque « Planifier » ; une exigence et une tâche de plus dans le lot. Context: `planning_alerts` est appelé après chaque « Planifier » (`apps/interventions/views_planning.py:229`) ; `absences.py` importe déjà `planning` (`apps/interventions/absences.py:29`), sans cycle. Effort: S (humain ~1 h / CC ~10 min). Priority: P2. Depends on: T008, T024, T025.
Question D9: D9 — Garder cette suite ? Recommendation: C because l'alerte réutilise le registre et les jours occupés du lot pour un coût faible, et le bureau serait prévenu d'une absence mais pas d'un chantier. Note: options differ in kind, not coverage — no completeness score.
Header: Alerte chantier
State: approved — Actual answer: C) La faire dans cette PR — décision automatique autorisée (19.12.2026)
Accepted scope: `planning_alerts` (`apps/interventions/absences.py`) : après les jours fermés et les absences, une alerte par intervenant affecté et par étape qui occupe un jour du rendez-vous (jours occupés, registre `sites`), sans blocage ; chantier annulé et étape retirée exclus ; spec FR-026 ; tâche T049 ; plan de tests mis à jour ; décision D-275
History: none

Approval readiness: PASS — R1 (D3, A), R2 (D4, A), R3 (D5, A), R4 (D6, A), R5 (D7, A), R6 (D8, A), R7 (D9, C) : chacune avec sa réponse « décision automatique autorisée (19.12.2026) » ci-dessus ; sélecteurs D1 (Skip) et D2 (A) ; corrections factuelles sans question (Amendements) ; contrat de non-régression FR-025 repris tel quel.

## Revue : sorties

### NOT in scope
- « Travaux supplémentaires », acomptes, budget d'heures et rentabilité : lot F7 (spec, hors périmètre).
- Total des heures d'un chantier : lot F6.
- « Documents récents » du tableau de bord et recherche globale : lot F8 (le bloc garde « Bientôt »).
- Sous-traitants : lot F11.
- Tâche nouvelle du serveur : aucune ; le contrôle tourne dans la passe de la minute (D-223) ; seule l'étape « fichiers » du script du serveur revient à la session principale (D-273).
- Jours fériés réels d'un canton dans les tests : lecteur de jours fermés de test (comme le lot F4).

### What already exists
Voir Step 0 (tableau des réutilisations). Ajouts de la revue : `site_days` (R1) reprend `open_weekdays()` et `closures.closed_days` que la semaine du bureau lit déjà (`apps/interventions/planning.py:385`, `apps/interventions/planning.py:388`) ; les étapes en retard (R2) rejoignent la section existante « Pas encore terminées » (`apps/interventions/templates/interventions/_home_phone.html:52`) ; le code 3 (R3) suit les codes de sortie du script du serveur (`deploy/bin/fildeau.py:155`) ; les deux aides des fichiers (R5) sortent des vues des pièces jointes, testées, sans changer leur comportement ; l'alerte de « Planifier » (R7) s'ajoute à `planning_alerts` (`apps/interventions/absences.py:217`).

### Diagrams
```
Planning (semaine, jour, mois, semaine et accueil du technicien)
  open_weekdays() + closures.closed_days(période)  ─►  site_days(début, fin, jours ouvrés)   (R1, D-271)
  sites.provider().spans(période, worker)          ─►  étapes (2 requêtes) ─► jours occupés
     barre verte (1er → dernier jour occupé montré) | « Sur chantier » | repère du mois | carte « Étape n sur N »
     jour fermé ─► « Fermé · nom »   étape sans jour occupé ou sans équipe ─► fiche, liste, échéances seulement

Passe de la minute (notifications_tick, push.deferred())
  urgences (F2) ─► « RESULT notifications … » ─► notify_late_steps :
     avant 7 h ─► rien (0 requête) ; aucune étape à signaler ─► fin (1 requête)
     jour fermé ─► fin ; aucun compte actif de la Direction ─► fin, rien marqué (R6)
     sinon, une transaction : prise (skip_locked) + un message par chantier ─► « RESULT worksites … », code 0
     erreur ─► journal, code 3 (R3)
Script du serveur (notifications-tick)
  code 0 ─► note des urgences + note « worksites-check »
  code 3 + ligne des urgences ─► note des urgences ; « worksites-check » créée si absente ; watch : « chantiers » après 600 s
  autre code ─► échec de la passe, motif « notifications » (inchangé)

Étape : à venir ─(début ≤ aujourd'hui)─► en cours ─(fin < aujourd'hui, non terminée)─► en retard
          └──────── terminer (équipe, responsable, bureau ; rappel sans photo) ──► terminée ─ rouvrir ─► (selon dates)
Chantier : en préparation ─► en cours ─► terminé ─(référence)─► facturé ;  annulé ⇄ réactivé (jamais facturé)
```
Diagrammes en commentaire dans le code : `apps/worksites/states.py` (états d'une étape et d'un chantier), `apps/interventions/sites.py` (registre et contrat du fournisseur), `apps/notifications/worksites.py` (ordre de la passe).

### Failure modes
| Chemin | Échec réaliste | Test | Traitement | Visible |
|---|---|---|---|---|
| Fournisseur des chantiers | erreur de lecture au planning | `tests/interventions/test_planning_sites.py` | erreur 500 journalisée, comme toute lecture | oui |
| Contrôle des retards | erreur pendant la passe | `tests/notifications/test_commands.py`, `tests/ops/test_notifications.py` | urgences livrées, code 3, motif « chantiers » (R3) | oui (surveillance) |
| Contrôle des retards | deux passes en même temps | `tests/worksites/test_late.py` | `skip_locked`, un seul message | sans objet |
| Contrôle des retards | aucun compte actif de la Direction | `tests/notifications/test_worksite_late.py` | rien marqué, signalé plus tard (R6) | sans objet |
| Fin d'une étape | deux fins simultanées | `tests/worksites/test_views_field.py` | verrou de l'étape, une seule fin | oui |
| Photo | fichier abîmé ou trop lourd | `tests/worksites/test_views_field.py` | message du formulaire, rien gardé | oui |
| Document | document à prix demandé par le terrain | `tests/worksites/test_documents.py` | 404 | oui |
| Retour arrière | notification d'un type inconnu | `tests/notifications/test_unknown_kind.py` (PR préparatoire) | lue sans erreur, sans lien, rien vers les appareils | oui |
| Mise à jour | F10 fusionne d'abord sa migration de notifications | `makemigrations --check`, contrôle des migrations | `0002` renumérotée (T047) | sans objet |
| « Planifier » | intervenant sur chantier ce jour-là | `tests/interventions/test_planning_sites.py` | alerte sans blocage (R7) | oui |

Critical gaps: 0.

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| PR préparatoire (T004) | apps/notifications | — |
| Fondations (T002, T005–T009) | apps/worksites, apps/interventions (registre), apps/core, config | — |
| Chantiers au bureau et au terrain (US1, US2, US5, US7) | apps/worksites, apps/core | Fondations |
| Planning, accueil, tableau de bord, alerte (US3, US6, T049) | apps/interventions, apps/worksites (fournisseur) | Fondations |
| Retards (US4, T029–T032) | apps/notifications, apps/worksites | Fondations, PR préparatoire fusionnée |
| Script du serveur (T048) | deploy/bin, tests/ops | contrat du code 3 (écrit ici) |

**Parallel lanes:** Lane A : PR préparatoire (son propre dossier de travail et sa propre PR). Lane B : Fondations → chantiers → planning → retards (apps/worksites partagé, à la suite). Lane C : script du serveur (module à part).
**Execution order:** lancer A, puis B ; C quand B arrive aux retards ; fusion de A avant la livraison de B.
**Conflict flags:** `apps/interventions/templates/interventions/_home_phone.html` (session look-C), `apps/notifications/migrations` (lot F10), `docs/project/decisions.md` et `apps/core/static/core/site.css` (autres lots) : garder les deux côtés. Une seule session écrit ce lot (règle du programme).

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports par défaut (fonctionnalité ~30x, tests ~50x, architecture ~5x).

- [ ] **T1 (P1, human: ~4 h / CC: ~20min)** — interventions (planning) — Jours occupés : `site_days` et une table de test partagée
  - Surfaced by: Architecture n°1 (R1, D-271)
  - Files: `apps/interventions/planning.py`, `apps/interventions/availability.py`, `apps/interventions/agenda.py`, `tests/interventions/test_planning_sites.py`
  - Verify: `pytest tests/interventions -q` (tests de 002 inchangés)
- [ ] **T2 (P2, human: ~2 h / CC: ~10min)** — interventions (accueil du technicien) — Étapes en retard en tête de « Pas encore terminées »
  - Surfaced by: Architecture n°2 (R2, D-272)
  - Files: `apps/interventions/planning.py`, `apps/worksites/provider.py`, `apps/interventions/templates/interventions/_home_phone.html`, `tests/interventions/test_planning_sites.py`
  - Verify: `pytest tests/interventions/test_planning_sites.py -q`
- [ ] **T3 (P1, human: ~4 h / CC: ~20min)** — notifications et serveur — Code 3, heure `worksites-check` et motif « chantiers »
  - Surfaced by: Architecture n°3 (R3, D-273)
  - Files: `apps/notifications/management/commands/notifications_tick.py`, `deploy/bin/fildeau.py`, `tests/notifications/test_commands.py`, `tests/ops/test_notifications.py`, `docs/operations/runbook.md`
  - Verify: `pytest tests/notifications tests/ops -q`
- [ ] **T4 (P1, human: ~3 h / CC: ~15min)** — notifications (PR préparatoire) — Quatre lectures du type par une seule fonction tolérante
  - Surfaced by: Architecture n°4 (D-270)
  - Files: `apps/notifications/models.py`, `apps/notifications/services.py`, `apps/notifications/push.py`, `tests/notifications/test_unknown_kind.py`
  - Verify: `pytest tests/notifications -q` dans la PR préparatoire
- [ ] **T5 (P1, human: ~15min / CC: ~2min)** — livraison — Lire une fois le déploiement de la PR préparatoire avant la fusion automatique
  - Surfaced by: Architecture n°5
  - Files: aucun (`gh run list --workflow deploy.yml --branch main --limit 3`)
  - Verify: le déploiement de `main` qui contient la PR préparatoire a réussi
- [ ] **T6 (P2, human: ~2 h / CC: ~10min)** — worksites (états) — `states.py` seul juge ; parité du retard ; `access.field_documents`
  - Surfaced by: Code Quality n°1 (R4)
  - Files: `apps/worksites/states.py`, `apps/worksites/late.py`, `apps/worksites/access.py`, `tests/worksites/test_states.py`, `tests/worksites/test_late.py`
  - Verify: `pytest tests/worksites -q`
- [ ] **T7 (P2, human: ~2 h / CC: ~10min)** — core et interventions (fichiers) — `private_file` et `thumbnail_response`
  - Surfaced by: Code Quality n°2 (R5)
  - Files: `apps/core/uploads.py`, `apps/interventions/photos.py`, `apps/interventions/views_attachments.py`, `apps/worksites/views_files.py`, `tests/core/test_uploads.py`
  - Verify: `pytest tests/core/test_uploads.py tests/interventions -q`
- [ ] **T8 (P1, human: ~15min / CC: ~2min)** — core (sections) — Retirer « chantiers » de `SOON` et de `FOR_EVERYONE`, test d'inclusion
  - Surfaced by: Code Quality n°3
  - Files: `apps/core/sections.py`, `tests/core/test_coming_soon.py`
  - Verify: `pytest tests/core -q`
- [ ] **T9 (P2, human: ~1 h / CC: ~5min)** — notifications (passe) — Ordre de la passe, nombre de requêtes, Direction absente
  - Surfaced by: Performance n°1 ; Test review (R6, D-274)
  - Files: `apps/notifications/worksites.py`, `tests/notifications/test_worksite_late.py`
  - Verify: `pytest tests/notifications/test_worksite_late.py -q`
- [ ] **T10 (P2, human: ~1 h / CC: ~5min)** — worksites (fournisseur) — Deux requêtes pour les étapes d'une période, nombres fixés
  - Surfaced by: Performance n°2
  - Files: `apps/worksites/provider.py`, `tests/interventions/test_field_screens.py`
  - Verify: `pytest tests/interventions/test_field_screens.py -q`
- [ ] **T11 (P2, human: ~1 h / CC: ~5min)** — interventions (menu) — Une seule agrégation paresseuse pour les deux pastilles
  - Surfaced by: Performance n°3
  - Files: `apps/interventions/context_processors.py`, `tests/core/test_shell.py`
  - Verify: `pytest tests/core/test_shell.py -q`
- [ ] **T12 (P2, human: ~1 h / CC: ~10min)** — interventions (« Planifier ») — Alerte quand un intervenant affecté est sur un chantier
  - Surfaced by: TODO R7 (D-275)
  - Files: `apps/interventions/absences.py`, `tests/interventions/test_planning_sites.py`
  - Verify: `pytest tests/interventions/test_planning_sites.py -q`

Ces tâches sont reprises dans `tasks.md` (Spec Kit possède la liste ; ce tableau en donne l'origine) : T1 → T023, T025, T026 ; T2 → T023 à T025, T027 ; T3 → T029, T031, T048, T043 ; T4 → T004 ; T5 → T047 ; T6 → T006, T007, T029, T033 ; T7 → T020, T034 ; T8 → T002 ; T9 → T029, T031 ; T10 → T024, T028 ; T11 → T037 ; T12 → T049.

### Unresolved decisions
Aucune : chaque choix de cette revue a une réponse (décisions automatiques autorisées).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 10/10 applicable rows emitted (`PLAN_REALITY: phase=eng rows=10/10 missing=none unverified=1 verdict=complete`), 1 unverified premises
- Architecture Review: 5 issues found
- Code Quality Review: 3 issues found
- Test Review: diagram produced, 8 gaps identified
- Performance Review: 3 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 1 items proposed to user (R7 ; backlog du projet, pas de TODOS.md ; réponse C, fait dans ce lot)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback started, no complete report within five minutes (stopped) ; outside coverage unavailable
- Parallelization: 3 lanes, 2 parallel / 1 sequential
- Lake Score: 5/5 = answers picking a 10/10 option / answers scored for Completeness

Suppressed findings: none.

## Ajouts du lot L5 (22.12.2026) : demandes du client

Demandes relevées par la relecture de couverture (rangs 10, 12 et 17) ; décisions D-485 à D-491. Chaque ajout reprend les règles et les chaînes existantes ; aucune migration ne réécrit de données (D-071).

### Étapes habituelles (US8, FR-080 à FR-082, D-485)

- Modèle `UsualSteps` (`apps/worksites/models.py`, migration `0004_usual_steps`, table neuve) : une ligne, identifiant 1 (contrainte), texte d'une étape par ligne, dernier réglage (qui, quand). Pas de ligne : la liste du client, écrite dans le code (`apps/worksites/usual.py`, `DEFAULTS`) ; la migration n'écrit aucune donnée (le contrôle des migrations refuse `RunPython`).
- `apps/worksites/usual.py` : `labels()`, `clean()` (120 caractères, 10 lignes), `save()` sous verrou de la ligne, au journal (`usual_steps.update`, ancienne et nouvelle liste ; pas une action de l'historique d'un chantier).
- « Nouveau chantier » : un jeu de formulaires (`PlannedSteps`, préfixe `etapes`, 10 au plus, `absolute_max`), une ligne décochée vidée de ses erreurs ; la vue crée le chantier puis `services.add_step` pour chaque ligne cochée, avec l'équipe par défaut, dans la transaction de la requête (`ATOMIC_REQUESTS`). Un envoi sans formulaire de gestion (page d'avant la mise en ligne) : aucune ligne.
- Paramètres : `/reglages/etapes-des-chantiers/` (`apps/worksites/urls_usual.py`, nom `usual_steps:settings`, politique `office`) ; onglet de `apps/core/sections.py`, les autres onglets de Paramètres marqués `direction` (pages déjà réservées à la Direction) pour que le Bureau ne voie que celui-ci ; seul `core/sections.py` nomme la route (`tests/test_boundaries.py`, `USUAL_STEPS_LINKS`).
- Essais : `tests/worksites/test_usual_steps.py` (réglage, journal, refus, 403 du terrain, onglets du Bureau, création avec et sans lignes, refus sans dates, tout ou rien, trop de lignes).

### Itinéraire et contact sur place (US9, FR-083 à FR-085, D-487)

- `Worksite.contact_name` et `contact_phone` (migration `0005_worksite_contact` : deux colonnes avec `db_default=""`, que la version en service ignore) ; au journal par `WORKSITE_FIELDS`, nommés dans l'historique (`sheets.FIELD_NAMES`).
- Formulaire : deux champs facultatifs dans « Lieu » ; le téléphone suit la règle des employés (`PHONE`, chiffres, espaces et « + ( ) - . »). La vue de modification ne passe ces champs au service que s'ils sont dans l'envoi (D-071).
- Fiche : `route_url` de `apps/interventions/views_field.py` accepte aussi un chantier (son immeuble, sans lieu) ; aucun autre lien d'itinéraire. Le contact est lu par `Sheet.contact_name` et `contact_phone`, pour toute personne qui ouvre la fiche ; « Appeler » est un lien `tel:` sans espaces.
- Essais : `tests/worksites/test_contact_route.py` (saisie, facultatif, refus d'un numéro avec des lettres, journal, page d'avant la mise en ligne, 403 du terrain, lecture par l'équipe et un sous-traitant d'une étape, sans numéro, sans contact, 404 hors du chantier, itinéraire Google et Apple, intervention inchangée, longueur).

### Document ajouté par l'équipe (US10, FR-086 à FR-089, D-488, TM-102)

- `Document.step` (migration `0006_document_step` : clé facultative vers l'étape, `PROTECT`, que la version en service ignore) : vide pour un ajout du bureau.
- Route `worksites:document_send` (`/chantiers/<number>/documents/envoyer/`, politique `authenticated`, ouverte au sous-traitant dans sa liste fermée) : chantier par `visible_worksite` (404), bureau mené à `document_add`, chantier annulé, facturé (message `files.TEAM_CLOSED`, sans le mot) ou terminé pour un sous-traitant (`_closed`) : retour à la fiche ; sans étape à soi : 403.
- `TeamDocumentForm` : l'étape parmi `team_steps(worksite, user)`, le fichier (contrôlé par `attachments.check`, refait par le service), un libellé ; aucun champ de prix ni de visibilité.
- `files.add_team_document` → `add_document(..., step=...)` : `_check_team` sous le verrou du chantier (`check_step`, chantier facturé, `_check_open_to`, équipe de l'étape), puis « Documents », `team_visible=True`, `has_prices=False` ; journal `worksite.document_add`.
- Fiche : tuile « Ajouter un document » pour le terrain quand `Sheet.can_send_document` (membre de l'équipe d'une étape, chantier ni annulé ni facturé, sous-traitant : non terminé).
- Essais : `tests/worksites/test_team_documents.py` (ajout, valeurs ignorées, tuile, 403 sans étape, 404 hors du chantier, étape d'un autre, étape retirée, service, sous-traitant, chantier terminé, facturé, annulé, fichiers refusés, le bureau cache, route du bureau refusée, bureau redirigé), `tests/subcontractors/test_worksite_objects.py` et `test_trapped.py`.

### Fiches du répertoire (US11, FR-090 et FR-091, D-490)

- `apps/directory/history.py` : nouveau registre `register_requester` et `requester_blocks` (comme `register_company`) ; la vue `requester` rend ses blocs sous « Immeubles gérés ».
- `apps/interventions/history.py` : `requester_history` (25 plus récentes, `LATEST`, nombre, lien `billing:tracking?etat=toutes&demandeur=<nom>`), gabarit `interventions/requester_history.html` (les rangées `row-table` de la liste des demandes, une carte par intervention au téléphone), inscrit dans `apps.py`.
- `apps/worksites/places.py` : `building_worksites` (immeuble seulement, `sheets.rows` et `sheets.card`, état du bureau, aucun prix), gabarit `worksites/building_worksites.html` ; la rangée de la liste des chantiers devient `worksites/_row.html` (option `hide_place`, l'adresse étant celle de la fiche), incluse par la liste et par ce bloc ; inscrit par `history.register` dans `apps.py` (après l'historique des demandes, avant les documents). Un tableau à quatre ou cinq colonnes débordait au téléphone : les rangées des listes s'y empilent déjà.
- Aucune migration. Essais : `tests/directory/test_sheet_blocks.py` (ordre, nombre, limite et lien du suivi, sans intervention, chantiers et états, annulé compris, sans chantier, fiche d'un lieu, 403 du terrain, registre).
- Relecture C-G7 (FR-092) : `directory/requester.html`, `building.html`, `location.html` en cartes (`job-card`, `info-card`, `row-list`), nouvelle page `requester_update` (`requester_form.html`), la vue `requester` en GET seul ; `apps/worksites/places.py` : `requester_worksites` inscrit par `register_requester`, gabarit commun `worksites/place_worksites.html`. Essais : `tests/directory/test_sheet_cards.py` ; les essais qui corrigeaient un demandeur passent par sa page.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback: no complete report within five minutes) | — |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 19 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback started, then stopped by the five-minute timer without a complete report; no outside findings, no outside coverage claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (19 findings mapped to tasks T1–T12, every decision approved by authorized auto-decision) — eng review required

NO UNRESOLVED DECISIONS
