# Implementation Plan: Entretiens périodiques

**Branch**: `f14-entretiens-periodiques` (lot F14 ; dossier `specs/014-entretiens-periodiques/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/014-entretiens-periodiques/spec.md`

## Summary

Une nouvelle application Django `maintenance` porte les entretiens périodiques : règles par lieu (lieu, demandeur, objet, description, rythme de N jours, semaines, mois ou années, prochaine échéance, fin facultative, délai d'avance, intervenants habituels), suspension, reprise, arrêt définitif, historique. Une commande de gestion lancée chaque jour à 7 h (heure suisse) par un minuteur du serveur crée, par le service de la V1 (`create_intervention`), la demande de chaque échéance dont le jour de création est arrivé : « À planifier », nature « Entretien », avec son échéance. Une seule demande par échéance (contrainte en base, verrou de l'entretien, échéances recalculées sous le verrou), des échéances calculées depuis la première de la série (aucun glissement en fin de mois ni au 29 février). La demande porte la pastille « Entretien » sur tous les écrans qui disaient « Dépannage » ; le bureau est prévenu par une notification par passage (point d'appel `apps/maintenance/notify.py`).

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; HTMX déjà présent pour l'aperçu du rythme (fragment rendu par le serveur), aucun nouveau script.

**Primary Dependencies**: aucune nouvelle (calcul des mois par `calendar.monthrange`, R1). Réutilise : `apps/interventions/services.create_intervention`, `apps/core/audit.record`, `apps/interventions/extensions` (encadré de fiche, nouveau lecteur des intervenants proposés), `apps/directory/history.register` (bloc de la fiche du lieu), notifications de F2 (`notify`, `office_accounts`, `push.deferred`).

**Storage**: PostgreSQL 18 ; `maintenance/0001_initial` (deux tables nouvelles et la table des intervenants habituels), `interventions/0009_kind_due_date` (deux colonnes : `kind` avec valeur par défaut posée dans la base, `due_date` à vide permis ; contrainte sur les valeurs de `kind`), `notifications/000N_maintenance` (deux types de plus, contrainte refaite ; numéro suivant la dernière migration des notifications de `main` au moment de la PR : `0005` après `0004_worksite_late` si F5 est fusionné, sinon `0004` ; « Rollout »). Journal de l'entretien dans `core.AuditEntry` (aucune table de plus).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : unitaires du calendrier (toutes les fins de mois de 2027 à 2032, 29 février, jours, semaines, délai plus long que le rythme, fin) ; service (une seule demande par échéance, double passage, deux passages simultanés en vraies transactions, panne de plusieurs jours, suspension, reprise sans rattrapage, changement de rythme, arrêt, fin, garde-fou de 50, erreur isolée) ; simulation de trois ans avec deux passages par jour (SC-001) ; commande (résumé, `--date`, `--dry-run`, code de sortie, aucune donnée de client affichée) ; vues et droits (403 pour chaque adresse et chaque méthode, négatifs du technicien sur les écrans de la demande avec `tests.pages.assert_absent`) ; notifications (destinataires, textes, appareil) ; pastille sur chaque écran ; nombre de lectures borné pour la liste et pour 500 entretiens (SC-005) ; Playwright : bureau (1280 × 800, 1024) et téléphone (390 × 844, 320 px), avec axe.

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; minuteur systemd du serveur (`fildeau-recurring.timer`, 7 h heure suisse) qui lance la commande dans un conteneur jetable de la version en service (`fildeau recurring-requests`, `docker compose run --rm`, comme `notifications-tick`).

**Project Type**: application web serveur (rendu HTML).

**Performance Goals**: liste des entretiens et fiche en un nombre fixe de lectures de la base ; passage quotidien de 500 entretiens actifs en moins d'une minute (une lecture des entretiens actifs avec leurs échéances servies depuis le jour du décompte, calcul en mémoire, puis une transaction courte seulement pour l'entretien qui a une échéance non servie dont le jour de création est arrivé ; nombre de lectures fixe, même après dix ans de demandes).

**Constraints**: technicien : aucune page des entretiens (403), aucun prix ni « à facturer » ; texte vers l'appareil : le libellé du type seulement ; sortie de la commande sans objet, lieu ni demandeur ; migrations compatibles (D-071) ; frontières des couches vérifiées (`tests/test_boundaries.py`) ; CSP inchangée ; français simple ; en parallèle : F6 (session F4), F8 (session look C, qui prend l'en-tête de `base.html` : ne pas y toucher), T4 ; F5 (PR 45, pastille « Chantier », `notifications.0004_worksite_late`) : le lot qui arrive second dans `main` renumérote sa migration des notifications et garde les deux côtés (« Rollout »).

**Scale/Scope**: une dizaine de comptes, quelques dizaines d'entretiens ; 8 routes nouvelles ; 1 commande ; 1 minuteur et 1 motif de surveillance (`fildeau watch`) ; 7 gabarits de la V1 retouchés pour la pastille ; 2 points d'extension (encadré, intervenants proposés) et 1 bloc du répertoire.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables, dont le critère du backlog (une seule demande, au bon jour, même en double passage ; pas de glissement) testé sur trois ans simulés ; choix consignés en décisions proposées (D-250 à D-259) | OK |
| II. Simplicité et réversibilité | Une app, deux tables, deux colonnes ; aucune dépendance ni service permanent (commande + minuteur, comme la relève des bons) ; journal réutilisé (`AuditEntry`) ; arrêt du minuteur suffit à tout arrêter | OK |
| III. Sécurité et confidentialité | Pages et actions réservées au bureau, contrôlées par le serveur (403 pour chaque adresse) ; aucun prix nulle part ; rien du contenu vers les appareils ni dans la sortie de la commande ; modèle de menaces mis à jour (TM-050 à TM-054) | OK |
| IV. Tests et CI | Calendrier, idempotence, concurrence, simulation, droits, notifications, pastilles, lectures bornées, E2E bureau et téléphone avec axe ; aucun seuil abaissé, aucun contrôle retiré ; contrôles « pas de prix » par `tests.pages.assert_absent` | OK |
| V. Chaîne de production sûre | Aucune dépendance ni image nouvelle ; mêmes scans ; mise en ligne du dev partagé par D-078 seulement | OK |
| VI. Exploitation et durabilité des données | Migrations additives et compatibles (R9) ; retour arrière sans geste de plus (la passe du serveur répond « absent » tant que la version en service n'a pas la commande ; les demandes dues sont créées au premier passage après la remise en ligne) ; rien n'est supprimé (un entretien s'arrête, il ne s'efface pas) ; minuteur `Persistent=true`, échec visible par la surveillance (état noté, puis code 13) | OK |
| VII. Responsabilité humaine | Décisions proposées, à valider par le client au premier usage ; étape serveur faite par JP (note de relais) ; questions au client listées dans la spec | OK |
| VIII. Connaissances et preuves | Spec, plan, recherche, contrats et tâches dans `specs/014-entretiens-periodiques/` ; source de la discovery citée ([F50]) ; runbook et registre des contrôles mis à jour | OK |

## Design

### Couches et points d'appel

`maintenance` se place au-dessus d'`interventions` et de `directory` et sous `notifications` : il lit `core`, `accounts`, `directory` et `interventions` ; il n'importe ni `staff`, ni `exports`, ni `intake`, ni `chat`, ni `worksites`, ni `notifications` ; aucune app du dessous ne l'importe (`tests/test_boundaries.py`, nouvelle entrée `FORBIDDEN`). `notifications` ne le lit que par `apps/maintenance/notify.py` (`MAINTENANCE_DOORS`).

- `apps/maintenance/notify.py` : `register(event, fn)`, `requests_created(interventions)`, `requests_failed(rules)` ; appelés en fin de passage, hors de toute transaction (une erreur de notification n'annule jamais une demande, comme `intake/notify.py`, journal sans données). `NotificationsConfig.ready()` inscrit `apps/notifications/maintenance.py`, qui appelle `notify(office_accounts(), …, actor=None)` : personne n'est l'auteur du geste, et l'auteur de l'entretien est prévenu comme les autres (`notify` écarte l'auteur, `apps/notifications/services.py:80`).
- `MaintenanceConfig.ready()` inscrit : l'encadré de la fiche (`extensions.register_detail_box`), les intervenants proposés (`extensions.register_suggested_workers`), le bloc de la fiche du lieu (`directory.history.register`). L'encadré et le lecteur rendent tout de suite « rien » pour une demande qui n'est pas un entretien (et l'encadré, pour la fiche du terrain) : aucune lecture de plus sur les fiches et la planification des demandes de la V1.
- Liens par nom de route seulement : onglet de `core/sections.py` (`maintenance:list`), seul lien d'une app du dessous vers `maintenance` (liste fermée `MAINTENANCE_LINKS` de `tests/test_boundaries.py`, comme `CHAT_LINKS`).

### Calendrier (`apps/maintenance/schedule.py`, fonctions pures)

