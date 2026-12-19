# Implementation Plan: Entretiens périodiques

**Branch**: `f14-entretiens-periodiques` (lot F14 ; dossier `specs/014-entretiens-periodiques/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/014-entretiens-periodiques/spec.md`

## Summary

Une nouvelle application Django `maintenance` porte les entretiens périodiques : règles par lieu (lieu, demandeur, objet, description, rythme de N jours, semaines, mois ou années, prochaine échéance, fin facultative, délai d'avance, intervenants habituels), suspension, reprise, arrêt définitif, historique. Une commande de gestion lancée chaque jour par un minuteur du serveur crée, par le service de la V1 (`create_intervention`), la demande de chaque échéance dont le jour de création est arrivé : « À planifier », nature « Entretien », avec son échéance. Une seule demande par échéance (contrainte en base, verrou de l'entretien), des échéances calculées depuis la première de la série (aucun glissement en fin de mois ni au 29 février). La demande porte la pastille « Entretien » sur tous les écrans qui disaient « Dépannage » ; le bureau est prévenu par une notification par passage (point d'appel `apps/maintenance/notify.py`).

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; HTMX déjà présent pour l'aperçu du rythme (fragment rendu par le serveur), aucun nouveau script.

**Primary Dependencies**: aucune nouvelle (calcul des mois par `calendar.monthrange`, R1). Réutilise : `apps/interventions/services.create_intervention`, `apps/core/audit.record`, `apps/interventions/extensions` (encadré de fiche, nouveau lecteur des intervenants proposés), `apps/directory/history.register` (bloc de la fiche du lieu), notifications de F2 (`notify`, `office_accounts`, `push.deferred`).

**Storage**: PostgreSQL 18 ; `maintenance/0001_initial` (deux tables nouvelles et la table des intervenants habituels), `interventions/0009_kind_due_date` (deux colonnes : `kind` avec valeur par défaut posée dans la base, `due_date` à vide permis ; contrainte sur les valeurs de `kind`), `notifications/0005_maintenance` (deux types de plus, contrainte refaite ; numéro après `0004_worksite_late` de F5, renuméroté si un autre lot l'a pris). Journal de l'entretien dans `core.AuditEntry` (aucune table de plus).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : unitaires du calendrier (toutes les fins de mois de 2027 à 2032, 29 février, jours, semaines, délai plus long que le rythme, fin) ; service (une seule demande par échéance, double passage, deux passages simultanés en vraies transactions, panne de plusieurs jours, suspension, reprise sans rattrapage, changement de rythme, arrêt, fin, garde-fou de 50, erreur isolée) ; simulation de trois ans avec deux passages par jour (SC-001) ; commande (résumé, `--date`, `--dry-run`, code de sortie, aucune donnée de client affichée) ; vues et droits (403 pour chaque adresse et chaque méthode, négatifs du technicien sur les écrans de la demande avec `tests.pages.assert_absent`) ; notifications (destinataires, textes, appareil) ; pastille sur chaque écran ; nombre de lectures borné pour la liste et pour 500 entretiens (SC-005) ; Playwright : bureau (1280 × 800, 1024) et téléphone (390 × 844, 320 px), avec axe.

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; minuteur systemd du serveur qui lance la commande dans un conteneur jetable de la version en service (`docker compose run --rm`, comme `intake-fetch`).

**Project Type**: application web serveur (rendu HTML).

**Performance Goals**: liste des entretiens et fiche en un nombre fixe de lectures de la base ; passage quotidien de 500 entretiens actifs en moins d'une minute (une transaction courte par entretien qui a une échéance à servir, aucune lecture par entretien sans échéance due au-delà d'un calcul en mémoire).

**Constraints**: technicien : aucune page des entretiens (403), aucun prix ni « à facturer » ; texte vers l'appareil : le libellé du type seulement ; sortie de la commande sans objet, lieu ni demandeur ; migrations compatibles (D-071) ; frontières des couches vérifiées (`tests/test_boundaries.py`) ; CSP inchangée ; français simple ; en parallèle : F6 (session F4), F8 (session look C, qui prend l'en-tête de `base.html` : ne pas y toucher), T4 ; F5 (PR 45) à fusionner avant (pastille « Chantier », `notifications.0004`).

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
| VI. Exploitation et durabilité des données | Migrations additives et compatibles (R9) ; retour arrière décrit (runbook : arrêter le minuteur) ; rien n'est supprimé (un entretien s'arrête, il ne s'efface pas) ; minuteur `Persistent=true`, échec visible par la surveillance (code 1) | OK |
| VII. Responsabilité humaine | Décisions proposées, à valider par le client au premier usage ; étape serveur faite par JP (note de relais) ; questions au client listées dans la spec | OK |
| VIII. Connaissances et preuves | Spec, plan, recherche, contrats et tâches dans `specs/014-entretiens-periodiques/` ; source de la discovery citée ([F50]) ; runbook et registre des contrôles mis à jour | OK |

## Design

### Couches et points d'appel

`maintenance` se place au-dessus d'`interventions` et de `directory` et sous `notifications` : il lit `core`, `accounts`, `directory` et `interventions` ; il n'importe ni `staff`, ni `exports`, ni `intake`, ni `chat`, ni `worksites`, ni `notifications` ; aucune app du dessous ne l'importe (`tests/test_boundaries.py`, nouvelle entrée `FORBIDDEN`). `notifications` ne le lit que par `apps/maintenance/notify.py` (`MAINTENANCE_DOORS`).

- `apps/maintenance/notify.py` : `register(event, fn)`, `requests_created(interventions)`, `request_failed(rule, due_date)` ; appelés après la transaction de chaque entretien (une erreur de notification n'annule jamais une demande, comme `intake/notify.py`, journal sans données). `NotificationsConfig.ready()` inscrit `apps/notifications/maintenance.py`.
- `MaintenanceConfig.ready()` inscrit : l'encadré de la fiche (`extensions.register_detail_box`), les intervenants proposés (`extensions.register_suggested_workers`), le bloc de la fiche du lieu (`directory.history.register`).
- Liens par nom de route seulement : onglet de `core/sections.py` (`maintenance:list`).

### Calendrier (`apps/maintenance/schedule.py`, fonctions pures)

- `add_months(day, months)`, `due(rule, k)`, `creation_day(rule, k)` (R1, R2) ; `first_rank(rule, since)` : premier rang dont l'échéance est au moins `since` ; `upcoming(rule, today, count=3)` : prochaines échéances non servies pour la fiche et l'aperçu ; `describe(every, unit)` : « Tous les 6 mois », « Toutes les 2 semaines », « Tous les jours », « Tous les ans », « Tous les 3 ans ».
- Garde-fou : un rang au plus 50 000 (rythme d'un jour sur plus de 130 ans) : au-delà, l'entretien est terminé (aucune boucle sans fin).

### Création des demandes (`apps/maintenance/generate.py`)

- `run(today, *, dry_run=False) -> Summary` : parcourt les entretiens `active` dont `counts_from` et le calendrier donnent une échéance due ; pour chacun, une transaction (`select_for_update` de l'entretien, relecture de l'état, puis pour chaque échéance due sans occurrence : `create_intervention(actor=rule.created_by, requester, location, subject, description, kind="entretien", due_date=…)`, `record("intervention.maintenance", actor=None, …)`, `Occurrence.objects.create(…)`).
- Erreur sur un entretien : la transaction de cet entretien est annulée ; `maintenance.failed` au journal (une fois par échéance) ; `notify.request_failed` ; les autres continuent ; `Summary.errors` + 1.
- Après le parcours : `notify.requests_created(created)` et `notify.requests_failed(newly_failed)` (une notification par passage et par type) ; notifications vers les appareils envoyées en fin de commande (`push.deferred()`, comme `notifications_tick`).
- Résumé `RESULT maintenance created=N deferred=N errors=N`, code 1 si `errors` ; côté serveur `fildeau maintenance-requests` et le motif « entretiens » de `fildeau watch` (R7).

### Écrans

- Liste (`maintenance/list.html`) : barre de la liste (titre, « Nouvel entretien »), filtres d'état en contrôle segmenté, rangées au style « Employés » (`.staff-list`/`.person` : pastille d'icône, objet et lieu, rythme et prochaine échéance, pastille d'état `.status--ok` Actif, `--warn` Suspendu, `--off` Arrêté ou Terminé, signal « Demande en retard » `--late`), vide : « Aucun entretien ».
- Fiche (`maintenance/detail.html`) : en-tête (objet, pastille d'état), lieu (lien vers la fiche du lieu), demandeur, rythme en toutes lettres, prochaines échéances et jour de création, délai, fin, intervenants habituels ; actions selon l'état (Modifier, Suspendre ou Reprendre, Arrêter) ; « Demandes créées » ; « Journal ».
- Formulaire (`maintenance/form.html`) : lieu (recherche du répertoire, ou fixé depuis la fiche du lieu), demandeur (régie de l'immeuble proposée), objet, description, rythme (nombre + unité), prochaine échéance, fin, délai, intervenants habituels (cases) ; aperçu HTMX (`hx-get` sur `maintenance:preview`, au changement) ; version cachée.
- Confirmation de l'arrêt (`maintenance/stop.html`).
- Pastille « Entretien » : même forme que « Dépannage » (`.job-kind`, `.bar-kind`, badge des rangées du bureau), icône et couleur propres ; texte toujours écrit (jamais la couleur seule).

### Migrations et retour arrière (R9)

- `interventions.0009_kind_due_date` : `AddField kind` (`db_default="depannage"`), `AddField due_date` (null), `AddConstraint` sur les valeurs de `kind` ; vérifiée par `migration_safety` (colonne non vide avec `db_default`).
- `maintenance.0001_initial` : tables nouvelles.
- `notifications.0005_maintenance` : `RemoveConstraint`, `AlterField kind` (choix), `AddConstraint`, comme `0003` et `0004`.
- Retour arrière : arrêter le minuteur (runbook), puis `rollback` ; la version d'avant ignore les colonnes et tables nouvelles ; les notifications des nouveaux types s'affichent « Notification » sans lien.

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
apps/notifications/               # models (2 types), maintenance.py, apps.py, migrations/0005_maintenance.py
apps/core/sections.py             # onglet « Entretiens »
apps/core/static/core/site.css    # section « Entretiens (F14) »
config/settings.py, config/urls.py
deploy/bin/fildeau.py (maintenance-requests, motif « entretiens »), deploy/systemd/fildeau-maintenance.{service,timer}, deploy/server/bootstrap.sh
tests/maintenance/, tests/e2e/test_maintenance.py, tests/test_boundaries.py, tests/ops/
docs/: decisions, threat-model, controls, runbook, architecture/overview, plans (current, backlog)
```

**Structure Decision**: monolithe Django existant, une app de plus (`apps/maintenance`), comme `intake` et `chat`.

## Complexity Tracking

Aucune violation de la constitution à justifier.