- `add_months(day, months)`, `due(rule, k)`, `creation_day(rule, k)` (R1, R2) ; `first_rank(rule, since)` : premier rang dont l'échéance est au moins `since` ; `upcoming(rule, today, count=3)` : prochaines échéances non servies pour la fiche et l'aperçu ; `describe(every, unit)` : « Tous les 6 mois », « Toutes les 2 semaines », « Tous les jours », « Tous les ans », « Tous les 3 ans ».
- Garde-fou : un rang au plus 50 000 (rythme d'un jour sur plus de 130 ans) : au-delà, l'entretien est terminé (aucune boucle sans fin). De même, une échéance qui dépasserait la plus grande date possible (31.12.9999 : rythme de 999 ans au rang 8, de 999 jours vers le rang 2 900) termine l'entretien, jamais une erreur.

### Création des demandes (`apps/maintenance/generate.py`)

- `run(today, *, dry_run=False) -> Summary` : une lecture des entretiens `active` avec leurs échéances servies depuis `counts_from` ; en mémoire, depuis le premier rang dont l'échéance est au moins `counts_from`, les échéances non servies dont le jour de création est arrivé (une date déjà servie compte comme servie, même venue d'une série d'avant un changement de rythme ; on ne repart jamais « après la dernière date servie », qui sauterait des échéances de la nouvelle série). Pour chaque entretien qui en a une : une transaction qui contient seulement le verrou de l'entretien (`select_for_update(of=("self",))`, sans `select_related` : ni lieu, ni demandeur, ni compte verrouillés), le recalcul des échéances depuis la ligne verrouillée (état, rythme, prochaine échéance, fin, délai, jour du décompte) et la relecture des échéances servies, puis, dans l'ordre et au plus 50, pour chaque échéance due sans occurrence : `create_intervention(actor=rule.created_by, requester, location, subject, description, kind="entretien", due_date=…)`, `record("intervention.maintenance", actor=None, …)`, `Occurrence.objects.create(…)`.
- Erreur sur un entretien : le `try` entoure tout le bloc `atomic` de cet entretien (jamais un `except` à l'intérieur) ; la transaction est annulée (aucune demande, compteur des numéros inchangé) ; puis une seconde transaction courte reprend le verrou de l'entretien et note `maintenance.failed` s'il ne l'est pas déjà pour cette échéance (deux passages simultanés ne le notent qu'une fois) ; journal du serveur : type de l'erreur, numéro de l'entretien et échéance seulement, jamais le message de l'erreur (PostgreSQL y recopie la ligne refusée, objet et description compris) ; les autres continuent ; `Summary.errors` + 1.
- Après le parcours, hors de toute transaction : `notify.requests_created(created)` et `notify.requests_failed(newly_failed)` (une notification par passage et par type) ; notifications vers les appareils envoyées en fin de commande (`push.deferred()`, comme `notifications_tick`).
- Résumé `RESULT maintenance created=N deferred=N errors=N`, code 1 si `errors`. Côté serveur `fildeau recurring-requests` (« maintenance » y désigne déjà la page de maintenance) : sautée pendant la page de maintenance, « absent » si la version en service n'a pas la commande, ligne `RESULT` lue même avec le code 1 ; heure et nombre d'erreurs notés dans `state/recurring-requests`, puis code 13 (`RECURRING_FAILED`) s'il y a des erreurs ; motif « entretiens » de `fildeau watch` (R7).

### Écrans

- Liste (`maintenance/list.html`) : barre de la liste (titre, « Nouvel entretien »), filtres d'état en contrôle segmenté, rangées au style « Employés » (`.staff-list`/`.person` : pastille d'icône, objet et lieu, rythme et prochaine échéance, pastille d'état `.status--ok` Actif, `--warn` Suspendu, `--off` Arrêté ou Terminé, signal « Demande en retard » `--late`), vide : « Aucun entretien ».
- Fiche (`maintenance/detail.html`) : en-tête (objet, pastille d'état), lieu (lien vers la fiche du lieu), demandeur, rythme en toutes lettres, prochaines échéances et jour de création, délai, fin, intervenants habituels ; actions selon l'état (Modifier, Suspendre ou Reprendre, Arrêter) ; « Demandes créées » ; « Journal ».
- Formulaire (`maintenance/form.html`) : lieu (recherche du répertoire, ou fixé depuis la fiche du lieu), demandeur (régie de l'immeuble proposée), objet, description, rythme (nombre + unité), prochaine échéance, fin, délai, intervenants habituels (cases) ; aperçu HTMX (`hx-get` sur `maintenance:preview` au changement, porté par le groupe des champs du rythme, `hx-include` limité aux cinq champs `every`, `unit`, `next_due`, `ends_on`, `lead_days` : ni objet, ni description, ni lieu, ni demandeur, ni jeton dans l'adresse ; la vue ne lit que ces clés) ; version cachée. La fin est comparée par le formulaire à la prochaine échéance effective, nouvelle comprise (jamais l'erreur de la contrainte en base).
- Confirmation de l'arrêt (`maintenance/stop.html`).
- Pastille « Entretien » : même forme que « Dépannage » (`.job-kind`, `.bar-kind`, badge des rangées du bureau), icône et couleur propres ; texte toujours écrit (jamais la couleur seule). La liste et la fiche du bureau et « À planifier » ne montrent pas la nature aujourd'hui : la pastille s'y ajoute pour les demandes d'entretien seulement, sans nouvelle pastille « Dépannage » sur les rangées de la V1.

### Migrations et retour arrière (R9)

- `interventions.0009_kind_due_date` : `AddField kind` (`db_default="depannage"`), `AddField due_date` (null), `AddConstraint` sur les valeurs de `kind` ; vérifiée par `migration_safety` (colonne non vide avec `db_default`). Dans la même tâche, `kind_label` devient une propriété et `planning.py` cesse de lire `Intervention.kind_label` sur la classe (`KIND_LABEL`, `apps/interventions/planning.py:226`) : chaque barre lit la nature de sa demande.
- `maintenance.0001_initial` : tables nouvelles.
- `notifications.000N_maintenance` (numéro suivant la dernière de `main`) : `RemoveConstraint`, `AlterField kind` (choix), `AddConstraint`, comme `0003`.
- Retour arrière : `fildeau rollback` seul ; la passe du serveur répond « absent » tant que la version en service n'a pas la commande, et les demandes dues sont créées au premier passage après la remise en ligne ; la version d'avant ignore les colonnes et tables nouvelles ; les notifications des nouveaux types s'affichent « Notification » sans lien.

## Project Structure

### Documentation (this feature)

```text
specs/014-entretiens-periodiques/
├── spec.md              # spécification clarifiée (D-250 à D-254)
├── plan.md              # ce fichier
├── research.md          # R1 à R10
├── data-model.md        # tables, colonnes, transitions
├── quickstart.md        # parcours de validation
├── contracts/routes.md  # routes, commande, points d'extension
├── checklists/          # requirements.md, securite-et-fiabilite.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
apps/maintenance/
├── __init__.py, apps.py          # MaintenanceConfig.ready() : encadré, intervenants proposés, bloc du lieu
├── models.py                     # MaintenanceRule, Occurrence, Unit, State
├── schedule.py                   # calendrier pur (R1, R2)
├── generate.py                   # passage quotidien (R3, R4)
├── services.py                   # créer, modifier, suspendre, reprendre, arrêter (verrou, version, journal)
├── forms.py                      # RuleForm (validation D-250, D-251)
├── notify.py                     # point d'appel vers notifications
├── boxes.py                      # encadré de la fiche, bloc du lieu, intervenants proposés
├── views.py, urls.py
├── management/commands/create_maintenance_requests.py
├── migrations/0001_initial.py
└── templates/maintenance/        # list, _row, detail, form, _preview, stop, _box, _location
apps/interventions/               # models (kind, due_date), services.create_intervention, extensions,
                                  # forms_planning (intervenants proposés), planning.py, gabarits de la pastille,
                                  # migrations/0009_kind_due_date.py
apps/notifications/               # models (2 types), maintenance.py, apps.py, migrations/000N_maintenance.py (numéro libre de main)
apps/core/sections.py             # onglet « Entretiens »
apps/core/static/core/site.css    # section « Entretiens (F14) »
config/settings.py, config/urls.py
deploy/bin/fildeau.py (recurring-requests, motif « entretiens »), deploy/systemd/fildeau-recurring.{service,timer}, deploy/server/bootstrap.sh
tests/maintenance/, tests/e2e/test_maintenance.py, tests/test_boundaries.py, tests/ops/
docs/: decisions, threat-model, controls, runbook, architecture/overview, plans (current, backlog)
```

**Structure Decision**: monolithe Django existant, une app de plus (`apps/maintenance`), comme `intake` et `chat`.

## Rollout

- Mise en ligne par D-078 (fusion automatique, CI verte de `main`) ; migrations additives, la version en service continue pendant la migration.
- Séquence avec F5 (PR 45, ouverte et en conflit avec `main` le 19.12.2026) : juste avant la PR, fusionner `refs/remotes/origin/main` puis `makemigrations --check`. F5 déjà dans `main` : la migration des notifications de F14 suit `0004_worksite_late` (`0005_maintenance`), sa contrainte garde `worksite_late`, et une barre de chantier garde « Chantier » pendant que les autres lisent la nature de leur demande. F5 pas encore dans `main` : F14 prend le numéro libre suivant (`0004_maintenance`) et le dit à la session parente ; F5, arrivé second, renumérote la sienne et garde les deux côtés (consigne du lot). Aucun lot n'attend l'autre.
- Étape serveur (JP, note de relais `fildeau-F14-entretiens.md`) : sauvegarde, étape `files` du bootstrap (copie et active `fildeau-recurring.timer`), contrôle `systemctl list-timers fildeau-recurring.timer`, essai `fildeau watch --essai entretiens`. Tant qu'elle n'est pas faite, aucune demande n'est créée et la liste le montre (« Demande en retard ») ; le premier passage crée ensuite les échéances dues depuis le jour du décompte, au plus 50 par entretien.
- Retour arrière : `fildeau rollback` seul (la passe répond « absent »).

## Complexity Tracking

Aucune violation de la constitution à justifier.

## Revue technique GStack (plan-eng-review, 19.12.2026)

Cible fixe : `specs/014-entretiens-periodiques/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`, `tasks.md`), nommée dans l'appel de la revue ; branche `f14-entretiens-periodiques` au commit `643ed52` (puis `cc814fa`, fusion de `main` à `aef2b21`, sans changement des documents du lot). Fichier de rapport : ce plan. Les constats citent les lignes relues à `643ed52` ; le corps ci-dessus porte déjà les amendements. Consigne du lot (session parente, 19.12.2026) : JP injoignable, l'agent prend les options recommandées et les consigne ; chaque choix ci-dessous est une décision automatique autorisée, « à valider au premier usage ».

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : recherche par l'hôte, contenu des pages traité comme non fiable.
- Design doc : aucun (`No design doc found`), aucun plan CEO. **D1** (sélecteur, préférence automatique) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : la spécification clarifiée tient lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours.
- Leçons antérieures (10 chargées) : **Prior learning applied: plan-reality-number-receipts (confidence 8/10, from 2026-12-18)** : chaque nombre de la ligne `numbers` a son propre `path:line`. **Prior learning applied: tick-nonzero-exit-masks-watch-motif (confidence 8/10, from 2026-12-19)** : commande, état et motif propres au passage, état noté avant l'échec (R4). **Prior learning applied: notification-kind-read-in-four-places (confidence 9/10, from 2026-12-19)** : la lecture tolérante des types est déjà dans `main` (`apps/notifications/models.py:131`) ; un retour arrière ne casse ni la cloche ni l'envoi. **Prior learning applied: on-commit-before-response-atomic-requests (confidence 9/10, from 2026-12-18)** : les notifications du passage partent en fin de commande (`push.deferred()`), jamais dans une requête web.
- Historique des chemins existants touchés (`git log`) : 59 commits, aucun retour arrière (`--grep=revert` vide) ; derniers : passe de la minute des notifications sur le serveur (`68952f3`), notifications de F2 (`d257a0e`), accueil du téléphone de F1 (`7d9ac86`).
- Chevauchement : F5 (PR 45, ouverte, en conflit avec `main`) touche `apps/interventions/planning.py` (`Bar.kind`, libellés), `planning/_week.html`, `planning/day.html`, `field/_week.html`, `home.html`, `_home_phone.html`, `apps/core/sections.py` et `tests/test_boundaries.py`, et ajoute `notifications.0004_worksite_late` → R7 et « Rollout ». F6, F8 et T4 : aucune branche distante le 19.12.2026 ; F8 prend l'en-tête de `base.html`, que F14 ne touche pas.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Créer une demande (numéro, journal) | `create_intervention`, `allocate_number` | `apps/interventions/services.py:94`, `apps/interventions/services.py:82` |
| Journal | `core.audit.record` | `apps/core/audit.py:10` |
| Encadré de la fiche du bureau | `register_detail_box`, `detail_boxes`, `Box` | `apps/interventions/extensions.py:117`, `apps/interventions/extensions.py:123`, `apps/interventions/extensions.py:106` |
| Points d'extension remis dans les tests | `use` | `apps/interventions/extensions.py:132` |
| Bloc de la fiche d'un lieu | `history.register`, `history.blocks` | `apps/directory/history.py:17`, `apps/directory/history.py:24` |
| Intervenants proposables (actifs du terrain) | `PlanForm` | `apps/interventions/forms_planning.py:31`, `apps/interventions/forms_planning.py:82` |
| Seul créateur des notifications, destinataires du bureau | `notify`, `office_accounts` | `apps/notifications/services.py:67`, `apps/notifications/services.py:53` |
| Lien selon l'accès | `link` | `apps/notifications/services.py:242` |
| Lecture tolérante d'un type inconnu | `kind_info`, `UNKNOWN_KIND` | `apps/notifications/models.py:131`, `apps/notifications/models.py:128` |
| Point d'appel inscrit par le dessus (bon reçu) | `register`, `orders_received` | `apps/intake/notify.py:18`, `apps/intake/notify.py:26` |
| Envoi vers les appareils en fin de commande | `push.deferred`, `push.start` | `apps/notifications/push.py:242`, `apps/notifications/push.py:284` |
| Passe du serveur et motif de surveillance | `notifications_tick`, `check_notifications`, `TRIALS` | `deploy/bin/fildeau.py:1730`, `deploy/bin/fildeau.py:1436`, `deploy/bin/fildeau.py:105` |
| Minuteurs et leur installation | unités `deploy/systemd`, étape `files` | `deploy/systemd/fildeau-notifications.timer:5`, `deploy/server/bootstrap.sh:373` |
| Politiques d'accès | `POLICIES`, `access_policy` | `apps/core/policies.py:19`, `apps/core/policies.py:22` |
| Onglets des rubriques (bureau seulement) | `TABS` | `apps/core/sections.py:63` |
| Contrôle des migrations | `migration_safety` | `apps/core/migration_safety.py:21` |
| Contrôles « pas de prix » sans valeurs tirées au sort | `assert_absent` | `tests/pages.py:51` |

**Prémisses** (chacune lue dans le code le 19.12.2026 ; aucune non vérifiée) :

| # | Prémisse | Preuve | Verdict |
|---|---|---|---|
| P1 | Le service de la V1 crée une demande « À planifier » et écrit `intervention.create` | `apps/interventions/services.py:94`, `apps/interventions/services.py:121`, `apps/interventions/models.py:134` | vrai |
| P2 | `allocate_number` verrouille le compteur de l'année dans son propre bloc atomique (point de sauvegarde s'il est imbriqué) | `apps/interventions/services.py:82` | vrai |
| P3 | L'objet tient en 80 caractères | `apps/interventions/models.py:17` | vrai |
| P4 | `kind_label` est un attribut de classe, lu sur la classe par le planning | `apps/interventions/models.py:336`, `apps/interventions/planning.py:226` | vrai |
| P5 | « Dépannage » s'affiche aux barres du planning, au jour, à l'accueil et sur la fiche du terrain seulement | `apps/interventions/planning.py:217`, `apps/interventions/templates/interventions/planning/day.html:26`, `apps/interventions/templates/interventions/field/_entry.html:6`, `apps/interventions/templates/interventions/field/detail.html:9` | vrai |
| P6 | Le journal garde seulement les champs donnés ; une commande ouvre sa transaction | `apps/core/audit.py:10` | vrai |
| P7 | Une transaction par requête web | `config/settings.py:146` | vrai |
| P8 | Fuseau Europe/Zurich, dates conscientes du fuseau | `config/settings.py:234`, `config/settings.py:236` | vrai |
| P9 | Serveur réglé sur Europe/Zurich | `deploy/server/bootstrap.sh:137` | vrai |
| P10 | Champ ajouté obligatoire admis seulement avec `db_default` ; contrainte ajoutée admise | `apps/core/migration_safety.py:102`, `apps/core/migration_safety.py:111` | vrai |
| P11 | `notify` écarte l'auteur du geste, puis envoie vers les appareils après la validation | `apps/notifications/services.py:80`, `apps/notifications/services.py:101` | vrai |
| P12 | Texte de la cloche tronqué à 200 caractères | `apps/notifications/services.py:84`, `apps/notifications/models.py:15` | vrai |
| P13 | Aucune cible de lien vers « À planifier » ni vers une liste d'une autre app | `apps/notifications/models.py:53`, `apps/notifications/models.py:59`, `apps/notifications/services.py:253`, `apps/notifications/services.py:262` | vrai (data-model.md:76 faux → R3) |
| P14 | Contrainte des types de notification, type sur 24 caractères | `apps/notifications/models.py:219`, `apps/notifications/models.py:161` | vrai |
| P15 | Dernier type de `main` : `order_received` | `apps/notifications/models.py:49` | vrai |
| P16 | Un type inconnu est lu sans erreur et n'est pas envoyé vers les appareils | `apps/notifications/models.py:128`, `apps/notifications/push.py:212` | vrai |
| P17 | Texte vers l'appareil : libellé du type et numéro seulement | `apps/notifications/push.py:80` | vrai |
| P18 | Une affectation sans rendez-vous notifie « date à fixer » au technicien | `apps/notifications/planning.py:27` | vrai |
| P19 | `PlanForm` coche les intervenants affectés ; liste : actifs du terrain et déjà affectés | `apps/interventions/forms_planning.py:63`, `apps/interventions/forms_planning.py:82` | vrai |
| P20 | Blocs du répertoire appelés pour les fiches d'immeuble et de lieu ; répertoire réservé au bureau | `apps/directory/history.py:24`, `apps/directory/views.py:21`, `apps/directory/views.py:100` | vrai |
| P21 | Onglets des rubriques affichés au bureau seulement | `apps/core/sections.py:62`, `apps/core/templatetags/shell.py:29` | vrai |
| P22 | Frontières : listes fermées des liens vers les apps du dessus | `tests/test_boundaries.py:101`, `tests/test_boundaries.py:136`, `tests/test_boundaries.py:180` | vrai |
| P23 | Passe des notifications du serveur : sautée pendant la page de maintenance, « absent » sans la commande, échec sans état noté | `deploy/bin/fildeau.py:1739`, `deploy/bin/fildeau.py:1744`, `deploy/bin/fildeau.py:1752` | vrai |
| P24 | « maintenance » désigne déjà la page de maintenance dans l'outil du serveur | `deploy/bin/fildeau.py:58`, `deploy/bin/fildeau.py:2151` | vrai |
| P25 | La surveillance des erreurs ne lit que les conteneurs permanents (pas une passe jetable) | `deploy/bin/fildeau.py:1338` | vrai |
| P26 | Restauration d'essai et sauvegarde tiennent le verrou des opérations ; la passe des notifications tourne quand même | `deploy/bin/fildeau.py:2084`, `deploy/bin/fildeau.py:795`, `deploy/bin/fildeau.py:1733` | vrai |
| P27 | Heures de travail du lundi au vendredi de 7 h à 19 h : page de maintenance refusée | `deploy/bin/fildeau.py:66`, `deploy/bin/fildeau.py:840` | vrai |
| P28 | Sauvegarde 02:30 (1 h au plus), restauration d'essai le dimanche 03:30 (2 h au plus), redémarrage automatique 04:30 | `deploy/systemd/fildeau-backup.timer:5`, `deploy/systemd/fildeau-backup.service:17`, `deploy/systemd/fildeau-restore-test.timer:5`, `deploy/systemd/fildeau-restore-test.service:14`, `deploy/server/bootstrap.sh:108` | vrai |
| P29 | Liste des minuteurs activés écrite à la main et épinglée par un test | `deploy/server/bootstrap.sh:373`, `tests/ops/test_notifications.py:301` | vrai |
| P30 | Le répertoire verrouille la ligne d'un lieu pour changer d'occupant | `apps/directory/services.py:197`, `apps/directory/services.py:230` | vrai |
| P31 | Journée de l'entreprise : 7 h 30–16 h 30 | `docs/project/decisions.md:117` | vrai |
| P32 | Backlog F14 : demande 30 jours avant l'échéance dans « À planifier », marquée « Entretien » ; suspension, arrêt, historique | `docs/plans/backlog.md:343` | vrai |

**Changements minimaux** : tout le contenu est demandé par le backlog (`docs/plans/backlog.md:343`), la consigne du lot et la spécification clarifiée ; aucune coupe proposée : sans passage quotidien idempotent ni pastille, le critère du lot n'est pas rempli ; le bloc du lieu porte « règles par lieu », l'aperçu porte SC-003, la notification d'échec porte FR-018.

**Complexité** : environ 55 fichiers touchés, tests et documents compris [estimated], et 8 classes nouvelles [estimated] (`MaintenanceRule`, `Occurrence`, `Unit`, `State`, `MaintenanceConfig`, `RuleForm`, `Summary`, la commande) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (Aside absent ; hôte, trois recherches ; résumés des résultats seulement, pages non ouvertes) :
- Échéances mensuelles : garder le jour d'origine comme ancre, ramener au dernier jour du mois pour chaque échéance sans réécrire l'ancre, ne jamais chaîner depuis l'échéance précédente **[Layer 1]** : research.md R1 confirmé.
- Unicité sous concurrence : la contrainte en base est l'autorité ; `select_for_update` ne verrouille pas une ligne qui n'existe pas encore ; Django s'appuie sur la contrainte pour `update_or_create` (ticket 29499) **[Layer 1]** : research.md R3 confirmé (verrou sur la ligne existante de l'entretien, contrainte comme dernier rempart).
- `Persistent=true` d'un minuteur systemd : le passage manqué pendant l'arrêt est lancé à la remise en route ; à réserver aux tâches sans effet en double **[Layer 1]** : le passage est idempotent (R3), donc admis. `TimeoutStartSec` : rien trouvé ; valeur reprise des unités du dépôt.
- Sources (résumés de recherche) : freedesktop.org/software/systemd/man/latest/systemd.timer.html, wiki.archlinux.org/title/Systemd/Timers, code.djangoproject.com/ticket/29499, subtracker.io/build/recurring-date-arithmetic.

**TODOS** : pas de `TODOS.md` dans le dépôt ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image) ; une unité systemd et une sous-commande de l'outil du serveur, posées par l'étape serveur de JP.

**Reality rows** :

REALITY: premise-table pass 32 premises with receipts, unverified=0 apps/interventions/services.py:94
REALITY: already-done pass no maintenance app, entretien kind, recurring command or F14 code on origin/main (fetched 2026-12-19 at aef2b21); git log --grep entretien, maintenance_rule and F14 empty; the word maintenance only names the deploy maintenance page deploy/bin/fildeau.py:58
REALITY: surface-check pass create_intervention, allocate_number, record, register_detail_box, detail_boxes, use, history.register, notify, office_accounts, push.deferred and the notifications_tick pattern exist with the planned signatures; the new names recurring-requests, fildeau-recurring.timer, maintenance:* and create_maintenance_requests are free deploy/bin/fildeau.py:2200
REALITY: binding-decisions pass D-071 additive migrations and off-hours maintenance; D-078 automatic rollout; D-102 company hours; D-111 periodic maintenance; D-216 single notification creator; D-239 one notification per pass; D-250 to D-259 proposed; gstack-decision-search empty docs/project/decisions.md:126
REALITY: numbers pass 30 days lead [measured: backlog] docs/plans/backlog.md:343; 6 months rule [measured: SC-001] specs/014-entretiens-periodiques/spec.md:176; 3 years simulated [measured: SC-001] specs/014-entretiens-periodiques/spec.md:176; 6 requests [measured: SC-001] specs/014-entretiens-periodiques/spec.md:176; 2 passes a day [measured: SC-001] specs/014-entretiens-periodiques/spec.md:176; 500 rules [measured: SC-005] specs/014-entretiens-periodiques/spec.md:180; 50 due rules [measured: SC-005] specs/014-entretiens-periodiques/spec.md:180; 1 minute pass [measured: SC-005] specs/014-entretiens-periodiques/spec.md:180; 2 minutes to register [measured: SC-003] specs/014-entretiens-periodiques/spec.md:178; 3 upcoming due dates [measured: SC-003] specs/014-entretiens-periodiques/spec.md:178; 50 requests per rule and pass [estimated] specs/014-entretiens-periodiques/research.md:13; 50000 maximum rank [estimated] specs/014-entretiens-periodiques/plan.md:59; 999 maximum rhythm [estimated] specs/014-entretiens-periodiques/data-model.md:13; 365 days maximum lead [estimated] specs/014-entretiens-periodiques/data-model.md:17; 80 characters subject [measured: V1] apps/interventions/models.py:17; 200 characters bell text [measured: notifications] apps/notifications/models.py:15; 24 characters notification kind [measured: notifications] apps/notifications/models.py:161; 12 characters intervention kind [estimated] specs/014-entretiens-periodiques/data-model.md:67; 26 hours staleness [estimated] specs/014-entretiens-periodiques/research.md:43; 07:00 pass [estimated] specs/014-entretiens-periodiques/research.md:43; 600 s minute-pass alert [measured: ops] deploy/bin/fildeau.py:160; 02:30 backup [measured: timer] deploy/systemd/fildeau-backup.timer:5; 1 h backup limit [measured: unit] deploy/systemd/fildeau-backup.service:17; 03:30 Sunday restore test [measured: timer] deploy/systemd/fildeau-restore-test.timer:5; 2 h restore limit [measured: unit] deploy/systemd/fildeau-restore-test.service:14; 04:30 automatic reboot [measured: bootstrap] deploy/server/bootstrap.sh:108; 04:00 upgrades [measured: bootstrap] deploy/server/bootstrap.sh:115; 7 to 19 h work hours [measured: ops] deploy/bin/fildeau.py:66; 7 h 30 company day [measured: D-102] docs/project/decisions.md:117; 12 last exit code [measured: ops] deploy/bin/fildeau.py:175; 13 new exit code [estimated] specs/014-entretiens-periodiques/plan.md:66; 10 min unit limit [estimated] specs/014-entretiens-periodiques/tasks.md:99; 8 routes [measured: contract] specs/014-entretiens-periodiques/plan.md:29; 7 templates [estimated] specs/014-entretiens-periodiques/plan.md:29; 10 accounts [estimated] specs/014-entretiens-periodiques/plan.md:29; 55 files [estimated] specs/014-entretiens-periodiques/plan.md:215; 8 new classes [estimated] specs/014-entretiens-periodiques/plan.md:215; 10 simulated years [estimated] specs/014-entretiens-periodiques/tasks.md:58
REALITY: deferred-asks pass backlog F14 fully planned; who receives the notifications, the default lead and holidays stay client questions specs/014-entretiens-periodiques/spec.md:197
REALITY: pr-count pass no ship-policy file; one F14 PR, whose notifications migration takes the next free number on main at PR time specs/014-entretiens-periodiques/plan.md:132
REALITY: dependency-fallback pass F5 PR 45 open and dirty: F14 ships alone, takes the next free notifications migration number, and keeps the Chantier bar label when F5 lands first specs/014-entretiens-periodiques/plan.md:132

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Aucune coupe de fonctionnalité proposée (voir « Changements minimaux »).
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement (recommended) — `generate.py` (passage quotidien : résumé, erreurs isolées, notifications en fin de passage) à part de `services.py` (gestes du bureau), avec un seul assistant de verrou `services.locked_rule(pk)` pour les deux ; B) Smaller arrangement — `generate.py` fondu dans `services.py` : un module de moins, mais le passage et ses règles d'erreur mêlés aux gestes du bureau. Pending remedies not decided here: R2–R15. Décision automatique → **A) Original arrangement** (R1).

**Scope record** : feature answers: none (aucune coupe) ; structure: A + D2 (auto-decided) ; accepted scope: US1 à US6, FR-001 à FR-019 ; pending remedies: none (R2 à R15 décidés ci-dessous).

**C. Constats du Step 0** :

1. [INFORMATIONAL] (confidence: 7/10) `specs/014-entretiens-periodiques/plan.md:106` et `:107` (643ed52) — le passage (`generate.py`) et les gestes du bureau (`services.py`) prennent chacun le verrou de l'entretien : deux façons de verrouiller la même ligne (drapeaux « propriété partagée » et « deux façons ») → R1 (D2, A, un seul assistant de verrou).

Dispositions : 1 accepté (R1, D2, A). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** : (A, retenue) la nature est une colonne de la demande (`kind`, `due_date`) et `maintenance` crée par le service de la V1 ; (B) un registre comme les étapes de chantier de F5, où `interventions` demande à chaque app inscrite le libellé d'une demande. A se lit sans lecture de plus sur chaque liste ; B ajoute une lecture par demande ou une jointure vers une app du dessus (research.md R5). A est retenue.

**Drapeaux** : (2) fuite d'information — cibles de lien manquantes, `notifications` devrait deviner une adresse (R3) ; (5) propriété partagée et (6) deux façons — verrou de l'entretien (R1), libellé « Dépannage » lu sur la classe à côté de la nature par demande (R2) ; (7) internes importables — `notifications` ne lit `maintenance` que par `notify.py` (`MAINTENANCE_DOORS`, prévu) et les apps du dessous ne nomment que `maintenance:list` (amendement `MAINTENANCE_LINKS`) ; (8) listes tenues à la main — minuteurs activés par `bootstrap.sh` et leur test épinglé, `TRIALS` et `alert_lines` de l'outil du serveur : chacun étendu dans la même tâche (T033, T034). Aucun autre drapeau (ni module mince, ni découpage dans le temps, ni méthode qui ne fait que passer).

**Constats** :

1. [CRITICAL] (confidence: 9/10) `apps/interventions/planning.py:226`, `specs/014-entretiens-periodiques/tasks.md:24` et `:85` (643ed52) — `KIND_LABEL = Intervention.kind_label` lit l'attribut sur la classe à l'import. T004 fait de `kind_label` une propriété ; T030, bien plus tard, retire `KIND_LABEL`. Entre les deux, `KIND_LABEL` vaut l'objet `property` : chaque barre du planning et du tableau de bord afficherait « <property object at 0x…> – Rue … » (`apps/interventions/planning.py:217`, `:222`, `:271`) et `tests/interventions/test_field_labels.py:67` échouerait. Relevé aussi par le relecteur extérieur (P1) → R2.
2. [INFORMATIONAL] (confidence: 8/10) `specs/014-entretiens-periodiques/data-model.md:76` (643ed52), `apps/notifications/services.py:253` et `:262` — « Aucun lien nouveau » est faux : `link` mène TO_INTERVENTION, TO_URGENT et TO_OFFICE à une fiche, TO_ORDERS aux bons reçus ; rien ne mène à « À planifier » (FR-007, plusieurs demandes) ni à la liste des entretiens (FR-018) → R3.
3. [INFORMATIONAL] (confidence: 9/10) `apps/notifications/services.py:80` — `notify` écarte l'auteur du geste ; un auditeur qui passerait l'auteur de l'entretien comme `actor` ne le préviendrait jamais, contre FR-007 (« chaque compte actif du bureau et de la Direction ») → amendement sans question (suite directe de FR-007) : `actor=None`, test « l'auteur de l'entretien reçoit la notification ».
4. [INFORMATIONAL] (confidence: 8/10) `specs/014-entretiens-periodiques/research.md:43`, `specs/014-entretiens-periodiques/contracts/routes.md:36` et `:37` (643ed52), `deploy/bin/fildeau.py:1752` — copiée de `notifications-tick`, la passe du serveur lèverait sur le code 1 sans noter son état : la passe réussie de la veille resterait notée, le motif « entretiens » ne verrait jamais « la dernière passe compte une erreur » (FR-017) et n'alerterait qu'au bout de 26 heures → R4.
5. [INFORMATIONAL] (confidence: 8/10) `specs/014-entretiens-periodiques/research.md:55` contre `:43`, `specs/014-entretiens-periodiques/spec.md:139`, `specs/014-entretiens-periodiques/plan.md:81` (643ed52) — R9 disait le minuteur en échec (code 1) pendant un retour arrière et demandait de l'arrêter ; R7 dit « absent », comme `notifications-tick` (`deploy/bin/fildeau.py:1744`) → correction de fait, sans question : « absent », aucun geste de plus au retour arrière, demandes dues créées au premier passage après la remise en ligne.
6. [INFORMATIONAL] (confidence: 7/10) `specs/014-entretiens-periodiques/research.md:43`, `docs/project/decisions.md:319`, `specs/014-entretiens-periodiques/tasks.md:99` (643ed52), `apps/notifications/services.py:101` — à 05:30, « Entretien à planifier » part tout de suite vers les appareils du bureau et de la Direction (F2 n'a pas d'heures de silence), week-ends compris → R5.
7. [INFORMATIONAL] (confidence: 6/10) `specs/014-entretiens-periodiques/contracts/routes.md:36` (643ed52), `deploy/bin/fildeau.py:58`, `deploy/bin/fildeau.py:2151` — dans l'outil du serveur, « maintenance » désigne la page de maintenance (`deploy --maintenance`, interrupteur `maintenance`) ; `fildeau maintenance-requests`, `state/maintenance-requests` et `fildeau-maintenance.timer` se liraient au journal et au runbook comme une partie de cette page → R6.
8. [INFORMATIONAL] (confidence: 8/10) `tests/test_boundaries.py:136` et `:203`, `specs/014-entretiens-periodiques/tasks.md:20` (643ed52) — `core/sections.py` nommera `maintenance:list` ; aucune liste fermée ne borne les routes de `maintenance` nommées par les apps du dessous (un renommage casserait l'onglet sans test) → amendement sans question (même contrat que `CHAT_LINKS`) : `MAINTENANCE_LINKS`, T003.
9. [INFORMATIONAL] (confidence: 8/10) `specs/014-entretiens-periodiques/plan.md:17` et `:27` (643ed52), PR 45 — la migration des notifications et les libellés du planning dépendent de F5, ouverte et en conflit avec `main` → R7 (« Rollout », dependency-fallback).

Échec réaliste par chemin nouveau : deux passages simultanés → une demande (verrou, contrainte) ; arrêt enregistré entre la recherche et le verrou → aucune demande (R9) ; erreur sur un entretien → aucune demande, compteur inchangé, un seul signalement (R10, R11) ; serveur éteint à l'heure du passage → passage au démarrage (`Persistent=true`) ; retour arrière → « absent » ; version d'avant qui insère une demande → « depannage » par la valeur de la base.

Dispositions : 1 accepté (R2, D3, A) ; 2 accepté (R3, D4, A) ; 3 amendement ; 4 accepté (R4, D5, A) ; 5 correction de fait ; 6 accepté (R5, D6, A) ; 7 accepté (R6, D7, A) ; 8 amendement ; 9 accepté (R7, D8, A).

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 6/10) `specs/014-entretiens-periodiques/plan.md:72` (643ed52), `specs/014-entretiens-periodiques/contracts/routes.md:11` — l'aperçu en `hx-get` « au changement » ne borne pas ce qu'il envoie : posé sur le formulaire, ou avec `hx-include="closest …"` comme les sélecteurs du répertoire (`apps/directory/templates/directory/pickers/building.html:15`), il mettrait objet, description, lieu, demandeur et jeton CSRF dans l'adresse. Aucun journal d'accès n'est configuré aujourd'hui (aucune directive `log` dans le Caddyfile, aucune option d'accès de gunicorn dans le Dockerfile) : restent l'historique et toute journalisation future. Relevé aussi par le relecteur extérieur (P2) → R15.
2. [INFORMATIONAL] (confidence: 7/10) `specs/014-entretiens-periodiques/plan.md:64` (643ed52) — « transaction annulée ; `maintenance.failed` au journal » : écrite dans le bloc annulé, la ligne disparaît et FR-018 (« une fois par échéance », lu dans ce journal) signalerait l'échec chaque jour ; un `except` à l'intérieur du bloc laisserait une transaction en échec ou une demande sans occurrence. Relevé aussi par le relecteur extérieur (P2, P3) → R10, R11.
3. [INFORMATIONAL] (confidence: 6/10) `specs/014-entretiens-periodiques/plan.md:64` (643ed52) — l'erreur de PostgreSQL recopie la ligne refusée (« Failing row contains … »), objet et description compris ; `logger.exception` ou `str(exc)` l'écriraient au journal du serveur, contre FR-017 (relecteur extérieur, P3) → R12.
4. [INFORMATIONAL] (confidence: 6/10) `specs/014-entretiens-periodiques/data-model.md:16` et `:35` (643ed52) — au changement du rythme, la nouvelle prochaine échéance devient `first_due` mais `ends_on` reste : la contrainte `ends_on >= first_due` lèverait une erreur 500 au lieu d'une erreur du formulaire (relecteur extérieur, P3) → R13.
5. [INFORMATIONAL] (confidence: 7/10) `apps/interventions/extensions.py:123`, `specs/014-entretiens-periodiques/plan.md:53` (643ed52) — l'encadré et le lecteur des intervenants proposés sont appelés pour chaque fiche et chaque planification ; sans garde, une lecture de plus sur chaque demande de la V1 → amendement sans question : rien pour une demande qui n'est pas un entretien (ni pour la fiche du terrain), test du nombre de lectures d'une fiche de la V1 inchangé.
6. [INFORMATIONAL] (confidence: 6/10) `specs/014-entretiens-periodiques/spec.md:157`, `specs/014-entretiens-periodiques/tasks.md:85` (643ed52) — la liste, la fiche du bureau et « À planifier » ne montrent pas la nature aujourd'hui (seuls `planning.py`, `planning/day.html`, `field/_entry.html` et `field/detail.html` disent « Dépannage ») → amendement sans question : pastille pour les demandes d'entretien seulement sur ces écrans, aucune nouvelle pastille « Dépannage ».

Réutilisation : aucune extraction de code commun ; `maintenance` appelle le service de création, le journal, les points d'extension, le bloc du répertoire et les notifications tels qu'ils sont ; un seul point d'extension de plus (`register_suggested_workers`) et deux cibles de lien. Amendements sans question : `TimeoutStartSec=10min` pour l'unité (passage de moins d'une minute plus le démarrage du conteneur ; chaque unité du dépôt borne sa passe, `deploy/systemd/fildeau-intake.service:19`) ; quickstart (`created=` au lieu de `créées=`) ; T016 (« Demande prévue le », comme US1-1).

7. [INFORMATIONAL] (confidence: 8/10) `specs/014-entretiens-periodiques/plan.md:59` (643ed52), `specs/014-entretiens-periodiques/data-model.md:13` — le garde-fou borne le rang à 50 000, pas la date : un rythme de 999 ans atteint l'an 9999 au rang 8, un rythme de 999 jours vers le rang 2 900 ; une date ne va pas au-delà du 31.12.9999 et le calcul lèverait `OverflowError` (passage en erreur chaque jour, fiche et liste en erreur 500). Relevé en relisant la liste de contrôle (CHK033) → amendement sans question (même règle que le rang maximal) : une échéance au-delà du 31.12.9999 termine l'entretien ; test dans T007.

Dispositions : 1 accepté (R15, D16, A) ; 2 accepté (R10, D11, A ; R11, D12, A) ; 3 accepté (R12, D13, A) ; 4 accepté (R13, D14, A) ; 5 amendement ; 6 amendement ; 7 amendement.

### 3. Tests

Cadre : pytest + pytest-django (PostgreSQL éphémère), Playwright pour les E2E (`tests/e2e/`), contrôle des migrations (`tests/test_migration_safety.py`), frontières (`tests/test_boundaries.py`), inventaire des routes (`tests/test_access_inventory.py`), outil du serveur (`tests/ops/`).

```
CODE PATHS                                                        USER FLOWS
[+] maintenance.schedule (pur)                                    [+] Enregistrer (bureau)
  ├── [GAP] add_months : fins de mois 2027-2032, 29.02              ├── [GAP] [→E2E] depuis la fiche du lieu, aperçu avant l'enregistrement
  ├── [GAP] due(k) depuis first_due, jamais en chaîne               ├── [GAP] erreurs liées aux champs, fin et nouvelle échéance (R13)
  ├── [GAP] creation_day : délai plus long que le rythme, 0, 365    └── [GAP] technicien 403, visiteur renvoyé à la connexion
  ├── [GAP] rang de départ depuis counts_from, rang et date maximaux       [+] Recevoir la demande
  └── [GAP] describe (« Tous les 6 mois »…)                         ├── [GAP] six demandes en trois ans, deux passages par jour (SC-001)
[+] maintenance.generate                                            ├── [GAP] deux passages simultanés
  ├── [GAP] échéances servies lues une fois, dates servies sautées  ├── [GAP] panne de plusieurs jours, garde-fou de 50
  ├── [GAP] relecture sous le verrou, of=self (R9)                  └── [GAP] [→E2E] notification au bureau, auteur compris, lien
  ├── [GAP] transaction de la création seule, compteur intact     [+] Gérer
  ├── [GAP] échec noté une fois, même en double (R11)               ├── [GAP] reprise sans rattrapage, rythme changé sans glissement
  ├── [GAP] auteur désactivé ; demande annulée = échéance servie    └── [GAP] [→E2E] suspendre, reprendre, arrêter
  └── [GAP] la passe ne touche pas la version de l'entretien      [+] Reconnaître un entretien
[+] commande create_maintenance_requests                            ├── [GAP] [→E2E] carte « Entretien » au téléphone, 320 px, sans prix
  ├── [GAP] RESULT nombres seulement, codes 0, 1 et 2               ├── [GAP] pastille au planning, au tableau de bord, à « À planifier »
  ├── [GAP] erreurs sans message (R12)                              └── [REGRESSION] « Dépannage » et « Chantier » inchangés (R8)
  ├── [GAP] --date (refus au-delà d'un jour), --dry-run           [+] Historique
  └── [GAP] jour suisse (passage à 00:30)                           ├── [GAP] demandes créées et journal sur la fiche
[+] maintenance.services                                            └── [GAP] encadré au bureau, rien au terrain
  ├── [GAP] créer, modifier, suspendre, reprendre, arrêter (verrou)
  ├── [GAP] version périmée refusée sans rien écraser
  └── [GAP] journal : champs changés, description « modifiée »
[+] vues (8 routes)
  ├── [GAP] 403 pour chaque route et méthode (URLconf), 405
  ├── [GAP] aperçu : cinq champs seulement (R15)
  └── [GAP] liste et fiche à lectures fixes, « Demande en retard », « Terminé »
[+] interventions
  ├── [GAP] kind par défaut, db_default, contrainte ; due_date
  ├── [GAP] kind_label propriété, planning par demande (R2)
  ├── [GAP] create_intervention(kind, due_date)
  ├── [GAP] PlanForm : intervenants proposés, actifs du terrain
  └── [GAP] encadré et lecteur : lectures d'une fiche de la V1 inchangées
[+] notifications
  ├── [GAP] deux types, cibles TO_TO_PLAN et TO_MAINTENANCE (R3)
  ├── [GAP] une par passage et par type, actor=None, appareil = libellé
  └── [REGRESSION] types de F2, F3 et F10 inchangés (R8)
[+] frontières
  └── [GAP] FORBIDDEN, MAINTENANCE_DOORS, MAINTENANCE_LINKS
[+] serveur (recurring-requests, motif « entretiens »)
  ├── [GAP] sautée, absent, ok, erreurs : état puis code 13, plantage (R4)
  ├── [GAP] motif : erreurs, plus de 26 h, jamais tourné, --essai
  └── [REGRESSION] minuteurs existants toujours activés (R8)
[+] migrations
  └── [GAP] interventions.0009, maintenance.0001, notifications.000N sûres
```

Manques : 46 `[GAP]` et 3 `[REGRESSION]` (49). E2E (`[→E2E]`) : enregistrement avec l'aperçu, notification, gestes, téléphone à 320 px ; le reste en intégration sur PostgreSQL, concurrence en vraies transactions (deux fils).

1. [CRITICAL] (risque de régression) (confidence: 9/10) `apps/interventions/planning.py:226`, `tests/interventions/test_field_labels.py:66`, `apps/notifications/services.py:242`, `tests/ops/test_notifications.py:301` — le lot change la nature affichée par la V1 (et par F5), les liens des notifications et la liste des minuteurs ; règle de non-régression : contrat écrit, assertions existantes gardées → R8.

Exigences de test ajoutées par la revue : planning sans `KIND_LABEL` de classe, barres « Entretien », « Dépannage » et « Chantier » (R2, R8) ; cibles `TO_TO_PLAN` et `TO_MAINTENANCE` (R3) ; auteur de l'entretien prévenu (constat 1.3) ; passe du serveur : état noté puis code 13, « absent », sautée, plantage sans état (R4) ; arrêt, suspension ou rythme changés entre la recherche et le verrou (R9) ; violation forcée : aucune demande, compteur inchangé (R10) ; deux passages en échec : un seul signalement (R11) ; sortie et journaux sans objet ni description sur une violation forcée (R12) ; fin contre nouvelle prochaine échéance (R13) ; nombre de lectures fixe après dix ans simulés, rythme changé sur une date déjà servie sans échéance sautée (R14) ; adresse de l'aperçu (R15) ; fiches de la V1 à lectures inchangées (constat 2.5) ; `MAINTENANCE_LINKS` ; 403 tirés de l'URLconf de `maintenance`, pas d'une liste écrite à côté.

Tests à réécrire : `tests/interventions/test_field_labels.py:67` (`planning.KIND_LABEL`) → libellé de chaque barre ; l'assertion de `tests/ops/test_notifications.py:301` étendue à `fildeau-recurring.timer` ; onglets épinglés de `tests/core/test_section_tabs.py:29` à `:31` étendus à « Entretiens ». Plan de tests : écrit hors du dépôt (espace de travail GStack local), repris ici et dans `tasks.md`.

Dispositions : 1 accepté (R8, D9, A).

### 4. Performance

1. [INFORMATIONAL] (confidence: 7/10) `specs/014-entretiens-periodiques/research.md:13`, `specs/014-entretiens-periodiques/plan.md:25` et `:63` (643ed52) — le passage avance depuis le premier rang après `counts_from`, qui ne bouge pas tant que l'entretien tourne : chaque passage revoit toutes les échéances passées (environ 3 650 pour un rythme d'un jour au bout de dix ans) ; le calcul en mémoire ne distingue pas une échéance servie d'une autre, donc chaque entretien qui a déjà eu une échéance prendrait un verrou et une transaction chaque jour, et « aucune lecture par entretien sans échéance due » n'était pas tenable tel qu'écrit. Relevé aussi par le relecteur extérieur (P3). Écarté : repartir « après la dernière date servie », faux après un changement de rythme (une demande de l'ancienne série datée dans la nouvelle ferait sauter les échéances plus anciennes de la nouvelle) → R14.
2. [INFORMATIONAL] (confidence: 7/10) `apps/interventions/services.py:82` — `allocate_number` garde le compteur de l'année verrouillé jusqu'à la fin de la transaction de l'entretien : une « Nouvelle demande » du bureau au même instant attend quelques millisecondes ; la transaction ne contient que la création (R10) ; sans objet.
3. [INFORMATIONAL] (confidence: 6/10) `specs/014-entretiens-periodiques/plan.md:70` (643ed52) — liste : prochaine échéance et « Demande en retard » de chaque rangée tirées de la même lecture des échéances servies (R14), nombre de lectures fixe ; exigence de test (T031).

Dispositions : 1 accepté (R14, D15, A) ; 2 sans objet ; 3 exigence de test.

### Outside voice

Codex absent (`CODEX_MODE: not_installed`) : relecteur natif lancé en arrière-plan (sous-agent Plan, invite de revue en cinq questions sur ce plan) avec une minuterie de cinq minutes. Le relecteur a rendu un rapport complet en 3 min 32 s, avant la minuterie, arrêtée ensuite (arrêt confirmé). Résultat consigné (`codex-plan-review` : status issues_found, source in-host, outside_status unavailable) : un relecteur natif ne compte pas comme couverture extérieure.

OUTSIDE VOICE (Claude subagent), huit constats (résumé) :

1. [P1] (9/10) `apps/interventions/planning.py:226` — `KIND_LABEL` lu sur la classe devient un objet `property` → accord (R2).
2. [P2] (7/10) `plan.md:72` — l'aperçu peut mettre tout le formulaire dans l'adresse → accord (R15).
3. [P2] (6/10) `plan.md:63` — recalculer les échéances depuis la ligne verrouillée ; `select_for_update(of=("self",))` sans `select_related` (le répertoire verrouille les lieux, `apps/directory/services.py:197`, `:230`) → nouveau (R9).
4. [P2] (6/10) `plan.md:64` — `try` autour de tout le bloc, notifications et lecture du journal hors de la transaction → accord et précision (R10).
5. [P3] (5/10) `plan.md:64` — deux passages en échec signaleraient deux fois → nouveau (R11).
6. [P3] (6/10) `plan.md:64` — message d'erreur de PostgreSQL avec la ligne refusée → nouveau (R12).
7. [P3] (6/10) `data-model.md:16`, `:35` — fin contre nouvelle première échéance : erreur 500 → nouveau (R13).
8. [P3] (6/10) `plan.md:25`, `research.md:13` — travail qui croît avec l'âge de l'entretien → accord (R14).

Réponses du relecteur à ses questions : aucune autre voie vers deux demandes pour une échéance ; verrous toujours pris dans l'ordre entretien puis compteur ; aucun glissement du calendrier ; rien d'autre ne casse la version d'avant ; seule fuite : l'adresse de l'aperçu. Son verdict : conception saine et idempotente, à condition de traiter `KIND_LABEL`, l'aperçu, le recalcul sous le verrou et la frontière de la transaction.

**Cross-model tension** : aucun désaccord. Accords (preuves, pas approbations) : R2, R10, R14, R15. Choix nouveaux du relecteur, chacun passé par la procédure de décision (menu « Policy or implementation » à quatre options) : R9, R11, R12, R13. Constats de la revue principale hors des questions du relecteur : R3, R4, R5, R6, R7, R8, `actor=None`, `MAINTENANCE_LINKS`, retour arrière « absent ».

### Amendements de la revue (appliqués au plan, à la spec, à la recherche, au modèle, aux contrats, au guide, aux tâches et aux décisions)

- R1 : un seul assistant de verrou `services.locked_rule(pk)` pour le passage et les gestes du bureau.
- R2 : T004 retire la lecture de classe en même temps que la propriété ; barres par demande, « Chantier » de F5 gardé.
- R3 : cibles `TO_TO_PLAN` et `TO_MAINTENANCE` (data-model, recherche R8, contrats, T010, T023).
- R4 : passe du serveur : `RESULT` lu même au code 1, état noté, code 13 (recherche R7, contrats, T033).
- R5 : passage à 7 h (recherche R7, contrats, D-255, T034, spec « Assumptions »).
- R6 : `fildeau recurring-requests`, `state/recurring-requests`, `fildeau-recurring.{service,timer}`, motif « entretiens » (plan, recherche, contrats, D-255, guide, T033 à T035).
- R7 : « Rollout » : numéro libre suivant de `main`, F5 dans les deux ordres (plan, T002, T010, T043).
- R8 : contrat de non-régression (registre, T029, T030, T034).
- R9 : échéances recalculées sous le verrou, `of=("self",)` (plan, recherche R3, T018, T021).
- R10 : un `atomic` par entretien avec la création seulement, `try` autour, journal et notifications hors de la transaction (plan, T017, T021).
- R11 : échec noté sous le verrou, une seule fois (plan, T017, T020).
- R12 : journal des erreurs sans message (plan, T022).
- R13 : fin comparée à la prochaine échéance effective (data-model, T012, T014).
- R14 : échéances servies lues une fois, transaction seulement pour un entretien dû (plan, recherche R2, T021, T024, T031).
- R15 : aperçu limité aux cinq champs du rythme (plan, contrats, T015, T038).
- Sans question : date maximale du calendrier, 31.12.9999 (plan, T007) ; `actor=None` (T020, T023) ; retour arrière « absent » (recherche R9, spec, plan, T035) ; `MAINTENANCE_LINKS` (T003) ; gardes de l'encadré et du lecteur (T009, T028) ; pastille du bureau pour les entretiens seulement (T029, T030) ; `TimeoutStartSec=10min` (T034) ; guide (`created=`) ; T016 (« Demande prévue le »).

## Decision ledger

Toutes les réponses ci-dessous sont des décisions automatiques autorisées par la consigne du lot (session parente, 19.12.2026 : « clarify auquel tu réponds toi-même (choix recommandés inscrits en décisions) ») ; elles restent « à valider au premier usage ».

### R1: Un seul verrou de l'entretien
Finding: Step 0 n°1, INFORMATIONAL, confidence 7/10, `specs/014-entretiens-periodiques/plan.md:106` et `:107` (643ed52), revue principale
Plan baseline: proposition d'origine — `generate.py` et `services.py` prennent chacun `select_for_update` de l'entretien
Runtime evidence: aucun code encore ; research.md R3 (« Une modification, une suspension ou un arrêt depuis l'écran prennent le même verrou »)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 structure | deux modules, verrou écrit deux fois (pending) | deux modules, un assistant de verrou | un seul module |
Question D2:
D2 — Structure du passage et des gestes du bureau. Project: Fildeau, lot F14. ELI10 : le passage du matin et les boutons du bureau touchent la même ligne ; s'ils la verrouillent chacun à leur manière, l'un peut oublier de relire ce que l'autre a changé. Stakes : une demande créée sur un entretien qu'on vient d'arrêter. Recommendation: A because le passage garde ses règles propres (résumé, erreurs isolées, notifications en fin de passage) et un seul assistant tient le verrou. Note: options differ in kind, not coverage — no completeness score.
Header: Structure
Options:
A) Original arrangement (recommended)
`generate.py` et `services.py`, un seul `services.locked_rule(pk)` ; effort CC ~5 min.
B) Smaller arrangement
`generate.py` fondu dans `services.py` ; un module de moins ; passage et gestes mêlés.
State: approved
Actual answer: A) Original arrangement — décision automatique autorisée (19.12.2026)
Accepted scope: `services.locked_rule(pk)` (verrou `of=("self",)`, R9) utilisé par `generate.run` et par `update_rule`, `suspend`, `resume`, `stop` ; test passage contre arrêt (T018)
History: none

### R2: Nature lue par demande dès la propriété
Finding: Architecture n°1, CRITICAL, confidence 9/10, `apps/interventions/planning.py:226`, `specs/014-entretiens-periodiques/tasks.md:24` et `:85` (643ed52), revue principale et relecteur extérieur (P1)
Plan baseline: proposition d'origine — T004 fait de `kind_label` une propriété ; T030 (US5) remplace `KIND_LABEL`
Runtime evidence: `apps/interventions/planning.py:226` (`KIND_LABEL = Intervention.kind_label`), `:217`, `:222`, `:271` ; `tests/interventions/test_field_labels.py:67`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R2 libellé du planning | lu sur la classe jusqu'à T030 (pending) | par demande dès T004 | constante littérale « Dépannage » jusqu'à T030 |
Question D3:
D3 — Quand le planning lit-il la nature de chaque demande ? Project: Fildeau, lot F14. ELI10 : le planning recopie au démarrage le mot « Dépannage » posé sur le modèle ; quand ce mot devient calculé pour chaque demande, la copie faite au démarrage n'est plus un mot mais une mécanique, et chaque barre l'afficherait telle quelle. Stakes : un planning illisible dès la première tâche du lot. Recommendation: A because une seule bascule, dans la même tâche que la propriété, sans état intermédiaire faux. Completeness: A 10/10, B 8/10.
Header: Libellé
Options:
A) Par demande dès T004 (recommended)
`Bar.kind`, `Bar.label` et la largeur du libellé lisent la nature de la demande de la barre ; `KIND_LABEL` retiré ; « Chantier » de F5 gardé pour une barre de chantier ; effort CC ~10 min.
B) Constante littérale
`KIND_LABEL = "Dépannage"` jusqu'à T030 ; deux bascules.
State: approved
Actual answer: A) Par demande dès T004 — décision automatique autorisée (19.12.2026)
Accepted scope: T004 : `kind_label` propriété, `planning.py` sans lecture de classe ; tests d'une barre « Entretien » et d'une barre « Dépannage » (et « Chantier » si F5 est dans `main`) ; `tests/interventions/test_field_labels.py:67` réécrit, `:66` gardé
History: none

### R3: Deux cibles de lien
Finding: Architecture n°2, INFORMATIONAL, confidence 8/10, `specs/014-entretiens-periodiques/data-model.md:76` (643ed52), `apps/notifications/services.py:253` et `:262`, revue principale
Plan baseline: proposition d'origine — « Aucun lien nouveau », alors que FR-007 et FR-018 demandent « À planifier » et la liste des entretiens
Runtime evidence: cibles existantes `apps/notifications/models.py:53` à `:59` ; `link`, `apps/notifications/services.py:242`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R3 liens | aucun (pending) | `TO_TO_PLAN`, `TO_MAINTENANCE` | `TO_OFFICE` pour une demande, sans lien sinon |
Question D4:
D4 — Où mènent les deux notifications des entretiens ? Project: Fildeau, lot F14. ELI10 : une notification sert à ouvrir la bonne page en un toucher ; aucune des cibles connues ne mène à « À planifier » ni à la liste des entretiens. Stakes : des notifications sans lien quand il y a plusieurs demandes ou un échec, contre FR-007 et FR-018. Recommendation: A because deux cibles de plus suffisent, au même endroit que les autres, réservées au bureau. Completeness: A 10/10, B 6/10.
Header: Liens
Options:
A) Deux cibles (recommended)
`TO_TO_PLAN` : la fiche de la demande si la notification en porte une et qu'elle est visible, sinon `planning:to_plan` ; `TO_MAINTENANCE` : `maintenance:list` ; bureau seulement ; effort CC ~10 min.
B) Cibles existantes
`TO_OFFICE` pour une seule demande ; plusieurs demandes et échecs sans lien.
State: approved
Actual answer: A) Deux cibles — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/notifications/models.py` (deux constantes, `KindInfo` des deux types), `apps/notifications/services.py` (`link`) ; tests : une demande → sa fiche, plusieurs → « À planifier », échec → liste, compte du terrain → aucun lien ; data-model.md, research.md R8, contrats
History: none

### R4: La passe du serveur note son état avant d'échouer
Finding: Architecture n°4, INFORMATIONAL, confidence 8/10, `specs/014-entretiens-periodiques/research.md:43`, `specs/014-entretiens-periodiques/contracts/routes.md:36` et `:37` (643ed52), `deploy/bin/fildeau.py:1752`, revue principale
Plan baseline: proposition d'origine — « comme `notifications-tick` », qui lève sur tout code non nul sans noter l'heure
Runtime evidence: `deploy/bin/fildeau.py:1752` à `:1754` ; leçon tick-nonzero-exit-masks-watch-motif (confidence 8/10)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 échec de la passe | lève sans noter (pending) | état noté puis code 13 | lève sans noter |
Question D5:
D5 — Que fait la passe du serveur quand un entretien a échoué ? Project: Fildeau, lot F14. ELI10 : la surveillance du serveur lit un petit fichier où la passe note l'heure et le nombre d'erreurs ; si la passe s'arrête en erreur avant d'écrire, le fichier garde la passe de la veille, et l'alerte ne part qu'un jour plus tard. Stakes : un entretien en échec signalé avec un jour de retard. Recommendation: A because l'erreur est vue au tour suivant de la surveillance et le minuteur reste en échec. Completeness: A 10/10, B 7/10.
Header: Échec
Options:
A) État noté puis échec (recommended)
`RESULT` lu même au code 1 ; heure et erreurs notées ; code 13 `RECURRING_FAILED` ; sans `RESULT` (plantage) : rien de noté, code 13, alerte au bout de 26 h ; effort CC ~15 min.
B) Comme `notifications-tick`
Échec sans rien noter ; alerte au bout de 26 h seulement.
State: approved
Actual answer: A) État noté puis échec — décision automatique autorisée (19.12.2026)
Accepted scope: `deploy/bin/fildeau.py` (`recurring_requests`, `check_recurring`, `TRIALS`, `alert_lines`, code 13) ; `tests/ops/test_recurring.py` : sautée, absent, ok, erreurs (état puis code 13), plantage (code 13, pas d'état), motif (erreurs, 26 h, jamais tourné), `--essai entretiens`
History: none

### R5: Passage à 7 h
Finding: Architecture n°6, INFORMATIONAL, confidence 7/10, `specs/014-entretiens-periodiques/research.md:43`, `docs/project/decisions.md:319`, `specs/014-entretiens-periodiques/tasks.md:99` (643ed52), revue principale
Plan baseline: proposition d'origine — 05:30, D-255 (proposée)
Runtime evidence: envoi vers les appareils sans attente, `apps/notifications/services.py:101` ; heures de l'entreprise, `docs/project/decisions.md:117` ; minuteurs, `deploy/systemd/fildeau-backup.timer:5`, `deploy/systemd/fildeau-restore-test.timer:5`, `deploy/server/bootstrap.sh:108` ; heures de travail, `deploy/bin/fildeau.py:66`
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R5 heure du passage | 05:30 (pending) | 07:00 | 05:30 | 05:30, cloche seulement |
Question D6:
D6 — À quelle heure passe la tâche ? Project: Fildeau, lot F14. ELI10 : chaque demande créée prévient le bureau et la Direction, aussi sur leur téléphone ; l'heure du passage est l'heure où le téléphone sonne. Stakes : un téléphone qui sonne à 5 h 30, week-ends compris. Recommendation: A because 7 h tombe juste avant la journée de l'entreprise (7 h 30), après la sauvegarde, la restauration d'essai du dimanche (2 h au plus depuis 03:30), le redémarrage automatique de 04:30 et les changements d'heure, et la page de maintenance est refusée en semaine dès 7 h. Note: options differ in kind, not coverage — no completeness score.
Header: Heure
Options:
A) 07:00 (recommended)
`OnCalendar=*-*-* 07:00:00`, `Persistent=true` ; effort CC ~2 min.
B) 05:30
Plan d'origine.
C) 05:30, cloche seulement
Aucun envoi vers les appareils pour les entretiens ; D-254 changée.
State: approved
Actual answer: A) 07:00 — décision automatique autorisée (19.12.2026)
Accepted scope: research.md R7, contrats, D-255, T034, spec (« Assumptions » : « à 7 h »), runbook, note de relais
History: none

### R6: Noms du serveur sans « maintenance »
Finding: Architecture n°7, INFORMATIONAL, confidence 6/10, `specs/014-entretiens-periodiques/contracts/routes.md:36` (643ed52), `deploy/bin/fildeau.py:58`, `deploy/bin/fildeau.py:2151`, revue principale
Plan baseline: proposition d'origine — `fildeau maintenance-requests`, `state/maintenance-requests`, `fildeau-maintenance.{service,timer}`
Runtime evidence: interrupteur `maintenance` et option `deploy --maintenance` de l'outil du serveur ; besoin B-10 « Interventions récurrentes » (`docs/plans/backlog.md:46`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R6 noms du serveur | `maintenance-requests` (pending) | `recurring-requests` | `maintenance-requests` |
Question D7:
D7 — Comment s'appellent la commande et le minuteur du serveur ? Project: Fildeau, lot F14. ELI10 : dans l'outil du serveur, « maintenance » veut déjà dire « page de maintenance » ; un nom proche se lirait comme une partie de cette page dans le journal. Stakes : une ligne du journal mal lue pendant une intervention sur le serveur. Recommendation: A because « recurring » reprend le nom du besoin (B-10) et ne croise aucun nom existant. Note: options differ in kind, not coverage — no completeness score.
Header: Noms
Options:
A) `recurring-requests` (recommended)
Sous-commande `fildeau recurring-requests`, état `state/recurring-requests`, ligne `RESULT recurring-requests …`, unités `fildeau-recurring.{service,timer}` ; motif « entretiens » ; commande Django inchangée ; effort CC ~2 min.
B) `maintenance-requests`
Plan d'origine.
State: approved
Actual answer: A) `recurring-requests` — décision automatique autorisée (19.12.2026)
Accepted scope: `deploy/bin/fildeau.py`, `deploy/systemd/fildeau-recurring.{service,timer}`, `deploy/server/bootstrap.sh`, `tests/ops/`, research.md R7, contrats, D-255, guide, runbook, note de relais
History: none

### R7: F5 dans les deux ordres
Finding: Architecture n°9, INFORMATIONAL, confidence 8/10, `specs/014-entretiens-periodiques/plan.md:17` et `:27` (643ed52), PR 45, revue principale
Plan baseline: proposition d'origine — « F5 à fusionner avant », migration `0005` après `0004_worksite_late`
Runtime evidence: PR 45 ouverte, en conflit avec `main`, fusion automatique demandée (19.12.2026) ; migrations des notifications de `main` : `0001` à `0003`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R7 séquence avec F5 | F5 avant (pending) | numéro libre de `main` à la PR | attendre F5 |
Question D8:
D8 — Que faire si F5 n'est pas fusionné quand F14 est prêt ? Project: Fildeau, lot F14. ELI10 : les deux lots ajoutent chacun une migration des notifications avec le numéro suivant ; le second arrivé doit prendre le numéro d'après. Stakes : deux migrations au même numéro, ou une PR qui attend sans fin. Recommendation: A because la consigne dit « renuméroté si un autre lot l'a pris » et aucun lot n'attend l'autre. Note: options differ in kind, not coverage — no completeness score.
Header: Séquence
Options:
A) Numéro libre de `main` à la PR (recommended)
F5 fusionné : `0005_maintenance`, contrainte avec `worksite_late`, « Chantier » gardé ; sinon `0004_maintenance`, session parente prévenue, F5 renumérote ; documents : les deux côtés ; effort CC ~5 min.
B) Attendre F5
La PR de F14 attend la fusion de F5.
State: approved
Actual answer: A) Numéro libre de `main` à la PR — décision automatique autorisée (19.12.2026)
Accepted scope: « Rollout » ; T002 et T043 (fusion de `main` juste avant la PR, `makemigrations --check`) ; T010 (numéro lu à ce moment)
History: none

### R8: Contrat de non-régression de la V1, de F5, des notifications et du serveur
Finding: Tests n°1, CRITICAL (risque de régression), confidence 9/10, `apps/interventions/planning.py:226`, `tests/interventions/test_field_labels.py:66`, `apps/notifications/services.py:242`, `tests/ops/test_notifications.py:301`, revue principale
Plan baseline: « Dépannage » de la V1, « Chantier » de F5, liens et textes des types de F2, F3 et F10, minuteurs existants activés par `bootstrap.sh`
Runtime evidence: `tests/interventions/test_dashboard.py:83`, `tests/interventions/test_field_screens.py:254`, `tests/interventions/test_agenda.py:363`, `tests/e2e/test_field.py:69`, `tests/e2e/test_field.py:159`, `tests/e2e/test_planning.py:175`, `tests/e2e/test_planning.py:197`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R8 non-régression | non dite (pending) | contrat écrit, assertions gardées | tests existants seulement |
Question D9:
D9 — Contrat de non-régression. Project: Fildeau, lot F14. ELI10 : le lot change le mot affiché sur les demandes de tous les jours, les liens des notifications et la liste des minuteurs du serveur ; il faut écrire ce qui ne doit pas bouger et le prouver. Stakes : « Dépannage » qui disparaît d'une barre, ou un minuteur existant qui n'est plus activé. Recommendation: A because les assertions existantes prouvent l'ancien comportement, les nouvelles seulement l'ajout. Completeness: A 10/10, B 7/10.
Header: Non-régression
Options:
A) Contrat écrit (recommended)
(1) « Dépannage » identique pour une demande ordinaire (assertions citées inchangées) ; (2) « Chantier » de F5 gardé ; (3) types de F2, F3 et F10 : même texte, même cible, même lien ; (4) minuteurs existants toujours activés (assertion épinglée étendue, jamais retirée) ; (5) seule `tests/interventions/test_field_labels.py:67` change ; effort CC ~15 min.
B) Tests existants
Compter sur la suite actuelle sans contrat écrit.
State: approved
Actual answer: A) Contrat écrit — décision automatique autorisée (19.12.2026)
Accepted scope: les cinq points ci-dessus, vérifiés par T029, T030 et T034 ; aucune assertion existante retirée ni affaiblie
History: none

### R9: Échéances recalculées sous le verrou
Finding: relecteur extérieur n°3, P2, confidence 6/10, `specs/014-entretiens-periodiques/plan.md:63` (643ed52), relecteur extérieur
Plan baseline: proposition d'origine — « relecture de l'état » après le verrou
Runtime evidence: le répertoire verrouille la ligne d'un lieu (`apps/directory/services.py:197`, `apps/directory/services.py:230`) : un verrou qui suivrait `select_related` la prendrait aussi
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R9 relecture sous le verrou | état seul (pending) | tout l'entretien et les échéances servies, `of=self` | état seul |
Question D10:
D10 — Que relit le passage une fois l'entretien verrouillé ? Project: Fildeau, lot F14. ELI10 : entre le moment où le passage voit qu'un entretien est dû et celui où il le verrouille, quelqu'un peut l'arrêter ou changer son rythme ; seule une lecture faite après le verrou est sûre. Stakes : une demande créée sur un entretien arrêté ou d'après l'ancien rythme. Recommendation: A because tout ce qui décide d'une demande est relu sous le verrou, sans verrouiller le lieu ni le demandeur. Completeness: A 10/10, B 6/10.
Header: Relecture
Options:
A) Apply this change (recommended)
`select_for_update(of=("self",))` sans `select_related` ; état, rythme, prochaine échéance, fin, délai et jour du décompte relus sur la ligne verrouillée ; échéances servies relues après le verrou ; effort CC ~10 min.
B) Keep this row's current value
Relire l'état seulement.
C) Investigate before choosing
D) Defer this proposed change only
State: approved
Actual answer: A) Apply this change — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/maintenance/generate.py`, `services.locked_rule` (R1) ; test : arrêt, suspension et rythme changés validés entre la recherche et le verrou → aucune demande sur l'ancien état (T018)
History: none

### R10: Une transaction qui ne contient que la création
Finding: Qualité n°2, INFORMATIONAL, confidence 7/10, `specs/014-entretiens-periodiques/plan.md:64` (643ed52), revue principale et relecteur extérieur (n°4)
Plan baseline: proposition d'origine — « la transaction de cet entretien est annulée ; `maintenance.failed` au journal »
Runtime evidence: `allocate_number` garde le compteur verrouillé jusqu'à la validation (`apps/interventions/services.py:82`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R10 frontière de la transaction | non dite (pending) | création seule, `try` autour | non dite |
Question D11:
D11 — Que contient la transaction d'un entretien ? Project: Fildeau, lot F14. ELI10 : si une erreur est rattrapée au milieu de la transaction, ou si le journal et les notifications s'y écrivent, une erreur peut laisser une demande sans trace ou effacer la trace de l'erreur. Stakes : une demande sans occurrence (créée deux fois ensuite) ou un échec signalé chaque jour. Recommendation: A because la transaction ne garde que ce qui doit réussir ou échouer ensemble. Completeness: A 10/10, B 6/10.
Header: Transaction
Options:
A) Apply this change (recommended)
Un `atomic` par entretien : verrou, `create_intervention`, `record`, `Occurrence.create` ; `try` autour du bloc entier ; notifications, envoi vers les appareils et journal de l'échec hors du bloc ; effort CC ~10 min.
B) Keep this row's current value
Frontière laissée à l'implémentation.
C) Investigate before choosing
D) Defer this proposed change only
State: approved
Actual answer: A) Apply this change — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/maintenance/generate.py` ; test : violation forcée de l'occurrence → aucune demande, compteur des numéros inchangé (T017)
History: none

### R11: Un échec signalé une fois, même en double passage
Finding: relecteur extérieur n°5, P3, confidence 5/10, `specs/014-entretiens-periodiques/plan.md:64` (643ed52), relecteur extérieur
Plan baseline: proposition d'origine — « une fois par échéance », lu dans le journal sans verrou
Runtime evidence: aucun code ; FR-018 (`specs/014-entretiens-periodiques/spec.md:162`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R11 signalement d'un échec | journal lu sans verrou (pending) | sous le verrou de l'entretien | sans verrou |
Question D12:
D12 — Comment un échec n'est-il signalé qu'une fois ? Project: Fildeau, lot F14. ELI10 : deux passages lancés en même temps qui échouent sur le même entretien liraient tous deux un journal vide et préviendraient tous deux le bureau. Stakes : deux notifications « Entretien non créé » pour une seule échéance. Recommendation: A because une seconde transaction courte reprend le même verrou avant de lire et d'écrire. Completeness: A 10/10, B 8/10.
Header: Échec unique
Options:
A) Apply this change (recommended)
Seconde transaction : verrou de l'entretien, journal lu, `maintenance.failed` noté s'il manque ; notification seulement si la ligne vient d'être notée ; effort CC ~5 min.
B) Keep this row's current value
Journal lu sans verrou.
C) Investigate before choosing
D) Defer this proposed change only
State: approved
Actual answer: A) Apply this change — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/maintenance/generate.py` ; test : deux passages simultanés en échec → une ligne au journal, une notification (T017, T020)
History: none

### R12: Journal des erreurs sans message
Finding: Qualité n°3, INFORMATIONAL, confidence 6/10, `specs/014-entretiens-periodiques/plan.md:64` (643ed52), relecteur extérieur (n°6)
Plan baseline: proposition d'origine — journal « sans données » pour les notifications, rien de dit pour les erreurs de création
Runtime evidence: même règle dans `apps/intake/notify.py:26` (type de l'erreur seulement) ; FR-017 (`specs/014-entretiens-periodiques/spec.md:161`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R12 journal des erreurs | non dit (pending) | type, numéro, échéance | non dit |
Question D13:
D13 — Que dit le journal du serveur quand une demande n'a pas pu être créée ? Project: Fildeau, lot F14. ELI10 : le message d'erreur de la base recopie la ligne refusée, avec l'objet et la description de l'entretien ; le journal du serveur ne doit garder que des nombres. Stakes : des données de clients dans le journal du serveur. Recommendation: A because le type d'erreur, le numéro et l'échéance suffisent pour chercher. Completeness: A 10/10, B 5/10.
Header: Journal
Options:
A) Apply this change (recommended)
Type de l'erreur, numéro de l'entretien, échéance ; jamais `str(exc)` ni `logger.exception` ; effort CC ~5 min.
B) Keep this row's current value
Laissé à l'implémentation.
C) Investigate before choosing
D) Defer this proposed change only
State: approved
Actual answer: A) Apply this change — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/maintenance/generate.py`, commande ; test : violation de contrainte forcée → ni objet ni description dans la sortie, les erreurs et les journaux (T022)
History: none

### R13: Fin comparée à la prochaine échéance effective
Finding: Qualité n°4, INFORMATIONAL, confidence 6/10, `specs/014-entretiens-periodiques/data-model.md:16` et `:35` (643ed52), relecteur extérieur (n°7)
Plan baseline: proposition d'origine — « fin avant la prochaine échéance » contrôlée à la création
Runtime evidence: aucun code ; contrainte `ends_on >= first_due` (data-model.md)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R13 contrôle de la fin | création seulement (pending) | prochaine échéance effective | création seulement |
Question D14:
D14 — À quelle date le formulaire compare-t-il la fin ? Project: Fildeau, lot F14. ELI10 : quand le bureau change le rythme, la nouvelle prochaine échéance devient le départ de la série ; une fin déjà enregistrée peut alors tomber avant, et la base refuserait l'enregistrement par une page d'erreur. Stakes : une erreur 500 au lieu d'un message clair. Recommendation: A because le formulaire compare la fin à la date qui sera enregistrée. Completeness: A 10/10, B 7/10.
Header: Fin
Options:
A) Apply this change (recommended)
`RuleForm.clean()` compare `ends_on` à la prochaine échéance effective (nouvelle si le rythme ou la prochaine échéance changent) ; effort CC ~5 min.
B) Keep this row's current value
Contrôle à la création seulement.
C) Investigate before choosing
D) Defer this proposed change only
State: approved
Actual answer: A) Apply this change — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/maintenance/forms.py` ; test : modification qui ferait passer la fin avant la nouvelle prochaine échéance → erreur du champ, jamais 500 (T012, T014)
History: none

### R14: Échéances servies lues une fois, transaction pour un entretien dû seulement
Finding: Performance n°1, INFORMATIONAL, confidence 7/10, `specs/014-entretiens-periodiques/research.md:13`, `specs/014-entretiens-periodiques/plan.md:25` et `:63` (643ed52), revue principale et relecteur extérieur (n°8)
Plan baseline: proposition d'origine — avance depuis le rang après `counts_from`, « aucune lecture par entretien sans échéance due au-delà d'un calcul en mémoire »
Runtime evidence: aucun code ; `counts_from` ne change qu'à l'enregistrement, à la reprise et au changement du rythme (data-model.md)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R14 décompte | revoit tout, verrou par entretien (pending) | échéances servies lues une fois, transaction si dû | revoit tout |
Question D15:
D15 — Comment le passage sait-il qu'un entretien a une demande à créer ? Project: Fildeau, lot F14. ELI10 : sans connaître les échéances déjà servies, le passage devrait ouvrir chaque entretien chaque matin pour vérifier ; avec une seule lecture de ces échéances, il n'ouvre que ceux qui ont vraiment une demande à créer. Stakes : un passage qui ralentit chaque année et verrouille tous les entretiens chaque jour. Recommendation: A because une lecture suffit et le calcul reste juste après un changement de rythme. Completeness: A 10/10, B 8/10.
Header: Décompte
Options:
A) Apply this change (recommended)
Une lecture des entretiens actifs avec leurs échéances servies depuis `counts_from` ; en mémoire depuis le rang après `counts_from`, dates servies sautées ; transaction seulement si une échéance non servie a son jour de création arrivé ; même calcul pour la liste et la fiche ; jamais « après la dernière date servie » ; effort CC ~15 min.
B) Keep this row's current value
Avancer depuis le rang après `counts_from` et verrouiller chaque entretien.
C) Investigate before choosing
D) Defer this proposed change only
State: approved
Actual answer: A) Apply this change — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/maintenance/schedule.py`, `apps/maintenance/generate.py`, vues de la liste et de la fiche ; tests : nombre de lectures fixe après dix ans simulés (rythmes d'un jour, d'une semaine, d'un mois), rythme changé sur une date déjà servie sans échéance sautée (T019, T021, T024, T031)
History: none

### R15: Aperçu limité aux champs du rythme
Finding: Qualité n°1, INFORMATIONAL, confidence 6/10, `specs/014-entretiens-periodiques/plan.md:72` (643ed52), `specs/014-entretiens-periodiques/contracts/routes.md:11`, revue principale et relecteur extérieur (n°2)
Plan baseline: proposition d'origine — « `hx-get` sur `maintenance:preview`, au changement »
Runtime evidence: `apps/directory/templates/directory/pickers/building.html:15` (`hx-include="closest .picker"`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R15 champs envoyés | non bornés (pending) | cinq champs du rythme | non bornés |
Question D16:
D16 — Que contient l'adresse de l'aperçu du rythme ? Project: Fildeau, lot F14. ELI10 : l'aperçu se recharge à chaque changement par une adresse ; si elle porte tout le formulaire, l'objet, la description et le jeton du formulaire s'y retrouvent. Stakes : des textes de clients dans l'historique et dans tout futur journal d'adresses. Recommendation: A because l'aperçu n'a besoin que du rythme. Completeness: A 10/10, B 7/10.
Header: Aperçu
Options:
A) Apply this change (recommended)
`hx-get` porté par le groupe des champs du rythme, `hx-include` des cinq champs `every`, `unit`, `next_due`, `ends_on`, `lead_days` ; la vue ne lit que ces clés ; effort CC ~5 min.
B) Keep this row's current value
Champs non bornés.
C) Investigate before choosing
D) Defer this proposed change only
State: approved
Actual answer: A) Apply this change — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/maintenance/templates/maintenance/form.html`, vue `preview` ; test : attribut rendu sans objet, description ni jeton ; E2E : adresse de la requête de l'aperçu (T015, T038)
History: none

Approval readiness: PASS — R1 (D2, A), R2 (D3, A), R3 (D4, A), R4 (D5, A), R5 (D6, A), R6 (D7, A), R7 (D8, A), R8 (D9, A), R9 (D10, A), R10 (D11, A), R11 (D12, A), R12 (D13, A), R13 (D14, A), R14 (D15, A), R15 (D16, A) : décisions automatiques autorisées du 19.12.2026. Amendements sans question rattachés à leur contrat : FR-007 (`actor=None`), research.md R7 (retour arrière « absent »), frontières (`MAINTENANCE_LINKS`), nombre de lectures des fiches de la V1 (gardes), FR-013 (pastille du bureau), unités du dépôt (`TimeoutStartSec`), US1-1 (T016), contrat de la commande (guide). Aucune réponse en attente.

## Revue : sorties

### NOT in scope
- Fusion ou suppression d'un lieu, d'un demandeur ou d'un immeuble : le répertoire n'en a pas ; un futur lot qui en ajouterait devra traiter les entretiens (`PROTECT`).
- Heures de silence des notifications : absentes de F2 ; question au client si 7 h ne convient pas.
- Affectation des intervenants dès la création : écartée (research.md R6 : « date à fixer » trente jours d'avance).
- Prix, contrat d'entretien, facturation récurrente : lots F7 et F13.
- Entretiens à venir dans les tableaux : lot F15 (la colonne `kind` le prépare).
- Règles iCalendar (RRULE) et planificateur dans l'application : écartés (research.md R1, R7).

### What already exists
Voir Step 0 (tableau des réutilisations). Aucune extraction de code commun ; ajouts aux couches du dessous : deux colonnes et une propriété sur `Intervention`, deux paramètres facultatifs de `create_intervention`, un point d'extension (`register_suggested_workers`), deux types et deux cibles de notification.

### Diagrams
```
Passage quotidien (fildeau-recurring.timer, 07:00 heure suisse, Persistent=true)
  fildeau recurring-requests ─► page de maintenance ? ─► état « skipped », fin
                             ─► conteneur jetable de la version en service :
  manage.py create_maintenance_requests [--date] [--dry-run]
    lecture : entretiens actifs + échéances servies depuis counts_from (une requête)
    en mémoire : rang k0 (échéance ≥ counts_from), dates servies sautées,
                 creation_day(k) = due(k) − délai pour k = 0, max(due(k) − délai, due(k−1)) ensuite
    pour chaque entretien qui a une échéance non servie dont le jour est arrivé :
      try:
        atomic:
          services.locked_rule(pk)  (select_for_update(of=self))
          relecture : état, rythme, échéance, fin, délai, counts_from, dates servies
          au plus 50 échéances, dans l'ordre :
            create_intervention(kind=entretien, due_date, actor=auteur de l'entretien)
              └ allocate_number (compteur verrouillé jusqu'à la validation)
            record(intervention.maintenance, sans auteur) ; Occurrence(rule, due_date)
      except:  (après l'annulation : aucune demande, compteur inchangé)
        atomic court : verrou, journal lu, maintenance.failed noté s'il manque
        journal du serveur : type d'erreur, numéro de l'entretien, échéance
    fin, hors transaction : notify.requests_created / requests_failed
          ─► notifications.maintenance : notify(office_accounts(), type, actor=None)
          ─► push.deferred : vers les appareils « Entretien à planifier » / « Entretien non créé »
    RESULT maintenance created=N deferred=N errors=N ; code 1 si errors
  fildeau : version sans la commande ─► « absent » (état noté)
            RESULT lu, même au code 1 ─► état : heure, erreurs ─► code 13 si erreurs
            pas de RESULT ─► code 13, rien de noté (alerte au bout de 26 h)
  fildeau watch : motif « entretiens » ─► erreurs, ou plus de 26 h ; rien sans première passe
```
Diagrammes en commentaire dans le code : `apps/maintenance/generate.py` (frontière de la transaction, verrou, échec noté une fois), `apps/maintenance/schedule.py` (rang de départ, jour de création).

### Failure modes
| Chemin | Échec réaliste | Test | Traitement | Visible |
|---|---|---|---|---|
| Passage | deux passages simultanés | `tests/maintenance/test_concurrency.py` | verrou, contrainte (research.md R3) | une seule demande |
| Passage | arrêt ou suspension entre la recherche et le verrou | `tests/maintenance/test_concurrency.py` | relecture sous le verrou (R9) | aucune demande |
| Passage | erreur sur un entretien | `tests/maintenance/test_generate.py` | transaction annulée, échec noté sous le verrou, les autres continuent (R10, R11) | « Entretien non créé », « Demande en retard », motif « entretiens » |
| Passage | message d'erreur avec la ligne refusée | `tests/maintenance/test_command.py` | type d'erreur seulement (R12) | sans objet |
| Passage | serveur éteint à 7 h | `tests/maintenance/test_generate.py` (panne de plusieurs jours) | `Persistent=true`, rattrapage, au plus 50 | demandes créées au démarrage |
| Passage | page de maintenance à 7 h | `tests/ops/test_recurring.py` | sautée, reprise le lendemain | sans objet (spec, cas limites) |
| Passage | plantage sans `RESULT` | `tests/ops/test_recurring.py` | rien de noté, code 13 | motif au bout de 26 h |
| Passage | retour arrière avant F14 | `tests/ops/test_recurring.py` | « absent » | sans objet ; reprise après la remise en ligne |
| Notification | auditeur en erreur | `tests/maintenance/test_notify.py` | journal sans données, demandes gardées | notification manquante seulement |
| Notification | auteur de l'entretien | `tests/notifications/test_maintenance.py` | `actor=None` | il est prévenu |
| Écran | formulaire périmé | `tests/maintenance/test_lifecycle.py` | version refusée | message, rien d'écrasé |
| Écran | fin avant la nouvelle échéance | `tests/maintenance/test_forms.py` | contrôle du formulaire (R13) | erreur du champ |
| Écran | technicien | `tests/maintenance/test_rights.py` | 403 | page de refus |
| Calendrier | rythme qui dépasse le 31.12.9999 | `tests/maintenance/test_schedule.py` | série terminée (Qualité n°7) | « Terminé » |
| Planning | libellé lu sur la classe | `tests/interventions/test_kind_display.py` | nature par demande (R2) | sans objet |
| Migrations | version d'avant qui insère une demande | `tests/interventions/test_kind.py` | `db_default` | « Dépannage » |

Critical gaps: 0.

### Worktree parallelization strategy
Sequential implementation, no parallelization opportunity : un module principal (`apps/maintenance`) dont dépendent les changements d'`interventions`, de `notifications`, du socle et du serveur, dans une seule session de lot.

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports par défaut (fonctionnalité ~30x, tests ~50x, architecture ~5x).

- [ ] **T1 (P1, human: ~2h / CC: ~10min)** — interventions (nature) — `kind_label` propriété et planning par demande dans la même tâche
  - Surfaced by: Architecture n°1 (R2)
  - Files: `apps/interventions/models.py`, `apps/interventions/planning.py`, `tests/interventions/test_field_labels.py`, `tests/interventions/test_kind.py`
  - Verify: `pytest tests/interventions/test_field_labels.py tests/interventions/test_kind.py tests/interventions/test_dashboard.py -q`
- [ ] **T2 (P1, human: ~4h / CC: ~20min)** — maintenance (passage) — transaction de la création seule, verrou `of=self` et relecture, échec noté une fois, journal sans message, échéances servies lues une fois
  - Surfaced by: Step 0 n°1 (R1), Qualité n°2 et n°3 (R10, R11, R12), relecteur extérieur n°3 (R9), Performance n°1 (R14)
  - Files: `apps/maintenance/generate.py`, `apps/maintenance/services.py`, `apps/maintenance/schedule.py`, `tests/maintenance/test_generate.py`, `tests/maintenance/test_concurrency.py`, `tests/maintenance/test_command.py`, `tests/maintenance/test_performance.py`
  - Verify: `pytest tests/maintenance -q`
- [ ] **T3 (P1, human: ~2h / CC: ~10min)** — notifications — deux cibles de lien, `actor=None`
  - Surfaced by: Architecture n°2 et n°3 (R3)
  - Files: `apps/notifications/models.py`, `apps/notifications/services.py`, `apps/notifications/maintenance.py`, `tests/notifications/test_maintenance.py`
  - Verify: `pytest tests/notifications -q`
- [ ] **T4 (P1, human: ~3h / CC: ~15min)** — serveur — `fildeau recurring-requests` (état noté puis code 13, « absent », sautée), motif « entretiens », minuteur à 7 h
  - Surfaced by: Architecture n°4 à n°7 (R4, R5, R6)
  - Files: `deploy/bin/fildeau.py`, `deploy/systemd/fildeau-recurring.service`, `deploy/systemd/fildeau-recurring.timer`, `deploy/server/bootstrap.sh`, `tests/ops/test_recurring.py`, `tests/ops/test_notifications.py`
  - Verify: `pytest tests/ops -q`
- [ ] **T5 (P2, human: ~1h / CC: ~5min)** — frontières — `FORBIDDEN`, `MAINTENANCE_DOORS`, `MAINTENANCE_LINKS`
  - Surfaced by: Architecture n°8
  - Files: `tests/test_boundaries.py`
  - Verify: `pytest tests/test_boundaries.py -q`
- [ ] **T6 (P2, human: ~1h / CC: ~5min)** — formulaire et aperçu — fin contre la prochaine échéance effective, aperçu limité aux cinq champs
  - Surfaced by: Qualité n°1 et n°4 (R15, R13)
  - Files: `apps/maintenance/forms.py`, `apps/maintenance/views.py`, `apps/maintenance/templates/maintenance/form.html`, `tests/maintenance/test_forms.py`, `tests/maintenance/test_preview.py`
  - Verify: `pytest tests/maintenance/test_forms.py tests/maintenance/test_preview.py -q`
- [ ] **T7 (P2, human: ~1h / CC: ~5min)** — points d'extension, écrans du bureau et calendrier — gardes de l'encadré et du lecteur, pastille pour les entretiens seulement, date maximale (31.12.9999) qui termine la série
  - Surfaced by: Qualité n°5, n°6 et n°7
  - Files: `apps/maintenance/boxes.py`, `apps/maintenance/schedule.py`, `tests/maintenance/test_schedule.py`, `apps/interventions/templates/interventions/list.html`, `apps/interventions/templates/interventions/detail.html`, `apps/interventions/templates/interventions/planning/to_plan.html`, `tests/interventions/test_kind_display.py`
  - Verify: `pytest tests/interventions/test_kind_display.py tests/maintenance/test_schedule.py -q`
- [ ] **T8 (P1, human: ~1h / CC: ~10min)** — non-régression et séquence — contrat R8 ; fusion de `main` et numéro de migration juste avant la PR (R7)
  - Surfaced by: Tests n°1 (R8), Architecture n°9 (R7)
  - Files: `tests/interventions/`, `tests/e2e/`, `tests/notifications/`, `tests/ops/test_notifications.py`, `apps/notifications/migrations/`
  - Verify: `pytest -m "not e2e" -q`, puis `manage.py makemigrations --check`

_No new tasks from Performance beyond T2._

Ces tâches sont reprises dans `tasks.md` (Spec Kit possède la liste ; ce tableau en donne l'origine).

### Unresolved decisions
Aucune : chaque choix de cette revue a une réponse (décisions automatiques autorisées).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises ; tier-2 dependency-fallback row emitted (F5)
- Architecture Review: 9 issues found
- Code Quality Review: 7 issues found
- Test Review: diagram produced, 49 gaps identified
- Performance Review: 3 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de TODOS.md ; les suites sont dans « NOT in scope », les questions au client dans la spec)
- Failure modes: 0 critical gaps flagged
- Outside voice: codex not installed → native Claude subagent fallback completed in 3 min 32 s (8 findings: 4 agreements, 4 new choices adopted, no disagreement); outside coverage unavailable (a native fallback is not outside coverage)
- Unresolved decisions: 0 in this review
- Parallelization: 1 lanes, 0 parallel / 1 sequential
- Lake Score: 11/11 = answers picking a 10/10 option / answers scored for Completeness

Suppressed findings: none.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback completed with 8 findings; not outside coverage) | 8 findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 68 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback completed within the five-minute timer with 8 findings (4 agreements, 4 new choices adopted as R9, R11, R12, R13); a native fallback is not outside coverage, none claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (68 findings from the four review sections, plus 1 Scope Challenge finding and 8 outside-voice findings reported separately, all mapped to tasks T1–T8, every decision approved by authorized auto-decision) — eng review required

NO UNRESOLVED DECISIONS
